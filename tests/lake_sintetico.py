# ruff: noqa: E501
"""Lake sintético (Parquet em pasta temporária) com os mesmos nomes e colunas do real.

Usado pelos testes das declarações em `publicacao/`. Todas as colunas são texto (como
as views do lake), salvo as que o próprio Parquet real traz com outro tipo.
"""

from __future__ import annotations

from pathlib import Path

import duckdb


def parquet(destino: Path, colunas: list[str], linhas: list[tuple]) -> None:
    destino.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute(f"CREATE TABLE t ({', '.join(c + ' VARCHAR' for c in colunas)})")
    for linha in linhas:
        con.execute(
            f"INSERT INTO t VALUES ({','.join('?' * len(colunas))})", list(linha)
        )
    con.execute("COPY t TO '" + str(destino).replace("'", "''") + "' (FORMAT parquet)")
    con.close()


_CAGED_DDL = (
    "competencia_movimentacao DATE, codigo_uf VARCHAR, "
    "codigo_municipio_ibge_6 VARCHAR, saldo_movimentacao INTEGER"
)


def _mov(comp: str | None, uf: str, mun: str, saldo: int, n: int) -> list[tuple]:
    return [(comp, uf, mun, saldo)] * n


def montar_caged(lake: Path) -> None:
    """2026-05/06 em SP e RJ, com fora do prazo, exclusão e registros sem localização."""
    base = lake / "pdet"
    parquet_tipado(
        base / "novo-caged-mov/ano=2026/mes=05/m.parquet",
        _CAGED_DDL,
        _mov("2026-05-01", "35", "355030", 1, 5)
        + _mov("2026-05-01", "35", "355030", -1, 2)
        + _mov("2026-05-01", "35", "350950", 1, 1)
        + _mov("2026-05-01", "33", "330455", 1, 2)
        + _mov("2026-05-01", "33", "330455", -1, 3)
        + _mov("2026-05-01", "99", "999999", 1, 4),  # UF e município ignorados
    )
    parquet_tipado(
        base / "novo-caged-mov/ano=2026/mes=06/m.parquet",
        _CAGED_DDL,
        _mov("2026-06-01", "35", "355030", 1, 3)
        + _mov("2026-06-01", "35", "355030", -1, 1)
        + _mov("2026-06-01", "33", "330455", 1, 1)
        + _mov("2026-06-01", "33", "330455", -1, 1)
        + _mov(None, "35", "355030", 1, 2)  # competência inválida (nula)
        + _mov("2026-06-01", "35", "35", 1, 1),  # município fora do padrão (UF válida)
    )
    # fora do prazo, declarado em 06, do evento de 05: SP/São Paulo +2 adm +1 des
    parquet_tipado(
        base / "novo-caged-for/ano=2026/mes=06/f.parquet",
        _CAGED_DDL,
        _mov("2026-05-01", "35", "355030", 1, 2)
        + _mov("2026-05-01", "35", "355030", -1, 1),
    )
    # exclusão de 1 admissão de 05 em SP/São Paulo
    parquet_tipado(
        base / "novo-caged-exc/ano=2026/mes=06/e.parquet",
        _CAGED_DDL,
        _mov("2026-05-01", "35", "355030", 1, 1),
    )


def parquet_tipado(destino: Path, ddl: str, linhas: list[tuple]) -> None:
    destino.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute(f"CREATE TABLE t ({ddl})")
    if linhas:
        n = len(linhas[0])
        con.executemany(f"INSERT INTO t VALUES ({','.join('?' * n)})", linhas)
    con.execute("COPY t TO '" + str(destino).replace("'", "''") + "' (FORMAT parquet)")
    con.close()


_DFP_DDL = (
    "cnpj VARCHAR, data_referencia_documento DATE, versao INTEGER, "
    "nome_companhia VARCHAR, codigo_cvm VARCHAR, moeda VARCHAR, escala_moeda VARCHAR, "
    "ordem_exercicio VARCHAR, codigo_conta VARCHAR, descricao_conta VARCHAR, "
    "valor_conta DECIMAL(28,10)"
)

