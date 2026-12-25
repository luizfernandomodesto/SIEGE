"""Lê um nick do kill feed da grade desenhando cada grafia como a tela a mostraria (``nomegrade``).

- ``Reader.learn``: o borrão de cada tela, com textos que se sabe o que dizem (os nossos nicks, o aviso fixo do jogo).
- ``Reader.cost``: quanto uma grafia explica mal um conjunto de recortes médios (``Shot``); quanto menor, melhor. É 2 vezes o
  menos-log da verossimilhança: os pixels do texto contra o desenho, e os da esquerda dele contra o que houver lá (fundo ou a
  outra metade da linha).
- ``Reader.fit``: o mesmo custo com os vãos entre as letras acertados.
- ``Reader.decode``: as grafias mais prováveis de um grupo de recortes, letra por letra, da direita (a borda que não muda) para a
  esquerda. Nenhuma lista de nomes entra: só o preço de cada letra e as regras de escrita (``writing_prices``).
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

import cv2
import numpy as np

from .feedletras import CROP, RIGHT, Font, Y0, Y1, spread

REACH, MARGIN = 300., 8.            # até onde se olha à esquerda da borda; folga antes da 1ª letra (px do desenho)
FREE, FREE_VAR = .2, .15            # o que não é texto, à esquerda do nome: cinza médio e variância
CONTRAST = (.6, 1.6)                # o contraste do nome em relação ao da ponta direita dele
LETTER_PRICE, FIRST_PRICE, DOT_PRICE = 20., 300., 1000.      # por letra; começar sem letra; o 2º ponto (o nick tem só o da sigla)
END_SPRING, GAP_SPRING = 8., 100.   # as molas da borda direita e de cada vão
GAP_STEP, GAP_MAX = .75, 1.5        # o passo e o limite de cada vão ao acertar
MIN_NOISE = .003
WORD_LIKE = .8                      # a palavra conhecida que casa menos que isto com o borrão das outras não ensina nada

KX, KY, KSTEP = 4, 2, 2             # o núcleo do borrão: 8 px para cada lado, 4 para cima e para baixo
KERNEL = (2 * KX + 1) * (2 * KY + 1)
ROWS = Y1 - Y0
HALF = .5                           # o passo da rede fina
RIDGE, ROW_RIDGE = .01, 10.         # o quanto o núcleo da tela e o de cada linha do recorte são segurados
INK_MARGIN = 1.2                    # linhas a mais acima e abaixo da tinta
BINS = 6                            # as chaves virtuais (``Reader.add_bins``): frações de px da borda

JUMPS = (-1., 0., 1.)               # a busca: a borda da letra pode andar isto
WORSE, PER_STATE, PER_PLACE, PER_LETTER, TIGHTEN = 500., 3, 30, 6, 100.
CACHE = 30_000                      # desenhos guardados
LETTERS = 1500                      # ... e letras já postas num lugar, de cada conjunto de recortes


@dataclass(slots=True, eq=False)
class Shot:
    """Um recorte médio: ``y`` (linhas, colunas) já com o contraste acertado, na tela e na fileira ``key``."""

    y: np.ndarray
    key: tuple
    noise: float                    # a variância do ruído dele
    n: int                          # de quantos recortes


def _moved_ink(font: Font) -> tuple[np.ndarray, int]:
    """(o quanto a letra andou para o lado, linha, letra e x na rede fina; o tamanho da rede): as letras do atlas nos lugares de onde
    o borrão as soma."""
    ink = np.pad(font.ink, ((0, 0), (12, 12), (0, 0)))
    net = np.arange(0, font.glyph_w + 16, HALF) - 8.
    out = np.zeros((2 * KX + 1, ink.shape[1], font.n, len(net)))
    for b, dx in enumerate(range(-KX, KX + 1)):
        x = np.clip(net - dx * KSTEP, 0, font.glyph_w - 1.001)
        i = x.astype(int)
        inside = (net - dx * KSTEP >= 0) & (net - dx * KSTEP <= font.glyph_w - 1.001)
        out[b] = ((ink[:, :, i] * (1 - (x - i)) + ink[:, :, i + 1] * (x - i)) * inside).transpose(1, 0, 2)
    return out, len(net)


def writing_prices(chars: list[str]) -> np.ndarray:
    """O preço de uma letra depois da outra, pelas regras de escrita de qualquer nick (nada de nomes)."""
    out = np.zeros((len(chars), len(chars)))
    for i, a in enumerate(chars):
        for j, b in enumerate(chars):
            v = 0
            if a.islower() and b.isupper():
                v += 250 if b == "I" else 25
            if a == "I" and b.islower():
                v += 25
            if a == "I" and b == "I":
                v += 30
            if a == "." and b.islower():
                v += 60
            if a in "_-" and b.islower():
                v += 10
            if a in "._-" and b in "._-":
                v += 80
            if a in "_-" or b in "_-":
                v += 30
            if a.islower() and b.isdigit():
                v += 15
            if a.isdigit() and b.islower():
                v += 100
            if a == "0" and b.isalpha():
                v += 60
            if a == "." and b == "0":
                v += 40
            if a.isupper() and b in "08":
                v += 30
            if a.isupper() and b.isdigit():
                v += 10
            out[i, j] = v
    return out


class Batch:
    """O custo de uma grafia somado em vários recortes médios de uma vez."""

    def __init__(self, reader: "Reader", shots: list[Shot]):
        self.shots = list(shots)
        n, wide = len(shots), max(len(reader.x[o.key]) for o in shots)
        self.x = np.full((n, wide), 1e5, np.float32)
        self.ok = np.zeros((n, wide), bool)
        self.y = np.zeros((n, wide, ROWS), np.float32)
        self.rows = np.stack([reader.rows[o.key] > 0 for o in shots]).astype(np.float32)[:, None]
        self.base = np.stack([reader.base[o.key] for o in shots])[:, None].astype(np.float32)
        for i, o in enumerate(shots):
            w = len(reader.x[o.key])
            self.x[i, :w], self.ok[i, :w], self.y[i, :w] = reader.x[o.key], reader.near[o.key], o.y.T
        strips = {id(reader.strips[o.key]): reader.strips[o.key] for o in shots}
        ids = list(strips)
        self.wide = max(s.shape[2] for s in strips.values())
        self.strips = np.zeros((len(ids), reader.font.n, self.wide, ROWS), np.float32)
        for j, k in enumerate(ids):
            self.strips[j, :, :strips[k].shape[2]] = strips[k].transpose(0, 2, 1)
        self.which = np.array([ids.index(id(reader.strips[o.key])) for o in shots])
        self.noise = np.array([o.noise for o in shots], np.float32)
        self.offset = self.rows[:, 0].sum(1) * np.log(FREE_VAR / self.noise)
        self.y_rows = (self.y * self.rows).astype(float)
        self.tall = self.rows.sum(2).astype(float)
        self.y1, self.y2 = self.y_rows.sum(2), (self.y_rows ** 2).sum(2)
        self.costs: dict = {}
        self._letters: dict = {}

    def draw(self, reader: "Reader", text: str) -> np.ndarray:
        ii, places = reader.place(text)
        out = np.zeros(self.y.shape, np.float32)
        for a, at in zip(ii.tolist(), places.tolist()):
            first, ink = self._letter(reader, a, at)
            out[:, first:first + ink.shape[1]] += ink
        return out + self.base

    def _letter(self, reader: "Reader", a: int, at: float) -> tuple[int, np.ndarray]:
        """(a primeira coluna, a tinta em cada recorte) da letra no lugar ``at``. As grafias comparadas mudam uma letra por vez: a
        maioria das letras já foi desenhada no mesmo lugar."""
        key = a, round(at, 6)
        found = self._letters.get(key)
        if found is None:
            if len(self._letters) > LETTERS:
                self._letters.clear()
            u = (self.x - at + reader.font.ink_x + 8.) / HALF
            o, c = np.nonzero((u >= 0) & (u < self.wide - 1))
            first = int(c.min()) if len(c) else 0
            ink = np.zeros((len(u), int(c.max()) + 1 - first if len(c) else 0, ROWS), np.float32)
            v = u[o, c]
            k = v.astype(int)
            part = (v - k)[:, None].astype(np.float32)
            q = self.which[o]
            ink[o, c - first] = self.strips[q, a, k] * (1 - part) + self.strips[q, a, k + 1] * part
            found = self._letters[key] = first, ink
        return found

    def cost(self, reader: "Reader", text: str) -> float:
        key = text, reader.slack.get(text), reader.shift.get(text, 0.)
        if key not in self.costs:
            self.costs[key] = self._cost(reader, text)
        return self.costs[key]

    def _cost(self, reader: "Reader", text: str) -> float:
        m = (self.draw(reader, text) * self.rows).astype(float)
        inside = self.ok & (self.x >= reader.left(text) - MARGIN)
        # (tudo pelas somas de cada coluna: do desenho m, da imagem y e dos produtos deles)
        m1, m2, my = m.sum(2), np.einsum("ncr,ncr->nc", m, m), np.einsum("ncr,ncr->nc", m, self.y_rows)
        n = (inside * self.tall).sum(1)
        mean, light = (m1 * inside).sum(1) / n, (self.y1 * inside).sum(1)
        a = np.clip(((my * inside).sum(1) - mean * light) / ((m2 * inside).sum(1) - n * mean * mean + 1e-9), *CONTRAST)[:, None]
        b = light[:, None] / n[:, None] - a * mean[:, None]
        light1 = (self.y1 - b * self.tall) / a                                    # (a soma da imagem já no contraste do desenho)
        light2 = (self.y2 - 2 * b * self.y1 + b * b * self.tall) / (a * a)        # ... e a dos quadrados
        miss = (light2 - 2 * (my - b * m1) / a + m2) / self.noise[:, None]
        free = (light2 - 2 * FREE * light1 + FREE * FREE * self.tall) / FREE_VAR + self.offset[:, None]
        outside = self.ok & ~inside
        # (à esquerda do nome: o desenho segue até onde compensa, e daí para a frente é fundo)
        return float(((miss * inside).sum(1) + (free * outside).sum(1)
                      + np.minimum(0, np.cumsum(((miss - free) * outside)[:, ::-1], 1).min(1))).sum())

    def distance(self, reader: "Reader", a: str, b: str) -> float:
        """Quanto o custo devia mudar entre duas grafias, se uma delas é a certa."""
        inside = self.ok & (self.x >= min(reader.left(a), reader.left(b)) - MARGIN)
        return float(((((self.draw(reader, a) - self.draw(reader, b)) ** 2 * self.rows).sum(2) * inside).sum(1) / self.noise).sum())


class Reader:
    """O leitor de uma live. ``screens``: a régua de cada tela (``feedletras.rulers``)."""

    def __init__(self, font: Font, screens: dict, prices: np.ndarray):
        self.font, self.screens, self.prices = font, screens, prices
        self.shift: dict[str, float] = {}               # texto -> quanto a borda direita dele andou
        self.slack: dict[str, tuple] = {}               # ... e quanto cada vão está mais apertado
        self.window: dict = {}                          # chave -> as colunas do recorte que são lidas
        self.near, self.x, self.ruler, self.rows = {}, {}, {}, {}
        ink = np.where(font.ink.max((0, 2)) > .35)[0]
        for key, screen in screens.items():
            self._add_window(key, [float(v) for v in screen["p"][:4]])
            top, qy = float(screen["p"][2]), float(screen["p"][3])
            r = np.arange(Y0, Y1)
            self.rows[key] = ((r >= top + (ink[0] - 4) / qy - INK_MARGIN)
                              & (r <= top + (ink[-1] - 4) / qy + INK_MARGIN)).astype(np.float32)
        self.x0 = -REACH - 8.
        self.places = int((12 - self.x0) / HALF) + 1
        self.net = self.x0 + HALF * np.arange(self.places)
        self._ink = None                                # (``_moved_ink``)

    def _add_window(self, key, ruler) -> None:
        right, qx, top, qy = ruler
        a, b = max(0, int(right - REACH / qx) - 1), min(CROP[1], int(right + RIGHT / qx) + 2)
        self.window[key] = a, b
        self.ruler[key] = right - a, qx, top - Y0, qy
        x = (np.arange(a, b) - right) * qx
        self.x[key], self.near[key] = x, (x > -REACH) & (x < RIGHT)

    def add_bins(self) -> None:
        """As chaves virtuais: a mesma tela, com a borda direita em cada fração de px, para o nome que não acaba na borda (o
        matador numa morte nossa)."""
        for key in [k for k in self.screens if len(k) == 2]:
            for b in range(BINS):
                new = (*key, b)
                if new in self.screens:
                    continue
                p = list(self.screens[key]["p"])
                p[0] = float(int(p[0])) + b / BINS
                self.screens[new] = {**self.screens[key], "p": tuple(p)}
                self._add_window(new, p[:4])
                self.rows[new], self.kernels[new] = self.rows[key], self.kernels[key]
                self.base[new], self.strips[new] = self.base[key], self.strips[key]

    def drop_bins(self) -> None:
        self.screens = {k: v for k, v in self.screens.items() if len(k) == 2}

    def norm(self, crop: np.ndarray, key) -> tuple[np.ndarray, float]:
        """(a janela do recorte com o contraste e o fundo acertados pela ponta direita do nome, o contraste)."""
        right, level = self.screens[key]["p"][0], self.screens[key]["k"]
        tip = crop[Y0:Y1, int(right - 12):int(right + 2)].astype(np.float32)
        lo, hi = np.percentile(tip, 20), np.percentile(tip, 97)
        a = level[0] * (hi - lo)
        x0, x1 = self.window[key]
        return (((crop[Y0:Y1, x0:x1].astype(np.float32) - (lo + level[1] * (hi - lo))) / max(a, 1.))
                * self.rows[key][:, None]).astype(np.float32), a

    # -------------------------------------------------------------------------------------------- o borrão de cada tela

    def learn(self, words: list[dict]) -> dict:
        """O núcleo do borrão de cada tela e, por cima, o de cada linha do recorte. ``words``: textos conhecidos, com ``text``,
        ``key``, ``y`` (o recorte médio normalizado), ``n``, ``check`` (conferir se casa) e, se preciso, ``x0`` (a 1ª coluna),
        ``slack``, ``shift`` e ``without`` (pedaços que não contam). Devolve {chave: a semelhança média}."""
        by_tile = defaultdict(list)
        self.words: list[tuple] = []
        for d in words:
            if d["key"] not in self.screens:             # (a tela que ficou sem palavra boa na 1ª vez)
                continue
            text, key, y = d["text"], d["key"], d["y"]
            right, qx, top, qy = self.screens[key]["p"][:4]
            im, wide = self.font.compose(text, d["slack"] if "slack" in d else self.slack.get(text))
            x0 = d.get("x0")
            x0 = self.window[key][0] if x0 is None else x0
            x = (np.arange(x0, x0 + y.shape[1]) - right) * qx
            q = right - x0 + d.get("shift", self.shift.get(text, 0.)) / qx, qx, top - Y0, qy
            inside = (x < RIGHT) & (x >= -wide - MARGIN)
            for a, b in d.get("without") or ():
                inside &= ~((x > a) & (x < b))
            rows = self.rows[key] > 0
            f = spread(im, q, KX, KY, KSTEP, y.shape)[:, :, inside]
            f[:, ~rows] = 0
            target = y[:, inside].copy()
            target[~rows] = 0
            middle = KY * (2 * KX + 1) + KX
            m = f[middle - 1:middle + 2].mean(0)
            like = np.corrcoef(m[rows].ravel(), target[rows].ravel())[0, 1]
            if d["check"] and like < WORD_LIKE - .1:
                continue
            flat = m[rows] - m[rows].mean()
            a = (flat * target[rows]).sum() / (flat * flat).sum()
            b = target[rows].mean() - a * m[rows].mean()
            by_tile[key[0]].append([key, np.concatenate([f, np.tile(self.rows[key][None, :, None], (1, 1, target.shape[1]))]),
                                    (target - b) / max(a, .2) * self.rows[key][:, None], d["n"] ** .5, d["check"], text])
        for tile, found in by_tile.items():
            squares = [np.tensordot(w[1], w[1], ((1, 2), (1, 2))) * w[3] for w in found]
            alive = [True] * len(found)
            for turn in range(3):
                left = sum(g for g, ok in zip(squares, alive) if ok)
                right_ = sum(w[3] * np.tensordot(w[1], w[2], ((1, 2), (0, 1))) for w, ok in zip(found, alive) if ok)
                k = np.linalg.solve(left + np.eye(KERNEL + 1) * RIDGE * np.trace(left) / KERNEL, right_)
                k /= k[:KERNEL].sum()
                likes = []
                for w in found:
                    rows = self.rows[w[0]] > 0
                    m = np.tensordot(k, w[1], 1)
                    flat, y = m[rows] - m[rows].mean(), w[2][rows]
                    a = (flat * y).sum() / (flat * flat).sum()
                    b = y.mean() - a * m[rows].mean()
                    likes.append(np.corrcoef(m[rows].ravel(), y.ravel())[0, 1])
                    w[2] = (w[2] - b) / a * self.rows[w[0]][:, None]
                if turn < 2:                             # a palavra que não casa com o borrão das outras sai
                    alive = [not (w[4] and v < WORD_LIKE) for w, v in zip(found, likes)]
                    if not any(alive):
                        alive = [True] * len(found)
            for w, ok, g in zip(found, alive, squares):
                if ok:
                    self.words.append((tile, w[0], w[1], w[2], w[3], w[5], g))
        self._solve()
        out = defaultdict(list)
        for tile, key, f, y, w, text, g in self.words:
            rows = self.rows[key] > 0
            out[key].append(np.corrcoef(np.einsum("rp,prc->rc", self.kernels[key], f)[rows].ravel(), y[rows].ravel())[0, 1])
        return {k: float(np.mean(v)) for k, v in out.items()}

    def _solve(self, without: str | None = None) -> None:
        """Os núcleos, a partir das palavras guardadas (sem as de um nome, para ele não se explicar sozinho)."""
        self._batches: list[Batch] = []
        self._drawn, self._placed, self._pairs = {}, {}, {}
        self.strips, self.base, self.kernels = {}, {}, {}
        by_tile = defaultdict(list)
        for w in self.words:
            by_tile[w[0]].append(w)
        for tile, found in by_tile.items():
            use = [w for w in found if w[5] != without] or found
            left = sum(w[6] for w in use)
            right_ = sum(w[4] * np.tensordot(w[2], w[3], ((1, 2), (0, 1))) for w in use)
            k = np.linalg.solve(left + np.eye(KERNEL + 1) * RIDGE * np.trace(left) / KERNEL, right_)
            k /= k[:KERNEL].sum()
            for key in [q for q in self.screens if q[0] == tile and len(q) == 2]:
                rows = np.tile(k, (ROWS, 1))
                mine = [w for w in use if w[1] == key]
                if mine:
                    f = np.concatenate([w[2] * w[4] ** .5 for w in mine], 2).transpose(1, 0, 2)
                    y = np.concatenate([w[3] * w[4] ** .5 for w in mine], 1)
                    left_ = f @ f.transpose(0, 2, 1) + np.eye(KERNEL + 1) * ROW_RIDGE
                    miss = np.einsum("rpc,rc->rp", f, y - np.einsum("p,rpc->rc", k, f))
                    rows = k + np.linalg.solve(left_, miss[..., None])[..., 0]
                rows = rows * self.rows[key][:, None]
                self.kernels[key] = rows
                self.strips[key] = self._blurred_letters(key, rows[:, :KERNEL])
                self.base[key] = rows[:, KERNEL].astype(np.float32)
        self.screens = {k: v for k, v in self.screens.items() if k in self.strips}

    def without(self, name: str) -> "Reader":
        """O leitor com os núcleos aprendidos sem as palavras desse nome (os encaixes são os mesmos dicionários)."""
        if not any(w[5] == name for w in self.words):
            return self
        out = self.copy()
        out.screens = {k: v for k, v in self.screens.items() if len(k) == 2}
        out.window, out.ruler, out.x, out.near = dict(self.window), dict(self.ruler), dict(self.x), dict(self.near)
        out._solve(name)
        out.add_bins()
        return out

    def copy(self) -> "Reader":
        out = Reader.__new__(Reader)
        out.__dict__.update(self.__dict__)
        return out

    def _blurred_letters(self, key, kernels: np.ndarray) -> np.ndarray:
        """(letra, linha, x): cada letra já borrada, com x na rede fina; a tinta começa em ``ink_x``."""
        font, (_, _, top, qy) = self.font, self.ruler[key]
        if self._ink is None:
            self._ink = _moved_ink(font)
        ink, wide = self._ink
        tall = ink.shape[1]
        weights = np.zeros((ROWS, 2 * KX + 1, tall))
        for r in range(ROWS):
            for a, dy in enumerate(range(-KY, KY + 1)):
                y = np.clip((r - top) * qy + 4 - dy * KSTEP + 12, 0, tall - 1.001)
                i = int(y)
                across = kernels[r, a * (2 * KX + 1):(a + 1) * (2 * KX + 1)]
                weights[r, :, i] += across * (1 - (y - i))
                weights[r, :, i + 1] += across * (y - i)
        out = weights.reshape(ROWS, -1) @ ink.reshape(ink.shape[0] * tall, -1)
        return out.reshape(ROWS, font.n, wide).transpose(1, 0, 2).astype(np.float32)

    # -------------------------------------------------------------------------------------------- o desenho e o custo

    def place(self, text: str) -> tuple[np.ndarray, np.ndarray]:
        """(as letras, onde começa a tinta de cada uma; 0 = a borda direita)."""
        key = text, self.slack.get(text), self.shift.get(text, 0.)
        out = self._placed.get(key)
        if out is None:
            f = self.font
            ii = f.ids(text)
            slack = np.array(key[1] or (0.,) * (len(text) - 1))
            steps = f.width_of[ii[:-1]] + f.right_gap[ii[:-1]] + f.left_gap[ii[1:]] - slack
            end = f.width_of[ii[-1]] + f.right_gap[ii[-1]] - f.end
            x = np.concatenate([[0.], np.cumsum(steps)])
            out = self._placed[key] = ii, x - x[-1] - end + key[2]
        return out

    def left(self, text: str) -> float:
        return self.place(text)[1][0]

    def draw(self, text: str, key) -> np.ndarray:
        """(linhas, colunas) como a tela ``key`` mostraria o texto."""
        memo = text, key, self.shift.get(text, 0.), self.slack.get(text)
        out = self._drawn.get(memo)
        if out is None:
            if len(self._drawn) > CACHE:
                self._drawn.clear()
                self._placed.clear()
            ii, places = self.place(text)
            strips, x = self.strips[key], self.x[key]
            u = (x[None] - places[:, None] + self.font.ink_x + 8.) / HALF
            k = np.floor(u).astype(int)
            part = (u - k).astype(np.float32)
            i, c = np.nonzero((k >= 0) & (k < strips.shape[2] - 1))
            a, fx = k[i, c], part[i, c]
            v = strips[ii[i], :, a] * (1 - fx)[:, None] + strips[ii[i], :, a + 1] * fx[:, None]
            r = np.zeros((len(x), ROWS), np.float32)
            np.add.at(r, c, v)
            out = self._drawn[memo] = (r + self.base[key]).T
        return out

    def _batch(self, shots: list[Shot]) -> Batch:
        for b in self._batches:
            if len(b.shots) == len(shots) and all(x is y for x, y in zip(b.shots, shots)):
                return b
        b = Batch(self, shots)
        self._batches.insert(0, b)
        del self._batches[4:]
        return b

    def price(self, text: str) -> float:
        """O preço da escrita: por letra, da vizinhança delas, de começar sem letra e do 2º ponto."""
        ii = [self.font.index[c] for c in text]
        v = LETTER_PRICE * len(text) + float(sum(self.prices[a, b] for a, b in zip(ii, ii[1:]))) + DOT_PRICE * max(0, text.count(".") - 1)
        return v + (0 if text[0].isalpha() else FIRST_PRICE)

    def cost(self, shots: list[Shot], text: str) -> float:
        """O custo da grafia nos recortes, com as molas dos vãos e o preço da escrita."""
        slack, index = self.slack.get(text) or (), self.font.index
        springs = (END_SPRING * self.shift.get(text, 0.) ** 2
                   + GAP_SPRING * float(sum(x * x * self.font.spring[index[a], index[b]]
                                            for x, a, b in zip(slack, text, text[1:]) if x)))
        return (self._batch(shots).cost(self, text) if shots else 0.) + springs + self.price(text)

    def distance(self, shots: list[Shot], a: str, b: str) -> float:
        return self._batch(shots).distance(self, a, b)

    def fit(self, shots: list[Shot], text: str, passes: int = 2) -> float:
        """Acerta a borda e os vãos do texto (ficam em ``shift`` e ``slack``) e devolve o custo."""
        n = len(text) - 1
        slack = list(self.slack.get(text) or (0.,) * n)
        self.slack[text] = tuple(slack)
        cost = self.cost(shots, text)

        def put(i: int, v: float) -> None:
            if i < 0:
                self.shift[text] = v
            else:
                slack[i] = v
                self.slack[text] = tuple(slack)

        for _ in range(passes):
            moved = False
            for i in [-1] + list(range(n - 1, -1, -1)):
                best, to = cost, None
                for d in (-GAP_STEP, GAP_STEP):
                    was = self.shift.get(text, 0.) if i < 0 else slack[i]
                    if abs(was + d) > GAP_MAX:
                        continue
                    put(i, was + d)
                    now = self.cost(shots, text)
                    put(i, was)
                    if now < best - 1:
                        best, to = now, was + d
                if to is not None:
                    moved, cost = True, best
                    put(i, to)
            if not moved:
                break
        return cost

    def renorm(self, shots: list[Shot], text: str) -> list[Shot]:
        """Os recortes com o contraste, o fundo e o ruído acertados por esta grafia."""
        out = []
        for o in shots:
            m, x = self.draw(text, o.key), self.x[o.key]
            inside = self.near[o.key] & (x >= self.left(text) - MARGIN)
            rows = self.rows[o.key] > 0
            part = m[rows][:, inside]
            mean = part.mean()
            flat = part - mean
            y = o.y[None][:, rows][:, :, inside]
            a = np.clip(np.tensordot(y, flat, 2) / ((flat * flat).sum() + 1e-9), *CONTRAST)
            b = y.mean((1, 2)) - a * mean
            y = (o.y - b[0]) / a[0] * self.rows[o.key][:, None]
            out.append(Shot(y, o.key, max(MIN_NOISE, float(((y - m)[rows][:, inside] ** 2).mean())), o.n))
        return out

    # -------------------------------------------------------------------------------------------- a busca letra por letra

    def _splat(self, key, v: np.ndarray) -> np.ndarray:
        """As colunas da tela postas na rede fina, que começa em ``x0 - ink_x - 8``."""
        near = self.near[key]
        u = (self.x[key][near] - self.x0 + self.font.ink_x + 8.) / HALF
        i = np.floor(u).astype(int)
        part = u - i
        v = np.atleast_2d(v)[:, near]
        out = np.zeros((v.shape[0], self.places + self.strips[key].shape[2] + 2))
        for r in range(v.shape[0]):
            out[r] += np.bincount(i, v[r] * (1 - part), out.shape[1]) + np.bincount(i + 1, v[r] * part, out.shape[1])
        return out

    def _overlaps(self, key) -> tuple[np.ndarray, np.ndarray]:
        """(a soma dos quadrados de cada letra em cada lugar; a do produto de duas vizinhas, a segunda à direita da primeira)."""
        if key not in self._pairs:
            f, strips = self.font, self.strips[key]
            wide = strips.shape[2]
            ones = self._splat(key, np.ones(len(self.x[key])))[0]
            win = np.lib.stride_tricks.sliding_window_view(ones, wide)[:self.places].astype(np.float32)
            alone = (strips * strips).sum(1) @ win.T
            both = np.zeros((f.n, f.n, wide), np.float32)
            for i in range(f.n):
                for j in range(f.n):
                    d = int(round((f.width_of[i] + f.right_gap[i] + f.left_gap[j]) / HALF))
                    if d < wide:
                        both[i, j, d:] = np.einsum("rx,rx->x", strips[i][:, d:], strips[j][:, :wide - d])
            self._pairs[key] = alone, (both.reshape(-1, wide) @ win.T).reshape(f.n, f.n, -1)
        return self._pairs[key]

    def _tables(self, shots: list[Shot]) -> tuple:
        """O que a busca soma: (ganho de cada letra em cada lugar, sobreposição de vizinhas, pixels do texto até aqui, o que sobra
        à esquerda de onde o nome começa)."""
        gain = alone = both = 0
        text, free = np.zeros(self.places), np.zeros(self.places)
        for o in shots:
            weight = 1 / o.noise
            near, rows = self.near[o.key], self.rows[o.key] > 0
            y = (o.y - self.base[o.key][:, None]) * self.rows[o.key][:, None]
            strips = self.strips[o.key]
            win = np.lib.stride_tricks.sliding_window_view(self._splat(o.key, y), strips.shape[2], axis=1)[:, :self.places]
            gain = gain + weight * sum(strips[:, r] @ win[r].T for r in range(ROWS))
            a, b = self._overlaps(o.key)
            alone = alone + weight * a
            both = both + np.float32(weight) * b
            at = np.clip(np.round((self.x[o.key][near] - self.x0) / HALF).astype(int), 0, self.places - 1)
            np.add.at(text, at, weight * (y[:, near] ** 2).sum(0))
            np.add.at(free, at, ((o.y[rows][:, near] - FREE) ** 2).sum(0) / FREE_VAR + int(rows.sum()) * np.log(FREE_VAR / o.noise))
        text = np.cumsum(text)
        gap = np.cumsum(free) - text
        best = np.minimum.accumulate(gap)
        margin = int(MARGIN / HALF)
        rest = np.array([text[-1] + min(0., best[max(0, i - margin)]) for i in range(self.places)])
        return 2 * gain - alone, both, text, rest

    def _search(self, tables: tuple, top: int, longest: int = 20) -> list[tuple]:
        """As ``top`` melhores grafias: (nota, texto, borda, vãos). Da direita para a esquerda, meio px por vez; em cada lugar e
        letra ficam as ``PER_STATE`` melhores."""
        gain, both, text, rest = tables
        f, n, last = self.font, self.font.n, self.places - 1
        letters = np.arange(n)
        score = [[[-1e18] * PER_STATE for _ in range(n)] for _ in range(self.places)]
        back = {}

        def snap(x):
            return np.clip(np.round((x - self.x0) / HALF).astype(int), -1, last)

        def put(at: int, c: int, v: float, came) -> None:
            r = score[at][c]
            low = min(r)
            if v > low:
                k = r.index(low)
                r[k] = v
                back[(at, c, k)] = came

        ends = -f.width_of - (f.right_gap - f.end)
        for d in JUMPS:
            at = snap(ends + d)
            v = gain[letters, at] - LETTER_PRICE - END_SPRING * d * d
            for c in range(n):
                put(int(at[c]), c, float(v[c]), (None, d))
        steps = -f.left_gap[:, None] - f.right_gap[None] - f.width_of[None]
        prices, springs = GAP_SPRING * np.array(JUMPS) ** 2, f.spring.T
        done, bound = [], -1e18
        for at in range(last, -1, -1):
            flat = np.array(score[at]).ravel()
            best = flat.max()
            if best < -1e17:
                continue
            o = np.argpartition(-flat, PER_PLACE)[:PER_PLACE]
            o = o[flat[o] > best - WORSE]
            done += [(flat[j] - rest[at], at, j // PER_STATE, j % PER_STATE) for j in o]
            if best + text[at] < bound - 20 * WORSE:
                continue
            bound = max(bound - TIGHTEN, best + text[at])
            c, k = o // PER_STATE, o % PER_STATE
            base = self.net[at] + steps[c]
            to = np.concatenate([snap(base + d) for d in JUMPS])
            inside = np.maximum(to, 0)
            cc, pull = np.tile(c, len(JUMPS)), np.repeat(prices, len(o))
            total = (np.tile(flat[o], len(JUMPS))[:, None] + gain[letters[None], inside]
                     - 2 * both[letters[None], cc[:, None], inside] - LETTER_PRICE - self.prices[:, cc].T
                     - pull[:, None] * springs[cc])
            total[(to <= 0) | (to >= at)] = -1e9
            keep = np.argpartition(-total, min(PER_LETTER, len(total) - 1), 0)[:PER_LETTER]
            values = np.take_along_axis(total, keep, 0)
            keep[values < values.max(0) - WORSE] = -1
            place = np.take_along_axis(to, keep, 0).T.tolist()
            came = [((at, int(x), int(y)), d) for d in JUMPS for x, y in zip(c, k)]
            for a, (picks, tops) in enumerate(zip(keep.T.tolist(), values.T.tolist())):
                for m, i in enumerate(picks):
                    if i >= 0 and tops[m] > -1e8:
                        put(place[a][m], a, tops[m], came[i])
        done.sort(key=lambda z: -z[0])
        out, seen = [], set()
        for v, at, c, k in done[:top * 8] if longest < 99 else done[:top]:
            chars, gaps, state = [], [], (at, int(c), int(k))
            while state is not None:
                chars.append(f.chars[state[1]])
                state, d = back[state]
                gaps.append(d)
            word = "".join(chars)
            if word in seen or len(word) > longest:
                continue
            seen.add(word)
            out.append((v, word, gaps[-1], tuple(gaps[:-1])))
            if len(out) >= top:
                break
        return out or (self._search(tables, top, 99) if longest < 99 else [])

    def decode(self, shots: list[Shot], turns: int = 3, top: int = 30, fine: int = 6) -> tuple[list[tuple[float, str]], list[Shot]]:
        """([(custo, grafia), da melhor para a pior], os recortes acertados pela melhor)."""
        pool, last = [], None
        for turn in range(turns):
            found = self._search(self._tables(shots), top)
            for _, t, d, gaps in found:
                if t not in self.slack:
                    self.shift[t], self.slack[t] = d, gaps
            got = sorted({(self.cost(shots, t), t) for t in [t for _, t, _, _ in found] + pool})
            got = sorted([(self.fit(shots, t), t) for _, t in got[:fine]] + got[fine:])
            pool = list(dict.fromkeys(t for _, t in got[:12]))
            best = got[0][1]
            shots = self.renorm(shots, best)
            if turn and best == last:
                break
            last = best
        got = sorted((self.cost(shots, t), t) for _, t in got)
        return sorted([(self.fit(shots, t), t) for _, t in got[:fine]] + got[fine:]), shots
