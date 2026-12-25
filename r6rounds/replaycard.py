"""Replay da desativação: quem desativou, pelo card "WATCHING" do replay (live de uma tela só).

Regra do jogo (do analista): na DEFESA, o round ganho desativando o desativador termina com o
replay de quem desativou: a palavra "REPLAY" em marca d'água no canto de cima à direita, o símbolo
de replay no meio e, embaixo à esquerda, o card do operador com "WATCHING" e o nick ("Atom.100T").
No ataque o replay não mostra quem plantou. Na live de uma tela só a barra de cima não é lida e
a desativação nossa sai sem dono ("?"): o card do replay dá o nome.

1. Captura (``ReplayWatcher``, na passada do kill feed, em cada quadro de tela cheia da live de
   uma tela só, como o ``tabkd.TabWatcher``). Só nos quadros de ``REPLAY_FROM_S`` a
   ``REPLAY_MAX_S`` depois de cada banner (o replay vem de +2,5 a +10,5 s), antes do banner
   seguinte. Triagem barata: a palavra "REPLAY" pelo molde das bordas (``mark_score``, como
   ``objective.device_score``), com piso de variância (região lisa não dá nota alta) e, depois
   de achada com o card, só no lugar aprendido. Nos quadros com a marca, o card: achado uma vez
   pelo OCR (detector + reconhecedor, ``find_card``) e depois lido só pelo reconhecedor em dois
   recortes copiados (``read_card``: a linha "WATCHING" e a do nick). Tudo vai para
   ``leituras.json.gz`` (``kills.replay``) e o recorte das duas linhas de cada leitura para o
   ``replay_cartoes.npz``. Um erro aqui nunca derruba o kill feed.
2. Decisão (``apply``, só com o que foi gravado). Só no round com a desativação nossa sem dono
   (``(None, "defuse")``), ganho e com o lado firme que não é o ataque: o jogador do card nas
   leituras com a marca, entre o banner e a abertura do round seguinte, com pelo menos
   ``REPLAY_MIN_READS`` leituras e ``REPLAY_SHARE`` das leituras com cara de nick, e vivo no
   feed. Na dúvida fica "?": o "?" com nome no gabarito já conta ACERTOU, e um nome errado é a
   única piora possível. Nunca troca um nome já posto.

O card "WATCHING" também aparece fora do replay (o dono da tela morto assistindo um colega: C9
5/12 Kafe round 6, a tela assistia o Kason antes do fim, e quem desativou foi o Atom): só conta
o card dos quadros com a marca. Moldes e limiares medidos só em trechos de treino (DZ 10/12
Fortress, CAG 12/4 Villa, C9 5/12 Kafe round 6 e DZ 10/12 Border round 5).

Na grade (a partir da 0.17.33, ``GridReplayWatcher``, ``grid_defuser`` e ``apply_grid``, no fim do
arquivo): o mesmo replay passa em todas as telas ao mesmo tempo. As mesmas funções leem cada tela
da grade; a marca tem que estar em 2 telas no mesmo quadro, o watcher só olha depois do banner dos
rounds candidatos (``grid_candidates``) e a decisão é mais rígida (o mesmo jogador em 2 telas,
nenhum outro dos nossos, o lado DEF firme). Vai para ``kills.replay_grade``; a leitura antiga, sem a
chave, fica como era. Medido nos trechos de treino de 18/12 (Weibo 5/6, Falcons 5/5, M80 5/26).
"""

from __future__ import annotations

import re
import time
from bisect import bisect_right
from collections import Counter
from pathlib import Path

import cv2
import numpy as np

from . import feedocr
from .banner import channel_min

MARK_FILE = Path(__file__).resolve().parent / "assets" / "replay_marca.png"

# --- A marca "REPLAY" ----------------------------------------------------------------------------
# Molde: a palavra com o símbolo (x 1380-1665, y 248-290 na tela 1080p do DZ 10/12 Fortress, 184 s
# do trecho dos rounds 1 a 4), na metade da resolução, o menor dos 3 canais. No mesmo lugar e na
# mesma escala no CAG 12/4, no C9 5/12 e no DZ 10/12 Border.
MARK_K = 0.5                            # tudo na metade da resolução 1080p
MARK_REGION = (0.55, 1.0, 0.10, 0.40)   # onde procurar (frações de x0, x1, y0, y1 da tela)
MARK_SCALES = (0.85, 0.92, 1.0, 1.08, 1.16)
# Piso da variância do pedaço da imagem, em fração da do molde (bordas): sem ele, a região lisa
# (o quadro quase preto da transição, o painel branco da escolha de operador, a fase de bans) dá
# até 1,0. De 0,3 a 0,6 as notas medidas são as mesmas.
MARK_FLOOR = 0.45
MARK_PAD = 24                           # folga em volta do lugar aprendido (px 1080p)
MARK_LEARN = 2                          # quadros com a marca e o card no mesmo lugar para aprender
MARK_SAME_PX = 6                        # ... a até isso um do outro (px 1080p)
# Notas (busca inteira, 2 quadros por segundo) nos trechos de treino C9 5/12 Kafe r6, DZ 10/12
# Border r5, DZ 10/12 Fortress r1-r4 e CAG 12/4 Villa r1: nos 90 quadros dos 7 replays, de 0,49 a
# 0,90 (só 6 abaixo de 0,62, na entrada e na saída do replay e com o TAB aberto); nos outros 2.154
# quadros (banner, transição, TAB, escolha de operador, fase de bans, jogo), no máximo 0,55
REPLAY_MARK_KEEP = 0.50                 # gravado (e o card lido) a partir disso
REPLAY_MARK_MIN = 0.62                  # a decisão só usa as leituras com a marca a partir disso
MIN_TILE_H = 700                        # tela menor que isso (a grade): não é olhada
# A tela cheia da live 1080p sai da passada do kill feed com 1076 px de altura (a caixa achada perde
# 2 px de cada lado): até essa diferença de escala, os px da tela valem como os da tela 1080p (sem
# redimensionar, que borra a marca)
SAME_SCALE = 0.02

# --- Janela ---------------------------------------------------------------------------------------
REPLAY_FROM_S = 1.0                     # a partir disso depois do banner (o replay vem de +2,5 s)...
REPLAY_MAX_S = 14.0                     # ... até isso (medido até +10,5 s), ou o banner seguinte
REPLAY_INTRO_PAD_S = 1.0                # na decisão, também até a abertura do round seguinte + isso

