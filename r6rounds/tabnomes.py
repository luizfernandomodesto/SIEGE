"""Os 5 nicks do adversário, letra por letra, a partir dos TABs da grade (``tabgrade.GridTabWatcher``).

Nenhuma lista de nomes entra aqui. O nick é DESENHADO com as letras do jogo (``assets/tab_letras.npz``), borrado e
amostrado nos mesmos pixels da tela, e comparado com a média de cada linha:

1. as linhas de cada tela são juntadas pelo jogador (a ordem do TAB muda com os pontos);
2. ``beam`` acha as grafias que melhor explicam todos os pixels, da esquerda para a direita;
3. ``tune`` acerta a posição e o borrão de cada tela com o que foi lido, e a leitura é refeita com todas as telas;
4. ``decide``: a sigla do time é a mesma nas 5 linhas (os custos se somam) e toda letra que tem outra explicação quase
   tão boa vira "?".

Unidades: px da tela de 1080 linhas a partir do centro do TAB (``tabgrade``).
"""

from __future__ import annotations

import heapq
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from itertools import permutations
from pathlib import Path

import cv2
import numpy as np

from . import tabgrade as G

LETTERS_FILE = Path(__file__).resolve().parent / "assets" / "tab_letras.npz"
U, PAD, GH = 2, 3, 60                       # pontos por unidade; folga do desenho da letra; linhas dele
SUB = 2                                     # posições da letra: 1/4 de unidade
XL, XR, VT = -321.1, -88.0, -15.5           # começo do desenho da 1ª letra, fim do nick, topo do desenho
NX = int((XR - XL) * U) + 1
WIDE = NX + 60                              # largura do desenho de um texto
UNKNOWN = "?"
# --- Regras do nick (as do cadastro do jogo, não uma lista): começa com letra, até 15 sinais, "." "-" "_" nunca juntos.
# Um segundo ponto é raro e um "L" borrado parece "I.": ele custa caro.
MAX_CHARS = 15
SIGNS = ".-_"
PRICE = 0.006                               # preço de cada letra, em fração da tinta da linha
SECOND_DOT = 0.04
ODD_I = 0.04                                # "I" no meio de minúscula: quase sempre é o "i" ou o "l" borrado ("AmbI")
BRANCH = 22                                 # letras tentadas depois de cada começo
WORK = 5000                                 # grafias abertas numa busca até apertar o corte
# O começo do nosso nick (com a sigla do dia o resto muda), como o TAB escreve: a régua de cada tela.
OURS = ("Atom.", "GMZ.", "Hotancold.", "Kason.", "SpiriTz.")
NEAR = 0.3
RULER_LIKE, RULER_GAP = 0.80, 0.10


class Letters:
    """O desenho e o avanço de cada letra."""

    def __init__(self, table: dict[str, tuple[np.ndarray, float]]):
        self.chars = sorted(table)
        self.adv = np.array([float(table[c][1]) for c in self.chars])
        self.width = max(table[c][0].shape[1] for c in self.chars) + 2
        self.g = np.stack([np.pad(table[c][0], ((0, 0), (0, self.width - table[c][0].shape[1])))
                           for c in self.chars]).astype(np.float32)
        self.index = {c: i for i, c in enumerate(self.chars)}
        self.letter = np.array([c.isalpha() for c in self.chars])
        self.sign = np.array([c in SIGNS for c in self.chars])
        self._banks: dict = {}

    @classmethod
    def load(cls, path: Path = LETTERS_FILE) -> "Letters":
        with np.load(path) as z:
            chars, adv, edge = str(z["letras"]), z["avanco"], z["fim"]
            sheet, at = z["desenho"].astype(np.float32) / 180.0, 0
            table = {}
            for c, a, w in zip(chars, adv, edge):
                table[c] = (sheet[:, at:at + int(w)], float(a))
                at += int(w)
        return cls(table)

    def save(self, path: Path) -> None:
        ink = [max(2, int(np.flatnonzero(g.max(0) > 0.004).max(initial=1)) + 1) for g in self.g]
        np.savez_compressed(path, letras=np.array("".join(self.chars)), avanco=self.adv.astype(np.float32),
                            fim=np.array(ink, np.int16),
                            desenho=np.clip(np.hstack([g[:, :w] for g, w in zip(self.g, ink)]) * 180, 0,
                                            255).round().astype(np.uint8))

    def bank(self, bx: float, by: float) -> np.ndarray:
        """As letras já borradas, com as linhas duas a duas: [posição (1/4 un.), letra, linha, coluna]."""
        key = (round(bx, 2), round(by, 2))
        if key not in self._banks:
            if len(self._banks) > 60:
                self._banks.clear()
            out = []
            for q in range(SUB):
                m = np.float32([[1, 0, q / SUB], [0, 1, 0]])
                full = np.stack([_blur(cv2.warpAffine(g, m, (self.width, GH)), key) for g in self.g])
                out.append(0.5 * (full[:, 0::2] + full[:, 1::2]))
            self._banks[key] = np.stack(out)
        return self._banks[key]

    def draw(self, text: str) -> tuple[np.ndarray, float]:
        """(desenho do texto, comprimento em unidades)."""
        im, x, w = np.zeros((GH, WIDE), np.float32), 0.0, self.width
        for c in text:
            i = self.index[c]
            at = int(x * U)
            f = x * U - at
            if at + w < WIDE:
                im[:, at:at + w] += (1 - f) * self.g[i]
                im[:, at + 1:at + 1 + w] += f * self.g[i]
            x += self.adv[i]
        return im, x

    def length(self, text: str) -> float:
        return float(sum(self.adv[self.index[c]] for c in text))


def _blur(im: np.ndarray, b) -> np.ndarray:
    return cv2.GaussianBlur(im, (0, 0), sigmaX=max(0.05, b[0] * U), sigmaY=max(0.05, b[1] * U),
                            borderType=cv2.BORDER_CONSTANT)


@dataclass
class Place:
    """A posição do texto numa tela: começo (dx), altura da 1ª linha (dy), quanto ela muda por linha, borrão."""
    dx: float = 0.0
    dy: float = 0.0
    slope: float = 0.0
    blur: tuple[float, float] = (0.6, 0.6)
    near: float | None = None           # o começo que as NOSSAS linhas dão (``ruler``): o deles não sai de perto

    def far(self, dx: float) -> bool:
        return abs(dx) > 2.5 or (self.near is not None and abs(dx - self.near) > NEAR)


@dataclass
class Line:
    """A média de uma linha do TAB (um jogador) numa tela, nos pixels da tela."""
    raw: np.ndarray
    u: np.ndarray           # posição de cada coluna e de cada linha
    v: np.ndarray
    group: int
    row: int
    n: float
    e: float = 0.0          # acerto fino da altura desta linha
    y: np.ndarray | None = None     # 0 = fundo, 1 = letra
    w: float = 1.0          # peso (1 / erro²)

    def first(self) -> None:
        r = self.raw
        low = np.median(r[:, self.u > -200])
        high = np.percentile(r[:, (self.u > -318) & (self.u < -268)], 96)
        self.y = (r - low) / max(high - low, 4.0) / 0.85
        self.w = 1.0 / (0.02 + 0.04 / self.n)

    def at(self, g: Place) -> tuple[float, float]:
        return g.dx, g.dy + g.slope * self.row + self.e


