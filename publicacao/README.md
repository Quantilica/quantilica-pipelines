# publicacao/

Conjuntos tabulares publicados no portal Quantilica. Cada pasta `publicacao/<fonte>/<conjunto>/`
declara **um conjunto**: de onde vêm os dados no lake, como viram uma tabela por visão
(UF, município, companhia...), em que unidade, sob qual licença e com que conferências.
O carregador valida a declaração, calcula as consultas em DuckDB sobre o lake e grava o
resultado no portal; o portal serve os cortes (`cs:`) e painéis (`panel:`) lendo só o que o
carregador espelhou. Cada conjunto é só uma declaração: o carregador e o portal não têm
código por fonte.

```
publicacao/
  pdet/caged/        conjunto.toml  caged_base.sql  caged_uf.sql  caged_mun.sql  ...
  cvm/dfp/           conjunto.toml  dfp_base.sql    dfp_cia.sql
  ons/carga-mensal/  conjunto.toml  carga_subsistema.sql
  infosiga/sinistros/ conjunto.toml  sinistros_base.sql  sinistros_mun.sql  sinistros_mun_descartes.sql
  inmet/bdmep-mensal/ conjunto.toml  bdmep_estacao.sql
  _exemplo/          declaração fictícia com todos os campos (não é publicada)
  _exemplo.json      o espelho do exemplo: contrato com o portal (ver "Espelho")
```

Conjunto novo = `conjunto.toml` + `.sql` + um teste com Parquet sintético. Nada de migração,
adapter, escopo ou lista no portal. O que não cabe na declaração fica **na SQL** (regra de
negócio, por exemplo mov + fora do prazo − exclusões) e não vira campo novo no formato sem uma decisão de projeto registrada.

## Validar e testar

```bash
python ferramentas/quantilica_publicacao/declaracao.py publicacao --registro registry.json
python ferramentas/quantilica_publicacao/declaracao.py publicacao/_exemplo/conjunto.toml
uv run --with duckdb --with sqlalchemy --with pytest pytest -q -rs tests/test_publicacao.py tests/test_declaracao.py tests/test_publicacao_ddl.py
```

O `registry.json` é o do índice (`https://index.quantilica.com/registry.json`); nos testes,
`QUANTILICA_REGISTRO` aponta para ele (na CI o `validate.yml` o baixa e reprova se um teste
de publicação pular).

O validador (`ferramentas/quantilica_publicacao/declaracao.py`, só biblioteca padrão) é estrito:
campo desconhecido, tipo errado, nome fora de `^[a-z][a-z0-9_]{0,40}$`, consulta que escreve ou
lê arquivo por caminho literal e licença que restringe obra derivada sem parecer são erros, e
todos aparecem de uma vez, com o caminho do campo. O teste do repositório roda cada consulta
em DuckDB sobre Parquet sintético e confere colunas, tipos e unicidade da chave.

## O que a declaração define e o que o portal administra

A declaração **define** o conjunto: a consulta, a estrutura (visões, medidas, dimensões, atributos, tipos
e ids), a fonte e a licença, as guardas, as conferências e `limites.max_linhas_tabela`. O carregador
regrava tudo isso a cada carga. O que o portal **mostra** do conjunto passa a ser dado do banco, editado
na área de administração e na API do portal; o valor que está na declaração é só o valor **inicial**
(a semente): o carregador o grava na primeira vez que registra o conjunto e, depois disso, **nunca** o
sobrescreve. A cada carga ele só atualiza a semente (o que a declaração traz hoje), para que "restaurar
da semente" no portal traga de volta o valor atual do arquivo, e imprime os campos que manteve.

