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


def test_a_feed_line_pushed_down_by_a_new_kill_of_the_same_player_is_not_a_repeat():
    """C9 5/12 Clubhouse round 11 (lido igual na 0.17.12 e na 0.17.14): o Spiritz mata "Centir.C9"
    e, 1 s depois, "Rexen.C9". A linha nova entra em cima; o rastreio fica preso ao lugar de cima
    (o recorte 1 lê Centir, o 3 lê Rexen) e a linha do Centir, que desceu, nasce de novo uma
    posição abaixo, entre os dois recortes. Ela não é repetição da kill do Centir: são duas kills.
    Uma linha que só desce de posição (sem outra nascendo embaixo dela) continua uma kill só."""
    def line(t, pos, n=6):
        return KF.Line(0, t, n, [KF.Obs(t + 0.5 * i, pos, [(0.3, False, 0.3, False)] * len(KF.NAMES),
                                        (0, False, 0, False)) for i in range(n)])

    lines = [line(2431.0, 0), line(2432.0, 1)]
    texts = [[0, 1, "SpinTz.10oTTCentir.ce7", 0.71], [0, 3, "SpiriTz.10oTTRexen.ce7", 0.71],
             [1, 1, "Spiritz.iooTTcentir.cg?", 0.67], [1, 3, "SpirTz10oTTCentir.C9?", 0.69]]
    match = MatchMap(1, [RoundEvent(t_start=2494.0, t_end=2497.0, round_no=11, result="W", how="", confidence=1.0)])
    KF.decide([match], FO.feed_lines(lines, texts), single=True)
    assert match.rounds[0].kills.kills == {"Spiritz": 2}
    # a linha de baixo nascida antes do 1º recorte com o Centir, ou na mesma posição: repetição
    for low in (line(2431.0, 1), line(2432.0, 0)):
        KF.decide([match], FO.feed_lines([lines[0], low], texts), single=True)
        assert match.rounds[0].kills.kills == {"Spiritz": 1}
    # o mesmo adversário nos dois recortes (sem troca): repetição, como antes
    same = [texts[0], [0, 3, "SpiriTz.10oTTCentir.C9", 0.71]] + texts[2:]
    KF.decide([match], FO.feed_lines(lines, same), single=True)
    assert match.rounds[0].kills.kills == {"Spiritz": 1}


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


def test_friendly_fire_and_suicide_lines_never_become_our_kills():
    """O fogo amigo no feed: quem matou e a vítima do MESMO time. Nosso matando nosso é a morte
    da vítima e nenhuma kill (DZ 10/12 Border round 7, "GMZ.100T -> Atom.100T"), mesmo com a sigla
    antiga de um dos nossos (na janela de transferências o jogador só muda a sigla quando é
    anunciado: em maio, "Kason.SSG" e "hotancold.M80"). Adversário matando adversário ("Brask.XY
    -> Rivo.XY", nicks inventados) não tem nick nosso: não é kill nem morte nossa. O nosso sozinho na linha (morreu
    sozinho: queda, o próprio explosivo) é a morte dele."""
    assert FO.parse("Atom.100T Kason.SSG") == FO.FeedText("Atom", "Kason", bare=True)
    assert FO.parse("Kason.SSG Atom.100T") == FO.FeedText("Kason", "Atom", bare=True)
    assert FO.parse("hotancold.M80 Kason.SSG") == FO.FeedText("Hotancold", "Kason", bare=True)
    assert FO.parse("Brask.XY Rivo.XY") is None and FO.parse("aBrask.XyRivo.Xy") is None
    lines = [_line(100.0), _line(130.0), _line(150.0), _line(170.0)]
    texts = [[0, 1, "GMZ.100T Atom.100T", 0.7], [0, 3, "GMZ.1ooTAtom.1ooT", 0.7],
             [1, 1, "Kason.SSG Hotancold.M80", 0.7], [1, 3, "Kason.SSGHotancold.M80", 0.7],
             [2, 1, "Brask.XY Rivo.XY", 0.7], [2, 3, "aBrask.XyRivo.Xy", 0.7],
             [3, 1, "Spiritz.100T Fultz.DZ", 0.7], [3, 3, "SpiriTz.1ooTFultz.DZ", 0.7]]
    match = _won_round()
    KF.decide([match], FO.feed_lines(lines, texts), single=True)
    rk = match.rounds[0].kills
    assert rk.kills == {"Spiritz": 1} and rk.died == {"Atom", "Hotancold"}


def _opening(lines, texts, neighbors=None):
    match = _won_round()
    KF.decide([match], FO.feed_lines(lines, texts, neighbors), single=True,
              their_tk=FO.their_teamkills(lines, texts))
    return match.rounds[0]


