# ruff: noqa: E501
"""Confere as declarações de `publicacao/` (conjuntos tabulares publicados no portal).

Para cada `publicacao/<fonte>/<conjunto>/conjunto.toml` (e para o exemplo `_exemplo`):

* a declaração passa no validador estrito (`ferramentas/quantilica_publicacao/declaracao.py`,
  só biblioteca padrão), conferida contra o registro de fetchers (`QUANTILICA_REGISTRO`);
* as consultas rodam em DuckDB sobre Parquet sintético (`tests/lake_sintetico.py`) e devolvem
  exatamente as colunas e tipos do contrato, com chave única;
* a aritmética de cada regra de negócio (CAGED: dentro do prazo + fora do prazo - exclusões;
  DFP: consolidada, escala MIL, versão mais nova) sai nos números esperados;
* o espelho (`Declaracao.espelho()`, o JSON de `publicacao.conjunto.declaracao`) do exemplo é
  igual ao `publicacao/_exemplo.json` (o repositório do portal confere, em teste próprio,
  que a fixture dele é igual a este arquivo);
* nenhum arquivo do catálogo nem das ferramentas cita termos de operação interna (o repositório é público).
"""

from __future__ import annotations

import datetime as dt
import importlib.util
import json
import os
import re
import shutil
import sys
from pathlib import Path

import duckdb
import lake_sintetico as lake_mod
import pytest

ROOT = Path(__file__).resolve().parent.parent
PUBLICACAO = ROOT / "publicacao"
D = dt.date


FERRAMENTAS = ROOT / "ferramentas" / "quantilica_publicacao"

# O validador mora aqui, ao lado das declarações (`ferramentas/quantilica_publicacao/`).
# Carrega sob o nome `quantilica_publicacao` (a pasta de dados deste repositório também
# se chama `publicacao`).
_spec = importlib.util.spec_from_file_location(
    "quantilica_publicacao",
    FERRAMENTAS / "__init__.py",
    submodule_search_locations=[str(FERRAMENTAS)],
)
_pacote = importlib.util.module_from_spec(_spec)
sys.modules["quantilica_publicacao"] = _pacote
assert _spec and _spec.loader
_spec.loader.exec_module(_pacote)
from quantilica_publicacao import consulta as cons  # noqa: E402
from quantilica_publicacao import declaracao as dec  # noqa: E402


def _achar_registro() -> Path | None:
    """Registro de fetchers para conferir `fonte` e `redistribuicao` das declarações reais.

    `QUANTILICA_REGISTRO` aponta para um `registry.json` (na CI, o do índice público,
    baixado pelo workflow); sem ele, o `registry.json` de um checkout vizinho de desenvolvimento, se houver.
    """
    candidatos = []
    if os.environ.get("QUANTILICA_REGISTRO"):
        candidatos.append(Path(os.environ["QUANTILICA_REGISTRO"]))
    candidatos.append(ROOT.parent / "infra" / "registry.json")
    return next((c for c in candidatos if c.is_file()), None)


REGISTRO = _achar_registro()
if REGISTRO is None and os.environ.get("CI"):
    # Na CI, sem registro as declarações reais seriam validadas pela metade: falha.
    raise RuntimeError(
        "CI: defina QUANTILICA_REGISTRO (registry.json do índice público)"
    )
FONTES = dec.ler_registro(REGISTRO) if REGISTRO else None

REAIS = dec.declaracoes_do_catalogo(PUBLICACAO)
EXEMPLO = PUBLICACAO / "_exemplo" / "conjunto.toml"
TODAS = [*REAIS, EXEMPLO]


def _ids(caminhos: list[Path]) -> list[str]:
    return [f"{c.parent.parent.name}/{c.parent.name}" for c in caminhos]


def carregar(caminho: Path) -> dec.Declaracao:
    real = caminho != EXEMPLO
    return dec.carregar(caminho, fontes=FONTES if real else None)


def test_linha_de_comando_valida_o_catalogo_inteiro(capsys):
    """A varredura da pasta (o que a CI roda) ignora `_exemplo` e confere contra o registro."""
    args = [str(PUBLICACAO)] + (["--registro", str(REGISTRO)] if REGISTRO else [])
    assert dec.main(args) == 0
    saida = capsys.readouterr().out
    assert "ok  pdet/caged" in saida and "ok  cvm/dfp" in saida
    assert "ok  ons/carga-mensal" in saida and "ok  infosiga/sinistros" in saida
    assert "ok  inmet/bdmep-mensal" in saida
    assert "exemplo" not in saida
    assert dec.main([str(EXEMPLO)]) == 0


def test_o_catalogo_tem_caged_e_dfp():
    assert {c.parent.parent.name + "/" + c.parent.name for c in REAIS} >= {
        "pdet/caged",
        "cvm/dfp",
        "ons/carga-mensal",
        "infosiga/sinistros",
        "inmet/bdmep-mensal",
    }


@pytest.mark.parametrize("caminho", TODAS, ids=_ids(TODAS))
def test_declaracao_valida(caminho):
    d = carregar(caminho)
    assert d.schema_versao == dec.SCHEMA_VERSAO
    # a pasta é a identidade: publicacao/<fonte>/<conjunto>
    esperado = "exemplo/sinistros" if caminho == EXEMPLO else _ids([caminho])[0]
    assert d.id == esperado


