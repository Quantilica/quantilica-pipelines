-- DDL do registro dos conjuntos publicados (schema `publicacao`): conjunto, medida,
-- entidade e carga. Referência versionada ao lado de `publicacao_ddl.py`, que cria as
-- tabelas de dados; a origem são as migrações `p137_publicacao.py`, `p147_tabelas_de_revisao.py`
-- (tabelas de revisão, só a parte do schema `publicacao`) e `p169_conjuntos_publicados_administraveis.py`
-- (campos do administrador, histórico e fontes com adapter) do portal, sem os GRANT, que dependem
-- de variável de ambiente. Um teste do portal falha se este arquivo divergir das migrações.
-- Idempotente. Não edite à mão: veja o teste do portal para regravar.

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_namespace WHERE nspname = 'publicacao') THEN
        IF has_database_privilege(current_user, current_database(), 'CREATE') THEN
            CREATE SCHEMA publicacao;
        ELSE
            RAISE EXCEPTION
                'schema publicacao ausente e o papel % nao pode cria-lo: rode antes, como dono do banco: CREATE SCHEMA IF NOT EXISTS publicacao AUTHORIZATION %;',
                current_user, current_user;
        END IF;
    END IF;
END $$;

CREATE TABLE IF NOT EXISTS publicacao.conjunto (
    id text PRIMARY KEY,
    fonte text NOT NULL,
    slug text NOT NULL,
    schema_versao integer NOT NULL,
    estado text NOT NULL DEFAULT 'rascunho',
    titulo text NOT NULL,
    titulo_curto text NOT NULL DEFAULT '',
    descricao text NOT NULL DEFAULT '',
    catalogo_dataset_id text,
    declaracao jsonb NOT NULL,
    atualizado_em timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ck_publicacao_conjunto_estado
        CHECK (estado IN ('rascunho', 'publicado', 'aposentado')),
    CONSTRAINT ck_publicacao_conjunto_id CHECK (id = fonte || '/' || slug),
    CONSTRAINT uq_publicacao_conjunto_fonte_slug UNIQUE (fonte, slug)
);

CREATE TABLE IF NOT EXISTS publicacao.medida (
    conjunto_id text NOT NULL
        REFERENCES publicacao.conjunto (id) ON DELETE CASCADE,
    medida_id text NOT NULL,
    ordem integer NOT NULL DEFAULT 0,
    rotulo text NOT NULL,
    descricao text NOT NULL DEFAULT '',
    unidade text NOT NULL DEFAULT '',
    tipo text NOT NULL,
    aditiva boolean NOT NULL DEFAULT false,
    conjunto_titulo text NOT NULL DEFAULT '',
    busca tsvector GENERATED ALWAYS AS (
        to_tsvector(
            'portuguese',
            coalesce(conjunto_titulo, '') || ' ' || coalesce(rotulo, '') || ' '
            || coalesce(descricao, '') || ' ' || coalesce(unidade, '')
        )
    ) STORED,
    PRIMARY KEY (conjunto_id, medida_id),
    CONSTRAINT ck_publicacao_medida_tipo
        CHECK (tipo IN ('bigint', 'double', 'numeric'))
);

CREATE INDEX IF NOT EXISTS ix_publicacao_medida_busca ON publicacao.medida USING gin (busca);

CREATE TABLE IF NOT EXISTS publicacao.entidade (
    tipo text NOT NULL,
    chave text NOT NULL,
    rotulo text NOT NULL DEFAULT '',
    atributos jsonb NOT NULL DEFAULT '{}'::jsonb,
    PRIMARY KEY (tipo, chave)
);

CREATE TABLE IF NOT EXISTS publicacao.carga (
    conjunto_id text NOT NULL
        REFERENCES publicacao.conjunto (id) ON DELETE CASCADE,
    nivel text NOT NULL,
    assinatura text NOT NULL DEFAULT '',
    linhas integer NOT NULL DEFAULT 0,
    periodo_min text,
    periodo_max text,
    carregado_em timestamptz NOT NULL DEFAULT now(),
    detalhes jsonb NOT NULL DEFAULT '{}'::jsonb,
    PRIMARY KEY (conjunto_id, nivel)
);

CREATE TABLE IF NOT EXISTS publicacao.revisao (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    conjunto_id text NOT NULL
        REFERENCES publicacao.conjunto (id) ON DELETE CASCADE,
    nivel text NOT NULL,
    entidade text NOT NULL,
    periodo date NOT NULL,
    dims jsonb NOT NULL DEFAULT '{}'::jsonb,
    medida_id text NOT NULL,
    tipo char(1) NOT NULL,
    valor_anterior numeric,
    valor_novo numeric,
    registrado_em timestamptz NOT NULL DEFAULT now(),
    carga_assinatura text,
    CONSTRAINT ck_publicacao_revisao_tipo CHECK (tipo IN ('I', 'U', 'D')),
    CONSTRAINT ck_publicacao_revisao_coerencia CHECK ((tipo <> 'I' OR valor_anterior IS NULL) AND (tipo <> 'D' OR valor_novo IS NULL))
);

