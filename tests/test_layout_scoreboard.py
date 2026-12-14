import os

import cv2
import numpy as np
import pytest

import synth
from r6rounds.layout import LayoutTracker, find_tiles
from r6rounds.scoreboard import match_map, read_scoreboard

DATA = os.path.join(os.path.dirname(__file__), "data")

# Telas da grade nos prints reais (1918x1078): 3 em cima, 2 embaixo.
EXPECTED = [(9, 179), (647, 179), (1283, 179), (327, 541), (964, 541)]


@pytest.mark.parametrize("name", ["grid_won_round1.webp", "grid_lost_round11.webp"])
@pytest.mark.parametrize("width", [1918, 1280])
def test_finds_the_five_discord_tiles(name, width):
    img = cv2.imread(os.path.join(DATA, name))
    img = cv2.resize(img, (width, int(round(img.shape[0] * width / img.shape[1]))))
    tiles = LayoutTracker().update(img)
    assert len(tiles) == 5
    scale = width / 1918
    for tile, (ex, ey) in zip(tiles, EXPECTED):
        assert abs(tile.x - ex * scale) <= 6 and abs(tile.y - ey * scale) <= 6
        assert abs(tile.w / tile.h - 16 / 9) < 0.06


def test_single_pov_video_is_one_tile():
    img = cv2.imread(os.path.join(DATA, "won_round1_pov0.jpg"))
    assert find_tiles(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)) == [(0, 0, img.shape[1], img.shape[0])]


def test_layout_change_keeps_ids_of_tiles_that_stay():
    tracker = LayoutTracker(every=1, history=1)
    canvas5 = np.zeros((720, 1280, 3), np.uint8)
    for x, y in [(8, 120), (432, 120), (856, 120), (220, 362), (644, 362)]:
        canvas5[y:y + 234, x:x + 416] = 120
    first = {t.rect[:2]: t.id for t in tracker.update(canvas5)}
    canvas4 = canvas5.copy()
    canvas4[362:596, 644:1060] = 0  # alguém saiu da call
    second = {t.rect[:2]: t.id for t in tracker.update(canvas4)}
    assert len(first) == 5 and len(second) == 4
    assert all(first[pos] == tid for pos, tid in second.items())


@pytest.fixture(scope="module")
def reader():
    from r6rounds.banner import BannerReader
    return BannerReader()


@pytest.mark.parametrize("name", ["scoreboard_pov0.jpg", "scoreboard_pov1.jpg"])
@pytest.mark.parametrize("size", [None, (419, 235)])  # tela da grade em 1080p e em 720p
def test_reads_real_scoreboard(reader, name, size):
    img = cv2.imread(os.path.join(DATA, name))
    if size:
        img = cv2.resize(img, size, interpolation=cv2.INTER_AREA)
    score = read_scoreboard(reader, img)
    assert (score.us, score.them) == (6, 5)
    assert score.map_name in ("Villa", None)


@pytest.mark.parametrize("name", ["won_round1_pov0.jpg", "lost_round11_pov3.jpg", "won_round1_pov2.jpg"])
def test_banner_is_not_a_scoreboard(reader, name):
    assert read_scoreboard(reader, cv2.imread(os.path.join(DATA, name))) is None


