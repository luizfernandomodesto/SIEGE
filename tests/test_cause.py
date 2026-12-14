"""Causa de cada round pelo ícone da linha do tempo do placar (TAB) e o nosso lado pelos rótulos ATK/DEF."""

import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from r6rounds import cause, readings
from r6rounds.banner import LOSS, WIN, Reading
from r6rounds.rounds import Detection, ScoreObs, apply_causes, build_rounds
from r6rounds.scoreboard import read_causes, timeline_grid

DATA = Path(__file__).parent / "data" / "placar_causa"
# Recortes reais da linha do tempo (a tela da grade como veio no vídeo de 1080p, só a
# faixa do nome do mapa até o fim das colunas), com a caixa do nome do mapa lida pelo OCR.
CASES = json.loads((DATA / "casos.json").read_text(encoding="utf-8"))
IDS = [c["arquivo"].split(".")[0] for c in CASES]


def _read(case, scale=1.0):
    image = cv2.imread(str(DATA / case["arquivo"]))
    box = np.array(case["caixa_mapa"], np.float32)
    if scale != 1.0:
        image = cv2.resize(image, None, fx=scale, fy=scale,
                           interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC)
        box = box * scale
    grid = timeline_grid(image, box, case["nos"], case["eles"])
    assert grid is not None
    return (grid.results, *read_causes(image, grid))


@pytest.mark.parametrize("case", CASES, ids=IDS)
def test_icones_e_lado_de_recortes_reais(case):
    assert _read(case) == (case["resultados"], case["causas"], case["lado"])


@pytest.mark.parametrize("scale", [0.67, 3.0], ids=["grade_em_720p", "uma_tela_so"])
@pytest.mark.parametrize("case", CASES, ids=IDS)
def test_icones_e_lado_em_outras_escalas(case, scale):
    """A grade de um vídeo de 720p tem 2/3 do tamanho; uma live de uma tela só, 3x."""
    assert _read(case, scale) == (case["resultados"], case["causas"], case["lado"])


def test_os_recortes_cobrem_os_tres_icones_e_os_dois_lados():
    assert set("".join(c["causas"] for c in CASES)) == {"K", "O", "T"}
    assert {c["lado"] for c in CASES} == {"ATK", "DEF"}


def test_grade_que_nao_fecha_com_o_placar_nao_e_lida():
    case = CASES[0]
    image = cv2.imread(str(DATA / case["arquivo"]))
    box = np.array(case["caixa_mapa"], np.float32)
    assert timeline_grid(image, box, 0, 0) is None                       # nenhum round jogado
    assert timeline_grid(np.zeros_like(image), box, case["nos"], case["eles"]) is None


def test_o_que_o_nosso_time_fez_com_o_objetivo():
    assert cause.our_objective(WIN, cause.OBJECTIVE, "DEF") == "desativação nossa"
    assert cause.our_objective(WIN, cause.OBJECTIVE, "ATK") == "plant nosso"      # plantamos e explodiu
    assert cause.our_objective(LOSS, cause.OBJECTIVE, "ATK") == "plant nosso"     # plantamos e eles desativaram
    assert cause.our_objective(LOSS, cause.OBJECTIVE, "DEF") == "nada nosso"      # o plant foi deles
    assert cause.our_objective(LOSS, cause.TIME, "ATK") == "nada nosso"           # o tempo acabou: sem plant
    assert cause.our_objective(WIN, cause.TIME, None) == "nada nosso"
    # o losango aparece sempre que houve plant (confirmado pelo analista): a mira garante que não houve
    assert cause.our_objective(WIN, cause.KILLS, "ATK") == "nada nosso"
    assert cause.our_objective(LOSS, cause.KILLS, None) == "nada nosso"
    assert cause.our_objective(WIN, cause.OBJECTIVE, None) is None                # sem lado não dá para saber
    assert cause.our_objective("?", cause.OBJECTIVE, "DEF") is None
    assert cause.our_objective(WIN, None, "DEF") is None


