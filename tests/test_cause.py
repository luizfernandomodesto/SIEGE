"""Causa de cada round pelo ícone da linha do tempo do placar (TAB) e o nosso lado pelos rótulos ATK/DEF."""

import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from r6rounds import cause, readings
from r6rounds import rounds as rounds_module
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
    # os placares 0-1, 0-2 e 0-3 (células todas iguais) não votam onde há placar conferido
    assert rounds[0].cause_votes == (9, 10)         # 10 placares conferidos leram o ícone do round 1; um leu outro
    assert rounds[2].cause_votes == (10, 10)        # o "?" não vota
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


def test_placar_com_celula_de_outro_resultado_nao_vota_em_nada_e_empate_nao_decide():
    pattern = "WLW"
    rounds = build_rounds(_banners(pattern))[0].rounds
    scores = [
        ScoreObs(700, 2, 1, causes="KOK", cause_results="WLW", side="ATK"),
        ScoreObs(702, 2, 1, causes="TTT", cause_results="LWW", side="DEF"),   # grade torta nos rounds 1 e 2
    ]
    apply_causes(rounds, scores)
    # o placar torto não vota nem no round 3, em que a célula dele tem o resultado certo, nem no lado
    assert [(ev.cause, ev.cause_votes) for ev in rounds] == [("kills", (1, 1)), ("objetivo", (1, 1)), ("kills", (1, 1))]
    assert [ev.side for ev in rounds] == ["ATK"] * 3
    rounds = build_rounds(_banners(pattern))[0].rounds
    apply_causes(rounds, scores[:1] + [ScoreObs(702, 2, 1, causes="KOT", cause_results="WLW", side="DEF")])
    assert [ev.cause for ev in rounds] == ["kills", "objetivo", None]         # round 3: K x T, empate
    assert [ev.side for ev in rounds] == [None, None, None]                   # ATK x DEF, empate


def test_placar_deslocado_uma_coluna_nao_inventa_plant():
    """JJ 12/11 Labs (análise da 0.17.10; rounds LWWLLWLLWWWW, o analista conferiu: só o round 10
    (GMZ) e o 12 (Atom) tiveram plant nosso). O placar 6-5 de t=6066 saiu com a grade deslocada uma
    coluna: células WLWWLLWLLWW, ícones TOKKKKK?KKO, lado ATK (os certos: LWWLLWLLWWW, OKKKKKKKKOK,
    DEF). Como os rounds 10 e 11 foram os dois ganhos, a célula do round 11 (com o losango do
    round 10) tinha o resultado certo e votava sozinha: "plantou: ?" num round que acabou na
    eliminação. Um placar com qualquer célula de outro resultado não vota em round nenhum."""
    from r6rounds import killfeed as KF

    pattern = "LWWLLWLLWWWW"
    good = [_tab(pattern, "OKKKKKKKKO", 10, t, side="DEF") for t in (5808.5, 5843.0, 5884.0)]
    shifted = ScoreObs(6066.0, 6, 5, "Nighthaven Labs", 0, causes="TOKKKKK?KKO", cause_results="WLWWLLWLLWW", side="ATK")
    maps = build_rounds(_banners(pattern), good + [shifted])
    rounds = maps[0].rounds
    assert maps[0].letters == pattern
    assert (rounds[9].cause, rounds[9].cause_votes) == ("objetivo", (3, 3))   # sem o voto de "mira" do deslocado
    assert rounds[10].cause is None and cause.for_decision(rounds[10])[0] is None
    assert [ev.side for ev in rounds] == ["DEF"] * 6 + ["ATK"] * 6            # 3 placares; o ATK do deslocado não conta
    KF.decide(maps, [])
    assert rounds[10].kills.objective is None                                  # como sem o ícone: não lido
    # o mesmo placar lido direito vota
    straight = ScoreObs(6066.0, 6, 5, "Nighthaven Labs", 0, causes="OKKKKKKKKOK", cause_results=pattern[:11], side="DEF")
    rounds = build_rounds(_banners(pattern), good + [straight])[0].rounds
    assert (rounds[10].cause, rounds[10].cause_votes) == ("kills", (1, 1)) and not rounds[10].cause_weak


