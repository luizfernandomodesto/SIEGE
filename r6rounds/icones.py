"""Os 10 ícones da barra de cima de cada tela (leitura gravada a partir da 0.17.39; ideia do analista, 20/12).

Na barra de cima de cada tela ficam, da esquerda para a direita: o nosso time (5 ícones, o do dono da tela
sempre o mais à direita, ao lado do placar), o ícone do lado, o nosso placar, o relógio, o placar deles,
um X e o time deles (5 ícones). Os nossos 5 são de qualquer cor e de qualquer tela; a ordem dos 4 de fora
muda de tela para tela. Os deles começam como "?" na caixa colorida (a cor que o jogador escolheu para o
inimigo) e viram o ícone do operador quando aparecem. Quem morre (nosso ou deles) fica com o ícone
apagado, o fundo escuro e um x pequeno embaixo (trechos Shopify 6/4 Border round 4 e JJ 12/11 Labs
round 3, mandados pelo analista).

Uma morte apaga o ícone do mesmo jogador em todas as telas no mesmo quadro: o lado dá se foi kill
nossa ou morte nossa (o 1º duelo), quantas mortes o time deles teve no round (a conta das kills), e
a tela em que o ícone do dono (o 5º) apagou dá quem morreu.

A leitura vai para ``kills.icones`` em ``leituras.json.gz``. Desde a 0.17.41 as mortes por ela (``deaths``) dão, na
grade, as mortes nossas que o feed não deu e o 1º duelo quando a linha do feed veio tarde (``killfeed._icon_rules``).

Geometria (medida nos dois trechos, 11 telas, 4 cores de time):
- a região é mais alta e mais larga que a do ícone do dono (``objective.TOP``): em algumas telas da
  grade a barra fica mais baixa (a imagem do jogador começa abaixo do topo da tela) e a ``TOP`` corta
  os números; em outras ela fica até 20 px fora do meio;
- muitos jogadores usam a resolução esticada (4:3 na tela 16:9): a largura da barra não acompanha a
  altura do número. Por isso o passo entre os ícones é medido pela distância entre os meios dos
  dois números do placar (G): o 1º ícone deles a 0,64 G do meio do número deles, um ícone a cada
  0,294 G; o nosso lado é o espelho, a partir do nosso número;
- os dois números: o par de brancos de mesma altura com o relógio no meio (os brancos entre eles,
  todos mais baixos que os dois, com o meio deles no meio do par). O ícone do lado (a torre branca,
  da altura do número) e os números do relógio não fecham esse par. O "1" fino tem área pequena:
  entra com ``DIGIT_MIN_AREA`` 8.
"""
from __future__ import annotations

import base64
from dataclasses import dataclass, field
from collections import deque

import cv2
import numpy as np

REGION = (0.2, 0.8, 0.0, 0.3)          # frações x0, x1, y0, y1 da tela
REGION_W = 374                         # a região levada para essa largura (a mesma escala da ``TOP``)
DIGIT_H = (7, 22)                      # altura do número (px da região)
DIGIT_W = (2, 14)
DIGIT_MIN_AREA = 8
DIGIT_DY = 2                           # os dois números na mesma altura e do mesmo tamanho (px)
DIGIT_GAP = (2.6, 6.0)                 # o espaço entre eles (o relógio), em alturas do número
DIGIT_MID = 0.15                       # o meio do par a até 15% da largura da região do meio dela
INNER_SYM = 3                          # o meio dos brancos de dentro (o relógio) a até 3 px do meio do par
INNER_PAD = 0.4                        # ... e afastados dos dois números (em alturas do número)
SLOT0, PITCH, HALF = 0.64, 0.294, 0.12  # 1º ícone, passo e meia largura, em G
SLOT_Y = (-0.45, 1.45)                 # o ícone: de 0,45 acima do topo do número a 1,45 abaixo (em alturas)
BOTTOM = 0.3                           # a faixa de baixo do ícone (o x de quem morreu, o traço de quem vive)
GEO_KEEP, GEO_MIN = 15, 5              # pares achados guardados por tela; mínimo para ler os ícones
COLOR_S, COLOR_V = 90, 90              # pixel colorido (fundo do ícone vivo)
BADGE_FRAC = (-0.15, 0.25)             # o quadradinho (``badge_slot``) em volta do lugar do ícone, em passos
THUMB_S = 60.0                         # miniatura dos nossos 5 ícones de cada tela a cada 60 s (quem é quem)
THUMB = 8                              # 8 x 8 px, BGR
CODE = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz-_"   # 64 níveis por caractere


