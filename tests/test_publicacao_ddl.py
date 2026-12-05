"""Criador das tabelas de dados (`ferramentas/quantilica_publicacao/publicacao_ddl.py`).

Sem banco: o DDL de cada visão das declarações do catálogo sai do espelho e bate com as
colunas do contrato da consulta; o módulo só importa biblioteca padrão e SQLAlchemy (é
carregado pelo caminho do arquivo, fora de qualquer pacote); e `publicacao_registro.sql`
(o DDL do registro, conferido contra as migrações do portal por um teste de paridade
de lá) declara as quatro tabelas do registro e as das revisões (vintages). O
portal guarda uma cópia idêntica do módulo.
"""

from __future__ import annotations

import ast
import importlib.util
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FERRAMENTAS = ROOT / "ferramentas" / "quantilica_publicacao"
ARQUIVO = FERRAMENTAS / "publicacao_ddl.py"
PUBLICACAO = ROOT / "publicacao"


def _carregar():
    spec = importlib.util.spec_from_file_location("publicacao_ddl_pipelines", ARQUIVO)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["publicacao_ddl_pipelines"] = mod
    spec.loader.exec_module(mod)
    return mod


ddl = _carregar()


def test_modulo_so_importa_biblioteca_padrao_e_sqlalchemy():
    arvore = ast.parse(ARQUIVO.read_text(encoding="utf-8"))
    importados: set[str] = set()
    for no in ast.walk(arvore):
        if isinstance(no, ast.Import):
            importados |= {a.name.split(".")[0] for a in no.names}
        elif isinstance(no, ast.ImportFrom):
            assert no.level == 0, "import relativo impede carregar pelo caminho"
            importados.add((no.module or "").split(".")[0])
    assert importados <= set(sys.stdlib_module_names) | {"sqlalchemy"}


def test_ddl_de_cada_visao_do_exemplo_tem_as_colunas_do_contrato():
    espelho = json.loads((PUBLICACAO / "_exemplo.json").read_text(encoding="utf-8"))
    assert espelho["visoes"]
    for visao in espelho["visoes"]:
        nivel = visao["nivel"]
        instrucoes = ddl.sql_criar_tabela(espelho, nivel)
        assert instrucoes[0].upper().startswith("CREATE TABLE")
        sql = " ".join(instrucoes)
        for coluna in ddl.colunas_da_tabela(espelho, nivel):
            assert re.search(rf"\b{re.escape(coluna)}\b", sql), coluna
        assert visao["tabela"] in sql


def test_ddl_dos_cinco_tipos_de_atributo_e_atributo_de_entidade_fora_da_tabela():
    """`double` vira `double precision`; o atributo de entidade fica fora da tabela."""
    espelho = {
        "id": "teste/x",
        "visoes": [{"nivel": "CIA", "tabela": "c_teste_x_cia"}],
        "dimensoes": [],
        "atributos": [
            {"id": "a", "tipo": "text"},
            {"id": "b", "tipo": "date"},
            {"id": "c", "tipo": "boolean"},
            {"id": "d", "tipo": "integer"},
            {"id": "e", "tipo": "double"},
        ],
        "atributos_entidade": [{"id": "latitude", "tipo": "double"}],
        "medidas": [{"id": "m", "tipo": "bigint"}],
    }
    sql = " ".join(ddl.sql_criar_tabela(espelho, "CIA"))
    assert "a_e DOUBLE PRECISION" in sql and "a_a TEXT" in sql and "a_d INTEGER" in sql
    assert "latitude" not in sql
    assert ddl.colunas_da_tabela(espelho, "CIA") == [
        "entidade", "periodo", "a_a", "a_b", "a_c", "a_d", "a_e", "m_m",
    ]  # fmt: skip


def test_registro_de_referencia_declara_as_quatro_tabelas():
    sql = (FERRAMENTAS / "publicacao_registro.sql").read_text(encoding="utf-8")
    for tabela in ("conjunto", "medida", "entidade", "carga"):
        assert f"CREATE TABLE IF NOT EXISTS publicacao.{tabela} " in sql


def test_registro_de_referencia_declara_as_tabelas_de_revisao():
    """Vintages: `revisao`, `revisao_quebra` e o piso `carga.revisoes_desde`."""
    sql = (FERRAMENTAS / "publicacao_registro.sql").read_text(encoding="utf-8")
    for tabela in ("revisao", "revisao_quebra"):
        assert f"CREATE TABLE IF NOT EXISTS publicacao.{tabela} " in sql
    assert "revisoes_desde" in sql
    # a forma das tabelas de dados (c_*) não é do registro: nenhuma delas aparece
    assert "publicacao.c_" not in sql
