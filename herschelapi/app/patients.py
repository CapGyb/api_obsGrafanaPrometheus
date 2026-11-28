from fastapi import APIRouter, HTTPException

from .auth import User
from .database import Pool
from .schemas import Patient, PatientInput

router = APIRouter(prefix="/api/pacientes", tags=["Pacientes"])


@router.get("", response_model=list[Patient])
async def list_patients(user: User, pool: Pool):
    async with pool.connection() as conn:
        return await (await conn.execute(
            """
            SELECT prontuario, nome, idade, diagnostico, objetivos, criado_por IS NOT NULL AS editavel
            FROM paciente WHERE tipo = 'caso_estudo' AND status = 'ativo' AND removido_em IS NULL
            AND (criado_por IS NULL OR criado_por = %s)
            ORDER BY nome, prontuario
            """, (user,),
        )).fetchall()


@router.post("", status_code=201, response_model=Patient)
async def create_patient(payload: PatientInput, user: User, pool: Pool):
    async with pool.connection() as conn:
        return await (await conn.execute(
            """
            INSERT INTO paciente (nome, idade, diagnostico, objetivos, criado_por)
            VALUES (%(nome)s, %(idade)s, %(diagnostico)s, %(objetivos)s, %(user)s)
            RETURNING prontuario, nome, idade, diagnostico, objetivos, true AS editavel
            """, {**payload.model_dump(), "user": user},
        )).fetchone()


@router.put("/{prontuario}", response_model=Patient)
async def update_patient(prontuario: str, payload: PatientInput, user: User, pool: Pool):
    async with pool.connection() as conn:
        patient = await (await conn.execute(
            """
            UPDATE paciente SET nome = %(nome)s, idade = %(idade)s, diagnostico = %(diagnostico)s,
                objetivos = %(objetivos)s
            WHERE prontuario = %(prontuario)s AND criado_por = %(user)s AND tipo = 'caso_estudo'
            AND status = 'ativo' AND removido_em IS NULL
            RETURNING prontuario, nome, idade, diagnostico, objetivos, true AS editavel
            """, {**payload.model_dump(), "user": user, "prontuario": prontuario},
        )).fetchone()
    if patient is None:
        raise HTTPException(404, "Paciente editável não encontrado.")
    return patient
