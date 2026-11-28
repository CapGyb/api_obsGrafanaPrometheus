# api_obsGrafanaPrometheus

API LedHerschel em FastAPI com PostgreSQL para persistência, Prometheus para coleta de métricas e Grafana com um painel provisionado.

## Executar localmente

Com o Docker e o plugin Compose, execute a partir da raiz deste repositório.

```sh
cd herschelapi
cp .env.example .env
```

Preencha `POSTGRES_PASSWORD`, `API_SESSION_SECRET` e `GRAFANA_ADMIN_PASSWORD` no arquivo `.env`. Use valores diferentes para cada campo. O comando `openssl rand -hex 32` gera um valor válido para a chave de sessão.

```sh
ledherschel() {
  docker compose --env-file .env \
    -f compose.postgres.yaml -f compose.api.yaml \
    -f compose.observability.yaml "$@"
}

ledherschel config --quiet
ledherschel up -d --build --wait
ledherschel ps
```

Cadastre uma conta de teste para acessar os endpoints autenticados. O comando pede a senha no terminal.

```sh
ledherschel exec api python -m app.accounts \
  --nome "Conta fictícia" --email pessoa@ficticio.invalid
```

| Serviço | Endereço padrão |
| --- | --- |
| Swagger | <http://localhost:8000/docs> |
| Saúde da API | <http://localhost:8000/health> |
| Métricas | <http://localhost:8000/metrics> |
| Targets do Prometheus | <http://localhost:9090/targets> |
| Dashboard do Grafana | <http://localhost:3000/d/ledherschel-api> |

Use `ledherschel logs -f api` para acompanhar os logs e `ledherschel down` para parar os serviços. O PostgreSQL inicializa um volume novo com `database/init.sql`.

## Testes

Com a pilha em execução, cadastre duas contas fictícias e exporte suas credenciais em `TEST_EMAIL`, `TEST_PASSWORD`, `TEST_OTHER_EMAIL` e `TEST_OTHER_PASSWORD`. Exporte também `GRAFANA_ADMIN_PASSWORD` e, se tiver alterado o usuário padrão, `GRAFANA_ADMIN_USER`.

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -r tests/requirements.txt
python tests/functional.py
```

O teste de carga usa a primeira conta e envia tráfego à API local.

```sh
locust -f tests/locustfile.py --headless --host "http://127.0.0.1:${API_PORT:-8000}" \
  -u 5 -r 5 --run-time 30s
```
