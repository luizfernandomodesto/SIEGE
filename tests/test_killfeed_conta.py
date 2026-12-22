"""A conta do round na grade (CONTA-F, ``killfeed._fill_kills``): no round ganho por eliminação que, depois da
ÚLTIMA-F, ainda tem menos de 5 kills, a kill lida numa tela só (abaixo de SINGLE_KILLER) completa a conta quando a
linha é bem vista, tem folga sobre o 2º nome e nasce junto com linhas de outras telas."""

from __future__ import annotations

import pytest

from r6rounds import killfeed as KF
from r6rounds.cause import OBJECTIVE
from r6rounds.rounds import MatchMap, RoundEvent

LOW = (0.30, False, 0.30, False)
BANNER = 300.0
T = 250.0                       # a linha da kill que só uma tela lê


def _obs(t, kill=None, victim=None, pos=0):
    names = []
    for w in KF.NAMES:
        a = list(LOW)
        if victim and w in victim:
            a[0], a[1] = victim[w], True
        if kill and w in kill:
            a[2], a[3] = kill[w], True
        names.append(tuple(a))
    return KF.Obs(t, pos, names, (0.2, False, 0.2, False))


def _line(tile, t, n=11, pos=0, **kw):
    return KF.Line(tile, t, n, [_obs(t + 0.5 * i, pos=pos, **kw) for i in range(min(n, KF.KEEP_OBS))])


def _kills(who="Kason", n=4):
    """``n`` kills nítidas de ``who`` no meio do round, nas telas 0 a 2."""
    return [_line(tile, 150.0 + 10.0 * i, kill={who: 0.90}) for i in range(n) for tile in range(3)]


def _single(who="Atom", score=0.70, tile=3, t=T, n=11, others=(0, 1), kill=None):
    """A linha lida só na tela ``tile`` (``who`` abaixo de SINGLE_KILLER) e a mesma linha física, sem nome lido,
    nas telas ``others``."""
    return [_line(tile, t, n=n, kill=kill or {who: score})] + [_line(o, t) for o in others]


def _decided(lines_, result="W", cause="kills"):
    ev = RoundEvent(t_start=BANNER, t_end=BANNER + 3, round_no=1, result=result, how="", confidence=1.0, cause=cause)
    KF.decide([MatchMap(1, [ev], name="Bank")], lines_)
    return ev.kills


def test_the_single_tile_kill_completes_the_won_round():
    """4 kills lidas e uma linha com o Atom 0,70 numa tela só (a mesma linha nasce em mais 2 telas sem nome): a
    5ª kill é do Atom. Ela conta, mas não é o primeiro duelo."""
    rk = _decided(_kills() + _single())
    assert rk.kills == {"Kason": 4, "Atom": 1}
    assert [(e.t, e.who) for e in rk.events if e.filled] == [(T, "Atom")]
    early = _decided(_kills() + _single(t=120.0))         # antes das outras: mesmo assim não é o primeiro duelo
    assert early.kills == {"Kason": 4, "Atom": 1}
    assert early.opening == ("Kason", KF.OPK) and not early.first_event().filled


def test_only_the_won_round_by_elimination_that_still_needs_it():
    base = _kills() + _single()
    assert _decided(base, result="L").kills == {"Kason": 4}
    assert _decided(base, cause=OBJECTIVE).kills == {"Kason": 4}
    assert _decided(_kills(n=5) + _single()).kills == {"Kason": 5}
    # na tela única, nada muda (o OCR lê a linha)
    ev = RoundEvent(t_start=BANNER, t_end=BANNER + 3, round_no=1, result="W", how="", confidence=1.0, cause="kills")
    KF.decide([MatchMap(1, [ev], name="Bank")], base, single=True)
    assert "Atom" not in ev.kills.kills


def test_the_line_must_be_well_seen_with_margin_and_other_tiles():
    """FILL_SEEN quadros, FILL_MARGIN de folga sobre o 2º nome e a linha física em FILL_NEAR outras telas."""
    assert _decided(_kills() + _single(n=KF.FILL_SEEN - 1)).kills == {"Kason": 4}
    assert _decided(_kills() + _single(kill={"Atom": 0.70, "GMZ": 0.66})).kills == {"Kason": 4}
    assert _decided(_kills() + _single(kill={"Atom": 0.70, "GMZ": 0.65})).kills == {"Kason": 4, "Atom": 1}
    assert _decided(_kills() + _single(others=(0,))).kills == {"Kason": 4}
    assert _decided(_kills() + _single(others=())).kills == {"Kason": 4}