ALFA = ("11111111000111", "ALFA SA", "000001")
BETA = ("22222222000122", "BETA SA", "000002")
BANCO = ("33333333000133", "BANCO SA", "000003")
GAMA = ("44444444000144", "GAMA SA", "000004")


def _dfp(
    emp, conta, ds, valor, *, ref="2024-12-31", versao=1, escala="MIL", ordem="ÚLTIMO"
):
    cnpj, nome, cd = emp
    return (cnpj, ref, versao, nome, cd, "REAL", escala, ordem, conta, ds, valor)


def montar_dfp(lake: Path) -> None:
    """DFP 2024 tipada: consolidada vs individual, versões, escala, contas por setor, exercício em 30/06."""
    pasta = lake / "cvm" / "cia-dfp" / "ano=2024"

    def arq(kind: str) -> Path:
        return pasta / f"dfp_cia_aberta_2024__dfp_cia_aberta_{kind}_2024.parquet"

    parquet_tipado(
        arq("bpa_con"),
        _DFP_DDL,
        [
            _dfp(ALFA, "1", "Ativo Total", 1000),
            _dfp(ALFA, "1", "Ativo Total", 900, ordem="PENÚLTIMO"),
            _dfp(BANCO, "1", "Ativo Total", 7, escala="UNIDADE"),
        ],
    )
    parquet_tipado(
        arq("bpa_ind"),
        _DFP_DDL,
        [
            _dfp(ALFA, "1", "Ativo Total", 500),  # perde para a consolidada
            _dfp(BETA, "1", "Ativo Total", 50),
            _dfp(BETA, "1", "Ativo Total", 60, versao=2),
            _dfp(
                BETA, "1", "Ativo Total", 70, ref="2024-06-30"
            ),  # encerramento mais antigo
            _dfp(
                GAMA, "1", "Ativo Total", 5, ref="2024-06-30"
            ),  # exercício que fecha em 30/06
        ],
    )
    parquet_tipado(
        arq("bpp_con"),
        _DFP_DDL,
        [
            _dfp(ALFA, "2.03", "Patrimônio Líquido Consolidado", 400),
            _dfp(ALFA, "2.03.01", "Capital Social Realizado", 99),
            _dfp(BANCO, "2.07", "Patrimônio Líquido Consolidado", 3, escala="UNIDADE"),
            _dfp(BANCO, "2.03", "Provisões", 8, escala="UNIDADE"),
        ],
    )
    parquet_tipado(
        arq("dre_con"),
        _DFP_DDL,
        [
            _dfp(ALFA, "3.01", "Receita de Venda de Bens e/ou Serviços", 800),
            _dfp(ALFA, "3.11", "Lucro/Prejuízo Consolidado do Período", 90),
            _dfp(ALFA, "3.99", "Lucro por Ação - (Reais / Ação)", 5),
        ],
    )
    parquet_tipado(
        arq("dre_ind"), _DFP_DDL, [_dfp(BETA, "3.11", "Lucro/Prejuízo do Período", 12)]
    )
    parquet_tipado(
        arq("dfc_mi_con"),
        _DFP_DDL,
        [_dfp(ALFA, "6.01", "Caixa Líquido Atividades Operacionais", 70)],
    )
    parquet_tipado(
        arq("dfc_md_ind"),
        _DFP_DDL,
        [_dfp(BETA, "6.01", "Caixa Líquido das Atividades Operacionais", 30)],
    )
    # demonstrações que a declaração não lê: não podem entrar
    parquet_tipado(arq("dmpl_con"), _DFP_DDL, [_dfp(ALFA, "1", "Ativo Total", 123456)])


AUTOMOB = ("35654688000108", "AUTOMOB PARTICIPACOES", "030001")
ENGELHART = ("14796754000104", "ENGELHART CTP BRASIL", "030002")
BRASIL_TERRENOS = ("20961867000110", "BRASIL TERRENOS HOLDING", "030003")
REVEE = ("52810883000107", "REVEE MCO", "030004")
ZETA = ("55555555000155", "ZETA SA", "030005")  # empate sem correção declarada
ETA = ("66666666000166", "ETA SA", "030006")  # cópias idênticas


