"""Objetivo: quem do nosso time plantou ou desativou o desativador em cada round.

Lido na mesma passada do kill feed (2 quadros por segundo, só dentro dos mapas), pela
barra de cima de cada tela. Visto nos trechos SR 22/06 round 4, DZ Acad 11/06 round 11 e
5F 03/06 round 2 (plant nosso), C9 29/06 round 4 e M80 23/06 round 3 (desativação nossa)
e M80 06/09 round 2 (plant deles):

1. Plant (``timer_box``): no lugar do tempo do round aparece um retângulo vermelho com o
   ícone do desativador, em todas as telas (do ataque e da defesa), até o round acabar.
2. Quem plantou (``badges``): quem carrega o desativador tem um quadradinho amarelo
   (laranja em algumas lives) no canto de baixo, à direita, do ícone dele na barra de
   cima, em todas as telas do time dele. O dono da tela é o ícone do nosso time mais à
   direita (colado no placar); na tela de quem plantou, o quadradinho está nesse ícone
   até o plant e some com ele. Na defesa nenhuma tela nossa tem o quadradinho.
3. Plant nosso sem a tela de quem plantou: o round termina com "FAILED TO PROTECT THE DEFUSER"
   (derrota: eles desativaram) ou "BOMB DISARMED" (vitória: o desativador terminou).
4. Quem desativou (``decide``): o round termina com "DEFUSER DISABLED" (vitória nossa). Com
   um só jogador nosso vivo (pelo kill feed), é ele (C9 29/06 e M80 23/06: os outros 4
   mortos, assistindo a tela dele). Com 2+ vivos, é o vivo cuja tela mostra o aparelho de
   desativar na mão (``device_score``: o rádio com a tela de linhas que vão se preenchendo,
   no meio da tela, sempre no mesmo lugar e tamanho). No CAG 28/06 round 5 o Atom
   desativou com o Kason vivo dando cobertura. A tela de quem assiste quem desativa também
   mostra o aparelho: por isso só contam as telas dos vivos.

O que foi visto vai para ``leituras.json.gz`` (``"kills"``): em ``"objetivo"``, para cada
plant, as posições dos quadradinhos em cada tela, 3 s antes e 3 s depois; em ``"desarme"``,
os quadros (tempo, tela, nota) com o aparelho na tela. ``decide`` refaz a conta só com isso.
"""

from __future__ import annotations

import re
from collections import deque
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from .cause import NOTHING_OURS, OUR_DEFUSE, OUR_PLANT, for_decision, our_objective

