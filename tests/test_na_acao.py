"""O personagem de cada jogador nosso no ataque, pelos cinco ícones do alto da tela (``na_acao``).

Regra do analista (22/12): a tela grande da escolha do ataque nunca vale para o personagem, porque na dronagem ainda dá para
trocar. Dela só sai a ordem dos jogadores; o personagem sai dos ícones, com a fase de ação já começada."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest

from r6rounds import na_acao as A
from r6rounds import personagens as P
from r6rounds.icones import slot_boxes
from r6rounds.rounds import MatchMap, RoundEvent

DATA = Path(__file__).parent / "data" / "barra_telas.npz"
WHO = {"H": "Hotancold", "S": "Spiritz", "A": "Atom", "K": "Kason", "G": "GMZ"}
# Lair, TL 11/3 (treino): o alto de 4 telas da grade em "2:50" do round 5 (ataque; o Hotancold com o defuser) e do 7 (defesa), e
# de uma delas na dronagem (0:19) e mais tarde (1:44). A ordem dos jogadores é a dos cards da escolha; o certo foi lido a olho.
ORDERS = {0: "HSAKG", 1: "SAKGH", 2: "HGAKS", 3: "HGASK", 4: "HSAKG", 5: "SAKGH", 6: "HGAKS", 7: "HGASK"}
ATTACK = {"Atom": "SNA", "GMZ": "DOK", "Hotancold": "ZOF", "Spiritz": "BB", "Kason": "STR"}
DEFENCE = {"Atom": "MUT", "GMZ": "WAM", "Hotancold": "TAC", "Spiritz": "MIR", "Kason": "THO"}
DRONE, LATER = 8, 9


def _top(i: int):
    with np.load(DATA) as z:
        return cv2.imdecode(z[f"t{i}"], cv2.IMREAD_COLOR), tuple(float(v) for v in z["meta"][i][3:])


def _people(i: int) -> dict[int, str]:
    return {k: WHO[c] for k, c in enumerate(ORDERS[i])}


def _watch(*screens, t0=100.0, n=5) -> list[list]:
    """As linhas de ``ActionWatcher`` com cada tela vista ``n`` vezes, uma por segundo."""
    watcher = A.ActionWatcher()
    for i in screens:
        for s in range(n):
            watcher.look(t0 + s, *_top(i), i)
    assert watcher.errors == 0
    return watcher.to_list()


def test_the_clock_tells_the_action_phase():
    """"2:xx" só existe na fase de ação. Na dronagem a barra mostra as armas, e nada é lido."""
    assert [A.in_action(*_top(i)) for i in range(10)] == [True] * 8 + [False] * 2
    assert _watch(DRONE, LATER) == []


@pytest.mark.parametrize("i", range(8))
def test_reads_the_five_icons_of_one_frame(i):
    truth, side = (ATTACK, "atk") if i < 4 else (DEFENCE, "def")
    top, geo = _top(i)
    names = A.molds()[1][side][0]
    got = [names[int(np.argmax(A.notes(A.icon_crop(top, box))[side]))] for box in slot_boxes(geo, top.shape[0])[:5]]
    assert dict(zip(_people(i).values(), got)) == truth


def test_the_screens_together():
    rows = _watch(0, 1, 2, 3)
    assert [(r[0], r[1], r[2], r[3]) for r in rows] == [(i, 100.0, 104.0, 5) for i in range(4)]
    assert A.choices([(_people(r[0]), r[4]["atk"]) for r in rows]) == ATTACK
    assert A.choices([(_people(r[0]), r[4]["def"]) for r in _watch(4, 5, 6, 7)]) == DEFENCE
    assert A.choices([]) == {}


def test_reads_a_few_frames_of_each_window():
    watcher = A.ActionWatcher()
    for s in range(200):
        watcher.look(100 + s / 5, *_top(0), 0)
    assert [(r[1], r[3]) for r in watcher.to_list()] == [(100.0, A.READS)]
    watcher.look(100 + A.WINDOW_S + 1, *_top(0), 0)             # outro round
    assert len(watcher.windows) == 2


def test_a_clock_misread_once_does_not_take_the_window():
    watcher = A.ActionWatcher()
    for t in (60, *range(100, 110)):
        watcher.look(float(t), *_top(0), 0)
    assert [(r[1], r[3]) for r in watcher.to_list()] == [(60.0, 1), (100.0, 10)]


def test_a_broken_image_only_counts_the_error():
    watcher = A.ActionWatcher()
    watcher.look(1.0, None, (10.0, 60.0, 4.0, 12.0), 0)
    assert (watcher.errors, watcher.to_list()) == (1, [])


def test_the_molds():
    ops = {code for code in P.ATK_NAMES}
    atk, defence = (set(A.molds()[1][side][0]) for side in A.SIDES)
    assert atk <= ops and defence <= set(P.NAMES)
    assert len(atk) >= 38 and len(defence) >= 37
    assert P.name_of(P.SENS) == "Sens" and P.name_of("SEN") == "Sentry"


# ------------------------------------------------------------------ a decisão do round

def _icons(order: str, picks: dict, note=90, rest=60) -> list[list]:
    others = ["ACE", "NOM", "IAN"]
    return [[[picks[WHO[c]], note]] + [[code, rest] for code in others if code != picks[WHO[c]]] for c in order]


def _row(tile, t0, order, picks, n=14, note=90) -> list:
    icons = _icons(order, picks, note)
    return [tile, t0, t0 + n, n, {"atk": icons, "def": icons}]


def _place(tile, t0, order, note=92) -> list:
    rows = []
    for c in order:
        notes = [70] * (len(P.PLAYERS) + 1)
        notes[-1] = 30
        if c != "-":
            notes[P.PLAYERS.index(WHO[c])] = note
        rows.append(notes if c != "-" else [0] * (len(P.PLAYERS) + 1))
    return [tile, t0, t0 + 5, 6, rows]


def _decide(places, action, sides=("ATK",), runs=()):
    rounds = []
    for i, side in enumerate(sides, start=1):
        ev = RoundEvent(250.0 * i, 250.0 * i + 3, i, "W", "banner", 0.95)
        ev.side = side
        rounds.append(ev)
    maps = [MatchMap(1, rounds, name="Lair")]
    P.decide(maps, {"jogadores": list(P.PLAYERS), "corridas": list(runs), "lugares": list(places), "acao": list(action)})
    return [ev.picks for ev in rounds]


def _run(tile, slot, who, t0, t1, code) -> list:
    notes = [70] * len(P.PLAYERS) + [30]
    notes[P.PLAYERS.index(who)] = 92
    return [tile, slot, t0, t1, 6, 626, code, 90, notes]


def test_attack_joins_the_order_of_the_cards_with_the_icons():
    got = _decide([_place(0, 20, "HSAKG"), _place(1, 20, "SAKGH")], [_row(0, 90, "HSAKG", ATTACK), _row(1, 91, "SAKGH", ATTACK)])
    assert got == [ATTACK]


def test_attack_never_uses_the_big_screen():
    """O nome escrito no card do ataque (se algum dia for lido) não vale: sem os ícones, o round fica sem personagem."""
    runs = [_run(0, k, WHO[c], 20, 40, ATTACK[WHO[c]]) for k, c in enumerate("HSAKG")]
    assert _decide([], [], runs=runs) == [{}]
    other = {**ATTACK, "Atom": "NOM"}                       # trocou na dronagem
    assert _decide([], [_row(0, 90, "HSAKG", other)], runs=runs) == [other]


def test_attack_uses_the_order_of_another_round_of_the_map():
    places = [_place(0, 20, "HSAKG"), _place(1, 20, "SAKGH")]
    action = [_row(0, 90, "HSAKG", ATTACK), _row(0, 340, "HSAKG", DEFENCE), _row(1, 340, "SAKGH", DEFENCE)]
    assert _decide(places, action, sides=("ATK", "ATK")) == [ATTACK, DEFENCE]
    # ... mas não quando ela mudou no mapa: aí sai em dúvida
    places.append(_place(0, 25, "SAKGH"))
    swapped = [_place(0, 20, "HSAKG"), _place(0, 520, "SAKGH")]
    action = [_row(0, 90, "HSAKG", ATTACK), _row(0, 340, "HSAKG", DEFENCE), _row(0, 590, "SAKGH", ATTACK)]
    assert _decide(swapped, action, sides=("ATK",) * 3) == [ATTACK, dict.fromkeys(P.PLAYERS, "?"), ATTACK]


def test_the_abandoned_round_and_the_late_screen_do_not_count():
    """Vale a última fase de ação do round (a do que foi refeito), e a tela que só aparece bem depois da primeira pode já estar
    assistindo um colega, com outra ordem."""
    places = [_place(0, 5, "HSAKG"), _place(1, 5, "SAKGH")]
    first = [_row(0, 60, "HSAKG", DEFENCE), _row(1, 60, "SAKGH", DEFENCE)]
    again = [_row(0, 160, "HSAKG", ATTACK), _row(1, 160 + P.START_S + 5, "HGAKS", ATTACK)]
    assert _decide(places, first + again) == [ATTACK]
    assert _decide(places, first + [_row(0, 160, "HSAKG", ATTACK, n=1)]) == [DEFENCE]       # um quadro só: engano do relógio


def test_doubt_when_two_operators_look_the_same():
    icons = _icons("HSAKG", ATTACK)
    icons[0] = [["ZOF", 80], ["MON", 79]]
    row = [0, 90, 104, 14, {"atk": icons, "def": icons}]
    assert _decide([_place(0, 20, "HSAKG")], [row]) == [{**ATTACK, "Hotancold": "?"}]
    assert _decide([_place(0, 20, "HSAKG")], [_row(0, 90, "HSAKG", ATTACK, note=45)])[0]["Atom"] == "?"


def test_defence_completes_only_what_the_cards_did_not_give():
    runs = [_run(tile, k, WHO[c], 20, 40, "CAS" if c == "A" else DEFENCE[WHO[c]])
            for tile in (0, 1) for k, c in enumerate("HSAKG") if c != "K"]
    action = [_row(0, 90, "HSAKG", DEFENCE), _row(1, 90, "HSAKG", DEFENCE)]
    assert _decide([], action, sides=("DEF",), runs=runs) == [{**DEFENCE, "Atom": "CAS"}]
    taken = {**DEFENCE, "Kason": "WAM", "GMZ": "ELA"}       # a barra daria ao Kason o personagem que o card deu ao GMZ
    action = [_row(tile, 90, "HSAKG", taken) for tile in (0, 1)]
    assert _decide([], action, sides=("DEF",), runs=runs) == [{**DEFENCE, "Atom": "CAS", "Kason": "?"}]


def test_sens_is_not_sentry():
    picks = {**ATTACK, "Atom": P.SENS}
    assert _decide([_place(0, 20, "HSAKG")], [_row(0, 90, "HSAKG", picks)]) == [picks]