CREATE INDEX IF NOT EXISTS ix_publicacao_revisao_chave
    ON publicacao.revisao (conjunto_id, nivel, entidade, periodo, medida_id, registrado_em);

CREATE INDEX IF NOT EXISTS ix_publicacao_revisao_registrado_brin
    ON publicacao.revisao USING brin (registrado_em);

CREATE TABLE IF NOT EXISTS publicacao.revisao_quebra (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    conjunto_id text NOT NULL
        REFERENCES publicacao.conjunto (id) ON DELETE CASCADE,
    nivel text NOT NULL,
    registrado_em timestamptz NOT NULL DEFAULT now(),
    motivo text NOT NULL,
    detalhes jsonb NOT NULL DEFAULT '{}'::jsonb,
    CONSTRAINT ck_publicacao_revisao_quebra_motivo
        CHECK (motivo IN ('estrutura', 'teto', 'primeira_carga'))
);

CREATE INDEX IF NOT EXISTS ix_publicacao_revisao_quebra_conjunto_nivel
    ON publicacao.revisao_quebra (conjunto_id, nivel, registrado_em);

DO $$
BEGIN
    IF to_regclass('publicacao.carga') IS NOT NULL
       AND NOT EXISTS (
        SELECT 1 FROM pg_attribute a
        JOIN pg_class c ON c.oid = a.attrelid
        JOIN pg_namespace ns ON ns.oid = c.relnamespace
        WHERE ns.nspname = 'publicacao' AND c.relname = 'carga'
          AND a.attname = 'revisoes_desde' AND NOT a.attisdropped
    ) THEN
        ALTER TABLE publicacao.carga ADD COLUMN revisoes_desde timestamptz;
    END IF;
END $$;

DO $$
BEGIN
    IF to_regclass('publicacao.conjunto') IS NOT NULL
       AND NOT EXISTS (
        SELECT 1 FROM pg_attribute a
        JOIN pg_class c ON c.oid = a.attrelid
        JOIN pg_namespace ns ON ns.oid = c.relnamespace
        WHERE ns.nspname = 'publicacao' AND c.relname = 'conjunto'
          AND a.attname = 'versao' AND NOT a.attisdropped
    ) THEN
        ALTER TABLE publicacao.conjunto ADD COLUMN versao integer NOT NULL DEFAULT 1;
    END IF;
END $$;

DO $$
BEGIN
    IF to_regclass('publicacao.conjunto') IS NOT NULL
       AND NOT EXISTS (
        SELECT 1 FROM pg_attribute a
        JOIN pg_class c ON c.oid = a.attrelid
        JOIN pg_namespace ns ON ns.oid = c.relnamespace
        WHERE ns.nspname = 'publicacao' AND c.relname = 'conjunto'
          AND a.attname = 'campos_editados' AND NOT a.attisdropped
    ) THEN
        ALTER TABLE publicacao.conjunto ADD COLUMN campos_editados jsonb NOT NULL DEFAULT '[]'::jsonb;
    END IF;
END $$;

DO $$
BEGIN
    IF to_regclass('publicacao.conjunto') IS NOT NULL
       AND NOT EXISTS (
        SELECT 1 FROM pg_attribute a
        JOIN pg_class c ON c.oid = a.attrelid
        JOIN pg_namespace ns ON ns.oid = c.relnamespace
        WHERE ns.nspname = 'publicacao' AND c.relname = 'conjunto'
          AND a.attname = 'semente' AND NOT a.attisdropped
    ) THEN
        ALTER TABLE publicacao.conjunto ADD COLUMN semente jsonb NOT NULL DEFAULT '{}'::jsonb;
    END IF;
END $$;

DO $$
BEGIN
    IF to_regclass('publicacao.conjunto') IS NOT NULL
       AND NOT EXISTS (
        SELECT 1 FROM pg_attribute a
        JOIN pg_class c ON c.oid = a.attrelid
        JOIN pg_namespace ns ON ns.oid = c.relnamespace
        WHERE ns.nspname = 'publicacao' AND c.relname = 'conjunto'
          AND a.attname = 'correcoes' AND NOT a.attisdropped
    ) THEN
        ALTER TABLE publicacao.conjunto ADD COLUMN correcoes jsonb;
    END IF;
END $$;

DO $$
BEGIN
    IF to_regclass('publicacao.conjunto') IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM pg_constraint c
        JOIN pg_class ct ON ct.oid = c.conrelid
        JOIN pg_namespace n ON n.oid = ct.relnamespace
        WHERE c.conname = 'ck_publicacao_conjunto_campos_editados' AND n.nspname = 'publicacao'
          AND ct.relname = 'conjunto'
    ) THEN
        EXECUTE 'ALTER TABLE publicacao.conjunto ADD CONSTRAINT ck_publicacao_conjunto_campos_editados CHECK (jsonb_typeof(campos_editados) = ''array'') NOT VALID';
        EXECUTE 'ALTER TABLE publicacao.conjunto VALIDATE CONSTRAINT ck_publicacao_conjunto_campos_editados';
    END IF;
