"""Quem plantou pelo aviso "(F) DEFUSE" na tela do próprio jogador (``plantprompt``) e a regra que
só preenche o "?" do plant nosso (``objective.prompt_planter``)."""

from __future__ import annotations

import glob
import json
import os
import time
import types
from pathlib import Path

import cv2
import numpy as np
import pytest

from r6rounds import killfeed as KF
from r6rounds import objective as OBJ
from r6rounds import plantprompt as PP
from r6rounds.banner import Reading
from r6rounds.rounds import Detection, MatchMap, RoundEvent

DATA = Path(__file__).parent / "data" / "plant_aviso.npz"
# Só a região de busca (``PP.REGION``) de telas de 626x352 da grade de 5 telas, a 2 quadros por
# segundo, nos 3 trechos que o analista mostrou (todos plantados pelo Hotancold; o plant termina em
# t~16 s): 5F 6/3 Lair round 12, DZ 6/8 Border round 10 (tela cinza de fumaça) e vs CAG 6/28 Lair
# round 9. Tipos: "aviso" (tela do Hotancold plantando), "drop" (a mesma tela antes, carregando o
# desativador: ícone amarelo com "(X) DROP"), "espectador" (morto assistindo quem planta: a maleta
# aberta, sem o aviso), "outro" (outra coisa amarela na região), "nada" (inclusive a tela preta
# por um instante no Discord)


def _cases() -> dict[str, dict]:
    z = np.load(DATA)
    return json.loads(bytes(z["meta"]).decode())


def _tile(name: str, size: tuple[int, int] | None = None) -> np.ndarray:
    """A tela inteira, preta fora da região de busca (do tamanho original ou ``size``)."""
    z = np.load(DATA)
    meta = json.loads(bytes(z["meta"]).decode())[name]
    w, h = meta["tela"]
    reg = cv2.imdecode(z[name], cv2.IMREAD_COLOR)
    tile = np.zeros((h, w, 3), np.uint8)
    x0, y0 = int(PP.REGION[0] * w), int(PP.REGION[2] * h)
    tile[y0:y0 + reg.shape[0], x0:x0 + reg.shape[1]] = reg
    if size is not None:
        tile = cv2.resize(tile, size, interpolation=cv2.INTER_AREA if size[0] < w else cv2.INTER_CUBIC)
    return tile


CASES = _cases()
POSITIVE = sorted(n for n, m in CASES.items() if m["tipo"] == "aviso")
NEGATIVE = sorted(n for n, m in CASES.items() if m["tipo"] != "aviso")


def test_the_cases_cover_what_the_analyst_showed():
    kinds = {m["tipo"] for m in CASES.values()}
    assert kinds == {"aviso", "drop", "espectador", "outro", "nada"}
    assert any("fumaca" in n for n in POSITIVE) and DATA.stat().st_size < 400_000


@pytest.mark.parametrize("name", POSITIVE)
def test_prompt_is_found_on_the_planter_screen(name):
    """Na tela de quem planta: a caixinha amarela com as 4 setinhas azuis, no meio-baixo da tela
    (o x muda um pouco de live para live: 0,445 no DZ, 0,50 no 5F e no CAG)."""
    nota, corners, x, y = PP.score(_tile(name))
    assert PP.is_prompt(nota, corners), (nota, corners)
    assert 0.43 <= x <= 0.52 and 0.66 <= y <= 0.70


@pytest.mark.parametrize("name", NEGATIVE)
def test_no_prompt_on_drop_spectator_or_other_screens(name):
    """"(X) DROP" (quem carrega o desativador), quem assiste quem planta, outras coisas amarelas e
    telas sem nada (ou pretas): sem o aviso. O "DROP" tem a caixinha amarela, mas quase sem azul."""
    got = PP.score(_tile(name))
    assert got is None or not PP.is_prompt(got[0], got[1]), got
    if CASES[name]["tipo"] == "drop":
        assert got is not None and got[0] < PP.KEEP           # nem é gravado


@pytest.mark.parametrize("size", [(480, 270), (960, 540), (1920, 1080)])
def test_other_screen_sizes(size):
    """Telas de outros tamanhos (grade de 4 ou de 9 telas, tela cheia): a região é levada para a
    escala da tela de 626 antes de medir. Na tela menor que a da grade de 5 as setinhas borram e o
    quadro mais fraco (DZ na fumaça, nota 20) fica abaixo do mínimo; a decisão pede só 2 quadros."""
    found = []
    for name in POSITIVE:
        got = PP.score(_tile(name, size))
        assert got is not None, name
        found += [name] if PP.is_prompt(got[0], got[1]) else []
    assert found == POSITIVE or (size[0] < PP.REF_W and len(found) >= len(POSITIVE) - 1), found
    for name in NEGATIVE:
        got = PP.score(_tile(name, size))
        assert got is None or not PP.is_prompt(got[0], got[1]), (name, got)


