"""O relógio do round em cada tela: que horas ele marcava quando uma kill nossa ou uma morte nossa aconteceu.

Pedido do analista (23/12): "pegar o timing que o relógio do round estava quando uma kill foi pega por parte do nosso time ou
quando alguém do nosso time morreu".

O relógio (entre os dois números do placar) anda junto com o vídeo: numa tela, numa fase, ele é ``fim - t``, com ``fim`` = o
segundo do vídeo em que chegaria a 0:00. Por isso não é preciso lê-lo no quadro da kill: poucas leituras espalhadas dão a reta, e
a leitura errada, que não cai nela, fica de fora. Cada tela da grade chega com o seu atraso: a reta de uma não serve para
outra (``lag``).

As leituras viram trechos (``Span``), gravados em ``kills.relogio`` do leituras.json.gz: ``[tela, t0, t1, n, fim, maior]`` = a
tela, a 1ª e a última hora lida (s do vídeo), quantas leituras concordam, o ``fim`` e o maior valor lido no trecho (s). O
trecho acaba quando o relógio pula: outra fase, round refeito, a transmissão que travou ou atrasou.

O jogo arredonda para baixo: com 12,89 s faltando, a tela mostra "0:12" (medido no SSG 8/30, treino, onde os centésimos dos
últimos 10 segundos dão o ``fim`` exato). Na ação, abaixo de 10 s, ele vira "9.08"; na escolha e na dronagem continua "0:09".

A leitura (``read``): os algarismos têm largura fixa, então cada um está sempre no mesmo lugar em relação aos dois números do
placar (a geometria do ``icones.IconWatcher``). Cada lugar é comparado com os moldes (``assets/relogio.npz``: a média dos
recortes de treino), na mesma folga de posição para os quatro; na dúvida de um só deles, nada é lido.
"""

from __future__ import annotations

import math
import time
from collections import deque
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from .icones import REGION, REGION_W, IconWatcher, photo_tile, region, score_pair

TILE, T0, T1, N, END, TOP = range(6)    # os campos de um trecho

ACTION_S = 180.0                        # a fase de ação começa em 3:00
PREP_MAX_S = 60.0                       # a escolha e a dronagem têm menos de um minuto: acima disso é a ação
SLACK_S = 6.0                           # quanto antes da 1ª leitura do trecho, ou depois da última, a reta ainda vale
LAG_MAX_S = 10.0                        # o atraso entre duas telas nunca passa disso

# --- A leitura de uma tela ---------------------------------------------------------------------------------------------
MOLDS_FILE = Path(__file__).resolve().parent / "assets" / "relogio.npz"
GAP_PX = 100.0                          # os dois números do placar ficam a esta distância no recorte...
CLOCK = (76, 30)                        # ... de largura e altura CLOCK, com o relógio no meio
CELL, MARK = (14, 20), (8, 20)          # largura e altura do molde de um algarismo e o dos dois pontos (ou do ponto)
# onde cada algarismo começa no recorte, com os dois pontos ("2:34") e com o ponto ("9.08"), que é mais fino
DIGITS_X, MARK_X = ((14, 34, 47), (15, 33, 46)), 27
CELL_Y = 5
SHIFT = (5, 4)                          # folga de posição para cada lado (px do recorte)
NEAR = (2, 1)                           # ... e em volta do melhor lugar do desenho inteiro
STRETCH = (1.0, 0.89, 0.79)             # a altura do relógio pela largura: muda com a resolução em que cada um joga
LOOK_MIN = 0.35                         # a semelhança com o desenho inteiro: abaixo disso não há relógio, e nem se olha o resto
SURE = 0.80                             # nota média que dispensa olhar as outras alturas e o canal vermelho
NOTE_MIN = 0.55                         # a nota do pior algarismo...
GAP_MIN, MARK_GAP = 2.0, 1.5            # ... e a folga (do classificador) para o segundo algarismo e entre os dois pontos e o ponto
BLUR_GAP, BLUR_MARK = 3.0, 2.5          # as folgas com nota média abaixo de SURE: o vermelho apagado vira blocos, e "0:09" parece "0:00"
POINT_NOTE, POINT_GAP = 0.75, 2.4       # o ponto pede mais: "0:06" em vermelho apagado, ou "1:30" no fundo claro, com os dois pontos sumidos
COLON_SURE = 4.0                        # dois pontos com essa folga: nem se olha o desenho com o ponto