# --- O card "WATCHING" ----------------------------------------------------------------------------
CARD_REGION = (0.0, 0.45, 0.25, 0.95)   # onde o OCR procura o card (frações da tela)
CARD_FIND_TRIES = 12                    # tentativas do detector por vídeo (~0,25 s cada)...
CARD_FIND_PER_REPLAY = 3                # ... e por replay
# Recortes, em alturas ``lh`` da caixa da linha "WATCHING" achada pelo detector (x0, y0, x1, y1):
# a linha dela, e a do nick logo abaixo (a caixa do nick começa 3 px acima do fim da dela)
WATCH_BOX = (-0.25, -0.15, 0.4, 0.0)
NICK_BOX = (-0.25, -0.1, 11.0, 1.15)
CROP_BOX = (-0.25, -0.25, 11.0, 1.3)    # o recorte gravado: as duas linhas
MAX_READS = 8                           # leituras do card por replay...
STOP_SAME = 4                           # ... parando quando isso delas (com a marca de REPLAY_MARK_MIN) dão o mesmo nick
MAX_CROPS = 600                         # recortes gravados por vídeo
WATCHING = "watchlng"                   # "WATCHING" em ``feedocr.canon``

# --- Decisão --------------------------------------------------------------------------------------
REPLAY_MIN_READS = 3        # leituras do card com o mesmo jogador (1,5 s a 2 quadros por segundo)...
REPLAY_SHARE = 0.8          # ... e essa fração das leituras com cara de nick (nossas e de adversário)
CARD_NICK_MIN = 0.75        # 1 - diferenças/letras do nick: GMZ exato, Atom/Kason/Spiritz até 1, Hotancold até 2
CARD_JUNK_BEFORE = 2        # letras de lixo antes do nick no texto do card
OTHER_NICK = re.compile(r"[a-z0-9]{3,}[.,][a-z0-9]{2,4}")     # "fultz.dz": um nick com tag


def _edges(gray: np.ndarray) -> np.ndarray:
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    return np.log1p(np.sqrt(gx * gx + gy * gy))


class _Mark:
    """O molde da marca em cada escala: as bordas sem a média e a norma delas."""

    def __init__(self, path: Path = MARK_FILE):
        gray = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
        if gray is None:
            raise FileNotFoundError(path)
        gray = gray.astype(np.float32)
        self.size = gray.shape                     # (altura, largura) na metade da resolução 1080p
        self.scales = {}
        for s in MARK_SCALES:
            e = _edges(cv2.resize(gray, None, fx=s, fy=s, interpolation=cv2.INTER_AREA))
            tz = e - e.mean()
            self.scales[s] = (tz, float(np.sqrt((tz * tz).sum())))


_MARK: _Mark | None = None


def _mark() -> _Mark:
    global _MARK
    if _MARK is None:
        _MARK = _Mark()
    return _MARK


def _match(e: np.ndarray, sums: tuple, tz: np.ndarray, tn: float) -> np.ndarray:
    """Correlação do molde em cada posição, como o TM_CCOEFF_NORMED, mas com a variância do pedaço
    da imagem com piso (``MARK_FLOOR``): região lisa dá nota baixa, não 1,0. ``sums``: as imagens
    integrais de ``e`` e de ``e**2`` (``cv2.integral2``), que dão a soma de cada pedaço."""
    th, tw = tz.shape
    num = cv2.matchTemplate(e, tz, cv2.TM_CCORR)

    def window(ii: np.ndarray) -> np.ndarray:
        return ii[th:, tw:] - ii[:-th, tw:] - ii[th:, :-tw] + ii[:-th, :-tw]

    s1, s2 = window(sums[0]), window(sums[1])
    var = np.clip(s2 - s1 * s1 / tz.size, 0, None)
    return num / (np.sqrt(np.maximum(var, (MARK_FLOOR * tn) ** 2)) * tn).astype(np.float32)


def _scale(tile: np.ndarray) -> float:
    """px da tela por px da tela 1080p (1,0 também na tela de quase 1080 px de altura)."""
    f = tile.shape[0] / 1080.0
    return 1.0 if abs(f - 1.0) <= SAME_SCALE else f


def _crop1080(tile: np.ndarray, box: tuple, k: float = 1.0) -> np.ndarray:
    """O pedaço ``box`` (x0, y0, x1, y1 em px da tela 1080p) da tela, na escala 1080p vezes ``k``
    (uma cópia: o quadro da passada do kill feed não é alterado)."""
    h, w = tile.shape[:2]
    f = _scale(tile)
    x0, y0 = max(0, int(round(box[0] * f))), max(0, int(round(box[1] * f)))
    x1, y1 = min(w, int(round(box[2] * f))), min(h, int(round(box[3] * f)))
    part = tile[y0:y1, x0:x1]
    if part.size == 0:
        return np.zeros((0, 0) + tile.shape[2:], tile.dtype)
    g = k / f
    if abs(g - 1.0) > 1e-3:
        return cv2.resize(part, None, fx=g, fy=g, interpolation=cv2.INTER_AREA if g < 1 else cv2.INTER_CUBIC)
    return part.copy()


def mark_score(tile: np.ndarray, place: tuple | None = None) -> tuple[float, tuple | None]:
    """(nota, (escala, x, y)) da marca "REPLAY" na tela: a melhor posição do molde, x e y em px da
    tela 1080p. ``place``: o lugar aprendido (escala, x, y); procura só nele, com a folga
    ``MARK_PAD``. (0,0, None) se não cabe."""
    mark = _mark()
    W, H = tile.shape[1] / _scale(tile), tile.shape[0] / _scale(tile)
    if place is None:
        box = (MARK_REGION[0] * W, MARK_REGION[2] * H, MARK_REGION[1] * W, MARK_REGION[3] * H)
        scales = MARK_SCALES
    else:
        s, x, y = place
        th, tw = (v * s / MARK_K for v in mark.size)
        box = (x - MARK_PAD, y - MARK_PAD, x + tw + MARK_PAD, y + th + MARK_PAD)
        scales = (s,)
    box = (max(0.0, box[0]), max(0.0, box[1]), min(W, box[2]), min(H, box[3]))
    region = _crop1080(tile, box, MARK_K)
    if region.size == 0:
        return 0.0, None
    e = _edges((channel_min(region) if region.ndim == 3 else region).astype(np.float32))
    sums = cv2.integral2(e, sdepth=cv2.CV_64F)
    best: tuple[float, tuple | None] = (0.0, None)
    for s in scales:
        tz, tn = mark.scales[s]
        if e.shape[0] < tz.shape[0] or e.shape[1] < tz.shape[1]:
            continue
        _, m, _, (x, y) = cv2.minMaxLoc(_match(e, sums, tz, tn))
        if m > best[0]:
            best = (float(m), (s, round(box[0] + x / MARK_K, 1), round(box[1] + y / MARK_K, 1)))
    return best


