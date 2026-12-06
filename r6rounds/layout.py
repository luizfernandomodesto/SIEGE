"""Encontra as telas (POVs) da grade do Discord dentro do quadro da live.

A live mostra até 5 transmissões do Discord lado a lado sobre fundo preto.
A quantidade muda quando alguém entra ou sai, então a grade é recalculada a
cada poucos segundos a partir do brilho máximo dos últimos quadros (uma cena
escura num quadro isolado não "apaga" a tela).
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

import cv2
import numpy as np

WORK_WIDTH = 960          # resolução usada só para achar a grade
DARK = 28                 # fundo do Discord é preto
MIN_AREA = 0.02           # tela ocupa pelo menos 2% do quadro
ASPECT = (1.2, 2.3)       # telas ~16:9 (ou 4:3 com barras)
# Nome de jogador que a live escreve em letras grandes por cima da grade pode
# atravessar o vão entre duas telas (5F 10/28, mapa 3: "HNC" entre GMZ e KSN):
# a fileira vira um retângulo largo demais e era descartada inteira. Só nesse
# caso separa o retângulo nas linhas/colunas com menos da metade clara (as
# letras cobrem bem menos que isso; a tela, quase tudo).
OVERLAY_EMPTY = 0.5


@dataclass
class Tile:
    id: int
    x: int
    y: int
    w: int
    h: int

    def crop(self, frame: np.ndarray) -> np.ndarray:
        return frame[self.y:self.y + self.h, self.x:self.x + self.w]

    @property
    def rect(self) -> tuple[int, int, int, int]:
        return self.x, self.y, self.w, self.h


def _bands(profile: np.ndarray, empty: float, min_len: int) -> list[tuple[int, int]]:
    """Trechos contínuos onde ``profile`` (fração de pixels claros) passa de ``empty``."""
    filled = profile > empty
    bands, start = [], None
    for i, value in enumerate(filled):
        if value and start is None:
            start = i
        elif not value and start is not None:
            if i - start >= min_len:
                bands.append((start, i))
            start = None
    if start is not None and len(filled) - start >= min_len:
        bands.append((start, len(filled)))
    return bands


def _xy_cut(bright: np.ndarray, box: tuple[int, int, int, int], min_h: int, min_w: int,
            depth: int = 0) -> list[tuple[int, int, int, int]]:
    """Corta recursivamente pelas faixas inteiramente escuras (linhas, depois colunas).

    Assim funciona também quando a live mostra algo ao lado da grade (chat,
    painel): primeiro separa a grade do painel, depois as fileiras, depois as telas.
    """
    x0, y0, x1, y1 = box
    region = bright[y0:y1, x0:x1]
    rows = _bands(region.mean(axis=1), 0.01, min_h)
    cols = _bands(region.mean(axis=0), 0.02, min_w)
    if not rows or not cols:
        return []
    if depth >= 6 or (len(rows) == 1 and len(cols) == 1):
        (ry0, ry1), (cx0, cx1) = rows[0], cols[0]
        cell = region[ry0:ry1, cx0:cx1]
        # apara linhas/colunas quase vazias nas bordas da tela
        keep_rows = np.nonzero(cell.mean(axis=1) > 0.02)[0]
        keep_cols = np.nonzero(cell.mean(axis=0) > 0.02)[0]
        if len(keep_rows) == 0 or len(keep_cols) == 0:
            return []
        return [(x0 + cx0 + keep_cols[0], y0 + ry0 + keep_rows[0],
                 keep_cols[-1] - keep_cols[0] + 1, keep_rows[-1] - keep_rows[0] + 1)]
    pieces: list[tuple[int, int, int, int]] = []
    if len(rows) > 1:
        for a, b in rows:
            pieces += _xy_cut(bright, (x0, y0 + a, x1, y0 + b), min_h, min_w, depth + 1)
    else:
        (ra, rb) = rows[0]
        for a, b in cols:
            pieces += _xy_cut(bright, (x0 + a, y0 + ra, x0 + b, y0 + rb), min_h, min_w, depth + 1)
    return pieces


def _split_overlay(bright: np.ndarray, box: tuple[int, int, int, int], min_h: int,
                   min_w: int) -> list[tuple[int, int, int, int]]:
    """Separa uma vez (fileiras, depois colunas) pelos vãos cruzados por letras da
    live; cada pedaço segue no corte de sempre (uma faixa escura dentro da tela,
    como a barra do HUD, não vira vão)."""
    x0, y0, x1, y1 = box
    region = bright[y0:y1, x0:x1]
    pieces: list[tuple[int, int, int, int]] = []
    for a, b in _bands(region.mean(axis=1), OVERLAY_EMPTY, min_h):
        for c, d in _bands(region[a:b].mean(axis=0), OVERLAY_EMPTY, min_w):
            pieces += _xy_cut(bright, (x0 + c, y0 + a, x0 + d, y0 + b), min_h, min_w)
    return pieces


def find_tiles(gray: np.ndarray) -> list[tuple[int, int, int, int]]:
    """Retângulos (x, y, l, a) das telas numa imagem em tons de cinza.

    Os vãos da grade do Discord são linhas/colunas inteiramente pretas; uma cena
    escura dentro de uma tela quase nunca escurece uma linha inteira da tela.
    Se não achar uma grade (vídeo de um POV só), devolve o quadro inteiro.
    """
    height, width = gray.shape[:2]
    bright = (gray > DARK).astype(np.float32)
    min_h, min_w = int(0.05 * height), int(0.05 * width)

    def is_tile(w, h):
        return w * h >= MIN_AREA * width * height and ASPECT[0] <= w / h <= ASPECT[1]

    rects = []
    for x, y, w, h in _xy_cut(bright, (0, 0, width, height), min_h, min_w):
        if is_tile(w, h):
            rects.append((x, y, w, h))
        elif w * h >= MIN_AREA * width * height:
            # Fora do formato de uma tela: pode ser letra da live atravessando o vão.
            rects += [r for r in _split_overlay(bright, (x, y, x + w, y + h), min_h, min_w) if is_tile(r[2], r[3])]
    if not rects or any(w * h > 0.8 * width * height for _, _, w, h in rects):
        return [(0, 0, width, height)]
    rects.sort(key=lambda r: (round(r[1] / (0.25 * height)), r[0]))
    return rects


def _iou(a, b) -> float:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    ix = max(0, min(ax + aw, bx + bw) - max(ax, bx))
    iy = max(0, min(ay + ah, by + bh) - max(ay, by))
    inter = ix * iy
    return inter / float(aw * ah + bw * bh - inter or 1)


class LayoutTracker:
    """Mantém a lista de telas ao longo do vídeo, com ids estáveis."""

    def __init__(self, *, every: int = 10, history: int = 10, fixed_area: tuple[int, int, int, int] | None = None):
        self.every = every
        self.buffer: deque[np.ndarray] = deque(maxlen=history)
        self.fixed = [Tile(0, *fixed_area)] if fixed_area else None
        self.tiles: list[Tile] = []
        self.count = 0
        self.next_id = 0
        self.changes = 0

    def update(self, frame: np.ndarray) -> list[Tile]:
        if self.fixed:
            return self.fixed
        h, w = frame.shape[:2]
        scale = WORK_WIDTH / w
        small = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (WORK_WIDTH, int(round(h * scale))),
                           interpolation=cv2.INTER_AREA)
        self.buffer.append(small)
        self.count += 1
        if not self.tiles or self.count % self.every == 0:
            peak = np.max(np.stack(self.buffer), axis=0)
            rects = []
            for x, y, rw, rh in find_tiles(peak):
                # volta para a resolução original, com 2 px de margem (cantos arredondados)
                x0, y0 = int(x / scale) + 2, int(y / scale) + 2
                x1, y1 = int((x + rw) / scale) - 2, int((y + rh) / scale) - 2
                rects.append((x0, y0, max(2, x1 - x0), max(2, y1 - y0)))
            self.tiles = self._assign_ids(rects)
        return self.tiles

    def _assign_ids(self, rects) -> list[Tile]:
        tiles = []
        used = set()
        for rect in rects:
            best = max(self.tiles, key=lambda t: _iou(t.rect, rect), default=None)
            if best is not None and best.id not in used and _iou(best.rect, rect) >= 0.5:
                tile_id = best.id
            else:
                tile_id = self.next_id
                self.next_id += 1
            used.add(tile_id)
            tiles.append(Tile(tile_id, *rect))
        if self.tiles and {t.id for t in tiles} != {t.id for t in self.tiles}:
            self.changes += 1
        return tiles
