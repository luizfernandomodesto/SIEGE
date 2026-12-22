"""O personagem (operador) de cada jogador nosso em cada round, lido na escolha de operador (por enquanto só na defesa).

Pedido do analista (22/12): "identifique quais personagens meu time está usando em cada rodada. Na defesa é fácil, naquela
parte em que o dono da tela está sempre à direita também mostra o ícone de cada personagem, o nome por escrito e o nome do
player". Cada tela mostra os cinco cards do time: a foto, o nome do operador em letras grandes e, na plaquinha clara de
baixo, o nick. A fileira é a mesma do ``donocard`` (dono da tela) e a faixa logo abaixo dela é a da bomb (``bombsite``).

Leitura (``PickWatcher``, na passada do kill feed, só nos quadros em que a faixa da bomb da defesa apareceu na tela: no
resto do vídeo não custa nada):

1. cada card vira dois recortes de tamanho padrão (o passo entre os cards vale ``STEP_PX``): o nome e o nick. Os lugares são
   contados da direita, porque a tela cortada na borda esconde parte do card da esquerda;
2. o nome é comparado com os moldes (``assets/personagens.npz``: a média dos recortes das lives de treino, até 3 por
   operador, porque a tela final da escolha usa letras menores). Sem nota ou folga, o OCR lê o texto. O recorte igual ao do
   quadro anterior não é lido de novo;
3. o nick tem 4 a 5 px de altura e o OCR não o lê, mas são só cinco nomes de larguras diferentes: a nota de cada um fica
   gravada, e quem é quem sai da soma (``_people``): cinco cards, cinco pessoas diferentes.

Medido em fotos das lives de treino, com os moldes de metade das lives medidos na outra metade: nick certo em 4.015 de 4.027
cards sozinhos e em 3.965 de 3.965 com os cinco da tela juntos; nome pelo molde com nota e folga, 97% dos cards, 2 diferentes
da maioria das telas em 5.911.

Decisão (``decide``): o jogador pode trocar até o fim da escolha, então vale o que as telas mostram por último, com a mesma
cautela da bomb (o atraso entre as telas, e na grade duas telas mostrando o mesmo no fim); senão sai "?".
"""

from __future__ import annotations

import itertools
import time
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from .bombsite import MIN_BOTTOM, RANDOM, last_shown
from .cause import DEF, for_decision
from .donocard import NAMES as PLAYERS
from .donocard import _plate_top, plate_row
from .reveal import DEF as DEF_OPS
from .reveal import DIGIT_LETTERS, _plain
from .reveal import NAMES as OPS

MOLDS_FILE = Path(__file__).resolve().parent / "assets" / "personagens.npz"
DOUBT = "?"                     # o card apareceu, mas não dá para saber com qual personagem o jogador ficou
CARDS = 5

# sigla -> o nome como a tela escreve ("Noor" não estava nas revelações dos bans)
NAMES = {code: names[0] for code, names in OPS[DEF_OPS].items()} | {"NOO": "NOOR"}
SHOWN = {"JAG": "Jäger", "TUB": "Tubarão", "SKO": "Skopós"}        # com acento, como no jogo

# --- Recortes (em frações do passo entre os cards; ``STEP_PX`` px por passo) ------------------------------------------
STEP_PX = 240.0
CARD_W = 0.94
NAME_BOX = (0.0, -0.26, CARD_W, 0.24)       # x, y (a partir do topo da plaquinha), largura, altura
NICK_BOX = (0.0, 0.0, 0.48, 0.125)
LINE_BOX = (0.16, -0.235, 0.78, 0.19)       # o nome sem o ícone, para o OCR
LINE_H = 50                                 # altura desse recorte (px)
NAME_BLUR, NICK_BLUR = 31, 25               # "só letras": o claro (nome) ou o escuro (nick) acima da média em volta
NAME_AT = (6, 30, 52, 118)                  # onde o nome é procurado no recorte: y0, x0, y1 e a largura (px)

# --- Leitura ---------------------------------------------------------------------------------------------------------
NAME_MIN, NAME_GAP = 0.75, 0.10             # nota do molde e folga para o 2º operador
TEXT_MIN, TEXT_GAP = 0.80, 0.10             # semelhança do texto do OCR com o nome, e a folga
EMPTY_STD = 12.0                            # o lugar do nome sem letras (o jogador ainda não escolheu)
FINALISTS = 12                              # moldes comparados no tamanho inteiro (``_best``)
SAME = 2.0                                  # diferença média (níveis de cinza) até isso: o mesmo recorte
GAP_S = 1.6                                 # quadros a até isso um do outro: a mesma corrida
UNREAD = "?"                                # a sigla gravada quando o card tem um nome que não deu para ler