@pytest.mark.parametrize("valor", [float("nan"), float("inf"), float("-inf")])
def test_numero_recusa_nan_e_infinito_mesmo_sem_limites(valor):
    """O TOML aceita ``nan`` e ``inf``; as comparações de intervalo não os pegam."""
    e = dec._Erros()
    assert dec._numero(e, {"x": valor}, "x", "c", padrao=1.0) == 1.0
    assert len(e.itens) == 1 and "finito" in e.itens[0] and e.itens[0].startswith("c.x")
    e = dec._Erros()
    assert dec._numero(e, {"x": valor}, "x", "c", minimo=0, maximo=1, padrao=0.5) == 0.5
    assert len(e.itens) == 1
    e = dec._Erros()
    assert dec._numero(e, {"x": 0.25}, "x", "c", minimo=0, maximo=1) == 0.25
    assert e.itens == []


def test_declaracao_com_nan_no_toml_e_recusada(tmp_path):
    destino = tmp_path / "exemplo"
    shutil.copytree(EXEMPLO.parent, destino)
    arq = destino / "conjunto.toml"
    texto = arq.read_text(encoding="utf-8")
    assert "queda_maxima_linhas = 0.2" in texto
    arq.write_text(
        texto.replace("queda_maxima_linhas = 0.2", "queda_maxima_linhas = nan"),
        encoding="utf-8",
    )
    with pytest.raises(dec.DeclaracaoInvalida, match="queda_maxima_linhas.*finito"):
        dec.carregar(arq)


def test_ids_e_tabelas_unicos():
    assert dec.tabelas_duplicadas(carregar(c) for c in TODAS) == []


@pytest.mark.parametrize("caminho", REAIS, ids=_ids(REAIS))
def test_conjunto_real_cumpre_o_criterio_de_entrada_declarativo(caminho):
    """Licença, atribuição e uma conferência com a fonte: sem isso não vira `publicado`."""
    d = carregar(caminho)
    assert d.fonte.licenca and d.fonte.atribuicao and d.fonte.orgao
    assert d.conferencias, "declare ao menos uma [[conferencia]] com valor da fonte"
    assert d.fonte.redistribuicao == "livre"


def test_atribuicao_do_caged_nao_diz_sem_restricao():
    caged = carregar(PUBLICACAO / "pdet" / "caged" / "conjunto.toml")
    texto = f"{caged.fonte.licenca} {caged.fonte.atribuicao}".lower()
    assert "sem restrição" not in texto and "sem restricao" not in texto
    assert "ministério do trabalho e emprego" in texto
    assert "dado público agregado" in texto


def test_licenca_e_atribuicao_da_dfp():
    dfp = carregar(PUBLICACAO / "cvm" / "dfp" / "conjunto.toml")
    assert dfp.fonte.licenca == "ODbL-1.0"
    assert "opendatacommons.org/licenses/odbl/1-0" in dfp.fonte.atribuicao
    assert "CVM" in dfp.fonte.atribuicao


# --- execução sobre Parquet sintético ----------------------------------------------


@pytest.fixture()
def lake(tmp_path: Path) -> Path:
    raiz = tmp_path / "l'ake"  # aspas no caminho: nada de interpolação frágil no SQL
    lake_mod.montar_caged(raiz)
    lake_mod.montar_dfp(raiz)
    lake_mod.montar_ons_carga(raiz)
    lake_mod.montar_infosiga(raiz)
    lake_mod.montar_inmet(raiz)
    lake_mod.montar_exemplo(raiz)
    return raiz


def rodar(caminho: Path, lake: Path):
    """Executa preparo e visões: `{nivel: (colunas, linhas)}` (e descartes em `nivel#`)."""
    d = carregar(caminho)
    sqls = cons.ler_sqls(caminho.parent, d)
    con = duckdb.connect()
    try:
        cons.preparar(con, d, sqls, lake)
        saida = {}
        for v in d.visoes:
            saida[v.nivel] = cons.executar_visao(con, d, v, sqls, lake)
            if v.descartes:
                saida[v.nivel + "#"] = cons.executar_visao(
                    con, d, v, sqls, lake, descartes=True
                )
    finally:
        con.close()
    return d, saida


@pytest.mark.parametrize("caminho", TODAS, ids=_ids(TODAS))
def test_consultas_cumprem_o_contrato_de_colunas_e_a_chave(caminho, lake):
    d, saida = rodar(caminho, lake)
    for v in d.visoes:
        colunas, linhas = saida[v.nivel]
        assert dec.conferir_colunas(d, v, colunas) == []
        assert linhas, f"visão {v.nivel} sem linhas no lake sintético"
        nomes = [c for c, _ in colunas]
        chave = ["entidade", "periodo", *[n for n in nomes if n.startswith("d_")]]
        pos = [nomes.index(c) for c in chave]
        vistos = {tuple(linha[i] for i in pos) for linha in linhas}
        assert len(vistos) == len(linhas), f"chave duplicada na visão {v.nivel}"
        if v.descartes:
            cols_d, _ = saida[v.nivel + "#"]
            assert dec.conferir_colunas(d, v, cols_d, descartes=True) == []


