"""Tela de lobby (prova de remake / partida nova), com o print real."""

import glob
import os

import cv2
import numpy as np
import pytest

from r6rounds.banner import BannerReader, OcrLine
from r6rounds.layout import find_tiles
from r6rounds.lobby import is_lobby, lobby_marks, read_lobby

DATA = os.path.join(os.path.dirname(__file__), "data")


@pytest.fixture(scope="module")
def reader():
    return BannerReader()


@pytest.mark.parametrize("size", [None, (1280, 720), (640, 360), (419, 235), (380, 214), (320, 180)])
def test_real_lobby_in_any_tile_size(reader, size):
    img = cv2.imread(os.path.join(DATA, "lobby_custom_game.png"))
    if size:
        img = cv2.resize(img, size, interpolation=cv2.INTER_AREA)
    assert read_lobby(reader, img)


def test_game_screens_are_not_the_lobby(reader):
    files = sorted(glob.glob(os.path.join(DATA, "*.jpg")) + glob.glob(os.path.join(DATA, "real_run1", "*.jpg"))
                   + glob.glob(os.path.join(DATA, "tab_*.png")))
    tiles = [cv2.imread(f) for f in files]
    for f in glob.glob(os.path.join(DATA, "grid_*.webp")):
        img = cv2.imread(f)
        tiles += [img[y:y + h, x:x + w] for x, y, w, h in find_tiles(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY))]
    assert len(tiles) > 30
    assert not [i for i, tile in enumerate(tiles) if read_lobby(reader, tile)]


def _line(text, x, y, w=0.12, h=0.08):
    """Linha do OCR em frações do recorte de cima da tela (1000 x 320)."""
    x0, x1, y0, y1 = (x - w / 2) * 1000, (x + w / 2) * 1000, (y - h / 2) * 320, (y + h / 2) * 320
    return OcrLine(np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], np.float32), text, 0.9)


LOBBY = [_line("PLAT", 0.06, 0.25), _line("BACK", 0.09, 0.55), _line("DUSTOMGAME", 0.45, 0.59),
         _line("ENEMY TEAM", 0.19, 0.85), _line("YOUETEAM", 0.81, 0.85)]


@pytest.mark.parametrize("keep, lobby", [
    ({0, 1, 2, 3, 4}, True),
    ({1, 2}, True),            # BACK + CUSTOM GAME
    ({1, 3, 4}, True),         # BACK + os dois times nas pontas
    ({2, 3, 4}, True),         # CUSTOM GAME + os dois times
    ({3, 4}, False),           # só os nomes dos times (tela da partida também tem)
    ({0, 1}, False),           # PLAY + BACK
    ({2}, False),
])
def test_lobby_needs_the_lobby_layout(keep, lobby):
    lines = [ln for i, ln in enumerate(LOBBY) if i in keep]
    assert is_lobby(lobby_marks(lines, 1000, 320)) == lobby


def test_words_in_the_wrong_place_are_not_the_lobby():
    # As mesmas palavras, mas "BACK" no centro e os times no alto: não é o lobby.
    lines = [_line("BACK", 0.5, 0.55), _line("CUSTOMGAME", 0.45, 0.2),
             _line("YOURTEAM", 0.2, 0.3), _line("ENEMYTEAM", 0.8, 0.3)]
    assert not is_lobby(lobby_marks(lines, 1000, 320))


def test_spawn_selection_screen_is_not_the_lobby(reader):
    """Print real do "11-4 faze" em 2:05:28 (escolha de spawn, com o mapa ao fundo e a
    aba "OPERATORS"). A 0.8.1 achou que era lobby e marcou REMAKE no Banco."""
    img = cv2.imread(os.path.join(DATA, "grid_spawn_select_2-5.webp"))
    tiles = [img[y:y + h, x:x + w] for x, y, w, h in find_tiles(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY))]
    assert len(tiles) == 5
    assert not any(read_lobby(reader, tile) for tile in tiles)
