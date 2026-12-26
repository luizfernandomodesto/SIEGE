"""TAB (o placar que o jogador abre): eliminações e mortes de cada jogador, na live de uma tela só.

O kill feed manda (``killfeed.decide``). O TAB só confere, e só mexe no round em que a conta do
feed não fecha (``killfeed.round_doubts``): o TAB dá a kill a quem derrubou o adversário e o feed
a quem finalizou, então os dois podem divergir num round em que o feed está certo (CAG 12/4
Villa: Spiritz 14 e Kason 12 no feed e no gabarito do analista, 13 e 13 no TAB).

1. Captura (``TabWatcher``, na passada do kill feed, em cada quadro de tela cheia). O TAB da
   tela única 1080p fica sempre no mesmo lugar (``ANCHOR``, medido na CAG 12/4 e no DZ 12/10):
   uma triagem barata (``quick``: o texto branco das 5 colunas de números, um "pente") diz se
   ele está aberto; aí a geometria é afinada na imagem (``refine``) e os 20 números (eliminações
   e mortes das 10 linhas) são lidos por moldes de dígitos (``Digits``,
   ``assets/placar_digitos.npz``: os dígitos têm ~9 px de altura e o OCR erra dígito solto). O
   nick de cada linha vai para o OCR, uma vez por abertura do TAB: as linhas mudam de ordem (é
   pela pontuação). Tudo vai para ``leituras.json.gz`` (``kills.tab``), com as hipóteses e as
   notas de cada número; a faixa dos números de cada abertura vai recortada para o
   ``tab_faixas.npz``, para refazer a leitura sem o vídeo.
   Na grade (5 telas pequenas) os dígitos têm ~3 px: não é lido.
2. Decisão (``apply``, só com o que foi gravado). O retrato do fim do round é a leitura mais
   repetida entre o banner dele e o começo do round seguinte; kills e mortes do round = retrato
   dele menos o do round anterior (no 1º round do mapa, menos zero). A diferença só vale se
   fecha por dentro (``_delta``): nenhum número diminui, no máximo 1 morte por jogador e 5
   eliminações, e as eliminações de um lado batem com as mortes do outro. Sem o TAB no fim do
   round, serve o do round seguinte menos o que o feed leu nele (``_delta_back``).
"""

from __future__ import annotations

import time
from collections import Counter
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

import cv2
import numpy as np

from . import feedocr
from .banner import LOSS, WIN, channel_min, crop_fraction, normalize_frame, team_side
from .killfeed import NAMES, QUIET_S, ROUND_KILLS, round_doubts
from .rounds import ended_rounds

DIGITS_FILE = Path(__file__).resolve().parent / "assets" / "placar_digitos.npz"

# --- Geometria, em unidades de B (distância vertical entre os centros dos rótulos "YOUR TEAM"
# e "ENEMY TEAM"). Medida no TAB de tela única 1080p (CAG 12/4 Villa, B = 205 px).
ROW_PITCH = 37.0 / 205          # altura de uma linha de jogador
ROW1_DY = -81.0 / 205           # centro da 1ª linha do bloco, a partir do centro do rótulo do bloco
COL_PITCH = 60.0 / 205          # distância entre as colunas de números
COLS = ("score", "kills", "deaths", "assists", "ping")
COL1_DX = 627.0 / 205           # centro da 1ª coluna (pontuação), a partir da borda direita dos rótulos
NICK_DX = (113.0 / 205, 411.0 / 205)   # faixa do nick (depois do logo, antes dos botões)
ROWS = 5
# Onde o TAB fica na tela única, em frações da ALTURA da tela: (borda direita dos rótulos, centro
# do "YOUR TEAM", centro do "ENEMY TEAM"). Em 15 quadros de 2 lives (CAG 12/4, DZ 12/10): borda
# 516 a 520 px, centros 476 a 478 e 683 px em 1080p.
ANCHOR = (0.4806, 0.4426, 0.6324)
MIN_TILE_H = 700                # tela menor que isso (a grade): os dígitos não dão leitura
SHIFT = (0.35, 0.40)            # o quanto a geometria pode andar na imagem (fração da coluna, da linha)
CELL = (0.46, 0.40)             # meia largura e meia altura da célula de um número (idem)

MIN_STRENGTH = 0.5      # pente das colunas e das linhas (TAB de verdade: 0,57 a 0,98; outra tela: 0,41-0,46)
MIN_CONF = 0.75         # nota mínima de CADA um dos 20 números para a leitura valer (TAB 1080p: mínimo medido 0,83)
QUICK_MIN = 0.48        # triagem subamostrada (um pouco abaixo de MIN_STRENGTH)
QUICK_MIN_BELOW = 0.70  # idem, as 5 linhas do bloco de baixo (TAB de verdade: 0,87 a 0,98)
OPENING_GAP_S = 1.5     # leituras a menos disso uma da outra: a mesma abertura do TAB
NICK_MIN = 0.6          # semelhança mínima do nick lido com o do jogador
# Sem nenhuma leitura que dá para usar (``usable``) com o lugar de sempre: nos quadros em que a
# varredura leu um placar (``hints``), o OCR procura os rótulos, até esse número de tentativas no
# vídeo (HUD de outro tamanho ou o TAB em outro lugar).
LEARN_TRIES = 10
LEARN_NEAR_S = 1.0
MAX_REJECTED = 400      # leituras recusadas gravadas (só para diagnóstico)
# A preparação dura 45 s: um round que acaba a menos disso do começo do vídeo já estava no meio (``apply``).
CUT_START_S = 45.0
MAX_STRIPS = 400        # faixas recortadas por vídeo (uma por abertura do TAB e por números novos)
MAX_REJECTED_STRIPS = 60    # das leituras recusadas (para conferir por que foram recusadas)
# Depois do fim de cada trecho, a passada do kill feed ainda olha o TAB por esse tempo (o TAB do
# último round do mapa abre depois do banner); esses quadros não vão para o kill feed.
TAIL_S = 20.0

