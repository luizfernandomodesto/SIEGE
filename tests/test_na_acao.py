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
from r6rounds.rounds import MatchMap, RoundEvent

DATA = Path(__file__).parent / "data" / "barra_telas.npz"
WHO = {"H": "Hotancold", "S": "Spiritz", "A": "Atom", "K": "Kason", "G": "GMZ"}
# Lair, TL 11/3 (treino): o alto de 4 telas da grade em "2:50" do round 5 (ataque; o Hotancold com o defuser) e do 7 (defesa), e
# de uma delas na dronagem (0:19) e mais tarde (1:44). A ordem dos jogadores é a dos cards da escolha; o certo foi lido a olho.
ORDERS = {0: "HSAKG", 1: "SAKGH", 2: "HGAKS", 3: "HGASK", 4: "HSAKG", 5: "SAKGH", 6: "HGAKS", 7: "HGASK"}
ATTACK = {"Atom": "SNA", "GMZ": "DOK", "Hotancold": "ZOF", "Spiritz": "BB", "Kason": "STR"}
DEFENCE = {"Atom": "MUT", "GMZ": "WAM", "Hotancold": "TAC", "Spiritz": "MIR", "Kason": "THO"}
DRONE, LATER = 8, 9
DOUBTS = dict.fromkeys(P.PLAYERS, "?")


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
    """"2:xx" e "1:xx" só existem na fase de ação. Na dronagem a barra mostra as armas, e nada é lido."""
    assert [A.minute(*_top(i)) for i in range(10)] == ["2"] * 8 + ["", "1"]
    assert _watch(DRONE) == []
    assert [(r[1], r[3], r[4]) for r in _watch(LATER)] == [(100.0, 5, 1)]


@pytest.mark.parametrize("i", range(8))
def test_reads_the_five_icons_of_one_frame(i):
    truth, side = (ATTACK, "atk") if i < 4 else (DEFENCE, "def")
    top, geo = _top(i)
    assert _best_icons(i, top, geo, side) == truth


def _best_icons(i, top, geo, side) -> dict[str, str]:
    names = A.molds()[1][side][0]
    got = [names[int(np.argmax(A.notes(A.icon_crop(top, box))[side]))] for box in A.boxes(geo)]
    return dict(zip(_people(i).values(), got))


def test_the_screens_together():
    rows = _watch(0, 1, 2, 3)
    assert [(r[0], r[1], r[2], r[3]) for r in rows] == [(i, 100.0, 104.0, 5) for i in range(4)]
    assert A.choices([(_people(r[0]), r[5]["atk"]) for r in rows]) == ATTACK
    assert A.choices([(_people(r[0]), r[5]["def"]) for r in _watch(4, 5, 6, 7)]) == DEFENCE
    assert A.choices([]) == {}


def test_the_bar_on_the_edge_of_the_screen():
    """Com a barra colada no alto da tela a caixa do ícone passa da borda: o ícone não pode sair achatado (SSG 8/30 Chalet)."""
    for screens, side, truth in (((0, 1, 2, 3), "atk", ATTACK), ((4, 5, 6, 7), "def", DEFENCE)):
        watcher = A.ActionWatcher()
        for i in screens:
            top, geo = _top(i)
            cut = int(geo[2]) - 3
            assert cut > 0
            for s in range(3):
                watcher.look(100.0 + s, top[cut:], (*geo[:2], geo[2] - cut, geo[3]), i)
        assert A.choices([(_people(r[0]), r[5][side]) for r in watcher.to_list()]) == truth


def test_reads_a_few_frames_of_each_action():
    watcher = A.ActionWatcher()
    for s in range(200):
        watcher.look(100 + s / 5, *_top(0), 0)
    assert [(r[1], r[3]) for r in watcher.to_list()] == [(100.0, A.READS)]
    watcher.look(170.0, *_top(LATER), 0)                        # o "1:xx" do mesmo round
    assert len(watcher.windows) == 1
    watcher.look(175.0, *_top(0), 0)                            # o relógio voltou ao "2:xx": outro round
    assert len(watcher.windows) == 2


