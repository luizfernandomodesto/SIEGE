"""Dois erros de conta da kill na grade, vistos em rounds de verdade:

- a kill contada duas vezes: o resto da linha velha, em cima da linha da kill nova do mesmo jogador, lido como outra linha
  dele (``killfeed._leftover``; 5F 8/20 Lair round 3);
- a kill perdida na troca de tiros: os dois se matam quase juntos e só a morte conta (``killfeed._trade_kills``; Outlast 6/4
  Kafe round 5 e SSG 8/23 Border round 7).

As linhas são montadas com a tela, a hora, a fileira, quantas vezes foi vista e a nota da rede de cada linha do vídeo."""

from __future__ import annotations

import pytest

from r6rounds import killfeed as KF
from tests.test_killfeed_curta import _net, _round
from tests.test_killfeed_ultima import _background, _four_kills, _line


def _row(tile, t, n=11, rows=(0,), kill=None, victim=None, p=0.97, named=True, net=None):
    """Uma linha do feed. ``rows``: a fileira em cada quadro (a última vale para os que faltam). ``named``: os moldes leem o
    nome; sem ele, só a rede (``net``: as notas dela)."""
    names = {}
    if named and kill:
        names["kill"] = {kill: 0.92}
    if named and victim:
        names["victim"] = {victim: 0.92}
    ln = _line(tile, t, n=n, **names)
    ln.obs = [KF.Obs(o.t, rows[min(i, len(rows) - 1)], o.names, o.you) for i, o in enumerate(ln.obs)]
    ln.net_all = net or _net(kill, victim, p=p)
    return ln


def _lost(lines_, **kw):
    return _round(_background() + lines_, result="L", **kw)


# ---------------------------------------------------------------- o resto da linha velha

def _lair():
    """5F 8/20 Lair round 3 (perdido por eliminação): "Hotancold -> Fenz" e, 2,5 s depois, "Hotancold -> JJP"."""
    old = [_row(4, 250.0, n=4, kill="Hotancold"), _row(9, 250.0, n=5, kill="Hotancold")]
    old += [_row(k, 250.0, n=n, rows=(0, 0, 0, 0, 0, 1), kill="Hotancold") for k, n in ((6, 10), (7, 11), (8, 11))]
    new = [_row(k, t, kill="Hotancold") for k, t in ((6, 252.0), (4, 252.5), (7, 252.5), (8, 252.5), (9, 252.5))]
    rest = [_row(4, 252.0, n=2, rows=(1,)),                          # (o pedaço sem nome entre a velha e o resto dela)
            _row(4, 253.0, n=3, rows=(1,), kill="Hotancold"), _row(9, 252.0, n=7, rows=(1,), kill="Hotancold")]
    return old, new, rest


def _many():
    return _background(tiles=range(10))


def test_the_rest_of_the_old_line_is_not_one_more_kill():
    old, new, rest = _lair()
    rk = _round(_many() + old + new + rest, result="L")
    assert rk.kills == {"Hotancold": 2}
    assert [(e.t, e.count) for e in rk.events] == [(250.0, 1), (252.0, 1)]
    assert _round(_many() + old + new, result="L").kills == {"Hotancold": 2}


def test_three_real_kills_with_the_rest_of_an_old_line_stay_three():
    """ARIAL 6/15 Labs round 1: 3 kills do GMZ em 4,5 s; as telas 3 e 4 mostram as três linhas e a tela 5 tem o resto da 2ª."""
    first = [_row(k, t, n=n, rows=r, kill="GMZ") for k, t, n, r in (
        (2, 250.5, 10, (0, 0, 0, 0, 0, 1)), (3, 250.0, 11, (0, 0, 0, 0, 0, 1)), (4, 250.5, 11, (0, 0, 0, 0, 0, 1)),
        (5, 250.5, 5, (0,)), (7, 250.0, 5, (0,)))]
    second = [_row(k, 253.0, n=n, rows=r, kill="GMZ") for k, n, r in (
        (2, 10, (0, 0, 0, 1)), (3, 11, (0, 0, 0, 1)), (4, 11, (0, 0, 0, 1)), (5, 3, (0,)))]
    third = [_row(k, 254.5, n=n, kill="GMZ") for k, n in ((2, 5), (3, 11), (4, 11), (5, 5))]
    rest = [_row(5, 253.0, n=3, rows=(1,), named=False, kill="GMZ"), _row(5, 254.5, n=4, rows=(1,), kill="GMZ")]
    assert _round(_many() + first + second + third + rest, result="L").kills == {"GMZ": 3}


@pytest.mark.parametrize("change, leftover", [
    ({}, True),
    (dict(rows=(0,)), False),       # nasceu na fileira de baixo: é linha nova
    (dict(n=11), False),            # passa da vida da velha: é outra linha
    (dict(t=253.5, n=2), False),    # longe do fim da velha
    (dict(t=251.5, n=7), False),    # a velha ainda está na tela: são duas
    (dict(tile=8), False),          # noutra tela
])
def test_what_is_the_rest_of_an_old_line(change, leftover):
    old = _row(9, 250.0, n=5, kill="Hotancold")
    ln = _row(**{**dict(tile=9, t=252.0, n=7, rows=(1,), kill="Hotancold"), **change})
    assert KF._leftover(ln, [old], [ln]) is leftover


