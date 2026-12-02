SELECT uf AS entidade,
       CAST(mes AS DATE) AS periodo,
       tipo AS d_tipo_registro,
       bool_or(prelim) AS a_preliminar_na_fonte,
       CAST(sum(sinistros) AS BIGINT) AS m_sinistros,
       CAST(sum(media_vitimas * sinistros) / sum(sinistros) AS DOUBLE) AS m_vitimas_por_sinistro,
       CAST(sum(vitimas) AS BIGINT) AS m_vitimas,
       CAST(100.0 * sum(vitimas) / sum(sinistros) AS DOUBLE) AS m_vitimas_por_100_sinistros
FROM base
GROUP BY uf, mes, tipo