| Campo | Dono depois do primeiro registro |
|---|---|
| `estado` | administrador do portal (publicar passa pelo critério de entrada; aposentar vale na hora) |
| `titulo`, `titulo_curto`, `descricao` | administrador |
| `notas`, `[[nota_condicional]]`, `[preliminar]` | administrador |
| `[limites]`: `max_linhas_cs`, `max_entidades_painel`, `max_linhas_painel` | administrador |
| rótulos: `[entidade].rotulo`, `cabecalhos` das visões, `rotulo`, `descricao`, `unidade` e `nota` das medidas, `rotulo` das dimensões e dos atributos | administrador |
| tabela de correções (`correcoes = "arquivo.csv"`) | administrador; o CSV é a semente, e o valor gravado no banco é o que a consulta usa (mudar uma correção recarrega o conjunto) |
| consulta, estrutura (inclusive `[[atributo_entidade]]`), `[fonte]`, `[[conferencia]]`, `[guardas]`, `limites.max_linhas_tabela`, `catalogo`, `[[entrada]]` | declaração (regravado a cada carga) |

A divisão está escrita em um lugar só, `ferramentas/quantilica_publicacao/publicacao_ajustes.py`, que o
carregador e o portal usam (o portal guarda uma cópia idêntica). Consequências para quem escreve a
declaração:

- mudar o `titulo` ou uma nota no arquivo de um conjunto que já está no ar **não muda** o que o portal
  mostra: o administrador decide, e a mudança fica disponível como "a declaração mudou" para ser
  aplicada pela tela;
- `estado = "publicado"` num conjunto novo vale só na primeira carga e passa pelo critério de entrada
  do carregador; para promover um conjunto que já existe, use a administração do portal (a mesma regra,
  `ferramentas/quantilica_publicacao/publicacao_entrada.py`, é aplicada lá);
- o formato do `conjunto.toml` e o espelho não mudam (`schema_versao` continua 1).

## O `conjunto.toml`

`schema_versao = 1` é obrigatório. Campos desconhecidos são erro.

