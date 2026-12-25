"""A grafia de um nick do kill feed da grade, letra por letra (``nomegrade``).

``spell`` parte das leituras de ``Reader.decode`` e troca letras enquanto a imagem explica melhor o nome: uma letra, duas
vizinhas, duas no lugar de uma ("rn" e "m") e uma a mais ou a menos no começo. Depois decide as letras de desenho parecido.

A POSIÇÃO de uma letra contra outra é quanto o custo muda com a troca, dividido por quanto devia mudar se a primeira fosse a
certa: 1 é a letra certa, 0 é empate, -1 é a outra. O limiar de cada par (``PAIR``) foi medido em nicks que o próprio jogo
mostra grandes (a tela única da mesma partida). A posição a menos de ``DOUBT`` do limiar é uma letra em dúvida.

Quando a imagem quase não separa l, i e I, desempata a frequência das letras em palavras comuns do inglês (``assets/
feed_ingles.npz``: só trigramas de letras, nenhum nome).
"""

from __future__ import annotations

import itertools
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from .feedleitor import GAP_MAX, Reader, Shot
from .feedletras import Font

ENGLISH_FILE = Path(__file__).resolve().parent / "assets" / "feed_ingles.npz"

SHOTS = 18                          # os melhores recortes médios de cada lado
START, NEAR, PAIRED = 10, 9, 7      # as leituras de partida; as vizinhas de cada letra; as de cada uma de duas vizinhas
MORE = 80.                          # o que uma letra a mais tem de ganhar
SURE = 1.3                          # a troca que sem acerto nenhum já perde disto não é olhada
# as letras de desenho parecido, que são sempre tentadas umas no lugar das outras
ALIKE = ("Il1i", "0ODQ", "aeo", "ceo", "B8R", "S58", "Z2z", "hb", "uno", "gq9", "vy", "G6C", "ft")
# a posição em que a 1ª letra passa a valer no lugar da 2ª: 0 é o empate de custo, 1 o que se espera dela
PAIR = {("8", "6"): .4, ("8", "3"): .3, ("0", "6"): .4, ("9", "6"): .4, ("l", "i"): .38, ("I", "l"): .5, ("I", "i"): .7,
        ("I", "1"): .5, ("e", "a"): .6, ("8", "B"): .55, ("0", "O"): .54, ("0", "D"): .1, ("5", "S"): .25, ("o", "a"): .3,
        ("s", "a"): .37, ("c", "e"): .14, ("c", "o"): .1, ("f", "t"): .13, ("b", "h"): .18, ("u", "o"): .3, ("R", "P"): .2,
        ("v", "y"): .2, ("T", "1"): .2, ("O", "D"): -.4, ("O", "C"): -.35, ("G", "0"): -.35, ("G", "C"): -.3, ("G", "6"): 0.,
        ("P", "F"): -.3, ("D", "B"): .4, ("S", "8"): 0., ("r", "i"): -.3, ("n", "o"): .2, ("t", "l"): -.3}
# ... e o mesmo com duas letras no lugar de uma
PAIR_LONG = {("rn", "m"): .7, ("ni", "m"): .3, ("ri", "n"): .2, ("I.", "L"): .3, ("l.", "L"): .3}
LONG = (("n", "ri"), ("m", "rn"), ("m", "ni"), ("d", "cl"), ("w", "vv"), ("h", "li"), ("u", "ii"), ("N", "IV"), ("ll", "u"),
        ("rr", "n"), ("nn", "rm"))
WIDE, THIN = "EFBRHNKD0856", .3     # duas letras finas (Ii) lidas no lugar de uma destas, e o limiar disso
WIDE_BY_3 = WIDE + "9"              # ... e três (iii), quando a tela é mais borrada
ENGLISH, ENGLISH_MAX = .05, 6.      # o desempate do l, i e I: peso por unidade de log, e teto
INNER_I = .4                        # um I maiúsculo no meio de minúsculas
ZERO_DIGIT, ZERO_LETTER = .3, .15   # o zero é ao lado de algarismo, o O é entre letras
DOUBLE_I = .8                       # "ii" quase não existe
DOUBT = .12
MIN_CHANGE = 20.                    # o que se espera de uma troca (o custo), no mínimo


