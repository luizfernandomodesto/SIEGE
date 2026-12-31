"""Varre o vídeo: acha as telas da grade, lê os banners e o placar de cada round."""

from __future__ import annotations

import os
import queue
import time
from collections import Counter
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field

import cv2
import numpy as np

from .banner import (
    MIN_ALIGNED_GLYPHS, OCR_BAND, PREFILTER_BAND, BannerReader, aligned_white_glyphs, crop_fraction, normalize_frame,
)
from .layout import LayoutTracker
from .lobby import read_lobby
from .readings import dump as dump_readings
from .rounds import (
    Detection, MatchMap, ScoreObs, build_rounds, gap_windows, last_banner_windows, lobby_banner_checks,
    lobby_suspects,
)
from .scoreboard import read_scoreboard
from .video import (VideoSource, add_stage, format_time, iter_frames, keyframe_interval, parse_area, probe,
                    stage_mark, stages_text)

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
# Aviso comprido no meio da tela ("YOUR TEAM DROPPED THE DEFUSER", "ACTIVATED
# DEFUSER FOUND": 15 letras alinhadas ou mais) não é o banner ("LOST ROUND 12"
# tem 11). Ele tem as tentativas dele e não gasta as do banner, que muitas vezes
# vem logo depois (SSG 8/30, SR 9/3 e SSG 9/20: o aviso gastava as 4 tentativas
# de todas as telas e o banner do round 1 ficava sem OCR).
LONG_TEXT_GLYPHS = 15
# Enquanto o round ainda não tem banner lido, texto que volta à mesma tela depois
# de um vão sem texto (pelo menos tanto tempo e pelo menos um quadro lido sem texto,
# ``_new_text_gap``) é outro texto: outro aviso, ou o banner que veio depois do
# aviso. As tentativas de texto do tamanho do banner dessa tela recomeçam (as do
# aviso comprido não: ele nunca é o banner). No DZ 12/10 Fortress, atacando,
# "DEFUSER PICKED UP" (11 a 15 letras alinhadas) e "YOUR TEAM DROPPED THE
# DEFUSER" gastavam as tentativas, e o "WON ROUND 1", 1,5 s depois, ficava sem
# OCR (rounds 1 a 3 sem banner, sem placar e sem kills).
NEW_TEXT_GAP_S = 1.0
# ... no máximo tantas vezes por tela no round: texto que pisca (ou que o
# pré-filtro pega um quadro sim, outro não) não ganha um OCR a cada quadro.
MAX_NEW_TEXT_RESTARTS = 3
# Tentativas de ler o placar pós-round por round. A tela entre rounds já traz o
# placar; o pós-round serve mais para o nome do mapa e como reserva.
SCORE_BUDGET = 4
SCORE_BUDGET_WITH_INTROS = 2
SCORE_INTERVAL_S = 3.0
SCORE_AFTER_BANNER_S = 12.0
# Mesma imagem (diferença média menor que isso, em 0-255) na mesma tela: não lê de novo.
SAME_IMAGE_DIFF = 3.0
# ...por tantos segundos depois de lida; passado isso, lê outra vez. A varredura compara com
# todas as imagens lidas na tela nesse tempo (até a 0.17.10, só com a última). Com a tela
# parada e dois avisos se alternando, cada volta do primeiro era lida de novo e gastava uma
# tentativa do round. E as tentativas que recomeçam (``NEW_TEXT_GAP_S``) fazem leituras a
# mais antes do banner: elas tiravam da memória a imagem lida antes, que era relida na
# janela seguinte, e a varredura com os recomeços perdia um banner que a 0.17.10 lia
# (roteiros da revisão da 0.17.11, em ``tests/test_scan_real.py``).
SAME_IMAGE_S = 60.0
# Decodifica só quadros-chave se eles vierem pelo menos a cada tantos segundos.
MAX_KEYFRAME_INTERVAL_S = 2.1
# Procura do lobby: um quadro a cada tantos segundos, uma tela por quadro
# (revezando). O lobby fica na tela por bem mais que isso.
LOBBY_STEP_S = 3.0
# Reanálise do último round de um mapa: quadros por segundo. Quem sai da partida
# logo depois do último banner tira a tela da grade: o banner pode ficar só uma
# fração de segundo (Arial 7/10, Kafe: 8 quadros, 0,13 s). A 12 por segundo
# nenhum banner de 0,1 s escapa.
DENSE_RESCAN_FPS = 12.0
# Na reanálise densa, depois de ler um banner numa tela, espera isso antes de
# fazer OCR nela de novo (o mesmo banner fica uns segundos na tela).
DENSE_READ_GAP_S = 1.5
# ...e, depois de um OCR sem banner (aviso no meio da tela, "ENEMIES PLANTED THE
# DEFUSER"), não lê de novo enquanto o texto continua o mesmo (mesma quantidade
# de letras alinhadas), por até isso.
DENSE_SAME_TEXT_S = 1.0
# O lobby só vale se for visto de novo (em qualquer tela) pelo menos tanto tempo
# depois, e no máximo até LOBBY_CONFIRM_WINDOW_S: telas da partida que passam
# rápido não confirmam.
LOBBY_CONFIRM_MIN_S = 5.0
LOBBY_CONFIRM_WINDOW_S = 45.0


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
    decode: str = "auto"          # "auto", "keyframes" (só quadros-chave) ou "full"
    lobby: bool = True            # procura o lobby para confirmar remake / partida nova
    bans: bool = True             # lê os operadores banidos (ícones do HUD na escolha de operador)
    kills: bool = False           # lê o kill feed (kills e mortes do nosso time; precisa de 1080p)
    box: bool = True              # grava a caixa-preta (``caixapreta``: pedaços do vídeo, que nada decide)


