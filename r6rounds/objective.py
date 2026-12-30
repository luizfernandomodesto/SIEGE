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
   até o plant e some com ele. Na defesa nenhuma tela nossa tem o quadradinho. A tela em que
   os números do placar põem o quadradinho no ícone de outro não dá o nome do dono dela
   (``away_tiles``, da 0.17.53).
3. Plant nosso sem a tela de quem plantou: o round termina com "FAILED TO PROTECT THE DEFUSER"
   (derrota: eles desativaram) ou "BOMB DISARMED" (vitória: o desativador terminou).
4. Quem desativou (``decide``): o round termina com "DEFUSER DISABLED" (vitória nossa). Com
   um só jogador nosso vivo (pelo kill feed), é ele (C9 29/06 e M80 23/06: os outros 4
   mortos, assistindo a tela dele). Com 2+ vivos, é o vivo cuja tela mostra o aparelho de
   desativar na mão (``device_score``: o rádio com a tela de linhas que vão se preenchendo,
   no meio da tela, sempre no mesmo lugar e tamanho). No CAG 28/06 round 5 o Atom
   desativou com o Kason vivo dando cobertura. A tela de quem assiste quem desativa também
   mostra o aparelho: por isso só contam as telas dos vivos.
5. Quem plantou, quando a barra de cima não diz (``prompt_planter``): a tela de quem está
   plantando mostra no meio-baixo o aviso "(F) DEFUSE" com o ícone do desativador cercado de 4
   setinhas azuis (``plantprompt``), uns 6 a 7 s antes do plant (5F 6/3 Lair round 12, DZ 6/8
   Border round 10 e vs CAG 6/28 Lair round 9: o Hotancold). Só preenche o "?" do plant nosso,
   e nunca com quem já tinha morrido no kill feed até o plant.
6. Plant junto com o fim do round (``end_prompt_planter``): o ícone do round diz plant nosso, mas
   o retângulo vermelho não chegou a aparecer (WC 6/14 Consulate round 9: o Spiritz plantou
   praticamente na hora da última kill nossa, e o banner veio no mesmo segundo). Quem plantou é
   quem tinha o aviso "(F) DEFUSE" na tela até o fim do round (``END_PROMPT_GAP_S``), só no round
   ganho, só uma tela com o aviso e nunca quem morreu no round.
7. O plant nosso que ainda ficou "?" (``name_planters``, da 0.17.53): o quadradinho no ícone do mesmo jogador
   em 2 telas ou mais (qual ícone é de quem, pela ordem dos ícones do mapa), ou o aviso "(F) DEFUSE" fraco numa
   tela só. Duas pistas que discordam: continua "?". As duas juntas, com o aviso forte, trocam o nome que saiu da
   barra de cima.

O que foi visto vai para ``leituras.json.gz`` (``"kills"``): em ``"objetivo"``, para cada
plant, as posições dos quadradinhos em cada tela, 3 s antes e 3 s depois; em ``"desarme"``,
os quadros (tempo, tela, nota) com o aparelho na tela; em ``"dono"`` (da 0.17.1), o brilho do
ícone do dono de cada tela (tempo, tela, brilho, placar achado); em ``"plant_aviso"`` (da 0.17.15),
os quadros com o aviso "(F) DEFUSE" do plant (tempo, tela, nota, cantos com azul, x, y do ícone em
frações da tela; só os com nota ``plantprompt.KEEP`` ou mais; "aviso" já é o texto do jogador quase
sem kills). ``decide`` refaz a conta só com isso.
"""

from __future__ import annotations

import re
from collections import Counter, deque
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from . import plantprompt
from .banner import channel_max
from .cause import NOTHING_OURS, OUR_DEFUSE, OUR_PLANT, for_decision, our_objective
from .icones import OWNER_SLOT, badge_slot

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
# longe (3.68-3.85). Placar de 2 dígitos empurra ~0.5. No fim da faixa cabe também o ícone do vizinho
# (na tela do Atom: 3.2 no WC 22/5 Labs round 6, 3.35 no 5F 26/8 Villa round 9). Os dois se misturam
# (o do dono foi até 3.26, WC 14/6 Labs round 9: o Spiritz) e a distância sozinha não separa: cortar a
# faixa em 3.30 não perde nenhum nome do treino, mas deixa dentro os vizinhos de 3.2 a 3.29, e em 3.25
# já perde o do WC 14/6. Quem separa são os números do placar da tela (``away_tiles``); sem eles, só as
# duas pistas juntas (``name_planter``) trocam o nome.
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
# - telas de dois vivos apontando para o ícone do dono (``_closest``): vale a do quadradinho mais
#   perto do tempo, se está mais que TIE_DX mais perto (nos 6 pares das lives de treino em grade,
#   a de quem plantou ficou de 0,21 a 0,62 mais perto, e as telas do vizinho ficaram a até 0,14
#   uma da outra: o meio do caminho)
TIE_DX = 0.175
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
# Motivo lido borrado (``other_reason``): o texto conta como outro motivo se parece com um destes em
# REASON_MIN ou mais, e mais do que com a nossa desativação. O que não parece nenhum ("UERUSER OISARL",
# Packer 8/19 Chalet round 6) é motivo não lido, como o banner sem texto
DEFUSED = "DEFUSERDISABLED"
OTHER_REASONS = ("ENEMIESELIMINATED", "PROTECTEDBOMBS", DISARMED, "YOURTEAMHASBEENELIMINATED",
                 "FAILEDTODISARMABOMB", "FAILEDTODISABLETHEDEFUSER", "FAILEDTOPROTECTTHEDEFUSER")
REASON_MIN = 0.5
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
# Na tela em que saíram da conta mortes de quem foi lido morrendo 2+ vezes no round, o dono precisa de
# OWNER_GAP votos a mais que o 2º (ou ser o único com votos): ali o kill feed está trocando nomes
OWNER_GAP = 2
TEAM_SIZE = 5
ALIVE_LOOK_S = 4.0                     # vivo num instante: o ícone nos 4 s antes dele...
ALIVE_REF_Q = 90                       # ... comparado com o mais claro dele no round (percentil)
# Quem plantou pelo aviso "(F) DEFUSE" na tela dele (``prompt_planter``): nos 3 trechos, o aviso
# vai de 6,5 s antes do retângulo vermelho até o plant (o retângulo aparece 0,5 a 1 s depois)
PROMPT_BEFORE_S = 9.0                  # quadros olhados antes do plant...
PROMPT_AFTER_S = 0.5                   # ... e depois (a tela de quem plantou pode estar atrasada)
PROMPT_MIN_FRAMES = 2                  # quadros com o aviso numa tela (nos trechos: 5, 9 e 15)
END_PROMPT_GAP_S = 2.0                 # plant junto com o fim do round: o aviso vai até perto do banner
# O plant nosso que ficou "?", e o nome dado que as duas pistas juntas desmentem (``name_planters``):
# - o aviso fraco: qualquer nota gravada (``plantprompt.KEEP``), nos WEAK_PROMPT_S antes do plant (plantar leva 7 s;
#   mais cedo que isso ele aparece também na tela de quem só passou pelo lugar: Scarz 5/27 Clubhouse round 3, 25 s)
WEAK_PROMPT_S = 12.0
WEAK_PROMPT_FRAMES = 3
# - o quadradinho num dos nossos 5 ícones (``badge_slots``): quadros antes do plant com ele no mesmo ícone, e telas
#   que têm que dar o mesmo nome
BADGE_MIN_FRAMES = 2
BADGE_MIN_TILES = 2
ICON_NOTE, ICON_GAP = 60, 3       # ``planter_by_icon``: a nota do personagem do ícone com o quadradinho (centésimos) e a folga para o 2º
# - quem morreu no kill feed até o retângulo vermelho não plantou (não só DEAD_BEFORE_S antes, como
#   na barra: o aviso de quem começou a plantar e morreu continua nos quadros de antes). Nos 57
#   plants do treino em que a barra deu o nome, quem plantou nunca morreu nos 3 s antes do
#   retângulo (o mais cedo, menos de 1 s depois)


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
    return float(channel_max(reg).mean())


class ObjectiveTracker:
    """Acompanha a barra de cima de cada tela, quadro a quadro (``tile`` para cada tela,
    ``end_frame`` no fim do quadro), e grava cada plant em ``records``, os quadros com o
    aparelho de desativar em ``devices`` ([tempo, tela, nota]), o brilho do ícone do dono de
    cada tela em ``slots`` ([tempo, tela, brilho, 1 se o placar foi achado no quadro]) e os quadros
    com o aviso "(F) DEFUSE" em ``prompts`` ([tempo, tela, nota, cantos, x, y], ``plantprompt``)."""

    def __init__(self):
        self.records: list[dict] = []
        self.devices: list[list] = []
        self.slots: list[list] = []
        self.prompts: list[list] = []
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
        prompt = plantprompt.score(tile)
        if prompt is not None and prompt[0] >= plantprompt.KEEP:
            self.prompts.append([round(float(t), 2), index, *prompt])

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
    morrido, ou os números do placar dizem que o ícone é de outro: ``away_tiles``) nem as com o
    quadradinho mais longe que o lugar do ícone do dono aprendido na live (``own``, de
    ``owner_positions``): ali é o ícone do vizinho."""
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
            names: tuple[str, ...] = (), own: dict[int, list[tuple[list, float]]] | None = None,
            doubtful: set[str] | frozenset = frozenset(), away: set[int] | frozenset = frozenset()) -> str | None:
    """Quem plantou (None se não deu para saber). ``gone``: quem já tinha morrido no kill feed
    na hora do plant (não plantou); ``names``: o time; ``own``: ``owner_positions`` da live;
    ``doubtful``: quem o kill feed leu morrendo 2 ou mais vezes no round (alguma dessas mortes é
    de outro, com o nome mal lido: na eliminação entre os vivos ele continua vivo); ``away``: as
    telas em que os números do placar põem o quadradinho no ícone de outro (``away_tiles``), que
    não apontam para o dono delas.

    1. O dono da tela com o quadradinho no ícone do dono (``_pointing``), fora as telas de quem já
       tinha morrido. No JJ 12/11 Labs round 12 a tela do Atom (2,95) e a do Hotancold (3,35: o
       ícone do vizinho dele) empatavam; o Hotancold tinha morrido 39 s antes: foi o Atom. Se só
       a tela de um morto aponta para o dono, não dá para saber. Se sobram duas telas (de
       jogadores diferentes) apontando, uma delas mostra o ícone do vizinho: vale a do
       quadradinho mais perto do tempo (``_closest``); qual tem um quadro a mais não diz quem
       plantou.
    2. Nenhuma tela com o quadradinho no ícone do dono:
       - por eliminação: as outras 4 telas do time com o quadradinho no ícone de outro jogador
         (sumindo no plant) e uma só sem nenhum: plantou o dono dessa, se estava vivo. No JJ 12/11
         Border round 3 a tela do Hotancold só mostrou o retângulo depois das outras (o
         quadradinho dela foi procurado no lugar do relógio da escolha de operador) e as do GMZ,
         Kason, Atom e Spiritz tinham o quadradinho do 2º ao 4º ícone;
       - um só jogador vivo na hora do plant: foi ele, se a tela dele não mostra o quadradinho
         no ícone de outro (M80 6/15 Consulate round 8: só o Kason).
       Se as duas dão nomes diferentes, None.
    3. Nenhuma das duas deu nome: por eliminação só entre os vivos (``_by_elimination``), com
       quem foi lido morrendo 2+ vezes contado como vivo (uma morte mal lida não pode tirar quem
       plantou dos vivos e dar o nome de um morto; nos 87 plants de treino, nenhum muda)."""
    dead_tiles = {tile for tile, who in owners.items() if who in gone}
    pointing = _pointing(rec, away, own)
    found = [(hits, tile) for hits, tile in pointing if tile not in dead_tiles]
    if found:
        if len({owners.get(tile) for _, tile in found}) > 1:
            return _closest(rec, found, owners)
        return owners.get(found[0][1])
    if pointing:
        return None
    views = {int(t): (_tile_view(rec, seen), seen) for t, seen in rec["telas"].items() if int(t) in owners}
    blank = [t for t, ((_, _, badge, _, n), _) in views.items() if not badge and n >= BLANK_MIN_FRAMES]
    elsewhere = [t for t, ((_, _, _, other, _), seen) in views.items()
                 if t in away or (other >= CARRIER_MIN_FRAMES and not _stays(rec, seen))]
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
    return by_tiles or last or _by_elimination(rec, owners, gone - set(doubtful), names, away)


