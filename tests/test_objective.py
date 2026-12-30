"""Objetivo (plant e desativação): retângulo vermelho no lugar do tempo, quadradinho de quem
carrega o desativador no ícone do dono da tela, e a decisão de quem plantou ou desativou."""

from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from r6rounds import killfeed as KF
from r6rounds import objective as OBJ
from r6rounds import plantprompt
from r6rounds.banner import Reading
from r6rounds.rounds import Detection, MatchMap, RoundEvent

DATA = Path(__file__).parent / "data" / "objetivo_barras.npz"
# Recortes da barra de cima (x de 25% a 55% da tela, y até 16%) 1 s antes e 1 s depois do
# plant, de cada tela 16:9 (em ordem: de cima para baixo, da esquerda para a direita), nos
# trechos que o analista baixou: (tela de quem plantou, o plant foi nosso)
CASES = {"sr_6_22_r4": (2, True),       # Hotancold (cima à direita, "H...")
         "dz_6_11_r11": (2, True),      # cima à direita
         "5f_6_3_r2": (1, True),        # cima à direita (a grade tem 4 telas; as 2 de baixo não são 16:9)
         "c9_6_29_r4": (None, False)}   # plant deles (nós desativamos no fim)
# Telas sem o que procurar naquele quadro: a do C9 ficou preta (a transmissão dela falhou), e as
# do SpiriTz no SR (tela vermelha: acabou de morrer) e a de baixo à direita do DZ (o quadradinho
# sai avermelhado e fraco nessa transmissão) não mostram o quadradinho
DARK = {("c9_6_29_r4", 2)}
NO_BADGE = {("sr_6_22_r4", 4), ("dz_6_11_r11", 4)}


def _tiles(case: str, when: str) -> list[np.ndarray]:
    z = np.load(DATA)
    meta = json.loads(bytes(z["meta"]).decode())
    out = []
    k = 0
    while f"{case}_{k}_{when}" in meta:
        w, h = meta[f"{case}_{k}_{when}"]
        band = cv2.imdecode(z[f"{case}_{k}_{when}"], cv2.IMREAD_COLOR)
        tile = np.zeros((h, w, 3), np.uint8)
        x0 = int(0.25 * w)
        tile[:band.shape[0], x0:x0 + band.shape[1]] = band
        out.append(tile)
        k += 1
    return out


@pytest.mark.parametrize("case", sorted(CASES))
def test_red_box_replaces_the_timer_only_after_the_plant(case):
    """Antes do plant o tempo está lá; depois, o retângulo vermelho, em toda tela (até na defesa)."""
    before, after = _tiles(case, "antes"), _tiles(case, "depois")
    assert len(before) == len(after) >= 2
    assert all(OBJ.timer_box(t) is None for t in before)
    for k, tile in enumerate(after):
        if (case, k) in DARK:
            assert OBJ.timer_box(tile) is None
            continue
        x, y, w, h = OBJ.timer_box(tile)
        assert abs((x + w / 2) / tile.shape[1] - 0.5) < 0.02 and 1.5 < w / h < 2.2


@pytest.mark.parametrize("case", sorted(CASES))
def test_carrier_badge_is_on_the_owner_icon_only_on_the_planter_screen(case):
    """O quadradinho de quem carrega o desativador está em toda tela nossa (no ataque); no ícone do
    dono (o mais à direita do nosso time), só na tela de quem plantou. Na defesa, em nenhuma."""
    planter, ours = CASES[case]
    for k, (before, after) in enumerate(zip(_tiles(case, "antes"), _tiles(case, "depois"))):
        if (case, k) in DARK:
            continue
        box = OBJ.timer_box(after)
        dxs = OBJ.badges(OBJ.strip(before), box, before.shape[1])
        if not ours:                     # na defesa, nenhum quadradinho perto do tempo
            assert not any(dx <= OBJ.CARRIER_DX_MAX for dx in dxs), (k, dxs)
        elif (case, k) not in NO_BADGE:  # no ataque, em toda tela (no ícone de quem carrega)
            assert dxs, k
        assert OBJ.owner_badge(dxs) == (k == planter), (k, dxs)
        assert not OBJ.owner_badge(OBJ.badges(OBJ.strip(after), box, after.shape[1]))    # sumiu com o plant


def _track(case: str, tp: float = 100.0) -> list[dict]:
    """Os quadros de 3 s antes e 3 s depois do plant, a 2 por segundo, no rastreador."""
    tracker = OBJ.ObjectiveTracker()
    before, after = _tiles(case, "antes"), _tiles(case, "depois")
    for i in range(-6, 7):
        t = tp + 0.5 * i
        for k, tile in enumerate(before if t < tp else after):
            tracker.tile(k, t, tile)
        tracker.end_frame(t)
    tracker.end_segment()
    return tracker.records


@pytest.mark.parametrize("case", sorted(CASES))
def test_tracker_records_the_plant_and_the_planter_screen(case):
    planter, ours = CASES[case]
    records = _track(case)
    assert len(records) == 1 and records[0]["t"] == 100.0
    assert OBJ.ours(records[0]) == ours
    assert OBJ.planter_tile(records[0]) == planter
    json.dumps(records)                                       # vai para o leituras.json.gz


def test_one_red_frame_is_not_a_plant_and_does_not_hide_the_next_one():
    tracker = OBJ.ObjectiveTracker()
    before, after = _tiles("sr_6_22_r4", "antes"), _tiles("sr_6_22_r4", "depois")
    tracker.tile(0, 10.0, after[0])            # um quadro vermelho numa tela só
    tracker.end_frame(10.0)
    for i in range(1, 8):
        tracker.tile(0, 10.0 + 0.5 * i, before[0])
        tracker.end_frame(10.0 + 0.5 * i)
    assert tracker.records == [] and tracker.open is None
    for i in range(-6, 7):                     # o plant de verdade, 10 s depois
        t = 20.0 + 0.5 * i
        for k, tile in enumerate(before if t < 20.0 else after):
            tracker.tile(k, t, tile)
        tracker.end_frame(t)
    tracker.end_segment()
    assert [r["t"] for r in tracker.records] == [20.0]


def test_red_box_while_the_badge_stays_is_not_our_plant():
    """Um vermelho no lugar do tempo no meio de um ataque nosso, sem plant: o quadradinho continua
    onde estava (ninguém plantou), então não é plant nosso."""
    rec = {"t": 50.0, "apoio": 20, "telas": {
        "0": {"caixa": [292, 0, 40, 22], "quadros": [[48.0, [2.68]], [49.0, [2.68]], [51.0, [2.68]], [52.0, [2.68]]]},
        "1": {"caixa": [292, 0, 40, 22], "quadros": [[48.0, [3.7]], [49.0, [3.7]], [51.0, [3.7]], [52.0, [3.7]]]}}}
    assert not OBJ.ours(rec) and OBJ.planter_tile(rec) is None


def test_badge_that_stays_on_its_own_screen_is_not_our_plant():
    """M80 6/15 Consulate round 2 (WON com "DEFUSER DISABLED" mal lido: plant deles): só a tela
    do Kason tinha uns amarelos soltos, antes e depois do plant; as outras 4, nenhum. O "depois" conta só nas telas com o
    quadradinho antes (com as 4 vazias na conta, o plant deles virava nosso)."""
    times = [330.5 + 0.5 * i for i in range(13)]
    kason = {330.5: [5.39], 331.0: [4.7], 332.5: [3.91], 333.0: [3.91, 4.57], 334.5: [4.3],
             335.5: [2.87, 3.7, 5.3], 336.0: [2.87, 3.74, 5.3], 336.5: [2.96, 3.74, 5.3]}
    rec = {"t": 333.5, "apoio": 34,
           "telas": {str(k): {"caixa": [294, 16, 36, 22], "quadros": [[t, []] for t in times]} for k in (1, 2, 3, 5)}}
    rec["telas"]["4"] = {"caixa": [292, 0, 42, 23], "quadros": [[t, kason.get(t, [])] for t in times]}
    assert not OBJ.ours(rec)
    # o mesmo, com o quadradinho sumindo no plant: é nosso
    rec["telas"]["4"]["quadros"] = [[t, kason.get(t, []) if t < rec["t"] else []] for t in times]
    assert OBJ.ours(rec)


def _round(n, t, result="W", reason=""):
    ev = RoundEvent(t_start=t, t_end=t + 3, round_no=n, result=result, how="", confidence=1.0)
    if reason:
        ev.readings.append(Detection(t, Reading(n, result, 1.0, f"{result} ROUND {n}", reason_text=reason)))
    return ev


def _plant(t, planter_tile=None, badge=True):
    telas = {}
    for k in range(3):
        dx = 2.7 if k == planter_tile else 3.7 + 0.8 * k
        telas[str(k)] = {"caixa": [292, 0, 40, 22],
                         "quadros": [[t - 1.0, [dx] if badge else []], [t - 0.5, [dx] if badge else []],
                                     [t + 1.0, []], [t + 2.0, []]]}
    return {"t": t, "apoio": 20, "telas": telas}


def test_decide_puts_who_planted_or_defused_in_each_round():
    rounds = [_round(1, 300.0, "L", "FAILED TO PROTECT THE DEFUSER"),   # plantamos (tela 1) e eles desativaram
              _round(2, 600.0, "W", "DEFUSER DISABLED"),                # desativamos: só o Atom vivo
              _round(3, 900.0, "W", "DEFUSER DISARLED"),                # desativamos com 2 vivos: sem dono
              _round(4, 1200.0, "L", "FAILED TO PROTECT THE DEFUSER"),  # plantamos, tela de quem plantou não achada
              _round(5, 1500.0, "L", "FAILED TO DISABLE THE DEFUSER"),  # plant deles
              _round(6, 1800.0, "W", "ENEMIES ELIMINATED"),             # sem plant
              _round(7, 2100.0, "L", "YOUR TEAM HAS BEEN ELIMINATED")]  # plant nosso, tela fora da grade
    match = MatchMap(1, rounds, name="Bank")
    for ev in rounds:
        ev.kills = KF.RoundKills()
    rounds[1].kills.died = {"GMZ", "Hotancold", "Spiritz", "Kason"}
    rounds[2].kills.died = {"GMZ", "Hotancold", "Spiritz"}
    records = [_plant(280.0, planter_tile=1), _plant(1480.0, badge=False), _plant(2080.0, planter_tile=None)]
    OBJ.decide([match], records, {0: "Atom", 1: "Hotancold", 2: "Kason"}, KF.NAMES)
    assert [ev.kills.objective for ev in rounds] == [("Hotancold", "plant"), ("Atom", "defuse"), (None, "defuse"),
                                                     (None, "plant"), (), (), (None, "plant")]
    assert "plantou: Hotancold" in rounds[0].kills.text()
    assert "desativou: ? (não deu para saber quem)" in rounds[2].kills.text()


def test_bomb_disarmed_is_our_plant():
    """WON + "BOMB DISARMED": plantamos e o desativador terminou (Shopify 6/4 Bank round 12, o
    único nas lives conferidas). Com a tela de quem plantou, é ele; sem, plant de quem não se sabe.
    "PROTECTED BOMBS" (defesa, acabou o tempo) e "FAILED TO DISARM A BOMB" (ataque sem plant) não."""
    rounds = [_round(1, 300.0, "W", "BOMB DISARMED"),
              _round(2, 600.0, "W", "BOMBOISARMEO"),
              _round(3, 900.0, "W", "PROTECTED BOMBS"),
              _round(4, 1200.0, "L", "FAILED TO DISARM A BOMB"),
              _round(5, 1500.0, "W", "DEFUSER DISARLED")]
    match = MatchMap(1, rounds, name="Bank")
    for ev in rounds:
        ev.kills = KF.RoundKills()
    rounds[4].kills.died = {"GMZ", "Hotancold", "Spiritz", "Kason"}
    OBJ.decide([match], [_plant(280.0, planter_tile=2)], {0: "Atom", 1: "Hotancold", 2: "Kason"}, KF.NAMES)
    assert [ev.kills.objective for ev in rounds] == [("Kason", "plant"), (None, "plant"), (), (), ("Atom", "defuse")]