# --- Decisão ---------------------------------------------------------------------------------------------------------
NICK_MIN = 0.75                             # nota média do nick para ele valer...
NICK_GAP = 0.04                             # ... e quanto a melhor distribuição dos nomes ganha da melhor sem ele ali
YOU = "YOU"                                 # o card do dono da tela, em vez do nick (o jogo do Hotancold)
YOU_MIN = 0.93
SAME_PERSON = 0.82                          # a nota média do nick do jogador nas telas do round: nas lives de treino, nunca menos que
                                            # isso em 2.100 (jogador, foto). Abaixo: um reserva no lugar dele, ou a tag que mudou


def name_of(code: str) -> str:
    """O nome do personagem como no jogo: "MIR" -> "Mira"."""
    return SHOWN.get(code) or NAMES.get(code, code).capitalize()


@lru_cache(maxsize=1)
def molds() -> dict[str, tuple[list[str], list[np.ndarray], list[np.ndarray]]]:
    """Dos nicks e dos nomes: (de quem é cada molde, os moldes, os moldes na metade do tamanho)."""
    out = {}
    with np.load(MOLDS_FILE) as z:
        for what, of in (("nicks", "nick_de"), ("nomes", "nome_de")):
            full = [m.astype(np.float32) for m in z[what]]
            out[what] = [str(n) for n in z[of]], full, [_half(m) for m in full]
    return out


# ---------------------------------------------------------------------------- leitura

def cards(tile: np.ndarray) -> tuple[list[tuple[float, bool]], float, float] | None:
    """([(x da esquerda do card, a plaquinha dele aparece)] dos 5 lugares, o passo, o topo das plaquinhas); None se a tela
    não mostra a fileira. O passo é a mediana: a plaquinha cortada na borda da tela parece mais estreita."""
    row = plate_row(tile)
    if row is None:
        return None
    centers = [(a + b) / 2 for a, b in row["plates"]]
    gaps = np.diff(centers)
    step = float(np.median(gaps / np.round(gaps / gaps.min())))
    wide = float(np.median([b - a for a, b in row["plates"]]))
    right = row["plates"][-1][1] - wide / 2
    at = [right - k * step for k in range(CARDS)][::-1]
    return [(x - wide / 2, any(abs(x - c) < 0.25 * step for c in centers)) for x in at], step, float(_plate_top(tile, row))


