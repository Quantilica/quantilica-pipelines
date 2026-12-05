# ruff: noqa: E501
"""Quais campos de um conjunto publicado a declaração só semeia e quais o administrador é dono.

A declaração (`conjunto.toml` e as consultas `.sql`) é a fonte do que **define** o conjunto: a
consulta, a estrutura (visões, medidas, dimensões, atributos, tipos e ids), a fonte e a
licença, as guardas e as conferências. Já o que o portal **mostra** (o estado, os títulos, os
rótulos, as notas, os limites de leitura e a tabela de correções) passa a ser dado do banco,
editado na área de administração e na API do portal. O valor que está na declaração é o valor
**inicial** (a semente): o carregador grava na primeira vez que registra o conjunto e, depois
disso, **nunca** sobrescreve o que está no banco; só atualiza a semente, para que "restaurar da
semente" traga de volta o que a declaração diz hoje.

Este módulo é a única definição dessa divisão, usada pelo carregador (que mescla a declaração
nova com o registro que já existe) e pelo portal (que edita e restaura). Todas as funções
trabalham sobre o **espelho** (`Declaracao.espelho()`, o JSON de `publicacao.conjunto.declaracao`)
como dicionário simples.

| Campo | O que cobre no espelho |
|---|---|
| `estado` | `estado` (rascunho, publicado, aposentado) |
| `titulo`, `titulo_curto`, `descricao` | os três textos de identidade |
| `notas` | lista de notas fixas |
| `notas_condicionais` | lista de notas condicionais |
| `preliminar` | `{ultimos_periodos, nota}` ou `None` |
| `limites` | só `max_linhas_cs`, `max_entidades_painel` e `max_linhas_painel` (o `max_linhas_tabela` é do carregador e do critério de entrada: fica na declaração) |
| `rotulos` | `entidade.rotulo`, `visoes[].cabecalhos`, `medidas[].rotulo/descricao/unidade/nota`, `dimensoes[].rotulo`, `atributos[].rotulo` |
| `correcoes` | a tabela de correções (fora do espelho: coluna própria do registro) |

**O que continua só na declaração:** `id`, `fonte` (órgão, licença, atribuição, redistribuição,
parecer), `catalogo`, `entidade.tipo/qualifier/chaves_alternativas`, `atributos_entidade` (ids, rótulos e tipos), as visões (nível, tabela,
chave, `agregar_em`), `tempo`, a estrutura das medidas, dimensões e atributos (ids, tipos,
valores, agregação), `guardas`, `conferencias` e `limites.max_linhas_tabela`. O carregador
sobrescreve esses campos a cada carga.

**De quem é este arquivo.** Deste repositório, ao lado das declarações. O repositório do
portal guarda uma cópia idêntica byte a byte (ele só pode importar o que está no próprio
pacote) e um teste de lá falha se as duas divergirem: edite aqui e copie para lá. Só importa
a biblioteca padrão.
"""

from __future__ import annotations

import copy
import csv
import datetime as dt
import io
import math
import re
from collections.abc import Mapping, Sequence
from typing import Any

#: Os campos do administrador, na ordem em que as telas os mostram.
CAMPOS_ADMIN: tuple[str, ...] = (
    "estado",
    "titulo",
    "titulo_curto",
    "descricao",
    "notas",
    "notas_condicionais",
    "preliminar",
    "limites",
    "rotulos",
    "correcoes",
)

#: Estados de um conjunto.
ESTADOS: tuple[str, ...] = ("rascunho", "publicado", "aposentado")

#: Os três limites de leitura que o administrador ajusta (sempre sob o teto duro).
LIMITES_ADMIN: tuple[str, ...] = (
    "max_linhas_cs",
    "max_entidades_painel",
    "max_linhas_painel",
)
#: Teto duro de cada limite de leitura (o administrador só pode pedir menos).
TETOS_LIMITES_ADMIN: dict[str, int] = {
    "max_linhas_cs": 10_000,
    "max_entidades_painel": 50,
    "max_linhas_painel": 100_000,
}

#: Campos de texto de uma medida que o administrador ajusta.
CAMPOS_DA_MEDIDA: tuple[str, ...] = ("rotulo", "descricao", "unidade", "nota")