def test_placar_de_jogo_recriado_sem_remake_visto_vota_do_round_seguinte_em_diante():
    """Shopify 6/4 Bank (junho, análise da 0.17.10; os placares abaixo são os que o programa leu
    no vídeo): rounds WLLWWWLWWWLW. Depois dos placares W e WL veio um remake que o programa não
    viu (sem lobby no vídeo), com o placar recriado: os rounds 1 a 3 refeitos às pressas (LLW, o
    mesmo 1-2 de WLL) e, do round 4 em diante, os rounds jogados. Na primeira versão da regra do
    placar torto todos esses placares saíam (a causa e o lado do mapa inteiro sumiam, e os rounds
    perdidos na eliminação ficavam sem as 5 mortes); antes dela, a célula refeita do round 2 votava
    (losango num round que não foi esse). Agora votam só as células do round 4 em diante, dos
    placares com pelo menos 3 rounds jogados depois dos refeitos, com W e L (aqui, os de 7, 10
    e 11 células: três momentos do jogo com a mesma primeira célula que vale)."""
    pattern = "WLLWWWLWWWLW"
    before = [ScoreObs(7614.5, 1, 0, "Bank", causes="K", cause_results="W"),
              ScoreObs(7836.0, 1, 1, "Bank", causes="K?", cause_results="WL")]
    recreated = [("LLWW", "??O?", "DEF", 9064.5), ("LLWWW", "?OO?K", "DEF", 9326.5),
                 ("LLWWWW", "OOOKKK", "DEF", 9571.0), ("LLWWWWL", "OOOKKKK", "DEF", 9878.0),
                 ("LLWWWWLWWW", "O?OKKKKKOK", "DEF", 10519.0), ("LLWWWWLWWW", "OOOKKKKKOK", None, 10622.5),
                 ("LLWWWWLWWW", "O?OKKKKKOK", "DEF", 10635.0), ("LLWWWWLWWWL", "OOOKKKKKOKK", "DEF", 10766.5)]
    after = [ScoreObs(t, cells.count(WIN), cells.count(LOSS), "Bank", causes=icons, cause_results=cells, side=side)
             for cells, icons, side, t in recreated]
    rounds = build_rounds(_banners(pattern))[0].rounds
    apply_causes(rounds, before + after)
    assert [(ev.cause, ev.cause_votes) for ev in rounds] == [
        ("kills", (1, 1)), (None, (0, 0)), (None, (0, 0)), ("kills", (5, 5)), ("kills", (5, 5)), ("kills", (5, 5)),
        ("kills", (5, 5)), ("kills", (4, 4)), ("objetivo", (4, 4)), ("kills", (4, 4)), ("kills", (1, 1)), (None, (0, 0))]
    assert [ev.side for ev in rounds] == ["DEF"] * 6 + ["ATK"] * 6
    assert cause.for_decision(rounds[6]) == ("kills", "ATK")       # round 7, perdido na eliminação
    assert cause.for_decision(rounds[10]) == ("kills", "ATK")      # round 11, idem


def test_jogo_recriado_so_com_placares_de_dois_momentos_do_jogo():
    """Um placar sozinho que parece de jogo recriado (as primeiras células com o mesmo placar dos
    rounds em outra ordem, e as outras batendo) pode ser o de outro jogo do mapa ou uma grade lida
    com o espaçamento errado que bateu por acaso; lido três vezes, continua sendo um só. Só vota
    quando um placar de outro momento do jogo (outro número de células) dá a mesma primeira célula
    que vale. Os placares são os do Shopify 6/4 Bank."""
    pattern = "WLLWWWLWWWLW"

    def board(cells, icons, t):
        return ScoreObs(t, cells.count(WIN), cells.count(LOSS), "Bank", causes=icons, cause_results=cells, side="DEF")

    same_moment = [board("LLWWWWLWWW", "OOOKKKKKOK", t) for t in (10519.0, 10622.5, 10635.0)]
    rounds = build_rounds(_banners(pattern))[0].rounds
    apply_causes(rounds, same_moment)
    assert [ev.cause for ev in rounds] == [None] * 12 and [ev.side for ev in rounds] == [None] * 12
    rounds = build_rounds(_banners(pattern))[0].rounds
    apply_causes(rounds, same_moment + [board("LLWWWWLWWWL", "OOOKKKKKOKK", 10766.5)])
    assert [(ev.cause, ev.cause_votes) for ev in rounds[3:11]] == [
        ("kills", (4, 4))] * 5 + [("objetivo", (4, 4)), ("kills", (4, 4)), ("kills", (1, 1))]
    assert [ev.cause for ev in rounds[:3]] == [None] * 3           # os rounds refeitos às pressas não votam
    assert [ev.side for ev in rounds] == ["DEF"] * 6 + ["ATK"] * 6


