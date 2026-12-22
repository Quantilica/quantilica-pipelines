-- Contas principais da DFP, uma linha por (companhia, encerramento, conta, tipo, versão).
-- O lake `cvm/cia-dfp` é tipado (`quantilica.schema_version` 2): `cnpj` sem pontuação,
-- `data_referencia_documento` DATE, `versao` INTEGER e `valor_conta` DECIMAL(28,10).
-- Os valores vêm em `escala_moeda` MIL ou UNIDADE e saem em reais. Só a última coluna de
-- exercício (`ÚLTIMO`) e só moeda REAL. Os códigos mudam por setor; por isso o patrimônio
-- líquido e o lucro líquido também pela descrição da conta.
-- tipo: C = demonstração consolidada, I = individual (pelo nome do arquivo).
SELECT cnpj,
       data_referencia_documento AS encerramento,
       'ativo_total' AS conta,
       CASE WHEN regexp_matches(filename, '_con_\d{4}\.parquet$') THEN 'C' ELSE 'I' END AS tipo,
       versao, codigo_cvm AS cd_cvm, nome_companhia AS nome,
       CAST(valor_conta AS DOUBLE) * (CASE WHEN escala_moeda = 'MIL' THEN 1000 ELSE 1 END) AS valor
FROM read_parquet($bpa, union_by_name = true, filename = true)
WHERE ordem_exercicio = 'ÚLTIMO' AND moeda = 'REAL' AND codigo_conta = '1'
UNION ALL
SELECT cnpj, data_referencia_documento,
       'patrimonio_liquido',
       CASE WHEN regexp_matches(filename, '_con_\d{4}\.parquet$') THEN 'C' ELSE 'I' END,
       versao, codigo_cvm, nome_companhia,
       CAST(valor_conta AS DOUBLE) * (CASE WHEN escala_moeda = 'MIL' THEN 1000 ELSE 1 END)
FROM read_parquet($bpp, union_by_name = true, filename = true)
WHERE ordem_exercicio = 'ÚLTIMO' AND moeda = 'REAL'
  AND regexp_matches(codigo_conta, '^2\.0\d$') AND descricao_conta ILIKE 'Patrimônio Líquido%'
UNION ALL
SELECT cnpj, data_referencia_documento,
       'receita',
       CASE WHEN regexp_matches(filename, '_con_\d{4}\.parquet$') THEN 'C' ELSE 'I' END,
       versao, codigo_cvm, nome_companhia,
       CAST(valor_conta AS DOUBLE) * (CASE WHEN escala_moeda = 'MIL' THEN 1000 ELSE 1 END)
FROM read_parquet($dre, union_by_name = true, filename = true)
WHERE ordem_exercicio = 'ÚLTIMO' AND moeda = 'REAL' AND codigo_conta = '3.01'
UNION ALL
SELECT cnpj, data_referencia_documento,
       'lucro_liquido',
       CASE WHEN regexp_matches(filename, '_con_\d{4}\.parquet$') THEN 'C' ELSE 'I' END,
       versao, codigo_cvm, nome_companhia,
       CAST(valor_conta AS DOUBLE) * (CASE WHEN escala_moeda = 'MIL' THEN 1000 ELSE 1 END)
FROM read_parquet($dre, union_by_name = true, filename = true)
WHERE ordem_exercicio = 'ÚLTIMO' AND moeda = 'REAL'
  AND regexp_matches(codigo_conta, '^3\.\d\d$') AND descricao_conta ILIKE '%do Período'
  AND descricao_conta NOT ILIKE 'Lucro por Ação%'
UNION ALL
SELECT cnpj, data_referencia_documento,
       'caixa_operacional',
       CASE WHEN regexp_matches(filename, '_con_\d{4}\.parquet$') THEN 'C' ELSE 'I' END,
       versao, codigo_cvm, nome_companhia,
       CAST(valor_conta AS DOUBLE) * (CASE WHEN escala_moeda = 'MIL' THEN 1000 ELSE 1 END)
FROM read_parquet($dfc, union_by_name = true, filename = true)
WHERE ordem_exercicio = 'ÚLTIMO' AND moeda = 'REAL' AND codigo_conta = '6.01'
