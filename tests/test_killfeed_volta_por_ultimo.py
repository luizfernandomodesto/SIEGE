"""As kills da volta das telas entram por último (0.17.60). A hora delas é estimada: a linha de verdade que outra regra acha tem que
ganhar da estimada, e o replay da última kill, que passa quando as telas voltam, não conta de novo."""
from dataclasses import replace

import pytest

from r6rounds import feedalt
from r6rounds import killfeed as KF
from r6rounds.rounds import MatchMap, RoundEvent

from tests.test_killfeed_tela_pequena import _faint
from tests.test_killfeed_troca_e_resto import _many, _row

T = 294.0
GONE, BACK = 299.5, 303.0                   # as 21 telas somem e voltam na grade nova
SCREENS = [[k, 60.0, GONE] for k in range(21)] + [[k, BACK, 420.0] for k in range(21)]
WEAK = tuple(0.30 if name == "Kason" else 0.02 for name in KF.NAMES) + (0.02,) * len(KF.NAMES)


def _decide(lines, labeled=()):
    evs = [RoundEvent(t_start=t, t_end=t + 3, round_no=n, result=r, how="", confidence=1.0, cause=c)
           for n, t, r, c in ((1, 60.0, "W", "kills"), (2, 300.0, "L", "objetivo"))]
    KF.decide([MatchMap(1, evs, name="Chalet")], _many() + lines, presence=SCREENS, labeled=list(labeled))
    return evs[-1].kills


def _replay():
    return [_row(k, BACK, n=3, kill="Kason") for k in range(5)]


def _learned(t):
    """A kill que só a leitura com os nicks aprendidos na live vê: a de sempre vê a linha, sem o nome."""
    lines = [_row(k, t, kill="Kason") for k in (0, 1)]
    return [KF.FeedEvent(t, "kill", "Kason", 1, 2, {ln.tile: (ln.birth, 0) for ln in lines}, lines=tuple(lines))]


@pytest.mark.parametrize("t", (293.0, 294.0, 296.0, 297.0))
def test_the_replay_of_a_kill_found_by_the_learned_names_is_the_same_kill(t):
    rk = _decide([_row(k, t, named=False, net=WEAK) for k in range(5)] + _replay(), _learned(t))
    assert rk.kills == {"Kason": 1} and [(e.t, e.late) for e in rk.events] == [(t, False)]


def test_the_pushed_line_keeps_its_time_when_the_replay_comes():
    pushed = [_faint(0, t=T, rows=(0, 1), n=11)] + [_faint(k, t=T + 0.5, rows=(1,), n=10) for k in (1, 2)]
    under = [_row(k, T + 0.5, victim="Atom") for k in range(3)]
    rk = _decide(pushed + under + _replay())
    assert rk.kills == {"Kason": 1} and rk.died == {"Atom"}
    assert [(e.t, e.kind, e.late) for e in rk.events] == [(T, "kill", False), (T + 0.5, "morte", False)]
    assert rk.first_event().who == "Kason"


@pytest.mark.parametrize("t", (293.0, 294.0, 296.0, 298.0))
@pytest.mark.parametrize("gap", (0.5, 2.0))
def test_the_replay_shows_the_kill_from_before_the_last_death(t, gap):
    """A 0.17.59 acertava: a kill do Kason, a morte do Atom logo depois e, quando as telas voltam, o replay com as duas linhas."""
    rk = _decide([_row(k, t, kill="Kason") for k in range(5)] + [_row(k, t + gap, n=8, victim="Atom") for k in range(5)] + _replay())
    assert rk.kills == {"Kason": 1} and rk.died == {"Atom"}


def test_the_line_read_by_the_screens_together_keeps_its_time():
    rk = _decide([_faint(k, t=T, n=11) for k in range(3)] + _replay())
    assert rk.kills == {"Kason": 1} and [(e.t, e.late) for e in rk.events] == [(T, False)]


def test_the_kill_nobody_saw_before_still_enters_without_a_time():
    rk = _decide(_replay())
    assert rk.kills == {"Kason": 1} and [e.late for e in rk.events] == [True]


