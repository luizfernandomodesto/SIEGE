"""Dono de cada tela da grade pelo card da escolha de operador (e o trecho da grade de cada tela).

Nas lives em grade (Discord), o dono de cada tela vem das mortes no kill feed que escurecem o
ícone do dono na barra de cima daquela tela (``objective.owners_by_death``). Quando a transmissão
de um jogador pausa ou cai, o Discord rearruma a grade (5 telas -> 4 telas grandes e volta): as
telas novas não ganham dono por morte (poucas mortes lidas, calibração tardia) e o Obj de quem
plantou/desativou fica "?" (5F 6/3 Border round 2, SSG 6/16 pt2 Border round 5).

Regra do analista: a grade de 4 nunca é planejada, é alguém que caiu ou fechou a tela; então,
depois de cada rearrumação, o dono de cada tela tem que ser verificado de novo.

1. Sinal novo (ideia do analista): na escolha de operador ("LOCATIONS / OPERATORS / LOADOUT /
   READY"), embaixo da tela aparecem os cards do nosso time com o nick embaixo de cada um, numa
   fileira de plaquinhas claras; o card MAIS À DIREITA é sempre o do dono da tela (visto em 3
   telas da grade de 4 no 5F 10/28, 2 no SSG 6/16 pt2 e 4 da grade de 5 no DZ 10/12 Kafe; a 5ª do
   Kafe mostra "YOU" no lugar do nick: o cliente do Hotancold troca o próprio nome, e "YOU" nunca
   vira nome). Quem caiu deixa o card vazio (sem plaquinha): o vão vale 2 passos.

   - Portão sem OCR (``plate_row``): uma faixa clara (V alto, S baixo) entre ``ROW_Y`` da altura
     da tela, com pelo menos ``MIN_PLATES`` plaquinhas de largura igual em passo regular (as
     colunas medidas na resolução da própria tela: na tela final da escolha as plaquinhas ficam
     encostadas, com 1 px de vão). ~2 ms por tela. Nenhum disparo na fase de bans, área de
     trabalho, Skyrim, TAB e jogo (mira e drone brancos caem pelo passo regular).
   - Leitura (``read_owner``): o OCR só de reconhecimento (``BannerReader.recognize``) num recorte
     de geometria fixa da plaquinha da direita (``nick_crop``), ampliado para ``CROP_H`` px. Na tela
     de 806-836 px (grade de 4) o nick tem ~6 px; na de 626 (grade de 5), 4-5 px e o OCR quase
     nunca acerta (por isso as telas pequenas contam com mais cuidado na decisão).
   - Nome (``classify``): só o nome-base (Atom, GMZ, Hotancold, Spiritz, Kason), nunca a tag (em
     janela de transferência o Kason aparece como Kason.SSG e o Hotancold como hotancold.M80): a
     distância de edição do começo do texto até cada nome, com a 1ª letra obrigatória (A, G, H, S,
     K: todas diferentes) e o texto com pelo menos o tamanho do nome menos 1; ou, com um ponto
     (separador da tag, qualquer tag), o pedaço antes dele com a 1ª letra e o tamanho do mesmo nome
     (os 5 tamanhos são diferentes: 4, 3, 9, 7, 5). Essa 2ª chance também aceitaria o nick de quem
     não é dos 5 (um reserva: "Kenzo.100T" daria Kason): a leitura grava se o nome saiu pela regra
     estrita, e só a 2ª chance nunca dá o dono de uma tela.
   - Captura (``CardWatcher``, na passada do kill feed, 2 quadros por segundo): só nos segundos da
     escolha de operador de cada round (o começo de cada janela, ``spans``), só nas telas da grade
     (a tela cheia não), e com poucas leituras por tela por round (para depois de ``STOP_SAME``
     iguais, no máximo ``MAX_READS``). Vai para ``leituras.json.gz`` em ``kills.dono_card``:
     [tempo, tela, nome-base ou None, nota do OCR, texto lido, largura da tela, 1 se o nome saiu
     pela regra estrita].

2. Trecho da grade de cada tela (``Presence``): os quadros em que cada tela foi lida, em
   intervalos (``kills.presenca``: [tela, início, fim]; quadros a até ``FRAME_GAP_S`` um do outro
   ficam no mesmo intervalo: o sumiço de até 2 quadros, a 2 por segundo, não conta). A tela começa
   um trecho novo quando volta de um sumiço em que a grade foi rearrumada (apareceu uma tela de
   outra grade: a de 4 no meio da de 5, a tela cheia, uma grade nova), por curto que tenha sido
   (a partir de 3 quadros sem a tela), ou de um sumiço de mais de ``SEGMENT_GAP_S`` (``segments``).

3. Decisão (``segment_owners``, chamada por ``objective.decide`` só quando a leitura tem
   ``dono_card``: nas leituras de antes, nada muda). Para cada tela, em cada trecho dela:
   - o dono da live (mortes + "YOU") continua, a não ser que o próprio trecho o contradiga: as
     mortes casadas DENTRO do trecho dão outro jogador (``objective.OWNER_MIN_VOTES`` e o dobro do
     segundo), ou os cards do trecho dão outro jogador. Aí a tela fica sem dono no trecho ("?"),
     nunca com o outro nome;
   - a tela sem dono na live ganha o dono pelos cards do trecho: ``CARD_MIN_VOTES`` leituras com o
     mesmo nome (``CARD_MIN_VOTES_SMALL`` na tela pequena da grade de 5), pelo menos uma delas pela
     regra estrita, o dobro do 2º nome, sem as mortes do trecho apontarem outro, e o nome não pode
     ser o de outra tela do mesmo momento (junto por ``TOGETHER_S`` ou mais; pelo dono da live ou
     pelos cards): em conflito, nenhuma das duas ganha. No mesmo round e na mesma tela, o recorte
     igual a um já lido não é lido de novo (``SAME_CROP``); a tela congelada em duas escolhas de
     operador seguidas dá uma leitura em cada uma;
   - cada round usa o dono de cada tela nos trechos por onde passaram os quadros que decidem
     (``segments_at``): se ele muda de um trecho para outro, ou a hora cai no vão de uma
     rearrumação com donos diferentes dos dois lados, a tela fica sem dono naquele round.
   Medido nas leituras de 27 lives de grade (fase anterior): nas 60 voltas para a grade de 5 os
   jogadores voltaram na mesma ordem, e as mortes de cada trecho nunca contradisseram o dono da
   live; a verificação por trecho só pega o caso que ainda não apareceu.
"""