| Bloco | Campo | Regra |
|---|---|---|
| raiz | `id` | `<fonte>/<conjunto>`, minúsculas, dígitos e hífen; a fonte é um id do registro de fetchers e o QSID fica `cs:<fonte>/<conjunto>/<medida>` |
| | `titulo`, `titulo_curto`, `descricao` | `titulo_curto` (opcional) prefixa o rótulo do corte ("DFP: Ativo total") |
| | `estado` | `rascunho`, `publicado` ou `aposentado`; `publicado` exige `[[conferencia]]`; `rascunho` não aparece em nenhuma listagem. **Valor inicial**: só vale na primeira vez que o conjunto é registrado; depois o estado é do administrador do portal (ver "O que a declaração define e o que o portal administra") |
| | `catalogo` | id do dataset do catálogo (`fonte/dataset`), liga o conjunto à ficha |
| | `preparo` | `.sql` que cria a tabela temporária `base` (ver "Consultas") |
| | `correcoes`, `auditoria` | CSV de correções (vira a tabela temporária `correcoes`) e a `.sql` que audita o desempate e as correções (ver "Correções e auditoria"); `correcoes` exige `auditoria` |
| | `notas` | textos fixos que acompanham todo frame (os que dependem do dado vão em `[[nota_condicional]]`) |
| `[fonte]` | `orgao`, `licenca`, `atribuicao` | obrigatórios; `atribuicao` é o crédito que o portal exibe |
| | `redistribuicao` | `livre` ou `restrita` (`restrita` recusa a carga) |
| | `url`, `[fonte.parecer_licenca]` | `parecer_licenca` (`data`, `por`, `nota`) é obrigatório quando a licença restringe obra derivada (por exemplo CC BY-ND) |
| `[entidade]` | `tipo` | `territorio` (liga ao mapa; qualifier `geo`) ou `identificador` (companhia, estação) |
| | `rotulo`, `qualifier` | nome da entidade e do filtro (`geo`, `cia`, `estacao`) |
| | `chaves_alternativas` | só `identificador`: outras chaves aceitas no filtro (por exemplo `cd_cvm`) |
| `[[entrada]]` | `nome`, `glob` | Parquet do lake que a SQL lê como `$nome`; `glob` relativo à raiz do lake e começando pela pasta da fonte |
| `[[visao]]` | `nivel`, `consulta` | uma tabela gerada por visão: `c_<fonte>_<conjunto>_<nivel>` |
| | `chave` | só `territorio`: `UF`→`sigla` (`dim.geo_uf.sigla`), `MUN`→`ibge6` (`dim.geo_municipio.codigo_ibge_6`) ou `ibge7` (`dim.geo_municipio.codigo_ibge`); outro nível (por exemplo `REGIAO`) é recusado, porque o leitor do portal não o liga ao mapa. O carregador aborta a carga se algum código da entidade não existir na dimensão (guarda territorial; `--force` não a dispensa). Em `MUN`, um código fora da malha vigente ainda passa se `dim.geo_municipio_vigencia` tem vigência que cobre o ANO do período da linha (município extinto em série histórica); fora do período, aborta |
| | `cabecalhos` | `[cabeçalho da chave, cabeçalho do nome]` da tabela da página |
| | `agregar_em` | opcional, só da visão `MUN` de entidade territorial: níveis superiores que o portal serve **somando os municípios na leitura**, com os pais do período da linha (`MICRO`, `MESO`, `RGI`, `RGINT`; ver "Níveis superiores ao município") |
| | `descartes` | opcional: `.sql` que conta o que a visão deixou de fora (vai para o registro da carga) |
| `[tempo]` | `tipo`, `frequencia` | `dia`/`daily`, `mes`/`monthly`, `trimestre`/`quarterly`, `ano`/`yearly` |
| | `alinhamento_painel` | `inicio` ou `fim`: data do período no painel |
| | `padrao`, `fracao` | `ultimo`, ou `ultimo_com_cobertura` com `fracao` (o período mais recente com ao menos essa fração das entidades do anterior) |
| `[[medida]]` | `id`, `rotulo`, `unidade`, `tipo` | `tipo` = `bigint`, `double` ou `numeric`; coluna `m_<id>` |
| | `aditiva` | somar entre entidades é válido; `descricao` e `nota` opcionais |
| | `agregacao` | opcional: `soma` (exige `aditiva = true`) ou `razao` (exige `numerador` e `denominador`; não pode ser aditiva) habilita a medida nos níveis de `agregar_em`; sem ela a medida só existe nos níveis das visões |
| | `numerador`, `denominador`, `escala` | só com `agregacao = "razao"`: ids de duas outras medidas `soma` do conjunto e o fator (padrão `1`; `100` = por cento; `100000` = por 100 mil) |
| `[[dimensao]]` | `id`, `rotulo`, `valores`, `padrao` | vira coluna `d_<id>` e qualifier (`?tipo_registro=fatal`); sem `valores` a dimensão é aberta |
| `[[atributo]]` | `id`, `rotulo`, `tipo` | coluna da observação fora da chave (`text`, `date`, `boolean`, `integer`, `double`); coluna `a_<id>` |
| `[[atributo_entidade]]` | `id`, `rotulo`, `tipo` | só `identificador`: valor descritivo da **entidade**, declarado uma vez por entidade e não repetido por período (por exemplo latitude, longitude e altitude de uma estação); mesmos tipos do `[[atributo]]`; até 10; a consulta o devolve em `entidade_<id>` (ver "Atributo de entidade") |
| `[[nota_condicional]]` | `texto`, `quando`, `substantivo` | nota que só entra no frame se alguma linha do corte satisfaz `quando` (ver "Notas condicionais") |
| `[preliminar]` | `ultimos_periodos`, `nota` | (valor inicial) os últimos N períodos carregados ganham a frase "A competência 2026-07 é preliminar: " seguida da `nota`, que é a oração que a completa e termina com ponto ("ainda recebem movimentações fora do prazo e exclusões.") |
| `[limites]` | `max_linhas_cs`, `max_entidades_painel`, `max_linhas_painel`, `max_linhas_tabela` | padrão 10.000 / 50 / 100.000 / 1.000.000; teto duro 10.000 / 50 / 100.000 / 5.000.000. Os três primeiros são limites de leitura e valem como **valor inicial**; `max_linhas_tabela` é do carregador e fica sempre na declaração |
| `[revisoes]` | `teto` | opcional: máximo de eventos de revisão que uma carga grava por visão (inteiro de 0 a 5.000.000, padrão 200.000; ver "Histórico de revisões"); não vai no espelho |
| `[guardas]` | ver abaixo | recusam a troca da tabela quando o cálculo parece errado |
| `[[conferencia]]` | `nivel`, `medida`, `periodo`, `entidade`, `dimensoes`, `valor`, `tolerancia_relativa`, `referencia` | valor conhecido da fonte; sem `entidade`, é a soma das entidades da visão; `dimensoes = {<dimensão> = "<valor>"}` fixa o valor de uma dimensão em vez de somar todos; a primeira carga falha se não bater |

