"""As kills pela soma do que as telas leram (``somafeed``, 0.17.67). Tudo inventado, menos os números de duas linhas do Cyclops 4/11
Villa round 9."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from r6rounds import feedalt, readings
from r6rounds import killfeed as kf
from r6rounds import somafeed as S
from r6rounds.rounds import MatchMap, RoundEvent

NAMES = list(kf.NAMES)
WEAK = {"Atom": .10, "GMZ": .08, "Hotancold": .12, "Kason": .10, "Spiritz": .09}


def scores(who, p=.55):
    """As notas de uma tela que lê ``who`` mal: ``p`` para ele, e o resto espalhado. None: outro nome."""
    if who is None:
        return [.02] * 5
    return [p if n == who else WEAK[n] for n in NAMES]


def video(rows, events, *, died=(), result="W", cause="kills", **extra):
    """Um round de 0 a 200 s. ``rows``: (hora, quem matou, vítima, telas)."""
    lines, net = [], {}
    for t, killer, victim, tiles in rows:
        for tile in tiles:
            net[str(len(lines))] = scores(killer) + scores(victim)
            lines.append({"tela": tile, "t": t, "n": 11, "obs": [[t + q / 2, 0, *[0, 0, 0, 0] * 5, 0, 0, 0, 0] for q in range(4)]})
    ev = RoundEvent(round_no=2, result=result, t_start=200., t_end=205., how="", confidence=1.0, cause=cause)
    ev.kills = kf.RoundKills(kills={}, died=set(died), events=list(events), **extra)
    for e in events:
        if e.kind == "kill":
            ev.kills.kills[e.who] = ev.kills.kills.get(e.who, 0) + e.count
    first = RoundEvent(round_no=1, result="W", t_start=0., t_end=5., how="", confidence=1.0)
    maps = [MatchMap(number=1, name="Villa", rounds=[first, ev])]
    return maps, {"linhas": lines, "telas": [], feedalt.KEY: {"telas": {}, "linhas": {}, "rede_todas": net}}


def kill(t, who, count=1, **more):
    return kf.FeedEvent(t, "kill", who, count, 2, {1: (t, 0)}, **more)


FIVE = [(100., "Hotancold", None, (1, 2, 3, 4)), (120., "Spiritz", None, (1, 2, 3)), (121., "Kason", None, (1, 2, 3)),
        (130., "Kason", None, (1, 2)), (150., "Hotancold", None, (1, 2, 3, 4))]
READ = [kill(100., "Hotancold"), kill(120., "Spiritz", 2, clear=True), kill(130., "Kason")]


def test_the_screens_that_read_badly_add_up():
    """As notas de verdade das quatro telas na 1ª linha: nenhuma das duas primeiras vale sozinha."""
    net = [[.177, .261, .403, .062, .063, .019, .017, .027, .018, .024], [.12, .074, .295, .082, .102, .056, .042, .059, .079, .06],
           [.029, .047, .75, .023, .057, .023, .025, .034, .037, .035], [.028, .044, .835, .021, .024, .019, .047, .039, .017, .033]]
    lines = [SimpleNamespace(tile=n, birth=100., seen=11, obs=[SimpleNamespace(pos=0)], net_all=p) for n, p in enumerate(net)]
    [row] = S.rows(lines, 0., 200.)
    kills, deaths = S.plays([row])
    assert [w for w, _ in kills] == ["Hotancold"] and deaths == [] and len(row.lines) == 4
    assert S.plays(S.rows(lines[1:2], 0., 200.)) == ([], [])                    # (uma tela só não diz nada)


def test_the_round_that_misses_kills_takes_the_five_of_the_sum():
    maps, kills = video(FIVE, READ)
    assert S.complete(maps, kills) == 1
    rk = maps[0].rounds[1].kills
    assert rk.kills == {"Hotancold": 2, "Spiritz": 1, "Kason": 2} and rk.died == set()
    assert [(e.t, e.who, e.count) for e in rk.events] == [(100., "Hotancold", 1), (120., "Spiritz", 1), (121., "Kason", 1),
                                                          (130., "Kason", 1), (150., "Hotancold", 1)]
    assert S.complete(maps, kills) == 0                                         # (com a conta fechada, não mexe mais)


def test_the_first_duel_and_the_missing_death_come_from_the_sum():
    rows = [(100., "Kason", None, (1, 2, 3)), (102., None, "Kason", (1, 2, 3)), (110., "Atom", None, (1, 2)),
            (120., "Spiritz", None, (1, 2)), (130., None, "Atom", (1, 2, 3)), (140., "Spiritz", None, (1, 2)),
            (150., "Spiritz", None, (1, 2))]
    events = [kill(100., "Spiritz"), kf.FeedEvent(102., "morte", "Kason", 1, 3, {1: (102., 0)}), kill(120., "Spiritz"),
              kill(140., "Spiritz"), kill(150., "Spiritz")]
    maps, kills = video(rows, events, died=["Kason"])
    assert maps[0].rounds[1].kills.opening == ("Spiritz", "OPK") and S.complete(maps, kills) == 1
    rk = maps[0].rounds[1].kills
    assert rk.opening == ("Kason", "OPK") and rk.kills == {"Kason": 1, "Atom": 1, "Spiritz": 3} and rk.died == {"Kason", "Atom"}
    assert sum(e.kind == "morte" for e in rk.events) == 2


@pytest.mark.parametrize("rows, more", [
    (FIVE[:4], {}),                                                             # quatro linhas: falta kill na soma também
    ([*FIVE, (160., "GMZ", None, (1, 2))], {}),                                 # seis: sobra
    ([*FIVE[:4], (150., "Hotancold", None, (1,))], {}),                         # a quinta numa tela só
    ([*FIVE, (110., None, "Hotancold", (1, 2, 3))], {}),                        # o morto mataria depois de morto
    ([(100., "Hotancold", None, (1, 2)), *[(120. + 10 * n, "GMZ", None, (1, 2)) for n in range(4)]], {}),  # contra a leitura nítida
    (FIVE, {"died": ["Atom"]}),                                                 # a morte lida que a soma não vê
    (FIVE, {"theirs": [(140., "morte")]}),                                      # um deles morreu sem kill nossa: seriam seis
    (FIVE, {"not_read": True}), (FIVE, {"result": "L"}), (FIVE, {"cause": "objetivo"}),
])
def test_when_the_sum_does_not_close_nothing_changes(rows, more):
    maps, kills = video(rows, READ, **more)
    before = dict(maps[0].rounds[1].kills.kills)
    assert S.complete(maps, kills) == 0 and maps[0].rounds[1].kills.kills == before


def cut(kills, t, n):
    """As linhas nascidas em ``t`` somem da tela depois de ``n`` quadros."""
    for line in kills["linhas"]:
        if line["t"] == t:
            line["obs"] = line["obs"][:n]


def test_the_line_found_again_is_not_the_kill_nobody_read():
    """Todas as telas perderam a kill do Hotancold no meio (a do Kason a empurrou) e a acharam de novo; a 5ª kill, ninguém leu."""
    rows = [(100., "Hotancold", None, (1, 2, 3)), (102., "Hotancold", None, (1, 2, 3)), (102., "Kason", None, (1, 2, 3)),
            (120., "Spiritz", None, (1, 2, 3)), (150., "GMZ", None, (1, 2, 3))]
    events = [kill(100., "Hotancold"), kill(102., "Kason"), kill(120., "Spiritz"), kill(150., "GMZ")]
    maps, kills = video(rows, events)
    cut(kills, 100., 3)                                                         # (de 100 a 101 s, e de volta em 102)
    assert S.complete(maps, kills) == 0 and sum(maps[0].rounds[1].kills.kills.values()) == 4
    maps, kills = video(rows, events)                                           # (a 1ª ficou inteira, e ainda estava na tela às 102: são duas)
    for line in kills["linhas"][:3]:
        line["obs"] = [[100. + q / 2, *line["obs"][0][1:]] for q in range(6)]
    assert S.complete(maps, kills) == 1 and maps[0].rounds[1].kills.kills["Hotancold"] == 2


def test_the_line_of_a_few_screens_does_not_close_the_round():
    """Quatro kills em 5 telas e uma linha com outro nome em 2: a 5ª kill ninguém leu."""
    every = (1, 2, 3, 4, 5)
    rows = [(100., "GMZ", None, every), (120., "Hotancold", None, every), (130., "Atom", None, every), (136., "Kason", None, every),
            (139., "Atom", None, (6, 7))]
    maps, kills = video(rows, [kill(t, w) for t, w, *_ in rows[:4]])
    assert S.complete(maps, kills) == 0
    maps, kills = video([*rows[:4], (139., "Atom", None, (6, 7, 8))], [kill(t, w) for t, w, *_ in rows[:4]])
    assert S.complete(maps, kills) == 1


def test_old_readings_without_the_net_stay_as_they_were():
    maps, kills = video(FIVE, READ)
    del kills[feedalt.KEY]["rede_todas"]
    assert S.complete(maps, kills) == 0
    assert S.complete(maps, {"linhas": []}) == 0


def test_the_analysis_and_the_replay_both_call_it():
    import inspect

    from r6rounds import analyze

    assert "somafeed.complete(" in inspect.getsource(analyze.read_kills)
    assert "from .somafeed import complete" in inspect.getsource(readings.replay)
