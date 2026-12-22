"""Marts do Tesouro Direto (DuckDB) sobre um lake sintético TIPADO.

O Parquet é gravado com os tipos do contrato do fetcher (``quantilica.schema_version``
2): datas `date`, valores `decimal(18,2)`, taxas `float64`, idade `int32`, flags `bool`
e códigos `string`. O mart roda sobre views de Parquet, como no lake real.
"""

from __future__ import annotations

import tomllib
from datetime import date
from decimal import Decimal
from pathlib import Path

import duckdb
import pytest

ROOT = Path(__file__).resolve().parent.parent
PIPELINE = ROOT / "tesouro_direto" / "marts"

INVESTIDORES = {
    "colunas": [
        ("codigo_investidor", "VARCHAR"),
        ("data_adesao", "DATE"),
        ("estado_civil", "VARCHAR"),
        ("sexo", "VARCHAR"),
        ("profissao", "VARCHAR"),
        ("idade_investidor", "INTEGER"),
        ("sigla_uf", "VARCHAR"),
        ("conta_ativa", "BOOLEAN"),
        ("operou_ultimos_12_meses", "BOOLEAN"),
    ],
    "arquivos": {
        "investidores_2022.parquet": [
            (
                "1",
                date(2020, 3, 15),
                "Solteiro",
                "M",
                "Engenheiro",
                35,
                "SP",
                True,
                True,
            ),
            (
                "001",
                date(2021, 5, 7),
                "Casado",
                "M",
                "Engenheiro",
                7,
                "SP",
                True,
                False,
            ),
            ("2", date(2019, 1, 1), "Casado", "F", "Medica", 0, "RJ", False, False),
            (
                "3",
                date(2022, 2, 2),
                "Solteiro",
                "F",
                "Professora",
                -5,
                "RJ",
                True,
                True,
            ),
            (
                "abc",
                date(2021, 10, 10),
                "Viuvo",
                "M",
                "Professor",
                40,
                "MG",
                True,
                True,
            ),
            ("5", None, "Solteiro", "F", "Advogada", 28, None, None, True),
            ("8", date(2018, 5, 5), "Casado", "M", "Engenheiro", 71, "AM", True, False),
        ],
        "investidores_2023.parquet": [
            ("1", date(2020, 3, 15), "Casado", "M", "Engenheiro", 36, "SP", True, True),
            ("2", date(2019, 1, 1), None, "F", None, 1, None, False, False),
            (
                "11",
                date(2023, 1, 10),
                "Solteiro",
                "M",
                "Dentista",
                31,
                "BA",
                True,
                True,
            ),
        ],
    },
}
OPERACOES = {
    "colunas": [
        ("codigo_investidor", "VARCHAR"),
        ("data_operacao", "DATE"),
        ("tipo_titulo", "VARCHAR"),
        ("data_vencimento_titulo", "DATE"),
        ("valor_operacao", "DECIMAL(18,2)"),
        ("tipo_operacao", "VARCHAR"),
    ],
    "arquivos": {
        "operacoes_2024.parquet": [
            (
                "1",
                date(2024, 1, 15),
                "Tesouro Selic",
                date(2027, 3, 1),
                Decimal("21000.15"),
                "Compra",
            ),
            (
                "001",
                date(2024, 1, 20),
                "Tesouro Selic",
                date(2027, 3, 1),
                Decimal("28000.20"),
                "Compra",
            ),
            (
                "3",
                date(2024, 2, 2),
                "NTN-B1",
                date(2049, 12, 15),
                Decimal("100.00"),
                "Compra",
            ),
            (
                "3",
                date(2024, 2, 4),
                "NTN-B1",
                date(2048, 12, 15),
                Decimal("7.25"),
                "Compra",
            ),
            (
                "4",
                date(2024, 2, 5),
                "Tesouro Prefixado",
                date(2027, 1, 1),
                None,
                "Venda",
            ),
            (
                "4",
                date(2024, 2, 5),
                "Tesouro Prefixado",
                None,
                Decimal("5.00"),
                "Venda",
            ),
            (
                "4",
                None,
                "Tesouro Prefixado",
                date(2027, 1, 1),
                Decimal("5.00"),
                "Venda",
            ),
            (
                "999",
                date(2024, 2, 5),
                "Tesouro Selic",
                date(2027, 3, 1),
                Decimal("8.00"),
                None,
            ),
        ],
    },
}
TAXAS = {
    "colunas": [
        ("tipo_titulo", "VARCHAR"),
        ("data_base", "DATE"),
        ("percentual_taxa_compra_manha", "DOUBLE"),
    ],
    "arquivos": {
        "taxas_2024.parquet": [
            ("Tesouro Selic 2027", date(2024, 1, 2), 0.05),
            ("Tesouro Selic 2029", date(2024, 1, 15), 0.07),
            ("Tesouro IPCA+ 2035", date(2024, 1, 20), 5.9),
            ("Tesouro IPCA+ com Juros Semestrais 2040", date(2024, 1, 21), 6.5),
            ("Tesouro Prefixado 2027", date(2024, 2, 5), 10.8),
            ("Tesouro Selic 2027", None, 0.1),
        ],
    },
}


@pytest.fixture(scope="module")
def lake(tmp_path_factory) -> Path:
    raiz = tmp_path_factory.mktemp("lake_td")
    for alias, spec in (
        ("investidores", INVESTIDORES),
        ("operacoes", OPERACOES),
        ("taxas", TAXAS),
    ):
        pasta = raiz / alias
        pasta.mkdir()
        for arquivo, linhas in spec["arquivos"].items():
            con = duckdb.connect()
            cols = ", ".join(f"{n} {t}" for n, t in spec["colunas"])
            con.execute(f"CREATE TABLE t ({cols})")
            con.executemany(
                f"INSERT INTO t VALUES ({','.join('?' * len(spec['colunas']))})", linhas
            )
            con.execute(f"COPY t TO '{pasta / arquivo}' (FORMAT parquet)")
            con.close()
    return raiz