@lru_cache(maxsize=1)
def _trigrams() -> np.ndarray:
    with np.load(ENGLISH_FILE) as z:
        return z["p"]


@lru_cache(maxsize=4096)
def english(text: str) -> float:
    """O quanto as letras seguidas do nick são comuns em inglês (log da probabilidade). Sinal, algarismo e maiúscula separam os
    pedaços; a sigla em maiúsculas não conta."""
    p, v = _trigrams(), 0.
    for part in re.findall(r"[A-Z]?[a-z]+", text):
        q = [0, 0] + [ord(c) - 96 for c in part.lower()] + [0]
        v += float(sum(p[a, b, c] for a, b, c in zip(q, q[1:], q[2:])))
    return v


def neighbours(font: Font) -> dict[str, list[str]]:
    """As letras de desenho parecido de cada letra (pela fonte), da mais parecida para a menos."""
    def flat(images) -> np.ndarray:
        return np.stack([cv2.GaussianBlur(im, (0, 0), 3.5) for im in images]).reshape(font.n, -1)

    base = flat(font.ink)
    far = ((base[:, None] - base[None]) ** 2).sum(2)
    for d in (-3, 3):
        moved = flat([cv2.warpAffine(g, np.float32([[1, 0, d], [0, 1, 0]]), (g.shape[1], g.shape[0])) for g in font.ink])
        far = np.minimum(far, ((base[:, None] - moved[None]) ** 2).sum(2))
    np.fill_diagonal(far, 1e9)
    out = {font.chars[i]: [font.chars[j] for j in np.argsort(far[i])[:NEAR]] for i in range(font.n)}
    for group in ALIKE:
        for a in group:
            if a in out:
                out[a] += [b for b in group if b != a and b not in out[a] and b in out]
    return out


@dataclass
class Spelled:
    """Uma grafia e o quanto cada letra dela é segura."""

    text: str
    rivals: dict[int, tuple[float, str, float]] = field(default_factory=dict)    # posição -> (custo a mais, a rival, margem)
    # as letras em dúvida: (posição, a outra letra, margem); com -1, a outra grafia inteira (duas letras no lugar de uma)
    doubts: list[tuple[int, str, float]] = field(default_factory=list)
    # o que a imagem e a escrita dizem de cada letra: (posição, a outra letra, margem só da imagem, o que a escrita soma)
    looks: list[tuple[int, str, float, float]] = field(default_factory=list)
    shots: list[Shot] = field(default_factory=list)


def best_shots(shots: list[Shot], most: int = SHOTS) -> list[Shot]:
    return sorted(shots, key=lambda o: -min(o.n, 12) / o.noise)[:most]


def swap(reader: Reader, text: str, i: int, n: int, new: str) -> str:
    """``text`` com as ``n`` letras a partir de ``i`` trocadas por ``new``. O resto do nome fica onde estava: os vãos vizinhos
    absorvem a diferença de largura, até o limite."""
    out = text[:i] + new + text[i + n:]
    slack = list(reader.slack.get(text) or (0.,) * (len(text) - 1))
    q = len(new)
    slack = slack[:i] + (slack[i:i + n - 1] if q == n else [0.] * (q - 1)) + slack[i + n - 1:]
    reader.shift[out] = reader.shift.get(text, 0.)
    if len(slack) != len(out) - 1:
        slack = (slack + [0.] * len(out))[:len(out) - 1]
    reader.slack[out] = tuple(slack)
    if i > 0:
        d = reader.left(text) - reader.left(out)
        gaps = list(range(i - 1, min(i + q, len(out) - 1)))
        for j in gaps:
            slack[j] = float(np.clip(slack[j] + d / len(gaps), -GAP_MAX, GAP_MAX))
        reader.slack[out] = tuple(slack)
    return out