def region(tile: np.ndarray) -> np.ndarray | None:
    th, tw = tile.shape[:2]
    reg = tile[int(REGION[2] * th):int(REGION[3] * th), int(REGION[0] * tw):int(REGION[1] * tw)]
    if reg.shape[0] < 4 or reg.shape[1] < 16:
        return None
    h = max(1, int(round(REGION_W * reg.shape[0] / reg.shape[1])))
    # INTER_AREA só quando a região encolhe bastante (a tela cheia): perto do tamanho dela, INTER_LINEAR basta
    return cv2.resize(reg, (REGION_W, h), interpolation=cv2.INTER_AREA if reg.shape[1] > 1.5 * REGION_W else cv2.INTER_LINEAR)


def score_pair(top: np.ndarray, hsv: np.ndarray | None = None) -> tuple[float, float, int, int] | None:
    """(meio do nosso número, meio do número deles, topo, altura) na região, ou None."""
    if hsv is None:
        hsv = cv2.cvtColor(top, cv2.COLOR_BGR2HSV)
    mask = ((hsv[..., 2] > 180) & (hsv[..., 1] < 70)).astype(np.uint8)
    _, _, st, _ = cv2.connectedComponentsWithStats(mask)
    st = st[1:]
    blobs = [tuple(b) for b in st[st[:, 4] >= 6, :5].tolist()]
    digits = [b for b in blobs if DIGIT_H[0] <= b[3] <= DIGIT_H[1] and DIGIT_W[0] <= b[2] <= DIGIT_W[1]
              and b[4] >= DIGIT_MIN_AREA]
    w, mid = top.shape[1], top.shape[1] / 2
    best = None
    for a in digits:
        for b in digits:
            if b[0] <= a[0] + a[2] or abs(a[1] - b[1]) > DIGIT_DY or abs(a[3] - b[3]) > DIGIT_DY:
                continue
            h = max(a[3], b[3])
            gap = b[0] - (a[0] + a[2])
            if not DIGIT_GAP[0] * h <= gap <= DIGIT_GAP[1] * h:
                continue
            m = (a[0] + a[2] + b[0]) / 2
            if abs(m - mid) > DIGIT_MID * w:
                continue
            inner = [c for c in blobs if c[0] > a[0] + a[2] and c[0] + c[2] < b[0]
                     and c[1] + c[3] > a[1] and c[1] < a[1] + a[3]]
            if not inner or any(c[3] >= min(a[3], b[3]) for c in inner):
                continue
            left, right = min(c[0] for c in inner), max(c[0] + c[2] for c in inner)
            sym = abs((left + right) / 2 - m)
            if sym > INNER_SYM or left - (a[0] + a[2]) < INNER_PAD * h or b[0] - right < INNER_PAD * h:
                continue
            key = (-min(a[3], b[3]), sym)
            if best is None or key < best[0]:
                best = (key, (a[0] + a[2] / 2, b[0] + b[2] / 2, a[1], h))
    return None if best is None else best[1]