def _sampler(at: np.ndarray, zero: float, n: int, blur: float) -> np.ndarray:
    """Quanto cada um dos ``n`` pontos do desenho (que começa em ``zero``) pesa em cada pixel (posições ``at``)."""
    s = (max(0.05, blur) ** 2 + 0.04) ** 0.5             # (0,2 un.: a interpolação entre os pontos)
    d = (np.arange(-6, n + 6) + 0.5) / U + zero - at[:, None]
    w = np.exp(-0.5 * (d / s) ** 2)
    return (w / np.maximum(w.sum(1, keepdims=True), 1e-9))[:, 6:-6].astype(np.float32)


def predict(line: Line, g: Place, im: np.ndarray) -> np.ndarray:
    """O valor de cada pixel da linha se o texto fosse o desenho ``im``."""
    dx, dy = line.at(g)
    return _sampler(line.v - dy, VT, GH, g.blur[1]) @ im @ _sampler(line.u - dx, XL, im.shape[1], g.blur[0]).T


def _span(line: Line, x: float) -> np.ndarray:
    return (line.u > XL - 2) & (line.u < XL + PAD + x)


# --- As linhas de cada jogador ------------------------------------------------------------------

def canon(crop, i: int, half: float = 13.0) -> np.ndarray:
    """A linha ``i`` num tamanho só (2 pontos por unidade), para comparar aberturas."""
    s, r = crop.spot, crop.spot.s / U
    w, h = int((G.NICK_X[1] - G.NICK_X[0]) * U), int(2 * half * U)
    m = np.float32([[r, 0, s.x(G.NICK_X[0]) + 0.5 * r - 0.5], [0, r, s.y(G.ROWS_Y[i] - half) + 0.5 * r - 0.5]])
    im = cv2.warpAffine(crop.nicks.astype(np.float32), m, (w, h), flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP,
                        borderMode=cv2.BORDER_REPLICATE)
    low, high = np.percentile(im, 30), np.percentile(im, 99.3)
    return np.clip((im - low) / max(high - low, 8), -0.2, 1.3).astype(np.float32)


def _like(a: np.ndarray, b: np.ndarray) -> float:
    r = cv2.matchTemplate(a[:, :403], b[2:-2, 3:400], cv2.TM_CCOEFF_NORMED)
    return float(r.max())


def _best_order(m: np.ndarray) -> tuple[tuple[int, ...], float]:
    """(coluna de cada linha, folga para a segunda melhor ordem) da matriz de semelhança."""
    got = sorted(((sum(m[i, j] for i, j in enumerate(p)), p) for p in permutations(range(m.shape[1]), m.shape[0])),
                 reverse=True)
    return got[0][1], got[0][0] - (got[1][0] if len(got) > 1 else -1.0)


def groups(crops: list) -> list[list[int]]:
    """As aberturas da mesma tela com o TAB no mesmo lugar (os mesmos pixels para as mesmas letras)."""
    out: list[list[int]] = []
    for i in sorted(range(len(crops)), key=lambda i: -crops[i].n):
        c = crops[i]
        for ids in out:
            d = crops[ids[0]]
            if (d.tile == c.tile and abs(d.source.s / c.source.s - 1) < 0.008 and abs(d.source.cx - c.source.cx) < 1.2
                    and abs(d.source.cy - c.source.cy) < 1.2):
                ids.append(i)
                break
        else:
            out.append([i])
    return out


SAME_PLAYER = 0.86                          # linha x média do jogador na mesma tela: igual 0,89+, outro até 0,87
NOBODY = -1


def order_rows(crops: list, ids: list[int], top: int = G.ROWS) -> dict[int, tuple[int, ...]]:
    """{abertura: jogador de cada linha} dentro de uma tela, pela imagem das linhas. Linha que não parece com ninguém
    (quem entrou no lugar de outro noutro mapa) é um jogador novo se aparece 2 vezes; senão ``NOBODY``. ``top``: a 1ª
    das 5 linhas (0 = as nossas)."""
    rows = {i: [canon(crops[i], r) for r in range(top, top + G.ROWS)] for i in ids}
    ref = list(rows[ids[0]])
    order: dict[int, tuple[int, ...]] = {}
    for turn in range(5):
        lost = []
        for i in ids:
            m = np.array([[_like(a, b) for b in ref] for a in rows[i]])
            best, _ = _best_order(m)
            order[i] = tuple(p if turn == 0 or m[r, p] >= SAME_PLAYER else NOBODY for r, p in enumerate(best))
            lost += [(i, r) for r, p in enumerate(order[i]) if p == NOBODY]
        if turn in (1, 2) and len(ref) < 7:          # quem ficou de fora duas vezes é outro jogador
            for i, r in lost:
                twin = [k for k in lost if k[0] != i and _like(rows[k[0]][k[1]], rows[i][r]) >= SAME_PLAYER]
                if twin:
                    ref.append(rows[i][r])
                    break
        total = [np.zeros_like(ref[0]) for _ in ref]
        weight = [0.0] * len(ref)
        for i in ids:
            for r, p in enumerate(order[i]):
                if p != NOBODY:
                    w = min(crops[i].n, 8) ** 0.5
                    total[p] += w * rows[i][r]
                    weight[p] += w
        ref = [(a / w).astype(np.float32) if w else b for a, w, b in zip(total, weight, ref)]
    return order


def lines_of(crops: list, ids: list[int], order: dict, group: int, top: int = G.ROWS) -> dict[int, list[Line]]:
    """{jogador: linhas} de uma tela: média das aberturas em que ele estava na mesma linha."""
    src = [crops[i].source for i in ids]
    w = [crops[i].n for i in ids]
    whole = all(abs(crops[i].spot.s / crops[i].source.s - 1) < 1e-6 for i in ids)
    use = src if whole else [crops[i].spot for i in ids]
    s = float(np.average([q.s for q in use], weights=w))
    cx, cy = float(np.median([q.cx for q in use])), float(np.median([q.cy for q in use]))
    got: dict = {}
    for i in ids:
        c = crops[i]
        x0 = round(c.source.cx - c.spot.cx) if whole else 0
        y0 = round(c.source.cy - c.spot.cy) if whole else 0
        im = c.nicks.astype(np.float32)
        for r, p in enumerate(order[i]):
            if p == NOBODY:
                continue
            yc = cy + G.ROWS_Y[top + r] * s
            high, h = int(np.floor(yc - 15 * s)), int(np.ceil(30 * s)) + 1
            a = max(0, high - y0)
            part = im[a:a + h]
            if part.shape[0] < 0.7 * h:
                continue
            key = (p, r, x0, a + y0, part.shape)
            old = got.get(key)
            got[key] = (part * c.n, c.n, yc) if old is None else (old[0] + part * c.n, old[1] + c.n, yc)
    out = defaultdict(list)
    for (p, r, x0, high, shape), (im, n, yc) in got.items():
        u = (np.arange(shape[1]) + x0 + 0.5 - cx) / s
        keep = (u > -326) & (u < -92)
        line = Line((im / n)[:, keep], u[keep], (np.arange(shape[0]) + high + 0.5 - yc) / s, group, r, float(n))
        line.first()
        out[p].append(line)
    return dict(out)


