"""Os personagens que saíam "?" com os ícones na tela (pedido do analista: "identifique o motivo dos erros pra nunca mais errar").

Casos de treino: Packer 17/12 Border round 12 (GMZ de Nomad) e Chalet round 3 (Hotancold de Capitão, com o defuser), e CAG 11/4 Bank
rounds 7 e 8 (o banner do 7 não foi lido). Conferidos a olho nos quadros guardados."""

from __future__ import annotations

import base64
import gzip
import inspect
import json
import re
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from r6rounds import analyze, donos_barra, icones
from r6rounds import na_acao as A
from r6rounds import personagens as P
from r6rounds import personagens_lives, readings
from r6rounds.rounds import MatchMap, RoundEvent

DATA = Path(__file__).parent / "data"
WHO = {"H": "Hotancold", "S": "Spiritz", "A": "Atom", "K": "Kason", "G": "GMZ"}
ORDERS = ("HSAKG", "SAKGH", "HGAKS")
BORDER = {"Atom": "DOK", "GMZ": "NOM", "Hotancold": "MON", "Spiritz": "YIN", "Kason": "GLA"}
CHALET = {"Atom": "TWI", "GMZ": "ACE", "Hotancold": "CAP", "Spiritz": "GLA", "Kason": "DOK"}
FIRST = {"Atom": "GOY", "GMZ": "FEN", "Hotancold": "TAC", "Spiritz": "MUT", "Kason": "AZA"}
SECOND = {"Atom": "MIR", "GMZ": "THO", "Hotancold": "TAC", "Spiritz": "AZA", "Kason": "SOL"}


def _saved(name: str) -> list[tuple[dict[int, str], list]]:
    """O que a conta recebeu na live rodada (na 0.17.57): de cada tela, quem está em cada lugar e as notas dos cinco ícones."""
    with gzip.open(DATA / "personagens_duvida.json.gz", "rt", encoding="utf-8") as f:
        return [({int(k): who for k, who in people.items()}, icons) for people, icons in json.load(f)[name]]


def _seen(name: str) -> dict:
    """Rounds de verdade com telas sem dono conhecido (as do round ``at``): os ícones, os donos das outras e as mortes da barra."""
    with gzip.open(DATA / "personagens_telas.json.gz", "rt", encoding="utf-8") as f:
        case = json.load(f)[name]
    by_tile = lambda one: {int(tile): what for tile, what in one.items()}
    return {**case, "rounds": [by_tile(one) for one in case["rounds"]], "owners": by_tile(case["owners"]),
            "bar": [(t, by_tile(slots), near) for t, slots, near in case["bar"]]}


@pytest.mark.parametrize("name, truth", [("Border 12", BORDER), ("Chalet 3", CHALET)])
def test_a_screen_where_the_icon_looks_like_nobody_does_not_spoil_the_others(name, truth):
    assert A.choices(_saved(name)) == truth


def test_the_readings_made_with_the_molds_of_before_keep_the_note_of_before():
    """SR 16/12 Border round 7, lido na 0.17.57: na tela do próprio GMZ o Nomad dele, no fundo claro, saía .50, e a conta das cinco
    telas fica em .71. A nota mínima subiu com os moldes do dono da tela, que essa leitura não tem: o que ela dava continua."""
    truth = {"Atom": "TWI", "GMZ": "NOM", "Hotancold": "ZOF", "Spiritz": "KAL", "Kason": "ZER"}
    tiles = _saved("SR Border 7")
    assert A.choices(tiles, low=A.low_note({})) == truth
    assert A.choices(tiles, low=A.low_note({"moldes": A.MOLDS_NOW})) == {**truth, "GMZ": "?"}
    assert P.PickWatcher().to_dict()["moldes"] == A.MOLDS_NOW

    # na live inteira: a leitura que não diz os moldes é a de antes
    action = [[i, 100.0, 105.0, 12, 2, {"atk": icons, "def": [[["CAS", 20]]] * 5}] for i, (_, icons) in enumerate(tiles)]
    notes = lambda who: [92 if who == one else 40 for one in P.PLAYERS] + [30]
    places = [[i, 40.0, 45.0, 6, [notes(people[k]) for k in range(5)]] for i, (people, _) in enumerate(tiles)]
    for molds, gmz in (({}, "NOM"), ({"moldes": A.MOLDS_NOW}, "?")):
        ev = RoundEvent(250.0, 253.0, 1, "W", "banner", 0.95)
        ev.side = "ATK"
        P.decide([MatchMap(1, [ev], name="Border")],
                 {"jogadores": list(P.PLAYERS), **molds, "corridas": [], "lugares": places, "acao": action})
        assert ev.picks == {**truth, "GMZ": gmz}