def slot_boxes(geo, height: int) -> list[tuple[int, int, int, int]]:
    """Os 10 ícones (x0, y0, x1, y1): os nossos 5 da esquerda para a direita (o 5º é o do dono), depois
    os 5 deles."""
    ours, theirs, y, h = geo
    g = theirs - ours
    y0, y1 = max(0, int(round(y + SLOT_Y[0] * h))), min(height, int(round(y + SLOT_Y[1] * h)))
    xs = [ours - g * (SLOT0 + PITCH * (4 - k)) for k in range(5)] + [theirs + g * (SLOT0 + PITCH * k) for k in range(5)]
    hw = HALF * g
    return [(int(round(x - hw)), y0, int(round(x + hw)), y1) for x in xs]


def badge_slot(geo, box, dx: float) -> int | None:
    """Em qual dos nossos 5 ícones (0 a 4; o 4 é o do dono da tela) está o quadradinho do desativador: ``dx`` é a
    distância da borda direita dele ao centro do retângulo vermelho do plant, em alturas do retângulo
    (``objective.badges``), ``box`` o retângulo na tela e ``geo`` os números do placar na região (``score_pair``).

    O centro do retângulo é o meio dos dois números: a largura da tela sai daí (a gravada muda com a grade), e o
    quadradinho fica encostado na borda direita do ícone. Medido em 254 quadradinhos das lives de treino: a sobra
    depois do lugar inteiro fica em 0,06 (de -0,11 a 0,20 em 98% deles); um pedaço amarelo do desenho do ícone cai
    de -0,46 a -0,27, e fora de ``BADGE_FRAC`` não é quadradinho (None)."""
    ours, theirs = geo[0], geo[1]
    x, _y, w, h = box
    g, mid = theirs - ours, (ours + theirs) / 2
    share = REGION[1] - REGION[0]
    if g <= 0:
        return None
    px = REGION_W * (REGION[0] + share * mid / REGION_W) / (share * (x + w / 2))   # px da região por px da tela
    k = 4 - ((dx * h * px - (mid - ours)) / g - (SLOT0 - HALF)) / PITCH
    slot = round(k)
    return slot if 0 <= slot <= OWNER_SLOT and BADGE_FRAC[0] <= k - slot <= BADGE_FRAC[1] else None


def _q(v: float, scale: float) -> str:
    return CODE[min(63, max(0, int(v * scale)))]


def slot_code(hsv: np.ndarray, boxes) -> str | None:
    """4 caracteres por ícone (``CODE``, 64 níveis): brilho médio (V/4), saturação média (S/4), parte
    colorida (``COLOR_S``/``COLOR_V``, 0 a 63) e brilho médio da faixa de baixo (V/4). As médias saem das
    imagens integrais (uma conta por caixa)."""
    h, w = hsv.shape[:2]
    colored = ((hsv[..., 1] > COLOR_S) & (hsv[..., 2] > COLOR_V)).astype(np.uint8)
    sv = cv2.integral(np.dstack([hsv[..., 2], hsv[..., 1], colored]))     # (h+1, w+1, 3)
    out = []
    for x0, y0, x1, y1 in boxes:
        x0, x1 = max(0, x0), min(w, x1)
        if y1 - y0 < 3 or x1 - x0 < 2:
            return None
        yb = y0 + int(round((1 - BOTTOM) * (y1 - y0)))
        tot = sv[y1, x1] - sv[y0, x1] - sv[y1, x0] + sv[y0, x0]
        bot = sv[y1, x1, 0] - sv[yb, x1, 0] - sv[y1, x0, 0] + sv[yb, x0, 0]
        area, barea = (y1 - y0) * (x1 - x0), (y1 - yb) * (x1 - x0)
        out.append(_q(tot[0] / area, 0.25) + _q(tot[1] / area, 0.25) + _q(tot[2] / area, 63.999)
                   + _q(bot / barea, 0.25))
    return "".join(out)


def decode(code: str) -> np.ndarray:
    """``slot_code`` de volta para números: 10 x 4 (V, S, colorido 0-1, V de baixo; V e S de 0 a 255)."""
    vals = np.array([CODE.index(c) for c in code], float).reshape(10, 4)
    vals[:, [0, 1, 3]] *= 4
    vals[:, 2] /= 63
    return vals