# Retrato do fim do round: leituras desde ``AFTER_BANNER_S`` depois do banner (o número do
# último kill já entrou) até ``QUIET_S`` depois dele (ninguém mata antes disso no round
# seguinte) ou ``BEFORE_NEXT_S`` antes do banner seguinte.
AFTER_BANNER_S = 0.5
BEFORE_NEXT_S = 0.5
# Sem leitura depois do banner, vale a de até ``EARLY_S`` antes dele (o jogador às vezes fecha o
# TAB quando o banner aparece: DZ 12/10 Fortress round 3), se a conta do round fecha com ela.
EARLY_S = 1.0
# Mortes de um lado menos eliminações do outro, num round: quem morre sozinho (queda, o próprio
# explosivo) ou pelo próprio time não dá eliminação a ninguém. Do lado deles, essas mortes
# (``killfeed.unkilled_deaths``) só mudam o aviso do round ganho por eliminação com menos de 5
# kills nossas: nunca fecham a conta de um conserto nem a do retrato de antes do banner.
SELF_DEATHS = 2


@dataclass
class Geometry:
    b: float                    # escala
    x_anchor: float             # borda direita dos rótulos
    y_ours: float               # centro do rótulo YOUR TEAM
    y_theirs: float
    dx: float = 0.0             # ajuste fino achado na imagem
    dy: tuple = (0.0, 0.0)
    strength: tuple = (0.0, 0.0, 0.0)   # contraste do pente (colunas, linhas de cima, linhas de baixo)

    @property
    def rp(self) -> float:
        return ROW_PITCH * self.b

    @property
    def cp(self) -> float:
        return COL_PITCH * self.b

    def row_y(self, block: int, i: int) -> float:
        base = self.y_ours if block == 0 else self.y_theirs
        return base + ROW1_DY * self.b + i * self.rp + self.dy[block]

    def col_x(self, name: str) -> float:
        return self.x_anchor + COL1_DX * self.b + COLS.index(name) * self.cp + self.dx

    def to_list(self) -> list[float]:
        return [round(float(v), 2) for v in (self.b, self.x_anchor, self.y_ours, self.y_theirs, self.dx, *self.dy)]

    @classmethod
    def from_list(cls, v: list[float]) -> "Geometry":
        return cls(v[0], v[1], v[2], v[3], v[4], (v[5], v[6]))


def nominal(height: int, width: int, anchor: tuple = ANCHOR) -> Geometry | None:
    """A geometria do TAB numa tela desse tamanho, sem olhar a imagem; None se não cabe."""
    xa, yo, yt = (a * height for a in anchor)
    if yt - yo < 20:
        return None
    g = Geometry(yt - yo, xa, yo, yt)
    if g.col_x("ping") + g.cp > width or g.row_y(1, ROWS - 1) + g.rp > height or g.row_y(0, 0) - g.rp < 0:
        return None
    return g


def _white(bgr: np.ndarray) -> np.ndarray:
    """Texto branco: o menor dos três canais (o fundo vermelho/azul da linha destacada some)."""
    return channel_min(bgr).astype(np.float32)


def _comb_shift(profile: np.ndarray, centres: list, half: list, search: float) -> tuple[float, float]:
    """(deslocamento em px que põe mais texto dentro das janelas ``centres ± half``, fração do
    texto que fica dentro delas)."""
    n = len(profile)
    best = (-1e9, 0.0)
    xs = np.arange(n)
    total = float(profile.sum()) + 1e-6
    for d in np.arange(-search, search + 0.01, 0.5):
        inside = np.zeros(n, bool)
        for c, h in zip(centres, half):
            inside |= np.abs(xs - (c + d)) <= h
        if not inside.any():
            continue
        s = float(profile[inside].sum()) / total - abs(d) * 1e-4
        if s > best[0]:
            best = (s, float(d))
    return best[1], best[0]


def quick(tile: np.ndarray, g: Geometry) -> bool:
    """Triagem (~2 ms): o pente das 5 colunas, e o das 5 linhas do bloco de baixo (o mais limpo:
    sem linha destacada), numa cópia subamostrada das 10 linhas."""
    x0, x1 = int(g.col_x("score") - g.cp), int(g.col_x("ping") + g.cp)
    parts = [tile[int(g.row_y(bk, 0) - 0.6 * g.rp):int(g.row_y(bk, ROWS - 1) + 0.6 * g.rp):2, x0:x1:2] for bk in (0, 1)]
    band = channel_min(np.vstack(parts)).astype(np.float32)
    band = np.clip(band - np.percentile(band, 80), 0, None)
    centres = [(g.col_x(c) - x0) / 2 for c in COLS]
    half = [0.36 * g.cp / 2] + [0.22 * g.cp / 2] * 4
    _, strength = _comb_shift(band.sum(axis=0), centres, half, SHIFT[0] * g.cp / 2)
    if strength < QUICK_MIN:
        return False
    edge = int(0.5 * g.cp / 2)
    rows = channel_min(parts[1]).astype(np.float32)[:, edge:-edge]
    rows = np.clip(rows - np.percentile(rows, 80), 0, None)
    y0 = int(g.row_y(1, 0) - 0.6 * g.rp)
    centres = [(g.row_y(1, i) - y0) / 2 for i in range(ROWS)]
    _, below = _comb_shift(rows.sum(axis=1), centres, [0.22 * g.rp / 2] * ROWS, SHIFT[1] * g.rp / 2)
    return below >= QUICK_MIN_BELOW


def refine(tile: np.ndarray, g: Geometry) -> Geometry:
    """Afina ``g`` na imagem: o deslocamento das colunas (as 10 linhas juntas) e o das linhas de
    cada bloco que põem mais texto branco dentro do pente; ``strength`` diz o quanto coube."""
    x0, x1 = int(g.col_x("score") - g.cp), int(g.col_x("ping") + g.cp)
    wm = _white(tile[:, x0:x1])
    ys = [(int(g.row_y(bk, 0) - 0.6 * g.rp), int(g.row_y(bk, ROWS - 1) + 0.6 * g.rp)) for bk in (0, 1)]
    band = np.vstack([wm[a:b] for a, b in ys])
    band = np.clip(band - np.percentile(band, 80), 0, None)
    centres = [g.col_x(c) - x0 for c in COLS]
    half = [0.36 * g.cp] + [0.22 * g.cp] * 4
    dx, sx = _comb_shift(band.sum(axis=0), centres, half, SHIFT[0] * g.cp)
    out = Geometry(g.b, g.x_anchor, g.y_ours, g.y_theirs, dx)
    dys, ss = [], []
    cx0, cx1 = int(out.col_x("score") - 0.5 * g.cp - x0), int(out.col_x("ping") + 0.5 * g.cp - x0)
    for bk in (0, 1):
        a, b = max(0, int(g.row_y(bk, 0) - g.rp)), int(g.row_y(bk, ROWS - 1) + g.rp)
        blk = wm[a:b, max(0, cx0):cx1]
        blk = np.clip(blk - np.percentile(blk, 80), 0, None)
        centres = [g.row_y(bk, i) - a for i in range(ROWS)]
        dy, sy = _comb_shift(blk.sum(axis=1), centres, [0.22 * g.rp] * ROWS, SHIFT[1] * g.rp)
        dys.append(dy)
        ss.append(sy)
    out.dy = tuple(dys)
    out.strength = (sx, ss[0], ss[1])
    return out


