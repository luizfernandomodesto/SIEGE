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
# Troca de grade vista num quadro só (``LayoutTracker.quick``, ligado só pelo kill feed): a grade é
# recalculada a cada ``every`` quadros pelo brilho máximo dos últimos ``history``, e numa troca (SR 8/31
# aos 771 s: grade de 5 -> 4 -> 3 telas grandes) o brilho máximo junta as duas grades: as caixas velhas
# ficavam 3 s e depois uma "tela cheia" falsa 5 s, e a morte do GMZ (o primeiro duelo do round 4)
# passou inteira sem tela para ler. Com ``quick``, a grade do próprio quadro é achada em todo quadro; com
# 2 telas ou mais, uma delas nova (IoU < QUICK_IOU com todas as caixas e não quase toda dentro de uma
# delas, QUICK_INSIDE: um pedaço de uma tela escura não é grade nova) e a mesma grade (QUICK_EDGE px) em
# 2 quadros seguidos, ela vale na hora, e o brilho máximo recomeça desses 2 quadros.
QUICK_IOU, QUICK_INSIDE, QUICK_EDGE = 0.5, 0.9, 6
# A "tela cheia" falsa (``quick``, na live em grade): na troca, o brilho máximo dos últimos quadros soma as duas grades, os
# vãos somem e a conta dá o quadro inteiro, por 5 ou 10 s, com a grade à vista em cada quadro (SR 8/31 aos 838 s, SSG 8/30
# aos 8284 s); nesse tempo nada é lido, e a troca rápida não acontecia, porque toda tela da grade está "dentro" da tela
# cheia. Então, quando a conta dá o quadro inteiro e o próprio quadro mostra uma grade, vale a do quadro; e com a tela
# cheia em uso a grade nova vale como em qualquer troca (2 quadros seguidos). Grade: 2 caixas ou mais, pelo menos uma
# 16:9 (a até GRID_ASPECT) do tamanho de uma tela de grade (GRID_W, fração da largura do quadro: 440 a 1100 px em 1080p).
# Na live de uma tela só (``single``, que o kill feed diz pelo que já leu) fica como antes: ali o quadro inteiro é a
# tela, e uma cena escura cortada em caixas não é grade.
GRID_ASPECT, GRID_W = 0.12, (0.229, 0.573)
# (0.17.60) A soma das duas grades nem sempre dá o quadro inteiro. FaZe 5/3 aos 3556 s: a lista de canais fecha, a grade de
# 504 px volta a ser a de 626, e a conta deu uma caixa só, de 1265x713, por 5 s. A caixa que tem dentro (SUM_INSIDE)
# SUM_TILES telas que o próprio quadro mostra é uma soma dessas, e vale como a "tela cheia" falsa.
SUM_TILES, SUM_INSIDE = 2, 0.9
# (0.17.60) O modo foco do Discord: o streamer clica na transmissão de um jogador, e ela enche a janela, com as outras numa
# tira embaixo. No quadro é uma caixa só (FOCUS_W, fração da largura), que a troca rápida não olhava (pedia 2 telas): a conta
# ficava com a grade velha 2 s e com a "tela cheia" falsa mais 5 s, e as letras da live por cima da borda de cima faziam a
# caixa larga demais. Vale a parte dela em que mais da metade de cada linha e coluna é clara (OVERLAY_EMPTY), se é 16:9
# (GRID_ASPECT), em 2 quadros seguidos, e só na live que já mostrou uma grade. Tryout 5/5 Labs round 1 aos 11327 s: a tela do
# GMZ (1420x798) enche a janela por 7 s, e a 3ª kill dele só apareceu nela.
FOCUS_W = (0.60, 0.88)
FULL_FRAME = 0.9          # caixa única com essa fração do quadro (largura e altura): o quadro inteiro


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


def _full_rects(found, scale: float) -> list[tuple[int, int, int, int]]:
    """As telas achadas na imagem reduzida, de volta na resolução original, com 2 px de margem
    (cantos arredondados)."""
    rects = []
    for x, y, rw, rh in found:
        x0, y0 = int(x / scale) + 2, int(y / scale) + 2
        x1, y1 = int((x + rw) / scale) - 2, int((y + rh) / scale) - 2
        rects.append((x0, y0, max(2, x1 - x0), max(2, y1 - y0)))
    return rects


def _inside(a, b) -> float:
    """Fração da caixa ``a`` dentro da caixa ``b``."""
    ix = max(0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))
    return ix * iy / float(a[2] * a[3] or 1)


def _same_grid(a, b) -> bool:
    """As mesmas telas (bordas a até QUICK_EDGE px)."""
    return len(a) == len(b) and all(any(max(abs(p - q) for p, q in zip(r, o)) <= QUICK_EDGE for o in b) for r in a)


def _whole(rects, w: int, h: int) -> bool:
    """A conta deu o quadro inteiro (vídeo de uma tela só, ou grade não achada)."""
    return len(rects) == 1 and rects[0][2] >= FULL_FRAME * w and rects[0][3] >= FULL_FRAME * h


def _is_grid(rects, w: int) -> bool:
    """As caixas são de uma grade (``GRID_ASPECT``, ``GRID_W``)."""
    return len(rects) >= 2 and any(abs(r[2] / r[3] - 16 / 9) <= GRID_ASPECT and GRID_W[0] * w <= r[2] <= GRID_W[1] * w
                                   for r in rects)


def _sum_of(rect, rects, w: int) -> bool:
    """A caixa ``rect`` é a soma de duas grades: tem dentro SUM_TILES ou mais das telas ``rects`` do quadro."""
    inside = [r for r in rects if _is_grid([r, r], w) and _inside(r, rect) >= SUM_INSIDE]
    return len(inside) >= SUM_TILES


