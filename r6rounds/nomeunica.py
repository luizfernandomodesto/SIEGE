"""A sigla do time do adversário na live de UMA TELA SÓ: "Kyno" -> "Kyno.DZ".

O nome já saiu do OCR (``oponente``), que é seguro na letra grande da tela única, menos nas que têm a mesma forma: ele lê "Kyno.Dz"
onde o jogo escreve "Kyno.DZ", e "Monk.cg" onde está "Monk.C9". No nome isso se resolve nos votos das leituras; na sigla, de 2 a 5
letras quase sempre maiúsculas, não. Aqui a imagem decide: cada jeito de escrever a sigla é desenhado com as letras do jogo
(``feedletras``), junto com o nome, e comparado com os recortes das linhas do kill feed em que os jogadores dela aparecem.

A sigla que a imagem não decide não sai: fica "Kyno". Nenhum nome nem sigla vem de fora do vídeo.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from itertools import product

import cv2
import numpy as np

from . import feedocr
from .feedletras import ALPHABET, PAD, Font
from .killfeed import from_readings
from .lobbynomes import retag, team_tag
from .oponente import Lines, Roster, Tab, key, shown

SCALE = .5                    # o desenho das letras é feito em meio px da tela de 1080 linhas
SCALES = np.arange(.3, .72, .01)
BLURS = (.8, 1.2, 1.7, 2.3)
CROPS, LOOK, LEAST = 14, 40, 3        # recortes por jogador, dos primeiros tantos dele, e o mínimo deles
SEEN, DOTS = .1, 10           # quem o TAB mostrou menos que esta parte do mais visto é ruído; e as leituras de um ponto no fim
TUNE = 4                      # ... e os que acertam o tamanho e o borrão da letra
LIKE = .6                     # o recorte em que o nome não casa isto não é usado
SURE = .2                     # a posição (``position``) da sigla escolhida sobre cada outra
EXPECT = .004                 # o que se espera de uma troca, no mínimo
# as letras que o OCR troca por terem a mesma forma
SAME = {**{c: c + c.upper() for c in "cosuvwxzpky"}, "g": "g9", "0": "0Oo", "o": "oO0", "5": "5S", "s": "sS5", "1": "1Il", "i": "iI1",
        "l": "lI1"}
MOST = 64                     # jeitos de escrever uma sigla


def writings(tag: str) -> list[str]:
    """Os jeitos de escrever a sigla que o OCR leria igual."""
    return ["".join(x) for x in product(*(SAME.get(c, SAME.get(c.lower(), c) if c.lower() in "cosuvwxzpky9" else c) for c in tag))][:MOST]


class Judge:
    """Compara grafias com os recortes de um vídeo."""

    def __init__(self, crops: np.ndarray):
        self.crops, self.font = crops, Font()
        self.scale, self.blur = SCALE, BLURS[1]
        self._drawn: dict = {}

    def draw(self, text: str) -> np.ndarray:
        """O texto como a tela o mostra, só com a tinta dele e uma beirada."""
        key = text, round(self.scale, 3), self.blur
        if key not in self._drawn:
            im = cv2.GaussianBlur(self.font.compose(text)[0][:, PAD - 4:4 - PAD], (0, 0), self.blur)
            self._drawn[key] = cv2.resize(im, None, fx=self.scale, fy=self.scale, interpolation=cv2.INTER_AREA)
        return self._drawn[key]

    def like(self, part: np.ndarray, text: str) -> tuple[float, tuple[int, int]]:
        """(a semelhança do texto no melhor lugar do recorte, o lugar)."""
        t = self.draw(text)
        if t.shape[0] > part.shape[0] or t.shape[1] > part.shape[1]:
            return -1., (0, 0)
        _, best, _, at = cv2.minMaxLoc(cv2.matchTemplate(part, t, cv2.TM_CCOEFF_NORMED))
        return float(best), at

    def tune(self, words: list[tuple[int, str]]) -> None:
        """O tamanho e o borrão da letra neste vídeo. ``words``: [(recorte, o que está escrito nele)]."""
        def value(scale: float, blur: float) -> float:
            self.scale, self.blur = scale, blur
            return float(np.mean([self.like(self.crops[i].astype(np.float32), t)[0] for i, t in words]))

        best = max((value(s, b), s, b) for s in SCALES[::4] for b in BLURS[1:2])
        best = max((value(s, b), s, b) for s in np.arange(best[1] - .04, best[1] + .041, .01) for b in BLURS)
        self.scale, self.blur = best[1:]
        self._drawn.clear()

    def parts(self, rows: list[int], text: str) -> list[np.ndarray]:
        """O pedaço de cada recorte em que o nome está, os que casam melhor com ``text``."""
        found = []
        for i in rows:
            crop = self.crops[i].astype(np.float32)
            v, (x, y) = self.like(crop, text)
            if v >= LIKE:
                h, w = self.draw(text).shape
                found.append((v, crop[max(0, y - 3):y + h + 3, max(0, x - w // 5 - 6):x + w + w // 5 + 6]))
        return [p for _, p in sorted(found, key=lambda x: -x[0])[:CROPS]]

    def table(self, parts: list[np.ndarray], text: str) -> np.ndarray:
        return np.array([self.like(p, text)[0] for p in parts])


def pick(judge: Judge, players: dict[str, list[np.ndarray]], tag: str) -> str:
    """Como se escreve a sigla ``tag`` dos ``players`` ({nome sem a sigla: os recortes dele}); "" sem certeza."""
    tags = [t for t in writings(tag) if all(c in judge.font.index for c in t)]
    like = {t: np.concatenate([judge.table(parts, f"{name}.{t}") for name, parts in players.items()]) for t in tags}
    if not like or not len(like[tags[0]]):
        return ""
    best = max(tags, key=lambda t: like[t].mean())
    for t in tags:
        if t != best:
            far = np.mean([1 - judge.like(np.pad(judge.draw(f"{n}.{best}"), 8), f"{n}.{t}")[0] for n in players])
            if (like[best] - like[t]).mean() / max(EXPECT, far) < SURE:
                return ""
    return best


def _plain(tag: str) -> str:
    """A sigla sem o que o OCR troca: a mesma para "cg", "C9" e "Cg"."""
    return "".join(min((SAME.get(c) or SAME.get(c.lower(), c)).lower()) for c in tag.replace("9", "g"))


def names(kills: dict, crops: dict | None) -> dict[str, str]:
    """{o nome como o ``oponente`` o escreve: com a sigla} dos adversários de uma live de uma tela só, pelas leituras do kill
    feed e pelos recortes dele (o kills_linhas.npz). Quem não está aqui fica sem a sigla."""
    tab = Tab(kills.get("tab"))
    common = team_tag([nicks for _, nicks in tab.records])
    written: dict[str, str] = {}                         # o nome -> como o OCR o leu mais vezes, inteiro
    out: dict[str, str] = {}
    seen = sorted((sum(c.values()), i) for i, c in enumerate(tab.spelling))[::-1]
    for n, i in seen:
        if n >= SEEN * seen[0][0]:
            text, times = max(tab.spelling[i].items(), key=lambda kv: (kv[1], kv[0]))
            name, text = shown(text), "".join(c for c in retag(text, *common) if c in ALPHABET)
            written.setdefault(name, text)
            if text == name + "." and times >= max(DOTS, .9 * n):      # (o nick que acaba em ponto: "surfego.")
                out[name] = text
    if crops is None or not written:
        return out
    rows = _rows(kills, crops, Roster({key(name): name for name in written}))
    judge = Judge(np.asarray(crops["recortes"]))
    words = [(i, written[name]) for name, ids in rows.items() for i in ids[:TUNE]]
    if not words:
        return out
    judge.tune(words)
    # os jogadores de cada sigla, juntos: um que só aparece num recorte tem a mesma dos outros
    teams: dict[str, dict[str, str]] = defaultdict(dict)
    for name, text in written.items():
        stem, dot, tag = text.rpartition(".")
        if stem and tag:
            teams[_plain(tag)][name] = tag
    for players in teams.values():
        parts = {name: judge.parts(rows.get(name, []), written[name]) for name in players}
        parts = {name: found for name, found in parts.items() if found}
        if sum(map(len, parts.values())) >= LEAST:
            tag = pick(judge, parts, Counter(players.values()).most_common(1)[0][0])
            out |= {name: f"{name}.{tag}" for name in players if tag}
    return out


def _rows(kills: dict, crops: dict, roster: Roster) -> dict[str, list[int]]:
    """Os recortes em que cada adversário do ``roster`` aparece, os ``LOOK`` primeiros."""
    lines, first, out = Lines(kills), {}, defaultdict(list)
    for i, line in enumerate(np.asarray(crops["linha"])):
        first.setdefault(int(line), i)
    for line in feedocr.feed_lines(from_readings(kills), kills["ocr"], kills.get("ocr_vizinhas"), kills.get("ocr_emendas")):
        found = {roster.name(text) for read in line.reads for text in (read.enemy, read.other) if text} - {None}
        i = first.get(lines.find(line))
        if len(found) == 1 and i is not None:
            out[found.pop()].append(i)
    return {name: sorted(set(ids))[:LOOK] for name, ids in out.items()}