# --- Leitura ------------------------------------------------------------------------------------

def start(A: Letters, lines: list[Line]) -> Place:
    """A altura do texto numa tela, pelo perfil da tinta, sem saber o que está escrito."""
    prof = np.stack([g.sum(1) for c, g in zip(A.chars, A.g) if c not in "._-"]).mean(0)
    prof = _blur(np.repeat(prof[:, None], 3, 1).astype(np.float32), (0.01, 0.6))[:, 1]
    data = []
    for o in lines:
        cols, rows = (o.u > -318) & (o.u < -265), (o.v > -14) & (o.v < 14)
        data.append((o, o.raw[:, cols].mean(1)[rows], o.v[rows]))
    best = None
    for slope in (0.0, -0.3, 0.3, -0.15, 0.15):
        for dy in np.arange(-2.4, 2.41, 0.2):
            s = -(0.02 * abs(dy) + 0.05 * abs(slope)) * len(data)
            for o, q, v in data:
                m = np.interp((v - VT - dy - slope * o.row) * U - 0.5, np.arange(GH), prof)
                s += G._ncc(q, m) * min(o.n, 10) ** 0.5
            if best is None or s > best[0]:
                best = (s, dy, slope)
    return Place(0.0, float(best[1]), float(best[2]))


def _splat(lines: list[Line], place: dict[int, Place]) -> dict:
    """{borrão: (soma de y*w, soma de w)} na rede de 0,5 unidade."""
    out: dict = {}
    for o in lines:
        g = place[o.group]
        dx, dy = o.at(g)
        gx, gy = np.meshgrid((o.u - XL - dx) * U - 0.5, (o.v - VT - dy) * U - 0.5)
        ok = (gx >= 0) & (gx < NX - 1) & (gy >= 0) & (gy < GH - 1)
        x, y, v = gx[ok], gy[ok], o.y[ok] * o.w
        key = (round(g.blur[0], 2), round(g.blur[1], 2))
        z, m = out.setdefault(key, (np.zeros((GH + 1) * (NX + 1)), np.zeros((GH + 1) * (NX + 1))))
        xi, yi = x.astype(int), y.astype(int)
        fx, fy = x - xi, y - yi
        for a in (0, 1):
            for b in (0, 1):
                w = (fx if a else 1 - fx) * (fy if b else 1 - fy)
                at = (yi + b) * (NX + 1) + xi + a
                z += np.bincount(at, w * v, len(z))
                m += np.bincount(at, w * o.w, len(m))
    return {k: tuple(a.reshape(GH + 1, NX + 1)[:GH, :NX].astype(np.float32) for a in zm) for k, zm in out.items()}


def _tax(text: str, ink: float) -> float:
    """O preço de uma grafia: cada letra, cada ponto além do primeiro e cada "I" junto de letra minúscula."""
    odd = sum(c == "I" and (text[max(0, i - 1):i].islower() or text[i + 1:i + 2].islower()) for i, c in enumerate(text))
    return ink * (PRICE * len(text) + SECOND_DOT * max(0, text.count(".") - 1) + ODD_I * odd)


