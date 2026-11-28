import os

from locust import HttpUser, between, task
from locust.exception import StopUser


class CaseStudyReader(HttpUser):
    wait_time = between(0.2, 0.7)

    def on_start(self):
        credentials = {"email": os.environ["TEST_EMAIL"], "senha": os.environ["TEST_PASSWORD"]}
        token = None
        with self.client.post("/api/sessao", json=credentials, catch_response=True) as response:
            if response.status_code == 200:
                try:
                    token = response.json()["token"]
                except (ValueError, KeyError):
                    pass
            if not token:
                response.failure("Não foi possível iniciar a sessão fictícia.")
        if not token:
            raise StopUser()
        self.client.headers["Authorization"] = "Bearer " + token

    @task(4)
    def list_patients(self):
        self.client.get("/api/pacientes")

    @task(3)
    def list_evaluations(self):
        self.client.get("/api/avaliacoes")

    @task(2)
    def get_draft(self):
        self.client.get("/api/rascunho")

    @task(1)
    def list_checklist(self):
        self.client.get("/api/checklist")
