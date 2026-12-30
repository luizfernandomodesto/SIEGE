"""Os "?" de personagem que o próprio vídeo resolve (0.17.65): a tela apagada que desmentia as nítidas, a ordem de outro round, o último que
sobra, o nome no kill feed, a grade que mudou entre a escolha e a ação e o personagem sem recorte nos moldes. Tudo com dados inventados."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from r6rounds import na_acao as A
from r6rounds import personagens as P
from r6rounds.rounds import MatchMap, RoundEvent
from tests.test_bombsite import _analysis

WHO = {"H": "Hotancold", "S": "Spiritz", "A": "Atom", "K": "Kason", "G": "GMZ"}
ATTACK = {"Atom": "SNA", "GMZ": "DOK", "Hotancold": "ZOF", "Spiritz": "BB", "Kason": "STR"}
WRONG = {"Atom": "NOM", "GMZ": "ACE", "Hotancold": "IAN", "Spiritz": "GRIM", "Kason": "DEI"}
DOUBTS = dict.fromkeys(P.PLAYERS, "?")
ORDERS = {0: "HSAKG", 1: "SAKGH", 2: "HGAKS", 3: "HGSKA", 4: "HSAGK"}


def _icons(order: str, picks: dict, note=90, rest=60) -> list[list]:
    others = sorted({"ACE", "NOM", "IAN", *picks.values()})
    return [[[picks[WHO[c]], note]] + [[code, rest] for code in others if code != picks[WHO[c]]] for c in order]


def _row(tile, t0, order, picks, note=90, rest=60) -> list:
    icons = _icons(order, picks, note, rest)
    return [tile, t0, t0 + 14, 14, 2, {"atk": icons, "def": icons}]


def _place(tile, t0, order, note=92, **other) -> list:
    rows = []
    for c in order:
        notes = [70] * len(P.PLAYERS) + [30]
        notes[P.PLAYERS.index(WHO[c])] = other.get(WHO[c], note)
        rows.append(notes)
    return [tile, t0, t0 + 5, 6, rows]


def _played(action, places, feeds, side="ATK") -> list[dict]:
    """Um mapa com um round a cada 250 s; ``feeds``: quem aparece no kill feed de cada um."""
    rounds = []
    for i, feed in enumerate(feeds, start=1):
        ev = RoundEvent(250.0 * i, 250.0 * i + 3, i, "W", "banner", 0.95)
        ev.side = side
        ev.kills = SimpleNamespace(bar=None, events=[SimpleNamespace(who=who, kind="kill", t=250.0 * i - 40) for who in feed])
        rounds.append(ev)
    maps, data = [MatchMap(1, rounds, name="Lair")], {"jogadores": list(P.PLAYERS), "corridas": [], "lugares": places, "acao": action}
    P.decide(maps, data)
    P.by_owner(maps, data)
    return [ev.picks for ev in rounds]


def _tiles(*tiles) -> list[tuple]:
    return [({k: WHO[c] for k, c in enumerate(order)}, _icons(order, picks, note, rest)) for order, picks, note, rest in tiles]


# ------------------------------------------------------------------------------------------------ a tela apagada

def test_a_faded_screen_does_not_undo_two_clear_ones():
    clear = [("HSAKG", ATTACK, 90, 60), ("SAKGH", ATTACK, 90, 60)]
    assert A.choices(_tiles(*clear, ("HGAKS", WRONG, 74, 50))) == ATTACK
    assert A.choices(_tiles(*clear, ("HGAKS", {**ATTACK, "GMZ": "ACE"}, 74, 50)))["GMZ"] == "DOK"


def test_a_clear_screen_still_undoes_the_others():
    clear = [("HSAKG", ATTACK, 90, 60), ("SAKGH", ATTACK, 90, 60)]
    other = [(order, {**ATTACK, "GMZ": "ACE"}, 90, 60) for order in ("HGAKS", "HGSKA")]
    assert A.choices(_tiles(*clear, *other)) == {**ATTACK, "GMZ": "?"}
    assert A.choices(_tiles(*clear, *other, ("HSAGK", {**WRONG, "GMZ": "GRIM"}, 74, 50)))["GMZ"] == "?"
    # ... e uma nítida sozinha contra uma apagada não decide
    assert A.choices(_tiles(clear[0], ("HGAKS", {**ATTACK, "GMZ": "ACE"}, 78, 50)))["GMZ"] == "?"


# ------------------------------------------------------------------------------------------------ a ordem de outro round

def test_the_order_of_the_rounds_around_is_used_when_it_changes_later():
    orders = [(100.0, {0: "Atom", 1: "GMZ"}, {}), (300.0, {0: "Atom", 1: "GMZ"}, {}), (700.0, {0: "GMZ", 1: "Atom"}, {})]
    assert P._same_order(orders, 200.0) == ({0: "Atom", 1: "GMZ"}, {}, True)
    assert P._same_order(orders, 500.0)[0] == {}                   # os dois mais perto se desmentem
    assert P._same_order(orders, 900.0)[0] == {}                   # não tem um depois


# ------------------------------------------------------------------------------------------------ o que sobra

def _one_doubt(code="?", **rest):
    """As telas mostram os cinco, e o GMZ só tem lugar conhecido em telas que se desmentem (a ordem dos cards está trocada numa delas)."""
    action = [_row(tile, 90, order, ATTACK) for tile, order in ORDERS.items()]
    ev = RoundEvent(250.0, 253.0, 1, "W", "banner", 0.95)
    ev.side = "ATK"
    ev.picks = {**ATTACK, "GMZ": code, **rest}
    return ev, [MatchMap(1, [ev], name="Lair")], {"jogadores": list(P.PLAYERS), "corridas": [], "lugares": [], "acao": action}


def test_the_last_one_gets_the_operator_that_is_left():
    ev, maps, data = _one_doubt()
    ev.kills = SimpleNamespace(bar=None, events=[SimpleNamespace(who="GMZ")])
    P._left_over(maps, data)
    assert ev.picks == ATTACK


def test_what_is_left_can_be_of_a_substitute():
    """O kill feed não mostra o GMZ no round: quem está no lugar dele pode ser outra pessoa."""
    ev, maps, data = _one_doubt()
    ev.kills = SimpleNamespace(bar=None, events=[SimpleNamespace(who="Atom")])
    P._left_over(maps, data)
    assert ev.picks == {**ATTACK, "GMZ": "?"}


@pytest.mark.parametrize("rest", [{"Kason": "?"}, {"Kason": "FLO"}])
def test_nothing_is_left_when_another_one_is_not_known_or_is_not_on_the_bar(rest):
    ev, maps, data = _one_doubt(**rest)
    ev.kills = SimpleNamespace(bar=None, events=[SimpleNamespace(who="GMZ")])
    P._left_over(maps, data)
    assert ev.picks == {**ATTACK, "GMZ": "?", **rest}


def test_the_card_that_the_bar_overruled_is_kept_for_the_checking(monkeypatch):
    """O cartão dizia FLO, a barra não tem FLO e o que sobra é o DOK: o round fica com o DOK, e os dois vão para a conferência."""
    ev, maps, data = _one_doubt("FLO")
    ev.kills = SimpleNamespace(bar=None, events=[SimpleNamespace(who="GMZ")])

    def both(maps, data):               # (as duas contas se desmentem: ``_agreed`` põe "?")
        ev.picks = {**ev.picks, "GMZ": "?"}

    monkeypatch.setattr(P, "_by_owner", both)
    P.by_owner(maps, data)
    assert (ev.picks, ev.picks_over) == (ATTACK, {"GMZ": ("FLO", "DOK")})
    # o "?" que ganhou um personagem, e o que virou "?", não são troca
    ev, maps, data = _one_doubt()
    ev.kills = SimpleNamespace(bar=None, events=[SimpleNamespace(who="GMZ")])
    P.by_owner(maps, data)
    assert (ev.picks, ev.picks_over) == (ATTACK, {})
    ev, maps, data = _one_doubt("FLO")
    ev.kills = SimpleNamespace(bar=None, events=[SimpleNamespace(who="Atom")])
    P.by_owner(maps, data)
    assert (ev.picks["GMZ"], ev.picks_over) == ("?", {})


def test_the_screens_have_to_show_the_same_five():
    tiles = {tile: _icons(order, ATTACK) for tile, order in ORDERS.items()}
    assert P.five_of(tiles) == (frozenset(ATTACK.values()), list(ORDERS))
    other = {**tiles, 3: _icons("HGSKA", {**ATTACK, "GMZ": "ACE"}), 4: _icons("HSAGK", {**ATTACK, "GMZ": "ACE"})}
    assert P.five_of(other) == (frozenset(), [])
    assert P.five_of({0: tiles[0]}) == (frozenset(), [])
    assert P.five_of({tile: _icons(order, ATTACK, 65, 40) for tile, order in ORDERS.items()}) == (frozenset(), [])


# ------------------------------------------------------------------------------------------------ o nome no kill feed

def test_a_low_nick_with_the_name_in_the_feed_is_not_a_substitute():
    """A letra que encolhe na escolha dá 0,79 ao nick; o kill feed do round tem o nome dele."""
    places = [_place(0, 20, "HSAKG", Atom=79), _place(1, 20, "SAKGH", Atom=79)]
    action = [_row(0, 90, "HSAKG", ATTACK), _row(1, 91, "SAKGH", ATTACK)]
    assert _played(action, places, [["GMZ", "Kason"]]) == [{**ATTACK, "Atom": "?"}]
    assert _played(action, places, [["GMZ", "Atom"]]) == [ATTACK]


def test_the_feed_of_the_rounds_around_also_counts():
    places = [_place(tile, 250 * n + 20, order, Atom=79) for n in range(3) for tile, order in ((0, "HSAKG"), (1, "SAKGH"))]
    action = [_row(tile, 250 * n + 90, order, ATTACK) for n in range(3) for tile, order in ((0, "HSAKG"), (1, "SAKGH"))]
    doubt = {**ATTACK, "Atom": "?"}
    assert _played(action, places, [["Atom"], ["GMZ"], ["Atom"]]) == [ATTACK] * 3
    assert _played(action, places, [["Atom"], ["GMZ"], ["GMZ"]]) == [ATTACK, doubt, doubt]


@pytest.mark.parametrize("texts", [None, [[0, 0, "Atom.100T Fulano.XYZ", 0.9]]])
def test_the_analysis_gives_the_same_picks_as_the_replay_of_what_it_saves(monkeypatch, texts):
    """A análise fecha os personagens pelo kill feed e pelo dono de cada tela em toda live, como a refação. Na de uma tela só ela
    parava antes, e o Atom, que o feed mostra matando, saía "?"."""
    seen, real = [], P.by_owner
    monkeypatch.setattr(P, "by_owner", lambda maps, data: (seen.append(maps), real(maps, data)))
    places = [_place(tile, 320, order, Atom=79) for tile, order in ((0, "HSAKG"), (1, "SAKGH"))]
    action = [_row(tile, 340, order, ATTACK) for tile, order in ((0, "HSAKG"), (1, "SAKGH"))]
    for row, order in zip(action, ("HSAKG", "SAKGH")):                 # (o lado, que a live não diz, sai dos ícones)
        row[5]["def"] = _icons(order, ATTACK, 61, 60)
    maps: list = []
    _analysis(monkeypatch, [], [(0, 360.0)], [], {"bombs": set()}, texts, keep=maps,
              picks={"jogadores": list(P.PLAYERS), "corridas": [], "lugares": places, "acao": action})
    done, again = ([ev.picks for ev in found[0].rounds] for found in maps)
    assert done == again and len(seen) == 2 and seen[0] is maps[0]
    assert done[1] == (ATTACK if texts else {**ATTACK, "Atom": "?"})             # (na grade sem moldes, o feed não diz quem matou)


# ------------------------------------------------------------------------------------------------ a grade que mudou

def _moved(seen, orders=ORDERS, chosen=ORDERS):
    places = [_place(tile, 20, order) for tile, order in chosen.items()]
    action = [_row(20 + tile, 90, order, seen) for tile, order in orders.items()]
    return _played(action, places, [[]])


def test_the_grid_moved_between_the_choice_and_the_action():
    """As telas 0 a 4 da escolha viram as 20 a 24 na ação: nenhuma tem os nicks e os ícones."""
    assert _moved(ATTACK) == [ATTACK]
    assert _moved(ATTACK, {0: ORDERS[3], 1: ORDERS[0], 2: ORDERS[4], 3: ORDERS[1]}) == [ATTACK]


def test_the_grid_that_moved_needs_three_screens_and_one_answer():
    two = {tile: ORDERS[tile] for tile in (0, 1)}
    assert _moved(ATTACK, two) == [DOUBTS]
    same = dict.fromkeys(range(4), "HSAKG")                        # todas com a mesma ordem casam, mas uma ordem só é uma prova só
    assert _moved(ATTACK, same) == [DOUBTS]
    assert _moved(ATTACK, same, same) == [DOUBTS]


# ------------------------------------------------------------------------------------------------ o personagem sem recorte nos moldes

def _drawn() -> str:
    return "AMA" if "AMA" in A._leads()[0] else pytest.skip("a Amaru já tem recortes de lives nos moldes")


def _tied(*notes, first="AMA", other="CAP"):
    """Telas em que o 3º ícone (o do Atom) mostra ``first`` e ``other`` com estas notas."""
    tiles = []
    for order, (one, two) in zip(ORDERS.values(), notes):
        icons = _icons(order, ATTACK)
        icons[order.index("A")] = sorted([[first, one], [other, two], ["BUC", 25]], key=lambda x: -x[1])
        tiles.append(({k: WHO[c] for k, c in enumerate(order)}, icons))
    return A.choices(tiles)


def test_the_operator_that_only_has_the_official_drawing():
    code = _drawn()
    assert _tied((62, 61), (55, 56), (50, 46))["Atom"] == code
    # ... o de verdade passa longe em alguma tela, poucas telas, ou nenhuma se vê bem
    assert _tied((62, 61), (55, 56), (50, 58))["Atom"] == "?"
    assert _tied((62, 61), (55, 56))["Atom"] == "?"
    assert _tied((52, 51), (50, 49), (50, 48))["Atom"] == "?"


def test_a_tie_of_two_with_clips_is_still_a_doubt():
    drawn = A._leads()[0]
    assert not {"SNA", "TWI", "CAP"} & drawn
    assert _tied((62, 61), (55, 56), (50, 48), first="TWI")["Atom"] == "?"