from __future__ import annotations

import re
import time
from bisect import bisect_right
from collections import Counter

import cv2
import numpy as np

NAMES = ("Atom", "GMZ", "Hotancold", "Spiritz", "Kason")

# --- Portão: a fileira de plaquinhas ----------------------------------------------------------------
WORK_W = 320                    # a tela é reduzida para essa largura para achar a faixa clara
LIGHT_V, LIGHT_S = 165, 60      # claro: V >= e S <=
ROW_MIN = 0.30                  # linha da faixa: pelo menos isso dela clara
ROW_Y = (0.45, 0.95)            # onde a fileira pode estar (fração da altura da tela)
ROW_H = (0.03, 0.12)            # altura da plaquinha (fração da altura da tela)
COL_MIN = 0.6                   # coluna da plaquinha: pelo menos isso dela clara
PLATE_W = (0.07, 0.24)          # largura da plaquinha (fração da largura da tela)
SAME_W = 0.2                    # larguras iguais (até 20% da mediana)
MIN_PLATES = 4                  # plaquinhas na fileira (5 cards; o de quem caiu fica vazio)
STEP_PACK = 1.15                # passo entre plaquinhas vizinhas: até isso vezes a largura...
STEP_TOL = 0.08                 # ... e cada vão um múltiplo (1 ou 2) do menor passo
STEP_MAX = 2
# A plaquinha da direita (a do dono) termina perto da borda direita da tela: 0,875 a 0,969 nas 9
# telas medidas (HUD reduzido e cards menores puxam a fileira para dentro)
RIGHT_X1 = 0.84
# Tela menor que isso não é lida (miniatura); a tela cheia também não (a live de uma tela só)
MIN_TILE_W = 400
FULL_W = 0.9                    # fração da largura do quadro: tela cheia

# --- Leitura do nick -----------------------------------------------------------------------------
# Linha do nick dentro da plaquinha, a partir do topo claro dela (frações da altura e da largura da
# plaquinha): SSG 6/16 (tela 806), plaquinha de 33 px, texto de +7 a +12; DZ 10/12 (tela 626),
# plaquinha de 22 px, texto de +4 a +7. O nick mais longo ("Hotancold.100T") ocupa ~45% da largura.
NICK_REL = (0.02, 0.10, 0.62, 0.48)
TOP_LOOK = 6                    # o topo claro procurado até isso acima do topo da faixa (px)
TOP_V = 150
CROP_H = 48                     # altura do recorte ampliado (px)
STRETCH = (1, 95)               # contraste esticado entre esses percentis