@pytest.mark.parametrize("before, late", ((3.5, True), (0.5, False)))
def test_the_line_that_came_back_with_the_screens_and_another_rule_counted_has_no_time(before, late):
    """Tryout 5/5 Labs round 7: a hora era a das telas de volta (0:05), e a kill tinha saído antes (0:08). Agora sai "?"."""
    lines = tuple(_row(k, BACK, n=3, kill="Kason") for k in range(3))
    counted = KF.FeedEvent(BACK, "kill", "Kason", 1, 2, {0: (BACK, 0)}, lines=lines[:2])
    back = KF.FeedEvent(BACK - before, "kill", "Kason", 1, 3, {0: (BACK, 0)}, lines=lines, late=True)
    rk = KF.RoundKills(kills={"Kason": 1}, events=[counted])
    ev = RoundEvent(t_start=300.0, t_end=303.0, round_no=2, result="L", how="", confidence=1.0, cause="objetivo")
    assert KF._add_back(ev, rk, [back]) is late
    assert rk.kills == {"Kason": 1}
    assert [(e.t, e.late) for e in rk.events] == [(BACK - before, True) if late else (BACK, False)]


# ---------------------------------------------------------------- a live em que os nicks aprendidos trocam o nome lido
# (a leitura de sempre lê "Kason" fraco, e a dos nicks aprendidos, "GMZ", que é o certo)

LEARNED = {"telas": {str(t): {"usa_rot": True, "rotulados": list(KF.NAMES)} for t in range(21)}}


def _doubt(kind):
    p = {"GMZ": 0.35, "Kason": 0.25}
    mine = [p.get(name, 0.02) for name in KF.NAMES]
    return mine + [0.02] * 5 if kind == "kill" else [0.02] * 5 + mine


def _pair(tile, t, n, kind, main, learned, rows=(0,), net=None):
    """A mesma linha nas duas leituras: a de sempre e a com os nicks aprendidos."""
    key = "kill" if kind == "kill" else "victim"
    always, other = (_row(tile, t, n=n, rows=rows, net=net or _doubt(kind), **{key: who}) for who in (main, learned))
    labeled = replace(always)
    labeled.net_all, labeled.alt = None, other.obs
    return always, labeled


def _two_readings(pairs, gone, back):
    """O round pelo caminho de verdade: a leitura rotulada decide, e o que ela viu entra na de sempre."""
    screens = [[k, 60.0, gone] for k in range(21)] + [[k, back, 420.0] for k in range(21)]
    both = []
    for k in (1, 0):
        evs = [RoundEvent(t_start=t, t_end=t + 3, round_no=n, result=r, how="", confidence=1.0, cause=c)
               for n, t, r, c in ((1, 60.0, "W", "kills"), (2, 300.0, "L", "objetivo"))]
        both.append([MatchMap(1, evs, name="Chalet")])
        kw = {} if k else {"labeled": feedalt.extra_events(both[0], LEARNED), "renames": feedalt.rename_events(both[0], LEARNED)}
        KF.decide(both[-1], _many() + [p[k] for p in pairs], presence=screens, **kw)
    return both[1][0].rounds[-1].kills


@pytest.mark.parametrize("back", (301.0, 301.5, 302.0))
def test_the_kill_with_the_name_put_right_does_not_come_back_with_the_wrong_one(back):
    rk = _two_readings([_pair(k, 298.0, 4, "kill", "Kason", "GMZ") for k in range(5)]
                       + [_pair(k, back, int((303.0 - back) * 2) + 1, "kill", "Kason", "GMZ") for k in range(5)], 299.5, back)
    assert rk.kills == {"GMZ": 1}


def test_the_death_with_the_name_put_right_does_not_kill_another_player():
    rk = _two_readings([_pair(k, t, 4, "morte", "Kason", "GMZ") for t in (298.0, 301.5) for k in range(5)], 299.5, 301.5)
    assert rk.died == {"GMZ"}


def test_the_estimated_time_does_not_stop_the_learned_name():
    """O GMZ mata aos 297,5. Quando as telas voltam, a linha dele está embaixo de outra, do Kason: a kill de hora estimada da
    leitura rotulada parecia outra kill do GMZ ali, e o nome errado ficava, também no primeiro duelo."""
    lines = [_pair(k, 297.5, 2, "kill", "Kason", "GMZ") for k in range(5)]
    lines += [_pair(k, 301.5, 3, "kill", "Kason", "GMZ", rows=(1,)) for k in range(5)]
    lines += [_pair(k, 301.5, 5, "kill", "Kason", "Kason", net=[0.95 if x == "Kason" else 0.01 for x in KF.NAMES] + [0.01] * 5)
              for k in range(5)]
    rk = _two_readings(lines, 298.0, 301.5)
    assert rk.kills["GMZ"] == 1 and rk.first_event().who == "GMZ"