# --- O card ---------------------------------------------------------------------------------------

def is_watching(text: str) -> bool:
    """O texto é a linha "WATCHING" do card (com as letras que o OCR troca)?"""
    from difflib import SequenceMatcher

    t = re.sub(r"[^a-z]", "", feedocr.canon(text or ""))
    return "watch" in t or (len(t) >= 6 and SequenceMatcher(None, t, WATCHING).ratio() >= 0.75)


def find_card(reader, tile: np.ndarray) -> list[float] | None:
    """[x0, y0, x1, y1, lh] da linha "WATCHING" do card (px da tela 1080p), pelo detector do OCR
    na metade de baixo à esquerda da tela; None se não está."""
    W, H = tile.shape[1] / _scale(tile), tile.shape[0] / _scale(tile)
    box = (CARD_REGION[0] * W, CARD_REGION[2] * H, CARD_REGION[1] * W, CARD_REGION[3] * H)
    region = _crop1080(tile, box)
    lines = [ln for ln in reader.ocr(region) if is_watching(ln.text)]
    if not lines:
        return None
    b = max(lines, key=lambda ln: ln.score).box
    x0, y0 = float(b[:, 0].min()) + box[0], float(b[:, 1].min()) + box[1]
    x1, y1 = float(b[:, 0].max()) + box[0], float(b[:, 1].max()) + box[1]
    lh = y1 - y0
    if lh < 8:
        return None
    return [round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1), round(lh, 1)]


def card_boxes(card: list[float]) -> dict[str, tuple[float, float, float, float]]:
    """Os recortes (px da tela 1080p) da linha "WATCHING", do nick e das duas linhas juntas."""
    x0, y0, x1, y1, lh = card
    return {"watching": (x0 + WATCH_BOX[0] * lh, y0 + WATCH_BOX[1] * lh, x1 + WATCH_BOX[2] * lh, y1 + WATCH_BOX[3] * lh),
            "nick": (x0 + NICK_BOX[0] * lh, y1 + NICK_BOX[1] * lh, x0 + NICK_BOX[2] * lh, y1 + NICK_BOX[3] * lh),
            "card": (x0 + CROP_BOX[0] * lh, y0 + CROP_BOX[1] * lh, x0 + CROP_BOX[2] * lh, y1 + CROP_BOX[3] * lh)}


def read_card(reader, tile: np.ndarray, card: list[float]) -> tuple[list | None, str, float, np.ndarray]:
    """(["WATCHING" lido, nota] ou None, nick lido, nota, recorte cinza das duas linhas) no card
    do lugar ``card``: só o reconhecedor do OCR, em recortes copiados."""
    boxes = card_boxes(card)
    crop = _crop1080(tile, boxes["watching"])
    watching = None
    if crop.size:
        text, score = reader.recognize(crop)
        if is_watching(text):
            watching = [text.strip(), round(float(score), 3)]
    crop = _crop1080(tile, boxes["nick"])
    text, score = reader.recognize(crop) if crop.size else ("", 0.0)
    gray = _crop1080(tile, boxes["card"])
    if gray.ndim == 3 and gray.size:
        gray = cv2.cvtColor(gray, cv2.COLOR_BGR2GRAY)
    return watching, text.strip(), float(score), gray


def card_player(text: str) -> tuple[str | None, float]:
    """(jogador do nosso time, semelhança) no texto do nick do card: o nick seguido da tag, como no
    kill feed (``feedocr._find`` + ``feedocr.AFTER_NICK``), no começo do texto, e só um dos 5.
    Mais rígido que o ``tabkd.match_player``, feito para casar 5 linhas do TAB com 5 jogadores:
    para um texto solto ele aceitaria "Atomic.SR" e "2F Aviator Room" como o Atom."""
    t = feedocr.canon(text or "")
    m = re.search(r"watch(?:lng|ng|ln)?", t)     # a linha "WATCHING", se veio junto
    if m:
        t = t[m.end():]
    hits = []                                   # (início, semelhança, jogador) de cada nick nosso com tag
    for name, base in feedocr.BASES.items():
        h = feedocr._find(t, base)
        if h is None or not feedocr.AFTER_NICK.match(t[h[1]:h[1] + 6]):
            continue
        hits.append((h[0], 1.0 - h[2] / max(1, len(base)), name))
    if len(hits) != 1:                          # nenhum, ou dois nossos no mesmo texto: não é o card
        return None, max((s for _, s, _ in hits), default=0.0)
    start, sim, name = hits[0]
    if start > CARD_JUNK_BEFORE or sim < CARD_NICK_MIN:
        return None, sim
    return name, sim