def test_score_is_cheap():
    """Chamado em toda tela, a 2 quadros por segundo, na passada do kill feed: ~0,3 ms por tela de
    626 (medido nos 840 (quadro, tela) dos 3 trechos)."""
    tiles = [_tile(n) for n in sorted(CASES)] * 5
    t0 = time.perf_counter()
    for tile in tiles:
        PP.score(tile)
    assert (time.perf_counter() - t0) / len(tiles) < 0.005


def test_tracker_keeps_only_the_prompt_frames():
    """``ObjectiveTracker.prompts``: lista esparsa [tempo, tela, nota, cantos, x, y], só os quadros
    com nota ``PP.KEEP`` ou mais (vai para o ``leituras.json.gz``, em "plant_aviso": "aviso" já é o
    texto do jogador quase sem kills)."""
    tracker = OBJ.ObjectiveTracker()
    for i, name in enumerate(sorted(CASES)):
        tracker.tile(i % 5, 10.0 + 0.5 * i, _tile(name))
        tracker.end_frame(10.0 + 0.5 * i)
    order = sorted(CASES)
    kept = [order[int((t - 10.0) / 0.5)] for t, *_ in tracker.prompts]
    assert sorted(kept) == POSITIVE
    assert all(PP.is_prompt(p[2], p[3]) and len(p) == 6 for p in tracker.prompts)
    json.dumps(tracker.prompts)
    search = types.SimpleNamespace(feeds=[], lines=[], objective=tracker, tab=None, frame_w=1920)
    assert KF.to_readings(search)["plant_aviso"] == tracker.prompts


# ---- decisão --------------------------------------------------------------------------------

OWNERS = {0: "Atom", 1: "Hotancold", 2: "Kason"}


def _round(n, t, result="W", reason=""):
    ev = RoundEvent(t_start=t, t_end=t + 3, round_no=n, result=result, how="", confidence=1.0)
    if reason:
        ev.readings.append(Detection(t, Reading(n, result, 1.0, f"{result} ROUND {n}", reason_text=reason)))
    return ev


def _plant(t, planter_tile=None):
    """Plant nosso visto na barra de cima: o quadradinho some no plant em todas as telas; no ícone
    do dono só na tela ``planter_tile`` (None: em nenhuma, e a barra não diz quem foi)."""
    telas = {}
    for k in range(3):
        dx = 2.7 if k == planter_tile else 3.7 + 0.8 * k
        telas[str(k)] = {"caixa": [292, 0, 40, 22],
                         "quadros": [[t - 1.0, [dx]], [t - 0.5, [dx]], [t + 1.0, []], [t + 2.0, []]]}
    return {"t": t, "apoio": 20, "telas": telas}


def _prompts(tile, times, nota=25, corners=4):
    return [[t, tile, nota, corners, 0.5, 0.68] for t in times]


def _decided(records, prompts, cause="objetivo", side="ATK", result="L", died=(), died_at=400.0):
    rounds = [_round(1, 300.0), _round(2, 600.0, result)]
    for ev in rounds:
        ev.kills = KF.RoundKills()
    rounds[1].cause, rounds[1].side = cause, side
    rounds[1].kills.died = set(died)
    rounds[1].kills.events = [KF.FeedEvent(died_at, "morte", w, 1, 1) for w in died]
    OBJ.decide([MatchMap(1, rounds, name="Bank")], list(records), OWNERS, KF.NAMES, prompts=prompts)
    return rounds[1].kills.objective


def test_prompt_fills_the_unknown_planter():
    blind = [_plant(550.0)]
    assert _decided(blind, None) == (None, "plant")                             # leitura antiga: como antes
    assert _decided(blind, []) == (None, "plant")
    assert _decided(blind, _prompts(1, [544.0, 546.5, 549.5])) == ("Hotancold", "plant")
    assert _decided(blind, _prompts(1, [541.5, 550.5])) == ("Hotancold", "plant")   # nos extremos da janela
    # o plant que eles desativaram ("FAILED TO PROTECT THE DEFUSER") e o que terminou (W)
    assert _decided(blind, _prompts(1, [545.0, 546.0]), result="W") == ("Hotancold", "plant")


