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
