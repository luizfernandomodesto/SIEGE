"""Aviso de plant na tela de quem planta: "(F) DEFUSE" com o ícone do desativador.

Nas lives em grade do Discord, a tela de quem plantou quase nunca mostra o quadradinho no ícone
do dono na barra de cima (``objective.planter``). Mas a tela de quem está plantando mostra, no
meio-baixo (x ~0,43-0,50 e y ~0,67 da tela), o aviso de interação: o ícone amarelo do
desativador (uma caixinha de ~8x6 px numa tela de 626) com **4 setinhas azuis** nos cantos e,
embaixo, a tecla "(F)" com um anel que vai enchendo e o texto "DEFUSE". Ele aparece uns 6 a 7 s
antes do plant e vai até o plant, também com a tela toda cinza de fumaça. Visto nos trechos 5F
6/3 Lair round 12, DZ 6/8 Border round 10 (fumaça) e vs CAG 6/28 Lair round 9, todos plantados
pelo Hotancold.

Quem só carrega o desativador vê no mesmo lugar o ícone amarelo **sem** as setinhas (ou com uns
poucos pixels azuis) e "(X) DROP"; quem já morreu e assiste quem planta vê a maleta aberta mas não
o aviso. Por isso o que conta é o azul das setinhas em volta da caixinha amarela, nos 4 cantos.

``score`` mede uma tela; ``ObjectiveTracker`` (``objective.py``) grava os quadros com o aviso e
``objective.prompt_planter`` diz de quem é a tela.
"""

from __future__ import annotations

import cv2
import numpy as np

# As medidas são de uma tela de REF_W de largura (a da grade de 5 telas numa live 1080p); a região
# de outras telas é levada para essa escala antes de medir
REF_W = 626
SCALE_TOL = 0.1                 # até 10% de diferença, mede sem redimensionar
REGION = (0.30, 0.70, 0.50, 0.85)   # onde procurar (frações x0, x1, y0, y1 da tela)
CENTER_X = (0.36, 0.62)         # centro da caixinha amarela (fração da tela): 0,44-0,51 nos trechos
CENTER_Y = (0.55, 0.80)         # ... 0,68 nas telas da grade; 0,60 numa live de uma tela só (DZ 12/10)
# Caixinha amarela (o ícone do desativador): em px da tela de REF_W
YELLOW_H, YELLOW_MIN_S, YELLOW_MIN_V = (18, 34), 130, 170
BOX_AREA = (20, 200)
BOX_W, BOX_H = (6, 22), (4, 16)
BOX_FILL = 0.6                  # amarelos / retângulo da caixinha (0,73-1,0 nos trechos)
# Setinhas azuis: no quadro de RING px em volta da caixinha
BLUE_H, BLUE_MIN_S, BLUE_MIN_V = (95, 125), 90, 90
RING = 5
# Tecla e texto brancos na faixa logo abaixo da caixinha (de TEXT_DX antes a TEXT_DX depois)
WHITE_MAX_S, WHITE_MIN_V = 60, 200
TEXT_H = 15
TEXT_DX = (25, 45)
TEXT_MIN = 40                   # px brancos na faixa: 74-150 com o aviso (também na fumaça)
# Nota = px azuis no quadro em volta da caixinha. Nos 3 trechos: com o aviso "(F) DEFUSE",
# 11 a 46 (no começo do anel, 4 a 12); com "(X) DROP" ou outra coisa amarela, 0 a 8
KEEP = 10                       # gravado a partir disso (para refazer a conta depois)
MIN = 15                        # vale como aviso a partir disso ...
MIN_CORNERS = 3                 # ... com azul em 3 dos 4 cantos (as 4 setinhas)


def _masks(hsv: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    yellow = (h >= YELLOW_H[0]) & (h <= YELLOW_H[1]) & (s >= YELLOW_MIN_S) & (v >= YELLOW_MIN_V)
    blue = (h >= BLUE_H[0]) & (h <= BLUE_H[1]) & (s >= BLUE_MIN_S) & (v >= BLUE_MIN_V)
    white = (s <= WHITE_MAX_S) & (v >= WHITE_MIN_V)
    return yellow, blue, white


def region(tile: np.ndarray) -> tuple[np.ndarray, float]:
    """A região de busca da tela, na escala de ``REF_W``, e o fator de escala usado."""
    th, tw = tile.shape[:2]
    reg = tile[int(REGION[2] * th):int(REGION[3] * th), int(REGION[0] * tw):int(REGION[1] * tw)]
    f = REF_W / max(1, tw)
    if abs(f - 1.0) > SCALE_TOL and reg.size:
        reg = cv2.resize(reg, None, fx=f, fy=f, interpolation=cv2.INTER_AREA if f < 1 else cv2.INTER_LINEAR)
    else:
        f = 1.0
    return reg, f


def score(tile: np.ndarray) -> tuple[int, int, float, float] | None:
    """O aviso "(F) DEFUSE" mais forte na tela: (nota, cantos com azul, x, y do centro da caixinha
    em frações da tela). None se nenhuma caixinha amarela do tamanho certo tem a tecla e o texto
    embaixo. A nota são os px azuis em volta da caixinha (as setinhas); vale como aviso com
    ``MIN`` ou mais e azul em ``MIN_CORNERS`` cantos (``is_prompt``)."""
    th, tw = tile.shape[:2]
    if th < 8 or tw < 16:
        return None
    reg, f = region(tile)
    if reg.shape[0] < 8 or reg.shape[1] < 16:
        return None
    hsv = cv2.cvtColor(reg, cv2.COLOR_BGR2HSV)
    yellow, blue, white = _masks(hsv)
    if not yellow.any():
        return None
    n, _, st, _ = cv2.connectedComponentsWithStats(yellow.astype(np.uint8))
    rh, rw = reg.shape[:2]
    ox, oy = REGION[0] * tw * f, REGION[2] * th * f       # canto da região na tela (escala REF_W)
    best = None
    for i in range(1, n):
        x, y, w, h, area = (int(q) for q in st[i])
        if not (BOX_AREA[0] <= area <= BOX_AREA[1] and BOX_W[0] <= w <= BOX_W[1] and BOX_H[0] <= h <= BOX_H[1]
                and area >= BOX_FILL * w * h):
            continue
        cx, cy = (ox + x + w / 2) / (tw * f), (oy + y + h / 2) / (th * f)
        if not (CENTER_X[0] <= cx <= CENTER_X[1] and CENTER_Y[0] <= cy <= CENTER_Y[1]):
            continue
        band = white[y + h + 1:min(rh, y + h + 1 + TEXT_H), max(0, x - TEXT_DX[0]):min(rw, x + w + TEXT_DX[1])]
        text = int(band.sum())
        if text < TEXT_MIN:
            continue
        y0, x0 = max(0, y - RING), max(0, x - RING)
        ring = blue[y0:y + h + RING, x0:x + w + RING]
        ys, xs = np.nonzero(ring)
        mx, my = x + w / 2 - x0, y + h / 2 - y0
        corners = len(set(zip((xs > mx).tolist(), (ys > my).tolist())))
        got = (int(ring.sum()), corners, round(cx, 3), round(cy, 3))
        if best is None or got[:2] > best[:2]:
            best = got
    return best


def is_prompt(nota: float, corners: int) -> bool:
    """A nota e os cantos de ``score`` dizem que é o aviso "(F) DEFUSE"?"""
    return nota >= MIN and corners >= MIN_CORNERS