def test_jogo_recriado_dois_placares_com_comecos_diferentes_se_desmentem():
    """Num jogo recriado os rounds refeitos às pressas são sempre os mesmos: todo placar dele
    mostra o mesmo começo. Dois placares de momentos diferentes que dão a mesma primeira célula
    que vale (o round 5) com começos DIFERENTES (LWWL num, WWLL no outro, os dois com o 2-2 dos
    rounds WLLW) não são do mesmo jogo recriado: são grades tortas que bateram por acaso, e um
    não confirma o outro (antes confirmava: os rounds 5 a 9 ganhavam os ícones deles, e o mapa,
    o lado). Com o mesmo começo nos dois, votam."""
    pattern = "WLLWLWWLWLWW"

    def board(begin, icons, n, t, side):
        cells = begin + pattern[4:n]
        return ScoreObs(t, cells.count(WIN), cells.count(LOSS), "Bank", causes=icons, cause_results=cells, side=side)

    def voted(boards):
        rounds = build_rounds(_banners(pattern))[0].rounds
        apply_causes(rounds, boards)
        return [(ev.round_no, ev.cause, ev.cause_votes) for ev in rounds if ev.cause], rounds[0].side

    a, b = board("LWWL", "TTTTOOOO", 8, 1700.0, "ATK"), board("WWLL", "OOOOTTTTT", 9, 1900.0, "DEF")
    assert voted([a]) == ([], None) and voted([b]) == ([], None)       # um placar sozinho nunca basta
    assert voted([a, b]) == ([], None)                                 # começos diferentes: se desmentem
    same = board("LWWL", "TTTTOOOOK", 9, 1900.0, "ATK")                # outro momento, o MESMO começo
    assert voted([a, same]) == ([(5, "objetivo", (2, 2)), (6, "objetivo", (2, 2)), (7, "objetivo", (2, 2)),
                                 (8, "objetivo", (2, 2)), (9, "kills", (1, 1))], "ATK")


def test_jogo_recriado_com_os_rounds_refeitos_na_mesma_ordem_nao_vota_nos_refeitos(monkeypatch):
    """Weibo 5/6 Border (maio, leitura da 0.17.27; os placares abaixo são os que o programa leu no
    vídeo): rounds LWWWLWLLWLWW. A partida foi recriada em 3-2 sem lobby no vídeo (o round 6 levou
    19 minutos) e, com os rounds refeitos na MESMA ordem, o W/L das células não muda: o
    ``_recreated_from`` não vê. Os placares de depois mostram o losango (rounds refeitos plantando)
    nos rounds 1 a 5, onde os de antes mostravam a mira, e davam desativação nossa nos rounds 2, 3
    e 4, que o analista conferiu no vídeo: não teve nada. Agora eles votam só do round 6 em diante
    (``rounds._refilled``)."""
    pattern = "LWWWLWLLWLWW"

    def board(icons, t):
        cells = pattern[:len(icons)]
        return ScoreObs(t, cells.count(WIN), cells.count(LOSS), "Border", causes=icons, cause_results=cells)

    boards = [board("K", 6844.0), board("KK?", 7295.0), board("KKK", 7339.5), board("KKKK", 7468.5),
              board("KKKK", 7506.0), board("KKKKO", 7677.0),
              # recriada: daqui em diante o começo é enchimento
              board("OOOOO", 8654.5), board("OOOOOK", 8829.0), board("OOOOOKK", 9077.5), board("OOOO?KK", 9273.0),
              board("?OOOOKKK", 9326.0), board("OOOOOKKKO", 9662.5), board("OOOOOKKKOKO", 10030.5),
              board("OOOO?KKKO?OO", 10250.5)]

    def voted():
        rounds = build_rounds(_banners(pattern))[0].rounds
        apply_causes(rounds, boards)
        return [(ev.cause, ev.cause_votes) for ev in rounds]

    assert voted() == [("kills", (3, 3))] * 4 + [("objetivo", (1, 1)), ("kills", (7, 7)), ("kills", (6, 6)),
                                                 ("kills", (4, 4)), ("objetivo", (3, 3)), ("kills", (1, 1)),
                                                 ("objetivo", (2, 2)), ("objetivo", (1, 1))]
    # sem a regra (até a 0.17.30), os losangos do enchimento ganhavam os rounds 1 a 4
    monkeypatch.setattr(rounds_module, "REFILLED_MIN_O", 99)
    assert [c for c, _ in voted()[:5]] == ["objetivo"] * 5


def test_losango_de_verdade_com_uma_mira_lida_num_placar_so_nao_e_enchimento():
    """Outlast 6/4 Consulate (junho, sem recriação): o round 2 foi o plant do Spiritz e só o placar
    2-0 de 6683,5 s (células WW, grade não conferida) leu a mira nele; os 11 placares de depois, o
    losango. Um placar só, sem a grade conferida, não desmente o começo dos outros. E o "?" não
    desmente: os placares "OO?OOTK" leram "?" na mira do round 3. Com a mira do round 2 lida em
    dois momentos do jogo, aí sim os placares de depois só votariam do round 3 em diante."""
    pattern = "WWLLLLWWWWWW"

    def board(icons, t):
        cells = pattern[:len(icons)]
        return ScoreObs(t, cells.count(WIN), cells.count(LOSS), "Consulate", causes=icons, cause_results=cells)

    boards = [board("O", 6496.0), board("?K", 6683.5), board("OO", 6759.5), board("OO", 6760.0),
              board("OOK", 6923.5), board("OOKO", 7209.0), board("OOKO", 7258.5), board("OOKO", 7445.0),
              board("OO?OOTK", 7891.0), board("OO?OOTKK", 8065.5), board("OOKOOTKKK", 8241.0),
              board("OO?OOTKKK", 8292.0), board("OOKOOTKKKKK", 8771.0), board("OOKOOTKKKKK", 8780.0)]

    def voted(boards):
        rounds = build_rounds(_banners(pattern))[0].rounds
        apply_causes(rounds, boards)
        return [ev.cause for ev in rounds[:6]]

    assert voted(boards) == ["objetivo", "objetivo", "kills", "objetivo", "objetivo", "tempo"]
    assert voted(boards + [board("?K", 6700.0)])[:2] == ["objetivo", "kills"]