def montar_dfp_copias(
    lake: Path,
    *,
    automob: tuple[int, ...] = (-177597, 89403),
    engelhart: tuple[int, ...] = (10919081, 10919082),
    brasil_pl: tuple[int, ...] = (4471389, 4471389, 4631389),
    revee: tuple[int, ...] = (0, 0, 1),
) -> None:
    """Cópias da MESMA versão com valores diferentes (reapresentação exigida pela CVM).

    Os padrões reais de nov/2026: duas cópias divergentes em empate (Automob, Engelhart), três
    cópias com duas iguais (Brasil Terrenos, Revee), cópias idênticas (Eta) e um empate sem
    correção declarada (Zeta). Valores em MIL (reais = valor x 1000), exceto Revee (UNIDADE).
    As correções reais são as de `publicacao/cvm/dfp/correcoes.csv`.
    """

    def arq(ano: int, kind: str) -> Path:
        return (
            lake / "cvm" / "cia-dfp" / f"ano={ano}"
            / f"dfp_cia_aberta_{ano}__dfp_cia_aberta_{kind}_{ano}.parquet"
        )  # fmt: skip

    ref23, ref25 = "2023-12-31", "2025-12-31"
    parquet_tipado(
        arq(2023, "dre_con"),
        _DFP_DDL,
        [_dfp(AUTOMOB, "3.11", "Lucro/Prejuízo Consolidado do Período", v, ref=ref23)
         for v in automob],
    )  # fmt: skip
    parquet_tipado(
        arq(2023, "bpp_ind"),
        _DFP_DDL,
        [
            _dfp(ENGELHART, "2.03", "Patrimônio Líquido", v, ref=ref23)
            for v in engelhart
        ],
    )
    parquet_tipado(
        arq(2023, "dre_ind"),
        _DFP_DDL,
        [
            _dfp(REVEE, c, ds, v, ref=ref23, escala="UNIDADE")
            for c, ds in (("3.01", "Receita Líquida"), ("3.11", "Lucro/Prejuízo do Período"))
            for v in revee
        ],
    )  # fmt: skip
    parquet_tipado(
        arq(2023, "bpa_con"),
        _DFP_DDL,
        [
            *(_dfp(ZETA, "1", "Ativo Total", v, ref=ref23) for v in (100, 200)),
            *(_dfp(ETA, "1", "Ativo Total", 500, ref=ref23) for _ in range(2)),
        ],
    )
    parquet_tipado(
        arq(2025, "bpp_con"),
        _DFP_DDL,
        [_dfp(BRASIL_TERRENOS, "2.03", "Patrimônio Líquido Consolidado", v, ref=ref25)
         for v in brasil_pl],
    )  # fmt: skip
    parquet_tipado(
        arq(2025, "dfc_mi_con"),
        _DFP_DDL,
        [
            _dfp(BRASIL_TERRENOS, "6.01", "Caixa Líquido Atividades Operacionais", v, ref=ref25)
            for v in (313156, 313156, 153156)
        ],
    )  # fmt: skip


_EXEMPLO_COLS = ["municipio", "uf", "data", "tipo", "vitimas", "preliminar"]


def montar_exemplo(lake: Path) -> None:
    """Dados do conjunto fictício `exemplo/sinistros`."""
    parquet(
        lake / "exemplo/sinistros/ano=2025/s.parquet",
        _EXEMPLO_COLS,
        [
            ("3550308", "SP", "2025-06-03", "fatal", "1", "false"),
            ("3550308", "SP", "2025-06-20", "fatal", "3", "false"),
            ("3550308", "SP", "2025-06-21", "nao_fatal", "0", "true"),
            ("3304557", "RJ", "2025-06-02", "fatal", "2", "false"),
            ("SEM", "RJ", "2025-06-05", "fatal", "1", "false"),  # município inválido
        ],
    )