def test_caged_soma_mov_for_e_subtrai_exc(lake):
    d, saida = rodar(PUBLICACAO / "pdet" / "caged" / "conjunto.toml", lake)
    cols, linhas = saida["UF"]
    i = {c: k for k, (c, _) in enumerate(cols)}
    uf = {
        (r[i["periodo"]], r[i["entidade"]]): (
            r[i["m_admissoes"]],
            r[i["m_desligamentos"]],
            r[i["m_saldo"]],
        )
        for r in linhas
    }
    # SP 05: mov 5+1 adm e 2 des; for +2 adm e +1 des; exc -1 adm
    assert uf[(D(2026, 5, 1), "SP")] == (
        5 + 1 + 2 - 1,
        2 + 1,
        (5 + 1 + 2 - 1) - (2 + 1),
    )
    assert uf[(D(2026, 5, 1), "RJ")] == (2, 3, -1)
    # SP 06: 3 adm + 1 adm de município fora do padrão (a UF vale), 1 des
    assert uf[(D(2026, 6, 1), "SP")] == (3 + 1, 1, 3)
    assert uf[(D(2026, 6, 1), "RJ")] == (1, 1, 0)
    assert len(uf) == 4
    assert all(isinstance(r[i["m_saldo"]], int) for r in linhas)
    _, mun = saida["MUN"]
    im = {c: k for k, (c, _) in enumerate(saida["MUN"][0])}
    por_mun = {
        (r[im["periodo"]], r[im["entidade"]]): (
            r[im["m_admissoes"]],
            r[im["m_desligamentos"]],
        )
        for r in mun
    }
    assert por_mun[(D(2026, 5, 1), "355030")] == (5 + 2 - 1, 2 + 1)
    assert por_mun[(D(2026, 5, 1), "350950")] == (1, 0)
    assert all(
        m != "999999" and len(m) == 6 for _, m in por_mun
    )  # sem localização válida
    assert (D(2026, 6, 1), "35") not in por_mun  # município fora do padrão sai
    # nenhum saldo líquido nulo é gravado (HAVING)
    assert all(a or b for a, b in por_mun.values())


def test_caged_descartes_contam_o_que_ficou_de_fora(lake):
    _, saida = rodar(PUBLICACAO / "pdet" / "caged" / "conjunto.toml", lake)
    uf = {r[0]: (r[1], r[2]) for r in saida["UF#"][1]}
    # UF 99 (4 adm) em 2026-05; competência "2026" inválida (2 adm)
    assert uf == {"2026-05": (4, 0), "invalida": (2, 0)}
    mun = {r[0]: (r[1], r[2]) for r in saida["MUN#"][1]}
    # município 999999 (4 adm) em 05; "35" fora do padrão (1 adm) em 06; inválida (2 adm)
    assert mun == {"2026-05": (4, 0), "2026-06": (1, 0), "invalida": (2, 0)}


def test_dfp_prefere_consolidada_e_resolve_contas_por_setor(lake):
    d, saida = rodar(PUBLICACAO / "cvm" / "dfp" / "conjunto.toml", lake)
    cols, linhas = saida["CIA"]
    i = {c: k for k, (c, _) in enumerate(cols)}
    por = {(r[i["entidade"]], r[i["periodo"]].year): r for r in linhas}
    alfa, beta = "11111111000111", "22222222000122"
    banco, gama = "33333333000133", "44444444000144"

    def v(cnpj, conta):
        return por[(cnpj, 2024)][i["m_" + conta]]

    # consolidada vence a individual; MIL multiplica por 1000; PENÚLTIMO e dmpl ignorados
    assert v(alfa, "ativo_total") == 1_000_000.0
    assert por[(alfa, 2024)][i["a_consolidado"]] is True
    assert v(alfa, "patrimonio_liquido") == 400_000.0
    assert v(alfa, "receita") == 800_000.0
    assert v(alfa, "lucro_liquido") == 90_000.0  # não pega o "Lucro por Ação"
    assert v(alfa, "caixa_operacional") == 70_000.0
    # só individual: flag falsa, versão mais nova, DFC pelo método direto, 31/12
    assert v(beta, "ativo_total") == 60_000.0
    assert por[(beta, 2024)][i["a_consolidado"]] is False
    assert por[(beta, 2024)][i["a_encerramento"]] == D(2024, 12, 31)
    assert v(beta, "lucro_liquido") == 12_000.0
    assert v(beta, "caixa_operacional") == 30_000.0
    # banco: PL no 2.07 (o 2.03 é "Provisões"); UNIDADE não multiplica; sem receita: nulo
    assert v(banco, "patrimonio_liquido") == 3.0
    assert v(banco, "ativo_total") == 7.0
    assert v(banco, "receita") is None
    # exercício que fecha em 30/06: o ano do encerramento
    assert v(gama, "ativo_total") == 5_000.0
    assert por[(gama, 2024)][i["a_encerramento"]] == D(2024, 6, 30)
    assert por[(alfa, 2024)][i["periodo"]] == D(2024, 1, 1)
    assert len(por) == 4
    assert por[(alfa, 2024)][i["entidade_rotulo"]] == "ALFA SA"
    assert por[(alfa, 2024)][i["entidade_cd_cvm"]] == "000001"


def test_exemplo_exercita_dimensao_atributo_e_descartes(lake):
    d, saida = rodar(EXEMPLO, lake)
    cols, linhas = saida["MUN"]
    i = {c: k for k, (c, _) in enumerate(cols)}
    sp = [r for r in linhas if r[i["entidade"]] == "3550308"]
    assert {r[i["d_tipo_registro"]] for r in sp} == {"fatal", "nao_fatal"}
    fatal = next(r for r in sp if r[i["d_tipo_registro"]] == "fatal")
    assert fatal[i["m_sinistros"]] == 2 and fatal[i["m_vitimas_por_sinistro"]] == 2.0
    assert saida["MUN#"][1] == [("sem_municipio", 1)]


# --- ONS, carga mensal por subsistema -------------------------------------------------

ONS_TOML = PUBLICACAO / "ons" / "carga-mensal" / "conjunto.toml"