def test_placar_deslocado_duas_colunas_num_fim_que_alterna_nao_passa_por_jogo_recriado():
    """Rounds LLLWLWLWLW: lido duas colunas antes, o placar de depois do round 10 sai LWLLLWLWLW
    (e o de depois do round 9, WLLLLWLWL): as 4 primeiras células têm o mesmo 1-3 dos rounds em
    outra ordem e, como o fim do mapa alterna W e L, as outras batem todas com os rounds, com W
    e L. Pareciam dois placares de jogo recriado, de dois momentos do jogo; com os ícones dois
    rounds atrás, o round 10 (eliminação) ganhava o losango do plant do round 8, firme. Células
    que são os próprios rounds deslocados 1 a 3 colunas não são de jogo recriado."""
    from r6rounds.rounds import _recreated_from, _shifted

    pattern, icons = "LLLWLWLWLW", "KKOKKKKOKK"
    good = [_tab(pattern, icons, n, 30 + (n - 1) * ROUND_S + 12) for n in range(4, 10)]
    early = [ScoreObs(30 + 8 * ROUND_S + 20, 3, 6, "Lair", causes="??KKOKKKK", cause_results="WLLLLWLWL", side="DEF"),
             ScoreObs(30 + 9 * ROUND_S + 20, 4, 6, "Lair", causes="??KKOKKKKO", cause_results="LWLLLWLWLW", side="DEF")]
    assert all(o.cause_results[2:] == pattern[:len(o.cause_results) - 2] for o in early)     # duas colunas antes
    rounds = build_rounds(_banners(pattern))[0].rounds
    apply_causes(rounds, good + early)
    assert [ev.cause for ev in rounds] == [cause.FROM_LETTER[c] for c in icons[:9]] + [None]
    assert rounds[4].cause_votes == (5, 5)                 # só os 5 placares certos votam no round 5
    assert [ev.side for ev in rounds] == ["ATK"] * 6 + ["DEF"] * 4          # o lado dos deslocados não conta
    results = list(pattern)
    assert _shifted("LWLLLWLWLW", results, 0) and _recreated_from("LWLLLWLWLW", results, 0, 4) is None
    # duas colunas DEPOIS (as duas últimas células são o que sobrou à direita da grade), igual
    late = pattern[2:] + "LW"
    assert late == "LWLWLWLWLW" and _shifted(late, results, 0)
    assert _recreated_from(late, results, 0, 2) is None
    # o do Shopify 6/4 Bank não é deslocamento nenhum
    shopify = list("WLLWWWLWWWL")
    assert not _shifted("LLWWWWLWWWL", shopify, 0) and _recreated_from("LLWWWWLWWWL", shopify, 0, 3) == 3


def test_round_sem_decisao_nao_deixa_o_placar_passar_por_jogo_recriado():
    """Rounds WLLLWWWL com o 5 e o 8 sem decisão (WLLL?WW?): lido uma coluna antes, o placar final
    sai LWLLLWWW. A troca de L para W ficava escondida no round sem decisão: as duas primeiras
    células pareciam rounds refeitos (LW, o mesmo 1-1 de WL) e as outras batiam com os rounds
    decididos, com W e L; o round 6 ganhava o losango do round 5. As células de depois dos
    rounds refeitos têm que bater com rounds decididos, todas; e o round sem decisão não
    desmente um deslocamento."""
    from r6rounds.rounds import _recreated_from, _shifted

    results = list("WLLL?WW?")
    assert _shifted("LWLLLWWW", results, 0)
    assert _recreated_from("LWLLLWWW", results, 0, 2) is None
    pattern, icons = "WLLLWWWL", "KKKKOKKK"
    for moments in (1, 2):
        rounds = build_rounds(_banners(pattern))[0].rounds
        for i in (4, 7):
            rounds[i].result = "?"
        shifted = [ScoreObs(30 + 7 * ROUND_S + 12 + n, 4, 4, "Lair", causes="?KKKKOKK", cause_results="LWLLLWWW",
                            side="DEF") for n in range(moments)]
        apply_causes(rounds, [_tab(pattern, icons, n, 30 + (n - 1) * ROUND_S + 12) for n in (3, 4)] + shifted)
        assert [ev.cause for ev in rounds] == ["kills"] * 4 + [None] * 4
    # depois de um remake visto (as leituras de depois dele valem do round 4 em diante), igual:
    # rounds WLWWLL?WW, placar de depois do remake (WWL refeitos + os jogados) lido uma coluna antes
    pattern, icons = "WLWWLLWWW", "KKKKKKOKK"
    rounds = build_rounds(_banners(pattern))[0].rounds
    rounds[6].result = "?"
    t_remake = 30 + 3 * ROUND_S + 12
    before = [_tab(pattern, icons, n, 30 + (n - 1) * ROUND_S + 12) for n in (2, 3)]
    after = ScoreObs(30 + 8 * ROUND_S + 12, 6, 3, "Lair", causes="?OOOKKKOK", cause_results="WWWLWLLWW", side="ATK")
    apply_causes(rounds, before + [after], replayed_from=(4, t_remake))
    assert [ev.cause for ev in rounds[3:]] == [None] * 6          # o round 8 não ganha o plant do round 7
    assert _recreated_from("WWWLWLLWW", [ev.result for ev in rounds], 3, 5) is None