def test_the_guards():
    """Não vale: para quem morreu antes da linha; para quem tem kill contada nos REBORN_S antes (a cópia
    renascida); quando a linha física já é de um evento contado nas outras telas (a tela leu outro nome nela).
    Uma kill comum do mesmo jogador logo DEPOIS não trava (duas kills em 3 s; só a achada de novo depois do
    banner trava: SSG 6/16 pt 2 Bank round 3, em ``test_killfeed``)."""
    dead = [_line(tile, 200.0, victim={"Atom": 0.92}) for tile in range(3)]
    assert _decided(_kills(n=3) + dead + _single()).kills == {"Kason": 3}
    own = [_line(tile, T - 4.0, kill={"Atom": 0.90}) for tile in range(3)]
    assert _decided(_kills(n=3) + own + _single()).kills == {"Kason": 3, "Atom": 1}
    after = [_line(tile, T + 3.0, kill={"Atom": 0.90}) for tile in range(3)]
    assert _decided(_kills(n=3) + after + _single()).kills == {"Kason": 3, "Atom": 2}
    other = [_line(tile, T, kill={"Spiritz": 0.90}) for tile in (0, 1, 2)] + [_line(3, T, kill={"Atom": 0.70})]
    assert _decided(_kills(n=3) + other).kills == {"Kason": 3, "Spiritz": 1}


def test_at_most_the_kills_that_are_missing_by_score():
    """Com uma kill faltando, a de nota maior; com duas, as duas."""
    two = _single("Atom", 0.70) + _single("Spiritz", 0.72, tile=4, t=T + 20.0)
    assert _decided(_kills() + two).kills == {"Kason": 4, "Spiritz": 1}
    assert _decided(_kills(n=3) + two).kills == {"Kason": 3, "Atom": 1, "Spiritz": 1}


def test_the_sixth_kill_leaves_only_in_the_grid():
    """6 kills lidas (impossível): na grade sai a vista em menos telas; na live de uma tela só toda kill é vista numa
    tela, então nenhuma sai (o TAB decide, ou fica o aviso): CAG 12/4 Villa round 1."""
    assert _decided(_kills(n=5) + [_line(0, 145.0, kill={"Atom": 0.90})]).kills == {"Kason": 5}
    one = [ln for ln in _kills(n=5) + [_line(0, 145.0, kill={"Atom": 0.90})] if ln.tile == 0]
    ev = RoundEvent(t_start=BANNER, t_end=BANNER + 3, round_no=1, result="W", how="", confidence=1.0, cause="kills")
    KF.decide([MatchMap(1, [ev], name="Bank")], one, single=True)
    assert ev.kills.kills == {"Kason": 5, "Atom": 1}
    assert KF.round_doubts(ev) == ["6 kills do time no round (o máximo é 5)"]


@pytest.mark.parametrize("pos, gap, kept", [(2, 3.5, False), (0, 3.5, True), (2, 12.0, True)])
def test_the_sixth_kill_of_a_single_screen_leaves_when_the_line_is_found_above(pos, gap, kept):
    """JJ 12/9 tela única, Bank round 12: a linha da última kill, já na 3ª fileira, é achada de novo 3,5 s depois.
    A que nasce embaixo, ou longe da outra kill do mesmo jogador, fica (o TAB decide)."""
    kills = [ln for ln in _kills(n=5) if ln.tile == 0]
    last = max(ln.birth for ln in kills)
    again = _line(0, last + gap, n=2, pos=pos, kill={"Kason": 0.90})
    ev = RoundEvent(t_start=BANNER, t_end=BANNER + 3, round_no=1, result="W", how="", confidence=1.0, cause="kills")
    KF.decide([MatchMap(1, [ev], name="Bank")], kills + [again], single=True)
    assert ev.kills.kills == {"Kason": 6 if kept else 5}


def _capped(rk, result="W"):
    ev = RoundEvent(t_start=BANNER, t_end=BANNER + 3, round_no=1, result=result, how="", confidence=1.0, cause="kills")
    ev.kills = rk
    KF.cap_kills([MatchMap(1, [ev], name="Bank")])
    return ev


def _event(t, who, tiles, **kw):
    return KF.FeedEvent(t, "kill", who, kw.pop("count", 1), tiles, **kw)