Períodos são textos por `tempo.tipo`: `AAAA-MM-DD`, `AAAA-MM`, `AAAA-T1` e `AAAA`.

### Níveis superiores ao município

Um conjunto municipal pode ser servido também em microrregião (`MICRO`), mesorregião (`MESO`),
região geográfica imediata (`RGI`) e região geográfica intermediária (`RGINT`) sem nova consulta
nem nova tabela: o portal soma, na leitura, as linhas da visão `MUN` pelo pai que cada município
tinha **no ano do período da linha** (`dim.geo_municipio_vigencia`: micro e meso só de 2000 a 2022,
imediata e intermediária de 2017 em diante; fora disso o pai é nulo).

```toml
[[visao]]
nivel = "MUN"
chave = "ibge7"
consulta = "caged_mun.sql"
cabecalhos = ["Código IBGE", "Município"]
agregar_em = ["MICRO", "MESO", "RGI", "RGINT"]

[[medida]]
id = "saldo"
tipo = "bigint"
aditiva = true
agregacao = "soma"      # sem esta linha a medida não é servida nos níveis superiores
```

- `soma`: a medida aditiva é somada. `razao`: a taxa ou razão (por 100 mil habitantes, por cento, média
  ponderada) declara o numerador e o denominador, e o portal soma cada um no nível superior e divide as
  somas, vezes `escala` (ver abaixo). Média, taxa e razão **sem** esses dois termos não se agregam: a
  medida fica sem `agregacao` e o portal recusa o pedido dela num nível superior (400, com a lista das
  agregáveis).
- `agregacao = "soma"` exige `aditiva = true`; `agregar_em` exige ao menos uma medida com `agregacao`, e
  vice-versa. `agregar_em` só vale na visão `MUN`.
- A linha cujo município não tem pai no período (micro depois de 2022, imediata antes de 2017,
  município criado depois do período) fica **fora** da soma e é contada em `meta.aggregation`.
- Nada disso muda a carga: as guardas, as conferências e o histórico de revisões seguem sobre as
  visões declaradas.

### Taxas e razões nos níveis superiores

Uma taxa não se soma entre municípios; a média simples das taxas também erra (ignora o peso). A forma
certa é somar o numerador e o denominador no nível superior e só então dividir:

```toml
[[medida]]
id = "obitos"
tipo = "bigint"
aditiva = true
agregacao = "soma"

[[medida]]
id = "populacao"
tipo = "bigint"
aditiva = true
agregacao = "soma"

[[medida]]
id = "obitos_por_100mil"
tipo = "double"
agregacao = "razao"
numerador = "obitos"
denominador = "populacao"
escala = 100000
```

- Valor da unidade superior = `soma(obitos) * escala / soma(populacao)`, sobre os municípios do período
  que têm **os dois** termos: município com um termo nulo fica fora da conta, como na soma.