def thumbs(top: np.ndarray, boxes) -> str:
    """Os nossos 5 ícones em ``THUMB`` x ``THUMB`` px (BGR), em base64: a ordem deles muda de tela para tela, e
    o mesmo ícone noutra tela diz quem é quem (o 5º de cada tela é o do dono)."""
    w = top.shape[1]
    out = []
    for x0, y0, x1, y1 in boxes[:5]:
        reg = top[y0:y1, max(0, x0):min(w, x1)]
        out.append(cv2.resize(reg, (THUMB, THUMB), interpolation=cv2.INTER_AREA))
    return base64.b64encode(np.ascontiguousarray(np.stack(out)).tobytes()).decode("ascii")


class IconWatcher:
    """Lê os 10 ícones de cada tela, quadro a quadro, na passada do kill feed. ``rows``: [tempo, tela,
    1 se o placar foi achado no quadro, ``slot_code``]; ``geo``: [tempo, tela, meio do nosso número,
    meio do deles, topo, altura] a cada mudança da geometria usada (na escala da região); ``thumbs``:
    [tempo, tela, ``thumbs``] a cada ``THUMB_S`` por tela, num quadro em que o placar foi achado."""

    def __init__(self):
        self.rows: list[list] = []
        self.geo: list[list] = []
        self.thumbs: list[list] = []
        self.seen: dict[int, deque] = {}
        self.shape: dict[int, tuple] = {}
        self.used: dict[int, tuple] = {}
        self.last_thumb: dict[int, float] = {}

    def look(self, t: float, tile: np.ndarray, index: int) -> tuple[np.ndarray, tuple] | None:
        """Lê os ícones da tela; devolve a região de cima e a geometria usada (None sem o placar ainda achado)."""
        if self.shape.get(index) != tile.shape[:2]:          # a tela mudou de tamanho: geometria nova
            self.shape[index] = tile.shape[:2]
            self.seen[index] = deque(maxlen=GEO_KEEP)
        top = region(tile)
        if top is None:
            return None
        hsv = cv2.cvtColor(top, cv2.COLOR_BGR2HSV)
        found = score_pair(top, hsv)
        seen = self.seen[index]
        if found is not None:
            seen.append(found)
        if len(seen) < GEO_MIN:
            return None
        geo = tuple(round(float(v), 1) for v in np.median(np.array(seen), axis=0))
        if self.used.get(index) != geo:
            self.used[index] = geo
            self.geo.append([round(float(t), 2), index, *geo])
        boxes = slot_boxes(geo, top.shape[0])
        code = slot_code(hsv, boxes)
        if code is None:
            return None
        self.rows.append([round(float(t), 2), index, int(found is not None), code])
        if found is not None and t - self.last_thumb.get(index, -1e9) >= THUMB_S:
            self.last_thumb[index] = t
            self.thumbs.append([round(float(t), 2), index, thumbs(top, boxes)])
        return top, geo

    def to_dict(self) -> dict:
        return {"formato": 1, "quadros": self.rows, "geometria": self.geo, "miniaturas": self.thumbs}


# ---- Os 10 ícones nas fotos da barra (live de uma tela só, 0.17.49) ----
# As leituras de uma tela só guardam uma foto da barra de cima por linha do feed ("barras" do kills_linhas.npz,
# ``killfeed.top_bar``: na 3ª observação da linha, uns 1 s depois de ela nascer). Nelas dá para ler os 10 ícones sem o
# vídeo: na faixa de baixo do ícone, quem vive tem o traço claro e quem morreu tem o x no fundo escuro. Medido nas
# 4.366 fotos das 10 lives de uma tela só de treino: os dois montes ficam longe um do outro (nossos: mortos por volta de 80,
# vivos de 128 a 150; deles: 92 e 155). Foto com algum ícone no meio dos dois (a tela escurecendo, o clarão) não vale.
PHOTOS_KEY = "barra_icones"
DEAD_MAX, LIVE_MIN = (100, 108), (112, 132)      # (nossos, deles): o V da faixa de baixo de quem morreu e de quem vive


