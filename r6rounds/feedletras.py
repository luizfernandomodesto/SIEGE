"""O desenho das letras do kill feed da grade e a régua de cada tela (``nomegrade``).

Na grade a letra do kill feed tem de 4 a 6 px, pequena demais para o OCR. O leitor faz o contrário: desenha o texto como
aquela tela o mostraria e compara com a imagem. Aqui ficam as peças do desenho:

- ``Font``: cada letra do jogo, com a largura e os vãos (``assets/feed_letras.npz``). São desenhos de letras soltas, medidos em
  lives de tela única, onde elas são grandes; as que não apareceram nelas vêm de uma fonte livre. Nenhum nome mora aqui.
- ``rulers``: onde o texto acaba e o tamanho da letra em cada tela, achados pelos NOSSOS nicks, que o programa sabe quais são.
- ``notices``: o aviso fixo "Friendly Fire turned off until Action Phase", o mesmo texto em toda live, para aprender o borrão.

O desenho é feito em meio px da tela única de 1080 linhas ("px do desenho"). A régua de uma tela é (borda direita do texto, px
do desenho por px da tela na horizontal, linha onde o desenho começa, px do desenho por px da tela na vertical), e a chave
dela é (tela, fileira do feed: 0 = a de baixo).
"""

from __future__ import annotations

from collections import defaultdict
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

LETTERS_FILE = Path(__file__).resolve().parent / "assets" / "feed_letras.npz"
ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789._-"
CROP = (19, 286)                    # o recorte de uma linha do feed (``killfeed.line_crops``)
Y0, Y1 = 2, 17                      # as linhas úteis dele
PAD = 24                            # folga do desenho de um texto, dos dois lados
GLYPH_H, GLYPH_X = 34, 12           # altura do desenho de uma letra, e a coluna em que a tinta dela começa
# a incerteza do vão entre duas letras: a de todas, a de quantas vezes cada lado foi medido, e a de referência
GAP_ALL, GAP_LEFT, GAP_RIGHT, GAP_REF = .04, .4, .3, .073
RIGHT = 12.                         # o que se olha depois da borda direita do texto (px do desenho)
NOTICE, SPACE = "Friendly Fire turned off until Action Phase", 7.5

ROW_MIN = 6                         # recortes do mesmo nick nosso na mesma fileira para medir a tela
SEARCH_BELOW = .93                  # encaixe pior que isto: procura a borda e o tamanho no recorte todo


@lru_cache(maxsize=1)
def letters() -> dict:
    """As letras: ``gl`` (o desenho), ``w`` (largura), ``lsb``/``rsb`` (vão à esquerda e à direita) e ``nl``/``nr`` (em quantos
    vãos cada lado foi medido), por letra."""
    with np.load(LETTERS_FILE) as z:
        chars = [str(c) for c in z["ch"]]
        out = {"gl": {c: g.astype(np.float32) for c, g in zip(chars, z["gl"])}}
        for name in ("w", "lsb", "rsb", "nl", "nr"):
            out[name] = dict(zip(chars, z[name].tolist()))
    return out


