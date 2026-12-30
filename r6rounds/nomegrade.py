"""Lê do kill feed da GRADE o nome do adversário de cada kill e de cada morte nossa, com a sigla do time ("Kyno.DZ").

Na grade a letra do kill feed tem de 4 a 6 px, e o OCR não lê os nicks. Este módulo lê desenhando: para cada grafia possível,
monta a imagem que aquela tela mostraria (``feedletras``) e fica com a que explica os recortes (``feedleitor``, ``feedgrafia``).

NENHUM NOME VEM PRONTO: cada vídeo descobre os 5 adversários dele, só com os recortes dele. De um vídeo para outro o mesmo
jogador pode trocar de nick. O que o módulo sabe antes são os NOSSOS nicks, o desenho das letras do jogo, um aviso fixo do kill
feed e as regras de escrita (letras comuns do inglês, um ponto só, a sigla no fim). Os passos:

1. ``feedletras.rulers`` e ``Reader.learn``: a borda, o tamanho e o borrão da letra em cada tela, pelos nossos nicks e pelo aviso;
2. ``_Finder``: as nossas kills são juntadas pela imagem do nome do morto (cada grupo é um adversário), cada grupo é lido, e cada
   nome é lido de novo com todas as linhas dele, kills e mortes. As letras ficam as mesmas no vídeo inteiro;
3. ``assign``: cada kill e cada morte escolhe entre os nomes achados, com folga e acordo entre as telas;
4. ``game_rules``: 5 jogadores por mapa, uma morte por round, e morto não mata;
5. ``trusted``: o nome mal lido não sai.

NA DÚVIDA, "?": nome errado é pior que "?". O nome é só saída: nenhuma kill, morte ou hora muda por causa dele.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from itertools import combinations

import cv2
import numpy as np

from .feedgrafia import Spelled, neighbours, spell
from .feedleitor import BINS, FREE, MARGIN, ROWS, Reader, Shot, writing_prices
from .feedletras import ROW_MIN, Font, Y0, Y1, letters, notices, rulers

UNKNOWN = "?"
KILL, DEATH = "kill", "morte"

# os nossos nicks como o jogo escreve; o vídeo em que um deles está diferente mostra qual é (``_own_nicks``)
OURS = {"Atom": "Atom.100T", "GMZ": "GMZ.100T", "Hotancold": "Hotancold.100T", "Kason": "Kason.100T", "Spiritz": "SpiriTz.100T"}

NOISE = (.006, .012), .03           # o ruído de um recorte médio: o da fileira de baixo e o das outras, e o que cai com a quantidade
FLAT = 4.                           # recorte com menos contraste que isto não mostra letra
GROUP = 3                           # lances para um grupo valer
GROUPS = 9                          # grupos lidos
CUTS = (.65, .6, .55, .5, .45, .4, .35, .3, .25)            # a semelhança que junta dois lances: a mais exigente que cobre...
COVER, MOST_GROUPS = .85, 8         # ... esta parte deles, com até tantos grupos
LEFTOVER_CUT = .45
COMPARE = 150.                      # quanto do nome é comparado, à esquerda da borda (px do desenho)
EXPLAINED = .88, .06                # o grupo que um nome já lido explica assim, e com esta folga, não é lido
MIN_LIKE, AGREE, GAP, OTHER = .6, .8, 25., 20.   # a semelhança mínima; o acordo entre recortes; a folga; a linha de outro dos nossos
GOOD_LIKE = .75                     # o nome tem de casar isto...
BELOW_OURS = {KILL: -.08, DEATH: -.10}           # ... e quase tão bem quanto o nosso nick no mesmo recorte
SURE_LETTER, WORDS = 200., 4        # (o que se reaprende com os nomes lidos)
TAG_COST, TAG_LENGTH = 150., 2      # a sigla lida diferente (até tantas letras a mais) custa menos que isto: é a mesma do time
ROW_FEW, FEW_SCREENS = 2, 3         # ``_short_screens``: recortes do mesmo nick nosso para medir a tela, e quantas telas por round
OWN_LIKE = .86                      # o nosso nick que casa menos que isto está escrito de outro jeito neste vídeo
OWN_GAIN = .15                      # ... e na imagem borrada, em que nem o nick certo chega a 0,9, o lido tem de casar tanto assim a mais
                                    # (FaZe 5/3, "Kason.SSG": 0,59 com o de sempre e 0,89 com o lido; os outros nossos, 0,88 a 0,90)
SCREEN_LIKE = .86                   # a tela em que nem as palavras conhecidas casam isto não é lida

SWITCH, FAR_BETTER = 3., 2.5        # morto que mata depois de tantos segundos; a leitura que vale tantas vezes a outra
TWICE, TWICE_SHARE = 4, .2          # rounds em que o mesmo nome morre 2 vezes: são dois jogadores
REPEAT = 1., 3.5                    # a mesma linha contada duas vezes pelo programa: de tanto a tanto tempo
REPEAT_GAP, REPEAT_AGREE = 75., .99
AFTER_GAP = 50.                        # com os dois nomes lidos assim, ele morreu e matou depois: uma armadilha ou uma granada dele
TEAM = 5

WEAK, VOID, FIRM = .35, .15, .5     # a letra que ganha da 2ª opção por menos que isto é fraca; quase nada; firme
FREE_PAIRS = ({*"liI1jt"}, {*"0O"})   # (as de desenho igual não contam)
BAD_VIDEO, CHANGED, SAME = .2, .35, .13          # a leitura do vídeo é ruim; o nome mudou demais entre as leituras; quase não mudou
MOVED, FIRMER = .2, .6              # o nome que mudou mais que isto só vale com todas as letras ganhando por isto

IMAGE_SURE = .12                    # a letra que a imagem prefere por menos que isto está em dúvida
SAME_DRAWING = {*"Il"}              # (estas têm o mesmo desenho: ``written``)
MOST_DOUBTS = 2                     # letras em dúvida num nome que ainda sai

LIST_COST, LIST_TIMES, LIST_GAP = 40., 4., 150.  # a grafia de fora só entra se a imagem a aceita, e só a ela
KNOWN = 2                           # ``closed``: tantos nomes do lobby reconhecidos no feed dizem que ele é o deste time
NEARLY = .75                        # ... e a grafia dele que explica a imagem quase tanto assim quanto a lida é a do mesmo jogador
MOST_CROPS = 4                      # ... e tantos recortes de cada kill dizem quem morreu nela
DEATH_REACH, ROUND_REACH, SAME_LINES = 4., 3., 3.            # a morte sem linha é procurada até tantos segundos
VICTIM_LIKE = .8


@dataclass
class Event:
    """Uma kill ou uma morte nossa: quem dos nossos, em que mapa e round, o segundo do vídeo e as linhas do feed dela."""

    kind: str
    who: str
    game: int
    round_no: int
    t: float | None = None
    lines: list[tuple[int, int]] = field(default_factory=list)       # [(tela, índice da linha)]
    teaches: bool = True             # (0.17.65) False: recebe o nome no fim, mas não ajuda a descobrir os nomes (``read``)


@dataclass
class Feed:
    """Os recortes do kill feed de um vídeo (``killfeed.line_crops``) e a hora de cada linha."""

    crops: np.ndarray                # (n, 19, 286)
    line_of: np.ndarray              # de que linha é cada recorte
    tile_of: np.ndarray
    pos_of: np.ndarray               # a fileira dele no feed (0 = a de baixo)
    born: np.ndarray                 # o segundo em que cada linha apareceu
    by_line: dict[int, list[int]] = field(init=False)

    def __post_init__(self):
        self.by_line = defaultdict(list)
        for i, line in enumerate(self.line_of):
            self.by_line[int(line)].append(i)

    def key(self, i: int) -> tuple[int, int]:
        return int(self.tile_of[i]), int(self.pos_of[i])

    def rows(self, event: Event) -> list[int]:
        return [i for _, line in event.lines for i in self.by_line[line]]


@dataclass
class Read:
    """O nome escolhido para um lance e as contas da escolha."""

    name: str = UNKNOWN
    gap: float = 0.                  # a folga para o 2º nome
    agree: float = 0.                # a parte dos votos que é deste nome
    rows: list[int] = field(default_factory=list)                    # os recortes que votaram nele
    first: tuple = (None, None)      # os dois melhores nomes
    like: float = 0.                 # a semelhança do nome, e a do nosso nick nos mesmos recortes
    ours: float = 0.


# ------------------------------------------------------------------------------------------------ recortes médios

def _mean(crops: list[np.ndarray], weights: list[float], inside: np.ndarray, robust: int) -> np.ndarray:
    """A média dos recortes de uma tela; com ``robust`` ou mais, os que destoam pesam menos."""
    ys, ws = np.stack(crops), np.array(weights)
    m = np.average(ys, axis=0, weights=ws)
    if len(crops) >= robust:
        for _ in range(3):
            miss = ((ys - m)[:, :, inside] ** 2).mean((1, 2))
            m = np.average(ys, axis=0, weights=ws / (miss + np.median(miss) * .3) ** 1.5)
    return m


def shots_right(reader: Reader, feed: Feed, rows: list[int], least: int = 3) -> list[Shot]:
    """Os recortes médios de um nome na borda direita (o morto), um por tela e fileira com ``least`` recortes ou mais."""
    found = defaultdict(list)
    for i in rows:
        key = feed.key(i)
        if key in reader.screens:
            y, a = reader.norm(feed.crops[i], key)
            if a >= 12:
                found[key].append((y, min(a, 120) ** 2))
    out = []
    for key, v in sorted(found.items()):
        if len(v) < least:
            continue
        m = _mean([y for y, _ in v], [w for _, w in v], (reader.x[key] > -70) & reader.near[key], 5)
        out.append(Shot(m.astype(np.float32), key, NOISE[0][key[1] != 0] + NOISE[1] / len(v), len(v)))
    return out


def _cut_left(reader: Reader, crop: np.ndarray, key, moved: int) -> tuple[np.ndarray, float]:
    """A janela de um recorte com a borda do matador no lugar da borda da chave virtual, e o contraste."""
    c0, c1 = reader.window[key]
    screen = reader.screens[key]
    right = screen["p"][0] + moved
    tip = crop[Y0:Y1, max(0, int(right - 12)):int(right + 2)].astype(np.float32)
    lo, hi = np.percentile(tip, 20), np.percentile(tip, 97)
    a = screen["k"][0] * (hi - lo)
    out = np.full((ROWS, c1 - c0), FREE, np.float32)
    first, last = max(0, c0 + moved), min(crop.shape[1], c1 + moved)
    out[:, first - c0 - moved:last - c0 - moved] = ((crop[Y0:Y1, first:last].astype(np.float32) - (lo + screen["k"][1] * (hi - lo)))
                                                    / max(a, 1.))
    return out * reader.rows[key][:, None], a


def shots_left(reader: Reader, feed: Feed, fits: "Fits", name: str, rows: list[int]) -> list[Shot]:
    """Os recortes médios de um nome no meio da linha (o matador), onde ``fits`` o achou."""
    found = defaultdict(list)
    for i in rows:
        like, _, part, moved = fits.left[(i, name)]
        key = (*feed.key(i), part)
        y, a = _cut_left(reader, feed.crops[i], key, moved)
        if a >= 12:
            found[key].append((y, (min(a, 120) * like * like) ** 2))
    return [Shot(_mean([y for y, _ in v], [w for _, w in v], (reader.x[key] > -70) & reader.near[key], 4).astype(np.float32),
                 key, .008 + NOISE[1] / len(v), len(v)) for key, v in sorted(found.items())]


def likeness(reader: Reader, shots: list[Shot], name: str) -> float:
    """A semelhança média do desenho do nome com os recortes médios da direita."""
    v = []
    for o in shots:
        if len(o.key) == 2:
            rows, cols = reader.rows[o.key] > 0, reader.near[o.key] & (reader.x[o.key] >= reader.left(name) - 3 * MARGIN)
            v.append(np.corrcoef(o.y[rows][:, cols].ravel(), reader.draw(name, o.key)[rows][:, cols].ravel())[0, 1])
    return float(np.mean(v)) if v else 0.


class Fits:
    """Quanto cada recorte casa com cada nome: na borda direita (o morto) e no meio da linha (o matador)."""

    def __init__(self, reader: Reader, feed: Feed):
        self.reader, self.feed = reader, feed
        self._right: dict = {}
        self.left: dict = {}         # (recorte, nome) -> (semelhança, pixels, fração da borda, deslocamento)

    def dead(self, i: int, name: str) -> tuple[float, int]:
        """(semelhança, pixels do molde) do nome na borda direita."""
        if (i, name) not in self._right:
            rd, key = self.reader, self.feed.key(i)
            x = rd.x[key]
            cols = np.where((x >= rd.left(name) - 6) & (x <= 5))[0]
            top, bottom = np.where(rd.rows[key] > 0)[0][[0, -1]]
            c0, c1 = rd.window[key]
            mold = rd.draw(name, key)[top:bottom + 1, cols[0]:cols[-1] + 1].astype(np.float32)
            y = self.feed.crops[i][Y0:Y1, c0:c1].astype(np.float32)[top:bottom + 1, max(0, cols[0] - 1):cols[-1] + 2]
            self._right[(i, name)] = float(cv2.matchTemplate(y, mold, cv2.TM_CCOEFF_NORMED).max()), mold.size
        return self._right[(i, name)]

    def killer(self, i: int, name: str, limit: int) -> tuple[float, int]:
        """O mesmo do nome no meio da linha, em qualquer lugar antes da coluna ``limit``."""
        if (i, name) not in self.left:
            rd, key = self.reader, self.feed.key(i)
            best = -1, 0, 0, 0
            top, bottom = np.where(rd.rows[key] > 0)[0][[0, -1]]
            y = self.feed.crops[i][Y0:Y1].astype(np.float32)[top:bottom + 1]
            for part in range(BINS):
                q = (*key, part)
                x = rd.x[q]
                cols = np.where((x >= rd.left(name) - 6) & (x <= 5))[0]
                a, z = cols[0], cols[-1] + 1
                room = min(limit, y.shape[1])
                if z - a >= room:
                    continue
                mold = rd.draw(name, q)[top:bottom + 1, a:z].astype(np.float32)
                r = cv2.matchTemplate(y[:, :room], mold, cv2.TM_CCOEFF_NORMED)[0]
                j = int(r.argmax())
                if r[j] > best[0]:
                    best = float(r[j]), mold.size, part, j - (rd.window[q][0] + a)
            self.left[(i, name)] = best
        return self.left[(i, name)][:2]


def _weight(like: float, pixels: int) -> float:
    """O peso de uma semelhança (a log-verossimilhança dela)."""
    return -pixels * np.log(1 - np.minimum(.999, np.maximum(like, 0)) ** 2) / 2


# ------------------------------------------------------------------------------------------------ cada lance escolhe o nome

def _legible(reader: Reader, feed: Feed, event: Event) -> list[int]:
    return [i for i in feed.rows(event) if feed.key(i) in reader.screens and feed.crops[i][Y0:Y1].std() >= FLAT]


def assign(fits: Fits, events: list[Event], names: list[str], ours: dict[str, str], strict: bool = False) -> list[Read]:
    """O nome de cada lance: cada recorte vota no que mais casa, com o peso da folga. ``strict``: o nome escolhido tem de casar
    quase tão bem quanto o nosso nick no mesmo recorte (senão o jogador é outro, que não está em ``names``)."""
    reader, feed = fits.reader, fits.feed
    nicks, out = list(ours.values()), []
    for event in events:
        votes, total = defaultdict(float), np.zeros(len(names))
        used, likes, mine = [], [], nicks.index(ours[event.who])
        for i in _legible(reader, feed, event) if names else ():
            right, qx = reader.screens[feed.key(i)]["p"][:2]
            if event.kind == KILL:                       # (o nosso nick fica à esquerda do deles)
                them = [fits.dead(i, t) for t in names]
                gain = [_weight(*x) for x in them]
                j = int(np.argmax(gain))
                limit = max(40, int(right + reader.left(names[j]) / qx - 10))
                us = [fits.killer(i, t, limit) for t in nicks]
            else:
                us = [fits.dead(i, t) for t in nicks]
                k = int(np.argmax([_weight(*x) for x in us]))
                limit = max(40, int(right + reader.left(nicks[k]) / qx - 10))
                them = [fits.killer(i, t, limit) for t in names]
                gain = [_weight(*x) for x in them]
                j = int(np.argmax(gain))
            our = [_weight(*x) for x in us]
            k = int(np.argmax(our))
            if k != mine and us[k][0] >= MIN_LIKE and our[k] - our[mine] > OTHER:
                continue                                 # (a linha é de outro dos nossos)
            if them[j][0] < MIN_LIKE:
                continue
            votes[j] += gain[j] - (sorted(gain)[-2] if len(gain) > 1 else 0)
            total += np.array(gain)
            used.append((i, j))
            likes.append((them[j][0], us[mine][0]))
        if not votes:
            out.append(Read())
            continue
        best = max(votes, key=votes.get)
        order, sums = np.argsort(-total), np.sort(total / len(used))
        gap = sums[-1] - (sums[-2] if len(sums) > 1 else 0)
        like, our_like = np.mean([v for v, (_, j) in zip(likes, used) if j == best], 0)
        agree = votes[best] / max(1e-9, sum(votes.values()))
        ok = (agree >= AGREE and gap >= GAP
              and not (strict and (like < GOOD_LIKE or like - our_like < BELOW_OURS[event.kind])))
        out.append(Read(names[best] if ok else UNKNOWN, round(float(gap), 1), round(float(agree), 2),
                        [i for i, j in used if j == best], (names[order[0]], names[order[1]] if len(order) > 1 else None),
                        round(float(like), 3), round(float(our_like), 3)))
    return out


# ------------------------------------------------------------------------------------------------ juntar as kills pela imagem

def _event_shots(reader: Reader, feed: Feed, events: list[Event]) -> dict[int, dict]:
    """O recorte médio do morto de cada kill nossa, por tela: {lance: {chave: (recorte, quantos)}}."""
    out = {}
    for e, event in enumerate(events):
        if event.kind != KILL:
            continue
        found = defaultdict(list)
        for i in feed.rows(event):
            if feed.key(i) in reader.screens:
                y, a = reader.norm(feed.crops[i], feed.key(i))
                if a >= 14:
                    found[feed.key(i)].append((y, min(a, 120) ** 2))
        if found:
            out[e] = {}
            for key, v in found.items():
                ys = np.stack([y for y, _ in v])
                out[e][key] = (np.median(ys, 0) if len(v) >= 3 else np.average(ys, axis=0, weights=[w for _, w in v])), len(v)
    return out


def _similarity(reader: Reader, shots: dict[int, dict]) -> tuple[list[int], np.ndarray, np.ndarray]:
    """(os lances, a semelhança de cada dois na mesma tela, o peso dela)."""
    events = sorted(shots)
    n = len(events)
    total, weight = np.zeros((n, n)), np.zeros((n, n))
    for key in sorted({k for e in events for k in shots[e]}):
        at = [i for i, e in enumerate(events) if key in shots[e]]
        if len(at) < 4:
            continue
        cols, rows = reader.near[key] & (reader.x[key] > -COMPARE), reader.rows[key] > 0
        z = np.stack([shots[events[i]][key][0][rows][:, cols].ravel() for i in at])
        many = len(at) >= 10
        z = z - (np.median(z, 0) if many else 0)
        z = z - z.mean(1, keepdims=True)
        z = z / (np.sqrt((z * z).sum(1, keepdims=True)) + 1e-6)
        w = np.array([min(4, shots[events[i]][key][1]) ** .5 for i in at]) * (1. if key[1] == 0 else .6)
        w = np.minimum(w[:, None], w[None]) * (1. if many else .3)
        total[np.ix_(at, at)] += w * np.clip(z @ z.T, -1, .995)
        weight[np.ix_(at, at)] += w
    return events, np.where(weight > 0, total / np.maximum(weight, 1e-6), np.nan), weight


def _cluster(like: np.ndarray, cut: float, weight: np.ndarray) -> list[list[int]]:
    """Junta de dois em dois, pela semelhança média, até ``cut``. O maior grupo primeiro."""
    n = len(like)
    groups = [[i] for i in range(n)]
    total, w = np.where(np.isnan(like), 0, like) * weight, weight.copy()
    np.fill_diagonal(total, 0)
    np.fill_diagonal(w, 0)
    alive = list(range(n))
    while len(alive) > 1:
        a = np.array(alive)
        at = np.ix_(a, a)
        mean = total[at] / np.maximum(w[at], 1e-9)
        mean[w[at] <= 0] = -1
        np.fill_diagonal(mean, -1)
        i, j = divmod(int(mean.argmax()), len(a))
        if mean[i, j] < cut:
            break
        p, q = a[min(i, j)], a[max(i, j)]
        groups[p] += groups[q]
        for m in (total, w):
            m[p] += m[q]
            m[:, p] += m[:, q]
            m[p, p] = 0
        alive.remove(q)
    return sorted([groups[a] for a in alive], key=len, reverse=True)


def _groups(like: np.ndarray, weight: np.ndarray) -> list[list[int]]:
    """O corte mais exigente em que os grupos de ``GROUP`` lances ou mais já cobrem ``COVER`` deles."""
    found = []
    for cut in CUTS:
        found = _cluster(like, cut, weight)
        sizes = [len(g) for g in found if len(g) >= GROUP]
        if sum(sizes) >= COVER * len(like) and len(sizes) <= MOST_GROUPS:
            break
    return found


# ------------------------------------------------------------------------------------------------ dois nomes, um jogador?

def _distance(a: str, b: str, alike: tuple[str, ...]) -> int:
    """Quantas letras mudam de um nome para o outro, com as de desenho parecido valendo a mesma."""
    group = {c: g[0] for g in alike for c in g}
    a, b = [group.get(c, c) for c in a], [group.get(c, c) for c in b]
    row = list(range(len(b) + 1))
    for i, p in enumerate(a):
        new = [i + 1]
        for j, q in enumerate(b):
            new.append(min(row[j + 1] + 1, new[-1] + 1, row[j] + (p != q)))
        row = new
    return row[-1]


def _apart(a: str, b: str) -> int:
    return _distance(a, b, ("lIi1", "0ODQ", "aeocs", "B8", "S5", "Z2z", "hb", "VvY", "tf"))


def _changed(a: str, b: str) -> float:
    """A parte das letras que muda de uma leitura para a outra ("rn" vale "m")."""
    a, b = a.replace("rn", "m"), b.replace("rn", "m")
    return _distance(a, b, ("lIi1", "0ODQ", "aeocsu", "B8", "S5", "Z2z", "hb", "VvY", "tf")) / max(1, len(a), len(b))


def _tag(name: str) -> str | None:
    return name.rsplit(".", 1)[1] if "." in name else None


def _far_apart(times: list) -> bool:
    """Duas mortes do mesmo nome que não são a mesma linha do feed vista duas vezes."""
    known = [t for t in times if t is not None]
    return len(known) < len(times) or (len(known) > 1 and max(known) - min(known) > REPEAT[1])


@dataclass
class Name:
    """Um adversário lido."""

    spelled: Spelled
    kills: int                       # quantas kills nossas nele, e quantas mortes nossas para ele
    deaths: int
    shots: list[Shot]                # os recortes médios das mortes dele

    @property
    def weight(self) -> int:
        return self.kills + self.deaths


class _Finder:
    """Descobre os adversários de um vídeo."""

    def __init__(self, reader: Reader, feed: Feed, events: list[Event], ours: dict[str, str], known: list[dict], tell):
        self.reader, self.feed, self.events, self.ours, self.known, self.tell = reader, feed, events, ours, known, tell
        self.near = neighbours(reader.font)
        self.kills = [e for e in events if e.kind == KILL]
        self.kill_ids = [i for i, e in enumerate(events) if e.kind == KILL]
        self.deaths = [e for e in events if e.kind == DEATH]
        self.first: list[tuple[int, str]] = []           # (lances, 1ª leitura) de cada grupo
        self.tries: dict[str, list[str]] = {}            # nome -> as grafias de partida
        self.rounds: dict[str, Counter] = {}             # nome -> em quantos lances de cada round ele morreu
        self.found: dict[str, Name] = {}

    def _round(self, e: int) -> tuple[int, int]:
        return self.events[e].game, self.events[e].round_no

    def _fighting(self, a: str, b: str) -> bool:
        """Morreram os dois em 2 rounds ou mais: são dois jogadores."""
        a, b = self.rounds.get(a, {}), self.rounds.get(b, {})
        return sum(min(a.get(k, 0), n) for k, n in b.items()) >= 2

    def _read_groups(self, groups: list[list[int]], got: list[tuple], counts: bool = True) -> list[tuple]:
        """Lê cada grupo de kills: [(nome, lances, recortes médios)]. O que um nome já lido explica não é lido."""
        for group in groups:
            rows = [i for e in group for i in _legible(self.reader, self.feed, self.events[e])]
            shots = shots_right(self.reader, self.feed, rows, 3 if len(group) > 4 else 2)
            if not shots:
                continue
            likes = sorted((likeness(self.reader, shots, t) for t, *_ in got), reverse=True)
            if likes and likes[0] > EXPLAINED[0] and (len(likes) < 2 or likes[0] - likes[1] > EXPLAINED[1]):
                continue
            read, _ = self.reader.decode(shots)
            self.tell()
            name = read[0][1]
            self.first.append((counts * len(group), name))
            got.append((name, len(group), shots))
            self.rounds.setdefault(name, Counter()).update(self._round(e) for e in group)
            self.tries[name] = [t for _, t in read[:8]]
        return got

    def _merge(self, found: list[tuple]) -> list[str]:
        """Os grupos que são o mesmo jogador: o nome do maior explica o menor quase tão bem quanto o próprio."""
        rd, out = self.reader, []
        for t, n, shots in sorted(found, key=lambda x: -x[1]):
            for u in out:
                apart = _apart(t, u)
                if u != t and self._fighting(t, u):
                    continue
                if u == t or apart == 0:
                    break
                if apart > (2 if n >= 6 else 3):
                    continue
                own, other = [], []
                for o in shots:
                    if len(o.key) == 3:
                        continue
                    cols = rd.near[o.key] & (rd.x[o.key] >= max(-COMPARE, min(rd.left(t), rd.left(u)) - MARGIN))
                    rows = rd.rows[o.key] > 0
                    y = o.y[rows][:, cols].ravel()
                    for v, w in ((own, t), (other, u)):
                        v.append(np.corrcoef(y, rd.draw(w, o.key)[rows][:, cols].ravel())[0, 1])
                if other and np.mean(other) > .72 and np.mean(other) >= np.mean(own) - (.15 if apart <= (len(t) >= 7) else .04):
                    break
            else:
                out.append(t)
        return out

    def _split(self, fits: Fits, names: list[str], strict: bool) -> tuple[list[str], list[Read], list[Read]]:
        """(os nomes, o de cada kill, o de cada morte). Dois nomes para o mesmo jogador deixam as linhas dele em "?": sai um."""
        kills: list[Read] = []
        for _ in range(4):
            kills = assign(fits, self.kills, names, self.ours, strict)
            out = self._rival(kills, names)
            if out is None:
                break
            names = [n for n in names if n != out]
        return names, kills, assign(fits, self.deaths, names, self.ours, strict)

    def _rival(self, kills: list[Read], names: list[str]) -> str | None:
        """O nome que sobra de dois que disputam as mesmas linhas."""
        rounds, tied, count = defaultdict(Counter), Counter(), Counter(x.name for x in kills)
        for x, e in zip(kills, self.kill_ids):
            rounds[x.name][self._round(e)] += 1
            if x.name == UNKNOWN and x.first[1] and x.gap < GAP:
                tied[tuple(sorted(x.first, key=names.index))] += 1
        for (a, b), n in tied.most_common():
            if (n >= 3 and n >= .5 * min(count[a], count[b]) and _apart(a, b) <= .6 * max(len(a), len(b))
                    and sum(min(rounds[a][k], rounds[b][k]) for k in rounds[a]) < 2):
                return b if count[a] >= count[b] else a
        return None

    def _reread(self, names: list[str], kept: dict[str, Name], again=()) -> list[str]:
        """Lê de novo cada nome com todas as linhas dele, kills e mortes, e com o borrão aprendido sem ele. ``kept``: os que já
        foram lidos assim; ``again``: os desses que são lidos outra vez."""
        fits = Fits(self.reader, self.feed)
        names, kills, deaths = self._split(fits, names, bool(kept))
        found: dict[str, Name] = {}
        for t in names:
            if t in kept and t not in again:
                found[t] = kept[t]
                continue
            rows = [i for r in kills if r.name == t for i in r.rows]
            right = shots_right(self.reader, self.feed, rows, 3) or shots_right(self.reader, self.feed, rows, 1)
            left = shots_left(self.reader, self.feed, fits, t, [i for r in deaths if r.name == t for i in r.rows])
            count = [sum(r.name == t for r in reads) for reads in (kills, deaths)]
            if sum(count) < GROUP or not right:
                continue
            got = spell(self.reader.without(t), right, left, self.near, self.tries.get(t, [t]))
            self.tell()
            u = got.text
            if u not in found or found[u].weight < sum(count):
                found[u] = Name(got, *count, right)
            self.rounds.setdefault(u, Counter())
            if u == t or not self.rounds[u]:
                self.rounds[u] = Counter(self._round(e) for e, r in zip(self.kill_ids, kills) if r.name == t)
        self.found = {u: found[u] for u in self._merge([(u, d.weight, d.shots) for u, d in found.items()])}
        self._same_tag()
        self.tries.clear()
        return list(self.found)

    def _same_tag(self) -> None:
        """A sigla do time se repete: a lida diferente vira a mais comum quando custa pouco."""
        rd, found = self.reader, self.found
        for _ in range(2):
            count, moved = Counter(_tag(t) for t in found if _tag(t)), False
            for t in list(found):
                tag = _tag(t)
                if not tag:
                    continue
                for other, n in count.most_common():
                    if other == tag or n < count[tag] or abs(len(other) - len(tag)) > TAG_LENGTH:
                        continue
                    if n == count[tag] and found[t].weight >= max([found[x].weight for x in found if _tag(x) == other] or [0]):
                        continue
                    u = t[:len(t) - len(tag)] + other
                    shots = found[t].spelled.shots
                    rd.slack.setdefault(u, rd.slack.get(t) if len(u) == len(t) else (0.,) * (len(u) - 1))
                    rd.shift.setdefault(u, rd.shift.get(t, 0.))
                    if rd.fit(shots, u) - rd.fit(shots, t) < TAG_COST and u not in found:
                        found[u] = found.pop(t)
                        moved = True
                        break
            if not moved:
                break

    def _learn_again(self) -> None:
        """O borrão de cada tela de novo, agora também com os nomes lidos (sem as letras em dúvida)."""
        rd, words = self.reader, []
        for t, d in self.found.items():
            ii, x = rd.place(t)
            loose = {i for i, *_ in d.spelled.doubts}
            out = [(x[i] - 3, x[i] + rd.font.width_of[ii[i]] + 3) for i in range(len(t)) if i in loose]
            if len(out) > len(t) / 2:
                continue
            words += [{"text": t, "key": o.key, "y": o.y, "n": o.n, "check": True, "without": out}
                      for o in d.shots if len(o.key) == 2 and o.n >= WORDS]
        rd.drop_bins()
        rd.learn(self.known + words)
        rd.add_bins()

    def _twice(self, names: list[str], kills: list[Read]) -> tuple[str, list[int]] | None:
        """O nome que mais morre 2 vezes no mesmo round (são dois jogadores), e o pior lance de cada round desses."""
        worst = {}
        for t in names:
            rounds = defaultdict(list)
            for e, x in zip(self.kill_ids, kills):
                if x.name == t:
                    rounds[self._round(e)].append((x.like - x.ours, e))
            worst[t] = [sorted(v)[0][1] for v in rounds.values()
                        if len(v) > 1 and _far_apart([self.events[e].t for _, e in v])]
        t = max(worst, key=lambda t: len(worst[t]), default=None)
        return (t, worst[t]) if t is not None and len(worst[t]) >= GROUP else None

    def run(self) -> tuple[list[str], Fits]:
        rd = self.reader
        shots = _event_shots(rd, self.feed, self.events)
        ids, like, weight = _similarity(rd, shots)
        # duas kills no mesmo round nunca são no mesmo adversário
        apart = np.array([[a != b and self._round(a) == self._round(b) for b in ids] for a in ids], bool).reshape(len(ids), len(ids))
        like = np.where(apart, -1., like)
        weight = np.where(apart, 8 * np.median(weight[weight > 0]) if (weight > 0).any() else 1., weight)
        groups = [[ids[i] for i in g] for g in _groups(like, weight)]
        names = self._merge(self._read_groups([g for g in groups if len(g) >= GROUP][:GROUPS], []))
        names = self._reread(names, {})
        self._learn_again()
        names = self._reread(names, {})
        fits = Fits(rd, self.feed)
        names, kills, _ = self._split(fits, names, True)
        for _ in range(2):                               # dois jogadores num nome só: os lances que sobram dão o outro
            twice = self._twice(names, kills)
            if twice is None:
                break
            t, events = twice
            part = shots_right(rd, self.feed, [i for e in events for i in _legible(rd, self.feed, self.events[e])], 2)
            if not part:
                break
            read, _ = rd.decode(part)
            self.tell()
            new = read[0][1]
            self.first.append((0, new))
            if new in names:
                break
            self.rounds[new] = Counter(self._round(e) for e in events)
            self.tries[new] = [u for _, u in read[:8]]
            before = len(names)
            names = self._reread(names + [new], self.found, (new, t))
            fits = Fits(rd, self.feed)
            names, kills, _ = self._split(fits, names, True)
            if len(names) <= before:
                break
        # os lances que nenhum nome explica podem ser de um jogador que ficou de fora
        left = [e for e, x in zip(self.kill_ids, kills) if x.name == UNKNOWN and e in shots]
        if len(left) >= GROUP:
            at = np.ix_(*[[ids.index(e) for e in left]] * 2)
            groups = [[left[i] for i in g] for g in _cluster(like[at], LEFTOVER_CUT, weight[at]) if len(g) >= GROUP][:3]
            if groups:
                got = self._read_groups(groups, [(t, 1000, self.found[t].shots) for t in names], counts=False)
                new = [t for t in self._merge(got) if t not in names]
                if new:
                    names = self._reread(names + new, self.found, new)
                    fits = Fits(rd, self.feed)
        return names, fits


# ------------------------------------------------------------------------------------------------ as travas

def game_rules(events: list[Event], reads: list[Read]) -> tuple[list[str], dict[str, int]]:
    """Os nomes depois das regras do jogo, e quantos cada regra tirou. Na dúvida entre dois lances, os dois ficam "?"."""
    names, gap, notes = [x.name for x in reads], [x.gap for x in reads], Counter()

    def drop(i: int, why: str) -> None:
        names[i] = UNKNOWN
        notes[why] += 1

    by_game = defaultdict(Counter)
    for e, n in zip(events, names):
        if n != UNKNOWN:
            by_game[e.game][n] += 1
    extra = {game: {n for n, _ in count.most_common()[TEAM:]} for game, count in by_game.items()}
    for i, e in enumerate(events):
        if names[i] in extra.get(e.game, ()):
            drop(i, "sexto nome")
    rounds = defaultdict(list)
    for i, e in enumerate(events):
        rounds[(e.game, e.round_no)].append(i)
    # o mesmo nome morrendo 2 vezes em muitos rounds: são dois jogadores que o leitor não separou
    twice, seen = Counter(), Counter()
    for g in rounds.values():
        kills = [i for i in g if events[i].kind == KILL and names[i] != UNKNOWN]
        for n in {names[i] for i in kills}:
            times = [events[i].t for i in kills if names[i] == n]
            seen[n] += 1
            twice[n] += len(times) > 1 and _far_apart(times)
    for n in twice:
        if twice[n] >= TWICE and twice[n] >= TWICE_SHARE * seen[n]:
            for i in range(len(names)):
                if names[i] == n:
                    drop(i, "dois num nome")
    for g in rounds.values():
        kills = defaultdict(list)                        # uma morte por round
        for i in g:
            if events[i].kind == KILL and names[i] != UNKNOWN:
                kills[names[i]].append(i)
        for ids in kills.values():
            if len(ids) < 2:
                continue
            a, b = events[ids[0]], events[ids[1]]
            if (len(ids) == 2 and a.who == b.who and a.t is not None and b.t is not None
                    and REPEAT[0] <= abs(a.t - b.t) <= REPEAT[1] and min(gap[i] for i in ids) >= REPEAT_GAP
                    and min(reads[i].agree for i in ids) >= REPEAT_AGREE):
                notes["kill repetida"] += 1              # (a mesma linha contada duas vezes: o nome está certo nas duas)
                continue
            ids.sort(key=lambda i: -gap[i])
            for i in ids[1 if gap[ids[0]] >= FAR_BETTER * gap[ids[1]] else 0:]:
                drop(i, "morreu 2x")
        for i in g:                                      # morto não mata
            if events[i].kind != KILL or names[i] == UNKNOWN:
                continue
            for j in g:
                if events[j].kind == DEATH and names[j] == names[i]:
                    a, b = events[i].t, events[j].t
                    sure = min(gap[i], gap[j]) >= AFTER_GAP and min(reads[i].agree, reads[j].agree) >= REPEAT_AGREE
                    if a is not None and b is not None and b > a + SWITCH and not sure:      # (a armadilha dele mata depois dele)
                        worse = i if gap[i] < gap[j] else j
                        drop(worse, "morto matou")
                        if worse == i:
                            break
    return names, dict(notes)


def trusted(names: list[str], found: dict[str, Name], first: list[tuple[int, str]], ours: dict[str, str]) -> dict[str, bool]:
    """Os nomes bem lidos: sem letra fraca (a da sigla conta se nenhum outro nome tem a mesma) e parecidos com a 1ª leitura do
    grupo; o que ficou menos parecido (``MOVED``) precisa de todas as letras firmes. No vídeo ruim (as primeiras leituras longe das
    finais, ou metade dos nomes mal lida) só fica o nome firme em tudo. A nossa sigla só em kills nossas é fogo amigo."""
    if not names:
        return {}

    def tag(name: str) -> str | None:
        return name.rsplit(".", 1)[1] if "." in name[1:-1] else None

    our_tag = Counter(tag(x) for x in ours.values() if tag(x)).most_common(1)
    tags = Counter(tag(t) for t in names)
    worst, steady, ok = {}, {}, {}
    for t in names:
        n = len(t.rsplit(".", 1)[0]) if tag(t) and tags[tag(t)] > 1 else len(t)
        margins = [m for i, (_, z, m) in found[t].spelled.rivals.items() if i < n and not any({t[i], z} <= g for g in FREE_PAIRS)]
        worst[t] = min(margins, default=1.)
        steady[t] = min([_changed(r, t) for _, r in first] or [0.])
        ok[t] = worst[t] >= VOID and sum(m < WEAK for m in margins) <= 1 and steady[t] <= CHANGED
        if steady[t] > MOVED:
            ok[t] = ok[t] and min((m for i, (_, _, m) in found[t].spelled.rivals.items() if i < n), default=1.) >= FIRMER
    own = {t for t in names if our_tag and tag(t) == our_tag[0][0] and found[t].deaths < max(GROUP, .3 * found[t].kills)}
    far = sum(n * min(_changed(r, t) for t in names) for n, r in first) / max(1, sum(n for n, _ in first))
    if far > BAD_VIDEO or 2 * sum(not ok[t] for t in names if t not in own) >= max(1, len(names) - len(own)):
        ok = {t: v and worst[t] >= FIRM and steady[t] <= SAME for t, v in ok.items()}
    return {t: v and t not in own for t, v in ok.items()}


def written(name: str) -> str:
    """O I e o l têm o mesmo desenho no kill feed: o I entre minúsculas, ou entre a 1ª maiúscula e uma minúscula, sai l."""
    return re.sub(r"(?<=[a-z])I(?=[a-z])|(?<=^[A-Z])I(?=[a-z])", "l", name)


@dataclass
class Doubt:
    """Um pedaço do nome que a imagem não decide: ``size`` letras a partir de ``at``, e o que mais elas podem ser."""

    at: int
    size: int
    others: list[str]

    def other(self, text: str, new: str) -> str:
        return text[:self.at] + new + text[self.at + self.size:]


def unsure(name: str, spelled: Spelled) -> list[Doubt]:
    """As letras do nome que o kill feed não decide. A letra que só a regra de escrita segura (o inglês, o "ii" raro) é uma
    delas, também quando a imagem prefere a outra."""
    found: dict[tuple[int, int], list[str]] = {}
    for i, z, image, writing in spelled.looks:
        if image < IMAGE_SURE and not {name[i], z} <= SAME_DRAWING:
            found.setdefault((i, 1), []).append(z)
    for i, other, _ in spelled.doubts:
        if i < 0:                                        # (duas letras no lugar de uma: a outra grafia inteira)
            a = next((k for k, (x, z) in enumerate(zip(name, other)) if x != z), min(len(name), len(other)))
            b = next((k for k, (x, z) in enumerate(zip(name[a:][::-1], other[a:][::-1])) if x != z),
                     min(len(name), len(other)) - a)
            found.setdefault((a, len(name) - a - b), []).append(other[a:len(other) - b])
    return [Doubt(*at, others) for at, others in sorted(found.items())]


def with_doubts(text: str, doubts: list[Doubt]) -> str:
    """O nome como sai: com letra em dúvida, a melhor leitura dela ("Shaliko.G2" pelo Shaiiko.G2). O jogador é o mesmo em toda a
    partida, e é isso que conta (analista, 24/12); o "?" é só de quem não se sabe quem é. Dúvidas demais são um nome mal lido."""
    marks = [any(d.at <= i < d.at + d.size for d in doubts) for i in range(len(text))]
    return UNKNOWN if sum(marks) > MOST_DOUBTS else text


def with_list(reader: Reader, names: list[str], found: dict[str, Name], others: list[str]) -> dict[str, str]:
    """{nome lido: o nome de ``others`` que é o mesmo jogador}. ``others``: até 5 nicks lidos em outro lugar DESTE vídeo (o lobby).
    A grafia de lá só entra se a imagem do kill feed a aceita quase tanto quanto a lida, e com folga para a 2ª."""
    pairs = []
    for u in names if others else ():
        shots, rd = found[u].spelled.shots, reader.copy()
        rd.slack, rd.shift = dict(reader.slack), dict(reader.shift)
        own, costs = rd.fit(shots, u) - rd.price(u), []
        for t in others:
            if t == u:
                costs.append((0., t))
                continue
            rd.slack[t] = rd.slack[u] if len(t) == len(u) else (0.,) * (len(t) - 1)
            rd.shift[t] = rd.shift.get(u, 0.)
            costs.append((rd.fit(shots, t) - rd.price(t) - own, t))
        costs.sort()
        gap = costs[1][0] - costs[0][0] if len(costs) > 1 else 1e9
        if costs[0][0] < LIST_COST * len(shots) and gap >= max(LIST_GAP, (LIST_TIMES - 1) * costs[0][0]):
            pairs.append((costs[0][0], u, costs[0][1]))
    out: dict[str, str] = {}
    for _, u, t in sorted(pairs):
        if t not in out.values():
            out[u] = t
    return out


def _alike(a: str, b: str) -> bool:
    """Duas grafias do mesmo jogador: uma é o começo da outra ("Fulano" e "Fulano."), ou mudam poucas letras."""
    return a.startswith(b) or b.startswith(a) or _changed(a, b) <= CHANGED


def _explained(reader: Reader, feed: Feed, events: list[Event], pool: list[str]) -> np.ndarray:
    """(kills nossas, nomes): quanto cada nome explica o morto de cada uma (o peso médio dos recortes dela)."""
    fits, out = Fits(reader, feed), []
    for e in events:
        rows = _legible(reader, feed, e)[:MOST_CROPS] if e.kind == KILL else []
        if rows:
            out.append(np.mean([[_weight(*fits.dead(i, n)) for n in pool] for i in rows], 0))
    return np.array(out).reshape(len(out), len(pool))


def _tail(read: str, his: str) -> str:
    """O nome do lobby com o sinal do fim do que foi lido no feed ("-", "."), que o OCR do lobby perde."""
    end = re.search(r"[^0-9A-Za-z]*$", read)[0]
    return his if his.endswith(end) else his + end


def _his(read: str, out: list[str], others: list[str], index_of: dict[str, int], gain: np.ndarray) -> str | None:
    """Quem é, dos que sobraram do lobby (``out``), o nome lido no feed que não casou com nenhum: o que explica as kills dele melhor que
    todos os outros da partida (``others``) e quase tanto quanto o lido (``NEARLY``). None na dúvida."""
    his = gain[gain.argmax(1) == index_of[read]]
    if len(his) < GROUP:
        return None
    mean = his.mean(0)
    likes = {n: max((x for x in (n, _tail(read, n)) if x in index_of), key=lambda x: mean[index_of[x]], default=None) for n in out}
    likes = {n: x for n, x in likes.items() if x}
    n = max(likes, key=lambda n: mean[index_of[likes[n]]], default=None)
    rest = [mean[index_of[x]] for x in (*others, *(x for m, x in likes.items() if m != n))]
    ok = n is not None and mean[index_of[likes[n]]] >= max(NEARLY * mean[index_of[read]], *rest)
    return likes[n] if ok else None


def _drawn(names: list[str], same: dict[str, str], pool: list[str], gain: np.ndarray) -> list[str]:
    """Os nomes com a grafia do lobby no lugar da lida quando é ela que explica melhor as linhas do jogador: no feed borrado o "oL"
    sai "cL", e o desenho da letra trocada casa pior."""
    out = []
    for n in names:
        his = same.get(n, n)
        if his != n and his in pool and his not in names:
            mine = gain[:, [pool.index(n), pool.index(his)]]
            others = gain[:, [pool.index(x) for x in names if x != n]].max(1)
            mine = mine[mine.max(1) > others]
            n = his if len(mine) >= GROUP and mine[:, 1].sum() > mine[:, 0].sum() else n
        out.append(n)
    return out


def closed(got: "Reading", feed: Feed, lobby: list[str], same: dict[str, str]) -> tuple[list[str], dict[str, str]]:
    """(os adversários da partida, {lido no feed: a grafia do lobby}). ``got.names`` são os que o kill feed deixou descobrir, e um
    deles pode ser lixo (uma mensagem do jogo, dois adversários misturados num nome) no lugar de um que faltou: num lote de 16
    lives, dois vídeos assim deram 15 alertas à toa e 250 lances sem o nome. A partida tem 5 adversários, e com os 5 no lobby DESTE
    vídeo (``lobby``) a lista fecha. ``same``: {lido no feed: o do lobby que é ele} (``with_list``). Os que não casaram, do feed e
    do lobby, disputam os lugares que sobram, e ficam os que juntos mais explicam as nossas kills. O bem lido no feed que não é de
    nenhum dos 5 continua (o time pode ter trocado alguém num mapa sem o lobby). E os que sobram dos dois lados, em número igual, são os
    mesmos jogadores (``_his``): fica a grafia do lobby, de letra bem maior, menos no que o OCR dele troca (a maiúscula, o ponto, o q
    pelo g)."""
    from .lobbynomes import key

    def plain(name: str) -> str:
        return key(name).replace("q", "g")

    names, index, same = list(got.names), got.reader.font.index, dict(same)
    if len(lobby) != TEAM or len(same) < KNOWN:
        return names, same
    kept = [n for n in names if n in same]
    loose = [n for n in names if n not in same]
    fresh = [n for n in lobby if n not in same.values() and n not in loose]
    room = TEAM - len(kept)
    pool = [*kept, *loose, *(n for n in lobby if n not in names and all(c in index for c in n))]
    pool += [x for x in dict.fromkeys(_tail(a, b) for a in loose for b in fresh if b in pool) if x not in pool]
    index_of = {n: i for i, n in enumerate(pool)}
    gain = _explained(got.reader, feed, got.events, pool)
    if not len(gain):
        return names, same
    if len(loose) + len(fresh) <= room:
        return _drawn(names, same, pool, gain), same

    def worth(chosen) -> float:
        return float(gain[:, [index_of[n] for n in (*kept, *chosen)]].max(1).sum())

    sets = [c for c in combinations([n for n in pool if n in loose or n in fresh], room)
            if not any(_alike(a, b) for a, b in combinations(c, 2))]
    if not sets:
        return names, same
    best = max(sets, key=worth)
    # (quem ficou do feed e quem ficou de fora do lobby)
    mine, out = [n for n in best if n in loose], [n for n in fresh if n not in best]
    for n in list(mine):
        twin = next((x for x in out if plain(x) == plain(n)), None)
        if twin is not None:
            mine.remove(n)
            out.remove(twin)
    if len(mine) == len(out):               # (cada um que sobrou no feed é um dos que sobraram no lobby: o que a imagem diz)
        lefts = {n: _his(n, out, [n for n in lobby if n not in out and n in index_of], index_of, gain) for n in mine}
        same |= {n: x for n, x in lefts.items() if x and list(lefts.values()).count(x) == 1}
    best += tuple(n for n in loose if got.ok.get(n) and n not in best and not any(_alike(n, x) for x in (*kept, *best, *fresh)))
    return _drawn([n for n in names if n in kept or n in best] + [n for n in fresh if n in best], same, pool, gain), same


def _lost_deaths(fits: Fits, events: list[Event], ours: dict[str, str]) -> dict[int, list[tuple[int, int]]]:
    """As linhas do feed das mortes que o programa deduziu sem ver a linha: {lance: [(tela, linha)]}."""
    reader, feed, born = fits.reader, fits.feed, fits.feed.born
    nicks, players = list(ours.values()), list(ours)
    times, out, seen = defaultdict(list), {}, {}
    for e in events:
        if e.t is not None:
            times[(e.game, e.round_no)].append(e.t)
    order = np.argsort(born, kind="stable")
    clock = born[order]

    def victim(line: int) -> str | None:
        """Qual dos nossos morre na linha."""
        if line not in seen:
            rows = [i for i in feed.by_line[line] if feed.key(i) in reader.screens and feed.crops[i][Y0:Y1].std() >= FLAT]
            seen[line] = None
            if rows:
                x = [[fits.dead(i, t) for t in nicks] for i in rows]
                gain = np.sum([[_weight(*a) for a in r] for r in x], 0)
                like = np.sum([[a[0] for a in r] for r in x], 0) / len(rows)
                best = np.argsort(-gain)
                if like[best[0]] >= VICTIM_LIKE and (gain[best[0]] - gain[best[1]]) / len(rows) > OTHER:
                    seen[line] = players[best[0]]
        return seen[line]

    for i, e in enumerate(events):
        if e.kind != DEATH or e.lines:
            continue
        around = times.get((e.game, e.round_no))
        if e.t is not None:
            a, b = e.t - DEATH_REACH, e.t + DEATH_REACH
        elif around:
            a, b = min(around) - ROUND_REACH, max(around) + ROUND_REACH
        else:
            continue
        found = [int(j) for j in order[np.searchsorted(clock, a):np.searchsorted(clock, b, "right")] if victim(int(j)) == e.who]
        if not found:
            continue
        found.sort(key=lambda j: born[j])
        groups = [[found[0]]]
        for j in found[1:]:
            if born[j] - born[groups[-1][-1]] > SAME_LINES:
                groups.append([j])
            else:
                groups[-1].append(j)
        if len(groups) > 1:
            if e.t is None:                              # (duas mortes dele, e não se sabe a hora desta)
                continue
            groups.sort(key=lambda g: abs(np.median(born[g]) - e.t))
        out[i] = [(int(feed.tile_of[feed.by_line[j][0]]), j) for j in groups[0]]
    return out


# ------------------------------------------------------------------------------------------------ a entrada

def _known_words(reader: Reader, feed: Feed, events: list[Event], ours: dict[str, str], least: int = ROW_MIN) -> list[dict]:
    """Os nossos nicks nas mortes nossas: as palavras que ensinam o borrão (``Reader.learn``)."""
    rows = defaultdict(list)
    for e in events:
        if e.kind == DEATH:
            rows[ours[e.who]] += feed.rows(e)
    return [{"text": t, "key": o.key, "y": o.y, "n": o.n, "check": True} for t in rows for o in shots_right(reader, feed, rows[t], least)]


def _own_shots(reader: Reader, feed: Feed, events: list[Event]) -> dict[str, list[Shot]]:
    """{quem dos nossos: os recortes médios do nick dele, das mortes, na fileira de baixo de cada tela}."""
    rows = defaultdict(list)
    for e in events:
        if e.kind == DEATH:
            rows[e.who] += feed.rows(e)
    shots = {who: [o for o in shots_right(reader, feed, ids, ROW_MIN) if o.key[1] == 0] for who, ids in rows.items()}
    return {who: v for who, v in shots.items() if v}


def _own_nicks(reader: Reader, feed: Feed, events: list[Event], ours: dict[str, str]) -> dict[str, str]:
    """Os nossos nicks, lidos na tela quando não casam com o desenho do de sempre (outra sigla, outro nick)."""
    out = dict(ours)
    for who, shots in _own_shots(reader, feed, events).items():
        like = likeness(reader, shots, out[who])
        if like >= OWN_LIKE:
            continue
        read, shots = reader.decode(shots)
        text = read[0][1]
        new = likeness(reader, shots, text)
        if (new >= .9 and new > like + .04 or new >= OWN_LIKE and new > like + OWN_GAIN) and len(text) >= 3:
            out[who] = text
    return out


def own_likes(reader: Reader, feed: Feed, events: list[Event], ours: dict[str, str]) -> dict[str, float]:
    """Quanto cada nick nosso casa com o que as mortes dele mostram (só os que têm recortes para medir)."""
    return {who: likeness(reader, shots, ours[who]) for who, shots in _own_shots(reader, feed, events).items()}


def _own_rows(feed: Feed, events: list[Event]) -> dict[tuple[int, int, str], list[int]]:
    """{(tela, fileira, quem dos nossos): os recortes das mortes dele}, nas duas fileiras de baixo: o que mede a tela (``rulers``)."""
    rows = defaultdict(list)
    for e in events:
        if e.kind == DEATH:
            for i in feed.rows(e):
                if feed.pos_of[i] <= 1:
                    rows[(*feed.key(i), e.who)].append(i)
    return rows


def _short_screens(reader: Reader, feed: Feed, events: list[Event], names: list[str], ours: dict[str, str], bad: set[int],
                   kept: list[Reader] | None = None) -> list[Read]:
    """O nome dos lances que só aparecem nas telas sem régua: a grade muda quando alguém cai, e a tela nova pode durar um round só, com
    menos de ``ROW_MIN`` recortes de cada nick nosso (no SSG 5/21 Labs round 3 os oito lances saíam "?"). Com os nomes do vídeo já
    lidos nas outras telas (``names``, os bem lidos), ela só tem de dizer qual deles é cada um, e ``ROW_FEW`` recortes medem a
    régua. A tela é aceita com a mesma exigência das outras (``SCREEN_LIKE``), e o nome com a de ``assign``. ``bad``: as telas já
    recusadas. Medir uma tela leva uns 2 s: de cada round vão as ``FEW_SCREENS`` com mais mortes nossas. ``kept`` recebe o leitor das
    telas aceitas."""
    reads, seen = [Read() for _ in events], {k[0] for k in reader.screens} | bad
    lost = [i for i, e in enumerate(events) if e.lines and not {t for t, _ in e.lines} & seen]
    rows, count, there = _own_rows(feed, events), Counter(), defaultdict(set)
    for (tile, pos, _), ids in rows.items():
        count[tile] += len(ids) if pos == 0 and len(ids) >= ROW_FEW else 0
    for i in lost:
        there[(events[i].game, events[i].round_no)] |= {t for t, _ in events[i].lines if count[t]}
    tiles = {t for g in there.values() for t in sorted(g, key=lambda t: (-count[t], t))[:FEW_SCREENS]}
    rows = {k: v for k, v in rows.items() if k[0] in tiles}
    if not names or not rows:
        return reads
    few = Reader(reader.font, rulers(feed.crops, rows, ours, letters(), ROW_FEW), reader.prices)
    few.shift, few.slack = dict(reader.shift), dict(reader.slack)
    likes = few.learn(_known_words(few, feed, events, ours, ROW_FEW)) if few.screens else {}
    good = {k[0] for k, v in likes.items() if k[1] == 0 and v >= SCREEN_LIKE}
    few.screens = {k: v for k, v in few.screens.items() if k[0] in good}
    if few.screens:
        few.add_bins()
        for i, got in zip(lost, assign(Fits(few, feed), [events[i] for i in lost], names, ours, strict=True)):
            reads[i] = got
        if kept is not None:
            kept.append(few)
    return reads


@dataclass
class Reading:
    """O que o kill feed diz de um vídeo. ``why``: por que nada foi lido."""

    events: list[Event]
    why: str = ""
    names: list[str] = field(default_factory=list)                   # os adversários, também os mal lidos
    found: dict[str, Name] = field(default_factory=dict)
    ok: dict[str, bool] = field(default_factory=dict)                # os bem lidos (``trusted``)
    reads: list[Read] = field(default_factory=list)                  # o nome de cada lance, antes das regras do jogo
    reader: Reader | None = None
    ours: dict[str, str] = field(default_factory=dict)
    bad: set[int] = field(default_factory=set)                       # as telas em que nem as palavras conhecidas casam
    short: list[Read] = field(default_factory=list)                  # o nome dos lances que só as telas curtas mostram
    few: list[Reader] = field(default_factory=list)                  # ... e o leitor delas (``releitura`` lê as linhas com ele)

    def read_short(self, feed: Feed, good: dict[str, bool]) -> None:
        """Lê os lances que só aparecem nas telas sem régua (``_short_screens``), com os nomes ``good`` já achados nas outras."""
        if self.reader is not None:
            self.few = []
            self.short = _short_screens(self.reader, feed, self.events, [n for n in self.names if good[n]], self.ours, self.bad, self.few)

    def read_left(self, feed: Feed, names: list[str], good: dict[str, bool], same: dict[str, str]) -> None:
        """Os lances que ficaram sem nome, agora com a lista fechada (``closed``), em que o nome lido pode ter dado lugar à grafia do
        lobby (``same``). Os nomes novos ganham antes o encaixe das letras, com as kills que são deles. Os que tinham o nome que deu lugar
        são lidos de novo também: um nome mal lido junta às vezes os lances de dois adversários, e quem casava com ele pode ser o outro
        (numa live, dois pares de kills do mesmo round saíam no mesmo adversário). Sem nome na lista fechada, vale a troca da grafia."""
        drawn = [i for i, x in enumerate(self.reads) if x.name not in names and same.get(x.name) in names]
        self.reads, self.short = ([replace(x, name=same[x.name]) if x.name not in names and same.get(x.name) in names else x for x in reads]
                                  for reads in (self.reads, self.short))
        left = [i for i, x in enumerate(self.reads) if x.name == UNKNOWN or not good.get(x.name)]
        first = assign(Fits(self.reader, feed), [e for e in self.events if e.kind == KILL], names, self.ours)
        for n in (n for n in names if n not in self.names):
            shots = shots_right(self.reader, feed, [i for x in first if x.name == n for i in x.rows], 1)
            if shots:
                self.reader.fit(shots, n)
        self.short = self.short or [Read() for _ in self.events]
        fits = Fits(self.reader, feed)
        for i, x in zip(left, assign(fits, [self.events[i] for i in left], names, self.ours, strict=True)):
            if x.name != UNKNOWN:
                self.short[i] = x
        for i, x in zip(drawn, assign(fits, [self.events[i] for i in drawn], names, self.ours, strict=True)):
            if x.name != UNKNOWN:
                self.reads[i] = x

    def lines(self, good: dict[str, bool] | None = None) -> tuple[list[str], dict[str, int]]:
        """(o nome de cada lance, ou "?"; quantos cada regra do jogo tirou), só com os nomes ``good`` (os ``ok``)."""
        good = self.ok if good is None else good
        if not self.names:
            return [UNKNOWN] * len(self.events), {}
        now = [x if x.name == UNKNOWN or good[x.name] else Read(UNKNOWN, x.gap, x.agree) for x in self.reads]
        names, notes = game_rules(self.events, now)
        # os das telas curtas entram um round de cada vez, e só se nenhum nome que já saía muda pelas regras do jogo
        rounds = defaultdict(list)
        for i, x in enumerate(self.short):
            if x.name != UNKNOWN and good[x.name]:
                rounds[(self.events[i].game, self.events[i].round_no)].append(i)
        for ids in rounds.values():
            more = [self.short[i] if i in ids else x for i, x in enumerate(now)]
            got, said = game_rules(self.events, more)
            if all(old in (UNKNOWN, new) for old, new in zip(names, got)):
                now, names, notes = more, got, said
        return names, notes


def read(feed: Feed, events: list[Event], ours: dict[str, str] | None = None, tell=None) -> Reading:
    """Os adversários do vídeo e o nome de cada lance. ``tell()``: chamado a cada passo demorado; uma exceção dele para a leitura.

    (0.17.65) O lance que não ensina (``Event.teaches``) só entra na hora de dar o nome: a busca é sensível, e dois lances certos a mais,
    com a linha repartida ou apagada, já trocavam letras do nick de um adversário no vídeo inteiro."""
    tell = tell or (lambda: None)
    ours, everyone = dict(ours or OURS), list(events)
    events = [e for e in everyone if e.teaches]
    lines = [(tile, feed.by_line[line][0]) for e in events for tile, line in e.lines if feed.by_line.get(line)]
    if sum(int(feed.tile_of[i]) == tile for tile, i in lines) < .98 * max(1, len(lines)):
        return Reading(everyone, "os recortes são de outra leitura do vídeo")
    font, table = Font(), letters()
    screens = rulers(feed.crops, _own_rows(feed, events), ours, table)
    tell()
    if not screens:
        return Reading(everyone, "nenhuma tela com os nossos nicks")
    fixed = notices(font, feed.crops, feed.tile_of, feed.pos_of, screens)
    prices = writing_prices(font.chars)
    for again in range(2):
        reader = Reader(font, dict(screens), prices)
        known = _known_words(reader, feed, events, ours) + fixed
        likes = reader.learn(known)
        tell()
        now = ours if again else _own_nicks(reader, feed, events, ours)
        if now == ours:
            break
        ours = now
    bad = {k[0] for k, v in likes.items() if k[1] == 0 and v < SCREEN_LIKE}
    reader.screens = {k: v for k, v in reader.screens.items() if k[0] not in bad}
    if not reader.screens:
        return Reading(everyone, "nenhuma tela legível")
    reader.add_bins()
    finder = _Finder(reader, feed, events, ours, known, tell)
    names, fits = finder.run()
    if not names:
        return Reading(everyone, "nenhum nome lido")
    events = everyone
    for i, lines in _lost_deaths(fits, events, ours).items():
        e = events[i]
        events[i] = Event(e.kind, e.who, e.game, e.round_no, e.t if e.t is not None else float(feed.born[lines[0][1]]), lines)
    return Reading(events, "", names, {n: finder.found[n] for n in names}, trusted(names, finder.found, finder.first, ours),
                   assign(fits, events, names, ours, strict=True), reader, ours, bad)
