"""Varre o vídeo procurando banners de fim de round."""

from __future__ import annotations

import time
from dataclasses import dataclass

import cv2
import numpy as np

from .banner import OCR_BAND, BannerReader, aligned_white_glyphs, crop_fraction, MIN_ALIGNED_GLYPHS
from .rounds import Detection, RoundEvent, build_rounds, gap_windows
from .video import VideoSource, format_time, iter_frames, probe


@dataclass
class Options:
    fps: float = 2.0
    start: float | None = None
    end: float | None = None
    area: str | None = None
    rescan: bool = True


def _thumb(frame: np.ndarray) -> np.ndarray:
    crop = crop_fraction(frame, OCR_BAND)
    scale = 360 / crop.shape[1]
    return cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)


class Progress:
    def __init__(self, start: float, end: float, label: str, log, step: int = 5):
        self.start, self.end, self.label, self.log, self.step = start, end, label, log, step
        self.t0 = time.time()
        self.next_pct = 0

    def update(self, t: float, found: int) -> None:
        span = max(1e-6, self.end - self.start)
        pct = int(100 * (t - self.start) / span)
        if pct >= self.next_pct:
            self.next_pct = pct + self.step
            elapsed = time.time() - self.t0
            eta = elapsed * (100 - pct) / pct if pct > 0 else 0
            self.log(
                f"  {self.label} {pct:3d}%  (vídeo {format_time(t)})  "
                f"banners lidos: {found}  restante ~{format_time(eta)}"
            )


def scan(
    source: VideoSource,
    reader: BannerReader,
    opts: Options,
    *,
    log=print,
) -> list[list[RoundEvent]]:
    _, _, duration = probe(source.path)
    start = opts.start or 0.0
    end = opts.end if opts.end is not None else (duration or 0.0)
    log(f"Analisando '{source.title}' ({format_time(start)} até {format_time(end)})...")

    detections: list[Detection] = []
    progress = Progress(start, end, "varredura", log)
    for t, frame in iter_frames(source.path, opts.fps, start=start, end=opts.end, area=opts.area):
        if aligned_white_glyphs(frame) >= MIN_ALIGNED_GLYPHS:
            reading = reader.read(frame)
            if reading is not None:
                detections.append(Detection(t, reading, _thumb(frame)))
        progress.update(t, len(detections))

    maps = build_rounds(detections)

    if opts.rescan:
        windows = gap_windows(maps, start)
        windows = [(max(lo, start), min(hi, end)) for lo, hi in windows if min(hi, end) > max(lo, start)]
        if windows:
            total = sum(hi - lo for lo, hi in windows)
            log(f"Faltaram rounds na sequência; reanalisando {len(windows)} trecho(s) "
                f"({format_time(total)} de vídeo) com mais cuidado...")
            extra = rescan(source, reader, windows, opts, log=log)
            if extra:
                maps = build_rounds(detections + extra)
    return maps


def rescan(
    source: VideoSource,
    reader: BannerReader,
    windows: list[tuple[float, float]],
    opts: Options,
    *,
    log=print,
) -> list[Detection]:
    """Segunda passada: pré-filtro relaxado + OCR a cada 2 s, só nos trechos suspeitos."""
    found: list[Detection] = []
    for lo, hi in windows:
        progress = Progress(lo, hi, "reanálise", log, step=50)
        for i, (t, frame) in enumerate(iter_frames(source.path, 1.0, start=lo, end=hi, area=opts.area)):
            if i % 2 == 0 or aligned_white_glyphs(frame) >= 3:
                reading = reader.read(frame)
                if reading is not None:
                    found.append(Detection(t, reading, _thumb(frame)))
            progress.update(t, len(found))
    return found
