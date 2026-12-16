"""Kill feed da live de uma tela só, lido por OCR (``feedocr``): o texto de cada linha
diz quem matou e quem morreu; com os textos gravados, a conta é refeita sem o vídeo."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from r6rounds import feedocr as FO
from r6rounds import killfeed as KF
from r6rounds.banner import Reading
from r6rounds.rounds import Detection, MatchMap, RoundEvent

DATA = Path(__file__).parent / "data"


@pytest.mark.parametrize("text, killer, victim", [
    # textos de verdade do OCR no M80 10/12 (tela cheia)
    ("GMz.10TFAshn.M80", "GMZ", None),
    ("Kason.1ooTGaveni.MBo", "Kason", None),
    ("Hotancold.1ooT  SavageM8o", "Hotancold", None),
    ("SpirTzi0oTGunnarMBo", "Spiritz", None),
    ("7Gunnar.M80GMz.100T", None, "GMZ"),
    ("SavageMBOFAtam.1ooT", None, "Atom"),
    ("Gaveni.M8oHotancold.iaoT", None, "Hotancold"),          # ".iaoT" é a tag, não a vítima
    ("ODOnncnTuEnEUcED? dfuzr.M8o T  Kason.iooT", None, "Kason"),
    # o nick do Hotancold flutuando no mapa, à esquerda da linha "GMZ.100T [arma] Savage.M80"
    ("35MHotancold.npoTGMz.100TSavage.M80?", "GMZ", None),
    # dois nossos encostados: um matou o outro
    ("Atom.100T Kason.100T", "Atom", "Kason"),
    # M80 10/12 Villa round 10: o ícone do fim da linha lido como letras depois da tag do nosso
    # ("Hli"), com o adversário de tag antes: é a morte do GMZ, não "GMZ matou hli"
    ("dfuzr.M80GMz.100THli", None, "GMZ"),
])
def test_who_killed_and_who_died_come_from_the_line_text(text, killer, victim):
    got = FO.parse(text)
    assert got is not None and (got.killer, got.victim) == (killer, victim)


@pytest.mark.parametrize("text", [
    "cnunTuEpnMpcGaveni.M8ohasfound thebombs",
    "Hotancold.1ooThasfoundthebombs",
    "AnATInNnuAccFriendlyFire turnedoff until Action Phase",
    # as mesmas mensagens com letras trocadas pelo OCR (DZ 10/12 Border round 7, JJ 9/12 Villa
    # round 10, JJ 11/12 Border round 5: viravam kill do Spiritz, kill do Hotancold, morte do GMZ)
    "WiaSpinTz.1o0Thas taundthebambs",
    "Hotannold.tooT has tound thebambs",
    "TolnuseriendyFirelsnovaactiveLioo,GMz.1",
    "PlayerKason.100T has left the game",
    # o aviso "UBISOFT CONNECT" do fim da partida por cima de "GMZ.100T has left the game" (JJ 9/12
    # Villa round 12: virava kill do GMZ)
    "GMZ.1OOThRISOFTCONNECT",
    "Kason.100T was kicked",           # "kicked"/"joined"/"invite"/"friendly" têm "i" (no texto, "l")
    "2FAviatorRoom",                   # "ator" parece "Atom", mas não vem a tag depois
    "TonsoCvcn",
    "",
])
def test_messages_that_are_not_our_kills_are_ignored(text):
    assert FO.parse(text) is None


def _line(t, n=8):
    return KF.Line(0, t, n, [KF.Obs(t + 0.5 * i, 0, [(0.3, False, 0.3, False)] * len(KF.NAMES), (0, False, 0, False))
                             for i in range(4)])


def test_lines_get_scores_from_the_text_and_the_same_kill_counts_once():
    """Cada recorte lido vira uma observação com nota 1 no nome do texto. A mesma kill em duas
    linhas a menos de DUP_S (o rastreio perdeu a linha e achou de novo: M80 10/12 mapa 2 round 4,
    "GMZ.100T Ashn.M80" duas vezes) conta uma vez; outra kill do mesmo jogador conta."""
    lines = [_line(100.0), _line(101.5), _line(103.0), _line(104.0), _line(150.0)]
    texts = [[0, 1, "GMz.10TFAshn.M80", 0.7],
             [1, 1, "GMZ.100TFAshn.M80", 0.7], [1, 3, "IGMz.10OTAshn.M80", 0.7],
             [2, 1, "GMz.100T Savage.M80", 0.7], [2, 3, "GMz.100TSavage.M8o", 0.7],
             [3, 1, "Friendly Fire turned off", 0.7], [3, 3, "", 0.0],
             [4, 1, "7Gunnar.M80GMz.100T", 0.7], [4, 3, "Gunnar.M80GMz.10oT", 0.7]]
    got = FO.feed_lines(lines, texts)
    assert [ln.birth for ln in got] == [100.0, 103.0, 150.0]
    gmz = KF.NAMES.index("GMZ")
    assert all(o.names[gmz][2:] == (1.0, True) and o.names[gmz][:2] == (0.0, False) for o in got[0].obs + got[1].obs)
    assert all(o.names[gmz][:2] == (1.0, True) for o in got[2].obs)
    assert [o.t for o in got[1].obs] == [lines[2].obs[1].t, lines[2].obs[3].t]
    match = MatchMap(1, [RoundEvent(t_start=200.0, t_end=203.0, round_no=1, result="W", how="", confidence=1.0)])
    KF.decide([match], got)
    rk = match.rounds[0].kills
    assert rk.kills == {"GMZ": 2} and rk.died == {"GMZ"} and rk.opening == ("Gomez", "OPK")


def test_a_line_mixing_two_feed_lines_does_not_hide_the_next_one():
    """Linha com recortes de duas linhas do feed (o feed andou): não conta, e não esconde a
    mesma kill lida na linha seguinte (M80 10/12 mapa 1 round 11, a kill do Hotancold)."""
    lines = [_line(100.0), _line(101.5)]
    texts = [[0, 1, "Hotancold.1ooT Savage.M8o", 0.7], [0, 3, "nOnnEnTuEnErUcEn SpiriTz.10oT F Gaveni.M8o", 0.7],
             [1, 1, "Hotancold.1ooT  SavageM8o", 0.7], [1, 3, "Hotancold.10oTSavage.M8oe", 0.7]]
    match = MatchMap(1, [RoundEvent(t_start=200.0, t_end=203.0, round_no=1, result="W", how="", confidence=1.0)])
    KF.decide([match], FO.feed_lines(lines, texts))
    assert match.rounds[0].kills.kills == {"Hotancold": 1}


def test_a_line_seen_only_in_the_neighbor_rows_counts_once():
    """Linha do feed que o rastreio não achou, lida nas faixas vizinhas de 2 recortes (M80 10/12
    Fortress round 10: "Atom.100T [arma] Gaveni.M80" embaixo de "Gaveni.M80 Hotancold.100T"): vira
    uma linha. Lida num recorte só, não conta; a mesma leitura de uma linha rastreada (a vizinha de
    cima, "dfuzr.M80 Kason.100T") também não conta de novo."""
    lines = [_line(100.0), _line(104.0)]
    texts = [[0, 1, "?dfuzr.M80TKason.100T", 0.7], [0, 3, "?dfuzr.M80TKason.100T", 0.7],
             [1, 1, "Gaveni.M8oHotancold.10oT", 0.8], [1, 3, "Gaveni.M8oHotancold.10oT", 0.8]]
    neighbors = [[1, 1, 1, "auzr.M8oeKason.iooo", 0.6],           # a de cima: já rastreada
                 [1, 1, -1, "Atom1ooTGaveniMBo", 0.7], [1, 3, -1, "Atom1ooTGaveniMBo", 0.7],
                 [1, 3, 1, "Spuitz.louTGavenl.eo", 0.5]]           # um recorte só: não conta
    got = FO.feed_lines(lines, texts, neighbors)
    assert len(got) == 3
    extra = got[-1]
    atom = KF.NAMES.index("Atom")
    assert extra.birth == lines[1].obs[1].t and extra.seen == 2
    assert all(o.names[atom][2:] == (1.0, True) for o in extra.obs)
    match = MatchMap(1, [RoundEvent(t_start=110.0, t_end=113.0, round_no=1, result="L", how="", confidence=1.0)])
    KF.decide([match], got)
    rk = match.rounds[0].kills
    assert rk.kills == {"Atom": 1} and rk.died == {"Kason", "Hotancold"}
    # sem as vizinhas, como antes
    KF.decide([match], FO.feed_lines(lines, texts))
    assert match.rounds[0].kills.kills == {}


def test_a_neighbor_read_with_the_enemy_nick_cut_is_the_tracked_kill():
    """DZ 10/12 Border round 12: a linha rastreada "Atom.100T [arma] Kyno.DZ" aparece de novo na
    faixa de cima dos recortes da linha seguinte, num quadro em que o rastreio não guardou a
    posição dela, com a tag curta: "Atom.ooKyno.uz" dá o adversário "no.uz". É a mesma kill (o
    Atom contava 2, e o certo é 1); com outro adversário, é outra kill."""
    lines = [_line(100.0), _line(102.5)]
    texts = [[0, 1, "Atom.iooTKyno.Dz-7", 0.8], [0, 3, "AmOOTKynODZ", 0.6],
             [1, 1, "Nuers.DzEAtom.1ooT", 0.6], [1, 3, "Nues.DzAtom.IOoT", 0.6]]
    cut = [[1, 1, 1, "aAtom.uuRyno.uz", 0.5], [1, 3, 1, "Atom.ooKyno.uz", 0.7]]
    assert len(FO.feed_lines(lines, texts, cut)) == 2
    other = [[1, 1, 1, "aAtom.uuFultz.uz", 0.5], [1, 3, 1, "Atom.ooFultz.uz", 0.7]]
    assert len(FO.feed_lines(lines, texts, other)) == 3


def test_ocr_reads_real_full_screen_crops():
    """Recortes de verdade do M80 10/12 (tela cheia, 1080p): o OCR da faixa do texto de cada
    linha diz quem matou e quem morreu (com o nick flutuando no mapa e "has found the bombs")."""
    from r6rounds.banner import BannerReader

    with np.load(DATA / "feedocr_m80_12_10.npz") as z:
        crops = {k: z[k] for k in z.files}
    texts = FO.read(BannerReader(), crops)
    assert [row[:2] for row in texts] == [[i, int(crops["obs"][i])] for i in range(len(crops["recortes"]))]
    got = [FO.parse(row[2]) for row in texts]
    want = list(zip(crops["quem_matou"], crops["quem_morreu"]))
    assert [(p.killer or "", p.victim or "") if p else ("", "") for p in got] == [tuple(map(str, w)) for w in want]


def test_ocr_reads_the_neighbor_rows_of_real_crops():
    """Recortes de verdade do M80 10/12 (Fortress round 10 e Villa round 5): a linha vizinha que
    o rastreio não achou é lida na faixa de cima ou de baixo do recorte ("Atom.100T [arma]
    Gaveni.M80" embaixo; "Gaveni.M80 [arma] Kason.100T" em cima). Faixa sem texto não passa pelo OCR."""
    from r6rounds.banner import BannerReader

    with np.load(DATA / "feedocr_vizinhas_m80_12_10.npz") as z:
        crops = {k: z[k] for k in z.files}
    got = {(j, side): FO.parse(text) for j, _, side, text, _ in FO.read_neighbors(BannerReader(), crops)}
    assert (0, 1) not in got
    assert (got[(0, -1)].killer, got[(0, -1)].victim) == ("Atom", None)
    assert (got[(1, 1)].killer, got[(1, 1)].victim) == (None, "Kason")


def _won_round(t: float = 300.0) -> MatchMap:
    return MatchMap(1, [RoundEvent(t_start=t, t_end=t + 3, round_no=1, result="W", how="", confidence=1.0)])


def _long_line(t, n=12):
    """Linha vista por bastante tempo: 6 observações guardadas (a última é a do recorte tardio)."""
    return KF.Line(0, t, n, [KF.Obs(t + 0.5 * i, 0, [(0.3, False, 0.3, False)] * len(KF.NAMES), (0, False, 0, False))
                             for i in range(KF.KEEP_OBS)])


def test_a_death_with_nobody_before_the_nick_is_bare():
    """A morte tem o nick de quem matou antes do nosso. Sem ele (``bare``) o texto pode ser o
    marcador do jogador no mapa ou o cartão do jogador assistido; dois nossos encostados também
    (dois marcadores lado a lado: CAG 12/4 Villa round 6, "Kason.100T" e "Atom.100T")."""
    assert FO.parse("Hotancod.ogr").bare and FO.parse("Hotancold.iocr").bare and FO.parse("Kason.100T").bare
    assert FO.parse("eKesOn1OOTEFAtom10OT") == FO.FeedText("Kason", "Atom", bare=True)
    assert not FO.parse("7Gunnar.M80GMz.100T").bare and not FO.parse("dfuzr.M80GMz.100THli").bare
    assert not FO.parse("SpiriTz.1OOTREC.SCARZ").bare


def test_a_bare_death_does_not_count_when_the_player_plays_on():
    """DZ 10/12 Fortress round 2: "Hotancod.ogr" (o marcador do Hotancold no mapa) virava o
    primeiro duelo, 12 s antes da morte do Atom, a do gabarito. Ninguém morre duas vezes: a
    "morte" sem quem matou de quem, mais de REBORN_S depois no round, mata ou morre numa linha
    com o nick de quem matou não era linha do feed. CAG 12/4 Villa round 6: os marcadores do
    Kason e do Atom lado a lado viravam a morte do Atom 2 min antes do primeiro kill (do Kason).
    Sem nada depois, a morte fica (o jogador que morreu sozinho: JJ 9/12 Clubhouse round 1)."""
    lines = [_line(100.0), _line(112.0), _line(130.0), _line(150.0)]
    texts = [[0, 1, "Hotancod.ogr", 0.6], [0, 3, "Hotancold.iocr", 0.6],
             [1, 1, "Nuers.DzEAtom.1ooT", 0.7], [1, 3, "Nues.DzAtom.IOoT", 0.7],
             [2, 1, "Hotancold.1ooT Fultz.DZ", 0.7], [2, 3, "Hotancold.1ooTFultz.DZ", 0.7],
             [3, 1, "Kason.100T", 0.7], [3, 3, "Kason.100T", 0.7]]
    match = _won_round()
    KF.decide([match], FO.feed_lines(lines, texts), single=True)
    rk = match.rounds[0].kills
    assert rk.died == {"Atom", "Kason"} and rk.kills == {"Hotancold": 1} and rk.opening == ("Atom", "OPD")
    # sem o resto do round, a morte sem quem matou é o que há
    KF.decide([match], FO.feed_lines(lines[:1], texts[:2]), single=True)
    assert match.rounds[0].kills.died == {"Hotancold"} and match.rounds[0].kills.opening == ("Hotancold", "OPD")
    # os dois marcadores lado a lado, e os dois jogando depois
    lines = [_line(100.0), _line(220.0), _line(240.0)]
    texts = [[0, 1, "eKesOn1OOTEFAtom10OT", 0.6],
             [1, 1, "Kason.1ooTNina.SCARZ", 0.7], [1, 3, "Kason.1ooTNina.SCARZ", 0.7],
             [2, 1, "Atom.1ooTchibisiuuu", 0.7], [2, 3, "Atom.1ooTchibisiuuu", 0.7]]
    KF.decide([match], FO.feed_lines(lines, texts), single=True)
    rk = match.rounds[0].kills
    assert rk.died == set() and rk.kills == {"Kason": 1, "Atom": 1} and rk.opening == ("Kason", "OPK")


def test_single_screen_round_goes_on_a_little_after_the_banner():
    """Na live de uma tela só a linha do último kill nasce junto com o banner ou logo depois dele
    (DZ 7/12 Bank round 3: três linhas 1,0 s depois; DZ 10/12 Fortress round 4: "Kason.100T
    njr.DZ" 1,0 s depois): a janela do round vai até END_PAD_SINGLE_S depois do banner. Na grade
    continua em END_PAD_S (as telas têm atraso entre elas, e a linha pode ser de depois)."""
    lines = [_line(280.0), _line(301.5)]
    texts = [[0, 1, "GMZ.1OOTFultz.DZ", 0.7], [0, 3, "GMZ.1OOTFultz.DZ", 0.7],
             [1, 1, "Kason.1ooTnjr.DZ", 0.7], [1, 3, "Kason.1ooTnjr.DZ", 0.7]]
    got = FO.feed_lines(lines, texts)
    match = _won_round()
    KF.decide([match], got, single=True)
    assert match.rounds[0].kills.kills == {"GMZ": 1, "Kason": 1}
    KF.decide([match], got)
    assert match.rounds[0].kills.kills == {"GMZ": 1}
    assert KF.END_PAD_SINGLE_S > KF.END_PAD_S and KF.SINGLE_TAIL_S >= KF.END_PAD_SINGLE_S - KF.END_PAD_S


def _roster_lines():
    """Três kills no "REC.SCARZ" espalhadas pela live: o nick entra no elenco (ROSTER_MIN leituras)."""
    lines = [_line(1000.0), _line(2000.0), _line(3000.0)]
    texts = [[j, k, "Atom.1ooTREC.SCARZ", 0.7] for j in range(3) for k in (1, 3)]
    return lines, texts


def test_the_same_enemy_dies_only_once():
    """CAG 12/4 Villa round 1: "SpiriTz.100T REC.SCARZ" nasce, o jogador abre o TAB (o painel
    tapa o nick de quem matou) e, 1,5 s depois, a linha renasce lida "SpIrITz.1OOTED REC.SCARZ":
    "edrec.scarz" tem 3 diferenças do "rec.scarz" nas 5 primeiras letras, o filtro de linha
    repetida não pegava e o Spiritz saía com 2 kills (6 no round). O adversário é o mesmo nick do
    elenco: é uma kill só. Outro jogador nosso, ou o mesmo nick mais de ROSTER_S depois (outro
    round), é outra kill."""
    lines, texts = _roster_lines()
    lines += [_line(270.5), _line(272.0)]
    texts += [[3, 1, "SpiriTz.1OOTREC.SCARZ", 0.7],
              [4, 1, "ATKDEFFEDREC.SCARZ", 0.6], [4, 3, "SpIrITz.1OOTED REC.SCARZ", 0.6]]
    assert not FO._same_read(FO.parse("SpiriTz.1OOTREC.SCARZ"), FO.parse("SpIrITz.1OOTED REC.SCARZ"))
    got = FO.feed_lines(lines, texts)
    assert sorted(ln.birth for ln in got) == [270.5, 1000.0, 2000.0, 3000.0]
    match = _won_round(273.0)
    KF.decide([match], got, single=True)
    assert match.rounds[0].kills.kills == {"Spiritz": 1}
    # a mesma leitura mais de ROSTER_S depois é outra kill (outro round)
    lines[4] = _line(270.5 + FO.ROSTER_S + 1.0)
    assert len(FO.feed_lines(lines, texts)) == 5
    # sem o nick no elenco (lido menos de ROSTER_MIN vezes), fica como antes
    assert len(FO.feed_lines(lines[3:], [[j - 3, k, t, n] for j, k, t, n in texts[6:]])) == 2


def test_two_enemies_with_alike_nicks_are_two_kills():
    """DZ 12/10: "Kyno.DZ" e "J9O.DZ". Só pelas letras, "jodz" cabe em "kynodz" com uma troca, e
    com isso 5 rounds perdiam uma kill (o Spiritz matando os dois em 7,5 s). O elenco guarda os
    algarismos, e nick curto só vale escrito igual."""
    lines = [_line(1000.0 * i) for i in range(1, 7)] + [_line(100.0), _line(107.5)]
    texts = [[j, k, "Atom.1ooTKyno.DZ" if j < 3 else "Atom.1ooTJ9O.DZ", 0.7] for j in range(6) for k in (1, 3)]
    texts += [[6, 1, "SpiriTz.100T Kyno.DZ", 0.7], [6, 3, "SpiriTz.100TKyno.DZ", 0.7],
              [7, 1, "SpiriTz.100TJ9O.DZ", 0.7], [7, 3, "SpiriTz.100T rJ9O.DZ", 0.7]]
    match = _won_round(110.0)
    KF.decide([match], FO.feed_lines(lines, texts), single=True)
    assert match.rounds[0].kills.kills == {"Spiritz": 2}
    assert FO.roster(["kyno.dz"] * 5 + ["j9o.dz"] * 4 + ["tj9o.dz"] * 3 + ["kyno.oz"] * 3 + ["nuers.dz"] * 2) == [
        "kynodz", "j9odz"]
    # a sigla do time lida de outro jeito é o mesmo nick (com lixo antes, também); letra diferente
    # no meio do nick pode ser outro jogador, e os dois ficam no elenco
    assert FO.roster(["panbazou.cg"] * 5 + ["panbazou.c9"] * 4 + ["tpanbazou.c9"] * 3) == ["panbazoucg"]
    assert FO.roster(["nlna.scarz"] * 5 + ["nlno.scarz"] * 4) == ["nlnascarz", "nlnoscarz"]
    assert FO.roster_nick("nlno.scarz7", ["nlnascarz", "nlnoscarz"]) == "nlnoscarz"
    # o pedaço que cabe em dois nicks aceitos não toma o lugar de nenhum
    assert FO.roster(["kyno.dz"] * 5 + ["j9o.dz"] * 4 + ["o.dz"] * 3) == ["kynodz", "j9odz"]
    nicks = ["kynodz", "j9odz", "recscarz"]
    assert FO.roster_nick("kymo.dz", nicks) == "kynodz" and FO.roster_nick("rj9o.dz", nicks) == "j9odz"
    assert FO.roster_nick("jo.dz", nicks) is None and FO.roster_nick("edrec.scarz", nicks) == "recscarz"
    # o nick aceito com lixo dá lugar à leitura mais curta dele
    assert FO.roster(["trec.scarz"] * 4 + ["rec.scarz"] * 3) == ["recscarz"]


def test_the_late_crop_reads_the_line_the_scoreboard_covered():
    """CAG 12/4 Villa round 12: o último kill ("Atom.100T REC.SCARZ") nasce junto com o banner, o
    jogador abre o TAB e o painel cobre o nick de quem matou nos dois primeiros recortes da linha
    ("ATKDEFLREC.SCARZ"); 2,5 s depois de nascer a linha está inteira de novo, e é o recorte
    tardio (CROP_OBS_LATE) que dá a kill. Só vale quando os dois primeiros não deram nada."""
    late = KF.CROP_OBS_LATE[0]
    lines = [_long_line(280.0), _long_line(301.0)]
    texts = [[0, 1, "Atom.1ooTchibisiuuu", 0.7], [0, 3, "Atom.1ooTchibisiuuu", 0.7],
             [1, 1, "ATKDEFLREC.SCARZ", 0.6], [1, 3, "ATKDEFLREC.SCARZ", 0.6], [1, late, "AtOm.1OOTREC.SCARZ", 0.7]]
    match = _won_round()
    KF.decide([match], FO.feed_lines(lines, texts), single=True)
    assert match.rounds[0].kills.kills == {"Atom": 2}
    # sem o recorte tardio (leituras de antes da 0.17.12), como antes
    KF.decide([match], FO.feed_lines(lines, texts[:4]), single=True)
    assert match.rounds[0].kills.kills == {"Atom": 1}
    # a linha que os primeiros recortes já leram não muda com o tardio (outra linha no lugar dela)
    texts = texts[:2] + [[0, late, "GMZ.1OOTFultz.DZ", 0.7]]
    KF.decide([match], FO.feed_lines(lines[:1], texts), single=True)
    assert match.rounds[0].kills.kills == {"Atom": 1}
    # a kill do recorte tardio que outra linha já deu não conta de novo
    lines = [_long_line(301.0), _long_line(302.5)]
    texts = [[0, 1, "ATKDEFLREC.SCARZ", 0.6], [0, late, "AtOm.1OOTREC.SCARZ", 0.7],
             [1, 1, "Atom.1OOTREC.SCARZ", 0.7], [1, 3, "Atom.1OOTREC.SCARZ", 0.7]]
    KF.decide([match], FO.feed_lines(lines, texts), single=True)
    assert match.rounds[0].kills.kills == {"Atom": 1}


def test_a_message_line_read_with_swapped_letters_is_still_the_message():
    """DZ 10/12 Kafe round 12: "GMZ.100T has left the game" (o GMZ saindo, depois do 5º kill do
    time) lido certo nos dois primeiros recortes e apagando no tardio, "GMztooThaseteame": a
    leitura do tardio virava a 6ª kill do time, do GMZ. A linha que já foi lida como a mensagem de
    um nick nosso não dá kill nem morte desse nick."""
    late = KF.CROP_OBS_LATE[0]
    lines = [_long_line(280.0), _long_line(301.0)]
    texts = [[0, 1, "Atom.1ooTchibisiuuu", 0.7], [0, 3, "Atom.1ooTchibisiuuu", 0.7],
             [1, 1, "GMz.1ooThasleftthegame", 0.7], [1, 3, "GMz.1ooThasleftthegame", 0.7],
             [1, late, "GMztooThaseteame", 0.6]]
    assert FO.parse(texts[-1][2]) == FO.FeedText("GMZ", None, "haseteame")      # sozinho, passa por kill
    match = _won_round()
    KF.decide([match], FO.feed_lines(lines, texts), single=True)
    assert match.rounds[0].kills.kills == {"Atom": 1}
    # a mensagem de outro nick na linha não esconde a kill lida nela (só a do mesmo nick)
    texts = texts[:2] + [[1, 1, "Kyno.Dz has left thegame", 0.7], [1, 3, "GMz.1ooTKyno.Dz", 0.7]]
    KF.decide([match], FO.feed_lines(lines, texts), single=True)
    assert match.rounds[0].kills.kills == {"Atom": 1, "GMZ": 1}


def test_a_death_only_in_the_late_crop_is_not_read():
    """O recorte tardio é para a linha cujo nick de quem matou ficou atrás do painel do TAB: só a
    kill do nosso vale nele (a vítima, na direita, já aparece nos primeiros recortes). M80 10/12
    Villa round 3: o aviso "DROPPED THE DEFUSER" no lugar da linha nos primeiros recortes e, no
    tardio, a linha seguinte entrando com "Atom.100T" na ponta: virava a morte do Atom, que fez as
    5 kills do round e não morreu."""
    late, later = KF.CROP_OBS_LATE[:2]
    lines = [_long_line(280.0)]
    texts = [[0, 1, "DDODDEnTUEnECUSED", 0.5], [0, 3, "DDOnnEntuEnEcsED", 0.5],
             [0, late, "DDonnEnTuEnEcusEDA", 0.5], [0, later, "DnonncnTuEnEcuecnOAtom.looT", 0.5]]
    assert FO.parse(texts[-1][2]) == FO.FeedText(None, "Atom", "")
    match = _won_round()
    KF.decide([match], FO.feed_lines(lines, texts), single=True)
    assert match.rounds[0].kills is None or "Atom" not in match.rounds[0].kills.died
    # na leitura do vídeo, a "morte" do tardio não encerra os tardios da linha: o seguinte é lido
    crops = {"recortes": np.full((5, 58, 875), 30, np.uint8), "linha": np.zeros(5, int),
             "obs": np.array([1, 3, late, later, KF.CROP_OBS_LATE[2]]), "t": np.arange(5.0),
             "tela": np.zeros(5, int), "pos": np.zeros(5, int)}
    reader = _FakeReader(["ATKDEFLREC.SCARZ", "ATKDEFLREC.SCARZ", "DnonncnTuEnEcuecnOAtom.looT",
                          "AtOm.1OOTREC.SCARZ", "nada"])
    texts = FO.read(reader, crops)
    assert reader.calls == 4 and texts[-1][2] == "AtOm.1OOTREC.SCARZ"


class _FakeReader:
    def __init__(self, texts):
        self.texts, self.calls = list(texts), 0

    def recognize(self, image):
        self.calls += 1
        return self.texts.pop(0), 0.9


def test_the_late_crop_is_only_read_when_the_first_ones_gave_nothing():
    """O OCR do recorte tardio só roda na linha cujos primeiros recortes não deram kill nem morte
    (a leitura não fica mais lenta), e os tardios não lidos saem do kills_linhas.npz."""
    late = KF.CROP_OBS_LATE[0]
    crops = {"recortes": np.full((6, 58, 875), 30, np.uint8), "linha": np.array([0, 0, 0, 1, 1, 1]),
             "obs": np.array([1, 3, late, 1, 3, late]), "t": np.arange(6.0), "tela": np.zeros(6, int),
             "pos": np.zeros(6, int), "barras": np.zeros((2, 4, 4, 3), np.uint8), "barra_linha": np.array([0, 1])}
    reader = _FakeReader(["Atom.1ooTchibisiuuu", "Atom.1ooTchibisiuuu", "ATKDEFLREC.SCARZ", "ATKDEFLREC.SCARZ",
                          "AtOm.1OOTREC.SCARZ"])
    texts = FO.read(reader, crops)
    assert reader.calls == 5 and [(j, k) for j, k, _, _ in texts] == [(0, 1), (0, 3), (1, 1), (1, 3), (1, late)]
    assert texts[-1][2] == "AtOm.1OOTREC.SCARZ"
    kept = FO.keep_read(crops, texts)
    assert kept["obs"].tolist() == [1, 3, 1, 3, late] and kept["linha"].tolist() == [0, 0, 1, 1, 1]
    assert len(kept["recortes"]) == len(kept["t"]) == 5 and len(kept["barras"]) == 2
    assert FO.keep_read(kept, texts) is kept
    # as faixas vizinhas do recorte tardio não são lidas
    reader = _FakeReader(["x"] * 20)
    bright = dict(crops, recortes=np.full((6, 58, 875), 255, np.uint8))
    assert all(k != late for _, k, _, _, _ in FO.read_neighbors(reader, bright)) and reader.calls == 8


def _lost_round(reason: str, t: float = 300.0) -> RoundEvent:
    reading = Reading(1, "L", 0.9, "LOST ROUND 1", "", reason, None, "")
    return RoundEvent(t_start=t, t_end=t + 3, round_no=1, result="L", how="", confidence=1.0,
                      readings=[Detection(t, reading)])


def test_your_team_has_been_eliminated_means_all_five_died():
    """Round perdido com "YOUR TEAM HAS BEEN ELIMINATED" no banner: os 5 morreram, mesmo os que
    o feed não mostrou (M80 10/12 mapa 1 round 12, a morte do Spiritz). Com outro motivo (bomba,
    tempo) ou sem motivo lido, só as mortes do feed."""
    lines = [_line(250.0, n=4)]
    lines[0].obs = [KF.Obs(250.0 + 0.5 * i, 0, [(1.0, True, 0.0, False) if w == "Atom" else (0.0, False, 0.0, False)
                                               for w in KF.NAMES], (0, False, 0, False)) for i in range(4)]
    for reason, died, wiped in [("YOURTEAM HASBEENELIMINATED", set(KF.NAMES), ["GMZ", "Hotancold", "Spiritz", "Kason"]),
                                ("FAILED TO DISARM A BOMB", {"Atom"}, []), ("", {"Atom"}, [])]:
        match = MatchMap(1, [_lost_round(reason)])
        KF.decide([match], lines)
        rk = match.rounds[0].kills
        assert rk.died == died and rk.wiped == wiped
        assert ("mortes só pelo banner (time eliminado): GMZ, Hotancold, Spiritz, Kason" in rk.text()) == bool(wiped)
        assert rk.opening == ("Atom", "OPD")


def _death(who: str, t: float) -> KF.Line:
    return KF.Line(0, t, 4, [KF.Obs(t + 0.5 * i, 0, [(1.0, True, 0.0, False) if w == who else (0.0, False, 0.0, False)
                                                     for w in KF.NAMES], (0, False, 0, False)) for i in range(4)])


def test_single_screen_lost_round_with_our_last_death_at_the_banner_means_all_five_died():
    """Live de uma tela só: round perdido em que a última morte nossa no feed nasce junto com o
    banner foi o time eliminado, mesmo sem o motivo lido (M80 10/12 Fortress round 3: o OCR não
    leu a morte do GMZ; a do Atom, a última, nasceu no banner). Com a última morte LAST_DEATH_S+
    antes do banner, com outro motivo lido (acabou o tempo) ou numa live da grade, só as mortes
    do feed."""
    for last, reason, single, died in [
            (299.5, "", True, set(KF.NAMES)), (300.0, "", True, set(KF.NAMES)),
            # motivo lido pela metade (DZ 10/12 Kafe round 2, SESH 16/06): é o "ELIMINATED"
            (300.0, "NATEL", True, set(KF.NAMES)), (300.0, "BEENELIMINATEL", True, set(KF.NAMES)),
            (297.0, "", True, {"Atom", "GMZ"}),
            (299.5, "FAILED TO DISARM A BOMB", True, {"Atom", "GMZ"}),
            (299.5, "", False, {"Atom", "GMZ"})]:
        match = MatchMap(1, [_lost_round(reason)])
        KF.decide([match], [_death("Atom", 250.0), _death("GMZ", last)], single=single)
        rk = match.rounds[0].kills
        assert rk.died == died, (last, reason, single)
        assert rk.wiped == (["Hotancold", "Spiritz", "Kason"] if len(died) == 5 else [])
        assert rk.opening == ("Atom", "OPD")
    # a linha da morte do GMZ (4 s antes) renascida uma fileira abaixo junto com o banner, quando
    # entra uma linha nova (uma kill nossa no fim do tempo): não é a última morte
    match = MatchMap(1, [_lost_round("")])
    KF.decide([match], [_death("Atom", 250.0), _death("GMZ", 296.0), _death("GMZ", 300.0)], single=True)
    assert match.rounds[0].kills.died == {"Atom", "GMZ"} and match.rounds[0].kills.wiped == []
    # round ganho: nada muda
    won = _lost_round("")
    won.result = "W"
    match = MatchMap(1, [won])
    KF.decide([match], [_death("Atom", 250.0), _death("GMZ", 299.5)], single=True)
    assert match.rounds[0].kills.died == {"Atom", "GMZ"}


def test_the_round_icon_of_the_scoreboard_says_if_all_five_died():
    """O ícone do round na linha do tempo do placar (TAB): perdido com a mira, os 5 morreram, mesmo
    os que o feed não mostrou (na grade e na tela cheia); perdido com a ampulheta (o tempo acabou),
    ninguém é completado, nem pela última morte no banner da live de uma tela só; perdido com o
    losango ou sem o ícone, vale o que já valia. JJ 12/11 (grade): Labs rounds 4, 5, 7 e 8 e Lair
    round 11 (mira) com os 5 mortos; Lair round 7 (ampulheta) com o Spiritz vivo."""
    def decided(cause, single, deaths=(("Atom", 250.0), ("GMZ", 299.5)), reason="", result="L", side=None):
        ev = _lost_round(reason)
        ev.result, ev.cause, ev.side = result, cause, side
        KF.decide([MatchMap(1, [ev])], [_death(w, t) for w, t in deaths], single=single)
        return ev.kills.died, ev.kills.wiped

    everyone = set(KF.NAMES)
    for single in (False, True):
        assert decided("kills", single) == (everyone, ["Hotancold", "Spiritz", "Kason"])
        assert decided("tempo", single) == ({"Atom", "GMZ"}, [])
        assert decided("kills", single, result="W") == ({"Atom", "GMZ"}, [])       # ganho: não diz nada
        # o motivo lido no banner continua valendo
        assert decided("tempo", single, reason="YOUR TEAM HAS BEEN ELIMINATED")[0] == everyone
    # sem o ícone, ou com o losango do plant deles: a regra da última morte no banner (só na tela cheia)
    assert decided(None, True)[0] == everyone and decided(None, False)[0] == {"Atom", "GMZ"}
    assert decided("objetivo", True, side="DEF")[0] == everyone
    assert decided("objetivo", False, side="DEF")[0] == {"Atom", "GMZ"}
    # plant nosso que eles desativaram: o round acaba na desativação, a regra não vale
    assert decided("objetivo", True, side="ATK")[0] == {"Atom", "GMZ"}


def test_the_round_summary_says_where_the_completed_deaths_came_from():
    """O resumo do round (resultado.txt) diz de onde vieram as mortes que o feed não mostrou: do
    ícone do placar (a mira, sem o motivo lido no banner) ou do banner (o motivo lido nele, mesmo
    com a mira; ou a última morte junto com ele, na live de uma tela só)."""
    def text(reason, cause, single, last=250.0):
        ev = _lost_round(reason)
        ev.cause = cause
        KF.decide([MatchMap(1, [ev])], [_death("Atom", 240.0), _death("GMZ", last)], single=single)
        return ev.kills.text()

    names = "(time eliminado): Hotancold, Spiritz, Kason"
    for single in (False, True):
        assert f"mortes só pelo ícone do placar {names}" in text("", "kills", single)
        assert f"mortes só pelo banner {names}" in text("YOUR TEAM HAS BEEN ELIMINATED", "kills", single)
        assert f"mortes só pelo banner {names}" in text("YOUR TEAM HAS BEEN ELIMINATED", None, single)
    assert f"mortes só pelo banner {names}" in text("", None, True, last=299.5)
    assert "mortes só" not in text("", "tempo", True, last=299.5)


def test_single_screen_objective_comes_from_the_scoreboard_icon():
    """Live de uma tela só (sem a barra de cima das 5 telas): o Objetivo vem do ícone do round e
    do nosso lado. Mira, ampulheta ou plant deles: ninguém. Plant ou desativação nossa: alguém do
    time, sem saber quem ("?"). Sem o ícone ou sem o lado: não lido."""
    def decided(result, cause, side):
        ev = _lost_round("")
        ev.result, ev.cause, ev.side = result, cause, side
        KF.decide([MatchMap(1, [ev])], [_death("Atom", 250.0)], single=True)
        return ev.kills.objective

    assert decided("W", "kills", "ATK") == () and decided("L", "tempo", "ATK") == ()
    assert decided("L", "objetivo", "DEF") == ()                       # eles plantaram
    assert decided("W", "objetivo", "ATK") == (None, "plant")
    assert decided("L", "objetivo", "ATK") == (None, "plant")          # plantamos e eles desativaram
    assert decided("W", "objetivo", "DEF") == (None, "defuse")
    assert decided("W", None, "ATK") is None and decided("W", "objetivo", None) is None


def test_the_reason_read_on_the_banner_beats_the_scoreboard_icon():
    """O motivo lido no banner do próprio round vale mais que o ícone do placar (uma célula de
    uns 15x10 px, que pode sair trocada): "DEFUSER DISABLED" num round ganho é desativação nossa
    mesmo com a mira lida; "FAILED TO PROTECT THE DEFUSER" num round perdido é plant nosso que
    eles desativaram, e a mira lida não mata os 5."""
    def decided(result, reason, cause, side):
        ev = _lost_round(reason)
        ev.result, ev.cause, ev.side = result, cause, side
        KF.decide([MatchMap(1, [ev])], [_death("Atom", 250.0)], single=True)
        return ev.kills

    assert decided("W", "DEFUSER DISABLED", "kills", "DEF").objective == (None, "defuse")
    assert decided("W", "DEFUSER DISABLED", None, None).objective == (None, "defuse")
    rk = decided("L", "FAILED TO PROTECT THE DEFUSER", "kills", "ATK")
    assert rk.objective == (None, "plant") and rk.died == {"Atom"} and not rk.wiped
    rk = decided("L", "", "kills", "ATK")                              # sem o motivo, a mira manda
    assert rk.objective == () and rk.died == set(KF.NAMES)


def test_another_reason_read_on_the_banner_beats_the_crosshair_icon():
    """Os outros motivos lidos no banner que não são eliminação também valem mais que a mira:
    "FAILED TO DISARM A BOMB" (acabou o tempo: alguém estava vivo; no Liquid 11/3 Lair round 6,
    lido "FAILED TODISPRMA BOMB", 4 mortos no gabarito de ``tests/kills_reais``) e "FAILED TO
    DISABLE THE DEFUSER" (o desativador deles terminou) não completam os 5, na grade e na tela
    cheia. Sem o motivo, ou com a eliminação lida, a mira continua mandando."""
    def decided(reason, cause, single, last=250.0):
        ev = _lost_round(reason)
        ev.cause = cause
        KF.decide([MatchMap(1, [ev])], [_death("Atom", 240.0), _death("GMZ", last)], single=single)
        return ev.kills.died, ev.kills.wiped

    for single in (False, True):
        for reason in ("FAILED TO DISARM A BOMB", "FAILEDTODISARMABOMB", "FAILED TODISPRMA BOMB",
                       "FAILED TO DISABLE THE DEFUSER"):
            for cause in ("kills", "tempo", None):
                for last in (250.0, 299.5):
                    assert decided(reason, cause, single, last) == ({"Atom", "GMZ"}, []), (reason, cause, single, last)
        assert decided("", "kills", single)[0] == set(KF.NAMES)
        assert decided("YOUR TEAM HAS BEEN ELIMINATED", "kills", single)[0] == set(KF.NAMES)
