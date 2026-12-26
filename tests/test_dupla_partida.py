"""Duas kills de verdade do mesmo jogador, quase juntas, com a linha da 2ª partida pelo aviso (0.17.60): são duas (``killfeed._rest_of``)."""

from __future__ import annotations

import pytest

from tests.test_linha_cortada import _labeled, _line, _read
from tests.test_momentos import _decided as _fields, _plant, _rk


def _double(gap):
    """A 1ª kill (nome à vista) e a 2ª, que entra embaixo ``gap`` s depois com o nome tampado; o rastreio perde a 2ª e a acha no fim dela."""
    n = int(gap * 2)
    first = [_line(k, 230.0, 11, (0,) * n + (1,) * (6 - n), kill="Atom") for k in (0, 1, 3)]
    blank = [_line(k, 230.0 + gap, 8, (0,)) for k in (0, 1, 3)]
    return first, blank, lambda who: [_line(k, 234.0 + gap, 3, (0,), kill=who) for k in (0, 1, 3)]


@pytest.mark.parametrize("gap", [0.5, 1.0, 1.5])
def test_the_end_of_the_second_kill_is_not_the_rest_of_the_first(gap):
    first, blank, rest = _double(gap)
    assert _read(first + blank + rest("Atom")).kills == {"Atom": 2}
    assert _read(first + blank + rest(None), [_labeled("Atom", rest("Atom"))]).kills == {"Atom": 2}


def test_the_plant_seen_in_red_was_not_the_one_that_ended_the_round():
    """O vermelho forte visto 32 s antes do fim diz quando foi o plant; a tela com o relógio lido até o banner é uma reta errada."""
    spans = [[k, 20290.0, 20429.5, 30, 20467.75, 178.0] for k in (0, 2, 3)] + [[1, 20290.5, 20461.5, 39, 20467.75, 177.0]]
    rk = _rk([], objective=("Atom", "plant"))
    assert _fields(rk, spans, [_plant(20430.0, range(5), support=30)], t=20462.0) == ["Atom plant ?"]