class ReplayWatcher:
    """Olha cada quadro de tela cheia da passada do kill feed (``look``) nos segundos depois de
    cada banner (``banners``: a hora de todos, inclusive os descartados) e guarda o que leu do
    replay: ``marks`` (quadros com a marca), ``records`` (as leituras do card, ``to_dict``) e
    ``crops`` (o recorte das duas linhas do card de cada leitura, ``crop_arrays``). Sem ``reader``,
    só a triagem. Um erro aqui nunca derruba a leitura do kill feed (``errors``)."""

    def __init__(self, reader=None, banners: list[float] | None = None):
        self.reader = reader
        self.banners = sorted(banners or [])
        self.place: tuple | None = None         # (escala, x, y) aprendido da marca
        self.card: list[float] | None = None    # [x0, y0, x1, y1, lh] da linha "WATCHING"
        self.find_left = CARD_FIND_TRIES
        self.marks: list[list] = []
        self.records: list[dict] = []
        self.crops: list[tuple[int, np.ndarray, tuple[int, int]]] = []
        self.frames = self.window = self.passed = self.read = self.errors = 0
        self.error = ""
        self.seconds = 0.0
        self._per: dict[int, dict] = {}         # por banner: leituras, tentativas do detector, nicks
        self._spots: list[tuple] = []           # lugares da marca nos quadros com o card

    def _banner(self, t: float) -> int | None:
        """O índice do banner cuja janela tem ``t``: [banner + REPLAY_FROM_S, banner + REPLAY_MAX_S),
        antes do banner seguinte; None fora de toda janela."""
        i = bisect_right(self.banners, t - REPLAY_FROM_S) - 1
        if i < 0:
            return None
        b = self.banners[i]
        hi = b + REPLAY_MAX_S
        if i + 1 < len(self.banners):
            hi = min(hi, self.banners[i + 1])
        return i if t < hi else None

    def look(self, t: float, tile: np.ndarray, index: int = 0) -> dict | None:
        """A leitura do card neste quadro (também guardada), ou None (fora da janela, sem a marca,
        sem o card, ou o replay já lido o bastante)."""
        if tile.shape[0] < MIN_TILE_H:
            return None
        self.frames += 1
        k = self._banner(t)
        if k is None:
            return None
        t0 = time.perf_counter()
        try:
            self.window += 1
            return self._look(t, tile, index, k)
        except Exception as exc:        # noqa: BLE001 (o replay é só o nome do objetivo: o kill feed segue)
            self.errors += 1
            self.error = f"{type(exc).__name__}: {exc}"
            return None
        finally:
            self.seconds += time.perf_counter() - t0

    def _look(self, t: float, tile: np.ndarray, index: int, k: int) -> dict | None:
        score, where = mark_score(tile, self.place)
        if score < REPLAY_MARK_KEEP:
            return None
        self.passed += 1
        self.marks.append([round(float(t), 2), index, round(score, 3)])
        if self.reader is None:
            return None
        st = self._per.setdefault(k, {"lidos": 0, "achar": 0, "nicks": Counter()})
        if self.card is None:
            if score < REPLAY_MARK_MIN or self.find_left <= 0 or st["achar"] >= CARD_FIND_PER_REPLAY:
                return None
            self.find_left -= 1
            st["achar"] += 1
            self.card = find_card(self.reader, tile)
            if self.card is None:
                return None
        if st["lidos"] >= MAX_READS or max(st["nicks"].values(), default=0) >= STOP_SAME:
            return None
        watching, text, nota, crop = read_card(self.reader, tile, self.card)
        st["lidos"] += 1
        self.read += 1
        rec = {"t": round(float(t), 2), "tela": index, "marca": round(score, 3), "watching": watching,
               "texto": text, "nota": round(nota, 3)}
        self.records.append(rec)
        if crop.size and len(self.crops) < MAX_CROPS:
            x0, y0 = card_boxes(self.card)["card"][:2]
            self.crops.append((len(self.records) - 1, crop, (int(round(x0)), int(round(y0)))))
        # só a leitura que a decisão usa (a marca de REPLAY_MARK_MIN) conta para parar: com a marca
        # fraca no começo do replay (o TAB aberto baixa a nota), as 4 primeiras não podem gastar a parada
        if watching and score >= REPLAY_MARK_MIN:
            st["nicks"][card_player(text)[0] or feedocr.canon(text)] += 1
            if self.place is None and where is not None:
                self._learn(where)
        return rec

    def _learn(self, where: tuple) -> None:
        """O lugar da marca fica aprendido quando ``MARK_LEARN`` quadros com a marca e o card lido
        a acham na mesma escala e no mesmo lugar; daí em diante a triagem procura só nele."""
        self._spots.append(where)
        same = [w for w in self._spots if w[0] == where[0] and abs(w[1] - where[1]) <= MARK_SAME_PX
                and abs(w[2] - where[2]) <= MARK_SAME_PX]
        if len(same) >= MARK_LEARN:
            self.place = (where[0], float(np.median([w[1] for w in same])), float(np.median([w[2] for w in same])))

    def to_dict(self) -> dict:
        """O que vai para ``leituras.json.gz`` (``kills.replay``): os contadores (``quadros`` de
        tela cheia, ``janela`` dentro das janelas depois dos banners, ``triagem`` com a marca,
        ``lidos`` pelo OCR), o lugar aprendido da marca e o do card, ``marcas`` ([t, tela, nota] de
        cada quadro com a marca) e ``leituras`` (t, tela, marca, watching ([texto, nota] ou None),
        texto e nota do nick)."""
        out = {"versao": 1, "quadros": self.frames, "janela": self.window, "triagem": self.passed,
               "lidos": self.read, "segundos": round(self.seconds, 1),
               "marca": None if self.place is None else [self.place[0], round(self.place[1], 1), round(self.place[2], 1)],
               "card": self.card, "marcas": self.marks, "leituras": self.records}
        if self.errors:
            out["erros"], out["erro"] = self.errors, self.error
        return out

    def crop_arrays(self) -> dict | None:
        """Os recortes para o ``replay_cartoes.npz``: ``cartoes`` (n, h, w), a ``leitura`` de cada
        um (índice em ``kills.replay.leituras``) e a ``origem`` (x, y) dele na tela 1080p. Só os do
        tamanho mais comum; None sem nenhum."""
        if not self.crops:
            return None
        shapes = Counter(c.shape for _, c, _ in self.crops)
        shape = max(shapes, key=shapes.get)
        keep = [(i, c, o) for i, c, o in self.crops if c.shape == shape]
        return {"cartoes": np.stack([c for _, c, _ in keep]).astype(np.uint8),
                "leitura": np.array([i for i, _, _ in keep], np.int32),
                "origem": np.array([o for _, _, o in keep], np.int32)}


# --- Do replay ao round ---------------------------------------------------------------------------

def _window_end(match, ev, banners: list[float]) -> float:
    """Até quando o replay do round ``ev`` pode ir: ``REPLAY_MAX_S`` depois do banner, a abertura
    do round seguinte (+ ``REPLAY_INTRO_PAD_S``) se foi lida, e o banner seguinte."""
    hi = ev.t_start + REPLAY_MAX_S
    intro = match.intro_times.get(ev.round_no + 1) if ev.round_no is not None else None
    if intro is not None and intro > ev.t_start:
        hi = min(hi, intro + REPLAY_INTRO_PAD_S)
    nxt = next((b for b in banners if b > ev.t_start + 1e-6), None)
    if nxt is not None:
        hi = min(hi, nxt)
    return hi


