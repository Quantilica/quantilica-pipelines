# ruff: noqa: E501
"""As cópias que o portal guarda dos módulos compartilhados são idênticas às daqui.

`publicacao_ddl.py`, `publicacao_ajustes.py` e `publicacao_entrada.py` moram neste repositório
(o dono) e o portal guarda uma cópia byte a byte, porque só pode importar o que está no próprio
pacote. O teste do portal já falha se divergirem; este confere do lado de cá quando há um
checkout do portal ao lado (ou em `QUANTILICA_PORTAL_DIR`) e pula sem ele. Ordem de entrega:
**mescle este repositório primeiro** e copie os arquivos para o portal no mesmo dia, para as
duas pontas não ficarem com regras diferentes.

    QUANTILICA_PORTAL_DIR=../quantilica-portal uv run --with pytest pytest -q tests/test_copias_do_portal.py
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
FERRAMENTAS = RAIZ / "ferramentas" / "quantilica_publicacao"
MODULOS = ("publicacao_ddl.py", "publicacao_ajustes.py", "publicacao_entrada.py")


def _portal() -> Path | None:
    alvo = os.environ.get("QUANTILICA_PORTAL_DIR")
    pasta = Path(alvo) if alvo else RAIZ.parent / "quantilica-portal"
    return pasta if (pasta / "src" / "quantilica_portal" / "core").is_dir() else None


@pytest.mark.parametrize("modulo", MODULOS)
def test_a_copia_do_portal_e_identica(modulo):
    portal = _portal()
    if portal is None:
        pytest.skip("checkout do portal ausente (QUANTILICA_PORTAL_DIR)")
    copia = portal / "src" / "quantilica_portal" / "core" / modulo
    assert copia.is_file(), f"{copia} não existe: copie {modulo} para o portal"
    assert copia.read_bytes() == (FERRAMENTAS / modulo).read_bytes(), (
        f"{modulo} diverge da cópia do portal: este repositório é o dono, copie de cá"
    )