def test_our_teamkill_as_the_first_line_is_the_opd_of_the_victim():
    """Regra do analista: TK do nosso time como 1ª kill do round = OPD para quem morreu pelo TK
    (DZ 10/12 Kafe round 6: "Kason.100T [arma] Hotancold.100T", no gabarito "Hotancold OPD").
    Quem matou não ganha kill nem o primeiro duelo, também com a sigla antiga de um dos dois (na
    janela de transferências: "Kason.SSG", "hotancold.M80"; os nossos são achados pelo nome, sem
    a sigla). Depois da 1ª linha, o fogo amigo não muda o primeiro duelo."""
    lines = [_line(100.0), _line(130.0)]
    teamkill = [[0, 1, "Kason.1ooTT Hotancold.10oT", 0.7], [0, 3, "Kason.10oTTHotancold.10oT", 0.7]]
    kill = [[1, 1, "Spiritz.100T Brask.XY", 0.7], [1, 3, "SpiriTz.1ooTBrask.XY", 0.7]]
    rk = _opening(lines, teamkill + kill).kills
    assert rk.opening == ("Hotancold", "OPD") and rk.kills == {"Spiritz": 1} and rk.died == {"Hotancold"}
    assert rk.their_teamkill is None and KF.round_notes(_opening(lines, teamkill + kill)) == []
    for text, victim in (("Atom.100T Kason.SSG", "Kason"), ("Kason.SSG hotancold.M80", "Hotancold"),
                         ("hotancold.M80 GMZ.100T", "Gomez")):
        rk = _opening(lines, [[0, k, text, 0.7] for k in (1, 3)] + kill).kills
        assert rk.opening == (victim, "OPD") and rk.kills == {"Spiritz": 1}
    # o fogo amigo depois da 1ª linha: o primeiro duelo é o da 1ª linha
    later = [[1 - j, k, text, s] for j, k, text, s in teamkill + kill]
    rk = _opening(lines, later).kills
    assert rk.opening == ("Spiritz", "OPK") and rk.kills == {"Spiritz": 1} and rk.died == {"Hotancold"}


def test_the_real_teamkills_of_december_give_the_victims_death_and_no_kill():
    """Os 3 fogos amigos nossos das lives de treino de dezembro (tela única, conferidos pelo texto
    dos recortes): DZ 10/12 Kafe round 6 (Kason -> Hotancold, a 1ª linha do round: "Hotancold OPD",
    como no gabarito), DZ 10/12 Border round 7 (GMZ -> Atom) e JJ 9/12 Clubhouse round 11 (GMZ ->
    Kason), os dois depois da 1ª linha (o primeiro duelo é o dela). Na hora do fogo amigo, a morte
    da vítima e nenhuma kill de quem matou (no JJ 9/12, o GMZ morre meio segundo depois)."""
    from r6rounds import readings

    lives = Path(__file__).parent / "lives_reais"
    cases = [("dz_12_10_stats", "Kafe", 6, 8161.5, "Hotancold", "Kason", ("Hotancold", "OPD")),
             ("dz_12_10_stats", "Border", 7, 1660.0, "Atom", "GMZ", ("Kason", "OPK")),
             ("jj_12_9_stats", "Clubhouse", 11, 9618.5, "Kason", "GMZ", ("Spiritz", "OPK"))]
    replayed = {}
    for name, map_name, n, t, victim, killer, opening in cases:
        if name not in replayed:
            replayed[name] = readings.replay(readings.load(lives / f"{name}.json.gz"))
        rk = next(m for m in replayed[name] if m.name == map_name).rounds[n - 1].kills
        assert rk.opening == opening and victim in rk.died and rk.their_teamkill is None
        near = [(e.kind, e.who) for e in rk.events if abs(e.t - t) <= KF.GROUP_GAP_S]
        assert ("morte", victim) in near and ("kill", killer) not in near


