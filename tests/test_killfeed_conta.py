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