def test_ons_carga_tira_espacos_usa_o_primeiro_dia_e_o_nome_mais_recente(lake):
    d, saida = rodar(ONS_TOML, lake)
    cols, linhas = saida["SUBSISTEMA"]
    i = {c: k for k, (c, _) in enumerate(cols)}
    por = {(r[i["entidade"]], r[i["periodo"]]): r for r in linhas}
    # 'N ' e 'S ' viram 'N' e 'S'; o dia 31/01 vira o primeiro dia do mês
    assert {e for e, _ in por} == {"N", "NE", "S", "SE"}
    assert por[("N", D(2024, 1, 1))][i["m_carga"]] == 100.5
    assert por[("NE", D(2024, 1, 1))][i["m_carga"]] == 200.25
    assert por[("S", D(2024, 2, 1))][i["m_carga"]] == 310.0
    assert all(p.day == 1 for _, p in por)
    # o nome é o da linha mais recente, em todas as linhas da entidade
    assert {r[i["entidade_rotulo"]] for r in linhas if r[i["entidade"]] == "SE"} == {
        "Sudeste/Centro-Oeste"
    }
    assert {r[i["entidade_rotulo"]] for r in linhas if r[i["entidade"]] == "N"} == {
        "Norte"
    }
    assert all(isinstance(r[i["m_carga"]], float) for r in linhas)
    # a soma dos quatro subsistemas é a carga do SIN (a medida é aditiva)
    assert d.medidas[0].aditiva
    sin = sum(v[i["m_carga"]] for (_, p), v in por.items() if p == D(2024, 1, 1))
    assert sin == 100.5 + 200.25 + 300.0 + 400.0


def test_ons_carga_deixa_de_fora_o_mes_que_o_ons_ainda_nao_apurou(lake):
    _, saida = rodar(ONS_TOML, lake)
    cols, linhas = saida["SUBSISTEMA"]
    i = {c: k for k, (c, _) in enumerate(cols)}
    periodos = {r[i["periodo"]] for r in linhas}
    # 2024-03 (um subsistema zerado), 2024-04 (todos zerados) e 2024-05 (valor ausente) saem
    assert periodos == {D(2024, 1, 1), D(2024, 2, 1)}
    assert len(linhas) == 8
    assert all(r[i["m_carga"]] > 0 for r in linhas)


def test_ons_carga_declara_licenca_entidade_guardas_e_conferencias():
    d = carregar(ONS_TOML)
    assert d.estado in ("rascunho", "publicado")
    assert d.fonte.licenca == "Creative Commons Atribuição (CC BY)"
    assert "dados.ons.org.br/dataset/carga-mensal" in d.fonte.atribuicao
    assert d.entidade.tipo == "identificador" and d.entidade.qualifier == "subsistema"
    assert [v.nivel for v in d.visoes] == ["SUBSISTEMA"]
    assert [m.unidade for m in d.medidas] == ["MWmed"]
    # o piso de cobertura é o número de subsistemas e a série começa em 2000-01
    assert d.guardas.cobertura_minima_entidades == 4
    assert d.guardas.periodos_continuos and d.guardas.periodo_inicial == "2000-01"
    # uma conferência por entidade e a soma dos subsistemas, ambas do mesmo mês
    assert {(c.entidade, c.periodo) for c in d.conferencias} == {
        ("SE", "2019-06"),
        ("", "2019-06"),
    }
    soma = next(c for c in d.conferencias if not c.entidade)
    se = next(c for c in d.conferencias if c.entidade == "SE")
    assert se.valor < soma.valor < 100_000  # um subsistema cabe dentro do SIN


# --- Infosiga, sinistros por município e mês ----------------------------------------

INFOSIGA_TOML = PUBLICACAO / "infosiga" / "sinistros" / "conjunto.toml"
SP, CAMP, ADAM = "3550308", "3509502", "3500105"


def _infosiga(lake):
    d, saida = rodar(INFOSIGA_TOML, lake)
    cols, linhas = saida["MUN"]
    i = {c: k for k, (c, _) in enumerate(cols)}
    por = {
        (r[i["entidade"]], r[i["periodo"]], r[i["d_tipo_registro"]]): {
            m: r[i["m_" + m]] for m in ("sinistros", "obitos", "feridos_graves", "feridos_leves")
        }
        for r in linhas
    }
    return d, saida, cols, linhas, por


def test_infosiga_conta_por_municipio_mes_e_tipo(lake):
    _, _, _, _, por = _infosiga(lake)
    assert por[(SP, D(2018, 12, 1), "fatal")] == {
        "sinistros": 1, "obitos": 1, "feridos_graves": 1, "feridos_leves": 0,
    }  # fmt: skip
    # contagem nula na fonte é zero; os dois sinistros fatais de Campinas somam 1 + 1 e 2 mortes
    assert por[(CAMP, D(2019, 2, 1), "fatal")] == {
        "sinistros": 2, "obitos": 2, "feridos_graves": 0, "feridos_leves": 1,
    }  # fmt: skip
    assert por[(SP, D(2019, 1, 1), "nao_fatal")] == {
        "sinistros": 1, "obitos": 0, "feridos_graves": 1, "feridos_leves": 2,
    }  # fmt: skip
    assert por[(SP, D(2019, 2, 1), "nao_fatal")] == {
        "sinistros": 1, "obitos": 0, "feridos_graves": 2, "feridos_leves": 1,
    }  # fmt: skip
    assert por[(CAMP, D(2019, 2, 1), "notificacao")]["sinistros"] == 1
    assert all(
        isinstance(v, int) for medidas in por.values() for v in medidas.values()
    )