def _closest(rec: dict, found: list[tuple[int, int]], owners: dict[int, str]) -> str | None:
    """Telas de jogadores diferentes (vivos) apontando para o ícone do dono: a do quadradinho mais
    perto do tempo, se está mais que ``TIE_DX`` mais perto que a seguinte (senão None). A outra
    mostra o ícone do vizinho do dono dela, que ainda cabe em ``OWNER_DX``. Nos 6 pares dos 87
    plants nossos das lives de treino em grade, a tela de quem plantou ficou de 2,61 a 3,00 e a
    outra de 3,21 a 3,35 (0,21 a 0,62 mais longe). No M80 6/21 Labs round 2 a do Spiritz, que
    plantou, ficou em 3,00 e a do Atom em 3,23 (com 6 quadros contra 4 do Spiritz: contar quadros
    erraria); no CAG 28/06 Border round 1, Hotancold 2,61 e Atom 3,23."""
    dxs = sorted((_tile_view(rec, rec["telas"][str(tile)])[1], tile) for _, tile in found)
    if round(dxs[1][0] - dxs[0][0], 6) <= TIE_DX:
        return None
    return owners.get(dxs[0][1])


def _vanishes(rec: dict, seen: dict) -> bool:
    """A tela mostra o quadradinho num ícone de outro jogador (mais longe que ``OWNER_DX``), no
    mesmo lugar em ``CARRIER_MIN_FRAMES`` quadros antes do plant, e ele some depois (fica em no
    máximo ``AFTER_MAX_SHARE`` dos quadros de depois, no mesmo lugar)? Medido em cada lugar (o
    ``_stays`` olha todos juntos)."""
    before = [dxs for tf, dxs in seen["quadros"] if tf < rec["t"]]
    after = [dxs for tf, dxs in seen["quadros"] if tf >= rec["t"] + AFTER_GAP_S]
    for d in sorted({d for dxs in before for d in dxs if OWNER_DX[1] < d <= BADGE_DX_MAX}):
        if sum(any(abs(x - d) <= 0.15 for x in dxs) for dxs in before) < CARRIER_MIN_FRAMES:
            continue
        if sum(any(abs(x - d) <= 0.15 for x in dxs) for dxs in after) <= AFTER_MAX_SHARE * len(after):
            return True
    return False