- Denominador somado igual a zero: a unidade fica sem valor (a linha não aparece), nunca erro nem infinito.
- `numerador` e `denominador` são ids de outras medidas do conjunto, **distintos**, ambas com
  `agregacao = "soma"` (uma razão não é termo de outra razão). `escala` é um número maior que zero e
  até 1e9; sem ela vale `1`. A razão não pode ser `aditiva`.
- A própria medida `razao` continua tendo coluna `m_<id>` nas visões `UF` e `MUN` (a consulta a calcula
  como hoje); a declaração só diz ao portal como refazê-la nos níveis superiores.
- O espelho (`conjunto.declaracao`) ganha `numerador`, `denominador` e `escala` em toda medida (nulos
  fora da razão).

### Notas condicionais

Aviso que depende do dado do corte (por exemplo, "exercício social que não fecha em 31/12", só
quando o corte tem companhia assim). O portal avalia `quando` sobre as linhas do corte que já leu
(sem consulta a mais) e junta o `texto` às notas do frame, depois das `notas` fixas, na ordem
declarada. Máximo de 10 por conjunto.

```toml
[[nota_condicional]]
texto = "Exercício social que não fecha em 31/12: encerrado em {valores}; a coluna encerramento traz a data de cada observação."
quando = { atributo = "encerramento", diferente_de = "12-31" }
substantivo = ["companhia", "companhias"]
```

- **`quando`** tem um alvo, `atributo = "<id>"` ou `dimensao = "<id>"` (declarados no conjunto), e
  um operador, `igual_a` ou `diferente_de`, com valor no formato do tipo do alvo: `MM-DD` (dia e
  mês, sem ano) para atributo `date`, `true`/`false` para `boolean`, inteiro para `integer`, texto
  de até 80 caracteres para `text`, um dos `valores` para dimensão enumerada. Linha com o alvo
  `NULL` nunca satisfaz a condição (nem `diferente_de`).
- **`texto`** é fixo, com os marcadores `{n}` e `{valores}` e nenhum outro (chave solta ou
  marcador desconhecido é erro; não há modelo livre). `{n}` é o número de entidades distintas que
  satisfazem a condição. `{valores}` lista, em ordem crescente (data por mês e dia), cada valor do
  alvo entre as linhas que satisfazem, com a contagem de entidades distintas: `30/06 (2), 31/03
  (6)`. Data sai como `DD/MM`; booleano como `sim`/`não`.
- **`substantivo`** (opcional, `[singular, plural]`) vira o nome do que se conta: `{n}` passa a
  "6 companhias" e cada item de `{valores}` a "30/06 (2 companhias)". Só vale com `{n}` ou
  `{valores}` no texto.
- Não há expressão, SQL, mais de uma condição por nota, nota por linha nem comparação entre
  campos. O que não cabe aqui fica na SQL (uma coluna) ou vira texto fixo em `notas`.
- A nota das últimas competências carregadas (`[preliminar]`) é outro mecanismo: depende da
  posição do período na carga inteira, não dos valores do corte, e também marca o frame
  (`preliminary`).

### Guardas

Todas valem para cada visão. Padrões entre parênteses.

| Campo | Efeito |
|---|---|
| `queda_maxima_linhas` (0,10) | recusa se a tabela nova tiver menos de `1 − x` das linhas atuais |
| `periodos_nao_somem` (`true`) | recusa se um período já carregado desaparecer, ou se o período máximo recuar |
| `periodos_continuos`, `periodo_inicial` | recusa buracos entre `periodo_inicial` e o último período (vale já na primeira carga) |
| `cobertura_minima_entidades` | recusa se algum período tiver menos entidades que isso (vale já na primeira carga) |
| `queda_maxima_entidades_por_periodo` | recusa se as entidades de um período já carregado caírem mais que isso |
| `revisao_maxima_total`, `revisao_medidas` | recusa se o total de uma medida aditiva num período já carregado variar mais que isso (padrão das medidas: todas as aditivas) |
| `queda_maxima_valores` | recusa se, num período já carregado, a quantidade de valores não nulos de uma medida cair mais que isso (padrão 0,10); uma medida que vira toda nula conta como revisão de 100% |