def strip_box(g: Geometry) -> tuple[int, int, int, int]:
    """(x0, y0, x1, y1) da faixa das colunas de eliminações e mortes das 10 linhas, com a folga do
    ajuste fino: pela geometria sem ajuste, então é sempre a mesma numa tela do mesmo tamanho."""
    mx, my = (CELL[0] + SHIFT[0] + 0.04) * g.cp, (CELL[1] + SHIFT[1] + 0.10) * g.rp
    return (int(g.col_x("kills") - g.dx - mx), int(g.row_y(0, 0) - g.dy[0] - my),
            int(g.col_x("deaths") - g.dx + mx) + 1, int(g.row_y(1, ROWS - 1) - g.dy[1] + my) + 1)


# --- Dígitos por moldes -------------------------------------------------------------------------

REF_RP = 74.0          # escala dos moldes: linha de jogador com 74 px (2x a da tela única 1080p)
MIN_INK = 20           # diferença entre o texto e o fundo da célula, abaixo disso: célula vazia


def ref_cell(strip: np.ndarray, origin: tuple[int, int], g: Geometry, col: str, block: int, i: int) -> np.ndarray | None:
    """A célula (coluna, linha) na escala dos moldes: brancura de 0 a 1; None se vazia. ``strip``:
    a faixa em tons de cinza (o menor dos 3 canais), que começa em ``origin`` na tela."""
    cx, cy = g.col_x(col) - origin[0], g.row_y(block, i) - origin[1]
    h, w = strip.shape[:2]
    x0, x1 = max(0, int(round(cx - CELL[0] * g.cp))), min(w, int(round(cx + CELL[0] * g.cp)))
    y0, y1 = max(0, int(round(cy - CELL[1] * g.rp))), min(h, int(round(cy + CELL[1] * g.rp)))
    c = strip[y0:y1, x0:x1].astype(np.float32)
    if c.size == 0:
        return None
    k = REF_RP / g.rp
    c = cv2.resize(c, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC)
    lo, hi = float(np.percentile(c, 30)), float(c.max())
    if hi - lo < MIN_INK:
        return None
    return np.clip((c - lo) / (hi - lo), 0, 1)


class Digits:
    """Moldes dos dígitos do TAB (``d0`` a ``d9``) e o espaço entre dois dígitos (``gap``), tirados
    dos próprios quadros (a coluna da pontuação, que o OCR lê bem, conferida com rótulo visto)."""

    def __init__(self, path: Path = DIGITS_FILE):
        with np.load(path) as z:
            self.t = {int(k[1:]): z[k].astype(np.float32) for k in z.files if k.startswith("d")}
            self.gap = float(z["gap"])

    def responses(self, cell: np.ndarray) -> dict[int, np.ndarray]:
        """Correlação de cada molde em cada posição. Não é o TM_CCOEFF_NORMED do OpenCV, que dá 1,0
        em região lisa (variância zero): aqui a variância do pedaço da imagem tem piso."""
        out = {}
        sq = cell * cell
        for d, t in self.t.items():
            th, tw = t.shape
            if cell.shape[0] < th or cell.shape[1] < tw:
                continue
            tz = t - t.mean()
            tn = float(np.sqrt((tz * tz).sum()))
            num = cv2.matchTemplate(cell, tz, cv2.TM_CCORR)
            ones = np.ones((th, tw), np.float32)
            s1 = cv2.matchTemplate(cell, ones, cv2.TM_CCORR)
            s2 = cv2.matchTemplate(sq, ones, cv2.TM_CCORR)
            var = np.clip(s2 - s1 * s1 / (th * tw), 0, None)
            out[d] = num / (np.sqrt(np.maximum(var, (0.35 * tn) ** 2)) * tn)
        return out

    def _render(self, shape: tuple, items: list) -> np.ndarray:
        img = np.zeros(shape, np.float32)
        for d, x, y in items:
            t = self.t[d]
            y1, x1 = min(shape[0], y + t.shape[0]), min(shape[1], x + t.shape[1])
            img[y:y1, x:x1] = np.maximum(img[y:y1, x:x1], t[:y1 - y, :x1 - x])
        return img

    @staticmethod
    def _ncc(a: np.ndarray, b: np.ndarray) -> float:
        a = a - a.mean()
        b = b - b.mean()
        den = float(np.sqrt((a * a).sum() * (b * b).sum()))
        return float((a * b).sum() / den) if den > 1e-6 else 0.0

    def read(self, cell: np.ndarray | None, max_tens: int = 3, top: int = 4) -> list[tuple[int, float]]:
        """[(valor, nota)] das melhores hipóteses, a melhor primeiro.

        Qual dígito: pela correlação LOCAL do molde (no 8 do Kason, CAG 12/4 Villa round 12, o
        molde do 8 dá 0,88 e o do 6 0,82; pela célula inteira desenhada saía 6, porque o fundo da
        célula entra na conta). Um ou dois dígitos: pela célula inteira desenhada com os moldes,
        que cobra a tinta que sobra (15 x 5) ou que falta (7 x 17)."""
        if cell is None or cell.max() <= 0:
            return []
        resp = self.responses(cell)
        if not resp:
            return []
        cands = []
        for d, r in resp.items():
            _, s, _, (x, y) = cv2.minMaxLoc(r)
            cands.append((s, d, [(d, x, y)]))
        gaps = [int(round(self.gap)) + k for k in (-3, -2, -1, 0, 1, 2, 3)]
        for d1 in range(1, max_tens + 1):
            if d1 not in resp:
                continue
            w1 = self.t[d1].shape[1]
            r1 = resp[d1]
            for d2, r2 in resp.items():
                best = (-9.0, None)
                for gp in gaps:
                    sh = w1 + gp
                    hh, ww = min(r1.shape[0], r2.shape[0]), min(r1.shape[1], r2.shape[1] - sh)
                    if ww <= 0:
                        continue
                    for dy in (-1, 0, 1):
                        a = r1[max(0, -dy):hh - max(0, dy), :ww]
                        b = r2[max(0, dy):hh - max(0, -dy), sh:sh + ww]
                        if a.size == 0 or a.shape != b.shape:
                            continue
                        _, m, _, (x, y) = cv2.minMaxLoc(a + b)
                        if m > best[0]:
                            best = (m, [(d1, x, y + max(0, -dy)), (d2, x + sh, y + max(0, dy))])
                if best[1] is not None:
                    cands.append((best[0] / 2, d1 * 10 + d2, best[1]))
        cands.sort(key=lambda c: -c[0])
        singles = [c for c in cands if c[1] < 10][:top]
        pairs = [c for c in cands if c[1] >= 10][:top]
        ns = self._ncc(self._render(cell.shape, singles[0][2]), cell) if singles else -9.0
        np_ = self._ncc(self._render(cell.shape, pairs[0][2]), cell) if pairs else -9.0
        if ns >= np_:
            first, second, ratio = singles, pairs, np_ / max(ns, 1e-6)
        else:
            first, second, ratio = pairs, singles, ns / max(np_, 1e-6)
        out = [(v, round(float(s), 3)) for s, v, _ in first[:3]]
        if second:
            out.append((second[0][1], round(float(second[0][0]) * max(0.0, min(1.0, ratio)) - 0.05, 3)))
        return sorted(out, key=lambda c: -c[1])


