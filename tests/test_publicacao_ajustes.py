# ruff: noqa: E501
"""Divisão entre o que a declaração define e o que o administrador do portal edita.

Cobre `publicacao_ajustes.py` (campos do administrador, extrair, aplicar, mesclar, tabela de
correções) e `publicacao_entrada.py` (critério de entrada de um conjunto `publicado`): só
biblioteca padrão, sem DuckDB nem banco.

    uv run --with pytest pytest -q tests/test_publicacao_ajustes.py
"""

from __future__ import annotations

import ast
import copy
import importlib.util
import json
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
FERRAMENTAS = RAIZ / "ferramentas" / "quantilica_publicacao"
PUBLICACAO = RAIZ / "publicacao"


def _carregar(nome: str, arquivo: str):
    spec = importlib.util.spec_from_file_location(nome, FERRAMENTAS / arquivo)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[nome] = mod
    spec.loader.exec_module(mod)
    return mod


aj = _carregar("publicacao_ajustes_t", "publicacao_ajustes.py")
ent = _carregar("publicacao_entrada_t", "publicacao_entrada.py")
decl = _carregar("publicacao_declaracao_aj", "declaracao.py")


def _exemplo() -> dict:
    return json.loads((PUBLICACAO / "_exemplo.json").read_text(encoding="utf-8"))


# --- os módulos são autocontidos ----------------------------------------------------------


@pytest.mark.parametrize("arquivo", ["publicacao_ajustes.py", "publicacao_entrada.py"])
def test_modulo_so_importa_biblioteca_padrao(arquivo):
    arvore = ast.parse((FERRAMENTAS / arquivo).read_text(encoding="utf-8"))
    importados: set[str] = set()
    for no in ast.walk(arvore):
        if isinstance(no, ast.Import):
            importados |= {a.name.split(".")[0] for a in no.names}
        elif isinstance(no, ast.ImportFrom):
            assert no.level == 0, "import relativo impede carregar pelo caminho"
            importados.add((no.module or "").split(".")[0])
    assert importados <= set(sys.stdlib_module_names)


def test_constantes_batem_com_o_validador():
    assert ent.TETO_LINHAS_TABELA == decl.LIMITES_TETO["max_linhas_tabela"]
    for campo, teto in aj.TETOS_LIMITES_ADMIN.items():
        assert decl.LIMITES_TETO[campo] == teto
    assert set(aj.LIMITES_ADMIN) == set(aj.TETOS_LIMITES_ADMIN)
    assert set(aj.LIMITES_ADMIN) < set(decl.LIMITES_TETO)
    assert "max_linhas_tabela" not in aj.LIMITES_ADMIN  # é do carregador e do critério
    assert aj.COLUNAS_FIXAS_CORRECOES == decl.COLUNAS_FIXAS_CORRECOES
    assert aj.MAX_CORRECOES == decl.MAX_CORRECOES
    assert aj.ESTADOS == ("rascunho", "publicado", "aposentado")


# --- extrair e aplicar --------------------------------------------------------------------


def test_extrair_leva_todos_os_campos_do_espelho():
    espelho = _exemplo()
    v = aj.extrair(espelho)
    assert set(v) == set(aj.CAMPOS_ADMIN)
    assert v["estado"] == espelho["estado"]
    assert v["limites"] == {c: espelho["limites"][c] for c in aj.LIMITES_ADMIN}
    assert v["correcoes"] is None
    # o rótulo de cada medida, dimensão, atributo e visão do espelho entra, por id
    assert set(v["rotulos"]["medidas"]) == {m["id"] for m in espelho["medidas"]}
    assert set(v["rotulos"]["dimensoes"]) == {d["id"] for d in espelho["dimensoes"]}
    assert set(v["rotulos"]["atributos"]) == {a["id"] for a in espelho["atributos"]}
    assert set(v["rotulos"]["visoes"]) == {x["nivel"] for x in espelho["visoes"]}
    assert v["rotulos"]["entidade"] == espelho["entidade"]["rotulo"]