# --- Captura ---------------------------------------------------------------------------------------
SELECT_S = 75.0                 # escolha de operador: do começo da janela do round até isso depois...
SELECT_FIRST_S = 240.0          # ... (no 1º round do vídeo, sem a hora do fim do anterior, até isso)
STOP_SAME = 3                   # leituras com o mesmo nome por tela e por round: para aí...
MAX_READS = 12                  # ... ou depois de tantas leituras (OCR) da tela no round
MAX_TEXT = 24                   # letras do texto lido gravadas
# A tela parada repete o mesmo recorte pixel a pixel (SSG 6/16 pt2, 2 quadros por segundo: 10 quadros
# seguidos com diferença 0,00; quando a tela muda, 3,7 a 6,5) e o OCR repete o mesmo erro: o
# recorte igual a um já lido da tela no round não é lido de novo nem conta como outro voto
SIG_SIZE = (96, 12)
SAME_CROP = 1.0                 # diferença média (níveis de cinza) até isso: o mesmo recorte

# --- Trecho de cada tela ---------------------------------------------------------------------------
FRAME_GAP_S = 1.6               # quadros (a 2 por segundo) a até isso um do outro: o mesmo intervalo
# tela sumida por mais que isso: o trecho seguinte é outro, mesmo sem outra grade vista no meio (o
# sumiço com outra grade no meio abre trecho novo por curto que seja, a partir de 3 quadros sem a
# tela, mais que ``FRAME_GAP_S``: ``_rearranged``)
SEGMENT_GAP_S = 30.0

# --- Decisão ---------------------------------------------------------------------------------------
CARD_MIN_VOTES = 2              # leituras com o mesmo nome no trecho (tela da grade de 4 ou maior)...
CARD_MIN_VOTES_SMALL = 3        # ... na tela pequena (grade de 5: o nick de 4-5 px erra mais)
SMALL_W = 700                   # tela pequena: menos largura que isso (626 na grade de 5)
CARD_RATIO = 2.0                # o 1º nome com pelo menos o dobro de leituras do 2º
TOGETHER_S = 10.0               # trechos de duas telas juntos por pelo menos isso: o mesmo momento
EDGE_S = 5.0                    # leitura até isso fora do trecho da tela ainda conta nele


# ---------------------------------------------------------------------------- portão e leitura

def _runs(mask) -> list[tuple[int, int]]:
    out, start = [], None
    for i, v in enumerate(mask):
        if v and start is None:
            start = i
        elif not v and start is not None:
            out.append((start, i))
            start = None
    if start is not None:
        out.append((start, len(mask)))
    return out


def regular(plates: list[tuple[float, float]]) -> bool:
    """Fileira de verdade: plaquinhas encostadas ou quase (o menor passo até ``STEP_PACK`` vezes a
    largura) e passo regular; o card vazio de quem caiu deixa um vão de 2 passos, que vale."""
    if len(plates) < 2:
        return False
    cs = [(a + b) / 2 for a, b in plates]
    step = [cs[i + 1] - cs[i] for i in range(len(cs) - 1)]
    p0 = min(step)
    if p0 <= 0 or p0 > STEP_PACK * float(np.median([b - a for a, b in plates])):
        return False
    return all(abs(d / p0 - round(d / p0)) <= STEP_TOL and round(d / p0) <= STEP_MAX for d in step)


def plate_row(tile: np.ndarray) -> dict | None:
    """A fileira de plaquinhas dos cards do nosso time na tela (escolha de operador): {"y": (topo,
    base), "plates": [(x0, x1), ...]} em px da tela, da esquerda para a direita; None se não há."""
    h, w = tile.shape[:2]
    if w < 16 or h < 16:
        return None
    k = WORK_W / w
    small = cv2.resize(tile, (WORK_W, max(1, int(round(h * k)))), interpolation=cv2.INTER_AREA)
    H = small.shape[0]
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    light = (hsv[..., 2] >= LIGHT_V) & (hsv[..., 1] <= LIGHT_S)
    rows = light.mean(axis=1)
    y_lo, y_hi = int(ROW_Y[0] * H), int(ROW_Y[1] * H)
    best = None
    for a, b in _runs(rows[y_lo:y_hi] >= ROW_MIN):
        a, b = a + y_lo, b + y_lo
        if not (ROW_H[0] * H <= b - a <= ROW_H[1] * H):
            continue
        # colunas na resolução da tela: o vão entre plaquinhas encostadas tem 1 px (some no WORK_W)
        ya, yb = int(a / k) + 1, max(int(a / k) + 2, int(b / k) - 1)
        band = cv2.cvtColor(tile[ya:yb], cv2.COLOR_BGR2HSV)
        cols = ((band[..., 2] >= LIGHT_V) & (band[..., 1] <= LIGHT_S)).mean(axis=0)
        segs = [(c, d) for c, d in _runs(cols >= COL_MIN) if PLATE_W[0] * w <= d - c <= PLATE_W[1] * w]
        if len(segs) < MIN_PLATES:
            continue
        m = float(np.median([d - c for c, d in segs]))
        keep = [(float(c), float(d)) for c, d in segs if abs((d - c) - m) <= SAME_W * m]
        if len(keep) < MIN_PLATES or not regular(keep) or keep[-1][1] < RIGHT_X1 * w:
            continue
        if best is None or len(keep) > len(best["plates"]):
            best = {"y": (a / k, b / k), "plates": keep}
    return best


