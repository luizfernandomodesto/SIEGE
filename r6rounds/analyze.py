"""Varre o vídeo: acha as telas da grade, lê os banners e o placar de cada round."""

from __future__ import annotations

import time
from collections import Counter
from dataclasses import dataclass, field

import cv2
import numpy as np

from .banner import MIN_ALIGNED_GLYPHS, OCR_BAND, BannerReader, aligned_white_glyphs, crop_fraction, normalize_frame
from .layout import LayoutTracker
from .rounds import Detection, MatchMap, ScoreObs, build_rounds, gap_windows
from .scoreboard import read_scoreboard
from .video import VideoSource, format_time, iter_frames, parse_area, probe

# Depois do primeiro banner de um round, procura o placar por este tempo.
SCORE_WATCH_S = 40.0
# Banner de outro round só aparece bem depois (preparação + ação).
NEW_ROUND_AFTER_S = 20.0
# O banner fica ~4 s na tela; se a MESMA tela volta a mostrar um banner depois
# de tanto tempo sem ele, é o round seguinte.
SAME_TILE_GAP_S = 8.0
# Telas da reanálise ganham ids próprios (a grade pode ter mudado).
RESCAN_TILE_OFFSET = 1000
# Depois de ler a tela entre rounds (fase de ban, troca de lado) numa tela, não
# faz OCR de novo nela enquanto essa tela continuar aparecendo (sem buracos
# maiores que isso).
INTRO_CONTINUOUS_S = 3.0
# OCRs por tela em cada round (inclui tentativas que não leram nada).
MAX_ATTEMPTS_PER_TILE = 4


@dataclass
class Options:
    fps: float = 2.0
    start: float | None = None
    end: float | None = None
    area: str | None = None       # força uma região única (desliga a detecção da grade)
    rescan: bool = True
    max_height: int = 1080
    read_scores: bool = True
    max_rounds: int = 12          # rounds no máximo por partida (scrim de 12 rounds)


@dataclass
class ScanStats:
    tiles_seen: Counter = field(default_factory=Counter)
    banner_ocr: int = 0
    score_ocr: int = 0
    layout_changes: int = 0


def _thumb(tile: np.ndarray) -> np.ndarray:
    crop = crop_fraction(tile, OCR_BAND)
    scale = 360 / crop.shape[1]
    return cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)


class Progress:
    def __init__(self, start: float, end: float, label: str, log, step: int = 5, callback=None):
        self.start, self.end, self.label, self.log, self.step = start, end, label, log, step
        self.callback = callback
        self.t0 = time.time()
        self.next_pct = 0

    def update(self, t: float, found: int, extra: str = "") -> None:
        span = max(1e-6, self.end - self.start)
        pct = int(100 * (t - self.start) / span)
        if self.callback is not None:
            self.callback(min(100.0, 100 * (t - self.start) / span), self.label)
        if pct >= self.next_pct:
            self.next_pct = pct + self.step
            elapsed = time.time() - self.t0
            eta = elapsed * (100 - pct) / pct if pct > 0 else 0
            self.log(
                f"  {self.label} {pct:3d}%  (vídeo {format_time(t)})  "
                f"banners lidos: {found}{extra}  restante ~{format_time(eta)}"
            )


