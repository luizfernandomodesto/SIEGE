"""Dois erros de conta da kill na grade, vistos em rounds de verdade:

- a kill contada duas vezes: a linha da kill velha, em cima da linha da kill nova do mesmo jogador, lida como outra linha
  dele (``killfeed._shown_once``; DZ Acad 6/11 Labs round 3, WC 6/14 Kafe round 5 e 5F 8/20 Lair round 3);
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


def _defeat(lines_, **kw):
    return _round(_background() + lines_, result="L", **kw)


# ---------------------------------------------------------------- a linha velha em cima da nova

def _many():
    return _background(tiles=range(21))


def _labs():
    """DZ Acad 6/11 Labs round 3 (perdido): "Hotancold -> Kiru4KT" e, 3 s depois, "Hotancold -> Koshi". As telas 18 e 20
    seguem a 1ª; a 16 e a 17 a perdem quando a 2ª entra, e a 19 nunca a mostrou. O resto dela, em cima da 2ª, na tela 17 já
    era visto como cópia; nas telas 16 e 19 (que seguiram a fileira até a kill seguinte) contava outra vez."""
    old = [_row(16, 250.5, n=5, kill="Hotancold"), _row(17, 250.0, n=6, kill="Hotancold")]
    old += [_row(k, 250.5, n=n, rows=(0, 0, 0, 0, 0, 1), kill="Hotancold") for k, n in ((18, 11), (20, 10))]
    new = [_row(k, t, n=n, kill="Hotancold") for k, t, n in ((17, 253.0, 11), (19, 253.0, 12), (16, 253.5, 12),
                                                             (18, 253.5, 11), (20, 253.5, 10))]
    rest = [_row(16, 252.0, n=2, rows=(1,), named=False), _row(17, 253.0, n=5, rows=(1,), kill="Hotancold", p=0.88),
            _row(19, 253.0, n=12, rows=(1,), kill="Hotancold"), _row(16, 253.5, n=12, rows=(1,), kill="Hotancold")]
    return old, new, rest


def _kafe():
    """WC 6/14 Kafe round 5: duas kills do GMZ em 2 s; as telas 3, 5 e 6 seguem a 1ª e a acham de novo mais tarde, a 4 e a
    7 a perdem antes de a 2ª entrar e mostram o resto dela em pedaços."""
    old = [_row(4, 250.0, n=3, kill="GMZ"), _row(7, 250.0, n=3, kill="GMZ")]
    old += [_row(k, 250.0, n=7, rows=(0, 0, 0, 1), kill="GMZ") for k in (3, 5, 6)]
    new = [_row(k, 252.0, kill="GMZ") for k in range(3, 8)]
    rest = [_row(k, t, n=n, rows=(1,), named=named, kill="GMZ" if named else None) for k, t, n, named in (
        (4, 251.5, 2, False), (7, 251.5, 2, False), (4, 252.5, 2, False), (7, 252.5, 6, True), (3, 253.5, 4, True),
        (4, 253.5, 4, True), (6, 253.5, 4, False), (5, 254.0, 3, False))]
    return old, new, rest


def _lair():
    """5F 8/20 Lair round 3 (perdido por eliminação): "Hotancold -> Fenz" e, 2,5 s depois, "Hotancold -> JJP"."""
    old = [_row(4, 250.0, n=4, kill="Hotancold"), _row(9, 250.0, n=5, kill="Hotancold")]
    old += [_row(k, 250.0, n=n, rows=(0, 0, 0, 0, 0, 1), kill="Hotancold") for k, n in ((6, 10), (7, 11), (8, 11))]
    new = [_row(k, t, kill="Hotancold") for k, t in ((6, 252.0), (4, 252.5), (7, 252.5), (8, 252.5), (9, 252.5))]
    rest = [_row(4, 252.0, n=2, rows=(1,)),                          # (o pedaço sem nome entre a velha e o resto dela)
            _row(4, 253.0, n=3, rows=(1,), kill="Hotancold"), _row(9, 252.0, n=7, rows=(1,), kill="Hotancold")]
    return old, new, rest


@pytest.mark.parametrize("scene, who", [(_labs, "Hotancold"), (_kafe, "GMZ"), (_lair, "Hotancold")])
def test_the_old_line_above_the_new_one_is_not_one_more_kill(scene, who):
    old, new, rest = scene()
    rk = _round(_many() + old + new + rest, result="L")
    assert rk.kills == {who: 2}
    assert [e.count for e in rk.events] == [1, 1]
    assert _round(_many() + old + new, result="L").kills == {who: 2}


def _burst(tile):
    """A tela 5 do ARIAL 6/15 Labs round 1: 3 kills do GMZ em 4 s. A linha de cada uma se perde quando a outra entra, e a da
    2ª é achada de novo em cima da 3ª."""
    return [_row(tile, 250.5, n=5, kill="GMZ"), _row(tile, 253.0, n=3, kill="GMZ"),
            _row(tile, 253.0, n=3, rows=(1,), named=False, kill="GMZ"),
            _row(tile, 254.5, n=4, rows=(1,), kill="GMZ"), _row(tile, 254.5, n=5, kill="GMZ")]


def test_three_real_kills_with_the_rest_of_an_old_line_stay_three():
    """As telas 2, 3 e 4 mostram as três linhas; e, se todas se perdessem como a tela 5, também são 3."""
    first = [_row(k, t, n=n, rows=r, kill="GMZ") for k, t, n, r in (
        (2, 250.5, 10, (0, 0, 0, 0, 0, 1)), (3, 250.0, 11, (0, 0, 0, 0, 0, 1)), (4, 250.5, 11, (0, 0, 0, 0, 0, 1)),
        (7, 250.0, 5, (0,)))]
    second = [_row(k, 253.0, n=n, rows=r, kill="GMZ") for k, n, r in (
        (2, 10, (0, 0, 0, 1)), (3, 11, (0, 0, 0, 1)), (4, 11, (0, 0, 0, 1)))]
    third = [_row(k, 254.5, n=n, kill="GMZ") for k, n in ((2, 5), (3, 11), (4, 11))]
    assert _round(_many() + first + second + third + _burst(5), result="L").kills == {"GMZ": 3}
    broken = [ln for k in (5, 6, 7, 8) for ln in _burst(k)]
    assert _round(_many() + broken, result="L").kills == {"GMZ": 3}
    # no round ganho, com as outras 2, são as 5
    assert _round(_many() + _four_kills(n=2) + broken).kills == {"Kason": 2, "GMZ": 3}


def _once(lines_, who="GMZ"):
    """``killfeed._shown_once`` nas linhas (linha, papel): "velha" (a kill já contada), "cópia" (o resto dela já reconhecido),
    "nova" (do grupo da kill nova), "outro" (sem ser do grupo, sem nome) ou o nome de outro dos nossos."""
    key = {"velha": ("kill", who), "cópia": ("kill", who), "nova": ("kill", who), "outro": None}
    by_tile: dict = {}
    for ln, _ in lines_:
        by_tile.setdefault(ln.tile, []).append(ln)
    return KF._shown_once([(ln, (0.9, 0.5)) for ln, what in lines_ if what == "nova"], who,
                          [[ln for ln, what in lines_ if what == "velha"]],
                          [ln for ln, what in lines_ if what in ("velha", "cópia")], by_tile,
                          {id(ln): key.get(what, ("kill", what)) for ln, what in lines_})


def _follows(tile, n=11, new_t=252.0, new_n=11, new_rows=(0,)):
    """A tela que segue a velha (250,0) por cima do nascimento da nova."""
    return [(_row(tile, 250.0, n=n, rows=(0, 0, 0, 0, 1)), "velha"), (_row(tile, new_t, n=new_n, rows=new_rows), "nova")]


def _lost(tile):
    """A que a perde e mostra o resto dela em cima da nova."""
    return [(_row(tile, 250.0, n=4), "velha"), (_row(tile, 252.0), "nova"), (_row(tile, 252.5, n=6, rows=(1,)), "nova")]


@pytest.mark.parametrize("tiles, once", [
    (_follows(0) + _follows(1), True),
    (_follows(0), False),                                                  # uma tela só
    (_follows(0) + _follows(1, n=4), False),                               # a tela 1 perdeu a velha antes da nova
    (_follows(0) + _follows(1, n=14), False),                              # a trilha da velha passa de uma vida: emendada
    (_follows(0) + _follows(1, new_n=14), False),                          # a da nova também
    (_follows(0) + _follows(1, new_n=1), False),                           # a tela não viu o grupo até o fim
    (_follows(0) + _follows(1, new_rows=(1,)), False),                     # a nova não entrou por baixo
    (_follows(0) + _follows(1) + _follows(2) + [(_row(2, 252.5), "nova")], False),              # uma tela mostra duas
    (_follows(0) + _follows(1) + _follows(2) + [(_row(2, 252.5), "outro")], False),             # (a 2ª sem nome)
    (_follows(0) + _follows(1) + [(_row(1, 252.5), "Atom")], False),       # a tela com a linha de outro nome não diz nada
    # a velha que a tela perde mais tarde e acha de novo em cima não é nova
    (_follows(0) + _follows(1, n=6) + [(_row(1, 253.0, n=4, rows=(1,)), "outro")], True),
    (_follows(0) + _follows(1) + [(_row(1, 253.0, n=4, rows=(1,)), "cópia")], True),
    # a tela que só mostra uma cópia em cima da nova não seguiu a velha
    (_follows(0) + [(_row(1, 251.5, n=4, rows=(1,)), "cópia"), (_row(1, 252.0), "nova")], False),
])
def test_the_tiles_that_follow_the_old_line_say_how_many_are_new(tiles, once):
    assert _once(tiles + _lost(8) + _lost(9)) is once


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
    assert _defeat(dead + after).kills == {}
    late = [_row(k, 253.0, kill="Hotancold", named=False) for k in range(4)]
    assert _defeat(dead + late).kills == {}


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
    assert _defeat(before + _killed(range(5)) + again).kills == {"Hotancold": 1}


def test_the_line_already_counted_for_a_mate_is_not_his():
    """As telas 0 e 1 leem a kill do GMZ nítida e as telas 2 e 3 leem o Hotancold na mesma linha."""
    mate = [_row(k, 250.0, rows=(1,), kill="GMZ") for k in (0, 1)]
    his = [_above(k, 250.0, 10, 0.98) for k in (2, 3)]
    assert _defeat(mate + _killed(range(5)) + his).kills == {"GMZ": 1}
    # nas telas do GMZ ela entra meio segundo antes, embaixo, e a da morte a empurra: a distância entre as duas é a mesma
    mate = [_row(k, 249.5, rows=(0, 1), kill="GMZ") for k in (0, 1)]
    assert _defeat(mate + _killed(range(5)) + his).kills == {"GMZ": 1}
    # nas telas que não mostram a morte dele, vale a mesma hora e a mesma fileira
    mate = [_row(k, 250.0, rows=(1,), kill="GMZ") for k in (0, 1)]
    assert _defeat(mate + _killed(range(2, 5)) + his).kills == {"GMZ": 1}


def test_two_lines_at_different_distances_are_two_lines():
    """Uma tela o lê matando na linha logo em cima da morte e outra, duas acima: são linhas diferentes, com uma tela cada."""
    apart = [_above(1, 250.0, 10, 0.98), _above(2, 250.0, 10, 0.98, rows=(2,))]
    assert _round(_many() + _killed(range(5)) + apart, result="L").kills == {}
    assert _round(_many() + _killed(range(5)) + apart + [_above(3, 250.0, 10, 0.98)], result="L").kills == {"Hotancold": 1}


def test_the_distance_between_two_lines_of_the_tile():
    dead = _row(1, 250.0, rows=(0, 0, 1), victim="Hotancold")
    assert KF._above(_row(1, 249.5, rows=(0, 1, 1, 2)), dead) == 1
    assert KF._above(_row(1, 250.5, rows=(1, 2)), dead) == 1
    assert KF._above(_row(1, 250.5, rows=(1, 1)), dead) is None         # a distância muda: o rastreio trocou de linha
    assert KF._above(_row(1, 246.0, n=6), dead) is None                 # nunca juntas
    assert KF._above(_row(2, 250.0, rows=(1,)), dead) is None           # outra tela


def test_the_trade_of_the_same_color_is_friendly_fire():
    """As duas caixinhas da linha de cima têm a mesma cor (lado perto de 0): não é kill nossa."""
    for side, kills in ((0.02, {}), (0.95, {"Hotancold": 1})):
        trade = [_above(k, 250.0, 10, 0.98) for k in range(KF.SAME_TEAM_TILES)]
        for ln in trade:
            ln.side_apart = side
        assert _defeat(_killed(range(5)) + trade).kills == kills


def test_a_mate_read_as_the_victim_in_another_tile_is_friendly_fire():
    """As telas 0 e 1 não leem a vítima e a tela 2 lê, na mesma linha, "Hotancold -> Atom", com o Atom vivo (nota que não
    basta para ser um evento)."""
    trade = [_above(k, 250.0, 10, 0.98) for k in (0, 1)]
    mate = _line(2, 250.0, pos=1, kill={"Hotancold": 0.70}, victim={"Atom": 0.70})
    assert _defeat(_killed(range(5)) + trade).kills == {"Hotancold": 1}
    assert _defeat(_killed(range(5)) + trade + [mate]).kills == {}


def test_the_line_from_before_the_round_does_not_trade():
    dead, trade = _killed(range(5)), [_above(k, 250.0, 10, 0.98) for k in range(3)]

    def put(start):
        rk = KF.RoundKills(died={"Hotancold"}, events=[KF.FeedEvent(250.0, "morte", "Hotancold", 1, 5, lines=tuple(dead))])
        return KF._trade_kills(rk, dead + trade, start, KF._apart_index(dead + trade)), rk.kills
    assert put(200.0) == (True, {"Hotancold": 1})
    assert put(250.5) == (False, {})


def test_a_trade_never_makes_six_kills():
    trade = _killed(range(5)) + [_above(k, 250.0, 10, 0.98) for k in range(3)]
    assert _round(_background() + _four_kills(n=4) + trade).kills == {"Kason": 4, "Hotancold": 1}
    assert _round(_background() + _four_kills(n=5) + trade).kills == {"Kason": 5}