def test_bomb_disarmed_counts_in_any_reading_of_the_round():
    """As 3 leituras reais do Shopify 6/4 Bank round 12: o motivo mais lido do round (empate, o
    primeiro) é "SCMDEAWE"; o "BOMBDISARMED" de uma das leituras basta."""
    ev = _round(12, 11049.5, "W")
    for t, reason in ((11049.0, ""), (11049.2, "SCMDEAWE"), (11049.5, "BOMBDISARMED")):
        ev.readings.append(Detection(t, Reading(12, "W", 1.0, "WONROUND12", reason_text=reason)))
    assert ev.reason_text == "SCMDEAWE"
    ev.kills = KF.RoundKills()
    OBJ.decide([MatchMap(3, [ev], name="Bank")], [], {}, KF.NAMES)
    assert ev.kills.objective == (None, "plant")


def _stays(t):
    """Vermelho no lugar do tempo sem plant: o quadradinho fica onde estava."""
    return {"t": t, "apoio": 8, "telas": {"0": {"caixa": [294, 16, 36, 22], "quadros": [
        [t - 1.0, [2.41]], [t - 0.5, [2.41]], [t + 1.0, [2.41]], [t + 2.0, [2.41]]]}}}


def test_red_box_before_the_action_does_not_hide_the_plant():
    """Nas lives da grade (SSG 6/16, M80 6/15), quase todo round tem um vermelho no lugar do tempo
    uns 25 s depois do fim do anterior (às vezes 20 e 40 s depois desse), antes de a ação começar,
    e às vezes um no meio da ação sem o quadradinho sumir: o plant do round é o primeiro plant
    nosso depois dos segundos sem kills do kill feed (``KF.QUIET_S``)."""
    rounds = [_round(1, 300.0), _round(2, 600.0), _round(3, 900.0, "L")]
    match = MatchMap(1, rounds, name="Bank")
    for ev in rounds:
        ev.kills = KF.RoundKills()
    lo2, lo3 = 303.0, 603.0                     # fim (último banner) do round anterior
    records = [_stays(lo2 + 25), _stays(lo2 + 45), _stays(lo2 + 150), _plant(lo2 + 250, planter_tile=1),
               _plant(lo3 + 25, planter_tile=2)]  # parece plant, mas na preparação
    OBJ.decide([match], records, {0: "Atom", 1: "Hotancold", 2: "Kason"}, KF.NAMES)
    assert [ev.kills.objective for ev in rounds] == [(), ("Hotancold", "plant"), ()]


def test_the_scoreboard_icon_says_what_happened_and_the_top_bar_says_who():
    """O ícone do round na linha do tempo do placar (``cause.our_objective``) manda no que
    aconteceu: mira, ampulheta ou plant deles = ninguém, mesmo com um "plant nosso" visto na
    barra de cima; plant nosso sem nenhum registro com o quadradinho sumindo = o registro mais
    forte da ação diz quem (o único vivo) ou sai "?"; desativação nossa mesmo sem o motivo lido
    nem o aparelho visto. Sem o ícone, vale só a barra de cima, como antes."""
    owners = {0: "Atom", 1: "Hotancold", 2: "Kason"}

    def decided(cause, side, records, result="W", died=()):
        rounds = [_round(1, 300.0), _round(2, 600.0, result)]
        for ev in rounds:
            ev.kills = KF.RoundKills()
        rounds[1].cause, rounds[1].side = cause, side
        rounds[1].kills.died = set(died)
        rounds[1].kills.events = [KF.FeedEvent(400.0, "morte", w, 1, 1) for w in died]
        OBJ.decide([MatchMap(1, rounds, name="Bank")], list(records), owners, KF.NAMES)
        return rounds[1].kills.objective

    ours_seen = [_plant(550.0, planter_tile=1)]
    assert decided(None, None, ours_seen) == ("Hotancold", "plant")              # só a barra de cima
    assert decided("objetivo", "ATK", ours_seen) == ("Hotancold", "plant")
    assert decided("objetivo", "ATK", ours_seen, result="L") == ("Hotancold", "plant")   # eles desativaram
    assert decided("kills", "ATK", ours_seen) == ()                              # a mira: ninguém plantou
    assert decided("tempo", "ATK", ours_seen, result="L") == ()
    assert decided("objetivo", "DEF", ours_seen, result="L") == ()               # o plant foi deles
    assert decided("objetivo", "DEF", ours_seen) == (None, "defuse")             # desativamos (sem saber quem)
    assert decided("objetivo", None, ours_seen) == ("Hotancold", "plant")        # sem o lado: a barra de cima
    # plant nosso pelo ícone, sem quadradinho em nenhuma tela
    blind = [_plant(550.0, badge=False)]
    assert decided(None, None, blind) == ()
    assert decided("objetivo", "ATK", blind) == (None, "plant")
    survivors = [w for w in KF.NAMES if w != "Kason"]
    assert decided("objetivo", "ATK", blind, died=survivors) == ("Kason", "plant")   # o único vivo
    assert decided("objetivo", "ATK", []) == (None, "plant")                     # nenhum registro


JJ_OWNERS = {2: "GMZ", 3: "Hotancold", 4: "Kason", 5: "Atom", 6: "Spiritz"}


def _record(t, support, tiles):
    """Um registro como o do rastreador: tela -> (retângulo, quadradinhos antes, quadradinhos depois),
    6 quadros antes e 6 depois; uma lista só de números vale para os 6 quadros."""
    def frames(dxs, times):
        if dxs and not isinstance(dxs[0], list):
            dxs = [dxs] * len(times)
        return [[tf, list(d)] for tf, d in zip(times, dxs or [[]] * len(times))]

    before, after = [t - 3.0 + 0.5 * i for i in range(6)], [t + 0.5 + 0.5 * i for i in range(6)]
    return {"t": t, "apoio": support, "telas": {
        str(k): {"caixa": box, "quadros": frames(b, before) + frames(a, after)} for k, (box, b, a) in tiles.items()}}


# JJ 12/11 (grade de 5 telas), o que o rastreador gravou nos 3 plants que o analista conferiu
JJ_LABS_R12 = _record(6316.5, 35, {           # o Atom plantou
    2: ([296, 34, 38, 20], [3.75], []), 3: ([292, 0, 42, 23], [3.35], []),
    4: ([292, 0, 44, 23], [4.39, 6.26], [[], [6.22], [4.62], [], [], []]),
    5: ([294, 14, 42, 22], [2.95], []), 6: ([294, 31, 40, 19], [4.95], [])})
JJ_BORDER_R3 = _record(621.0, 33, {           # o Hotancold plantou
    2: ([296, 34, 38, 20], [5.40], []), 3: ([296, 16, 36, 22], [], []),
    4: ([292, 0, 44, 23], [3.57], [[], [], [], [], [4.39], [4.39]]),
    5: ([293, 14, 45, 23], [3.72], []), 6: ([294, 31, 40, 19], [[], [], [], [4.00], [4.00], [4.00]], [])})
JJ_LAIR_R9 = _record(9257.5, 33, {            # a tela do Hotancold com o quadradinho no ícone dele
    2: ([296, 33, 38, 21], [4.33], []), 3: ([292, 0, 42, 23], [2.57], []),
    4: ([292, 0, 44, 24], [[], [], [3.42], [3.42], [3.42], [3.42]], []),
    5: ([292, 14, 44, 23], [[], [], [], [5.30], [5.30], [5.30]], []), 6: ([294, 30, 40, 20], [], [])})


# o mesmo Labs round 12 com a tela do Hotancold a 3,05: perto demais da do Atom (menos de
# ``TIE_DX``) para o quadradinho mais perto do tempo decidir (``objective._closest``)
JJ_LABS_R12_NEAR = {**JJ_LABS_R12, "telas": {**JJ_LABS_R12["telas"], "3": {
    **JJ_LABS_R12["telas"]["3"],
    "quadros": [[tf, [3.05] if dxs else []] for tf, dxs in JJ_LABS_R12["telas"]["3"]["quadros"]]}}}


def test_a_dead_player_did_not_plant():
    """JJ 12/11 Labs round 12: a tela do Atom (2,95) e a do Hotancold (3,35, o ícone do vizinho
    dele, ainda dentro de ``OWNER_DX``) empatam no número de quadros. O Hotancold tinha morrido 39 s
    antes do plant: foi o Atom. Sem saber das mortes, também: a tela do Atom é a do quadradinho
    mais perto do tempo; com as duas perto demais uma da outra, só a morte decide."""
    assert OBJ.ours(JJ_LABS_R12) and OBJ.planter_tile(JJ_LABS_R12) is None
    assert OBJ.planter(JJ_LABS_R12, JJ_OWNERS, set(), KF.NAMES) == "Atom"
    assert OBJ.planter(JJ_LABS_R12_NEAR, JJ_OWNERS, set(), KF.NAMES) is None
    assert OBJ.planter(JJ_LABS_R12_NEAR, JJ_OWNERS, {"GMZ", "Hotancold", "Kason"}, KF.NAMES) == "Atom"
    assert OBJ.planter(JJ_LABS_R12, JJ_OWNERS, {"GMZ", "Hotancold", "Kason"}, KF.NAMES) == "Atom"
    # só a tela de um morto aponta para o dono: não dá para saber (não vai por eliminação)
    assert OBJ.planter(JJ_LABS_R12, JJ_OWNERS, {"Atom", "Hotancold"}, KF.NAMES) is None


def test_two_alive_screens_pointing_to_the_owner_icon_go_to_the_closest_to_the_timer():
    """JJ 12/11 Labs round 12 com o Atom e o Hotancold vivos e sem o lugar aprendido: as duas telas
    apontam para o ícone do dono. A tela com um quadro a mais não é a de quem plantou (o nome não
    muda quando uma delas perde um quadro do quadradinho): vale a do quadradinho mais perto do
    tempo (Atom 2,95; Hotancold 3,35, o ícone do vizinho). Perto demais uma da outra: sem nome."""
    for case in (JJ_LABS_R12, JJ_LABS_R12_NEAR):
        for tile in ("5", "3"):
            rec = json.loads(json.dumps(case))
            rec["telas"][tile]["quadros"][0][1] = []
            assert OBJ.planter(rec, JJ_OWNERS, {"GMZ", "Kason"}, KF.NAMES) == (
                "Atom" if case is JJ_LABS_R12 else None)
            assert OBJ.planter(rec, JJ_OWNERS, {"GMZ", "Hotancold", "Kason"}, KF.NAMES) == "Atom"


def test_owner_icon_place_is_learned_from_the_other_plants_of_the_live():
    """Na tela do Hotancold o ícone dele fica a 2,57 (JJ 12/11 Lair round 9, SSG 6/16) e o do
    vizinho a 3,35: com o lugar aprendido num plant dele, o 3,35 do Labs round 12 não é ele,
    mesmo sem saber que ele tinha morrido."""
    own = OBJ.owner_positions([JJ_LABS_R12, JJ_LAIR_R9])
    assert own[3] == [([292, 0, 42, 23], 2.57)] and own[5] == [([294, 14, 42, 22], 2.95)]
    assert OBJ.planter(JJ_LABS_R12, JJ_OWNERS, set(), KF.NAMES, own) == "Atom"
    assert OBJ.planter(JJ_LAIR_R9, JJ_OWNERS, set(), KF.NAMES, own) == "Hotancold"
    # o placar de 2 dígitos empurra os ícones ~0,5: ainda é o ícone do dono
    pushed = _record(100.0, 33, {3: ([292, 0, 42, 23], [3.07], []), 5: ([294, 14, 42, 22], [4.2], [])})
    assert OBJ.planter(pushed, JJ_OWNERS, set(), KF.NAMES, own) == "Hotancold"
    # o lugar só vale para o mesmo lugar do retângulo na tela (outra barra, outra medida)
    other_bar = _record(100.0, 33, {3: ([296, 16, 36, 22], [3.35], [])})
    assert OBJ.planter(other_bar, JJ_OWNERS, set(), KF.NAMES, own) == "Hotancold"
    # registro que não é plant nosso não ensina nada
    assert OBJ.owner_positions([_stays(50.0)]) == {}