def test_a_clock_misread_once_does_not_take_the_window():
    watcher = A.ActionWatcher()
    for t in (60, *range(100, 110)):
        watcher.look(float(t), *_top(0), 0)
    assert [(r[1], r[3]) for r in watcher.to_list()] == [(60.0, 1), (100.0, 10)]
    watcher = A.ActionWatcher()                                 # os segundos lidos no lugar do minuto: de 10 em 10 s
    for t in (10, 11, 20, 21, 30, 31):
        watcher.look(float(t), *_top(0), 0)
    assert max(r[3] for r in watcher.to_list()) < A.MIN_READS


def test_any_moment_after_the_operators_are_locked_will_do():
    """Do "operators locked" até o fim do round os personagens e a ordem são os mesmos (analista, 23/12): a tela que não foi
    lida no começo da ação é lida mais tarde, e é do mesmo round."""
    watcher = A.ActionWatcher()
    for s in range(20):
        watcher.look(100.0 + s, *_top(0), 0)
        watcher.look(145.0 + s, *_top(1), 1)                    # "2:xx", 45 s depois
        watcher.look(190.0 + s, *_top(LATER), 2)                # "1:xx"
    rows = watcher.to_list()
    assert [(r[0], r[1], r[3], r[4]) for r in rows] == [(0, 100.0, A.READS, 2), (1, 145.0, A.READS, 2), (2, 190.0, A.READS, 1)]
    assert A.by_action(rows) == [rows]
    assert A.choices([(people, r[5]["atk"]) for people, r in zip((_people(0), _people(1), _people(3)), rows)]) == ATTACK


def test_the_actions_of_a_window_are_told_apart():
    """O round abandonado e o que foi refeito, na mesma janela: o relógio só anda para trás."""
    def rows(*what):
        return [[i, t, t + 5, 6, minute, {}] for i, (t, minute) in enumerate(what)]

    def groups(*what):
        return [[row[0] for row in part] for part in A.by_action(rows(*what))]

    assert groups((60, 2), (62, 2), (118, 2), (180, 1)) == [[0, 1, 2, 3]]
    assert groups((60, 2), (170, 2)) == [[0], [1]]
    assert groups((60, 2), (150, 1), (170, 2), (240, 1)) == [[0, 1], [2, 3]]
    assert groups((60, 1), (100, 2)) == [[0], [1]]
    assert groups((60, 1), (130, 1)) == [[0], [1]]


def test_the_place_that_already_worked_is_tried_again():
    """O placar achado no lugar errado (um número da imagem) não perde a tela: a geometria que já serviu nela continua valendo."""
    watcher = A.ActionWatcher()
    top, geo = _top(0)
    for s in range(3):
        watcher.look(100.0 + s, top, geo, 0)
    for s in range(3, 8):
        watcher.look(100.0 + s, top, (geo[0] + 30, geo[1] + 15, geo[2], geo[3]), 0)
    assert [(r[1], r[3]) for r in watcher.to_list()] == [(100.0, 8)]


def _stretched(i: int, wide: float):
    """A tela ``i`` com a barra ``wide`` px mais larga e o meio no mesmo lugar (outra transmissão na tela da grade)."""
    top, geo = _top(i)
    now = (geo[0] - wide / 2, geo[1] + wide / 2, geo[2], geo[3])
    k = (now[1] - now[0]) / (geo[1] - geo[0])
    return cv2.warpAffine(top, np.float32([[k, 0, now[0] - k * geo[0]], [0, 1, 0]]), top.shape[1::-1],
                          borderMode=cv2.BORDER_REPLICATE), now


@pytest.mark.parametrize("wide", (-7.0, 7.0))
def test_the_old_place_does_not_win_over_the_one_that_fits_the_icons(wide):
    """Outra transmissão entrou na tela: o relógio continua legível com a geometria velha (o meio da barra é o mesmo), mas os
    ícones dela cairiam no lugar do vizinho."""
    for i, side, truth in ((0, "atk", ATTACK), (2, "atk", ATTACK), (4, "def", DEFENCE)):
        watcher = A.ActionWatcher()
        top, geo = _stretched(i, wide)
        for s in range(3):
            watcher.look(100.0 + s, *_top(i), 0)
        assert A.minute(top, _top(i)[1]) == "2"
        for s in range(3):
            watcher.look(350.0 + s, top, geo, 0)
        last = watcher.to_list()[-1]
        assert last[1] == 350.0
        assert sum(_people(i)[k] in truth and icon[0][0] == truth[_people(i)[k]] for k, icon in enumerate(last[5][side])) >= 4


