from contextlib import asynccontextmanager

import psycopg
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse
from loguru import logger
from psycopg_pool import PoolTimeout

from . import assessments, auth, patients
from .database import Pool, create_pool
from .observability import ObserveRequests, configure_logging, metrics


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    logger.info("api_starting")
    app.state.signer = auth.create_signer()
    app.state.dummy_hash = auth.password_hasher.hash("credencial fictícia para verificação")
    pool = create_pool()
    app.state.pool = pool
    try:
        try:
            await pool.open(wait=True, timeout=15)
        except (PoolTimeout, psycopg.OperationalError) as exc:
            logger.bind(error_type=type(exc).__name__).error("database_startup_failure")
            raise RuntimeError("PostgreSQL indisponível durante a inicialização.") from None
        logger.info("api_started")
        yield
    finally:
        await pool.close()
        logger.info("api_stopped")


app = FastAPI(title="LedHerschel API", version="1.0.0", lifespan=lifespan)
app.add_middleware(ObserveRequests)
app.add_api_route("/metrics", metrics, methods=["GET"], tags=["Estado"], response_class=PlainTextResponse)
app.include_router(auth.router)
app.include_router(patients.router)
app.include_router(assessments.router)


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, exc: RequestValidationError):
    # Returning Pydantic's full error would disclose submitted values.
    return JSONResponse({"detail": "Verifique os campos enviados."}, status_code=422)


@app.exception_handler(psycopg.DataError)
async def invalid_database_input(request: Request, exc: psycopg.DataError):
    return JSONResponse({"detail": "Verifique os campos enviados."}, status_code=422)


@app.exception_handler(PoolTimeout)
@app.exception_handler(psycopg.OperationalError)
async def unavailable_database(request: Request, exc: Exception):
    route = getattr(request.scope.get("route"), "path", "unmatched")
    logger.bind(route=route, error_type=type(exc).__name__).error("database_unavailable")
    return JSONResponse({"detail": "Banco de dados temporariamente indisponível."}, status_code=503)


@app.get("/health", tags=["Estado"])
async def health(pool: Pool):
    async with pool.connection() as conn:
        await conn.execute("SELECT 1 FROM checklist_item LIMIT 1")
    return {"status": "ok"}