def _by_elimination(rec: dict, owners: dict[int, str], gone, names,
                    away: set[int] | frozenset = frozenset()) -> str | None:
    """Quem plantou por eliminação entre os vivos (fora ``gone``): todos menos um com a tela
    mostrando o quadradinho no ícone de outro jogador, sumindo no plant (``_vanishes``, ou ``away``); plantou o
    que sobra, se a tela dele não mostra quadradinho em outro ícone (em branco, ou com 1 quadro
    solto) e tem pelo menos ``BLANK_MIN_FRAMES`` quadros antes do plant. None se algum vivo tem
    uma tela com e outra sem, ou se sobram 2 ou mais.

    O que sobra pode não ter tela lida (a tela dele piscou, sumiu da grade ou não tem dono
    conhecido): os outros vivos foram tirados pela tela deles, então foi ele. No SSG 7/31 Bank
    round 7 (conferido pelo analista: o Hotancold) a tela do Hotancold piscava e não foi lida de 32 s
    antes do plant até o fim do round; vivos o GMZ e ele, e a tela do GMZ com o quadradinho no
    ícone de outro (3,8) sumindo no plant. Em todos os lotes conferidos, só esse round muda.

    Nos 87 plants nossos das lives de treino em grade, a tela de quem plantou nunca mostrou o
    quadradinho no ícone de outro sumindo no plant (0 de 76 telas com o dono conhecido); a dos
    vivos que não plantaram mostrou em 123 de 174. Em branco ela fica por outro motivo: a barra
    de cima aparece em duas geometrias, e na menor (o retângulo mais baixo e mais estreito, em
    parte dos rounds do Hotancold, do Kason e do Atom) o quadradinho quase nunca é achado (2 de
    59 telas). Então a regra das 5 telas (uma só em branco) quase nunca fecha, e a dos mortos
    não ajuda: a tela de quem já morreu assiste outro e mostra qualquer coisa (99 com o
    quadradinho em outro ícone, 33 em branco, 3 apontando para o dono), por isso não conta.
    Deu o nome certo, que saía "?", no C9 6/16 Border round 11 (Spiritz), WC 6/14 Kafe round 2
    (Hotancold), 5F 6/3 Bank rounds 8 (Kason) e 10 (Hotancold) e CAG 28/06 Lair rounds 7 (Kason)
    e 9 (Hotancold)."""
    if len(names) != TEAM_SIZE:
        return None
    tiles_of: dict[str, list[int]] = {}
    for tile, who in owners.items():
        tiles_of.setdefault(who, []).append(tile)
    alive = [w for w in names if w not in gone]
    left = []
    for who in alive:
        tiles = [t for t in tiles_of.get(who, []) if str(t) in rec["telas"]
                 and any(tf < rec["t"] for tf, _ in rec["telas"][str(t)]["quadros"])]
        seen = [rec["telas"][str(t)] for t in tiles]
        other = [t in away or (_vanishes(rec, s) and not _tile_view(rec, s)[0]) for t, s in zip(tiles, seen)]
        if seen and all(other):
            continue                # a tela dele mostra o quadradinho no ícone de outro
        if any(other):
            return None
        left.append((who, seen))
    if len(left) != 1:
        return None
    who, seen = left[0]
    if any(_tile_view(rec, s)[3] >= CARRIER_MIN_FRAMES for s in seen):
        return None                 # quadradinho em outro ícone que não some
    if seen and len(alive) > 1 and max(_tile_view(rec, s)[4] for s in seen) < BLANK_MIN_FRAMES:
        return None                 # tela dele com poucos quadros antes do plant
    return who


def _prompt_tile(t: float, prompts: list | None) -> tuple[int, list[float]] | None:
    """A única tela com o aviso "(F) DEFUSE" em ``PROMPT_MIN_FRAMES`` quadros ou mais, de
    ``PROMPT_BEFORE_S`` antes a ``PROMPT_AFTER_S`` depois da hora ``t`` (tela, quadros em ordem)."""
    frames: dict[int, set] = {}
    for tf, tile, nota, corners, *_ in prompts or []:
        if t - PROMPT_BEFORE_S <= tf <= t + PROMPT_AFTER_S and plantprompt.is_prompt(nota, corners):
            frames.setdefault(int(tile), set()).add(tf)
    tiles = [tile for tile, ts in frames.items() if len(ts) >= PROMPT_MIN_FRAMES]
    if len(tiles) != 1:
        return None
    return tiles[0], sorted(frames[tiles[0]])


def _prompt_owner(tile: int, owners: dict[int, str], gone, names: tuple[str, ...]) -> str | None:
    who = owners.get(tile)
    if who is None or (names and who not in names) or who in gone:
        return None
    return who


def prompt_planter(t: float, prompts: list | None, owners: dict[int, str], gone: set[str] | frozenset = frozenset(),
                   names: tuple[str, ...] = ()) -> str | None:
    """Quem plantou pelo aviso "(F) DEFUSE" (``plantprompt``) no plant da hora ``t``: o dono da
    única tela com o aviso em ``PROMPT_MIN_FRAMES`` quadros ou mais, de ``PROMPT_BEFORE_S`` antes
    a ``PROMPT_AFTER_S`` depois do plant. None se nenhuma ou mais de uma tela mostra o aviso, se
    o dono da tela não é conhecido (ou não é do time) ou se ele já tinha morrido (``gone``)."""
    found = _prompt_tile(t, prompts)
    return None if found is None else _prompt_owner(found[0], owners, gone, names)


def end_prompt_planter(t_end: float, prompts: list | None, owners: dict[int, str],
                       gone: set[str] | frozenset = frozenset(), names: tuple[str, ...] = ()) -> str | None:
    """Quem plantou no plant nosso que a barra de cima não viu (plantado junto com o fim do round,
    o banner na hora ``t_end``): o dono da única tela com o aviso "(F) DEFUSE" nos
    ``PROMPT_BEFORE_S`` antes do banner, com o aviso até ``END_PROMPT_GAP_S`` antes dele (estava
    plantando quando o round acabou). Um aviso que parou antes (o plant de 99% que não saiu) não
    conta. None como em ``prompt_planter``."""
    found = _prompt_tile(t_end, prompts)
    if found is None or found[1][-1] < t_end - END_PROMPT_GAP_S:
        return None
    return _prompt_owner(found[0], owners, gone, names)


def end_prompt_gone(events, t_end: float, prompts: list | None) -> set[str]:
    """Quem não pode ter plantado no plant junto com o fim do round (``end_prompt_planter``): quem o
    kill feed leu morrendo até o último quadro do aviso "(F) DEFUSE" da tela que o mostra (até
    ``PROMPT_AFTER_S`` depois do banner, sem aviso). Quem plantou pode morrer logo depois do plant: no
    Falcons 5/5 Border round 8 o Atom terminou o plant (o retângulo vermelho nas telas) e morreu uns
    0,1 s depois, 0,3 s antes do banner; o aviso valeu até 1 s antes da morte lida (o espectador não
    mostra o aviso). E a morte desmentida pelo próprio feed não tira ninguém: o mesmo jogador lido
    matando mais de ``killfeed.REBORN_S`` depois dela e morrendo DE NOVO depois dessa kill, no
    round (ninguém morre duas vezes; no mesmo round a morte do Kason.SSG foi lida "Atom" 115 s antes
    do banner, o Atom matou 34 e 104 s depois e morreu de verdade junto com o banner). Só a kill
    depois da morte não desmente: nos lotes, 5 rounds de treino com gabarito tinham a morte de
    verdade e a kill lida depois dela (kill mal lida, ou a armadilha do morto, que o jogo credita a
    ele), e 1 só a morte falsa. Nem a linha ``order_only`` (só ordena o primeiro duelo)."""
    from .killfeed import REBORN_S

    found = _prompt_tile(t_end, prompts)
    until = found[1][-1] if found else t_end + PROMPT_AFTER_S
    kills = [fe for fe in events if fe.kind == "kill" and not getattr(fe, "order_only", False)]
    deaths = [fe for fe in events if fe.kind == "morte"]
    again = [fe for fe in deaths if not getattr(fe, "order_only", False)]
    return {fe.who for fe in deaths if fe.t <= until
            and not any(k.who == fe.who and k.t - fe.t > REBORN_S
                        and any(d.who == fe.who and d.t > k.t for d in again) for k in kills)}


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


def death_votes(windows, series: dict[int, tuple[np.ndarray, ...]],
                keep_repeated: bool = False) -> list[tuple[float, int, str]]:
    """(tempo, tela, jogador) de cada morte do kill feed casada com o ícone do dono de uma tela só
    (``dropped_at``), fora as de um jogador lido morrendo 2 ou mais vezes no mesmo round
    (``owners_by_death``); com ``keep_repeated``, também essas."""
    out = []
    for ev, _, _ in windows:
        rk = getattr(ev, "kills", None)
        if rk is None:
            continue
        deaths = [fe for fe in rk.events if fe.kind == "morte"]
        for fe in deaths:
            if not keep_repeated and sum(other.who == fe.who for other in deaths) > 1:
                continue
            hit = [tile for tile, (ts, vs, _) in series.items() if dropped_at(ts, vs, fe.t, ev.t_start)]
            if len(hit) == 1:
                out.append((fe.t, hit[0], fe.who))
    return out