def test_planter_by_elimination_when_his_screen_shows_no_badge():
    """JJ 12/11 Border round 3: a tela do Hotancold só mostrou o retângulo depois das outras e o
    quadradinho dela foi procurado no lugar errado (nenhum achado). As outras 4 telas mostram o
    quadradinho no ícone de outro jogador, sumindo no plant: quem plantou foi o dono da que sobra."""
    alive = {"Atom"}                                  # o Atom morreu 5 s antes do plant
    assert OBJ.ours(JJ_BORDER_R3) and OBJ.planter_tile(JJ_BORDER_R3) is None
    assert OBJ.planter(JJ_BORDER_R3, JJ_OWNERS, alive, KF.NAMES) == "Hotancold"
    assert OBJ.planter(JJ_BORDER_R3, JJ_OWNERS, {"Hotancold"}, KF.NAMES) is None      # ele já tinha morrido
    # sem o dono de alguma tela, ou com duas telas sem quadradinho, não dá para eliminar
    assert OBJ.planter(JJ_BORDER_R3, {t: w for t, w in JJ_OWNERS.items() if t != 6}, alive, KF.NAMES) is None
    two = {**JJ_BORDER_R3, "telas": {**JJ_BORDER_R3["telas"], "6": JJ_BORDER_R3["telas"]["3"]}}
    assert OBJ.planter(two, JJ_OWNERS, alive, KF.NAMES) is None
    # tela com poucos quadros antes do plant não é "sem quadradinho"
    few = dict(JJ_BORDER_R3["telas"]["3"], quadros=JJ_BORDER_R3["telas"]["3"]["quadros"][4:])
    assert OBJ.planter({**JJ_BORDER_R3, "telas": {**JJ_BORDER_R3["telas"], "3": few}}, JJ_OWNERS, alive, KF.NAMES) is None
    # numa das 4 o quadradinho não some: não vale, se o dono dela está vivo (a tela de quem já morreu
    # assiste outro e mostra qualquer coisa: não conta)
    stays = dict(JJ_BORDER_R3["telas"]["5"])
    stays["quadros"] = [[tf, [3.72]] for tf, _ in stays["quadros"]]
    stays = {**JJ_BORDER_R3, "telas": {**JJ_BORDER_R3["telas"], "5": stays}}
    assert OBJ.planter(stays, JJ_OWNERS, set(), KF.NAMES) is None
    assert OBJ.planter(stays, JJ_OWNERS, alive, KF.NAMES) == "Hotancold"


def test_the_only_one_alive_planted():
    """M80 6/15 Consulate round 8: plant nosso com o quadradinho só na tela do GMZ (4,60, o ícone
    de outro), e só o Kason vivo no kill feed: foi ele. Com 2 vivos não dá para saber; e se a
    eliminação pelas telas diz outro nome, também não."""
    rec = _record(1831.5, 25, {1: ([296, 21, 34, 21], [], []), 2: ([294, 34, 40, 20], [4.60], []),
                               3: ([294, 16, 36, 22], [], []), 4: ([294, 26, 36, 20], [], []),
                               5: ([294, 30, 39, 20], [], [])})
    owners = {1: "Atom", 2: "GMZ", 3: "Hotancold", 4: "Kason", 5: "Spiritz"}
    assert OBJ.ours(rec)
    assert OBJ.planter(rec, owners, {"Atom", "GMZ", "Hotancold", "Spiritz"}, KF.NAMES) == "Kason"
    assert OBJ.planter(rec, owners, {"Atom", "GMZ", "Hotancold"}, KF.NAMES) is None
    assert OBJ.planter(JJ_BORDER_R3, JJ_OWNERS, {"Atom", "GMZ", "Hotancold", "Spiritz"}, KF.NAMES) is None


def test_decide_uses_the_deaths_of_the_kill_feed_at_the_plant():
    """Só conta a morte de pelo menos ``DEAD_BEFORE_S`` antes do plant (quem plantou pode morrer
    logo depois, e as transmissões não chegam juntas). Com as telas do Atom e do Hotancold perto
    demais para o lugar do quadradinho decidir (``JJ_LABS_R12_NEAR``)."""
    def decided(deaths):
        rounds = [_round(11, 6066.0), _round(12, 6323.5)]
        for ev in rounds:
            ev.kills = KF.RoundKills()
        rounds[1].kills.events = [KF.FeedEvent(t, "morte", who, 1, 2) for t, who in deaths]
        rounds[1].kills.died = {who for _, who in deaths}
        OBJ.decide([MatchMap(2, rounds, name="Nighthaven Labs")], [JJ_LABS_R12_NEAR], JJ_OWNERS, KF.NAMES)
        return rounds[1].kills.objective

    assert decided([(6247.5, "Kason"), (6272.5, "GMZ"), (6277.5, "Hotancold")]) == ("Atom", "plant")   # as do vídeo
    assert decided([(6316.0, "Hotancold")]) == (None, "plant")       # meio segundo antes: não dá para dizer
    assert decided([(6320.0, "Hotancold")]) == (None, "plant")       # morreu depois do plant
    assert decided([(6277.5, "Atom"), (6277.5, "Hotancold")]) == (None, "plant")


# Plants nossos das lives de treino em grade que saíam "?" e o analista preencheu (16/12): o que o
# rastreador gravou (tela -> retângulo, quadradinhos nos 6 quadros antes e nos 6 depois do plant)
TEAM = {"Atom", "GMZ", "Hotancold", "Kason", "Spiritz"}
M80_LABS_R2 = _record(7195.5, 15, {           # M80 6/21 Labs round 2: o Spiritz plantou (GMZ e Kason mortos)
    1: ([296, 14, 38, 22], [3.23], []), 2: ([294, 34, 40, 20], [5.40], []),
    3: ([294, 0, 40, 23], [4.87], [[6.33], [], [], [], [], []]), 4: ([292, 0, 44, 23], [5.17], []),
    5: ([294, 31, 40, 20], [[3.0], [3.0], [3.0], [3.0], [], []], [])})
M80_OWNERS = {1: "Atom", 2: "GMZ", 3: "Hotancold", 4: "Kason", 5: "Spiritz"}
CAG_BORDER_R1 = _record(3421.5, 34, {         # CAG 28/06 Border round 1: o Hotancold plantou (GMZ morto)
    0: ([296, 14, 38, 22], [3.23], []), 1: ([294, 32, 40, 20], [[4.55], [4.6], [4.55], [4.55], [4.55], [4.55]], []),
    2: ([294, 0, 40, 23], [[2.57], [2.57], [2.57], [2.61], [2.61], [2.61]], []),
    3: ([294, 31, 44, 19], [[4.11], [4.11], [4.11], [4.16], [4.16], [4.16]], []), 5: ([296, 26, 36, 20], [], [])})
CAG_LAIR_R7 = _record(1764.0, 12, {           # CAG 28/06 Lair round 7: o Kason plantou (Atom e Kason vivos)
    0: ([296, 15, 38, 21], [4.90], []), 1: ([296, 32, 37, 20], [[4.62], [4.58], [4.58], [4.58], [4.58], [4.58]], []),
    2: ([294, 0, 40, 23], [4.87], []), 3: ([294, 31, 41, 19], [], []), 5: ([296, 26, 36, 21], [], [])})
CAG_OWNERS = {0: "Atom", 1: "GMZ", 2: "Hotancold", 3: "Spiritz", 5: "Kason"}
WC_KAFE_R2 = _record(604.5, 31, {             # WC 6/14 Kafe round 2: o Hotancold plantou (Atom e Kason mortos)
    3: ([296, 26, 36, 20], [], []), 4: ([298, 19, 34, 21], [], []), 5: ([294, 34, 40, 19], [5.68], []),
    6: ([294, 30, 40, 20], [[3.85], [3.85], [3.85], [3.85], [], []], []), 7: ([296, 17, 36, 21], [], [])})
WC_OWNERS = {3: "Kason", 4: "Atom", 5: "GMZ", 6: "Spiritz", 7: "Hotancold"}
FIVE_F_BANK_R8 = _record(8752.0, 32, {        # 5F 6/3 Bank round 8: o Kason plantou (Atom e Kason vivos)
    0: ([294, 14, 42, 22], [4.73], []), 1: ([294, 34, 42, 20], [5.45], []), 2: ([294, 0, 40, 23], [4.09], []),
    3: ([294, 26, 36, 20], [[], [5.25], [], [], [], []], []), 4: ([294, 30, 43, 20], [], [])})
FIVE_F_OWNERS = {0: "Atom", 1: "GMZ", 2: "Hotancold", 3: "Kason", 4: "Spiritz"}


def test_two_alive_screens_pointing_the_one_closer_to_the_timer_planted():
    """M80 6/21 Labs round 2: a tela do Spiritz (3,00, 4 quadros) e a do Atom (3,23, 6 quadros) apontam
    para o ícone do dono; foi o Spiritz (a do Atom mostra o ícone do vizinho, e contar quadros
    erraria). CAG 28/06 Border round 1: Hotancold 2,61 e Atom 3,23, 6 quadros cada; foi o Hotancold."""
    assert OBJ.ours(M80_LABS_R2) and OBJ.planter_tile(M80_LABS_R2) == 1     # a do Atom tem mais quadros
    assert OBJ.planter(M80_LABS_R2, M80_OWNERS, {"GMZ", "Kason"}, KF.NAMES) == "Spiritz"
    assert OBJ.ours(CAG_BORDER_R1) and OBJ.planter_tile(CAG_BORDER_R1) is None
    assert OBJ.planter(CAG_BORDER_R1, CAG_OWNERS, {"GMZ"}, KF.NAMES) == "Hotancold"
    # o lugar aprendido na live não muda nada (o ícone do Atom na tela dele fica a 3,23)
    own = {0: [([296, 14, 38, 22], 3.23)], 2: [([294, 0, 40, 23], 2.61)], 3: [([294, 30, 40, 21], 2.81)]}
    assert OBJ.planter(CAG_BORDER_R1, CAG_OWNERS, {"GMZ"}, KF.NAMES, own) == "Hotancold"
    # o Spiritz já tinha morrido: sobra a tela do Atom
    assert OBJ.planter(M80_LABS_R2, M80_OWNERS, {"GMZ", "Kason", "Spiritz"}, KF.NAMES) == "Atom"