@dataclass
class ScanStats:
    tiles_seen: Counter = field(default_factory=Counter)
    banner_ocr: int = 0
    score_ocr: int = 0
    lobby_ocr: int = 0
    skipped_same_image: int = 0
    layout_changes: int = 0
    # Tempo (segundos) de cada etapa, para o resumo e para saber onde o tempo vai.
    t_scan: float = 0.0       # varredura do vídeo inteiro
    t_scan_ocr: float = 0.0   # parte da varredura gasta no OCR
    t_lobby: float = 0.0
    t_rescan: float = 0.0
    t_bans: float = 0.0
    ban_windows: int = 0      # escolhas de operador lidas atrás dos bans
    t_kills: float = 0.0      # passada do kill feed (2 quadros por segundo dentro dos mapas)
    # por que os kills não foram lidos, ou o aviso de jogador quase sem kill nem morte (None: lidos ou não pedidos)
    kills_note: str | None = None
    # Telas de revelação dos bans achadas na varredura (reveal.Reveal) e fotos delas.
    reveals: list = field(default_factory=list)
    reveal_photos: list = field(default_factory=list)
    reveal_ocr: int = 0
    t_total: float = 0.0
    # Custo de cada etapa nesta thread (video.add_stage): passadas do ffmpeg, decodificador (GPU
    # ou CPU), espera por quadro, CPU. Só para o registro: nenhuma decisão usa isso.
    stages: dict = field(default_factory=dict)
    # Entradas da montagem dos rounds (para leituras.json.gz; ver readings.py).
    readings: dict | None = None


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

    def __init__(self, t: float, score_budget: int = SCORE_BUDGET):
        self.start = t
        self.score_budget = score_budget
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
        self.restarts: Counter = Counter()      # recomeços das tentativas de cada tela (texto novo)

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

    def text_is_new(self, tile: int, t: float, gap: float) -> bool:
        """Texto que voltou à tela depois de ``gap`` segundos sem texto, com o round ainda sem
        banner lido, tentativas de texto do tamanho do banner já usadas nessa tela e recomeços
        sobrando (``MAX_NEW_TEXT_RESTARTS``). Só consulta: a leitura adiantada usa para prever."""
        seen = self.tile_seen.get(tile)
        return (self.count == 0 and seen is not None and t - seen >= gap - 1e-6
                and self.attempts[self.slot(tile, 0)] > 0 and self.restarts[tile] < MAX_NEW_TEXT_RESTARTS)

    def new_text(self, tile: int, t: float, gap: float) -> None:
        """Texto novo (``text_is_new``): as tentativas de texto do tamanho do banner dessa tela
        recomeçam."""
        if self.text_is_new(tile, t, gap):
            self.restarts[tile] += 1
            del self.attempts[self.slot(tile, 0)]

    def wants_banner(self, tile: int, n_tiles: int, glyphs: int = 0, fresh: bool = False) -> bool:
        """``fresh``: as tentativas de texto do tamanho do banner vão recomeçar neste quadro (só
        a leitura adiantada passa, para prever sem mudar o estado)."""
        slot = self.slot(tile, glyphs)
        used = 0 if fresh and slot == self.slot(tile, 0) else self.attempts[slot]
        return not self.banner_done(n_tiles) and self.reads_per_tile[tile] < 2 and used < MAX_ATTEMPTS_PER_TILE

    @staticmethod
    def slot(tile: int, glyphs: int) -> tuple[int, bool]:
        """Contador de tentativas: texto do tamanho do banner ou aviso comprido."""
        return tile, glyphs >= LONG_TEXT_GLYPHS

    def wants_score(self, tile: int, t: float, interval: float) -> bool:
        # O placar aparece na mesma tela logo depois que o banner some: só tenta
        # nas telas que acabaram de mostrar o banner deste round.
        seen = self.tile_seen.get(tile)
        return (not self.score_done and self.score_budget > 0 and seen is not None
                and 0 < t - seen <= SCORE_AFTER_BANNER_S
                and t - self.score_tries.get(tile, -1e9) >= interval)

    def add_score(self, us: int, them: int) -> None:
        self.scores[(us, them)] += 1
        n = self.round_no
        if (n is not None and us + them == n) or self.scores[(us, them)] >= 2:
            self.score_done = True


def _make_tracker(source: VideoSource, opts: Options, frame: np.ndarray) -> LayoutTracker:
    if not opts.area:
        return LayoutTracker()
    width, height, _ = probe(source.path)
    x, y, w, h = parse_area(opts.area, width, height)
    sx, sy = frame.shape[1] / width, frame.shape[0] / height
    return LayoutTracker(fixed_area=(int(x * sx), int(y * sy), int(w * sx), int(h * sy)))


class _SameImage:
    """Lembra o que já foi lido em cada tela, para não repetir o OCR da mesma imagem: a
    varredura, tudo o que leu nos últimos ``SAME_IMAGE_S`` segundos; a reanálise
    (``only_last``), só a última imagem, como as duas faziam até a 0.17.10."""

    def __init__(self, only_last: bool = False):
        self.only_last = only_last
        self.read: dict[int, list[tuple[float, np.ndarray]]] = {}

    @staticmethod
    def signature(tile: np.ndarray) -> np.ndarray:
        band = cv2.cvtColor(crop_fraction(tile, PREFILTER_BAND), cv2.COLOR_BGR2GRAY)
        return cv2.resize(band, (48, 16), interpolation=cv2.INTER_AREA).astype(np.int16)

    def seen(self, tile_id: int, t: float, sig: np.ndarray) -> bool:
        return any(t - t0 <= SAME_IMAGE_S and float(np.abs(sig - prev).mean()) < SAME_IMAGE_DIFF
                   for t0, prev in self.read.get(tile_id, ()))

    def remember(self, tile_id: int, t: float, sig: np.ndarray) -> None:
        recent = () if self.only_last else self.read.get(tile_id, ())
        self.read[tile_id] = [(t0, prev) for t0, prev in recent if t - t0 <= SAME_IMAGE_S] + [(t, sig)]