class RoundWindow:
    """Estado de um round enquanto os banners e o placar aparecem nas telas."""

    def __init__(self, t: float):
        self.start = t
        self.last_banner = t
        self.reads_per_tile: Counter = Counter()
        self.attempts: Counter = Counter()
        self.count = 0
        self.confident: dict[int, tuple[int, str]] = {}
        self.numbers: Counter = Counter()
        self.score_tries: dict[int, float] = {}
        self.scores: Counter = Counter()
        self.score_done = False
        self.tile_seen: dict[int, float] = {}   # último quadro com banner em cada tela

    def is_new_round(self, tile: int, t: float) -> bool:
        if t - self.last_banner > NEW_ROUND_AFTER_S:
            return True
        return tile in self.tile_seen and t - self.tile_seen[tile] > SAME_TILE_GAP_S

    @property
    def round_no(self) -> int | None:
        return self.numbers.most_common(1)[0][0] if self.numbers else None

    def add(self, det: Detection) -> None:
        self.count += 1
        self.reads_per_tile[det.tile] += 1
        self.last_banner = max(self.last_banner, det.t)
        r = det.reading
        if r.round_no is not None:
            self.numbers[r.round_no] += 1
        if r.round_no is not None and r.result is not None:
            self.confident[det.tile] = (r.round_no, r.result)

    def banner_done(self, n_tiles: int) -> bool:
        if not self.confident:
            return False
        top, count = Counter(self.confident.values()).most_common(1)[0]
        return count >= min(3, max(1, n_tiles))

    def wants_banner(self, tile: int, n_tiles: int) -> bool:
        return (not self.banner_done(n_tiles) and self.reads_per_tile[tile] < 2
                and self.attempts[tile] < MAX_ATTEMPTS_PER_TILE)

    def wants_score(self, tile: int, t: float, interval: float) -> bool:
        return (not self.score_done and t - self.start <= SCORE_WATCH_S
                and t - self.score_tries.get(tile, -1e9) >= interval)

    def add_score(self, us: int, them: int) -> None:
        self.scores[(us, them)] += 1
        n = self.round_no
        if self.scores[(us, them)] >= 2 and (n is None or us + them == n):
            self.score_done = True


def _make_tracker(source: VideoSource, opts: Options, frame: np.ndarray) -> LayoutTracker:
    if not opts.area:
        return LayoutTracker()
    width, height, _ = probe(source.path)
    x, y, w, h = parse_area(opts.area, width, height)
    sx, sy = frame.shape[1] / width, frame.shape[0] / height
    return LayoutTracker(fixed_area=(int(x * sx), int(y * sy), int(w * sx), int(h * sy)))