def test_round_perdido_com_a_mira_e_time_eliminado():
    """Perdido com a mira: os 5 morreram. Perdido com a ampulheta: alguém estava vivo. Ganho com
    a mira não diz nada (o adversário pode ter matado um dos dele), e o losango também não
    (depois do plant eles ganham explodindo, desativando ou matando os 5)."""
    assert cause.wiped_out(LOSS, cause.KILLS) is True
    assert cause.wiped_out(LOSS, cause.TIME) is False
    assert cause.wiped_out(LOSS, cause.OBJECTIVE) is None
    assert cause.wiped_out(WIN, cause.KILLS) is None
    assert cause.wiped_out(LOSS, None) is None


# ---------------------------------------------------------------- voto por round

ROUND_S = 200.0


def _banners(pattern, t0=30.0):
    dets = []
    for i, res in enumerate(pattern, start=1):
        dets += [Detection(t0 + (i - 1) * ROUND_S + 0.5 * f,
                           Reading(i, res, 0.85, f"WON ROUND {i}", glow_hue=190.0 if res == WIN else 25.0,
                                   how="texto 'WON'")) for f in range(3)]
    return dets


def _tab(pattern, causes, upto, t, side="ATK", tile=0):
    """Placar (TAB) lido depois do round ``upto``: as células de todos os rounds até ele."""
    played = pattern[:upto]
    return ScoreObs(t, played.count(WIN), played.count(LOSS), "Lair", tile, causes=causes[:upto],
                    cause_results=played, side=side)


def test_voto_da_causa_e_do_lado_por_round():
    pattern, causes = "LLLWWLWWLWLW", "KKTKOTKKKKOK"
    scores = [_tab(pattern, causes, n, 30 + (n - 1) * ROUND_S + 12) for n in range(1, 13)]
    # um placar com o round 1 e o lado lidos errado, e outro com ícones que não deram para ler
    scores.append(_tab(pattern, "OKTKOTKK", 8, 30 + 7 * ROUND_S + 15, side="DEF", tile=1))
    scores.append(_tab(pattern, "?K?KO", 5, 30 + 4 * ROUND_S + 15, side=None, tile=1))
    maps = build_rounds(_banners(pattern), scores)
    rounds = maps[0].rounds
    assert maps[0].letters == pattern
    assert [ev.cause for ev in rounds] == [cause.FROM_LETTER[c] for c in causes]
    assert [ev.side for ev in rounds] == ["ATK"] * 6 + ["DEF"] * 6
    assert rounds[0].cause_votes == (12, 13)        # 13 placares leram o ícone do round 1; um leu outro
    assert rounds[2].cause_votes == (11, 11)        # o "?" não vota
    assert rounds[11].cause_votes == (1, 1)         # o último round só aparece no placar final
    assert cause.our_objective(rounds[4].result, rounds[4].cause, rounds[4].side) == "plant nosso"
    assert cause.our_objective(rounds[10].result, rounds[10].cause, rounds[10].side) == "nada nosso"


def test_a_troca_de_lado_e_depois_do_round_6_com_qualquer_maximo_de_rounds():
    """Os rótulos lidos são os das duas metades de 6 colunas do placar: com o "máximo de rounds"
    da janela em 14 (ou 15, ou 9), o round 7 já é do outro lado, e a prorrogação fica sem lado."""
    pattern = "WLWLWLWLWLWLWL"
    scores = [_tab(pattern, "K" * 14, n, 30 + (n - 1) * ROUND_S + 12) for n in range(1, 15)]
    rounds = build_rounds(_banners(pattern), scores, max_rounds=14)[0].rounds
    assert [ev.side for ev in rounds] == ["ATK"] * 6 + ["DEF"] * 6 + [None, None]
    rounds = build_rounds(_banners(pattern[:9]), scores[:9], max_rounds=9)[0].rounds
    assert [ev.side for ev in rounds] == ["ATK"] * 6 + ["DEF"] * 3


