import os
from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from itsdangerous import BadData, URLSafeTimedSerializer
from starlette.concurrency import run_in_threadpool

from .database import Pool
from .schemas import Credentials, Session

router = APIRouter(prefix="/api", tags=["Sessão"])
password_hasher = PasswordHasher()
bearer = HTTPBearer(auto_error=False)


def create_signer():
    secret = os.environ.get("API_SESSION_SECRET", "")
    if len(secret) < 32:
        raise RuntimeError("Configure API_SESSION_SECRET com pelo menos 32 caracteres.")
    return URLSafeTimedSerializer(secret, salt="ledherschel-session")


def unauthorized():
    return HTTPException(401, "Credenciais inválidas ou sessão expirada.", headers={"WWW-Authenticate": "Bearer"})


async def current_user(
    request: Request,
    pool: Pool,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> int:
    if credentials is None:
        raise unauthorized()
    try:
        user_id = request.app.state.signer.loads(credentials.credentials, max_age=8 * 3600)
    except BadData:
        raise unauthorized() from None
    async with pool.connection() as conn:
        user = await (await conn.execute("SELECT 1 FROM usuario WHERE usuario_id = %s", (user_id,))).fetchone()
    if user is None:
        raise unauthorized()
    return user_id


User = Annotated[int, Depends(current_user)]


@router.post("/sessao", response_model=Session)
async def login(payload: Credentials, request: Request, pool: Pool):
    async with pool.connection() as conn:
        user = await (await conn.execute(
            "SELECT usuario_id, nome, senha_hash FROM usuario WHERE lower(email) = lower(%s)",
            (payload.email,),
        )).fetchone()
    password_hash = user["senha_hash"] if user else request.app.state.dummy_hash
    try:
        await run_in_threadpool(password_hasher.verify, password_hash, payload.senha)
    except (InvalidHashError, VerificationError):
        raise unauthorized() from None
    if user is None:
        raise unauthorized()
    return {"token": request.app.state.signer.dumps(user["usuario_id"]), "nome": user["nome"]}