def test_no_round_ends_with_more_than_five_kills_of_the_team():
    """Regra do analista (22/12): são 5 adversários, então 6 kills nossas é impossível. No fim de tudo, sai a mais fraca
    (menos telas; entre as iguais, a que pode ser a mesma linha achada de novo) e o round ganha o aviso."""
    evs = [_event(100.0, "Atom", 1), _event(120.0, "Kason", 5), _event(130.0, "GMZ", 4), _event(140.0, "Spiritz", 5),
           _event(143.0, "Spiritz", 3), _event(160.0, "Hotancold", 3)]
    ev = _capped(KF.RoundKills({"Atom": 1, "Kason": 1, "GMZ": 1, "Spiritz": 2, "Hotancold": 1}, events=list(evs)))
    # a do primeiro duelo (Atom, 1 tela) não sai enquanto há outra; das de 3 telas, a cópia do Spiritz
    assert ev.kills.kills == {"Atom": 1, "Kason": 1, "GMZ": 1, "Spiritz": 1, "Hotancold": 1}
    assert ev.kills.opening == ("Atom", "OPK") and ev.kills.over == [("Spiritz", 143.0)]
    assert KF.round_doubts(ev) == ["o feed deu 6 kills do time no round e o máximo é 5: saiu a mais fraca "
                                   "(Spiritz às 2:23)"]


def test_the_kill_that_only_completed_the_count_leaves_first():
    evs = [_event(100.0 + 10 * i, "Kason", 2) for i in range(5)] + [_event(170.0, "Atom", 5, filled=True)]
    assert _capped(KF.RoundKills({"Kason": 5, "Atom": 1}, events=evs)).kills.kills == {"Kason": 5}


@pytest.mark.parametrize("kills, events, expected", [
    ({"Kason": 7}, [_event(100.0, "Kason", 5, count=7)], {"Kason": 5}),      # um evento só, com kills juntas
    ({"Kason": 4, "Atom": 4}, [], {"Kason": 3, "Atom": 2}),                  # soma sem eventos
    ({"Kason": 5}, [_event(100.0, "Kason", 5, count=5)], {"Kason": 5})])     # 5 é possível: nada muda
def test_the_limit_holds_whatever_gave_the_kills(kills, events, expected):
    ev = _capped(KF.RoundKills(dict(kills), events=events))
    assert ev.kills.kills == expected and bool(ev.kills.over) == (sum(kills.values()) > 5)


def test_the_limit_is_the_last_step_of_the_single_screen_reading():
    """Na tela única o ``decide`` deixa as 6 (o TAB decide qual sai); se ele não decide, o limite tira a mais fraca."""
    one = [ln for ln in _kills(n=5) + [_line(0, 145.0, kill={"Atom": 0.90})] if ln.tile == 0]
    ev = RoundEvent(t_start=BANNER, t_end=BANNER + 3, round_no=1, result="W", how="", confidence=1.0, cause="kills")
    maps = [MatchMap(1, [ev], name="Bank")]
    KF.decide(maps, one, single=True)
    assert sum(ev.kills.kills.values()) == 6
    KF.cap_kills(maps)
    assert sum(ev.kills.kills.values()) == 5 and len(ev.kills.over) == 1


def test_of_two_kills_together_the_second_has_only_the_tiles_with_both_lines():
    """5F 6/3 Bank round 1: a kill dobrada do Spiritz (2 das 5 telas com as duas linhas) é mais fraca que a do Atom, lida
    em 4 telas."""
    lines = [_line(tile, 140.0, kill={"Spiritz": 0.9}) for tile in range(5)]
    lines += [_line(tile, 140.5, kill={"Spiritz": 0.9}) for tile in range(2)]
    evs = [_event(100.0 + i, "Kason", 5) for i in range(3)] + [
        _event(139.5, "Atom", 4), _event(140.0, "Spiritz", 5, count=2, lines=tuple(lines))]
    ev = _capped(KF.RoundKills({"Kason": 3, "Atom": 1, "Spiritz": 2}, events=evs))
    assert ev.kills.kills == {"Kason": 3, "Atom": 1, "Spiritz": 1}


def test_the_line_of_their_team_kill_never_completes_the_round():
    """SSG 6/16 pt 2 Border round 11: o round abre com "Raid.SSG -> Dream.SSG" (o adversário matando o adversário), lida
    "GMZ" 0,63 numa tela só. As duas caixinhas têm a mesma cor (lado perto de 0 em 4 telas): não é a 5ª kill, que
    ninguém fez. Com a cor da kill nossa (perto de 1), a mesma linha completa a conta."""
    for side, kills in ((0.06, {"Kason": 4}), (0.95, {"Kason": 4, "GMZ": 1})):
        opening = _single(who="GMZ", score=0.63, t=120.0, others=(0, 1, 2))
        for i, ln in enumerate(opening):
            ln.side_apart = side + (0.05 if i % 2 else -0.05)
        assert _decided(_kills() + opening).kills == kills
    # a cor de uma tela só não basta para tirar
    opening = _single(who="GMZ", score=0.63, t=120.0)
    opening[0].side_apart = 0.02
    assert _decided(_kills() + opening).kills == {"Kason": 4, "GMZ": 1}
