-- Sinistros por município (IBGE de 7 dígitos), mês e tipo de registro.
-- Município sem registro num mês é ZERO, não ausência: a grade é todo município que aparece
-- em algum mês x cada mês entre o primeiro do tipo e o último do lake. O tipo só existe
-- desde o seu primeiro mês (a fonte só traz sinistros fatais até 2018-12; não fatais e
-- notificações entram em 2019-01), então nada de zero inventado antes disso.
-- Fora: linhas sem mês válido, sem código de município de São Paulo (7 dígitos, prefixo 35),
-- com tipo desconhecido, e o que é anterior a 2015-01 (os 11 sinistros de 21 a 31/12/2014,
-- mês incompleto que o painel da fonte também não anuncia).
WITH validas AS (
    SELECT * FROM base
    WHERE mes >= DATE '2015-01-01' AND tipo IS NOT NULL
      AND regexp_matches(municipio, '^35[0-9]{5}$')
), municipios AS (
    SELECT DISTINCT municipio FROM validas
), inicio_do_tipo AS (
    SELECT tipo, min(mes) AS inicio FROM validas GROUP BY tipo
), meses AS (
    SELECT tipo, CAST(unnest(generate_series(inicio, (SELECT max(mes) FROM validas), INTERVAL 1 MONTH)) AS DATE) AS mes
    FROM inicio_do_tipo
)
SELECT g.municipio AS entidade,
       g.mes AS periodo,
       g.tipo AS d_tipo_registro,
       coalesce(v.sinistros, 0) AS m_sinistros,
       coalesce(v.obitos, 0) AS m_obitos,
       coalesce(v.feridos_graves, 0) AS m_feridos_graves,
       coalesce(v.feridos_leves, 0) AS m_feridos_leves
FROM (SELECT m.municipio, t.tipo, t.mes FROM municipios m CROSS JOIN meses t) g
LEFT JOIN validas v ON v.municipio = g.municipio AND v.mes = g.mes AND v.tipo = g.tipo
ORDER BY g.mes, g.tipo, g.municipio