def test_a_teamkill_line_read_cut_is_not_a_kill():
    """A linha do fogo amigo nosso lida inteira num recorte e cortada no outro, antes do fim do nick
    da vítima ("Kason.1ooTT Hota"): o pedaço não é kill do Kason, é a mesma linha. O mesmo pedaço
    lido só na faixa vizinha de outra linha (em 2 recortes, como uma linha que o rastreio não achou)
    também não é kill. Um adversário de verdade depois do Kason continua sendo kill dele."""
    tk = FO.parse("Kason.10oTTHotancold.10oT")
    assert tk == FO.FeedText("Kason", "Hotancold", bare=True)
    assert FO.parse("Kason.1ooTT Hota") == FO.FeedText("Kason", None, "thota")
    assert FO._cut_teamkill(FO.parse("Kason.1ooTT Hota"), tk)
    assert not FO._cut_teamkill(FO.parse("Kason.1ooTT Brask.XY"), tk)
    assert not FO._cut_teamkill(FO.parse("Atom.1ooTT Hota"), tk)
    got = FO.feed_lines([_line(100.0)], [[0, 1, "Kason.10oTTHotancold.10oT", 0.7], [0, 3, "Kason.1ooTT Hota", 0.7]])
    assert len(got) == 1 and all(o.names[KF.NAMES.index("Hotancold")][:2] == (1.0, True) for o in got[0].obs)

    def at(t, pos):
        return KF.Line(0, t, 8, [KF.Obs(t + 0.5 * i, pos, [(0.3, False, 0.3, False)] * len(KF.NAMES), (0, False, 0, False))
                                 for i in range(4)])
    lines = [at(100.0, 1), at(100.0, 0)]
    texts = [[0, 1, "Kason.10oTTHotancold.10oT", 0.7], [0, 3, "Kason.1ooTTHotancold.1ooT", 0.7],
             [1, 1, "Spiritz.100T Brask.XY", 0.7], [1, 3, "SpiriTz.1ooTBrask.XY", 0.7]]
    rk = _opening(lines, texts, [[1, k, 1, "Kason.1ooTT Hota", 0.6] for k in (1, 3)]).kills
    assert rk.kills == {"Spiritz": 1} and rk.died == {"Hotancold"} and rk.opening == ("Hotancold", "OPD")
    rk = _opening(lines, texts, [[1, k, 1, "Kason.1ooTT Corvo.XY", 0.6] for k in (1, 3)]).kills
    assert rk.kills == {"Spiritz": 1, "Kason": 1}


def _their_roster_lines(tag="XY"):
    """Kills nossas em "Brask", "Rivo" e "Corvo" (nicks inventados) espalhadas pela live, fora do
    round: os três entram no elenco adversário (ROSTER_MIN leituras)."""
    lines = [_line(1000.0 + 100 * i) for i in range(9)]
    texts = [[3 * i + j, k, f"{w}.1ooT{nick}.{tag}", 0.7]
             for i, nick in enumerate(("Brask", "Rivo", "Corvo")) for j, w in enumerate(("Atom", "GMZ", "Kason"))
             for k in (1, 3)]
    return lines, texts


def test_their_teamkill_as_the_first_line_keeps_the_opening_and_warns(tmp_path):
    """Regra do analista: TK do outro time como 1ª kill do round "fica meio em aberto" (ele costuma
    pôr o OPK do próximo dos nossos que matou) e "se quiser só sinalizar ok". O primeiro duelo
    continua o de hoje (a 1ª linha com um dos nossos), e o round ganha o aviso no resultado.txt e
    na coluna "Conferir kills". Fogo amigo deles: nenhum nick nosso e dois nicks diferentes do
    elenco adversário da própria live, o 2º no fim do texto (a sigla não decide nada)."""
    from r6rounds import report
    from r6rounds.video import VideoSource

    lines, texts = _their_roster_lines()
    nicks = FO._their_roster(texts, {t: FO.parse(t) for _, _, t, _ in texts})
    assert sorted(nicks) == ["braskxy", "corvoxy", "rlvoxy"]
    assert FO.their_line("Brask.XY Rivo.XY", nicks) and FO.their_line("aBrask.XyRlvo.Xy", nicks)
    assert not FO.their_line("Brask.XY Brask.XY", nicks)            # o mesmo nick duas vezes
    assert not FO.their_line("Rivo.XY Brask.XY has found the bombs", nicks)
    assert not FO.their_line("Brask.XY Rivo.XY Atom.100T", nicks)   # com um nick nosso: é a morte do Atom
    assert not FO.their_line("Brask.XY Zebedeu.XY", nicks)          # o 2º não é do elenco
    assert not FO.their_line("Brask.XY Rivo.XYabcde", nicks)        # o 2º não está no fim
    assert not FO.their_line("Brask.XY has left the game Rivo.XY", nicks)   # mensagem do feed
    n = len(lines)
    lines += [_line(100.0), _line(130.0)]
    theirs = [[n, 1, "Brask.XY Rivo.XY", 0.7], [n, 3, "Brask.XyRivo.XY", 0.7]]
    ours = [[n + 1, 1, "Spiritz.100T Corvo.XY", 0.7], [n + 1, 3, "SpiriTz.1ooTCorvo.XY", 0.7]]
    assert FO.their_teamkills(lines, texts + theirs + ours) == [(100.0, 0)]
    # a mesma linha com um nick nosso em outro recorte: é a morte dele, não fogo amigo deles
    mixed = [[n, 1, "Brask.XY Rivo.XY", 0.7], [n, 3, "Brask.XY Kason.100T", 0.7]]
    assert FO.their_teamkills(lines, texts + mixed + ours) == []
    ev = _opening(lines, texts + theirs + ours)
    rk = ev.kills
    assert rk.opening == ("Spiritz", "OPK") and rk.kills == {"Spiritz": 1} and rk.died == set()
    assert rk.opening == _opening(lines, texts + ours).kills.opening
    note = ("a 1ª linha do feed do round é fogo amigo deles (um adversário matou outro em 1:40): o primeiro "
            "duelo é a 1ª linha com um dos nossos; conferir")
    assert rk.their_teamkill == 100.0 and KF.round_notes(ev) == [note] and report.kill_doubt(ev) == note
    match = MatchMap(1, [ev], name="Kafe")
    text = report.summary_text(VideoSource(path=tmp_path / "v.mp4", title="x"), [match])
    assert f"[CONFERIR: {note}]" in text
    assert "Conferir os kills (a conta do round não fecha, ou a 1ª linha do feed é fogo amigo deles):" in text
    assert report.sheet_rows([match])[0].kill_doubt == note
    # o fogo amigo deles depois da 1ª linha nossa: nada a avisar
    later = [[j, k, t, s] for j, k, t, s in theirs + ours]
    lines[n].birth, lines[n + 1].birth = 130.0, 100.0
    assert _opening(lines, texts + later).kills.their_teamkill is None
    # sem o elenco (as kills nossas nesses nicks), não dá para saber de quem é cada nick: nada
    assert FO.their_teamkills(lines[n:], [[j - n, k, t, s] for j, k, t, s in theirs + ours]) == []


