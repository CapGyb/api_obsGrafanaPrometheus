from fastapi import APIRouter, HTTPException
from psycopg import sql

from .auth import User
from .database import Pool
from .schemas import ChecklistItem, Draft, DraftInput, Finalization, Visit

router = APIRouter(prefix="/api", tags=["Avaliações"])
FIELDS = tuple(key for key in DraftInput.model_fields if key != "prontuario")
SELECT_DRAFT = sql.SQL("a.avaliacao_id, a.atualizado_em, p.prontuario, {} ").format(
    sql.SQL(", ").join(sql.Identifier("a", field) for field in FIELDS),
)
SELECT_VISITS = sql.SQL("""
    SELECT {}, COALESCE(r.registrado_em, a.criado_em) AS criado_em, u.nome AS autor,
        r.comprimento_onda_nm, r.energia_j, r.potencia_mw
    FROM avaliacao a JOIN paciente p USING (paciente_id) JOIN usuario u USING (usuario_id)
    LEFT JOIN registro_fotobiomodulacao r USING (avaliacao_id)
    WHERE a.usuario_id = %s AND a.status = 'registrado'
    AND p.tipo = 'caso_estudo' AND p.status = 'ativo' AND p.removido_em IS NULL
""").format(SELECT_DRAFT)
SELECT_LATEST_DRAFT = sql.SQL("""
    SELECT {} FROM avaliacao a JOIN paciente p USING (paciente_id)
    WHERE a.usuario_id = %s AND a.status = 'rascunho'
    AND p.tipo = 'caso_estudo' AND p.status = 'ativo' AND p.removido_em IS NULL
    ORDER BY a.atualizado_em DESC, a.avaliacao_id DESC LIMIT 1
""").format(SELECT_DRAFT)


@router.get("/rascunho", response_model=Draft | None)
async def get_draft(user: User, pool: Pool):
    async with pool.connection() as conn:
        return await (await conn.execute(SELECT_LATEST_DRAFT, (user,))).fetchone()


@router.put("/rascunho", response_model=Draft)
async def save_draft(payload: DraftInput, user: User, pool: Pool):
    async with pool.connection() as conn:
        # All writes to the user's draft take the same lock, including finalization.
        await conn.execute("SELECT 1 FROM usuario WHERE usuario_id = %s FOR UPDATE", (user,))
        patient = await (await conn.execute(
            """
            SELECT paciente_id FROM paciente WHERE prontuario = %s AND tipo = 'caso_estudo'
            AND status = 'ativo' AND removido_em IS NULL AND (criado_por IS NULL OR criado_por = %s)
            FOR SHARE
            """, (payload.prontuario, user),
        )).fetchone()
        if patient is None:
            raise HTTPException(404, "Paciente não encontrado.")

        draft = await (await conn.execute(SELECT_LATEST_DRAFT, (user,))).fetchone()
        values = {**payload.model_dump(mode="json"), "paciente_id": patient["paciente_id"], "usuario_id": user}
        columns = ("paciente_id", *FIELDS)
        if draft is None:
            keys = (*columns, "usuario_id")
            statement = sql.SQL("INSERT INTO avaliacao ({}) VALUES ({}) RETURNING *").format(
                sql.SQL(", ").join(map(sql.Identifier, keys)),
                sql.SQL(", ").join(map(sql.Placeholder, keys)),
            )
        else:
            values["avaliacao_id"] = draft["avaliacao_id"]
            statement = sql.SQL("UPDATE avaliacao SET {} WHERE avaliacao_id = %(avaliacao_id)s RETURNING *").format(
                sql.SQL(", ").join(sql.SQL("{} = {}").format(sql.Identifier(key), sql.Placeholder(key)) for key in columns),
            )
        result = await (await conn.execute(statement, values)).fetchone()
        return Draft(**payload.model_dump(), avaliacao_id=result["avaliacao_id"], atualizado_em=result["atualizado_em"])


@router.get("/checklist", response_model=list[ChecklistItem])
async def get_checklist(user: User, pool: Pool):
    async with pool.connection() as conn:
        return await (await conn.execute("SELECT checklist_item_id, descricao, ordem FROM checklist_item ORDER BY ordem")).fetchall()


@router.get("/avaliacoes", response_model=list[Visit])
async def get_visits(user: User, pool: Pool):
    async with pool.connection() as conn:
        return await (await conn.execute(
            SELECT_VISITS + sql.SQL(" ORDER BY criado_em DESC, a.avaliacao_id DESC"), (user,),
        )).fetchall()


@router.post("/avaliacoes/{avaliacao_id}/finalizacao", response_model=Visit)
async def finalize(avaliacao_id: int, payload: Finalization, user: User, pool: Pool):
    if not payload.ciente_demonstracao:
        raise HTTPException(422, "Confirme a revisão da demonstração.")
    async with pool.connection() as conn:
        await conn.execute("SELECT 1 FROM usuario WHERE usuario_id = %s FOR UPDATE", (user,))
        draft = await (await conn.execute(
            """
            SELECT a.* FROM avaliacao a JOIN paciente p USING (paciente_id)
            WHERE a.avaliacao_id = %s AND a.usuario_id = %s AND p.tipo = 'caso_estudo'
            AND p.status = 'ativo' AND p.removido_em IS NULL FOR UPDATE OF a FOR SHARE OF p
            """, (avaliacao_id, user),
        )).fetchone()
        if draft is None:
            raise HTTPException(404, "Avaliação não encontrada.")
        if draft["status"] == "registrado":
            visit = await (await conn.execute(SELECT_VISITS + sql.SQL(" AND a.avaliacao_id = %s"), (user, avaliacao_id))).fetchone()
            if visit is not None:
                return visit
            raise HTTPException(409, "A avaliação já foi registrada.")
        if draft["atualizado_em"] != payload.atualizado_em:
            raise HTTPException(409, "O rascunho foi atualizado. Recarregue a avaliação.")
        if not (draft["queixa_principal"] or "").strip() or draft["regiao"] is None:
            raise HTTPException(422, "Informe a queixa principal e a região avaliada.")

        items = await (await conn.execute("SELECT checklist_item_id FROM checklist_item FOR SHARE")).fetchall()
        expected = {item["checklist_item_id"] for item in items}
        if set(payload.checklist) != expected or len(payload.checklist) != len(expected):
            raise HTTPException(422, "Confirme todos os itens do checklist.")
        await conn.execute(
            """
            INSERT INTO avaliacao_checklist (avaliacao_id, checklist_item_id, conferido, conferido_em)
            SELECT %s, checklist_item_id, true, now() FROM checklist_item WHERE checklist_item_id = ANY(%s)
            ON CONFLICT (avaliacao_id, checklist_item_id) DO UPDATE SET conferido = true, conferido_em = now()
            """, (avaliacao_id, payload.checklist),
        )
        await conn.execute(
            """
            INSERT INTO registro_fotobiomodulacao
                (avaliacao_id, paciente_id, usuario_id, recurso, comprimento_onda_nm, energia_j, potencia_mw,
                 ciente_demonstracao)
            VALUES (%s, %s, %s, %s, %s, %s, %s, true)
            """, (avaliacao_id, draft["paciente_id"], user, draft["recurso"], payload.comprimento_onda_nm,
                   payload.energia_j, payload.potencia_mw),
        )
        await conn.execute("UPDATE avaliacao SET status = 'registrado' WHERE avaliacao_id = %s", (avaliacao_id,))
        return await (await conn.execute(SELECT_VISITS + sql.SQL(" AND a.avaliacao_id = %s"), (user, avaliacao_id))).fetchone()