def montar_ons_carga(lake: Path) -> None:
    """Dados do conjunto `ons/carga-mensal`, com os tipos do Parquet tipado do lake.

    O lake guarda `data_fim_mes` como `DATE` no último dia do mês e `carga_energia_mwmed`
    como `DOUBLE`. Códigos de subsistema com espaço à direita (`'N '`, `'S '`), o nome do
    `SE` que muda (vale o mais recente), um mês com um subsistema zerado (2024-03), um mês
    todo zerado (2024-04, ainda não apurado) e um mês com valor ausente (2024-05).
    """
    destino = lake / "ons/carga-mensal/carga-mensal.parquet"
    destino.parent.mkdir(parents=True, exist_ok=True)
    nomes = {"N ": "Norte", "NE": "Nordeste", "S ": "Sul", "SE": "Sudeste/Centro-Oeste"}
    meses = {
        "2024-01-31": (100.5, 200.25, 300.0, 400.0),
        "2024-02-29": (110.0, 210.0, 310.0, 410.0),
        "2024-03-31": (120.0, 220.0, 320.0, 0.0),
        "2024-04-30": (0.0, 0.0, 0.0, 0.0),
        "2024-05-31": (130.0, 230.0, 330.0, None),
    }
    linhas = []
    for dia, valores in meses.items():
        for (codigo, nome), valor in zip(nomes.items(), valores, strict=True):
            if codigo == "SE" and dia == "2024-01-31":
                nome = "Sudeste"  # nome antigo; o mais recente é o que vale
            linhas.append((codigo, nome, dia, valor))
    con = duckdb.connect()
    con.execute(
        "CREATE TABLE t (sigla_subsistema VARCHAR, nome_subsistema VARCHAR, "
        "data_fim_mes DATE, carga_energia_mwmed DOUBLE)"
    )
    con.executemany("INSERT INTO t VALUES (?, ?, ?, ?)", linhas)
    con.execute("COPY t TO '" + str(destino).replace("'", "''") + "' (FORMAT parquet)")
    con.close()


_INFOSIGA_DDL = (
    "codigo_sinistro VARCHAR, tipo_registro VARCHAR, data_sinistro DATE, "
    "logradouro VARCHAR, latitude DOUBLE, longitude DOUBLE, "
    "codigo_municipio_ibge VARCHAR, nome_municipio VARCHAR, "
    "quantidade_pessoas_gravidade_fatal INTEGER, "
    "quantidade_pessoas_gravidade_grave INTEGER, "
    "quantidade_pessoas_gravidade_leve INTEGER"
)


def montar_infosiga(lake: Path) -> None:
    """Dados do conjunto `infosiga/sinistros`: Parquet tipado (`schema_version` 2).

    Datas `DATE`, contagens `INTEGER` nulas quando não há. Três municípios (São Paulo,
    Campinas e Adamantina), o sinistro de 2014-12 que a visão deixa de fora, os três tipos
    de registro (não fatais e notificações só desde 2019), e registros que a visão descarta:
    código de município de outra UF, código que não tem 7 dígitos, data nula (falha de cast)
    e tipo desconhecido. As colunas de logradouro e coordenada existem no lake e nunca
    chegam à visão.
    """
    SP, CAMP, ADAM = "3550308", "3509502", "3500105"
    F, NF, NO = "SINISTRO FATAL", "SINISTRO NAO FATAL", "NOTIFICACAO"
    linhas = [
        # id, tipo, data, rua, lat, lon, cod, município, fatal, grave, leve
        ("1", F, "2014-12-25", "RUA A", -23.5, -46.6, SP, "SAO PAULO", 1, None, None),
        ("2", F, "2018-12-10", "RUA B", -23.5, -46.6, SP, "SAO PAULO", 1, 1, None),
        ("3", NF, "2019-01-15", "RUA C", -23.5, -46.6, SP, "SAO PAULO", None, 1, 2),
        ("4", NO, "2019-02-03", "RUA D", -22.9, -47.0, CAMP, "CAMPINAS", None, None, None),
        ("5", F, "2019-02-04", "RUA E", -22.9, -47.0, CAMP, "CAMPINAS", 2, None, 1),
        ("6", F, "2019-02-10", "RUA F", -22.9, -47.0, CAMP, "CAMPINAS", None, None, None),
        ("7", NF, "2019-02-11", "RUA G", -21.7, -51.0, ADAM, "ADAMANTINA", None, None, 3),
        ("8", NF, "2019-02-20", "RUA H", -23.5, -46.6, SP, "SAO PAULO", None, 2, 1),
        # descartados: município de outra UF, código sem 7 dígitos, data nula, tipo desconhecido
        ("9", F, "2019-02-05", "RUA I", None, None, "3304557", "RIO DE JANEIRO", 1, None, None),
        ("10", NF, "2019-02-05", "RUA J", None, None, "3550", "SAO PAULO", None, 1, None),
        ("11", NF, None, "RUA K", None, None, SP, "SAO PAULO", None, None, 4),
        ("12", "OUTRO", "2019-02-05", "RUA L", None, None, SP, "SAO PAULO", 1, None, None),
    ]
    parquet_tipado(
        lake / "infosiga/sinistros/ano=2019/s.parquet", _INFOSIGA_DDL, linhas
    )