def test_the_pieces_in_between_join_the_rest_to_the_old_line():
    old, ln = _row(4, 250.0, n=4), _row(4, 253.0, n=3, rows=(1,))
    assert not KF._leftover(ln, [old], [ln])                                       # 1,5 s depois do fim da velha
    assert KF._leftover(ln, [old], [ln, _row(4, 252.0, n=2, rows=(1,))])
    assert not KF._leftover(ln, [old], [ln, _row(4, 252.0, n=2)])                  # o pedaço na fileira de baixo é a nova


# ---------------------------------------------------------------- a troca de tiros

def _killed(tiles, t=250.0, who="Hotancold"):
    return [_row(k, t, victim=who) for k in tiles]


def _above(tile, t, n, p, rows=(1,), who="Hotancold"):
    """A linha da kill em cima da linha da morte, que só a rede lê."""
    return _row(tile, t, n=n, rows=rows, kill=who, p=p, named=False)


def _outlast():
    """Outlast 6/4 Kafe round 5 (perdido), telas 5 a 8."""
    return [_above(5, 249.5, 7, 0.11), _above(6, 249.0, 11, 0.77, rows=(0, 0, 1)), _above(7, 250.0, 6, 0.94),
            _above(8, 249.5, 9, 0.47)]


def _ssg():
    """SSG 8/23 Border round 7 (perdido), telas 0 a 4."""
    return [_above(0, 250.5, 4, 0.97), _above(0, 252.5, 5, 0.95), _above(1, 250.0, 10, 0.12), _above(2, 250.0, 5, 0.15),
            _above(2, 253.0, 4, 0.79), _above(3, 249.5, 11, 0.99, rows=(0, 1)), _above(4, 250.0, 10, 0.98)]


@pytest.mark.parametrize("tiles, above", [((5, 6, 7, 8), _outlast), ((0, 1, 2, 3, 4), _ssg)])
def test_both_killed_each_other(tiles, above):
    rk = _round(_many() + _killed(tiles) + above(), result="L")
    assert rk.kills == {"Hotancold": 1} and rk.died == {"Hotancold"}
    assert [(e.kind, e.who) for e in rk.events] == [("kill", "Hotancold"), ("morte", "Hotancold")]
    # sem a linha da kill, só a morte
    assert _round(_many() + _killed(tiles), result="L").kills == {}


def test_who_died_before_does_not_kill_afterwards():
    """A linha com o nome dele entra embaixo da linha da morte: quem já morreu não mata."""
    dead = [_row(k, 250.0, rows=(0, 1), victim="Hotancold") for k in range(4)]
    after = [_row(k, 250.5, kill="Hotancold", named=False) for k in range(4)]
    assert _lost(dead + after).kills == {}
    late = [_row(k, 253.0, kill="Hotancold", named=False) for k in range(4)]
    assert _lost(dead + late).kills == {}


@pytest.mark.parametrize("above", [
    [_above(1, 250.0, 10, 0.98)],                                                   # uma tela só
    [_above(1, 250.0, 10, 0.80), _above(2, 250.0, 10, 0.80)],                       # nenhuma com certeza
    [_above(1, 250.0, 10, 0.98), _above(2, 250.0, 10, 0.50)],                       # a 2ª sem o nome
    [_above(1, 250.0, 3, 0.98), _above(2, 250.0, 3, 0.98)],                         # dois relâmpagos
    [_row(k, 250.0, rows=(1,), kill="Hotancold", victim="Atom", named=False) for k in (1, 2)],     # a vítima é nossa
    [_above(6, 250.0, 10, 0.98), _above(7, 250.0, 10, 0.98)],                       # telas que não mostram a morte dele
])
def test_the_trade_needs_two_sure_tiles_and_an_enemy(above):
    assert _round(_many() + _killed(range(5)) + above, result="L").kills == {}


def test_his_line_counted_just_before_is_the_same_kill():
    """Ele matou 2,5 s antes de morrer e a linha dessa kill, já em cima, foi achada de novo: é uma kill só."""
    before = [_row(k, 247.5, n=5, kill="Hotancold") for k in range(3)]
    again = [_above(k, 250.0, 5, 0.98) for k in range(3)]
    assert _lost(before + _killed(range(5)) + again).kills == {"Hotancold": 1}


def test_the_line_already_counted_for_a_mate_is_not_his():
    """As telas 0 e 1 leem a kill do GMZ nítida e as telas 2 e 3 leem o Hotancold na mesma linha."""
    mate = [_row(k, 250.0, rows=(1,), kill="GMZ") for k in (0, 1)]
    his = [_above(k, 250.0, 10, 0.98) for k in (2, 3)]
    assert _lost(mate + _killed(range(5)) + his).kills == {"GMZ": 1}


def test_a_trade_never_makes_six_kills():
    trade = _killed(range(5)) + [_above(k, 250.0, 10, 0.98) for k in range(3)]
    assert _round(_background() + _four_kills(n=4) + trade).kills == {"Kason": 4, "Hotancold": 1}
    assert _round(_background() + _four_kills(n=5) + trade).kills == {"Kason": 5}