# Retângulo vermelho no lugar do tempo: procurado nesta região da tela (frações de x0, x1, y0, y1)
BOX_REGION = (0.40, 0.60, 0.0, 0.16)
BOX_CX = (0.46, 0.54)          # centro do retângulo (fração da largura da tela): o tempo fica no meio
BOX_W = (0.045, 0.095)         # largura do retângulo (fração da largura da tela): ~0.065 nas lives vistas
BOX_AREA = (0.0015, 0.008)     # pixels vermelhos (fração da tela): ~0.004
BOX_FILL = 0.75                # vermelhos / área do retângulo (o ícone branco no meio fica de fora)
BOX_ASPECT = (1.3, 2.6)        # largura / altura: ~1.8
# Quadradinho de quem carrega o desativador: procurado à esquerda do retângulo (frações da
# tela, guardadas em cada quadro), em amarelo/laranja forte
STRIP = (0.25, 0.50, 0.0, 0.16)
BADGE_HUE = (8, 34)
BADGE_MIN_S, BADGE_MIN_V = 120, 170
# As medidas do quadradinho vão em alturas do retângulo (a largura dele varia: numa live com
# o time em laranja, um pedaço do placar entra no vermelho)
BADGE_AREA = (0.012, 0.07)     # fração da altura² do retângulo (~0.03)
BADGE_MAX_W = 0.6
BADGE_DY = (0.30, 0.75)        # topo do quadradinho, a partir do topo do retângulo
BADGE_DX_MAX = 6.5             # até onde procurar, a partir do centro do retângulo
# Distância entre o centro do retângulo e a borda direita do quadradinho, no ícone mais à
# direita (o do dono da tela): 2.63-2.9 nas lives vistas; o ícone seguinte fica ~0.8 mais
# longe (3.68-3.85). Placar de 2 dígitos empurra ~0.5.
OWNER_DX = (2.2, 3.35)
# Plant nosso: quadradinho nos 3 ícones mais perto do tempo (mais longe, a arte de algum ícone e
# a cor do time laranja às vezes passam por quadradinho), em 2+ quadros da mesma tela
CARRIER_DX_MAX = 5.0
CARRIER_MIN_FRAMES = 2
LOOK_S = 3.0                   # quadros olhados antes e depois do plant
AFTER_GAP_S = 0.5              # depois do plant: a partir de meio segundo (o quadradinho some com ele)
BUFFER_S = 7.0                 # faixas guardadas por tela (a tela pode mostrar o retângulo só depois)
REARM_S = 15.0                 # retângulo sumido por mais que isso: o próximo é outro plant
MIN_SUPPORT = 4                # (tela, quadro) com o retângulo nos 3 s depois do plant (~7 por tela)
AFTER_MAX_SHARE = 0.2          # depois do plant nosso, quadros (de todas as telas) ainda com quadradinho
# Quem plantou (``planter``), além do quadradinho no ícone do dono da tela:
# - o ícone do dono de cada tela fica sempre no mesmo lugar (``owner_positions``: aprendido nos
#   plants nossos da live); o 2º ícone fica 0,78 a 0,95 mais longe e o placar de 2 dígitos
#   empurra ~0,5: mais longe que o lugar aprendido + OWN_TOL, é o ícone do vizinho
OWN_TOL = 0.55
SAME_BOX = (6, 3)              # mesma barra: o retângulo até 6 px mais alto/baixo e 3 px maior/menor
# - quem morreu no kill feed pelo menos DEAD_BEFORE_S antes do plant não plantou (plantar leva
#   7 s; a folga cobre o atraso entre as transmissões)
DEAD_BEFORE_S = 3.0
# - por eliminação: a tela sem nenhum quadradinho em BLANK_MIN_FRAMES quadros antes do plant,
#   quando as outras 4 mostram o quadradinho no ícone de outro jogador
BLANK_MIN_FRAMES = 4
# Desativação nossa sem o motivo lido no banner (``decide``): o plant deles é o retângulo em
# todas as telas (nos plants vistos, 25 a 35 (tela, quadro) nos 3 s; os vermelhos que não são
# plant, 4 a 17), pelo menos o tempo de desativar (7 s) antes do fim do round
PLANT_MIN_SUPPORT = 20
DEFUSE_S = 7.0
DEFUSED_RE = re.compile(r"DEFUS")   # "DEFUSER DISABLED" (lido também "DEFUSER DISARLED", "DEFUSESSANEE")
PLANTED_RE = re.compile(r"PROTECT")  # "FAILED TO PROTECT THE DEFUSER": plantamos e eles desativaram
# "BOMB DISARMED" com WON: plantamos e o desativador terminou (eles não desativaram). Lido com
# erros de OCR ("BOMB DISARMEO", "BOMBOISARMED"): vale pela semelhança. Não confundir com
# "FAILED TO DISARM A BOMB" (LOST: acabou o tempo sem plant) nem "PROTECTED BOMBS" (WON na defesa).
DISARMED = "BOMBDISARMED"
DISARMED_MIN = 0.75
PLANT, DEFUSE = "plant", "defuse"
# Aparelho de desativar na mão: molde (cinza, com DEVICE_MARGIN px de sobra em volta) tirado da
# tela do Atom no CAG 28/06 round 5, comparado pelas bordas (log da força da borda: vale para
# tela escura, tela cinza de pouca vida e a tela do aparelho em qualquer cor de time)
DEVICE_FILE = Path(__file__).resolve().parent / "assets" / "objetivo_desarme.png"
DEVICE_SIZE = (312, 175)               # a tela é reduzida para isso antes de comparar
DEVICE_REGION = (0.38, 0.74, 0.38, 0.78)  # onde o molde fica na tela (frações de x0, x1, y0, y1)
DEVICE_MARGIN = 4
DEVICE_SCALES = (0.90, 0.95, 1.00, 1.05, 1.10)
DEVICE_PAD = 12                        # folga de posição, em px da tela reduzida
# Notas: telas com o aparelho (C9 29/06 e M80 23/06, de outras pessoas): 0,65-0,93; 1.932
# quadros sem ele (com o desativador plantado, nos 7 trechos): no máximo 0,59
DEVICE_KEEP = 0.50                     # gravado a partir disso (para refazer a conta depois)
DEVICE_MIN = 0.65
DEVICE_LOOK_S = 25.0                   # quadros olhados antes do fim do round (desativar leva ~7 s)
DEVICE_MIN_FRAMES = 2
# Quem desativa visto por quem já morreu: a nota do aparelho muda de tela para tela (não se sabe
# por quê), não com quem o segura. No SSG 6/16 Labs round 6 e no M80 6/15 Labs round 5 a tela do
# Spiritz, que desativava, ficou em 0,55 a 0,63, abaixo de ``DEVICE_MIN``, e as de dois mortos que
# o assistiam em 0,65 a 0,69. Vale se os quadros da tela do vivo (a partir de ``DEVICE_KEEP``) caem
# junto dos quadros fortes das telas dos mortos
WATCHED_NEAR_S = 1.0                   # ... a até 1 s de um deles
WATCHED_MIN_FRAMES = 6                 # ... em 6 quadros ou mais (3 s dos 7 s de desativar)
# ... e só nos últimos segundos do round: a desativação que ganha o round acaba nele. O aparelho de
# antes disso é de uma tentativa largada (no mesmo Labs round 6 o Atom ficou com ele de 19 a 14 s
# antes do fim, e morreu): se quem tentou e largou continua vivo e outro desativa, o nome não é dele
WATCHED_LOOK_S = DEFUSE_S + 2.0
# Dono de cada tela (``owners_by_death``): na barra de cima, o ícone do dono da tela (o mais à
# direita do nosso time, ao lado do placar) fica claro enquanto ele está vivo e escurece no
# quadro em que ele morre, até o fim do round (e a barra some da tela dele por 1 a 3 s). A tela
# que escurece junto com a morte de um jogador no kill feed é a dele. Nos trechos C9 29/06, CAG
# 28/06, M80 23/06 e DZ Acad 11/06, as 10 mortes lidas no kill feed caem na tela certa, no mesmo
# meio segundo. O lugar do ícone vem do número do placar do nosso time (``score_digits``): o
# par de números brancos em volta do relógio, o nosso à esquerda e o deles à direita.
TOP = (0.25, 0.75, 0.0, 0.18)          # região da barra (frações x0, x1, y0, y1)...
TOP_W = 312                            # ... levada para essa largura
DIGIT_H = (7, 22)                      # altura do número (px da região)
DIGIT_MAX_W, DIGIT_MIN_AREA = 14, 15
DIGIT_DY = 2                           # os dois números na mesma altura e do mesmo tamanho (px)
DIGIT_MID = 8                          # o meio entre os dois a até isso do meio da região (px)
DIGIT_GAP = (2.6, 6.0)                 # o espaço entre eles (o relógio), em alturas do número
DIGIT_BH = 0.53                        # altura do número / altura da barra
SLOT_X = (2.1, 1.5)                    # ícone do dono: de 2,1 a 1,5 alturas da barra à esquerda do número...
SLOT_Y = (-0.2, 0.8)                   # ... e de 0,2 acima a 0,8 abaixo do topo dele
GEO_KEEP, GEO_MIN = 15, 5              # números achados guardados por tela; mínimo para medir o ícone
DEATH_BEFORE = (6.0, 1.0)              # ícone antes da morte: de 6 s a 1 s antes dela...
DEATH_AFTER = (0.5, 8.0)               # ... e depois: de 0,5 s a 8 s depois (no máximo até o banner)
DEATH_MIN_FRAMES = 3                   # quadros em cada lado, no mínimo
DEATH_DROP = 0.8                       # depois, até 80% do brilho de antes...
DEATH_SHARE = 0.8                      # ... com 80% dos quadros de cada lado do lado certo do meio-termo
OWNER_MIN_VOTES = 2                    # mortes casadas para dar a tela a um jogador
TEAM_SIZE = 5
ALIVE_LOOK_S = 4.0                     # vivo num instante: o ícone nos 4 s antes dele...
ALIVE_REF_Q = 90                       # ... comparado com o mais claro dele no round (percentil)