def test_extrair_e_uma_copia_profunda():
    espelho = _exemplo()
    v = aj.extrair(espelho)
    v["notas"].append("x")
    v["rotulos"]["medidas"][espelho["medidas"][0]["id"]]["rotulo"] = "outro"
    assert espelho == _exemplo()


def test_aplicar_o_que_se_extraiu_nao_muda_o_espelho():
    espelho = _exemplo()
    assert aj.aplicar(espelho, aj.extrair(espelho)) == espelho


@pytest.mark.parametrize(
    "arquivo",
    sorted(
        str(p.relative_to(PUBLICACAO)) for p in PUBLICACAO.glob("*/*/conjunto.toml")
    ),
)
def test_aplicar_extrair_e_neutro_nas_declaracoes_do_catalogo(arquivo):
    d = decl.carregar(PUBLICACAO / arquivo)
    espelho = json.loads(json.dumps(d.espelho()))
    assert aj.aplicar(espelho, aj.extrair(espelho)) == espelho


def test_aplicar_nao_muda_o_que_nao_e_do_administrador():
    espelho = _exemplo()
    novo = aj.aplicar(
        espelho,
        {
            "estado": "aposentado",
            "titulo": "T",
            "titulo_curto": "t",
            "descricao": "d",
            "notas": ["n"],
            "notas_condicionais": [],
            "preliminar": None,
            "limites": {"max_linhas_cs": 7, "max_linhas_tabela": 1},
            "rotulos": {"entidade": "Ent", "medidas": {}},
        },
    )
    assert novo["estado"] == "aposentado" and novo["titulo"] == "T"
    assert novo["notas"] == ["n"] and novo["preliminar"] is None
    assert novo["limites"]["max_linhas_cs"] == 7
    # `max_linhas_tabela` é do carregador: o administrador não o muda
    assert (
        novo["limites"]["max_linhas_tabela"] == espelho["limites"]["max_linhas_tabela"]
    )
    for campo in (
        "fonte",
        "guardas",
        "conferencias",
        "tempo",
        "id",
        "catalogo",
        "visoes",
    ):
        assert novo[campo] == espelho[campo], campo
    assert novo["entidade"]["rotulo"] == "Ent"
    assert novo["entidade"]["tipo"] == espelho["entidade"]["tipo"]


def test_colunas_do_registro_usam_o_titulo_quando_nao_ha_titulo_curto():
    assert aj.colunas_do_registro(
        {"estado": "rascunho", "titulo": "A", "descricao": None}
    ) == {
        "estado": "rascunho",
        "titulo": "A",
        "titulo_curto": "A",
        "descricao": "",
    }


# --- mesclar (o que o carregador faz ao recarregar) ---------------------------------------


def test_mesclar_mantem_o_que_o_administrador_mudou():
    novo = _exemplo()
    registrado = copy.deepcopy(novo)
    registrado["estado"] = "publicado"
    registrado["titulo"] = "Título do admin"
    registrado["notas"] = ["nota do admin"]
    registrado["limites"]["max_linhas_cs"] = 123
    registrado["medidas"][0]["rotulo"] = "Rótulo do admin"
    # a declaração mudou tudo isso e mais a estrutura: o carregador só leva a estrutura
    novo["titulo"] = "Título novo do arquivo"
    novo["notas"] = ["nota nova do arquivo"]
    novo["fonte"]["orgao"] = "Órgão novo"
    novo["limites"]["max_linhas_tabela"] = 999
    efetivo = aj.mesclar(novo, registrado)
    assert efetivo["estado"] == "publicado"
    assert efetivo["titulo"] == "Título do admin"
    assert efetivo["notas"] == ["nota do admin"]
    assert efetivo["limites"]["max_linhas_cs"] == 123
    assert efetivo["medidas"][0]["rotulo"] == "Rótulo do admin"
    assert efetivo["fonte"]["orgao"] == "Órgão novo"
    assert efetivo["limites"]["max_linhas_tabela"] == 999