def test_planter_by_elimination_among_the_alive():
    """A tela de quem plantou nunca mostra o quadradinho no ícone de outro sumindo no plant; em
    branco ela fica também quando a barra de cima está na geometria menor (o quadradinho quase
    nunca é achado). Entre os vivos, todos menos um com o quadradinho em outro ícone: plantou o
    que sobra. As telas dos mortos (assistindo outro) não contam. CAG 28/06 Lair round 7 (vivos
    Atom e Kason: o Kason), WC 6/14 Kafe round 2 (vivos GMZ, Spiritz e Hotancold: o Hotancold) e
    5F 6/3 Bank round 8 (vivos Atom e Kason: o Kason, com 1 quadro solto na tela dele)."""
    for rec, owners, dead, who in ((CAG_LAIR_R7, CAG_OWNERS, {"GMZ", "Hotancold", "Spiritz"}, "Kason"),
                                   (WC_KAFE_R2, WC_OWNERS, {"Atom", "Kason"}, "Hotancold"),
                                   (FIVE_F_BANK_R8, FIVE_F_OWNERS, {"GMZ", "Hotancold", "Spiritz"}, "Kason")):
        assert OBJ.ours(rec) and OBJ.planter_tile(rec) is None
        assert OBJ.planter(rec, owners, dead, KF.NAMES) == who
        # sem as mortes: sobram vivos demais sem o quadradinho em outro ícone
        assert OBJ.planter(rec, owners, set(), KF.NAMES) is None
        # sem a tela de quem plantou (ela piscou ou sumiu da grade, SSG 7/31 Bank round 7): os outros
        # vivos foram tirados pela tela deles, então foi ele
        unknown = {t: w for t, w in owners.items() if w != who}
        assert OBJ.planter(rec, unknown, dead, KF.NAMES) == who
        # ... mas com mais um vivo sem tela, sobram 2: não dá para saber
        other = next(w for w in KF.NAMES if w not in dead and w != who)
        assert OBJ.planter(rec, {t: w for t, w in unknown.items() if w != other}, dead, KF.NAMES) is None
    # dois vivos com a tela em branco (o Kason vivo no WC Kafe round 2): não dá para saber
    assert OBJ.planter(WC_KAFE_R2, WC_OWNERS, {"Atom"}, KF.NAMES) is None
    # o quadradinho no ícone de outro que não some (na tela do Atom, vivo): não elimina ninguém
    stays = {**CAG_LAIR_R7, "telas": {**CAG_LAIR_R7["telas"], "0": {
        **CAG_LAIR_R7["telas"]["0"], "quadros": [[tf, [4.90]] for tf, _ in CAG_LAIR_R7["telas"]["0"]["quadros"]]}}}
    assert OBJ.planter(stays, CAG_OWNERS, {"GMZ", "Hotancold", "Spiritz"}, KF.NAMES) is None
    # a tela de quem sobra com poucos quadros antes do plant: não vale
    few = {**CAG_LAIR_R7, "telas": {**CAG_LAIR_R7["telas"], "5": {
        **CAG_LAIR_R7["telas"]["5"], "quadros": CAG_LAIR_R7["telas"]["5"]["quadros"][3:]}}}
    assert OBJ.planter(few, CAG_OWNERS, {"GMZ", "Hotancold", "Spiritz"}, KF.NAMES) is None
    # time sem os 5 nomes: não elimina
    assert OBJ.planter(CAG_LAIR_R7, CAG_OWNERS, {"GMZ", "Hotancold", "Spiritz"}, ("Atom", "Kason")) is None
    # o Kason lido morrendo 2 vezes antes do plant (uma das mortes era de outro, com o nome mal
    # lido): na eliminação entre os vivos ele continua vivo, e a morte mal lida não tira quem
    # plantou dos vivos (sem isso, sobraria só o Atom, com o quadradinho em outro ícone: nada)
    gone = {"GMZ", "Hotancold", "Spiritz", "Kason"}
    assert OBJ.planter(CAG_LAIR_R7, CAG_OWNERS, gone, KF.NAMES) is None
    assert OBJ.planter(CAG_LAIR_R7, CAG_OWNERS, gone, KF.NAMES, None, {"Kason"}) == "Kason"


def test_two_alive_screens_too_close_to_each_other_give_no_name():
    """``TIE_DX``: as telas do vizinho ficaram a até 0,14 uma da outra e a de quem plantou a pelo
    menos 0,21 da seguinte. JJ 12/11 Labs round 12 com a tela do Hotancold a exatamente ``TIE_DX``
    da do Atom (2,95): sem nome (a conta com vírgula flutuante não pode decidir), nem a 0,17
    (pouco acima do 0,14 visto entre as do vizinho); 0,18 já decide."""
    def at(dx):
        tile = JJ_LABS_R12["telas"]["3"]
        return {**JJ_LABS_R12, "telas": {**JJ_LABS_R12["telas"], "3": {
            **tile, "quadros": [[tf, [dx] if dxs else []] for tf, dxs in tile["quadros"]]}}}
    assert OBJ.planter(at(2.95 + OBJ.TIE_DX), JJ_OWNERS, set(), KF.NAMES) is None
    assert OBJ.planter(at(3.10), JJ_OWNERS, set(), KF.NAMES) is None       # 0,15
    assert OBJ.planter(at(3.12), JJ_OWNERS, set(), KF.NAMES) is None       # 0,17 (com 0,15 de margem, valia)
    assert OBJ.planter(at(3.13), JJ_OWNERS, set(), KF.NAMES) == "Atom"


def _their_plant(t, support=33):
    return _record(t, support, {k: ([292, 0, 40, 22], [], []) for k in range(5)})


def test_won_round_after_their_plant_with_the_device_seen_is_our_defuse():
    """Round ganho sem o motivo lido no banner, depois do plant deles (o retângulo em todas as
    telas, sem quadradinho nosso) e com o aparelho de desativar em alguma tela: desativamos
    (depois do plant a defesa só ganha desativando). SSG 6/16 Labs round 6; nos trechos CAG 28/06
    round 5 e M80 23/06 round 3, conferidos, o motivo também não foi lido."""
    owners = {0: "Atom", 1: "GMZ", 2: "Hotancold", 3: "Kason", 4: "Spiritz"}
    device = [[590.0 + 0.5 * i, 0, 0.9] for i in range(8)]

    def decided(result="W", reason="", records=(_their_plant(570.0),), devices=device, died=("GMZ", "Hotancold")):
        rounds = [_round(1, 300.0), _round(2, 600.0, result, reason)]
        for ev in rounds:
            ev.kills = KF.RoundKills()
        rounds[1].kills.died = set(died)
        OBJ.decide([MatchMap(1, rounds, name="Bank")], list(records), owners, KF.NAMES, devices)
        return rounds[1].kills.objective

    assert decided() == ("Atom", "defuse")                           # o aparelho na tela do Atom, vivo
    assert decided(died=("GMZ", "Hotancold", "Spiritz", "Kason")) == ("Atom", "defuse")
    assert decided(died=("Atom", "GMZ", "Hotancold")) == (None, "defuse")   # só na tela de um morto: "?"
    assert decided(devices=[]) == () and decided(devices=None) == ()        # sem o aparelho, não inventa
    assert decided(devices=[[590.0, 0, 0.9]]) == ()                          # um quadro só
    assert decided(devices=[[400.0 + 0.5 * i, 0, 0.9] for i in range(8)]) == ()   # o aparelho antes do plant
    assert decided(result="L") == ()                                         # perdemos: eles ganharam com o plant
    assert decided(reason="ENEMIES ELIMINATED") == ()                        # motivo lido e não é desativação
    assert decided(records=[_their_plant(570.0, support=12)]) == ()          # vermelho fraco: não é plant
    assert decided(records=[_their_plant(596.0)]) == ()                      # sem tempo de desativar
    assert decided(records=[_their_plant(330.0)]) == ()                      # na escolha de operador
    ours_not_seen = _record(570.0, 33, {0: ([292, 0, 40, 22], [3.7], [3.7]), 1: ([292, 0, 40, 22], [], [])})
    assert decided(records=[ours_not_seen]) == ()                            # o quadradinho nosso está lá: atacamos


def test_won_round_after_their_plant_with_the_yellow_defuse_prompt_is_our_defuse():
    """WC 5/22 Clubhouse round 1: plant deles em 274,5, ganhamos em 310,5 (8 s depois da última kill) sem o motivo no
    banner nem o ícone do placar. O aparelho ficou de 0,52 a 0,61 nas telas dos mortos, abaixo de ``DEVICE_MIN``, mas o
    aviso amarelo de desativar estava na tela do Kason, o único vivo, até o banner."""
    owners = {7: "Atom", 2: "GMZ", 3: "Hotancold", 4: "Kason", 5: "Spiritz"}
    weak = [[307.5 + 0.5 * i, k, 0.57] for i in range(6) for k in (2, 3, 5, 7)]
    prompt = [[307.5 + 0.5 * i, 4, 36, 2, 0.5, 0.666] for i in range(6)]

    def decided(prompts=prompt, result="W", reason="", records=(_their_plant(274.5),), devices=weak):
        rounds = [_round(1, 310.5, result, reason)]
        rounds[0].kills = KF.RoundKills()
        rounds[0].kills.died = {"Atom", "GMZ", "Hotancold", "Spiritz"}
        OBJ.decide([MatchMap(1, rounds, name="Clubhouse")], list(records), owners, KF.NAMES, devices, prompts=prompts)
        return rounds[0].kills.objective

    assert decided() == ("Kason", "defuse")
    assert decided(None) == () and decided([]) == () and decided(prompt[:1]) == ()          # sem o aviso, ou 1 quadro
    assert decided([[t - 12, *rest] for t, *rest in prompt]) == ()                          # a tentativa largada antes
    assert decided([[t, k, n, 3, x, y] for t, k, n, _, x, y in prompt]) == ()               # o aviso de plantar
    assert decided(prompt + [[t, 5, *rest] for t, _, *rest in prompt]) == ()                # em duas telas
    assert decided([[t, k, 10 ** -3, *rest] for t, k, _, *rest in prompt]) == ()            # o amarelo fraco
    assert decided(records=[]) == () and decided(records=[_their_plant(306.0)]) == ()       # sem plant, sem tempo
    assert decided(result="L") == () and decided(reason="ENEMIES ELIMINATED") == ()


def test_a_blurred_reason_counts_as_not_read():
    """Os motivos lidos de verdade nas lives de treino: o borrado que não parece nenhum motivo conhecido não diz nada; o
    que ainda parece eliminação, tempo ou plant nosso diz outra coisa que não a desativação."""
    for text in ("UERUSER OISARL", "UEPUSER CISAELED", "DEFUSERRISADLR", "TEFUSERUISABLED", "DEFUSER DISARLED", "RAH", "", None):
        assert not OBJ.other_reason(text), text
    for text in ("ENEMESELIAINATED", "ELIMINATERENEM", "NEESLLIMRA", "PROTE", "PROTECTED BOMBS", "BOMBDISARMED", "BOMBOISARMEO",
                 "FAILED TO DISARM A BOMB", "FAILED TO DISABLE THE DEFUSER", "FAILED TO PROTECT THE DEFUSER",
                 "YOUR TEAM HAS BEEN ELIMINATED"):
        assert OBJ.other_reason(text), text


def test_won_round_after_their_plant_with_a_blurred_reason_is_our_defuse():
    """Packer 8/19 Chalet round 6: o "DEFUSER DISABLED" do banner saiu "UERUSER OISARL" e o ícone do placar não foi lido.
    Com o plant deles e o aparelho na tela até o banner, desativamos, como no motivo sem nenhum texto; o que o placar ou o
    banner dizem com clareza continua mandando."""
    owners = {0: "Atom", 1: "GMZ", 2: "Hotancold", 3: "Kason", 4: "Spiritz"}
    device = [[593.5 + 0.5 * i, k, 0.75] for i in range(14) for k in range(5)]
    others = ("GMZ", "Hotancold", "Kason", "Spiritz")

    def decided(*reasons, result="W", records=(_their_plant(562.5),), devices=device, died=others, cause=None, side="DEF",
                prompts=None):
        rounds = [_round(1, 300.0), _round(2, 600.0, result)]
        for k, reason in enumerate(reasons or ("UERUSER OISARL",)):
            rounds[1].readings.append(Detection(600.0 + 0.2 * k, Reading(2, result, 1.0, "WON ROUND 2", reason_text=reason)))
        for ev in rounds:
            ev.kills = KF.RoundKills()
        rounds[1].kills.died = set(died)
        rounds[1].cause, rounds[1].side = cause, side
        OBJ.decide([MatchMap(1, rounds, name="Chalet")], list(records), owners, KF.NAMES, devices, prompts=prompts)
        return rounds[1].kills.objective

    assert decided() == ("Atom", "defuse")                                   # o único vivo
    assert decided(side=None) == ("Atom", "defuse")
    assert decided(died=("GMZ", "Hotancold", "Kason")) == (None, "defuse")   # 2 vivos com o aparelho igual: "?"
    prompt = [[594.0 + 0.5 * i, 0, 31, 2, 0.5, 0.666] for i in range(12)]
    assert decided(devices=[], prompts=prompt) == ("Atom", "defuse")         # só o aviso amarelo, como no motivo vazio
    # a desativação começada e largada: não vai até o fim do round
    gave_up = [[t - 25, *rest] for t, *rest in device]
    assert decided(devices=gave_up) == () and decided(result="L", devices=gave_up) == ()
    assert decided(result="L") == ()                                         # parou no fim e a bomba explodiu
    assert decided(devices=[]) == () and decided(devices=None) == ()         # sem o aparelho nem o aviso
    # ganho por eliminação ou no tempo: ninguém plantou antes
    assert decided(records=()) == () and decided(records=[_their_plant(596.0)]) == ()
    assert decided(cause="kills") == () and decided(cause="tempo") == ()     # o ícone lido manda
    for said in ("ENEMESELIAINATED", "PROTECTED BOMBS", "PROTE"):            # e o motivo que dá para ler também
        assert decided(said) == () and decided("UERUSER OISARL", "UERUSER OISARL", said) == ()
    assert decided(side="ATK") == ()                                         # atacando, ninguém nosso desativa