# --- Quando ler, e os trechos -------------------------------------------------------------------------------------------
EVERY_S = 1.5                           # cada tela é lida a cada tanto até a reta ficar firme (ímpar em meios segundos: os quadros são
                                        # 2 por segundo, e assim as leituras caem nas duas metades do segundo do relógio)...
STEADY, STEADY_S = 4, 4.5               # ... e, com as últimas STEADY leituras na mesma reta, a cada tanto
JITTER_S = 0.35                         # a leitura cai na reta com até isso de folga (a transmissão não é um metrônomo): entre a que
                                        # chega mais cedo e a mais tarde, 0,7 s
RECENT = 12                             # leituras que dizem onde a reta está agora
MIN_READS = 3                           # leituras que concordam para um trecho valer
WAITING = 12                            # quadros de cada tela que esperam o placar ter lugar certo (``from_box``)
JOIN_S = 60.0                           # dois pedaços da mesma reta com mais que isso sem leitura entre eles não se juntam
GEO_FAR = 2.0                           # px: o placar achado longe de onde o relógio já foi lido nesta tela


def text(seconds: float) -> str:
    """O que o jogo mostra com ``seconds`` no relógio, no formato do analista ("2:34"; os centésimos finais viram "0:09")."""
    whole = max(0, math.floor(seconds + 1e-6))
    return f"{whole // 60}:{whole % 60:02d}"


def span_at(spans: list[list], tile: int, t: float, slack: float = SLACK_S) -> list | None:
    """O trecho da tela ``tile`` que vale na hora ``t`` do vídeo; None se nenhum chega a ``slack`` s dela, ou se nela o relógio
    dele já teria acabado."""
    best = None
    for span in spans:
        if span[TILE] != tile:
            continue
        away = max(span[T0] - t, t - span[T1], 0.0)
        left = span[END] - t
        if away > slack or left < 0 or left > ACTION_S + 1.0:
            continue
        if best is None or (away, -span[N]) < best[0]:
            best = (away, -span[N]), span
    return None if best is None else best[1]


def at(spans: list[list], tile: int, t: float, slack: float = SLACK_S) -> float | None:
    """Quantos segundos o relógio da tela ``tile`` marcava na hora ``t`` do vídeo (``text`` escreve); None sem relógio nela."""
    span = span_at(spans, tile, t, slack)
    return None if span is None else span[END] - t


def is_action(spans: list[list], span: list) -> bool | None:
    """O trecho é da fase de ação (True), da escolha ou da dronagem (False), ou não dá para saber (None: só há relógio abaixo de um
    minuto, em todas as telas)."""
    if span[TOP] > PREP_MAX_S:
        return True
    near = [s for s in spans if s[TOP] > PREP_MAX_S]
    # a mesma fase noutra tela (ou nesta, antes de um pulo da transmissão): o mesmo fim, a menos do atraso, e uma emendando na outra
    same = [s for s in near if abs(s[END] - span[END]) <= LAG_MAX_S and s[T0] - LAG_MAX_S <= span[T0] <= s[T1] + ACTION_S / 3]
    if any(span[T0] <= s[T1] + LAG_MAX_S for s in same):
        return True
    # a dronagem: acaba onde a ação começa. No round que acabou cedo, a reta do relógio dele pode chegar a 0:00 bem quando a dronagem
    # do seguinte acaba (C9 29/6 Chalet round 12: a dronagem virava a ação dele, e o plant ficava sem hora)
    if any(abs(s[END] - ACTION_S - span[END]) <= LAG_MAX_S for s in near):
        return False
    return True if same else None