def find_focus(gray: np.ndarray, found=None) -> tuple[int, int, int, int] | None:
    """A tela do modo foco do Discord (``FOCUS_W``) na imagem em cinza, sem as letras da live por cima dela; None se não há.
    ``found``: as caixas de ``find_tiles`` nela."""
    height, width = gray.shape[:2]
    bright = gray > DARK
    for x, y, w, h in found if found is not None else find_tiles(gray):
        if w < FOCUS_W[0] * width:
            continue
        for _ in range(2):              # (a segunda volta mede as colunas sem as linhas só de letras)
            rows = np.nonzero(bright[y:y + h, x:x + w].mean(axis=1) > OVERLAY_EMPTY)[0]
            if not len(rows):
                return None
            y, h = y + int(rows[0]), int(rows[-1] - rows[0]) + 1
            cols = np.nonzero(bright[y:y + h, x:x + w].mean(axis=0) > OVERLAY_EMPTY)[0]
            if not len(cols):
                return None
            x, w = x + int(cols[0]), int(cols[-1] - cols[0]) + 1
        if FOCUS_W[0] * width <= w <= FOCUS_W[1] * width and abs(w / h - 16 / 9) <= GRID_ASPECT:
            return x, y, w, h
    return None


def _lit_beside(gray: np.ndarray, rect) -> bool:
    """Os dois lados da caixa ``rect``, na altura dela, estão claros: a imagem enche a janela (dos lados da tela em foco o Discord
    é preto, e as letras da live não chegam à metade)."""
    x, y, w, h = rect
    bright = gray[max(0, y):y + h] > DARK
    left, right = bright[:, :max(0, x)], bright[:, x + w:]
    return min(left.size and left.mean(), right.size and right.mean()) > OVERLAY_EMPTY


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
        self.quick = False              # troca de grade vista num quadro só (``QUICK_*``)
        self.pending: list | None = None    # a grade nova do quadro anterior (``quick``)
        self.quick_changes = 0
        self.single = False             # live de uma tela só, pelo que já foi lido (``GRID_*``, só com ``quick``)
        self.false_full = 0             # recálculos em que a "tela cheia" era falsa (``GRID_*``)
        self.in_grid = False            # a live já mostrou uma grade (``FOCUS_W``)
        self.in_focus = False           # a tela de agora é a do modo foco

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
            rects = _full_rects(find_tiles(peak), scale)
            if self.quick and not self.single and len(self.buffer) > 1 and len(rects) == 1 and (
                    self.in_grid or _whole(rects, w, h)):
                seen = find_tiles(small)
                own = _full_rects(seen, scale)
                focus = find_focus(small, seen) if self.in_grid and len(seen) == 1 else None
                if focus is not None:
                    rects = _full_rects([focus], scale)
                    if len(self.tiles) != 1 or _iou(self.tiles[0].rect, rects[0]) < 0.5:
                        self.buffer = deque([small], maxlen=self.buffer.maxlen)
                elif (self.in_focus and _iou(self.tiles[0].rect, rects[0]) >= 0.5
                      and not _lit_beside(small, [int(v * scale) for v in self.tiles[0].rect])):
                    rects = [self.tiles[0].rect]    # (a cena escura não mostra a caixa inteira neste quadro)
                elif _is_grid(own, w) and (_whole(rects, w, h) or _sum_of(rects[0], own, w)):
                    rects = own
                    self.buffer = deque([small], maxlen=self.buffer.maxlen)
                    self.false_full += 1
            self.tiles = self._assign_ids(rects)
            self.pending = None
        elif self.quick:
            self._quick(small, scale, w, h)
        self.in_grid = self.in_grid or len(self.tiles) > 2 and _is_grid([t.rect for t in self.tiles], w)
        self.in_focus = (self.quick and self.in_grid and not self.single and len(self.tiles) == 1
                         and FOCUS_W[0] * w <= self.tiles[0].w <= FOCUS_W[1] * w
                         and abs(self.tiles[0].w / self.tiles[0].h - 16 / 9) <= GRID_ASPECT)
        return self.tiles

    def _quick(self, small: np.ndarray, scale: float, w: int, h: int) -> None:
        """A grade deste quadro, se mudou (``QUICK_*``); com a tela cheia em uso, qualquer grade é nova (``GRID_*``)."""
        found = find_tiles(small)
        rects = _full_rects(found, scale) if len(found) >= 2 else []
        if len(found) == 1 and self.in_grid and not self.single:
            focus = find_focus(small, found)
            if focus is not None:
                rects = _full_rects([focus], scale)
        from_full = not self.single and _is_grid(rects, w) and len(self.tiles) == 1 and (
            _whole([t.rect for t in self.tiles], w, h) or self.in_grid and _sum_of(self.tiles[0].rect, rects, w))
        if not rects or not (from_full or any(self._new(r) for r in rects)):
            self.pending = None
            return
        if self.pending is not None and _same_grid(self.pending, rects):
            self.tiles = self._assign_ids(rects)
            self.buffer = deque(list(self.buffer)[-2:], maxlen=self.buffer.maxlen)
            self.pending = None
            self.quick_changes += 1
            return
        self.pending = rects

    def _new(self, rect) -> bool:
        """Caixa que não é nenhuma das telas de agora (nem um pedaço de uma delas)."""
        return all(_iou(t.rect, rect) < QUICK_IOU and _inside(rect, t.rect) < QUICK_INSIDE for t in self.tiles)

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