DEVICE = Path(__file__).parent / "data" / "objetivo_desarme.npz"
# Telas (em cinza, já reduzidas para 312x175) dos trechos que o analista baixou, com o desativador
# plantado: "com_" mostra o aparelho de desativar (de quem desativa, ou de quem assiste quem
# desativa); "sem_" não. O molde saiu da tela do Atom no CAG 28/06; C9 29/06 e M80 23/06 são
# de outras pessoas, em outras salas e cores de time. sem_dz, sem_cag_1 e sem_cag_4 são as
# telas sem o aparelho mais parecidas com ele (0,55-0,59); sem_cag_kason é o Kason vivo dando
# cobertura enquanto o Atom desativava.


def _device_tiles() -> dict[str, np.ndarray]:
    z = np.load(DEVICE)
    return {k: cv2.cvtColor(cv2.imdecode(z[k], cv2.IMREAD_GRAYSCALE), cv2.COLOR_GRAY2BGR) for k in z.files}


def test_device_in_hand_is_recognized():
    tiles = _device_tiles()
    assert len(tiles) == 12
    for name, tile in tiles.items():
        score = OBJ.device_score(tile)
        assert (score >= OBJ.DEVICE_MIN) == name.startswith("com_"), (name, score)
    # a tela pode vir maior (626x352 na grade de 5): a nota quase não muda
    big = cv2.resize(tiles["com_c9_atom"], (626, 352))
    assert OBJ.device_score(big) >= OBJ.DEVICE_MIN


def test_tracker_looks_for_the_device_only_while_defending_a_plant(monkeypatch):
    """O aparelho só é procurado nas telas com o desativador plantado, e não depois de um plant
    nosso (no ataque ninguém nosso desativa)."""
    looked = []
    monkeypatch.setattr(OBJ, "device_score", lambda tile: looked.append(tile.shape) or 0.9)
    tracker = OBJ.ObjectiveTracker()
    before, after = _tiles("c9_6_29_r4", "antes"), _tiles("c9_6_29_r4", "depois")
    for i in range(-6, 7):                       # plant deles: o aparelho é procurado
        t = 100.0 + 0.5 * i
        for k, tile in enumerate(before if t < 100.0 else after):
            tracker.tile(k, t, tile)
        tracker.end_frame(t)
    tracker.end_segment()
    assert len(looked) == len(tracker.devices) > 0 and all(t >= 100.0 for t, _, _ in tracker.devices)
    assert 2 not in {k for _, k, _ in tracker.devices}       # tela preta: sem o retângulo, nem procura
    json.dumps(tracker.devices)
    looked.clear()
    tracker = OBJ.ObjectiveTracker()
    before, after = _tiles("sr_6_22_r4", "antes"), _tiles("sr_6_22_r4", "depois")
    for i in range(-6, 21):                      # plant nosso: só nos 3 s em que ainda não se sabe
        t = 100.0 + 0.5 * i
        for k, tile in enumerate(before if t < 100.0 else after):
            tracker.tile(k, t, tile)
        tracker.end_frame(t)
    assert tracker.attacking and tracker.devices and max(t for t, _, _ in tracker.devices) <= 100.0 + OBJ.LOOK_S


def test_defuse_with_two_alive_goes_to_the_one_holding_the_device():
    """CAG 28/06 round 5: o Atom desativou com o Kason vivo. A tela do Atom mostra o aparelho; a
    do Hotancold (morto, assistindo o Atom) também, mas morto não conta."""
    owners = {0: "Atom", 1: "GMZ", 2: "Hotancold", 3: "Kason", 4: "Spiritz"}

    def defused(devices, died=("GMZ", "Hotancold", "Spiritz")):
        ev = _round(5, 600.0, "W", "DEFUSER DISABLED")
        ev.kills = KF.RoundKills(died=set(died))
        OBJ.decide([MatchMap(1, [ev])], [], owners, KF.NAMES, devices)
        return ev.kills.objective

    atom = [[590.0 + 0.5 * i, 0, 0.93] for i in range(13)]
    hot = [[596.0 + 0.5 * i, 2, 0.89] for i in range(3)]
    assert defused(atom + hot + [[595.0, 3, 0.66], [596.0, 3, 0.55]]) == ("Atom", "defuse")
    assert defused(hot) == (None, "defuse")                                # só a tela de um morto
    assert defused([[590.0 + 0.5 * i, 3, 0.8] for i in range(13)] + atom) == (None, "defuse")   # empate
    assert defused([[590.0, 0, 0.93]]) == (None, "defuse")                 # um quadro só
    assert defused([[590.0 + 0.5 * i, 0, 0.6] for i in range(13)]) == (None, "defuse")   # nota baixa
    assert defused([[300.0 + 0.5 * i, 0, 0.93] for i in range(13)]) == (None, "defuse")  # round antes
    assert defused(None) == (None, "defuse")                               # leitura de antes da 0.17.1
    assert defused([], died=("GMZ", "Hotancold", "Spiritz", "Kason")) == ("Atom", "defuse")  # um vivo só


def test_defuse_with_two_alive_goes_to_the_one_the_dead_are_watching():
    """SSG 6/16 Labs round 6 (conferido pelo analista: o Spiritz desativou, com o GMZ vivo): a tela
    do Spiritz mostrou o aparelho abaixo do limite (0,55 a 0,63) nos 12 quadros do fim, e as do
    Hotancold e do Kason, mortos e assistindo o Spiritz, acima dele nos mesmos segundos. Vale só
    com esses quadros fortes dos mortos junto, um só vivo com o aparelho e a tela de todos os
    vivos conhecida."""
    owners = {0: "Atom", 1: "GMZ", 2: "Hotancold", 3: "Kason", 4: "Spiritz"}

    def defused(devices, owners=owners, died=("Atom", "Hotancold", "Kason")):
        ev = _round(6, 600.0, "W", "DEFUSER DISABLED")
        ev.kills = KF.RoundKills(died=set(died))
        OBJ.decide([MatchMap(1, [ev])], [], owners, KF.NAMES, devices)
        return ev.kills.objective

    spiritz = [[592.0 + 0.5 * i, 4, 0.60] for i in range(12)]
    dead = [[595.5, 2, 0.66], [596.0, 2, 0.65], [593.0, 3, 0.66], [596.0, 3, 0.67], [596.5, 3, 0.69]]
    assert defused(spiritz + dead) == ("Spiritz", "defuse")
    assert defused(spiritz) == (None, "defuse")                        # ninguém assistindo: nota baixa não basta
    # os mortos também fracos: o único vivo com o aparelho, com os mortos vendo junto (``_weak_defuser``)
    assert defused(spiritz + [[t, k, 0.60] for t, k, _ in dead]) == ("Spiritz", "defuse")
    assert defused(spiritz + [[595.5, 2, 0.60]]) == (None, "defuse")  # um quadro fraco só, dos mortos
    assert defused(spiritz + dead[:1]) == (None, "defuse")             # um quadro forte só
    assert defused(spiritz[:5] + dead[2:3] + [[593.5, 3, 0.7]]) == (None, "defuse")    # 5 quadros dele: pouco
    gmz = [[595.0, 1, 0.55], [595.5, 1, 0.58]]
    assert defused(spiritz + dead + gmz) == (None, "defuse")           # dois vivos com o aparelho
    assert defused(spiritz + dead + [[595.0, 7, 0.6], [595.5, 7, 0.6]]) == (None, "defuse")   # tela sem dono
    unknown = {k: w for k, w in owners.items() if w != "GMZ"}
    assert defused(spiritz + dead, owners=unknown) == (None, "defuse")  # a tela do GMZ (vivo) não é conhecida
    late = [[t - 20.0, k, s] for t, k, s in spiritz]
    assert defused(late + dead) == (None, "defuse")                    # o aparelho dele noutra hora
    # tentativa largada antes da desativação de verdade (no round real o Atom ficou com o aparelho de
    # 19 a 14 s antes do fim): o Spiritz tenta com os mortos assistindo, larga, e o GMZ desativa no
    # fim, com a tela dele sem o aparelho gravado, ou com ele fraco e sem morto de tela forte assistindo
    early = [[t - 10.0, k, s] for t, k, s in spiritz + dead]
    assert defused(early + dead) == (None, "defuse")
    assert defused(early + [[t, 1, s] for t, _, s in spiritz]) == (None, "defuse")
    # a tela de um vivo com o aparelho forte continua mandando (CAG 28/06 round 5)
    assert defused([[t, 1, 0.9] for t, _, _ in spiritz] + dead) == ("GMZ", "defuse")


# Os quadros com o aparelho de desativar (segundos antes do fim da janela do round, tela, nota) nos
# 9 s finais de duas desativações das lives de treino em grade em que nenhuma tela passou de
# ``DEVICE_MIN``, nem a dos mortos que assistiam (telas: 1 Atom, 2 GMZ, 3 Hotancold, 4 Kason, 5 Spiritz)
M80_LABS_R10 = [(8.0, 1, 0.52), (7.5, 1, 0.51), (7.5, 5, 0.53), (7.0, 1, 0.52), (7.0, 3, 0.53), (6.5, 1, 0.53),
                (6.5, 5, 0.52), (6.0, 1, 0.53), (5.5, 1, 0.52), (5.0, 1, 0.52), (4.0, 1, 0.53), (3.5, 1, 0.53),
                (3.0, 1, 0.53), (2.5, 1, 0.52)]
SSG_BORDER_R9 = [(8.0, 1, 0.53), (8.0, 3, 0.54), (8.0, 5, 0.58), (7.5, 1, 0.54), (7.5, 3, 0.55), (7.5, 5, 0.57),
                 (7.0, 1, 0.55), (7.0, 3, 0.55), (7.0, 5, 0.6), (6.5, 1, 0.57), (6.5, 2, 0.6), (6.5, 3, 0.55),
                 (6.5, 5, 0.59), (6.0, 1, 0.55), (6.0, 2, 0.58), (6.0, 3, 0.52), (6.0, 5, 0.55), (5.5, 1, 0.57),
                 (5.5, 3, 0.53), (5.5, 5, 0.61), (5.0, 1, 0.56), (5.0, 3, 0.53), (5.0, 5, 0.59), (4.5, 1, 0.53),
                 (4.5, 3, 0.52), (4.5, 5, 0.6), (4.0, 1, 0.55), (4.0, 3, 0.52), (4.0, 5, 0.57), (3.5, 1, 0.55),
                 (3.5, 3, 0.51), (3.5, 5, 0.56), (3.0, 1, 0.56), (3.0, 3, 0.53), (3.0, 5, 0.56), (2.5, 1, 0.56),
                 (2.5, 3, 0.56), (2.5, 5, 0.58), (2.0, 1, 0.56), (2.0, 3, 0.56), (2.0, 5, 0.57)]