def test_the_same_tag_on_both_sides_is_not_their_teamkill():
    """A sigla do time no nick não decide nada: na janela de transferências o nosso jogador fica
    com a sigla antiga, a mesma do adversário ("Brask.SSG -> Kason.SSG" é a morte do Kason, não
    fogo amigo deles; "Kason.SSG -> Brask.SSG", a kill dele)."""
    lines, texts = _their_roster_lines("SSG")
    nicks = FO._their_roster(texts, {t: FO.parse(t) for _, _, t, _ in texts})
    assert not FO.their_line("Brask.SSG Kason.SSG", nicks) and FO.their_line("Brask.SSG Rivo.SSG", nicks)
    n = len(lines)
    lines += [_line(100.0), _line(130.0)]
    first = [[n, k, "Brask.SSG Kason.SSG", 0.7] for k in (1, 3)]
    then = [[n + 1, k, "Kason.SSG Corvo.SSG", 0.7] for k in (1, 3)]
    rk = _opening(lines, texts + first + then).kills
    assert rk.opening == ("Kason", "OPD") and rk.died == {"Kason"} and rk.their_teamkill is None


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


def test_their_teamkill_against_our_first_line_compares_the_same_in_the_replay():
    """A refação lê a hora das linhas com 2 casas (``leituras.json.gz``) e a análise tem a hora
    inteira: o fogo amigo deles e a 1ª linha nossa no mesmo quadro (aqui, 100,0012 e 100,0049, e a
    mesma posição) são um empate nos dois caminhos, e o aviso sai igual na análise e na refação."""
    lines, texts = _their_roster_lines()
    n = len(lines)
    theirs = [[n, 1, "Brask.XY Rivo.XY", 0.7], [n, 3, "Brask.XyRivo.XY", 0.7]]
    ours = [[n + 1, 1, "Spiritz.100T Corvo.XY", 0.7], [n + 1, 3, "SpiriTz.1ooTCorvo.XY", 0.7]]
    whole = _opening(lines + [_line(100.0012), _line(100.0049)], texts + theirs + ours).kills
    replay = _opening(lines + [_line(100.0), _line(100.0)], texts + theirs + ours).kills
    assert whole.opening == replay.opening == ("Spiritz", "OPK")
    assert whole.their_teamkill is None and replay.their_teamkill is None
    # um quadro antes (meio segundo), o fogo amigo deles é a 1ª linha nos dois caminhos
    whole = _opening(lines + [_line(99.5012), _line(100.0049)], texts + theirs + ours).kills
    replay = _opening(lines + [_line(99.5), _line(100.0)], texts + theirs + ours).kills
    assert whole.their_teamkill == 99.5012 and replay.their_teamkill == 99.5