def _conexao(lake: Path) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("CREATE SCHEMA tesouro_direto")
    for alias in ("investidores", "operacoes", "taxas"):
        con.execute(
            f"CREATE VIEW tesouro_direto.{alias} AS SELECT *, filename AS _arquivo "
            f"FROM read_parquet('{lake / alias}/*.parquet', filename=true)"
        )
    con.execute((PIPELINE / "prelude.sql").read_text(encoding="utf-8"))
    return con


def _mart(con, nome: str) -> list[tuple]:
    sql = (PIPELINE / f"{nome}.sql").read_text(encoding="utf-8").strip().rstrip(";")
    con.execute("SET TimeZone = 'UTC'")
    # TIMESTAMPTZ vira texto: o DuckDB do Python o devolve via pytz (não instalado)
    colunas = [(c[0], c[1]) for c in con.execute(f"DESCRIBE {sql}").fetchall()]
    selecao = ", ".join(
        f'CAST("{n}" AS VARCHAR) AS "{n}"' if t.startswith("TIMESTAMP") else f'"{n}"'
        for n, t in colunas
    )
    return sorted(con.execute(f"SELECT {selecao} FROM ({sql})").fetchall(), key=repr)


def _macro(con) -> list[tuple]:
    sql = (ROOT / "marts" / "macro_series.sql").read_text(encoding="utf-8")
    return con.execute(sql.strip().rstrip(";")).fetchall()


def test_marts_duckdb_do_toml_existem():
    tabelas = tomllib.loads((PIPELINE / "transform.toml").read_text(encoding="utf-8"))
    for t in tabelas["table"]:
        assert (PIPELINE / t["sql"]).is_file()


def test_totais(lake):
    con = _conexao(lake)
    # investidores: 1 (também "001"), 2, 3, 5, 8, 11 e os que só aparecem em
    # operações (4, 999); "abc" não é código numérico. Ativos: 1, 3, 8 e 11
    # (conta_ativa verdadeira; o 5 tem a flag nula). Operações válidas: seis das oito.
    assert _mart(con, "mart_microdata_totais") == [(8, 4, 6)]


def test_atributos_do_investidor_vem_do_arquivo_mais_recente(lake):
    con = _conexao(lake)
    linhas = con.execute(
        "SELECT investor_id, marital_status, gender, profession, age, state "
        "FROM td_investor ORDER BY 1"
    ).fetchall()
    por_id = {r[0]: r for r in linhas}
    # 2023 traz estado civil/idade novos para o 1; nulo não sobrescreve o valor de 2022
    assert por_id[1] == (1, "Casado", "M", "Engenheiro", 36, "SP")
    assert por_id[2] == (2, "Casado", "F", "Medica", 1, "RJ")
    # idade negativa não é idade; investidor só em operações entra com atributos nulos
    assert por_id[3][4] is None
    assert por_id[4] == (4, None, None, None, None, None)


def test_faixa_etaria_e_regiao(lake):
    con = _conexao(lake)
    assert _mart(con, "mv_investors_state_age") == [
        ("AM", "70+", 1),
        ("BA", "31-40", 1),
        ("RJ", "0-20", 1),
        ("SP", "31-40", 1),
    ]
    assert dict(_mart(con, "mv_investors_by_region")) == {
        "Nordeste": 1,
        "Norte": 1,
        "Sudeste": 3,
    }


def test_crescimento_por_mes_de_adesao(lake):
    con = _conexao(lake)
    meses = {m[:7]: n for m, n in _mart(con, "mv_investors_growth")}
    # o 1 está em dois arquivos com a mesma adesão; "001" tem outra e conta no seu mês
    assert meses["2020-03"] == 1
    assert meses["2021-05"] == 1
    assert meses["2019-01"] == 1  # o 2 aparece em dois arquivos, mas é um só investidor
    # adesão nula (investidor 5) e código não numérico ("abc") ficam de fora
    assert sorted(meses) == [
        "2018-05",
        "2019-01",
        "2020-03",
        "2021-05",
        "2022-02",
        "2023-01",
    ]


def test_operacoes_mensais_com_regra_da_ntnb1(lake):
    con = _conexao(lake)
    linhas = {
        (str(m)[:7], tipo, titulo): (n, v)
        for m, tipo, titulo, n, v in _mart(con, "mv_operations_monthly")
    }
    assert linhas[("2024-01", "Compra", "Tesouro Selic")] == (2, Decimal("49000.35"))
    # NTN-B1 vencendo em 15/12/2049 vira RendA+; em 2048, EducA+
    assert linhas[("2024-02", "Compra", "Tesouro RendA+")] == (1, Decimal("100.00"))
    assert linhas[("2024-02", "Compra", "Tesouro EducA+")] == (1, Decimal("7.25"))
    # tipo de operação nulo vira texto vazio; valor nulo não entra na soma
    assert linhas[("2024-02", "", "Tesouro Selic")] == (1, Decimal("8.00"))
    assert linhas[("2024-02", "Venda", "Tesouro Prefixado")] == (1, None)
    # sem data da operação ou sem vencimento, a operação é descartada
    assert sum(n for n, _ in linhas.values()) == 6


def test_macro_series_media_mensal_das_taxas(lake):
    con = _conexao(lake)
    assert _macro(con) == [
        (date(2024, 2, 1), None, None, 10.8),
        (date(2024, 1, 1), 0.06, 5.9, None),
    ]