def _plate_top(tile: np.ndarray, row: dict) -> int:
    """A primeira linha clara da plaquinha da direita (o topo achado na tela reduzida pode cair na
    linha do texto)."""
    (y0, y1), (x0, x1) = row["y"], row["plates"][-1]
    a = max(0, int(y0) - TOP_LOOK)
    c, d = int(x0 + 0.1 * (x1 - x0)), int(x1 - 0.1 * (x1 - x0))
    g = cv2.cvtColor(tile[a:int(y1), c:d], cv2.COLOR_BGR2GRAY)
    if g.size == 0:
        return int(y0)
    for i, v in enumerate(np.median(g, axis=1)):
        if v >= TOP_V:
            return a + i
    return int(y0)


def nick_crop(tile: np.ndarray, row: dict) -> np.ndarray | None:
    """A linha do nick da plaquinha da direita, ampliada para ``CROP_H`` px de altura e com o
    contraste esticado (cinza em 3 canais, como o OCR espera); None se não cabe."""
    (_, y1), (x0, x1) = row["y"], row["plates"][-1]
    top = _plate_top(tile, row)
    ph, pw = y1 - top, x1 - x0
    a, b = int(round(top + NICK_REL[1] * ph)), int(round(top + NICK_REL[3] * ph)) + 1
    c, d = int(round(x0 + NICK_REL[0] * pw)), int(round(x0 + NICK_REL[2] * pw))
    crop = tile[max(0, a):b, max(0, c):d]
    if crop.shape[0] < 2 or crop.shape[1] < 4:
        return None
    f = CROP_H / crop.shape[0]
    big = cv2.cvtColor(cv2.resize(crop, None, fx=f, fy=f, interpolation=cv2.INTER_CUBIC), cv2.COLOR_BGR2GRAY)
    lo, hi = np.percentile(big, STRETCH[0]), np.percentile(big, STRETCH[1])
    big = np.clip((big.astype(np.float32) - lo) * 255.0 / max(1.0, hi - lo), 0, 255).astype(np.uint8)
    return cv2.cvtColor(big, cv2.COLOR_GRAY2BGR)


