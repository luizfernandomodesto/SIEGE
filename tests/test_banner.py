import glob
import os

import cv2
import numpy as np
import pytest

from r6rounds.banner import (
    LOSS, WIN, OcrLine, aligned_white_glyphs, hue_distance, interpret, normalize_frame,
    lost_by_elimination, parse_main_line, reason_side, team_side,
)

DATA = os.path.join(os.path.dirname(__file__), "data")
WON_TILES = sorted(glob.glob(os.path.join(DATA, "won_round1_pov*.jpg")))
LOST_TILES = sorted(glob.glob(os.path.join(DATA, "lost_round11_pov*.jpg")))
SCOREBOARDS = sorted(glob.glob(os.path.join(DATA, "scoreboard_pov*.jpg")))
TILES = WON_TILES + LOST_TILES


@pytest.mark.parametrize("text, expected", [
    ("WON ROUND 1", (1, "won", "", False)),
    ("WONROUNDI", (1, "won", "", False)),
    ("WONROUND1O", (10, "won", "", False)),
    ("WON ROUND 12", (12, "won", "", False)),
    ("ROUND WON", (None, "won", "", True)),
    ("YOURTEAMWONROUND3", (3, "won", "YOURTEAM", False)),
    ("LOST ROUND 4", (4, "lost", "", False)),
    ("LOSTROUND11", (11, "lost", "", False)),
    ("LOSTROUNDII", (11, "lost", "", False)),
    ("LCSTROUND11", (11, "lost", "", False)),
    ("WCNROUND2", (2, "won", "", False)),
    ("ROUND 5", (5, None, "", False)),
    ("SUA EQUIPE VENCEU A RODADA 5", (5, "won", "SUAEQUIPE", False)),
])
def test_parse_main_line(text, expected):
    assert parse_main_line(text) == expected


@pytest.mark.parametrize("text", ["ENEMIES ELIMINATED", "Hoicnsd.1", "YOUR TEAM", ""])
def test_parse_main_line_rejects_other_text(text):
    assert parse_main_line(text) is None


@pytest.mark.parametrize("text, side", [
    ("YOUR TEAM", WIN), ("YGURTEAM", WIN), ("YOURTCAM", WIN), ("YOURTLAM", WIN),
    ("ENEMY TEAM", LOSS), ("ENENMY TEAM", LOSS), ("EMEMY TEAM", LOSS), ("OPPONENTS", LOSS),
    ("Hoicnsd.1", None), ("TEAM", None),
])
def test_team_side(text, side):
    assert team_side(text)[0] == side


def _line(text, x0, y0, x1, y1, score=0.9):
    box = np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], dtype=np.float32)
    return OcrLine(box, text, score)


IMG = np.zeros((200, 500, 3), np.uint8)


@pytest.mark.parametrize("header", ["YOUR TEAM", "", "YOURTCAM"])
def test_verb_decides_regardless_of_header(header):
    # O cabeçalho é "YOUR TEAM" na vitória e na derrota.
    lines = [_line("WON ROUND 2", 160, 60, 340, 90), _line("ENEMIES ELIMINATED", 190, 95, 310, 105)]
    lost = [_line("LOST ROUND 11", 160, 60, 340, 90), _line("YOUR TEAM HAS BEEN ELIMINATED", 170, 95, 330, 105)]
    if header:
        lines.append(_line(header, 200, 40, 300, 55))
        lost.append(_line(header, 200, 40, 300, 55))
    assert (interpret(lines, IMG).round_no, interpret(lines, IMG).result) == (2, WIN)
    assert (interpret(lost, IMG).round_no, interpret(lost, IMG).result) == (11, LOSS)


def test_enemy_header_inverts_verb():
    lines = [_line("ENEMY TEAM", 200, 40, 300, 55), _line("WON ROUND 7", 160, 60, 340, 90)]
    assert interpret(lines, IMG).result == LOSS


def test_reason_decides_when_verb_is_unreadable():
    # linha principal na altura do banner real (centro a ~50% do recorte)
    win = [_line("ROUND 3", 200, 90, 340, 120), _line("ENEMIES ELIMINATED", 190, 125, 310, 135)]
    loss = [_line("ROUND 4", 200, 90, 340, 120), _line("YOUR TEAM HAS BEEN ELIMINATED", 170, 125, 330, 135)]
    neutral = [_line("ROUND 5", 200, 90, 340, 120), _line("TIME EXPIRED", 220, 125, 290, 135)]
    assert interpret(win, IMG).result == WIN
    assert interpret(loss, IMG).result == LOSS
    assert interpret(neutral, IMG).result is None