@pytest.mark.parametrize("first, second, who", [
    ("GMZ.100T.DZ7", "GMZ10OTnjr.DZ7", "GMZ"),                                    # round 8
    ("Kason.100TJ90.DzR", "oKasan.tooTnz", "Kason"),                              # round 10
    ("pnncnTuenecscnSpiiTz.IOoT", "DonnncnTucnceuccnaSpiriTz.iooT FultzDz?", "Spiritz"),  # round 12
])
def test_a_line_read_as_our_kill_and_as_a_cut_death_is_the_kill(first, second, who):
    """DZ 12/14 STATS (uma tela só), Clubhouse: a mesma linha do feed lida como "X matou" num
    recorte e "morte de X" no outro não contava. A morte é o recorte cortado: lida antes da 1ª
    leitura da kill (a linha entrando, sem o adversário antes do nick) ou "só o nick" (o recorte
    perdeu o adversário). Os textos são os do OCR dos 2 recortes de cada linha."""
    match = _won_round()
    KF.decide([match], FO.feed_lines([_line(100.0)], [[0, 1, first, 0.7], [0, 3, second, 0.7]]), single=True)
    rk = match.rounds[0].kills
    assert rk.kills == {who: 1} and rk.died == set() and rk.opening[1] == "OPK"


def test_a_death_with_the_killer_read_after_our_kill_still_makes_the_line_unsure():
    """A morte com alguém antes do nick, lida DEPOIS da kill, não é o recorte cortado: a linha
    continua sem kill nem morte (JJ 12/9 Bank round 5)."""
    match = _won_round()
    texts = [[0, 1, "Kason.100TJ90.DzR", 0.7], [0, 3, "7Gunnar.M80Kason.100T", 0.7]]
    KF.decide([match], FO.feed_lines([_line(100.0)], texts), single=True)
    assert match.rounds[0].kills.kills == {} and match.rounds[0].kills.died == set()



@pytest.mark.parametrize("seq, kills, died", [
    ("KDK", {"Kason": 1}, set()),
    ("DKD", {}, {"Kason"}),
])
def test_a_death_with_the_killer_read_on_both_sides_of_the_kill_is_not_a_cut_read(seq, kills, died):
    """Três recortes da mesma linha, "X matou" (K) e "morte de X" com alguém antes do nick (D).
    A morte só sai como recorte cortado quando TODAS as leituras dela vêm antes da 1ª kill (ou ela
    é "só o nick"): lida antes e depois da kill, ela fica, e a maioria dos recortes decide, como
    antes da 0.17.33."""
    text = {"K": "Kason.100TJ90.DzR", "D": "7Gunnar.M80Kason.100T"}
    match = _won_round()
    texts = [[0, k, text[x], 0.7] for k, x in zip((0, 1, 3), seq)]
    KF.decide([match], FO.feed_lines([_line(100.0)], texts), single=True)
    assert match.rounds[0].kills.kills == kills and match.rounds[0].kills.died == died

def _line_up(t, pos=1, n=8):
    """Linha que nunca esteve embaixo do feed (todas as observações na posição ``pos``)."""
    return KF.Line(0, t, n, [KF.Obs(t + 0.5 * i, pos, [(0.3, False, 0.3, False)] * len(KF.NAMES), (0, False, 0, False))
                             for i in range(4)])


def test_a_bare_death_read_once_on_a_line_never_at_the_bottom_is_the_player_marker():
    """DZ 12/14 STATS, Chalet round 7: o marcador do GMZ no mapa, "GMZOOT", lido em 1 de 2
    recortes de uma linha que nunca esteve embaixo do feed, virava a morte do GMZ e o primeiro
    duelo (OPD). A morte "só o nick" de verdade é lida em 2 recortes ou mais, ou nasce embaixo."""
    kill = [[1, 1, "Spiritz.100TOPK.DZ", 0.7], [1, 3, "SpiriTz.100T OPK.DZ", 0.7]]
    match = _won_round()
    KF.decide([match], FO.feed_lines([_line_up(100.0), _line(120.0)], [[0, 1, "", 0.0], [0, 3, "GMZOOT", 0.6]] + kill),
              single=True)
    rk = match.rounds[0].kills
    assert rk.died == set() and rk.kills == {"Spiritz": 1} and rk.opening == ("Spiritz", "OPK")
    # lida nos 2 recortes, ou numa linha que nasceu embaixo do feed, a morte fica
    for lines, texts in (([_line_up(100.0), _line(120.0)], [[0, 1, "GMZOOT", 0.6], [0, 3, "GMZOOT", 0.6]]),
                         ([_line(100.0), _line(120.0)], [[0, 1, "", 0.0], [0, 3, "GMZOOT", 0.6]])):
        KF.decide([match], FO.feed_lines(lines, texts + kill), single=True)
        assert match.rounds[0].kills.died == {"GMZ"} and match.rounds[0].kills.opening[1] == "OPD"


# ---------------------------------------------------------------- 0.17.49: dezembro, DZ 14/12 e JJ 11/12 (tela única)

def _kills(match, lines, texts, *args):
    KF.decide([match], FO.feed_lines(lines, texts, *args), single=True)
    rk = match.rounds[0].kills
    return rk.kills, rk.died


