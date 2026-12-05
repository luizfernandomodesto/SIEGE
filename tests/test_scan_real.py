"""Varredura num trecho real da SSG 8/30 (4:40,5 a 4:56; 2 quadros por segundo,
como a varredura lê).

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