def defuser(reads: list[dict], lo: float, hi: float, died=()) -> tuple[str | None, str]:
    """(jogador, nota) de quem desativou pelas leituras do card em (``lo``, ``hi``]: só as com a
    marca (``REPLAY_MARK_MIN``) e a linha "WATCHING"; (None, por que não) se não dá para saber."""
    ours: Counter = Counter()
    others = 0
    for r in reads:
        if not (lo < float(r.get("t", -1e9)) <= hi) or float(r.get("marca") or 0) < REPLAY_MARK_MIN:
            continue
        if not r.get("watching"):
            continue
        who, _ = card_player(r.get("texto", ""))
        if who:
            ours[who] += 1
        elif OTHER_NICK.search(feedocr.canon(r.get("texto", ""))):
            others += 1
    if not ours:
        return None, "replay: nick de adversário" if others else "replay não visto"
    (best, n), *rest = ours.most_common()
    total = sum(ours.values()) + others
    if n < REPLAY_MIN_READS or n < REPLAY_SHARE * total or (rest and rest[0][1] == n):
        return None, ("replay: leituras divididas (" + ", ".join(f"{w} {c}" for w, c in ours.most_common())
                      + (f", outros {others}" if others else "") + ")")
    if best in died:
        return None, f"replay: {best}, mas ele morreu no feed"
    return best, f"pelo card WATCHING do replay ({n} de {total} leituras)"


def apply(maps, replay: dict | None) -> None:
    """Põe o nome de quem desativou no round de DEF ganho com a desativação nossa sem dono
    (``(None, "defuse")``, do ícone do placar ou do "DEFUSER DISABLED" do banner): o jogador do
    card WATCHING lido no replay (``defuser``), com ``RoundKills.objective_note`` dizendo de onde
    veio o nome, ou por que ficou "?". Sem leituras gravadas (análise antiga, grade), nada muda.
    Nunca troca um nome já posto."""
    from .cause import ATK, for_decision
    from .objective import DEFUSE

    reads = (replay or {}).get("leituras")
    if not reads:
        return
    banners = sorted(e.t_start for m in maps for e in list(m.rounds) + list(getattr(m, "discarded", []))
                     if not e.placeholder)
    for match in maps:
        for ev in match.rounds:
            rk = getattr(ev, "kills", None)
            if rk is None or ev.placeholder or rk.objective != (None, DEFUSE):
                continue
            if ev.result != "W" or for_decision(ev)[1] == ATK:
                continue
            who, note = defuser(reads, ev.t_start, _window_end(match, ev, banners), rk.died)
            if who is not None:
                rk.objective = (who, DEFUSE)
            rk.objective_note = note


def summary(maps, replay: dict | None) -> str:
    """Uma linha para o log: quadros com a marca, cards lidos e os rounds de desativação com nome."""
    replay = replay or {}
    rounds = [ev for m in maps for ev in m.rounds if getattr(getattr(ev, "kills", None), "objective_note", "")]
    named = [ev for ev in rounds if ev.kills.objective and ev.kills.objective[0]]
    text = (f"{len(replay.get('marcas', []))} quadros com a marca em {replay.get('janela', 0)} olhados, "
            f"{replay.get('lidos', 0)} cards lidos ({replay.get('segundos', 0.0):.0f} s); nome de quem desativou "
            f"em {len(named)} de {len(rounds)} rounds de desativação")
    if replay.get("erros"):
        text += f"; {replay['erros']} erro(s) na leitura do replay ({replay.get('erro', '')})"
    return text


# --- Na grade ---------------------------------------------------------------------------------------
# Na live em grade (as transmissões do Discord lado a lado) o replay do fim do round passa em TODAS
# as telas que transmitem, ao mesmo tempo (até 0,5 s entre elas), com o mesmo card, mesmo com o TAB
# aberto por cima: medido nos 6 replays dos trechos de treino de 18/12 (Weibo 5/6 Lair round 11,
# Falcons 5/5 Lair round 9, Border rounds 5 e 8, M80 5/26 Fortress round 3, 5F 7/1 Border
# round 11). As funções de cima servem sem mudar nada (elas levam a tela para a escala 1080p pela
# altura: a tela de 626x352 da grade de 5 é ampliada uns 3 vezes antes do molde e do OCR); o que
# muda é a trava: a marca tem que aparecer em 2 telas no mesmo quadro e a decisão pede o mesmo
# jogador lido em 2 telas. O replay de um round de ATAQUE ganho pelo nosso plant mostra OUTRO
# jogador, não quem plantou (Falcons 5/5 Border round 8: Hotancold; 5F 7/1 Border round 11:
# Spiritz): só vale na desativação nossa, com o lado DEF firme.
GRID_MIN_H = 300            # tela menor que isso não é olhada (a menor tela medida com o replay: 342 px)
GRID_MAX_H = MIN_TILE_H     # daí para cima é a tela cheia, do ``ReplayWatcher``
GRID_ASPECT = (1.6, 1.95)   # largura/altura da tela (16:9 = 1,78): caixa torta não é olhada
# Marca "REPLAY" (busca inteira em toda tela, a 4 quadros por segundo, 8.430 telas-quadro fora do
# replay nos 8 trechos de treino): no replay, de 0,53 a 0,81 por tela, com 2 a 5 telas de 0,60 ou
# mais no mesmo quadro; fora dele, no máximo 0,518 numa tela e 0,492 na 2ª tela do mesmo quadro (os
# cards de espectador, o dono morto assistindo um colega, de 0,45 a 0,49). Com o corte em 0,55,
# 0,58, 0,60 ou 0,62 os 4 replays de desativação dão o mesmo nome
GRID_KEEP = 0.45            # gravada a partir disso (para refazer a conta sem o vídeo)
GRID_MIN = 0.60             # o card só é lido (e a leitura só conta) com a marca da tela a partir disso...
GRID_FRAME_TILES = 2        # ... e com pelo menos isso de telas do mesmo quadro com a marca de GRID_MIN
# Sem lugar aprendido da marca (a busca inteira, uns 10 ms por tela, só roda nas janelas dos rounds
# candidatos): o lugar aprendido ficaria velho quando a grade se rearruma com telas do mesmo tamanho.
# O card, sim, é aprendido por tela (cada transmissão tem o HUD num lugar: na mesma live o card ficou
# de x 131 a 318 e de y 804 a 872 em px 1080p, conforme a tela), e de novo quando a tela muda de
# tamanho ou o card aprendido não dá "WATCHING" em GRID_CARD_MISS leituras seguidas
GRID_FIND_PER_TILE = 3      # tentativas do detector (1 a 4 s cada) por tela e por replay...
GRID_FIND_TOTAL = 60        # ... e no vídeo inteiro
GRID_CARD_MISS = 2
GRID_READS_PER_TILE = 4     # leituras do card (0,05 a 0,22 s cada) por tela e por replay...
GRID_STOP_SAME = 3          # ... parando na tela quando isso delas dão o mesmo jogador
# Decisão, mais rígida que a da tela única: nos 4 replays de desativação, de 5 a 15 leituras do mesmo
# jogador em 2 a 5 telas, nenhuma de outro dos nossos. O caso mais apertado (Falcons 5/5 Border round
# 5): 5 e 6 leituras em 2 telas, porque "Hotancold.M80" sem o ponto não casa no ``card_player``
GRID_MIN_TILES = 2          # o mesmo jogador lido em pelo menos isso de telas...
GRID_MIN_READS = 3          # ... em pelo menos isso de leituras...
GRID_SHARE = 0.8            # ... e essa fração das leituras com cara de nick (nossas e de adversário)
# Texto com cara de "nick.tag" a até essa fração de diferenças do nick do MESMO jogador que as outras
# leituras dão é ele mal lido, não um adversário: fica fora da conta (M80 5/26 Fortress round 3, a
# tela do GMZ lia "Hotaneoa.1ooY" no replay do Hotancold: na conta da tela única, 12 de 16 = 0,75, e o
# nome não saía; Falcons 5/5 Border round 5, "Hotancolid.M80"). Parecido com OUTRO dos nossos conta
# como adversário: com essa folga quase todo nick curto com tag lembra um dos 5 ("Adam.SSG",
# "Gaz.DZ", "Kasper.SR", "Aton.SR"), e o adversário lido assim sairia da conta
GRID_NEAR_OURS = 0.4