def photo_tile(bar: np.ndarray) -> np.ndarray:
    """A foto da barra (``killfeed.top_bar``) de volta no lugar dela numa tela preta: a região e a geometria são as de sempre."""
    from .killfeed import BAR

    h, w = bar.shape[:2]
    th, tw = int(round(h / (BAR[3] - BAR[2]))), int(round(w / (BAR[1] - BAR[0])))
    tile = np.zeros((th, tw, 3), np.uint8)
    x0, y0 = int(BAR[0] * tw), int(BAR[2] * th)
    part = bar[:th - y0, :tw - x0]
    tile[y0:y0 + part.shape[0], x0:x0 + part.shape[1]] = part
    return tile


def photo_code(bar: np.ndarray) -> str | None:
    """``slot_code`` da foto da barra (``killfeed.top_bar``); None sem os dois números do placar nela."""
    top = region(photo_tile(bar))
    if top is None:
        return None
    hsv = cv2.cvtColor(top, cv2.COLOR_BGR2HSV)
    geo = score_pair(top, hsv)
    return None if geo is None else slot_code(hsv, slot_boxes(geo, top.shape[0]))


def read_photos(crops: dict | None) -> list[list] | None:
    """[hora, ``slot_code``] de cada foto da barra em que os ícones foram lidos; None sem as fotos."""
    if not crops or "barras" not in crops:
        return None
    out = []
    for t, bar in zip(crops["barra_t"], crops["barras"]):
        code = photo_code(bar)
        if code is not None:
            out.append([round(float(t), 2), code])
    return sorted(out)


def photo_dead(code: str) -> tuple[int, int] | None:
    """Quantos (nossos, deles) estão mortos na foto; None se algum ícone não é claramente vivo nem morto."""
    low = decode(code)[:, 3]
    out = []
    for vals, dead, live in zip((low[:5], low[5:]), DEAD_MAX, LIVE_MIN):
        if any(dead < v < live for v in vals):
            return None
        out.append(int(sum(v <= dead for v in vals)))
    return out[0], out[1]


def add_to_readings(data: dict, crops: dict | None) -> dict:
    """As leituras de uma tela só de antes da 0.17.49, com as fotos da barra do kills_linhas.npz: os ícones delas
    (``PHOTOS_KEY``), como a análise de agora faz. Devolve ``data``."""
    kills = data.get("kills")
    if kills and "ocr" in kills and PHOTOS_KEY not in kills and crops is not None:
        photos = read_photos(crops)
        if photos is not None:
            kills[PHOTOS_KEY] = photos
    return data


# ---- As mortes pelos ícones (0.17.41) ----
# Medido nas lives rodadas de novo na 0.17.39 (icones_parte_1). Por tela e por ícone, a queda de brilho (ou de cor)
# que fica até o fim da janela do round; depois o consenso entre as telas: a mesma morte apaga o ícone do jogador
# em todas as telas no mesmo meio segundo. As nossas: qualquer ícone de cada tela (a ordem dos nossos 4 de fora muda
# de tela para tela); as deles: o mesmo ícone em todas.
DARK = 0.72          # escuro: V abaixo de 72% do V de vivo do ícone...
DARK_C = 0.55        # ... ou a cor (V x S / 255) abaixo de 55% da de vivo (o "?" deles numa cor escura)
BASE_Q = 80          # V de vivo: percentil 80 do começo da janela...
BASE_PART = 0.35     # ... no primeiro terço dela (pelo menos BASE_MIN quadros)
BASE_MIN = 6
BASE_LOW = 40        # ícone sem V de vivo (a tela não mostrava a barra): fica de fora
STAY = 0.8           # da queda até o fim, 80% dos quadros escuros
BEFORE_S, BEFORE_MAX = 6.0, 0.3   # nos 6 s antes da queda, no máximo 30% escuros
MIN_AFTER = 4        # quadros escuros depois da queda; perto do fim da janela, todos escuros até o fim
MIN_FRAMES = 12      # quadros da tela na janela
CLUSTER_S = 1.5      # as quedas das telas a até 1,5 s são a mesma morte
END_PAD_S = 0.5      # a janela acaba meio segundo antes do banner (a barra muda no fim do round)
OWNER_SLOT = 4       # o 5º dos nossos (o mais à direita) é o do dono da tela
SHARP, SHARP_S = 0.85, 3.0   # o ícone do dono só dá o nome de quem morreu se caiu de verdade: os 3 s depois até 85%
                             # dos 3 s antes (no brilho ou na cor). O ícone mais claro na preparação que vai apagando
                             # devagar passa dos 72% sem queda nenhuma (Tryout 5/5 Border r7: o Spiritz só foi
                             # nocauteado, conferido pelo analista em 20/12)