def owners_by_death(windows, series: dict[int, tuple[np.ndarray, ...]],
                    votes_: list[tuple[float, int, str]] | None = None) -> dict[int, str]:
    """Tela -> jogador: a tela cujo ícone do dono escurece na hora da morte dele no kill feed
    (só uma tela; ``OWNER_MIN_VOTES`` mortes casadas e pelo menos o dobro das de outro jogador).
    Uma morte casada só basta para o último jogador sem tela, numa tela sem voto para outro.
    O mesmo jogador fica em duas telas só se elas não aparecem juntas (a grade mudou no meio).
    Não votam as mortes de um jogador lido morrendo 2 ou mais vezes no mesmo round (só se morre
    uma vez: alguma delas é de outro, com o nome mal lido). No Outlast 6/4 o kill feed leu as
    mortes do Kason e do Hotancold como "Atom" (6 rounds com o "Atom" morrendo 2 vezes), e a tela
    do Hotancold ficava sem dono (4 votos dele contra 3 do "Atom"); sem essas mortes, é dele
    (Consulate round 1: o plant dele ganha o nome). ``votes_``: as mortes casadas já contadas
    (``death_votes``).

    Na tela em que mortes repetidas saíram da conta, o kill feed está trocando nomes ali, e o que
    sobra pode ser pouco e de um nome trocado também: o dono precisa de ``OWNER_GAP`` votos a mais
    que o 2º (ou ser o único com votos). Numa leitura do Outlast 6/4 com o molde do Kason quebrado
    (o Kason lido morrendo 2+ vezes em 29 rounds, 105 mortes fora da conta), a tela do Hotancold
    ficava com 2 votos do "Atom" contra 1 dele e ia para o Atom (2 votos e o dobro), e o plant do
    Hotancold no Consulate round 1 saía com o nome do Atom; com a folga, a tela fica sem dono e o
    round "?"."""
    votes: dict[int, dict[str, int]] = {}
    for _, tile, who in (death_votes(windows, series) if votes_ is None else votes_):
        count = votes.setdefault(tile, {})
        count[who] = count.get(who, 0) + 1

    def together(a: int, b: int) -> bool:
        ta, tb = series[a][0], series[b][0]
        return min(ta[-1], tb[-1]) > max(ta[0], tb[0])

    owners: dict[int, str] = {}

    def give(tile: int, who: str) -> None:
        if not any(w == who and together(o, tile) for o, w in owners.items()):
            owners[tile] = who

    ranked = {tile: sorted(count.items(), key=lambda kv: -kv[1]) for tile, count in votes.items()}
    # mortes casadas de cada tela contando as repetidas: mais que as que votaram, saíram mortes dela
    raw: dict[int, int] = {}
    for _, tile, _ in death_votes(windows, series, keep_repeated=True):
        raw[tile] = raw.get(tile, 0) + 1

    def clear(tile: int, r: list[tuple[str, int]]) -> bool:
        if len(r) == 1 or raw.get(tile, 0) <= sum(n for _, n in r):
            return True
        return r[0][1] - r[1][1] >= OWNER_GAP

    def margin(r: list[tuple[str, int]]) -> int:
        return r[0][1] - (r[1][1] if len(r) > 1 else 0)

    # o mesmo jogador na frente em duas telas que aparecem juntas: fica a tela em que ele ganha com
    # mais folga (no Shopify 6/4, com os nomes do Hotancold e do Kason quase não lidos, a tela do
    # Hotancold tinha 4 mortes do "GMZ" contra 3 de outros, e a do GMZ, 4 contra 0; a ordem das telas
    # decidia, e o plant do Hotancold no Bank round 12 ganhava o nome do GMZ)
    for tile, r in sorted(ranked.items(), key=lambda kv: (-kv[1][0][1], -margin(kv[1]))):
        if r[0][1] >= OWNER_MIN_VOTES and (len(r) == 1 or r[0][1] >= 2 * r[1][1]) and clear(tile, r):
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
            dead_tiles: set[int] | frozenset = frozenset(), prompts: list | None = None) -> str | None:
    """Quem desativou, entre os vivos: o único vivo, ou o dono da tela que mostrou o aparelho em
    mais quadros (pelo menos ``DEVICE_MIN_FRAMES``) nos ``DEVICE_LOOK_S`` antes do fim do round;
    se nenhuma tela de vivo mostrou o aparelho forte, o jogador que os mortos assistem
    (``_watched_defuser``); se nem os mortos o mostraram forte, o único vivo com o aparelho fraco
    na tela, com os mortos vendo ele fraco nos mesmos segundos, ou com o aviso amarelo na tela
    dele (``prompts``, ``_weak_defuser``).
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
    return (_watched_defuser(alive, devices, owners, start, hi, dead_tiles)
            or _weak_defuser(alive, devices, owners, start, hi, dead_tiles, prompts))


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


def _weak_defuser(alive: list[str], devices: list, owners: dict[int, str], start: float, hi: float,
                  dead_tiles: set[int] | frozenset, prompts: list | None = None) -> str | None:
    """Quem desativou, quando nenhuma tela mostra o aparelho forte, nem a dos mortos que assistem:
    o único vivo com o aparelho fraco na tela (de ``DEVICE_KEEP`` para cima) em
    ``WATCHED_MIN_FRAMES`` quadros nos ``WATCHED_LOOK_S`` antes do fim do round, com os mortos
    vendo o aparelho fraco nos mesmos segundos (``DEVICE_MIN_FRAMES`` quadros das telas deles a
    até ``WATCHED_NEAR_S`` de um quadro dele). No M80 6/21 Labs round 10 (vivos Atom e GMZ) a tela
    do Atom, que desativou, ficou em 0,51 a 0,53 em 11 quadros, e no SSG 6/16 pt 2 Border round 9
    (vivos Spiritz e Kason) a do Spiritz em 0,55 a 0,61 em 13; as dos mortos que assistiam também
    fracas, e a do outro vivo sem nenhum quadro. Um quadro sem o aparelho chega a 0,59
    (``DEVICE_MIN``): o nome não vem da nota, vem de só a tela dele mostrar e de os mortos verem
    junto. Por isso: a tela de todos os vivos conhecida, os outros vivos com menos de
    ``DEVICE_MIN_FRAMES`` quadros e nenhuma tela sem dono com ``DEVICE_MIN_FRAMES``; senão None.
    Nas 7 desativações das lives de treino em grade com 2+ vivos, a tela do outro vivo não teve
    nenhum quadro de ``DEVICE_KEEP`` para cima.

    Sem os mortos vendo junto (as telas deles nem sempre assistem quem desativa), vale o aviso
    amarelo "(F)" (``prompts``, ``plantprompt``, de ``plantprompt.KEEP`` para cima) na tela dele,
    em ``WATCHED_MIN_FRAMES`` quadros a até ``WATCHED_NEAR_S`` dos quadros com o aparelho, e em
    nenhuma tela de outro vivo nem em ``DEVICE_MIN_FRAMES`` quadros de uma tela sem dono. No faze
    11/4 Fortress round 11 (conferido pelo analista: o Hotancold, com o GMZ vivo) a tela do
    Hotancold mostrou o aparelho em 13 quadros (0,53 a 0,61) e o aviso em 15 nos 9 s finais, a do
    GMZ nenhum, e as dos mortos nada. Em todos os lotes conferidos, só esse round muda."""
    start = max(start, hi - WATCHED_LOOK_S)
    tiles_of: dict[str, set[int]] = {}
    for tile, who in owners.items():
        if tile not in dead_tiles:
            tiles_of.setdefault(who, set()).add(tile)
    if any(w not in tiles_of for w in alive):
        return None
    frames: dict[int, set] = {}
    for t, tile, score in devices:
        if start <= t <= hi and score >= DEVICE_KEEP:
            frames.setdefault(int(tile), set()).add(t)
    if any(len(ts) >= DEVICE_MIN_FRAMES for tile, ts in frames.items() if tile not in owners):
        return None
    shown = {w: set().union(*(frames.get(tile, set()) for tile in tiles_of[w])) for w in alive}
    holding = [w for w in alive if len(shown[w]) >= DEVICE_MIN_FRAMES]
    if len(holding) != 1 or len(shown[holding[0]]) < WATCHED_MIN_FRAMES:
        return None
    mine = shown[holding[0]]
    watched = sum(any(abs(t - s) <= WATCHED_NEAR_S + 1e-6 for s in mine)
                  for tile, ts in frames.items()
                  if tile in dead_tiles or (tile in owners and owners[tile] not in alive) for t in ts)
    if watched >= DEVICE_MIN_FRAMES:
        return holding[0]
    boxes: dict[int, set] = {}
    for tf, tile, nota, *_ in prompts or []:
        if start <= tf <= hi and nota >= plantprompt.KEEP:
            boxes.setdefault(int(tile), set()).add(tf)
    if any(boxes.get(tile) for w in alive if w != holding[0] for tile in tiles_of[w]):
        return None                 # o aviso na tela de outro vivo
    if any(len(ts) >= DEVICE_MIN_FRAMES for tile, ts in boxes.items() if tile not in owners):
        return None                 # ... ou numa tela sem dono
    near = sum(any(abs(t - s) <= WATCHED_NEAR_S + 1e-6 for s in mine)
               for tile in tiles_of[holding[0]] for t in boxes.get(tile, ()))
    return holding[0] if near >= WATCHED_MIN_FRAMES else None


def device_seen(devices: list | None, lo: float, hi: float) -> bool:
    """O aparelho de desativar apareceu em alguma tela (``DEVICE_MIN_FRAMES`` quadros dela) entre
    ``lo`` e ``hi``?"""
    frames: dict[int, set] = {}
    for t, tile, score in devices or []:
        if lo <= t <= hi and score >= DEVICE_MIN:
            frames.setdefault(int(tile), set()).add(t)
    return any(len(ts) >= DEVICE_MIN_FRAMES for ts in frames.values())


def defuse_prompt_seen(prompts: list | None, lo: float, hi: float) -> bool:
    """O aviso amarelo de desativar ("(F)", azul em ``DEFUSE_PROMPT_CORNERS`` cantos; o de plantar tem 3 ou 4)
    apareceu numa tela só, em ``PROMPT_MIN_FRAMES`` quadros ou mais, entre ``lo`` e ``hi``? Só a tela de quem está no
    desativador mostra o aviso (``prompted_defuser``). WC 5/22 Clubhouse round 1: plant deles em 274,5, ganhamos em
    310,5 com o motivo e o ícone não lidos; as telas dos mortos com o aparelho em 0,52 a 0,61, e o aviso na do Kason
    de 307,5 a 310,0."""
    frames: dict[int, set] = {}
    for tf, tile, nota, corners, *_ in prompts or []:
        if lo <= tf <= hi and nota >= plantprompt.KEEP and corners == DEFUSE_PROMPT_CORNERS:
            frames.setdefault(int(tile), set()).add(tf)
    return len(frames) == 1 and all(len(ts) >= PROMPT_MIN_FRAMES for ts in frames.values())


def decide(maps, records: list[dict], owners: dict[int, str], names: tuple[str, ...],
           devices: list | None = None, slots: list | None = None, prompts: list | None = None,
           cards: list | None = None, presence: list | None = None, plants: list | None = None,
           geometry: list | None = None) -> dict[int, str]:
    """Põe ``ev.kills.objective`` = (jogador ou None, PLANT/DEFUSE) nos rounds com os kills lidos:
    o plant nosso (jogador None se não deu para saber quem) ou a desativação nossa; () se nenhum.
    ``devices``: os quadros com o aparelho de desativar (``ObjectiveTracker.devices``; None nas
    leituras de antes da 0.17.1). ``slots``: o brilho do ícone do dono de cada tela
    (``ObjectiveTracker.slots``, da 0.17.1): dá o dono de cada tela pelas mortes
    (``owners_by_death``, no lugar de ``owners``) e quem já morreu sem a morte lida no feed.
    ``prompts``: os quadros com o aviso "(F) DEFUSE" (``ObjectiveTracker.prompts``, da 0.17.15; None
    nas leituras de antes): só dão o nome do plant nosso que a barra de cima deixou sem nome
    (``prompt_planter``) e o da desativação com o aparelho fraco sem os mortos vendo junto
    (``_weak_defuser``); nunca trocam um nome dado. ``cards``: o nick do card da direita na escolha
    de operador de cada tela (``donocard.CardWatcher.reads``, da 0.17.15; None nas leituras de
    antes, e aí nada muda) e ``presence``: os quadros em que cada tela foi lida
    (``donocard.Presence``): o dono de cada tela é verificado em cada trecho dela
    (``donocard.segment_owners``): o trecho que contradiz o dono da live deixa a tela sem dono
    nele, e a tela sem dono ganha o dos cards; cada round usa os donos da hora do plant (ou do fim
    do round, na desativação), com o motivo em ``objective_note`` quando isso muda o nome.
    ``plants``: lista que ganha os plants nossos vistos na barra (``OurPlant``), para ``name_planters``.
    ``geometry``: os números do placar de cada tela (``badge_slots``, da 0.17.39; None nas leituras de
    antes): a tela em que eles põem o quadradinho no ícone de outro não dá o nome do dono dela.
    Devolve o dono de cada tela na live.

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
    round 3, conferidos, o motivo também não foi lido). Vale também com o aviso amarelo de desativar
    nos últimos segundos (``defuse_prompt_seen``), quando a nota do aparelho não chega ao mínimo em
    nenhuma tela. O motivo borrado (``blurred_reason``) é motivo não lido, com o aparelho nesses últimos
    segundos: no Packer 8/19 Chalet round 6 o "DEFUSER DISABLED" saiu "UERUSER OISARL", e o Atom, o único
    vivo, com o aparelho nas 5 telas até o banner, ficava sem a desativação."""
    from .killfeed import _windows

    full = _windows(maps)
    windows = [(ev, lo, hi) for ev, lo, hi, _ in full]
    series = slot_series(slots)
    votes = death_votes(windows, series) if series else []
    if series:
        found = owners_by_death(windows, series, votes)
        owners = {**{t: w for t, w in owners.items() if t not in found and w not in found.values()}, **found}
    table = None
    if cards is not None:
        from .donocard import segment_owners

        table = segment_owners(owners, presence, cards, votes, OWNER_MIN_VOTES, names)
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
        blurred = blurred_reason(ev)
        if not defused and ev.result == "W" and rec is None and (blurred or not re.sub(r"[^A-Z]", "", reason)):
            theirs = next((r for r in action if r["apoio"] >= PLANT_MIN_SUPPORT and not carried(r)
                           and r["t"] <= ev.t_start - DEFUSE_S), None)
            if theirs is not None:
                last = max(theirs["t"], hi - WATCHED_LOOK_S)       # (o motivo borrado pede o aparelho até o fim)
                defused = (device_seen(devices, last if blurred else theirs["t"], hi)
                           or defuse_prompt_seen(prompts, last, hi))
        if icon is not None:
            defused = icon == OUR_DEFUSE
        if defused:
            rk.objective = (_defuse_by(ev, rk, lo, hi, series, owners, names, devices, prompts), DEFUSE)
            if table is not None:
                # (o aparelho de desativar: nos DEVICE_LOOK_S antes do fim da janela do round, ``hi``;
                # as telas dos mortos: o ícone de cada tela desde DEATH_BEFORE antes de cada morte)
                look = [hi - DEVICE_LOOK_S] + [fe.t - DEATH_BEFORE[0] for fe in rk.events if fe.kind == "morte"]
                _checked(rk, ev.t_start, owners, table,
                         lambda now: _defuse_by(ev, rk, lo, hi, series, now, names, devices, prompts),
                         max(lo, min(look)), hi)
            continue
        if rec is not None:
            gone = {fe.who for fe in rk.events if fe.kind == "morte" and fe.t <= rec["t"] - DEAD_BEFORE_S}
            dead = {fe.who for fe in rk.events if fe.kind == "morte" and fe.t <= rec["t"]}
            deaths = [fe.who for fe in rk.events if fe.kind == "morte"]
            twice = {w for w in set(deaths) if deaths.count(w) > 1}
            away = away_tiles(rec, geometry)
            rk.objective = (_plant_by(rec, owners, gone, dead, names, own, prompts, twice, away), PLANT)
            if table is not None:
                # (o quadradinho: nos LOOK_S antes e depois do plant; o aviso "(F) DEFUSE", de
                # PROMPT_BEFORE_S antes a PROMPT_AFTER_S depois)
                _checked(rk, rec["t"], owners, table,
                         lambda now: _plant_by(rec, now, gone, dead, names, own, prompts, twice, away),
                         rec["t"] - max(LOOK_S, PROMPT_BEFORE_S), rec["t"] + max(LOOK_S, PROMPT_AFTER_S))
            if plants is not None:
                now = owners
                if table is not None:
                    from .donocard import owners_at

                    # (o aviso fraco vale desde WEAK_PROMPT_S antes: o dono tem que ser o mesmo desde aí)
                    now = owners_at(rec["t"], owners, table, rec["t"] - max(LOOK_S, WEAK_PROMPT_S),
                                    rec["t"] + max(LOOK_S, PROMPT_AFTER_S))
                plants.append(OurPlant(ev, rec, now, gone, dead))
        elif icon == OUR_PLANT:
            rk.objective = (None, PLANT)
            if ev.result == "W" and prompts:
                # o plant junto com o fim do round (o retângulo vermelho não chegou a aparecer):
                # quem estava com o aviso "(F) DEFUSE" na tela até o banner
                end = ev.t_start
                died = end_prompt_gone(rk.events, end, prompts)
                rk.objective = (end_prompt_planter(end, prompts, owners, died, names), PLANT)
                if table is not None:
                    _checked(rk, end, owners, table, lambda now: end_prompt_planter(end, prompts, now, died, names),
                             end - PROMPT_BEFORE_S, end + PROMPT_AFTER_S)
        elif ev.result == "L" and PLANTED_RE.search(reason) and "FAIL" in reason:
            rk.objective = (None, PLANT)
        elif ev.result == "W" and any(bomb_disarmed(d.reading.reason_text) for d in getattr(ev, "readings", ())):
            # (cada leitura: no Shopify 6/4 Bank round 12 o motivo mais lido saiu "SCMDEAWE", empatado
            # com o "BOMBDISARMED" de outra tela)
            rk.objective = (None, PLANT)
    return owners


def _plant_by(rec: dict, owners: dict[int, str], gone: set[str], dead: set[str], names: tuple[str, ...],
              own: dict, prompts: list | None, doubtful: set[str] = frozenset(),
              away: set[int] | frozenset = frozenset()) -> str | None:
    """Quem plantou (``planter``, com ``doubtful`` os nomes lidos morrendo 2+ vezes no round e ``away``
    de ``away_tiles``; sem nome, pelo aviso "(F) DEFUSE": ``prompt_planter``)."""
    who = planter(rec, owners, gone, names, own, doubtful, away)
    if who is None and prompts:
        who = prompt_planter(rec["t"], prompts, owners, dead, names)
    return who


@dataclass
class OurPlant:
    """Um plant nosso visto na barra (``decide``): o round, o registro dele, o dono de cada tela nos quadros que decidem
    (de ``WEAK_PROMPT_S`` antes até ``LOOK_S`` depois), quem já tinha morrido ``DEAD_BEFORE_S`` antes e quem tinha
    morrido até ele."""
    ev: object
    rec: dict
    owners: dict[int, str]
    gone: set[str]
    dead: set[str]


@dataclass
class BarOrder:
    """De quem é cada ícone nosso da barra de cima num round (``killfeed._bar_order``): ``names`` = {(tela, lugar):
    jogador} pela ordem do mapa (vazio se as mortes do round a desmentem), e ``deaths`` = [({tela: lugar}, jogador)]
    das mortes nossas do round com um nome só. ``moved``: as telas que podem ter trocado de jogador no meio do mapa (a
    grade foi rearrumada e nada no trecho do plant mostra que é a mesma)."""
    names: dict[tuple[int, int], str] = field(default_factory=dict)
    deaths: list[tuple[dict[int, int], str]] = field(default_factory=list)
    moved: set[int] = field(default_factory=set)


def _score_at(geometry: list | None, tile: int, t: float) -> list | None:
    """Os números do placar da ``tile`` que valem na hora ``t`` (o último registro até ela)."""
    geo = None
    for tf, k, *row in geometry or []:
        if int(k) == tile and tf <= t:
            geo = row
    return geo


def badge_slots(rec: dict, geometry: list | None) -> dict[int, int]:
    """Em cada tela, o lugar do nosso ícone (0 a 4; o 4 é o do dono) com o quadradinho que some no plant: em
    ``BADGE_MIN_FRAMES`` quadros ou mais antes dele, pelo menos o dobro de qualquer outro lugar, e em no máximo
    ``AFTER_MAX_SHARE`` dos de depois. ``geometry``: os números do placar de cada tela (``icones.IconWatcher.geo``:
    [tempo, tela, nosso, deles, topo, altura])."""
    out: dict[int, int] = {}
    for key, seen in rec["telas"].items():
        geo = _score_at(geometry, int(key), rec["t"])
        if geo is None:
            continue
        before: Counter = Counter()
        after: Counter = Counter()
        n_after = 0
        for tf, dxs in seen["quadros"]:
            if tf < rec["t"]:
                count = before
            elif tf >= rec["t"] + AFTER_GAP_S:
                count = after
                n_after += 1
            else:
                continue
            count.update({badge_slot(geo, seen["caixa"], dx) for dx in dxs} - {None})
        found = sorted(((n, k) for k, n in before.items()
                        if n >= BADGE_MIN_FRAMES and after[k] <= AFTER_MAX_SHARE * n_after), reverse=True)
        if found and (len(found) == 1 or found[0][0] >= 2 * found[1][0]):
            out[int(key)] = found[0][1]
    return out


def away_tiles(rec: dict, geometry: list | None) -> set[int]:
    """As telas em que os números do placar põem no ícone de outro jogador (``badge_slots``) o quadradinho que ainda cabe
    em ``OWNER_DX``: é o do vizinho, e a tela não aponta para o dono dela.

    Nos 248 plants nossos das 126 lives de treino (23/12) são 9 telas, do Atom e do Hotancold, com o quadradinho de 3,2
    a 3,35, e quem plantou nunca foi o dono (6 pelo gabarito do analista, 3 pelas pistas do programa). Mudam 2 plants:
    no WC 22/5 Labs round 6 a tela do Atom empatava com a do Spiritz (o do gabarito) e a barra não dava o nome; no 5F
    26/8 Villa round 9 saía Atom, e é o Hotancold pelo aviso só na tela dele e pelo quadradinho no ícone dele em 3
    outras telas (falta o analista confirmar). Só tira a tela da conta: não desmente o aviso "(F) DEFUSE" na tela do
    dono, porque o placar às vezes é achado no lugar errado (5F 21/8 Chalet round 2: na tela do Kason, o único vivo e
    quem plantou, eles dão o 4º ícone)."""
    out = set()
    for tile, slot in badge_slots(rec, geometry).items():
        seen = rec["telas"][str(tile)]
        dx = _tile_view(rec, seen)[1]
        if slot != OWNER_SLOT and dx is not None:
            if badge_slot(_score_at(geometry, tile, rec["t"]), seen["caixa"], dx) == slot:
                out.add(tile)
    return out


def _slot_names(tile: int, slot: int, owners: dict[int, str], deaths, names: tuple[str, ...]) -> set[str]:
    """Quem pode ser o ícone ``slot`` da ``tile`` no round: o do dono é dele, os outros não são; e quem morreu no round
    apagando outro ícone da tela não é (o que apagou este é)."""
    owner = owners.get(tile)
    can = set(names)
    if owner is not None:
        can = can & {owner} if slot == OWNER_SLOT else can - {owner}
    for slots, who in deaths:
        if tile in slots:
            can = can & {who} if slots[tile] == slot else can - {who}
    return can


def name_planter(plant: OurPlant, prompts: list | None, bar: BarOrder, geometry: list | None,
                 names: tuple[str, ...]) -> tuple[str, str, bool] | None:
    """Quem fez o plant nosso pelas pistas que ``decide`` não usa, de onde veio o nome, e se as duas pistas juntas dão
    esse nome (aí ele vale mais que o da barra de cima); None se elas não dizem quem foi.

    Duas pistas (medidas em 22/12 nos 222 plants nossos das 126 lives de treino, também nos que já tinham nome):

    - o aviso "(F) DEFUSE" fraco (qualquer nota gravada, em ``WEAK_PROMPT_FRAMES`` quadros ou mais dos
      ``WEAK_PROMPT_S`` antes do plant), com o aviso numa tela só: o dono dela, vivo até o plant. C9 29/5 Fortress
      round 12: o Spiritz (analista), 6 quadros de nota 11 na tela dele, de 10,5 a 7,5 s antes;
    - o quadradinho (``badge_slots``) no ícone do mesmo jogador em ``BADGE_MIN_TILES`` telas ou mais, e de outro em
      nenhuma: o dono da tela, ou o nome da ordem dos ícones do mapa (``BarOrder.names``), se as mortes do round na
      tela deixam (``_slot_names``). 5F 2/8 Chalet round 8: o Hotancold (analista), nas telas do GMZ e do Spiritz.

    Somadas: 157 certos e nenhum errado contra o gabarito e o analista. Se uma pista contradiz a outra (o aviso na
    tela de um e o quadradinho no ícone de outro, ou num ícone que não pode ser dele), ninguém: continua "?".

    As duas juntas: o aviso forte (``prompt_planter``) só na tela dele e o quadradinho no ícone dele em
    ``BADGE_MIN_TILES`` ou mais das outras telas. Uma não depende da outra (de quem é a tela, e a ordem dos ícones nas
    outras). Dos 47 plants de treino assim (23/12), 46 já saem de ``decide`` com esse nome. O outro é o C9 29/5 Chalet
    round 2: saía Kason, por 1 quadro da tela dele (3,0, 2 s antes), e foi o Atom (o analista confirmou). A tela do Atom
    mostrou o aviso em 14 quadros, de 9 a 0,5 s antes (nota até 134), e o quadradinho estava no ícone dele nas telas
    dele, do GMZ e do Spiritz."""
    t = plant.rec["t"]
    slots = badge_slots(plant.rec, geometry)
    can = {tile: _slot_names(tile, slot, plant.owners, bar.deaths, names) for tile, slot in slots.items()}
    voted: dict[int, str] = {}
    for tile, slot in slots.items():
        who = plant.owners.get(tile) if slot == OWNER_SLOT and tile not in bar.moved else bar.names.get((tile, slot))
        if who is not None and who in can[tile]:
            voted[tile] = who
    seen: dict[int, set] = {}
    for tf, tile, nota, *_ in prompts or []:
        if t - WEAK_PROMPT_S <= tf <= t + PROMPT_AFTER_S and nota >= plantprompt.KEEP:
            seen.setdefault(int(tile), set()).add(tf)
    if len(seen) == 1:
        (tile, frames), = seen.items()
        who = _prompt_owner(tile, plant.owners, plant.dead, names) if len(frames) >= WEAK_PROMPT_FRAMES else None
        if who is not None:
            if set(voted.values()) - {who} or any(who not in c for c in can.values()):
                return None
            others = sum(1 for k in voted if plant.owners.get(k) != who)
            if others >= BADGE_MIN_TILES and prompt_planter(t, prompts, plant.owners, plant.dead, names) == who:
                return who, (f'pelo aviso "(F) DEFUSE" só na tela dele (tela {tile}) e pelo quadradinho no ícone dele em '
                             f"outras {others} telas"), True
            return who, f'pelo aviso "(F) DEFUSE" fraco, só na tela dele (tela {tile})', False
    if len(voted) < BADGE_MIN_TILES or len(set(voted.values())) != 1:
        return None
    who = next(iter(voted.values()))
    if who in plant.gone or any(len(frames) >= PROMPT_MIN_FRAMES and plant.owners.get(tile, who) != who
                                for tile, frames in seen.items()):
        return None
    return who, f"pelo quadradinho no ícone dele na barra de cima ({len(voted)} telas)", False


def name_planters(plants: list[OurPlant], prompts: list | None, bars: dict[int, BarOrder], geometry: list | None,
                  names: tuple[str, ...]) -> None:
    """Põe o nome nos plants nossos que ``decide`` deixou "?" (``name_planter``), com o motivo em ``objective_note``. O
    nome dado só é trocado pelas duas pistas juntas. ``bars``: a barra de cada round (``id(ev)``; sem ela, só o
    aviso)."""
    for plant in plants:
        rk = plant.ev.kills
        if not rk.objective or rk.objective[1] != PLANT:
            continue
        found = name_planter(plant, prompts, bars.get(id(plant.ev), BarOrder()), geometry, names)
        if found is None:
            if rk.objective[0] is None:         # (quem tem o personagem do ícone com o quadradinho: ``planter_by_icon``, mais tarde)
                rk.badges = badge_slots(plant.rec, geometry), plant.dead
            continue
        who, note, sure = found
        before = rk.objective[0]
        if before == who or (before is not None and not sure):
            continue
        if before is not None:
            note += f"; sem isso saía {before}"
        rk.objective = (who, PLANT)
        rk.objective_note = f"{rk.objective_note}; {note}" if rk.objective_note else note


def planter_by_icon(slots: dict[int, int], dead, tiles: dict[int, list], picks: dict[str, str]) -> tuple[str, str] | None:
    """Quem fez o plant nosso que a tela de ninguém deu (``RoundKills.badges``: ``slots``, de ``badge_slots``, e ``dead``, quem já tinha
    morrido), pelo personagem: o ícone com o quadradinho que some no plant é do mesmo personagem em ``BADGE_MIN_TILES`` telas ou mais,
    e de outro em nenhuma, e só um dos nossos o usou no round (``picks``). ``tiles``: tela -> os cinco ícones dela na ação, cada um
    com os personagens mais parecidos e as notas em centésimos (``na_acao``). A ordem dos ícones muda de tela para tela, e o dono de
    uma delas pode não ser conhecido; o personagem é o mesmo em todas, e não depende de nenhum dos dois. (jogador, motivo) ou None."""
    seen = {}
    for tile, slot in slots.items():
        if tile in tiles:
            (code, note), (_, second), *_ = tiles[tile][slot]
            if note >= ICON_NOTE and note - second >= ICON_GAP:
                seen[tile] = code
    his = [who for who, code in picks.items() if code in seen.values()]
    if len(seen) < BADGE_MIN_TILES or len(set(seen.values())) != 1 or len(his) != 1 or his[0] in dead:
        return None
    return his[0], f"pelo quadradinho no ícone do personagem dele ({next(iter(seen.values()))}) na barra de cima ({len(seen)} telas)"


def _checked(rk, t: float, owners: dict[int, str], table: list[dict], decide_with, since: float,
             until: float) -> None:
    """Refaz o nome do Objetivo do round (``decide_with(donos)``) com o dono de cada tela verificado
    no trecho da hora ``t`` (``donocard.owners_at``, com os quadros que decidem de ``since`` a ``until``);
    se muda, fica o novo, com o motivo em ``objective_note``: só as telas que pesaram (com o dono da
    live de volta nela, o nome não seria o novo; todas as que mudaram, se nenhuma pesa sozinha)."""
    from .donocard import owners_at, segments_at

    now = owners_at(t, owners, table, since, until)
    if now == owners:
        return
    who = decide_with(now)
    before, kind = rk.objective
    if who == before:
        return
    rk.objective = (who, kind)
    segs = segments_at(t, table, since, until)
    changed = [tile for tile in sorted(segs) if now.get(tile) != owners.get(tile)]

    def live(tile: int) -> dict[int, str]:
        back = {k: v for k, v in now.items() if k != tile}
        if tile in owners:
            back[tile] = owners[tile]
        return back

    weighed = [tile for tile in changed if decide_with(live(tile)) != who] or changed
    why = "; ".join(f"tela {tile}: " + (f"dono {segs[tile]['dono']} pelo card da escolha de operador"
                                        if segs[tile]["dono"] else f"dono não conferido — {segs[tile]['motivo']}")
                    for tile in weighed)
    rk.objective_note = why or "dono das telas verificado no trecho da grade"


def _defuse_by(ev, rk, lo: float, hi: float, series: dict, owners: dict[int, str], names: tuple[str, ...],
               devices: list | None, prompts: list | None = None) -> str | None:
    """Quem desativou (``defuser``) no round ``ev`` (janela ``lo``-``hi``), com os donos de tela
    ``owners`` (e os quadros com o aviso amarelo, ``prompts``)."""
    # telas com o dono morto no fim do round (pelo ícone): as de quem só assiste
    dead_tiles = {tile for tile, (ts, vs, found) in series.items()
                  if alive_at(ts, vs, found, lo, ev.t_start) is False
                  or any(fe.kind == "morte" and dropped_at(ts, vs, fe.t, ev.t_start) for fe in rk.events)}
    dead = set(rk.died) | {owners[t] for t in dead_tiles if t in owners}
    alive = [w for w in names if w not in dead]
    if not alive:
        # desativamos com ninguém vivo: o ícone escuro de quem o kill feed dá como vivo
        # errou (vs_C9 6/29 Bank round 4: o feed leu as mortes dos outros 4 e não a do
        # Atom, que desativou; o ícone dele nos 4 s finais ficou em 0,76 do mais claro do
        # round, abaixo de ``DEATH_DROP``, e a tela dele entrou nas de quem só assiste. Nas
        # 15 desativações das lives de treino em grade, o ícone dos vivos ficou de 0,82 a
        # 1,00 e o dos mortos em até 0,69): vale o kill feed, com a tela dele de volta, só
        # se ele deixa exatamente 1 vivo (com 2+, a tela de um morto cuja morte o feed
        # perdeu mostraria o aparelho de quem assiste)
        feed_alive = [w for w in names if w not in rk.died]
        if len(feed_alive) == 1:
            alive = feed_alive
            dead_tiles -= {t for t, w in owners.items() if w in alive}
    who = defuser(alive, devices, owners, lo, hi, dead_tiles, prompts)
    if len(alive) == 1 and _icon_doubt(who, devices, owners, hi, [w for w in names if w in dead - rk.died], prompts):
        who = None
    if who is None:
        who = prompted_defuser(hi, prompts, owners, set(rk.died), names, devices)
    return who


def _icon_doubt(only: str, devices: list | None, owners: dict[int, str], hi: float, dark: list[str],
                prompts: list | None = None) -> bool:
    """O nome de ``only``, "o único vivo" só porque o ícone da barra apagou nos outros (``dark``: a morte deles não está no
    kill feed), é desmentido pelo aparelho? Sim quando, nos ``WATCHED_LOOK_S`` antes do fim do round, a tela de um deles
    mostra o aparelho forte (``DEVICE_MIN``, em ``WATCHED_MIN_FRAMES`` quadros) e a de ``only`` não mostra nem o fraco, nem,
    só ela, o aviso amarelo de quem está no desativador (``_defuse_prompts``: em 5 das 8 desativações de treino com o aparelho
    sumido da tela de quem desativou, o aviso estava nela). Ou o ícone apagou à toa e foi o outro, ou o feed perdeu a morte
    dele e ele só assistia: não dá para saber, o round fica "?", e o nome vem do aviso ou do replay do fim do round
    (``replaycard.apply_grid``). No DZ 12/1 Kafe round 1 o ícone do GMZ caiu para 0,75 do mais claro (``DEATH_DROP``) nos
    últimos segundos e sobrava o Spiritz, sem o aparelho em nenhum quadro; a tela do GMZ, que desativou, o mostrava em 13
    (0,68 a 0,74). É o único em todas as desativações das lives de treino em grade."""
    strong: dict[str | None, set] = {}
    weak: dict[str | None, set] = {}
    for t, tile, score in devices or []:
        if hi - WATCHED_LOOK_S <= t <= hi and score >= DEVICE_KEEP:
            who = owners.get(int(tile))
            weak.setdefault(who, set()).add(t)
            if score >= DEVICE_MIN:
                strong.setdefault(who, set()).add(t)
    warned = _defuse_prompts(prompts, hi)
    if {owners.get(tile) for tile in warned} == {only} and max(map(len, warned.values())) >= PROMPT_MIN_FRAMES:
        return False
    return (len(weak.get(only, ())) < DEVICE_MIN_FRAMES
            and any(len(strong.get(w, ())) >= WATCHED_MIN_FRAMES for w in dark))


DEFUSE_PROMPT_CORNERS = 2              # o aviso de desativar: azul em 2 cantos (o de plantar, 3 ou 4)


def _defuse_prompts(prompts: list | None, hi: float) -> dict[int, set]:
    """{tela: os quadros com o aviso amarelo de desativar} nos ``WATCHED_LOOK_S`` antes do fim do round."""
    frames: dict[int, set] = {}
    for tf, tile, nota, corners, *_ in prompts or []:
        if hi - WATCHED_LOOK_S <= tf <= hi and nota >= plantprompt.KEEP and corners >= DEFUSE_PROMPT_CORNERS:
            frames.setdefault(int(tile), set()).add(tf)
    return frames


def prompted_defuser(hi: float, prompts: list | None, owners: dict[int, str], died: set[str],
                     names: tuple[str, ...], devices: list | None = None) -> str | None:
    """Quem desativou, quando nem o único vivo nem o aparelho dão o nome: o dono da única tela com
    o aviso amarelo de desativar ("(F)", ``plantprompt``, de ``plantprompt.KEEP`` para cima e azul
    em ``DEFUSE_PROMPT_CORNERS`` cantos) nos ``WATCHED_LOOK_S`` antes do fim do round, em
    ``PROMPT_MIN_FRAMES`` quadros ou mais, sem a morte dele no kill feed.

    O aviso só aparece na tela de quem está no desativador: quem já morreu e assiste não vê (nas
    desativações das lives de treino em grade com um só vivo, as 4 telas dos mortos nunca
    mostraram o aviso), então vale mesmo com o ícone da tela dando o dono como morto. Medido em
    todos os lotes conferidos (18/12): nas 13 desativações das lives de treino em grade em que o
    aviso apareceu nos 9 s finais, ele estava numa tela só, e era a de quem desativou (gabarito
    e analista); em nenhuma apareceu em outra tela. Os três rounds de maio que só ele resolve,
    conferidos pelo analista no replay do fim do round: Tryout 5/5 (Falcons) Border round 5 (o
    Hotancold, 13 quadros, com o ícone da tela dele lido como morto), M80 5/26 Fortress round 3
    (o Hotancold, 2 quadros; as telas dos mortos com o aparelho fraco) e Scarz 5/27 Lair round 7
    (o Kason, 12 quadros).

    Por cautela (nenhum caso medido precisou), None também com o aviso em mais de uma tela (um
    quadro basta), com a tela de algum vivo do kill feed não conhecida, ou com o aparelho (de
    ``DEVICE_KEEP`` para cima) em ``DEVICE_MIN_FRAMES`` quadros na tela de outro vivo ou numa tela
    sem dono nesses segundos."""
    start = hi - WATCHED_LOOK_S
    frames = _defuse_prompts(prompts, hi)
    if len(frames) != 1:
        return None
    (tile, seen), = frames.items()
    who = _prompt_owner(tile, owners, died, names)
    if who is None or len(seen) < PROMPT_MIN_FRAMES:
        return None
    alive = [w for w in names if w not in died]
    if any(w not in owners.values() for w in alive):
        return None                 # a tela de um vivo não é conhecida
    held: dict[int, set] = {}
    for t, k, score in devices or []:
        k = int(k)
        if start <= t <= hi and score >= DEVICE_KEEP and owners.get(k) != who and owners.get(k, alive[0]) in alive:
            held.setdefault(k, set()).add(t)
    if any(len(ts) >= DEVICE_MIN_FRAMES for ts in held.values()):
        return None                 # o aparelho na tela de outro vivo (ou numa sem dono)
    return who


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


def other_reason(reason: str) -> bool:
    """O motivo lido no banner diz outra coisa que não a nossa desativação: parece com um dos
    ``OTHER_REASONS`` (``REASON_MIN``) mais do que com "DEFUSER DISABLED"?"""
    from difflib import SequenceMatcher

    s = re.sub(r"[^A-Z]", "", (reason or "").upper())
    best = max(SequenceMatcher(None, s, other).ratio() for other in OTHER_REASONS)
    return best >= REASON_MIN and best > SequenceMatcher(None, s, DEFUSED).ratio()


def blurred_reason(ev) -> bool:
    """O motivo lido no banner tem letras, mas não diz nada: nenhuma leitura dele parece outro motivo
    (``other_reason``), e o lado do round, se o placar disse, não é o ataque (lá ninguém nosso desativa)."""
    from .cause import ATK

    reasons = [d.reading.reason_text or "" for d in getattr(ev, "readings", ())]
    return (any(re.search(r"[A-Z]", r.upper()) for r in reasons) and not any(map(other_reason, reasons))
            and for_decision(ev)[1] != ATK)


def bomb_disarmed(reason: str) -> bool:
    """O motivo é "BOMB DISARMED" (o nosso desativador terminou)?"""
    from difflib import SequenceMatcher

    s = re.sub(r"[^A-Z]", "", (reason or "").upper())
    if len(s) < 8 or "FAIL" in s or DEFUSED_RE.search(s) or PLANTED_RE.search(s):
        return False
    return SequenceMatcher(None, s, DISARMED).ratio() >= DISARMED_MIN