def _red_mask(bgr: np.ndarray) -> np.ndarray:
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    return (((h < 8) | (h > 170)) & (s > 150) & (v > 140)).astype(np.uint8)


def timer_box(tile: np.ndarray) -> tuple[int, int, int, int] | None:
    """(x, y, w, h) na tela do retângulo vermelho do desativador plantado; None se não há."""
    th, tw = tile.shape[:2]
    x0, x1 = int(BOX_REGION[0] * tw), int(BOX_REGION[1] * tw)
    y0, y1 = int(BOX_REGION[2] * th), int(BOX_REGION[3] * th)
    if x1 - x0 < 8 or y1 - y0 < 4:
        return None
    n, _, st, _ = cv2.connectedComponentsWithStats(_red_mask(tile[y0:y1, x0:x1]))
    if n < 2:
        return None
    i = 1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA]))
    x, y, w, h, area = (int(v) for v in st[i])
    cx = (x0 + x + w / 2) / tw
    if not (BOX_AREA[0] * tw * th <= area <= BOX_AREA[1] * tw * th and BOX_W[0] * tw <= w <= BOX_W[1] * tw
            and BOX_CX[0] <= cx <= BOX_CX[1] and area >= BOX_FILL * w * h and BOX_ASPECT[0] <= w / h <= BOX_ASPECT[1]):
        return None
    return x0 + x, y0 + y, w, h


def strip(tile: np.ndarray) -> np.ndarray:
    """A parte da barra de cima à esquerda do tempo (onde ficam os ícones do nosso time)."""
    th, tw = tile.shape[:2]
    return tile[int(STRIP[2] * th):int(STRIP[3] * th), int(STRIP[0] * tw):int(STRIP[1] * tw)].copy()


def badges(strip_: np.ndarray, box: tuple[int, int, int, int], tile_w: int) -> list[float]:
    """Quadradinhos amarelos/laranja à esquerda do retângulo, numa faixa (``strip``): a
    distância de cada um até o centro do retângulo, em alturas dele (o do dono da tela, ~2.7)."""
    bx, by, bw, bh = box
    sx = int(STRIP[0] * tile_w)                  # x da faixa na tela (y começa no topo da tela)
    cx = bx + bw / 2 - sx
    y0, y1 = max(0, by - bh // 4), min(strip_.shape[0], by + bh + bh // 3)
    x0, x1 = max(0, int(cx - BADGE_DX_MAX * bh)), min(strip_.shape[1], bx - sx)
    if x1 - x0 < 4 or y1 - y0 < 4:
        return []
    hsv = cv2.cvtColor(strip_[y0:y1, x0:x1], cv2.COLOR_BGR2HSV)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    mask = ((h >= BADGE_HUE[0]) & (h <= BADGE_HUE[1]) & (s > BADGE_MIN_S) & (v > BADGE_MIN_V)).astype(np.uint8)
    n, _, st, _ = cv2.connectedComponentsWithStats(mask)
    out = []
    for i in range(1, n):
        x, y, w, hh, area = (int(q) for q in st[i])
        dy = (y0 + y - by) / bh
        if (BADGE_AREA[0] * bh * bh <= area <= BADGE_AREA[1] * bh * bh and BADGE_DY[0] <= dy <= BADGE_DY[1]
                and w <= BADGE_MAX_W * bh):
            out.append(round((cx - (x0 + x + w)) / bh, 2))
    return sorted(out)


def owner_badge(dxs: list[float]) -> bool:
    return any(OWNER_DX[0] <= dx <= OWNER_DX[1] for dx in dxs)


def _edges(gray: np.ndarray) -> np.ndarray:
    g = gray.astype(np.float32)
    mag = cv2.magnitude(cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1))
    return cv2.GaussianBlur(np.log1p(mag), (5, 5), 0)


@lru_cache(maxsize=1)
def _device_templates() -> tuple[tuple[int, int], list[np.ndarray]]:
    m = DEVICE_MARGIN
    base = _edges(cv2.imread(str(DEVICE_FILE), cv2.IMREAD_GRAYSCALE))[m:-m, m:-m]
    w, h = DEVICE_SIZE
    x0, x1, y0, y1 = DEVICE_REGION
    center = (int(round((int(x0 * w) + base.shape[1] / 2))), int(round(int(y0 * h) + base.shape[0] / 2)))
    return center, [cv2.resize(base, None, fx=s, fy=s) for s in DEVICE_SCALES]


def device_score(tile: np.ndarray) -> float:
    """O quanto o meio da tela parece o aparelho de desativar na mão (de -1 a 1; com o
    aparelho, 0,65 ou mais)."""
    small = cv2.resize(tile, DEVICE_SIZE, interpolation=cv2.INTER_AREA)
    feat = _edges(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY))
    (cx, cy), templates = _device_templates()
    best = -1.0
    for tp in templates:
        ax, ay = int(cx - tp.shape[1] / 2) - DEVICE_PAD, int(cy - tp.shape[0] / 2) - DEVICE_PAD
        win = feat[max(0, ay):ay + tp.shape[0] + 2 * DEVICE_PAD, max(0, ax):ax + tp.shape[1] + 2 * DEVICE_PAD]
        if win.shape[0] < tp.shape[0] or win.shape[1] < tp.shape[1]:
            continue
        best = max(best, float(cv2.matchTemplate(win, tp, cv2.TM_CCOEFF_NORMED).max()))
    return best


def top_strip(tile: np.ndarray) -> np.ndarray | None:
    """O meio da barra de cima (``TOP``), com ``TOP_W`` de largura."""
    th, tw = tile.shape[:2]
    reg = tile[int(TOP[2] * th):int(TOP[3] * th), int(TOP[0] * tw):int(TOP[1] * tw)]
    if reg.shape[0] < 4 or reg.shape[1] < 16:
        return None
    h = max(1, int(round(TOP_W * reg.shape[0] / reg.shape[1])))
    return cv2.resize(reg, (TOP_W, h), interpolation=cv2.INTER_AREA if reg.shape[1] > TOP_W else cv2.INTER_LINEAR)