def test_celula_com_outro_resultado_nao_vota_e_empate_nao_decide():
    pattern = "WLW"
    rounds = build_rounds(_banners(pattern))[0].rounds
    scores = [
        ScoreObs(700, 2, 1, causes="KOK", cause_results="WLW", side="ATK"),
        ScoreObs(702, 2, 1, causes="TTT", cause_results="LWW", side="DEF"),   # grade torta nos rounds 1 e 2
    ]
    apply_causes(rounds, scores)
    assert [ev.cause for ev in rounds] == ["kills", "objetivo", None]         # round 3: K x T, empate
    assert [ev.side for ev in rounds] == [None, None, None]                   # ATK x DEF, empate


def test_remake_com_placar_recriado_nao_vota_nos_rounds_antigos():
    """Os rounds refeitos às pressas no jogo recriado têm outros ícones: como na linha do
    tempo, as leituras de depois do remake só valem do round recomeçado em diante."""
    pattern = "WLWL"
    rounds = build_rounds(_banners(pattern))[0].rounds
    scores = [
        ScoreObs(450, 1, 1, causes="OK", cause_results="WL", side="DEF"),     # antes do remake
        ScoreObs(1500, 2, 2, causes="KKKT", cause_results="WLWL", side="DEF"),
        ScoreObs(1502, 2, 2, causes="KKKT", cause_results="WLWL", side="DEF"),
    ]
    apply_causes(rounds, scores, replayed_from=(3, 1000.0))
    assert [ev.cause for ev in rounds] == ["objetivo", "kills", "kills", "tempo"]


def test_sem_causas_nada_muda():
    maps = build_rounds(_banners("WLW"), [ScoreObs(30 + n * ROUND_S + 12, 1, 0) for n in range(1)])
    assert [(ev.cause, ev.side, ev.cause_votes) for ev in maps[0].rounds] == [(None, None, (0, 0))] * 3


# ---------------------------------------------------------------- leituras gravadas

def test_leituras_gravam_e_leem_as_causas():
    scores = [ScoreObs(42.0, 2, 1, "Lair", 3, timeline=("W", "L", "W"), causes="KO?", cause_results="WLW", side="DEF"),
              ScoreObs(50.0, 2, 1, "Lair", 4)]
    data = readings.dump([], scores, max_rounds=12, lobbies=None, in_lobby=None)
    assert data["placares"][0]["causas"] == "KO?" and data["placares"][0]["lado"] == "DEF"
    assert set(data["placares"][1]) == {"t", "us", "them", "map", "tile", "kind", "timeline"}   # como sempre foi
    back = readings.inputs(json.loads(json.dumps(data)))[1]
    assert back == scores


def test_leituras_antigas_sem_causas_montam_como_antes():
    """leituras.json.gz de antes da 0.17.10 (sem "causas"/"lado"): carrega e monta igual; e as
    causas, quando existem, não mudam nenhum resultado."""
    path = Path(__file__).parent / "lives_reais" / "5f_10_28.json.gz"
    data = readings.load(path)
    assert not any("causas" in o or "lado" in o for o in data["placares"])
    maps = readings.replay(data)
    assert all(ev.cause is None and ev.side is None for m in maps for ev in m.rounds)
    before = [(m.name, m.letters, [ev.how for ev in m.rounds]) for m in maps]
    assert [{"nome": m.name or "", "resultado": m.letters} for m in maps][:len(data["conferido"])] == [
        {"nome": e["nome"], "resultado": e["resultado"]} for e in data["conferido"]]
    # as mesmas leituras, agora com ícones e lado em todo placar com linha do tempo
    with_causes = json.loads(json.dumps(data))
    for o in with_causes["placares"]:
        if o.get("timeline"):
            o["causas"], o["causas_wl"], o["lado"] = "K" * len(o["timeline"]), "".join(o["timeline"]), "ATK"
    again = readings.replay(with_causes)
    assert [(m.name, m.letters, [ev.how for ev in m.rounds]) for m in again] == before
    assert any(ev.cause == "kills" for m in again for ev in m.rounds)


