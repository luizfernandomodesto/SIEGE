"""A tela que congela (a transmissão de quem vai cair) continua mostrando "2:xx" depois de o minuto acabar: não é outra fase de ação.

SSG 5/21 Labs round 3: a tela do Hotancold parou, a grade mudou com a saída dele, e só essa tela e as novas (na ordem de outro
round) ficavam na conta; o Atom, o GMZ e o Hotancold saíam "?"."""
from __future__ import annotations

from r6rounds import na_acao as A
from r6rounds import personagens as P
from r6rounds.rounds import MatchMap, RoundEvent

WHO = {"H": "Hotancold", "S": "Spiritz", "A": "Atom", "K": "Kason", "G": "GMZ"}
FIRST = {"Atom": "DEI", "GMZ": "DOK", "Hotancold": "ACE", "Spiritz": "TWI", "Kason": "SNA"}
NEXT = {"Atom": "MUT", "GMZ": "WAM", "Hotancold": "TAC", "Spiritz": "MIR", "Kason": "THO"}


def _row(tile, t0, order, picks, n=14, minute=2) -> list:
    icons = [[[picks[WHO[c]], 90]] + [[code, 60] for w, code in picks.items() if w != WHO[c]] for c in order]
    return [tile, t0, t0 + n, n, minute, {"atk": icons, "def": icons}]


def _place(tile, t0, order) -> list:
    notes = [[92 if w == WHO[c] else 70 for w in P.PLAYERS] + [30] for c in order]
    return [tile, t0, t0 + 5, 6, notes]


def _groups(*what) -> list[list[int]]:
    return [[row[0] for row in part] for part in A.by_action([[i, t, t + 5, 6, minute, {}] for i, (t, minute) in enumerate(what)])]


def test_the_stopped_screen_is_not_another_action():
    assert _groups((497, 2), (499, 2), (561, 2), (571, 1)) == [[0, 1, 2, 3]]
    assert _groups((497, 2), (561, 2), (571, 1), (650, 2), (712, 1)) == [[0, 1, 2], [3, 4]]
    # sem nenhuma tela em "1:xx" não dá para saber: ficam separadas, como antes
    assert _groups((497, 2), (561, 2)) == [[0], [1]]
    # as de verdade: o round abandonado e o refeito têm uma dronagem (45 s) no meio
    assert _groups((497, 2), (580, 2)) == [[0], [1]]
    assert _groups((497, 1), (500, 2)) == [[0], [1]]                    # (o "1:xx" veio um minuto depois do começo dela)


def test_the_round_with_the_stopped_screen_keeps_its_characters():
    before = ("AGKSH", "GKHSA", "ASHKG")                                # as telas da grade de antes da saída
    after = ("HAGSK", "HAGKS", "HASKG")                                 # as de depois, com os nicks só no round seguinte
    places = [_place(i, 440, o) for i, o in enumerate(before)] + [_place(10 + i, 690, o) for i, o in enumerate(after)]
    action = [_row(i, 497, o, FIRST) for i, o in enumerate(before)] + [_row(0, 561, before[0], FIRST, n=7)]
    now = ("AGSHK", "AGHKS", "ASHKG")                                   # a ordem de verdade delas neste round
    action += [_row(10 + i, 571, o, FIRST, minute=1) for i, o in enumerate(now)]
    action += [_row(10 + i, 750, o, NEXT) for i, o in enumerate(after)]
    rounds = []
    for i, end in enumerate((660.0, 900.0), start=3):
        ev = RoundEvent(end, end + 3, i, "W", "banner", 0.95)
        ev.side = "ATK"
        rounds.append(ev)
    P.decide([MatchMap(1, rounds, name="Labs")],
             {"jogadores": list(P.PLAYERS), "corridas": [], "lugares": places, "acao": action})
    assert [ev.picks for ev in rounds] == [FIRST, NEXT]