def montar_inmet(lake: Path) -> None:
    """Dados do conjunto `inmet/bdmep-mensal`, com os tipos do Parquet do lake.

    O lake guarda a hora como `TIMESTAMP WITH TIME ZONE` (UTC) e as medidas como `DOUBLE`.
    Duas estações; a hora 00:00 UTC de 1º de janeiro (que no fuso do Brasil é o mês anterior) e
    a de 23:00 UTC de 31 de janeiro; o nome da estação que muda (vale o mais recente, com espaço
    à direita); medidas ausentes (nulas); e um mês em que a precipitação nunca foi medida.
    Latitude, longitude e altitude vêm em toda linha, como no lake: a A001 muda de posição
    (vale a linha mais recente) e a A701 perde a altitude na última linha (vale a última que a
    tem).
    """
    destino = lake / "inmet/bdmep/ano=2023/inmet-bdmep_2023.parquet"
    destino.parent.mkdir(parents=True, exist_ok=True)
    # hora UTC, estação, nome, UF, região, precip, t_ar, t_max, t_min, umid, vento, lat, lon, alt
    linhas = [
        ("2023-01-01 00:00:00+00", "A001", "BRASILIA ANTIGA", "DF", "CO", 1.0, 20.0, 21.0, 19.0, 80.0, 1.0, -15.70, -47.90, 1150.0),
        ("2023-01-15 12:00:00+00", "A001", "BRASILIA ", "DF", "CO", 2.5, 24.0, 28.0, 18.0, 70.0, 3.0, -15.78, -47.92, 1160.0),
        ("2023-01-31 23:00:00+00", "A001", "BRASILIA ", "DF", "CO", None, 30.0, 31.0, 22.0, None, 2.0, -15.78, -47.92, 1160.0),
        ("2023-02-10 12:00:00+00", "A001", "BRASILIA ", "DF", "CO", 0.0, 25.0, 26.0, 24.0, 60.0, None, -15.79, -47.93, 1161.5),
        ("2023-01-02 03:00:00+00", "A701", "SAO PAULO - MIRANTE", "SP", "SE", None, 18.0, 19.0, 17.0, 90.0, 5.0, -23.49, -46.62, 785.64),
        ("2023-01-02 04:00:00+00", "A701", "SAO PAULO - MIRANTE", "SP", "SE", None, 22.0, 23.0, 16.0, 70.0, 7.0, -23.49, -46.62, None),
    ]  # fmt: skip
    con = duckdb.connect()
    con.execute(
        "CREATE TABLE t (data_hora_observacao TIMESTAMPTZ, codigo_wmo VARCHAR, "
        "nome_estacao VARCHAR, sigla_uf VARCHAR, sigla_regiao VARCHAR, "
        "precipitacao_total DOUBLE, temperatura_ar DOUBLE, temperatura_maxima DOUBLE, "
        "temperatura_minima DOUBLE, umidade_relativa DOUBLE, vento_velocidade DOUBLE, "
        "latitude DOUBLE, longitude DOUBLE, altitude DOUBLE)"
    )
    con.executemany("INSERT INTO t VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", linhas)
    con.execute("COPY t TO '" + str(destino).replace("'", "''") + "' (FORMAT parquet)")
    con.close()
