-- Sinistros do Infosiga.SP agregados por município, mês e tipo de registro (só contagens).
-- Nada de logradouro, coordenada nem identificador do sinistro sai daqui.
-- O lake `infosiga/sinistros` é tipado (`quantilica.schema_version` 2): `data_sinistro` é DATE,
-- `codigo_municipio_ibge` é texto e as contagens de vítimas são INTEGER (nulas = zero).
SELECT trim(codigo_municipio_ibge) AS municipio,
       date_trunc('month', data_sinistro)::DATE AS mes,
       CASE trim(tipo_registro)
           WHEN 'SINISTRO FATAL' THEN 'fatal'
           WHEN 'SINISTRO NAO FATAL' THEN 'nao_fatal'
           WHEN 'NOTIFICACAO' THEN 'notificacao'
       END AS tipo,
       CAST(count(*) AS BIGINT) AS sinistros,
       CAST(sum(coalesce(quantidade_pessoas_gravidade_fatal, 0)) AS BIGINT) AS obitos,
       CAST(sum(coalesce(quantidade_pessoas_gravidade_grave, 0)) AS BIGINT) AS feridos_graves,
       CAST(sum(coalesce(quantidade_pessoas_gravidade_leve, 0)) AS BIGINT) AS feridos_leves
FROM read_parquet($sinistros, union_by_name = true)
GROUP BY 1, 2, 3