def test_prompt_never_replaces_a_name_given_by_the_top_bar():
    seen = [_plant(550.0, planter_tile=0)]
    assert _decided(seen, None) == ("Atom", "plant")
    assert _decided(seen, _prompts(1, [545.0, 546.0, 547.0])) == ("Atom", "plant")


def test_prompt_needs_one_known_living_player_and_two_frames():
    blind = [_plant(550.0)]
    two = _prompts(1, [545.0, 546.0]) + _prompts(2, [547.0, 548.0])
    assert _decided(blind, two) == (None, "plant")                               # 2 telas: não dá para saber
    assert _decided(blind, _prompts(7, [545.0, 546.0])) == (None, "plant")       # tela sem dono conhecido
    assert _decided(blind, _prompts(1, [546.0])) == (None, "plant")              # um quadro só
    assert _decided(blind, _prompts(1, [530.0, 540.5, 551.5])) == (None, "plant")  # fora da janela
    assert _decided(blind, _prompts(1, [545.0, 546.0], nota=PP.MIN - 1)) == (None, "plant")   # fraco
    assert _decided(blind, _prompts(1, [545.0, 546.0], corners=2)) == (None, "plant")       # sem as 4 setinhas
    # o dono da tela já tinha morrido no kill feed: não plantou (mesmo morto pouco antes do
    # retângulo vermelho; a regra da barra só barra quem morreu 3 s antes)
    assert _decided(blind, _prompts(1, [545.0, 546.0]), died=["Hotancold"]) == (None, "plant")
    for died_at in (547.0, 548.5, 550.0):
        assert _decided(blind, _prompts(1, [545.0, 546.0]), died=["Hotancold"], died_at=died_at) == (None, "plant")
    # morto depois do retângulo (plantou e morreu): vale
    assert _decided(blind, _prompts(1, [545.0, 546.0]), died=["Hotancold"], died_at=551.0) == ("Hotancold", "plant")
    # uma tela com 1 quadro só não atrapalha a outra com 2
    assert _decided(blind, _prompts(1, [545.0, 546.0]) + _prompts(2, [547.0])) == ("Hotancold", "plant")


def test_prompt_changes_nothing_but_our_plant():
    """Defesa, round sem plant, plant deles: o aviso não muda nada."""
    rec = [_plant(550.0)]
    prompts = _prompts(1, [545.0, 546.0, 547.0])
    assert _decided(rec, prompts, side="DEF", result="L") == ()                  # plant deles
    assert _decided(rec, prompts, side="DEF", result="W") == (None, "defuse")    # desativação nossa
    assert _decided(rec, prompts, cause="kills", result="W") == ()               # eliminação: sem plant
    assert _decided([], prompts) == (None, "plant")                             # sem a hora do plant


def test_prompt_up_to_the_end_of_the_round_names_a_plant_the_top_bar_missed():
    """WC 6/14 Consulate round 9: o Spiritz plantou praticamente junto com a última kill nossa, e o
    round acabou antes de o retângulo vermelho aparecer (nenhum registro do plant). O ícone do round
    diz plant nosso; quem plantou é quem tinha o aviso "(F) DEFUSE" na tela até o banner."""
    assert _decided([], _prompts(1, [593.0, 595.5, 597.0, 599.5]), result="W") == ("Hotancold", "plant")
    assert _decided([], None, result="W") == (None, "plant")                    # leitura antiga
    # o aviso parou antes do fim (o plant de 99% que não saiu): não diz quem plantou depois
    assert _decided([], _prompts(1, [592.0, 593.0, 595.0]), result="W") == (None, "plant")
    # duas telas com o aviso, tela sem dono conhecido, dono morto no round: não dá para saber
    assert _decided([], _prompts(1, [598.0, 599.0]) + _prompts(2, [598.5, 599.5]), result="W") == (None, "plant")
    assert _decided([], _prompts(7, [598.0, 599.0]), result="W") == (None, "plant")
    assert _decided([], _prompts(1, [598.0, 599.0]), result="W", died=["Hotancold"]) == (None, "plant")
    # derrota (eles desativaram: o plant foi pelo menos 7 s antes do fim) e round sem plant: nada muda
    assert _decided([], _prompts(1, [598.0, 599.0])) == (None, "plant")
    assert _decided([], _prompts(1, [598.0, 599.0]), cause="kills", result="W") == ()
    # com o registro do plant na barra de cima, vale a regra de sempre (a hora do plant)
    assert _decided([_plant(550.0)], _prompts(1, [598.0, 599.0]), result="W") == (None, "plant")


