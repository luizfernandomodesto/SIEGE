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
