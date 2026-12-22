-- Séries macroeconômicas mensais unificadas de taxas de juros (Tesouro Direto Selic, IPCA+ e Prefixado).
-- Lê o lake tipado do Tesouro Direto (`quantilica.schema_version` 2): `data_base` é `date`
-- e `percentual_taxa_compra_manha` é `float64`.
SELECT
    date_trunc('month', data_base)::DATE AS data,
    round(avg(CASE WHEN tipo_titulo ILIKE '%selic%' THEN percentual_taxa_compra_manha END), 4) AS taxa_selic_media,
    round(avg(CASE WHEN tipo_titulo ILIKE '%ipca+%' AND tipo_titulo NOT ILIKE '%semestrais%' THEN percentual_taxa_compra_manha END), 4) AS taxa_ipca_media,
    round(avg(CASE WHEN tipo_titulo ILIKE '%prefixado%' AND tipo_titulo NOT ILIKE '%semestrais%' THEN percentual_taxa_compra_manha END), 4) AS taxa_prefixado_media
FROM tesouro_direto.taxas
WHERE data_base IS NOT NULL
GROUP BY 1
ORDER BY data DESC;
