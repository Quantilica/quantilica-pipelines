-- Clima por estação automática do INMET e mês (UTC): resumo das observações horárias.
-- A hora vem em UTC (TIMESTAMPTZ no lake): `AT TIME ZONE 'UTC'` fixa o mês na hora UTC, sem
-- depender do fuso da sessão (sem isso, `date_trunc` usa o fuso da máquina e leva as primeiras
-- horas do mês para o mês anterior).
-- Médias e extremos são sobre as horas COM valor; precipitação é a soma das horas com valor;
-- nenhuma hora com valor é NULL, nunca zero. `horas_observadas` conta as linhas do lake da
-- estação no mês (o lake já descarta a hora em que todas as medidas faltam), para o leitor
-- avaliar a cobertura. O nome, a UF e a região são os da linha mais recente da estação.
WITH mensal AS (
    SELECT trim(codigo_wmo) AS entidade,
           CAST(date_trunc('month', data_hora AT TIME ZONE 'UTC') AS DATE) AS periodo,
           arg_max(trim(estacao), data_hora) AS nome,
           arg_max(trim(uf), data_hora) AS uf,
           arg_max(trim(regiao), data_hora) AS regiao,
           max(data_hora) AS ultima,
           CAST(count(*) AS BIGINT) AS horas,
           sum(precipitacao) AS precipitacao,
           avg(temperatura_ar) AS temperatura_media,
           max(temperatura_maxima) AS temperatura_maxima,
           min(temperatura_minima) AS temperatura_minima,
           avg(umidade_relativa) AS umidade_media,
           avg(vento_velocidade) AS vento_media
    FROM read_parquet($bdmep, union_by_name = true)
    WHERE codigo_wmo IS NOT NULL AND trim(codigo_wmo) <> '' AND data_hora IS NOT NULL
    GROUP BY 1, 2
)
SELECT entidade,
       arg_max(nome, ultima) OVER (PARTITION BY entidade) AS entidade_rotulo,
       periodo,
       uf AS a_uf,
       regiao AS a_regiao,
       horas AS m_horas_observadas,
       CAST(precipitacao AS DOUBLE) AS m_precipitacao,
       CAST(temperatura_media AS DOUBLE) AS m_temperatura_media,
       CAST(temperatura_maxima AS DOUBLE) AS m_temperatura_maxima,
       CAST(temperatura_minima AS DOUBLE) AS m_temperatura_minima,
       CAST(umidade_media AS DOUBLE) AS m_umidade_media,
       CAST(vento_media AS DOUBLE) AS m_vento_velocidade_media
FROM mensal
ORDER BY periodo, entidade