def _cut(tile: np.ndarray, x: float, top: float, step: float, box: tuple, scale: float) -> np.ndarray:
    bx, by, bw, bh = box
    m = np.float32([[scale, 0, -(x + bx * step) * scale], [0, scale, -(top + by * step) * scale]])
    size = int(round(bw * step * scale)), int(round(bh * step * scale))
    return cv2.warpAffine(tile, m, size, flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def _gray(image: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)


def _half(image: np.ndarray) -> np.ndarray:
    return cv2.resize(image, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)


def _note(image: np.ndarray, mold: np.ndarray) -> float:
    return float(cv2.matchTemplate(image, mold, cv2.TM_CCOEFF_NORMED).max())


def _best(image: np.ndarray, names: list[str], wanted: list[np.ndarray], halves: list[np.ndarray]) -> dict[str, float]:
    """A nota de cada nome (o melhor molde dele). Com muitos moldes, só os ``FINALISTS`` melhores na metade do tamanho são
    comparados no tamanho inteiro."""
    at = range(len(names))
    if len(names) > FINALISTS:
        small = _half(image)
        at = sorted(at, key=lambda i: -_note(small, halves[i]))[:FINALISTS]
    out: dict[str, float] = {}
    for i in at:
        out[names[i]] = max(out.get(names[i], -1.0), _note(image, wanted[i]))
    return out


def nick_notes(nick: np.ndarray) -> list[float]:
    """A nota de cada jogador (``PLAYERS``) e a do "YOU" no recorte do nick (a 2 x ``STEP_PX``, em cinza)."""
    g = cv2.resize(nick, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA).astype(np.float32)
    got = _best(np.clip(cv2.blur(g, (NICK_BLUR, NICK_BLUR)) - g, 0, None), *molds()["nicks"])
    return [got[who] for who in (*PLAYERS, YOU)]


def by_text(text: str) -> tuple[str, float] | None:
    """(sigla, semelhança) do defensor no texto do OCR; None na dúvida. O fundo do card às vezes vira letra depois do nome
    ("ELAATS", "NOORIIN"): vale também o começo do texto, do tamanho do nome."""
    from difflib import SequenceMatcher

    plain = _plain(text).translate(DIGIT_LETTERS)
    if len(plain) < 2:
        return None
    rank = sorted(((SequenceMatcher(None, plain, name).ratio(), code) for code, name in NAMES.items()), reverse=True)
    if rank[0][0] >= TEXT_MIN and rank[0][0] - rank[1][0] >= TEXT_GAP:
        return rank[0][1], rank[0][0]
    starts = [code for code, name in NAMES.items() if plain.startswith(name) and len(plain) <= len(name) + 3]
    return (starts[0], TEXT_MIN) if len(starts) == 1 else None


def read_name(tile: np.ndarray, x: float, top: float, step: float, name: np.ndarray, reader=None) -> tuple[str | None, float]:
    """(sigla do operador, nota) do card; ("", 0) no card sem nome (o jogador ainda não escolheu); (None, 0) na dúvida."""
    g = name.astype(np.float32)
    y0, x0, y1, w = NAME_AT
    here = g[y0:y1, x0:x0 + w]
    got = sorted(((v, k) for k, v in _best(np.clip(g - cv2.blur(g, (NAME_BLUR, NAME_BLUR)), 0, None)[y0:y1, x0:x0 + w],
                                           *molds()["nomes"]).items()), reverse=True)
    if got[0][0] >= NAME_MIN and got[0][0] - got[1][0] >= NAME_GAP:
        return got[0][1], got[0][0]
    if float(here[20:40].std()) < EMPTY_STD:
        return "", 0.0
    if reader is None:
        return None, 0.0
    line = _gray(_cut(tile, x, top, step, LINE_BOX, LINE_H / (LINE_BOX[3] * step))).astype(np.float32)
    lo, hi = np.percentile(line, (20, 99.5))
    line = np.clip((line - lo) * 255.0 / max(1.0, hi - lo), 0, 255).astype(np.uint8)
    text, _ = reader.recognize(cv2.cvtColor(line, cv2.COLOR_GRAY2BGR))
    return by_text(text) or (None, 0.0)


class PickWatcher:
    """Lê o personagem e o nick dos cinco cards em todas as telas, na passada do kill feed (``look`` para cada tela de cada
    quadro em que a faixa da bomb da defesa apareceu).

    ``to_dict``: as leituras seguidas do mesmo card com o mesmo personagem, [tela, lugar (0 a 4, da esquerda para a direita; o 4
    é o do dono da tela), 1ª hora, última hora, quadros, largura da tela, sigla ("" = card sem escolha; ``UNREAD`` = tem um
    nome, que não deu para ler: um operador novo no jogo, por exemplo), nota do nome
    (centésimos), notas do nick (centésimos, na ordem de ``PLAYERS``, e a do "YOU")]."""

    def __init__(self, reader=None):
        self.reader = reader
        self.runs: list[list] = []
        self._open: dict[tuple[int, int], tuple] = {}      # (tela, lugar) -> (corrida, recorte do nome, recorte do nick)
        self.frames = 0
        self.names = 0
        self.errors = 0
        self.error = ""
        self.seconds = 0.0

    def look(self, t: float, tile: np.ndarray, index: int) -> None:
        t0 = time.perf_counter()
        try:
            found = cards(tile)
            if found is None:
                return
            self.frames += 1
            places, step, top = found
            for k, (x, shown) in enumerate(places):
                if shown:
                    self._card(round(float(t), 2), tile, int(index), k, x, step, top)
        except Exception as exc:      # noqa: BLE001 (o personagem é só mais uma coluna: o kill feed segue)
            self.errors += 1
            self.error = f"{type(exc).__name__}: {exc}"
        finally:
            self.seconds += time.perf_counter() - t0

    def _card(self, t: float, tile: np.ndarray, index: int, k: int, x: float, step: float, top: float) -> None:
        scale = STEP_PX / step
        name = _gray(_cut(tile, x, top, step, NAME_BOX, scale))
        nick = _gray(_cut(tile, x, top, step, NICK_BOX, 2 * scale))
        run, old_name, old_nick, code, notes = self._open.get((index, k), (None, None, None, None, None))
        near = run is not None and t - run[3] <= GAP_S
        note = 0.0
        if not (near and _alike(name, old_name)):
            self.names += 1
            code, note = read_name(tile, x, top, step, name, self.reader)
        if code is None:
            code = UNREAD
        if not (near and _alike(nick, old_nick)):
            notes = nick_notes(nick)
        if near and code == run[6] and int(np.argmax(notes)) == int(np.argmax(run[8])):
            run[3], run[4], run[7] = t, run[4] + 1, max(run[7], note)
            run[8] += notes
        else:
            run = [index, k, t, t, 1, int(tile.shape[1]), code, note, np.array(notes, float)]
            self.runs.append(run)
        self._open[(index, k)] = (run, name, nick, code, notes)

    def to_dict(self) -> dict:
        """As corridas com as notas em centésimos, as do nick na média dos quadros."""
        return {"jogadores": list(PLAYERS),
                "corridas": [[*run[:7], int(round(100 * run[7])), [int(round(100 * v / run[4])) for v in run[8]]]
                             for run in self.runs]}


def _alike(a: np.ndarray, b: np.ndarray | None) -> bool:
    return b is not None and a.shape == b.shape and float(cv2.absdiff(a, b).mean()) <= SAME


# ---------------------------------------------------------------------------- decisão

_ORDERS = np.array(list(itertools.permutations(range(CARDS))))


def _people(runs: list[list]) -> dict[int, str]:
    """Lugar -> jogador, numa tela: os nicks lidos nela no round (média pelos quadros), com cinco pessoas diferentes nos
    cinco cards. A folga é a da distribuição inteira: o nick borrado ou cortado que sozinho empataria sai pelos outros
    quatro. O "YOU" só diz que o card é do dono da tela: vale quem sobrou, com os outros quatro certos."""
    total, weight = np.zeros((CARDS, len(PLAYERS) + 1)), np.zeros(CARDS)
    for run in runs:
        total[run[1]] += np.array(run[8], float) * run[4]
        weight[run[1]] += run[4]
    notes = total / np.maximum(weight, 1)[:, None] / 100
    sums = notes[np.arange(CARDS), _ORDERS].sum(axis=1)
    order = _ORDERS[sums.argmax()]
    out = {}
    for k, who in enumerate(order):
        if notes[k, who] >= NICK_MIN and sums.max() - sums[_ORDERS[:, k] != who].max() >= NICK_GAP:
            out[k] = PLAYERS[who]
    if len(out) == CARDS - 1 and CARDS - 1 not in out and notes[CARDS - 1, -1] >= YOU_MIN:
        out[CARDS - 1] = next(who for who in PLAYERS if who not in out.values())
    return out


def _orders(runs: list[list]) -> list[tuple[dict[int, str], list[list]]]:
    """Numa tela, (lugar -> jogador, as corridas) de cada trecho com a mesma ordem dos cards. Quase sempre é um só; a ordem
    muda quando outra transmissão passa a aparecer no mesmo lugar da grade no meio da escolha."""
    for cut in sorted({run[2] for run in runs})[1:]:
        sides = [_clip(runs, float("-inf"), cut), _clip(runs, cut, float("inf"))]
        if min(max(run[4] for run in side) for side in sides) < MIN_BOTTOM:
            continue
        before, after = map(_people, sides)
        if min(len(before), len(after)) >= CARDS - 1 and any(before[k] != after[k] for k in before.keys() & after.keys()):
            return _orders(sides[0]) + _orders(sides[1])
    return [(_people(runs), runs)]


def _clip(runs: list[list], start: float, end: float) -> list[list]:
    """As corridas de ``start`` (inclusive) a ``end``; a que passa do limite entra só com a parte dela."""
    out = []
    for run in runs:
        t0, t1 = max(run[2], start), min(run[3], end)
        if run[2] < end and run[3] >= start:
            share = (t1 - t0) / (run[3] - run[2]) if run[3] > run[2] else 1.0
            out.append([*run[:2], t0, t1, max(1, round(run[4] * share)), *run[5:]])
    return out


def choices(runs: list[list]) -> dict[str, str]:
    """Jogador -> sigla do personagem com que ele ficou, pelas leituras de um round; ``DOUBT`` na dúvida; quem não foi visto
    fica de fora."""
    seen: dict[str, list] = {}
    notes: dict[str, list] = {}          # as notas do nick de cada um, pelos quadros (sem o card "YOU", que não tem nick)
    for tile in {run[0] for run in runs}:
        for people, mine in _orders([run for run in runs if run[0] == tile]):
            for run in mine:
                who = people.get(run[1])
                if who is not None:
                    seen.setdefault(who, []).append(run)
                    if run[8][-1] < 100 * YOU_MIN:
                        notes.setdefault(who, []).append((run[8][PLAYERS.index(who)] / 100, run[4]))
    out = {}
    for who in PLAYERS:
        if who in seen:
            known = notes.get(who, [])
            sure = not known or sum(v * n for v, n in known) / sum(n for _, n in known) >= SAME_PERSON
            out[who] = _last_pick(seen[who]) if sure else DOUBT
    twice = [code for code in out.values() if code != DOUBT and list(out.values()).count(code) > 1]
    return {who: DOUBT if code in twice else code for who, code in out.items()}     # (dois iguais o jogo não deixa)


def _last_pick(runs: list[list]) -> str:
    """O personagem com que um jogador ficou: a mesma regra da bomb da defesa (a última escolha que as telas mostram, com o
    atraso entre elas). ``DOUBT`` quando as telas acabam num nome que não deu para ler: ele trocou, e não se sabe por quem."""
    known = [run for run in runs if run[6] != UNREAD]
    got = last_shown([[None, run[0], run[2], run[3], run[4], run[5]] for run in known], [run[6] or RANDOM for run in known])
    ends = {}                            # tela -> a última corrida dela (a ilegível num quadro só é a tela sumindo)
    for run in sorted(runs, key=lambda run: run[3]):
        if run[6] != UNREAD or run[4] >= MIN_BOTTOM:
            ends[run[0]] = run[6]
    unread = list(ends.values()).count(UNREAD)
    if not got or unread >= max(1, len(ends) - unread):
        return DOUBT
    # uma tela que ainda mostrava os cards depois de todas as que dão esse personagem, já com outro: ele pode ter trocado
    later = [run for run in known if run[6] not in (got, "") and run[2] > max(r[3] for r in known if r[6] == got)] if got != DOUBT else []
    return DOUBT if later else got


def decide(maps, data: dict | None) -> None:
    """Põe em cada round de defesa os personagens (``ev.picks``, {"Atom": "MIR", ...}), pelas leituras de
    ``PickWatcher.to_dict``, nas janelas da passada do kill feed (como ``bombsite.decide``). Nenhuma outra decisão os usa."""
    runs = _saved(data)
    if not runs:
        return
    from .killfeed import _windows

    for ev, lo, hi, _ in _windows(maps):
        ev.picks = _between(runs, lo, hi, ev)


def _saved(data: dict | None) -> list[list]:
    """As corridas gravadas; nenhuma se são de outro time de jogadores ou de um formato que não é este."""
    if not data or data.get("jogadores") != list(PLAYERS):
        return []
    runs = data.get("corridas") or []
    return runs if all(len(run) == 9 and 0 <= run[1] < CARDS and len(run[8]) == len(PLAYERS) + 1 for run in runs) else []


def _between(runs: list[list], lo: float, hi: float, ev) -> dict[str, str]:
    if for_decision(ev)[1] not in (DEF, None):
        return {}
    return choices([run for run in runs if lo <= run[2] < hi])


def decide_redone(maps, data: dict | None) -> None:
    """O round com os kills do refeito no remake: os personagens também são os do refeito (``bombsite.decide_redone``)."""
    runs = _saved(data)
    if not runs:
        return
    from .killfeed import END_PAD_S, _redone_rounds, redone_start

    for n, i, k in _redone_rounds(maps):
        ev, new = maps[n].rounds[i], maps[n].discarded[k]
        if getattr(ev.kills, "redone", None) == new.t_start:
            ev.picks = _between(runs, redone_start(maps[n], ev, new), new.t_start + END_PAD_S, ev)


def summary(maps, watcher: PickWatcher | None = None) -> str:
    rounds = [ev for match in maps for ev in match.rounds
              if not ev.placeholder and (ev.picks or for_decision(ev)[1] == DEF)]
    full = sum(len(ev.picks) == len(PLAYERS) and DOUBT not in ev.picks.values() for ev in rounds)
    text = f"os 5 lidos em {full} de {len(rounds)} rounds de defesa"
    doubts = sum(list(ev.picks.values()).count(DOUBT) for ev in rounds)
    text += f", {doubts} em dúvida (?)" if doubts else ""
    if watcher is not None:
        text += f" ({watcher.frames} telas com os cards, {watcher.names} nomes lidos, {watcher.seconds:.0f} s"
        text += f"; {watcher.errors} erros: {watcher.error})" if watcher.errors else ")"
    return text