def _roster(first, *names):
    """Linhas de outros rounds (dos 2000 s em diante) que põem ``names`` no elenco adversário: (linhas, textos), da ``first``
    em diante."""
    lines = [_line(2000.0 + 100 * i) for i in range(2 * len(names))]
    return lines, [[first + i, k, f"GMZ.100T {names[i // 2]}", 0.8] for i in range(len(lines)) for k in (1, 3)]


def test_two_roster_nicks_of_three_letters_are_two_kills():
    """DZ 14/12 STATS Villa round 7: o Atom mata o J9O, o Nuers e, 10 s depois do J9O, o njr. "J90.Dz" vira "jodz" e
    "njr.Dz", "njrdz": duas trocas, e a 3ª kill caía como repetição da 1ª. Dois nicks do elenco adversário que não são um
    a escrita trocada do outro são duas kills; o mesmo nick de duas escritas ("njr" e "nlr") continua uma."""
    roster = [_line(1000.0 * i) for i in range(1, 10)]
    names = ["J90.Dz"] * 3 + ["njr.Dz"] * 3 + ["nlr.Dz"] * 3
    texts = [[j, k, f"Kason.1ooT{name}", 0.7] for j, name in enumerate(names) for k in (1, 3)]
    lines = roster + [_line(100.0, 11), _line(106.0, 10), _line(110.0, 11)]
    fed = texts + [[9, 1, "Atom.100TJ90.Dz7", 0.65], [9, 3, "Atom.100TJ90.Dz7", 0.65],
                   [10, 1, "Atom.1ooTNuers.Dz", 0.75], [10, 3, "Atom.1ooTNuers.Dz", 0.69],
                   [11, 1, "Atom.1ooT步nr.Dz", 0.68], [11, 3, "Atom.1ooT步njr.Dz", 0.64]]
    assert _kills(_won_round(112.0), lines, fed)[0] == {"Atom": 3}
    # o mesmo adversário escrito de dois jeitos: a linha achada de novo, uma kill só
    fed[-6:] = [[9, 1, "Atom.100Tnlr.Dz7", 0.65], [9, 3, "Atom.100Tnlr.Dz7", 0.65],
                [10, 1, "Atom.1ooTNuers.Dz", 0.75], [10, 3, "Atom.1ooTNuers.Dz", 0.69],
                [11, 1, "Atom.1ooT步njr.Dz", 0.68], [11, 3, "Atom.1ooT步njr.Dz", 0.64]]
    assert _kills(_won_round(112.0), lines, fed)[0] == {"Atom": 2}


def test_the_same_enemy_with_and_without_the_tag_is_one_kill():
    """O elenco lido pode ter o mesmo jogador duas vezes, com a tag e sem ela ("Spiff.EVX" e "Spiff": 3 letras a mais): a
    linha achada de novo com o outro texto continua uma kill só."""
    more, texts = _roster(2, *["Spiff.EVX", "Savage.M80"] * 2, "Spiff", "Savage")
    assert FO.roster([FO.parse(t).enemy for _, _, t, _ in texts]) == ["savagem8o", "splffevx", "savage", "splff"]
    for a, b in (("Spiff.EVX", "Spiff"), ("Savage", "Savage.M80")):
        fed = [[j, k, f"SpiriTz.100T {name}", 0.8] for j, name in ((0, a), (1, b)) for k in (1, 3)]
        assert _kills(_won_round(130.0), [_line(100.0), _line(103.0)] + more, fed + texts)[0] == {"Spiritz": 1}
    # (as chaves lidas nas lives de tela única)
    for a, b in (("j9odz", "njrdz"), ("ald", "atkrlval5f"), ("ald", "plffevx"), ("nuersdz", "njrdz")):
        assert FO._other_enemy(a, b) and FO._other_enemy(b, a)
    for a, b in (("njrdz", "nlrdz"), ("jodz", "j9odz"), ("baeg4sr", "bae94sr"), ("rald", "ald"), ("splff", "splffeyx7"), ("ald", None)):
        assert not FO._other_enemy(a, b) and not FO._other_enemy(b, a)