### Histórico de revisões

Cada troca de tabela compara a tabela publicada com a nova e registra o que mudou
(`publicacao.revisao`), na mesma transação da troca. O portal responde "o que se sabia em T"
(`vintage`) a partir desses eventos. Nada disso precisa ser declarado; o bloco `[revisoes]` só
ajusta o teto.

- **Evento** (uma linha por medida que difere): `I` a chave `(entidade, período, dimensões)` é
  nova, `U` o valor mudou (inclui `NULL` para valor e o inverso), `D` a chave sumiu. Os atributos
  (`a_*`) não têm histórico. Recarga idêntica grava zero eventos.
- **Quebra** (`publicacao.revisao_quebra`): em vez de eventos, a carga grava uma quebra e reinicia
  o piso de cobertura (`publicacao.carga.revisoes_desde`; o portal recusa `vintage` anterior ao
  piso). Motivos: `primeira_carga` (a visão não existia), `estrutura` (mudou o conjunto de
  medidas, o de dimensões ou o tipo de uma medida: lido do banco, não da declaração) e `teto`.
- **Visão carregada antes deste recurso** (sem piso): a carga seguinte compara com a tabela
  existente e grava os eventos, e o piso passa a ser o instante dela (quebra `primeira_carga`
  marca o começo da cobertura). O que mudou antes disso nunca é declarado como coberto.
- **`teto`**: se uma carga produzir mais eventos que o teto (padrão 200.000 por visão), nenhum
  evento dela é gravado, a quebra `teto` guarda `{diferencas, teto}` e o piso é reiniciado. A
  tabela é trocada do mesmo jeito. Com `teto = 0` o conjunto não guarda histórico: qualquer
  diferença vira quebra (uma recarga idêntica não muda o piso). Mudar o teto não recarrega o
  conjunto; vale na próxima carga.

```toml
[revisoes]
teto = 50000
```

## Atributo de entidade

`[[atributo_entidade]]` descreve a entidade e não a observação. Um `[[atributo]]` vira uma coluna
`a_<id>` da tabela de dados, repetida em cada período de cada entidade; o atributo de entidade fica
**uma vez por entidade**, no cadastro de entidades do portal, e a consulta só precisa devolvê-lo
na coluna `entidade_<id>` (a mesma consulta por observação repete o valor em cada linha da entidade).

```toml
[entidade]
tipo = "identificador"
rotulo = "Estação"
qualifier = "estacao"

[[atributo_entidade]]
id = "latitude"
rotulo = "Latitude"
tipo = "double"
```

- Só entidade `identificador` (o território vem das dimensões do portal). O `id` é único entre
  os atributos de entidade, os atributos, as dimensões e as `chaves_alternativas`, e não pode ser
  `rotulo`, o `qualifier` da entidade nem um nome do frame (`geo_id`, `geo_ibge`, `geo_nome`,
  `period`, `value`, `entity_id`, `entity_label`, `date`, `tempo`).
- **Um valor por entidade.** O carregador recolhe o valor de todas as linhas da entidade na visão.
  Dois valores diferentes e não nulos para a mesma entidade recusam a carga: a consulta é quem
  escolhe (por exemplo `arg_max(latitude, data)`). `NULL` e texto vazio são ausência; número não
  finito (`NaN`, infinito) recusa a carga.
- Não é alvo de `[[nota_condicional]]`, não filtra a consulta e não entra na tabela de dados.
- O portal serve o valor como uma coluna do frame de `cs:` e de `panel:` (nome = `id`) e lista os
  atributos em `meta.entity_attributes` da API. Datas saem em texto ISO no corte.
- O `tipo` `double` do `[[atributo]]` (por observação) e do `[[atributo_entidade]]` pede coluna
  `DOUBLE`, como a medida `double`; um `DECIMAL` precisa de `CAST(... AS DOUBLE)`.

