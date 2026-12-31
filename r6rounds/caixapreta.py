"""A "caixa-preta" da live: pedaços do vídeo gravados junto com os resultados (``caixa_preta.zip``).

O vídeo é apagado depois da análise, e cada live leva uns 30 minutos. O que a leitura não guardou (a linha do kill
feed que o rastreio perdeu, a tela pequena sem régua, o card "KILLED BY" de quem morreu, a barra de cima na hora da
morte) só voltava rodando a live de novo. Aqui ficam os momentos que importam, em três vídeos H.264 pequenos feitos
pelo ffmpeg que já vem com o programa, com os quadros que a análise já leu (nenhuma passada a mais pelo vídeo):

- ``feed.mkv`` (na passada do kill feed): de cada tela, a parte de cima (``REGION``: a barra de cima, com os 10 ícones,
  o placar e o relógio, e o kill feed) em resolução cheia, uma embaixo da outra num mosaico; na escolha de operador, com
  os bans; quando a borda de uma tela fica vermelha (o dono morreu), também o lado esquerdo dela, com o card da morte
  (``CARD``). Um quadro a cada ``ACTIVE_S`` com linha no feed, ``IDLE_S`` sem, ``END_S`` em volta do banner
  (``BLIND_S`` nas telas sem a régua do feed: a tela única e as pequenas);
- ``quadro.mkv`` (na mesma passada): o quadro inteiro, com a metade do tamanho, quando o feed ganha uma linha, quando uma
  tela fica vermelha, no banner, na escolha de operador e a cada ``FULL_IDLE_S``;
- ``geral.mkv`` (na varredura, a live inteira, com ou sem kills): o quadro inteiro pequeno a cada ``SCAN_S``, em cada
  banner lido e em cada texto de banner que não foi lido.

``indice.json`` diz a hora de cada quadro, onde cada tela está no mosaico e o vermelho da borda de cada tela. Para ler:
``Box`` (``readings.load_black_box``).

Nada do W/L, dos bans e das kills é decidido com isto. O único uso é o relógio das kills das lives já rodadas (o botão "Relógio
das kills", ``relogio_lives``). Quem grava é uma thread à parte, com fila curta, e um erro qualquer aqui (sem
ffmpeg, disco cheio, memória) só desliga a caixa-preta, com um aviso no registro: a análise continua igual.
"""

from __future__ import annotations

import bisect
import json
import os
import queue
import re
import shutil
import subprocess
import tempfile
import threading
import time
import zipfile
from collections import deque
from pathlib import Path

import cv2
import numpy as np

FILE = "caixa_preta.zip"
KEY = "caixa_preta"               # em ``ScanStats.readings``, até ``readings.save``
INDEX = "indice.json"
FORMAT = 1
FOLDER = "caixa_preta"            # numa fila com subpastas, a caixa-preta de cada live fica aqui, fora delas (``box_path``)

# ---- o mosaico (feed.mkv)
# de cada tela (frações x0, x1, y0, y1): a barra de cima e o kill feed (killfeed.ROI). Um pouco além da borda direita: na
# tela que o programa achou mais estreita do que é (SSG 8/30: 606 de 626 px), o feed ficava cortado
REGION = (0.22, 1.03, 0.0, 0.40)
CORNER = (0.45, 0.16)             # o canto sem nada de útil (à esquerda do feed, embaixo da barra) fica preto
CARD = (0.0, 0.45, 0.25, 0.95)    # o lado esquerdo da tela, com o card da morte ("KILLED BY")
CANVAS = (1568, 688)              # largura, altura: cabem 9 telas de 626, 4 de 960 ou uma de 1920, em resolução cheia
CARD_W, CARD_Y = 626, 440         # os cards (de uma tela de até 626 px) ficam embaixo, até 5
STEP = 8                          # cada pedaço começa num múltiplo disto (os blocos do H.264)
WIDTHS = (1920, 1280, 960, 800, 640, 480)    # largura máxima de cada tela: a maior em que todas cabem
MAX_LAYOUTS = 3000

# ---- quando gravar (segundos)
ACTIVE_S, NEW_S, IDLE_S = 2.5, 1.0, 10.0     # com linha no feed (ela fica uns 6 s); a 1ª dela; sem nada no feed
BLIND_S = 4.0                     # nenhuma tela com a régua do feed (pequenas, tela única): não dá para saber se há linha
QUIET_S = 70.0                    # do banner do round anterior até aqui não há kill (escolha e preparação)
SELECT_AT = (13.0, 20.0, 27.0)    # a escolha de operador (os bans e os cards): estes segundos depois do banner anterior
END_BEFORE, END_AFTER, END_S = 3.0, 6.0, 1.5  # em volta do banner
FULL_GAP_S, FULL_IDLE_S = 8.0, 40.0          # quadro inteiro: o mínimo entre dois e o máximo sem nenhum
NO_TILE_S = 4.0                   # nenhuma tela achada no quadro: o quadro inteiro a cada tanto
SCAN_S, SCAN_TEXT_S = 30.0, 15.0  # na varredura: de tanto em tanto; o texto que não foi lido, no máximo a cada tanto

