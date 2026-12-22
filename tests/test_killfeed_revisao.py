"""Os casos que a revisão das regras da 0.17.48 achou (22/12): cada um dava certo na 0.17.47 e uma regra nova estragava.
O feed é simulado como no jogo: a linha nova entra embaixo, empurra as outras e vive 5 s (11 quadros), igual em todas as
telas."""

from __future__ import annotations

import pytest

from r6rounds import killfeed as KF
from r6rounds.rounds import MatchMap, RoundEvent, missing_round
from tests.test_killfeed_curta import _net

LIFE = 11


def _obs(t, pos, victim=None, killer=None, v=0.92, k=0.90):
    names = [(v if w == victim else 0.30, True, k if w == killer else 0.30, True) for w in KF.NAMES]
    return KF.Obs(t, pos, names, (0.0, False, 0.0, False))


def _feed(entries, tiles, life=LIFE):
    """``entries``: (hora, vítima, quem matou[, nota dos moldes[, rede]]), uma linha do feed cada; as linhas de cada tela."""
    out = []
    for tile in tiles:
        for i, (t, victim, killer, *more) in enumerate(entries):
            score = more[0] if more else 0.90
            times = [t + n / 2 for n in range(min(life, KF.KEEP_OBS))]
            obs = [_obs(tt, sum(1 for e in entries[i + 1:] if e[0] <= tt), victim, killer, score, score) for tt in times]
            ln = KF.Line(tile, t, life, obs)
            ln.net_all = more[1] if len(more) > 1 else _net(killer, victim)
            out.append(ln)
    return out


def _decide(lines_, result="L", cause=None):
    ev = RoundEvent(t_start=300.0, t_end=303.0, round_no=1, result=result, how="", confidence=1.0, cause=cause)
    KF.decide([MatchMap(1, [ev], name="Bank")], lines_)
    return ev.kills


@pytest.mark.parametrize("death, again", [(150.5, 151.0), (150.5, 151.5), (151.0, 151.5)])
def test_two_kills_with_a_teammate_death_between_open_with_the_first_kill(death, again):
    """O GMZ mata, o Kason morre e o GMZ mata de novo: as duas kills são um evento só, e só a mais velha diz a ordem."""
    rk = _decide(_feed([(150.0, None, "GMZ"), (death, "Kason", None), (again, None, "GMZ")], range(4)))
    first = rk.first_event()
    assert (first.kind, first.who) == ("kill", "GMZ") and rk.kills == {"GMZ": 2} and rk.died == {"Kason"}


def test_a_death_read_the_other_way_does_not_open_the_round():
    """A morte do Spiritz lida ao contrário numa tela, com outra linha embaixo dela, não conta e também não ordena."""
    turned = _feed([(150.0, None, "Spiritz"), (150.0, "Atom", None)], [0])
    right = _feed([(150.0, "Spiritz", None), (150.0, "Atom", None)], (1, 2, 3))
    rk = _decide(turned + right)
    first = rk.first_event()
    assert first.kind == "morte" and "Spiritz" not in rk.kills and rk.died == {"Atom", "Spiritz"}


def test_an_old_line_found_again_is_not_one_more_kill():
    """O Atom mata em 150,0 e em 153,0; duas telas perdem a 1ª linha e a acham de novo em 152,5: são 2 kills, não 3."""
    whole = _feed([(150.0, None, "Atom"), (153.0, None, "Atom")], (3, 4))
    lost = _feed([(150.0, None, "Atom")], (1, 2), life=5)
    again = _feed([(152.5, None, "Atom"), (153.0, None, "Atom")], (1, 2))
    for ln in again:
        if ln.birth == 152.5:           # some junto com a das telas 3 e 4 (155,0)
            ln.seen, ln.obs = 6, ln.obs[:6]
    assert _decide(whole + lost + again).kills == {"Atom": 2}


@pytest.mark.parametrize("result, cause", [("L", None), ("W", "kills")])
def test_the_line_that_became_the_first_duel_is_not_counted_again(result, cause):
    """A linha de cima, com pouca folga nos moldes, só ordenava e virou o 1º duelo (já conta): ``_net_solo`` e, no
    round ganho por eliminação, ``_fill_kills`` não a contam de novo."""
    top = _feed([(150.0, None, "GMZ"), (150.0, "Spiritz", None)], [0])
    top[0].obs = [_obs(o.t, o.pos, None, "GMZ", k=0.72) for o in top[0].obs]
    rest = _feed([(150.0, None, None), (150.0, "Spiritz", None)], (1, 2, 3))
    for ln in rest[::2]:
        ln.net_all = None
    rk = _decide(top + rest, result, cause)
    assert rk.kills.get("GMZ", 0) <= 1