def test_a_stretch_read_out_of_order_is_another_window():
    watcher = A.ActionWatcher()
    for t in (*range(1000, 1010), *range(500, 510)):
        watcher.look(float(t), *_top(0), 0)
    assert [(r[1], r[3]) for r in watcher.to_list()] == [(1000.0, 10), (500.0, 10)]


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
    others = ["ACE", "NOM", "IAN", *picks.values()]
    return [[[picks[WHO[c]], note]] + [[code, rest] for code in others if code != picks[WHO[c]]] for c in order]


def _row(tile, t0, order, picks, n=14, note=90, rest=60, minute=2) -> list:
    icons = _icons(order, picks, note, rest)
    return [tile, t0, t0 + n, n, minute, {"atk": icons, "def": icons}]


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
    # ... uma tela só, e nenhum round depois dizendo que a ordem continua a mesma: não dá para saber
    alone = [_row(0, 90, "HSAKG", ATTACK), _row(0, 340, "SAKGH", ATTACK)]
    assert _decide(places[:1], alone, sides=("ATK", "ATK")) == [ATTACK, DOUBTS]
    both = [_place(0, 20, "HSAKG"), _place(0, 520, "HSAKG")]
    assert _decide(both, [_row(0, 340, "HSAKG", ATTACK)], sides=("ATK",) * 3)[1] == ATTACK
    # ... nem quando ela mudou no mapa
    swapped = [_place(0, 20, "HSAKG"), _place(0, 520, "SAKGH")]
    action = [_row(0, 90, "HSAKG", ATTACK), _row(0, 340, "HSAKG", DEFENCE), _row(0, 590, "SAKGH", ATTACK)]
    assert _decide(swapped, action, sides=("ATK",) * 3) == [ATTACK, DOUBTS, ATTACK]


def test_the_abandoned_round_does_not_count():
    """Vale a última fase de ação do round: a do que foi refeito, mesmo lida em menos telas que a do abandonado."""
    places = [_place(i, 5, order) for i, order in enumerate(("HSAKG", "SAKGH", "HGAKS", "HGASK"))]
    first = [_row(i, 60, order, DEFENCE) for i, order in enumerate(("HSAKG", "SAKGH", "HGAKS", "HGASK"))]
    assert _decide(places, first + [_row(0, 170, "HSAKG", ATTACK), _row(1, 170, "SAKGH", ATTACK)]) == [ATTACK]
    assert _decide(places, first + [_row(0, 170, "HSAKG", ATTACK, n=1)]) == [DEFENCE]       # um quadro só: engano do relógio


def test_the_redone_round_read_worse_than_the_abandoned_one():
    """O refeito lido em poucos quadros não devolve, com certeza, os personagens do abandonado."""
    orders = ("HSAKG", "SAKGH", "HGAKS", "HGASK")
    places = [_place(i, 5, order) for i, order in enumerate(orders)] + [_place(i, 110, order) for i, order in enumerate(orders)]
    first = [_row(i, 60, order, DEFENCE) for i, order in enumerate(orders)]
    assert _decide(places, first + [_row(i, 200, order, ATTACK, n=5) for i, order in enumerate(orders)]) == [DOUBTS]
    assert _decide(places, first[:1] + [_row(0, 200, "HSAKG", ATTACK, n=6)]) == [ATTACK]        # uma tela só no vídeo todo
    # ... os 3 segundos finais do round ("2.13") são os mesmos personagens
    assert _decide(places, first + [_row(i, 200, order, DEFENCE, n=3) for i, order in enumerate(orders)]) == [DEFENCE]