def _regroup(reader: Reader, text: str) -> list[tuple[str, int, str, str]]:
    """As grafias com duas letras (ou três finas) no lugar de uma, e o contrário: [(grafia, posição, o que sai, o que entra)]."""
    out = []
    for a, b in LONG:
        for p, q in ((a, b), (b, a)):
            i = text.find(p)
            while i >= 0:
                if len(text) - len(p) + len(q) >= 2:
                    out.append((swap(reader, text, i, len(p), q), i, p, q))
                i = text.find(p, i + 1)
    for x in re.finditer(r"(?=([Ii1l]{2}))", text):
        if "I" in x[1] and len(text) > 2:
            out += [(swap(reader, text, x.start(), 2, z), x.start(), x[1], z) for z in WIDE]
    for x in re.finditer(r"(?=([Ii1l]{3}))", text):
        out += [(swap(reader, text, x.start(), 3, z), x.start(), x[1], z) for z in WIDE_BY_3]
    for x in re.finditer(r"[Il1]\.(?![A-Za-z0-9])", text):       # (o ponto que não abre sigla: um L)
        out.append((swap(reader, text, x.start(), 2, "L"), x.start(), x[0], "L"))
    return list(dict.fromkeys(out))


def _first_letters(reader: Reader, text: str, shots: list[Shot], n: int = 3) -> list[str]:
    """As melhores grafias com uma letra a mais no começo, e a sem a primeira letra."""
    slack = tuple(reader.slack.get(text) or (0.,) * (len(text) - 1))
    found = []
    for c in reader.font.chars:
        if c != ".":
            u = c + text
            reader.slack[u], reader.shift[u] = (0.,) + slack, reader.shift.get(text, 0.)
            found.append((reader.cost(shots, u), u))
    out = [u for _, u in sorted(found)[:n]]
    if len(text) > 3 and text[1] != ".":
        reader.slack[text[1:]], reader.shift[text[1:]] = slack[1:], reader.shift.get(text, 0.)
        out.append(text[1:])
    return out


def _none(text: str) -> tuple:
    return (0.,) * (len(text) - 1)


def _threshold(a: str, b: str) -> float:
    return PAIR[(a, b)] if (a, b) in PAIR else -PAIR.get((b, a), 0.)


def _paired(a: str, b: str) -> bool:
    return (a, b) in PAIR or (b, a) in PAIR


def _writing(a: str, u: str, i: int) -> float:
    """O que a escrita diz da troca da letra ``i`` (``a`` -> ``u``), na unidade da posição."""
    x, z = a[i], u[i]
    if x in "liI" and z in "liI":
        return ENGLISH * float(np.clip(english(a) - english(u), -ENGLISH_MAX, ENGLISH_MAX))
    if x + z in ("0O", "O0"):
        d = ZERO_DIGIT if any(c.isdigit() for c in a[max(0, i - 1):i] + a[i + 1:i + 2]) else -ZERO_LETTER
        return d if x == "0" else -d
    if "I" in (x, z) and i and a[i - 1].islower():
        return -INNER_I if x == "I" else INNER_I
    return 0.