# ---- a borda vermelha (o dono da tela morreu): mediana de R - max(G, B) nos 4% dos dois lados (a
# parede laranja, com G bem acima de B, dá menos que o vermelho da morte)
RED_SIDE = 0.04
RED_KEEP = 35                     # gravada no índice a partir disso
RED_ON, RED_JUMP = 50, 25         # vermelha, e bem mais que a mesma tela logo antes (parede vermelha não é): levou tiro...
RED_LINE_S, RED_WAIT_S = 1.0, 2.0  # ... e morreu, se uma linha nasceu no feed de 1 s antes a 2 s depois...
LOST_OF = (4, 6)                  # ... ou vermelha e sem a barra de cima, que estava lá (4 dos últimos 6 quadros)
RED_LAST = 8                      # quadros de antes, de cada tela
CARD_S, CARD_GAP_S, CARD_MAX = 2.5, 0.9, 2   # o card some em ~1,5 s: até tanto depois, a cada tanto, tantas vezes
CARD_REST_S = 5.0                 # e o descanso da tela

# ---- o H.264
FEED_CRF, FULL_CRF, SCAN_CRF = 34, 36, 37
PRESET, X264 = "medium", "rc-lookahead=10"   # olhar 10 quadros à frente (e não 40): 160 MB de memória em vez de 260
FULL_H, SCAN_H = 540, 360
# o tamanho de cada vídeo numa live de até NORMAL_ROUNDS rounds (o ``geral``: de até NORMAL_S segundos); a mais longa
# ganha na proporção, senão o fim dela (o último mapa) ficava sem nada. A parte de cada round é a mesma: enquanto o gasto
# está acima da parte dos rounds já vistos (mais SPARE), grava menos (HEAVY; com linha no feed, só um pouco menos: a
# linha fica uns 6 s na tela). O vídeo que passa de STOP vezes o tamanho para (não é para acontecer)
MB = {"feed": 15.0, "quadro": 5.0, "geral": 3.0}
NORMAL_ROUNDS, NORMAL_S = 36, 3 * 3600.0
SPARE, STOP = 1.0, 2.0
HEAVY, HEAVY_ACTIVE = 2.0, 1.4
MEASURE_EVERY = 20                # quadros entre duas medidas do tamanho
QUEUE = 6                         # quadros esperando a thread (6 MB cada em 1080p)
PUT_S, WAIT_S = 0.5, 20.0         # a análise nunca espera a caixa-preta mais que isso: por quadro, e somando a live toda
                                  # (daí em diante o quadro que não couber na fila se perde na hora)
MAX_BAD = 200                     # quadros que não deram para gravar (recorte torto) até desligar
FREE_MB = 200                     # sobra no disco depois de gravar: menos que isso, a caixa-preta não entra (a planilha
                                  # e o relatório são gravados depois dela)
FINISH_S = 60.0
OLD_S = 2 * 86400                 # pasta temporária esquecida (programa fechado no meio) sai depois disso
PREFIX = "r6rounds_caixa_"


# caminhos do computador nas mensagens de erro (o nome do usuário do Windows não vai para o indice.json)
_PATH = re.compile(r"""(?:[A-Za-z]:[\\/]|\\\\)[^:"'<>|\n]*[\\/]|(?<![\w.])/(?:[^/"'\s]+/)+""")


def _plain(exc: BaseException) -> str:
    """O erro numa linha, sem as pastas do computador."""
    return _PATH.sub("", f"{type(exc).__name__}: {exc}")


def _number(value):
    """Número do numpy no indice.json."""
    return value.item() if hasattr(value, "item") else str(value)