## Consultas `.sql`

Uma instrução `SELECT`/`WITH` por arquivo, em DuckDB. O lake entra só por `read_parquet($entrada, ...)`;
caminho literal, escrita e `;` no meio são recusados. Os nomes de coluna são fixos:

| Coluna | Tipo | Quando |
|---|---|---|
| `entidade` | texto | sempre; a chave da entidade (sigla da UF, IBGE do município, CNPJ) |
| `entidade_rotulo` | texto | obrigatória em `identificador`; o nome mais recente da entidade |
| `entidade_<chave>` | texto | uma por `chaves_alternativas` |
| `entidade_<id>` | do tipo do atributo | uma por `[[atributo_entidade]]`; o valor se repete nas linhas da entidade |
| `periodo` | data | sempre; **primeiro dia** do período (`AAAA-MM-01`, `AAAA-01-01`) |
| `d_<dimensao>` | texto | uma por dimensão |
| `a_<atributo>` | `text`/`date`/`boolean`/inteiro/`DOUBLE` | uma por atributo |
| `m_<medida>` | inteiro, `DOUBLE` ou `DECIMAL` | uma por medida; `sum()` do DuckDB devolve `HUGEINT`, aceito para `bigint` |

A chave `(entidade, periodo, dimensões)` não se repete. Medida sem valor é `NULL`.
Colunas a mais ou a menos são erro; a ordem não importa.

- **`preparo`:** quando várias visões leem o mesmo agregado caro, ele vira a tabela temporária `base`
  (`CREATE TEMP TABLE base AS <preparo>`) e cada visão lê `FROM base`, sem reler o lake.
- **`descartes`:** devolve `periodo` (texto) mais colunas `m_<medida>` com o que a consulta da visão
  deixou de fora (registros sem localização, por exemplo). Auditoria, não dado servido.
- **Registros sem localização** (UF ou município ignorados) ficam de fora da visão territorial e
  a `notas` do conjunto diz isso; a soma das UFs não é o total divulgado pela fonte.

## Correções e auditoria

Quando a fonte publica cópias divergentes da mesma célula (a DFP da CVM, quando exige
reapresentação, empilha a apresentação antiga e a final sob a mesma versão), a SQL escolhe o valor
em três passos, nesta ordem, e o resultado é sempre o mesmo para o mesmo lake:

1. **correção declarada**, só se a célula ainda tem mais de um valor e o valor oficial é um deles;
2. o valor que **mais se repete** entre as cópias da versão mais nova;
3. empate: o **maior** valor.

- **`correcoes = "correcoes.csv"`**: tabela de correções como dado do conjunto, revisada em git. UTF-8,
  vírgula, aspas duplas. Colunas de **chave** (as que a SQL usa para achar a célula; texto; nomes
  `^[a-z][a-z0-9_]{0,40}$`; na DFP `cnpj`, `exercicio`, `medida`, `demonstracao`) mais as quatro
  obrigatórias `valor` (número, o valor oficial), `referencia` (de onde ele vem: documento e ofício),
  `motivo` e `data` (AAAA-MM-DD, quando foi decidido). Sem célula vazia nem chave repetida; até 500
  linhas. O carregador valida o arquivo e insere as linhas na tabela temporária `correcoes` por
  parâmetro: o DuckDB **não lê o arquivo** (o isolamento do DuckDB e o filtro de SQL ficam como estão) e
  a SQL só faz `FROM correcoes`. Nunca apague nem invente valor: se a CVM limpar o arquivo ou o valor
  mudar, a correção fica **inerte** e o carregador avisa.
- **`auditoria = "dfp_auditoria.sql"`**: consulta que lê `base` e `correcoes` e devolve as colunas de
  texto `tipo`, `chave` e `detalhe`, uma linha por achado: `ambigua` (célula que continuou com valores
  empatados em número de cópias e sem correção: precisa de uma linha no CSV), `correcao_aplicada` e
  `correcao_sem_efeito` (com o motivo: a célula não tem mais divergência, o valor oficial não está
  entre as cópias ou a célula saiu da seleção). O carregador imprime os achados (no `--dry-run` também),
  grava a contagem e os 50 primeiros em `carga.detalhes.auditoria` e **não recusa a carga** por eles.
