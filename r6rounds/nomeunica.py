"""A sigla do time do adversário na live de UMA TELA SÓ: "Kyno" -> "Kyno.DZ".

O nome já saiu do OCR (``oponente``), que é seguro na letra grande da tela única, menos nas que têm a mesma forma: ele lê "Kyno.Dz"
onde o jogo escreve "Kyno.DZ", e "Monk.cg" onde está "Monk.C9". No nome isso se resolve nos votos das leituras; na sigla, de 2 a 5
letras quase sempre maiúsculas, não. Aqui a imagem decide: cada jeito de escrever a sigla é desenhado com as letras do jogo
(``feedletras``), junto com o nome, e comparado com os recortes das linhas do kill feed em que os jogadores dela aparecem.

A sigla que a imagem não decide não sai: fica "Kyno". Nenhum nome nem sigla vem de fora do vídeo.

O nome do TAB também é conferido com o que o OCR lê nas linhas do kill feed (``misread``): no CAG 12/4 Villa o TAB dava sempre
"DOMan" e "NIna" (noutro round, "OMan"), e o kill feed diz "DDMan" e "Nina". Se os dois discordam e a imagem dá razão ao kill feed, o
nome é o dele; se não dá, o que muda entre eles vira "?".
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
from .oponente import CLEAR, DOUBT, Lines, Roster, Tab, key, shown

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
NEAR = 2                      # letras de diferença entre o nick do TAB e o do kill feed, no mesmo jogador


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


def misread(kills: dict, players: dict[str, str]) -> dict[str, tuple[str, bool]]:
    """{o nome do TAB: (como o kill feed o escreve, se quase todas as leituras dizem isso)} dos nomes que o OCR das linhas do feed lê
    mais vezes com outra letra, ou com uma letra a mais ou a menos. ``players``: {o nome: como o TAB o escreve, com a sigla}."""
    texts = ["".join(str(read[2]).split()) for read in kills.get("ocr") or ()]
    out = _resized(texts, players)
    for name in (n for n in players if n not in out and len(n) >= feedocr.NICK_LETTERS):
        votes: Counter = Counter()
        for text in texts:
            ends = [k + len(name) for k in range(len(text) - len(name) + 1) if not text[k + len(name):k + len(name) + 1].isalpha()]
            near = [w for w in (text[e - len(name):e] for e in ends) if "." not in w and sum(a != b for a, b in zip(w, name)) <= 1]
            if near:
                votes[name if name in near else near[0]] += 1
        if votes:
            best, n = max(votes.items(), key=lambda kv: (kv[1], kv[0] == name, kv[0]))
            if best != name and not any(key(best) == key(other) for other in players if other != name):
                out[name] = best, n >= max(2, CLEAR * votes[name])
    return out


def _resized(texts: list[str], players: dict[str, str]) -> dict[str, tuple[str, bool]]:
    """``misread`` dos nomes que o kill feed escreve com outro tamanho: o texto de adversário mais lido nele, dos que ficam a até
    ``NEAR`` letras do nick do TAB e mais perto dele que dos outros, não é o nick."""
    reads = [p.enemy or p.other for p in map(feedocr.parse, texts) if p is not None]
    count, nicks, out = Counter(map(feedocr._key, reads)), {name: key(text) for name, text in players.items()}, {}
    for name, nick in nicks.items():
        others = [n for n in nicks.values() if n != nick]
        near = [(n, r) for r, n in count.items() if (d := feedocr._lev(r, nick)) <= NEAR and all(feedocr._lev(r, x) > d for x in others)]
        n, best = max(near, default=(0, nick))
        size, tag = len(key(name)), nick[len(key(name)):]
        stem = best[:len(best) - len(tag)]
        if (n < feedocr.ROSTER_MIN or count[nick] >= feedocr.ROSTER_MIN and n < CLEAR * count[nick]
                or not best.endswith(tag) or len(stem) == size or len(stem) < feedocr.NICK_LETTERS):
            continue
        said = Counter(w for text in texts for k in range(len(text) - len(stem) + 1)
                       if feedocr.canon(w := text[k:k + len(stem)]) == stem)
        if said:
            out[name] = max(said, key=lambda w: (said[w], w)), True
    return out


def _between(name: str, best: str) -> str:
    """O que as duas grafias têm igual, com "?" no que muda."""
    if len(name) == len(best):
        return "".join(a if a == b else DOUBT for a, b in zip(name, best))
    small = min(len(name), len(best))
    head = next((i for i in range(small) if name[i] != best[i]), small)
    tail = next((i for i in range(small - head) if name[-1 - i] != best[-1 - i]), small - head)
    return name[:head] + DOUBT + name[len(name) - tail:]


def settle(judge: Judge, rows: list[int], name: str, best: str, clear: bool, rest: str = "") -> str:
    """O nome entre o do TAB (``name``) e o do kill feed (``best``): o do feed, se as leituras dele e a imagem dizem; ou "?" no que
    muda. Com uma letra a mais ou a menos vale também o do TAB, se é ele que a imagem mostra (a letra a mais era de um ícone).
    ``rest``: a sigla, que diz onde o nome acaba."""
    if not clear or not all(c in judge.font.index for c in name + best + rest):
        return _between(name, best)
    if len(name) == len(best):
        parts = judge.parts(rows, best)
        sure = _gain(judge, parts, best, name) / max(EXPECT, _apart(judge, best, name)) if parts else 0
        return best if sure >= SURE else _between(name, best)
    # (um nome pode caber inteiro no outro, e aí a imagem do comprido dá razão aos dois: conta também o que se espera se for o curto)
    theirs, tabs = best + rest, name + rest
    parts = judge.parts(rows, max(theirs, tabs, key=len))
    if parts:
        up, down = _apart(judge, theirs, tabs), _apart(judge, tabs, theirs)
        at = (_gain(judge, parts, theirs, tabs) + down) / max(EXPECT, up + down)
        if abs(at - .5) >= SURE:
            return best if at > .5 else name
    return _between(name, best)


def _gain(judge: Judge, parts: list[np.ndarray], a: str, b: str) -> float:
    """Quanto os recortes se parecem mais com ``a`` que com ``b``."""
    return float((judge.table(parts, a) - judge.table(parts, b)).mean())


def _apart(judge: Judge, a: str, b: str) -> float:
    """Quanto ``b`` perde num recorte em que está escrito ``a``."""
    wide = max(8, judge.draw(b).shape[1] - judge.draw(a).shape[1] + 8)
    return 1 - judge.like(np.pad(judge.draw(a), wide), b)[0]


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
    other = misread(kills, written)
    if crops is None or not written:
        return out | {name: _between(name, best) for name, (best, _) in other.items()}
    rows = _rows(kills, crops, Roster({key(name): name for name in written} | {key(best): name for name, (best, _) in other.items()}))
    judge = Judge(np.asarray(crops["recortes"]))
    words = [(i, written[name]) for name, ids in rows.items() if name not in other for i in ids[:TUNE]]
    if not words:
        words = [(i, written[name]) for name, ids in rows.items() for i in ids[:TUNE]]
    if words:
        judge.tune(words)
    # (o nome que sai, e o que é desenhado para achar a sigla: ele, ou o do kill feed se ficou dúvida)
    final = {name: settle(judge, rows.get(name, []), name, *found, written[name][len(name):]) for name, found in other.items()}
    out |= final
    if not words:
        return out
    drawn = {name: best if DOUBT in final[name] else final[name] for name, (best, _) in other.items()}
    written = {name: drawn[name] + text[len(name):] if name in drawn else text for name, text in written.items()}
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
            tag = pick(judge, {drawn.get(name, name): found for name, found in parts.items()},
                       Counter(players.values()).most_common(1)[0][0])
            out |= {name: f"{final.get(name, name)}.{tag}" for name in players if tag}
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