class Font:
    """As letras prontas para desenhar uma palavra inteira."""

    def __init__(self, table: dict | None = None):
        at = table or letters()
        self.chars = [c for c in ALPHABET if c in at["gl"]]
        self.index = {c: i for i, c in enumerate(self.chars)}
        self.n = len(self.chars)
        self.width_of, self.left_gap, self.right_gap = (np.array([at[name][c] for c in self.chars], float)
                                                        for name in ("w", "lsb", "rsb"))
        self.end = float(at["rsb"].get("T", 1.8))        # (a borda direita de um texto é a de um T, a última letra da nossa sigla)
        right, left = (np.array([at[name].get(c, 0) for c in self.chars], float) for name in ("nr", "nl"))
        spread = GAP_ALL + GAP_LEFT / (right + 1)[:, None] + GAP_RIGHT / (left + 1)[None]
        self.spring = np.minimum(1., GAP_REF / spread)      # a mola de cada vão (letra, a seguinte): frouxa onde ele foi pouco medido
        self.ink = np.stack([np.maximum(0, np.pad(at["gl"][c], ((4, 4), (8, 8)))) for c in self.chars]).astype(np.float32)
        self.ink_x = GLYPH_X + 8
        self.height, self.glyph_w = self.ink.shape[1:]
        self._moved: dict[tuple[int, int], np.ndarray] = {}

    def ids(self, text: str) -> np.ndarray:
        return np.array([self.index[c] for c in text])

    def _glyph(self, i: int, quarter: int) -> np.ndarray:
        """A letra ``i`` com a tinta um pouco à direita (em quartos de px)."""
        if quarter == 0:
            return self.ink[i]
        if (i, quarter) not in self._moved:
            self._moved[(i, quarter)] = cv2.warpAffine(self.ink[i], np.float32([[1, 0, quarter / 4], [0, 1, 0]]),
                                                       (self.glyph_w, self.height), flags=cv2.INTER_LINEAR)
        return self._moved[(i, quarter)]

    def width(self, ii: np.ndarray, slack=None) -> float:
        return float(self.width_of[ii].sum() + self.right_gap[ii[:-1]].sum() + self.left_gap[ii[1:]].sum()
                     - (sum(slack) if slack else 0) + self.right_gap[ii[-1]] - self.end)

    def compose(self, text: str, slack=None) -> tuple[np.ndarray, float]:
        """(a imagem do texto, a largura dele). A borda direita fica ``PAD`` antes do fim da imagem. ``slack``: quanto cada vão
        é mais apertado que o de sempre."""
        ii = self.ids(text)
        w = self.width(ii, slack)
        total = int(np.ceil(w)) + 2 * PAD + 2 * self.glyph_w
        x = total - self.glyph_w - PAD - w
        im = np.zeros((self.height, total), np.float32)
        for k, i in enumerate(ii):
            a, quarter = divmod(int(round((x - self.ink_x) * 4)), 4)
            im[:, a:a + self.glyph_w] += self._glyph(i, quarter)
            if k + 1 < len(ii):
                x += self.width_of[i] + self.right_gap[i] + self.left_gap[ii[k + 1]] - (slack[k] if slack else 0)
        return im[:, self.glyph_w:total - self.glyph_w], w


# ------------------------------------------------------------------------------------------------ desenho -> tela

def warp(im: np.ndarray, ruler, shape=CROP) -> np.ndarray:
    """O desenho de um texto (``Font.compose``) na escala e no lugar da tela, sem borrão."""
    right, qx, top, qy = ruler[:4]
    return cv2.warpAffine(im, np.float32([[qx, 0, im.shape[1] - PAD - right * qx], [0, qy, 4 - top * qy]]),
                          (shape[1], shape[0]), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)


def spread(im: np.ndarray, ruler, kx: int, ky: int, step: int, shape=CROP) -> np.ndarray:
    """O mesmo desenho deslocado para cada ponto do núcleo do borrão (de -k a k, de ``step`` em ``step``): a soma deles com os
    pesos do núcleo é o desenho borrado."""
    right, qx, top, qy = ruler[:4]
    return np.stack([warp(im, (right + dx * step / qx, qx, top + dy * step / qy, qy), shape)
                     for dy in range(-ky, ky + 1) for dx in range(-kx, kx + 1)])


def corr(a: np.ndarray, b: np.ndarray) -> float:
    """A semelhança de duas imagens (correlação, de -1 a 1)."""
    a, b = a - a.mean(), b - b.mean()
    return float((a * b).sum() / np.sqrt((a * a).sum() * (b * b).sum() + 1e-9))


# ------------------------------------------------------------------------------------------------ a régua de cada tela

def _draw(at: dict, text: str) -> np.ndarray:
    """O desenho de um texto com as letras nas frações exatas de px (o ``Font.compose`` arredonda para quartos)."""
    x, places = 0., []
    for i, c in enumerate(text):
        places.append(x)
        if i + 1 < len(text):
            x += at["w"][c] + at["rsb"][c] + at["lsb"][text[i + 1]]
    w = x + at["w"][text[-1]]
    w += at["rsb"][text[-1]] - at["rsb"].get("T", 1.8)
    total = int(np.ceil(w)) + 2 * PAD
    first = total - PAD - w
    im = np.zeros((GLYPH_H + 8, total), np.float32)
    for c, p in zip(text, places):
        im[4:-4] += np.maximum(0, cv2.warpAffine(at["gl"][c], np.float32([[1, 0, first + p - GLYPH_X], [0, 1, 0]]),
                                                 (total, GLYPH_H), flags=cv2.INTER_LINEAR))
    return im


def _blurred(im: np.ndarray, p, shape=CROP) -> np.ndarray:
    """O desenho na tela, com um borrão simples: ``p`` é a régua e o borrão (horizontal, vertical)."""
    return warp(cv2.GaussianBlur(im, (0, 0), sigmaX=max(.3, p[4]), sigmaY=max(.3, p[5]), borderType=cv2.BORDER_CONSTANT), p, shape)