def score_digits(top: np.ndarray) -> tuple[int, int, int] | None:
    """(x da borda direita, y do topo, altura) do número do placar do nosso time na região da
    barra (``top_strip``): o branco à esquerda do relógio com um par do mesmo tamanho e altura
    à direita (o placar deles), os dois à mesma distância do meio. None se não achou."""
    hsv = cv2.cvtColor(top, cv2.COLOR_BGR2HSV)
    mask = ((hsv[..., 2] > 180) & (hsv[..., 1] < 70)).astype(np.uint8)
    n, _, st, _ = cv2.connectedComponentsWithStats(mask)
    mid = top.shape[1] / 2
    blobs = [tuple(int(v) for v in st[i][:4]) for i in range(1, n)
             if DIGIT_H[0] <= st[i][3] <= DIGIT_H[1] and st[i][2] <= DIGIT_MAX_W and st[i][4] >= DIGIT_MIN_AREA]
    best = None
    for ax, ay, aw, ah in blobs:
        if ax + aw > mid:
            continue
        for bx, by, _, bh in blobs:
            if bx < mid or abs(ay - by) > DIGIT_DY or abs(ah - bh) > DIGIT_DY:
                continue
            off, gap = abs((ax + aw + bx) / 2 - mid), bx - (ax + aw)
            if off <= DIGIT_MID and DIGIT_GAP[0] * ah <= gap <= DIGIT_GAP[1] * ah and (best is None or off < best[0]):
                best = (off, (ax + aw, ay, ah))
    return None if best is None else best[1]


def slot_brightness(top: np.ndarray, digits: tuple[float, float, float]) -> float | None:
    """Brilho médio (máximo dos 3 canais) do ícone do dono da tela, a partir do número do placar."""
    xr, y, h = digits
    bh = h / DIGIT_BH
    x0, x1 = int(round(xr - SLOT_X[0] * bh)), int(round(xr - SLOT_X[1] * bh))
    y0, y1 = int(round(y + SLOT_Y[0] * bh)), int(round(y + SLOT_Y[1] * bh))
    reg = top[max(0, y0):max(0, y1), max(0, x0):max(0, x1)]
    if reg.size == 0:
        return None
    return float(reg.max(axis=2).mean())


class ObjectiveTracker:
    """Acompanha a barra de cima de cada tela, quadro a quadro (``tile`` para cada tela,
    ``end_frame`` no fim do quadro), e grava cada plant em ``records``, os quadros com o
    aparelho de desativar em ``devices`` ([tempo, tela, nota]) e o brilho do ícone do dono de
    cada tela em ``slots`` ([tempo, tela, brilho, 1 se o placar foi achado no quadro])."""

    def __init__(self):
        self.records: list[dict] = []
        self.devices: list[list] = []
        self.slots: list[list] = []
        self.digits: dict[int, deque] = {}                 # tela -> números do placar achados (os últimos)
        self.attacking = False      # o plant em andamento é nosso: ninguém nosso desativa
        self.buffers: dict[int, deque] = {}               # tela -> (t, faixa) dos últimos BUFFER_S
        self.geo: dict[int, tuple[int, int, int, int]] = {}  # tela -> retângulo (o último visto)
        self.width: dict[int, int] = {}
        self.boxes: dict[int, tuple] = {}                  # retângulos do quadro atual
        self.last_box: float | None = None
        self.open: dict | None = None                      # plant ainda juntando os quadros de depois

    def tile(self, index: int, t: float, tile: np.ndarray) -> None:
        buf = self.buffers.setdefault(index, deque())
        buf.append((t, strip(tile)))
        while buf and buf[0][0] < t - BUFFER_S:
            buf.popleft()
        self.width[index] = tile.shape[1]
        box = timer_box(tile)
        if box is not None:
            self.boxes[index] = box
            self.geo[index] = box
            # só com o desativador plantado (e não por nós) alguém nosso pode estar desativando
            if not self.attacking:
                score = device_score(tile)
                if score >= DEVICE_KEEP:
                    self.devices.append([round(float(t), 2), index, round(score, 3)])
        top = top_strip(tile)
        if top is not None:
            found = score_digits(top)
            seen = self.digits.setdefault(index, deque(maxlen=GEO_KEEP))
            if found is not None:
                seen.append(found)
            if len(seen) >= GEO_MIN:
                v = slot_brightness(top, tuple(float(x) for x in np.median(np.array(seen), axis=0)))
                if v is not None:
                    self.slots.append([round(float(t), 2), index, int(round(v)), int(found is not None)])

    def _add(self, rec: dict, index: int, frames) -> None:
        box, w = self.geo[index], self.width[index]
        seen = rec["telas"].setdefault(str(index), {"caixa": [int(v) for v in box], "quadros": []})
        have = {q[0] for q in seen["quadros"]}
        for tf, st in frames:
            if abs(tf - rec["t"]) <= LOOK_S and tf not in have:
                seen["quadros"].append([tf, badges(st, box, w)])

    def end_frame(self, t: float) -> None:
        boxes, self.boxes = self.boxes, {}
        rec = self.open
        if rec is not None:
            rec["apoio"] += len(boxes)
            for index in self.geo:
                buf = self.buffers.get(index)
                if not buf:
                    continue
                if str(index) in rec["telas"]:
                    self._add(rec, index, [buf[-1]])
                else:       # tela que só mostrou o retângulo agora: os quadros guardados dela
                    self._add(rec, index, buf)
            if t >= rec["t"] + LOOK_S:
                self._close()
        if boxes:
            if rec is None and (self.last_box is None or t - self.last_box > REARM_S):
                self.attacking = False
                self.open = {"t": t, "apoio": len(boxes), "telas": {}}
                for index in self.geo:
                    if self.buffers.get(index):
                        self._add(self.open, index, self.buffers[index])
            self.last_box = t

    def _close(self) -> None:
        rec, self.open = self.open, None
        if rec is None:
            return
        if rec["apoio"] >= MIN_SUPPORT:
            for seen in rec["telas"].values():
                seen["quadros"].sort()
            self.records.append(rec)
            self.attacking = ours(rec)
        else:                    # retângulo vermelho de um quadro só: não era o plant
            self.last_box = None

    def end_segment(self) -> None:
        self._close()
        self.buffers.clear()
        self.boxes = {}
        self.last_box = None
        self.attacking = False