#: Colunas de sistema da tabela de correções (as demais são a chave da célula corrigida).
COLUNAS_FIXAS_CORRECOES: tuple[str, ...] = ("valor", "referencia", "motivo", "data")
MAX_CORRECOES = 500
_RE_NOME = re.compile(r"^[a-z][a-z0-9_]{0,40}$")


# --- extrair e aplicar ----------------------------------------------------------------


def _rotulos(espelho: Mapping[str, Any]) -> dict[str, Any]:
    saida: dict[str, Any] = {}
    entidade = espelho.get("entidade")
    if isinstance(entidade, Mapping) and "rotulo" in entidade:
        saida["entidade"] = entidade.get("rotulo") or ""
    saida["visoes"] = {
        v["nivel"]: [str(c) for c in (v.get("cabecalhos") or [])]
        for v in espelho.get("visoes") or []
    }
    saida["medidas"] = {
        m["id"]: {c: m.get(c) for c in CAMPOS_DA_MEDIDA}
        for m in espelho.get("medidas") or []
    }
    saida["dimensoes"] = {
        d["id"]: d.get("rotulo") or "" for d in espelho.get("dimensoes") or []
    }
    saida["atributos"] = {
        a["id"]: a.get("rotulo") or "" for a in espelho.get("atributos") or []
    }
    return saida