def test_placar_de_outro_jogo_do_mapa_nao_vota():
    """Cenário montado (os resultados são os do M80 10/12 Villa, que teve remake; na leitura real
    esse placar sai de cena antes do ``apply_causes``): um placar 3-3 de outro jogo (células
    LLWWLW) no mesmo mapa que os rounds WLWLLW... Só as células dos rounds 2 e 6 têm o resultado
    do round de agora, e votavam com os ícones do outro jogo."""
    pattern = "WLWLLWWLWWLW"
    old_game = ScoreObs(6158.5, 3, 3, "Villa", 0, causes="OOOOKK", cause_results="LLWWLW", side="DEF")
    now = [_tab(pattern, "KKKKKK", 6, t, side="ATK") for t in (8000.0, 8002.0)]
    rounds = build_rounds(_banners(pattern, t0=6500.0), [old_game] + now)[0].rounds
    assert [(ev.cause, ev.cause_votes) for ev in rounds[:6]] == [("kills", (2, 2))] * 6
    assert [ev.side for ev in rounds] == ["ATK"] * 6 + ["DEF"] * 6


def test_placar_conferido_vale_mais_que_os_de_celulas_iguais():
    """DZ 7/12 Bank (análise da 0.17.10): os placares 1-0, 2-0 e 3-0 (células todas iguais, grade
    sem conferência) leram losango nos rounds 1 a 3; o 6-1, com W e L, leu mira. Com um placar de
    grade conferida votando no round, só os conferidos votam; sem nenhum, votam os outros e o voto
    é fraco (aparece, mas não decide)."""
    pattern = "WWWLWWWW"
    scores = [ScoreObs(171.5, 1, 0, causes="O", cause_results="W"),
              ScoreObs(367.0, 2, 0, causes="OO", cause_results="WW"),
              ScoreObs(617.5, 3, 0, causes="OO?", cause_results="WWW"),
              ScoreObs(1562.0, 6, 1, causes="KKKKKTO", cause_results="WWWLWWW", side="DEF")]
    rounds = build_rounds(_banners(pattern))[0].rounds
    apply_causes(rounds, scores)
    assert [(ev.cause, ev.cause_votes, ev.cause_weak) for ev in rounds[:3]] == [("kills", (1, 1), False)] * 3
    rounds = build_rounds(_banners(pattern))[0].rounds
    apply_causes(rounds, scores[:3])
    assert [(ev.cause, ev.cause_votes, ev.cause_weak) for ev in rounds[:3]] == [
        ("objetivo", (3, 3), True), ("objetivo", (2, 2), True), (None, (0, 0), False)]