def _lev(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


# trocas do OCR em letra de 4-6 px
_CONF = str.maketrans({"0": "o", "1": "l", "i": "l", "5": "s", "|": "l", "!": "l"})
# distância normalizada do começo do texto até o nome (menor que a metade: no DZ 10/12 Kafe, tela de
# 626, o "Spiritz.100T" do card da direita saiu "amcor" e "amr", a 0,5 do "Atom"; com 0,45, nas
# plaquinhas rotuladas do SSG 6/16 pt2, 5F 10/28 e Kafe, o card da direita aceita o mesmo tanto na
# tela da grade de 4 e erra 0 em vez de 1, e as outras plaquinhas erram 10 em vez de 16)...
DIST_MAX = 0.45
DIST_MARGIN = 0.15              # ... e a folga para o 2º nome mais perto


def classify(text: str, names: tuple[str, ...] = NAMES) -> tuple[str | None, bool]:
    """(nome-base do jogador no texto lido da plaquinha, ou None; True se o nome saiu pela regra
    estrita). "Kason.100T", "Kason.SSG" e "hotancold.M80" dão o nome; a tag (o que vem depois do
    ponto) nunca conta.

    A regra estrita é a distância de edição até o nome. A 2ª chance (o pedaço antes do ponto com a
    1ª letra e o tamanho de um nome só) pega o nick mal lido ("GNR.100T" é o GMZ), mas também
    aceitaria o nick de quem não é dos 5 ("Kenzo.100T" daria Kason, "Gab.100T" daria GMZ: um reserva
    ou stand-in). Por isso ela vale como voto, mas sozinha nunca dá o dono de uma tela
    (``segment_owners``)."""
    t = re.sub(r"[^a-z0-9.,]", "", (text or "").lower())
    if not t:
        return None, False
    tt = t.translate(_CONF)
    scores = []
    for name in names:
        nb = name.lower().translate(_CONF)
        d = min(_lev(tt[:n], nb) for n in range(max(1, len(nb) - 2), len(nb) + 3))
        scores.append((d / len(nb), name))
    scores.sort()
    best, name = scores[0]
    margin = scores[1][0] - best if len(scores) > 1 else 1.0
    if (best <= DIST_MAX and margin >= DIST_MARGIN and t[0].translate(_CONF) == name[0].lower()
            and len(t) >= len(name) - 1):
        return name, True
    # 2ª chance: com o ponto da tag, o pedaço antes dele com a 1ª letra e o tamanho de um mesmo nome
    t2 = t.replace(",", ".")
    if "." in t2:
        base = t2.split(".")[0]
        if base:
            by_len = [n for n in names if len(n) == len(base)]
            by_ini = [n for n in names if n[0].lower() == base[0].translate(_CONF)]
            if len(by_len) == 1 and by_len == by_ini:
                return by_len[0], False
    return None, False


def player(text: str, names: tuple[str, ...] = NAMES) -> str | None:
    """O nome-base do jogador no texto lido da plaquinha, ou None (``classify``)."""
    return classify(text, names)[0]


def read_owner(reader, tile: np.ndarray, row: dict | None = None) -> tuple[str | None, float, str] | None:
    """(nome-base ou None, nota do OCR, texto) do nick do card mais à direita da fileira; None se a
    tela não mostra a fileira (``plate_row``)."""
    row = plate_row(tile) if row is None else row
    if row is None:
        return None
    crop = nick_crop(tile, row)
    if crop is None:
        return None
    text, score = reader.recognize(crop)
    return player(text), float(score), text


# ---------------------------------------------------------------------------- captura

def select_spans(windows) -> list[tuple[float, float]]:
    """Os segundos da escolha de operador de cada round, pelas janelas do kill feed
    (``killfeed._windows``: round, início, fim, segundos sem kills): do começo da janela até
    ``SELECT_S`` depois (``SELECT_FIRST_S`` se o começo do round não é conhecido), sem passar do fim."""
    out = []
    for _, lo, hi, quiet in windows:
        out.append((lo, min(hi, lo + (SELECT_S if quiet > 0 else SELECT_FIRST_S))))
    return sorted(out)


class CardWatcher:
    """Lê o nick do card da direita de cada tela da grade nos segundos da escolha de operador
    (``spans``), na passada do kill feed (``look`` para cada tela de cada quadro). ``reads``:
    [tempo, tela, nome-base ou None, nota do OCR, texto, largura da tela, 1 se o nome saiu pela
    regra estrita (``classify``)]."""

    def __init__(self, reader, spans: list[tuple[float, float]]):
        self.reader = reader
        self.spans = sorted(spans)
        self._starts = [a for a, _ in self.spans]
        self.reads: list[list] = []
        self._state: dict[tuple[int, int], Counter] = {}
        self._sigs: dict[tuple[int, int], list[np.ndarray]] = {}
        self.frames = 0             # telas olhadas pelo portão
        self.rows = 0               # ... com a fileira
        self.repeated = 0           # ... com o recorte igual a um já lido (sem OCR)
        self.errors = 0
        self.error = ""
        self.seconds = 0.0

    def _span(self, t: float) -> int | None:
        i = bisect_right(self._starts, t) - 1
        for j in range(i, max(-1, i - 3), -1):
            if self.spans[j][0] <= t <= self.spans[j][1]:
                return j
        return None

    def look(self, t: float, tile: np.ndarray, index: int, frame_w: int = 0) -> None:
        if self.reader is None:
            return
        h, w = tile.shape[:2]
        if w < MIN_TILE_W or (frame_w and w >= FULL_W * frame_w):
            return
        span = self._span(t)
        if span is None:
            return
        state = self._state.setdefault((span, index), Counter())
        if state["_n"] >= MAX_READS or any(v >= STOP_SAME for k, v in state.items() if k != "_n"):
            return
        t0 = time.perf_counter()
        try:
            self.frames += 1
            row = plate_row(tile)
            if row is None:
                return
            self.rows += 1
            crop = nick_crop(tile, row)
            if crop is None:
                return
            sig = cv2.resize(crop[..., 0], SIG_SIZE, interpolation=cv2.INTER_AREA).astype(np.int16)
            seen = self._sigs.setdefault((span, index), [])
            if any(float(np.abs(sig - old).mean()) <= SAME_CROP for old in seen):
                self.repeated += 1
                return
            seen.append(sig)
            text, score = self.reader.recognize(crop)
            name, strict = classify(text)
            state["_n"] += 1
            if name is not None:
                state[name] += 1
            self.reads.append([round(float(t), 2), int(index), name, round(float(score), 3), text[:MAX_TEXT], int(w),
                               int(strict)])
        except Exception as exc:      # noqa: BLE001 (o card é só conferência do dono: o kill feed segue)
            self.errors += 1
            self.error = f"{type(exc).__name__}: {exc}"
        finally:
            self.seconds += time.perf_counter() - t0


class Presence:
    """Os quadros em que cada tela foi lida, em intervalos (``frame`` a cada quadro da passada)."""

    def __init__(self):
        self.open: dict[int, list[float]] = {}
        self.done: list[list] = []

    def frame(self, t: float, tiles) -> None:
        for index in tiles:
            cur = self.open.get(index)
            if cur is not None and t - cur[1] <= FRAME_GAP_S:
                cur[1] = t
            else:
                if cur is not None:
                    self.done.append([index, cur[0], cur[1]])
                self.open[index] = [t, t]

    def to_list(self) -> list[list]:
        out = self.done + [[index, a, b] for index, (a, b) in self.open.items()]
        return sorted([int(i), round(float(a), 2), round(float(b), 2)] for i, a, b in out)


# ---------------------------------------------------------------------------- decisão

def segments(presence: list | None) -> dict[int, list[tuple[float, float]]]:
    """Tela -> trechos (início, fim): os intervalos em que ela foi lida (``Presence.to_list``),
    juntando os separados por um sumiço curto. A tela começa um trecho novo quando volta:

    - depois de mais de ``SEGMENT_GAP_S`` sumida (mesmo no mesmo retângulo: a grade pode ter sido
      rearrumada sem que outra tela fosse vista no meio);
    - de qualquer sumiço (a partir de 3 quadros sem a tela: ``FRAME_GAP_S``) em que a grade foi
      rearrumada (``_rearranged``): no M80 6/21 a grade de 5 vira a de 4 e volta aos mesmos
      retângulos em 15 s, e os jogadores podem voltar em outra ordem. O analista: a grade de 4
      nunca é planejada (alguém caiu ou fechou a tela), e depois de cada rearrumação o dono de
      cada tela tem que ser verificado de novo.

    O sumiço sem tela de outra grade (a tela pausada, a caixa não achada por uns quadros) e mais
    curto que ``SEGMENT_GAP_S`` não abre trecho."""
    rows = sorted(((int(i), float(a), float(b)) for i, a, b in presence or []), key=lambda p: (p[1], p[0]))
    by: dict[int, list[list[float]]] = {}
    for index, a, b in sorted(rows):
        cur = by.setdefault(index, [])
        if cur and a - cur[-1][1] <= SEGMENT_GAP_S and not _rearranged(rows, cur[-1][0], cur[-1][1], a):
            cur[-1][1] = max(cur[-1][1], b)
        else:
            cur.append([a, b])
    return {i: [(a, b) for a, b in segs] for i, segs in by.items()}


def segments_now(presence: list | None, since: float, until: float) -> dict[int, tuple[float, float]] | None:
    """Tela -> o trecho dela (``segments``) de ``since`` a ``until``. A tela fora da grade nessa hora, ou que troca de
    trecho entre os dois, não entra. None sem a presença (leituras de antes da 0.17.15)."""
    if not presence:
        return None
    by = {i: [(a, b) for a, b in segs if a <= until and b >= since] for i, segs in segments(presence).items()}
    return {i: segs[0] for i, segs in by.items() if len(segs) == 1}


def _rearranged(rows: list[tuple[int, float, float]], start: float, gone: float, back: float) -> bool:
    """A grade foi rearrumada enquanto a tela sumiu (de ``gone`` a ``back``; o trecho dela vinha de
    ``start``): apareceu no sumiço, ou junto com a volta, uma tela que não foi vista nenhuma vez junto
    com ela no trecho, ou seja, de outra grade (a de 4 no meio da de 5, a tela cheia, uma grade nova).

    A tela vizinha da mesma grade que sumiu uns quadros (a caixa não achada) e volta no meio foi
    vista junto no trecho: não conta. As telas de grades diferentes nunca são vistas no mesmo quadro
    (0 quadros misturados em 507 mil quadros das lives de treino)."""
    along = {i for i, a, b in rows if a <= gone and b >= start}
    return any(i not in along and gone < a <= back + FRAME_GAP_S for i, a, b in rows)


def _top(count: Counter, need: int) -> str | None:
    """O nome com ``need`` votos ou mais e pelo menos ``CARD_RATIO`` vezes os do 2º; None se não há."""
    ranked = count.most_common(2)
    if not ranked or ranked[0][1] < need:
        return None
    if len(ranked) > 1 and ranked[0][1] < CARD_RATIO * ranked[1][1]:
        return None
    return ranked[0][0]


def _nearest(spans: list[tuple[float, float]], t: float) -> int | None:
    """O trecho (índice em ``spans``) que contém ``t``; senão o mais perto, a até ``EDGE_S``; None se
    nenhum. Os trechos de uma tela não se sobrepõem, mas dois podem estar a menos de 2 x ``EDGE_S``
    um do outro (a grade rearrumada por poucos segundos): cada hora fica num só."""
    best = None
    for k, (a, b) in enumerate(spans):
        d = 0.0 if a <= t <= b else min(abs(t - a), abs(t - b))
        if d <= EDGE_S and (best is None or d < best[0]):
            best = (d, k)
    return None if best is None else best[1]


def _strict(read: list) -> bool:
    """A leitura saiu pela regra estrita do ``classify`` (o 7º campo de ``CardWatcher.reads``)."""
    return len(read) > 6 and bool(read[6])


def segment_owners(owners: dict[int, str], presence: list | None, cards: list | None,
                   deaths: list[tuple[float, int, str]] | None = None, death_min: int = 2,
                   names: tuple[str, ...] = NAMES) -> list[dict]:
    """O dono de cada tela em cada trecho dela: [{"tela", "inicio", "fim", "dono" (ou None), "antes"
    (o dono da live), "card" (o nome pelos cards do trecho, ou None), "estrita" (alguma leitura desse
    nome saiu pela regra estrita), "mortes" (pelas mortes do trecho, ou None), "motivo"}].
    ``owners``: o dono de cada tela na live (mortes + "YOU"); ``presence``: ``Presence.to_list``;
    ``cards``: ``CardWatcher.reads``; ``deaths``: (tempo, tela, jogador) de cada morte casada com o
    ícone de uma tela (``objective.death_votes``); ``death_min``: mortes casadas para dar a tela
    (``objective.OWNER_MIN_VOTES``).

    O nome que só saiu pela 2ª chance do ``classify`` (o tamanho e a 1ª letra antes do ponto) conta
    como voto (e contradiz o dono da live), mas sozinho nunca dá o dono: no trecho, pelo menos uma
    leitura dele tem que ser pela regra estrita (o nick de um reserva, "Kenzo.100T", não vira Kason)."""
    segs = segments(presence)
    reads_of: dict[tuple[int, int], list] = {}
    for r in cards or []:
        tile = int(r[1])
        k = _nearest(segs.get(tile, []), float(r[0]))
        if k is not None:
            reads_of.setdefault((tile, k), []).append(r)
    out = []
    for tile, spans in segs.items():
        for k, (a, b) in enumerate(spans):
            reads = reads_of.get((tile, k), [])
            small = any(int(r[5]) < SMALL_W for r in reads) if reads else False
            card = _top(Counter(r[2] for r in reads if r[2] in names),
                        CARD_MIN_VOTES_SMALL if small else CARD_MIN_VOTES)
            strict = card is not None and any(r[2] == card and _strict(r) for r in reads)
            dead = _top(Counter(w for t, i, w in deaths or [] if i == tile and a <= t <= b), death_min)
            out.append({"tela": tile, "inicio": a, "fim": b, "antes": owners.get(tile), "card": card,
                        "estrita": strict, "mortes": dead, "leituras": len(reads), "dono": None, "motivo": ""})
    # o dono de cada trecho, primeiro sem olhar as outras telas
    for s in out:
        before, card, dead = s["antes"], s["card"], s["mortes"]
        if before is not None:
            if dead is not None and dead != before:
                s["motivo"] = f"as mortes do trecho dão {dead}, não {before}"
            elif card is not None and card != before:
                s["motivo"] = f"o card do trecho dá {card}, não {before}"
            else:
                s["dono"] = before
        elif card is not None:
            if dead is not None and dead != card:
                s["motivo"] = f"o card dá {card} e as mortes do trecho {dead}"
            elif not s["estrita"]:
                s["motivo"] = f"o card dá {card} só pelo tamanho do nick: pode ser alguém de fora do time"
            else:
                s["dono"], s["motivo"] = card, "card"
    # o nome pelo card não pode ser o de outra tela no mesmo momento: em conflito, nenhuma das duas
    def together(x: dict, y: dict) -> bool:
        return min(x["fim"], y["fim"]) - max(x["inicio"], y["inicio"]) >= TOGETHER_S

    by_card = [s for s in out if s["motivo"] == "card"]
    clash = set()
    for s in by_card:
        for o in out:
            if o is s or o["tela"] == s["tela"] or not together(s, o):
                continue
            if o["dono"] == s["dono"] or (o["dono"] is None and o["card"] == s["dono"]):
                clash.add(id(s))
                if o["motivo"] == "card":
                    clash.add(id(o))
    for s in by_card:
        if id(s) in clash:
            s["motivo"] = f"o card dá {s['dono']}, que já é de outra tela no mesmo trecho"
            s["dono"] = None
    return sorted(out, key=lambda s: (s["inicio"], s["tela"]))


def segments_at(t: float, table: list[dict], since: float | None = None,
                until: float | None = None) -> dict[int, dict]:
    """Tela -> o trecho dela (``segment_owners``) na hora ``t``: o que contém ``t``, senão o mais
    perto a até ``EDGE_S`` (``_nearest``); a tela sem trecho nessa hora fica de fora.

    O que decide (o quadradinho, o aviso do plant, o aparelho de desativar) vem dos quadros de
    ``since`` a ``until`` em volta da hora ``t`` (o plant, o banner): quase todos de antes, e uns
    poucos de depois (o quadradinho até ``LOOK_S`` depois do plant; o aparelho até o fim da janela
    do round, 1 s depois do banner). Sem ``until``, até ``t``. A tela só fica com o dono do trecho se
    ele é o mesmo em todos os trechos dela por onde esses quadros podem ter passado: os que passam
    por ``since``-``until`` e, com ``t`` no vão entre dois trechos (a grade rearrumada bem na hora),
    os dois vizinhos a até ``EDGE_S``. Senão a tela fica sem dono nessa hora: o trecho vem com ``dono``
    None e o motivo (no vão, o mais perto podia ser o de depois, com os jogadores em outra ordem, e
    dar à tela o nome de quem só entrou nela depois)."""
    by: dict[int, list[dict]] = {}
    for s in table:
        by.setdefault(s["tela"], []).append(s)
    out = {}
    for tile, ss in by.items():
        k = _nearest([(s["inicio"], s["fim"]) for s in ss], t)
        if k is None:
            continue
        s = ss[k]
        end = t if until is None else max(t, until)
        near = [x for x in ss if x is s
                or (not s["inicio"] <= t <= s["fim"] and min(abs(t - x["inicio"]), abs(t - x["fim"])) <= EDGE_S)
                or (since is not None and x["inicio"] <= end and x["fim"] >= since)]
        names = {x["dono"] for x in near}
        if len(names) > 1:
            seen = ", ".join(f"{x['dono'] or '?'} de {_clock(x['inicio'])} a {_clock(x['fim'])}"
                             for x in sorted(near, key=lambda x: x["inicio"]))
            s = {**s, "dono": None, "motivo": f"o dono muda de um trecho da tela para outro nessa hora: {seen}"}
        out[tile] = s
    return out


def _clock(t: float) -> str:
    t = int(t)
    return f"{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60}:{t % 60:02d}"


def owners_at(t: float, owners: dict[int, str], table: list[dict], since: float | None = None,
              until: float | None = None) -> dict[int, str]:
    """O dono de cada tela na hora ``t``: o do trecho dela nessa hora (``segments_at``, com os
    quadros de ``since`` a ``until``); a tela sem trecho nessa hora fica com o dono da live."""
    out = dict(owners)
    for tile, s in segments_at(t, table, since, until).items():
        if s["dono"] is None:
            out.pop(tile, None)
        else:
            out[tile] = s["dono"]
    return out


def summary(watcher: CardWatcher | None) -> str:
    """Uma linha para o log da análise: quanto o ``CardWatcher`` olhou e leu."""
    if watcher is None:
        return "não lido"
    named = Counter((r[1], r[2]) for r in watcher.reads if r[2])
    tiles = sorted({tile for tile, _ in named})
    text = (f"{watcher.frames} telas olhadas na escolha de operador, {watcher.rows} com a fileira de cards "
            f"({watcher.repeated} repetidas), {len(watcher.reads)} leituras do nick ({sum(named.values())} com nome; "
            + (", ".join(f"tela {tile}: " + "/".join(f"{w} {n}" for (t2, w), n in named.most_common() if t2 == tile)
                         for tile in tiles) or "nenhuma")
            + f") em {watcher.seconds:.1f} s")
    if watcher.errors:
        text += f"; {watcher.errors} erro(s): {watcher.error}"
    return text