def test_defuse_seen_weak_by_the_one_alive_and_by_the_dead_watching():
    """M80 6/21 Labs round 10 (o Atom desativou, com o GMZ vivo) e SSG 6/16 pt 2 Border round 9 (o
    Spiritz, com o Kason vivo): nenhuma tela com o aparelho forte; a de quem desativou com ele
    fraco (11 quadros de 0,51 a 0,53; 13 de 0,55 a 0,61), as dos mortos que assistiam também
    fracas nos mesmos segundos, e a do outro vivo nenhuma. Vale o único vivo com o aparelho
    (``objective._weak_defuser``)."""
    owners = {1: "Atom", 2: "GMZ", 3: "Hotancold", 4: "Kason", 5: "Spiritz"}

    def defused(frames, died, owners=owners):
        ev = _round(10, 600.0, "W", "DEFUSER DISABLED")
        ev.kills = KF.RoundKills(died=set(died))
        hi = 600.0 + KF.END_PAD_S
        OBJ.decide([MatchMap(1, [ev])], [], owners, KF.NAMES, [[hi - b, k, s] for b, k, s in frames])
        return ev.kills.objective

    m80_dead, ssg_dead = ("Hotancold", "Kason", "Spiritz"), ("Atom", "GMZ", "Hotancold")
    assert defused(M80_LABS_R10, m80_dead) == ("Atom", "defuse")
    assert defused(SSG_BORDER_R9, ssg_dead) == ("Spiritz", "defuse")
    # sem os mortos vendo o aparelho junto, a nota baixa não basta
    alone = [f for f in M80_LABS_R10 if f[1] == 1]
    assert defused(alone, m80_dead) == (None, "defuse")
    assert defused(alone + [(7.0, 3, 0.53)], m80_dead) == (None, "defuse")       # um quadro só dos mortos
    # o outro vivo com o aparelho fraco também, ou uma tela sem dono com ele: não dá para saber
    assert defused(M80_LABS_R10 + [(5.0, 2, 0.51), (4.5, 2, 0.52)], m80_dead) == (None, "defuse")
    assert defused(M80_LABS_R10 + [(5.0, 7, 0.51), (4.5, 7, 0.52)], m80_dead) == (None, "defuse")
    # a tela do outro vivo não é conhecida, ou a de quem desativou tem poucos quadros
    assert defused(M80_LABS_R10, m80_dead, {k: w for k, w in owners.items() if w != "GMZ"}) == (None, "defuse")
    assert defused([f for f in M80_LABS_R10 if f[0] >= 6.0], m80_dead) == (None, "defuse")   # 5 quadros dele
    # o aparelho fraco antes dos 9 s finais é de tentativa largada
    assert defused([(b + 10.0, k, s) for b, k, s in M80_LABS_R10], m80_dead) == (None, "defuse")
    # um só vivo: é ele, com ou sem o aparelho
    assert defused([], ("GMZ", "Hotancold", "Kason", "Spiritz")) == ("Atom", "defuse")


# faze 11/4 Fortress round 11 (o Hotancold desativou, com o GMZ vivo): os quadros com o aparelho
# (segundos antes do fim da janela do round, tela, nota) e com o aviso amarelo "(F)" (segundos, tela,
# nota, cantos) nos 14 s finais. Telas: 1 GMZ, 2 Hotancold, 3 Kason, 4 Atom, 5 Spiritz
FAZE_FORTRESS_R11 = [(13.0, 2, 0.636), (12.5, 2, 0.631), (12.0, 2, 0.635), (11.5, 1, 0.513), (11.5, 2, 0.641),
                     (11.0, 1, 0.515), (10.5, 1, 0.501), (10.5, 2, 0.51), (10.0, 1, 0.5), (9.5, 1, 0.505),
                     (8.0, 2, 0.543), (7.5, 2, 0.534), (7.0, 2, 0.542), (6.5, 2, 0.543), (6.0, 2, 0.566),
                     (5.5, 2, 0.585), (5.0, 2, 0.554), (4.5, 2, 0.572), (4.0, 2, 0.598), (3.5, 2, 0.613),
                     (3.0, 2, 0.571), (2.5, 2, 0.589), (2.0, 2, 0.587)]
FAZE_FORTRESS_R11_PROMPTS = [(14.0, 2, 78, 4), (13.0, 2, 32, 2), (12.5, 2, 32, 2), (12.0, 2, 32, 2), (11.5, 2, 32, 2),
                             (8.5, 2, 51, 3), (8.0, 2, 20, 2), (7.5, 2, 20, 2), (7.0, 2, 20, 2), (6.5, 2, 20, 2),
                             (6.0, 2, 17, 2), (5.5, 2, 38, 2), (5.0, 2, 38, 2), (4.5, 2, 38, 2), (4.0, 2, 38, 2),
                             (3.5, 2, 38, 2), (3.0, 2, 38, 2), (2.5, 2, 38, 2), (2.0, 2, 38, 2)]


def test_defuse_seen_weak_with_the_yellow_prompt_on_the_same_screen():
    """faze 11/4 Fortress round 11 (conferido pelo analista: o Hotancold): nenhuma tela com o
    aparelho forte e as dos mortos sem ele (não assistiam o Hotancold). Nos 9 s finais a tela do
    Hotancold mostrou o aparelho fraco em 13 quadros e o aviso amarelo "(F)" nos mesmos segundos; a
    do GMZ, o outro vivo, nenhum dos dois. Vale o Hotancold (``objective._weak_defuser``), só com o
    aviso na tela dele, perto dos quadros do aparelho, e em nenhuma tela de outro vivo."""
    owners = {1: "GMZ", 2: "Hotancold", 3: "Kason", 4: "Atom", 5: "Spiritz"}
    died = ("Atom", "Kason", "Spiritz")

    def defused(frames, prompts, owners=owners):
        ev = _round(11, 600.0, "W", "DEFUSER DISABLED")
        ev.kills = KF.RoundKills(died=set(died))
        hi = 600.0 + KF.END_PAD_S
        OBJ.decide([MatchMap(1, [ev])], [], owners, KF.NAMES, [[hi - b, k, s] for b, k, s in frames],
                   prompts=[[hi - b, k, n, c, 0.5, 0.68] for b, k, n, c in prompts])
        return ev.kills.objective

    assert defused(FAZE_FORTRESS_R11, FAZE_FORTRESS_R11_PROMPTS) == ("Hotancold", "defuse")
    # sem o aviso (ou leitura de antes da 0.17.15), a nota baixa não basta
    assert defused(FAZE_FORTRESS_R11, []) == (None, "defuse")
    # o aviso só antes dos 9 s finais, ou em poucos quadros: não vale
    assert defused(FAZE_FORTRESS_R11, [p for p in FAZE_FORTRESS_R11_PROMPTS if p[0] > 9.0]) == (None, "defuse")
    # com o aviso em poucos quadros (5) perto do aparelho, o ``_weak_defuser`` não dá o nome; desde a
    # 0.17.31 o aviso sozinho dá (``objective.prompted_defuser``: 3 quadros nos 9 s finais, numa tela só)
    few = [p for p in FAZE_FORTRESS_R11_PROMPTS if p[0] > 9.0 or p[0] <= 3.0]
    assert defused(FAZE_FORTRESS_R11, few) == ("Hotancold", "defuse")
    # o aviso também na tela do GMZ (vivo), ou numa tela sem dono: não dá para saber
    gmz = [(5.0, 1, 20, 2)]
    assert defused(FAZE_FORTRESS_R11, FAZE_FORTRESS_R11_PROMPTS + gmz) == (None, "defuse")
    loose = [(5.0, 7, 20, 2), (4.5, 7, 20, 2)]
    assert defused(FAZE_FORTRESS_R11, FAZE_FORTRESS_R11_PROMPTS + loose) == (None, "defuse")
    # o aviso na tela dele, mas o aparelho do GMZ também nos 9 s finais: não dá para saber
    assert defused(FAZE_FORTRESS_R11 + [(5.0, 1, 0.52), (4.5, 1, 0.53)], FAZE_FORTRESS_R11_PROMPTS) == (None, "defuse")
    # a tela do GMZ (vivo) não é conhecida
    assert defused(FAZE_FORTRESS_R11, FAZE_FORTRESS_R11_PROMPTS,
                   {k: w for k, w in owners.items() if w != "GMZ"}) == (None, "defuse")
    # abaixo de ``plantprompt.KEEP`` não conta (as leituras nem guardam)
    weak = [(b, k, plantprompt.KEEP - 1, c) for b, k, _, c in FAZE_FORTRESS_R11_PROMPTS]
    assert defused(FAZE_FORTRESS_R11, weak) == (None, "defuse")


# Tryout 5/5 (Falcons) Border round 5, como o programa leu (0.17.27): o aviso amarelo de desativar
# (azul em 2 cantos) na tela 0, do Hotancold, nos 8 s finais (segundos antes do fim, tela, nota, cantos);
# nenhum quadro do aparelho em tela nenhuma.
FALCONS_BORDER_R5_PROMPTS = [(8.0, 0, 31, 2), (7.5, 0, 31, 2), (7.0, 0, 35, 2), (6.5, 0, 38, 2), (6.0, 0, 38, 2),
                             (5.5, 0, 38, 2), (5.0, 0, 38, 2), (4.5, 0, 38, 2), (4.0, 0, 38, 2), (3.5, 0, 38, 2),
                             (3.0, 0, 38, 2), (2.5, 0, 38, 2), (2.0, 0, 38, 2)]


def test_defuse_named_by_the_yellow_prompt_alone():
    """O aviso amarelo de desativar só aparece na tela de quem está no desativador (quem morreu e
    assiste não vê). Tryout 5/5 (Falcons) Border round 5, conferido pelo analista no replay do fim
    do round: o Hotancold desativou, só o Atom morreu, e nenhuma tela mostrou o aparelho; o aviso
    apareceu em 13 quadros na tela dele, e só nela. O ícone da tela dele saiu escuro (lido como
    morto): mesmo assim vale, porque o kill feed não tem a morte dele. Até a 0.17.30 o round saía
    "desativou: ?" (``objective.prompted_defuser``)."""
    owners = {0: "Hotancold", 1: "Spiritz", 2: "Kason", 3: "GMZ", 5: "Atom"}

    def defused(prompts, devices=(), owners=owners, died=("Atom",)):
        hi = 600.0 + KF.END_PAD_S
        return OBJ.prompted_defuser(hi, [[hi - b, k, n, c, 0.5, 0.68] for b, k, n, c in prompts], owners,
                                    set(died), KF.NAMES, [[hi - b, k, sc] for b, k, sc in devices])

    assert defused(FALCONS_BORDER_R5_PROMPTS) == "Hotancold"
    # 2 quadros bastam (M80 5/26 Fortress round 3: o Hotancold, 2 quadros); 1 não
    assert defused(FALCONS_BORDER_R5_PROMPTS[:2]) == "Hotancold"
    assert defused(FALCONS_BORDER_R5_PROMPTS[:1]) is None
    # só os 9 s finais contam
    assert defused([(b + 9.0, k, n, c) for b, k, n, c in FALCONS_BORDER_R5_PROMPTS]) is None
    # o aviso de plantar (3 ou 4 cantos) não é o de desativar; abaixo de plantprompt.KEEP nem é gravado
    assert defused([(b, k, n, 1) for b, k, n, _ in FALCONS_BORDER_R5_PROMPTS]) is None
    assert defused([(b, k, plantprompt.KEEP - 1, c) for b, k, _, c in FALCONS_BORDER_R5_PROMPTS]) is None
    # o aviso também em outra tela (um quadro basta) ou numa tela sem dono: não dá para saber
    assert defused(FALCONS_BORDER_R5_PROMPTS + [(4.0, 1, 30, 2)]) is None
    assert defused(FALCONS_BORDER_R5_PROMPTS + [(4.0, 7, 30, 2)]) is None
    # a tela sem dono conhecido, ou o dono morto no kill feed
    assert defused(FALCONS_BORDER_R5_PROMPTS, owners={k: w for k, w in owners.items() if k != 0}) is None
    assert defused(FALCONS_BORDER_R5_PROMPTS, died=("Atom", "Hotancold")) is None
    # a tela de um vivo (o Kason) não conhecida: não dá para saber
    assert defused(FALCONS_BORDER_R5_PROMPTS, owners={k: w for k, w in owners.items() if k != 2}) is None
    # o aparelho na tela de outro vivo (ou numa tela sem dono): não dá para saber; na de um morto
    # (que assiste) ou na dele mesmo, vale
    assert defused(FALCONS_BORDER_R5_PROMPTS, [(5.0, 1, 0.55), (4.5, 1, 0.56)]) is None
    assert defused(FALCONS_BORDER_R5_PROMPTS, [(5.0, 9, 0.55), (4.5, 9, 0.56)]) is None
    assert defused(FALCONS_BORDER_R5_PROMPTS, [(5.0, 5, 0.55), (4.5, 5, 0.56)]) == "Hotancold"
    assert defused(FALCONS_BORDER_R5_PROMPTS, [(5.0, 0, 0.55), (4.5, 0, 0.56)]) == "Hotancold"


