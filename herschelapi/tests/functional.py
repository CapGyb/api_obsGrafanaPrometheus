import os
import time
import unittest
from uuid import uuid4

import httpx


def base_url(variable, port_variable, default):
    return os.environ.get(variable, f"http://127.0.0.1:{os.environ.get(port_variable, default)}")


class FunctionalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.api = httpx.Client(base_url=base_url("TEST_API_URL", "API_PORT", 8000))
        cls.prometheus = httpx.Client(base_url=base_url("TEST_PROMETHEUS_URL", "PROMETHEUS_PORT", 9090))
        cls.grafana = httpx.Client(
            base_url=base_url("TEST_GRAFANA_URL", "GRAFANA_PORT", 3000),
            auth=(os.environ.get("GRAFANA_ADMIN_USER", "admin"), os.environ["GRAFANA_ADMIN_PASSWORD"]),
        )
        for client in (cls.api, cls.prometheus, cls.grafana):
            cls.addClassCleanup(client.close)

    def login(self, email_key, password_key):
        response = self.api.post("/api/sessao", json={
            "email": os.environ[email_key], "senha": os.environ[password_key],
        })
        response.raise_for_status()
        return {"Authorization": "Bearer " + response.json()["token"]}

    def test_01_services_and_openapi(self):
        self.assertEqual(self.api.get("/health").json(), {"status": "ok"})
        self.assertEqual(self.api.get("/docs").status_code, 200)
        schema = self.api.get("/openapi.json").raise_for_status().json()
        self.assertIn("/api/rascunho", schema["paths"])
        self.assertIn("HTTPBearer", schema["components"]["securitySchemes"])

    def test_02_http_errors(self):
        example_password = "MARCADOR-FICTICIO-INVALIDO"
        response = self.api.post("/api/sessao", json={"email": "email@ficticio.invalid", "senha": example_password})
        self.assertEqual(response.status_code, 401)
        self.assertNotIn(example_password, response.text)
        self.assertEqual(self.api.get("/api/pacientes").status_code, 401)
        self.assertEqual(self.api.get("/api/rota-inexistente").status_code, 404)

    def test_03_workflow_and_account_isolation(self):
        headers = self.login("TEST_EMAIL", "TEST_PASSWORD")
        other = self.login("TEST_OTHER_EMAIL", "TEST_OTHER_PASSWORD")
        name = f"Caso fictício {uuid4().hex[:8]}"
        invalid = self.api.post("/api/pacientes", json={"nome": name, "idade": 131}, headers=headers)
        self.assertEqual(invalid.status_code, 422)
        self.assertNotIn(name, invalid.text)

        result = self.api.post("/api/pacientes", json={"nome": name, "idade": 40}, headers=headers)
        self.assertEqual(result.status_code, 201)
        code = result.json()["prontuario"]
        cases = self.api.get("/api/pacientes", headers=other).raise_for_status().json()
        self.assertNotIn(code, {case["prontuario"] for case in cases})
        self.assertEqual(self.api.put(f"/api/pacientes/{code}", json={"nome": name}, headers=other).status_code, 404)
        updated = self.api.put(f"/api/pacientes/{code}", json={"nome": name, "idade": 41}, headers=headers)
        self.assertEqual(updated.raise_for_status().json()["idade"], 41)

        assessment = {"prontuario": code, "recurso": "led", "queixa_principal": "Validação fictícia"}
        self.assertEqual(self.api.put("/api/rascunho", json=assessment, headers=other).status_code, 404)
        first = self.api.put("/api/rascunho", json=assessment, headers=headers).raise_for_status().json()
        self.assertIsNone(first["regiao"])
        assessment.update(regiao="joelho", pa_sistolica=120, pa_diastolica=80, intensidade_dor=3)
        draft = self.api.put("/api/rascunho", json=assessment, headers=headers).raise_for_status().json()
        self.assertEqual(draft["avaliacao_id"], first["avaliacao_id"])
        self.assertEqual(self.api.get("/api/rascunho", headers=headers).raise_for_status().json(), draft)

        items = self.api.get("/api/checklist", headers=headers).raise_for_status().json()
        self.assertEqual([item["ordem"] for item in items], [1, 2, 3, 4, 5])
        ids = [item["checklist_item_id"] for item in items]
        route = f"/api/avaliacoes/{draft['avaliacao_id']}/finalizacao"
        finalization = {"atualizado_em": draft["atualizado_em"], "ciente_demonstracao": True,
                        "checklist": ids, "energia_j": "1.234"}
        self.assertEqual(self.api.post(route, json=finalization, headers=other).status_code, 404)
        stale = {**finalization, "atualizado_em": first["atualizado_em"]}
        self.assertEqual(self.api.post(route, json=stale, headers=headers).status_code, 409)
        incomplete = {**finalization, "checklist": ids[:-1]}
        self.assertEqual(self.api.post(route, json=incomplete, headers=headers).status_code, 422)
        self.assertEqual(self.api.get("/api/rascunho", headers=headers).raise_for_status().json(), draft)

        visit = self.api.post(route, json=finalization, headers=headers).raise_for_status().json()
        self.assertEqual(visit["energia_j"], "1.234")
        self.assertEqual(self.api.post(route, json=finalization, headers=headers).raise_for_status().json(), visit)
        self.assertIsNone(self.api.get("/api/rascunho", headers=headers).raise_for_status().json())
        history = self.api.get("/api/avaliacoes", headers=headers).raise_for_status().json()
        self.assertEqual(sum(record["avaliacao_id"] == visit["avaliacao_id"] for record in history), 1)
        other_history = self.api.get("/api/avaliacoes", headers=other).raise_for_status().json()
        self.assertNotIn(visit["avaliacao_id"], {record["avaliacao_id"] for record in other_history})

    def test_04_metrics(self):
        marker = "MARCADOR-ALTA-CARDINALIDADE"
        self.assertEqual(self.api.put(f"/api/pacientes/{marker}", json={}).status_code, 401)
        self.assertEqual(self.api.get(f"/{marker}", params={"token": marker}).status_code, 404)
        response = self.api.get("/metrics").raise_for_status()
        self.assertIn("text/plain", response.headers["content-type"])
        self.assertIn('route="/api/pacientes/{prontuario}",status="401"', response.text)
        self.assertIn('route="unmatched",status="404"', response.text)
        self.assertIn("ledherschel_http_request_duration_seconds_bucket", response.text)
        self.assertNotIn(marker, response.text)

    def test_05_prometheus_and_grafana(self):
        up = 'up{job="ledherschel-api"}'
        targets = self.prometheus.get("/api/v1/targets").raise_for_status().json()["data"]["activeTargets"]
        self.assertTrue(any(t["health"] == "up" and t["scrapeUrl"] == "http://api:8000/metrics" for t in targets))
        proxy = "/api/datasources/proxy/uid/prometheus/api/v1/query"
        status = self.grafana.get(proxy, params={"query": up}).raise_for_status().json()
        self.assertTrue(any(sample["value"][1] == "1" for sample in status["data"]["result"]))
        panels = self.grafana.get("/api/dashboards/uid/ledherschel-api").raise_for_status().json()["dashboard"]["panels"]
        self.assertEqual([p["id"] for p in panels], [1, 2, 3])
        for _ in range(14):
            self.api.get("/api/pacientes")
            query = panels[2]["targets"][0]["expr"].replace("$__rate_interval", "1m")
            sample = self.grafana.get(proxy, params={"query": query}).raise_for_status().json()["data"]["result"]
            if sample and float(sample[0]["value"][1]) > 0:
                break
            time.sleep(2)
        else:
            self.fail("O Grafana não recebeu amostras de latência nas janelas de coleta.")
        for panel in panels:
            for target in panel["targets"]:
                query = target["expr"].replace("$__rate_interval", "1m")
                result = self.grafana.get(proxy, params={"query": query}).raise_for_status().json()
                self.assertEqual(result["status"], "success")
                self.assertTrue(result["data"]["result"], panel["title"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