def _tile_view(rec: dict, seen: dict) -> tuple[int, float | None, int, int, int]:
    """O que uma tela mostra de quem carrega o desativador nos quadros antes do plant: (quadros com
    o quadradinho no ícone do dono, a distância dele (a do meio), quadros com quadradinho, quadros
    com o quadradinho em outro ícone, quadros olhados). Os quadros no ícone do dono só contam se
    são a maioria dos com quadradinho e se ele some depois do plant (0 se não)."""
    frames = [dxs for tf, dxs in seen["quadros"] if tf < rec["t"]]
    before = [dxs for dxs in frames if dxs]
    after = [dxs for tf, dxs in seen["quadros"] if tf >= rec["t"] + AFTER_GAP_S]
    own = sorted(dx for dxs in before for dx in dxs if OWNER_DX[0] <= dx <= OWNER_DX[1])
    hits = sum(owner_badge(dxs) for dxs in before)
    if not hits or 2 * hits < len(before) or any(owner_badge(dxs) for dxs in after):
        hits = 0
    other = sum(any(OWNER_DX[1] < dx <= BADGE_DX_MAX for dx in dxs) for dxs in before)
    return hits, (own[len(own) // 2] if own else None), len(before), other, len(frames)


def _same_box(a: list, b: list) -> bool:
    return abs(a[1] - b[1]) <= SAME_BOX[0] and abs(a[3] - b[3]) <= SAME_BOX[1]


def owner_positions(records: list[dict]) -> dict[int, list[tuple[list, float]]]:
    """Tela -> [(retângulo, distância)]: onde o quadradinho ficou no ícone do dono de cada tela
    nos plants nossos da live (a mais perto do tempo, para cada lugar do retângulo na tela). O
    lugar do ícone do dono é de cada jogador (o tamanho da barra muda de um para outro): na tela
    do Hotancold o dele fica a 2,57 e o do vizinho a 3,35, ainda dentro de ``OWNER_DX`` (JJ 12/11,
    SSG 6/16)."""
    out: dict[int, list[tuple[list, float]]] = {}
    for rec in records:
        if not ours(rec):
            continue
        for tile, seen in rec["telas"].items():
            hits, dx, _, _, _ = _tile_view(rec, seen)
            if not hits:
                continue
            known = out.setdefault(int(tile), [])
            for i, (box, best) in enumerate(known):
                if _same_box(box, seen["caixa"]):
                    known[i] = (box, min(best, dx))
                    break
            else:
                known.append((seen["caixa"], dx))
    return out


def _pointing(rec: dict, skip: set[int] | frozenset = frozenset(),
              own: dict[int, list[tuple[list, float]]] | None = None) -> list[tuple[int, int]]:
    """(quadros, tela) das telas com o quadradinho no ícone do dono antes do plant e não depois,
    da com mais quadros para a com menos. Não contam as telas de ``skip`` (o dono já tinha
    morrido) nem as com o quadradinho mais longe que o lugar do ícone do dono aprendido na live
    (``own``, de ``owner_positions``): ali é o ícone do vizinho."""
    found = []
    for tile, seen in rec["telas"].items():
        hits, dx, _, _, _ = _tile_view(rec, seen)
        if not hits or int(tile) in skip:
            continue
        near = [best for box, best in (own or {}).get(int(tile), []) if _same_box(box, seen["caixa"])]
        if near and dx > min(near) + OWN_TOL:
            continue
        found.append((hits, int(tile)))
    return sorted(found, reverse=True)


def planter_tile(rec: dict, skip: set[int] | frozenset = frozenset(),
                 own: dict[int, list[tuple[list, float]]] | None = None) -> int | None:
    """A tela de quem plantou: o quadradinho no ícone do dono dela antes do plant (na maioria
    dos quadros com quadradinho) e não depois. None se nenhuma tela (ou mais de uma) tem.
    ``skip`` e ``own``: as telas que não contam (``_pointing``)."""
    found = _pointing(rec, skip, own)
    if not found or (len(found) > 1 and found[0][0] == found[1][0]):
        return None
    return found[0][1]


def _stays(rec: dict, seen: dict) -> bool:
    """O quadradinho de antes do plant continua no mesmo lugar depois dele (não sumiu)?"""
    before = {dx for tf, dxs in seen["quadros"] if tf < rec["t"] for dx in dxs}
    after = [dxs for tf, dxs in seen["quadros"] if tf >= rec["t"] + AFTER_GAP_S]
    kept = sum(any(abs(dx - b) <= 0.15 for dx in dxs for b in before) for dxs in after)
    return kept > AFTER_MAX_SHARE * len(after)


def planter(rec: dict, owners: dict[int, str], gone: set[str] | frozenset = frozenset(),
            names: tuple[str, ...] = (), own: dict[int, list[tuple[list, float]]] | None = None) -> str | None:
    """Quem plantou (None se não deu para saber). ``gone``: quem já tinha morrido no kill feed
    na hora do plant (não plantou); ``names``: o time; ``own``: ``owner_positions`` da live.

    1. O dono da tela com o quadradinho no ícone do dono (``_pointing``), fora as telas de quem já
       tinha morrido. No JJ 12/11 Labs round 12 a tela do Atom (2,95) e a do Hotancold (3,35: o
       ícone do vizinho dele) empatavam; o Hotancold tinha morrido 39 s antes: foi o Atom. Se só
       a tela de um morto aponta para o dono, não dá para saber. Se sobram duas telas (de
       jogadores diferentes) apontando, também não: uma delas mostra o ícone do vizinho, e qual
       tem um quadro a mais não diz quem plantou.
    2. Nenhuma tela com o quadradinho no ícone do dono:
       - por eliminação: as outras 4 telas do time com o quadradinho no ícone de outro jogador
         (sumindo no plant) e uma só sem nenhum: plantou o dono dessa, se estava vivo. No JJ 12/11
         Border round 3 a tela do Hotancold só mostrou o retângulo depois das outras (o
         quadradinho dela foi procurado no lugar do relógio da escolha de operador) e as do GMZ,
         Kason, Atom e Spiritz tinham o quadradinho do 2º ao 4º ícone;
       - um só jogador vivo na hora do plant: foi ele, se a tela dele não mostra o quadradinho
         no ícone de outro (M80 6/15 Consulate round 8: só o Kason).
       Se as duas dão nomes diferentes, None."""
    dead_tiles = {tile for tile, who in owners.items() if who in gone}
    pointing = _pointing(rec, frozenset(), own)
    found = [(hits, tile) for hits, tile in pointing if tile not in dead_tiles]
    if found:
        if len({owners.get(tile) for _, tile in found}) > 1:
            return None
        return owners.get(found[0][1])
    if pointing:
        return None
    views = {int(t): (_tile_view(rec, seen), seen) for t, seen in rec["telas"].items() if int(t) in owners}
    blank = [t for t, ((_, _, badge, _, n), _) in views.items() if not badge and n >= BLANK_MIN_FRAMES]
    elsewhere = [t for t, ((_, _, _, other, _), seen) in views.items()
                 if other >= CARRIER_MIN_FRAMES and not _stays(rec, seen)]
    by_tiles = None
    if (len(views) == TEAM_SIZE and len({owners[t] for t in views}) == TEAM_SIZE and len(blank) == 1
            and len(elsewhere) == TEAM_SIZE - 1 and owners[blank[0]] not in gone):
        by_tiles = owners[blank[0]]
    alive = [w for w in names if w not in gone]
    last = alive[0] if len(alive) == 1 and len(names) == TEAM_SIZE else None
    if last is not None and any(owners[t] == last for t in elsewhere):
        last = None                 # a tela dele mostra o quadradinho no ícone de outro
    if by_tiles and last and by_tiles != last:
        return None
    return by_tiles or last


def carried(rec: dict) -> bool:
    """Alguma tela mostra o quadradinho de quem carrega o desativador antes do plant (o nosso
    time está atacando)."""
    return any(sum(any(OWNER_DX[0] <= dx <= CARRIER_DX_MAX for dx in dxs) for tf, dxs in seen["quadros"]
                   if tf < rec["t"]) >= CARRIER_MIN_FRAMES for seen in rec["telas"].values())


def ours(rec: dict) -> bool:
    """O plant foi nosso: alguma tela nossa mostra o quadradinho antes dele, e depois dele quase
    nenhuma (ninguém carrega mais o desativador). Um vermelho no lugar do tempo no meio de um
    ataque nosso, sem plant, deixa o quadradinho onde estava: não conta. O "depois" é contado só
    nas telas que mostraram o quadradinho antes (nas outras não há o que sumir): no M80 6/15
    Consulate round 2 (WON com "DEFUSER DISABLED", lido "UEPUSER CISAELED": plant deles), só a
    tela do Kason tinha uns amarelos soltos, antes e depois do plant, e as 4 telas sem nenhum
    diluíam o "depois"."""
    def carrier(dxs: list[float]) -> bool:
        return any(OWNER_DX[0] <= dx <= CARRIER_DX_MAX for dx in dxs)

    before, after = [], []
    for seen in rec["telas"].values():
        n = sum(carrier(dxs) for tf, dxs in seen["quadros"] if tf < rec["t"])
        before.append(n)
        if n:
            after += [carrier(dxs) for tf, dxs in seen["quadros"] if tf >= rec["t"] + AFTER_GAP_S]
    return max(before, default=0) >= CARRIER_MIN_FRAMES and sum(after) <= AFTER_MAX_SHARE * len(after)


def slot_series(slots: list | None) -> dict[int, tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """Tela -> (tempos, brilhos, placar achado no quadro) do ícone do dono
    (``ObjectiveTracker.slots``), em ordem."""
    by: dict[int, list[tuple[float, float, bool]]] = {}
    for t, tile, v, found in slots or []:
        by.setdefault(int(tile), []).append((float(t), float(v), bool(found)))
    out = {}
    for tile, pts in by.items():
        pts.sort()
        out[tile] = tuple(np.array([p[i] for p in pts]) for i in range(3))
    return out


def dropped_at(ts: np.ndarray, vs: np.ndarray, t: float, end: float) -> bool:
    """O ícone do dono da tela escureceu na hora ``t`` (claro antes, escuro depois, até ``end``)."""
    before = vs[(ts >= t - DEATH_BEFORE[0]) & (ts <= t - DEATH_BEFORE[1])]
    after = vs[(ts >= t + DEATH_AFTER[0]) & (ts <= min(end, t + DEATH_AFTER[1]))]
    if len(before) < DEATH_MIN_FRAMES or len(after) < DEATH_MIN_FRAMES:
        return False
    a, b = float(np.median(before)), float(np.median(after))
    if b > DEATH_DROP * a:
        return False
    mid = (a + b) / 2
    return bool(np.mean(before > mid) >= DEATH_SHARE and np.mean(after < mid) >= DEATH_SHARE)


def alive_at(ts: np.ndarray, vs: np.ndarray, found: np.ndarray, lo: float, t: float) -> bool | None:
    """O dono da tela estava vivo no instante ``t``: o ícone nos ``ALIVE_LOOK_S`` antes, perto do
    mais claro dele desde ``lo`` (o começo da janela do round, com todos vivos na preparação).
    Só os quadros com o placar achado (sem ele, a barra não está na tela: o que se mede é o
    fundo). None se a tela não tem quadros ali."""
    ref = vs[(ts >= lo) & (ts <= t) & found]
    now = vs[(ts >= t - ALIVE_LOOK_S) & (ts <= t) & found]
    if len(ref) < 2 * DEATH_MIN_FRAMES or len(now) < DEATH_MIN_FRAMES:
        return None
    return float(np.median(now)) > DEATH_DROP * float(np.percentile(ref, ALIVE_REF_Q))


def owners_by_death(windows, series: dict[int, tuple[np.ndarray, ...]]) -> dict[int, str]:
    """Tela -> jogador: a tela cujo ícone do dono escurece na hora da morte dele no kill feed
    (só uma tela; ``OWNER_MIN_VOTES`` mortes casadas e pelo menos o dobro das de outro jogador).
    Uma morte casada só basta para o último jogador sem tela, numa tela sem voto para outro.
    O mesmo jogador fica em duas telas só se elas não aparecem juntas (a grade mudou no meio)."""
    votes: dict[int, dict[str, int]] = {}
    for ev, _, _ in windows:
        rk = getattr(ev, "kills", None)
        if rk is None:
            continue
        for fe in rk.events:
            if fe.kind != "morte":
                continue
            hit = [tile for tile, (ts, vs, _) in series.items() if dropped_at(ts, vs, fe.t, ev.t_start)]
            if len(hit) == 1:
                count = votes.setdefault(hit[0], {})
                count[fe.who] = count.get(fe.who, 0) + 1

    def together(a: int, b: int) -> bool:
        ta, tb = series[a][0], series[b][0]
        return min(ta[-1], tb[-1]) > max(ta[0], tb[0])

    owners: dict[int, str] = {}

    def give(tile: int, who: str) -> None:
        if not any(w == who and together(o, tile) for o, w in owners.items()):
            owners[tile] = who

    ranked = {tile: sorted(count.items(), key=lambda kv: -kv[1]) for tile, count in votes.items()}
    for tile, r in sorted(ranked.items(), key=lambda kv: -kv[1][0][1]):
        if r[0][1] >= OWNER_MIN_VOTES and (len(r) == 1 or r[0][1] >= 2 * r[1][1]):
            give(tile, r[0][0])
    for tile, r in ranked.items():
        if tile in owners or len(r) > 1:
            continue
        mates = [o for o in owners if together(o, tile)]
        left = {w for w, _ in r} - {owners[o] for o in mates}
        if len(mates) == TEAM_SIZE - 1 and left == {r[0][0]}:
            give(tile, r[0][0])
    return owners


def defuser(alive: list[str], devices: list | None, owners: dict[int, str], lo: float, hi: float,
            dead_tiles: set[int] | frozenset = frozenset()) -> str | None:
    """Quem desativou, entre os vivos: o único vivo, ou o dono da tela que mostrou o aparelho em
    mais quadros (pelo menos ``DEVICE_MIN_FRAMES``) nos ``DEVICE_LOOK_S`` antes do fim do round;
    se nenhuma tela de vivo mostrou o aparelho forte, o jogador que os mortos assistem
    (``_watched_defuser``).
    Não contam as telas de ``dead_tiles`` (dono morto, assistindo outro) nem as de dono morto no
    kill feed; a tela sem dono conhecido conta, e se for a de mais quadros não dá para saber
    (senão quem só assiste levaria o desarme). None se não deu para saber (empate, tela do
    jogador não conhecida, leitura antiga)."""
    if len(alive) == 1:
        return alive[0]
    if not devices or len(alive) < 2:
        return None
    start = max(lo, hi - DEVICE_LOOK_S)
    frames: dict[int, set] = {}
    for t, tile, score in devices:
        tile = int(tile)
        who = owners.get(tile)
        if start <= t <= hi and score >= DEVICE_MIN and tile not in dead_tiles and (who is None or who in alive):
            frames.setdefault(tile, set()).add(t)
    ranked = sorted(((len(ts), tile) for tile, ts in frames.items()), reverse=True)
    if ranked and ranked[0][0] >= DEVICE_MIN_FRAMES:
        if len(ranked) > 1 and ranked[1][0] == ranked[0][0]:
            return None
        return owners.get(ranked[0][1])
    return _watched_defuser(alive, devices, owners, start, hi, dead_tiles)


def _watched_defuser(alive: list[str], devices: list, owners: dict[int, str], start: float, hi: float,
                     dead_tiles: set[int] | frozenset) -> str | None:
    """Quem desativou, quando nenhuma tela de jogador vivo mostra o aparelho forte: quem já morreu
    assiste quem desativa, e a tela dele mostra o aparelho forte (``DEVICE_MIN``) nos mesmos
    segundos em que a tela do próprio jogador o mostra mais fraco (de ``DEVICE_KEEP`` para cima).
    No SSG 6/16 Labs round 6 (2 vivos: Spiritz e GMZ) a tela do Spiritz ficou em 0,55 a 0,63 nos 12
    quadros do fim, as do Hotancold e do Kason (mortos) passaram de 0,65 e a do GMZ não mostrou
    nada: foi o Spiritz (o analista conferiu). Só vale com a tela de todos os vivos conhecida, com
    um só deles com o aparelho ali (``WATCHED_MIN_FRAMES`` quadros) e nenhuma tela sem dono com
    ele; senão None. Só contam os ``WATCHED_LOOK_S`` antes do fim do round (os quadros fortes e os
    fracos): o que vem antes é tentativa largada, de quem pode nem ter sido quem desativou."""
    def watching(tile: int) -> bool:
        return tile in dead_tiles or (tile in owners and owners[tile] not in alive)

    start = max(start, hi - WATCHED_LOOK_S)
    strong = sorted({t for t, tile, score in devices
                     if start <= t <= hi and score >= DEVICE_MIN and watching(int(tile))})
    if len(strong) < DEVICE_MIN_FRAMES:
        return None
    seen: dict[int, set] = {}
    for t, tile, _ in devices:
        tile = int(tile)
        if start <= t <= hi and not watching(tile) and any(abs(t - s) <= WATCHED_NEAR_S + 1e-6 for s in strong):
            seen.setdefault(tile, set()).add(t)
    count: dict[str | None, int] = {}
    for tile, ts in seen.items():
        who = owners.get(tile)
        count[who] = count.get(who, 0) + len(ts)
    tiles_of = {who for tile, who in owners.items() if tile not in dead_tiles}
    if count.get(None, 0) >= DEVICE_MIN_FRAMES or any(w not in tiles_of for w in alive):
        return None
    shown = [w for w in alive if count.get(w, 0) >= DEVICE_MIN_FRAMES]
    if len(shown) != 1 or count[shown[0]] < WATCHED_MIN_FRAMES:
        return None
    return shown[0]


def device_seen(devices: list | None, lo: float, hi: float) -> bool:
    """O aparelho de desativar apareceu em alguma tela (``DEVICE_MIN_FRAMES`` quadros dela) entre
    ``lo`` e ``hi``?"""
    frames: dict[int, set] = {}
    for t, tile, score in devices or []:
        if lo <= t <= hi and score >= DEVICE_MIN:
            frames.setdefault(int(tile), set()).add(t)
    return any(len(ts) >= DEVICE_MIN_FRAMES for ts in frames.values())


def decide(maps, records: list[dict], owners: dict[int, str], names: tuple[str, ...],
           devices: list | None = None, slots: list | None = None) -> dict[int, str]:
    """Põe ``ev.kills.objective`` = (jogador ou None, PLANT/DEFUSE) nos rounds com os kills lidos:
    o plant nosso (jogador None se não deu para saber quem) ou a desativação nossa; () se nenhum.
    ``devices``: os quadros com o aparelho de desativar (``ObjectiveTracker.devices``; None nas
    leituras de antes da 0.17.1). ``slots``: o brilho do ícone do dono de cada tela
    (``ObjectiveTracker.slots``, da 0.17.1): dá o dono de cada tela pelas mortes
    (``owners_by_death``, no lugar de ``owners``) e quem já morreu sem a morte lida no feed.
    Devolve o dono de cada tela usado.

    O plant do round é o primeiro plant nosso (``ours``) da janela depois da escolha de operador e
    da preparação (os mesmos segundos sem kills do kill feed, ``killfeed._windows``): nas lives da
    grade, o relógio fica vermelho no último segundo da fase de bans e da escolha de operador
    (uns 25 e 45 s depois do fim do round anterior; no JJ 12/11 a foto da escolha do round 4 de
    Border mostra o "0:01" vermelho nas 5 telas), fraco (4 a 17 (tela, quadro)) e sem o
    quadradinho sumir; e no meio da ação também aparecem vermelhos fracos. Pegar o primeiro da
    janela escondia o plant de verdade (no SSG 6/16, os 5 plants nossos; no JJ 12/11, os 5).

    Desativação nossa: "DEFUSER DISABLED" no banner de um round ganho; ou, com o motivo não lido,
    um round ganho depois do plant deles (o retângulo em todas as telas, sem quadradinho nosso,
    ``DEFUSE_S`` antes do fim) com o aparelho de desativar em alguma tela: depois do plant a
    defesa só ganha desativando (SSG 6/16 Labs round 6; nos trechos CAG 28/06 round 5 e M80 23/06
    round 3, conferidos, o motivo também não foi lido)."""
    from .killfeed import _windows

    full = _windows(maps)
    windows = [(ev, lo, hi) for ev, lo, hi, _ in full]
    series = slot_series(slots)
    if series:
        found = owners_by_death(windows, series)
        owners = {**{t: w for t, w in owners.items() if t not in found and w not in found.values()}, **found}
    own = owner_positions(records)
    for ev, lo, hi, quiet in full:
        rk = getattr(ev, "kills", None)
        if rk is None:
            continue
        rk.objective = ()
        # o ícone do round na linha do tempo do placar (``cause.our_objective``) manda no que
        # aconteceu; a barra de cima diz quem foi
        # (o motivo lido no banner do próprio round vale mais que o ícone: ``banner_objective``)
        icon = None if banner_objective(ev) else our_objective(ev.result, *for_decision(ev))
        if icon == NOTHING_OURS:
            continue
        reason = (getattr(ev, "reason_text", "") or "").upper()
        action = [r for r in records if lo + quiet <= r["t"] < hi]
        rec = next((r for r in action if ours(r)), None)
        if icon == OUR_PLANT and rec is None:
            # o plant é nosso e nenhum registro mostrou o quadradinho sumindo: o mais forte da ação
            rec = max((r for r in action if r["apoio"] >= PLANT_MIN_SUPPORT), key=lambda r: r["apoio"],
                      default=None)
        defused = ev.result == "W" and bool(DEFUSED_RE.search(reason)) and "FAIL" not in reason
        if not defused and ev.result == "W" and rec is None and not re.sub(r"[^A-Z]", "", reason):
            theirs = next((r for r in action if r["apoio"] >= PLANT_MIN_SUPPORT and not carried(r)
                           and r["t"] <= ev.t_start - DEFUSE_S), None)
            defused = theirs is not None and device_seen(devices, theirs["t"], hi)
        if icon is not None:
            defused = icon == OUR_DEFUSE
        if defused:
            # telas com o dono morto no fim do round (pelo ícone): as de quem só assiste
            dead_tiles = {tile for tile, (ts, vs, found) in series.items()
                          if alive_at(ts, vs, found, lo, ev.t_start) is False
                          or any(fe.kind == "morte" and dropped_at(ts, vs, fe.t, ev.t_start) for fe in rk.events)}
            dead = set(rk.died) | {owners[t] for t in dead_tiles if t in owners}
            alive = [w for w in names if w not in dead]
            rk.objective = (defuser(alive, devices, owners, lo, hi, dead_tiles), DEFUSE)
            continue
        if rec is not None:
            gone = {fe.who for fe in rk.events if fe.kind == "morte" and fe.t <= rec["t"] - DEAD_BEFORE_S}
            rk.objective = (planter(rec, owners, gone, names, own), PLANT)
        elif icon == OUR_PLANT:
            rk.objective = (None, PLANT)
        elif ev.result == "L" and PLANTED_RE.search(reason) and "FAIL" in reason:
            rk.objective = (None, PLANT)
        elif ev.result == "W" and any(bomb_disarmed(d.reading.reason_text) for d in getattr(ev, "readings", ())):
            # (cada leitura: no Shopify 6/4 Bank round 12 o motivo mais lido saiu "SCMDEAWE", empatado
            # com o "BOMBDISARMED" de outra tela)
            rk.objective = (None, PLANT)
    return owners


def banner_objective(ev) -> str | None:
    """O que o motivo lido no banner do próprio round diz do objetivo: "desativação nossa"
    (ganho com "DEFUSER DISABLED"), "plant nosso" (perdido com "FAILED TO PROTECT THE DEFUSER", ou
    ganho com "BOMB DISARMED"), ou None (motivo não lido, ou eliminação/tempo, que não dizem se
    houve plant). É o texto do round, lido no banner dele: vale mais que o ícone do placar (uma
    célula de uns 15x10 px) quando os dois discordam."""
    reason = (getattr(ev, "reason_text", "") or "").upper()
    result = getattr(ev, "result", None)
    if result == "W" and DEFUSED_RE.search(reason) and "FAIL" not in reason:
        return OUR_DEFUSE
    if result == "L" and PLANTED_RE.search(reason) and "FAIL" in reason:
        return OUR_PLANT
    if result == "W" and any(bomb_disarmed(d.reading.reason_text) for d in getattr(ev, "readings", ())):
        return OUR_PLANT
    return None


def bomb_disarmed(reason: str) -> bool:
    """O motivo é "BOMB DISARMED" (o nosso desativador terminou)?"""
    from difflib import SequenceMatcher

    s = re.sub(r"[^A-Z]", "", (reason or "").upper())
    if len(s) < 8 or "FAIL" in s or DEFUSED_RE.search(s) or PLANTED_RE.search(s):
        return False
    return SequenceMatcher(None, s, DISARMED).ratio() >= DISARMED_MIN