def test_an_action_too_far_from_the_end_is_of_another_round():
    """A janela do 1º round começa até 7 minutos antes do banner; a ação dele, no máximo 4 e pouco."""
    orders = ("HSAKG", "SAKGH", "HGAKS")
    for t0, want in ((1030.0, {}), (1200.0, ATTACK)):
        ev = RoundEvent(1420.0, 1423.0, 1, "W", "banner", 0.95)
        ev.side = "ATK"
        P.decide([MatchMap(1, [ev], name="Lair")],
                 {"jogadores": list(P.PLAYERS), "corridas": [], "lugares": [_place(i, t0 - 60, o) for i, o in enumerate(orders)],
                  "acao": [_row(i, t0, o, ATTACK) for i, o in enumerate(orders)]})
        assert ev.picks == want


def test_defence_of_the_redone_round():
    """Só os cards do round abandonado foram lidos: valem os ícones do refeito."""
    orders = ("HSAKG", "SAKGH", "HGAKS")
    redone = dict(zip(DEFENCE, ("CAS", "ELA", "SMO", "JAG", "KAI")))
    runs = [_run(i, k, WHO[c], 10, 40, DEFENCE[WHO[c]]) for i, order in enumerate(orders) for k, c in enumerate(order)]
    first = [_row(i, 90, order, DEFENCE) for i, order in enumerate(orders)]
    assert _decide([], first, sides=("DEF",), runs=runs) == [DEFENCE]
    assert _decide([], first + [_row(i, 200, order, redone) for i, order in enumerate(orders)], sides=("DEF",), runs=runs) == [redone]


def test_the_icons_tell_the_side_when_nothing_else_does():
    places = [_place(i, 20, order) for i, order in enumerate(("HSAKG", "SAKGH"))]
    rows = [_row(i, 90, order, ATTACK) for i, order in enumerate(("HSAKG", "SAKGH"))]
    assert _decide(places, rows, sides=(None,)) == [DOUBTS]                             # os dois lados iguais: não dá para saber
    assert _decide(places, [], sides=(None,)) == [{}]
    for row in rows:
        row[5] = {"atk": row[5]["atk"], "def": [[["MUT", 70], ["CAS", 60]]] * 5}
    assert _decide(places, rows, sides=(None,)) == [ATTACK]


def test_the_order_is_the_one_of_the_choice_right_before_the_action():
    """Na escolha do refeito a tela já era de outro jogador."""
    places = [_place(0, 5, "HSAKG"), _place(0, 110, "SAKGH")]
    assert _decide(places, [_row(0, 60, "HSAKG", DEFENCE), _row(0, 170, "SAKGH", ATTACK)]) == [ATTACK]
    assert _decide(places, [_row(0, 60, "HSAKG", DEFENCE)]) == [DEFENCE]


def test_one_order_read_does_not_beat_the_other_screens():
    """No round só a tela 0 leu os nicks, e ela passou a mostrar outra transmissão antes da ação: as outras telas desmentem."""
    orders = ("HSAKG", "SAKGH", "HGAKS", "HGASK")
    places = [_place(i, t, order) for t in (20, 520) for i, order in enumerate(orders)] + [_place(0, 270, "HSAKG")]
    rest = [_row(i, 340, order, ATTACK) for i, order in enumerate(orders)][1:]
    assert _decide(places, [_row(0, 340, "SAKGH", ATTACK), *rest], sides=("ATK",) * 3)[1] == DOUBTS
    assert _decide(places, [_row(0, 340, "HSAKG", ATTACK), *rest], sides=("ATK",) * 3)[1] == ATTACK
    assert _decide(places, [_row(0, 340, "SAKGH", ATTACK), rest[0]], sides=("ATK",) * 3)[1] == DOUBTS


def test_a_round_read_only_later():
    """A barra só foi lida no "1:xx": a escolha dele é a de antes do "2:xx"."""
    places = [_place(0, 3, "HSAKG"), _place(1, 3, "SAKGH")]
    late = [_row(0, 200, "HSAKG", ATTACK, minute=1), _row(1, 210, "SAKGH", ATTACK, minute=1)]
    assert _decide(places, late) == [ATTACK]
    first = [_row(0, 90, "HSAKG", ATTACK), late[1]]             # uma tela no começo, a outra mais tarde: as duas contam
    assert _decide(places, first) == [ATTACK]
    first[0] = _row(0, 90, "HSAKG", {**ATTACK, "Atom": "NOM"}, note=70)
    assert _decide(places, first)[0]["Atom"] == "SNA"


