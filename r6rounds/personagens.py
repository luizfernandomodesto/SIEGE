"""O personagem (operador) de cada jogador nosso em cada round: na defesa, pelos cards da escolha de operador; no ataque, pelos
ícones do alto da tela, na fase de ação.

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

**Ataque** (analista, 22/12): a tela da escolha mostra o mesmo, "MAS VOCÊ NUNCA DEVE CONFIAR NELA", porque na dronagem os
atacantes ainda trocam. Dela só sai QUEM está em cada lugar (``PickWatcher.nicks``): a ordem dos cards é a dos ícones da barra
de cima daquela tela. O personagem sai só dos 5 ícones de cima, na fase de ação (``na_acao``). Na defesa a mesma
leitura só completa quem os cards não deram.
"""

from __future__ import annotations

import itertools
import time
from bisect import bisect_right
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from . import donos_barra
from .bombsite import MIN_BOTTOM, MIN_TILE_W, RANDOM, last_shown
from .cause import ATK, DEF, for_decision
from .donocard import NAMES as PLAYERS
from .donocard import _plate_top, plate_row
from .na_acao import GAPS, MIN_READS, MINUTE_S, MOLDS_NOW, SIDES, ActionWatcher, by_action, low_note, moved, neat
from .na_acao import choices as from_bar
from .reveal import ATK as ATK_OPS
from .reveal import DEF as DEF_OPS
from .reveal import DIGIT_LETTERS, _plain
from .reveal import NAMES as OPS

MOLDS_FILE = Path(__file__).resolve().parent / "assets" / "personagens.npz"
DOUBT = "?"                     # o card apareceu, mas não dá para saber com qual personagem o jogador ficou
CARDS = 5

# sigla -> o nome como a tela escreve ("Noor" não estava nas revelações dos bans)
NAMES = {code: names[0] for code, names in OPS[DEF_OPS].items()} | {"NOO": "NOOR"}
SENS = "SENS"                   # nos bans o Sens (ataque) e a Sentry (defesa) têm a mesma sigla, SEN
ATK_NAMES = {SENS if code == "SEN" else code: names[0] for code, names in OPS[ATK_OPS].items()}
SHOWN = {"JAG": "Jäger", "TUB": "Tubarão", "SKO": "Skopós", "CAP": "Capitão", "NOK": "Nøkk", "IQ": "IQ",
         "SNA": "Solid Snake"}                                     # como no jogo

# --- Recortes (em frações do passo entre os cards; ``STEP_PX`` px por passo) ------------------------------------------
STEP_PX = 240.0
CARD_W = 0.94
CARD_GROWN = 1.02                           # a plaquinha larga assim para o passo: o card cresceu (os 2 segundos finais da escolha)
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
NICK_READS = 6                              # ataque: quadros em que os nicks de uma tela são lidos em cada escolha...
NICK_EVERY_S = 0.5                          # ... a até 2 por segundo (às vezes a fileira só fica uns 2 s na tela),
NICK_LATER_S = 3.0                          # e depois um a cada 3 s, para ver se outra transmissão entrou no lugar
NICK_GATE_S = 1.0                           # sem os cards na tela, ela é olhada uma vez por segundo...
NICK_AFTER_S = 3.0                          # ... e a cada 3 s com a ação já começada (só haverá outra escolha se ele for refeito)
CLOCK_2_S, ACTION_S = 60.0, 180.0           # os segundos do "2:xx" (não há escolha), e quanto dura a fase de ação
NICK_GAP_S = 15.0                           # cards que somem por mais que isso: outra escolha
UNREAD = "?"                                # a sigla gravada quando o card tem um nome que não deu para ler
NO_NAME = "sem nome"                        # (na decisão) o jogador acabou num card com um nome que não deu para ler

# --- Decisão ---------------------------------------------------------------------------------------------------------
NICK_MIN = 0.75                             # nota média do nick para ele valer...
NICK_GAP = 0.04                             # ... e quanto a melhor distribuição dos nomes ganha da melhor sem ele ali
MIN_NICKS = 3                               # nicks com essa nota para a fileira lida no ataque ser a dos cards
YOU = "YOU"                                 # o card do dono da tela, em vez do nick (o jogo do Hotancold)
YOU_MIN = 0.93
YOU_GAP = 0.15                              # o card não é de um reserva: o "YOU" ganha de todos os nicks por isso
SAME_PERSON = 0.82                          # a nota média do nick do jogador nas telas do round: nas lives de treino, nunca menos que
                                            # isso em 2.100 (jogador, foto). Abaixo: um reserva no lugar dele, ou a tag que mudou


def name_of(code: str) -> str:
    """O nome do personagem como no jogo: "MIR" -> "Mira"."""
    return SHOWN.get(code) or (NAMES.get(code) or ATK_NAMES.get(code, code)).capitalize()


def sigla(code: str) -> str:
    """O personagem como o analista escreve, na planilha do vídeo e na oficial (decisão dele, 23/12): a sigla dos bans da
    Homepage, em minúsculas. "MIR" -> "mir"; o Sens (ataque) é "sen" e a Sentry (defesa), "sent"."""
    return {SENS: "sen", "SEN": "sent"}.get(code, code.lower())


@lru_cache(maxsize=1)
def _written() -> dict[str, str]:
    """Os jeitos de escrever cada personagem (a sigla ou o nome) -> a sigla."""
    codes = (*NAMES, *ATK_NAMES)
    return {_plain(name_of(code)): sigla(code) for code in codes} | {_plain(sigla(code)): sigla(code) for code in codes}


def read_sigla(text: str) -> str:
    """A sigla do personagem escrito numa planilha do programa, que pode estar com o nome inteiro ("Jäger", numa versão de
    teste da 0.17.53); "" se não é um personagem."""
    return _written().get(_plain(text), "")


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