def test_placar_de_ate_3_celulas_nao_vota_com_um_maior():
    """JJ 9/12 Bank (análise da 0.17.10): os placares 1-1, 1-1 e 1-2, de grade conferida, leram
    losango no round 2, e os de 5 células ou mais, mira (a barra de cima não mostra plant nesse
    round). Com um placar de 4 células ou mais votando no round, só esses votam; só com os de até
    3 células o voto é fraco (aparece, mas não decide), conferida a grade ou não."""
    pattern = "LWLLLW"
    small = [ScoreObs(3789.0, 1, 1, causes="?O", cause_results="LW"),
             ScoreObs(3843.5, 1, 1, causes="?O", cause_results="LW"),
             ScoreObs(4082.0, 1, 2, causes="?O?", cause_results="LWL")]
    big = [ScoreObs(4662.5, 1, 4, causes="OKKKO", cause_results="LWLLL", side="DEF"),
           ScoreObs(4683.0, 2, 4, causes="OKKKOK", cause_results="LWLLLW", side="DEF")]
    rounds = build_rounds(_banners(pattern))[0].rounds
    apply_causes(rounds, small + big)
    assert [(ev.cause, ev.cause_votes, ev.cause_weak) for ev in rounds[:2]] == [
        ("objetivo", (2, 2), False), ("kills", (2, 2), False)]
    rounds = build_rounds(_banners(pattern))[0].rounds
    apply_causes(rounds, small)
    assert [(ev.cause, ev.cause_votes, ev.cause_weak) for ev in rounds[:2]] == [
        (None, (0, 0), False), ("objetivo", (3, 3), True)]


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
    apply_causes(rounds, [uniform, _tab(pattern, "OO", 2, 450.0, side="DEF")])
    assert [(ev.cause, ev.cause_votes) for ev in rounds[:2]] == [("objetivo", (2, 2))] * 2
    assert all(ev.cause_weak for ev in rounds[:3]) and [cause.for_decision(ev)[0] for ev in rounds] == [None] * 4
    # com um placar conferido (1-3) lendo o round, só ele vota: no round 1 a mira dele vale contra os
    # dois losangos dos placares de células iguais
    rounds = build_rounds(_banners(pattern))[0].rounds
    apply_causes(rounds, [uniform, _tab(pattern, "OO", 2, 450.0, side="DEF"), _tab(pattern, "KOKK", 4, 850.0, side="DEF")])
    assert [ev.cause for ev in rounds] == ["kills", "objetivo", "kills", "kills"]
    assert [ev.cause_votes for ev in rounds] == [(1, 1)] * 4
    assert [ev.cause_weak for ev in rounds] == [False] * 4
    assert [cause.for_decision(ev)[0] for ev in rounds] == ["kills", "objetivo", "kills", "kills"]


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
    apply_causes(rounds, [_tab(pattern, "OKOK", 4, 850.0, side="DEF"), _tab(pattern, "OKOK", 4, 870.0, side="DEF", tile=1)])
    assert cause_text(rounds[0]) == "DEF  objetivo: desativamos a bomba  (2 de 2 placares)"       # voto firme: sem marca
    rounds = build_rounds(_banners("LLLW"))[0].rounds
    apply_causes(rounds, [_tab("LLLW", "OOK", 3, 650.0, side="DEF")])              # 0-3: ícone e lado fracos
    assert cause_text(rounds[2]) == "DEF  kills (ninguém plantou)  (1 de 1 placares)  [ícone e lado com voto fraco: não decidem]"
    assert cause_text(rounds[3]) == "DEF  não lida  [lado com voto fraco: não decide]"


def test_planilha_tem_a_coluna_side_entre_o_round_e_o_mapa(tmp_path):
    """Pedido do analista: a planilha de resultado diz se o round foi de Ataque ou de Defesa, numa
    coluna "Side" entre o Round e o Mapa (como a coluna Side da planilha dele). Vem dos rótulos do
    placar (TAB), só com voto firme (dois placares ou mais): com um placar só o lado sai errado
    em 1 de cada 10 a 25 leituras, e a célula fica vazia (sem os bans do mapa: ver o teste de
    baixo); na prorrogação também."""
    from test_links import _xlsx

    from r6rounds.report import (SHEET_HEADER, _column_letter, combined_rows, read_sheet, sheet_rows, sheet_tsv,
                                 side_value, write_outputs, write_sheet)
    from r6rounds.video import VideoSource

    assert SHEET_HEADER[:5] == ("Adversário", "Round", "Side", "Mapa", "Resultado")
    pattern = "LLLWWLWWLWLW"
    scores = [_tab(pattern, "K" * 12, n, 30 + (n - 1) * ROUND_S + 12, side="DEF") for n in range(4, 13)]
    maps = build_rounds(_banners(pattern), scores)
    maps[0].rounds[0].before_recording = True          # o lado é o da metade: vale para o round fora do vídeo
    rows = sheet_rows(maps)
    assert [r.side for r in rows] == ["Defesa"] * 6 + ["Ataque"] * 6
    assert rows[0].note == "NOT IN THE VOD" and rows[0].side == "Defesa"
    assert [line.split("\t")[1:4] for line in sheet_tsv(maps).splitlines()][5:7] == [
        ["6", "Defesa", "Lair"], ["7", "Ataque", "Lair"]]
    source = VideoSource(path=tmp_path / "v.mp4", title="vs JJ - 12/11", date="2026-12-11")
    out = write_outputs(source, maps, tmp_path / "resultados" / "jj")
    again = read_sheet(out / "planilha.xlsx")
    assert [r.side for r in again] == [r.side for r in rows] and again[11].score == "6x6"
    assert [r.side for r in combined_rows(tmp_path / "resultados")] == [r.side for r in rows]
    # um placar só (voto fraco): o lado aparece no resultado.txt, e a Side fica vazia
    weak = build_rounds(_banners(pattern), scores[:1])
    assert weak[0].rounds[0].side == "DEF" and weak[0].rounds[0].side_weak
    assert side_value(weak[0].rounds[0]) == "" and [r.side for r in sheet_rows(weak)] == [""] * 12
    # sem placar nenhum com o lado, vazia; e na prorrogação (os rótulos são das duas metades de 6)
    assert [r.side for r in sheet_rows(build_rounds(_banners(pattern)))] == [""] * 12
    long = "WLWLWLWLWLWLWL"
    boards = [_tab(long, "K" * 14, n, 30 + (n - 1) * ROUND_S + 12) for n in range(1, 15)]
    overtime = sheet_rows(build_rounds(_banners(long), boards, max_rounds=14))
    assert [r.side for r in overtime] == ["Ataque"] * 6 + ["Defesa"] * 6 + ["", ""]
    # planilha de vídeo de versão antiga (sem a coluna Side): lida do mesmo jeito, com a Side vazia
    old = [title for title in SHEET_HEADER if title not in ("Side", "Gabarito placar")]
    cells = [(f"{_column_letter(i)}1", title, "s", None) for i, title in enumerate(old)]
    cells += [("A2", "JJ", "s", None), ("B2", "1", "n", None), ("C2", "Labs", "s", None), ("D2", "W", "s", None)]
    _xlsx(tmp_path / "antiga.xlsx", [("Rounds", cells)])
    [row] = read_sheet(tmp_path / "antiga.xlsx")
    assert (row.round, row.map, row.result, row.side, row.score_check) == (1, "Labs", "W", "", "")
    write_sheet(maps, tmp_path / "nova.xlsx")
    assert [r.side for r in read_sheet(tmp_path / "nova.xlsx")] == ["Defesa"] * 6 + ["Ataque"] * 6


