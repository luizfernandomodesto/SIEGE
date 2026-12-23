"""O plant nosso que ficava "?" (``objective.name_planters``, da 0.17.53): o quadradinho do desativador no ícone do
mesmo jogador em 2 telas ou mais (de quem é cada ícone: a ordem dos ícones do mapa) e o aviso "(F) DEFUSE" fraco numa
tela só.

Dois rounds conferidos pelo analista (22/12), nas leituras de verdade: C9 29/5 Fortress round 12 (o Spiritz) e 5F 2/8
Chalet round 8 (o Hotancold). E montados: quando uma pista contradiz a outra, continua "?"."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from r6rounds import icones as I
from r6rounds import killfeed as KF
from r6rounds import objective as OBJ
from r6rounds import plantprompt, readings

CASES = Path(__file__).parent / "objetivo_reais"
T = 600.0                                     # a hora do plant montado
OWNERS = {0: "Atom", 1: "GMZ", 2: "Hotancold", 3: "Kason", 4: "Spiritz"}
ORDER = {  # tela -> os nossos 5 ícones da esquerda para a direita (o dono por último)
    0: ["Kason", "Hotancold", "Spiritz", "GMZ", "Atom"],
    1: ["Kason", "Hotancold", "Atom", "Spiritz", "GMZ"],
    2: ["Kason", "Spiritz", "GMZ", "Atom", "Hotancold"],
    3: ["GMZ", "Spiritz", "Hotancold", "Atom", "Kason"],
    4: ["GMZ", "Hotancold", "Atom", "Kason", "Spiritz"],
}
NAMES_AT = {(tile, slot): who for tile, row in ORDER.items() for slot, who in enumerate(row) if slot != I.OWNER_SLOT}
GEO = (156.0, 214.0, 3.0, 10.0)               # os números do placar, na região
BOX = [302, 10, 42, 23]                       # o retângulo vermelho, numa tela de uns 640 px


def _round(name: str, match: str, number: int, **changes):
    data = readings.load(CASES / f"{name}.json.gz")
    data["kills"].update(changes)
    return next(m for m in readings.replay(data) if m.name == match).rounds[number - 1].kills


# ---- os dois rounds de verdade ----

def test_c9_29_5_fortress_round_12_foi_o_spiritz_pelo_aviso_fraco():
    """A tela do Spiritz (5) mostrou o aviso de 28 a 7,5 s antes do plant com nota 10 a 12 e azul em 1 ou 2 cantos:
    fraco demais para ``prompt_planter``. E o quadradinho no 4º ícone da tela do GMZ (2) não o desmente: o Atom, dono desse
    lugar nos outros rounds, morreu neste apagando o 2º."""
    rk = _round("c9_5_29", "Fortress", 12)
    assert rk.objective == ("Spiritz", "plant")
    assert rk.objective_note == 'pelo aviso "(F) DEFUSE" fraco, só na tela dele (tela 5)'
    # sem o aviso, o quadradinho sozinho não basta (e a ordem de antes, que daria o Atom, não vale no round)
    assert _round("c9_5_29", "Fortress", 12, plant_aviso=[]).objective == (None, "plant")


def test_5f_2_8_chalet_round_8_foi_o_hotancold_pelo_quadradinho_em_duas_telas():
    """Nenhum aviso no round inteiro; o quadradinho no 4º ícone das telas do GMZ (1) e do Spiritz (6), que nos dois é o
    do Hotancold."""
    rk = _round("5f_8_2", "Chalet", 8)
    assert rk.objective == ("Hotancold", "plant")
    assert rk.objective_note == "pelo quadradinho no ícone dele na barra de cima (2 telas)"
    assert _round("5f_8_2", "Chalet", 12).objective_note == ""          # o que já tinha nome fica como estava
    icons = readings.load(CASES / "5f_8_2.json.gz")["kills"]["icones"]
    # sem a geometria de uma das duas telas sobra uma: "?"; e sem os ícones (leitura de antes da 0.17.39) também
    one = dict(icons, geometria=[g for g in icons["geometria"] if g[1] != 6])
    assert _round("5f_8_2", "Chalet", 8, icones=one).objective == (None, "plant")
    assert _round("5f_8_2", "Chalet", 8, icones=None).objective == (None, "plant")


@pytest.mark.parametrize("tile, name", [(0, None), (2, "Hotancold")])
def test_5f_2_8_com_um_aviso_noutra_tela_as_pistas_discordam(tile, name):
    """O aviso posto na tela do Atom (0) contradiz o quadradinho: "?"; na do Hotancold (2), concorda."""
    prompts = [[8657.5 - s, tile, 12, 2, 0.5, 0.67] for s in (9.0, 8.5, 8.0, 7.5)]
    assert _round("5f_8_2", "Chalet", 8, plant_aviso=prompts).objective == (name, "plant")


# ---- o lugar do ícone ----

def _dx(slot: float, geo=GEO, box=BOX) -> float:
    """A distância que o quadradinho no canto do ícone ``slot`` teria (``icones.badge_slot`` ao contrário)."""
    ours, theirs = geo[:2]
    x, _y, w, h = box
    mid = (ours + theirs) / 2
    share = I.REGION[1] - I.REGION[0]
    tile_w = (x + w / 2) / (I.REGION[0] + share * mid / I.REGION_W)
    right = ours - (theirs - ours) * (I.SLOT0 - I.HALF + I.PITCH * (I.OWNER_SLOT - slot))
    return (mid - right) * share * tile_w / I.REGION_W / h


@pytest.mark.parametrize("geo, box", [(GEO, BOX), ((174.0, 236.5, 0.0, 10.0), [312, 9, 38, 23]),
                                      ((133.0, 202.0, 13.0, 11.0), [600, 14, 92, 46])])
def test_the_badge_tells_the_slot_whatever_the_size_of_the_tile(geo, box):
    for slot in range(5):
        assert I.badge_slot(geo, box, _dx(slot, geo, box)) == slot
        assert I.badge_slot(geo, box, _dx(slot + 0.1, geo, box)) == slot
        assert I.badge_slot(geo, box, _dx(slot - 0.35, geo, box)) is None      # um pedaço amarelo do desenho
    assert I.badge_slot(geo, box, _dx(-1, geo, box)) is None and I.badge_slot(geo, box, _dx(5, geo, box)) is None


def _rec(slots: dict[int, list[int]], frames=6, stays=()) -> dict:
    """O registro do plant com o quadradinho no ícone de cada tela (``slots``), que some no plant (menos nas
    ``stays``)."""
    tiles = {}
    for tile in OWNERS:
        dxs = [round(_dx(s), 2) for s in slots.get(tile, [])]
        rows = [[T - 0.5 * i, dxs if i <= frames else []] for i in range(6, 0, -1)]
        rows += [[T + 0.5 * i, dxs if tile in stays else []] for i in range(7)]
        tiles[str(tile)] = {"caixa": BOX, "quadros": rows}
    return {"t": T, "apoio": 30, "telas": tiles}


def _badge_on(who: str, *tiles: int) -> dict[int, list[int]]:
    return {tile: [ORDER[tile].index(who)] for tile in tiles}


GEOMETRY = [[10.0, tile, *GEO] for tile in OWNERS]


def test_the_slot_with_the_badge_before_the_plant_and_not_after():
    rec = _rec({0: [2], 1: [3], 2: [1, 3], 3: [1], 4: [4]}, stays=(1,))
    assert OBJ.badge_slots(rec, GEOMETRY) == {0: 2, 3: 1, 4: 4}        # a 1 continua depois; a 2 tem dois ícones
    assert OBJ.badge_slots(_rec({0: [2]}, frames=1), GEOMETRY) == {}
    assert OBJ.badge_slots(rec, None) == {}
    assert OBJ.badge_slots(rec, [[T + 5, 0, *GEO]]) == {}              # a geometria de depois do plant não serve


# ---- quem plantou ----

def _name(slots=None, prompts=(), deaths=(), names=NAMES_AT, gone=(), dead=(), owners=OWNERS):
    un = OBJ.Unnamed(None, _rec(slots or {}), dict(owners), set(gone), set(gone) | set(dead))
    rows = [[T - s, tile, nota, 2, 0.5, 0.67] for tile, nota, secs in prompts for s in secs]
    found = OBJ.name_planter(un, rows, OBJ.BarOrder(dict(names), list(deaths)), GEOMETRY, KF.NAMES)
    return found and found[0]


def _died(who: str, *tiles: int):
    return {tile: ORDER[tile].index(who) for tile in tiles}, who


WEAK = (10.5, 9.5, 9.0, 8.5)


def test_two_tiles_with_the_badge_on_the_icon_of_the_same_player():
    assert _name(_badge_on("Spiritz", 0, 1)) == "Spiritz"
    assert _name(_badge_on("Spiritz", 0, 1, 2, 3)) == "Spiritz"
    assert _name(_badge_on("Spiritz", 0, 4)) == "Spiritz"              # na tela dele, o ícone do dono


def test_one_tile_is_not_enough():
    assert _name(_badge_on("Spiritz", 0)) is None
    assert _name(_badge_on("Spiritz", 4)) is None


def test_two_tiles_that_disagree_name_no_one():
    assert _name({**_badge_on("Spiritz", 0, 1), **_badge_on("Atom", 2)}) is None
    assert _name({**_badge_on("Spiritz", 0), **_badge_on("Atom", 2)}) is None


def test_who_was_already_dead_did_not_plant():
    assert _name(_badge_on("Spiritz", 0, 1), gone=["Spiritz"]) is None
    assert _name(_badge_on("Spiritz", 0, 1), gone=["GMZ"]) == "Spiritz"
    assert _name(prompts=[(4, 12, WEAK)], dead=["Spiritz"]) is None


def test_the_deaths_of_the_round_take_back_the_name_of_the_slot():
    """O Spiritz morreu no round apagando outro ícone da tela 1: ali o quadradinho não é dele, e sobra uma tela."""
    assert _name(_badge_on("Spiritz", 0, 1), deaths=[({1: 0, 2: 1}, "Spiritz")]) is None
    assert _name(_badge_on("Spiritz", 0, 1), deaths=[_died("Atom", 1), ({1: 3}, "Atom")]) is None
    assert _name(_badge_on("Spiritz", 0, 1), deaths=[_died("Spiritz", 0, 1), _died("Kason", 0, 1)]) == "Spiritz"


def test_without_the_order_of_the_map_the_badge_names_no_one():
    assert _name(_badge_on("Spiritz", 0, 1, 2), names={}) is None


def test_the_weak_prompt_on_one_tile_only():
    assert plantprompt.KEEP <= 12
    assert _name(prompts=[(4, 12, WEAK)]) == "Spiritz"
    assert _name(prompts=[(4, 12, WEAK[:2])]) is None                          # poucos quadros
    assert _name(prompts=[(4, 12, WEAK), (0, 11, (5.0,))]) is None             # duas telas com o aviso
    assert _name(prompts=[(4, 12, (20.0, 19.5, 19.0, 18.5))]) is None          # quem só passou pelo lugar
    assert _name(prompts=[(4, 12, WEAK)], owners={k: w for k, w in OWNERS.items() if k != 4}) is None


def test_the_weak_prompt_and_the_badge_that_disagree_name_no_one():
    assert _name(_badge_on("Spiritz", 0), prompts=[(4, 12, WEAK)]) == "Spiritz"
    assert _name(_badge_on("Atom", 1), prompts=[(4, 12, WEAK)]) is None
    assert _name(_badge_on("Atom", 1, 2, 3), prompts=[(4, 12, WEAK)]) is None
    # o quadradinho no ícone do dono da tela 1 (o GMZ), ou num que o round mostrou ser de outro: não é o Spiritz
    assert _name({1: [4]}, prompts=[(4, 12, WEAK)]) is None
    assert _name(_badge_on("Atom", 1), prompts=[(4, 12, WEAK)], names={}, deaths=[_died("Atom", 1)]) is None
    assert _name(_badge_on("Atom", 1), prompts=[(4, 12, WEAK)], names={}) == "Spiritz"


def test_a_prompt_on_the_tile_of_another_player_takes_back_the_badge():
    assert _name(_badge_on("Spiritz", 0, 1), prompts=[(3, 30, (2.0, 1.5))]) is None
    assert _name(_badge_on("Spiritz", 0, 1), prompts=[(4, 30, (2.0, 1.5))]) == "Spiritz"


def test_a_name_already_given_never_changes():
    def one(objective, note=""):
        ev = SimpleNamespace(kills=SimpleNamespace(objective=objective, objective_note=note))
        un = OBJ.Unnamed(ev, _rec(_badge_on("Spiritz", 0, 1)), OWNERS, set(), set())
        OBJ.name_planters([un], [], {id(ev): OBJ.BarOrder(NAMES_AT, [])}, GEOMETRY, KF.NAMES)
        return ev.kills.objective, ev.kills.objective_note

    note = "pelo quadradinho no ícone dele na barra de cima (2 telas)"
    assert one((None, OBJ.PLANT)) == (("Spiritz", OBJ.PLANT), note)
    assert one((None, OBJ.PLANT), "tela 9: dono não conferido") == (("Spiritz", OBJ.PLANT),
                                                                   f"tela 9: dono não conferido; {note}")
    assert one(("Kason", OBJ.PLANT)) == (("Kason", OBJ.PLANT), "")
    assert one((None, OBJ.DEFUSE)) == ((None, OBJ.DEFUSE), "")
    assert one(()) == ((), "")


# ---- a ordem dos ícones no round (``killfeed._bar_order``) ----

def _death(who: str, t: float, tiles=(0, 1, 2, 3, 4), at: str | None = None):
    """A morte de ``who`` às ``t``; ``at``: apagando os ícones que eram desse outro."""
    return SimpleNamespace(t=t, slots={tile: ORDER[tile].index(at or who) for tile in tiles}), {who}


def _map_items(n=3):
    return [_death(who, 100.0 * k + 10.0 * i) for k in range(1, n + 1) for i, who in enumerate(KF.NAMES)]


def test_the_order_of_the_map_names_the_slots_of_the_round():
    items = _map_items()
    order = KF._icon_order([(d, near) for d, near in items])
    bar = KF._bar_order(order, items, [_death("Atom", 500.0)])
    assert {x: w for x, w in bar.names.items() if x[1] != I.OWNER_SLOT} == NAMES_AT
    assert bar.deaths == [({tile: row.index("Atom") for tile, row in ORDER.items()}, "Atom")]


def test_a_player_with_few_deaths_or_many_of_another_name_is_not_firm():
    assert KF._bar_order(KF._icon_order(_map_items(2)), _map_items(2), []).names == {}
    items = _map_items() + [(_death("Kason", 900.0 + 10 * i)[0], {"Atom"}) for i in range(2)]
    names = set(KF._bar_order(KF._icon_order(items), items, []).names.values())
    assert names == set(KF.NAMES) - {"Kason"}


def test_a_death_of_the_round_on_the_slot_of_another_player_drops_the_order():
    """C9 29/5 Fortress round 12: a ordem mudou no meio do mapa."""
    items = _map_items()
    order = KF._icon_order(items)
    moved = _death("Atom", 500.0, at="Kason")
    assert KF._bar_order(order, items, [moved]).names == {}
    # duas mortes juntas: o nome do feed pode ser o da outra, e a ordem fica
    assert KF._bar_order(order, items, [moved, _death("Kason", 501.0, at="Atom")]).names
    # a morte com dois nomes por perto não diz nada
    bar = KF._bar_order(order, items, [(moved[0], {"Atom", "GMZ"})])
    assert bar.names and bar.deaths == []