def cards(tile: np.ndarray) -> tuple[list[tuple[float, bool]], float, float, float] | None:
    """([(x da esquerda do card, a plaquinha dele aparece)] dos 5 lugares, o passo, o topo das plaquinhas, o tamanho do card);
    None se a tela não mostra a fileira. O passo é a mediana: a plaquinha cortada na borda da tela parece mais estreita.

    O tamanho do card vai na medida do passo, e é igual a ele até os 2 segundos finais da escolha: aí o card cresce uns 5% e o
    passo não."""
    row = plate_row(tile)
    if row is None:
        return None
    centers = [(a + b) / 2 for a, b in row["plates"]]
    gaps = np.diff(centers)
    step = float(np.median(gaps / np.round(gaps / gaps.min())))
    wide = float(np.median([b - a for a, b in row["plates"]]))
    right = row["plates"][-1][1] - wide / 2
    at = [right - k * step for k in range(CARDS)][::-1]
    size = wide / CARD_W if wide > CARD_GROWN * CARD_W * step else step
    return [(x - wide / 2, any(abs(x - c) < 0.25 * step for c in centers)) for x in at], step, float(_plate_top(tile, row)), size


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

    def __init__(self, reader=None, starts=()):
        self.reader = reader
        self.starts = sorted(starts)                       # onde começa a janela de cada round (``killfeed._windows``)
        self.runs: list[list] = []
        self.places: list[list] = []                       # [tela, 1ª hora, última hora, quadros, as notas dos nicks de cada um]
        self._choice: dict[int, list] = {}                 # tela -> a escolha dela que está sendo lida (uma linha de ``places``)
        self._gate: dict[int, float] = {}                  # tela -> a última hora em que os cards foram procurados nela
        self.action = ActionWatcher()                      # os ícones da barra de cima na fase de ação (``na_acao``)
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
            places, step, top, _ = found
            for k, (x, shown) in enumerate(places):
                if shown:
                    self._card(round(float(t), 2), tile, int(index), k, x, step, top)
        except Exception as exc:      # noqa: BLE001 (o personagem é só mais uma coluna: o kill feed segue)
            self.errors += 1
            self.error = f"{type(exc).__name__}: {exc}"
        finally:
            self.seconds += time.perf_counter() - t0

    def nicks(self, t: float, tile: np.ndarray, index: int) -> None:
        """A escolha sem a faixa da bomb (o ataque): só QUEM está em cada lugar. O personagem dela não é lido: o atacante ainda
        pode trocar na dronagem (regra do analista), e o que vale são os ícones da fase de ação.

        Uma linha por escolha e tela, e outra quando a ordem muda no meio dela (outra transmissão entrou no lugar)."""
        if tile.shape[1] < MIN_TILE_W:
            return
        began = self.action.began(index)
        i = bisect_right(self.starts, t)
        # há quantos segundos a ação deste round começou nesta tela (None: ainda não, ou a que se conhece é do round anterior)
        acting = t - began if began is not None and began <= t and (i == 0 or began >= self.starts[i - 1]) else None
        if acting is not None and acting < CLOCK_2_S:
            return
        now = self._choice.get(index)
        if now is not None and not 0 <= t - now[2] <= NICK_GAP_S:
            now = None
        gate = NICK_AFTER_S if acting is not None and acting < ACTION_S else NICK_GATE_S
        wait = gate if now is None else NICK_EVERY_S if now[3] < NICK_READS else NICK_LATER_S
        if 0 <= t - self._gate.get(index, -1e9) < wait - 1e-3:
            return
        self._gate[index] = t
        t0 = time.perf_counter()
        try:
            found = cards(tile)
            if found is None:
                return
            places, _, top, size = found
            notes = np.zeros((CARDS, len(PLAYERS) + 1))
            for k, (x, shown) in enumerate(places):
                if shown:
                    notes[k] = nick_notes(_gray(_cut(tile, x, top, size, NICK_BOX, 2 * STEP_PX / size)))
            if now is None or _other_order(_best_nicks(now[4]), notes):
                now = self._choice[index] = [int(index), float(t), float(t), 0, []]
                self.places.append(now)
            now[2], now[3] = float(t), now[3] + 1
            now[4].append(notes)
        except Exception as exc:      # noqa: BLE001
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
        return {"jogadores": list(PLAYERS), "moldes": MOLDS_NOW,
                "corridas": [[*run[:7], int(round(100 * run[7])), [int(round(100 * v / run[4])) for v in run[8]]]
                             for run in self.runs],
                # [tela, 1ª hora, última hora, quadros, as notas do nick de cada um dos 5 lugares], na escolha do ataque
                # (a imagem do jogo que se parece com a fileira de cards não tem os nicks, e fica de fora)
                "lugares": [[index, round(t0, 2), round(t1, 2), n, notes] for index, t0, t1, n, notes in
                            ([*row[:4], np.round(100 * _best_nicks(row[4])).astype(int).tolist()] for row in self.places)
                            if sum(max(k) >= 100 * NICK_MIN for k in notes) >= MIN_NICKS],
                "acao": self.action.to_list()}