@pytest.mark.parametrize("again", [240.0, 234.0])
def test_the_sixth_kill_that_leaves_is_the_copy_and_not_the_first_duel(again):
    """6 kills lidas, a 1ª do GMZ em 2 telas e a do Hotancold achada de novo noutras 2: sai a cópia (ou, longe da
    original, a mais tarde), e o OPK continua do GMZ."""
    lines_ = _feed([(150.0, None, "GMZ")], (1, 2))
    for n, who in enumerate(("Atom", "Kason", "Spiritz", "Hotancold")):
        lines_ += _feed([(170.0 + 20 * n, None, who)], (1, 2, 3, 4))
    lines_ += _feed([(again, None, "Hotancold")], (5, 6))
    rk = _decide(lines_)
    assert rk.kills == {"GMZ": 1, "Atom": 1, "Kason": 1, "Spiritz": 1, "Hotancold": 1}
    assert rk.first_event().who == "GMZ"


def test_a_swap_read_in_one_tile_that_shows_both_lines_is_a_kill_and_a_death():
    """O GMZ mata e morre meio segundo depois; a kill só é lida na tela 0, que mostra as duas linhas."""
    lines_ = []
    for tile in range(5):
        lines_ += _feed([(150.0, None, "GMZ" if tile == 0 else None), (150.5, "GMZ", None), (200.0, None, "Atom")], [tile])
    rk = _decide(lines_)
    assert rk.kills == {"GMZ": 1, "Atom": 1} and rk.died == {"GMZ"} and rk.first_event().kind == "kill"


def test_the_color_of_a_teamkill_also_stops_the_single_tile_rule():
    """O fogo amigo lido "Atom matou" só na tela 0, com a cor das caixinhas igual em 3 telas, não volta como kill."""
    lines_ = []
    for tile, side in enumerate((-0.02, 0.05, -0.01, 0.03)):
        one = _feed([(150.0, None, "Atom" if tile == 0 else None)], [tile])
        one[0].side_apart = side
        lines_ += one
    rk = _decide(lines_ + _feed([(200.0, "GMZ", None)], range(4)))
    assert rk.kills == {} and rk.first_event().who == "GMZ"


@pytest.mark.parametrize("first, gap", [(130.0, 15.0), (195.0, 20.0)])
def test_the_scenery_before_the_first_kill_is_not_the_first_duel(first, gap):
    """Antes da 1ª kill do round o feed está vazio: as telas que olham o feed são as que mostram as kills de depois."""
    lines_ = _feed([(100.0, None, "GMZ", 0.72, _net("GMZ"))], [0])
    lines_ += _feed([(first + gap * i, None, w) for i, w in enumerate(("Atom", "Kason", "Spiritz", "Hotancold"))], range(5))
    rk = _decide(lines_)
    assert rk.first_event().who == "Atom" and "GMZ" not in rk.kills


def test_two_kills_half_a_second_apart_are_not_joined_by_the_row_rule():
    """O Kason mata e, meio segundo depois, o GMZ mata: a tela que mostra as duas linhas não tem a do Kason trocada."""
    split = [0.01] * 10
    split[KF.NAMES.index("Kason")], split[KF.NAMES.index("GMZ")] = 0.45, 0.20
    lines_ = []
    for tile in (1, 2, 3, 4):
        lines_ += _feed([(150.0, None, "Kason" if tile > 2 else None, 0.80, split), (150.5, None, "GMZ", 0.95),
                         (200.0, "Atom", None)], [tile])
    rk = _decide(lines_)
    assert rk.kills == {"Kason": 1, "GMZ": 1} and rk.first_event().who == "Kason"


def test_the_kill_in_three_tiles_just_after_the_banner_takes_the_place_of_the_single_tile_one():
    """Banner em 300: a kill do Kason em 3 telas 1 s depois, que a rede só lê com certeza na tela atrasada, conta uma vez."""
    lines_ = _feed([(301.0, None, "Kason", 0.90, _net("Kason", p=0.80))], (0, 1))
    lines_ += _feed([(301.5, None, "Kason", 0.90, _net("Kason", p=0.95))], [2]) + _feed([(200.0, "GMZ", None)], range(3))
    assert _decide(lines_).kills == {"Kason": 1}


def test_the_teamkill_just_after_his_kill_is_still_his_death():
    """O Hotancold mata e, 3 s depois, o Atom o mata sem querer: a rede vê o Atom matando e quase nada da vítima."""
    friendly = _net("Atom", p=0.60)
    friendly[len(KF.NAMES) + KF.NAMES.index("Hotancold")] = 0.20
    lines_ = _feed([(247.0, None, "Hotancold")], (1, 2, 3)) + _feed([(250.0, "Hotancold", None, 0.88, friendly)], (5, 6))
    rk = _decide(lines_)
    assert rk.kills == {"Hotancold": 1} and rk.died == {"Hotancold"}
    # os moldes leem os dois nomes em 2 telas e a rede não vê nenhum
    both = _feed([(250.0, "Hotancold", "Atom", 0.92, [0.01] * 10)], (5, 6))
    rk = _decide(_feed([(247.0, None, "Hotancold")], (1, 2, 3)) + both)
    assert rk.kills == {"Hotancold": 1} and rk.died == {"Hotancold"}