def scan(
    source: VideoSource,
    reader: BannerReader,
    opts: Options,
    *,
    log=print,
    on_progress=None,
) -> list[MatchMap]:
    _, _, duration = probe(source.path)
    start = opts.start or 0.0
    end = opts.end if opts.end is not None else (duration or 0.0)
    log(f"Analisando '{source.title}' ({format_time(start)} até {format_time(end)})...")

    detections: list[Detection] = []
    scores: list[ScoreObs] = []
    stats = ScanStats()
    tracker = None
    window: RoundWindow | None = None
    windows_without_score = 0
    intro_seen: dict[int, float] = {}   # tela -> último quadro da tela entre rounds já lida
    progress = Progress(start, end, "varredura", log, callback=on_progress)

    for t, frame in iter_frames(source.path, opts.fps, start=start, end=opts.end, max_height=opts.max_height):
        if tracker is None:
            tracker = _make_tracker(source, opts, frame)
        tiles = tracker.update(frame)
        stats.tiles_seen[len(tiles)] += 1

        if window is not None and t - window.last_banner > NEW_ROUND_AFTER_S and t - window.start > SCORE_WATCH_S:
            windows_without_score = 0 if window.scores else windows_without_score + 1
            window = None
        # Se o placar nunca aparece, tenta menos vezes para não desperdiçar tempo.
        score_interval = 2.0 if windows_without_score < 3 else 6.0

        for tile in tiles:
            img = tile.crop(frame)
            if img.shape[0] < 40 or img.shape[1] < 60:
                continue
            if aligned_white_glyphs(img) >= MIN_ALIGNED_GLYPHS:
                if tile.id in intro_seen:
                    if t - intro_seen[tile.id] <= INTRO_CONTINUOUS_S:
                        intro_seen[tile.id] = t
                        continue
                    del intro_seen[tile.id]
                if window is not None and window.is_new_round(tile.id, t):
                    windows_without_score = 0 if window.scores else windows_without_score + 1
                    window = None
                if window is None:
                    window = RoundWindow(t)
                window.tile_seen[tile.id] = t
                if window.wants_banner(tile.id, len(tiles)):
                    norm = normalize_frame(img)
                    stats.banner_ocr += 1
                    window.attempts[tile.id] += 1
                    reading, intro = reader.scan(norm)
                    if reading is not None:
                        det = Detection(t, reading, _thumb(norm), tile.id)
                        detections.append(det)
                        window.add(det)
                    elif intro is not None:
                        # Tela entre rounds: placar depois do round anterior.
                        scores.append(ScoreObs(t, intro.us, intro.them, None, tile.id, kind="intro"))
                        intro_seen[tile.id] = t
                        if window.count == 0:
                            window = None  # não era banner de resultado
                elif window.banner_done(len(tiles)):
                    window.last_banner = t
            elif opts.read_scores and window is not None and window.wants_score(tile.id, t, score_interval):
                window.score_tries[tile.id] = t
                stats.score_ocr += 1
                score = read_scoreboard(reader, img)
                if score is not None:
                    scores.append(ScoreObs(t, score.us, score.them, score.map_name, tile.id))
                    window.add_score(score.us, score.them)
        progress.update(t, len(detections), f"  placares: {len(scores)}  telas: {len(tiles)}")

    if tracker is not None:
        stats.layout_changes = tracker.changes
    maps = build_rounds(detections, scores, max_rounds=opts.max_rounds)

    if opts.rescan:
        windows = gap_windows(maps, start)
        windows = [(max(lo, start), min(hi, end)) for lo, hi in windows if min(hi, end) > max(lo, start)]
        if windows:
            total = sum(hi - lo for lo, hi in windows)
            log(f"Rounds em dúvida; reanalisando {len(windows)} trecho(s) "
                f"({format_time(total)} de vídeo) com mais cuidado...")
            extra_dets, extra_scores = rescan(source, reader, windows, opts, log=log, on_progress=on_progress)
            if extra_dets or extra_scores:
                maps = build_rounds(detections + extra_dets, scores + extra_scores, max_rounds=opts.max_rounds)
    return maps


def rescan(
    source: VideoSource,
    reader: BannerReader,
    windows: list[tuple[float, float]],
    opts: Options,
    *,
    log=print,
    on_progress=None,
) -> tuple[list[Detection], list[ScoreObs]]:
    """Segunda passada só nos trechos suspeitos: pré-filtro relaxado e placar a cada 3 s."""
    found: list[Detection] = []
    scores: list[ScoreObs] = []
    for lo, hi in windows:
        progress = Progress(lo, hi, "reanálise", log, step=50, callback=on_progress)
        tracker = None
        last_score: dict[int, float] = {}
        for t, frame in iter_frames(source.path, 1.0, start=lo, end=hi, max_height=opts.max_height):
            if tracker is None:
                tracker = _make_tracker(source, opts, frame)
            for tile in tracker.update(frame):
                img = tile.crop(frame)
                if img.shape[0] < 40 or img.shape[1] < 60:
                    continue
                if aligned_white_glyphs(img) >= 3:
                    norm = normalize_frame(img)
                    reading, intro = reader.scan(norm)
                    if reading is not None:
                        found.append(Detection(t, reading, _thumb(norm), RESCAN_TILE_OFFSET + tile.id))
                        continue
                    if intro is not None:
                        scores.append(ScoreObs(t, intro.us, intro.them, None, RESCAN_TILE_OFFSET + tile.id,
                                               kind="intro"))
                        continue
                if opts.read_scores and t - last_score.get(tile.id, -1e9) >= 3.0:
                    last_score[tile.id] = t
                    score = read_scoreboard(reader, img)
                    if score is not None:
                        scores.append(ScoreObs(t, score.us, score.them, score.map_name, RESCAN_TILE_OFFSET + tile.id))
            progress.update(t, len(found))
    return found, scores