def _average(crops: np.ndarray) -> np.ndarray:
    """A média dos recortes, cada um com o seu contraste e o seu fundo, com menos peso para os que destoam."""
    rows, cols = slice(1, 18), slice(170, 256)
    c = crops.astype(np.float32)
    mean = np.median(c, 0)
    for _ in range(4):
        part = mean[rows, cols]
        flat = part - part.mean()
        power = (flat ** 2).sum() + 1e-6
        total, weight = np.zeros_like(mean), 0
        for im in c:
            p = im[rows, cols]
            a = (p * flat).sum() / power
            b = p.mean() - a * part.mean()
            miss = ((p - a * part - b) ** 2).mean()
            if a <= .05:
                continue
            w = a * a / (miss + 4)
            total += w * (im - b) / a
            weight += w
        if weight == 0:
            return mean
        mean = total / weight
    return mean


def _minimize(f, x, step, iters: int) -> tuple[np.ndarray, float]:
    """Nelder-Mead."""
    n = len(x)
    points = [np.array(x, float)] + [np.array(x, float) + np.eye(n)[i] * step[i] for i in range(n)]
    values = [f(p) for p in points]
    for _ in range(iters):
        order = np.argsort(values)
        points, values = [points[i] for i in order], [values[i] for i in order]
        if values[-1] - values[0] < 1e-5:
            break
        middle = np.mean(points[:-1], 0)
        other = middle + (middle - points[-1])
        value = f(other)
        if value < values[0]:
            far = middle + 2 * (middle - points[-1])
            best = f(far)
            points[-1], values[-1] = (far, best) if best < value else (other, value)
        elif value < values[-2]:
            points[-1], values[-1] = other, value
        else:
            near = middle + .5 * (points[-1] - middle)
            value = f(near)
            if value < values[-1]:
                points[-1], values[-1] = near, value
            else:
                points = [points[0]] + [points[0] + .5 * (p - points[0]) for p in points[1:]]
                values = [values[0]] + [f(p) for p in points[1:]]
    i = int(np.argmin(values))
    return points[i], values[i]


def _contrast(y: np.ndarray, m: np.ndarray) -> tuple[float, float]:
    """(a, b) de y = a m + b."""
    a = ((m - m.mean()) * y).sum() / (((m - m.mean()) ** 2).sum() + 1e-9)
    return a, y.mean() - a * m.mean()


def _wide_search(cost, nicks) -> tuple | None:
    """A borda, o tamanho e a altura do texto procurados no recorte todo: (régua, custo, nicks que casam) ou None."""
    tries = []
    for right in np.arange(238, 274, 1.5):
        for q in (5., 5.5, 6., 6.5, 7.1, 7.8):
            for top in (3.5, 4.5, 5.5, 6.5):
                p = [right, q, top, q * .97, 1.5, 1.5]
                best = sorted((-cost(p, [w]) for w in nicks), reverse=True)[:2]
                tries.append((sum(best) / len(best), p))
    tries.sort(key=lambda x: -x[0])
    out, seen = None, []
    for v, p in tries:
        if any(abs(p[0] - z[0]) < 4 and abs(p[1] - z[1]) < .6 for z in seen):
            continue
        seen.append(p)
        fits = [x for x in nicks if -cost(p, [x]) > max(.35, v - .25)] or list(nicks)
        c, f = _minimize(lambda q: cost(q, fits), p, [1., .3, 1., .4, .8, .8], 140)
        ok = [x for x in nicks if -cost(c, [x]) > .8]
        if ok:
            c, f = _minimize(lambda q: cost(q, ok), c, [.5, .1, .5, .1, .4, .4], 200)
            ok = [x for x in nicks if -cost(c, [x]) > .8]
        if ok and (out is None or (len(ok), -f) > (len(out[2]), -out[1]) and f < -.85 or f < out[1] - .05):
            out = (c, f, ok)
        if len(seen) >= 4:
            break
    return out