def test_side_sem_o_lado_do_placar_vem_da_fase_de_bans():
    """Em 3 dos 101 mapas de junho e dezembro o placar não deu o lado e a Side ficava vazia: DZ 12/10
    Kafe (tela única, nenhum placar com os rótulos), Packer 6/5 Lair (um placar só, voto fraco, e
    errado: ATK onde foi Defesa) e DZ 12/7 Bank (um placar só). Nos três a fase de bans dizia o lado
    certo: é o mesmo lado que põe os bans nas colunas da planilha (no tempo em que defendemos, os
    nossos bans são atacantes), e bateu com a coluna Side do analista em todos os 98 mapas de junho,
    novembro e dezembro em que deu para comparar. Sem o lado firme do placar, a Side vem dela."""
    from r6rounds.bans import MapBans
    from r6rounds.report import SIDE_MIN_BANS, side_values, sheet_rows

    # values: nossos 1-3 e deles 1-3 do 1º tempo, nossos 4-6 e deles 4-6 do 2º
    def_first = ["SNA", "YIN", "GLA", "AZA", "SMO", "MIR", "WAM", "NOO", "KAI", "MON", "GRIM", "ACE"]
    atk_first = def_first[6:] + def_first[:6]
    pattern = "LLLWWLWWLWLW"

    def rows(bans, scores=(), text=pattern, **kwargs):
        maps = build_rounds(_banners(text), list(scores), **kwargs)
        maps[0].bans = bans
        assert [r.side for r in sheet_rows(maps)] == side_values(maps[0])
        return side_values(maps[0])

    assert rows(MapBans(def_first, True)) == ["Defesa"] * 6 + ["Ataque"] * 6
    assert rows(MapBans(atk_first, False)) == ["Ataque"] * 6 + ["Defesa"] * 6
    # a prorrogação fica vazia, como com o placar; e o round fora do vídeo tem o lado da metade
    assert rows(MapBans(def_first, True), text="WLWLWLWLWLWLWL", max_rounds=14) == (
        ["Defesa"] * 6 + ["Ataque"] * 6 + ["", ""])
    short = build_rounds(_banners("WLWLWLWW"))
    short[0].bans, short[0].rounds[0].before_recording = MapBans(atk_first, False), True
    assert [(r.note, r.side) for r in sheet_rows(short)][:1] == [("NOT IN THE VOD", "Ataque")]
    assert side_values(short[0]) == ["Ataque"] * 6 + ["Defesa"] * 2
    # Packer 6/5 Lair: um placar só leu ATK (voto fraco, não decide) e os bans dizem Defesa
    one_board = [_tab(pattern, "K" * 12, 4, 30 + 3 * ROUND_S + 12, side="ATK")]
    weak = build_rounds(_banners(pattern), one_board)
    assert weak[0].rounds[0].side == "ATK" and weak[0].rounds[0].side_weak
    assert rows(MapBans(def_first, True), one_board) == ["Defesa"] * 6 + ["Ataque"] * 6
    # o placar com voto firme é o que vale, mesmo com os bans dizendo outra coisa
    boards = [_tab(pattern, "K" * 12, n, 30 + (n - 1) * ROUND_S + 12, side="ATK") for n in range(4, 13)]
    assert rows(MapBans(def_first, True), boards) == ["Ataque"] * 6 + ["Defesa"] * 6
    # poucos bans lidos não dizem o lado: com menos de SIDE_MIN_BANS a Side fica vazia
    few = lambda n: MapBans(def_first[:n] + ["?"] * (12 - n), True)  # noqa: E731
    assert rows(few(SIDE_MIN_BANS)) == ["Defesa"] * 6 + ["Ataque"] * 6
    assert rows(few(SIDE_MIN_BANS - 1)) == [""] * 12
    # "-" (não baniu) e a sigla dos dois lados (SEN) não contam
    assert rows(MapBans(["SNA", "YIN", "GLA", "-", "SEN", "?"] + ["?"] * 6, True)) == [""] * 12
    # um ban do outro lado desmente a fase de bans inteira (não acontece na leitura de hoje, que só
    # procura operador do lado da fileira): vazia
    assert rows(MapBans(["AZA"] + def_first[1:], True)) == [""] * 12
    # fase de bans que não decidiu o lado, ou não lida: vazia
    assert rows(MapBans(def_first, None)) == [""] * 12 and rows(None) == [""] * 12