def test_decide_names_the_defuser_by_the_prompt_when_nothing_else_does():
    """O mesmo round passando pelo ``decide``: sem o aparelho e com 4 vivos pelo kill feed, nada
    dava o nome; o aviso na tela do Hotancold dá."""
    owners = {0: "Hotancold", 1: "Spiritz", 2: "Kason", 3: "GMZ", 5: "Atom"}
    ev = _round(5, 600.0, "W", "DEFUSER DISABLED")
    ev.kills = KF.RoundKills(died={"Atom"})
    hi = 600.0 + KF.END_PAD_S
    OBJ.decide([MatchMap(1, [ev])], [], owners, KF.NAMES, [],
               prompts=[[hi - b, k, n, c, 0.5, 0.68] for b, k, n, c in FALCONS_BORDER_R5_PROMPTS])
    assert ev.kills.objective == ("Hotancold", "defuse")
    ev.kills = KF.RoundKills(died={"Atom"})
    OBJ.decide([MatchMap(1, [ev])], [], owners, KF.NAMES, [], prompts=[])
    assert ev.kills.objective == (None, "defuse")


OWNER_STRIPS = Path(__file__).parent / "data" / "objetivo_dono_barras.npz"
# Meio da barra de cima (``OBJ.top_strip``) de telas dos trechos que o analista baixou, com o
# dono da tela vivo (ícone claro) e morto (ícone escuro, com um X embaixo); a do SR é no ataque.


def _owner_strips() -> dict[str, np.ndarray]:
    z = np.load(OWNER_STRIPS)
    return {k: cv2.imdecode(z[k], cv2.IMREAD_COLOR) for k in z.files if k != "meta"}


def test_owner_icon_is_found_from_the_score_and_darkens_when_he_dies():
    strips = _owner_strips()
    assert len(strips) == 9
    geo = {}
    for name, top in strips.items():
        found = OBJ.score_digits(top)
        assert found is not None, name
        xr, y, h = found
        assert 125 <= xr <= 135 and 8 <= h <= 14, (name, found)     # colado no relógio, no meio da região
        geo[name] = found
    v = {name: OBJ.slot_brightness(top, geo[name]) for name, top in strips.items()}
    for who in ("c9_kason", "c9_gmz", "m80_atom"):
        assert v[f"{who}_morto"] <= OBJ.DEATH_DROP * v[f"{who}_vivo"], (who, v)
    assert v["cag_atom_vivo_fim"] > OBJ.DEATH_DROP * v["cag_atom_vivo"]
    # a tela inteira (624x350) passa pelo rastreador: o brilho é gravado a cada quadro
    tracker = OBJ.ObjectiveTracker()
    for i in range(8):
        tile = np.zeros((350, 624, 3), np.uint8)
        top = strips["c9_kason_vivo" if i < 6 else "c9_kason_morto"]
        tile[:top.shape[0], 156:468] = top
        tracker.tile(3, 10.0 + 0.5 * i, tile)
        tracker.end_frame(10.0 + 0.5 * i)
    assert [s[1] for s in tracker.slots] == [3] * 4 and all(s[3] == 1 for s in tracker.slots)
    assert tracker.slots[-1][2] <= OBJ.DEATH_DROP * tracker.slots[0][2]
    json.dumps(tracker.slots)


OWNERS = Path(__file__).parent / "data" / "objetivo_donos.json.gz"
# O que o rastreador gravou nos trechos (``ObjectiveTracker.slots`` e ``devices``, com a grade
# de 5 telas na mesma ordem nos 5) e as mortes do nosso time lidas no kill feed. Fim do round
# (banner) aos 74 s. A tela de cada morte, conferida no vídeo (no CAG, o nome de cada um está
# escrito em cima da tela; C9, M80 23/06 e CAG: Atom, GMZ, Hotancold em cima, Kason e Spiritz
# embaixo; no DZ e no M80 06/09 o Kason é o de cima à direita). No M80 06/09 a tela do GMZ (cima
# à esquerda) quase não aparece: a morte dele fica sem tela.
DEATH_TILES = {"c9": {"GMZ": 1, "Kason": 3, "Hotancold": 2}, "cag": {"GMZ": 1, "Spiritz": 4},
               "m80d": {"Kason": 3, "Hotancold": 2, "Atom": 0, "Spiritz": 4}, "dz": {"Spiritz": 4},
               "m80p": {"Kason": 1, "GMZ": None}}
CLIP_END = 74.0


def _owner_clips() -> dict:
    import gzip

    with gzip.open(OWNERS, "rt") as f:
        return json.load(f)


def test_each_death_darkens_the_icon_of_that_player_screen_only():
    clips = _owner_clips()
    for key, expected in DEATH_TILES.items():
        series = OBJ.slot_series(clips[key]["dono"])
        deaths = {who: t for t, who in clips[key]["mortes"]}
        assert set(deaths) == set(expected), key
        for who, tile in expected.items():
            hit = [k for k, (ts, vs, _) in series.items() if OBJ.dropped_at(ts, vs, deaths[who], CLIP_END)]
            assert hit == ([] if tile is None else [tile]), (key, who, hit)


def _clip_rounds(keys: list[str], gap: float = 100.0):
    """Os trechos um depois do outro (cada um um round, ``gap`` s depois do anterior), como uma live."""
    clips = _owner_clips()
    rounds, slots, devices = [], [], []
    for n, key in enumerate(keys):
        off = n * gap
        ev = _round(n + 1, off + CLIP_END, "W", "DEFUSER DISABLED")
        deaths = [(t + off, who) for t, who in clips[key]["mortes"]]
        ev.kills = KF.RoundKills(died={who for _, who in deaths},
                                 events=[KF.FeedEvent(t, "morte", who, 1, 2) for t, who in deaths])
        rounds.append(ev)
        slots += [[t + off, k, v, f] for t, k, v, f in clips[key]["dono"]]
        devices += [[t + off, k, s] for t, k, s in clips[key]["desarme"]]
    return MatchMap(1, rounds, name="Bank"), slots, devices


def test_screen_owners_come_from_the_deaths_and_name_who_defused():
    """C9 29/06, M80 23/06 e CAG 28/06 em sequência: Hotancold e Kason morrem em 2 rounds, GMZ e
    Spiritz também; o Atom só no M80 (uma morte), mas é o único nome que sobra para a tela dele.
    Quem desativou: o Atom no C9 (o Spiritz já estava morto antes do trecho, e o kill feed não
    leu: a tela dele assiste o Atom), o GMZ no M80 (o único vivo) e o Atom no CAG (com o Kason
    vivo)."""
    match, slots, devices = _clip_rounds(["c9", "m80d", "cag"])
    owners = OBJ.decide([match], [], {}, KF.NAMES, devices, slots)
    assert owners == {0: "Atom", 1: "GMZ", 2: "Hotancold", 3: "Kason", 4: "Spiritz"}
    assert [ev.kills.objective for ev in match.rounds] == [("Atom", "defuse"), ("GMZ", "defuse"), ("Atom", "defuse")]
    # um round só: cada jogador morre uma vez, nenhuma tela ganha dono (e o nome antigo não entra)
    match, slots, devices = _clip_rounds(["c9"])
    assert OBJ.decide([match], [], {}, KF.NAMES, devices, slots) == {}
    assert match.rounds[0].kills.objective == (None, "defuse")


def test_a_dead_screen_watching_the_defuser_does_not_count():
    """A tela de quem já morreu assiste quem desativa e mostra o aparelho também: o ícone escuro
    tira ela da conta, mesmo com o dono dela "vivo" no kill feed (morte não lida). E se a tela com
    mais quadros do aparelho não tem dono conhecido, fica "?" (não vai para quem só assiste)."""
    match, slots, devices = _clip_rounds(["c9", "m80d", "cag", "m80d"])
    ev = match.rounds[0]
    ev.kills.died -= {"Kason"}           # a morte do Kason (tela 3) não lida no feed
    ev.kills.events = [fe for fe in ev.kills.events if fe.who != "Kason"]
    watching = [[60.0 + 0.5 * i, 3, 0.8] for i in range(20)]   # a tela dele, assistindo o Atom
    owners = OBJ.decide([match], [], {}, KF.NAMES, devices + watching, slots)
    assert owners[3] == "Kason" and ev.kills.objective == ("Atom", "defuse")
    match, slots, devices = _clip_rounds(["c9", "m80d"])        # tela do Atom sem dono conhecido
    owners = OBJ.decide([match], [], {4: "Spiritz"}, KF.NAMES, devices, slots)
    assert 0 not in owners and owners[4] == "Spiritz"
    assert match.rounds[0].kills.objective == (None, "defuse")     # não o Spiritz, que só assistia


def test_old_readings_without_objective_leave_the_column_empty():
    """Leitura de antes da 0.17.0 (sem "objetivo"): o Objetivo fica vazio (não lido), não FALSE."""
    from r6rounds.report import objective_values

    ev = _round(1, 300.0, "W", "DEFUSER DISABLED")
    ev.kills = KF.RoundKills()
    assert ev.kills.objective is None and objective_values(ev) == ()
    KF.decide([MatchMap(1, [ev])], [], None)
    assert ev.kills.objective is None
    KF.decide([MatchMap(1, [ev])], [], [])
    assert ev.kills.objective == (None, "defuse")             # sem kill feed lido, 5 "vivos"


def test_defuse_with_nobody_alive_goes_to_the_one_alive_in_the_kill_feed():
    """vs_C9 6/29 Bank round 4 (o Atom desativou): o kill feed leu as mortes dos outros 4, e o ícone
    do Atom nos 4 s finais ficou em 0,76 do mais claro do round (abaixo de ``DEATH_DROP``): pelo
    ícone a tela dele era de quem só assiste, e não sobrava vivo. Ganhar desativando com ninguém
    vivo é contradição: vale o vivo do kill feed. Aqui, o trecho do C9 com o ícone do Atom 10%
    mais escuro nos 4 s finais e a morte do Spiritz lida (no trecho ele já estava morto)."""
    match, slots, devices = _clip_rounds(["c9", "m80d", "cag"])
    ev = match.rounds[0]
    ev.kills.died.add("Spiritz")
    dim = [[t, k, 0.9 * v if k == 0 and CLIP_END - OBJ.ALIVE_LOOK_S <= t <= CLIP_END else v, f]
           for t, k, v, f in slots]
    series = OBJ.slot_series(dim)
    assert OBJ.alive_at(*series[0], 0.0, CLIP_END) is False         # pelo ícone, o Atom estava morto
    owners = OBJ.decide([match], [], {}, KF.NAMES, devices, dim)
    assert owners[0] == "Atom" and ev.kills.objective == ("Atom", "defuse")
    # o kill feed também com todos mortos: não dá para saber
    ev.kills.died.add("Atom")
    OBJ.decide([match], [], {}, KF.NAMES, devices, dim)
    assert ev.kills.objective == (None, "defuse")
    # o kill feed deixando 2 vivos (Atom e Hotancold, com o ícone do Hotancold escuro): também não
    # (a tela de um morto cuja morte o feed perdeu mostraria o aparelho de quem ele assiste)
    ev.kills.died -= {"Atom", "Hotancold"}
    OBJ.decide([match], [], {}, KF.NAMES, devices, dim)
    assert ev.kills.objective == (None, "defuse")


