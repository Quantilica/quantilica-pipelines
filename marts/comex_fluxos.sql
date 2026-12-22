-- Fluxos consolidados de comércio exterior por ano, mês, UF e tipo de operação (COMEX Stat, lake tipado)
SELECT
    ano::INTEGER AS ano,
    mes::INTEGER AS mes,
    coalesce(sigla_uf, 'ND') AS uf,
    'EXP' AS tipo_operacao,
    count(*)::BIGINT AS total_registros,
    round(sum(coalesce(valor_fob_usd::DOUBLE, 0.0)), 2) AS valor_fob_usd,
    round(sum(coalesce(peso_liquido_kg::DOUBLE, 0.0)), 2) AS peso_liquido_kg
FROM comex.trade_exp_ncm
GROUP BY 1, 2, 3
UNION ALL
SELECT
    ano::INTEGER AS ano,
    mes::INTEGER AS mes,
    coalesce(sigla_uf, 'ND') AS uf,
    'IMP' AS tipo_operacao,
    count(*)::BIGINT AS total_registros,
    round(sum(coalesce(valor_fob_usd::DOUBLE, 0.0)), 2) AS valor_fob_usd,
    round(sum(coalesce(peso_liquido_kg::DOUBLE, 0.0)), 2) AS peso_liquido_kg
FROM comex.trade_imp_ncm
GROUP BY 1, 2, 3
ORDER BY ano DESC, mes DESC, uf, tipo_operacao;