- Esta SQL repete a seleção da consulta principal (último encerramento do ano, consolidada se existe,
  versão mais nova): mudou uma, mude a outra; `tests/test_publicacao.py` confere as duas juntas.

## Espelho

`Declaracao.espelho()` é o JSON que o carregador grava em `publicacao.conjunto.declaracao`
no portal, na mesma transação da troca dos dados: a declaração com os padrões preenchidos,
o nome de cada tabela gerada e as listas no plural (`visoes`, `medidas`, `dimensoes`,
`atributos`, `conferencias`), **sem** o layout do lake (`entrada`) e sem o texto das consultas.
`atributos_entidade` só aparece quando o conjunto declara `[[atributo_entidade]]` (o espelho dos demais não muda).
O portal valida esse JSON com modelo próprio e tolerante (aceita `schema_versao` N e N−1) e
guarda o mesmo exemplo numa fixture (`publicacao_exemplo.json`). O arquivo `_exemplo.json` daqui
é o espelho de `_exemplo/conjunto.toml`; para regravá-lo (e o do portal, igual byte a byte):

```bash
python ferramentas/quantilica_publicacao/declaracao.py --espelho publicacao/_exemplo/conjunto.toml > publicacao/_exemplo.json
cp publicacao/_exemplo.json <repositório do portal>/tests/fixtures/publicacao_exemplo.json
```

`tests/test_publicacao.py` falha se `_exemplo.json` divergir do que o validador gera, e um teste
do repositório do portal, se a fixture dele divergir de `_exemplo.json`.

## As ferramentas (`ferramentas/quantilica_publicacao/`)

Moram aqui, ao lado das declarações, para a CI pública validá-las:

| Arquivo | O que é |
|---|---|
| `declaracao.py` | o validador (só biblioteca padrão): `carregar`, `validar`, `Declaracao.espelho()`, linha de comando |
| `consulta.py` | roda as consultas sobre o lake com DuckDB (`preparo` vira a tabela `base`) |
| `publicacao_ddl.py` | o criador das tabelas de dados de cada visão (SQLAlchemy); o repositório do portal guarda uma cópia idêntica byte a byte, conferida por teste de lá |
| `publicacao_ajustes.py` | a divisão entre o que a declaração define e o que o administrador do portal edita (`CAMPOS_ADMIN`, `extrair`, `aplicar`, `mesclar`) e a validação da tabela de correções (só biblioteca padrão); o portal guarda uma cópia idêntica |
| `publicacao_entrada.py` | o critério de entrada do estado `publicado` (conferência, licença, volume, carga), sobre o espelho e sobre o que o banco guarda da carga (só biblioteca padrão); o carregador e o portal chamam as mesmas funções; o portal guarda uma cópia idêntica |
| `publicacao_registro.sql` | o DDL do registro (`conjunto`, `medida`, `entidade`, `carga`, as tabelas de revisão, o histórico das edições e as fontes com adapter à mão), igual ao que as migrações do portal que o criam executam, conferido por teste do portal |

O carregador que grava no portal usa estes arquivos pelo caminho (`QUANTILICA_PIPELINES_DIR`).
Mudou o `publicacao_ddl.py`, o `publicacao_ajustes.py` ou o `publicacao_entrada.py`: copie para o
repositório do portal e regrave o `.sql` pelo script do teste de lá; os dois lados falham se divergirem.
Ordem: **mescle este repositório primeiro** e copie os arquivos para o portal no mesmo dia (o teste
`tests/test_copias_do_portal.py` daqui confere as cópias quando há um checkout do portal ao lado ou em
`QUANTILICA_PORTAL_DIR`; sem ele, pula).