def test_mesclar_medida_nova_traz_o_rotulo_da_declaracao_e_a_removida_some():
    novo = _exemplo()
    registrado = copy.deepcopy(novo)
    removida = registrado["medidas"][0]["id"]
    novo["medidas"] = novo["medidas"][1:]
    nova = copy.deepcopy(novo["medidas"][0])
    nova["id"] = "medida_nova"
    nova["rotulo"] = "Rótulo da declaração"
    novo["medidas"].append(nova)
    registrado["medidas"][1]["rotulo"] = "do admin"
    efetivo = aj.mesclar(novo, registrado)
    ids = [m["id"] for m in efetivo["medidas"]]
    assert removida not in ids and "medida_nova" in ids
    assert next(m for m in efetivo["medidas"] if m["id"] == "medida_nova")[
        "rotulo"
    ] == ("Rótulo da declaração")
    assert (
        next(m for m in efetivo["medidas"] if m["id"] == novo["medidas"][0]["id"])[
            "rotulo"
        ]
        == "do admin"
    )


def test_mesclar_espelho_antigo_sem_campo_nao_apaga_o_da_declaracao():
    novo = _exemplo()
    registrado = copy.deepcopy(novo)
    del registrado["notas_condicionais"]
    efetivo = aj.mesclar(novo, registrado)
    assert efetivo["notas_condicionais"] == novo["notas_condicionais"]


def test_campos_diferentes_na_ordem_dos_campos():
    a = _exemplo()
    b = copy.deepcopy(a)
    b["descricao"] = "outra"
    b["estado"] = "publicado" if a["estado"] != "publicado" else "rascunho"
    assert aj.campos_diferentes(aj.extrair(a), aj.extrair(b)) == ["estado", "descricao"]
    assert aj.campos_diferentes(aj.extrair(a), aj.extrair(a)) == []


# --- tabela de correções ------------------------------------------------------------------


def _correcoes_da_dfp():
    d = decl.carregar(PUBLICACAO / "cvm" / "dfp")
    texto = (PUBLICACAO / "cvm" / "dfp" / d.correcoes).read_text(encoding="utf-8")
    tabela, erros = decl.ler_correcoes(texto)
    assert tabela is not None, erros
    return texto, aj.correcoes_da_tabela(tabela.chaves, tabela.linhas)


def test_correcoes_da_dfp_validam_e_voltam_ao_mesmo_csv():
    texto, estrutura = _correcoes_da_dfp()
    ok, erros = aj.validar_correcoes(
        estrutura, chaves_esperadas=["cnpj", "exercicio", "medida", "demonstracao"]
    )
    assert erros == [] and ok is not None
    assert len(ok["linhas"]) == 6
    # o CSV que o carregador entrega à consulta é aceito pelo validador do CSV e traz as
    # mesmas células
    de_volta = aj.correcoes_para_csv(ok)
    tabela2, erros2 = decl.ler_correcoes(de_volta)
    assert erros2 == [] and tabela2 is not None
    tabela1, _ = decl.ler_correcoes(texto)
    assert tabela2 == tabela1


@pytest.mark.parametrize(
    "mudar, trecho",
    [
        (lambda t: t["linhas"].append(dict(t["linhas"][0])), "chave repetida"),
        (lambda t: t["linhas"][0].update(valor="abc"), "não é um número"),
        (lambda t: t["linhas"][0].update(valor=float("nan")), "não é um número"),
        (lambda t: t["linhas"][0].update(valor=True), "não é um número"),
        (lambda t: t["linhas"][0].update(data="2026-13-01"), "AAAA-MM-DD"),
        (lambda t: t["linhas"][0].update(motivo="  "), "vazio"),
        (lambda t: t["linhas"][0].update(referencia="x" * 601), "máximo 600"),
        (lambda t: t["linhas"][0].pop("motivo"), "faltam motivo"),
        (lambda t: t["linhas"][0].update(extra="x"), "sobram extra"),
        (lambda t: t["chaves"].append("valor"), "coluna de sistema"),
        (lambda t: t["chaves"].append("Cnpj"), "fora do padrão"),
        (lambda t: t["chaves"].append("cnpj"), "repetidas"),
        (lambda t: t["linhas"].extend({} for _ in range(600)), "máximo 500"),
    ],
)
def test_validar_correcoes_recusa(mudar, trecho):
    _, estrutura = _correcoes_da_dfp()
    mudar(estrutura)
    ok, erros = aj.validar_correcoes(estrutura)
    assert ok is None
    assert any(trecho in e for e in erros), erros


