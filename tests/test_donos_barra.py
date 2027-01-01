"""De quem é cada ícone da barra de cima pelo dono de cada tela (``donos_barra``, ``personagens.by_owner``), sem os nicks da escolha.

O 5º ícone de cada tela é o do dono dela, que o kill feed já deu: o personagem de cada um está na tela dele, e os outros lugares
saem por comparação. O mapa de ``donos_barra.json.gz`` é de verdade (5 Fears 8/26, Villa, live de treino), com os personagens
conferidos a olho nas 5 telas: nele a ordem dos ícones muda em todas as telas no round 11."""

from __future__ import annotations

import gzip
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from r6rounds import donos_barra as D
from r6rounds import na_acao as A
from r6rounds import personagens as P
from r6rounds.rounds import MatchMap, RoundEvent

DATA = Path(__file__).parent / "data" / "donos_barra.json.gz"
WHO = {"H": "Hotancold", "S": "Spiritz", "A": "Atom", "K": "Kason", "G": "GMZ"}
ATTACK = {"Atom": "SNA", "GMZ": "DOK", "Hotancold": "ZOF", "Spiritz": "BB", "Kason": "STR"}
OTHER = {"Atom": "ACE", "GMZ": "THA", "Hotancold": "NOM", "Spiritz": "GRIM", "Kason": "DEI"}
DOUBTS = dict.fromkeys(P.PLAYERS, "?")
ORDERS = {0: "HSAKG", 1: "SAKGH", 2: "HGAKS", 3: "HGSKA", 4: "HSAGK"}
OWNERS = {tile: WHO[order[-1]] for tile, order in ORDERS.items()}
ALL = set(P.PLAYERS)


def _icons(order: str, picks: dict, note=90, rest=60) -> list[list]:
    others = sorted({"ACE", "NOM", "IAN", *picks.values()})
    return [[[picks[WHO[c]], note]] + [[code, rest] for code in others if code != picks[WHO[c]]] for c in order]


def _tiles(picks: dict, orders=ORDERS, **kind) -> dict[int, list]:
    return {tile: _icons(order, picks, **kind) for tile, order in orders.items()}


def _read(seats) -> list[dict]:
    return [A.choices(one) if one else {} for one in seats]


# ------------------------------------------------------------------------------------------------ um mapa de verdade

@pytest.fixture(scope="module")
def villa() -> dict:
    data = json.loads(gzip.decompress(DATA.read_bytes()))
    data["donos"] = {int(tile): who for tile, who in data["donos"].items()}
    for one in data["rounds"]:
        one["telas"] = {int(tile): icons for tile, icons in one["telas"].items()}
        one["mortes"] = [(who, {int(tile): slot for tile, slot in slots.items()}) for who, slots in one["mortes"]]
    return data


def test_the_five_of_every_round_of_a_real_map(villa):
    """Só com o dono de cada tela, os 5 personagens dos 12 rounds saem certos, com e sem as mortes na conta."""
    tiles, truth = [one["telas"] for one in villa["rounds"]], [one["certo"] for one in villa["rounds"]]
    deaths = [one["mortes"] for one in villa["rounds"]]
    for known in (deaths, [[] for _ in deaths]):
        assert _read(D.seated(tiles, villa["donos"], known, ALL)) == truth


def test_who_dies_is_the_one_whose_icon_goes_out(villa):
    """A prova independente da ordem: feita sem as mortes, o ícone que apaga é o de quem o kill feed diz que morreu. (Em 2 das 37
    vezes uma tela sozinha viu apagar outro lugar, contra as outras da mesma morte: a leitura do ícone apagado, não a ordem.)"""
    tiles, nobody = [one["telas"] for one in villa["rounds"]], [[] for _ in villa["rounds"]]
    seen = same = 0
    for one, order in zip(villa["rounds"], D.orders(tiles, villa["donos"], nobody)):
        for who, slots in one["mortes"]:
            names = [order[tile][0].get(slot) for tile, slot in slots.items() if tile in order and villa["donos"][tile] != who]
            assert not names or 2 * names.count(who) > len(names)
            seen, same = seen + len(names), same + names.count(who)
    assert (same, seen) == (35, 37)


def test_the_order_may_change_in_the_middle_of_the_map(villa):
    got = D.orders([one["telas"] for one in villa["rounds"]], villa["donos"], [[] for _ in villa["rounds"]])
    before, after = ({tile: people for tile, (people, _) in got[i].items()} for i in (9, 10))
    assert all({tile: people for tile, (people, _) in one.items()} == before for one in got[:10])
    assert before != after and {tile: people[4] for tile, people in before.items()} == {tile: people[4] for tile, people in after.items()}


# ------------------------------------------------------------------------------------------------ as regras