def test_the_screens_have_to_agree():
    """Uma tela com os mesmos personagens noutra ordem (outra transmissão entrou no lugar)."""
    places = [_place(0, 20, "HSAKG"), _place(1, 20, "SAKGH"), _place(2, 20, "HGAKS")]
    wrong = _row(0, 90, "SAKGH", ATTACK, note=92)               # os cards diziam HSAKG
    assert _decide(places, [wrong, _row(1, 90, "SAKGH", ATTACK, note=80)]) == [DOUBTS]
    assert _decide(places, [wrong, _row(1, 90, "SAKGH", ATTACK, note=80), _row(2, 90, "HGAKS", ATTACK, note=80)]) == [ATTACK]
    # o Atom e o Kason trocados de lugar: só os dois ficam em dúvida
    swapped = _row(0, 90, "HSKAG", ATTACK, note=92)
    assert _decide(places, [swapped, _row(1, 90, "SAKGH", ATTACK, note=80)]) == [{**ATTACK, "Atom": "?", "Kason": "?"}]


def test_one_or_two_screens_need_more():
    icons = _row(0, 90, "HSAKG", ATTACK)[5]
    icons["atk"][0] = [["ZOF", 80], ["MON", 76]]
    rows = [[i, 90, 104, 14, 2, icons] for i in range(3)]
    places = [_place(i, 20, "HSAKG") for i in range(3)]
    assert _decide(places, rows[:2]) == [{**ATTACK, "Hotancold": "?"}]
    assert _decide(places, rows) == [ATTACK]


def test_a_low_note_needs_a_bigger_gap():
    """O personagem sem molde (novo no jogo) fica parecido com algum outro, com nota baixa e pouca folga: dúvida."""
    places = [_place(i, 20, order) for i, order in enumerate(("HSAKG", "SAKGH", "HGAKS"))]
    for note, want in ((66, "?"), (90, "ZOF")):
        rows = [_row(i, 90, order, ATTACK) for i, order in enumerate(("HSAKG", "SAKGH", "HGAKS"))]
        for row, k in zip(rows, (0, 4, 0)):
            row[5]["atk"][k] = [["ZOF", note], ["MON", note - 4]]
        assert _decide(places, rows)[0] == {**ATTACK, "Hotancold": want}


def test_a_substitute_does_not_give_his_operator_to_who_is_missing():
    """O card apareceu com o nick de um reserva: o titular que falta não está jogando. O card que não apareceu (a tela cortada
    na borda) é de quem falta, se o nick dele foi lido noutra tela."""
    sub, hidden = _place(0, 20, "HSAKG"), _place(0, 20, "-SAKG")
    sub[4][0] = [70] * len(P.PLAYERS) + [30]
    assert _decide([sub], [_row(0, 90, "HSAKG", ATTACK)]) == [{**ATTACK, "Hotancold": "?"}]
    cut, whole, action = _row(0, 90, "HSAKG", ATTACK), _row(1, 90, "SAKGH", ATTACK), _place(1, 20, "SAKGH")
    assert _decide([hidden], [cut]) == [{**ATTACK, "Hotancold": "?"}]
    assert _decide([hidden, action], [cut, whole]) == [ATTACK]
    action[4][4] = [70] * len(P.PLAYERS) + [30]                 # na outra tela o card dele tem o nick do reserva
    assert _decide([hidden, action], [cut, whole]) == [{**ATTACK, "Hotancold": "?"}]
    you = _place(0, 20, "HSAKG")
    you[4][4] = [59, 50, 52, 46, 45, 90]                        # o "YOU" do dono da tela
    assert _decide([you], [_row(0, 90, "HSAKG", ATTACK)]) == [ATTACK]


def test_doubt_when_two_operators_look_the_same():
    icons = _icons("HSAKG", ATTACK)
    icons[0] = [["ZOF", 80], ["MON", 79]]
    row = [0, 90, 104, 14, 2, {"atk": icons, "def": icons}]
    assert _decide([_place(0, 20, "HSAKG")], [row]) == [{**ATTACK, "Hotancold": "?"}]
    assert _decide([_place(0, 20, "HSAKG")], [_row(0, 90, "HSAKG", ATTACK, note=45)])[0]["Atom"] == "?"