def test_who_was_in_doubt_still_needs_the_good_screens_to_agree():
    tiles = _saved("Border 12")
    slots = [next(k for k, who in people.items() if who == "GMZ") for people, _ in tiles]
    good = [i for i, (k, (_, icons)) in enumerate(zip(slots, tiles)) if icons[k][0][1] >= A.CLEAR]
    assert len(good) == 4
    # uma das telas boas dá outro personagem: continua a dúvida
    icons = tiles[good[0]][1]
    icons[slots[good[0]]] = [["BLI", 78]] + [one for one in icons[slots[good[0]]] if one[0] != "BLI"]
    assert A.choices(tiles) == {**BORDER, "GMZ": "?"}
    # uma tela boa só não decide
    tiles = _saved("Border 12")
    for i in good[1:]:
        tiles[i][1][slots[i]] = [["NOM", 52], ["BLI", 50], ["THE", 48]]
    assert A.choices(tiles)["GMZ"] == "?"


def test_an_operator_without_a_mold_does_not_get_the_name_of_the_closest_one():
    """Um personagem novo no jogo parece-se com alguém em todas as telas: a nota mais as folgas dele não chega na de um de verdade."""
    def tiles(note, second):
        return [({k: WHO[c] for k, c in enumerate(order)},
                 [[[SECOND[WHO[c]], note if c == "G" else 92], ["CAS", second if c == "G" else 60], ["ELA", 50]] for c in order])
                for order in ORDERS * 2]

    assert A.choices(tiles(78, 75))["GMZ"] == "?"               # (a Ace sem molde, quase sempre Sledge: .78 com .03 de folga)
    assert A.choices(tiles(82, 72)) == SECOND