def test_the_kill_that_took_the_place_of_a_long_line_counts_with_one_read():
    """DZ 14/12 STATS Chalet round 7: "J9O.DZ Hotancold.100T" vista 19 vezes na fileira de baixo; aos 4 s ela sobe um lugar
    (outra linha rastreada, com a mesma leitura) e a que entrou embaixo, "Kason.100T Nuers.DZ", só se lê na faixa de baixo
    de um recorte dela. O rastreio emendou a nova na velha: uma leitura basta. Com a de baixo de uma vida só, ou sem
    ninguém ter subido, uma leitura continua não valendo."""
    def track(t, pos, n):
        return KF.Line(0, t, n, [KF.Obs(t + 0.5 * i, pos, [(0.3, False, 0.3, False)] * len(KF.NAMES), (0, False, 0, False))
                                 for i in range(min(n, KF.KEEP_OBS))])

    texts = [[0, 1, "nnnnEnTunccuIccnJ9o.DztHotancold.1ooT", 0.7], [0, 3, "nnonnEnTunEcucEnJ9o.DzHotancold.1ooT", 0.72],
             [1, 1, "zJ9o.DzHotancold.10oT", 0.66]]
    below = [[1, 1, -1, "KasonooTNuers.z", 0.75]]
    more, nicks = _roster(2, "Nuers.DZ")
    texts, joined = texts + nicks, [track(100.0, 0, 19), track(104.0, 1, 3)] + more
    # (a kill nova nasce quando a de cima subiu)
    assert [ln.birth for ln in FO.feed_lines(joined, texts, below) if ln.birth < 2000.0] == [100.0, 104.0, 104.0]
    assert _kills(_won_round(130.0), joined, texts, below) == ({"Kason": 1}, {"Hotancold"})
    assert _kills(_won_round(130.0), joined, texts) == ({}, {"Hotancold"})
    # a de baixo durou uma vida: não há linha emendada, e uma leitura só não vale
    assert _kills(_won_round(130.0), [track(100.0, 0, 11)] + joined[1:], texts, below)[0] == {}
    # a de cima não é a que estava no lugar (outra leitura)
    other = texts[:2] + [[1, 1, "Kyno.DzAtom.10oT", 0.66]] + nicks
    assert _kills(_won_round(130.0), joined, other, below)[0] == {}
    # a de cima nasceu depois de a primeira vida da de baixo acabar: não é a mesma linha do feed
    assert _kills(_won_round(130.0), [joined[0], track(107.0, 1, 3)] + more, texts, below)[0] == {}
    # a faixa cortada com uma mensagem do feed ("PLANTED A...") ou com um nick que ninguém leu: uma leitura só não vale
    assert _kills(_won_round(130.0), joined, texts, [[1, 1, -1, "KasonooTPIANIEDA", 0.75]])[0] == {}
    assert _kills(_won_round(130.0), joined, texts[:3], below)[0] == {}
    # a mesma kill já contada noutra linha rastreada do round
    twice = texts + [[len(joined), k, "Kason.100T步Nuers.Dz", 0.8] for k in (1, 3)]
    assert _kills(_won_round(130.0), joined + [_line(117.0)], twice, below)[0] == {"Kason": 1}


JOINED = ["SpiriTz.100T步ATKRival.5F7", "SpiriTz.1ooTATKRival.5F"]


def test_the_second_half_of_a_joined_line_is_another_kill():
    """JJ 11/12 STATS Border round 12: "SpiriTz.100T JJBlaztful.5F" vista 22 vezes, e na segunda metade a linha é
    "SpiriTz.100T ATKRival.5F", a 5ª kill do round (o mesmo matador e a mesma arma, no mesmo lugar). Com os recortes da
    segunda metade lidos (a partir da 0.17.49), ela conta; a mesma kill lida de novo, a linha de uma vida só e a leitura
    de antes, sem eles, ficam como estavam."""
    more, nicks = _roster(1, "ATKRival.5F", "JJBlaztful.5F")

    def line(n):
        return [KF.Line(0, 100.0, n, _line(100.0).obs)] + more

    texts = [[0, 1, "SpiriTz.100TJJBlaztful.5F", 0.85], [0, 3, "SpiriTz.100T步JJBlaztful.5F7", 0.81]] + nicks
    joined = [[0, 13, 106.5, JOINED[0], 0.8], [0, 15, 107.5, JOINED[1], 0.8]]
    got = FO.feed_lines(line(22), texts, None, joined)
    assert [ln.birth for ln in got if ln.birth < 2000.0] == [100.0, 105.5]
    assert _kills(_won_round(130.0), line(22), texts, None, joined)[0] == {"Spiritz": 2}
    assert _kills(_won_round(130.0), line(22), texts)[0] == {"Spiritz": 1}
    assert _kills(_won_round(130.0), line(11), texts, None, joined)[0] == {"Spiritz": 1}
    same = [[0, 13, 106.5, "SpiriTz.100T步JJBlaztfu1.5F7", 0.8], [0, 15, 107.5, "", 0.0]]
    assert _kills(_won_round(130.0), line(22), texts, None, same)[0] == {"Spiritz": 1}
    # a mesma linha com as letras trocadas na segunda metade ("TBIful5F": visto nas lives), ou um nick que ninguém leu
    for bad in ("SpiriTz.1OOTTBIful5F", "SpiriTz.100TNobody.5F"):
        bad = [[0, k, t, bad, 0.8] for k, t in ((13, 106.5), (15, 107.5))]
        assert _kills(_won_round(130.0), line(22), texts, None, bad)[0] == {"Spiritz": 1}
    # o começo com o nick ilegível: não dá para saber se é outro adversário
    dim = [[0, 1, "SpiriTz.100TTBIful5F", 0.5]] + nicks
    assert _kills(_won_round(130.0), line(22), dim, None, joined)[0] == {"Spiritz": 1}
    # a morte só vale igual em todos os recortes da segunda metade
    died = [[0, 13, 106.5, "ATKRival.5FAtom.100T", 0.8], [0, 15, 107.5, "ATKRival.5F Atom.1ooT", 0.8]]
    assert _kills(_won_round(130.0), line(22), texts, None, died) == ({"Spiritz": 1}, {"Atom"})
    assert _kills(_won_round(130.0), line(22), texts, None, died[:1]) == ({"Spiritz": 1}, set())
    died[1][3] = "SpiriTz.100TJJBlaztful.5F"
    assert _kills(_won_round(130.0), line(22), texts, None, died) == ({"Spiritz": 1}, set())
    # a segunda metade também rastreada noutra linha (subiu um lugar): uma vez só
    n = len(line(22))
    again = texts + [[n, 1, JOINED[1], 0.8], [n, 3, JOINED[1], 0.8]]
    assert _kills(_won_round(130.0), line(22) + [_line(106.0)], again, None, joined)[0] == {"Spiritz": 2}