def extrair(
    espelho: Mapping[str, Any], correcoes: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    """Os valores dos campos do administrador, tirados do espelho (uma cópia profunda).

    Só traz a chave que o espelho tem (um espelho antigo que não conhece `notas_condicionais`
    não a produz); `correcoes` vem de fora porque não está no espelho (`None`: o conjunto não
    tem tabela de correções).
    """
    saida: dict[str, Any] = {
        "estado": espelho["estado"],
        "titulo": espelho["titulo"],
        "titulo_curto": espelho.get("titulo_curto") or espelho["titulo"],
        "descricao": espelho.get("descricao") or "",
    }
    if "notas" in espelho:
        saida["notas"] = [str(n) for n in espelho["notas"] or []]
    if "notas_condicionais" in espelho:
        saida["notas_condicionais"] = copy.deepcopy(
            list(espelho["notas_condicionais"] or [])
        )
    if "preliminar" in espelho:
        saida["preliminar"] = copy.deepcopy(espelho["preliminar"])
    limites = espelho.get("limites")
    if isinstance(limites, Mapping):
        saida["limites"] = {c: limites[c] for c in LIMITES_ADMIN if c in limites}
    saida["rotulos"] = _rotulos(espelho)
    saida["correcoes"] = copy.deepcopy(dict(correcoes)) if correcoes else None
    return saida


def colunas_do_registro(espelho: Mapping[str, Any]) -> dict[str, str]:
    """As colunas de `publicacao.conjunto` que repetem campos do espelho."""
    return {
        "estado": espelho["estado"],
        "titulo": espelho["titulo"],
        "titulo_curto": espelho.get("titulo_curto") or espelho["titulo"],
        "descricao": espelho.get("descricao") or "",
    }


def aplicar(espelho: Mapping[str, Any], valores: Mapping[str, Any]) -> dict[str, Any]:
    """Um novo espelho com os campos do administrador de `valores` aplicados.

    Só mexe no que `valores` traz. Os `rotulos` casam por id: o rótulo de uma medida, dimensão
    ou atributo que o espelho não tem mais não entra; o de um que o espelho ganhou fica com o
    que a declaração diz. `correcoes` não é do espelho e é ignorado aqui.
    """
    novo = copy.deepcopy(dict(espelho))
    for campo in ("estado", "titulo", "titulo_curto", "descricao"):
        if campo in valores:
            novo[campo] = valores[campo]
    for campo in ("notas", "notas_condicionais", "preliminar"):
        if campo in valores:
            novo[campo] = copy.deepcopy(valores[campo])
    if isinstance(valores.get("limites"), Mapping):
        limites = dict(novo.get("limites") or {})
        for c in LIMITES_ADMIN:
            if c in valores["limites"]:
                limites[c] = valores["limites"][c]
        novo["limites"] = limites
    rotulos = valores.get("rotulos")
    if isinstance(rotulos, Mapping):
        if "entidade" in rotulos and isinstance(novo.get("entidade"), dict):
            novo["entidade"]["rotulo"] = rotulos["entidade"]
        por_nivel = rotulos.get("visoes") or {}
        for v in novo.get("visoes") or []:
            if v["nivel"] in por_nivel:
                v["cabecalhos"] = list(por_nivel[v["nivel"]])
        por_medida = rotulos.get("medidas") or {}
        for m in novo.get("medidas") or []:
            if m["id"] in por_medida:
                for c in CAMPOS_DA_MEDIDA:
                    if c in por_medida[m["id"]]:
                        m[c] = por_medida[m["id"]][c]
        for chave in ("dimensoes", "atributos"):
            por_id = rotulos.get(chave) or {}
            for item in novo.get(chave) or []:
                if item["id"] in por_id:
                    item["rotulo"] = por_id[item["id"]]
    return novo


def mesclar(
    espelho_novo: Mapping[str, Any], espelho_registrado: Mapping[str, Any]
) -> dict[str, Any]:
    """O espelho que vale depois de recarregar: a declaração nova, com os campos do
    administrador tomados do registro que já existe (o carregador nunca os sobrescreve)."""
    return aplicar(espelho_novo, extrair(espelho_registrado))


def campos_diferentes(a: Mapping[str, Any], b: Mapping[str, Any]) -> list[str]:
    """Os campos do administrador (na ordem de `CAMPOS_ADMIN`) em que `a` e `b` diferem.

    Só compara o que os dois trazem; campo ausente de um lado conta como diferente se o
    outro o traz.
    """
    return [c for c in CAMPOS_ADMIN if (c in a or c in b) and a.get(c) != b.get(c)]


# --- tabela de correções --------------------------------------------------------------


def validar_correcoes(
    valor: Any, *, chaves_esperadas: Sequence[str] | None = None
) -> tuple[dict[str, Any] | None, list[str]]:
    """Valida a tabela de correções e devolve `(tabela normalizada, erros)`.

    Mesmas regras do CSV que a declaração aceita (`correcoes = "arquivo.csv"`): colunas de
    chave com nome `^[a-z][a-z0-9_]{0,40}$`, texto e únicas; `valor` número finito;
    `referencia` e `motivo` até 600 caracteres, `data` AAAA-MM-DD; nenhuma célula vazia,
    chave repetida nem coluna a mais ou a menos; no máximo 500 linhas. Forma:
    `{"chaves": ["cnpj", ...], "linhas": [{"cnpj": "...", "valor": 1.0, ...}]}`. A tabela
    normalizada traz `valor` como número e `data` como texto ISO. `chaves_esperadas`, se dada,
    obriga as colunas de chave a serem exatamente essas (a consulta da declaração depende
    delas).
    """
    erros: list[str] = []
    if not isinstance(valor, Mapping):
        return None, ["a tabela de correções deve ser um objeto com chaves e linhas"]
    chaves_brutas = valor.get("chaves")
    linhas_brutas = valor.get("linhas")
    if not isinstance(chaves_brutas, list) or not all(
        isinstance(c, str) for c in chaves_brutas
    ):
        return None, ["`chaves` deve ser a lista dos nomes das colunas de chave"]
    if not isinstance(linhas_brutas, list):
        return None, ["`linhas` deve ser uma lista"]
    chaves = [c.strip() for c in chaves_brutas]
    if len(set(chaves)) != len(chaves):
        erros.append("colunas de chave repetidas")
    for c in chaves:
        if not _RE_NOME.fullmatch(c):
            erros.append(f"coluna {c!r} fora do padrão {_RE_NOME.pattern}")
        if c in COLUNAS_FIXAS_CORRECOES:
            erros.append(f"{c!r} é coluna de sistema, não pode ser chave")
    if not chaves:
        erros.append("falta pelo menos uma coluna de chave")
    if chaves_esperadas is not None and chaves != list(chaves_esperadas):
        erros.append(
            "as colunas de chave são fixas pela consulta do conjunto: "
            + ", ".join(chaves_esperadas)
        )
    if erros:
        return None, erros
    if len(linhas_brutas) > MAX_CORRECOES:
        erros.append(f"{len(linhas_brutas)} correções (máximo {MAX_CORRECOES})")
    esperadas = {*chaves, *COLUNAS_FIXAS_CORRECOES}
    saida: list[dict[str, Any]] = []
    vistas: set[tuple[str, ...]] = set()
    for n, bruta in enumerate(linhas_brutas, start=1):
        onde = f"correção {n}"
        if not isinstance(bruta, Mapping):
            erros.append(f"{onde}: deve ser um objeto")
            continue
        if set(bruta) != esperadas:
            faltam = sorted(esperadas - set(bruta))
            sobram = sorted(set(bruta) - esperadas)
            erros.append(
                f"{onde}: colunas diferentes das do cabeçalho"
                + (f" (faltam {', '.join(faltam)})" if faltam else "")
                + (f" (sobram {', '.join(sobram)})" if sobram else "")
            )
            continue
        celula: dict[str, Any] = {}
        ruim = False
        for c in (*chaves, "referencia", "motivo"):
            v = bruta[c]
            if not isinstance(v, str) or not v.strip():
                erros.append(f"{onde}: {c} vazio ou não é texto")
                ruim = True
                continue
            v = v.strip()
            limite = 80 if c in chaves else 600
            if len(v) > limite:
                erros.append(f"{onde}: {c} com {len(v)} caracteres (máximo {limite})")
                ruim = True
            celula[c] = v
        try:
            bruto_valor = bruta["valor"]
            if isinstance(bruto_valor, bool) or bruto_valor is None:
                raise ValueError
            numero = float(bruto_valor)
            if not math.isfinite(numero):
                raise ValueError
            celula["valor"] = numero
        except (TypeError, ValueError):
            erros.append(f"{onde}: valor {bruta['valor']!r} não é um número")
            ruim = True
        try:
            data = dt.date.fromisoformat(str(bruta["data"]).strip())
            celula["data"] = data.isoformat()
        except ValueError:
            erros.append(f"{onde}: data {bruta['data']!r} não é AAAA-MM-DD")
            ruim = True
        if ruim:
            continue
        chave = tuple(celula[c] for c in chaves)
        if chave in vistas:
            erros.append(f"{onde}: chave repetida ({', '.join(chave)})")
        vistas.add(chave)
        saida.append({c: celula[c] for c in (*chaves, *COLUNAS_FIXAS_CORRECOES)})
    if erros:
        return None, erros
    return {"chaves": chaves, "linhas": saida}, []


def _texto_do_valor(v: float) -> str:
    return str(int(v)) if float(v).is_integer() and abs(v) < 1e15 else repr(float(v))


def correcoes_para_csv(tabela: Mapping[str, Any]) -> str:
    """O CSV da tabela de correções (a forma que a consulta da declaração carrega).

    `tabela` já passou por `validar_correcoes`. UTF-8, vírgula, aspas duplas só quando
    precisa, fim de linha `\\n`; `valor` inteiro sai sem ponto decimal.
    """
    chaves = list(tabela["chaves"])
    cab = [*chaves, *COLUNAS_FIXAS_CORRECOES]
    saida = io.StringIO(newline="")
    escritor = csv.writer(saida, lineterminator="\n")
    escritor.writerow(cab)
    for linha in tabela["linhas"]:
        escritor.writerow(
            [_texto_do_valor(linha[c]) if c == "valor" else linha[c] for c in cab]
        )
    return saida.getvalue()


def correcoes_da_tabela(
    chaves: Sequence[str], linhas: Sequence[Sequence[Any]]
) -> dict[str, Any]:
    """A tabela de correções (forma JSON) a partir das linhas que o validador do CSV lê.

    `linhas` está na ordem `chaves + valor, referencia, motivo, data` (o `Correcoes.linhas`
    do validador da declaração); `data` pode ser `date` ou texto ISO.
    """
    cab = [*chaves, *COLUNAS_FIXAS_CORRECOES]
    saida = []
    for linha in linhas:
        reg = dict(zip(cab, linha, strict=True))
        reg["valor"] = float(reg["valor"])
        reg["data"] = (
            reg["data"].isoformat()
            if hasattr(reg["data"], "isoformat")
            else reg["data"]
        )
        saida.append(reg)
    return {"chaves": list(chaves), "linhas": saida}