# ---------------------------------------------------------------- voto fraco: mostra, mas não decide

def test_placar_de_celulas_todas_iguais_mostra_a_causa_mas_nao_decide():
    """Com as células todas do mesmo resultado (0-3, 2-0, todo placar de depois do round 1) o W/L
    não confere a grade: nas 699 leituras do estudo o ícone saiu errado em 2,7% das células desses
    placares (10% no de depois do round 1) e em 0,09% das dos outros. A causa aparece como antes;
    para as mortes e o Objetivo (``cause.for_decision``) só vale com um placar conferido."""
    pattern = "LLLW"
    uniform = _tab(pattern, "OOK", 3, 650.0, side="DEF")                   # 0-3: células todas iguais
    rounds = build_rounds(_banners(pattern))[0].rounds
    apply_causes(rounds, [uniform])
    assert [ev.cause for ev in rounds] == ["objetivo", "objetivo", "kills", None]      # mostrado como antes
    assert [ev.cause_votes for ev in rounds[:3]] == [(1, 1)] * 3
    assert all(ev.cause_weak for ev in rounds[:3]) and not rounds[3].cause_weak
    assert [cause.for_decision(ev)[0] for ev in rounds] == [None] * 4                  # mas não decide
    # dois placares de células iguais lendo o mesmo ícone (o mesmo erro de grade) também não decidem
    rounds = build_rounds(_banners(pattern))[0].rounds
    apply_causes(rounds, [uniform, _tab(pattern, "OO", 2, 450.0, side="DEF"), _tab(pattern, "KOKK", 4, 850.0, side="DEF")])
    assert [ev.cause for ev in rounds] == ["objetivo", "objetivo", "kills", "kills"]
    assert [ev.cause_votes for ev in rounds] == [(2, 3), (3, 3), (2, 2), (1, 1)]
    # round 1: o losango só veio de placares de células iguais; rounds 2 a 4: o placar 1-3 (conferido) leu o mesmo
    assert [ev.cause_weak for ev in rounds] == [True, False, False, False]
    assert [cause.for_decision(ev)[0] for ev in rounds] == [None, "objetivo", "kills", "kills"]


def test_um_placar_so_nao_decide_o_lado():
    """Um placar sozinho lê o lado errado em 3 a 4% das vezes (10% no de depois do round 1); dois
    iguais, 0,1 a 0,2%. Com um só o lado aparece, mas o losango fica sem dono (como sem o lado)."""
    pattern = "WLWL"
    rounds = build_rounds(_banners(pattern))[0].rounds
    apply_causes(rounds, [_tab(pattern, "OKOK", 4, 850.0, side="DEF")])
    assert [ev.side for ev in rounds] == ["DEF"] * 4 and all(ev.side_weak for ev in rounds)
    assert cause.for_decision(rounds[0]) == ("objetivo", None)
    assert cause.our_objective(rounds[0].result, *cause.for_decision(rounds[0])) is None
    assert cause.our_objective(rounds[1].result, *cause.for_decision(rounds[1])) == "nada nosso"   # a mira não precisa do lado
    rounds = build_rounds(_banners(pattern))[0].rounds
    apply_causes(rounds, [_tab(pattern, "OKOK", 4, 850.0, side="DEF"), _tab(pattern, "OKO", 3, 650.0, side="DEF", tile=1)])
    assert not any(ev.side_weak for ev in rounds)
    assert cause.our_objective(rounds[0].result, *cause.for_decision(rounds[0])) == "desativação nossa"