def test_the_crops_of_the_second_half_are_read_and_replayed():
    """``read_joined`` lê as "emendas" do kills_linhas.npz (nada, nas lives de antes da 0.17.48), e a refação das leituras
    usa o texto gravado ("ocr_emendas")."""
    crops = {"recortes": np.full((1, 58, 875), 30, np.uint8), "emendas": np.full((2, 58, 875), 30, np.uint8),
             "emenda_linha": np.array([0, 0]), "emenda_obs": np.array([13, 15]), "emenda_t": np.array([106.5, 107.5])}
    reader = _FakeReader(JOINED)
    assert FO.read_joined(reader, crops) == [[0, 13, 106.5, JOINED[0], 0.9], [0, 15, 107.5, JOINED[1], 0.9]]
    assert FO.read_joined(reader, {"recortes": crops["recortes"]}) == [] and reader.calls == 2


# --- O lado pelo "X has found the bombs" (0.17.65) ----------------------------------------------------------------------------
def _finders(says, weak=True, sides=None):
    """Um mapa de 12 rounds, de 200 em 200 s; ``says``: {round: quem achou a bomba}. (se mudou, os lados)."""
    match = MatchMap(1, [RoundEvent(t_start=200.0 * n, t_end=200.0 * n + 4, round_no=n, result="W", how="", confidence=1.0)
                         for n in range(1, 13)], name="Bank")
    for n, side in (sides or {}).items():
        match.rounds[n - 1].side, match.rounds[n - 1].side_weak = side, weak
    lines = [{"tela": 0, "t": 200.0 * n - 100.0, "n": 9, "obs": []} for n in says]
    texts = [[j, k, f"{who} has found the bombs", 0.9] for j, who in enumerate(says.values()) for k in (0, 1)]
    return bool(FO.sides_by_message([match], {"linhas": lines, "ocr": texts})), [ev.side for ev in match.rounds]


def test_who_found_the_bombs_says_the_side_of_the_map():
    """Quem acha a bomba é o drone do ataque: com um dos nossos atacamos, com outro nome defendemos, e no 7º round os lados trocam."""
    ours = {1: "Atom.100T", 3: "GMZ.100T", 8: "Fulano.XYZ"}
    right = ["ATK"] * 6 + ["DEF"] * 6
    assert _finders(ours) == (True, right)
    assert _finders(ours, sides={1: "DEF", 2: "DEF"}) == (True, right)       # o placar fraco, ao contrário
    assert _finders(ours, sides={1: "ATK", 2: "ATK"}) == (True, right)
    assert _finders(ours, weak=False, sides={2: "DEF"})[0] is False            # um placar firme manda
    assert _finders({7: "Kason.100T", 8: "Atom.100T", 1: "Fulano.XYZ"}) == (True, right[::-1])


@pytest.mark.parametrize("says", [
    {1: "Atom.100T", 8: "Fulano.XYZ"},                                     # poucos rounds
    {1: "Atom.100T", 3: "GMZ.100T", 5: "Fulano.XYZ", 8: "Fulano.XYZ"},     # um diz o contrário
    {7: "Fulano.XYZ", 8: "Fulano.XYZ", 9: "Fulano.XYZ"},                   # nenhum dos nossos lido: podia ser o nosso nick mal lido
    {1: "Atom.100T", 3: "GMZ.100T", 8: ""},                                # o autor não foi escrito
])
def test_the_side_needs_three_rounds_and_one_of_ours(says):
    assert _finders(says) == (False, [None] * 12)