_DIGITS: Digits | None = None


def digits() -> Digits:
    global _DIGITS
    if _DIGITS is None:
        _DIGITS = Digits()
    return _DIGITS


def read_numbers(strip: np.ndarray, origin: tuple[int, int], g: Geometry, bank: Digits | None = None) -> list[list]:
    """As 10 linhas (as 5 do nosso time primeiro): [eliminações, nota, hipóteses, mortes, nota,
    hipóteses], com None e nota 0 no número que não saiu; hipóteses = [[valor, nota], ...]."""
    bank = bank or digits()
    rows = []
    for bk in (0, 1):
        for i in range(ROWS):
            row = []
            for col in ("kills", "deaths"):
                alts = bank.read(ref_cell(strip, origin, g, col, bk, i))[:3]
                value = alts[0][0] if alts else None
                conf = round(max(0.0, alts[0][1]), 2) if alts else 0.0
                row += [value, conf, [[v, s] for v, s in alts]]
            rows.append(row)
    return rows


def accepted(rows: list[list]) -> bool:
    """A leitura só vale inteira: os 20 números lidos, todos com nota boa. Quadro que não é TAB
    cai aqui (medido: nenhum falso aceito em 1.891 quadros do DZ 12/10 Fortress)."""
    return all(r[0] is not None and r[3] is not None and min(r[1], r[4]) >= MIN_CONF for r in rows)


def find_anchor(reader, tile: np.ndarray) -> tuple[float, float, float] | None:
    """Onde o TAB está nesta tela, pelo OCR dos rótulos "YOUR TEAM" (em cima) e "ENEMY TEAM" (o
    mesmo de ``scoreboard.read_scoreboard``): (borda direita, centro de um, centro do outro) em
    frações da altura, como ``ANCHOR``; None se os dois não estão na tela."""
    from .scoreboard import SCORE_REGION, _stacked_labels

    frame = normalize_frame(tile)
    lines = reader.ocr(crop_fraction(frame, SCORE_REGION))
    found = {WIN: [], LOSS: []}
    best = {}
    for ln in lines:
        side, score = team_side(ln.text)
        if side:
            found[side].append(ln)
            if score > best.get(side, (0.0, None))[0]:
                best[side] = (score, ln)
    if WIN not in best or LOSS not in best:
        return None
    ours, theirs = (_stacked_labels(found[WIN], found[LOSS]) or [(best[WIN][1], best[LOSS][1])])[0]
    if not ours.bottom < theirs.top:
        return None
    off = np.array([int(frame.shape[1] * SCORE_REGION[0]), int(frame.shape[0] * SCORE_REGION[1])], np.float32)
    ob, tb = (ours.box + off) / frame.shape[0], (theirs.box + off) / frame.shape[0]
    return (float((ob[:, 0].max() + tb[:, 0].max()) / 2), float(ob[:, 1].mean()), float(tb[:, 1].mean()))