def test_the_planter_killed_right_after_an_end_of_round_plant_keeps_the_name():
    """Falcons (Tryout) 5/5 Border round 8, no trecho do analista: o Atom terminou o plant (o retângulo
    vermelho nas telas, "DEFUSER PLANTED") e morreu uns 0,1 s depois, 0,3 s antes do banner; o kill
    feed leu a morte junto com o banner e o ``end_prompt_planter`` tirava o Atom. Só tira quem foi
    lido morrendo até o último quadro do aviso (o espectador não mostra o aviso)."""
    prompts = _prompts(1, [597.0, 597.5, 598.0, 598.5])
    assert _decided([], prompts, result="W", died=["Hotancold"], died_at=600.0) == ("Hotancold", "plant")
    assert _decided([], prompts, result="W", died=["Hotancold"], died_at=599.0) == ("Hotancold", "plant")
    # morto até o último quadro do aviso (ou antes dele): continua sem nome
    assert _decided([], prompts, result="W", died=["Hotancold"], died_at=598.5) == (None, "plant")
    assert _decided([], prompts, result="W", died=["Hotancold"], died_at=400.0) == (None, "plant")


def _end_plant(*events):
    """O plant junto do fim do round (banner em 600, aviso na tela do Hotancold até 599) com os
    eventos do feed ``(t, tipo, jogador[, order_only])`` do round."""
    rounds = [_round(1, 300.0), _round(2, 600.0, "W")]
    for ev in rounds:
        ev.kills = KF.RoundKills()
    rounds[1].cause, rounds[1].side = "objetivo", "ATK"
    rounds[1].kills.died = {e[2] for e in events if e[1] == "morte"}
    rounds[1].kills.events = [KF.FeedEvent(e[0], e[1], e[2], 1, 1, order_only=bool(e[3:] and e[3]))
                              for e in events]
    OBJ.decide([MatchMap(1, rounds, name="Bank")], [], OWNERS, KF.NAMES, prompts=_prompts(1, [597.0, 598.0, 599.0]))
    return rounds[1].kills.objective


def test_a_death_the_feed_itself_contradicts_does_not_remove_the_end_of_round_planter():
    """No mesmo round a morte do Kason.SSG foi lida "Atom" 115 s antes do banner, o Atom matou 34 e
    104 s depois dela e morreu de verdade junto com o banner (depois do último quadro do aviso):
    ninguém morre duas vezes, a 1ª morte era falsa e não tira o Atom. Uma kill até
    ``killfeed.REBORN_S`` depois (a troca de tiros no mesmo instante) não desmente a morte."""
    assert _end_plant((480.0, "morte", "Hotancold"), (520.0, "kill", "Hotancold"),
                      (600.0, "morte", "Hotancold")) == ("Hotancold", "plant")
    assert _end_plant((480.0, "morte", "Hotancold"), (486.0, "kill", "Hotancold"),
                      (600.0, "morte", "Hotancold")) == (None, "plant")
    # a 2ª morte antes da kill não desmente a 1ª (é a mesma linha renascida, ou a kill veio depois)
    assert _end_plant((480.0, "morte", "Hotancold"), (482.0, "morte", "Hotancold"),
                      (520.0, "kill", "Hotancold")) == (None, "plant")


def test_a_kill_read_after_the_death_alone_does_not_bring_the_player_back():
    """Só a kill lida mais de ``killfeed.REBORN_S`` depois da morte, sem outra morte do mesmo jogador
    depois dela, não desmente a morte: nos lotes, a morte era de verdade em 5 rounds de treino com
    gabarito (JJ 12/11 Labs round 7, FAZE 5/3 Chalet e Labs round 11, Falcons 5/5 Fortress round 10,
    SSG 5/21 Labs round 3: kill mal lida, ou a armadilha do morto, que o jogo credita a ele) e falsa
    em 1. Morto, ele não pode ter plantado: "?"."""
    assert _end_plant((480.0, "morte", "Hotancold"), (520.0, "kill", "Hotancold")) == (None, "plant")
    assert _end_plant((480.0, "morte", "Hotancold"), (520.0, "kill", "Hotancold"),
                      (580.0, "kill", "Hotancold")) == (None, "plant")
    # a 2ª morte é de outro jogador: não desmente a do Hotancold
    assert _end_plant((480.0, "morte", "Hotancold"), (520.0, "kill", "Hotancold"),
                      (600.0, "morte", "Atom")) == (None, "plant")