def test_each_one_has_the_operator_of_his_own_screen():
    seats = D.seated([_tiles(ATTACK), _tiles(OTHER)], OWNERS, [[], []], ALL)
    assert _read(seats) == [ATTACK, OTHER]
    assert [people for people, _ in seats[0]] == [{k: WHO[c] for k, c in enumerate(order)} for order in ORDERS.values()]


def test_who_has_no_screen_is_the_one_left_over():
    four = {tile: order for tile, order in ORDERS.items() if tile != 3}                   # o Atom fora da grade
    assert _read(D.seated([_tiles(ATTACK, four)], OWNERS, [[]], ALL)) == [ATTACK]
    # ... a não ser que o kill feed não mostre ele no mapa: pode ser um reserva
    assert _read(D.seated([_tiles(ATTACK, four)], OWNERS, [[]], ALL - {"Atom"})) == [{k: v for k, v in ATTACK.items() if k != "Atom"}]


def test_two_without_a_screen_are_told_apart_by_their_deaths():
    three = {tile: order for tile, order in ORDERS.items() if tile not in (3, 4)}         # sem as telas do Atom e do Kason
    known = {who: code for who, code in ATTACK.items() if who not in ("Atom", "Kason")}
    assert _read(D.seated([_tiles(ATTACK, three)], OWNERS, [[]], ALL)) == [known]
    # a morte do Atom apagou o lugar dele nas telas: sobra um lugar para o Kason, também no round em que ninguém morreu
    died = [("Atom", {0: 2, 1: 1, 2: 2})]
    assert _read(D.seated([_tiles(ATTACK, three), _tiles(OTHER, three)], OWNERS, [died, []], ALL)) == [ATTACK, OTHER]


def test_one_screen_alone_is_not_checked_by_anything():
    assert _read(D.seated([{0: _icons("HSAKG", ATTACK)}], OWNERS, [[]], ALL)) == [{}]


def test_the_same_owner_on_two_screens_with_different_operators():
    """O mesmo dono em duas telas com ícones diferentes: uma delas não é dele, e nenhuma das duas dá o personagem dele."""
    tiles = {**_tiles(ATTACK), 5: _icons("SAKHG", {**ATTACK, "GMZ": "FLO"})}
    got = _read(D.seated([tiles], {**OWNERS, 5: "GMZ"}, [[]], ALL))[0]
    assert {who: code for who, code in got.items() if who != "GMZ"} == {who: code for who, code in ATTACK.items() if who != "GMZ"}
    assert got.get("GMZ", "?") in ("?", "DOK")


def test_the_deaths_of_the_map_correct_the_owner():
    """Outra pessoa passou a transmitir naquele lugar da grade: o 5º ícone apaga na morte dela, mais de uma vez."""
    owners, away = {0: "GMZ", 1: "Hotancold"}, ("Atom", {0: D.OWNER_SLOT, 1: 2})
    assert D.owners_here(owners, [[away], []]) == owners                                  # uma vez só pode ser engano
    assert D.owners_here(owners, [[away], [away]]) == {0: "Atom", 1: "Hotancold"}
    mine = ("GMZ", {0: D.OWNER_SLOT})
    assert D.owners_here(owners, [[away, mine], [away]]) == {1: "Hotancold"}              # (as duas coisas: não dá para saber)
    assert D.owners_here({}, [[mine], [mine]]) == {0: "GMZ"}


def test_only_a_death_alone_names_a_place():
    deaths = [(100.0, {0: 1}, ["Atom"]), (120.0, {0: 2}, ["GMZ"]), (122.0, {0: 3}, ["Kason"]), (150.0, {0: 0}, ["Atom", "GMZ"])]
    assert D.alone(deaths) == [("Atom", {0: 1})]


# ------------------------------------------------------------------------------------------------ nos rounds de um jogo

def _row(tile, t0, order, picks, n=14, note=90) -> list:
    icons = _icons(order, picks, note)
    return [tile, t0, t0 + n, n, 2, {"atk": icons, "def": icons}]


def _place(tile, t0, order, note=92) -> list:
    rows = []
    for c in order:
        notes = [70] * len(P.PLAYERS) + [30]
        notes[P.PLAYERS.index(WHO[c])] = note
        rows.append(notes)
    return [tile, t0, t0 + 5, 6, rows]


def _played(action, places=(), sides=("ATK",), owners=OWNERS, deaths=()) -> list[dict]:
    rounds = []
    for i, side in enumerate(sides, start=1):
        ev = RoundEvent(250.0 * i, 250.0 * i + 3, i, "W", "banner", 0.95)
        ev.side = side
        ev.kills = SimpleNamespace(bar=(dict(owners), list(deaths)), events=[SimpleNamespace(who=who) for who in P.PLAYERS])
        rounds.append(ev)
    maps = [MatchMap(1, rounds, name="Lair")]
    data = {"jogadores": list(P.PLAYERS), "corridas": [], "lugares": list(places), "acao": list(action)}
    P.decide(maps, data)
    P.by_owner(maps, data)
    return [ev.picks for ev in rounds]


