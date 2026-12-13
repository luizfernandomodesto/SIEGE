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
])
def test_who_killed_and_who_died_come_from_the_line_text(text, killer, victim):
    got = FO.parse(text)
    assert got is not None and (got.killer, got.victim) == (killer, victim)


@pytest.mark.parametrize("text", [
    "cnunTuEpnMpcGaveni.M8ohasfound thebombs",
    "Hotancold.1ooThasfoundthebombs",
    "AnATInNnuAccFriendlyFire turnedoff until Action Phase",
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