def test_defence_completes_only_what_the_cards_did_not_give():
    runs = [_run(tile, k, WHO[c], 20, 40, "CAS" if c == "A" else DEFENCE[WHO[c]])
            for tile in (0, 1) for k, c in enumerate("HSAKG") if c != "K"]
    runs += [_run(0, 3, "Kason", 18, 19, "?")]                  # o card do Kason só apareceu num instante, sem o nome
    action = [_row(0, 90, "HSAKG", DEFENCE), _row(1, 90, "HSAKG", DEFENCE)]
    assert _decide([], action, sides=("DEF",), runs=runs) == [{**DEFENCE, "Atom": "CAS"}]
    taken = {**DEFENCE, "Kason": "WAM", "GMZ": "ELA"}       # a barra daria ao Kason o personagem que o card deu ao GMZ
    action = [_row(tile, 90, "HSAKG", taken) for tile in (0, 1)]
    assert _decide([], action, sides=("DEF",), runs=runs) == [{**DEFENCE, "Atom": "CAS", "Kason": "?"}]


def test_the_icon_never_names_a_card_that_could_not_be_read_without_being_sure():
    """O nome ilegível pode ser um operador novo, sem molde: a barra daria o mais parecido com ele."""
    runs = [_run(tile, k, WHO[c], 20, 40, P.UNREAD if c == "A" else DEFENCE[WHO[c]]) for tile in (0, 1) for k, c in enumerate("HSAKG")]
    close = [_row(tile, 90, "HSAKG", DEFENCE, note=72) for tile in (0, 1)]
    clear = [_row(tile, 90, "HSAKG", DEFENCE) for tile in (0, 1)]
    assert _decide([], close, sides=("DEF",), runs=runs) == [{**DEFENCE, "Atom": "?"}]
    assert _decide([], clear, sides=("DEF",), runs=runs) == [DEFENCE]


def test_the_redone_round_uses_the_order_of_the_map(monkeypatch):
    """O round de ataque refeito no remake, sem os nicks lidos: a ordem das telas é a dos outros rounds do mapa."""
    from types import SimpleNamespace

    import r6rounds.killfeed as KF

    ev = RoundEvent(250.0, 253.0, 1, "W", "banner", 0.95)
    ev.side, ev.kills = "ATK", SimpleNamespace(redone=900.0)
    new = RoundEvent(900.0, 903.0, 1, "W", "banner", 0.95)
    maps = [MatchMap(1, [ev], name="Lair")]
    maps[0].discarded = [new]
    monkeypatch.setattr(KF, "_redone_rounds", lambda m: [(0, 0, 0)])
    monkeypatch.setattr(KF, "redone_start", lambda m, e, n: 700.0)
    action = [_row(0, 90, "HSAKG", DEFENCE), _row(0, 800, "HSAKG", ATTACK), _row(1, 800, "SAKGH", ATTACK)]
    data = {"jogadores": list(P.PLAYERS), "corridas": [], "lugares": [_place(0, 20, "HSAKG"), _place(1, 20, "SAKGH")], "acao": action}
    P.decide(maps, data)
    assert ev.picks == DEFENCE
    P.decide_redone(maps, data)
    assert ev.picks == ATTACK


# ------------------------------------------------------------------ os nicks na escolha do ataque

def _fake_cards(monkeypatch, screens):
    """``cards``/``nick_notes`` de mentira: a "imagem" é a ordem dos nicks ("-" = a plaquinha não apareceu; "x" = sem cards)."""
    def cards(tile):
        order = screens[int(tile[0, 0, 0])]
        return None if order == "x" else ([(float(k), c != "-") for k, c in enumerate(order)], 240.0, float(tile[0, 0, 0]), 240.0)

    def cut(tile, x, top, *_):
        return np.array([[top, x]])

    def nick_notes(nick):
        notes = [0.6] * len(P.PLAYERS) + [0.3]
        notes[P.PLAYERS.index(WHO[screens[int(nick[0, 0])][int(nick[0, 1])]])] = 0.94
        return notes

    monkeypatch.setattr(P, "cards", cards)
    monkeypatch.setattr(P, "_cut", cut)
    monkeypatch.setattr(P, "_gray", lambda image: image)
    monkeypatch.setattr(P, "nick_notes", nick_notes)