def _first_rulers(crops: np.ndarray, rows: dict, ours: dict[str, str], at: dict, least: int = ROW_MIN) -> dict:
    """A régua de cada tela com um borrão simples: {chave: (régua e borrão, contraste)}."""
    drawn = {w: _draw(at, s) for w, s in ours.items()}
    out = {}
    for tile in sorted({k[0] for k in rows}):
        first = None
        for pos in (0, 1):
            mean = {}
            for w in ours:
                ids = rows.get((tile, pos, w), [])
                if len(ids) >= least:
                    mean[w] = _average(crops[ids])
            if not mean:
                continue

            def cost(p, nicks) -> float:
                s = 0
                for w in nicks:
                    m = _blurred(drawn[w], p)
                    wide = (drawn[w].shape[1] - 2 * PAD) / p[1]
                    x0, x1 = max(0, int(p[0] - wide - 3)), int(p[0] + 3)
                    s -= corr(mean[w][Y0:Y1, x0:x1], m[Y0:Y1, x0:x1])
                return s / len(nicks) + .002 * (max(0, -p[4]) + max(0, -p[5]))

            nicks = list(mean)
            if first is None:
                best = None
                for right in (247, 249, 251, 253):
                    for q in (6.6, 6.1, 5.6):
                        got = _minimize(lambda p: cost(p, nicks), [right, q, 5, 5.9, 1.5, 1.5], [1.5, .3, 1.5, .4, .8, .8], 140)
                        if best is None or got[1] < best[1]:
                            best = got
                c, f = best[0], 9.
                ok = [w for w in nicks if -cost(c, [w]) > .8]
                if ok:
                    c, f = _minimize(lambda p: cost(p, ok), c, [.5, .1, .5, .1, .4, .4], 200)
                if f > -SEARCH_BELOW or len(ok) < len(nicks) / 2:
                    wide = _wide_search(cost, nicks)          # (a borda fora do lugar de costume)
                    if wide and (wide[1] < f - .01 or len(wide[2]) > len(ok) and wide[1] < -.9):
                        c, f, ok = wide
                if not ok:
                    continue
                first = c
            else:                                              # a fileira de cima só muda a altura
                ok = [w for w in nicks if -cost(first, [w]) > .6] or nicks
                top, f = _minimize(lambda q: cost([*first[:2], q[0], *first[3:]], ok), [first[2]], [.5], 40)
                c = np.array([*first[:2], top[0], *first[3:]])
            levels = []
            for w in ok:
                m = _blurred(drawn[w], c)
                wide = (drawn[w].shape[1] - 2 * PAD) / c[1]
                x0, x1 = int(c[0] - wide - 2), int(c[0] + 3)
                y = mean[w][Y0:Y1, x0:x1]
                a, b = _contrast(y, m[Y0:Y1, x0:x1])
                lo, hi = np.percentile(y, 20), np.percentile(y, 97)
                levels.append((a / (hi - lo), (b - lo) / (hi - lo)))
            out[(tile, pos)] = (c, np.median(levels, 0))
    return out


KX, KY, KSTEP = 3, 2, 2             # o núcleo do borrão usado para acertar a régua