def _rows(t0, picks) -> list[list]:
    return [_row(tile, t0, order, picks) for tile, order in ORDERS.items()]


def test_a_round_without_the_nicks_gets_the_operators_from_the_owners():
    assert _played(_rows(90, ATTACK) + _rows(340, OTHER), sides=("ATK", "DEF")) == [ATTACK, OTHER]
    assert _played(_rows(90, ATTACK), owners={}) == [DOUBTS]                              # sem saber de quem é cada tela
    assert _played([], sides=("ATK",)) == [{}]


def test_an_unreadable_card_in_the_defense_is_not_filled_by_the_icons():
    """O card do Atom com um nome que não deu para ler (operador novo): os ícones dariam o mais parecido, e ele fica "?". Os outros
    quatro, e o mesmo caso com o card legível, continuam como antes."""
    def played(code, kason=OTHER["Kason"]):
        ev = RoundEvent(250.0, 253.0, 1, "W", "banner", 0.95)
        ev.side = "DEF"
        ev.kills = SimpleNamespace(bar=(dict(OWNERS), []), events=[SimpleNamespace(who=who) for who in P.PLAYERS])
        notes = [[92 if k == slot else 70 for k in range(len(P.PLAYERS))] + [30] for slot in range(len(P.PLAYERS))]
        cards = {**OTHER, "Atom": code, "Kason": kason}
        runs = [[tile, slot, 20, 30, 6, 626, cards[who], 90, notes[slot]]
                for tile in ORDERS for slot, who in enumerate(P.PLAYERS)]
        maps = [MatchMap(1, [ev], name="Lair")]
        data = {"jogadores": list(P.PLAYERS), "corridas": runs, "lugares": [], "acao": _rows(90, OTHER)}
        P.decide(maps, data)
        P.by_owner(maps, data)
        return ev

    assert (played(OTHER["Atom"]).picks, played(OTHER["Atom"]).picks_unread) == (OTHER, frozenset())
    assert (played(P.UNREAD).picks, played(P.UNREAD).picks_unread) == ({**OTHER, "Atom": "?"}, frozenset({"Atom"}))
    # o card e os ícones do Kason se desmentem: o ícone do Atom ainda ajuda a achar o dele, como com o card do Atom legível
    spare = next(code for code in P.NAMES if code not in OTHER.values())
    clear, blurred = played(OTHER["Atom"], spare), played(P.UNREAD, spare)
    assert clear.picks["Kason"] == OTHER["Kason"]
    assert blurred.picks == {**clear.picks, "Atom": "?"} and blurred.picks_over == clear.picks_over


def test_the_two_accounts_have_to_agree():
    """Os nicks da escolha e o dono da tela dizem coisas diferentes: um dos dois está errado."""
    good = [_place(tile, 20, order) for tile, order in ORDERS.items()]
    assert _played(_rows(90, ATTACK), good) == [ATTACK]
    swapped = [_place(tile, 20, order.translate(str.maketrans("AK", "KA"))) for tile, order in ORDERS.items()]
    assert _played(_rows(90, ATTACK), swapped) == [{**ATTACK, "Atom": "?", "Kason": "?"}]


def test_a_place_that_is_not_the_bar_gives_nothing():
    """O placar achado no lugar errado numa tela: ícones que não se parecem com nenhum personagem (OL 8/28 Chalet round 12)."""
    bad = [_row(tile, 90, order, ATTACK, note=52) for tile, order in ORDERS.items()]
    assert _played(bad) == [DOUBTS]


def test_an_error_in_the_bar_keeps_the_picks_of_the_nicks(monkeypatch):
    """O personagem é só mais uma coluna: um erro na conta dos donos não para a live, e fica o da escolha em todos os rounds."""
    good = [_place(tile, t0, order) for t0 in (20, 270) for tile, order in ORDERS.items()]
    action = _rows(90, ATTACK) + _rows(340, ATTACK)
    before = _played(action, good, sides=("ATK", "ATK"))
    real, calls = P._by_owner, []

    def broken(maps, data):
        calls.append([ev.picks for ev in maps[0].rounds])
        maps[0].rounds[0].picks = {"Atom": "BUCK"}
        raise ValueError("defeito novo")

    monkeypatch.setattr(P, "_by_owner", broken)
    assert before == [ATTACK, ATTACK] and _played(action, good, sides=("ATK", "ATK")) == calls[0] and real is not broken


def test_readings_without_the_owners_stay_as_they_were():
    ev = RoundEvent(250.0, 253.0, 1, "W", "banner", 0.95)
    ev.side, ev.kills, ev.picks = "ATK", None, {"Atom": "ACE"}
    maps = [MatchMap(1, [ev], name="Lair")]
    for data in (None, {}, {"jogadores": list(P.PLAYERS), "corridas": [], "acao": _rows(90, ATTACK)}):
        P.by_owner(maps, data)
        assert ev.picks == {"Atom": "ACE"}