LOST_PRE_S, LOST_POST_S = 5.0, 3.0   # a tela de quem morre perde a barra (câmera da morte)
LOST_PRE_MIN, LOST_POST_MAX = 0.6, 0.3
LIT_FROM_S, LIT_S, LIT_MIN = 1.0, 15.0, 2   # ... e volta com o ícone do dono apagado; a de um vivo, aceso (``_lit_after``)


def tile_series(rows) -> dict:
    """{tela: (horas, ícones (n, 10, 4), achou (n,))} das linhas gravadas [hora, tela, achou, código]."""
    by: dict[int, list] = {}
    for t, tile, found, code in rows:
        by.setdefault(tile, []).append((t, found, code))
    out = {}
    for tile, items in by.items():
        out[tile] = (np.array([x[0] for x in items], float), np.array([decode(x[2]) for x in items]),
                     np.array([1.0 if x[1] else 0.0 for x in items]))
    return out


def sharp(ser, slot: int, t0: float) -> bool:
    """O ícone ``slot`` da tela caiu de verdade em ``t0``: a mediana dos ``SHARP_S`` s depois é no máximo ``SHARP``
    vezes a dos ``SHARP_S`` s antes, no brilho (V) ou na cor (V x S / 255). ``ser``: (horas, ícones) de
    ``tile_series``."""
    ts, a = ser[0], ser[1]
    v, c = a[:, slot, 0], a[:, slot, 0] * a[:, slot, 1] / 255
    pre, post = (ts >= t0 - SHARP_S) & (ts < t0), (ts >= t0) & (ts < t0 + SHARP_S)
    if not pre.any() or not post.any():
        return True
    return bool(np.median(v[post]) <= SHARP * np.median(v[pre]) or np.median(c[post]) <= SHARP * np.median(c[pre]))


def drops(ts: np.ndarray, icons: np.ndarray, lo: float, hi: float) -> dict[int, float]:
    """{ícone: hora da queda} numa tela, na janela [lo, hi)."""
    k = (ts >= lo) & (ts < hi)
    if k.sum() < MIN_FRAMES:
        return {}
    t, a = ts[k], icons[k]
    n0 = max(BASE_MIN, int(BASE_PART * len(t)))
    out = {}
    for s in range(10):
        v = a[:, s, 0]
        c = a[:, s, 0] * a[:, s, 1] / 255
        base = np.percentile(v[:n0], BASE_Q)
        cbase = np.percentile(c[:n0], BASE_Q)
        if base < BASE_LOW:
            continue
        dark = (v < DARK * base) | (c < DARK_C * cbase)
        stay = np.cumsum(dark[::-1])[::-1] / np.arange(len(t), 0, -1)
        for i in range(len(t) - 1):
            if not dark[i] or stay[i] < STAY:
                continue
            if len(t) - i < MIN_AFTER and stay[i] < 1.0:
                continue
            before = dark[(t >= t[i] - BEFORE_S) & (t < t[i])]
            if len(before) and before.mean() > BEFORE_MAX:
                continue
            out[s] = float(t[i])
            break
    return out


