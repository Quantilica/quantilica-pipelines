-- O que a visão deixou de fora, por motivo (auditoria; nada disso é servido).
SELECT motivo AS periodo,
       CAST(sum(sinistros) AS BIGINT) AS m_sinistros,
       CAST(sum(obitos) AS BIGINT) AS m_obitos,
       CAST(sum(feridos_graves) AS BIGINT) AS m_feridos_graves,
       CAST(sum(feridos_leves) AS BIGINT) AS m_feridos_leves
FROM (
    SELECT CASE
               WHEN mes IS NULL THEN 'sem_data'
               WHEN tipo IS NULL THEN 'tipo_desconhecido'
               WHEN NOT coalesce(regexp_matches(municipio, '^35[0-9]{5}$'), false) THEN 'sem_municipio'
               WHEN mes < DATE '2015-01-01' THEN 'antes_de_2015'
           END AS motivo,
           sinistros, obitos, feridos_graves, feridos_leves
    FROM base
)
WHERE motivo IS NOT NULL
GROUP BY motivo