def rulers(crops: np.ndarray, rows: dict, ours: dict[str, str], at: dict, least: int = ROW_MIN) -> dict:
    """A régua de cada tela pelos nossos nicks (``ours``: jogador -> o que o jogo escreve). ``rows``: {(tela, fileira, jogador): os
    recortes das mortes dele}, que contam com ``least`` ou mais. Devolve {chave: {"p": régua, "k": contraste e fundo pela ponta do
    nome, "K": o borrão}}."""
    first = _first_rulers(crops, rows, ours, at, least)
    drawn = {w: _draw(at, s) for w, s in ours.items()}
    out = {}
    for tile in sorted({k[0] for k in first}):
        if (tile, 0) not in first:
            continue
        base, level = first[(tile, 0)]
        words = []
        for pos in (0, 1):
            if (tile, pos) not in first:
                continue
            for w in ours:
                ids = rows.get((tile, pos, w), [])
                if len(ids) < least:
                    continue
                y = _average(crops[ids])
                q = np.array(base)
                q[2] = first[(tile, pos)][0][2]
                wide = (drawn[w].shape[1] - 2 * PAD) / q[1]
                x0, x1 = max(0, int(q[0] - wide - 2)), int(q[0] + 3)
                m = _blurred(drawn[w], q)
                if corr(y[Y0:Y1, x0:x1], m[Y0:Y1, x0:x1]) < (.85 if pos == 0 else .75):
                    continue
                words.append((w, pos, y, len(ids), x0, x1))
        if not words:
            continue

        def kernel(p, tops) -> tuple[np.ndarray, float]:
            """O borrão que melhor explica as palavras com a régua ``p``, e o erro que sobra."""
            size = (2 * KX + 1) * (2 * KY + 1)
            left, right_, blocks = np.zeros((size, size)), np.zeros(size), []
            for w, pos, y, n, x0, x1 in words:
                q = p.copy()
                q[2] = tops[pos]
                f = spread(drawn[w], q, KX, KY, KSTEP)[:, Y0:Y1, x0:x1].reshape(size, -1)
                target = y[Y0:Y1, x0:x1].ravel()
                a, b = _contrast(target, _blurred(drawn[w], q)[Y0:Y1, x0:x1].ravel())
                target = (target - b) / a
                f = f - f.mean(1, keepdims=True)
                target = target - target.mean()
                blocks.append((f, target, n ** .5))
                left += n ** .5 * f @ f.T
                right_ += n ** .5 * f @ target
            k = np.linalg.solve(left + np.eye(size) * .01 * np.trace(left) / size, right_)
            miss = sum(w * ((y - k @ f) ** 2).sum() for f, y, w in blocks)
            return k, miss / sum(w * (y ** 2).sum() for _, y, w in blocks)

        tops = {0: first[(tile, 0)][0][2]}
        if (tile, 1) in first:
            tops[1] = first[(tile, 1)][0][2]

        def at_(v) -> np.ndarray:
            q = np.array(base)
            q[0], q[1], q[3] = v[0], v[1], v[2]
            return q

        start = [base[0], base[1], base[3], tops[0], tops.get(1, tops[0] + .35)]
        v, _ = _minimize(lambda v: kernel(at_(v), {0: v[3], 1: v[4]})[1], start, [.15, .05, .1, .15, .15], 60)
        k, _ = kernel(at_(v), {0: v[3], 1: v[4]})
        shape = np.zeros((2 * KY * KSTEP + 1, 2 * KX * KSTEP + 1), np.float32)
        shape[::KSTEP, ::KSTEP] = (k / k.sum()).reshape(2 * KY + 1, 2 * KX + 1)
        for pos in (0, 1):
            q = at_(v)
            q[2] = v[3 + pos]
            out[(tile, pos)] = {"p": q, "k": level, "K": shape}
    return out


# ------------------------------------------------------------------------------------------------ o aviso fixo do jogo

def notices(font: Font, crops: np.ndarray, tile_of: np.ndarray, pos_of: np.ndarray, screens: dict) -> list[dict]:
    """Os recortes com o ``NOTICE`` na fileira de baixo de cada tela, já em média: palavras para ``feedleitor.Reader.learn``."""
    slack: list[float] = []
    text = ""
    for i, part in enumerate(NOTICE.split(" ")):
        if i:
            slack.append(-SPACE)
        slack += [0.] * (len(part) - 1)
        text += part
    drawn, wide = font.compose(text, tuple(slack))
    out = []
    for key, screen in screens.items():
        if key[1]:
            continue
        q = [float(v) for v in screen["p"][:4]]
        ids = np.where((tile_of == key[0]) & (pos_of == 0))[0]
        if len(ids) == 0:
            continue
        im = cv2.filter2D(drawn, -1, screen["K"][::-1, ::-1], borderType=cv2.BORDER_CONSTANT)
        cols = int(min(q[0] - 4, wide / q[1] + 3))
        x0, x1 = int(q[0]) - cols, min(CROP[1], int(q[0] + RIGHT / q[1]) + 1)
        mold = warp(im, (q[0] - x0, *q[1:]), (CROP[0], x1 - x0))[Y0:Y1].astype(np.float32)
        flat = (mold - mold.mean()).ravel()
        size = np.sqrt((flat ** 2).sum())
        rows = crops[ids][:, Y0:Y1, x0:x1].astype(np.float32)
        y = rows.reshape(len(ids), -1)
        y0 = y - y.mean(1, keepdims=True)
        like = (y0 @ flat) / (np.sqrt((y0 ** 2).sum(1)) * size + 1e-6)
        found = np.argsort(-like)[:40]
        found = found[like[found] > .7]
        if len(found) < 4:
            continue
        a = (y0[found] @ flat) / size ** 2
        b = y[found].mean(1) - a * mold.mean()
        z = (rows[found] - b[:, None, None]) / a[:, None, None]
        weight = a ** 2
        mean = np.average(z, axis=0, weights=weight)
        for _ in range(3):
            miss = ((z - mean) ** 2).mean((1, 2))
            mean = np.average(z, axis=0, weights=weight / (miss + np.median(miss) * .3) ** 1.5)
        out.append({"text": text, "slack": tuple(slack), "key": key, "y": mean.astype(np.float32), "n": len(found),
                    "check": False, "x0": x0, "shift": 0.})
    return out