def test_the_one_left_by_a_dim_icon_without_the_device_is_a_doubt():
    """DZ 12/1 Kafe round 1 (conferido no vídeo: o GMZ desativou, com o Spiritz vivo): o ícone do GMZ caiu para 0,75 do mais claro
    nos últimos segundos, sobrava o Spiritz, e saía o nome dele, com o aparelho na tela do GMZ. Se o aparelho aponta quem só o
    ícone deu por morto, e a tela do que sobrou não o mostra, não se sabe: "?"."""
    owners = {0: "GMZ", 1: "Spiritz", 2: "Hotancold", 3: "Atom", 4: "Kason"}
    t0, end = 540.0, 600.0
    slots = [[t0 + 0.5 * i, k, 95.0 if k == 0 and i >= 112 else 40.0 if k > 1 and i >= 60 else 126.0, 1]
             for i in range(121) for k in range(5)]

    def defused(devices, died=("Hotancold", "Atom", "Kason"), prompts=None):
        ev = _round(1, end, "W", "DEFUSER DISABLED")
        ev.kills = KF.RoundKills(died=set(died))
        OBJ.decide([MatchMap(1, [ev])], [], owners, KF.NAMES, devices, slots, prompts=prompts)
        return ev.kills.objective

    gmz = [[593.0 + 0.5 * i, 0, 0.71] for i in range(13)]
    watching = [[596.0 + 0.5 * i, 2, 0.70] for i in range(7)]                  # o Hotancold, morto, assistindo
    assert defused(gmz + watching) == (None, "defuse")
    # a morte do GMZ lida no feed, ou o aparelho também na tela do Spiritz: é ele, e o GMZ só assistia
    assert defused(gmz + watching, died=("Hotancold", "Atom", "Kason", "GMZ")) == ("Spiritz", "defuse")
    assert defused(gmz + watching + [[594.0 + 0.5 * i, 1, 0.55] for i in range(10)]) == ("Spiritz", "defuse")
    # nada aponta o GMZ: sem o aparelho na tela dele, com ele fraco, ou só bem antes do fim
    for devices in ([], watching, [[t, k, 0.60] for t, k, _ in gmz], [[t - 20.0, k, s] for t, k, s in gmz]):
        assert defused(devices) == ("Spiritz", "defuse")
    # o aviso amarelo só aparece a quem está no desativador: na tela do Spiritz é ele, na do GMZ é o GMZ, nas duas não se sabe
    warned = lambda tile: [[592.0 + 0.5 * i, tile, 40, 2, 0.5, 0.68] for i in range(12)]
    assert defused(gmz + watching, prompts=warned(1)) == ("Spiritz", "defuse")
    assert defused(gmz, prompts=warned(0)) == ("GMZ", "defuse")
    assert defused(gmz + watching, prompts=warned(0) + warned(1)) == (None, "defuse")
    assert defused(gmz + watching, prompts=warned(1)[:1]) == (None, "defuse")          # (um quadro só não basta)


def _icons(rounds: list[dict[int, float]], gap: float = 100.0, length: float = 60.0) -> list:
    """Brilho do ícone do dono de cada tela (``ObjectiveTracker.slots``), a cada 0,5 s, em rounds de
    ``length`` s a cada ``gap`` s: claro (100) e escuro (40) a partir da morte do dono no round
    (tela -> segundos depois do começo do round)."""
    tiles = sorted({k for r in rounds for k in r})
    slots = []
    for n, deaths in enumerate(rounds):
        for i in range(int(length / 0.5)):
            t = n * gap + 0.5 * i
            slots += [[t, k, 40.0 if k in deaths and t >= n * gap + deaths[k] else 100.0, 1] for k in tiles]
    return slots


def test_a_player_read_dying_twice_in_a_round_does_not_vote():
    """Outlast 6/4: o kill feed leu as mortes do Kason e do Hotancold como "Atom" (6 rounds com o
    "Atom" morrendo 2 vezes). A tela do Hotancold escurecia nas mortes dele e nas do "Atom" que
    eram dele, e ficava sem dono (4 votos dele contra 3). Só se morre uma vez no round: as mortes de
    quem foi lido morrendo 2 vezes não votam. Telas: 6 do Kason, 9 do Hotancold."""
    deaths = [{9: 20.0}] * 4 + [{6: 15.0, 9: 30.0}] * 3 + [{6: 25.0}] * 2
    feed = [[(20.0, "Hotancold")]] * 4 + [[(15.0, "Atom"), (30.0, "Atom")]] * 3 + [[(25.0, "Kason")]] * 2
    windows = []
    for n, read in enumerate(feed):
        ev = _round(n + 1, 100.0 * n + 60.0)
        ev.kills = KF.RoundKills(events=[KF.FeedEvent(100.0 * n + t, "morte", who, 1, 2) for t, who in read])
        windows.append((ev, 100.0 * n, ev.t_start + KF.END_PAD_S))
    owners = OBJ.owners_by_death(windows, OBJ.slot_series(_icons(deaths)))
    assert owners == {9: "Hotancold", 6: "Kason"}


def _owners_from(deaths: list[dict[int, float]], feed: list[list[tuple[float, str]]]) -> dict[int, str]:
    """``owners_by_death`` de rounds com o ícone de cada tela escurecendo em ``deaths`` (tela ->
    segundos depois do começo do round) e o kill feed lendo ``feed`` ((segundos, quem morreu))."""
    windows = []
    for n, read in enumerate(feed):
        ev = _round(n + 1, 100.0 * n + 60.0)
        ev.kills = KF.RoundKills(events=[KF.FeedEvent(100.0 * n + t, "morte", who, 1, 2) for t, who in read])
        windows.append((ev, 100.0 * n, ev.t_start + KF.END_PAD_S))
    return OBJ.owners_by_death(windows, OBJ.slot_series(_icons(deaths)))


def test_screen_with_repeated_deaths_left_out_needs_a_clear_lead():
    """Leitura do Outlast 6/4 com o molde do Kason quebrado: o Kason lido morrendo 2+ vezes em quase
    todo round. Tiradas essas mortes, a tela do Hotancold (9) ficava com 2 votos do "Atom" (mortes
    dele com o nome trocado) contra 1 dele: 2 votos e o dobro, e a tela ia para o Atom (e o plant do
    Hotancold no Consulate round 1 saía com o nome do Atom). Na tela em que mortes repetidas saíram
    da conta, o dono precisa de ``OWNER_GAP`` votos a mais que o 2º, ou ser o único com votos."""
    kason_twice = ([{6: 15.0, 9: 30.0}] * 3, [[(15.0, "Kason"), (30.0, "Kason")]] * 3)
    base = ([{9: 20.0}] * 3 + [{6: 25.0}] * 2,
            [[(20.0, "Hotancold")]] + [[(20.0, "Atom")]] * 2 + [[(25.0, "Kason")]] * 2)
    # sem mortes repetidas na tela 9: a regra de sempre (2 votos e o dobro do 2º)
    assert _owners_from(*base) == {9: "Atom", 6: "Kason"}
    # com as mortes repetidas do "Kason" escurecendo a tela 9: 2 x 1 não basta (a tela 6, só com
    # votos do Kason, continua dele)
    deaths, feed = base[0] + kason_twice[0], base[1] + kason_twice[1]
    assert _owners_from(deaths, feed) == {6: "Kason"}
    # com OWNER_GAP votos de folga, a tela continua indo para o 1º
    assert _owners_from(deaths + [{9: 20.0}], feed + [[(20.0, "Atom")]]) == {9: "Atom", 6: "Kason"}


def _lair_r7_read_dying_twice(owners: dict[int, str], **kwargs) -> tuple:
    """CAG 28/06 Lair round 7 (o Kason plantou) pelo ``OBJ.decide``, com o kill feed lendo GMZ,
    Hotancold e Spiritz mortos e o Kason morrendo 2 vezes antes do plant (uma das mortes é de outro,
    com o nome mal lido)."""
    t = CAG_LAIR_R7["t"]
    rounds = [_round(1, t - 200.0), _round(2, t + 40.0, "L", "FAILED TO PROTECT THE DEFUSER")]
    for ev in rounds:
        ev.kills = KF.RoundKills()
    for who, tf in (("GMZ", t - 60), ("Hotancold", t - 50), ("Spiritz", t - 40), ("Kason", t - 30), ("Kason", t - 20)):
        rounds[1].kills.events.append(KF.FeedEvent(tf, "morte", who, 1, 2))
        rounds[1].kills.died.add(who)
    OBJ.decide([MatchMap(1, rounds, name="Lair")], [CAG_LAIR_R7], dict(owners), KF.NAMES, **kwargs)
    return rounds[1].kills.objective, rounds[1].kills.objective_note


def test_decide_keeps_a_player_read_dying_twice_alive_for_the_planter():
    """O reforço do ``planter`` (quem foi lido morrendo 2+ vezes conta como vivo na eliminação)
    chega pelo ``OBJ.decide``: sem ele, o Kason saía dos vivos e o plant ficava sem nome."""
    assert _lair_r7_read_dying_twice(CAG_OWNERS) == (("Kason", "plant"), "")


def test_decide_keeps_a_player_read_dying_twice_alive_on_the_checked_screens():
    """O mesmo pelo caminho da verificação por trecho (``_checked``): a tela 5 sem dono na live
    ganha o Kason pelo card da escolha de operador, e o nome refeito com os donos do trecho também
    conta o Kason como vivo. Sem o card, o Kason já sai pela eliminação com a tela dele não lida
    (a do Atom, o outro vivo, o tira: SSG 7/31 Bank round 7); com o card, o nome refeito pelo
    trecho é o mesmo (sem motivo). Se o caminho do trecho tirasse o Kason dos vivos, o nome viraria
    "?" com o motivo da tela 5."""
    t = CAG_LAIR_R7["t"]
    owners = {k: v for k, v in CAG_OWNERS.items() if v != "Kason"}
    presence = [[k, 0.0, 3000.0] for k in (0, 1, 2, 3, 5)]
    assert _lair_r7_read_dying_twice(owners, cards=[], presence=presence) == (("Kason", "plant"), "")
    cards = [[t - 150.0 + k, 5, "Kason", 0.8, "Kason.100T", 626, 1] for k in range(3)]
    assert _lair_r7_read_dying_twice(owners, cards=cards, presence=presence) == (("Kason", "plant"), "")


def test_planter_by_the_character_of_the_icon_with_the_badge():
    """A ordem dos ícones muda de tela para tela, o personagem não: o quadradinho que some no plant está no ícone do mesmo personagem em
    duas telas, e só um dos nossos o usou no round."""
    def bar(*codes, note=90, second=60):
        return [[(code, note), ("NOK", second)] for code in codes]

    slots = {0: 1, 2: 3, 5: 0}
    tiles = {0: bar("ACE", "THE", "IQ", "ASH", "DOK"), 2: bar("DOK", "ACE", "IQ", "THE", "ASH")}
    picks = {"Atom": "ACE", "GMZ": "THE", "Kason": "?"}
    assert OBJ.planter_by_icon(slots, set(), tiles, picks) == (
        "GMZ", "pelo quadradinho no ícone do personagem dele (THE) na barra de cima (2 telas)")
    assert OBJ.planter_by_icon(slots, {"GMZ"}, tiles, picks) is None                        # já tinha morrido
    assert OBJ.planter_by_icon({0: 1}, set(), tiles, picks) is None                         # uma tela só
    assert OBJ.planter_by_icon({0: 1, 2: 1}, set(), tiles, picks) is None                   # cada tela diz um
    assert OBJ.planter_by_icon(slots, set(), tiles, {"Atom": "ACE", "GMZ": "?"}) is None    # ninguém com esse personagem
    assert OBJ.planter_by_icon(slots, set(), tiles, {**picks, "Kason": "THE"}) is None      # dois com ele
    for weak in ({"note": 59}, {"second": 88}):
        assert OBJ.planter_by_icon(slots, set(), {**tiles, 2: bar("DOK", "ACE", "IQ", "THE", "ASH", **weak)}, picks) is None


def test_the_plant_without_a_name_takes_the_one_of_the_icon():
    from r6rounds import personagens as P

    tiles = {k: [[("ACE", 90), ("NOK", 60)]] * 5 for k in (0, 1)}

    def after(**more):
        ev = _round(1, 300.0)
        ev.picks = {"Atom": "ACE", "GMZ": "IQ"}
        ev.kills = KF.RoundKills(**{"objective": (None, "plant"), "badges": ({0: 2, 1: 4}, set()), **more})
        P._name_planter(ev, tiles)
        return ev.kills.objective

    assert after() == ("Atom", "plant")
    assert after(objective=("GMZ", "plant")) == ("GMZ", "plant")           # quem já tem nome não muda
    assert after(badges=None) == after(redone=900.0) == after(badges=({0: 2, 1: 4}, {"Atom"})) == (None, "plant")
    assert after(objective=()) == ()