class _Work:
    """Um nome sendo lido: o leitor e os recortes de agora."""

    def __init__(self, reader: Reader, shots: list[Shot], near: dict):
        self.reader, self.shots, self.near = reader, shots, near
        self._fresh: dict = {}

    # -------------------------------------------------------------------------------------------- trocar enquanto melhora

    def climb(self, base: str, laps: int = 6) -> str:
        """Troca letras enquanto o custo desce."""
        rd = self.reader
        for _ in range(laps):
            shots = self.shots = rd.renorm(self.shots, base)
            at = rd.fit(shots, base)

            def fitted(tries, n: int) -> tuple[float, str] | None:
                """A melhor das ``n`` melhores trocas, com os vãos acertados, se ganha."""
                tries.sort()
                best = sorted((rd.fit(shots, x[-1]) - at, *x[1:]) for x in tries[:n])
                return (best[0][0], best[0][-1]) if best and best[0][0] < 0 else None

            longer = []
            tries = [(rd.cost(shots, u) - at, i, z, u) for i, x in enumerate(base) for z in self.near[x]
                     for u in [swap(rd, base, i, 1, z)]]
            for u, *_ in _regroup(rd, base):
                rd.fit(shots, u, 1)
                longer.append((rd.fit(shots, u, 1) - at + MORE * (len(u) - len(base)), u))
            for u in _first_letters(rd, base, shots):
                longer.append((rd.fit(shots, u) - at + MORE * (len(u) - len(base)), u))
            better = min((x for x in longer if x[0] < 0), default=None)
            if better is None:
                better = fitted(tries, 8)
            if better is None:                           # duas letras vizinhas de uma vez (FT por P1, hi por ls)
                better = fitted([(rd.cost(shots, u) - at, i, a + b, u) for i in range(len(base) - 1)
                                 for a in self.near[base[i]][:PAIRED] for b in self.near[base[i + 1]][:PAIRED]
                                 for u in [swap(rd, base, i, 2, a + b)]], 12)
            if better is None:                           # qualquer letra em qualquer lugar
                better = fitted([(rd.cost(shots, u) - at, i, z, u) for i, x in enumerate(base) for z in rd.font.chars
                                 if z != x and z not in self.near[x] and "." not in (x, z)
                                 for u in [swap(rd, base, i, 1, z)]], 8)
            if better is None:
                break
            base = better[1]
        return base

    # -------------------------------------------------------------------------------------------- a posição de uma troca

    def _fit(self, text: str, slack: tuple, shift: float) -> tuple[float, tuple, float]:
        rd = self.reader
        rd.slack[text], rd.shift[text] = slack, shift
        return rd.fit(self.shots, text, 3), rd.slack[text], rd.shift[text]

    def _keep(self, text: str, fit: tuple) -> None:
        self.reader.slack[text], self.reader.shift[text] = fit[1:]

    def _from_zero(self, text: str) -> tuple[float, tuple, float]:
        """O encaixe que parte de nenhum aperto (o herdado de outra grafia pode ter ficado preso)."""
        rd, key = self.reader, (id(self.shots), text)
        if key not in self._fresh:
            slack, shift = rd.slack.get(text), rd.shift.get(text, 0.)
            self._fresh[key] = self.shots, self._fit(text, _none(text), 0.)
            rd.slack[text], rd.shift[text] = slack or _none(text), shift
        return self._fresh[key][1]

    def position(self, a: str, i: int, out: str, new: str) -> tuple[float, float]:
        """(a posição de ``out``, as letras de ``a`` a partir de ``i``, sobre ``new``, com o encaixe justo dos dois lados; o que a
        escrita soma a ela)."""
        rd = self.reader
        fit_a = min(self._fit(a, rd.slack.get(a) or _none(a), rd.shift.get(a, 0.)), self._from_zero(a))
        self._keep(a, fit_a)
        u = swap(rd, a, i, len(out), new)
        fit_u = min(self._fit(u, rd.slack[u], rd.shift[u]), self._from_zero(u))
        self._keep(u, fit_u)
        swap(rd, u, i, len(new), out)
        fit_a = min(fit_a, self._fit(a, rd.slack[a], rd.shift[a]))
        self._keep(a, fit_a)
        self._keep(u, fit_u)
        v = ((fit_u[0] - rd.price(u)) - (fit_a[0] - rd.price(a))) / max(MIN_CHANGE, rd.distance(self.shots, a, u))
        return v, _writing(a, u, i) if len(out) == len(new) == 1 else 0.

    def hopeless(self, a: str, i: int, new: str, threshold: float) -> bool:
        """Sem acertar nada já dá para ver que a troca perde de muito."""
        rd, shots = self.reader, self.shots
        u = swap(rd, a, i, 1, new)
        return (((rd.cost(shots, u) - rd.price(u)) - (rd.cost(shots, a) - rd.price(a)))
                / max(MIN_CHANGE, rd.distance(shots, a, u)) > threshold + SURE)

    def regroup_margin(self, a: str, i: int, out: str, new: str) -> float:
        if len(out) > len(new):
            limit = PAIR_LONG.get((out, new), THIN if new in WIDE_BY_3 and set(out) <= set("Ii1l") else 0.)
        else:
            limit = -PAIR_LONG.get((new, out), 0.)
        return self.position(a, i, out, new)[0] - limit

    # -------------------------------------------------------------------------------------------- as letras parecidas

    def settle(self, base: str) -> str:
        """Os pares de ``PAIR``, um a um, até nada mudar."""
        for _ in range(3):
            before = base
            for i in range(len(base)):
                for a, b in PAIR:
                    x = base[i]
                    if x in (a, b):
                        z = b if x == a else a
                        limit = _threshold(x, z)
                        if not self.hopeless(base, i, z, limit) and sum(self.position(base, i, x, z)) < limit:
                            base = base[:i] + z + base[i + 1:]
            if base == before:
                break
        return base

    def regroup(self, base: str) -> str:
        """Duas letras no lugar de uma, e o contrário."""
        for _ in range(3):
            best = min([(self.regroup_margin(base, i, p, q), u) for u, i, p, q in _regroup(self.reader, base)] or [(1., "")])
            if best[0] >= 0:
                break
            base = best[1]
        return base

    def runs(self, base: str) -> str:
        """l e i vizinhos (illa, ili): todas as combinações de uma vez."""
        rd = self.reader
        for x in list(re.finditer("[li]{2,4}", base)):
            i, n = x.start(), len(x[0])
            size = np.mean([max(MIN_CHANGE, rd.distance(self.shots, base, swap(rd, base, k, 1, "l" if base[k] == "i" else "i")))
                            for k in range(i, i + n)])
            tries = []
            for z in map("".join, itertools.product("li", repeat=n)):
                u = swap(rd, base, i, n, z) if z != x[0] else base
                v = self._fit(u, rd.slack[u], rd.shift.get(u, 0.))
                self._keep(u, v)
                tries.append(((v[0] - rd.price(u)) / size + PAIR[("l", "i")] * z.count("l")
                              + DOUBLE_I * sum(a == b == "i" for a, b in zip(z, z[1:])), english(u), u))
            top = max(t[1] for t in tries)
            base = min((t[0] + ENGLISH * min(ENGLISH_MAX, top - t[1]), t[2]) for t in tries)[1]
        return base

    def finish(self, base: str) -> Spelled:
        """A última volta: a letra que ainda perde é trocada, e as que ficam por pouco são anotadas."""
        rd = self.reader
        for _ in range(3):
            shots = self.shots = rd.renorm(self.shots, base)
            at = rd.fit(shots, base)
            rivals, doubts, looks, best = {}, [], [], None
            tries = sorted((rd.cost(shots, u) - at, i, z, u) for i, x in enumerate(base) for z in self.near[x]
                           for u in [swap(rd, base, i, 1, z)])
            for v, i, z, u in tries[:8] + [x for x in tries[8:] if _paired(base[x[1]], x[2])]:
                limit = _threshold(base[i], z)
                if self.hopeless(base, i, z, limit):
                    continue
                image, writing = self.position(base, i, base[i], z)
                m = image + writing - limit
                looks.append((i, z, round(float(image - limit), 3), round(float(writing), 3)))
                run = base[i] + z in ("li", "il") and any(c in "li" for c in base[max(0, i - 1):i] + base[i + 1:i + 2])
                if m < -.03 and (best is None or m < best[0]) and not run:
                    best = m, u
                if i not in rivals or m < rivals[i][2]:
                    rivals[i] = round(float(v)), z, round(float(m), 2)
                if m < DOUBT:
                    doubts.append((i, z, round(float(m), 2)))
            if best is None:
                break
            base = best[1]
        for u, i, p, q in _regroup(rd, base):
            m = self.regroup_margin(base, i, p, q)
            if m < DOUBT:
                doubts.append((-1, u, round(float(m), 2)))
        return Spelled(base, rivals, doubts, looks, shots)


def spell(reader: Reader, right: list[Shot], left: list[Shot], near: dict, tries: list[str]) -> Spelled:
    """A grafia de um nome. ``right``: os recortes com o nome na borda direita (as mortes dele); ``left``: os com o nome no meio
    da linha (as kills dele); ``tries``: as leituras de partida."""
    tries = list(tries)
    for t in [t for t in tries if t.count(".") > 1]:     # (l.l no meio de um nick: um U)
        x = re.search(r"[liI1]\.[liI1]", t)
        if x:
            reader.slack.setdefault(t, _none(t))
            tries.append(swap(reader, t, x.start(), 3, "U"))
    shots = best_shots(right) + best_shots(left)
    tries = list(dict.fromkeys(tries))
    base = min(tries, key=lambda t: reader.cost(shots, t))
    for t in tries:
        reader.slack.setdefault(t, _none(t))
    for _ in range(2):
        shots = reader.renorm(shots, base)
        best = sorted((reader.cost(shots, t), t) for t in tries)[:START]
        base = min((reader.fit(shots, t), t) for _, t in best)[1]
    work = _Work(reader, shots, near)
    return work.finish(work.runs(work.regroup(work.settle(work.climb(base)))))
