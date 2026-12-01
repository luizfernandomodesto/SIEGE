"""Tela de lobby (prova de remake / partida nova), com o print real."""

import glob
import os

import cv2
import pytest

from r6rounds.banner import BannerReader
from r6rounds.layout import find_tiles
from r6rounds.lobby import looks_like_lobby, read_lobby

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


@pytest.mark.parametrize("texts, lobby", [
    (["PLAT", "BACK", "DUSTOMGAME", "ENENTTEAL"], True),
    (["BACK", "ENEMYTEAM", "DUETEAN"], True),
    (["PLAY", "OPERATORS", "BATTLE PASS", "LOCKER"], True),
    (["YOUR TEAM", "ENEMY TEAM"], False),          # tela entre rounds / banner
    (["BANK", "YOURTEAM"], False),                 # nome do mapa parece "BACK"
    (["BACK"], False),
])
def test_lobby_words(texts, lobby):
    assert looks_like_lobby(texts) == lobby