def test_infosiga_grade_tem_zero_e_so_comeca_no_primeiro_mes_do_tipo(lake):
    _, _, _, linhas, por = _infosiga(lake)
    # município sem registro no mês é zero (não falta), em todo município que aparece
    assert por[(ADAM, D(2018, 12, 1), "fatal")]["sinistros"] == 0
    assert por[(ADAM, D(2019, 1, 1), "nao_fatal")]["sinistros"] == 0
    assert por[(SP, D(2019, 2, 1), "notificacao")]["sinistros"] == 0
    # fatal desde 2018-12 (o de 2014-12 fica de fora), não fatal desde 2019-01, notificação desde 2019-02
    inicio = {
        tipo: min(p for (_, p, t) in por if t == tipo)
        for tipo in ("fatal", "nao_fatal", "notificacao")
    }
    assert inicio == {
        "fatal": D(2018, 12, 1),
        "nao_fatal": D(2019, 1, 1),
        "notificacao": D(2019, 2, 1),
    }
    # 3 municípios x (3 meses fatais + 2 não fatais + 1 notificação)
    assert len(linhas) == 3 * (3 + 2 + 1)
    assert {e for (e, _, _) in por} == {SP, CAMP, ADAM}
    assert all(len(e) == 7 and e.startswith("35") for (e, _, _) in por)
    assert all(p.day == 1 for (_, p, _) in por)


def test_infosiga_total_da_visao_e_o_do_lake_menos_os_descartes(lake):
    _, saida, _, _, por = _infosiga(lake)
    assert sum(v["sinistros"] for v in por.values()) == 8 - 1  # 12 linhas: 1 de 2014 e 4 descartadas
    assert sum(v["obitos"] for v in por.values()) == 1 + 2
    desc = {r[0]: r[1:] for r in saida["MUN#"][1]}
    # (sinistros, obitos, feridos graves, feridos leves)
    assert desc == {
        "antes_de_2015": (1, 1, 0, 0),
        "sem_municipio": (2, 1, 1, 0),  # outra UF e código sem 7 dígitos
        "sem_data": (1, 0, 0, 4),
        "tipo_desconhecido": (1, 1, 0, 0),
    }


def test_infosiga_nao_leva_logradouro_nem_coordenada_nem_id(lake):
    _, _, cols, _, _ = _infosiga(lake)
    nomes = {c for c, _ in cols}
    assert nomes == {
        "entidade", "periodo", "d_tipo_registro", "m_sinistros", "m_obitos",
        "m_feridos_graves", "m_feridos_leves",
    }  # fmt: skip
    # nem a SQL cita as colunas de local ou de pessoa do lake
    pasta = INFOSIGA_TOML.parent
    for sql in pasta.glob("*.sql"):
        texto = sql.read_text(encoding="utf-8").lower()
        # o cabeçalho diz que não sai; só importa o código
        codigo = "\n".join(
            linha for linha in texto.splitlines() if not linha.lstrip().startswith("--")
        )
        for proibida in ("logradouro", "latitude", "longitude", "id_sinistro", "hora_sinistro"):
            assert proibida not in codigo, f"{sql.name} usa {proibida}"


def test_infosiga_declara_licenca_territorio_dimensao_guardas_e_conferencia():
    d = carregar(INFOSIGA_TOML)
    assert d.estado == "rascunho"
    # a fonte não declara licença: o registro de fetchers e a declaração dizem a mesma coisa
    assert d.fonte.licenca.startswith("Sem licença declarada")
    assert "12.527/2011" in d.fonte.licenca and d.fonte.redistribuicao == "livre"
    assert "infosiga.detran.sp.gov.br" in d.fonte.atribuicao
    assert d.entidade.tipo == "territorio" and d.entidade.qualifier == "geo"
    # o Infosiga traz o IBGE de 7 dígitos
    assert [(v.nivel, v.chave) for v in d.visoes] == [("MUN", "ibge7")]
    assert [m.id for m in d.medidas] == ["sinistros", "obitos", "feridos_graves", "feridos_leves"]
    assert all(m.aditiva for m in d.medidas)
    (dim,) = d.dimensoes
    assert dim.id == "tipo_registro" and dim.padrao == "fatal"
    assert set(dim.valores) == {"fatal", "nao_fatal", "notificacao"}
    # a grade é completa: os 645 municípios de SP em todo mês desde 2015-01
    assert d.guardas.cobertura_minima_entidades == 645
    assert d.guardas.periodo_inicial == "2015-01" and d.guardas.periodos_continuos
    # as vítimas fatais mudam mais que as outras contagens entre versões da fonte (medido)
    assert "obitos" not in d.guardas.revisao_medidas
    (c,) = d.conferencias
    assert (c.nivel, c.medida, c.periodo) == ("MUN", "obitos", "2023-05")
    assert dict(c.dimensoes) == {"tipo_registro": "fatal"} and c.entidade == ""
    assert "portaldotransito.com.br" in c.referencia


# --- INMET, clima por estação e mês --------------------------------------------------

INMET_TOML = PUBLICACAO / "inmet" / "bdmep-mensal" / "conjunto.toml"


def _inmet(lake, fuso: str | None = None):
    """A visão `ESTACAO`; `fuso` muda o fuso da sessão do DuckDB (não pode mudar o resultado)."""
    d = carregar(INMET_TOML)
    sqls = cons.ler_sqls(INMET_TOML.parent, d)
    con = duckdb.connect()
    try:
        if fuso:
            con.execute(f"SET TimeZone='{fuso}'")
        cons.preparar(con, d, sqls, lake)
        cols, linhas = cons.executar_visao(con, d, d.visoes[0], sqls, lake)
    finally:
        con.close()
    i = {c: k for k, (c, _) in enumerate(cols)}
    return d, cols, linhas, {(r[i["entidade"]], r[i["periodo"]]): (r, i) for r in linhas}