def test_validar_correcoes_chaves_fixas_pela_consulta():
    _, estrutura = _correcoes_da_dfp()
    ok, erros = aj.validar_correcoes(estrutura, chaves_esperadas=["cnpj"])
    assert ok is None and "fixas pela consulta" in erros[0]


def test_validar_correcoes_normaliza_o_que_o_csv_aceitaria():
    ok, erros = aj.validar_correcoes(
        {
            "chaves": ["cnpj"],
            "linhas": [
                {
                    "cnpj": " 123 ",
                    "valor": "10.5",
                    "referencia": "doc",
                    "motivo": "m",
                    "data": "2026-11-26",
                }
            ],
        }
    )
    assert erros == []
    assert ok["linhas"][0]["cnpj"] == "123" and ok["linhas"][0]["valor"] == 10.5
    csv = aj.correcoes_para_csv(ok)
    tabela, erros_csv = decl.ler_correcoes(csv)
    assert erros_csv == [] and tabela.linhas[0][0] == "123"


def test_correcoes_com_virgula_e_aspas_viram_csv_valido():
    ok, erros = aj.validar_correcoes(
        {
            "chaves": ["a"],
            "linhas": [
                {
                    "a": 'x,"y"',
                    "valor": 1,
                    "referencia": 'CVM, "doc", ofício',
                    "motivo": "m",
                    "data": "2026-11-26",
                }
            ],
        }
    )
    assert erros == []
    tabela, erros_csv = decl.ler_correcoes(aj.correcoes_para_csv(ok))
    assert erros_csv == []
    assert tabela.linhas[0][0] == 'x,"y"'
    assert tabela.linhas[0][2] == 'CVM, "doc", ofício'


# --- critério de entrada ------------------------------------------------------------------

REGISTRO = {"licenca": "ODbL-1.0"}


def _espelho_publicavel() -> dict:
    e = _exemplo()
    e["estado"] = "publicado"
    e["fonte"].update(
        orgao="Órgão",
        licenca="CC BY 4.0",
        atribuicao="Fonte: X",
        redistribuicao="livre",
    )
    e["fonte"]["parecer_licenca"] = None
    e["conferencias"] = [
        {
            "nivel": "UF",
            "medida": "x",
            "periodo": "2025",
            "valor": 1.0,
            "tolerancia_relativa": 0.01,
            "referencia": "Fonte oficial",
        }
    ]
    return e


def test_criterio_de_entrada_cumpre():
    assert ent.criterio_de_entrada(_espelho_publicavel(), REGISTRO) == []


@pytest.mark.parametrize(
    "mudar, registro, codigo",
    [
        (lambda e: e.update(conferencias=[]), REGISTRO, "D7.2"),
        (lambda e: e["conferencias"][0].update(referencia=" "), REGISTRO, "D7.2"),
        (
            lambda e: e["conferencias"][0].update(tolerancia_relativa=0.06),
            REGISTRO,
            "D7.2",
        ),
        (lambda e: e["fonte"].update(orgao=""), REGISTRO, "D7.3"),
        (lambda e: None, None, "D7.3"),
        (lambda e: e["fonte"].update(redistribuicao="restrita"), REGISTRO, "D7.3"),
        (lambda e: e["fonte"].update(licenca="CC BY-ND 3.0"), REGISTRO, "D7.3"),
        (lambda e: None, {"licenca": "Creative Commons Sem Derivações"}, "D7.3"),
        (
            lambda e: e["fonte"].update(licenca="Todos os direitos reservados"),
            REGISTRO,
            "D7.3",
        ),
        (lambda e: e["limites"].update(max_linhas_tabela=5_000_001), REGISTRO, "D7.4"),
    ],
)
def test_criterio_de_entrada_recusa(mudar, registro, codigo):
    e = _espelho_publicavel()
    mudar(e)
    motivos = ent.criterio_de_entrada(e, registro)
    assert motivos and any(m.startswith(codigo) for m in motivos), motivos


