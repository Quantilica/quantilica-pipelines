# ruff: noqa: E501
"""Critério de entrada de um conjunto no estado `publicado` (as regras, numa só fonte).

Um conjunto passa de `rascunho` (ou de `aposentado`) a `publicado` só se estas regras
valem. Quem decide a passagem muda conforme o caminho (o carregador, ao ler a declaração
e o banco; o portal, quando o administrador muda o estado na tela ou na API), mas a regra é
uma só, escrita aqui, e as duas pontas chamam as mesmas funções:

- `criterio_de_entrada`: o que se decide com a declaração espelhada e o registro de
  fetchers (conferência, licença e volume);
- `motivos_da_carga`: o que se decide com o que o banco guarda da carga (a carga existe,
  tem assinatura e período, a tabela de dados existe e a conferência da última carga passou).

As funções recebem **dicionários simples** (o espelho da declaração, `Declaracao.espelho()`,
e as linhas lidas do banco), nunca objetos do validador: o portal não importa o validador e
lê o banco por outro driver. Devolvem uma lista de motivos em texto; lista vazia é "cumpre".

**De quem é este arquivo.** Deste repositório, ao lado das declarações. O repositório do
portal guarda uma cópia idêntica byte a byte (ele só pode importar o que está no próprio
pacote) e um teste de lá falha se as duas divergirem: edite aqui e copie para lá. Só importa
a biblioteca padrão.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

#: Teto duro de linhas por tabela gerada (mesmo valor de `LIMITES_TETO["max_linhas_tabela"]`
#: do validador; um teste confere).
TETO_LINHAS_TABELA = 5_000_000

#: Tolerância relativa máxima de uma conferência de conjunto `publicado`: acima disso a
#: conferência deixa de provar que o número bate com o da fonte.
TOLERANCIA_MAXIMA_CONFERENCIA = 0.05

#: Tipos de adapter escrito à mão do portal que impedem o leitor genérico de atender a fonte
#: (cortes `cs` e painéis `panel`; o de séries `ts` não bloqueia).
TIPOS_DE_ADAPTER_QUE_BLOQUEIAM = ("cs", "panel")

#: Licença sem obra derivada (CC BY-ND e variantes escritas por extenso).
_RE_SEM_DERIVACAO = re.compile(r"\bND\b|(?i:sem[\s_-]*deriva|no[\s_-]*deriv)")

#: Licença que reserva os direitos: não combina com `redistribuicao = livre`. "Uso restrito a
#: fins não comerciais" é restrição de uso, não reserva de direitos, e fica de fora.
_RE_DIREITOS_RESERVADOS = re.compile(
    r"(?i)(todos os direitos reservados|all rights reserved|uso interno"
    r"|uso restrito(?!\s+a\s+fins)|(proibid|vedad)[ao] a (redistribui|reprodu)"
    r"|n[ãa]o (pode ser )?redistribu)"
)


def criterio_de_entrada(
    espelho: Mapping[str, Any],
    registro: Mapping[str, Any] | None,
    adapters: Sequence[str] | None = None,
) -> list[str]:
    """Itens que se decidem só com a declaração espelhada e o registro de fetchers.

    `espelho` é o dicionário de `Declaracao.espelho()` (o que o banco guarda em
    `publicacao.conjunto.declaracao`); `registro` é a entrada da fonte no registro de
    fetchers (`None`: a fonte não consta, o que recusa, porque sem ela a licença e a
    redistribuição não se conferem). `adapters` são os tipos de adapter escrito à mão que o portal
    tem para a fonte (`None`: não se sabe, o que não recusa; lista vazia: não tem). Devolve um
    motivo por problema:

    - **D7.2 conferência:** pelo menos uma conferência, cada uma com referência externa e
      tolerância relativa de no máximo 5%;
    - **D7.3 licença:** `orgao`, `licenca` e `atribuicao` preenchidos; `redistribuicao =
      livre` na declaração e fonte não `restrita` no registro de fetchers; licença sem derivação (CC BY-ND), na declaração ou no registro,
      exige `parecer_licenca` datado; licença que reserva os direitos não combina com `livre`;
    - **D7.4 volume:** `max_linhas_tabela` declarado não passa do teto duro;
    - **leitor:** a fonte não tem adapter escrito à mão de `cs` ou `panel` (o leitor genérico não
      atenderia o conjunto, que ficaria inalcançável).

    A carga (D7.1) e a conferência da última carga se leem do banco: `motivos_da_carga`.
    """
    motivos: list[str] = []
    conferencias = espelho.get("conferencias") or []
    if not conferencias:
        motivos.append(
            "D7.2 conferência: declare ao menos uma [[conferencia]] com valor da fonte"
        )
    for i, c in enumerate(conferencias):
        if not str(c.get("referencia") or "").strip():
            motivos.append(f"D7.2 conferência: conferencia[{i}] sem referência externa")
        tolerancia = float(c.get("tolerancia_relativa") or 0.0)
        if tolerancia > TOLERANCIA_MAXIMA_CONFERENCIA:
            motivos.append(
                f"D7.2 conferência: conferencia[{i}] com tolerância {tolerancia:.1%}, "
                f"acima do máximo de {TOLERANCIA_MAXIMA_CONFERENCIA:.0%}"
            )
    fonte = espelho.get("fonte") or {}
    for campo in ("orgao", "licenca", "atribuicao"):
        if not str(fonte.get(campo) or "").strip():
            motivos.append(f"D7.3 licença: fonte.{campo} em branco")
    fonte_id = espelho.get("fonte_id") or str(espelho.get("id", "")).partition("/")[0]
    if registro is None:
        motivos.append(
            f"D7.3 licença: a fonte {fonte_id!r} não consta no registro de fetchers; "
            "sem ele a licença e a redistribuição não se conferem"
        )
    licenca_registro = str((registro or {}).get("licenca") or "")
    if (registro or {}).get("redistribuicao") == "restrita":
        motivos.append(
            f"D7.3 licença: a fonte {fonte_id!r} é de redistribuição restrita no registro de "
            "fetchers; conjunto dela não se publica"
        )
    redistribuicao = fonte.get("redistribuicao")
    if redistribuicao != "livre":
        motivos.append(
            f"D7.3 licença: fonte.redistribuicao = {redistribuicao!r}; só `livre` publica"
        )
    licenca = str(fonte.get("licenca") or "")
    origens = (("declaração", licenca), ("registro de fetchers", licenca_registro))
    if not fonte.get("parecer_licenca"):
        for origem, texto in origens:
            if _RE_SEM_DERIVACAO.search(texto):
                motivos.append(
                    f"D7.3 licença: a licença da {origem} ({texto!r}) restringe obra derivada; "
                    "informe [fonte.parecer_licenca] com data e quem decidiu"
                )
    if redistribuicao == "livre":
        for origem, texto in origens:
            if _RE_DIREITOS_RESERVADOS.search(texto):
                motivos.append(
                    f"D7.3 licença: a licença da {origem} ({texto!r}) reserva os direitos, "
                    "incompatível com redistribuicao = livre"
                )
    maximo = int((espelho.get("limites") or {}).get("max_linhas_tabela") or 0)
    if maximo > TETO_LINHAS_TABELA:
        motivos.append(
            f"D7.4 volume: limites.max_linhas_tabela = {maximo} "
            f"passa do teto duro de {TETO_LINHAS_TABELA} linhas por tabela"
        )
    bloqueiam = [t for t in (adapters or ()) if t in TIPOS_DE_ADAPTER_QUE_BLOQUEIAM]
    if bloqueiam:
        motivos.append(
            f"leitor: a fonte {fonte_id!r} tem adapter escrito à mão ({', '.join(bloqueiam)}); "
            "o leitor genérico não atende o conjunto e ele ficaria inalcançável"
        )
    return motivos


def motivos_da_carga(
    *,
    registrado: bool,
    visoes: Sequence[tuple[str, str]],
    cargas: Mapping[str, Mapping[str, Any]],
    tabela_existe: Mapping[str, bool],
) -> list[str]:
    """D7.1 e D7.2 lidos do que o banco guarda, para um conjunto que vai ao ar.

    `registrado`: a linha de `publicacao.conjunto` existe. `visoes`: `(nível, nome qualificado
    da tabela de dados)` de cada visão declarada.
    `cargas`: por nível, a linha de `publicacao.carga` (`assinatura`, `periodo_max`,
    `detalhes`); nível sem linha não foi carregado. `tabela_existe`: por nível, se a tabela de
    dados existe (uma tabela apagada à mão não passa).

    - **D7.1 carga:** há carga com `assinatura` e `periodo_max` em toda visão, e a tabela de
      dados de cada visão existe;
    - **D7.2 conferência:** a última carga registrou conferência (basta uma no conjunto) e
      nenhuma falhou.

    Não olha o estado gravado: quem chama decide o que fazer com ele (o carregador o compara
    com a declaração, o portal o está mudando).
    """
    if not registrado and not cargas:
        return [
            "D7.1 carga: o conjunto não está no banco (nenhuma carga); rode o carregador"
        ]
    motivos: list[str] = []
    if not registrado:
        motivos.append(
            "D7.1 carga: o conjunto tem carga mas não tem registro em publicacao.conjunto"
        )
    for nivel, tabela in visoes:
        carga = cargas.get(nivel)
        if carga is None:
            motivos.append(f"D7.1 carga: a visão {nivel} não tem carga")
            continue
        if not str(carga.get("assinatura") or "").strip() or not carga.get(
            "periodo_max"
        ):
            motivos.append(
                f"D7.1 carga: a visão {nivel} está sem assinatura ou periodo_max"
            )
        if not tabela_existe.get(nivel, False):
            motivos.append(f"D7.1 carga: a tabela {tabela} da visão {nivel} não existe")
    # a conferência é por visão, mas basta uma no conjunto; nenhuma pode ter falhado
    todas = [
        x
        for c in cargas.values()
        for x in ((c.get("detalhes") or {}).get("conferencias") or [])
    ]
    if not todas:
        motivos.append("D7.2 conferência: a última carga não registrou conferência")
    for nivel, carga in cargas.items():
        confs = (carga.get("detalhes") or {}).get("conferencias") or []
        if any(not x.get("ok") for x in confs):
            motivos.append(
                f"D7.2 conferência: a última carga da visão {nivel} tem conferência que falhou"
            )
    return motivos