class TabWatcher:
    """Olha cada quadro de tela cheia da passada do kill feed (``look``) e guarda o que leu do TAB:
    ``records`` (as leituras, ``to_dict``) e ``strips`` (a faixa dos números de cada abertura,
    ``strip_arrays``). Um erro aqui nunca derruba a leitura do kill feed (``errors``)."""

    def __init__(self, reader=None, hints: list[float] | None = None, bank: Digits | None = None):
        self.reader = reader
        self.bank = bank
        self.anchor = ANCHOR
        self.hints = sorted(hints or [])
        self.learn_left = LEARN_TRIES
        self.records: list[dict] = []
        self.strips: list[tuple[int, np.ndarray, tuple[int, int]]] = []
        self.frames = self.passed = self.accepted = self.rejected = self.errors = 0
        self.usable_reads = 0       # das aceitas, as que entram na conta dos rounds (``usable``)
        self.error = ""
        self.seconds = 0.0
        self._last: tuple[float, list, list] | None = None    # (t, números, nicks) da última leitura aceita
        self._strip_at: dict[bool, float] = {}                # hora da última faixa guardada (aceita / recusada)

    def look(self, t: float, tile: np.ndarray, index: int = 0) -> dict | None:
        """A leitura do TAB neste quadro (também guardada), ou None se ele não está aberto."""
        if tile.shape[0] < MIN_TILE_H:
            return None
        t0 = time.perf_counter()
        try:
            self.frames += 1
            return self._look(t, tile, index)
        except Exception as exc:        # noqa: BLE001 (o TAB é só conferência: o kill feed segue)
            self.errors += 1
            self.error = f"{type(exc).__name__}: {exc}"
            return None
        finally:
            self.seconds += time.perf_counter() - t0

    def _look(self, t: float, tile: np.ndarray, index: int) -> dict | None:
        got = self._read(t, tile, self.anchor)
        if (not self.usable_reads and self.learn_left > 0 and self.reader is not None and self._hinted(t)
                and (got is None or not usable(got[0]))):
            # nenhuma leitura que dá para usar até aqui (nem esta: recusada, ou aceita com os nicks
            # ou a conta dos dois blocos errados, a geometria uma coluna ao lado) e a varredura leu
            # um placar por agora: o TAB pode estar em outro lugar (HUD de outro tamanho); o lugar
            # achado pelos rótulos só fica se a leitura dele der para usar
            self.learn_left -= 1
            last, self._last = self._last, None     # os nicks lidos no outro lugar não valem aqui
            anchor = find_anchor(self.reader, tile)
            other = self._read(t, tile, anchor) if anchor is not None else None
            if other is not None and usable(other[0]):
                self.anchor, got = anchor, other
            else:
                self._last = last
        if got is None:
            return None
        rec, strip, origin = got
        if rec["ok"]:
            self.accepted += 1
            self.usable_reads += usable(rec)
        else:
            self.rejected += 1
            if self.rejected > MAX_REJECTED:
                return None
        rec["tela"] = index
        self.records.append(rec)
        last = self._strip_at.get(rec["ok"])
        new_numbers = bool(rec.pop("_novo", False)) and rec["ok"]
        room = (len(self.strips) < MAX_STRIPS if rec["ok"]
                else sum(not self.records[i]["ok"] for i, _, _ in self.strips) < MAX_REJECTED_STRIPS)
        if room and (last is None or t - last > OPENING_GAP_S or new_numbers):
            self.strips.append((len(self.records) - 1, strip, origin))
        self._strip_at[rec["ok"]] = t
        return rec

    def _hinted(self, t: float) -> bool:
        return any(abs(t - h) <= LEARN_NEAR_S for h in self.hints)

    def _read(self, t: float, tile: np.ndarray, anchor: tuple) -> tuple[dict, np.ndarray, tuple[int, int]] | None:
        h, w = tile.shape[:2]
        g0 = nominal(h, w, anchor)
        if g0 is None or not quick(tile, g0):
            return None
        self.passed += 1
        g = refine(tile, g0)
        if min(g.strength) < MIN_STRENGTH:
            return None
        x0, y0, x1, y1 = strip_box(g0)
        strip = np.ascontiguousarray(channel_min(tile[max(0, y0):y1, max(0, x0):x1]))
        origin = (max(0, x0), max(0, y0))
        rows = read_numbers(strip, origin, g, self.bank)
        ok = accepted(rows)
        numbers = [(r[0], r[3]) for r in rows]
        nicks = [["", 0.0]] * (2 * ROWS)
        fresh = False
        if ok:
            same = self._last is not None and t - self._last[0] <= OPENING_GAP_S and numbers == self._last[1]
            if same:                # mesma abertura, mesmos números: os nicks já foram lidos
                nicks = self._last[2]
            else:
                nicks, fresh = self._nicks(tile, g), True
            self._last = (t, numbers, nicks)
        rec = {"t": round(float(t), 2), "tela": 0, "ok": ok, "forca": [round(float(s), 3) for s in g.strength],
               "geo": g.to_list(), "linhas": [list(n) + r for n, r in zip(nicks, rows)], "_novo": fresh}
        return rec, strip, origin

    def _nicks(self, tile: np.ndarray, g: Geometry) -> list[list]:
        """[nick lido, nota] das 10 linhas, pelo OCR do recorte de cada nick."""
        if self.reader is None:
            return [["", 0.0]] * (2 * ROWS)
        h, w = tile.shape[:2]
        up = max(1.0, 40.0 / g.rp)
        x0, x1 = int(round(g.x_anchor + NICK_DX[0] * g.b)), int(round(g.x_anchor + NICK_DX[1] * g.b))
        out = []
        for bk in (0, 1):
            for i in range(ROWS):
                cy = g.row_y(bk, i)
                c = tile[max(0, int(round(cy - 0.44 * g.rp))):min(h, int(round(cy + 0.44 * g.rp))), max(0, x0):min(w, x1)]
                if c.size == 0:
                    out.append(["", 0.0])
                    continue
                if up > 1.01:
                    c = cv2.resize(c, None, fx=up, fy=up, interpolation=cv2.INTER_CUBIC)
                text, score = self.reader.recognize(c)
                out.append([text.strip(), round(float(score), 2)])
        return out

    def to_dict(self) -> dict:
        """O que vai para ``leituras.json.gz`` (``kills.tab``). Cada leitura: ``t``, ``tela``,
        ``ok`` (os 20 números com nota boa), ``forca`` (do pente), ``geo`` (``Geometry.to_list``) e
        ``linhas`` (10: [nick, nota, eliminações, nota, hipóteses, mortes, nota, hipóteses])."""
        out = {"versao": 1, "ancora": [round(a, 4) for a in self.anchor], "quadros": self.frames,
               "triagem": self.passed, "aceitas": self.accepted, "recusadas": self.rejected,
               "segundos": round(self.seconds, 1), "leituras": self.records}
        if self.errors:
            out["erros"], out["erro"] = self.errors, self.error
        return out

    def strip_arrays(self) -> dict | None:
        """As faixas para o ``tab_faixas.npz``: ``faixas`` (n, h, w), a ``leitura`` de cada uma
        (índice em ``kills.tab.leituras``) e a ``origem`` (x, y) dela na tela. Só as do tamanho
        mais comum (a tela muda de tamanho só de passagem); None sem nenhuma."""
        if not self.strips:
            return None
        shapes = Counter(s.shape for _, s, _ in self.strips)
        shape = max(shapes, key=shapes.get)
        keep = [(i, s, o) for i, s, o in self.strips if s.shape == shape]
        return {"faixas": np.stack([s for _, s, _ in keep]).astype(np.uint8),
                "leitura": np.array([i for i, _, _ in keep], np.int32),
                "origem": np.array([o for _, _, o in keep], np.int32)}