def grid_candidates(maps) -> list[float]:
    """A hora do banner dos rounds em que o replay da grade pode dar o nome: ganhos, com o lado DEF
    firme (``cause.for_decision``) e o objetivo nosso possível (o ícone do placar com o losango ou não
    lido, ou "DEFUSER DISABLED" no banner): só neles o ``GridReplayWatcher`` olha as telas. Nas 3
    lives de maio dos trechos, 3 rounds por live (contra 36 a 73 banners)."""
    from .cause import DEF, KILLS, OUR_DEFUSE, TIME, for_decision
    from .objective import banner_objective

    out = []
    for match in maps:
        for ev in match.rounds:
            if ev.placeholder or ev.result != "W":
                continue
            cause, side = for_decision(ev)
            said = banner_objective(ev)
            if side != DEF or (said is not None and said != OUR_DEFUSE):
                continue
            if cause in (KILLS, TIME) and said != OUR_DEFUSE:
                continue
            out.append(float(ev.t_start))
    return sorted(out)


class GridReplayWatcher:
    """O ``ReplayWatcher`` da grade. Na passada do kill feed, ``look`` em cada tela da grade de cada
    quadro e ``end_frame`` no fim do quadro; só nos quadros de ``REPLAY_FROM_S`` a ``REPLAY_MAX_S``
    depois do banner de cada round candidato (``candidates``, de ``grid_candidates``), antes do
    banner seguinte (``banners``: a hora de todos, inclusive os descartados). No fim do quadro, com a
    marca em ``GRID_FRAME_TILES`` telas, o card de cada uma delas é lido. Guarda ``marks``,
    ``records`` (``to_dict``) e os recortes do card (``crop_arrays``). Sem ``reader``, só a triagem;
    sem candidato, nada (a live sem candidato fica com a velocidade de antes). Um erro aqui nunca
    derruba a leitura do kill feed (``errors``)."""

    def __init__(self, reader=None, banners: list[float] | None = None, candidates: list[float] | None = None):
        self.reader = reader
        self.banners = sorted(banners or [])
        self.candidates = sorted(candidates or [])
        # onde acaba a janela de cada candidato: REPLAY_MAX_S depois, ou o banner seguinte
        self.ends = []
        for b in self.candidates:
            i = bisect_right(self.banners, b + 1e-6)
            self.ends.append(min(b + REPLAY_MAX_S, self.banners[i]) if i < len(self.banners) else b + REPLAY_MAX_S)
        self.tiles: dict[int, dict] = {}        # por tela: o card aprendido e o tamanho da tela
        self.find_left = GRID_FIND_TOTAL
        self.marks: list[list] = []
        self.records: list[dict] = []
        self.crops: list[tuple[int, np.ndarray, tuple[int, int]]] = []
        self.frames = self.window = self.read = self.finds = self.errors = 0
        self.error = ""
        self.seconds = 0.0
        self.tail_s = 0.0                       # vídeo decodificado só para ele (``KillFeedSearch._replay_tail``)
        self._frame: list[tuple] = []           # (tela, cópia da tela, nota, candidato) do quadro atual
        self._t: float | None = None
        self._per: dict[tuple[int, int], dict] = {}     # por (candidato, tela): leituras, detector, nicks

    def _window(self, t: float) -> int | None:
        """O índice do candidato cuja janela tem ``t``; None fora de toda janela."""
        i = bisect_right(self.candidates, t - REPLAY_FROM_S) - 1
        return i if i >= 0 and t < self.ends[i] else None

    def tail_until(self, hi: float) -> float | None:
        """Até quando decodificar depois do fim ``hi`` de um trecho: o fim da janela de um candidato
        que passa dele (o último round do trecho: a janela dele acaba 1 s depois do banner); None se
        nenhuma passa."""
        ends = [e for b, e in zip(self.candidates, self.ends) if b < hi < e]
        return max(ends) if ends else None

    @staticmethod
    def eligible(w: int, h: int) -> bool:
        """Uma tela de ``w`` x ``h`` px é olhada? Da grade (de ``GRID_MIN_H`` a ``GRID_MAX_H`` de altura)
        e sem ser torta (``GRID_ASPECT``)."""
        return GRID_MIN_H <= h < GRID_MAX_H and GRID_ASPECT[0] <= w / h <= GRID_ASPECT[1]

    def look(self, t: float, tile: np.ndarray, index: int) -> None:
        """Uma tela do quadro ``t`` (a caixa ``index`` da passada do kill feed)."""
        if not self.candidates:
            return
        h, w = tile.shape[:2]
        if not self.eligible(w, h):
            return
        if self._t is not None and t != self._t:
            self.end_frame()
        self._t = t
        self.frames += 1
        k = self._window(t)
        if k is None:
            return
        t0 = time.perf_counter()
        try:
            self.window += 1
            st = self.tiles.setdefault(index, {"card": None, "tam": (w, h)})
            if st["tam"] != (w, h):             # a tela mudou de tamanho: o card é procurado de novo
                st.update(card=None, tam=(w, h))
            score, _ = mark_score(tile)
            if score >= GRID_KEEP:
                self.marks.append([round(float(t), 2), index, round(score, 3)])
            if score >= GRID_MIN:
                # (uma cópia: o card só é lido no fim do quadro)
                self._frame.append((index, tile.copy(), score, k))
        except Exception as exc:        # noqa: BLE001 (o replay é só o nome do objetivo: o kill feed segue)
            self.errors += 1
            self.error = f"{type(exc).__name__}: {exc}"
        finally:
            self.seconds += time.perf_counter() - t0

    def end_frame(self) -> None:
        """Fim do quadro: com a marca de ``GRID_MIN`` em ``GRID_FRAME_TILES`` telas, o card de cada uma."""
        strong, t, self._frame = self._frame, self._t, []
        if len(strong) < GRID_FRAME_TILES or self.reader is None:
            return
        t0 = time.perf_counter()
        try:
            for index, tile, score, k in strong:
                self._read(t, index, tile, score, len(strong), k)
        except Exception as exc:        # noqa: BLE001
            self.errors += 1
            self.error = f"{type(exc).__name__}: {exc}"
        finally:
            self.seconds += time.perf_counter() - t0

    def _read(self, t: float, index: int, tile: np.ndarray, score: float, tiles: int, k: int) -> None:
        st = self.tiles[index]
        per = self._per.setdefault((k, index), {"lidos": 0, "achar": 0, "sem": 0, "nicks": Counter()})
        if per["lidos"] >= GRID_READS_PER_TILE or max(per["nicks"].values(), default=0) >= GRID_STOP_SAME:
            return
        if st["card"] is None:
            if self.find_left <= 0 or per["achar"] >= GRID_FIND_PER_TILE:
                return
            self.find_left -= 1
            per["achar"] += 1
            self.finds += 1
            st["card"] = find_card(self.reader, tile)
            if st["card"] is None:
                return
        watching, text, nota, crop = read_card(self.reader, tile, st["card"])
        per["lidos"] += 1
        self.read += 1
        self.records.append({"t": round(float(t), 2), "tela": index, "marca": round(score, 3), "telas_marca": tiles,
                             "watching": watching, "texto": text, "nota": round(nota, 3)})
        if crop.size and len(self.crops) < MAX_CROPS:
            x0, y0 = card_boxes(st["card"])["card"][:2]
            self.crops.append((len(self.records) - 1, crop, (int(round(x0)), int(round(y0)))))
        if watching:
            per["sem"] = 0
            per["nicks"][card_player(text)[0] or feedocr.canon(text)] += 1
        else:
            per["sem"] += 1
            if per["sem"] >= GRID_CARD_MISS:    # o card aprendido não é o desta transmissão
                st["card"], per["sem"] = None, 0

    def to_dict(self) -> dict:
        """O que vai para ``leituras.json.gz`` (``kills.replay_grade``): os ``candidatos`` (hora do
        banner), os contadores (``quadros``: telas da grade olhadas; ``janela``: dentro das janelas;
        ``lidos``: cards lidos; ``detector``: chamadas do detector do OCR; ``cauda``: segundos de vídeo
        decodificados só para o replay), as ``telas`` (o card aprendido e o tamanho de cada uma),
        ``marcas`` ([t, tela, nota] a partir de ``GRID_KEEP``) e ``leituras`` (t, tela, marca,
        ``telas_marca`` (telas do quadro com a marca de ``GRID_MIN``), watching ([texto, nota] ou None),
        texto e nota do nick)."""
        self.end_frame()
        out = {"versao": 1, "candidatos": [round(b, 2) for b in self.candidates], "quadros": self.frames,
               "janela": self.window, "lidos": self.read, "detector": self.finds, "cauda": round(self.tail_s, 1),
               "segundos": round(self.seconds, 1),
               "telas": {str(i): {"card": s["card"], "tam": list(s["tam"])} for i, s in sorted(self.tiles.items())},
               "marcas": self.marks, "leituras": self.records}
        if self.errors:
            out["erros"], out["erro"] = self.errors, self.error
        return out

    def crop_arrays(self) -> dict | None:
        """Os recortes para o ``replay_cartoes.npz``, nas chaves da grade: ``grade_cartoes`` (n, h, w),
        cada um no canto de cima à esquerda de um fundo preto do tamanho do maior (as telas têm cards
        de tamanhos diferentes), com o ``grade_tamanho`` (h, w) dele, a ``grade_leitura`` (índice em
        ``kills.replay_grade.leituras``) e a ``grade_origem`` (x, y) na tela 1080p; None sem nenhum."""
        if not self.crops:
            return None
        h = max(c.shape[0] for _, c, _ in self.crops)
        w = max(c.shape[1] for _, c, _ in self.crops)
        out = np.zeros((len(self.crops), h, w), np.uint8)
        for n, (_, c, _) in enumerate(self.crops):
            out[n, :c.shape[0], :c.shape[1]] = c
        return {"grade_cartoes": out,
                "grade_tamanho": np.array([c.shape[:2] for _, c, _ in self.crops], np.int32),
                "grade_leitura": np.array([i for i, _, _ in self.crops], np.int32),
                "grade_origem": np.array([o for _, _, o in self.crops], np.int32)}