def test_round_line_high_up_without_won_lost_is_the_between_rounds_screen():
    # "ROUND 9" no alto (centro a ~29%), sem WON/LOST e sem a linha do placar
    # (tela ainda entrando): não é banner de resultado.
    assert interpret([_line("ROUND 9", 210, 48, 290, 68)], IMG) is None
    # com WON/LOST continua sendo banner, em qualquer altura
    assert interpret([_line("WON ROUND 9", 160, 48, 340, 78)], IMG).result == WIN


@pytest.mark.parametrize("text, side", [
    ("ENEMESELIAINATED", WIN), ("ENEMIES ELIMINATED", WIN),
    ("YOURTEAMHASFEENEUMINATED", LOSS), ("YOUR TEAM HAS BEEN ELIMINATED", LOSS),
    ("TIME EXPIRED", None), ("ENEMSEITE", None),
])
def test_reason_side(text, side):
    assert reason_side(text) == side


@pytest.mark.parametrize("text, dead", [
    ("YOUR TEAM HAS BEEN ELIMINATED", True), ("DUHTEAMHASEEELUNIANE", True), ("YOURTEAMHASB", True),
    ("TOUNTEAMIAESEERHN", True), ("HASREENELMINATEL", True),
    # os outros motivos da derrota, inteiros e borrados
    ("FAILED TO DISARM A BOMB", False), ("FNLEDTOCSAGMABOME", False), ("FAILED TO PROTECT THE DEFUSER", False),
    ("FALEOTOPIOECTTHLUEFUSER", False), ("FAILED TO DISABLE THE DEFUSER", False), ("TIME EXPIRED", False),
    # o da vitória (o resultado do round trocado pelo analista ou pelo placar) tem o mesmo "ELIMINATED"
    ("ENEMIES ELIMINATED", False), ("EMEMESELIMINATED", False), ("FREMESELMINATEU", False), ("LREMESBIMIATLD", False),
    # borrado ou cortado demais para dizer
    ("YUAMNSPHHN", False), ("MINATED", False), ("YOURTE", False), ("", False),
    # a linha do placar
    ("YOUR TEAM 5 ENEMY TEAM 7", False), ("YOUR TEAM", False),
])
def test_the_blurred_reason_of_a_lost_round(text, dead):
    """Num round perdido, o motivo só pode ser o time eliminado ou um "FAILED TO ...": o texto borrado que ``reason_side``
    recusa (ela não sabe quem ganhou) basta para saber."""
    assert lost_by_elimination(text) is dead


def test_hue_distance_wraps():
    assert hue_distance(350, 10) == 20
    assert hue_distance(180, 0) == 180


@pytest.mark.parametrize("path", TILES)
@pytest.mark.parametrize("height", [360, 480, 720])
def test_prefilter_on_real_banners(path, height):
    img = cv2.resize(cv2.imread(path), (int(height * 16 / 9), height))
    frame = normalize_frame(img)
    assert aligned_white_glyphs(frame) >= 6
    blurred = frame.copy()
    blurred[:] = cv2.GaussianBlur(frame, (0, 0), 8)
    assert aligned_white_glyphs(blurred) < 6


@pytest.fixture(scope="module")
def reader():
    from r6rounds.banner import BannerReader
    return BannerReader()


@pytest.mark.parametrize("height", [360, 480])
@pytest.mark.parametrize("path, round_no, result",
                         [(p, 1, WIN) for p in WON_TILES] + [(p, 11, LOSS) for p in LOST_TILES])
def test_reads_real_banners(reader, path, height, round_no, result):
    frame = normalize_frame(cv2.resize(cv2.imread(path), (int(height * 16 / 9), height)))
    r = reader.read(frame)
    assert r is not None
    assert (r.round_no, r.result) == (round_no, result)


@pytest.mark.parametrize("path", SCOREBOARDS)
def test_scoreboard_is_not_a_banner(reader, path):
    frame = normalize_frame(cv2.resize(cv2.imread(path), (854, 480)))
    assert aligned_white_glyphs(frame) < 6
    assert reader.read(frame) is None