def test_inmet_resume_a_hora_em_medias_somas_e_extremos(lake):
    _, _, linhas, por = _inmet(lake)
    assert {(e, p) for (e, p) in por} == {
        ("A001", D(2023, 1, 1)),
        ("A001", D(2023, 2, 1)),
        ("A701", D(2023, 1, 1)),
    }
    r, i = por[("A001", D(2023, 1, 1))]
    assert r[i["m_horas_observadas"]] == 3
    assert r[i["m_precipitacao"]] == 3.5  # soma das horas com valor (a nula fica de fora)
    assert r[i["m_temperatura_media"]] == pytest.approx((20 + 24 + 30) / 3)
    assert r[i["m_temperatura_maxima"]] == 31.0 and r[i["m_temperatura_minima"]] == 18.0
    assert r[i["m_umidade_media"]] == 75.0  # média das duas horas com valor
    assert r[i["m_vento_velocidade_media"]] == pytest.approx(2.0)
    assert (r[i["a_uf"]], r[i["a_regiao"]]) == ("DF", "CO")
    r, i = por[("A001", D(2023, 2, 1))]
    assert r[i["m_precipitacao"]] == 0.0  # zero medido é zero
    assert r[i["m_vento_velocidade_media"]] is None  # nenhuma hora com valor: nulo, nunca zero
    assert all(isinstance(x[1], dt.date) and x[1].day == 1 for x in [(0, p) for _, p in por])
    assert len(linhas) == 3


def test_inmet_nunca_inventa_zero_para_medida_nao_observada(lake):
    _, _, _, por = _inmet(lake)
    r, i = por[("A701", D(2023, 1, 1))]
    assert r[i["m_horas_observadas"]] == 2
    assert r[i["m_precipitacao"]] is None  # a estação nunca mediu chuva no mês
    assert r[i["m_temperatura_media"]] == 20.0


@pytest.mark.parametrize("fuso", [None, "America/Sao_Paulo", "Asia/Tokyo"])
def test_inmet_mes_e_o_da_hora_utc_em_qualquer_fuso_da_sessao(lake, fuso):
    """A hora 00:00 UTC de 1º/jan é janeiro; no fuso do Brasil seria 31/dez (mês anterior)."""
    _, _, _, por = _inmet(lake, fuso)
    assert ("A001", D(2022, 12, 1)) not in por and ("A001", D(2023, 1, 1)) in por
    assert por[("A001", D(2023, 1, 1))][0][por[("A001", D(2023, 1, 1))][1]["m_horas_observadas"]] == 3


def test_inmet_nome_e_o_mais_recente_sem_espaco_e_igual_em_todo_mes(lake):
    _, _, linhas, por = _inmet(lake)
    for (e, _), (r, i) in por.items():
        if e == "A001":
            assert r[i["entidade_rotulo"]] == "BRASILIA"
    assert {r[1] for r in linhas if r[0] == "A701"} == {"SAO PAULO - MIRANTE"}


def test_inmet_posicao_da_estacao_e_a_do_cadastro_mais_recente_igual_em_todo_mes(lake):
    """Latitude, longitude e altitude são da estação: um valor, o da linha mais recente que o tem."""
    _, _, linhas, por = _inmet(lake)
    valores = {}
    for (e, _), (r, i) in por.items():
        v = (r[i["entidade_latitude"]], r[i["entidade_longitude"]], r[i["entidade_altitude"]])
        assert valores.setdefault(e, v) == v  # igual em todos os meses da estação
    assert valores["A001"] == (-15.79, -47.93, 1161.5)  # a posição mudou: vale a mais recente
    # a última linha da A701 não tem altitude: vale a última que tem, nunca nulo nem zero
    assert valores["A701"] == (-23.49, -46.62, 785.64)
    assert len(linhas) == 3


def test_inmet_contrato_de_colunas_traz_a_posicao_da_estacao(lake):
    d, cols, _, _ = _inmet(lake)
    assert dec.conferir_colunas(d, d.visoes[0], cols) == []
    assert {"entidade_latitude", "entidade_longitude", "entidade_altitude"} <= {c for c, _ in cols}


def test_inmet_declara_estacao_atributos_licenca_e_guardas():
    d = carregar(INMET_TOML)
    assert d.estado == "rascunho"
    assert d.entidade.tipo == "identificador" and d.entidade.qualifier == "estacao"
    assert [v.nivel for v in d.visoes] == ["ESTACAO"]
    assert {a.id for a in d.atributos} == {"uf", "regiao"}
    assert [(a.id, a.tipo) for a in d.atributos_entidade] == [
        ("latitude", "double"),
        ("longitude", "double"),
        ("altitude", "double"),
    ]
    assert d.fonte.licenca.startswith("Sem licença declarada") and d.fonte.redistribuicao == "livre"
    assert "portal.inmet.gov.br" in d.fonte.atribuicao
    assert d.guardas.periodo_inicial == "2000-05" and d.guardas.periodos_continuos
    assert d.preliminar and d.preliminar.ultimos_periodos == 1


# --- cópias divergentes da DFP: moda, tabela de correções e auditoria ----------------

DFP_TOML = PUBLICACAO / "cvm" / "dfp" / "conjunto.toml"
AUTOMOB, ENGELHART = "35654688000108", "14796754000104"
BRASIL_TERRENOS, REVEE, ZETA, ETA = (
    "20961867000110",
    "52810883000107",
    "55555555000155",
    "66666666000166",
)