def test_a_tile_with_a_joined_line_proves_nothing_against_the_event():
    """As telas 3 e 4 emendaram a morte do Atom na linha da kill dele (vista 15 vezes) e acham a kill velha de novo."""
    lines_ = _feed([(200.0, None, "Kason")], range(5))
    for tile in (3, 4):
        lines_ += _feed([(248.0, None, "Atom")], [tile], life=15) + _feed([(250.0, None, "Atom")], [tile], life=6)
        lines_[-1].obs = [_obs(o.t, 1, None, "Atom") for o in lines_[-1].obs]
    lines_ += _feed([(248.0, None, "Atom")], [2])
    lines_ += _feed([(250.0, "Atom", None, 0.90, _net(victim="Atom", p=0.70))], (0, 1, 5))
    assert _decide(lines_).died == {"Atom"}


def _hidden(lines_, intro):
    banner = lambda n, t: RoundEvent(t_start=t, t_end=t + 3, round_no=n, result="W", how="", confidence=1.0)
    match = MatchMap(1, [banner(1, 300.0), missing_round(1, 2, 900.0), banner(3, 900.0)], name="Bank",
                     intro_times={3: intro} if intro else {})
    KF.decide([match], lines_)
    return [ev.kills for ev in match.rounds]


def test_the_opening_screen_of_the_next_round_splits_the_round_without_banner():
    """Round 2 sem banner, com a tela de abertura do 3 lida em 590: o corte é ela, não a maior pausa (dentro do 3)."""
    lines_ = _feed([(200.0, None, "Spiritz"), (560.0, "Atom", None), (660.0, None, "Kason"), (790.0, None, "Atom")], range(5))
    _, hidden, last = _hidden(lines_, 590.0)
    assert hidden.died == {"Atom"} and not hidden.kills
    assert last.kills == {"Kason": 1, "Atom": 1} and not last.died and last.first_event().who == "Kason"


def test_a_reading_without_the_stretch_before_the_opening_keeps_the_round_unread():
    """A leitura de antes da 0.17.48 só tem o feed a partir da abertura do round 3: o round 2 continua não lido, mesmo com
    uma pausa grande dentro do 3."""
    lines_ = _feed([(200.0, None, "Spiritz"), (650.0, "GMZ", None), (780.0, None, "GMZ")], range(5))
    _, hidden, last = _hidden(lines_, 590.0)
    assert hidden is None or (not hidden.kills and not hidden.died)
    assert "GMZ" in last.died and last.first_event().who == "GMZ" and last.first_event().kind == "morte"


def _killed_then_died(second=False):
    """O Atom mata em 150,0 e a linha da morte dele, de 152,0, só é lida na tela 0; a tela 1 perdeu a linha da kill em
    151,5 e a acha de novo em 152,0. ``second``: a tela 1 mostra as duas, a de antes e outra kill dele."""
    dead = _feed([(150.0, None, "Atom"), (152.0, "Atom", None, 0.78, _net(victim="Atom"))], [0])
    blur = _feed([(150.0, None, "Atom"), (152.0, None, None)], (2, 3))
    for ln in blur[1::2]:
        ln.net_all = None
    old = _feed([(150.0, None, "Atom")], [1], life=LIFE if second else 4)
    return dead + blur + old + _feed([(152.0, None, "Atom", 0.60, _net("Atom", p=0.70))], [1])


def test_the_death_right_after_the_kill_is_not_stopped_by_the_old_line():
    """SSG 5/21 Kafe rounds 1 e 5: "Atom.100T -> Raid.SSG" e, em seguida, "Rival.SSG -> Atom.100T", lida com certeza numa
    tela; "Atom matou" noutra, na mesma hora, é a linha da kill, ainda no feed, e não o papel trocado."""
    rk = _decide(_killed_then_died() + _feed([(200.0, "GMZ", None)], range(4)))
    assert rk.kills == {"Atom": 1} and rk.died == {"Atom", "GMZ"}
    # com a de antes ainda viva na mesma tela, a outra linha é outra: continua contra a morte
    rk = _decide(_killed_then_died(second=True) + _feed([(200.0, "GMZ", None)], range(4)))
    assert "Atom" not in rk.died


@pytest.mark.parametrize("p, kills", [(0.02, {}), (0.90, {"GMZ": 1}), (None, {"GMZ": 1})])
def test_a_learned_nick_read_in_one_tile_needs_the_net(p, kills):
    """ELI 5/28 Border round 12: "GMZ" lido por um nick aprendido numa tela só, na linha do Hotancold com o começo do
    nome tampado. Sem a rede naquela linha (leitura antiga), como antes."""
    ln = _feed([(150.0, None, None)], [0])[0]
    ln.net_all = None if p is None else _net("GMZ", p=p)
    rk = KF.RoundKills()
    fe = KF.FeedEvent(150.0, "kill", "GMZ", 1, 1, lines=(ln,))
    KF._add_extra(rk, [fe], {(0, 150.0): ln})
    assert rk.kills == kills
    # em 2 telas ela conta como antes
    rk = KF.RoundKills()
    KF._add_extra(rk, [KF.FeedEvent(150.0, "kill", "GMZ", 1, 2, lines=(ln,))], {(0, 150.0): ln})
    assert rk.kills == {"GMZ": 1}
