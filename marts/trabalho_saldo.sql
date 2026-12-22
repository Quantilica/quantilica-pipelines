-- Movimentação formal de emprego por competência, UF e seção CNAE (Novo CAGED, movimentações).
-- Colunas do lake tipado (pdet/novo-caged-mov, schema_version 2).
SELECT
    printf('%04d-%02d', ano::INTEGER, mes::INTEGER) AS competencia,
    coalesce(codigo_uf, 'ND') AS uf,
    coalesce(codigo_cnae_2_secao, 'ND') AS grande_setor,
    sum(CASE WHEN codigo_tipo_movimentacao IN ('10', '20', '25', 'admissao') THEN 1 ELSE 0 END)::BIGINT AS admissoes,
    sum(CASE WHEN codigo_tipo_movimentacao IN ('31', '32', '40', 'desligamento') THEN 1 ELSE 0 END)::BIGINT AS desligamentos,
    sum(coalesce(saldo_movimentacao, 0))::BIGINT AS saldo_movimentacao,
    round(avg(coalesce(valor_salario, 0.0))::DOUBLE, 2) AS salario_medio
FROM pdet.novo_caged_mov
GROUP BY 1, 2, 3
ORDER BY competencia DESC, uf, grande_setor;