def near_ours(text: str, who: str | None = None) -> bool:
    """O texto é o nick do jogador ``who`` mal lido ("Hotaneoa.1ooY", "Hotancolid.M80" para o
    Hotancold)? O pedaço antes do ponto a até ``GRID_NEAR_OURS`` de diferenças do nick dele (com até
    2 letras a mais). Sem ``who``, de qualquer um dos 5 (só para a nota de por que ficou "?")."""
    t = feedocr.canon(text or "")
    head = re.split(r"[.,]", t)[0]
    for name, base in feedocr.BASES.items():
        if who is not None and name != who:
            continue
        k = max(1, round(GRID_NEAR_OURS * len(base)))
        if feedocr._lev(head[:len(base) + 2], base) <= k or feedocr._lev(head[:len(base)], base) <= k:
            return True
    return False


def grid_defuser(reads: list[dict], lo: float, hi: float, died=()) -> tuple[str | None, str]:
    """(jogador, nota) de quem desativou pelas leituras do card na grade em (``lo``, ``hi``]: só as com
    a linha "WATCHING", a marca da tela de ``GRID_MIN`` e o quadro com a marca em ``GRID_FRAME_TILES``
    telas. O nome só sai com o mesmo jogador em ``GRID_MIN_READS`` leituras de ``GRID_MIN_TILES``
    telas, nenhuma leitura de outro dos nossos, ``GRID_SHARE`` das leituras com cara de nick (ele mal
    lido fora da conta, ``near_ours``) e ele vivo no feed; (None, por que não) senão."""
    per_tile: dict[int, Counter] = {}
    nicks = []                                  # textos com cara de "nick.tag" que não são um dos 5
    for r in reads:
        if not (lo < float(r.get("t", -1e9)) <= hi) or float(r.get("marca") or 0) < GRID_MIN:
            continue
        if int(r.get("telas_marca") or 0) < GRID_FRAME_TILES or not r.get("watching"):
            continue
        who, _ = card_player(r.get("texto", ""))
        if who:
            per_tile.setdefault(r.get("tela"), Counter())[who] += 1
        elif OTHER_NICK.search(feedocr.canon(r.get("texto", ""))):
            nicks.append(r.get("texto", ""))
    ours: Counter = Counter()
    tiles: dict[str, set] = {}
    for tela, c in per_tile.items():
        for who, n in c.items():
            ours[who] += n
            tiles.setdefault(who, set()).add(tela)
    if not ours:
        others = sum(not near_ours(text) for text in nicks)
        return None, "replay (grade): nick de adversário" if others else "replay (grade) não visto"
    (best, n), *rest = ours.most_common()
    # o adversário: todo nick que não é o próprio ``best`` mal lido
    others = sum(not near_ours(text, best) for text in nicks)
    total = sum(ours.values()) + others
    if rest or n < GRID_MIN_READS or n < GRID_SHARE * total or len(tiles[best]) < GRID_MIN_TILES:
        return None, ("replay (grade): leituras divididas ou poucas ("
                      + ", ".join(f"{w} {c} em {len(tiles[w])} {'tela' if len(tiles[w]) == 1 else 'telas'}"
                                  for w, c in ours.most_common())
                      + (f", outros {others}" if others else "") + ")")
    if best in died:
        return None, f"replay (grade): {best}, mas ele morreu no feed"
    return best, f"pelo card WATCHING do replay na grade ({n} de {total} leituras, {len(tiles[best])} telas)"


