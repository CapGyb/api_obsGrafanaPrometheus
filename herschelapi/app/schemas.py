from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Credentials(Payload):
    model_config = ConfigDict(str_strip_whitespace=False)
    email: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=254)]
    senha: str = Field(min_length=8, max_length=256)


class Session(BaseModel):
    token: str
    nome: str


class PatientInput(Payload):
    nome: str = Field(min_length=2, max_length=120)
    idade: int | None = Field(default=None, ge=0, le=130)
    diagnostico: str | None = Field(default=None, max_length=5000)
    objetivos: str | None = Field(default=None, max_length=5000)


class Patient(PatientInput):
    prontuario: str
    editavel: bool


class Resource(StrEnum):
    LASER = "laser"
    LED = "led"


class Region(StrEnum):
    HEAD_NECK = "cabeca_pescoco"
    SHOULDER = "ombro"
    ARM = "braco_antebraco"
    HAND = "mao_punho"
    TORSO = "tronco_coluna"
    HIP = "quadril"
    KNEE = "joelho"
    LEG = "perna"
    FOOT = "pe_tornozelo"
    OTHER = "outra"


class DraftInput(Payload):
    prontuario: str = Field(min_length=1, max_length=20)
    recurso: Resource
    queixa_principal: str | None = Field(default=None, max_length=3000)
    historico_saude_habitos: str | None = Field(default=None, max_length=5000)
    inicio_caracteristicas_queixa: str | None = Field(default=None, max_length=400)
    regiao: Region | None = None
    intensidade_dor: int | None = Field(default=None, ge=0, le=10)
    exame_fisico: str | None = Field(default=None, max_length=5000)
    fc_bpm: int | None = Field(default=None, ge=1, le=300)
    pa_sistolica: int | None = Field(default=None, ge=1, le=350)
    pa_diastolica: int | None = Field(default=None, ge=1, le=250)
    spo2_pct: int | None = Field(default=None, ge=0, le=100)
    fr_irpm: int | None = Field(default=None, ge=1, le=120)
    avaliacao_funcional_objetivos: str | None = Field(default=None, max_length=5000)
    plano_acompanhamento: str | None = Field(default=None, max_length=5000)


class Draft(DraftInput):
    avaliacao_id: int
    atualizado_em: datetime


class ChecklistItem(BaseModel):
    checklist_item_id: int
    descricao: str
    ordem: int


class Finalization(Payload):
    atualizado_em: datetime
    checklist: list[int] = Field(min_length=1, max_length=100)
    ciente_demonstracao: bool
    comprimento_onda_nm: Decimal | None = Field(default=None, gt=0, max_digits=7, decimal_places=2)
    energia_j: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=3)
    potencia_mw: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=2)


class Visit(Draft):
    criado_em: datetime
    autor: str
    comprimento_onda_nm: Decimal | None
    energia_j: Decimal | None
    potencia_mw: Decimal | None