def reread(strip: np.ndarray, origin, geo: list[float], bank: Digits | None = None) -> list[list]:
    """Os números de uma faixa do ``tab_faixas.npz`` lidos de novo (com outros moldes, por
    exemplo): ``geo`` é o da leitura dela em ``kills.tab.leituras``."""
    return read_numbers(strip, (int(origin[0]), int(origin[1])), Geometry.from_list(geo), bank)


# --- Do TAB ao round ----------------------------------------------------------------------------

@dataclass
class Shot:
    """Uma leitura aceita, com as 5 linhas de cima casadas com os 5 jogadores."""
    t: float
    ours: dict          # {jogador: (eliminações, mortes)}, acumulado no mapa
    theirs: tuple       # ((eliminações, mortes), ...) dos 5 adversários

    def key(self) -> tuple:
        return tuple(self.ours[w] for w in NAMES), self.theirs

    def sums(self) -> tuple[int, int, int, int]:
        """(eliminações nossas, mortes deles, mortes nossas, eliminações deles)"""
        return (sum(k for k, _ in self.ours.values()), sum(d for _, d in self.theirs),
                sum(d for _, d in self.ours.values()), sum(k for k, _ in self.theirs))


def match_player(text: str) -> tuple[str | None, float]:
    """(jogador do nosso time, semelhança) para o nick lido numa linha do TAB."""
    t = feedocr.canon(text)
    best: tuple[float, str | None] = (0.0, None)
    for name in NAMES:
        base = feedocr.BASES[name]
        r = SequenceMatcher(None, t[:len(base) + 2], base).ratio()
        hit = feedocr._find(t, base)
        if hit is not None:
            r = max(r, 1.0 - hit[2] / max(1, len(base)))
        if r > best[0]:
            best = (r, name)
    return (best[1], best[0]) if best[0] >= NICK_MIN else (None, best[0])


def players(nicks: list[str]) -> list[str | None]:
    """O jogador de cada uma das 5 linhas do nosso time: a melhor semelhança primeiro, cada jogador
    numa linha só; se sobra uma linha e um jogador, é ele."""
    out: list[str | None] = [None] * len(nicks)
    cand = sorted(((match_player(n), i) for i, n in enumerate(nicks)), key=lambda c: -c[0][1])
    for (name, _), i in cand:
        if name and name not in out:
            out[i] = name
    left = [n for n in NAMES if n not in out]
    free = [i for i, p in enumerate(out) if p is None]
    if len(left) == 1 and len(free) == 1:
        out[free[0]] = left[0]
    return out


def shots(tab: dict | None) -> list[Shot]:
    """As leituras aceitas que dão para usar: os 5 jogadores casados e o acumulado coerente entre
    os dois blocos (nossas eliminações não passam das mortes deles, nem as deles das nossas)."""
    out = []
    for rec in (tab or {}).get("leituras", []):
        rows = rec.get("linhas") or []
        if not rec.get("ok") or len(rows) != 2 * ROWS or not accepted([r[2:] for r in rows]):
            continue
        who = players([r[0] for r in rows[:ROWS]])
        if None in who:
            continue
        shot = Shot(float(rec["t"]), {w: (r[2], r[5]) for w, r in zip(who, rows[:ROWS])},
                    tuple((r[2], r[5]) for r in rows[ROWS:]))
        ok, td, od, tk = shot.sums()
        if ok <= td and tk <= od:
            out.append(shot)
    return sorted(out, key=lambda s: s.t)


def usable(rec: dict) -> bool:
    """A leitura entra na conta dos rounds (``shots``): aceita, os 5 nicks do nosso time casados e
    a conta dos dois blocos coerente. Geometria uma coluna ao lado lê números com nota boa, mas não
    passa daqui (medido nos 4 TABs de teste deslocados de 10 em 10 px)."""
    return bool(shots({"leituras": [rec]}))


def _snapshot(reads: list[Shot], lo: float, hi: float) -> Shot | None:
    """O retrato entre ``lo`` e ``hi``: a leitura mais adiantada (a maior soma dos números; entre o
    fim de um round e o começo do seguinte o TAB só sobe, e o número do último kill às vezes entra
    depois das primeiras leituras); no empate, a mais repetida, e depois a última."""
    inside = [s for s in reads if lo <= s.t <= hi]
    if not inside:
        return None
    votes = Counter(s.key() for s in inside)
    return max(inside, key=lambda s: (sum(s.sums()), votes[s.key()], s.t))


def _delta(prev: Shot | None, cur: Shot, between: list[Shot]) -> dict | None:
    """Kills e mortes do round = ``cur`` menos ``prev`` (None = começo do mapa, tudo zero), se a
    conta fecha por dentro; senão None. ``between``: as leituras do meio do round, que têm que
    ficar entre os dois retratos (número do TAB não diminui)."""
    base = prev.ours if prev is not None else {w: (0, 0) for w in NAMES}
    kills = {w: cur.ours[w][0] - base[w][0] for w in NAMES}
    deaths = {w: cur.ours[w][1] - base[w][1] for w in NAMES}
    if min(kills.values()) < 0 or sum(kills.values()) > ROUND_KILLS or not all(d in (0, 1) for d in deaths.values()):
        return None
    was = prev.sums() if prev is not None else (0, 0, 0, 0)
    d_ok, d_td, d_od, d_tk = (a - b for a, b in zip(cur.sums(), was))
    # do outro lado: no máximo 5 mortes e 5 eliminações no round, e as eliminações de um lado são
    # as mortes do outro (menos quem morreu sozinho)
    if not (0 <= d_td - d_ok <= SELF_DEATHS and d_td <= ROUND_KILLS and 0 <= d_od - d_tk <= SELF_DEATHS and d_tk >= 0):
        return None
    for s in between:
        if any(not (base[w][0] <= s.ours[w][0] <= cur.ours[w][0] and base[w][1] <= s.ours[w][1] <= cur.ours[w][1])
               for w in NAMES):
            return None
    return {"kills": kills, "died": [w for w in NAMES if deaths[w]], "mortes_deles": d_td}