def _even(n: float) -> int:
    return max(2, int(n) // 2 * 2)


def red(tile: np.ndarray) -> int:
    """O vermelho das bordas dos dois lados da tela (``RED_*``)."""
    h, w = tile.shape[:2]
    side = max(4, int(RED_SIDE * w))
    dx, dy = max(1, side // 8), max(1, h // 48)
    edge = np.concatenate((tile[::dy, :side:dx], tile[::dy, w - side::dx]), axis=1).reshape(-1, 3).astype(np.int16)
    return int(np.median(edge[:, 2] - np.maximum(edge[:, 0], edge[:, 1])))


def pack(rects: list[tuple[int, tuple]]) -> list[list[int]]:
    """Onde cada tela fica no mosaico: [tela, x, y, w, h (no quadro), X, Y, W, H (no mosaico)]. As telas na ordem
    da grade, da esquerda para a direita e de cima para baixo; se nem na menor escala couberem todas, sobram as que
    couberem."""
    rects = sorted((r for r in rects if r[1][2] >= 80 and r[1][3] >= 60), key=lambda r: (r[1][1] // 100, *r[1][:2]))
    best: list[list[int]] = []
    for limit in WIDTHS:
        out = _place(rects, limit)
        if len(out) == len(rects):
            return out
        if len(out) > len(best):
            best = out
    return best


def _place(rects: list[tuple[int, tuple]], limit: int) -> list[list[int]]:
    """As telas em fileiras, até ``CARD_Y`` (embaixo ficam os cards)."""
    out: list[list[int]] = []
    x = y = row = 0
    for index, (tx, ty, tw, th) in rects:
        s = min(1.0, limit / tw)
        w, h = _even((REGION[1] - REGION[0]) * tw * s), _even((REGION[3] - REGION[2]) * th * s)
        if x and x + w > CANVAS[0]:
            x, y, row = 0, y + row, 0
        if x + w > CANVAS[0] or y + h > CARD_Y:
            continue
        out.append([int(index), int(tx), int(ty), int(tw), int(th), x, y, w, h])
        x += -(-w // STEP) * STEP
        row = max(row, -(-h // STEP) * STEP)
    return out


def _span(rect, region: tuple, size: tuple[int, int]) -> tuple[int, int, int, int]:
    """A região da tela ``rect`` no quadro: x0, y0, x1, y1 (do tamanho exato do mosaico quando já é quase esse)."""
    x, y, w, h = rect
    x0, y0 = x + int(region[0] * w), y + int(region[2] * h)
    x1, y1 = x + int(region[1] * w), y + int(region[3] * h)
    if 0 <= (x1 - x0) - size[0] <= 4 and 0 <= (y1 - y0) - size[1] <= 4:
        x1, y1 = x0 + size[0], y0 + size[1]
    return x0, y0, x1, y1


def _part(src: np.ndarray, rect, region: tuple, size: tuple[int, int]) -> np.ndarray:
    """A região da tela ``rect`` do quadro ``src`` no tamanho do mosaico (o que sai do quadro fica preto)."""
    x0, y0, x1, y1 = _span(rect, region, size)
    out = src[max(0, y0):max(0, y1), max(0, x0):max(0, x1)]
    if not out.size:
        return np.zeros((size[1], size[0], 3), np.uint8)
    miss = (max(0, -y0), max(0, y1 - src.shape[0]), max(0, -x0), max(0, x1 - src.shape[1]))
    if any(miss):
        out = cv2.copyMakeBorder(out, *miss, cv2.BORDER_CONSTANT, value=(0, 0, 0))
    return out if out.shape[:2] == (size[1], size[0]) else cv2.resize(out, size, interpolation=cv2.INTER_AREA)


def mosaic(layout: list[list[int]], tiles: dict[int, np.ndarray], *, corner: bool = False,
           cards: tuple | list = ()) -> tuple[np.ndarray, list[list[int]]]:
    """O quadro do feed.mkv: a parte de cima de cada tela (o canto só com ``corner``) e os cards das telas ``cards``,
    se couberem embaixo. ``tiles``: o quadro em que cada tela foi lida. Devolve também os cards postos: [tela, X, Y, W,
    H]."""
    out = np.zeros((CANVAS[1], CANVAS[0], 3), np.uint8)
    rects = {}
    for index, *rect, x, y, w, h in layout:
        rects[index] = rect
        out[y:y + h, x:x + w] = _part(tiles[index], rect, REGION, (w, h))
        if not corner:
            cx = int((CORNER[0] - REGION[0]) / (REGION[1] - REGION[0]) * w)
            out[y + int(CORNER[1] / REGION[3] * h):y + h, x:x + cx] = 0
    placed: list[list[int]] = []
    x = 0
    for index in cards:
        if index not in rects:
            continue
        _, _, w, h = rects[index]
        s = min(1.0, CARD_W / w)
        cw, ch = _even((CARD[1] - CARD[0]) * w * s), _even((CARD[3] - CARD[2]) * h * s)
        if x + cw > CANVAS[0] or CARD_Y + ch > CANVAS[1]:
            continue
        out[CARD_Y:CARD_Y + ch, x:x + cw] = _part(tiles[index], rects[index], CARD, (cw, ch))
        placed.append([int(index), x, CARD_Y, cw, ch])
        x += -(-cw // STEP) * STEP
    return out, placed


class _Stream:
    """Um dos vídeos: o ffmpeg que recebe os quadros (yuv420p, sempre do mesmo tamanho) e o índice deles."""

    def __init__(self, folder: Path, name: str, size: tuple[int, int], crf: int):
        from .effort import light
        from .tools import ffmpeg_exe, hidden

        self.name, self.size = name, size
        self.mb = 0.0                   # tamanho do arquivo até agora (medido de vez em quando)
        self.path = folder / f"{name}.mkv"
        self.index: dict[str, list] = {"t": [], "motivo": []}
        self.err = open(folder / f"{name}.txt", "wb+")
        cmd = [ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "yuv420p",
               "-s", f"{size[0]}x{size[1]}", "-r", "2", "-i", "-", "-an", "-c:v", "libx264", "-preset", PRESET,
               "-crf", str(crf), "-x264-params", X264, "-threads", "1" if light() else "2", str(self.path)]
        # (a prioridade é a da análise: abaixo dela, com o processador cheio, o ffmpeg fica sem vez e os quadros se perdem)
        try:
            self.proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=self.err,
                                         **{**hidden(), "stdin": subprocess.PIPE})
        except BaseException:
            self.err.close()
            raise

    def add(self, image: np.ndarray, t: float, why: str, **extra) -> None:
        yuv = cv2.cvtColor(image, cv2.COLOR_BGR2YUV_I420)
        try:
            self.proc.stdin.write(memoryview(np.ascontiguousarray(yuv)).cast("B"))
        except (OSError, ValueError) as exc:
            raise RuntimeError(f"o ffmpeg parou de gravar {self.name}.mkv ({self._said() or exc})") from exc
        self.index["t"].append(round(float(t), 2))
        self.index["motivo"].append(why)
        for key, value in extra.items():
            self.index.setdefault(key, []).append(value)
        if len(self.index["t"]) % MEASURE_EVERY == 0:
            # abrindo o arquivo: no Windows, o tamanho na pasta só muda quando o ffmpeg fecha o dele
            try:
                with open(self.path, "rb") as fh:
                    self.mb = fh.seek(0, os.SEEK_END) / 1e6
            except OSError:
                pass

    def _said(self) -> str:
        try:
            self.err.seek(0)
            return self.err.read(2000).decode("utf-8", "replace").strip()[-300:]
        except (OSError, ValueError):
            return ""

    def finish(self, timeout: float) -> None:
        """Fecha a entrada e espera o ffmpeg acabar o arquivo (no Windows, só então ele pode ser movido)."""
        if self.proc is None:
            return
        proc, self.proc = self.proc, None
        try:
            try:
                proc.stdin.close()
            except (OSError, ValueError):
                pass
            code = proc.wait(timeout=timeout)
            if code:
                raise RuntimeError(f"o ffmpeg não acabou {self.name}.mkv (código {code}): {self._said()}")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            self.err.close()


class Recorder:
    """Quem grava. A análise chama ``scan_frame`` (varredura), ``plan`` e ``look`` (passada do kill feed) e ``finish``;
    nenhum deles levanta exceção nem muda nada do que recebe."""

    def __init__(self, log=print, seconds: float | None = None):
        """``seconds``: a duração do que vai ser lido (o tamanho do geral.mkv)."""
        self.log = log
        self.error: str | None = None
        self.lost = 0                   # quadros perdidos: o computador não deu conta ...
        self.bad = 0                    # ... ou não deu para gravar
        self.first: str = ""            # o primeiro erro desses: um recorte torto não desliga, mas o registro diz qual foi
        self.waited = 0.0               # segundos que a análise esperou por lugar na fila
        self.mb = dict(MB)
        if seconds:
            self.mb["geral"] *= max(1.0, seconds / NORMAL_S)
        self.seconds = 0.0              # tempo da análise gasto aqui dentro (o da thread não conta)
        self.reds: list[list] = []
        self.rounds: list[list] = []
        self.size: list[int] | None = None
        self.layouts: list[list[list[int]]] = []
        self.streams: dict[str, _Stream] = {}
        self._ids: dict[tuple, int] = {}
        self._queue: queue.Queue = queue.Queue(maxsize=QUEUE)
        self._thread: threading.Thread | None = None
        self._stop = False
        self._folder: tempfile.TemporaryDirectory | None = None
        self._warned = False
        # a escolha dos quadros
        self._starts: list[float] = []
        self._windows: list[tuple[float, float, float]] = []      # (começo, começo da ação, banner)
        self._last: dict[str, float] = {}
        self._part = 1.0                                          # a parte dos rounds que já passou
        self._selected: set[tuple[float, float]] = set()
        self._lines: dict[int, int] = {}
        self._was_active = False
        self._before: dict[int, deque] = {}                       # tela -> os últimos (vermelho, barra de cima achada)
        self._shot: dict[int, float] = {}                         # tela -> quando ficou vermelha
        self._death: dict[int, list] = {}      # tela -> [quando o dono morreu, cards gravados, sem a barra?]

    # ------------------------------------------------ falhas

    def _fail(self, exc: BaseException) -> None:
        """Um erro desliga a caixa-preta; a análise segue. O que já foi gravado fica."""
        if self.error is None:
            self.error = _plain(exc)
        self._stop = True

    def _miss(self, exc: BaseException) -> None:
        """Um quadro que não deu para gravar: um recorte torto só perde o quadro; ``MAX_BAD`` deles, ou o ffmpeg, o
        disco e a memória, desligam."""
        self.lost += 1
        self.bad += 1
        self.first = self.first or _plain(exc)
        if self.bad >= MAX_BAD or not isinstance(exc, (ValueError, LookupError, cv2.error)):
            self._fail(exc)

    def _warn(self) -> None:
        if self.error is not None and not self._warned:
            self._warned = True
            try:
                self.log(f"  (caixa-preta do vídeo parou: {self.error}; a análise continua igual)")
            except Exception:      # noqa: BLE001 (nem o aviso pode atrapalhar)
                pass

    # ------------------------------------------------ a fila

    def _put(self, job: tuple) -> bool:
        if self._thread is None:
            self._thread = threading.Thread(target=self._work, name="r6rounds-caixa", daemon=True)
            self._thread.start()
        t0 = time.perf_counter()
        try:
            # computador ocupado demais: este quadro se perde, mas a caixa-preta continua (os seguintes podem caber)
            self._queue.put(job, timeout=max(0.0, min(PUT_S, WAIT_S - self.waited)))
            return True
        except queue.Full:
            self.lost += 1
            return False
        finally:
            self.waited += time.perf_counter() - t0

    def _work(self) -> None:
        while True:
            job = self._queue.get()
            if job is None:
                return
            if self._stop:
                continue               # esvazia a fila (quem grava nunca trava a análise)
            try:
                getattr(self, "_do_" + job[0])(*job[1:])
            except BaseException as exc:  # noqa: BLE001 (qualquer coisa: sem esta thread a fila enche e a gravação para calada)
                self._miss(exc)

    def _stream(self, name: str, size: tuple[int, int], crf: int) -> _Stream | None:
        """O vídeo ``name`` (aberto na primeira vez); None se ele já passou do tamanho de parar."""
        stream = self.streams.get(name)
        if stream is None:
            if self._folder is None:
                _sweep()
                self._folder = tempfile.TemporaryDirectory(prefix=PREFIX, ignore_cleanup_errors=True)
            stream = self.streams[name] = _Stream(Path(self._folder.name), name, size, crf)
        if stream.mb > STOP * self.mb[name]:
            return None
        return stream

    def _do_feed(self, t, layout_id, tiles, why, corner, cards) -> None:
        stream = self._stream("feed", CANVAS, FEED_CRF)
        if stream is not None:
            image, placed = mosaic(self.layouts[layout_id], tiles, corner=corner, cards=cards)
            stream.add(image, t, why, grade=layout_id, cards=placed)

    def _do_full(self, name, t, frame, why, height, crf) -> None:
        size = self.streams[name].size if name in self.streams else (
            _even(round(frame.shape[1] * height / frame.shape[0])), height)
        stream = self._stream(name, size, crf)
        if stream is not None:
            stream.add(cv2.resize(frame, size, interpolation=cv2.INTER_AREA), t, why)

    def _do_close(self, name) -> None:
        if name in self.streams:
            self.streams[name].finish(FINISH_S)

    def _heavy(self, name: str) -> bool:
        stream = self.streams.get(name)
        return stream is not None and stream.mb > min(self.mb[name], self.mb[name] * self._part + SPARE)

    # ------------------------------------------------ a varredura

    def scan_frame(self, t: float, frame: np.ndarray, found: bool, tried: bool) -> None:
        """Um quadro da varredura; ``found``: um banner foi lido nele; ``tried``: um texto do tamanho do banner foi
        para o OCR e não era um."""
        if self._stop:
            return
        t0 = time.perf_counter()
        try:
            why, heavy = None, self._heavy("geral")
            if found and t - self._last.get("banner", -1e9) >= SCAN_TEXT_S:
                why = "banner"
            elif tried and not heavy and t - self._last.get("texto", -1e9) >= SCAN_TEXT_S:
                why = "texto"
            elif t - self._last.get("geral", -1e9) >= SCAN_S * (HEAVY if heavy else 1):
                why = "tempo"
            if why is None:
                return
            if self.size is None:
                self.size = [frame.shape[1], frame.shape[0]]
            self._last["geral"] = t
            self._last[why] = t
            self._put(("full", "geral", t, frame, why, SCAN_H, SCAN_CRF))
        except Exception as exc:      # noqa: BLE001
            self._fail(exc)
        finally:
            self.seconds += time.perf_counter() - t0
            self._warn()

    def scan_done(self) -> None:
        if self._thread is not None and not self._stop:
            self._put(("close", "geral"))

    # ------------------------------------------------ a passada do kill feed

    def plan(self, maps) -> None:
        """Os rounds da montagem: o começo de cada janela, o da ação e o banner."""
        try:
            from .killfeed import _holes, _windows

            number = {id(ev): match.number for match in maps for ev in match.rounds}
            spans = [(lo, hi, quiet, ev.t_start, ev) for ev, lo, hi, quiet in _windows(maps)]
            spans += [(lo, hi, QUIET_S, after.t_start, ev) for ev, after, lo, hi in _holes(maps)]
            spans.sort(key=lambda s: s[0])
            self.rounds = [[number.get(id(ev)), ev.round_no, round(lo, 2), round(banner, 2)]
                           for lo, _, _, banner, ev in spans]
            self._windows = [(lo, lo + min(quiet, QUIET_S), banner) for lo, _, quiet, banner, _ in spans]
            self._starts = [w[0] for w in self._windows]
            for name in ("feed", "quadro"):
                self.mb[name] = MB[name] * max(1.0, len(spans) / NORMAL_ROUNDS)
        except Exception as exc:      # noqa: BLE001
            self._fail(exc)
            self._warn()

    def _busy(self, feeds, t: float) -> tuple[bool, float]:
        """Há linha no feed? O que o rastreio já sabe neste quadro, sem nenhuma conta a mais: na tela com a régua, as
        trilhas vivas; na sem régua, as linhas que ``killfeed.lines`` achou. E a hora da linha mais nova."""
        two = three = 0
        birth = float("-inf")
        fresh = []
        for feed in feeds:
            seen = 0
            if feed.prof is not None:
                for e in feed.active:
                    if e["last"] == t:
                        seen = max(seen, e["seen"])
                        fresh.append(e["birth"])
            elif feed.right_lines > self._lines.get(feed.index, 0):
                seen = 3
                fresh.append(t)
            self._lines[feed.index] = feed.right_lines
            two += seen >= 2
            three += seen >= 3
        # a linha nova: a mesma hora em duas telas (ou só há uma tela)
        fresh.sort()
        near = [b for a, b in zip(fresh, fresh[1:]) if b - a <= 1.0]
        if near or (fresh and len(feeds) == 1):
            birth = near[-1] if near else fresh[-1]
        return two >= 2 or three >= 1, birth

    def look(self, t: float, frame: np.ndarray, boxes: list[tuple[int, tuple, np.ndarray]], feeds, icons=()) -> None:
        """Um quadro da passada do kill feed. ``boxes``: as telas dele (tela, caixa, a imagem em que ela foi lida);
        ``feeds``: o rastreio das que o kill feed leu; ``icons``: as linhas do ``icones.IconWatcher`` (se a barra de
        cima foi achada em cada tela)."""
        if self._stop:
            return
        t0 = time.perf_counter()
        try:
            self._look(t, frame, boxes, feeds, icons)
        except Exception as exc:      # noqa: BLE001
            self._miss(exc)
        finally:
            self.seconds += time.perf_counter() - t0
            self._warn()

    def _watch_death(self, t: float, index: int, v: int, bar: int | None, birth: float) -> None:
        """O dono da tela acabou de morrer? ``v``: o vermelho; ``bar``: a barra de cima foi achada (1/0; None = a tela
        não tem barra lida); ``birth``: a hora da linha mais nova do feed."""
        before = self._before.setdefault(index, deque(maxlen=RED_LAST))
        bars = [b for _, b in list(before)[-LOST_OF[1]:]]
        lost = v >= RED_ON and bar == 0 and bars.count(1) >= LOST_OF[0]
        if len(before) >= 4 and v >= RED_ON and v - float(np.median([r for r, _ in before])) >= RED_JUMP:
            self._shot[index] = t
        shot = self._shot.get(index, float("-inf"))
        line = t - shot <= RED_WAIT_S and birth >= shot - RED_LINE_S
        before.append((v, bar))
        last, _, sure = self._death.get(index, (float("-inf"), 0, False))
        # a barra que sumiu é mais certa que a linha nova: vale mesmo logo depois de um tiro
        if (lost and not sure) or ((lost or line) and t >= last + CARD_S + CARD_REST_S):
            self._death[index] = [t, 0, lost]

    def _look(self, t, frame, boxes, feeds, icons) -> None:
        self.size = [frame.shape[1], frame.shape[0]]       # (o da varredura pode ser outro: é este que o feed.mkv usa)
        bars = {}
        for row in reversed(icons):
            if abs(row[0] - t) > 0.02:
                break
            bars[row[1]] = row[2]
        busy, birth = self._busy(feeds, t)
        boxes = [b for b in boxes if min(b[1][:2]) >= 0 and b[1][0] < b[2].shape[1] and b[1][1] < b[2].shape[0]]
        tiles = {}
        for index, (x, y, w, h), src in boxes:
            tiles[index] = src
            v = red(src[y:y + h, x:x + w])
            if v >= RED_KEEP:
                self.reds.append([round(float(t), 2), index, v])
            self._watch_death(t, index, v, bars.get(index), birth)
        n = bisect.bisect_right(self._starts, t) - 1
        lo, action, banner = self._windows[n] if n >= 0 else (float("-inf"), float("-inf"), float("inf"))
        # as janelas se encostam: o banner do round anterior ainda está na tela no começo desta
        near = min((abs(t - b) for b in (banner, self._windows[n - 1][2] if n > 0 else float("inf"))
                    if b - END_BEFORE <= t <= b + END_AFTER), default=None)
        self._part = (n + 1) / max(1, len(self._starts))
        why = None
        since = t - self._last.get("feed", -1e9)
        cards = [i for i in tiles if i in self._death and t <= self._death[i][0] + CARD_S
                 and self._death[i][1] < CARD_MAX] if since >= CARD_GAP_S else []
        blind = bool(boxes) and not any(f.prof is not None for f in feeds)
        slot = next((s for s in SELECT_AT if lo + s <= t < lo + s + 5.0 and (lo, s) not in self._selected), None)
        heavy = self._heavy("feed")
        if cards:
            why = "morte"
        elif slot is not None and t < action:
            self._selected.add((lo, slot))
            why = "escolha"
        elif near is not None and since >= END_S * (HEAVY if heavy else 1):
            why = "banner"
        elif t >= action:
            gap = IDLE_S if not busy and not blind else BLIND_S if not busy else ACTIVE_S if self._was_active else NEW_S
            if since >= gap * ((HEAVY_ACTIVE if busy else HEAVY) if heavy else 1):
                why = "feed" if busy else "cega" if blind else "tempo"
        if why is not None and tiles:
            self._feed(t, boxes, tiles, why, cards)
            for i in cards:
                self._death[i][1] += 1
        # o quadro inteiro
        full = t - self._last.get("quadro", -1e9)
        gap = FULL_GAP_S * (HEAVY if self._heavy("quadro") else 1)
        busy = busy and t >= action
        new = busy and not self._was_active
        self._was_active = busy
        if ((cards and full >= gap / 2) or (full >= gap and (new or why in ("escolha", "banner")))
                or (t >= action and full >= (NO_TILE_S if not boxes else FULL_IDLE_S))
                or (busy and full >= 2 * gap)):
            self._last["quadro"] = t
            self._put(("full", "quadro", t, frame, why or "tempo", FULL_H, FULL_CRF))

    def _feed(self, t, boxes, tiles, why, cards) -> None:
        key = tuple((index, tuple(int(v) for v in rect)) for index, rect, _ in boxes)
        layout_id = self._ids.get(key)
        if layout_id is None:
            layout = pack(list(key))
            if len(self.layouts) >= MAX_LAYOUTS or not layout:
                return
            layout_id = self._ids[key] = len(self.layouts)
            self.layouts.append(layout)
        self._last["feed"] = t
        self._put(("feed", t, layout_id, tiles, why, why == "escolha", tuple(cards)))

    # ------------------------------------------------ o fim

    def finish(self) -> "Recorder | None":
        """Espera a thread e o ffmpeg e fecha o índice. Devolve o próprio (``store`` põe na pasta da live), ou None se
        nada foi gravado."""
        t0 = time.perf_counter()
        try:
            if self._thread is not None:
                try:
                    self._queue.put(None, timeout=FINISH_S)
                    self._thread.join(FINISH_S)
                except queue.Full:
                    pass
                if self._thread.is_alive():
                    raise RuntimeError("a gravação não acabou a tempo")
        except Exception as exc:      # noqa: BLE001
            self._fail(exc)
            self._release()
        for stream in self.streams.values():
            try:
                stream.finish(FINISH_S)
            except Exception as exc:      # noqa: BLE001 (o arquivo pela metade ainda abre)
                self._fail(exc)
        self.seconds += time.perf_counter() - t0
        empty = not any(s.index["t"] for s in self.streams.values())
        if empty and self.lost:              # (todos os quadros perdidos: nada foi gravado, e isso se diz)
            self.error = self.error or self.first or f"os {self.lost} quadros se perderam: o computador não deu conta"
        self._warn()
        if empty:
            self.discard()
            return None
        return self

    def index(self) -> dict:
        from . import __version__

        return {"formato": FORMAT, "versao": __version__, "quadro": self.size, "rounds": self.rounds,
                "regiao": REGION, "card": CARD, "telas": self.layouts, "vermelho": self.reds,
                "perdidos": self.lost, "erro": self.error,
                "videos": {name: {"arquivo": s.path.name, "tamanho": list(s.size), **s.index}
                           for name, s in self.streams.items()}}

    def store(self, out_dir: Path) -> Path | None:
        """Guarda a caixa-preta da live de ``out_dir`` (``box_path``; sem comprimir: o H.264 já é comprimido). Nunca
        levanta."""
        path = box_path(out_dir)
        part = path.with_name(path.name + ".parte")
        try:
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                size = sum(s.path.stat().st_size for s in self.streams.values()) / 1e6
                free = shutil.disk_usage(path.parent).free / 1e6
                if free < size + FREE_MB:
                    raise OSError(f"disco quase cheio: {free:.0f} MB livres, {size:.0f} MB de caixa-preta")
                with zipfile.ZipFile(part, "w", zipfile.ZIP_STORED) as z:
                    z.writestr(zipfile.ZipInfo(INDEX), json.dumps(self.index(), ensure_ascii=False,
                                                                  separators=(",", ":"), default=_number),
                               compress_type=zipfile.ZIP_DEFLATED)
                    for s in self.streams.values():
                        # (sem a hora do arquivo no computador)
                        with open(s.path, "rb") as src, z.open(zipfile.ZipInfo(s.path.name), "w") as dst:
                            shutil.copyfileobj(src, dst, 1 << 20)
                for wait in (0.2, 0.5, 1.0, 2.0, 0.0):
                    try:
                        os.replace(part, path)
                        break
                    except PermissionError:      # Windows: o antivírus ainda está com o arquivo novo aberto
                        if not wait:
                            raise
                        time.sleep(wait)
            except Exception as exc:      # noqa: BLE001 (disco cheio, arquivo aberto noutro programa)
                self.error, self._warned = _plain(exc), True
                said, before = f"a caixa-preta desta análise não foi guardada: {self.error}", os.path.exists(path)
                for old in (part, path):       # nem um pedaço, nem a caixa-preta de outra análise na mesma pasta
                    try:
                        old.unlink()
                    except OSError:
                        pass
                if before:
                    said += ("; a de uma análise anterior continua na pasta e não vale para esta" if os.path.exists(path) else
                             "; a de uma análise anterior desta live foi apagada")
                try:
                    self.log(f"  ({said}; o resto da análise continua igual)")
                except Exception:      # noqa: BLE001
                    pass
                return None
            try:
                self.log(f"  Caixa-preta: {self.summary()} ({path.stat().st_size / 1e6:.1f} MB)")
            except Exception:      # noqa: BLE001
                pass
            return path
        finally:
            self.discard()

    def summary(self) -> str:
        parts = [f"{name} {len(s.index['t'])} quadros" for name, s in self.streams.items()]
        if self.lost:
            parts.append(f"{self.lost} perdidos" + (f", {self.bad} por erro (o primeiro: {self.first})" if self.bad else ""))
        return ", ".join(parts)

    def _release(self) -> None:
        """Mata os ffmpeg e espera a thread: quem está escrevendo num deles se solta."""
        for s in list(self.streams.values()):
            proc = s.proc
            if proc is not None:
                try:
                    proc.kill()
                except OSError:
                    pass
        try:
            if self._thread is not None and self._thread.is_alive():
                self._queue.put(None, timeout=5)
                self._thread.join(10)
        except queue.Full:
            pass

    def discard(self) -> None:
        """Larga tudo (análise com erro ou cancelada): para a thread, os ffmpeg e apaga a pasta temporária."""
        self._stop = True
        self._release()
        for s in list(self.streams.values()):
            try:
                s.finish(5)
            except Exception:      # noqa: BLE001
                pass
        if self._folder is not None:
            try:
                self._folder.cleanup()
            except Exception:      # noqa: BLE001
                pass


def _sweep() -> None:
    """Apaga as pastas temporárias esquecidas por um programa fechado no meio."""
    try:
        for old in Path(tempfile.gettempdir()).glob(PREFIX + "*"):
            if time.time() - old.stat().st_mtime > OLD_S:
                shutil.rmtree(old, ignore_errors=True)
    except OSError:
        pass


# ---------------------------------------------------------------- leitura

class Box:
    """O ``caixa_preta.zip`` de uma live, para ler (``relogio_lives``, as ferramentas e os testes)."""

    def __init__(self, path: Path):
        self.path = Path(path)
        with zipfile.ZipFile(self.path) as z:
            self.index = json.loads(z.read(INDEX).decode("utf-8"))
        self.videos = self.index["videos"]

    def frames(self, name: str, lo: float = float("-inf"), hi: float = float("inf")):
        """(número, segundo do vídeo, imagem BGR) de cada quadro do vídeo ``name`` entre ``lo`` e ``hi``."""
        from .tools import ffmpeg_exe, hidden

        info = self.videos.get(name)
        if info is None:
            return
        wanted = {i for i, t in enumerate(info["t"]) if lo <= t <= hi}
        if not wanted:
            return
        w, h = info["tamanho"]
        with tempfile.TemporaryDirectory(prefix=PREFIX, ignore_cleanup_errors=True) as tmp:
            with zipfile.ZipFile(self.path) as z:
                video = z.extract(info["arquivo"], tmp)
            proc = subprocess.Popen([ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-nostdin", "-i", video,
                                     "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, **hidden())
            try:
                for i in range(max(wanted) + 1):
                    buf = proc.stdout.read(w * h * 3)
                    if len(buf) < w * h * 3:
                        break
                    if i in wanted:
                        yield i, info["t"][i], np.frombuffer(buf, np.uint8).reshape(h, w, 3)
            finally:
                proc.kill()
                proc.stdout.close()
                proc.wait()

    def tiles(self, i: int) -> list[list[int]]:
        """As telas do quadro ``i`` do feed.mkv: [tela, x, y, w, h (no vídeo), X, Y, W, H (no mosaico)]."""
        return self.index["telas"][self.videos["feed"]["grade"][i]]

    def cut(self, i: int, image: np.ndarray) -> dict[int, np.ndarray]:
        """A parte de cima (``REGION``) de cada tela no quadro ``i`` do feed.mkv."""
        return {tile: image[y:y + h, x:x + w] for tile, _, _, _, _, x, y, w, h in self.tiles(i)}

    def cards(self, i: int, image: np.ndarray) -> dict[int, np.ndarray]:
        """O lado esquerdo (``CARD``) das telas vermelhas no quadro ``i`` do feed.mkv."""
        return {tile: image[y:y + h, x:x + w] for tile, x, y, w, h in self.videos["feed"]["cards"][i]}

    def rebuild(self, i: int, image: np.ndarray, base: np.ndarray | None = None) -> np.ndarray:
        """O quadro do vídeo no tamanho original, com o que o feed.mkv tem de cada tela no lugar dela (o resto preto,
        ou ``base``: um quadro do quadro.mkv esticado). Serve para passar de novo os leitores do programa."""
        width, height = self.index["quadro"]
        out = np.zeros((height, width, 3), np.uint8) if base is None else cv2.resize(
            base, (width, height), interpolation=cv2.INTER_CUBIC)
        parts = [(self.index["regiao"], self.cut(i, image)), (self.index["card"], self.cards(i, image))]
        rects = {tile: rect for tile, *rect in (r[:5] for r in self.tiles(i))}
        for region, got in parts:
            for tile, part in got.items():
                x0, y0, x1, y1 = _span(rects[tile], region, (part.shape[1], part.shape[0]))
                if (y1 - y0, x1 - x0) != part.shape[:2]:
                    part = cv2.resize(part, (x1 - x0, y1 - y0), interpolation=cv2.INTER_CUBIC)
                out[y0:y1, x0:x1] = part[:max(0, height - y0), :max(0, width - x0)]
        return out


def box_path(out_dir: Path) -> Path:
    """Onde fica a caixa-preta da live da pasta ``out_dir``: ``caixa_preta.zip`` dentro dela ou, se ela está numa
    subpasta de conjunto (``junho/junho_parte_2/<vídeo>``), ``junho/caixa_preta/<vídeo>.zip``.

    O analista manda as subpastas (4 lives, uns 110 MB): com os ~20 MB por live da caixa-preta dentro, cada uma iria
    para quase 200 MB. Fora delas, ele só manda a da live em que faltou alguma coisa."""
    from .parts import without_part_folders

    out_dir = Path(out_dir)
    plain = without_part_folders(out_dir)
    return out_dir / FILE if plain == out_dir else plain.parent / FOLDER / f"{plain.name}.zip"


def load(path: Path) -> Box | None:
    """A caixa-preta: o arquivo ou a pasta da live (``box_path``); None se não há."""
    path = Path(path)
    if path.is_dir():
        path = path / FILE if (path / FILE).exists() else box_path(path)
    return Box(path) if path.exists() else None