def test_parecer_datado_libera_licenca_sem_derivacao():
    e = _espelho_publicavel()
    e["fonte"]["licenca"] = "CC BY-ND 3.0"
    e["fonte"]["parecer_licenca"] = {"data": "2026-11-26", "por": "dono", "nota": None}
    assert ent.criterio_de_entrada(e, REGISTRO) == []


def test_uso_restrito_a_fins_nao_comerciais_nao_e_reserva_de_direitos():
    e = _espelho_publicavel()
    e["fonte"]["licenca"] = "Uso restrito a fins não comerciais"
    assert ent.criterio_de_entrada(e, REGISTRO) == []


def test_criterio_de_entrada_igual_ao_do_espelho_das_declaracoes_reais():
    """As declarações publicadas do catálogo passam no critério com um registro qualquer."""
    for arquivo in sorted(PUBLICACAO.glob("*/*/conjunto.toml")):
        d = decl.carregar(arquivo)
        espelho = json.loads(json.dumps(d.espelho()))
        motivos = ent.criterio_de_entrada(espelho, {"licenca": d.fonte.licenca})
        if d.estado == "publicado":
            assert motivos == [], (d.id, motivos)


def test_fonte_restrita_no_registro_nao_publica_mesmo_com_declaracao_livre():
    motivos = ent.criterio_de_entrada(
        _espelho_publicavel(), {"licenca": "CC BY 4.0", "redistribuicao": "restrita"}
    )
    assert any("restrita no registro de fetchers" in m for m in motivos), motivos
    # `livre` no registro (ou sem o campo) passa
    assert (
        ent.criterio_de_entrada(_espelho_publicavel(), {"redistribuicao": "livre"})
        == []
    )


def test_adapter_a_mao_de_cs_ou_panel_recusa_e_o_de_ts_nao():
    e = _espelho_publicavel()
    assert ent.criterio_de_entrada(e, REGISTRO, ["ts"]) == []
    assert ent.criterio_de_entrada(e, REGISTRO, []) == []
    assert ent.criterio_de_entrada(e, REGISTRO, None) == []  # não se sabe: não recusa
    for tipos, dito in (
        (["cs"], "(cs)"),
        (["ts", "panel"], "(panel)"),
        (["cs", "panel"], "(cs, panel)"),
    ):
        motivos = ent.criterio_de_entrada(e, REGISTRO, tipos)
        assert any(f"tem adapter escrito à mão {dito}" in m for m in motivos), motivos


def _carga(**kw):
    base = {
        "assinatura": "abc",
        "periodo_max": "2025-06",
        "detalhes": {"conferencias": [{"ok": True}]},
    }
    return {**base, **kw}


def test_motivos_da_carga_cumpre():
    assert (
        ent.motivos_da_carga(
            registrado=True,
            visoes=[("UF", "publicacao.c_x_y_uf")],
            cargas={"UF": _carga()},
            tabela_existe={"UF": True},
        )
        == []
    )


@pytest.mark.parametrize(
    "registrado, cargas, existe, trecho",
    [
        (False, {}, {}, "não está no banco"),
        (False, {"UF": _carga()}, {"UF": True}, "não tem registro"),
        (True, {}, {}, "a visão UF não tem carga"),
        (
            True,
            {"UF": _carga(assinatura=" ")},
            {"UF": True},
            "sem assinatura ou periodo_max",
        ),
        (
            True,
            {"UF": _carga(periodo_max=None)},
            {"UF": True},
            "sem assinatura ou periodo_max",
        ),
        (True, {"UF": _carga()}, {"UF": False}, "não existe"),
        (True, {"UF": _carga(detalhes={})}, {"UF": True}, "não registrou conferência"),
        (
            True,
            {"UF": _carga(detalhes={"conferencias": [{"ok": True}, {"ok": False}]})},
            {"UF": True},
            "conferência que falhou",
        ),
    ],
)
def test_motivos_da_carga_recusa(registrado, cargas, existe, trecho):
    motivos = ent.motivos_da_carga(
        registrado=registrado,
        visoes=[("UF", "publicacao.c_x_y_uf")],
        cargas=cargas,
        tabela_existe=existe,
    )
    assert any(trecho in m for m in motivos), motivos