def _best_nicks(frames: list[np.ndarray]) -> np.ndarray:
    """As notas do nick de cada card: a média da metade dos quadros em que ele mais se parece com alguém (nos 2 segundos finais
    da escolha a imagem se aproxima e o nick sai do lugar)."""
    out = np.zeros_like(frames[0])
    for k in range(CARDS):
        seen = sorted((notes[k] for notes in frames if notes[k].any()), key=lambda notes: -notes.max())
        if seen:
            out[k] = np.mean(seen[:(len(seen) + 1) // 2], axis=0)
    return out


def _other_order(before: np.ndarray, now: np.ndarray) -> bool:
    """Os nicks lidos agora são de outra ordem: dois lugares ou mais com outro nome."""
    sure = (before.max(axis=1) >= NICK_MIN) & (now.max(axis=1) >= NICK_MIN)
    return int((sure & (before.argmax(axis=1) != now.argmax(axis=1))).sum()) >= 2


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
    return {who: DOUBT if code == NO_NAME else code for who, code in _by_cards(runs).items()}


def _by_cards(runs: list[list], playing: frozenset = frozenset()) -> dict[str, str]:
    """``choices``, com ``NO_NAME`` para quem acabou num nome que não deu para ler. ``playing``: ``_same_person``."""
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
            sure = not known or who in playing or sum(v * n for v, n in known) / sum(n for _, n in known) >= SAME_PERSON
            out[who] = _last_pick(seen[who]) if sure else DOUBT
    twice = [code for code in out.values() if code not in (DOUBT, NO_NAME) and list(out.values()).count(code) > 1]
    return {who: DOUBT if code in twice else code for who, code in out.items()}     # (dois iguais o jogo não deixa)


def _last_pick(runs: list[list]) -> str:
    """O personagem com que um jogador ficou: a mesma regra da bomb da defesa (a última escolha que as telas mostram, com o
    atraso entre elas). ``NO_NAME`` quando as telas acabam num nome que não deu para ler: ele trocou, e não se sabe por quem."""
    known = [run for run in runs if run[6] != UNREAD]
    got = last_shown([[None, run[0], run[2], run[3], run[4], run[5]] for run in known], [run[6] or RANDOM for run in known])
    ends = {}                            # tela -> a última corrida dela (a ilegível num quadro só é a tela sumindo)
    for run in sorted(runs, key=lambda run: run[3]):
        if run[6] != UNREAD or run[4] >= MIN_BOTTOM:
            ends[run[0]] = run[6]
    unread = list(ends.values()).count(UNREAD)
    if unread >= max(1, len(ends) - unread):
        return NO_NAME
    if not got:
        return DOUBT
    # uma tela que ainda mostrava os cards depois de todas as que dão esse personagem, já com outro: ele pode ter trocado
    later = [run for run in known if run[6] not in (got, "") and run[2] > max(r[3] for r in known if r[6] == got)] if got != DOUBT else []
    return DOUBT if later else got


def decide(maps, data: dict | None) -> None:
    """Põe em cada round os personagens (``ev.picks``, {"Atom": "MIR", ...}), pelas leituras de ``PickWatcher.to_dict``, nas
    janelas da passada do kill feed (como ``bombsite.decide``). Nenhuma outra decisão os usa."""
    if not _valid(data):
        return
    from .killfeed import _windows

    windows = [(ev, lo, hi) for ev, lo, hi, _ in _windows(maps)]
    windows += _unread_banners(maps, data, {id(ev) for ev, *_ in windows})
    for match in maps:
        mine = [w for w in windows if any(w[0] is ev for ev in match.rounds)]
        known = _known_orders(data, [w[1:] for w in mine])
        for ev, lo, hi in mine:
            ev.picks = _between(data, lo, hi, ev, known)


def _unread_banners(maps, data: dict, known: set[int]) -> list[tuple]:
    """(round, começo, fim) dos rounds que ficaram sem janela (``known``: os que têm) porque o banner de um deles não foi lido
    (``killfeed._holes``): o programa não sabe onde o primeiro acaba, mas as telas mostram a ação de cada um (CAG 11/4 Bank rounds 7
    e 8). Escondendo o banner de cada round das lives de treino: 622 pares certos, 10 sem as duas fases, nenhum errado."""
    from .killfeed import _holes

    out = []
    for ev, after, lo, hi in _holes(maps):
        two = _two_actions(data, lo, hi)
        if two is None or any({for_decision(one)[1], _side_of(rows)} == {ATK, DEF} for one, rows in zip((ev, after), two)):
            continue
        first, second = two
        # (depois da ação do primeiro já são os cards da escolha do seguinte)
        cut = max(row[2] for row in first)
        spans = (ev, lo, cut), (after, cut, hi)
        out += [span for span in spans if id(span[0]) not in known]
    return out


def decide_redone(maps, data: dict | None) -> None:
    """O round com os kills do refeito no remake: os personagens também são os do refeito (``bombsite.decide_redone``)."""
    if not _valid(data):
        return
    from .killfeed import END_PAD_S, _redone_rounds, _windows, redone_start

    for n, i, k in _redone_rounds(maps):
        ev, new = maps[n].rounds[i], maps[n].discarded[k]
        if getattr(ev.kills, "redone", None) == new.t_start:
            span = redone_start(maps[n], ev, new), new.t_start + END_PAD_S
            mine = [(lo, hi) for old, lo, hi, _ in _windows(maps) if any(old is r for r in maps[n].rounds)]
            ev.picks = _between(data, *span, ev, _known_orders(data, [*mine, span]))


def with_colors(kills: dict) -> dict:
    """O que ``by_owner`` olha nas leituras das kills: as dos personagens, com as miniaturas dos ícones da barra
    (``icones.IconWatcher``), que têm a cor de cada tela."""
    return {**kills["personagens"], "miniaturas": (kills.get("icones") or {}).get("miniaturas") or []}


def by_owner(maps, data: dict | None) -> None:
    """Completa e confere os personagens de cada round pelo dono de cada tela (``donos_barra``), que não precisa dos nicks da
    escolha: depois das decisões das kills, que dizem de quem é cada tela (``killfeed.RoundKills.bar``). Quem estava sem personagem
    (ou "?") ganha o dos ícones; quando os dois dizem coisas diferentes, um deles está errado, e sai "?". (0.17.74) Menos quem, na defesa,
    acabou num card com o nome ilegível (``_unread``): pode ser um operador novo, e os ícones dariam o mais parecido com ele."""
    if not _valid(data):
        return
    before = [(ev, ev.picks) for match in maps for ev in match.rounds]
    try:
        _named_in_the_feed(maps, data)
        _unread(maps, data)
        if data.get("acao"):
            _by_owner(maps, data)
            _left_over(maps, data)
        for ev, _ in before:                # (só agora: o ícone dele ainda serve para dizer o dos outros)
            if ev.picks_unread and ev.picks:
                ev.picks = {who: DOUBT if who in ev.picks_unread else code for who, code in ev.picks.items()}
        for ev, picks in before:            # (para a conferência: o cartão dizia um personagem e a barra pôs outro)
            now = ev.picks or {}
            over = {who: (code, now[who]) for who, code in (picks or {}).items()
                    if code not in (DOUBT, "") and now.get(who, DOUBT) not in (DOUBT, "", code)}
            if over:
                ev.picks_over = {**(getattr(ev, "picks_over", None) or {}), **over}
    except Exception:  # noqa: BLE001 - é só mais uma coluna: um erro aqui não para a live, e ficam os da escolha
        for ev, picks in before:
            ev.picks, ev.picks_unread = picks, frozenset()


def _spans(maps, data: dict) -> dict[int, tuple[float, float]]:
    """id(round) -> (começo, fim) das leituras dele: a janela da passada do kill feed, a dos dois rounds em volta de um banner não lido, e a
    do refeito, no que ficou com os kills dele."""
    from .killfeed import END_PAD_S, _redone_rounds, _windows, redone_start

    spans = {id(ev): (lo, hi) for ev, lo, hi, _ in _windows(maps)}
    spans |= {id(ev): (lo, hi) for ev, lo, hi in _unread_banners(maps, data, set(spans))}
    for n, i, k in _redone_rounds(maps):
        ev, new = maps[n].rounds[i], maps[n].discarded[k]
        if getattr(ev.kills, "redone", None) == new.t_start:
            spans[id(ev)] = redone_start(maps[n], ev, new), new.t_start + END_PAD_S
    return spans


def _in_the_feed(ev) -> frozenset:
    """Quem o kill feed mostra matando ou morrendo no round."""
    return frozenset(e.who for e in getattr(ev.kills, "events", None) or () if e.who in PLAYERS)


def _in_the_game(rounds: list, i: int) -> frozenset:
    """Quem estava jogando no round ``rounds[i]``: o nome dele está no kill feed dele, ou no do round logo antes e no do logo depois (quem
    não matou nem morreu num round não sai e volta por causa disso)."""
    around = _in_the_feed(rounds[i - 1]) & _in_the_feed(rounds[i + 1]) if 0 < i < len(rounds) - 1 else frozenset()
    return _in_the_feed(rounds[i]) | around


def _named_in_the_feed(maps, data: dict) -> None:
    """Quem ficou em dúvida só porque o card dele tinha uma nota de reserva, e o kill feed mostra que ele estava jogando (``_in_the_game``):
    vale o que os cards e a barra dizem. (Numa live de uma tela só, quatro dos cinco saíam "?" em dois rounds, com o personagem lido a mais
    de 90 nos cards e na barra.)"""
    spans = _spans(maps, data)
    for match in maps:
        known = None
        for i, ev in enumerate(match.rounds):
            if id(ev) in spans and DOUBT in (ev.picks or {}).values() and _in_the_game(match.rounds, i):
                known = known or _known_orders(data, [spans[id(one)] for one in match.rounds if id(one) in spans])
                ev.picks = _completed(ev.picks, _between(data, *spans[id(ev)], ev, known, _in_the_game(match.rounds, i)))


def _unread(maps, data: dict) -> None:
    """Na defesa, quem acabou num card com o nome ilegível em cada round (``RoundEvent.picks_unread``)."""
    spans = _spans(maps, data)
    for match in maps:
        for ev in match.rounds:
            ev.picks_unread = frozenset()
            if id(ev) not in spans:
                continue
            lo, hi = spans[id(ev)]
            action, before, _ = _the_action(data, lo, hi)
            if (for_decision(ev)[1] or _side_of(action)) == DEF:
                cards_say = _cards_say(data, lo, hi, before, frozenset(PLAYERS))
                ev.picks_unread = frozenset(who for who, code in cards_say.items() if code == NO_NAME)


def _left_over(maps, data: dict) -> None:
    """O último em dúvida no round: os cinco ícones são os mesmos em todas as telas (``five_of``), e o personagem que sobra depois dos quatro
    jogadores já sabidos é o dele, se o kill feed mostra que ele estava jogando (``_in_the_game``: o que sobra podia ser de um reserva). Não
    precisa saber de quem é cada lugar, e resolve quando as duas contas deram personagens diferentes para ele: o que não está na barra é o
    de antes da troca, e o que já é de outro não pode ser dele."""
    spans = _spans(maps, data)
    for match in maps:
        for i, ev in enumerate(match.rounds):
            picks = ev.picks or {}
            doubt = [who for who in PLAYERS if picks.get(who, DOUBT) == DOUBT]
            if len(doubt) != 1 or id(ev) not in spans or doubt[0] not in _in_the_game(match.rounds, i):
                continue
            action, _, later = _the_action(data, *spans[id(ev)])
            side = for_decision(ev)[1] or _side_of(action)
            if side is None or later:
                continue
            tiles = _by_tile(action, side)
            five, seen = five_of(tiles)
            left = five - set(picks.values())
            if len(left) != 1:
                continue
            code, = left
            icons = [icon for tile in seen for icon in tiles[tile] if icon[0][0] == code]
            note, gap = (float(np.mean(some)) / 100 for some in zip(*((icon[0][1], icon[0][1] - icon[1][1]) for icon in icons)))
            if note + GAPS * gap >= low_note(data):
                ev.picks = {who: code if who == doubt[0] else picks[who] for who in PLAYERS}


def _by_owner(maps, data: dict) -> None:
    spans = _spans(maps, data)
    for match in maps:
        rounds = [(ev, spans[id(ev)]) for ev in match.rounds
                  if id(ev) in spans and getattr(ev.kills, "bar", None) is not None]
        tiles = []
        for ev, span in rounds:
            action, *_ = _the_action(data, *span)
            side = for_decision(ev)[1] or _side_of(action)
            tiles.append(_by_tile(action, side) if side is not None else {})
        deaths = [donos_barra.alone(ev.kills.bar[1]) for ev, _ in rounds]
        owners = donos_barra.owners_here({t: w for ev, _ in rounds for t, w in ev.kills.bar[0].items()}, deaths)
        playing = {e.who for ev, _ in rounds for e in ev.kills.events}
        colors: list[dict] = []
        for i, seats in enumerate(donos_barra.seated(tiles, owners, deaths, playing)):
            ev, _ = rounds[i]
            ev.picks = _agreed(ev.picks, from_bar(seats, low=low_note(data)) if seats else {})
            if tiles[i] and any(ev.picks.get(who, DOUBT) == DOUBT for who in PLAYERS):
                colors = colors or [donos_barra.tints(data.get("miniaturas") or [], *span) for _, span in rounds]
                ev.picks = _completed(ev.picks, from_bar(donos_barra.newcomers(tiles, owners, deaths, playing, i, colors)))
                ev.picks = _completed(ev.picks, donos_barra.by_color(tiles[i], owners, colors, i))
                ev.picks = _completed(ev.picks, donos_barra.fallen(tiles[i], ev.kills.bar[1]))
            _name_planter(ev, tiles[i])


def _name_planter(ev, tiles: dict[int, list]) -> None:
    """O autor do plant nosso que ficou "?", pelo personagem do ícone com o quadradinho (``objective.planter_by_icon``)."""
    from .objective import PLANT, planter_by_icon

    rk = ev.kills
    if getattr(rk, "badges", None) is None or rk.objective != (None, PLANT) or rk.redone is not None or rk.abandoned is not None:
        return
    found = planter_by_icon(*rk.badges, tiles, ev.picks or {})
    if found is not None:
        rk.objective = found[0], PLANT
        rk.objective_note = f"{rk.objective_note}; {found[1]}" if rk.objective_note else found[1]


FIRM_ICONS = 4                  # ícones parecidos com algum personagem (``CLEAR``) para as leituras de uma tela serem da barra


def _by_tile(rows: list[list], side: str) -> dict[int, list[list]]:
    """Tela -> os cinco ícones dela na fase de ação do round (a leitura com mais quadros)."""
    out: dict[int, list] = {}
    for row in sorted(rows, key=lambda row: row[3]):
        icons = row[5][SIDES[side == DEF]]
        if sum(icon[0][1] >= CLEAR for icon in icons) >= FIRM_ICONS:
            out[row[0]] = icons
    return out


def _agreed(cards: dict[str, str] | None, bar: dict[str, str]) -> dict[str, str]:
    """Os personagens de um round pelas duas contas (os nicks da escolha, e o dono de cada tela): a que sabe completa a outra."""
    cards = cards or {}
    out = {}
    for who in PLAYERS:
        said = {code for code in (cards.get(who, DOUBT), bar.get(who, DOUBT)) if code != DOUBT}
        if who in cards or who in bar:
            out[who] = said.pop() if len(said) == 1 else DOUBT
    twice = [code for code in out.values() if code != DOUBT and list(out.values()).count(code) > 1]
    return {who: DOUBT if code in twice else code for who, code in out.items()}


def _completed(picks: dict[str, str], more: dict[str, str]) -> dict[str, str]:
    """Quem ficou sem personagem, ou em dúvida, sai com o de ``more`` (o das telas novas, ou o do ícone que apagou na morte dele)."""
    new = {who: code for who, code in more.items()
           if picks.get(who, DOUBT) == DOUBT and code != DOUBT and code not in picks.values()}
    if len(set(new.values())) < len(new):
        return picks
    return {who: new.get(who) or picks.get(who, DOUBT) for who in PLAYERS if who in picks or new}


def _valid(data: dict | None) -> bool:
    """As leituras são deste time de jogadores e deste formato."""
    notes = len(PLAYERS) + 1
    return (bool(data) and data.get("jogadores") == list(PLAYERS)
            and all(len(run) == 9 and 0 <= run[1] < CARDS and len(run[8]) == notes for run in data.get("corridas") or [])
            and all(len(row) == 5 and len(row[4]) == CARDS and all(len(k) == notes for k in row[4])
                    for row in data.get("lugares") or [])
            and all(len(row) == 6 and all(len(row[5].get(side) or []) == CARDS and all(row[5][side]) for side in SIDES)
                    for row in data.get("acao") or []))


def _cards_say(data: dict, lo: float, hi: float, before: list[list], playing: frozenset) -> dict[str, str]:
    """``_by_cards`` das leituras de um round. ``before``: a outra fase de ação achada nele (``_the_action``)."""
    since = before[0][1] if before else lo             # (os cards de antes dela são os do round abandonado)
    return _by_cards([run for run in data.get("corridas") or [] if lo <= run[2] < hi and run[3] >= since], playing)


def _between(data: dict, lo: float, hi: float, ev, known: dict[int, list[tuple]], playing: frozenset = frozenset()) -> dict[str, str]:
    """Os personagens de um round (``playing``: ``_same_person``). Na defesa valem os cards da escolha (com o nome por escrito); a barra de cima
    só completa quem eles não deram, e com uma exigência maior. No ataque, só a barra de cima. O lado que o resto do programa não sabe ao
    certo sai dos próprios ícones."""
    side = for_decision(ev)[1]
    action, before, later = _the_action(data, lo, hi)
    if side == ATK:
        return _by_bar(data, lo, hi, ATK, known, action, later, playing=playing)
    cards_say = _cards_say(data, lo, hi, before, playing)
    if not cards_say:
        side = side or _side_of(action)
        if side is None:
            return dict.fromkeys(PLAYERS, DOUBT) if action else {}
        return _by_bar(data, lo, hi, side, known, action, later, playing=playing)
    out = {who: DOUBT if code == NO_NAME else code for who, code in cards_say.items()}
    for strict, wanted in ((FILL, [who for who in PLAYERS if cards_say.get(who, DOUBT) == DOUBT]),
                           (FILL_NEW, [who for who in PLAYERS if cards_say.get(who) == NO_NAME])):
        bar = _by_bar(data, lo, hi, DEF, known, action, later, strict, playing) if wanted else {}
        taken = {code for code in out.values() if code != DOUBT}
        out |= {who: bar[who] if bar[who] not in taken else DOUBT for who in wanted if who in bar}
    return {who: out[who] for who in PLAYERS if who in out}


# --- A barra de cima, na fase de ação (``na_acao``) ---

FIRM_READS = 6                  # quadros para uma tela mostrar uma fase de ação de verdade (os 3 segundos finais do round, em
CLEAR = 60                      # que o relógio vira "2.13", dão menos), com os ícones parecidos com personagens (centésimos)
ACTION_MAX_S = 260.0            # a ação começa até isso antes do fim do round (3 minutos, os 45 s da bomba e a folga do banner)
SIDE_GAP = 5.0                  # quanto os ícones têm que se parecer mais com os personagens de um lado (24 rounds: de 9 a 20)
SURE_ORDER = 4                  # lugares com o jogador lido para a ordem de uma tela valer
CHOICE_S = 150.0                # a escolha de operador acaba até isso antes do "2:xx" (a dronagem tem 45 s no meio)
# a nota e a folga para a barra completar a defesa: quem os cards não deram, e quem acabou num card com o nome ilegível (pode
# ser um operador novo, sem molde, e aí a barra daria o mais parecido com ele)
FILL, FILL_NEW = (0.65, 0.08), (0.75, 0.10)
# os cinco personagens do round sem saber de quem é cada um (``five_of``): a nota do pior dos cinco ícones da tela (centésimos), quantas
# telas têm de mostrar os mesmos cinco, e quantas para casar as ordens quando a grade mudou de lugar (``_moved_grid``)
FIVE_NOTE, MIN_SCREENS, MOVED_TILES, MOVED_GAP = 70, 2, 3, 2


def _the_action(data: dict, lo: float, hi: float) -> tuple[list[list], list[list], list[list[list]]]:
    """(as linhas da fase de ação do round, as da anterior a ela, as fases depois dela). Com mais de uma na janela (o round
    abandonado e o que foi refeito) vale a última que as telas mostram de verdade."""
    phases = by_action([row for row in data.get("acao") or [] if lo <= row[1] < hi and row[3] >= MIN_READS])
    firm = [sum(row[3] >= FIRM_READS and _clear(row) for row in rows) for rows in phases]
    recent = [i for i, rows in enumerate(phases) if hi - rows[0][1] <= ACTION_MAX_S]
    most = max((firm[i] for i in recent), default=0)
    real = [i for i in recent if firm[i] >= 2 or firm[i] and 2 * firm[i] >= most]
    i = real[-1] if real else max(recent, key=lambda i: sum(row[3] for row in phases[i]), default=len(phases))
    before = next((phases[j] for j in reversed(range(i)) if firm[j]), [])
    return phases[i] if recent else [], before, phases[i + 1:]


def _two_actions(data: dict, lo: float, hi: float) -> tuple[list[list], list[list]] | None:
    """As fases de ação dos dois rounds jogados de ``lo`` a ``hi`` quando o banner do primeiro não foi lido (``killfeed._holes``), se as
    telas mostram exatamente duas de verdade: a primeira é dele, a segunda é do seguinte."""
    phases = by_action([row for row in data.get("acao") or [] if lo <= row[1] < hi and row[3] >= MIN_READS])
    real = [rows for rows in phases if sum(row[3] >= FIRM_READS and _clear(row) for row in rows) >= 2]
    return (real[0], real[1]) if len(real) == 2 else None


def _clear(row: list) -> bool:
    return max(np.mean([icon[0][1] for icon in row[5][side]]) for side in SIDES) >= CLEAR


def _side_of(rows: list[list]) -> str | None:
    """O lado do nosso time pelos ícones: com os personagens de qual lado eles se parecem mais."""
    if not rows:
        return None
    gap = np.mean([icon[0][1] - other[0][1] for row in rows for icon, other in zip(*(row[5][side] for side in SIDES))])
    return ATK if gap >= SIDE_GAP else DEF if gap <= -SIDE_GAP else None


def _by_bar(data: dict, lo: float, hi: float, side: str, known: dict[int, list[tuple]], rows: list[list],
            later: list[list[list]] = (), strict: tuple[float, float] = (0.0, 0.0), playing: frozenset = frozenset()) -> dict[str, str]:
    """Jogador -> sigla, pelos ícones da barra na fase de ação do round (``rows``). Quem aparece com outro personagem numa fase
    ``later``, mal lida para valer, fica em dúvida. ``playing``: ``_same_person``."""
    if not rows:
        return {}
    start = rows[0][1] - (MINUTE_S if rows[0][4] == 1 else 0.0)         # (lida só no "1:xx": a ação começou no minuto anterior)
    own, lent, around = [], [], False
    for row in rows:
        icons = row[5][SIDES[side == DEF]]
        people, nicks = _order_in(data, row[0], lo, hi, start)
        if people:
            own.append((people, icons, nicks))
            continue
        people, nicks, between = _same_order(known.get(row[0], []), lo)     # sem os nicks dela neste round: a ordem do mapa
        if people:
            lent.append((people, icons, nicks))
            around = around or between
    if not own and len(lent) < 2 and not around:
        own = _moved_grid(data, rows, side, lo, hi, start)
        lent = []
        if not own:
            return dict.fromkeys(PLAYERS, DOUBT)    # uma tela só, e nenhum round de um dos lados para dizer que a ordem ainda é a mesma
    notes: dict[str, list[float | None]] = {}
    for who, value in ((who, value) for row in own + lent for who, value in row[2].items()):
        notes.setdefault(who, []).append(value)
    got = from_bar([row[:2] for row in own + lent], strict, low_note(data))
    # As ordens lidas no round e as emprestadas do mapa se desmentem: alguma tela trocou de transmissão (entre a escolha e a ação,
    # ou desde o outro round), e só vale o que as duas contas dizem.
    alone = from_bar([row[:2] for row in own], low=low_note(data))
    sure = {who: code for who, code in alone.items() if code != DOUBT}
    if own and any(moved(*row[:2], sure) for row in lent):
        got = {who: code if alone.get(who) == code else DOUBT for who, code in got.items()}
    out = {}
    for who in PLAYERS:             # (os ícones apareceram: quem não deu para saber sai em dúvida)
        code = got.get(who, DOUBT)
        out[who] = DOUBT if who not in playing and not _same_person(notes.get(who, [])) else SENS if (side, code) == (ATK, "SEN") else code
    for phase in later:
        other = _by_bar(data, lo, hi, side, known, phase)
        out = {who: DOUBT if other.get(who, DOUBT) not in (DOUBT, code) else code for who, code in out.items()}
    return out


def _same_person(notes: list[float | None]) -> bool:
    """O nick é o do jogador, e não o de um reserva. ``None``: o card dele não apareceu na tela, e o lugar foi dado pelos outros
    quatro; só isso não diz que é ele que está jogando. (Sem nota nenhuma é o dono da tela, com o "YOU".)

    Quem o kill feed do próprio round mostra matando ou morrendo (``playing`` nas contas acima) está jogando, tenha o card a nota que
    tiver: a letra que encolhe nos segundos finais da escolha dá 0,77 a 0,81 a todos (``_named_in_the_feed``)."""
    read = [value for value in notes if value is not None]
    return float(np.mean(read)) >= 100 * SAME_PERSON if read else not notes


def _moved_grid(data: dict, rows: list[list], side: str, lo: float, hi: float, start: float) -> list[tuple]:
    """A grade mudou de lugar entre a escolha e a ação: nenhuma tela com os ícones tem os nicks. A ordem dos nicks em cada tela da escolha
    e a dos ícones em cada tela da ação são a mesma coisa com nomes diferentes, e casam de um jeito só: a distribuição dos cinco
    personagens pelos cinco jogadores que ``MOVED_TILES`` telas de cada lado confirmam, cada uma com a sua ordem, com ``MOVED_GAP`` ou mais
    telas que a segunda. Devolve [(lugar -> jogador, os ícones, jogador -> nota do nick)], ou [] se não dá para saber."""
    tiles = {row[0]: row[5][SIDES[side == DEF]] for row in sorted(rows, key=lambda row: row[3]) if row[3] >= FIRM_READS}
    five, seen = five_of(tiles)
    if len(seen) < MOVED_TILES:
        return []
    people = {}                                 # tela da escolha -> ((os cinco jogadores, na ordem dela), a nota dos nicks)
    for tile in {row[0] for key in ("corridas", "lugares") for row in data.get(key) or []}:
        order, nicks = _order_in(data, tile, lo, hi, start)
        if len(order) == CARDS and set(order.values()) == set(PLAYERS):
            people[tile] = tuple(order[k] for k in range(CARDS)), nicks
    shown = {tile: tuple(icon[0][0] for icon in tiles[tile]) for tile in seen}
    fits: dict[tuple, set] = {}                 # os personagens dos cinco -> {(ordem dos ícones, ordem dos nicks)}
    for codes, names in itertools.product(set(shown.values()), {names for names, _ in people.values()}):
        ops = dict(zip(names, codes))
        fits.setdefault(tuple(ops[who] for who in PLAYERS), set()).add((codes, names))
    ranked = sorted(((_pairs(pairs), ops) for ops, pairs in fits.items()), key=lambda one: -one[0])
    if not ranked or ranked[0][0] < MOVED_TILES or len(ranked) > 1 and ranked[0][0] - ranked[1][0] < MOVED_GAP:
        return []
    out = []
    for tile, codes in shown.items():
        card = next((card for card, (names, _) in sorted(people.items()) if (codes, names) in fits[ranked[0][1]]), None)
        if card is not None:
            out.append((dict(enumerate(people[card][0])), tiles[tile], people[card][1]))
    return out


def _pairs(fits: set[tuple]) -> int:
    """Quantos pares (ordem dos ícones, ordem dos nicks) dá para formar sem repetir nenhuma."""
    of: dict[tuple, tuple] = {}                 # ordem dos nicks -> a dos ícones

    def place(codes: tuple, tried: set) -> bool:
        for names in sorted(names for one, names in fits if one == codes and names not in tried):
            tried.add(names)
            if names not in of or place(of[names], tried):
                of[names] = codes
                return True
        return False

    return sum(place(codes, set()) for codes in sorted({codes for codes, _ in fits}))


def five_of(tiles: dict[int, list[list]]) -> tuple[frozenset, list[int]]:
    """(os cinco personagens do round, as telas que os mostram), pelas telas em que os cinco ícones se veem bem, seja quem for o jogador de
    cada um; vazios se nenhuma dupla de telas concorda ou se mais de uma em quatro mostra outros cinco."""
    found: dict[frozenset, list[int]] = {}
    for tile, icons in tiles.items():
        if min(icon[0][1] for icon in icons) >= FIVE_NOTE and neat(icons):
            ops = frozenset(icon[0][0] for icon in icons)
            if len(ops) == CARDS:
                found.setdefault(ops, []).append(tile)
    if not found:
        return frozenset(), []
    ops, seen = max(found.items(), key=lambda one: len(one[1]))
    others = sum(map(len, found.values())) - len(seen)
    return (ops, seen) if len(seen) >= MIN_SCREENS and 4 * others <= len(seen) + others else (frozenset(), [])


def _order_in(data: dict, tile: int, lo: float, hi: float,
              start: float | None = None) -> tuple[dict[int, str], dict[str, float | None]]:
    """(lugar -> jogador, jogador -> nota do nick, ``_same_person``) da tela, pelos nicks lidos nela na escolha do round (a que
    veio logo antes de ``start``, o começo da ação); vazios se faltam nomes. Na escolha em que a ordem mudou (outra transmissão
    no lugar), vale a última."""
    since, until = (lo, hi) if start is None else (max(lo, start - CHOICE_S), min(hi, start))
    runs = [run for run in data.get("corridas") or [] if run[0] == tile and lo <= run[2] < until and run[3] >= since]
    for row in data.get("lugares") or []:
        if row[0] == tile and lo <= row[1] < until and row[2] >= since:
            runs += [[tile, k, row[1], row[2], row[3], 0, "", 0, notes] for k, notes in enumerate(row[4]) if any(notes)]
    if not runs:
        return {}, {}
    people, runs = _orders(runs)[-1]
    if len(people) < SURE_ORDER:
        return {}, {}
    nicks = {}
    for k, who in people.items():
        mine = [(run[8][PLAYERS.index(who)], run[4]) for run in runs if run[1] == k and run[8][-1] < 100 * YOU_MIN]
        if mine:
            nicks[who] = sum(v * n for v, n in mine) / sum(n for _, n in mine)
    missing = set(range(CARDS)) - set(people)
    if len(missing) == 1 and all(run[8][-1] >= max(run[8][:-1]) + 100 * YOU_GAP for run in runs if run[1] in missing):
        # um card que não apareceu (o da esquerda, na tela cortada) ou o "YOU" do dono: o lugar é de quem falta. O card que
        # apareceu com outro nick é de um reserva, e o titular que falta não está jogando
        place, who = missing.pop(), next(who for who in PLAYERS if who not in people.values())
        people = {**people, place: who}
        if all(run[1] != place for run in runs):
            nicks[who] = None
    return people, nicks


def _known_orders(data: dict, windows: list[tuple[float, float]]) -> dict[int, list[tuple]]:
    """Tela -> (começo do round, a ordem dos jogadores nela, a nota dos nicks) em cada round do mapa em que os nicks foram lidos."""
    tiles = {row[0] for key in ("corridas", "lugares", "acao") for row in data.get(key) or []}
    out = {}
    for tile in tiles:
        out[tile] = [(lo, people, nicks) for lo, hi in windows for people, nicks in [_order_in(data, tile, lo, hi)] if people]
    return out


def _same_order(orders: list[tuple], at: float) -> tuple[dict[int, str], dict[str, float | None], bool]:
    """(a ordem da tela no mapa, a nota dos nicks, se ela foi lida antes e depois de ``at``), se todos os rounds lidos
    concordam (ela só muda se outra transmissão entra no lugar). Se ela mudou em algum round, valem os dois lidos mais perto, o de
    antes e o de depois, se são iguais: a transmissão que entrou no lugar no round 7 não diz nada do round 3."""
    whole = _one_order(orders, at)
    if whole[0]:
        return whole
    near = [max((one for one in orders if one[0] < at), default=None, key=lambda one: one[0]),
            min((one for one in orders if one[0] > at), default=None, key=lambda one: one[0])]
    return _one_order(near, at) if None not in near else whole


def _one_order(orders: list[tuple], at: float) -> tuple[dict[int, str], dict[str, float | None], bool]:
    """``_same_order``, só com estes rounds."""
    out: dict[int, str] = {}
    notes: dict[str, list[float | None]] = {}
    for _, people, nicks in orders:
        for k, who in people.items():
            if out.setdefault(k, who) != who:
                return {}, {}, False
        for who, value in nicks.items():
            notes.setdefault(who, []).append(value)
    if len(set(out.values())) < len(out):
        return {}, {}, False
    around = any(lo < at for lo, *_ in orders) and any(lo > at for lo, *_ in orders)
    read = {who: [value for value in values if value is not None] for who, values in notes.items()}
    return out, {who: float(np.mean(values)) if values else None for who, values in read.items()}, around


def summary(maps, watcher: PickWatcher | None = None) -> str:
    rounds = [ev for match in maps for ev in match.rounds
              if not ev.placeholder and (ev.picks or for_decision(ev)[1] is not None)]
    full = sum(len(ev.picks) == len(PLAYERS) and DOUBT not in ev.picks.values() for ev in rounds)
    text = f"os 5 lidos em {full} de {len(rounds)} rounds"
    doubts = sum(list(ev.picks.values()).count(DOUBT) for ev in rounds)
    text += f", {doubts} em dúvida (?)" if doubts else ""
    if watcher is not None:
        text += f" ({watcher.frames} telas com os cards, {watcher.names} nomes lidos, {watcher.seconds:.0f} s"
        text += f"; {watcher.errors} erros: {watcher.error})" if watcher.errors else ")"
        bar = watcher.action
        text += f"; barra de cima: {bar.reads} leituras em {len(bar.windows)} começos de ação, {bar.seconds:.0f} s"
        text += f" ({bar.errors} erros: {bar.error})" if bar.errors else ""
    return text