def test_voto_fraco_nao_completa_as_mortes_nem_apaga_o_objetivo():
    """Round perdido com a mira lida só num placar 0-1 (grade não conferida): os 5 não são dados como
    mortos e o Objetivo fica como estava; com um placar conferido de 4 células (2-2) lendo a mira,
    sim. O conferido de até 3 células (1-1) também é voto fraco."""
    from r6rounds import killfeed as KF

    pattern = "LWLW"
    maps = build_rounds(_banners(pattern), [_tab(pattern, "K", 1, 45.0, side="ATK")])
    assert maps[0].rounds[0].cause == "kills" and maps[0].rounds[0].cause_weak
    KF.decide(maps, [])
    assert maps[0].rounds[0].kills.died == set() and maps[0].rounds[0].kills.objective is None
    maps = build_rounds(_banners(pattern), [_tab(pattern, "K", 1, 45.0, side="ATK"), _tab(pattern, "KK", 2, 245.0, side="ATK")])
    assert maps[0].rounds[0].cause == "kills" and maps[0].rounds[0].cause_weak
    KF.decide(maps, [])
    assert maps[0].rounds[0].kills.died == set() and maps[0].rounds[0].kills.objective is None
    maps = build_rounds(_banners(pattern), [_tab(pattern, "K", 1, 45.0, side="ATK"),
                                            _tab(pattern, "KKKK", 4, 30 + 3 * ROUND_S + 15, side="ATK")])
    assert maps[0].rounds[0].cause == "kills" and not maps[0].rounds[0].cause_weak
    KF.decide(maps, [])
    assert maps[0].rounds[0].kills.died == set(KF.NAMES) and maps[0].rounds[0].kills.objective == ()


def test_placar_real_de_celulas_iguais_tem_a_grade_certa_e_nao_decide():
    """tests/data/tab_lair_0-3.png (uma tela da grade, 621 px, placar 0-3): as colunas têm 16 px e a
    grade saía com 24 (o pente casava com 1,5x), passava na força mínima e lia "O??" onde as 3
    células têm o mesmo ícone, a mira. Com o espaçamento conferido pelas marcas das 14 colunas sai
    a leitura certa; como as 3 células são do mesmo resultado, ela continua sem decidir."""
    image = cv2.imread(str(DATA.parent / "tab_lair_0-3.png"))
    box = np.array([[169.78, 91.15], [194.14, 91.15], [194.14, 104.38], [169.78, 104.38]], np.float32)   # "LAIR" pelo OCR
    grid = timeline_grid(image, box, 0, 3)
    assert grid is not None and grid.results == "LLL" and abs(grid.pitch - 15.8) < 0.5
    causes, side = read_causes(image, grid)
    assert (causes, side) == ("KKK", "ATK")
    rounds = build_rounds(_banners("LLL"))[0].rounds
    apply_causes(rounds, [ScoreObs(650.0, 0, 3, "Lair", causes=causes, cause_results=grid.results, side=side)])
    assert [cause.for_decision(ev) for ev in rounds] == [(None, None)] * 3


@pytest.mark.parametrize("scale", [1.0, 1 / 3, 2 / 9], ids=["uma_tela_so", "grade_em_1080p", "grade_em_720p"])
def test_placar_de_depois_do_round_1_em_tela_cheia(scale):
    """Print do TAB de uma live de uma tela só (tela cheia), placar 0-1, só a faixa do nome do mapa
    até o fim das colunas: com uma célula jogada a grade saía com 71 px onde as colunas têm 48 (as
    linhas entre as metades pesavam mais que os losangos), o ícone "?" e o lado sem ler."""
    image = cv2.imread(str(DATA / "m80_10_12_fortress_0_1.png"))
    box = np.array([[3.27, 52.47], [162.87, 52.47], [162.87, 90.68], [3.27, 90.68]], np.float32) * scale   # "FORTRESS" pelo OCR
    if scale != 1.0:
        image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    grid = timeline_grid(image, box, 0, 1)
    assert grid is not None and abs(grid.pitch / scale - 48.0) < 2.0
    assert (grid.results, *read_causes(image, grid)) == ("L", "O", "DEF")