END $$;

DO $$
BEGIN
    IF to_regclass('publicacao.conjunto') IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM pg_constraint c
        JOIN pg_class ct ON ct.oid = c.conrelid
        JOIN pg_namespace n ON n.oid = ct.relnamespace
        WHERE c.conname = 'ck_publicacao_conjunto_semente' AND n.nspname = 'publicacao'
          AND ct.relname = 'conjunto'
    ) THEN
        EXECUTE 'ALTER TABLE publicacao.conjunto ADD CONSTRAINT ck_publicacao_conjunto_semente CHECK (jsonb_typeof(semente) = ''object'') NOT VALID';
        EXECUTE 'ALTER TABLE publicacao.conjunto VALIDATE CONSTRAINT ck_publicacao_conjunto_semente';
    END IF;
END $$;

DO $$
BEGIN
    IF to_regclass('publicacao.conjunto') IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM pg_constraint c
        JOIN pg_class ct ON ct.oid = c.conrelid
        JOIN pg_namespace n ON n.oid = ct.relnamespace
        WHERE c.conname = 'ck_publicacao_conjunto_correcoes' AND n.nspname = 'publicacao'
          AND ct.relname = 'conjunto'
    ) THEN
        EXECUTE 'ALTER TABLE publicacao.conjunto ADD CONSTRAINT ck_publicacao_conjunto_correcoes CHECK (correcoes IS NULL OR jsonb_typeof(correcoes) = ''object'') NOT VALID';
        EXECUTE 'ALTER TABLE publicacao.conjunto VALIDATE CONSTRAINT ck_publicacao_conjunto_correcoes';
    END IF;
END $$;

CREATE TABLE IF NOT EXISTS publicacao.conjunto_revisao (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    conjunto_id text NOT NULL,
    versao integer NOT NULL,
    origem text NOT NULL,
    autor text NOT NULL DEFAULT '',
    autenticado_por text,
    motivo text,
    campos jsonb NOT NULL DEFAULT '[]'::jsonb,
    retrato jsonb NOT NULL,
    criado_em timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_publicacao_conjunto_revisao_versao UNIQUE (conjunto_id, versao),
    CONSTRAINT ck_publicacao_conjunto_revisao_origem CHECK (origem IN ('semente', 'carregador', 'restrita', 'admin', 'api', 'restauracao', 'adocao')),
    CONSTRAINT ck_publicacao_conjunto_revisao_campos CHECK (jsonb_typeof(campos) = 'array'),
    CONSTRAINT ck_publicacao_conjunto_revisao_retrato CHECK (jsonb_typeof(retrato) = 'object')
);

CREATE TABLE IF NOT EXISTS publicacao.fonte_adapter (
    fonte text PRIMARY KEY,
    tipos jsonb NOT NULL DEFAULT '[]'::jsonb,
    atualizado_em timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ck_publicacao_fonte_adapter_tipos CHECK (jsonb_typeof(tipos) = 'array')
);

CREATE OR REPLACE FUNCTION publicacao.exige_escritor_ciente()
RETURNS trigger LANGUAGE plpgsql AS $corpo$
DECLARE
    editado boolean;
BEGIN
    IF coalesce(current_setting('publicacao.escritor', true), '') IN ('portal', 'carregador') THEN
        RETURN NEW;
    END IF;
    IF TG_TABLE_NAME = 'conjunto' THEN
        editado := OLD.campos_editados <> '[]'::jsonb AND (
            NEW.estado IS DISTINCT FROM OLD.estado
            OR NEW.titulo IS DISTINCT FROM OLD.titulo
            OR NEW.titulo_curto IS DISTINCT FROM OLD.titulo_curto
            OR NEW.descricao IS DISTINCT FROM OLD.descricao
            OR NEW.declaracao IS DISTINCT FROM OLD.declaracao);
    ELSE
        editado := EXISTS (
            SELECT 1 FROM publicacao.conjunto c
            WHERE c.id = NEW.conjunto_id AND c.campos_editados <> '[]'::jsonb);
    END IF;
    IF editado THEN
        RAISE EXCEPTION 'publicacao: o administrador do portal editou este conjunto e este carregador e anterior a administracao dos conjuntos (p169): sobrescreveria o que ele mudou. Nada foi gravado; promova o ambiente de coleta com o carregador novo antes de carregar.'
            USING ERRCODE = '55000';
    END IF;
    RETURN NEW;
END
$corpo$;

CREATE OR REPLACE TRIGGER tg_publicacao_conjunto_escritor
    BEFORE UPDATE ON publicacao.conjunto
    FOR EACH ROW EXECUTE FUNCTION publicacao.exige_escritor_ciente();

CREATE OR REPLACE TRIGGER tg_publicacao_carga_escritor
    BEFORE INSERT OR UPDATE ON publicacao.carga
    FOR EACH ROW EXECUTE FUNCTION publicacao.exige_escritor_ciente();