def ours_out(series: dict, lo: float, hi: float) -> int:
    """Quantos dos nossos as telas mostram mortos no fim da janela [lo, hi): os ícones nossos que caíram e ficaram
    apagados (``drops``) em cada tela, a mediana das telas (a de baixo, com número par delas)."""
    n = sorted(sum(1 for s in drops(ts, a, lo, hi) if s <= OWNER_SLOT) for ts, a, _f in series.values()
               if ((ts >= lo) & (ts < hi)).sum() >= MIN_FRAMES)
    return n[(len(n) - 1) // 2] if n else 0


@dataclass
class IconDeath:
    t: float
    side: str                                   # "nosso" ou "deles"
    slots: dict[int, int]                       # tela -> ícone que apagou
    owners: list[str] = field(default_factory=list)   # dono das telas em que o ícone do dono apagou (``sharp``)
    lost: list[str] = field(default_factory=list)     # dono das telas que perderam a barra logo depois
    out: list[str] = field(default_factory=list)      # ... e das que, delas, voltaram com o ícone dele apagado
    lit: list[str] = field(default_factory=list)      # dono das telas com o ícone dele aceso depois dela (``_lit_after``)
    times: dict[int, float] = field(default_factory=dict)     # tela -> a hora em que o ícone apagou nela


def deaths(series: dict, lo: float, hi: float, owners: dict[int, str] | None = None) -> list[IconDeath]:
    """As mortes da janela [lo, hi) em ordem, cada uma vista em pelo menos 2 telas quando 3 ou mais telas têm a barra
    (senão 1). O ícone do dono que apagou junto com outros nossos da mesma tela (``_dimmed``) não dá o nome."""
    owners = owners or {}
    per = {tile: drops(ts, a, lo, hi) for tile, (ts, a, _f) in series.items()}
    dim = {tile: _dimmed(d) for tile, d in per.items()}
    shown = sum(1 for ts, _a, _f in series.values() if ((ts >= lo) & (ts < hi + END_PAD_S)).sum() >= MIN_FRAMES)
    need = 2 if shown >= 3 else 1
    out: list[IconDeath] = []
    for side, slots in (("nosso", range(5)), ("deles", range(5, 10))):
        pts = sorted((t, tile, s) for tile, d in per.items() for s, t in d.items() if s in slots)
        used: set[int] = set()
        for i, (t, tile, s) in enumerate(pts):
            if i in used:
                continue
            grp = [(t, tile, s)]
            used.add(i)
            for j in range(i + 1, len(pts)):
                if j in used or pts[j][0] - t > CLUSTER_S or pts[j][1] in {g[1] for g in grp}:
                    continue
                if side == "deles" and pts[j][2] != s:
                    continue
                grp.append(pts[j])
                used.add(j)
            if len(grp) < need:
                continue
            when = min(g[0] for g in grp)
            got = {g[1]: g[2] for g in grp}
            out.append(IconDeath(when, side, got,
                                 [owners.get(k) for k, v in got.items() if side == "nosso" and v == OWNER_SLOT
                                  and v not in dim[k] and sharp(series[k], v, next(g[0] for g in grp if g[1] == k))],
                                 *_owner_tiles(series, when, owners),
                                 times={g[1]: g[0] for g in grp}))
    out.sort(key=lambda d: (d.t, d.side))
    return out


# a tela que escurece inteira: DIM_N ou mais ícones nossos dela apagando a até DIM_S um do outro
DIM_N, DIM_S = 3, 1.0


def _dimmed(d: dict[int, float]) -> set[int]:
    """Os ícones nossos (0 a 4) de uma tela (``drops``: ícone -> hora) que apagaram juntos: ``DIM_N`` ou mais a até
    ``DIM_S``. É a tela inteira escurecendo, não as mortes: no Tryout 5/5 Consulate round 11, os 5 ícones nossos da
    tela 2 apagaram juntos (V ~36) e o do dono dava a morte do dono da tela, que estava vivo. Elas continuam
    contando como quedas (a morte vista nas outras telas e a regra de várias mortes juntas); só o nome pelo ícone do
    dono (``IconDeath.owners``) sai dali."""
    ours = sorted((t, s) for s, t in d.items() if s < 5)
    bad: set[int] = set()
    for t, _s in ours:
        grp = [s2 for t2, s2 in ours if 0 <= t2 - t <= DIM_S]
        if len(grp) >= DIM_N:
            bad.update(grp)
    return bad


def _lit_after(ser, t: float) -> bool | None:
    """O ícone do dono da tela continua aceso (True) depois da morte em ``t``, ou apagou (False)? Nos quadros com o placar
    achado de ``LIT_FROM_S`` a ``LIT_S`` s depois (``LIT_MIN`` ou mais), contra os ``SHARP_S`` s antes. Aceso: mais de
    ``SHARP`` do brilho e da cor; ele está vivo, mesmo que a tela tenha ficado uns segundos sem a barra. Apagado: escuro como
    em ``drops`` (``DARK``, ``DARK_C``); ele morreu (olhando um companheiro, o 5º ícone continua o dele). None: a barra não
    voltou, ou o ícone está entre um e outro, e não se sabe.

    Medido nas 30 lives de treino com os ícones. Nas telas que perderam a barra: das 633 que voltam de quem morreu ali, 629
    vêm apagadas e nenhuma acesa; das 33 de quem não morreu no round, 26 vêm acesas e 1 apagada (M80 6/23 Bank round 12: o
    Hotancold, que mata depois; ``killfeed._alive_after``). Com ``SHARP`` no lugar de ``DARK``, 7 das 33 viriam apagadas.
    Em todas as telas: a de quem o feed diz que morreu ali fica acesa em 10 de 2.560; a de quem não morreu no round, em
    1.888 de 2.406."""
    ts, a, found = ser
    v, c = a[:, OWNER_SLOT, 0], a[:, OWNER_SLOT, 0] * a[:, OWNER_SLOT, 1] / 255
    pre = (ts >= t - SHARP_S) & (ts < t) & (found > 0)
    post = (ts >= t + LIT_FROM_S) & (ts < t + LIT_S) & (found > 0)
    if not pre.any() or post.sum() < LIT_MIN:
        return None
    v0, v1, c0, c1 = np.median(v[pre]), np.median(v[post]), np.median(c[pre]), np.median(c[post])
    if v1 > SHARP * v0 and c1 > SHARP * c0:
        return True
    return False if v1 < DARK * v0 or c1 < DARK_C * c0 else None


def _owner_tiles(series: dict, t: float, owners: dict[int, str]) -> tuple[list[str], list[str], list[str]]:
    """O que a tela de cada um mostra na morte em ``t``, pelo nome do dono: as que tinham a barra e a perderam logo depois (a
    câmera da morte de quem morreu), as que, delas, voltaram com o ícone dele apagado, e as que, de todas, seguem com ele
    aceso (``_lit_after``)."""
    lost, out, lit = [], [], []
    for tile, (ts, a, found) in series.items():
        who, back = owners.get(tile, f"tela{tile}"), _lit_after((ts, a, found), t)
        if back:
            lit.append(who)
        pre = found[(ts >= t - LOST_PRE_S) & (ts < t)]
        post = found[(ts >= t) & (ts < t + LOST_POST_S)]
        if len(pre) >= 4 and len(post) >= 3 and pre.mean() >= LOST_PRE_MIN and post.mean() < LOST_POST_MAX:
            lost.append(who)
            if back is False:
                out.append(who)
    return lost, out, lit
