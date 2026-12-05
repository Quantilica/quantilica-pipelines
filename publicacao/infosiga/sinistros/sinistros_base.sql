-- Sinistros do Infosiga.SP agregados por município, mês e tipo de registro (só contagens).
-- Nada de logradouro, coordenada nem identificador do sinistro sai daqui.
-- O lake guarda tudo como texto: a data vem como dd/mm/aaaa e as contagens de vítimas como
-- inteiro em texto, nulas quando não há (nulo = zero, ver docs do dataset). `try_*` leva o que
-- não parseia a uma linha sem mês, que a visão deixa de fora e `descartes` conta.
SELECT trim(cod_ibge) AS municipio,
       date_trunc('month', try_strptime(trim(data_sinistro), '%d/%m/%Y'))::DATE AS mes,
       CASE trim(tipo_registro)
           WHEN 'SINISTRO FATAL' THEN 'fatal'
           WHEN 'SINISTRO NAO FATAL' THEN 'nao_fatal'
           WHEN 'NOTIFICACAO' THEN 'notificacao'
       END AS tipo,
       CAST(count(*) AS BIGINT) AS sinistros,
       CAST(sum(coalesce(try_cast(qtd_gravidade_fatal AS INTEGER), 0)) AS BIGINT) AS obitos,
       CAST(sum(coalesce(try_cast(qtd_gravidade_grave AS INTEGER), 0)) AS BIGINT) AS feridos_graves,
       CAST(sum(coalesce(try_cast(qtd_gravidade_leve AS INTEGER), 0)) AS BIGINT) AS feridos_leves
FROM read_parquet($sinistros, union_by_name = true)
GROUP BY 1, 2, 3