def beam(A: Letters, lines: list[Line], place: dict[int, Place], keep: int = 10, top: int = 40, cut: float = 0.05
         ) -> tuple[list[tuple[float, str]], float]:
    """As melhores grafias: ([(custo, texto)], tinta). O custo é o erro ao quadrado (com peso) menos o de um texto
    vazio, mais o preço da grafia."""
    zm = {k: (z[0::2] + z[1::2], m[0::2] + m[1::2]) for k, (z, m) in _splat(lines, place).items()}
    high = GH // 2
    n, w, keys = len(A.chars), A.width, list(zm)
    banks = {k: A.bank(*k) for k in keys}
    zp = {k: np.pad(zm[k][0], ((0, 0), (0, w + 8))) for k in keys}
    mp = {k: np.pad(zm[k][1], ((0, 0), (0, w + 8))) for k in keys}
    flat = {k: banks[k].reshape(SUB, n, -1) for k in keys}
    alone = np.zeros((SUB, n, NX + 1), np.float32)          # custo de cada letra sozinha em cada posição
    for k in keys:
        zw, mw = (np.lib.stride_tricks.sliding_window_view(a, w, axis=1)[:, :NX + 1].transpose(1, 0, 2)
                  .reshape(NX + 1, -1) for a in (zp[k], mp[k]))
        for q in range(SUB):
            alone[q] += ((flat[k][q] ** 2) @ mw.T) - 2 * (flat[k][q] @ zw.T)
    ink = sum(np.pad(zm[k][0] ** 2 / np.maximum(zm[k][1], 1e-3), ((0, 0), (0, 1))).sum(0) for k in keys)
    ink = np.concatenate([[0], np.cumsum(ink)])              # tinta deixada sem explicar até cada x
    full = float(ink[-1])
    slack = cut * full
    lead = np.full(NX * SUB + 400, 1e9)
    lead[0] = 0.0
    left = ink[np.minimum(np.arange(len(lead)) // SUB + PAD * U - 1, NX)]
    ahead = np.round(A.adv * U * SUB).astype(int)
    fee, dot = PRICE * full, A.index["."]
    todo = defaultdict(list, {0: [(0.0, (), None)]})
    done, xs, seen, work = [], [0], {0}, 0
    while xs:
        xq = heapq.heappop(xs)
        here = sorted(todo.pop(xq), key=lambda h: h[0])
        limit = lead[xq:].min() + slack - left[xq]
        live, last = [], Counter()
        for h in here:
            if h[0] > limit or len(live) >= keep:
                break
            c = h[1][-1] if h[1] else -1
            if last[c] < 4:
                last[c] += 1
                live.append(h)
        xi, q = divmod(xq, SUB)
        done += [(h[0], h[1]) for h in live if h[1]]
        work += len(live)
        if work > WORK:                                      # imagem ruim: tudo explica tudo, só as melhores seguem
            slack, work = 0.6 * slack, WORK // 2
        if xi >= NX - 20 or not live:
            continue
        canvas = []                                          # o que cada grafia já desenhou daqui para a frente
        for h in live:
            if h[2] is None:
                canvas.append({k: np.zeros((high, w), np.float32) for k in keys})
            else:
                old, q0, c0, by = h[2]
                now = {}
                for k in keys:
                    now[k] = np.zeros((high, w), np.float32)
                    if by < w:
                        now[k][:, :w - by] = (old[k] + banks[k][q0, c0])[:, by:]
                canvas.append(now)
        d = np.repeat(alone[q][:, xi][None], len(live), 0)
        for k in keys:
            mw = mp[k][:, xi:xi + w]
            d = d + 2 * np.stack([(c[k] * mw).ravel() for c in canvas]) @ flat[k][q].T
        nx = xq + ahead
        reach = np.minimum.accumulate(lead[::-1])[::-1][nx] + slack - left[nx]
        for a, h in enumerate(live):
            text = "".join(A.chars[i] for i in h[1])
            cost = d[a] + h[0] + fee
            if not text:
                cost = np.where(A.letter, cost, 1e9)
            elif len(text) >= MAX_CHARS:
                continue
            else:
                if text[-1] in SIGNS:
                    cost = np.where(A.sign, 1e9, cost)
                if "." in text:
                    cost[dot] += SECOND_DOT * full
            good = np.flatnonzero((cost <= h[0] + 40 + 0.05 * full) & (cost <= reach))
            if len(good) > BRANCH:
                good = good[np.argpartition((cost + left[nx])[good], BRANCH)[:BRANCH]]
            for c in good:
                to = int(nx[c])
                v = float(cost[c])
                lead[to] = min(lead[to], v + left[to])
                if to not in seen:
                    seen.add(to)
                    heapq.heappush(xs, to)
                todo[to].append((v, h[1] + (int(c),), (canvas[a], q, int(c), to // SUB - xi)))
    best: dict[str, float] = {}
    for v, t in done:
        t = "".join(A.chars[i] for i in t)
        best[t] = min(v, best.get(t, 1e18))
    return sorted((v, t) for t, v in best.items() if t[-1] not in SIGNS)[:top], full


FINE = (0.0, -0.25, 0.25, -0.5, 0.5)       # acerto fino da altura de cada linha (ela cai noutra fração de pixel)
FINE_PRICE = 0.02                           # quanto cada passo dele custa, em fração do erro da linha


def measure(A: Letters, lines: list[Line], place: dict[int, Place], texts: list[str], length: float,
            free: bool = False) -> np.ndarray:
    """[texto, linha, (custo, ganho, fundo, erro médio, semelhança, altura fina)]: cada texto em cada linha, com ganho e
    fundo livres, até ``length``; ``free``: a altura fina de cada linha também é a melhor para cada texto."""
    out = np.zeros((len(texts), len(lines), 6))
    wide = min(WIDE, int((PAD + length + 16) * U))
    across: dict = {}
    data = []
    for o in lines:
        g = place[o.group]
        cols, rows = _span(o, length), (o.v > -13) & (o.v < 13.5)
        key = (o.group, float(o.u[0]), len(o.u))
        if key not in across:
            across[key] = _sampler(o.u[cols] - g.dx, XL, wide, g.blur[0]).T
        steps = FINE if free else (o.e,)
        down = np.stack([_sampler(o.v[rows] - (g.dy + g.slope * o.row + e), VT, GH, g.blur[1]) for e in steps])
        y = o.y[np.ix_(rows, cols)].astype(np.float32)
        data.append((o, across[key], down, np.array(steps), y - y.mean(), float(y.mean())))
    for lo in range(0, len(texts), 48):
        ims = np.stack([A.draw(t)[0][:, :wide] for t in texts[lo:lo + 48]])
        n = len(ims)
        for j, (o, bx, by, steps, y, mean) in enumerate(data):
            half = ims @ bx                                                     # (texto, linha do desenho, coluna)
            m = np.einsum("erg,tgc->terc", by, half, optimize=True).reshape(n, len(steps), -1)
            avg = m.mean(2, keepdims=True)
            m = m - avg
            mm, my, yy = (m * m).sum(2), m @ y.ravel(), float((y * y).sum())
            a = np.clip(my / (mm + 1e-9), 0.5, 1.6)
            rest = np.maximum(yy - 2 * a * my + a * a * mm, 0.0)
            cost = o.w * rest / a ** 2 * (1 + FINE_PRICE * np.abs(steps) / 0.25)
            k = cost.argmin(1)
            i = np.arange(n)
            out[lo:lo + n, j] = np.stack([cost[i, k], a[i, k], mean - a[i, k] * avg[i, k, 0],
                                          rest[i, k] / y.size / a[i, k] ** 2,
                                          my[i, k] / np.sqrt(mm[i, k] * yy + 1e-9), steps[k]], 1)
    return out


def costs(A: Letters, lines: list[Line], place: dict[int, Place], texts: list[str], ink: float, length: float = 0.0,
          free: bool = False) -> dict[str, float]:
    """{texto: custo} com o ganho e o fundo de cada linha livres, todos medidos até o mesmo ponto."""
    length = length or max(A.length(t) for t in texts) + 10
    got = measure(A, lines, place, texts, length, free)[:, :, 0].sum(1)
    return {t: float(v) + _tax(t, ink) for t, v in zip(texts, got)}


def read(A: Letters, lines: list[Line], place: dict[int, Place], iters: int = 2, top: int = 40
         ) -> tuple[list[tuple[float, str]], float]:
    """As melhores grafias de um jogador (e a tinta), com o ganho e o fundo de cada linha acertados pela leitura
    anterior."""
    for o in lines:
        o.first()
    got, ink = [], 0.0
    for _ in range(iters):
        got, ink = beam(A, lines, place, top=top)
        if not got:
            return [], ink
        _level(A, lines, place, got[0][1])
    length = max(A.length(t) for _, t in got[:12]) + 10
    return sorted((v, t) for t, v in costs(A, lines, place, [t for _, t in got], ink, length).items()), ink


def _level(A, lines, place, text) -> None:
    for o, (_, a, b, err, _, _) in zip(lines, measure(A, lines, place, [text], A.length(text) + 10)[0]):
        o.y = (o.y - b) / a
        o.w = 1.0 / (err + 0.004)


def tune(A: Letters, players: dict[int, list[Line]], group: int, texts: dict[int, str], old: Place, rounds: int = 6,
         tail: float = 8.0) -> tuple[Place, float]:
    """A posição e o borrão de uma tela que melhor explicam os textos já lidos nela. ``tail``: até onde olhar depois do
    fim do texto."""
    data = []
    for p, lines in players.items():
        if texts.get(p):
            im, x = A.draw(texts[p])
            data += [(o, im, _span(o, x + tail)) for o in lines if o.group == group]
    if not data:
        return old, 0.0
    data.sort(key=lambda d: -d[0].n)
    data = data[:12]
    weight = [min(o.n, 10) ** 0.5 for o, _, _ in data]

    def note(g: Place) -> float:
        across: dict = {}
        s = 0.0
        for (o, im, cols), w in zip(data, weight):
            key = (float(o.u[0]), len(o.u))
            if key not in across:
                across[key] = _sampler(o.u - g.dx, XL, WIDE, g.blur[0]).T
            m = _sampler(o.v - (g.dy + g.slope * o.row + o.e), VT, GH, g.blur[1]) @ (im @ across[key][:, cols])
            s += w * G._ncc(o.y[:, cols], m)
        return s / sum(weight) - 0.0005 * (abs(g.dy) + abs(g.dx)) - 0.002 * abs(g.slope)

    many = len({o.row for o, _, _ in data}) >= 3
    best, step = note(old), 0.4
    g = old
    for turn in range(rounds):
        for d in ("dx", "dy", "slope", "bx", "by"):
            if d == "slope" and not many:
                continue
            for sign in (1, -1):
                v = sign * step * (0.5 if d == "slope" else 1.0)
                blur = (max(0.05, g.blur[0] + (v if d == "bx" else 0)), max(0.05, g.blur[1] + (v if d == "by" else 0)))
                h = Place(g.dx + (v if d == "dx" else 0), g.dy + (v if d == "dy" else 0),
                          g.slope + (v if d == "slope" else 0), blur, g.near)
                if g.far(h.dx) or abs(h.dy) > 3 or abs(h.slope) > 0.6 or max(blur) > 2.6:
                    continue
                s = note(h)
                if s > best:
                    best, g = s, h
        if turn % 2:
            step /= 2
    for o, im, cols in data:                                 # cada linha cai numa fração de pixel diferente
        notes = []
        for e in FINE:
            o.e = e
            notes.append((G._ncc(o.y[:, cols], predict(o, g, im)[:, cols]) - 0.004 * abs(e), e))
        o.e = max(notes)[1]
    return g, best


def ruler(A: Letters, crops: list, ids: list[int]) -> tuple[float, tuple[float, float], float] | None:
    """(começo do texto, borrão, semelhança) de uma tela, medidos nas NOSSAS 5 linhas, que se sabe o que dizem
    (``OURS``, sem a sigla). Sem isto, um começo 0,3 px ao lado no TAB do adversário vira outra letra com folga (M80
    8/27: "rifuzr" por "dfuzr"). None se elas não parecem com os nossos nicks."""
    lines = lines_of(crops, ids, order_rows(crops, ids, 0), 0, 0)
    if len(lines) < 3:
        return None
    drawn = [A.draw(t) for t in OURS]
    spot, mine, best = start(A, [o for ls in lines.values() for o in ls]), sorted(lines), None
    for dx in (0.0, -1.0, 1.0):
        g, link = Place(dx, spot.dy, spot.slope), {}
        for _ in range(2):
            m = np.zeros((len(OURS), max(len(OURS), len(mine))))
            for b, i in enumerate(mine):
                for a, (im, x) in enumerate(drawn):
                    m[a, b] = np.mean([G._ncc(o.y[:, _span(o, x - 1)], predict(o, g, im)[:, _span(o, x - 1)])
                                       for o in lines[i]])
            who, gap = _best_order(m)
            link = {mine[b]: a for a, b in enumerate(who) if b < len(mine)}
            g, note = tune(A, lines, 0, {i: OURS[a] for i, a in link.items()}, g, 5, -1.0)
        if best is None or note > best[0]:
            best = (note, gap, g)
    note, gap, g = best
    return (g.dx, g.blur, note) if note >= RULER_LIKE and gap >= RULER_GAP else None


def begin(A: Letters, lines: list[Line], known: tuple | None) -> Place:
    """De onde a busca parte numa tela: a altura pelo perfil (``start``) e, se há régua, o começo e o borrão dela."""
    g = start(A, lines)
    if known is not None:
        g.dx, g.blur, _ = known
        g.near = g.dx
    return g


def fit_group(A: Letters, lines: dict[int, list[Line]], group: int, texts: dict[int, str], known: tuple | None = None
              ) -> tuple[Place, dict[int, int], float]:
    """(posição, {jogador da tela: jogador do texto}, folga) de uma tela nova, com os textos lidos noutra."""
    every = [o for ls in lines.values() for o in ls]
    g = begin(A, every, known)
    mine, names = sorted(lines), sorted(texts)
    drawn = {j: A.draw(texts[j]) for j in names}
    link, gap = {}, 0.0
    for _ in range(3):
        m = np.zeros((len(mine), len(names)))
        for a, i in enumerate(mine):
            w = [min(o.n, 10) ** 0.5 for o in lines[i]]
            for b, j in enumerate(names):
                m[a, b] = sum(q * G._ncc(o.y, predict(o, g, drawn[j][0])) for q, o in zip(w, lines[i])) / sum(w)
        if len(mine) <= len(names):
            p, gap = _best_order(m)
            new = {i: names[p[a]] for a, i in enumerate(mine)}
        else:                                       # (mais jogadores que nomes: quem sobra fica de fora)
            p, gap = _best_order(m.T)
            new = {mine[a]: names[b] for b, a in enumerate(p)}
        if new == link:
            break
        link = new
        g, _ = tune(A, lines, group, {i: texts[j] for i, j in link.items()}, g, 4)
    return g, link, gap


# --- Decisão ------------------------------------------------------------------------------------

@dataclass
class Nick:
    """O que o TAB diz de um jogador do adversário."""
    text: str                               # a grafia, com "?" em cada letra em dúvida
    raw: str                                # a melhor grafia, sem "?"
    gap: float                              # quanto a 2ª grafia (com outra letra) é pior, em fração do erro
    like: float                             # semelhança da imagem com a grafia (0 a 1)
    openings: int                           # aberturas do TAB em que a linha dele entrou
    rivals: list = field(default_factory=list)      # [(grafia, folga)] das outras explicações
    player: int = 0

    @property
    def sure(self) -> bool:
        return bool(self.text) and UNKNOWN not in self.text

    @property
    def name(self) -> str:
        """O que se pode mostrar: o nick inteiro ou "?". ``text`` (só algumas letras certas) é pista, não nome."""
        return self.text if self.sure else UNKNOWN


DOUBT = 0.10                                # folga mínima (fração do erro que sobra) para uma letra ser certa
# Letras que neste tamanho são o mesmo desenho, só a largura muda (0,4 a 0,9 un.): "AmbI" ganhou de "Ambi" por 0,38
TWINS, TWIN_DOUBT = str.maketrans("lIOQD", "ii000"), 0.6
SKETCHED, SKETCH_DOUBT = frozenset("367QYq_-"), 0.3      # letras ainda desenhadas só com a fonte livre (sem amostra do jogo)
TAG_DOUBT = 0.3                             # a sigla: folga somada de todas as linhas do time (medido: a certa nunca perdeu)
OWN_TAG = 0.15                              # quem usa outra sigla (ou "c9" no lugar de "C9") precisa provar mais
LIKE_MIN = 0.88                             # a imagem parece menos que isso com a melhor grafia: nada é certo, o nick é "?"
RIVALS = 12
ORDER_MIN = 0.05                            # folga mínima da ordem das linhas para ``order_link`` valer


def split(text: str) -> tuple[str, str]:
    """("Kyno", "DZ") de "Kyno.DZ"; a sigla vem depois do último ponto."""
    body, dot, tag = text.rpartition(".")
    return (body, tag) if dot and body and 1 <= len(tag) <= 6 else (text, "")


def _least(best: str, other: str, usual: float) -> float:
    """A folga que ``best`` precisa ter sobre ``other`` para valer."""
    if best.translate(TWINS) == other.translate(TWINS):
        return TWIN_DOUBT
    return max(usual, SKETCH_DOUBT) if (set(best) ^ set(other)) & SKETCHED else usual


def doubtful(best: str, other: str) -> set[int]:
    """As letras de ``best`` que não estão em ``other`` (as duas grafias alinhadas)."""
    n, m = len(best), len(other)
    d = np.zeros((n + 1, m + 1), int)
    d[:, 0], d[0, :] = np.arange(n + 1), np.arange(m + 1)
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            d[i, j] = min(d[i - 1, j] + 1, d[i, j - 1] + 1, d[i - 1, j - 1] + (best[i - 1] != other[j - 1]))
    out, i, j = set(), n, m
    while i or j:
        if i and j and d[i, j] == d[i - 1, j - 1] + (best[i - 1] != other[j - 1]):
            i, j = i - 1, j - 1
            if best[i] != other[j]:
                out.add(i)
        elif i and d[i, j] == d[i - 1, j] + 1:
            i -= 1
            out.add(i)
        else:                                    # a outra tem uma letra a mais: a vizinha fica em dúvida
            j -= 1
            out.add(min(i, n - 1))
    return out


def _variants(A: Letters, text: str, lock: int) -> list[str]:
    """O texto com uma letra trocada por outra de largura parecida (as ``lock`` últimas ficam)."""
    out = []
    for i, c in enumerate(text[:len(text) - lock]):
        for k, new in enumerate(A.chars):
            if new != c and abs(A.adv[k] - A.adv[A.index[c]]) < 1.3 and (new not in SIGNS) and (i or new.isalpha()):
                out.append(text[:i] + new + text[i + 1:])
    return out


def decide(A: Letters, players: dict[int, list[Line]], place: dict[int, Place], found: dict[int, tuple]) -> list[Nick]:
    """A grafia de cada jogador: a sigla do time é uma só (os custos das 5 linhas se somam) e letra com outra
    explicação quase tão boa vira "?". ``found``: {jogador: (grafias, tinta)} de ``read``."""
    found = {p: g for p, g in found.items() if g[0]}
    if not found:
        return []
    tags: Counter = Counter()
    for got, _ in found.values():
        for v, t in got[:25]:
            tag = split(t)[1]
            if tag:
                tags[tag] = max(tags[tag], 1) + (v - got[0][0] < 0.1 * abs(got[0][0]) + 1)
    table: dict[int, dict[str, float]] = {}
    for p, (got, ink) in found.items():
        texts = [t for _, t in got]
        bodies = list(dict.fromkeys(split(t)[0] for t in texts))[:6]
        for tag, _ in tags.most_common(12):
            texts += [f"{b}.{tag}" for b in bodies]
            for _, t in got[:4]:                            # (".CAG" lido como "JtAG": o começo do texto + a sigla)
                texts += [f"{t[:i]}.{tag}" for i in range(2, len(t))
                          if t[i - 1] not in SIGNS and abs(A.length(f"{t[:i]}.{tag}") - A.length(t)) < 9]
        texts = [t for t in texts if len(t) <= MAX_CHARS]
        table[p] = costs(A, players[p], place, list(dict.fromkeys(texts)), ink)
        first = sorted(table[p], key=table[p].get)          # as de cima, cada uma com a altura fina dela
        first = first[:15] + [t for tag, _ in tags.most_common(3) for t in first if split(t)[1] == tag][:12]
        table[p].update(costs(A, players[p], place, list(dict.fromkeys(first)), ink,
                              max(A.length(t) for t in table[p]) + 10, True))
    base = {p: min(c.values()) for p, c in table.items()}

    def with_tag(p: int, tag: str) -> float:
        return min((v for t, v in table[p].items() if split(t)[1] == tag), default=1e9)

    # a sigla que menos piora a soma (quem não a usa entra com um teto)
    cap = {p: OWN_TAG * base[p] for p in base}
    total = {tag: sum(min(with_tag(p, tag) - base[p], cap[p]) for p in base) for tag in tags}
    tag = min(total, key=total.get) if total else ""
    if tag and total[tag] >= 0.6 * sum(cap.values()):
        tag = ""                                      # ninguém concorda: cada um com a sua
    users = {p for p in base if tag and with_tag(p, tag) - base[p] < cap[p]}
    rest = {other: sum(min(with_tag(p, other), 1e8) - with_tag(p, tag) for p in users)
            for other in total if other != tag} if users else {}
    unit = float(np.mean([base[p] for p in users])) if users else 1.0
    bad_tag: set[int] = set()
    for other, extra in rest.items():
        if extra < _least(tag, other, TAG_DOUBT) * unit:
            bad_tag |= doubtful(tag, other)
    out = []
    for p in sorted(base):
        got, ink = found[p]
        own = p in users
        pool = {t: v for t, v in table[p].items() if not own or split(t)[1] == tag}
        raw = min(pool, key=pool.get)
        lock = len(tag) + 1 if own else 0
        for _ in range(3):
            near = sorted(pool, key=pool.get)
            length = max(A.length(t) for t in near[:3]) + 10
            pool = costs(A, players[p], place, sorted({*near[:25], *_variants(A, raw, lock)}), ink, length)
            near = sorted(pool, key=pool.get)[:20]
            pool = costs(A, players[p], place, near, ink, length, True)
            old, raw = raw, min(pool, key=pool.get)
            if raw == old:
                break
        left = pool[raw]
        rivals = sorted((round((v - left) / left, 3), t) for t, v in pool.items() if t != raw)
        doubt = {len(raw) - len(tag) + i for i in bad_tag} if own else set()
        for gap, t in rivals:
            if gap < _least(raw, t, DOUBT):
                doubt |= doubtful(raw, t)
        e = measure(A, players[p], place, [raw], A.length(raw) + 8, True)[0]
        w = [min(o.n, 10) ** 0.5 for o in players[p]]
        like = float(np.average([x[4] for x in e], weights=w))
        text = "".join(UNKNOWN if i in doubt else c for i, c in enumerate(raw)) if like >= LIKE_MIN else UNKNOWN
        out.append(Nick(text, raw, rivals[0][0] if rivals else 1.0, round(like, 3), 0,
                        [(t, g) for g, t in rivals[:RIVALS]], p))
    return out


def _slide(A: Letters, players: dict[int, list[Line]], place: dict[int, Place], names: list[Nick], found: dict) -> float:
    """Letras erradas prendem o começo do texto um pouco ao lado: tenta o começo de todas as telas noutros lugares, com
    as grafias rivais de cada jogador, e fica com o que melhor explica os 5 juntos. Devolve quanto andou."""
    old = {g: q.dx for g, q in place.items()}
    best = None
    for shift in (0.0, -0.2, 0.2, -0.4, 0.4):
        if any(q.far(old[g] + shift) for g, q in place.items()):
            continue
        for g, q in place.items():
            q.dx = old[g] + shift
        total = 0.0
        for n in names:
            texts = list(dict.fromkeys([n.raw] + [t for t, _ in n.rivals[:10]]
                                       + [t for _, t in found[n.player][0][:6]]))
            c = costs(A, players[n.player], place, texts, found[n.player][1], 0.0, True)
            total += min(c.values()) / max(1.0, float(len(players[n.player])))
        total *= 1 + 0.002 * abs(shift) / 0.2
        if best is None or total < best[0]:
            best = (total, shift)
    for g, q in place.items():
        q.dx = old[g] + best[1]
    return best[1]


LINK_MIN = 0.06                             # folga da ordem das linhas ao juntar uma tela com a leitura de outra
MAX_SETS = 6                                # telas (com o TAB no mesmo lugar) usadas na leitura
MAX_LINES = 20                              # linhas por jogador (as de mais quadros)


def read_names(crops: list, letters: Letters | None = None, log=None) -> tuple[list[Nick], dict]:
    """Os nicks do adversário (``Nick``) e o que se usou: posição de cada tela, jogador de cada linha de cada
    abertura (``order``: {abertura: jogadores das 5 linhas})."""
    A = letters or Letters.load()
    say = log or (lambda *a: None)
    crops = list(crops)
    sets = groups(crops)
    sets.sort(key=lambda ids: -sum(min(crops[i].n, 10) ** 0.5 * min(1.0, crops[i].spot.s / 0.3) for i in ids))
    order, found, texts = {}, {}, {}
    players: dict[int, list[Line]] = {}
    place: dict[int, Place] = {}
    rows = {}
    for g, ids in enumerate(sets[:MAX_SETS]):
        rows[g] = order_rows(crops, ids)
        known = ruler(A, crops, ids)
        lines = lines_of(crops, ids, rows[g], g)
        if len(lines) < G.ROWS:
            continue
        if not players:
            place[g] = begin(A, [o for ls in lines.values() for o in ls], known)
            say("régua", known)
            for turn in range(2):
                for p in lines:
                    found[p] = read(A, lines[p], place, 1 + turn)
                texts = {p: got[0][0][1] for p, got in found.items() if got[0]}
                place[g], _ = tune(A, lines, g, texts, place[g])
            players, link = {p: list(ls) for p, ls in lines.items()}, {p: p for p in lines}
            say("tela 0", texts, place[g])
        else:
            spot, link, gap = fit_group(A, lines, g, texts, known)
            say("régua", known)
            say("tela", g, crops[ids[0]].tile, link, round(gap, 3), spot)
            if gap < LINK_MIN:
                continue
            place[g] = spot
            for i, p in link.items():
                players[p] += lines[i]
        for i, r in rows[g].items():
            order[i] = tuple(link.get(p, NOBODY) for p in r)
    players = {p: sorted(ls, key=lambda o: -o.n)[:MAX_LINES] for p, ls in players.items()}
    for _ in range(2 if len(place) > 1 else 1):
        for g in place:
            place[g], _ = tune(A, players, g, texts, place[g], 4)
        found = {p: read(A, ls, place, 2) for p, ls in players.items()}
        texts = {p: got[0][0][1] for p, got in found.items() if got[0]}
        say("todas", texts)
    names = decide(A, players, place, found)
    hope = bool(names) and max(n.like for n in names) >= LIKE_MIN - 0.08      # (nenhuma linha legível: não adianta)
    for _ in range(4 if hope else 0):               # com a sigla em comum, acerta as telas e decide de novo
        moved = _slide(A, players, place, names, found)
        new = {n.player: n.raw for n in names}
        if new == texts and not moved:
            break
        for p, text in new.items():
            got, ink = found[p]
            more = [t for t, _ in next(n.rivals for n in names if n.player == p)]
            first = got[0][0]
            found[p] = ([(first - 1.0, text)] + [x for x in got if x[1] != text]
                        + [(first * 1.05, t) for t in more if t not in {x[1] for x in got}], ink)
        if moved:                                   # (outra posição: as grafias são escolhidas de novo antes)
            names = decide(A, players, place, found)
            new = {n.player: n.raw for n in names}
        texts = new
        for g in place:
            place[g], _ = tune(A, players, g, texts, place[g], 4)
        for p, text in texts.items():
            _level(A, players[p], place, text)
        names = decide(A, players, place, found)
        say("decide", moved, {n.player: n.raw for n in names})
    for nick in names:
        nick.openings = sum(nick.player in o for o in order.values())
    return names, {"place": place, "players": players, "order": order, "found": found,
                   "raw": {n.player: n.raw for n in names}}


def compare(used: dict, texts: list[str], letters: Letters | None = None) -> dict[int, list[tuple[str, float]]]:
    """{jogador: [(grafia, folga), da melhor para a pior]} para grafias que vieram de FORA (o kill feed ou o lobby da
    mesma partida). A folga é quanto cada uma explica a imagem pior que a melhor leitura do TAB, em fração do erro:
    até ``DOUBT``, o TAB não a separa da leitura dele; bem acima, ela não é o nick daquela linha. Só ordena o que
    recebe: quem junta as fontes decide. ``used`` é o que ``read_names`` devolve."""
    A = letters or Letters.load()
    texts = [t for t in dict.fromkeys(texts) if t and len(t) <= MAX_CHARS + 4 and all(c in A.index for c in t)]
    out = {}
    for p, lines in used["players"].items():
        got, ink = used["found"].get(p, ((), 0.0))
        if not texts or not got:
            continue
        own = used["raw"][p]
        c = costs(A, lines, used["place"], list(dict.fromkeys([own, *texts])), ink, 0.0, True)
        low = c[own]
        out[p] = sorted(((t, round((c[t] - low) / max(low, 1e-9), 3)) for t in texts), key=lambda x: x[1])
    return out


def order_link(order: dict, times: dict, kills: list[tuple[float, object]], spans: list[tuple[float, float]]
               ) -> tuple[dict, float, int]:
    """Prova independente de quem é quem, sem ler nome nem número: o TAB põe em cima quem pontuou mais. ``order`` é o
    de ``read_names`` ({abertura: jogador de cada linha}), ``times`` {abertura: segundo do vídeo}, ``kills`` as kills
    DELES no kill feed, (segundo, grupo de imagem), e ``spans`` os mapas (o TAB zera em cada um).

    Devolve ({grupo: jogador do TAB}, folga, aberturas usadas). A folga é quanto a 2ª melhor ligação concorda menos, de 0
    (empate: não diz nada) a 1. Assistência e plant também pontuam, então a ordem não segue as kills sempre: serve para
    confirmar ou desmentir uma ligação feita pelos nomes, com ``ORDER_MIN``."""
    kills = [(t, g) for t, g in kills if g not in (None, "", UNKNOWN)]
    who = sorted({g for _, g in kills}, key=str)
    players = sorted({p for o in order.values() for p in o if p != NOBODY})
    if len(who) < 2 or len(players) < len(who):
        return {}, 0.0, 0
    votes = np.zeros((len(players), len(players), len(who), len(who)))
    used, seen, most = 0, set(), 0.0
    for i, o in sorted(order.items()):
        t = times[i]
        lo = next((lo for lo, hi in spans if lo <= t <= hi), None)
        if lo is None:
            continue
        k = np.array([sum(lo <= at < t for at, g in kills if g == w) for w in who], float)
        if (lo, tuple(k), tuple(o)) in seen or k.max() == k.min():
            continue
        seen.add((lo, tuple(k), tuple(o)))
        used += 1
        more = np.clip(k[:, None] - k[None], -3, 3)
        most += np.abs(more).sum() / 2
        rows = [(r, players.index(p)) for r, p in enumerate(o) if p != NOBODY]
        for r, a in rows:
            for q, b in rows:
                if r < q:                                    # ``a`` está em cima de ``b``
                    votes[a, b] += more
    if not used:
        return {}, 0.0, 0
    got = []
    for perm in permutations(range(len(players)), len(who)):
        got.append((sum(votes[perm[x], perm[y], x, y] for x in range(len(who)) for y in range(len(who)) if x != y), perm))
    got.sort(reverse=True)
    second = got[1][0] if len(got) > 1 else 0.0
    return {w: players[p] for w, p in zip(who, got[0][1])}, round(float((got[0][0] - second) / most), 3), used


# Folga de um nome vindo de fora na linha do TAB. Medido em 28 trechos: 138 de 140 nomes certos até 0,42; dos 2.212 nomes
# de outros times nenhum abaixo de 0,88 (e só 1 abaixo de 1,2)
SAME, OTHER = 0.5, 1.2
ORDER_SURE, ORDER_USED = 0.15, 6            # quando a ordem das linhas pode desmentir um nome


def confirm(used: dict, names: list[str], order: tuple[dict, float, int] | None = None, letters: Letters | None = None
            ) -> dict[str, dict]:
    """Segunda prova dos nomes lidos no kill feed (ou no lobby) da mesma partida: {nome: {"jogador", "folga", "prova"}}.

    ``prova`` é True se há um jogador do TAB que a imagem diz ser ele (``SAME``) e só ele (nenhum outro dos ``names``
    chega perto daquela linha, nem ele de outra: ``OTHER``); False se nenhuma linha do TAB parece com ele; None sem
    certeza. ``order`` é o que ``order_link`` devolve com os grupos chamados pelos ``names``: se ela aponta firme outro
    jogador, a prova também vira None. A prova diz QUEM é, não cada letra: uma letra parecida (l por I) passa por ela."""
    near = compare(used, names, letters)
    gaps = {p: dict(got) for p, got in near.items()}
    out = {}
    for name in dict.fromkeys(names):
        got = sorted((g[name], p) for p, g in gaps.items() if name in g)
        if not got:                                     # (nenhuma linha lida, ou sinal que o jogo não aceita)
            out[name] = {"jogador": None, "folga": None, "prova": None}
            continue
        gap, player = got[0]
        rival = min([g for g, _ in got[1:]] + [g for n, g in gaps[player].items() if n != name], default=OTHER)
        proof = True if gap <= SAME and rival >= OTHER else False if gap >= OTHER else None
        if proof and order and order[1] >= ORDER_SURE and order[2] >= ORDER_USED and order[0].get(name, player) != player:
            proof = None
        out[name] = {"jogador": player, "folga": gap, "prova": proof}
    return out


# --- Nas leituras de uma live -------------------------------------------------------------------

KEY = "nomes_tab"


def live_names(data: dict, arrays: dict | None, candidates=(), names=()) -> dict:
    """Os nicks do adversário pelos TABs gravados de uma live (``tabgrade``): {"jogadores": [...], "ordem": {abertura:
    jogador de cada uma das 5 linhas}}, para as leituras. ``candidates``: grafias lidas noutro lugar da mesma partida;
    cada jogador ganha "candidatos" ([grafia, folga], ``compare``); ``names``: os nomes já lidos lá, um por jogador, que
    ganham a segunda prova ("provas", ``confirm``). Nunca levanta: um erro só deixa a live sem isto."""
    t0 = time.time()
    try:
        crops = G.load(data, arrays) if arrays else []
        names, used = read_names(crops) if crops else ([], {"order": {}})
        out = {"formato": 1, "jogadores": [{"nick": n.name, "letras": n.text, "melhor": n.raw, "folga": n.gap,
                                            "semelhanca": n.like, "aberturas": n.openings, "jogador": n.player,
                                            "rivais": [[t, g] for t, g in n.rivals]} for n in names],
               "ordem": {str(i): list(o) for i, o in sorted(used["order"].items())}}
        if names and candidates:
            near = compare(used, list(candidates))
            for p in out["jogadores"]:
                p["candidatos"] = [[t, g] for t, g in near.get(p["jogador"], ())][:max(RIVALS, len(candidates))]
        if crops and names:
            out["provas"] = confirm(used, list(names)) if used.get("players") else {}
    except Exception as exc:        # noqa: BLE001 (é só o nome do adversário: o resto da live vale)
        out = {"formato": 1, "jogadores": [], "ordem": {}, "erro": f"{type(exc).__name__}: {exc}"}
    out["tempo"] = round(time.time() - t0, 1)
    return out


def summary(names: dict | None) -> str:
    if not names:
        return "não lido"
    if names.get("erro"):
        return f"parou no meio ({names['erro']})"
    who = ", ".join(p["letras"] for p in names["jogadores"]) or "nenhum nick"
    return f"{who} ({len(names['ordem'])} aberturas, {names['tempo']:.0f} s)"


def in_span(names: dict, openings: list, lo: float, hi: float) -> list[dict]:
    """Os jogadores do adversário que estavam no TAB entre ``lo`` e ``hi`` (um mapa), os 5 mais vistos."""
    seen: Counter = Counter()
    for i, order in names.get("ordem", {}).items():
        if lo <= openings[int(i)][0] <= hi:
            seen.update({p for p in order if p != NOBODY})
    by = {p["jogador"]: p for p in names.get("jogadores", ())}
    return [by[p] for p, _ in seen.most_common(G.ROWS) if p in by]