def rodar_dfp_copias(tmp_path: Path, **valores):
    """Executa a DFP real (com o `correcoes.csv` real) sobre cópias sintéticas.

    Devolve `({(cnpj, exercício): {medida: valor}}, [(tipo, chave, detalhe)])`.
    """
    raiz = tmp_path / "lake"
    lake_mod.montar_dfp_copias(raiz, **valores)
    d = carregar(DFP_TOML)
    sqls = cons.ler_sqls(DFP_TOML.parent, d)
    con = duckdb.connect()
    try:
        cons.preparar(con, d, sqls, raiz)
        cols, linhas = cons.executar_visao(con, d, d.visoes[0], sqls, raiz)
        achados = cons.auditar(con, d, sqls, raiz)
    finally:
        con.close()
    i = {c: k for k, (c, _) in enumerate(cols)}
    por = {
        (r[i["entidade"]], r[i["periodo"]].year): {
            m.id: r[i["m_" + m.id]] for m in d.medidas
        }
        for r in linhas
    }
    return por, achados


def test_dfp_copias_divergentes_as_seis_celulas_saem_com_o_valor_oficial(tmp_path):
    por, _ = rodar_dfp_copias(tmp_path)
    assert por[(AUTOMOB, 2023)]["lucro_liquido"] == 89_403_000.0
    assert por[(ENGELHART, 2023)]["patrimonio_liquido"] == 10_919_081_000.0  # o menor
    assert por[(BRASIL_TERRENOS, 2025)]["patrimonio_liquido"] == 4_471_389_000.0
    assert por[(BRASIL_TERRENOS, 2025)]["caixa_operacional"] == 313_156_000.0
    assert por[(REVEE, 2023)]["receita"] == 0.0
    assert por[(REVEE, 2023)]["lucro_liquido"] == 0.0


def test_dfp_moda_sem_correcao_e_empate_pelo_maior(tmp_path):
    por, _ = rodar_dfp_copias(tmp_path)
    assert por[(ETA, 2023)]["ativo_total"] == 500_000.0  # cópias idênticas: inofensivas
    assert por[(ZETA, 2023)]["ativo_total"] == 200_000.0  # empate sem correção: o maior
    # a moda vale quando a correção não vale: três cópias, duas iguais, e a de fora é a MAIOR
    # (o valor oficial da correção não está entre as cópias: ela fica inerte, a moda decide)
    por, achados = rodar_dfp_copias(
        tmp_path / "b", brasil_pl=(5, 5, 9), revee=(7, 7, 9)
    )
    assert por[(BRASIL_TERRENOS, 2025)]["patrimonio_liquido"] == 5_000.0
    assert por[(REVEE, 2023)]["receita"] == 7.0
    assert any(
        t == "correcao_sem_efeito" and "patrimonio_liquido" in c for t, c, _ in achados
    )


def test_dfp_auditoria_conta_aplicadas_e_avisa_so_o_empate_sem_correcao(tmp_path):
    _, achados = rodar_dfp_copias(tmp_path)
    por_tipo: dict[str, list[tuple[str, str]]] = {}
    for tipo, chave, detalhe in achados:
        por_tipo.setdefault(tipo, []).append((chave, detalhe))
    assert [c for c, _ in por_tipo["ambigua"]] == [
        f"{ZETA} 2023 ativo_total consolidada"
    ]
    assert "100000 / 200000" in por_tipo["ambigua"][0][1]
    assert len(por_tipo["correcao_aplicada"]) == 6
    assert "correcao_sem_efeito" not in por_tipo
    aplicada = dict(por_tipo["correcao_aplicada"])
    assert "ID_DOC 141876" in aplicada[f"{AUTOMOB} 2023 lucro_liquido consolidada"]


def test_dfp_correcao_inerte_quando_a_cvm_limpa_o_arquivo_ou_o_valor_mudou(tmp_path):
    # Automob: a CVM limpou o arquivo (uma só cópia); Engelhart: o valor oficial sumiu
    por, achados = rodar_dfp_copias(
        tmp_path, automob=(89403,), engelhart=(10919083, 10919084)
    )
    assert por[(AUTOMOB, 2023)]["lucro_liquido"] == 89_403_000.0  # o que o lake traz
    assert (
        por[(ENGELHART, 2023)]["patrimonio_liquido"] == 10_919_084_000.0
    )  # empate: o maior
    sem_efeito = {c: d for t, c, d in achados if t == "correcao_sem_efeito"}
    assert (
        "não deixou mais de um valor"
        in sem_efeito[f"{AUTOMOB} 2023 lucro_liquido consolidada"]
    )
    assert (
        "não está entre as cópias"
        in sem_efeito[f"{ENGELHART} 2023 patrimonio_liquido individual"]
    )
    # a correção inerte NUNCA inventa valor; o empate novo (Engelhart) volta como ambíguo
    ambiguas = {c for t, c, _ in achados if t == "ambigua"}
    assert f"{ENGELHART} 2023 patrimonio_liquido individual" in ambiguas
    assert f"{ZETA} 2023 ativo_total consolidada" in ambiguas


def test_dfp_correcao_de_celula_que_saiu_da_selecao_e_avisada(tmp_path):
    # sem nenhuma cópia da Revee no lake: as duas correções dela ficam sem célula
    por, achados = rodar_dfp_copias(tmp_path, revee=())
    assert (REVEE, 2023) not in por
    motivos = [d for t, c, d in achados if t == "correcao_sem_efeito" and REVEE in c]
    assert len(motivos) == 2 and all("não está na seleção" in m for m in motivos)