def _delta_back(prev: Shot | None, cur: Shot, ev, after) -> dict | None:
    """Kills e mortes do round ``ev``, que acabou sem o TAB aberto, pelo retrato do fim do round seguinte (``after``):
    ``cur`` menos ``prev`` (None = começo do mapa) menos o que o feed leu em ``after`` (0.17.49). Só quando a conta de
    ``ev`` não fecha no feed e a de ``after`` fecha, e a dos dois rounds juntos também: as mortes de cada lado são as
    eliminações do outro (nenhuma morte sem kill). Medido nos rounds das 10 telas únicas de treino em que o retrato
    do seguinte existe (22/12): as mortes saem iguais às do feed em 126 de 126, e as kills em 107; nas outras 19 uma kill
    muda de dono (quem derrubou e quem finalizou), e isso ``_fix`` recusa."""
    ek, nk = getattr(ev, "kills", None), getattr(after, "kills", None)
    if ek is None or nk is None or not round_doubts(ev) or round_doubts(after):
        return None
    base = prev.ours if prev is not None else {w: (0, 0) for w in NAMES}
    kills = {w: cur.ours[w][0] - base[w][0] - nk.kills_of(w) for w in NAMES}
    deaths = {w: cur.ours[w][1] - base[w][1] - (w in nk.died) for w in NAMES}
    if min(kills.values()) < 0 or sum(kills.values()) > ROUND_KILLS or not all(d in (0, 1) for d in deaths.values()):
        return None
    d_ok, d_td, d_od, d_tk = (a - b for a, b in zip(cur.sums(), prev.sums() if prev is not None else (0, 0, 0, 0)))
    if d_ok != d_td or d_od != d_tk:
        return None
    return {"kills": kills, "died": [w for w in NAMES if deaths[w]], "mortes_deles": sum(kills.values()),
            "seguinte": True, "inicio": prev is None}


def round_deltas(maps, tab: dict | None) -> dict[int, dict]:
    """{id(round): {"kills": {jogador: n}, "died": [jogadores], "mortes_deles": n, "t": hora do
    retrato}} dos rounds com o retrato do fim dele e o do round anterior (ou que são o 1º round do
    mapa). O round sem o retrato do fim dele em que a conta do feed não fecha sai pelo do round
    seguinte (``_delta_back``)."""
    reads = shots(tab)
    if not reads:
        return {}
    banners = sorted(ev.t_start for m in maps for ev in list(m.rounds) + ended_rounds(m)
                     if not ev.placeholder)
    out: dict[int, dict] = {}
    for match in maps:
        prev_ev, prev_shot = None, None
        base, based = None, False       # o retrato de antes do round anterior; e se a conta dele começa ali (ou do zero)
        for n, ev in enumerate(match.rounds):
            shot, early = None, False
            if not ev.placeholder:
                nxt = next((b for b in banners if b > ev.t_start + 1e-6), None)
                hi = ev.t_start + QUIET_S if nxt is None else min(ev.t_start + QUIET_S, nxt - BEFORE_NEXT_S)
                shot = _snapshot(reads, ev.t_start + AFTER_BANNER_S, hi)
                if shot is None:
                    shot = _snapshot(reads, ev.t_start - EARLY_S, ev.t_start + AFTER_BANNER_S)
                    early = shot is not None
            first = n == 0 and ev.round_no == 1
            delta = None
            if shot is not None and (first or prev_shot is not None):
                lo = prev_ev.t_start + QUIET_S if prev_ev is not None else float("-inf")
                between = [s for s in reads if lo < s.t < ev.t_start + AFTER_BANNER_S
                           and (prev_ev is not None or s.t >= ev.t_start - QUIET_S)]
                delta = _delta(None if first else prev_shot, shot, between)
            if early and (delta is None or getattr(ev, "kills", None) is None
                          or round_doubts(ev, sum(delta["kills"].values()), 0)):
                # o de antes do banner pode não ter o último kill: só vale se a conta do round
                # fecha com ele (senão o kill que faltou iria para o round seguinte)
                shot, delta = None, None
            if delta is not None:
                delta["t"] = shot.t
                out[id(ev)] = delta
            if shot is not None and not early and based and prev_shot is None and not prev_ev.placeholder:
                back = _delta_back(base, shot, prev_ev, ev)
                if back is not None:
                    out[id(prev_ev)] = dict(back, t=shot.t)
            base, based = prev_shot, first or prev_shot is not None
            prev_ev, prev_shot = ev, shot
    return out


def _fix(ev, feed: dict, tab: dict) -> tuple[dict | None, str]:
    """(kills do round pelo TAB, "") se o TAB conserta a conta que não fecha no feed, senão (None,
    por que não). Conserta = a conta fecha com os números do TAB, que só completam o feed (nenhum
    jogador com menos kills que no feed) ou só tiram dele (nenhum com mais), e tiram só o que
    sobra. TAB que tira de um e põe em outro pode ser finalização (o feed mostra quem finalizou,
    o TAB quem derrubou): aí não dá para saber de quem é a kill que falta.

    A conta do TAB é feita sem as mortes deles sem kill nossa (``killfeed.unkilled_deaths``): com
    as 5 mortes deles no TAB, elas são 5 menos as eliminações que ele dá, e a conta sempre
    fecharia; e o TAB pode ter dado a quem derrubou a kill de um adversário finalizado pelo
    próprio time. Essas mortes só mudam o aviso (``killfeed.round_notes``)."""
    diff = {w: tab.get(w, 0) - feed.get(w, 0) for w in NAMES}
    if not any(diff.values()):
        return None, "o TAB dá os mesmos kills"
    total = sum(tab.values())
    if round_doubts(ev, total, 0):
        if not round_doubts(ev, total):
            return None, "a conta do TAB só fecha com morte deles sem kill nossa"
        return None, "a conta do TAB também não fecha"
    up, down = [w for w in NAMES if diff[w] > 0], [w for w in NAMES if diff[w] < 0]
    if up and down:
        return None, "o TAB põe kill em um jogador e tira de outro (pode ser finalização)"
    if down and round_doubts(ev, total + 1, 0) == []:
        return None, "o TAB tira mais kills do que sobram no feed"
    return {w: n for w, n in tab.items() if n}, ""


