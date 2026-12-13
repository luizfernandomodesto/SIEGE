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
3. Quem desativou (``decide``): o round termina com "DEFUSER DISABLED" (vitória nossa) e
   vai para o único jogador nosso vivo (pelo kill feed). Nos dois trechos de desativação
   os outros 4 estavam mortos, assistindo a tela dele. Com 2+ vivos fica sem dono.

O que foi visto vai para ``leituras.json.gz`` (``"kills"`` -> ``"objetivo"``): para cada
plant, as posições dos quadradinhos em cada tela, 3 s antes e 3 s depois. ``decide``
refaz a conta só com isso.
"""

from __future__ import annotations

import re
from collections import deque

import cv2
import numpy as np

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
DEFUSED_RE = re.compile(r"DEFUS")   # "DEFUSER DISABLED" (lido também "DEFUSER DISARLED", "DEFUSESSANEE")
PLANTED_RE = re.compile(r"PROTECT")  # "FAILED TO PROTECT THE DEFUSER": plantamos e eles desativaram
PLANT, DEFUSE = "plant", "defuse"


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


class ObjectiveTracker:
    """Acompanha a barra de cima de cada tela, quadro a quadro (``tile`` para cada tela,
    ``end_frame`` no fim do quadro), e grava cada plant em ``records``."""

    def __init__(self):
        self.records: list[dict] = []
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
        else:                    # retângulo vermelho de um quadro só: não era o plant
            self.last_box = None

    def end_segment(self) -> None:
        self._close()
        self.buffers.clear()
        self.boxes = {}
        self.last_box = None


def planter_tile(rec: dict) -> int | None:
    """A tela de quem plantou: o quadradinho no ícone do dono dela antes do plant (na maioria
    dos quadros com quadradinho) e não depois. None se nenhuma tela (ou mais de uma) tem."""
    found = []
    for tile, seen in rec["telas"].items():
        before = [dxs for tf, dxs in seen["quadros"] if tf < rec["t"] and dxs]
        after = [dxs for tf, dxs in seen["quadros"] if tf >= rec["t"] + AFTER_GAP_S]
        hits = sum(owner_badge(dxs) for dxs in before)
        if hits and 2 * hits >= len(before) and not any(owner_badge(dxs) for dxs in after):
            found.append((hits, int(tile)))
    found.sort(reverse=True)
    if not found or (len(found) > 1 and found[0][0] == found[1][0]):
        return None
    return found[0][1]


def ours(rec: dict) -> bool:
    """O plant foi nosso: alguma tela nossa mostra o quadradinho antes dele, e depois dele quase
    nenhuma (ninguém carrega mais o desativador). Um vermelho no lugar do tempo no meio de um
    ataque nosso, sem plant, deixa o quadradinho onde estava: não conta."""
    def carrier(dxs: list[float]) -> bool:
        return any(OWNER_DX[0] <= dx <= CARRIER_DX_MAX for dx in dxs)

    before = [sum(carrier(dxs) for tf, dxs in seen["quadros"] if tf < rec["t"]) for seen in rec["telas"].values()]
    after = [carrier(dxs) for seen in rec["telas"].values() for tf, dxs in seen["quadros"]
             if tf >= rec["t"] + AFTER_GAP_S]
    return max(before, default=0) >= CARRIER_MIN_FRAMES and sum(after) <= AFTER_MAX_SHARE * len(after)


def decide(maps, records: list[dict], owners: dict[int, str], names: tuple[str, ...]) -> None:
    """Põe ``ev.kills.objective`` = (jogador ou None, PLANT/DEFUSE) nos rounds com os kills lidos:
    o plant nosso (jogador None se não deu para saber quem) ou a desativação nossa; () se nenhum."""
    from .killfeed import round_windows

    for ev, lo, hi in round_windows(maps):
        rk = getattr(ev, "kills", None)
        if rk is None:
            continue
        rk.objective = ()
        reason = (getattr(ev, "reason_text", "") or "").upper()
        if ev.result == "W" and DEFUSED_RE.search(reason) and "FAIL" not in reason:
            alive = [w for w in names if w not in rk.died]
            rk.objective = (alive[0] if len(alive) == 1 else None, DEFUSE)
            continue
        rec = next((r for r in records if lo <= r["t"] < hi), None)
        if rec is not None and ours(rec):
            tile = planter_tile(rec)
            rk.objective = (owners.get(tile) if tile is not None else None, PLANT)
        elif ev.result == "L" and PLANTED_RE.search(reason) and "FAIL" in reason:
            rk.objective = (None, PLANT)
