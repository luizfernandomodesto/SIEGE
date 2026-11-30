import glob
import os

import cv2
import numpy as np
import pytest

from r6rounds.banner import (
    LOSS, WIN, OcrLine, aligned_white_glyphs, hue_distance, interpret, normalize_frame,
    parse_main_line, team_side,
)

DATA = os.path.join(os.path.dirname(__file__), "data")
TILES = sorted(glob.glob(os.path.join(DATA, "won_round1_pov*.jpg")))


@pytest.mark.parametrize("text, expected", [
    ("WON ROUND 1", (1, "won", "", False)),
    ("WONROUNDI", (1, "won", "", False)),
    ("WONROUND1O", (10, "won", "", False)),
    ("WON ROUND 12", (12, "won", "", False)),
    ("ROUND WON", (None, "won", "", True)),
    ("YOURTEAMWONROUND3", (3, "won", "YOURTEAM", False)),
    ("LOST ROUND 4", (4, "lost", "", False)),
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


def test_interpret_uses_line_above_not_reason_line():
    img = np.zeros((200, 500, 3), np.uint8)
    lines = [
        _line("ENEMY TEAM", 200, 40, 300, 55),
        _line("WON ROUND 7", 160, 60, 340, 90),
        _line("YOUR TEAM ELIMINATED", 190, 95, 310, 105),  # motivo: não pode decidir
    ]
    r = interpret(lines, img)
    assert (r.round_no, r.result) == (7, LOSS)


def test_interpret_without_header_is_undecided():
    img = np.zeros((200, 500, 3), np.uint8)
    r = interpret([_line("WON ROUND 2", 160, 60, 340, 90), _line("ENEMIES ELIMINATED", 190, 95, 310, 105)], img)
    assert r.round_no == 2 and r.result is None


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


def test_reads_real_banners(reader):
    results = {}
    for path in TILES:
        frame = normalize_frame(cv2.resize(cv2.imread(path), (854, 480)))
        r = reader.read(frame)
        assert r is not None and r.round_no == 1, path
        assert r.header_hue is not None
        results[os.path.basename(path)] = r.result
    # pov1 tem o cabeçalho roxo ilegível: fica para a decisão por cor.
    assert results["won_round1_pov1.jpg"] in (WIN, None)
    assert [v for k, v in results.items() if k != "won_round1_pov1.jpg"] == [WIN] * 4
