"""O relógio do round em cada tela (``relogio``): pedido do analista em 23/12, a hora de cada kill e de cada morte nossa."""

from __future__ import annotations

import pytest

from r6rounds import relogio as R

# [tela, t0, t1, n, fim, maior]: um round em 3 telas. A ação começa no segundo 1000 do vídeo e acabaria no 1180; a tela 1 chega 2 s
# atrasada; a 2 só foi lida no fim do round; a 0 tem a dronagem antes
SPANS = [[0, 958.0, 999.0, 20, 1000.0, 42.0],
         [0, 1001.0, 1120.0, 60, 1180.0, 179.0],
         [1, 1003.0, 1121.0, 58, 1182.0, 178.0],
         [2, 1130.0, 1140.0, 6, 1181.0, 51.0]]


def test_the_clock_of_a_tile_at_any_second():
    assert [R.text(R.at(SPANS, 0, t)) for t in (1040.0, 1040.5, 1060.0, 1090.0)] == ["2:20", "2:19", "2:00", "1:30"]
    assert R.text(R.at(SPANS, 1, 1040.0)) == "2:22"            # a mesma hora do vídeo, outro atraso
    assert R.text(R.at(SPANS, 0, 1125.0)) == "0:55"            # logo depois da última leitura
    assert R.at(SPANS, 0, 1160.0) is None                      # longe dela
    assert R.at(SPANS, 7, 1040.0) is None                      # tela sem relógio


@pytest.mark.parametrize("seconds, shown", [(180.0, "3:00"), (179.99, "2:59"), (60.0, "1:00"), (59.4, "0:59"), (9.08, "0:09"),
                                            (0.3, "0:00")])
def test_how_the_game_writes_it(seconds, shown):
    assert R.text(seconds) == shown


def test_the_action_phase():
    assert R.action_at(SPANS, 0, 1040.0) is True
    assert R.action_at(SPANS, 0, 980.0) is False               # a dronagem acaba onde a ação começa
    assert R.action_at(SPANS, 2, 1135.0) is True               # abaixo de um minuto, mas a mesma fase das outras telas
    assert R.action_at(SPANS, 1, 980.0) is None
    assert R.is_action(SPANS[3:], SPANS[3]) is None            # sozinho não dá para saber


def test_a_tile_without_a_clock_uses_the_others():
    """O atraso da tela 1 para a 0 foi medido (2 s); sem medida, vale a hora como está."""
    spans = [*SPANS[:3], [1, 1303.0, 1400.0, 40, 1482.0, 178.0]]
    assert R.at(spans, 0, 1350.0) is None
    seconds, spread = R.from_others(spans, 0, 1350.0)
    assert (R.text(seconds), spread) == ("2:10", 0.0)
    assert R.from_others(spans, 5, 1350.0) == (132.0, 0.0)
    assert R.from_others(spans, 0, 5000.0) is None
