import logging
import sys
from datetime import UTC, datetime
from time import perf_counter

import psycopg
from loguru import logger
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Counter, Histogram, generate_latest
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

registry = CollectorRegistry()
http_requests = Counter(
    "ledherschel_http_requests_total", "Respostas HTTP processadas pela API.",
    ["method", "route", "status"], registry=registry,
)
http_duration = Histogram(
    "ledherschel_http_request_duration_seconds", "Duração das requisições HTTP em segundos.",
    ["method", "route"], registry=registry,
)
HTTP_METHODS = frozenset({"GET", "HEAD", "POST", "PUT", "DELETE", "CONNECT", "OPTIONS", "TRACE", "PATCH"})
PROBES = frozenset({"/health", "/metrics"})


def configure_logging():
    logger.remove()
    logger.add(sys.stdout, serialize=True, diagnose=False, backtrace=False)
    # Connection diagnostics emitted by the driver may include connection settings.
    logging.getLogger("psycopg").setLevel(logging.CRITICAL)
    logging.getLogger("psycopg.pool").setLevel(logging.CRITICAL)


def metrics():
    return Response(generate_latest(registry), headers={"Content-Type": CONTENT_TYPE_LATEST})


class ObserveRequests:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        start = perf_counter()
        started_at = datetime.now(UTC).isoformat()
        status = 500
        started = False
        probe = scope["path"] in PROBES
        method = scope["method"] if scope["method"] in HTTP_METHODS else "OTHER"

        async def track_response(message: Message):
            nonlocal status, started
            if message["type"] == "http.response.start":
                status = message["status"]
                started = True
            await send(message)

        try:
            await self.app(scope, receive, track_response)
        except Exception as exc:
            event = "database_error" if isinstance(exc, psycopg.Error) else "unhandled_error"
            route = getattr(scope.get("route"), "path", "unmatched")
            logger.bind(method=method, route=route, error_type=type(exc).__name__).error(event)
            if started:
                raise RuntimeError("Falha após o início da resposta HTTP.") from None
            await JSONResponse({"detail": "Erro interno da API."}, status_code=500)(scope, receive, track_response)
        finally:
            duration = perf_counter() - start
            route = getattr(scope.get("route"), "path", "unmatched")
            if not probe:
                http_requests.labels(method, route, str(status)).inc()
                http_duration.labels(method, route).observe(duration)
            if not probe or status >= 400:
                level = "ERROR" if status >= 500 else "INFO"
                logger.bind(
                    method=method,
                    route=route,
                    status=status,
                    started_at=started_at,
                    duration_ms=round(duration * 1000, 3),
                ).log(level, "http_request")