def action_at(spans: list[list], tile: int, t: float, slack: float = SLACK_S) -> bool | None:
    """Se na hora ``t`` a tela ``tile`` está na fase de ação (``is_action``); None sem relógio nela."""
    span = span_at(spans, tile, t, slack)
    return None if span is None else is_action(spans, span)


def lag(spans: list[list], tile: int, other: int, t: float) -> float | None:
    """Quanto o relógio da tela ``tile`` está à frente do da ``other`` perto da hora ``t`` (o que somar ao da ``other`` para ter o
    da ``tile``), pela fase mais perto em que as duas foram lidas; None se nenhuma foi."""
    best = None
    for a in spans:
        if a[TILE] != tile:
            continue
        for b in spans:
            if b[TILE] != other or abs(a[END] - b[END]) > LAG_MAX_S or min(a[T1], b[T1]) < max(a[T0], b[T0]) - SLACK_S:
                continue
            away = max(max(a[T0], b[T0]) - t, t - min(a[T1], b[T1]), 0.0)
            if best is None or away < best[0]:
                best = away, a[END] - b[END]
    return None if best is None else best[1]


def from_others(spans: list[list], tile: int, t: float, slack: float = SLACK_S) -> tuple[float, float] | None:
    """O relógio da tela ``tile`` na hora ``t`` pelo das outras: (segundos, a distância entre a que diz mais e a que diz menos).

    Vale a mediana das telas com relógio nessa hora, cada uma corrigida pelo atraso até a ``tile`` (``lag``), se ele foi medido em
    alguma fase; sem nenhuma medida, as horas delas como estão. None se nenhuma tem relógio."""
    fixed, plain = [], []
    for other in {s[TILE] for s in spans} - {tile}:
        value = at(spans, other, t, slack)
        if value is None:
            continue
        plain.append(value)
        shift = lag(spans, tile, other, t)
        if shift is not None:
            fixed.append(value + shift)
    got = sorted(fixed or plain)
    if not got:
        return None
    return (got[(len(got) - 1) // 2] + got[len(got) // 2]) / 2, got[-1] - got[0]


# ---------------------------------------------------------------------------- a leitura de uma tela

CELL_SCALE, MARK_SCALE = math.sqrt(CELL[0] * CELL[1]), math.sqrt(MARK[0] * MARK[1])


def _norm(rows: np.ndarray) -> np.ndarray:
    rows = rows - rows.mean(axis=-1, keepdims=True)
    return rows / (np.linalg.norm(rows, axis=-1, keepdims=True) + 1e-3)


@lru_cache(maxsize=1)
def molds() -> dict[str, np.ndarray]:
    """``algarismos`` (10) e ``pontos`` (os dois pontos e o ponto): os moldes normalizados, que dizem se há um relógio e onde;
    ``inteiro``: o desenho médio; ``pesos`` e ``base``: o classificador linear de cada casa, treinado nos recortes das lives de
    treino, que diz qual é o algarismo (o "6" e o "8" são quase iguais, e a nota do molde não separa bem um do outro);
    ``ponto``: o mesmo para os dois pontos (positivo) e o ponto (negativo), com a base no fim."""
    with np.load(MOLDS_FILE) as z:
        out = {name: z[name].astype(np.float32) for name in z.files}
    return {**out, "algarismos": _norm(out["algarismos"]), "pontos": _norm(out["pontos"])}


def clock_crop(tile: np.ndarray, geo, stretch: float = 1.0) -> np.ndarray:
    """O relógio em cores e em tamanho padrão, da tela em resolução cheia. ``geo``: os dois números do placar na região de cima
    (``icones.IconWatcher``)."""
    th, tw = tile.shape[:2]
    x0, y0 = int(REGION[0] * tw), int(REGION[2] * th)
    rw, rh = int(REGION[1] * tw) - x0, int(REGION[3] * th) - y0
    ours, theirs, y, h = geo
    sx, sy = rw / REGION_W, rh / max(1, int(round(REGION_W * rh / rw)))
    a, b, mid = (ours + 0.5) * sx - 0.5 + x0, (theirs + 0.5) * sx - 0.5 + x0, (y + h / 2) * sy - 0.5 + y0
    k = GAP_PX / (b - a)
    # só o pedaço da tela em volta do relógio
    half_w, half_h = CLOCK[0] / 2 / k + 2, CLOCK[1] / 2 / (k * stretch) + 2
    x1, x2 = max(0, int((a + b) / 2 - half_w)), min(tw, int((a + b) / 2 + half_w) + 1)
    y1, y2 = max(0, int(mid - half_h)), min(th, int(mid + half_h) + 1)
    part = tile[y1:y2, x1:x2]
    if part.shape[0] < 4 or part.shape[1] < 8:
        raise ValueError("relógio fora da tela")
    if k < 0.75:                         # tela grande: a média evita o serrilhado
        small = max(4, int(round(part.shape[1] * k))), max(4, int(round(part.shape[0] * k)))
        fx, fy = small[0] / part.shape[1], small[1] / part.shape[0]
        part = cv2.resize(part, small, interpolation=cv2.INTER_AREA)
    else:
        fx = fy = 1.0
    cx, cy = ((a + b) / 2 - x1 + 0.5) * fx - 0.5, (mid - y1 + 0.5) * fy - 0.5
    kx, ky = k / fx, k * stretch / fy
    m = np.float32([[kx, 0, CLOCK[0] / 2 - kx * cx], [0, ky, CLOCK[1] / 2 - ky * cy]])
    return cv2.warpAffine(part, m, CLOCK, flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def _views(gray: np.ndarray, starts, size: tuple[int, int], ys, xs) -> np.ndarray:
    """Os recortes de tamanho ``size`` que começam em cada um de ``starts``, com cada folga de ``ys`` e ``xs``, normalizados: um por
    linha, na ordem (começo, y, x)."""
    every = np.lib.stride_tricks.sliding_window_view(gray, (size[1], size[0]))
    return _norm(every[np.array(ys)[None, :, None], np.array(starts)[:, None, None] + np.array(xs)].reshape(-1, size[0] * size[1]))


def _colon(mark: np.ndarray) -> float:
    """Positivo: os dois pontos de "2:34"; negativo: o ponto de "9.08"."""
    way = molds()["ponto"]
    return float(mark @ way[:-1]) * MARK_SCALE + float(way[-1])


def _notes(gray: np.ndarray):
    """O relógio num recorte de um canal: (nota média, as notas dos moldes em cada um dos 3 lugares, os recortes deles, o
    ``_colon``), na melhor posição e no melhor dos dois desenhos; None sem nada parecido com um relógio. (As matrizes são pequenas
    demais para a biblioteca de contas abrir outras threads e disputar os núcleos com o resto da análise.)"""
    all_ = molds()
    x0, x1 = DIGITS_X[0][0] - SHIFT[0], DIGITS_X[0][-1] + CELL[0] + SHIFT[0]
    look = cv2.matchTemplate(gray[CELL_Y - SHIFT[1]:CELL_Y + CELL[1] + SHIFT[1], x0:x1], all_["inteiro"], cv2.TM_CCOEFF_NORMED)
    _, high, _, (bx, by) = cv2.minMaxLoc(look)
    if not high >= LOOK_MIN:
        return None
    x0, y0 = bx - SHIFT[0], by - SHIFT[1]                       # quanto o relógio está fora do lugar
    xs = [dx for dx in range(x0 - NEAR[0], x0 + NEAR[0] + 1) if abs(dx) <= SHIFT[0]]
    ys = [CELL_Y + dy for dy in range(y0 - NEAR[1], y0 + NEAR[1] + 1) if abs(dy) <= SHIFT[1]]
    marks = _views(gray, (MARK_X,), MARK, ys, xs)
    mark = marks @ all_["pontos"].T
    best = None
    for k, starts in enumerate(DIGITS_X):
        cells = _views(gray, starts, CELL, ys, xs)
        got = (cells @ all_["algarismos"].T).reshape(3, len(marks), -1)
        total = got.max(axis=2).sum(axis=0) + mark[:, k] / 2
        i = int(total.argmax())
        if best is None or total[i] / 3.5 > best[0]:
            best = float(total[i]) / 3.5, got[:, i], cells.reshape(3, len(marks), -1)[:, i], _colon(marks[i])
        if best[3] >= COLON_SURE:        # dois pontos sem dúvida: não é o desenho com o ponto
            break
    return best


def notes(tile: np.ndarray, geo, stretches=STRETCH):
    """``_notes`` na altura e no canal (o cinza; o vermelho, para o relógio vermelho dos últimos segundos) de maior nota, e a
    altura; None sem nada parecido com um relógio."""
    best = None
    for stretch in stretches:
        crop = clock_crop(tile, geo, stretch)
        for gray in (cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), crop[..., 2]):
            got = _notes(gray.astype(np.float32))
            if got is not None and (best is None or got[0] > best[0]):
                best = *got, stretch
            if best is not None and best[0] >= SURE:
                return best
    return best


def value(got) -> int | None:
    """O relógio (s, arredondado para baixo como o jogo) pelas ``notes``; None na dúvida, ou se não é uma hora."""
    if got is None:
        return None
    mean, note, cells, colon, _ = got
    sure = mean >= SURE
    if abs(colon) < (MARK_GAP if sure else BLUR_MARK) or (colon < 0 and (-colon < POINT_GAP or mean < POINT_NOTE)):
        return None
    said = CELL_SCALE * (cells @ molds()["pesos"].T) + molds()["base"]
    if colon < 0:                        # "9.08": os centésimos não contam (mudam a cada quadro)
        said = said[:1]
    else:                                # "m:ss": até 3:00
        said[0, 4:] = said[1, 6:] = -np.inf
    digits = said.argmax(axis=1)
    order = np.sort(said, axis=1)
    if (order[:, -1] - order[:, -2]).min() < (GAP_MIN if sure else BLUR_GAP) or min(note[k, d] for k, d in enumerate(digits)) < NOTE_MIN:
        return None
    if colon < 0:                        # "0.xx" quase sempre é "0:0x" mal visto; e, no último segundo do round, não faz falta
        return int(digits[0]) or None
    seconds = int(60 * digits[0] + 10 * digits[1] + digits[2])
    return seconds if seconds <= ACTION_S else None


def read(tile: np.ndarray, geo) -> int | None:
    """O relógio da tela, em segundos; None sem relógio nela ou na dúvida."""
    return value(notes(tile, geo))


# ---------------------------------------------------------------------------- as leituras de cada tela viram trechos

def _line(reads: list[tuple[float, int]]) -> tuple[float, int]:
    """O ``fim`` em que mais leituras (hora, valor) concordam, e quantas. "2:34" cobre um segundo inteiro: o fim está entre
    ``t + valor`` e um segundo depois; vale o meio do pedaço comum."""
    lows = sorted(t + v for t, v in reads)
    best = 0, 0.0
    for k, low in enumerate(lows):
        n = sum(1 for other in lows[:k + 1] if other > low - 1 + 1e-6)
        if n > best[0]:
            first = next(other for other in lows if other > low - 1 + 1e-6)
            best = n, (low + first + 1) / 2
    return best[1], best[0]


def _on(read: tuple[float, int], end: float) -> bool:
    """A leitura cai na reta que acaba em ``end``."""
    low = read[0] + read[1]
    return low - JITTER_S <= end < low + 1 + JITTER_S


def spans_of(tile: int, reads: list[tuple[float, int]]) -> list[list]:
    """Os trechos de uma tela pelas leituras dela, (hora do vídeo, relógio em segundos)."""
    parts: list[list[tuple[float, int]]] = []
    odd: list[tuple[float, int]] = []            # as que não caíram na reta de agora
    for read_ in sorted(reads):
        if parts and _on(read_, _line(parts[-1][-RECENT:])[0]):
            parts[-1].append(read_)
            odd = []
            continue
        odd = [other for other in odd if _on(read_, _line([other, read_])[0]) and _on(other, _line([other, read_])[0])]
        odd.append(read_)
        if len(odd) >= 2 or not parts:           # duas seguidas noutra reta: o relógio pulou
            parts.append(odd)
            odd = []
    solid: list[list[tuple[float, int]]] = []
    for part in parts:
        if len(part) < MIN_READS:
            continue
        if solid and part[0][0] - solid[-1][-1][0] <= JOIN_S and abs(_line(solid[-1])[0] - _line(part)[0]) <= JITTER_S:
            solid[-1] = solid[-1] + part         # a leitura errada no meio não parte o trecho
        else:
            solid.append(part)
    out = []
    for part in solid:
        end, _ = _line(part)
        good = [r for r in part if _on(r, end)]
        if len(good) >= MIN_READS:
            out.append([int(tile), round(good[0][0], 2), round(good[-1][0], 2), len(good), round(end, 2),
                        float(max(v for _, v in good))])
    return out


class ClockWatcher:
    """Lê o relógio de cada tela na passada do kill feed (``look`` para cada tela de cada quadro, com a geometria do
    ``icones.IconWatcher``). Um erro aqui nunca passa adiante: o relógio é só mais um campo."""

    def __init__(self):
        self.reads: dict[int, list[tuple[float, int]]] = {}
        self.tries = 0
        self.errors = 0
        self.error = ""
        self.lost: dict[int, str] = {}             # tela -> o erro que deixou as leituras dela sem trechos (``to_list``)
        self.seconds = 0.0
        self._next: dict[int, float] = {}          # tela -> quando ela é lida de novo
        self._last: dict[int, float] = {}          # tela -> a última hora em que foi lida
        self._good: dict[int, tuple] = {}          # tela -> a geometria e a altura com que o relógio dela foi lido

    def look(self, t: float, tile: np.ndarray, geo, index: int, now: bool = False) -> None:
        """``now``: lê já (uma linha acabou de nascer no feed desta tela), mesmo fora da vez."""
        last = self._last.get(index)
        if last is not None and t >= last and (t - last < 1e-3 or (not now and t < self._next[index] - 1e-3)):
            return
        t0 = time.perf_counter()
        try:
            self._last[index], self._next[index] = t, t + EVERY_S
            self.tries += 1
            seconds = self._read(tile, tuple(geo), index)
            if seconds is not None:
                reads = self.reads.setdefault(index, [])
                reads.append((float(t), seconds))
                tail = reads[-STEADY:]
                if len(tail) == STEADY and all(_on(r, _line(tail)[0]) for r in tail) and tail[0][0] <= t:
                    self._next[index] = t + STEADY_S
        except Exception as exc:      # noqa: BLE001
            self.errors += 1
            self.error = f"{type(exc).__name__}: {exc}"
        finally:
            self.seconds += time.perf_counter() - t0

    def _read(self, tile: np.ndarray, geo: tuple, index: int) -> int | None:
        """``read``, começando pela altura que já serviu nesta tela; se o placar foi achado longe de onde o relógio já foi lido (um
        número da imagem, os segundos do relógio), vale também o lugar de antes."""
        good = self._good.get(index)
        tries = [geo]
        heights = STRETCH
        if good is not None:
            heights = sorted(STRETCH, key=lambda k: k != good[1])
            if max(abs(a - b) for a, b in zip(good[0], geo)) > GEO_FAR:
                tries.append(good[0])
        for one in tries:
            got = notes(tile, one, heights)
            seconds = value(got)
            if seconds is not None:
                self._good[index] = one, got[-1]
                return seconds
        return None

    def to_list(self) -> list[list]:
        """Os trechos de todas as telas, em ordem de hora. A tela em que a conta der erro fica sem relógio, e as outras valem."""
        found = []
        for tile, reads in self.reads.items():
            try:
                found += spans_of(tile, reads)
            except Exception as exc:      # noqa: BLE001
                self.lost[tile] = f"{type(exc).__name__}: {exc}"
        return sorted(found, key=lambda span: (span[T0], span[TILE]))


def summary(watcher: ClockWatcher) -> str:
    """O que vai para o registro da análise."""
    reads = sum(len(r) for r in watcher.reads.values())
    text_ = f"{reads} leituras em {len(watcher.reads)} telas, {len(watcher.to_list())} trechos ({watcher.seconds:.0f} s"
    text_ += f"; {watcher.errors} erros: {watcher.error})" if watcher.errors else ")"
    return text_ + "".join(f"; a tela {tile} ficou sem relógio ({error})" for tile, error in sorted(watcher.lost.items()))


# ---------------------------------------------------------------------------- as lives rodadas antes de o relógio ser gravado

def from_box(box, tell=None) -> list[list]:
    """Os trechos de uma live pela caixa-preta dela (``caixapreta.Box``): a barra de cima de cada tela está nela em resolução cheia, a
    cada 1 a 10 segundos. ``tell(quadro, total)``: o andamento; um erro levantado nele para a leitura."""
    from .caixapreta import _span

    icons, clock = IconWatcher(), ClockWatcher()
    # tela -> os quadros dela de antes de o placar ter lugar certo (``icones.GEO_MIN``): lidos assim que ele tem. Com um quadro a cada
    # poucos segundos, eles são o começo do vídeo inteiro: a live que já começa no meio do round 1 ficava sem a hora das kills dele
    waiting: dict[int, deque] = {}
    kept = box.index["regiao"]
    frames, total = box.frames("feed"), len(box.videos.get("feed", {}).get("t", ()))
    try:
        for i, t, image in frames:
            if tell is not None:
                tell(i, total)
            for index, _, _, w, h, x, y, cw, ch in box.tiles(i):
                if index < 0:
                    continue                         # tela que o kill feed não leu
                x0, y0, x1, y1 = _span((0, 0, w, h), kept, (cw, ch))
                part = image[y:y + ch, x:x + cw]
                if (y1 - y0, x1 - x0) != part.shape[:2]:
                    part = cv2.resize(part, (x1 - x0, y1 - y0), interpolation=cv2.INTER_CUBIC)
                tile = np.zeros((h, w, 3), np.uint8)
                tile[y0:y1, x0:x1] = part[:h - y0, :w - x0]
                bar = icons.look(t, tile, index)
                before = waiting.setdefault(index, deque(maxlen=WAITING))
                if before and before[-1][1].shape != tile.shape:
                    before.clear()                   # (a tela mudou de tamanho: o lugar do placar é outro)
                if bar is None:
                    before.append((t, tile))
                    continue
                while before:
                    clock.look(*before.popleft(), bar[1], index, now=True)
                clock.look(t, tile, bar[1], index, now=True)
    finally:
        frames.close()                               # (parada no meio: o ffmpeg e a pasta temporária dele saem já)
    return clock.to_list()


def from_photos(crops: dict | None, lines: list[dict]) -> list[list] | None:
    """Os trechos de uma live de uma tela só pelas fotos da barra de cima do kills_linhas.npz (uma por linha do feed, uns 1 s depois de
    ela nascer); ``lines``: as "linhas" das leituras. None sem as fotos."""
    if not crops or "barras" not in crops:
        return None
    clock = ClockWatcher()
    for t, line, bar in sorted(zip(crops["barra_t"], crops["barra_linha"], crops["barras"]), key=lambda one: one[0]):
        tile = photo_tile(bar)
        top = region(tile)
        geo = None if top is None else score_pair(top)
        if geo is not None:
            clock.look(float(t), tile, geo, int(lines[int(line)]["tela"]), now=True)
    return clock.to_list()
