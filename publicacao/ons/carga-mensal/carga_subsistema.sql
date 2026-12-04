-- Carga de energia mensal por subsistema (código do ONS) e mês, em MWmed.
-- O ONS grava `din_instante` no último dia do mês; o período é o primeiro dia. O código do
-- subsistema vem com espaço à direita em parte das linhas (`'N '`, `'S '`): `trim`.
-- Mês que o ONS ainda não apurou vem com carga zero (`0E-8`) nos quatro subsistemas: ele só
-- entra quando TODOS os subsistemas do mês têm carga positiva (mês pela metade nunca vira
-- uma soma do SIN menor do que deveria; a guarda de cobertura mínima também o pegaria).
-- O nome do subsistema é o da linha mais recente.
WITH linhas AS (
    SELECT trim(id_subsistema) AS entidade,
           trim(nom_subsistema) AS nome,
           date_trunc('month', CAST(din_instante AS TIMESTAMP))::DATE AS periodo,
           CAST(val_cargaenergiamwmed AS DOUBLE) AS carga
    FROM read_parquet($carga, union_by_name = true)
    WHERE id_subsistema IS NOT NULL AND din_instante IS NOT NULL
), marcadas AS (
    SELECT *,
           arg_max(nome, periodo) OVER (PARTITION BY entidade) AS rotulo,
           bool_and(coalesce(carga, 0) > 0) OVER (PARTITION BY periodo) AS apurado
    FROM linhas
)
SELECT entidade,
       rotulo AS entidade_rotulo,
       periodo,
       carga AS m_carga
FROM marcadas
WHERE apurado
ORDER BY periodo, entidade