def ocr_helpers(cpus: int | None = None) -> int:
    """Leitores de OCR extras de cada análise (0 = tudo num leitor só, como antes).

    Cada OCR usa 2 núcleos; com 2 análises ao mesmo tempo (6 núcleos ou mais),
    cada uma fica com metade do processador. 12 núcleos: 2 extras por análise.
    No modo leve, nenhum extra."""
    from . import effort

    if effort.light():
        return 0
    cpus = cpus if cpus is not None else (os.cpu_count() or 2)
    workers = 2 if cpus >= 6 else 1          # o mesmo de job.analysis_workers
    return max(0, min(3, cpus // (2 * workers) - 1))


class ParallelOcr:
    """Lê ao mesmo tempo as telas de um quadro que vão precisar de OCR.

    Num quadro com o banner (ou o aviso "ENEMIES PLANTED THE DEFUSER") em 3
    telas, antes eram 3 OCRs um depois do outro. Agora a 1ª tela é lida aqui e
    as outras por leitores auxiliares, ao mesmo tempo. A varredura continua
    decidindo tela por tela, na mesma ordem e com o mesmo estado: só pega o
    resultado pronto em vez de esperar o OCR (o OCR da mesma imagem dá sempre o
    mesmo resultado). Uma leitura adiantada que a varredura acabe não usando
    (a tela anterior completou o round) é só descartada. Nenhuma decisão muda.
    """

    def __init__(self, reader: BannerReader, helpers: int):
        self.reader = reader
        self.pool = None
        self.idle: queue.Queue = queue.Queue()
        self.pending: dict[int, Future] = {}
        if helpers > 0:
            # os auxiliares ficam com o leitor (uma análise atrás da outra reaproveita)
            spare = getattr(reader, "_ocr_helpers", None)
            if spare is None or len(spare) < helpers:
                spare = list(spare or []) + [type(reader)() for _ in range(helpers - len(spare or []))]
                try:
                    reader._ocr_helpers = spare
                except AttributeError:
                    pass
            for helper in spare[:helpers]:
                self.idle.put(helper)
            self.pool = ThreadPoolExecutor(helpers, thread_name_prefix="r6rounds-ocr")

    def _read(self, image: np.ndarray):
        helper = self.idle.get()
        try:
            return helper.scan(image)
        finally:
            self.idle.put(helper)

    def ahead(self, jobs: list[tuple[int, np.ndarray]]) -> None:
        """Começa a ler as telas ``jobs`` (id, imagem), menos a 1ª (lida aqui, na hora)."""
        self.drop()
        if self.pool is None or len(jobs) < 2:
            return
        for tile_id, image in jobs[1:]:
            self.pending[tile_id] = self.pool.submit(self._read, image)

    def scan(self, tile_id: int, image: np.ndarray):
        job = self.pending.pop(tile_id, None)
        return job.result() if job is not None else self.reader.scan(image)

    def drop(self) -> None:
        for job in self.pending.values():
            job.cancel()
        self.pending = {}

    def close(self) -> None:
        self.drop()
        if self.pool is not None:
            self.pool.shutdown(wait=True)


def _decode_plan(source: VideoSource, opts: Options, start: float, log) -> tuple[bool, float]:
    """(só quadros-chave?, quadros por segundo analisados)."""
    if opts.decode == "full":
        return False, opts.fps
    gop = keyframe_interval(source.path, start)
    if opts.decode == "keyframes" or (gop is not None and gop <= MAX_KEYFRAME_INTERVAL_S):
        if gop:
            log(f"  quadros-chave a cada {gop:.1f} s: decodificando só eles (mais rápido e mais leve)")
            return True, min(opts.fps, 1.0 / gop)
        return True, 0.5
    if gop is not None:
        log(f"  quadros-chave a cada {gop:.1f} s: decodificando o vídeo inteiro")
    return False, opts.fps


def scan(
    source: VideoSource,
    reader: BannerReader,
    opts: Options,
    *,
    log=print,
    on_progress=None,
    stats: ScanStats | None = None,
) -> list[MatchMap]:
    _, _, duration = probe(source.path)
    start = opts.start or 0.0
    end = opts.end if opts.end is not None else (duration or 0.0)
    log(f"Analisando '{source.title}' ({format_time(start)} até {format_time(end)})...")
    t_begin = time.time()
    scan_mark = stage_mark()
    keyframes_only, fps = _decode_plan(source, opts, start, log)

    detections: list[Detection] = []
    scores: list[ScoreObs] = []
    stats = stats if stats is not None else ScanStats()
    tracker = None
    window: RoundWindow | None = None
    windows_without_score = 0
    intro_seen: dict[int, float] = {}   # tela -> último quadro da tela entre rounds já lida
    last_intro_t = -1e9

    same = _SameImage()
    # Tolerância de "continua na mesma tela" proporcional ao intervalo entre quadros.
    continuous = max(INTRO_CONTINUOUS_S, 1.6 / fps)
    progress = Progress(start, end, "varredura", log, callback=on_progress)
    ocr = ParallelOcr(reader, ocr_helpers())
    watch = _reveal_watch(reader) if opts.bans else None
    box = None
    if opts.box:
        from .caixapreta import Recorder

        box = Recorder(log, None if end is None else end - (start or 0.0))
    try:
        for t, frame in iter_frames(source.path, fps, start=start, end=opts.end, max_height=opts.max_height,
                                    keyframes_only=keyframes_only):
            if tracker is None:
                tracker = _make_tracker(source, opts, frame)
            tiles = tracker.update(frame)
            stats.tiles_seen[len(tiles)] += 1
            before = len(detections), stats.banner_ocr
            window, windows_without_score, last_intro_t = _scan_frame(
                t, frame, tiles, fps, window, windows_without_score, last_intro_t, intro_seen, same, continuous,
                ocr, reader, opts, stats, detections, scores, watch)
            if box is not None:
                box.scan_frame(t, frame, len(detections) > before[0], stats.banner_ocr > before[1])
            progress.update(t, len(detections), f"  placares: {len(scores)}  telas: {len(tiles)}")
    except BaseException:
        if box is not None:
            box.discard()
        raise
    finally:
        ocr.close()
    if box is not None:
        box.scan_done()
    if watch is not None:
        stats.reveals, stats.reveal_photos, stats.reveal_ocr = watch.reveals, watch.photos, watch.ocr

    if tracker is not None:
        stats.layout_changes = tracker.changes
    stats.t_scan = time.time() - t_begin
    add_stage(stats.stages, "varredura", scan_mark)
    try:
        return _finish_scan(source, reader, opts, keyframes_only, start, end, t_begin, detections, scores, stats, log,
                            on_progress, box)
    except BaseException:
        if box is not None:
            box.discard()
        raise


def _reveal_watch(reader):
    """Procura da tela de revelação dos bans durante a varredura (só observa)."""
    from .bans import operator_sides
    from .reveal import RevealWatch

    sides = operator_sides()
    codes = {side: {c for c, s in sides.items() if side in s} for side in ("atk", "def")}
    return RevealWatch(reader, codes)


def _new_text_gap(fps: float) -> float:
    """O vão sem texto que faz o texto ser novo (``RoundWindow.text_is_new``): ``NEW_TEXT_GAP_S``
    e pelo menos um quadro lido sem texto no meio. A 2 quadros por segundo, 1 s; lendo só os
    quadros-chave, a cada 2 s, dois seguidos já ficam 2 s afastados sem ser vão: são 4 s."""
    return max(NEW_TEXT_GAP_S, 1.5 / fps)


def _scan_frame(t, frame, tiles, fps, window, windows_without_score, last_intro_t, intro_seen, same, continuous,
                ocr, reader, opts, stats, detections, scores, watch=None):
    """Um quadro da varredura: decide tela por tela o que ler (banner, tela entre
    rounds, placar). Devolve o estado que passa para o quadro seguinte. ``watch``
    procura a tela de revelação dos bans; não muda nenhuma decisão."""
    if window is not None and t - window.last_banner > NEW_ROUND_AFTER_S and t - window.start > SCORE_WATCH_S:
        windows_without_score = 0 if window.scores else windows_without_score + 1
        window = None
    # Se o placar nunca aparece, tenta menos vezes para não desperdiçar tempo.
    score_interval = max(SCORE_INTERVAL_S, 1.0 / fps) if windows_without_score < 3 else 6.0
    budget = SCORE_BUDGET_WITH_INTROS if t - last_intro_t < 360 else SCORE_BUDGET

    crops = []
    for tile in tiles:
        img = tile.crop(frame)
        small = img.shape[0] < 40 or img.shape[1] < 60
        glyphs = 0 if small else aligned_white_glyphs(img)
        crops.append((tile, img, small, glyphs >= MIN_ALIGNED_GLYPHS, glyphs))
        if watch is not None and not small:
            watch.look(t, tile.id, img)
    # Telas que, pelo estado no começo do quadro, vão precisar de OCR: começam a
    # ser lidas juntas (ParallelOcr). As decisões abaixo continuam as de sempre.
    prepared: dict[int, tuple[np.ndarray, np.ndarray]] = {}
    gap = _new_text_gap(fps)
    if ocr.pool is not None:
        for tile, img, small, banner_like, glyphs in crops:
            if not banner_like or (tile.id in intro_seen and t - intro_seen[tile.id] <= continuous):
                continue
            # Só prevê o texto novo: quem recomeça as tentativas é o laço de baixo (uma
            # tela anterior pode ler o banner neste quadro, e aí não recomeçam). Com ou
            # sem leitores auxiliares, as decisões são as mesmas.
            if (window is not None and not window.is_new_round(tile.id, t)
                    and not window.wants_banner(tile.id, len(tiles), glyphs,
                                                fresh=window.text_is_new(tile.id, t, gap))):
                continue
            sig = same.signature(img)
            if not same.seen(tile.id, t, sig):
                prepared[tile.id] = (sig, normalize_frame(img))
        ocr.ahead([(tile_id, norm) for tile_id, (_, norm) in prepared.items()])

    for tile, img, small, banner_like, glyphs in crops:
        if small:
            continue
        if banner_like:
            if tile.id in intro_seen:
                if t - intro_seen[tile.id] <= continuous:
                    intro_seen[tile.id] = t
                    continue
                del intro_seen[tile.id]
            if window is not None and window.is_new_round(tile.id, t):
                windows_without_score = 0 if window.scores else windows_without_score + 1
                window = None
            if window is None:
                window = RoundWindow(t, budget)
            window.new_text(tile.id, t, gap)
            window.tile_seen[tile.id] = t
            if window.wants_banner(tile.id, len(tiles), glyphs):
                sig, norm = prepared.get(tile.id) or (same.signature(img), None)
                if same.seen(tile.id, t, sig):
                    stats.skipped_same_image += 1
                    continue
                same.remember(tile.id, t, sig)
                norm = norm if norm is not None else normalize_frame(img)
                stats.banner_ocr += 1
                window.attempts[window.slot(tile.id, glyphs)] += 1
                t_ocr = time.perf_counter()
                reading, intro = ocr.scan(tile.id, norm)
                stats.t_scan_ocr += time.perf_counter() - t_ocr
                if reading is not None:
                    det = Detection(t, reading, _thumb(norm), tile.id)
                    detections.append(det)
                    window.add(det)
                elif intro is not None:
                    # Tela entre rounds: placar depois do round anterior.
                    scores.append(ScoreObs(t, intro.us, intro.them, None, tile.id, kind="intro"))
                    intro_seen[tile.id] = t
                    last_intro_t = t
                    if window.count == 0:
                        window = None  # não era banner de resultado
            elif window.banner_done(len(tiles)):
                window.last_banner = t
        elif opts.read_scores and window is not None and window.wants_score(tile.id, t, score_interval):
            window.score_tries[tile.id] = t
            window.score_budget -= 1
            stats.score_ocr += 1
            t_ocr = time.perf_counter()
            score = read_scoreboard(reader, img)
            stats.t_scan_ocr += time.perf_counter() - t_ocr
            if score is not None:
                scores.append(ScoreObs(t, score.us, score.them, score.map_name, tile.id,
                                       timeline=tuple(score.timeline) if score.timeline else None,
                                       causes=score.causes, cause_results=score.cause_results, side=score.side))
                window.add_score(score.us, score.them)
    ocr.drop()       # leitura adiantada que não foi usada
    return window, windows_without_score, last_intro_t


def _finish_scan(source, reader, opts, keyframes_only, start, end, t_begin, detections, scores, stats, log,
                 on_progress, box=None) -> list[MatchMap]:
    """Depois da varredura: lobby, montagem dos rounds e reanálise dos trechos em dúvida."""
    lobbies = LobbySearch(source, reader, opts, keyframes_only, log=log, on_progress=on_progress, stats=stats)
    lobbies.search(detections, scores, start, end)
    stats.readings = dump_readings(detections, scores, max_rounds=opts.max_rounds, lobbies=lobbies.times,
                                   in_lobby=lobbies.with_banner, start=start)
    maps = build_rounds(detections, scores, max_rounds=opts.max_rounds, lobbies=lobbies.times,
                        in_lobby=lobbies.with_banner, start=start)

    if opts.rescan:
        windows = gap_windows(maps, start, max_rounds=opts.max_rounds)
        windows = [(max(lo, start), min(hi, end)) for lo, hi in windows if min(hi, end) > max(lo, start)]
        dense = last_banner_windows(maps, max_rounds=opts.max_rounds)
        if windows:
            total = sum(hi - lo for lo, hi in windows)
            log(f"Rounds em dúvida; reanalisando {len(windows)} trecho(s) "
                f"({format_time(total)} de vídeo) com mais cuidado...")
            t_rescan = time.time()
            mark = stage_mark()
            extra_dets, extra_scores = rescan(source, reader, windows, opts, log=log, on_progress=on_progress,
                                              stats=stats, dense=dense)
            stats.t_rescan += time.time() - t_rescan
            add_stage(stats.stages, "reanálise", mark)
            if extra_dets or extra_scores:
                lobbies.search(detections + extra_dets, scores + extra_scores, start, end)
                stats.readings = dump_readings(detections + extra_dets, scores + extra_scores,
                                               max_rounds=opts.max_rounds, lobbies=lobbies.times,
                                               in_lobby=lobbies.with_banner, start=start)
                maps = build_rounds(detections + extra_dets, scores + extra_scores, max_rounds=opts.max_rounds,
                                    lobbies=lobbies.times, in_lobby=lobbies.with_banner, start=start)
    lobbies.attach(maps)
    if opts.bans and maps:
        read_bans(source, opts, keyframes_only, maps, stats, log=log, on_progress=on_progress)
    if opts.kills and maps:
        read_lobby_names(source, opts, maps, stats, reader, start=start, end=end, log=log, on_progress=on_progress)
        read_kills(source, opts, maps, stats, start=start, end=end, log=log, on_progress=on_progress,
                   reader=reader, box=box)
    if box is not None:
        # a caixa-preta vai para o caixa_preta.zip (``readings.save``), não para o json; nada foi decidido com ela
        from .caixapreta import KEY as BOX_KEY

        if box.finish() is not None and stats.readings is not None:
            stats.readings[BOX_KEY] = box
        else:
            box.discard()
    stats.t_total = time.time() - t_begin
    log(f"  leituras de texto (OCR): {stats.banner_ocr} banners/telas, {stats.score_ocr} placares, "
        f"{stats.lobby_ocr} lobby; {stats.skipped_same_image} repetidas evitadas")
    log(f"  tempo: {timing_text(stats)}")
    if stats.stages:
        log(f"  etapas (leitura do vídeo): {stages_text(stats.stages)}")
    return maps


def read_bans(source: VideoSource, opts: Options, keyframes_only: bool, maps: list[MatchMap], stats: ScanStats,
              *, log=print, on_progress=None) -> None:
    """Operadores banidos de cada mapa (``match.bans``), depois da montagem dos
    rounds: não muda nenhum resultado de round. As leituras vão para
    ``stats.readings["bans"]`` (leituras.json.gz), para refazer a conta sem o vídeo."""
    from .bans import BanSearch, attach_reveal_photos, decide_all

    log("Lendo os operadores banidos (ícones do HUD na escolha de operador)...")
    search = BanSearch(source.path, fps=min(opts.fps, 2.0), max_height=opts.max_height,
                       keyframes_only=keyframes_only, make_tracker=lambda frame: _make_tracker(source, opts, frame),
                       log=log, on_progress=on_progress)
    mark = stage_mark()
    observations = search.run(maps)
    add_stage(stats.stages, "bans", mark)
    decide_all(maps, observations, stats.reveals)
    attach_reveal_photos(maps, stats.reveals, stats.reveal_photos)
    stats.t_bans += search.seconds
    stats.ban_windows += search.windows_read
    if stats.readings is not None:
        stats.readings["bans"] = [o.to_dict() for o in observations]
        # recorte dos ícones de cada leitura (vai para o bans_icones.npz, não para o json)
        from .readings import ICONS_KEY

        stats.readings[ICONS_KEY] = {"blocos": search.blocks, "meta": search.block_meta,
                                     "t": [o.t for o in observations], "tela": [o.tile for o in observations]}
        stats.readings["revelacoes"] = [r.to_dict() for r in stats.reveals]
    if stats.reveals:
        log(f"  telas de revelação dos bans: {len(stats.reveals)} leitura(s)")
    for match in maps:
        log(f"  Mapa {match.number}: {match.bans.text()}")


KILLS_MIN_HEIGHT = 1000       # os kills precisam da live em 1080p


def read_lobby_names(source: VideoSource, opts: Options, maps: list[MatchMap], stats: ScanStats, reader: BannerReader | None,
                     *, start: float = 0.0, end: float | None = None, log=print, on_progress=None) -> None:
    """Os nicks do outro time pela tela do lobby antes de cada mapa (``lobbynomes``), para o nome do adversário em cada kill.
    Leitura à parte, depois de tudo montado: só grava ``stats.readings["lobby_nomes"]`` e os recortes. Nenhuma decisão usa, e
    um erro aqui vira um aviso no registro."""
    if reader is None or stats.readings is None:
        return
    try:
        from .lobbynomes import KEY, SHOTS_KEY, LobbyNames

        if probe(source.path)[1] < KILLS_MIN_HEIGHT:
            return
        search = LobbyNames(source.path, reader, max_height=max(opts.max_height, 1080), log=log, on_progress=on_progress,
                            make_tracker=lambda frame: _make_tracker(source, opts, frame))
        mark = stage_mark()
        search.run(maps, start=start, end=end)
        add_stage(stats.stages, "nomes no lobby", mark)
        stats.readings[KEY] = search.to_dict()
        shots = search.shot_arrays()
        if shots is not None:
            stats.readings[SHOTS_KEY] = shots
        log(f"  Nomes do outro time no lobby: {search.summary()}")
    except Exception as exc:      # noqa: BLE001 (é só mais um campo: a análise segue sem ele)
        log(f"  Nomes do outro time no lobby: não lidos ({type(exc).__name__}: {exc})")


def read_kills(source: VideoSource, opts: Options, maps: list[MatchMap], stats: ScanStats, *, start: float = 0.0,
               end: float | None = None, log=print, on_progress=None, reader: BannerReader | None = None,
               box=None) -> None:
    """Kills e mortes do nosso time em cada round (``ev.kills``), pelo kill feed,
    depois da montagem dos rounds: não muda nenhum resultado de round nem de ban.
    Passada própria a 2 quadros por segundo (todos os quadros decodificados) só
    dentro dos mapas. As notas vão para ``stats.readings["kills"]``. Numa live de uma
    tela só, as linhas do feed são lidas pelo OCR do ``reader`` (``feedocr``)."""
    from .killfeed import (GRID_TAIL_S, SINGLE_TAIL_S, KillFeedSearch, _windows, apply_left, cap_kills, close_counts,
                           decide, from_readings, lent_spans, line_crops, mark_unread, photo_opening, reading_windows,
                           scratch_maps, segments, silent_players, silent_text, single_screen, tile_profiles, to_readings)
    from .readings import after_kills

    _, height, _ = probe(source.path)
    if height < KILLS_MIN_HEIGHT:
        stats.kills_note = (f"kills não lidos: o vídeo é {height}p e a leitura do kill feed precisa de 1080p "
                            "(marque \"Ler kills e mortes\" na janela, ou use --kills, para baixar em 1080)")
        log(f"Kill feed: {stats.kills_note}")
        if stats.readings is not None:
            stats.readings["kills"] = {"nota": stats.kills_note}
        return
    windows = reading_windows(maps)
    spans = [(max(lo, start), hi if end is None else min(hi, end)) for _, lo, hi in windows]
    todo = segments([(None, lo, hi) for lo, hi in spans if hi > lo])
    if not todo:
        return
    total = sum(hi - lo for lo, hi in todo)
    log(f"Lendo o kill feed (kills e mortes do nosso time): {format_time(total)} de vídeo a 2 quadros por segundo...")
    # (cada trecho é lido até SINGLE_TAIL_S depois do fim numa tela só e GRID_TAIL_S na grade, ``KillFeedSearch._frames``;
    # o TAB e o replay do fim do round, até tabkd.TAIL_S depois)
    from . import (bombsite, donocard, feedalt, feedcor, feedmsg, icones, personagens, relogio, replaycard, somafeed, tabgrade,
                   tabkd)

    hints = [o.t for match in maps for o in getattr(match, "scores", []) if o.kind == "placar"]
    # o replay de quem desativou vem logo depois do banner de cada round (também dos descartados)
    banners = sorted(ev.t_start for match in maps for ev in list(match.rounds) + list(getattr(match, "discarded", []))
                     if not ev.placeholder)
    search = KillFeedSearch(source.path, max_height=max(opts.max_height, 1080),
                            make_tracker=lambda frame: _make_tracker(source, opts, frame),
                            log=log, on_progress=on_progress, tail_s=SINGLE_TAIL_S, grid_tail_s=GRID_TAIL_S, tail_end=end,
                            tab=tabkd.TabWatcher(reader, hints), tab_tail_s=tabkd.TAIL_S,
                            replay=replaycard.ReplayWatcher(reader, banners),
                            # na grade, o mesmo replay em todas as telas, só depois do banner dos rounds
                            # em que ele pode dar o nome de quem desativou
                            grid_replay=replaycard.GridReplayWatcher(reader, banners, replaycard.grid_candidates(maps)),
                            # na grade: o nick do card da direita na escolha de operador (o dono da tela)
                            cards=donocard.CardWatcher(reader, donocard.select_spans(_windows(maps))),
                            # a bomb de cada round: a faixa da escolha de operador (defesa) e o "BOMBS FOUND" (ataque)
                            bombs=bombsite.BombWatcher(),
                            # ... e os personagens do nosso time: na mesma tela da escolha (defesa) e na barra de cima
                            # com a fase de ação já começada (ataque)
                            picks=personagens.PickWatcher(reader, [lo for _, lo, _, _ in _windows(maps)]),
                            # a caixa-preta: só olha os quadros já lidos
                            box=box,
                            # o TAB aberto numa tela da grade: o nick do adversário (também só olha)
                            grid_tab=tabgrade.GridTabWatcher())
    if box is not None:
        box.plan(maps)
    mark = stage_mark()
    lines = search.run(todo)
    add_stage(stats.stages, "kills", mark)
    stats.t_kills += search.seconds
    data = to_readings(search)
    if data.get("bomba"):
        bombsite.decide(maps, data["bomba"])
        log(f"  Bomb: {bombsite.summary(maps, search.bombs)}")
    if data.get("personagens"):
        personagens.decide(maps, data["personagens"])
        log(f"  Personagens: {personagens.summary(maps, search.picks)}")
    if "relogio" in data:
        log(f"  Relógio do round: {relogio.summary(search.clock)}")
    # a decisão sai das linhas como o leituras.json.gz as guarda (``Line.to_dict``: notas com 3 casas, horas com 2), as
    # mesmas da refação (``readings.replay``). Com as notas cheias, uma folga ou um empate no limite saía diferente na
    # análise e na refação (Shopify 6/4 Bank round 1: folga de quem matou 0,02975 gravada x KILLER_MARGIN 0,03; e a
    # ordem de duas linhas quase juntas, pela hora com 2 casas), e o que a conferência mede (a refação) não era o que a
    # análise entregava. Os recortes (``line_crops``) continuam saindo das linhas do vídeo (``search.lines``)
    lines = from_readings(data)
    crops = None
    if single_screen(data["telas"], search.frame_w):
        # tela cheia: os moldes dos nomes são do tamanho da grade, então cada linha do feed
        # (recortada em resolução cheia) é lida pelo OCR
        crops = line_crops(search)
        if crops is None or reader is None:
            stats.kills_note = "kills não lidos: live de uma tela só (tela cheia) sem nenhuma linha do kill feed achada"
            data["nota"] = stats.kills_note
            log(f"Kill feed: {stats.kills_note}")
        else:
            from .feedocr import (entries, feed_lines, keep_read, read as read_texts, read_joined, read_neighbors,
                                  sides_by_message, their_teamkills)
            from .rounds import match_entries

            log(f"Kill feed: live de uma tela só: lendo {len(crops['recortes'])} recortes das linhas pelo OCR...")
            t0 = time.time()
            mark = stage_mark()
            data["ocr"] = read_texts(reader, crops)
            crops = keep_read(crops, data["ocr"])
            data["ocr_vizinhas"] = read_neighbors(reader, crops)
            if joined := read_joined(reader, crops):
                data["ocr_emendas"] = joined
            stats.t_kills += time.time() - t0
            add_stage(stats.stages, "kills (OCR das linhas)", mark)
            # o lado do mapa em que o placar não o deu, por quem achou a bomb; os personagens também dependem dele
            for match in sides_by_message(maps, data):
                log(f"  Mapa {match.number}: lado pela mensagem \"has found the bombs\" (começamos: {match.rounds[0].side})")
                if data.get("personagens"):
                    personagens.decide(maps, data["personagens"])
            bombs_with_message(source, opts, maps, data, stats, log=log)
            # o jogador entrou na partida pouco antes da tela "ROUND N+1": o round N não passou no
            # vídeo (NOT IN THE VOD), mesmo com a tela vista bem depois do começo dele
            for ev in match_entries(maps, entries(lines, data["ocr"]), start):
                log(f"  Mapa {ev.map_no} round {ev.round_no}: {ev.notes[1]}")
            decide(maps, feed_lines(lines, data["ocr"], data["ocr_vizinhas"], data.get("ocr_emendas")), single=True,
                   their_tk=their_teamkills(lines, data["ocr"]))
            # o TAB (placar aberto pelo jogador) conserta o round em que a conta do feed não fecha
            tabkd.apply(maps, data.get("tab"), start)
            # os 10 ícones nas fotos da barra de cima: o primeiro duelo de antes da 1ª linha do feed (a refação lê a
            # mesma chave, readings.replay)
            photos = icones.read_photos(crops)
            if photos is not None:
                data[icones.PHOTOS_KEY] = photos
                photo_opening(maps, photos)
            # o card WATCHING do replay dá o nome de quem desativou (a desativação nossa sem dono)
            replaycard.apply(maps, data.get("replay"))
            cap_kills(maps)
            mark_unread(maps, data)
            for match in maps:
                read = sum(ev.kills is not None and not ev.kills.not_read for ev in match.rounds)
                log(f"  Mapa {match.number}: kills lidos em {read} de {len(match.rounds)} rounds")
            if search.tab.frames:
                log(f"  TAB: {tabkd.summary(maps, data.get('tab'))}")
            if "replay" in data:
                log(f"  Replay: {replaycard.summary(maps, data.get('replay'))}")
    elif not any(f["perfil"] is not None for f in data["telas"]):
        stats.kills_note = "kills não lidos: o kill feed não foi achado em nenhuma tela (grade diferente da de 5 telas?)"
        data["nota"] = stats.kills_note
        log(f"Kill feed: {stats.kills_note}")
    else:
        # os recortes das linhas vão sempre para o kills_linhas.npz (desde a 0.17.18; antes, só com
        # um jogador quase sem kill nem morte): com eles, uma leitura nova dos nomes (nick fora do
        # molde, live borrada) é montada e conferida sem o vídeo. Desde a 0.17.27 eles também dizem
        # quais linhas são mensagem do jogo ("X has found the bombs"), que não viram kill (feedmsg)
        crops = line_crops(search)
        kinds: dict[str, set[int]] = {}
        messages = feedmsg.message_lines(crops, kinds)
        if messages is not None:
            data["mensagens"] = messages
        bombs_with_message(source, opts, maps, data, stats, kinds.get("bombs", ()), log=log)
        # a segunda leitura dos nomes nos recortes (feedalt), nas telas em que os moldes de sempre
        # leem pouco (outro jeito de feed, vídeo borrado, nick com outra tag)
        alt = feedalt.second_reading(data, crops)
        if alt is not None:
            data[feedalt.KEY] = alt
            feedalt.attach(lines, alt)
        # a regra das cores (feedcor): nome nosso lido numa caixinha da cor do adversário daquela tela não vale
        colors = feedcor.color_vetoes(data, crops)
        if colors is not None:
            data[feedcor.KEY] = colors
            feedcor.attach(lines, colors)
        pos = (data["objetivo"], data["desarme"], data["dono"])
        args = dict(prompts=data.get("plant_aviso"), cards=data.get("dono_card"), presence=data.get("presenca"),
                    messages=feedmsg.indices(messages), profiles=tile_profiles(data["telas"]), icons=data.get("icones"),
                    lent=lent_spans(data["telas"]), clock=data.get("relogio"))
        # a leitura com os nicks aprendidos (feedalt.labeled_reading): os rótulos saem da decisão com a leitura de
        # sempre; o que ela decide só completa a decisão (killfeed._add_extra), como na refação (readings.replay)
        first = scratch_maps(maps)
        decide(first, feedcor.attach(feedalt.attach(from_readings(data), alt), colors), *pos, **args)
        labeled = feedalt.labeled_reading(data, crops, first)
        data[feedalt.LBL_KEY] = labeled
        extra = renames = None
        if labeled:
            first = scratch_maps(maps)
            decide(first, feedcor.attach(feedalt.attach(from_readings(data), labeled), colors), *pos, **args)
            extra = feedalt.extra_events(first, labeled)
            renames = feedalt.rename_events(first, labeled)
        # a leitura com a rede (feedalt.second_reading com net, desde a 0.17.46) fica no lugar da segunda leitura só
        # na decisão final: a leitura com os nicks aprendidos acima sai da leitura de moldes, como na refação
        # (feedalt.add_to_readings)
        net_alt = feedalt.second_reading(data, crops, net=True) if alt is not None else None
        if net_alt is not None and net_alt.get("rede"):
            alt = net_alt
            data[feedalt.KEY] = alt
            # (0.17.63) linhas novas, como na refação: nas de cima a regra das cores já tinha tirado nomes olhando a leitura de
            # moldes, e a da rede entrava por cima sem passar por ela
            lines = feedcor.attach(feedalt.attach(from_readings(data), alt), colors)
        # a segunda metade das linhas que duraram mais que uma vida: a kill que entrou no lugar da outra
        joined = feedalt.joined_reading(data, crops)
        if joined is not None:
            data[feedalt.JOIN_KEY] = joined
        decide(maps, lines, *pos, labeled=extra, renames=renames, joined=joined, **args)
        # o card WATCHING do replay lido nas telas da grade dá o nome de quem desativou (a desativação
        # nossa sem dono, com o lado DEF firme)
        replaycard.apply_grid(maps, data.get("replay_grade"))
        # quem saiu do jogo no meio do round ("X has left the game") morreu nele
        left = feedalt.who_left(data, crops)
        if left is not None:
            data[feedalt.LEFT_KEY] = left
            apply_left(maps, left["lista"])
        # as mortes deles sem kill nossa e o trecho do round sem tela lida (killfeed.close_counts)
        close_counts(maps, data)
        # e o round que ainda não fecha as 5 kills, pela soma do que as telas leram (somafeed)
        summed = somafeed.complete(maps, data)
        if summed:
            log(f"  Kill feed: {summed} round{'s' if summed != 1 else ''} com as kills pela soma das telas")
        cap_kills(maps)
        mark_unread(maps, data)
        for match in maps:
            read = sum(ev.kills is not None and not ev.kills.not_read for ev in match.rounds)
            log(f"  Mapa {match.number}: kills lidos em {read} de {len(match.rounds)} rounds")
        if "replay_grade" in data:
            log(f"  Replay (grade): {replaycard.grid_summary(maps, data.get('replay_grade'))}")
        if messages and messages["linhas"]:
            log(f"  Kill feed: {feedmsg.summary(messages)}")
        if alt is not None and any(v["usa"] for v in alt["telas"].values()):
            log(f"  Kill feed: {feedalt.summary(alt)}")
        if colors is not None:
            log(f"  Kill feed: {feedcor.summary(colors)}")
        if "dono_card" in data:
            log(f"  Dono das telas pelo card da escolha de operador: {donocard.summary(search.cards)}")
        silent = silent_players(maps)
        if silent:
            stats.kills_note = silent_text(silent)
            data["aviso"] = stats.kills_note
            log(f"Kill feed: aviso: {stats.kills_note} ({0 if crops is None else len(crops['recortes'])} recortes)")
    # a bomb e os personagens que dependem das kills, em toda live (grade ou uma tela só), como na refação
    after_kills(maps, data)
    if data.get("personagens"):
        log(f"  Personagens, depois das kills: {personagens.summary(maps)}")
    # o que o relógio do round marcava em cada kill e em cada morte nossa, por último: só olha o que já foi decidido
    from . import inicio_round, momentos

    inicio_round.set_seen(maps, {**(stats.readings or {}), "kills": data})
    try:
        momentos.decide(maps, data)
        log(f"  Relógio das kills: {momentos.summary(maps)}")
    except Exception as exc:      # noqa: BLE001 (é só mais um campo: o que já foi lido vale, e ele sai "?")
        log(f"  Relógio das kills: parou no meio ({type(exc).__name__}: {exc})")
    tabs = read_enemies(maps, data, crops, search, stats, on_progress=on_progress, log=log)
    if stats.readings is not None:
        stats.readings["kills"] = data
        if tabs is not None:
            from .readings import TAB_GRID_KEY

            stats.readings[TAB_GRID_KEY] = tabs
        if crops is not None:
            from .readings import KILL_CROPS_KEY

            stats.readings[KILL_CROPS_KEY] = crops
        strips = search.tab.strip_arrays() if "tab" in data else None
        if strips is not None:
            from .readings import TAB_STRIPS_KEY

            stats.readings[TAB_STRIPS_KEY] = strips
        cards = search.replay.crop_arrays() if "replay" in data else None
        grid_cards = search.grid_replay.crop_arrays() if "replay_grade" in data else None
        if cards is not None or grid_cards is not None:
            from .readings import REPLAY_CROPS_KEY

            stats.readings[REPLAY_CROPS_KEY] = {**(cards or {}), **(grid_cards or {})}


def read_enemies(maps: list[MatchMap], data: dict, crops: dict | None, search, stats: ScanStats, *, log=print,
                 on_progress=None) -> dict | None:
    """O nome do adversário em cada kill e em cada morte (``nomefeed``), os nicks deles no TAB das telas da grade e o kill feed
    relido linha por linha para a conferência (``releitura``). Nada do que já foi decidido muda, e um erro aqui só deixa os nomes em
    "?". Devolve os recortes do TAB, para as leituras."""
    from . import nomefeed, oponente, releitura, tabnomes

    tabs, t0 = None, time.time()
    if "tab_grade" in data:
        try:
            tabs = search.grid_tab.arrays()
        except Exception as exc:      # noqa: BLE001 (é só mais um campo)
            log(f"  TAB na grade: parou no meio ({type(exc).__name__}: {exc})")
    try:
        if crops is not None and (oponente.asked(maps) or "ocr" in data and data.get("tab")):
            tell = (lambda done: on_progress(100.0 * done, "nomes dos adversários")) if on_progress else None
            lobby = (stats.readings or {}).get("lobby_nomes")
            data[oponente.KEY] = nomefeed.read(maps, data, crops, lobby, tabs, tell, reread=True)
            log(f"  Nomes dos adversários no kill feed: {nomefeed.summary(data[oponente.KEY])}")
            if releitura.KEY in data:
                log(f"  Kill feed relido linha por linha: {releitura.summary(data[releitura.KEY])}")
    except Exception as exc:          # noqa: BLE001 (o resto da live vale)
        data[oponente.KEY] = nomefeed.nothing(f"erro: {type(exc).__name__}: {exc}")
        if "ocr" not in data:
            data.setdefault(releitura.KEY, releitura.nothing("a leitura dos nomes dos adversários parou no meio"))
        log(f"  Nomes dos adversários no kill feed: parou no meio ({type(exc).__name__}: {exc})")
    try:
        if tabs is not None and tabnomes.KEY not in data:
            data[tabnomes.KEY] = tabnomes.live_names(data["tab_grade"], tabs)
        if tabs is not None:
            log(f"  TAB na grade: {tabnomes.summary(data[tabnomes.KEY])}")
        oponente.fill(maps, data)
    except Exception as exc:          # noqa: BLE001
        log(f"  Nomes dos adversários: parou no meio ({type(exc).__name__}: {exc})")
    releitura.fill(maps, data)
    stats.t_kills += time.time() - t0
    return tabs


def bombs_with_message(source: VideoSource, opts: Options, maps: list[MatchMap], data: dict, stats: ScanStats,
                       lines=None, *, log=print) -> None:
    """A bomb dos rounds de ataque com a mensagem "X has found the bombs" do kill feed (``lines``: as linhas dela na
    grade; na live de uma tela só, saem do OCR), antes de qualquer decisão de kill, como na refação. Se a mensagem está lá
    e a bomb não foi lida (o aviso às vezes some antes do quadro seguinte da passada), abre o vídeo só naqueles segundos e
    lê todos os quadros (``bombsite.look_closer``). Só mexe na bomb; um erro aqui não para a análise."""
    from . import bombsite

    bombs = data.get("bomba")
    if not bombs:
        return
    before = bombsite.summary(maps)
    told = bombs["mensagem"] = bombsite.message_times(data, lines)
    bombsite.decide(maps, bombs, told)
    spans = bombsite.close_spans(maps, bombs, told)
    again = ""
    if spans:
        t0, mark = time.time(), stage_mark()
        try:
            bombsite.look_closer(source.path, spans, bombs, max_height=max(opts.max_height, 1080),
                                 make_tracker=lambda frame: _make_tracker(source, opts, frame))
        except (Exception, SystemExit) as exc:      # noqa: BLE001 (a bomb é só mais uma coluna: o que já foi lido vale)
            log(f"  Bomb: a segunda olhada parou no meio ({type(exc).__name__}: {exc})")
        bombsite.decide(maps, bombs, told)
        spent = time.time() - t0
        stats.t_kills += spent
        add_stage(stats.stages, "bomb (segunda olhada)", mark)
        again = f"; {len(spans)} trecho(s) lidos de novo quadro a quadro, {spent:.0f} s"
    if again or bombsite.summary(maps) != before:
        log(f"  Bomb, com a mensagem do kill feed: {bombsite.summary(maps)}{again}")


def timing_text(stats: ScanStats, download_s: float | None = None) -> str:
    parts = []
    if download_s is not None:
        parts.append(f"download {format_time(download_s)}")
    parts.append(f"análise {format_time(stats.t_total)} (varredura {format_time(stats.t_scan)}, "
                 f"dos quais OCR {format_time(stats.t_scan_ocr)}; lobby {format_time(stats.t_lobby)}; "
                 f"reanálise {format_time(stats.t_rescan)}; bans {format_time(stats.t_bans)}"
                 + (f"; kills {format_time(stats.t_kills)}" if stats.t_kills else "") + ")")
    parts.append(f"leituras: {stats.banner_ocr} banners/telas, {stats.score_ocr} placares, {stats.lobby_ocr} lobby")
    return ", ".join(parts)


class LobbySearch:
    """Procura a tela de lobby só onde ela decide algo: entre dois rounds em que
    o número volta para trás ou se repete (partida nova, remake ou leitura errada).

    ``times`` fica None com a busca desligada (aí vale só a numeração).
    """

    def __init__(self, source: VideoSource, reader: BannerReader, opts: Options, keyframes_only: bool, *,
                 log=print, on_progress=None, stats: ScanStats | None = None):
        self.source, self.reader, self.opts = source, reader, opts
        self.keyframes_only = keyframes_only
        self.log, self.on_progress = log, on_progress
        self.stats = stats or ScanStats()
        self.times: list[float] | None = [] if opts.lobby else None
        # lobby na tela junto com um banner (replay/highlight assistido no lobby)
        self.with_banner: list[float] = []
        self.checked: list[tuple[float, float]] = []
        self.shots: dict[float, np.ndarray] = {}
        self.searched: list[tuple[float, float]] = []

    def _already(self, lo: float, hi: float) -> bool:
        return any(a <= lo + 5 and hi - 5 <= b for a, b in self.searched)

    def search(self, detections: list[Detection], scores: list[ScoreObs], start: float, end: float) -> None:
        t0 = time.time()
        mark = stage_mark()
        try:
            self._search(detections, scores, start, end)
        finally:
            self.stats.t_lobby += time.time() - t0
            add_stage(self.stats.stages, "lobby", mark)

    def _search(self, detections: list[Detection], scores: list[ScoreObs], start: float, end: float) -> None:
        if self.times is None:
            return
        todo = []
        for lo, hi in lobby_suspects(detections, scores):
            lo, hi = max(lo, start), min(hi, end)
            if hi - lo >= LOBBY_STEP_S and not self._already(lo, hi):
                todo.append((lo, hi))
        if todo:
            total = sum(hi - lo for lo, hi in todo)
            self.log(f"Procurando a tela de lobby em {len(todo)} trecho(s) ({format_time(total)} de vídeo) "
                     "para confirmar remake / partida nova...")
            for lo, hi in todo:
                self.searched.append((lo, hi))
                t = self._find(lo, hi)
                if t is not None:
                    self.times.append(t)
                    self.log(f"  lobby em {format_time(t)}")
                else:
                    self.log(f"  sem lobby entre {format_time(lo)} e {format_time(hi)}")
            self.times.sort()
        # Primeiro banner depois do lobby e já de um round adiantado: o lobby ainda
        # estava na tela (em outra POV)? Então é highlight assistido no lobby.
        for lo, hi in lobby_banner_checks(detections, self.times):
            lo, hi = max(lo, start), min(hi, end)
            if hi <= lo or any(abs(a - lo) < 1 and abs(b - hi) < 1 for a, b in self.checked):
                continue
            self.checked.append((lo, hi))
            t = self._seen(lo, hi)
            if t is not None:
                self.with_banner.append(t)
                self.log(f"  lobby na tela junto com o banner em {format_time(t)}: "
                         "replay/highlight assistido no lobby, não é round ao vivo")

    def _seen(self, lo: float, hi: float) -> float | None:
        """O lobby aparece em alguma tela entre ``lo`` e ``hi``? (todas as telas, 1 quadro por segundo)"""
        tracker = None
        for t, frame in iter_frames(self.source.path, 1.0, start=lo, end=hi, max_height=self.opts.max_height,
                                    keyframes_only=self.keyframes_only):
            if tracker is None:
                tracker = _make_tracker(self.source, self.opts, frame)
            for tile in tracker.update(frame):
                if tile.w < 60 or tile.h < 40:
                    continue
                self.stats.lobby_ocr += 1
                if read_lobby(self.reader, tile.crop(frame)):
                    return t
        return None

    def _find(self, lo: float, hi: float) -> float | None:
        tracker = None
        turn = 0
        first: tuple[float, np.ndarray] | None = None
        for t, frame in iter_frames(self.source.path, 1.0 / LOBBY_STEP_S, start=lo,
                                    end=hi + LOBBY_CONFIRM_WINDOW_S, max_height=self.opts.max_height,
                                    keyframes_only=self.keyframes_only):
            if first is None and t > hi:
                break
            if tracker is None:
                tracker = _make_tracker(self.source, self.opts, frame)
            tiles = [tile for tile in tracker.update(frame) if tile.w >= 60 and tile.h >= 40]
            if self.on_progress is not None:
                self.on_progress(min(100.0, 100 * (t - lo) / max(1e-6, hi - lo)), "lobby")
            if not tiles:
                continue
            tile = tiles[turn % len(tiles)]
            turn += 1
            self.stats.lobby_ocr += 1
            img = tile.crop(frame)
            if read_lobby(self.reader, img):
                if first is None:
                    first = (t, cv2.resize(img, (360, max(1, round(360 * img.shape[0] / img.shape[1]))),
                                           interpolation=cv2.INTER_AREA))
                elif t - first[0] >= LOBBY_CONFIRM_MIN_S:
                    self.shots[first[0]] = first[1]
                    return first[0]
            elif first is not None and t - first[0] > LOBBY_CONFIRM_WINDOW_S:
                first = None   # não se confirmou: era outra tela parecida, segue procurando
        return None

    def attach(self, maps: list[MatchMap]) -> None:
        """Guarda a imagem de cada lobby no mapa cujo próximo round vem depois dele."""
        for t, img in sorted(self.shots.items()):
            for match in maps:
                if any(not ev.placeholder and ev.t_start > t for ev in match.rounds):
                    match.lobby_shots.append((t, img))
                    break


def rescan(
    source: VideoSource,
    reader: BannerReader,
    windows: list[tuple[float, float]],
    opts: Options,
    *,
    log=print,
    on_progress=None,
    stats: ScanStats | None = None,
    dense: list[tuple[float, float]] = (),
) -> tuple[list[Detection], list[ScoreObs]]:
    """Segunda passada só nos trechos suspeitos (vídeo inteiro decodificado, pré-filtro
    um pouco mais tolerante, placar a cada 6 s). Trechos que encostam em ``dense``
    (depois do último round de um mapa) são vistos a DENSE_RESCAN_FPS quadros por segundo."""
    stats = stats or ScanStats()
    found: list[Detection] = []
    scores: list[ScoreObs] = []
    for lo, hi in windows:
        is_dense = any(lo < d_hi and d_lo < hi for d_lo, d_hi in dense)
        fps = DENSE_RESCAN_FPS if is_dense else 1.0
        progress = Progress(lo, hi, "reanálise", log, step=50, callback=on_progress)
        tracker = None
        last_score: dict[int, float] = {}
        last_read: dict[int, float] = {}
        not_banner: dict[int, tuple[float, int]] = {}   # tela -> (quando, letras alinhadas) do último OCR vazio
        same = _SameImage(only_last=True)
        for t, frame in iter_frames(source.path, fps, start=lo, end=hi, max_height=opts.max_height):
            if tracker is None:
                tracker = _make_tracker(source, opts, frame)
                if is_dense and not opts.area:
                    # a grade é refeita a cada ~5 s de vídeo, como na varredura
                    tracker = LayoutTracker(every=60, history=60)
            for tile in tracker.update(frame):
                img = tile.crop(frame)
                if img.shape[0] < 40 or img.shape[1] < 60:
                    continue
                if is_dense and t - last_read.get(tile.id, -1e9) < DENSE_READ_GAP_S:
                    continue
                glyphs = aligned_white_glyphs(img, min_chain=5)
                if glyphs >= 5:
                    seen_text = not_banner.get(tile.id)
                    if is_dense and seen_text and t - seen_text[0] < DENSE_SAME_TEXT_S and glyphs == seen_text[1]:
                        stats.skipped_same_image += 1
                        continue
                    sig = same.signature(img)
                    if same.seen(tile.id, t, sig):
                        stats.skipped_same_image += 1
                        continue
                    same.remember(tile.id, t, sig)
                    stats.banner_ocr += 1
                    norm = normalize_frame(img)
                    reading, intro = reader.scan(norm)
                    if reading is not None:
                        found.append(Detection(t, reading, _thumb(norm), RESCAN_TILE_OFFSET + tile.id))
                        last_read[tile.id] = t
                        continue
                    if intro is not None:
                        scores.append(ScoreObs(t, intro.us, intro.them, None, RESCAN_TILE_OFFSET + tile.id,
                                               kind="intro"))
                        continue
                    not_banner[tile.id] = (t, glyphs)
                if opts.read_scores and t - last_score.get(tile.id, -1e9) >= 6.0:
                    last_score[tile.id] = t
                    stats.score_ocr += 1
                    score = read_scoreboard(reader, img)
                    if score is not None:
                        scores.append(ScoreObs(t, score.us, score.them, score.map_name, RESCAN_TILE_OFFSET + tile.id,
                                               timeline=tuple(score.timeline) if score.timeline else None,
                                               causes=score.causes, cause_results=score.cause_results,
                                               side=score.side))
            progress.update(t, len(found))
    return found, scores