def test_dfp_correcoes_csv_cumpre_o_formato_e_a_conferencia_da_automob():
    d = carregar(DFP_TOML)
    assert d.correcoes == "correcoes.csv" and d.auditoria == "dfp_auditoria.sql"
    tabela, erros = dec.ler_correcoes(
        (DFP_TOML.parent / "correcoes.csv").read_text("utf-8")
    )
    assert erros == [] and len(tabela.linhas) == 6
    assert tabela.chaves == ("cnpj", "exercicio", "medida", "demonstracao")
    assert any(
        c.entidade == AUTOMOB and c.medida == "lucro_liquido" and c.valor == 89_403_000
        for c in d.conferencias
    )


# --- espelho e exemplo dourado -----------------------------------------------------


def test_espelho_do_exemplo_e_igual_ao_json_dourado():
    esperado = json.loads((PUBLICACAO / "_exemplo.json").read_text(encoding="utf-8"))
    assert carregar(EXEMPLO).espelho() == esperado


def test_todos_os_espelhos_tem_as_mesmas_chaves():
    ouro = json.loads((PUBLICACAO / "_exemplo.json").read_text(encoding="utf-8"))
    for c in TODAS:
        e = carregar(c).espelho()
        # `atributos_entidade` só existe quando o conjunto o declara (o espelho dos demais, e o
        # hash que o carregador compara, não mudam); as outras chaves são sempre as mesmas
        assert set(e) - {"atributos_entidade"} == set(ouro), c
        assert ("atributos_entidade" in e) == bool(carregar(c).atributos_entidade), c
        assert set(e["fonte"]) == set(ouro["fonte"])
        assert set(e["tempo"]) == set(ouro["tempo"])
        assert set(e["guardas"]) == set(ouro["guardas"])
        assert set(e["limites"]) == set(ouro["limites"])
        for bloco in ("visoes", "medidas"):
            assert set(e[bloco][0]) == set(ouro[bloco][0]), (c, bloco)


# --- notas condicionais -------------------------------------------------------------


def test_dfp_tem_a_nota_do_exercicio_fora_de_31_12_como_condicional():
    d = carregar(PUBLICACAO / "cvm" / "dfp" / "conjunto.toml")
    assert d.notas == ()  # nada fixo: o aviso só aparece quando o corte o merece
    (nota,) = d.espelho()["notas_condicionais"]
    assert nota["quando"] == {
        "tipo": "atributo",
        "id": "encerramento",
        "operador": "diferente_de",
        "valor": "12-31",
    }
    assert nota["substantivo"] == ["companhia", "companhias"]
    assert nota["texto"].startswith(
        "Exercício social que não fecha em 31/12: encerrado em "
    )
    assert "{valores}" in nota["texto"]


def test_caged_leva_a_nota_de_preliminar_como_oracao_que_completa_a_frase():
    d = carregar(PUBLICACAO / "pdet" / "caged" / "conjunto.toml")
    assert d.notas_condicionais == ()
    assert d.preliminar.nota == "ainda recebem movimentações fora do prazo e exclusões."


def test_exemplo_exercita_a_nota_condicional_com_e_sem_marcador():
    d = carregar(EXEMPLO)
    assert [n.quando.tipo for n in d.notas_condicionais] == ["atributo", "dimensao"]
    assert "{n}" in d.notas_condicionais[0].texto
    assert d.notas_condicionais[0].substantivo == ("território", "territórios")
    assert d.notas_condicionais[1].substantivo is None


# --- repositório público -------------------------------------------------------------


def _termos_internos() -> re.Pattern[str] | None:
    """Padrões proibidos, lidos de `HYGIENE_TERMS` (o segredo da organização).

    A lista dos termos de operação interna não pode morar num repositório público: na CI
    ela chega pelo segredo `HYGIENE_TERMS` (o mesmo do workflow `public-hygiene.yml`), um
    padrão por linha; linhas vazias, comentários (`#...`) e o separador `#--arquivos--`
    não contam. Sem a variável (execução local, PR de fork) devolve `None`.
    """
    bruto = os.environ.get("HYGIENE_TERMS", "")
    padroes = [
        linha.strip()
        for linha in bruto.splitlines()
        if linha.strip() and not linha.strip().startswith("#")
    ]
    if not padroes:
        return None
    return re.compile("|".join(f"(?:{p})" for p in padroes), re.IGNORECASE)


def test_termos_internos_le_a_lista_do_ambiente(monkeypatch):
    monkeypatch.delenv("HYGIENE_TERMS", raising=False)
    assert _termos_internos() is None
    monkeypatch.setenv(
        "HYGIENE_TERMS", "alfa\\b\n\n#--arquivos--\nbeta\n# comentário\n"
    )
    termos = _termos_internos()
    assert termos is not None
    assert termos.search("o Alfa saiu") and termos.search("BETA")
    assert termos.search("gama") is None and termos.search("alfabeto") is None


def test_catalogo_nao_cita_termos_de_operacao_interna():
    termos = _termos_internos()
    if termos is None:
        pytest.skip(
            "HYGIENE_TERMS indisponível: a lista de termos vem do segredo da CI"
        )
    arquivos = [
        a
        for pasta, sufixos in (
            (PUBLICACAO, {".toml", ".sql", ".md", ".json", ".csv"}),
            (FERRAMENTAS, {".py", ".sql"}),
        )
        for a in sorted(pasta.rglob("*"))
        if a.is_file() and a.suffix in sufixos
    ]
    assert arquivos
    for arq in arquivos:
        achado = termos.search(arq.read_text(encoding="utf-8"))
        assert achado is None, (
            f"{arq.relative_to(ROOT)}: termo interno {achado.group(0)!r}"
        )