def test_o_resultado_txt_marca_o_voto_fraco():
    """O ícone e o lado de voto fraco aparecem no resultado.txt como os outros, com a marca de que
    não decidem (senão a linha diz "desativamos a bomba" e a coluna Objetivo fica vazia)."""
    from r6rounds.report import cause_text

    pattern = "WLWL"
    rounds = build_rounds(_banners(pattern))[0].rounds
    apply_causes(rounds, [_tab(pattern, "OKOK", 4, 850.0, side="DEF")])            # um placar só: lado fraco
    assert cause_text(rounds[0]) == "DEF  objetivo: desativamos a bomba  (1 de 1 placares)  [lado com voto fraco: não decide]"
    rounds = build_rounds(_banners(pattern))[0].rounds
    apply_causes(rounds, [_tab(pattern, "OKOK", 4, 850.0, side="DEF"), _tab(pattern, "OKO", 3, 650.0, side="DEF", tile=1)])
    assert cause_text(rounds[0]) == "DEF  objetivo: desativamos a bomba  (2 de 2 placares)"       # voto firme: sem marca
    rounds = build_rounds(_banners("LLLW"))[0].rounds
    apply_causes(rounds, [_tab("LLLW", "OOK", 3, 650.0, side="DEF")])              # 0-3: ícone e lado fracos
    assert cause_text(rounds[2]) == "DEF  kills (ninguém plantou)  (1 de 1 placares)  [ícone e lado com voto fraco: não decidem]"
    assert cause_text(rounds[3]) == "DEF  não lida  [lado com voto fraco: não decide]"


def test_voto_fraco_nao_completa_as_mortes_nem_apaga_o_objetivo():
    """Round perdido com a mira lida só num placar 0-1 (grade não conferida): os 5 não são dados como
    mortos e o Objetivo fica como estava; com um placar conferido (1-1) lendo a mira, sim."""
    from r6rounds import killfeed as KF

    pattern = "LW"
    maps = build_rounds(_banners(pattern), [_tab(pattern, "K", 1, 45.0, side="ATK")])
    assert maps[0].rounds[0].cause == "kills" and maps[0].rounds[0].cause_weak
    KF.decide(maps, [])
    assert maps[0].rounds[0].kills.died == set() and maps[0].rounds[0].kills.objective is None
    maps = build_rounds(_banners(pattern), [_tab(pattern, "K", 1, 45.0, side="ATK"), _tab(pattern, "KK", 2, 245.0, side="ATK")])
    assert maps[0].rounds[0].cause == "kills" and not maps[0].rounds[0].cause_weak
    KF.decide(maps, [])
    assert maps[0].rounds[0].kills.died == set(KF.NAMES) and maps[0].rounds[0].kills.objective == ()


def test_placar_real_com_a_grade_no_espacamento_errado_nao_decide():
    """tests/data/tab_lair_0-3.png (uma tela da grade, 621 px, placar 0-3): as colunas têm 16 px e a
    grade sai com 24 (o pente casa com 1,5x), passa na força mínima e lê "O??" onde as 3 células
    têm o mesmo ícone (com a tela a 500, 600 ou 800 px de largura sai "KKK"). Como as 3 células são
    do mesmo resultado, nada do que essa leitura disser decide."""
    image = cv2.imread(str(DATA.parent / "tab_lair_0-3.png"))
    box = np.array([[169.78, 91.15], [194.14, 91.15], [194.14, 104.38], [169.78, 104.38]], np.float32)   # "LAIR" pelo OCR
    grid = timeline_grid(image, box, 0, 3)
    assert grid is not None and grid.results == "LLL"
    causes, side = read_causes(image, grid)
    rounds = build_rounds(_banners("LLL"))[0].rounds
    apply_causes(rounds, [ScoreObs(650.0, 0, 3, "Lair", causes=causes, cause_results=grid.results, side=side)])
    assert [cause.for_decision(ev) for ev in rounds] == [(None, None)] * 3
