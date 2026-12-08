import os
import sys

# Permite "import synth" e "import r6rounds" rodando pytest de qualquer pasta.
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

import pytest


@pytest.fixture(autouse=True)
def _effort_back_to_fast():
    """A janela escolhe o uso do computador (leve por padrão) ao rodar a fila; isso vale
    para o processo todo (núcleos, prioridade). Cada teste termina de volta no rápido."""
    yield
    from r6rounds import effort

    if effort.mode() != effort.FAST:
        effort.set_mode(effort.FAST)