def _crops(name: str) -> list[np.ndarray]:
    with np.load(DATA / "barra_dono.npz") as z:
        strip = cv2.imdecode(z[name], cv2.IMREAD_COLOR)
    return np.split(strip, len(strip) // (A.ICON[1] + 2 * A.SHIFT[1]))


@pytest.mark.parametrize("name, op", [("Border12_4_0", "NOM"), ("Chalet3_4_1", "CAP")])
def test_the_highlighted_icon_of_the_owner(name, op):
    """Na tela do próprio jogador o ícone dele tem o fundo claro: o Nomad branco e fino saía Blackbeard (.54), e o Capitão, Flores."""
    row = A.window_row(0, 0.0, 3.0, 2, [[A.notes(crop, k == A.OWNER_SLOT) for k in range(5)] for crop in _crops(name)])
    first, second, *_ = row[5]["atk"][A.OWNER_SLOT]
    assert first[0] == op and first[1] >= 70 and first[1] > second[1]


def test_the_mark_of_the_defuser():
    """A marca amarela no canto do ícone de quem carrega o defuser sai da conta do ataque."""
    crops = _crops("Chalet3_4_1")
    assert all(A.marked(crop) for crop in crops) and not any(A.marked(crop) for crop in _crops("Border12_2_1"))
    clean = crops[0].copy()
    hidden = clean.copy()
    y0, y1, x0, x1 = A.MARK_AT
    hidden[y0:y1, x0:x1] = (0, 200, 255)                        # um borrão da cor da marca não muda o personagem
    best = [names[int(np.argmax(A.notes(crop, True)["atk"]))] for names in (A.molds()[1]["atk" + A.OWNER][0],) for crop in (clean, hidden)]
    assert best == ["CAP", "CAP"]
    yellow = np.full_like(clean, (0, 200, 255))                 # o ícone todo amarelo (Lion) não é a marca
    assert not A.marked(yellow)


def test_the_owner_has_the_usual_molds_too():
    molds = A.molds()[1]
    for side in A.SIDES:
        usual, owner = molds[side][0], molds[side + A.OWNER][0]
        assert owner[:len(usual)] == usual and set(owner) == set(usual) and len(owner) > len(usual)


# ------------------------------------------------------------------ o banner que não foi lido entre dois rounds

def _row(tile: int, t0: float, order: str, picks: dict, side: str = "def", n: int = 14) -> list:
    def icons(note):
        return [[[picks[WHO[c]], note]] + [[code, note - 30] for code in ("CAS", "ELA", "WAM")] for c in order]

    other = "atk" if side == "def" else "def"
    return [tile, t0, t0 + n, n, 2, {side: icons(90), other: icons(65)}]


def _rounds(action: list, side: str = "DEF") -> list[dict]:
    """Os rounds 6 a 9; o banner do 7 não foi lido, e ele fica com a hora do 8 (o placar diz que ele existiu)."""
    rounds = []
    for no, t in ((6, 500.0), (7, 1070.0), (8, 1070.0), (9, 1300.0)):
        ev = RoundEvent(t, t + 3, no, "W", "banner", 0.95)
        ev.side = side
        rounds.append(ev)
    rounds[1].placeholder = True
    places = []
    for i, order in enumerate(ORDERS):
        nicks = [[92 if P.PLAYERS[k] == WHO[c] else 60 for k in range(5)] + [30] for c in order]
        places += [[i, t, t + 5, 6, nicks] for t in (330.0, 1110.0)]
    P.decide([MatchMap(1, rounds, name="Bank")],
             {"jogadores": list(P.PLAYERS), "corridas": [], "lugares": places, "acao": action})
    return [ev.picks for ev in rounds]


def _screens(t0: float, picks: dict, **more) -> list[list]:
    return [_row(i, t0, order, picks, **more) for i, order in enumerate(ORDERS)]


def test_the_two_rounds_around_a_banner_not_read():
    got = _rounds(_screens(620.0, FIRST) + _screens(940.0, SECOND))
    assert got[1:3] == [FIRST, SECOND]


def test_the_first_round_does_not_get_the_operators_of_the_second():
    """O banner do round 1 atrás do navegador: o fim dele não foi visto, e os cards da defesa do round 2 aparecem antes da ação
    dele. A janela do 1 acaba com a ação dele."""
    rounds = [RoundEvent(t, t + 3, no, "W", "banner", 0.95) for no, t in ((1, 700.0), (2, 700.0), (3, 1300.0))]
    for ev in rounds:
        ev.side = "DEF"
    rounds[0].placeholder = True
    match = MatchMap(1, rounds, name="Bank")
    match.lobbies = [20.0]
    action = _screens(210.0, FIRST) + _screens(560.0, SECOND)
    windows = {id(ev): (lo, hi) for ev, lo, hi in P._unread_banners([match], {"acao": action}, set())}
    assert windows[id(rounds[0])][1] == max(row[2] for row in _screens(210.0, FIRST)) == windows[id(rounds[1])][0]
    assert windows[id(rounds[1])][1] > 700.0


def test_the_cards_between_the_two_actions_are_of_the_second():
    """CAG 11/4 Bank round 7: os cards da escolha do round 8 caíam na janela dele e desmentiam a barra (0.17.67)."""
    rounds = [RoundEvent(t, t + 3, no, "W", "banner", 0.95) for no, t in ((6, 500.0), (7, 1070.0), (8, 1070.0), (9, 1300.0))]
    rounds[1].placeholder = True
    action = _screens(620.0, FIRST) + _screens(940.0, SECOND)
    windows = {id(ev): (lo, hi) for ev, lo, hi in P._unread_banners([MatchMap(1, rounds, name="Bank")], {"acao": action}, set())}
    end = max(row[2] for row in _screens(620.0, FIRST))
    assert windows[id(rounds[1])][1] == end == windows[id(rounds[2])][0]


def test_the_two_rounds_stay_without_answer_when_the_screens_do_not_show_two_actions():
    for action in (_screens(620.0, FIRST),                                                        # só uma
                   _screens(560.0, FIRST) + _screens(750.0, SECOND) + _screens(940.0, SECOND),    # três: qual é de quem?
                   _screens(620.0, FIRST)[:1] + _screens(940.0, SECOND),                          # a do primeiro numa tela só
                   _screens(620.0, FIRST, side="atk") + _screens(940.0, SECOND)):                 # do outro lado
        assert not any(_rounds(action)[1]) and not any(_rounds(action)[2])


# ------------------------------------------------------------------ o ícone que apaga na morte sozinha

def test_the_icon_that_goes_dark_names_who_died():
    """CAG 11/4 Villa round 10: a grade mudou de lugar, e as telas novas não têm dono conhecido."""
    tiles = {row[0]: row[5]["def"] for row in _screens(90.0, SECOND)}
    bar = [(100.0, {0: 3, 1: 2, 2: 3}, ["Kason"]), (140.0, {0: 2, 1: 1}, ["Atom"])]
    assert donos_barra.fallen(tiles, bar) == {"Kason": "SOL"}                                     # (o Atom, em duas telas só)
    assert donos_barra.fallen(tiles, [(100.0, {0: 3, 1: 2, 2: 1}, ["Kason"])]) == {}              # as telas não concordam
    assert donos_barra.fallen(tiles, [*bar, (102.0, {0: 0}, ["GMZ"])]) == {}                      # duas mortes quase juntas
    for icon in ([["SOL", 50], ["CAS", 40]], [["SOL", 74], ["CAS", 70]]):                         # apagado; parecido demais com outro
        assert donos_barra.fallen({tile: [icon] * 5 for tile in tiles}, bar) == {}


def test_an_icon_that_goes_dark_without_a_name_in_the_feed_spoils_the_names_of_the_round():
    """Packer 5/24 Bank round 8: o feed dá o nome do GMZ na hora em que apagou a Ela do Kason, e as três telas concordam com o nome
    errado. O sinal é o ícone que apagou antes, sem nenhuma morte no feed perto."""
    case = _seen("Bank 8")
    (tiles,), bar = case["rounds"], case["bar"]
    assert [near for *_, near in bar] == [[], ["GMZ"], ["Hotancold"]] and case["picks"]["GMZ"] == "AZA"
    assert donos_barra.fallen(tiles, bar[1:2]) == {"GMZ": "ELA"}                                  # (o que sairia sem olhar o resto do round)
    assert donos_barra.fallen(tiles, bar) == {}


def test_the_death_only_completes_who_had_no_answer():
    assert P._completed({**FIRST, "Kason": "?"}, {"Kason": "SOL", "Atom": "MIR"}) == {**FIRST, "Kason": "SOL"}
    assert P._completed({**FIRST, "Kason": "?"}, {"Kason": "MUT"}) == {**FIRST, "Kason": "?"}      # já é do Spiritz
    assert P._completed({}, {}) == {}
    assert P._completed({}, {"Kason": "SOL"}) == {**dict.fromkeys(P.PLAYERS, "?"), "Kason": "SOL"}


# ------------------------------------------------------------------ as telas novas, sem dono conhecido

VIEWS = {0: "HSAKG", 1: "SAKGH", 2: "HGAKS", 3: "HGSKA", 4: "HSAGK"}
OWNERS = {tile: WHO[order[-1]] for tile, order in VIEWS.items()}
ALL = set(P.PLAYERS)


def _bar(picks: dict, views: dict[int, str]) -> dict[int, list]:
    return {row[0]: row[5]["def"] for row in (_row(tile, 90.0, order, picks) for tile, order in views.items())}


def _slots(who: str, views: dict[int, str]) -> dict[int, int]:
    """Os lugares que apagam na morte de ``who`` em cada tela."""
    return {tile: [WHO[c] for c in order].index(who) for tile, order in views.items()}


TEAL, PURPLE, ORANGE = (-9, -7), (35, -27), (21, 24)                # a do jogo, e as que o Hotancold e o Kason puseram na conta deles
COLORS = {"Atom": TEAL, "GMZ": TEAL, "Hotancold": PURPLE, "Spiritz": TEAL, "Kason": ORANGE}


def _colors(rounds: list, new: dict[int, str]) -> list[dict]:
    """A cor da faixa de cada tela de cada round. ``new``: a das telas novas."""
    whose = {**OWNERS, **new}
    return [{tile: np.array(COLORS[whose[tile]]) for tile in tiles} for tiles in rounds]


def _new(rounds: list, i: int, deaths=(), colors=()) -> dict[str, str]:
    here = [list(deaths) if k == i else [] for k in range(len(rounds))]
    seats = donos_barra.newcomers(rounds, OWNERS, here, ALL, i, colors)
    return A.choices(seats) if seats else {}


def test_the_new_screens_of_a_round_between_two_others():
    """CAG 11/4 Villa rounds 9 e 10: as telas 13 a 17 só existem nesses rounds, e a ordem de cada jogador é a de sempre."""
    new = {13: VIEWS[3], 14: VIEWS[0], 15: VIEWS[4]}
    rounds = [_bar(FIRST, VIEWS), _bar(SECOND, new), _bar(BORDER, VIEWS)]
    assert _new(rounds, 1) == SECOND
    assert _new(rounds, 0) == {}                                                       # (as telas do round 0 já têm dono)
    assert _new([rounds[0], {13: rounds[1][13]}, rounds[2]], 1) == {}                  # uma tela só não tem com o que ser conferida
    other = {13: rounds[1][13], 14: _bar(CHALET, new)[14]}                             # duas telas com cinco diferentes: nada a dizer
    assert not set(_new([rounds[0], other, rounds[2]], 1).values()) - {"?"}


def test_the_order_of_one_side_only_is_not_enough():
    """O primeiro round do mapa: em 2% das vezes a ordem do round seguinte já é outra, e as telas concordam com dois nomes trocados."""
    new = {11: VIEWS[1], 13: VIEWS[3], 14: VIEWS[4]}
    rounds = [_bar(FIRST, new), _bar(SECOND, VIEWS), _bar(BORDER, VIEWS)]
    assert _new(rounds, 0, deaths=[(who, _slots(who, new)) for who in ("Spiritz", "GMZ")]) == {}


def test_the_first_round_needs_the_colors_and_the_same_order_in_the_next_two():
    new = {11: VIEWS[1], 12: VIEWS[2], 13: VIEWS[3], 14: VIEWS[4]}
    whose = {tile: WHO[order[-1]] for tile, order in new.items()}
    rounds = [_bar(FIRST, new), _bar(SECOND, VIEWS), _bar(BORDER, VIEWS)]
    colors = _colors(rounds, whose)
    assert _new(rounds, 0, colors=colors) == FIRST
    assert _new(rounds, 0) == {} and _new(rounds[:2], 0, colors=colors[:2]) == {}       # sem as cores; só um round depois
    # a cor de um só (a tela do Kason não está na grade, ou todos têm a cor do jogo menos o Hotancold)
    assert _new([{tile: rounds[0][tile] for tile in (11, 12, 13)}, *rounds[1:]], 0, colors=colors) == {}
    # a ordem era outra no round 1: o Hotancold e o Atom, ou o Kason e o GMZ, em lugares trocados em todas as telas
    for swap in ("HA", "KG"):
        other = {tile: order.translate(str.maketrans(swap, swap[::-1])) for tile, order in new.items()}
        here = [_bar(FIRST, other), *rounds[1:]]
        got = _new(here, 0, colors=_colors(here, {tile: WHO[order[-1]] for tile, order in other.items()}))
        assert got == {}
    # e outra já no round 3: não se sabe qual era a do 1
    late = [rounds[0], rounds[1], _bar(BORDER, {**VIEWS, 0: "KSAHG"})]
    assert _new(late, 0, colors=_colors(late, whose)) == {}


def test_a_death_and_a_color_say_which_screen_is_whose():
    """A morte sozinha de um, ou a cor da tela dele, que não bate com a ordem de antes e de depois: ela não era a mesma."""
    new = {13: VIEWS[3], 14: VIEWS[0], 15: VIEWS[4]}
    rounds = [_bar(FIRST, VIEWS), _bar(SECOND, new), _bar(BORDER, VIEWS)]
    assert _new(rounds, 1, deaths=[("Kason", _slots("Kason", new))]) == SECOND
    assert _new(rounds, 1, deaths=[("Kason", _slots("Atom", new))]) != SECOND          # a morte desmente a ordem
    assert _new(rounds, 1, colors=_colors(rounds, {13: "Atom", 14: "GMZ", 15: "Kason"})) == SECOND
    del rounds[1][15]
    assert _new(rounds, 1, colors=_colors(rounds, {13: "Atom", 14: "GMZ"})) == SECOND
    assert _new(rounds, 1, colors=_colors(rounds, {13: "Atom", 14: "Hotancold"})) != SECOND


def test_a_wrong_death_never_makes_the_second_best_the_answer():
    """M80 8/27 Labs round 8: duas telas novas só, e numa delas a morte do Spiritz apagou o lugar errado. Ela riscava a distribuição
    certa, e a seguinte saía como se fosse a única, com o Spiritz e o Kason trocados. A morte e a cor só dizem não."""
    case = _seen("Labs 8")
    at, rounds = case["at"], case["rounds"]
    assert len(rounds[at]) == 2
    for bar in (case["bar"], []):
        deaths = [donos_barra.alone(bar) if k == at else [] for k in range(len(rounds))]
        seats = donos_barra.newcomers(rounds, case["owners"], deaths, ALL, at)
        got = A.choices(seats) if seats else {}
        assert all(code in ("?", case["picks"][who]) for who, code in got.items())
    # o mesmo com a cor de uma tela: a de outro jogador deixa o round sem resposta
    new = {13: VIEWS[3], 14: VIEWS[0], 15: VIEWS[4]}
    rounds = [_bar(FIRST, VIEWS), _bar(SECOND, new), _bar(BORDER, VIEWS)]
    assert _new(rounds, 1, colors=_colors(rounds, {13: "Atom", 14: "Hotancold", 15: "Kason"})) == {}
    assert _new(rounds, 1, deaths=[("Kason", {13: 0})]) == {}


def test_more_new_screens_than_players():
    """Alguém está em duas telas: não dá para saber de quem é cada uma, e a live não para."""
    new = {11: VIEWS[0], 12: VIEWS[1], 13: VIEWS[2], 14: VIEWS[3], 15: VIEWS[4], 16: VIEWS[0]}
    rounds = [_bar(FIRST, VIEWS), _bar(SECOND, new), _bar(BORDER, VIEWS)]
    assert _new(rounds, 1) == {}


def test_the_color_of_the_account_tells_the_owner_of_the_screen():
    """CAG 11/4 Bank round 1 e DZ Acad 7/13 Chalet round 1: a tela roxa é a do Hotancold, e o 5º ícone dela é o dele."""
    new = {11: VIEWS[1], 12: VIEWS[2], 13: VIEWS[3], 14: VIEWS[4]}                      # Hotancold, Spiritz, Atom, Kason
    rounds = [_bar(FIRST, new), _bar(SECOND, VIEWS), _bar(BORDER, VIEWS)]
    colors = _colors(rounds, {11: "Hotancold", 12: "Spiritz", 13: "Atom", 14: "Kason"})
    his = {who: FIRST[who] for who in ("Hotancold", "Kason")}
    assert donos_barra.by_color(rounds[0], OWNERS, colors, 0) == his
    assert donos_barra.by_color(rounds[0], OWNERS, [], 0) == {}
    # sem as telas de um deles nos outros rounds, a cor pode ser a dele também
    assert donos_barra.by_color(rounds[0], {t: w for t, w in OWNERS.items() if w != "Atom"}, colors, 0) == {}
    # duas telas da mesma cor; outra tela sem esse personagem; todos com a cor do jogo
    assert donos_barra.by_color(rounds[0], OWNERS, [{**colors[0], 12: colors[0][11]}, *colors[1:]], 0) == {"Kason": FIRST["Kason"]}
    assert donos_barra.by_color({**rounds[0], 13: _bar(CHALET, new)[13]}, OWNERS, colors, 0) == {}
    assert donos_barra.by_color(rounds[0], OWNERS, [{tile: np.array(TEAL) for tile in one} for one in colors], 0) == {}


def test_two_deaths_joined_in_the_bar_do_not_deny_anyone():
    """M80 6/23 Border round 9: a barra juntou a morte de dois (o ícone que apaga é de um em duas telas e de outro nas outras duas)."""
    tiles = _bar(FIRST, {11: VIEWS[1], 12: VIEWS[2], 13: VIEWS[3], 14: VIEWS[4]})
    kason, atom = _slots("Kason", VIEWS), _slots("Atom", VIEWS)
    good = {11: kason[1], 12: kason[2], 13: kason[3], 14: kason[4]}
    assert donos_barra._same_dark(tiles, [("Kason", good)]) == [("Kason", good)]
    assert donos_barra._same_dark(tiles, [("Kason", {**good, 11: atom[1], 12: atom[2]})]) == []
    wrong = {**good, 11: atom[1]}                                                      # uma tela em quatro: o placar dela saiu do lugar
    assert donos_barra._same_dark(tiles, [("Kason", wrong)]) == [("Kason", {tile: good[tile] for tile in (12, 13, 14)})]


def test_the_order_that_changed_is_not_used():
    """Quem vê os outros numa ordem antes e noutra depois do round: a dele nesse round não se sabe."""
    new = {13: VIEWS[3], 14: VIEWS[0], 15: VIEWS[4]}
    after = {**VIEWS, 0: "KSAHG"}
    rounds = [_bar(FIRST, VIEWS), _bar(BORDER, VIEWS), _bar(SECOND, new), _bar(CHALET, after), _bar(FIRST, after)]
    assert _new(rounds, 2, deaths=[(who, _slots(who, new)) for who in ("Atom", "Hotancold")]) == {}


BGR = {"Hotancold": (94, 30, 86), "Kason": (48, 73, 137)}           # (das miniaturas da CAG 11/4)


def _picture(who: str, dark=1.0) -> str:
    """Uma miniatura dos cinco ícones (``icones.thumbs``) da tela de ``who``."""
    icons = np.full((5, icones.THUMB, icones.THUMB, 3), 40, np.uint8)
    icons[:, -2:] = np.array(BGR.get(who, (121, 114, 80))) * dark
    return base64.b64encode(icons.tobytes()).decode()


def test_the_color_comes_from_the_small_pictures_of_the_icons():
    purple, teal = "Hotancold", "Atom"
    thumbs = [[10.0, 3, _picture(teal)], [70.0, 3, _picture(purple)], [130.0, 3, _picture(purple, 0.8)], [130.0, 4, _picture(teal)]]
    got = donos_barra.tints(thumbs, 60.0, 200.0)
    assert sorted(got) == [3, 4] and donos_barra._far(got[3], got[4])
    assert not donos_barra._far(got[3], np.array(PURPLE)) and not donos_barra._far(got[4], np.array(TEAL))
    assert donos_barra.tints([], 0.0, 100.0) == {}


def test_the_first_round_of_a_map_on_new_screens():
    """CAG 11/4 Bank round 1, da decisão inteira: sem as cores ninguém sai. Com elas, a cor só do Hotancold e a só do Kason dizem de quem
    são duas das telas, e a ordem dos dois rounds seguintes dá os cinco (0.17.67; antes saíam só os dois da cor)."""
    new = {11: VIEWS[1], 12: VIEWS[2], 13: VIEWS[3], 14: VIEWS[4]}
    whose = {**OWNERS, **{tile: WHO[order[-1]] for tile, order in new.items()}}
    action, thumbs, rounds = [], [], []
    for k, (picks, views) in enumerate(((FIRST, new), (SECOND, VIEWS), (BORDER, VIEWS))):
        action += [_row(tile, 250.0 * k + 90, order, picks) for tile, order in views.items()]
        thumbs += [[250.0 * k + 100, tile, _picture(whose[tile])] for tile in views]
        ev = RoundEvent(250.0 * k + 250, 250.0 * k + 253, k + 1, "W", "banner", 0.95)
        ev.side, ev.kills = "DEF", SimpleNamespace(bar=(dict(OWNERS), []), events=[SimpleNamespace(who=who) for who in P.PLAYERS])
        rounds.append(ev)
    data = {"jogadores": list(P.PLAYERS), "corridas": [], "lugares": [], "acao": action}
    doubts = dict.fromkeys(P.PLAYERS, "?")
    for icons, first in ({}, doubts), ({"miniaturas": thumbs}, FIRST):
        maps = [MatchMap(1, rounds, name="Bank")]
        P.decide(maps, data)
        P.by_owner(maps, P.with_colors({"personagens": data, "icones": icons}))
        assert [ev.picks for ev in rounds] == [first, SECOND, BORDER]


def test_the_analysis_and_the_replay_send_the_colors():
    """As duas passam por ``readings.after_kills``, que manda as cores (0.17.65)."""
    assert re.search(r"by_owner\(maps, with_colors\(kills\)\)", inspect.getsource(readings.after_kills))
    for function in (analyze.read_kills, readings.replay):
        assert re.search(r"after_kills\(maps, \w+\)", inspect.getsource(function))


# ------------------------------------------------------------------ o placar de dois algarismos

def test_the_bar_found_out_of_place_when_the_score_has_two_digits(monkeypatch):
    """M80 6/23 Bank round 12: com o "10" no placar a barra sai deslocada em todas as telas; vale o último lugar bom."""
    right, wrong = (100.0, 20.0, 30.0, 30.0), (106.0, 20.0, 31.0, 30.0)
    asked = []

    def read(top, geo):
        asked.append(geo)
        return [{side: np.array([0.9 if geo == right and side == "atk" else 0.5]) for side in A.SIDES}] * 5

    monkeypatch.setattr(A, "read_icons", read)
    good: dict[int, tuple] = {}
    assert personagens_lives._icons(None, wrong, good, 3)[0]["atk"][0] == 0.5 and not good      # ainda não se sabe o certo
    assert personagens_lives._icons(None, right, good, 3)[0]["atk"][0] == 0.9 and good == {3: right}
    asked.clear()
    assert personagens_lives._icons(None, wrong, good, 3)[0]["atk"][0] == 0.9
    assert asked == [wrong, right] and good == {3: right}
    asked.clear()
    personagens_lives._icons(None, wrong, good, 4)                                             # (cada tela com o dela)
    personagens_lives._icons(None, right, good, 3)                                             # (no mesmo lugar, uma leitura só)
    assert asked == [wrong, right]
