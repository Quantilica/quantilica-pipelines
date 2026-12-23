# Marts analíticos

> **Desativados.** Os marts analíticos foram removidos do portal em 21/11/2026 (o schema `marts`
> deixou de existir no banco) e o pipeline `marts` saiu do `manifest.toml`. As SQL e o contrato
> abaixo ficam guardados como definição: `marts/transform.toml.disabled` é o `transform.toml`
> original. Rodar `quantilica sql run marts --target-schema marts` não é mais possível; o que
> segue vivo são os agregados do Tesouro Direto (`tesouro_direto/marts`).

Os marts são consultas DuckDB sobre o lake Parquet, que eram materializadas no PostgreSQL do
portal, schema `marts` (troca atômica por tabela: `<nome>__new` é carregada, indexada e
renomeada numa transação).

O contrato de colunas e tipos está em [`marts_contract.toml`](marts_contract.toml).
`tests/test_marts_duckdb.py` executa cada SQL em DuckDB em memória, com dados
sintéticos (texto, salvo `tesouro_direto.taxas`, que já vem tipada), e falha se a saída divergir do contrato. Os tipos são os do DuckDB; no
PostgreSQL viram `bigint`, `integer`, `double precision`, `text`, `date`,
`numeric(p,s)` e `boolean` (`quantilica_sql.lake.duck.pg_type`).

## Lake do Tesouro Direto: exige `schema_version` 2

`marts.macro_series` (desativado) e o pipeline `tesouro_direto/marts` leem o lake **tipado** do
`tesouro-direto-fetcher` (`quantilica.schema_version` 2): datas `date`, valores
`decimal(18,2)`, taxas `float64`, idade `int32`, flags `bool` e códigos `string`, com os
nomes novos (`codigo_investidor`, `data_adesao`, `sexo`, `sigla_uf`, `conta_ativa`,
`data_operacao`, `data_vencimento_titulo`, `valor_operacao`, `tipo_operacao`,
`data_base`, `percentual_taxa_compra_manha`). **Exige lake com `schema_version` 2:** a
troca só vale quando o lake do Tesouro Direto for reconstruído; sobre o lake antigo
(colunas de texto com os nomes antigos) estes marts falham ao compilar. As colunas de
saída e o contrato não mudam. O prelude mantém `td_int` (o código do investidor é
`string`, e os marts contam pelo inteiro, que ignora zeros à esquerda). Nenhum mart lê
`estoque` (cujo `mes_estoque` segue texto `MM/AAAA` até a coluna `competencia` existir),
`vendas`, `cupons`, `recompras` nem `vencimentos`.

## Marts do pipeline `marts` (desativados, fora do `manifest.toml`)

| Tabela | Chave | Origem no lake |
|---|---|---|
| `marts.macro_series` | `data` | `tesouro_direto.taxas` |
| `marts.comex_fluxos` | `ano, mes, uf, tipo_operacao` | `comex.trade_exp_ncm`, `comex.trade_imp_ncm` |
| `marts.trabalho_saldo` | `competencia, uf, grande_setor` | `pdet.novo_caged_mov` |
| `marts.empresas_ativas` | `uf, porte` | `rfb_cnpj.estabelecimentos`, `rfb_cnpj.empresas` |
| `marts.aviacao_pontualidade` | `aerodromo, ano, mes` | `anac.vra` |

Colunas de cada uma: ver o contrato. Observações:

* `marts.trabalho_saldo.uf` é o código IBGE da UF (`codigo_uf` do Novo CAGED), não a sigla, e
  `grande_setor` é a letra da seção CNAE (`codigo_cnae_2_secao`).
* Toda consulta termina em `ORDER BY` por uma chave completa: a saída é a mesma
  qualquer que seja a ordem das linhas lidas.

## Marts desativados por dependência upstream

O SQL e o `transform.toml.disabled` ficam no repositório; o pipeline sai do
`manifest.toml` (a regra do catálogo é nenhum mart ativo lendo view inexistente).
Para reativar: renomear `transform.toml.disabled` para `transform.toml`, descomentar o
bloco no `manifest.toml`, acrescentar os aliases novos em `tests/lake_aliases.toml`,
passar `status = "active"` no contrato e rodar `uv run quantilica sql validate . --strict`.

| Tabela | Motivo (dependência upstream) |
|---|---|
| `marts.fato_short_interest_b3` | O coletor da B3 não baixa o BTC (`b3.btc_posicoes_abertas` não existe no lake); colunas do lado BTC não confirmadas contra dados reais. O lado `b3.cotahist` está correto. |
| `cross.mart_renda_fixa_emissoes` | `b3.indices_carteiras` não tem coleta e `b3.instrumentos` não existe; colunas das views `cvm.*` não confirmadas. |
| `cross.mart_credito_pj_cnae` | `bcb_microdados.scr_carteira_cnae_rating` não existe (o conversor publica `scr`, `estban_*`, `cosif`; o id do dataset no lake é kebab, como `estban-municipio`, e a view troca `-` por `_`). |
| `marts.fato_balanca_logistica_portuaria` | Não há coletor da ANTAQ (`antaq.cargas` não existe). O lado `comex.trade_exp_ncm` está correto. |
| `cross.mart_cambio_comercio` | `bcb_microdados.fluxo_cambial_diario` não existe. |

## Os cinco marts do subplano 6 (seção 4)

O plano nomeia cinco tabelas `marts.fato_*`. Estado de cada uma:

| Tabela do plano | Estado |
|---|---|
| `marts.fato_short_interest_b3` | SQL pronto e desativado (BTC). Colunas no contrato. |
| `marts.fato_credito_setorial_inadimplencia` | Sem SQL. O mart `cross.mart_credito_pj_cnae` cobre só carteira por CNAE e modalidade, sem UF nem inadimplência; depende do SCR agregado. |
| `marts.fato_balanca_logistica_portuaria` | SQL pronto e desativado (ANTAQ). Colunas no contrato. |
| `marts.fato_renda_petroleo_fiscal_municipal` | Sem SQL. Não há dataset de receitas fiscais municipais no lake. |
| `marts.fato_pix_atividade_municipal` | Sem SQL. Não há dataset do PIX no lake. |

As colunas só existem no contrato para o que tem SQL; as três tabelas sem SQL não têm
colunas definidas e não devem ser criadas no portal antes de existir coletor e mart.
