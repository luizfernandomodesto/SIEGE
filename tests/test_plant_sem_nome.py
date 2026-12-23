"""O plant nosso que ficava "?" (``objective.name_planters``, da 0.17.53): o quadradinho do desativador no ícone do
mesmo jogador em 2 telas ou mais (de quem é cada ícone: a ordem dos ícones do mapa) e o aviso "(F) DEFUSE" fraco numa
tela só. As duas pistas juntas, com o aviso forte, trocam o nome dado. E a tela que mostra o quadradinho no ícone do
vizinho do dono (``objective.away_tiles``) não dá o nome do dono.

Rounds que o analista conferiu, nas leituras de verdade: C9 29/5 Fortress round 12 (o Spiritz) e 5F 2/8 Chalet round 8
(o Hotancold), que saíam "?", e C9 29/5 Chalet round 2 (o Atom, e saía Kason). O 5F 26/8 Villa round 9 (saía Atom) é o
Hotancold pelas pistas do próprio programa: falta o analista confirmar. E montados: quando uma pista contradiz a outra,
continua "?"."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from r6rounds import donocard as D
from r6rounds import icones as I
from r6rounds import killfeed as KF
from r6rounds import objective as OBJ
from r6rounds import plantprompt, readings
from r6rounds.rounds import MatchMap, RoundEvent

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


# ---- os rounds de verdade ----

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


def test_c9_29_5_chalet_round_2_pelas_duas_pistas_e_o_atom():
    """A tela do Atom (1) mostrou o aviso em 14 quadros, de 9 a 0,5 s antes do plant (nota até 134), e o quadradinho
    estava no ícone dele em 3 telas (a dele, a do GMZ e a do Spiritz). O Kason saía de 1 quadro da tela dele, 2 s antes.
    O analista confirmou que foi o Atom. Uma tela cheia de 4,5 s logo depois do round (519,5 s) abriu outro trecho em
    todas as telas."""
    rk = _round("c9_5_29_chalet", "Chalet", 2)
    assert rk.objective == ("Atom", "plant")
    assert rk.objective_note == ('pelo aviso "(F) DEFUSE" só na tela dele (tela 1) e pelo quadradinho no ícone dele em '
                                 "outras 2 telas; sem isso saía Kason")
    # uma das pistas sozinha não troca o nome dado
    assert _round("c9_5_29_chalet", "Chalet", 2, plant_aviso=[]).objective == ("Kason", "plant")
    assert _round("c9_5_29_chalet", "Chalet", 2, icones=None).objective == ("Kason", "plant")


def test_5f_26_8_villa_round_9_a_tela_do_atom_mostra_o_icone_do_vizinho():
    """Na tela do Atom (2) o quadradinho ficou a 3,35 do tempo em todos os quadros, o fim de ``OWNER_DX``, e o Atom saía
    como quem plantou. Pelos números do placar da tela ele está no 4º ícone, o do vizinho do dono: o do Hotancold, como
    nas telas do GMZ (0) e do Kason (5). E só a tela do Hotancold (1) mostrou o aviso, de 5 s antes até o plant. São as
    pistas do programa: falta o analista confirmar o Hotancold."""
    data = readings.load(CASES / "5f_8_26.json.gz")
    rec = next(r for r in data["kills"]["objetivo"] if r["t"] == 2275.5)
    assert [dxs for tf, dxs in rec["telas"]["2"]["quadros"] if tf < rec["t"]] == [[3.35]] * 6
    icons = data["kills"]["icones"]
    assert OBJ.badge_slots(rec, icons["geometria"]) == {0: 1, 2: I.OWNER_SLOT - 1, 5: 2}
    assert OBJ.away_tiles(rec, icons["geometria"]) <= {2}                       # as outras duas nem cabem na faixa
    # a tela do Atom não dá o nome dele: o aviso dá o do Hotancold, sem precisar trocar nada (sem nota)
    rk = _round("5f_8_26", "Villa", 9)
    assert (rk.objective, rk.objective_note) == (("Hotancold", "plant"), "")
    # sem o aviso, o quadradinho no ícone dele em 3 telas dá o mesmo
    rk = _round("5f_8_26", "Villa", 9, plant_aviso=[])
    assert rk.objective == ("Hotancold", "plant")
    assert rk.objective_note == "pelo quadradinho no ícone dele na barra de cima (3 telas)"
    # sem os números do placar (leitura de antes da 0.17.39) sobra só o aviso: sozinho ele não troca o nome dado
    assert "sem isso saía" not in _round("5f_8_26", "Villa", 9, icones=None).objective_note
    # os outros dois plants do mapa ficam com o nome da tela de quem plantou, sem nota
    others = [_round("5f_8_26", "Villa", n) for n in (8, 12)]
    assert [(o.objective[0], o.objective_note) for o in others] == [("Spiritz", ""), ("GMZ", "")]


def test_5f_2_8_com_a_grade_rearrumada_antes_e_depois_do_round():
    """As telas do GMZ (1) e do Spiritz (6) somem 40 s antes e depois do round 8: no trecho do plant nada mostra que
    voltaram com o mesmo jogador, e a ordem dos outros rounds não vale nelas."""
    data = readings.load(CASES / "5f_8_2.json.gz")
    there = [p for p in data["kills"]["presenca"] if p[0] not in (1, 6)]
    split = [[tile, a, b] for tile in (1, 6) for a, b in ((7294.5, 8600.0), (8640.0, 8670.0), (8710.0, 9628.5))]
    assert _round("5f_8_2", "Chalet", 8, presenca=there + split).objective == (None, "plant")
    whole = [[1, 7294.5, 9628.5], [6, 7294.5, 9628.5]]
    assert _round("5f_8_2", "Chalet", 8, presenca=there + whole).objective == ("Hotancold", "plant")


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


# ---- a tela que mostra o ícone do vizinho do dono (``away_tiles``) ----

# WC 22/5 Labs round 6 (plantou o Spiritz, pelo gabarito): a tela do Atom (7) com o quadradinho no 4º ícone, a 3,2, e a do
# Spiritz (5) no dele, a 3,16; o GMZ e o Kason já tinham morrido. Cada tela: (retângulo, distância antes do plant)
WC_OWNERS = {7: "Atom", 3: "Hotancold", 2: "GMZ", 5: "Spiritz", 4: "Kason"}
WC_TILES = {3: ([292, 0, 42, 20], 3.8), 4: ([294, 18, 36, 20], None), 7: ([296, 12, 37, 22], 3.2),
            2: ([294, 32, 40, 20], 6.25), 5: ([294, 31, 40, 19], 3.16)}
WC_GEOMETRY = [[T - 20, 3, 158.0, 217.5, 2.0, 13.0], [T - 20, 4, 155.5, 218.5, 0.0, 9.0], [T - 7, 7, 161.0, 215.0, 18.0, 11.0],
               [T - 20, 2, 160.0, 217.0, 37.0, 10.0], [T - 9, 5, 157.5, 216.5, 35.0, 10.0]]


def _seen(tiles: dict, frames=6) -> dict:
    return {"t": T, "apoio": 30, "telas": {str(k): {"caixa": box, "quadros":
            [[T - 0.5 * i, [dx] if dx and i <= frames else []] for i in range(6, 0, -1)] + [[T + 0.5 * i, []] for i in range(7)]}
            for k, (box, dx) in tiles.items()}}


def test_wc_22_5_labs_round_6_foi_o_spiritz_e_a_tela_do_atom_mostra_o_vizinho():
    rec, gone = _seen(WC_TILES), {"GMZ", "Kason"}
    assert OBJ.badge_slots(rec, WC_GEOMETRY) == {3: 3, 7: 3, 2: 0, 5: I.OWNER_SLOT}
    assert OBJ.away_tiles(rec, WC_GEOMETRY) == {7}
    assert OBJ.planter(rec, WC_OWNERS, gone, KF.NAMES) is None                  # as duas telas perto demais uma da outra
    assert OBJ.planter(rec, WC_OWNERS, gone, KF.NAMES, away={7}) == "Spiritz"


def test_without_the_numbers_of_the_score_no_tile_is_left_out():
    rec = _seen(WC_TILES)
    assert OBJ.away_tiles(rec, None) == OBJ.away_tiles(rec, []) == set()
    assert OBJ.away_tiles(rec, [[T + 5, *row] for _, *row in WC_GEOMETRY]) == set()          # os de depois do plant
    # o quadradinho do dono fora do lugar de todo ícone, com outro mais longe num lugar certo: não é o do vizinho
    rec = _seen({7: ([296, 12, 37, 22], 2.9)})
    for row in rec["telas"]["7"]["quadros"][:6]:
        row[1].append(3.9)
    assert OBJ.badge_slots(rec, WC_GEOMETRY) == {7: 2} and OBJ.away_tiles(rec, WC_GEOMETRY) == set()


def test_the_owner_of_a_tile_with_the_neighbour_icon_is_not_named_by_elimination():
    """As telas dos outros 4 com o quadradinho no ícone de outro, e a do Atom no do vizinho dele: nenhuma aponta para o
    dono, e o Atom não é o que sobra. Nem quando ele é o único vivo."""
    rec = _seen({**WC_TILES, 4: ([294, 18, 36, 20], 4.2), 5: ([294, 31, 40, 19], 4.0)})
    assert OBJ.away_tiles(rec, WC_GEOMETRY) == {7}
    for gone in (set(), {"GMZ", "Kason"}, set(KF.NAMES) - {"Atom"}):
        assert OBJ.planter(rec, WC_OWNERS, gone, KF.NAMES, away={7}) is None
    # com a tela do Hotancold em branco, o que sobra é ele, e não "ele ou o Atom"
    rec = _seen({**WC_TILES, 3: ([292, 0, 42, 20], None), 4: ([294, 18, 36, 20], 4.2), 5: ([294, 31, 40, 19], 4.0)})
    assert OBJ.planter(rec, WC_OWNERS, set(), KF.NAMES, away={7}) == "Hotancold"
    assert OBJ.planter(rec, WC_OWNERS, {"GMZ"}, KF.NAMES, away={7}) == "Hotancold"


def _decided(rec, owners, prompts=(), geometry=WC_GEOMETRY, cards=None, presence=None):
    match = _match()
    for ev in match.rounds:
        ev.kills = KF.RoundKills()
    OBJ.decide([match], [rec], dict(owners), KF.NAMES, prompts=list(prompts), cards=cards, presence=presence, geometry=geometry)
    return match.rounds[1].kills.objective


def test_the_neighbour_icon_takes_back_the_tile_but_not_the_prompt_on_it():
    """O placar às vezes é achado no lugar errado (5F 21/8 Chalet round 2: na tela do Kason, que plantou): os números só
    tiram a tela da conta, e o aviso na tela do dono continua dando o nome dele."""
    alone = _seen({**WC_TILES, 4: ([294, 18, 36, 20], 4.2), 5: ([294, 31, 40, 19], 4.0)})
    prompts = [[T - s, 7, 45, 4, 0.5, 0.67] for s in STRONG]
    assert _decided(alone, WC_OWNERS) == (None, "plant")
    assert _decided(alone, WC_OWNERS, prompts) == ("Atom", "plant")
    assert _decided(_seen(WC_TILES), WC_OWNERS) == ("Spiritz", "plant")


def test_the_neighbour_icon_counts_also_with_the_owners_of_the_segment():
    """O card do trecho do plant diz GMZ na tela 5, que na live é do Spiritz: ela fica sem dono, o nome é refeito, e a do
    Atom, com o ícone do vizinho, continua fora."""
    grid = [[tile, 0.0, 1000.0] for tile in WC_OWNERS]
    assert _decided(_seen(WC_TILES), WC_OWNERS, cards=[], presence=grid) == ("Spiritz", "plant")
    assert _decided(_seen(WC_TILES), WC_OWNERS, cards=_card(5, "GMZ", 100.0), presence=grid) == (None, "plant")
    # nenhuma tela no ícone do dono e duas em branco: sem nome, e a do Atom não volta na conta refeita
    blank = _seen({**WC_TILES, 2: ([294, 32, 40, 20], None), 3: ([292, 0, 42, 20], None), 4: ([294, 18, 36, 20], 4.2),
                   5: ([294, 31, 40, 19], 4.0)})
    assert _decided(blank, WC_OWNERS, cards=_card(5, "GMZ", 100.0), presence=grid) == (None, "plant")


# ---- quem plantou ----

def _found(slots=None, prompts=(), deaths=(), names=NAMES_AT, gone=(), dead=(), owners=OWNERS, moved=(), corners=2):
    plant = OBJ.OurPlant(None, _rec(slots or {}), dict(owners), set(gone), set(gone) | set(dead))
    rows = [[T - s, tile, nota, corners, 0.5, 0.67] for tile, nota, secs in prompts for s in secs]
    return OBJ.name_planter(plant, rows, OBJ.BarOrder(dict(names), list(deaths), set(moved)), GEOMETRY, KF.NAMES)


def _name(*args, **kw):
    found = _found(*args, **kw)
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


def test_a_badge_off_the_slot_of_the_owner_is_not_his():
    """Na tela 4 (do Spiritz) o quadradinho está no 3º ícone: é de outro, mesmo que a ordem do mapa dê a ele esse lugar
    (a ordem de antes de a grade mudar)."""
    old = {**NAMES_AT, (4, 2): "Spiritz"}
    assert _name({**_badge_on("Spiritz", 0), 4: [2]}, names=old) is None
    assert _name({**_badge_on("Spiritz", 0, 1), 4: [2]}, names=old) == "Spiritz"
    assert _name({4: [2]}, prompts=[(4, 12, WEAK)], names=old) is None         # e desmente o aviso na tela dele


def test_the_owner_icon_of_a_screen_that_may_have_changed_player_does_not_vote():
    slots = _badge_on("Spiritz", 0, 4)
    assert _name(slots) == "Spiritz"
    assert _name(slots, moved=[4]) is None
    assert _name(slots, moved=[4], names={**NAMES_AT, (4, 4): "Spiritz"}) == "Spiritz"   # confirmado no trecho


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


STRONG = (6.0, 5.0, 4.0, 3.0, 2.0)


def test_both_clues_together_are_sure():
    """O aviso forte (nota 45, azul em 4 cantos) só na tela dele e o quadradinho no ícone dele em 2 das outras telas."""
    def sure(slots, nota=45, corners=4, **kw):
        found = _found(slots, prompts=[(4, nota, STRONG)], corners=corners, **kw)
        return found and (found[0], found[2])

    assert plantprompt.is_prompt(45, 4) and not plantprompt.is_prompt(12, 2)
    assert sure(_badge_on("Spiritz", 0, 1)) == ("Spiritz", True)
    assert sure(_badge_on("Spiritz", 0, 1, 4)) == ("Spiritz", True)
    assert sure(_badge_on("Spiritz", 0, 4)) == ("Spiritz", False)              # a dele não conta entre as outras
    assert sure(_badge_on("Spiritz", 0, 1), nota=12, corners=2) == ("Spiritz", False)      # o aviso fraco
    assert sure({**_badge_on("Spiritz", 0, 1), **_badge_on("Atom", 2)}) is None
    assert sure(_badge_on("Spiritz", 0, 1), dead=["Spiritz"]) == ("Spiritz", False)        # só pelo quadradinho
    assert _found(_badge_on("Spiritz", 0, 1))[2] is False


def test_a_name_already_given_only_changes_with_both_clues():
    def one(objective, note="", prompts=()):
        ev = SimpleNamespace(kills=SimpleNamespace(objective=objective, objective_note=note))
        plant = OBJ.OurPlant(ev, _rec(_badge_on("Spiritz", 0, 1)), OWNERS, set(), set())
        rows = [[T - s, 4, 45, 4, 0.5, 0.67] for s in prompts]
        OBJ.name_planters([plant], rows, {id(ev): OBJ.BarOrder(NAMES_AT, [])}, GEOMETRY, KF.NAMES)
        return ev.kills.objective, ev.kills.objective_note

    note = "pelo quadradinho no ícone dele na barra de cima (2 telas)"
    assert one((None, OBJ.PLANT)) == (("Spiritz", OBJ.PLANT), note)
    assert one((None, OBJ.PLANT), "tela 9: dono não conferido") == (("Spiritz", OBJ.PLANT),
                                                                   f"tela 9: dono não conferido; {note}")
    assert one(("Kason", OBJ.PLANT)) == (("Kason", OBJ.PLANT), "")
    assert one((None, OBJ.DEFUSE), prompts=STRONG) == ((None, OBJ.DEFUSE), "")
    assert one(("Kason", OBJ.DEFUSE), prompts=STRONG) == (("Kason", OBJ.DEFUSE), "")
    assert one((), prompts=STRONG) == ((), "")
    both = 'pelo aviso "(F) DEFUSE" só na tela dele (tela 4) e pelo quadradinho no ícone dele em outras 2 telas'
    assert one((None, OBJ.PLANT), prompts=STRONG) == (("Spiritz", OBJ.PLANT), both)
    assert one(("Kason", OBJ.PLANT), prompts=STRONG) == (("Spiritz", OBJ.PLANT), f"{both}; sem isso saía Kason")
    assert one(("Spiritz", OBJ.PLANT), prompts=STRONG) == (("Spiritz", OBJ.PLANT), "")


# ---- o dono da tela nos quadros que decidem, e a live de uma tela só (``decide`` até o nome) ----

def _match():
    rounds = [RoundEvent(t_start=t, t_end=t + 3, round_no=n, result=res, how="", confidence=1.0)
              for n, t, res in ((1, T - 250.0, "W"), (2, T + 50.0, "L"))]
    rounds[1].cause, rounds[1].side = "objetivo", "ATK"
    return MatchMap(1, rounds, name="Bank")


def _weak(tile: int, *secs: float) -> list:
    return [[T - s, tile, 12, 2, 0.5, 0.67] for s in secs]


def _by_prompt(prompts, presence, cards=()):
    match = _match()
    for ev in match.rounds:
        ev.kills = KF.RoundKills()
    plants: list = []
    OBJ.decide([match], [_rec({})], dict(OWNERS), KF.NAMES, prompts=prompts, cards=list(cards), presence=presence,
               plants=plants)
    assert match.rounds[1].kills.objective == (None, "plant") and len(plants) == 1
    OBJ.name_planters(plants, prompts, {}, None, KF.NAMES)
    return match.rounds[1].kills.objective[0]


def _card(tile: int, who: str, t0: float) -> list:
    return [[t0 + i, tile, who, 0.6, f"{who}.100T", 806, 1] for i in range(2)]


GRID = [[tile, 0.0, 1000.0] for tile in OWNERS if tile != 4]


def test_the_weak_prompt_needs_the_same_owner_since_the_first_frame_it_counts():
    """A grade rearrumada de 10,6 a 9,6 s antes do plant: o aviso, de 12 a 11 s antes, estava na tela 4 quando ela era do
    GMZ (o card), e ela voltou com o Spiritz. Ninguém. (Os quadros do aviso forte vão só até 9 s antes.)"""
    seen = _weak(4, 12.0, 11.5, 11.0)
    back = GRID + [[4, 0.0, T - 10.6], [9, T - 10.1, T - 10.1], [4, T - 9.6, 1000.0]]
    assert _by_prompt(seen, GRID + [[4, 0.0, 1000.0]], _card(4, "Spiritz", 100.0)) == "Spiritz"
    assert _by_prompt(seen, back, _card(4, "GMZ", 100.0) + _card(4, "Spiritz", 700.0)) is None
    assert _by_prompt(seen, back, _card(4, "Spiritz", 100.0) + _card(4, "Spiritz", 700.0)) == "Spiritz"


def test_the_weak_prompt_uses_the_owner_of_the_segment_not_of_the_live():
    """O card do trecho do plant dá o GMZ na tela 4, que na live é do Spiritz: a tela fica sem dono, e o aviso sem nome."""
    seen = _weak(4, 8.0, 7.5, 7.0)
    whole = GRID + [[4, 0.0, 1000.0]]
    assert _by_prompt(seen, whole) == "Spiritz"
    assert _by_prompt(seen, whole, _card(4, "GMZ", 100.0)) is None


@pytest.mark.parametrize("single, name", [(False, "Spiritz"), (True, None)])
def test_a_single_screen_live_gets_no_name_from_the_grid_clues(single, name):
    """A mesma leitura decidida como grade e como live de uma tela só (em que a tela mostra um jogador só)."""
    match = _match()
    KF.decide([match], [], [_rec({})], prompts=_weak(4, 8.0, 7.5, 7.0), single=single,
              cards=_card(4, "Spiritz", T - 200.0), presence=[[4, 0.0, 1000.0]])
    assert match.rounds[1].kills.objective == (name, "plant")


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
    # metade das telas da morte no lugar de outro já basta (as mortes de dois jogadores trocados numa parte da grade)
    mine, other = _death("Atom", 500.0, tiles=(1, 2, 3))[0].slots, _death("Atom", 500.0, at="Hotancold")[0].slots
    half, less = (SimpleNamespace(t=500.0, slots={**mine, **{k: other[k] for k in ks}}) for ks in ((3, 4), (4,)))
    assert KF._bar_order(order, items, [(half, {"Atom"})]).names == {}
    assert KF._bar_order(order, items, [(less, {"Atom"})]).names
    # a morte com dois nomes por perto não diz nada
    bar = KF._bar_order(order, items, [(moved[0], {"Atom", "GMZ"})])
    assert bar.names and bar.deaths == []


# ---- a grade rearrumada no meio do mapa (``donocard.segments_now``) ----

def test_the_segment_of_each_screen_around_the_plant():
    presence = [[0, 0.0, 1000.0], [1, 0.0, 590.0], [9, 591.0, 595.0], [1, 596.0, 1000.0], [2, 0.0, 598.0],
                [10, 598.5, 599.0], [2, 599.5, 1000.0], [3, 0.0, 500.0]]
    assert D.segments_now(presence, 597.0, 603.0) == {0: (0.0, 1000.0), 1: (596.0, 1000.0), 10: (598.5, 599.0)}
    assert D.segments_now(None, 597.0, 603.0) is None and D.segments_now([], 597.0, 603.0) is None


def _swapped(who: str, t: float, swap: dict[int, int], tiles=(0, 1, 2, 3, 4)):
    """A morte de ``who`` com as telas trocadas: a tela k mostra o que era da tela ``swap[k]``."""
    return SimpleNamespace(t=t, slots={k: ORDER[swap.get(k, k)].index(who) for k in tiles}), {who}


def test_players_back_in_another_order_do_not_get_the_old_names():
    """Do 1º ao 3º round do mapa, uma ordem; aos 380 s a grade é rearrumada e as telas 0 e 1 (Atom e GMZ) voltam trocadas.
    O plant é aos 600 s."""
    swap = {0: 1, 1: 0}
    before = _map_items()                                                       # de 100 a 340 s
    now = {tile: (380.0, 1000.0) for tile in ORDER}
    old = KF._bar_order(KF._icon_order(before), before, [], owners=OWNERS)
    assert old.names[0, 2] == "Spiritz" and old.moved == set()                  # sem os trechos, como antes
    # nenhuma morte depois da volta: nada mostra que as telas são as mesmas, e nenhum nome
    bar = KF._bar_order(KF._icon_order(before), before, [], now, OWNERS)
    assert bar.names == {} and bar.moved == set(ORDER)
    # o dono de cada tela que não trocou morre no ícone do dono: a tela é a mesma, e a ordem dela vale
    after = [_swapped(who, 650.0 + 10 * i, swap) for i, who in enumerate(("Atom", "GMZ", "Hotancold", "Kason", "Spiritz"))]
    items = before + after
    bar = KF._bar_order(KF._icon_order(items), items, [], now, OWNERS)
    assert bar.moved == {0, 1}
    assert {x: w for x, w in bar.names.items() if x[0] in (2, 3, 4) and x[1] != I.OWNER_SLOT} == {
        x: w for x, w in NAMES_AT.items() if x[0] in (2, 3, 4)}
    # nas trocadas só fica o que a própria morte dele no trecho mostra; o que mudou de dono (o Spiritz, do 3º ao 4º
    # ícone da tela 0) não
    assert all(ORDER[swap[x[0]]][x[1]] == w for x, w in bar.names.items() if x[0] in (0, 1))
    assert (0, 2) not in bar.names and (1, 3) not in bar.names and bar.names[0, 0] == "Kason"
    # a mesma tela de volta, sem troca (uma tela cheia no meio do mapa): tudo como antes
    same = before + [_death(who, 650.0 + 10 * i) for i, who in enumerate(KF.NAMES)]
    bar = KF._bar_order(KF._icon_order(same), same, [], now, OWNERS)
    assert {x: w for x, w in bar.names.items() if x[1] != I.OWNER_SLOT} == NAMES_AT and bar.moved == set()


def test_a_screen_away_or_changing_at_the_plant_gives_no_name():
    items = _map_items()
    now = {tile: (0.0, 1000.0) for tile in ORDER if tile != 2}
    bar = KF._bar_order(KF._icon_order(items), items, [], now, OWNERS)
    assert {x: w for x, w in bar.names.items() if x[1] != I.OWNER_SLOT} == {x: w for x, w in NAMES_AT.items() if x[0] != 2}


def test_the_deaths_of_the_round_before_the_grid_changed_do_not_count():
    """No próprio round, antes de a grade mudar, o Atom morreu com as telas em outra ordem: não desmente a de agora, nem
    diz que ícone é dele."""
    items = _map_items()
    order = KF._icon_order(items)
    moved = _death("Atom", 500.0, at="Kason")
    after = _death("Hotancold", 580.0)
    now = {tile: (550.0, 1000.0) for tile in ORDER}
    assert KF._bar_order(order, items, [moved, after]).names == {}
    bar = KF._bar_order(order, items + [after], [moved, after], now, OWNERS)
    assert bar.names[0, 1] == "Hotancold"                                      # confirmado no trecho
    assert bar.deaths == [({}, "Atom"), ({tile: row.index("Hotancold") for tile, row in ORDER.items()}, "Hotancold")]