@pytest.mark.parametrize("us, them", [(0, 1), (1, 0), (4, 4), (7, 8), (10, 11), (3, 9)])
@pytest.mark.parametrize("colors", [(synth.CYAN, synth.RED), (synth.PURPLE, synth.LIME), (synth.ORANGE, synth.PURPLE)])
def test_reads_synthetic_scoreboards(reader, us, them, colors):
    sb = synth.draw_scoreboard(synth.backgrounds()[us % 5], us, them, "Clubhouse", own=colors[0], enemy=colors[1])
    for width in (416, 560):
        score = read_scoreboard(reader, cv2.resize(sb, (width, width * 9 // 16), interpolation=cv2.INTER_AREA))
        assert (score.us, score.them, score.map_name) == (us, them, "Clubhouse")


@pytest.mark.parametrize("text, name", [("VILLA", "Villa"), ("VlLLA", "Villa"), ("CLUBH0USE", "Clubhouse"),
                                        ("BOMB", None), ("Kasan.100T", None)])
def test_match_map(text, name):
    assert match_map(text) == name


def test_grid_with_chat_panel_beside_it():
    # Na live às vezes aparece o chat (ou outro painel) ao lado da grade: antes
    # a detecção desistia e usava o quadro inteiro como uma tela só.
    img = cv2.imread(os.path.join(DATA, "grid_won_round1.webp"))
    canvas = np.zeros((1080, 1920, 3), np.uint8)
    canvas[219:861, 0:1400] = cv2.resize(img[100:980, :], (1400, 642))
    canvas[:, 1440:1920] = (40, 38, 36)
    for y in range(40, 1060, 34):
        cv2.putText(canvas, "usuario: mensagem do chat", (1460, y), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (200, 200, 200), 1)
    tiles = LayoutTracker().update(canvas)
    assert len(tiles) == 5
    assert all(t.x + t.w <= 1400 for t in tiles)


# ---------------------------------------------------------------- linha do tempo do placar (TAB)

@pytest.mark.parametrize("name, size, expected", [
    ("tab_lair_0-3.png", None, "LLL"),
    ("tab_lair_0-3.png", (419, 235), "LLL"),
    ("scoreboard_pov1.jpg", None, "WLWLWLWLWWL"),
    ("scoreboard_pov1.jpg", (419, 235), "WLWLWLWLWWL"),
    ("scoreboard_pov1.jpg", (560, 315), "WLWLWLWLWWL"),
    ("scoreboard_pov0.jpg", None, "WLWLWLWLWWL"),
    ("scoreboard_pov0.jpg", (419, 235), "WLWLWLWLWWL"),
    ("scoreboard_pov0.jpg", (560, 315), "WLWLWLWLWWL"),
])
def test_reads_real_round_timeline(reader, name, size, expected):
    # Cada round jogado é uma célula na cor do vencedor: em cima = nós, embaixo = eles.
    # Villa: gabarito do analista até o round 11. Lair (TAB): 0 a 3.
    img = cv2.imread(os.path.join(DATA, name))
    if size:
        img = cv2.resize(img, size, interpolation=cv2.INTER_AREA)
    score = read_scoreboard(reader, img)
    assert "".join(score.timeline) == expected


def test_molde_da_causa_estragado_nao_derruba_a_leitura_do_placar(reader, tmp_path, monkeypatch):
    """A causa do round é informação a mais: com o arquivo dos moldes cortado (instalação ou
    atualização interrompida), o placar continua sendo lido e só a causa fica de fora."""
    from r6rounds import scoreboard
    broken = tmp_path / "placar_causa.npz"
    data = scoreboard._CAUSE_FILE.read_bytes()
    broken.write_bytes(data[: len(data) // 2])
    monkeypatch.setattr(scoreboard, "_CAUSE_FILE", broken)
    monkeypatch.setattr(scoreboard, "_templates", None)
    score = read_scoreboard(reader, cv2.imread(os.path.join(DATA, "scoreboard_pov1.jpg")))
    assert (score.us, score.them, "".join(score.timeline)) == (6, 5, "WLWLWLWLWWL")
    assert score.causes is None and score.side is None


def test_molde_da_causa_estragado_no_meio_nao_derruba_a_leitura_do_placar(reader, tmp_path, monkeypatch):
    """O arquivo dos moldes com o tamanho certo e um pedaço do meio estragado (disco ou cópia com
    defeito): o zip abre, mas o molde não descomprime (``zlib.error``). Também só a causa fica de fora."""
    from r6rounds import scoreboard
    broken = tmp_path / "placar_causa.npz"
    data = bytearray(scoreboard._CAUSE_FILE.read_bytes())
    data[60:124] = b"\xff" * 64
    broken.write_bytes(bytes(data))
    monkeypatch.setattr(scoreboard, "_CAUSE_FILE", broken)
    monkeypatch.setattr(scoreboard, "_templates", None)
    with pytest.raises(OSError):
        scoreboard.cause_templates()
    score = read_scoreboard(reader, cv2.imread(os.path.join(DATA, "scoreboard_pov1.jpg")))
    assert (score.us, score.them, "".join(score.timeline)) == (6, 5, "WLWLWLWLWWL")
    assert score.causes is None and score.side is None
