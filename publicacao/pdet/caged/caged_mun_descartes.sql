-- O que o CAGED por município deixa de fora: competência inválida, município ignorado
-- (999999) ou fora do padrão. Entra em carga.detalhes como auditoria.
SELECT CASE WHEN b.c IS NOT NULL
            THEN strftime(b.c, '%Y-%m')
            ELSE 'invalida' END AS periodo,
       CAST(sum(b.adm) AS BIGINT) AS m_admissoes,
       CAST(sum(b.des) AS BIGINT) AS m_desligamentos
FROM base b
WHERE b.c IS NULL
   OR NOT coalesce(regexp_matches(b.m, '^\d{6}$') AND b.m <> '999999', false)
GROUP BY 1
ORDER BY 1
