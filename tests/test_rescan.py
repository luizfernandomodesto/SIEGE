"""Reanálise do último round de um mapa, com quadros reais da Arial 7/10 (Kafe).

No round 12, o jogador do ATM saiu da partida logo depois do banner: o
"WON ROUND 12" ficou só 8 quadros (0,13 s) na tela dele, e a tela saiu da grade.
A varredura (2 quadros/s) e a reanálise comum (1 quadro/s) não pegaram; a
reanálise densa do último round (12 quadros/s) pega.
"""

from __future__ import annotations

from pathlib import Path

import cv2
import pytest

from r6rounds import analyze
from r6rounds.analyze import DENSE_RESCAN_FPS, Options, ScanStats, rescan
from r6rounds.video import VideoSource

DATA = Path(__file__).parent / "data"
BANNER_FROM, BANNER_TO = 25.30, 25.42      # segundos do recorte (49:15,30 a 49:15,42 no vídeo)


@pytest.fixture(scope="module")
def reader():
    from r6rounds.banner import BannerReader

    return BannerReader()


@pytest.fixture
def clip(monkeypatch):
    """Recorte de 24 s a 27 s: o quadro do banner só entre BANNER_FROM e BANNER_TO."""
    before = cv2.imread(str(DATA / "arial_7_10_49m15_antes.jpg"))
    banner = cv2.imread(str(DATA / "arial_7_10_49m15_banner.jpg"))
    asked = []

    def iter_frames(path, fps, *, start=None, end=None, **_):
        asked.append(fps)
        n = int(round(start * fps))
        while n / fps <= end:
            t = n / fps
            if t >= start:
                yield t, (banner if BANNER_FROM <= t <= BANNER_TO else before)
            n += 1

    monkeypatch.setattr(analyze, "iter_frames", iter_frames)
    return VideoSource(path=Path("arial.mp4"), title="vs ARIAL - 7/10"), asked


def _found(source, reader, dense):
    dets, _ = rescan(source, reader, [(24.0, 27.0)], Options(max_height=720, read_scores=False),
                     log=lambda *_: None, stats=ScanStats(), dense=dense)
    return [(d.reading.round_no, d.reading.result) for d in dets]


def test_one_frame_per_second_misses_the_last_banner(clip, reader):
    source, asked = clip
    assert _found(source, reader, dense=[]) == []
    assert asked == [1.0]


def test_dense_rescan_of_the_last_round_finds_it(clip, reader):
    source, asked = clip
    assert _found(source, reader, dense=[(20.0, 30.0)]) == [(12, "W")]
    assert asked == [DENSE_RESCAN_FPS]
