-- =====================================================================
-- LedHerschel - Esquema do banco e consultas SQL (PostgreSQL)
-- =====================================================================

-- ========== TIPOS ==========
CREATE TYPE tipo_paciente       AS ENUM ('real', 'caso_estudo');
CREATE TYPE status_paciente     AS ENUM ('ativo', 'arquivado');
CREATE TYPE recurso_terapeutico AS ENUM ('laser', 'led');
CREATE TYPE regiao_avaliada     AS ENUM (
  'cabeca_pescoco', 'ombro', 'braco_antebraco', 'mao_punho',
  'tronco_coluna', 'quadril', 'joelho', 'perna', 'pe_tornozelo', 'outra'
);
CREATE TYPE status_avaliacao    AS ENUM ('rascunho', 'registrado');

-- ========== FUNCAO: atualizado_em automatico ==========
CREATE OR REPLACE FUNCTION set_atualizado_em()
RETURNS TRIGGER AS $$
BEGIN
  NEW.atualizado_em = now();
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- ========== USUARIO ==========
CREATE TABLE usuario (
  usuario_id    BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  nome          VARCHAR(120) NOT NULL,
  email         VARCHAR(254) NOT NULL,
  senha_hash    VARCHAR(255) NOT NULL,   -- hash (argon2/bcrypt); regra de 8 a 256 chars validada na API
  criado_em     TIMESTAMPTZ  NOT NULL DEFAULT now(),
  atualizado_em TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX ux_usuario_email ON usuario (lower(email));

CREATE TRIGGER trg_usuario_atualizado
  BEFORE UPDATE ON usuario
  FOR EACH ROW EXECUTE FUNCTION set_atualizado_em();

-- ========== PACIENTE ==========
CREATE SEQUENCE seq_prontuario;

CREATE TABLE paciente (
  paciente_id   BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  prontuario    VARCHAR(20)  NOT NULL UNIQUE
                DEFAULT ('PAC-' || lpad(nextval('seq_prontuario')::text, 6, '0')),
  tipo          tipo_paciente   NOT NULL DEFAULT 'caso_estudo',
  status        status_paciente NOT NULL DEFAULT 'ativo',
  nome          VARCHAR(120) NOT NULL,
  idade         SMALLINT CHECK (idade BETWEEN 0 AND 130),
  diagnostico   TEXT,
  objetivos     TEXT,
  criado_por    BIGINT REFERENCES usuario(usuario_id) ON DELETE SET NULL, -- NULL = caso do sistema
  criado_em     TIMESTAMPTZ NOT NULL DEFAULT now(),
  atualizado_em TIMESTAMPTZ NOT NULL DEFAULT now(),
  removido_em   TIMESTAMPTZ,                                             -- remocao logica
  CONSTRAINT chk_paciente_removido CHECK (
    removido_em IS NULL OR status = 'arquivado'
  )
);
CREATE INDEX ix_paciente_nome       ON paciente (lower(nome));
CREATE INDEX ix_paciente_status     ON paciente (status) WHERE removido_em IS NULL;
CREATE INDEX ix_paciente_criado_por ON paciente (criado_por);

CREATE TRIGGER trg_paciente_atualizado
  BEFORE UPDATE ON paciente
  FOR EACH ROW EXECUTE FUNCTION set_atualizado_em();

-- ========== AVALIACAO ==========
CREATE TABLE avaliacao (
  avaliacao_id  BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  paciente_id   BIGINT NOT NULL REFERENCES paciente(paciente_id) ON DELETE CASCADE,
  usuario_id    BIGINT NOT NULL REFERENCES usuario(usuario_id) ON DELETE RESTRICT,
  status        status_avaliacao NOT NULL DEFAULT 'rascunho',

  -- Etapa 1: Historico
  recurso                       recurso_terapeutico NOT NULL,
  queixa_principal              TEXT,
  historico_saude_habitos       TEXT,
  inicio_caracteristicas_queixa TEXT,

  -- Etapa 2: Exame e dor
  regiao            regiao_avaliada,
  intensidade_dor   SMALLINT CHECK (intensidade_dor BETWEEN 0 AND 10),
  exame_fisico      TEXT,
  fc_bpm            SMALLINT CHECK (fc_bpm > 0 AND fc_bpm <= 300),
  pa_sistolica      SMALLINT CHECK (pa_sistolica > 0 AND pa_sistolica <= 350),
  pa_diastolica     SMALLINT CHECK (pa_diastolica > 0 AND pa_diastolica <= 250),
  spo2_pct          SMALLINT CHECK (spo2_pct BETWEEN 0 AND 100),
  fr_irpm           SMALLINT CHECK (fr_irpm > 0 AND fr_irpm <= 120),

  -- Etapa 3: Plano
  avaliacao_funcional_objetivos TEXT,
  plano_acompanhamento          TEXT,

  criado_em     TIMESTAMPTZ NOT NULL DEFAULT now(),
  atualizado_em TIMESTAMPTZ NOT NULL DEFAULT now(),

  -- Exige campos minimos apenas ao finalizar o registro (permite salvar rascunho incompleto)
  CONSTRAINT chk_avaliacao_registrada CHECK (
    status = 'rascunho'
    OR (
      queixa_principal IS NOT NULL
      AND length(trim(queixa_principal)) > 0
      AND regiao IS NOT NULL
    )
  )
);
CREATE INDEX ix_avaliacao_paciente ON avaliacao (paciente_id, criado_em DESC);
CREATE INDEX ix_avaliacao_usuario  ON avaliacao (usuario_id, criado_em DESC);

CREATE TRIGGER trg_avaliacao_atualizado
  BEFORE UPDATE ON avaliacao
  FOR EACH ROW EXECUTE FUNCTION set_atualizado_em();

-- ========== CHECKLIST ==========
CREATE TABLE checklist_item (
  checklist_item_id SMALLINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  descricao         VARCHAR(200) NOT NULL UNIQUE,
  ordem             SMALLINT     NOT NULL UNIQUE
);

CREATE TABLE avaliacao_checklist (
  avaliacao_id      BIGINT   NOT NULL REFERENCES avaliacao(avaliacao_id) ON DELETE CASCADE,
  checklist_item_id SMALLINT NOT NULL REFERENCES checklist_item(checklist_item_id),
  conferido         BOOLEAN  NOT NULL DEFAULT false,
  conferido_em      TIMESTAMPTZ,
  PRIMARY KEY (avaliacao_id, checklist_item_id)
);

-- ========== REGISTRO DE FOTOBIOMODULACAO (avaliacao ou sessao avulsa) ==========
CREATE TABLE registro_fotobiomodulacao (
  registro_id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  avaliacao_id         BIGINT UNIQUE REFERENCES avaliacao(avaliacao_id) ON DELETE CASCADE, -- NULL se sessao avulsa
  paciente_id          BIGINT NOT NULL REFERENCES paciente(paciente_id) ON DELETE CASCADE,
  usuario_id           BIGINT NOT NULL REFERENCES usuario(usuario_id) ON DELETE RESTRICT,
  recurso              recurso_terapeutico NOT NULL,
  comprimento_onda_nm  NUMERIC(7,2)  CHECK (comprimento_onda_nm > 0),
  energia_j            NUMERIC(10,3) CHECK (energia_j >= 0),
  potencia_mw          NUMERIC(10,2) CHECK (potencia_mw >= 0),
  ciente_demonstracao  BOOLEAN NOT NULL DEFAULT false,
  registrado_em        TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_registro_fbm_paciente ON registro_fotobiomodulacao (paciente_id, registrado_em DESC);

-- ========== DADOS DE REFERENCIA (obrigatorios) ==========
INSERT INTO checklist_item (descricao, ordem) VALUES
  ('Contraindicações e precauções verificadas com o material de referência', 1),
  ('Proteção ocular adequada ao recurso conferida', 2),
  ('Área de aplicação verificada', 3),
  ('Integridade do aparelho verificada', 4),
  ('Configuração e instruções do fabricante conferidas', 5);


-- =====================================================================
-- CONSULTAS E OPERACOES CRUD (EXEMPLOS PARA A APLICACAO)
-- =====================================================================

/*
-- A. Consultar paciente (por nome ou prontuario)
SELECT
  paciente_id,
  prontuario,
  tipo,
  status,
  nome,
  idade,
  diagnostico,
  objetivos,
  criado_em
FROM paciente
WHERE removido_em IS NULL
  AND status = 'ativo'
  AND (criado_por IS NULL OR criado_por = :usuario_id)
  AND (
    lower(nome) LIKE '%' || lower(:termo) || '%'
    OR lower(prontuario) LIKE '%' || lower(:termo) || '%'
  )
ORDER BY nome ASC;

-- B. Ciclo de vida do paciente (#Criar, #Modificar, #Arquivar, #Remover)
INSERT INTO paciente (tipo, nome, idade, diagnostico, objetivos, criado_por)
VALUES ('caso_estudo', :nome, :idade, :diagnostico, :objetivos, :usuario_id)
RETURNING paciente_id, prontuario;

UPDATE paciente
SET
  nome        = :nome,
  idade       = :idade,
  diagnostico = :diagnostico,
  objetivos   = :objetivos
WHERE paciente_id = :paciente_id
  AND criado_por = :usuario_id
  AND removido_em IS NULL;

UPDATE paciente
SET status = 'arquivado'
WHERE paciente_id = :paciente_id
  AND criado_por = :usuario_id
  AND removido_em IS NULL;

UPDATE paciente
SET
  status      = 'arquivado',
  removido_em = now()
WHERE paciente_id = :paciente_id
  AND criado_por = :usuario_id;

-- C. Criar avaliacao e inicializar os 5 itens do checklist
INSERT INTO avaliacao (
  paciente_id,
  usuario_id,
  status,
  recurso,
  queixa_principal,
  historico_saude_habitos,
  inicio_caracteristicas_queixa
)
VALUES (
  :paciente_id,
  :usuario_id,
  'rascunho',
  :recurso,
  :queixa_principal,
  :historico_saude_habitos,
  :inicio_caracteristicas_queixa
)
RETURNING avaliacao_id;

INSERT INTO avaliacao_checklist (avaliacao_id, checklist_item_id, conferido)
SELECT :avaliacao_id, checklist_item_id, false
FROM checklist_item
ORDER BY ordem;

-- D. Atualizar rascunho (Etapas 2 e 3) e marcar itens do checklist
UPDATE avaliacao
SET
  regiao                        = :regiao,
  intensidade_dor               = :intensidade_dor,
  exame_fisico                  = :exame_fisico,
  fc_bpm                        = :fc_bpm,
  pa_sistolica                  = :pa_sistolica,
  pa_diastolica                 = :pa_diastolica,
  spo2_pct                      = :spo2_pct,
  fr_irpm                       = :fr_irpm,
  avaliacao_funcional_objetivos = :avaliacao_funcional_objetivos,
  plano_acompanhamento          = :plano_acompanhamento
WHERE avaliacao_id = :avaliacao_id
  AND usuario_id = :usuario_id;

UPDATE avaliacao_checklist
SET
  conferido    = :conferido,
  conferido_em = CASE WHEN :conferido THEN now() ELSE NULL END
WHERE avaliacao_id = :avaliacao_id
  AND checklist_item_id = :checklist_item_id;

-- E. Finalizar registro da avaliacao + parametros de fotobiomodulacao
UPDATE avaliacao a
SET status = 'registrado'
WHERE a.avaliacao_id = :avaliacao_id
  AND a.usuario_id = :usuario_id
  AND (
    SELECT COUNT(*)
    FROM avaliacao_checklist ac
    WHERE ac.avaliacao_id = a.avaliacao_id
      AND ac.conferido = true
  ) = 5;

INSERT INTO registro_fotobiomodulacao (
  avaliacao_id,
  paciente_id,
  usuario_id,
  recurso,
  comprimento_onda_nm,
  energia_j,
  potencia_mw,
  ciente_demonstracao
)
VALUES (
  :avaliacao_id,
  :paciente_id,
  :usuario_id,
  :recurso,
  :comprimento_onda_nm,
  :energia_j,
  :potencia_mw,
  true
);

-- F. Ultimas avaliacoes (Dashboard) e Historico de Atendimento do paciente
SELECT
  a.avaliacao_id,
  a.status,
  a.recurso,
  a.queixa_principal,
  a.regiao,
  a.intensidade_dor,
  a.criado_em,
  p.paciente_id,
  p.prontuario,
  p.nome AS paciente_nome
FROM avaliacao a
JOIN paciente p ON p.paciente_id = a.paciente_id
WHERE a.usuario_id = :usuario_id
  AND p.removido_em IS NULL
ORDER BY a.criado_em DESC
LIMIT 10;

SELECT *
FROM (
  SELECT
    'AVALIACAO' AS origem,
    a.avaliacao_id AS id_registro,
    a.status::text AS status,
    a.recurso,
    a.queixa_principal AS descricao,
    a.regiao,
    a.intensidade_dor,
    r.comprimento_onda_nm,
    r.energia_j,
    r.potencia_mw,
    a.criado_em AS data_atendimento
  FROM avaliacao a
  LEFT JOIN registro_fotobiomodulacao r ON r.avaliacao_id = a.avaliacao_id
  WHERE a.paciente_id = :paciente_id

  UNION ALL

  SELECT
    'SESSAO_AVULSA' AS origem,
    r.registro_id AS id_registro,
    'registrado' AS status,
    r.recurso,
    'Sessão avulsa de fotobiomodulação' AS descricao,
    NULL::regiao_avaliada AS regiao,
    NULL::smallint AS intensidade_dor,
    r.comprimento_onda_nm,
    r.energia_j,
    r.potencia_mw,
    r.registrado_em AS data_atendimento
  FROM registro_fotobiomodulacao r
  WHERE r.paciente_id = :paciente_id
    AND r.avaliacao_id IS NULL
) historico
ORDER BY data_atendimento DESC;
*/