def test_only_a_later_counted_kill_contradicts_the_death():
    """A kill que desmente vem DEPOIS da morte: quem matou 20 s antes de morrer continua morto (o caso
    comum: mata e morre depois), mesmo com outra morte lida mais tarde. E a linha ``order_only`` (só
    ordena o primeiro duelo, não conta como kill) não desmente a morte, nem a morte ``order_only``
    serve de 2ª morte."""
    assert _end_plant((460.0, "kill", "Hotancold"), (480.0, "morte", "Hotancold"),
                      (600.0, "morte", "Hotancold")) == (None, "plant")
    assert _end_plant((480.0, "morte", "Hotancold"), (520.0, "kill", "Hotancold", True),
                      (600.0, "morte", "Hotancold")) == (None, "plant")
    assert _end_plant((480.0, "morte", "Hotancold"), (520.0, "kill", "Hotancold"),
                      (600.0, "morte", "Hotancold", True)) == (None, "plant")
    # a mesma conta sem nada order_only: o Hotancold
    assert _end_plant((480.0, "morte", "Hotancold"), (520.0, "kill", "Hotancold"),
                      (600.0, "morte", "Hotancold")) == ("Hotancold", "plant")


def test_killfeed_decide_passes_the_prompts(monkeypatch):
    """O caminho do ``readings.replay`` (e da análise): ``KF.decide(..., prompts=...)``."""
    monkeypatch.setattr(KF, "you_owners", lambda lines: dict(OWNERS))

    def run(prompts):
        rounds = [_round(1, 300.0), _round(2, 600.0, "L", "FAILED TO PROTECT THE DEFUSER")]
        KF.decide([MatchMap(1, rounds, name="Bank")], [], [_plant(550.0)], None, None, prompts=prompts)
        return rounds[1].kills.objective

    assert run(None) == (None, "plant")
    assert run(_prompts(1, [545.0, 546.0])) == ("Hotancold", "plant")


# ---- de ponta a ponta, nos quadros dos 3 trechos (privados: só se existirem nesta máquina) -------

# Pasta com q_5f/, q_dz/ e q_cag/ (f_NNN.png, 2 quadros por segundo): os quadros não vão para o
# repositório; sem a variável, o teste é pulado
FRAMES = os.environ.get("R6_MALETA_QUADROS")
# Telas (x, y) aproximadas da grade e o dono de cada uma (os rótulos grandes da transmissão não
# contam); o Hotancold plantou nos 3
BOXES = [(10, 180), (648, 180), (1284, 180), (328, 542), (966, 542)]
CLIPS = {"5f": ("Atom", "GMZ", "Hotancold", "Kason", "Spiritz"),
         "dz": ("GMZ", "Hotancold", "Kason", "Atom", "Spiritz"),
         "cag": ("Atom", "GMZ", "Hotancold", "Kason", "Spiritz")}


@pytest.mark.parametrize("clip", sorted(CLIPS))
def test_end_to_end_prompt_only_on_the_planter_screen(clip):
    from r6rounds.layout import LayoutTracker

    if not FRAMES:
        pytest.skip("R6_MALETA_QUADROS não definido (os quadros dos trechos não vão para o repositório)")
    files = sorted(glob.glob(str(Path(FRAMES) / f"q_{clip}" / "f_*.png")))
    if not files:
        pytest.skip("quadros dos trechos não estão nesta máquina")
    layout, tracker = LayoutTracker(), OBJ.ObjectiveTracker()
    for f in files:
        t = (int(Path(f).stem[2:]) - 1) / 2
        frame = cv2.imread(f)
        for tile in layout.update(frame):
            k = min(range(len(BOXES)), key=lambda i: abs(BOXES[i][0] - tile.x) + abs(BOXES[i][1] - tile.y))
            assert abs(BOXES[k][0] - tile.x) + abs(BOXES[k][1] - tile.y) < 20
            tracker.tile(k, t, tile.crop(frame))
        tracker.end_frame(t)
    tracker.end_segment()
    owners = dict(enumerate(CLIPS[clip]))
    hits = [p for p in tracker.prompts if PP.is_prompt(p[2], p[3])]
    assert {owners[p[1]] for p in hits} == {"Hotancold"} and len(hits) >= 5
    assert all(8.5 <= p[0] <= 16.5 for p in hits)
    recs = [r for r in tracker.records if 15.0 <= r["t"] <= 18.0]
    assert recs, [r["t"] for r in tracker.records]
    assert OBJ.prompt_planter(recs[0]["t"], tracker.prompts, owners, frozenset(), KF.NAMES) == "Hotancold"