DISAGREES = "conferir: o replay dá o "       # na nota do round em que o nome já posto e o do replay não são o mesmo


def apply_grid(maps, replay: dict | None) -> None:
    """Põe o nome de quem desativou no round ganho com a desativação nossa sem dono (``(None,
    "defuse")``) e o lado DEF firme (``cause.for_decision``; a tela única aceita o lado não lido, mas
    na grade o replay de um round de ataque mostra outro jogador): o jogador do card lido no replay
    da grade (``grid_defuser``), com ``RoundKills.objective_note`` dizendo de onde veio o nome, ou por
    que ficou "?". Nunca troca um nome: onde já há nome, só anota se o replay dá o mesmo jogador ou outro
    (``DISAGREES``, para conferir): a troca pelo nome do replay foi medida e errou um round nas lives separadas
    para medir. O nome que as próprias provas da tela desmentem já chega aqui "?" (``objective._icon_doubt``).
    Sem leituras gravadas (análise antiga, sem a chave ``kills.replay_grade``), nada muda."""
    from .cause import DEF, for_decision
    from .objective import DEFUSE

    reads = (replay or {}).get("leituras")
    if not reads:
        return
    banners = sorted(e.t_start for m in maps for e in list(m.rounds) + list(getattr(m, "discarded", []))
                     if not e.placeholder)
    for match in maps:
        for ev in match.rounds:
            rk = getattr(ev, "kills", None)
            if rk is None or ev.placeholder or not rk.objective or rk.objective[1] != DEFUSE:
                continue
            if ev.result != "W" or for_decision(ev)[1] != DEF:
                continue
            who, note = grid_defuser(reads, ev.t_start, _window_end(match, ev, banners), rk.died)
            named = rk.objective[0]
            if named is None:
                if who is not None:
                    rk.objective, rk.objective_note = (who, DEFUSE), note
                else:
                    rk.objective_note = f"{rk.objective_note}; {note}" if rk.objective_note else note
            elif who is not None:
                note = f"confirmado {note}" if who == named else f"{DISAGREES}{who}, {note}"
                rk.objective_note = f"{rk.objective_note}; {note}" if rk.objective_note else note


def grid_summary(maps, replay: dict | None) -> str:
    """Uma linha para o log: rounds candidatos, quadros com a marca, cards lidos e os rounds de
    desativação com nome pelo replay da grade."""
    replay = replay or {}
    rounds = [ev for m in maps for ev in m.rounds
              if "replay na grade" in getattr(getattr(ev, "kills", None), "objective_note", "")
              or "replay (grade)" in getattr(getattr(ev, "kills", None), "objective_note", "")]
    named = [ev for ev in rounds if ev.kills.objective_note.startswith("pelo card WATCHING do replay na grade")]
    agreed = [ev for ev in rounds if "confirmado pelo card WATCHING do replay na grade" in ev.kills.objective_note]
    against = [ev for ev in rounds if DISAGREES in ev.kills.objective_note]
    text = (f"{len(replay.get('candidatos', []))} rounds candidatos, {len(replay.get('marcas', []))} telas com a "
            f"marca em {replay.get('janela', 0)} olhadas, {replay.get('lidos', 0)} cards lidos "
            f"({replay.get('detector', 0)} buscas do card, {replay.get('cauda', 0.0):.0f} s de vídeo a mais, "
            f"{replay.get('segundos', 0.0):.0f} s); nome de quem desativou em {len(named)} de "
            f"{len(rounds) - len(agreed) - len(against)} rounds de desativação sem nome"
            + (f"; o replay confirma o nome em {len(agreed)}" if agreed else "")
            + (f"; o replay dá outro nome em {len(against)}" if against else ""))
    if replay.get("erros"):
        text += f"; {replay['erros']} erro(s) na leitura do replay ({replay.get('erro', '')})"
    return text
