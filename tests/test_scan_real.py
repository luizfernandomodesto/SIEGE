"""Varredura em trechos reais (2 quadros por segundo, como a varredura lê).

SSG 8/30, 4:40,5 a 4:56:

O aviso "ACTIVATED DEFUSER FOUND" aparece em 4 telas (4:41 a 4:45,5) e, 6 s
depois, o banner "LOST ROUND 1" (4:51,5 a 4:54). O aviso tem 20 letras
alinhadas e não é banner, mas gastava as 4 tentativas de OCR de cada tela no
round: o banner vinha logo depois e ficava sem leitura (o mesmo na SR 9/3, com
"YOUR TEAM DROPPED THE DEFUSER", e na SSG 9/20, com "ACTIVATED DEFUSER FOUND").
"""

from __future__ import annotations

from pathlib import Path

import pytest

from r6rounds import analyze
from r6rounds.analyze import Options, scan
from r6rounds.video import VideoSource

CLIP = Path(__file__).parent / "data" / "ssg_8_30_4m40_aviso_e_banner.mp4"
BANNER_AT = 11.0   # 4:51,5 no vídeo


@pytest.fixture(scope="module")
def reader():
    from r6rounds.banner import BannerReader

    return BannerReader()


def _rounds(reader):
    maps = scan(VideoSource(path=CLIP, title="vs SSG - 8/30"), reader, Options(rescan=False, lobby=False),
                log=lambda *_: None)
    return [(r.round_no, r.result, r.placeholder, round(r.t_start, 1), r.tiles_agree) for m in maps for r in m.rounds]


def test_long_warning_does_not_use_up_the_attempts_of_the_banner(reader):
    [(round_no, result, placeholder, t, tiles)] = _rounds(reader)
    assert (round_no, result, placeholder, t) == (1, "L", False, BANNER_AT)
    assert tiles >= 3


def test_counting_the_warning_with_the_banner_attempts_misses_the_banner(reader, monkeypatch):
    # A regra antiga: o aviso e o banner na mesma conta de tentativas.
    monkeypatch.setattr(analyze, "LONG_TEXT_GLYPHS", 999)
    assert _rounds(reader) == []


# ---------------------------------------------------------------- 5F 10/28, mapa 3 (Fortress)
# Trecho real de 1:52:33 a 1:52:41 (2 quadros por segundo). Grade 2x2; a live
# escreve o nome de cada jogador em letras grandes por cima, e o "HNC" atravessa
# o vão entre as duas telas de cima. A fileira de cima virava um retângulo largo
# demais e era descartada: só as telas de baixo eram lidas, e o placar pós-round
# (com "FORTRESS") só apareceu nas de cima. O mapa ficou sem nome.

CLIP_5F = Path(__file__).parent / "data" / "5f_10_28_1h52m33_nome_no_vao.mp4"
TOP_ROW_Y = 300   # em 1080p: telas de cima começam em y≈66, as de baixo em y≈546


def _grids():
    from r6rounds.layout import LayoutTracker
    from r6rounds.video import iter_frames

    tracker = LayoutTracker()
    for t, frame in iter_frames(CLIP_5F, 2.0, max_height=1080):
        yield t, frame, tracker.update(frame)


def test_player_name_over_the_gap_does_not_hide_the_top_tiles():
    for _, _, tiles in _grids():
        assert len(tiles) == 4
        top = [t for t in tiles if t.y < TOP_ROW_Y]
        assert len(top) == 2
        assert all(abs(t.w / t.h - 16 / 9) < 0.03 for t in top)   # só a tela, sem as letras acima


def test_old_grid_lost_the_top_row(monkeypatch):
    from r6rounds import layout

    monkeypatch.setattr(layout, "_split_overlay", lambda *_: [])
    for _, _, tiles in _grids():
        assert len(tiles) == 2 and all(t.y > TOP_ROW_Y for t in tiles)


@pytest.mark.parametrize("at", [2.0, 6.5])   # 1:52:35,0 e 1:52:39,5
def test_map_name_comes_from_the_scoreboard_of_a_top_tile(reader, at):
    from r6rounds.scoreboard import read_scoreboard

    for t, frame, tiles in _grids():
        if t == at:
            top_left = min(tiles, key=lambda tile: (tile.y, tile.x))
            score = read_scoreboard(reader, top_left.crop(frame))
            assert (score.us, score.them, score.map_name) == (0, 1, "Fortress")
            return
    pytest.fail("quadro não encontrado")


def test_scan_reads_the_banner_on_the_top_tiles_too(reader):
    maps = scan(VideoSource(path=CLIP_5F, title="vs 5F - 10/28"), reader, Options(rescan=False, lobby=False),
                log=lambda *_: None)
    [(round_no, result, tiles)] = [(r.round_no, r.result, r.tiles_agree) for m in maps for r in m.rounds]
    assert (round_no, result) == (1, "L")
    assert tiles >= 3      # só com as telas de baixo eram 2