def apply(maps, tab: dict | None, start: float = 0.0) -> None:
    """Põe em cada round o que o TAB diz dele (``RoundKills.tab``) e, no round em que a conta do
    kill feed não fecha (``killfeed.round_doubts``), conserta os kills pelo TAB quando dá
    (``_fix``): ``RoundKills.kills`` passa a ser o do TAB e ``feed_kills`` guarda o que o feed leu.
    As mortes ficam as do feed (o TAB diferente só aparece na conferência, ``map_lines``): a conta
    que não fecha é a dos kills, e uma morte do round anterior que entrou no TAB depois do retrato
    dele cairia neste. Menos no 1º round do mapa consertado pelo TAB do 2º (``_delta_back``): ali a
    conta começa do zero, e as mortes que o feed não tem entram também (``RoundKills.tab_died``). E
    se a 1ª linha do feed já estava na tela no começo do vídeo (a gravação começou no meio do round:
    ``CUT_START_S``), o que faltava aconteceu antes dela, e o primeiro duelo não está no vídeo: fica
    sem nome, em vez de errado (JJ 11/12 STATS Border round 1). Round em que a conta do feed fecha
    fica como o feed leu, mesmo com o TAB diferente."""
    deltas = round_deltas(maps, tab)
    for match in maps:
        for ev in match.rounds:
            rk = getattr(ev, "kills", None)
            delta = deltas.get(id(ev))
            if rk is None or delta is None:
                continue
            rk.tab = {"kills": dict(delta["kills"]), "died": list(delta["died"]),
                      "mortes_deles": delta["mortes_deles"], "t": delta["t"]}
            rk.not_read = rk.not_read and any(delta["kills"].values())     # (o TAB também dá 0: ninguém matou)
            if not round_doubts(ev):
                continue
            fixed, why = _fix(ev, rk.kills, delta["kills"])
            if fixed is None:
                rk.tab["motivo"] = why
                continue
            rk.feed_kills, rk.kills, rk.not_read = dict(rk.kills), fixed, False
            if delta.get("seguinte") and delta["inicio"] and rk.died <= set(delta["died"]):
                rk.tab_died = [w for w in delta["died"] if w not in rk.died]
                rk.died |= set(rk.tab_died)
                rk.start_cut = ev.t_start - start < CUT_START_S


def kills_text(kills: dict, died=()) -> str:
    return ", ".join(f"{w} {kills.get(w, 0)}{' X' if w in died else ''}" for w in NAMES)


def fix_text(rk) -> str:
    """O que o TAB mudou no round ("" se nada): "Spiritz 2 (o feed leu 1)"."""
    if getattr(rk, "feed_kills", None) is None:
        return ""
    return "; ".join([f"{w} {rk.kills_of(w)} (o feed leu {rk.feed_kills.get(w, 0)})" for w in NAMES
                      if rk.kills_of(w) != rk.feed_kills.get(w, 0)]
                     + [f"{w} morreu (no feed não)" for w in getattr(rk, "tab_died", [])]
                     + (["o primeiro duelo foi antes do começo do vídeo"] if getattr(rk, "start_cut", False) else []))


def differences(rk) -> list[str]:
    """Onde o TAB do round é diferente do que ficou em ``rk`` ([] se igual ou sem TAB)."""
    tab = getattr(rk, "tab", None)
    if not tab:
        return []
    out = [f"{w} {tab['kills'].get(w, 0)} kill{'s' if tab['kills'].get(w, 0) != 1 else ''} (feed {rk.kills_of(w)})"
           for w in NAMES if tab["kills"].get(w, 0) != rk.kills_of(w)]
    out += [f"{w} morreu (no feed não)" for w in NAMES if w in tab["died"] and w not in rk.died]
    out += [f"{w} não morreu (no feed sim)" for w in NAMES if w not in tab["died"] and w in rk.died]
    return out


def note(ev) -> str:
    """O aviso do TAB para a coluna "Conferir kills": o que ele consertou no round, ou, no round
    em que a conta do feed não fecha e o TAB não consertou, o que ele mostra. "" no resto."""
    rk = getattr(ev, "kills", None)
    if rk is None or not getattr(rk, "tab", None):
        return ""
    fixed = fix_text(rk)
    if fixed:
        return f"kills pelo TAB: {fixed}"
    if round_doubts(ev):
        return f"TAB do round: {kills_text(rk.tab['kills'], rk.tab['died'])} ({rk.tab.get('motivo', 'não usado')})"
    return ""


def summary(maps, tab: dict | None) -> str:
    """Uma linha para o log: quantas leituras do TAB e quantos rounds ele conferiu e consertou."""
    tab = tab or {}
    checked = [ev for m in maps for ev in m.rounds if getattr(getattr(ev, "kills", None), "tab", None)]
    fixed = [ev for ev in checked if ev.kills.feed_kills is not None]
    text = (f"{tab.get('aceitas', 0)} leituras aceitas em {tab.get('quadros', 0)} quadros "
            f"({tab.get('segundos', 0.0):.0f} s); conferiu {len(checked)} rounds, consertou {len(fixed)}")
    if tab.get("erros"):
        text += f"; {tab['erros']} erro(s) na leitura do TAB ({tab.get('erro', '')})"
    return text


def map_lines(match) -> list[str]:
    """As linhas do resultado.txt com a conferência do mapa pelo TAB ([] sem TAB no mapa)."""
    rounds = [ev for ev in match.rounds if getattr(getattr(ev, "kills", None), "tab", None)]
    if not rounds:
        return []
    read = sum(getattr(ev, "kills", None) is not None for ev in match.rounds)
    lines = [f"Conferência pelo TAB (placar aberto pelo jogador) em {len(rounds)} de {read} rounds. O TAB dá a kill a "
             "quem derrubou e o kill feed a quem finalizou: diferença de 1 kill entre dois jogadores é normal, e "
             "vale o kill feed."]
    for ev in rounds:
        rk = ev.kills
        fixed = fix_text(rk)
        diff = differences(rk)
        if fixed:
            text = f"a conta do feed não fechava: kills pelo TAB: {fixed}"
        elif diff:
            text = "TAB diferente: " + "; ".join(diff) + (f" ({rk.tab['motivo']})" if rk.tab.get("motivo") else "")
        else:
            text = "igual ao kill feed"
        lines.append(f"  round {ev.round_no}: {text}")
    return lines