def _screen_of(i) -> np.ndarray:
    return np.full((352, 626, 3), i, np.uint8)


def test_the_nicks_of_another_stream_on_the_same_place(monkeypatch):
    _fake_cards(monkeypatch, ["HSAKG", "SAKGH", "x"])
    watcher = P.PickWatcher()
    for s in range(120):
        watcher.nicks(s / 2, _screen_of(2 if s < 20 else 0 if s < 60 else 1), 0)
    rows = watcher.to_dict()["lugares"]
    assert watcher.errors == 0
    assert [r[0] for r in rows] == [0, 0] and 10 <= rows[0][1] <= 11 and rows[0][2] < 30 <= rows[1][1] <= 33
    assert rows[0][3] <= P.NICK_READS + 5                       # lida a escolha, só uma olhada a cada 3 s
    assert [P._order_in({"lugares": rows}, 0, lo, 90)[0] for lo in (0, 30)] == [_people(1), _people(1)]
    assert P._order_in({"lugares": rows[:1]}, 0, 0, 90)[0] == _people(0)


def test_a_plate_missing_in_some_frames_keeps_its_note(monkeypatch):
    _fake_cards(monkeypatch, ["HSAKG", "-SAKG", "H-AKG"])
    watcher = P.PickWatcher()
    for s, i in enumerate((0, 1, 1, 2, 2, 0)):
        watcher.nicks(float(s), _screen_of(i), 0)
    (row,) = watcher.to_dict()["lugares"]
    assert row[3] == 6 and [max(notes) for notes in row[4]] == [94] * 5


def test_no_cards_are_looked_for_during_the_action(monkeypatch):
    _fake_cards(monkeypatch, ["HSAKG"])
    watcher = P.PickWatcher()
    for s in range(5):
        watcher.action.look(100.0 + s, *_top(0), 0)
    watcher.nicks(110.0, _screen_of(0), 0)
    assert watcher.places == []
    watcher.nicks(170.0, _screen_of(0), 0)
    assert len(watcher.places) == 1
    # ... a não ser que o round já seja outro (o anterior acabou logo)
    watcher = P.PickWatcher(starts=[50.0, 130.0])
    for s in range(5):
        watcher.action.look(100.0 + s, *_top(0), 0)
    for t in (110.0, 129.0, 135.0):
        watcher.nicks(t, _screen_of(0), 0)
    assert [row[1] for row in watcher.places] == [135.0]


def test_sens_is_not_sentry():
    picks = {**ATTACK, "Atom": P.SENS}
    assert _decide([_place(0, 20, "HSAKG")], [_row(0, 90, "HSAKG", picks)]) == [picks]


ICONS = Path(__file__).parent / "data" / "barra_icones.npz"


@pytest.mark.parametrize("op", ["KAL", "IQ", "MAV", "NOK", "ZER", "VIG", "DOC", "ROO"])
def test_the_operators_never_seen_in_training(op):
    """Recortes da barra (lives de treino, conferidos a olho) dos personagens que nenhuma live usada nos moldes tinha: só o ícone
    oficial os reconhece, e ele tem de se parecer com o da barra. Com o ícone puro, a Kali (KAL) saía Twitch ou Montagne, o
    Vigil (VIG) saía Jäger, e o Doc e o Rook, Aruni."""
    with np.load(ICONS) as z:
        side = {code: side for side, code, _ in z["meta"]}[op]
        strip = cv2.imdecode(z[op], cv2.IMREAD_COLOR)
    crops = np.split(strip, len(strip) // (A.ICON[1] + 2 * A.SHIFT[1]))
    first, second, *_ = A._top_ops(side, np.stack([A.notes(crop)[side] for crop in crops]))
    assert len(crops) == 4 and first[0] == op and first[1] >= 60 and first[1] - second[1] >= 3
