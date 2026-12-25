"""Os nicks do outro time pela tela do lobby, com a sigla (dica do analista, 24/12).

Antes de cada mapa os jogadores esperam na partida personalizada, e a tela mostra os dois times::

    BACK                     CUSTOM GAME | BOMB / MAPA / Day
    YOUR TEAM                                      ENEMY TEAM
    [? (@) Hotancold.100T  ]        [? (@) Aiden.SSG         ]
    [? (@) Kason.100T      ]        [? (@) Rival.SSG         ]
     ... até 5 de cada lado, e embaixo os lugares de quem só assiste

A letra é bem maior que a do kill feed: numa tela da grade o OCR do programa lê o nick inteiro. O kill feed continua dizendo
*qual* dos cinco é cada linha (``match``); o lobby dá a grafia. Cada partida descobre os nomes dela: aqui não há nenhuma lista
de nomes prontos, e o jogador que troca de nick de um vídeo para outro sai com o nick do dia.

- **Quem é do outro time.** Enquanto a sala enche, os jogadores caem em qualquer coluna (o GMZ debaixo de "ENEMY TEAM", o
  adversário debaixo de "YOUR TEAM"). Então quem é nosso nunca é adversário, esteja onde estiver (``ours``), e o que vale é o
  fim do lobby, com os dois times já separados: nesse ponto a coluna onde estão os nossos é a nossa.
- **Quando procurar.** De trás para a frente, a partir de ``BEFORE_BANNER_S`` antes do primeiro banner do mapa, em pedaços de
  ``CHUNK_S``, só com os quadros-chave (a tela é parada), até achar o lobby e ler os últimos segundos dele (``LobbyNames``).
- **Confirmado** (``MapNames.complete``) são 5 nomes, na coluna que não é a nossa, cada um com a mesma leitura em duas telas
  (ou em duas imagens, se a tela é larga). Fora disso os nomes lidos saem como estão, sem o "confirmado".

É leitura à parte: nada do W/L, do remake, dos bans e das kills usa isto, e um erro qualquer aqui só vira um aviso no registro.
Vai para ``leituras.json.gz`` (``KEY``) e, com um recorte pequeno do lobby, para o ``FILE``.
"""

from __future__ import annotations

import re
import time
from collections import Counter
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from .feedocr import _lev
from .killfeed import NAMES
from .lobby import BACK, CUSTOM_GAME, _matches

KEY = "lobby_nomes"                 # em ``ScanStats.readings``
SHOTS_KEY = "lobby_fotos"           # os recortes, até ``readings.save``
FILE = "lobby_fotos.npz"
FORMAT = 1
TEAM = 5

# ---- a tela
BAND = (0.14, 0.86)                 # a parte da tela lida (frações da altura): dos títulos aos lugares de quem assiste
OCR_W = 1300                        # largura da tela para o OCR (a mesma da busca do lobby, ``lobby.OCR_WIDTHS``)
MIN_W = 380                         # tela mais estreita que isso não é lida: o OCR troca letras
ENEMY, OURS = ("ENEMYTEAM", "EQUIPEINIMIGA"), ("YOURTEAM", "SUAEQUIPE")
# Medidas em frações de D, a distância da borda esquerda do título da esquerda à borda direita do título da direita
# (telas de 523 a 1274 px de D, com e sem a imagem esticada):
NICK_LEFT, NICK_RIGHT = 0.0165, -0.3146      # onde começa o nick: à direita do título esquerdo; à esquerda da borda direita
LINE_X = (-0.035, 0.075)                     # onde pode começar a linha do OCR (às vezes ele pega o desenho antes do nick)
NICK_W = 0.325                               # até o microfone
PITCH = (0.040, 0.064)                       # de uma linha à outra (a imagem esticada muda a altura)
FIRST = 1.15                                 # do título à 1ª linha, em passos
ROW_TOL = 0.28                               # a linha do OCR fica a até tanto da linha do lobby (em passos)
ALONE = 0.70                        # a linha que só o reconhecedor achou (o detector do OCR passou por cima dela) vale com esta nota
LOOKS = ((0.30, 0.0), (0.26, 0.0), (0.30, 26.0))     # as leituras de cada linha: meia-altura do recorte (em passos; justo, a letra
#                                            fica maior) e quanto ele é alargado (vezes passo/D: na imagem espremida, mais)
GAP = 0.55                                   # vão sem tinta que acaba o nick (em passos): o que vem depois é marca d'água

# ---- o teste barato, só pela imagem (as bordas horizontais das 10 linhas), antes do OCR
LOOK_SIZE, LOOK_EDGE, LOOK_MIN, LOOK_SURE = (160, 90), 60, 0.50, 0.55
SAME = 1.6                          # diferença média de cinza até onde duas imagens da mesma tela são a mesma

# ---- os nomes
NICK = re.compile(r"[A-Za-z][A-Za-z0-9._-]{2,14}\Z")     # as regras do nick da Ubisoft: 3 a 15, começando com letra
YOU = "you"                         # o próprio jogador, com o nome escondido ("modo streamer"): é um dos nossos
FINAL_S = 14.0                      # o fim do lobby: as leituras dos últimos segundos dele
AGREE = 2                           # telas diferentes com a mesma leitura que confirmam a grafia
SHARE = 0.6                         # ... e que fração das leituras do nick ela tem que ser
SURE_W = 600                        # tela mais estreita que isto não confirma nada: o OCR repete o mesmo erro nas letras pequenas
WIDE_W = 760                        # duas imagens da MESMA tela só confirmam com esta largura (a grade de 4): na de 5 o erro se
#                                     repete de um quadro para o outro ("RivaLSSG" duas vezes, com a tela real reduzida a 626)
DOUBLED = 0.2                       # fração das leituras com a letra dobrada que basta para valer ela
THIN_END = "ilLIjJt1"               # letra que, no fim do nick, se junta com o ponto da sigla ("Mili.oL" sai "MiLoL")
SOLO_W = 1000                       # numa imagem só, vale a leitura igual nas duas vezes se a tela tem esta largura ou mais

# ---- a ligação com o kill feed (``match``): custo de 0 (a leitura é o nick) a 1 (nada a ver)
LOOKALIKE = ("a e o c s", "u v n r", "n h m w", "f t l r i", "b 8 6 3 h r", "5 s 8 6 3", "g 9 q y", "z 2 s 7", "d a o q", "k x h", "j i l", "p f r")
SOFT, GAP_COST, THIN_COST, THIN = 0.4, 0.75, 0.45, "li.j-_"     # letra parecida; letra a mais ou a menos; e das finas
JOINED = {("rr", "m"), ("rn", "m"), ("nn", "m"), ("ln", "m"), ("nl", "m"), ("rl", "n"), ("lr", "n"), ("ll", "u"), ("ll", "n"),
          ("jj", "u"), ("lj", "u"), ("vv", "w"), ("cl", "d"), ("fl", "h"), ("lc", "k"), ("lt", "u")}      # duas letras lidas como uma
SAME_COST = 0.2                     # duas leituras do mesmo nick no lobby
TAG_W = 0.25                        # a sigla é a mesma nos cinco: não diz qual deles é
EXTRA = 0.3                         # cada letra lida fora do nick (o ícone da arma, o vizinho)
WORST = 0.8                         # uma leitura embaralhada pesa no máximo isto
MATCH_MAX, MATCH_GAP = 0.28, 0.18   # o melhor até aqui, e o segundo a esta distância ou mais

# ---- a busca
BEFORE_BANNER_S = 120.0             # do fim do lobby ao banner do 1º round passam pelo menos ban, preparação e ação: de 166 a 528 s
BACK_S = 600.0                      # em 33 mapas de 16 lives de treino (``BACK_S`` é até onde se volta)
ROUND_S = 230.0                     # ... e mais isso por round sem banner antes do primeiro lido
CHUNK_S = 32.0
AFTER_PREVIOUS_S = 5.0              # depois do último banner do mapa anterior
MAX_KEYFRAME_S = 6.0                # quadros-chave mais espaçados que isso: lê o vídeo normalmente
STEP_S = 2.0
MAX_READS = 24                      # leituras (OCR) por mapa
MAX_SECONDS = 30.0                  # tempo por mapa: a busca para e fica com o que leu
LIVE_SECONDS = 55.0                 # ... e pela live toda (o que um mapa não gastou fica para os outros)
SHOTS = 2                           # recortes guardados por mapa
SHOT_W = 640


# ---------------------------------------------------------------- textos

def clean(text: str) -> str:
    """O nick no texto do OCR: sem espaços, e sem o desenho do lado esquerdo lido como símbolo."""
    text = text.replace("。", ".").replace("．", ".").replace("，", ".").replace(",", ".").replace(":", ".").replace("：", ".")
    text = re.sub(r"[^A-Za-z0-9._-]", "", text)
    return re.sub(r"\.{2,}", ".", text).strip("._-")


def key(nick: str) -> str:
    """O nick para comparar: minúsculas, sem o que o OCR troca (0 e o; 1, i e l) e só letras e algarismos."""
    return re.sub(r"[^a-z0-9]", "", nick.lower().translate(str.maketrans("01i|", "olll")))


def stem(nick: str) -> str:
    """O nick sem a sigla do time ("Aiden.SSG" -> "Aiden"; "A_Star_2309.SSG" -> "A_Star_2309")."""
    head, dot, tag = nick.rpartition(".")
    return head if dot and len(head) >= 2 and 1 <= len(tag) <= 6 else nick


_OURS = tuple(key(n) for n in NAMES)
_OUR_TAG = key("100T")


def ours(nick: str) -> bool:
    """É um dos nossos? O nick sem a sigla é o de um deles, com qualquer sigla (Kason.SSG, Hotancold.M80); com letra trocada
    pelo OCR ("SpiTz.10T"), só com a nossa sigla no fim."""
    whole = key(nick)
    if key(stem(nick)) in _OURS + (YOU,) or whole in _OURS:
        return True
    if any(nick.lower().startswith(n.lower()) and re.fullmatch(r"[A-Z0-9]{2,5}", nick[len(n):]) for n in NAMES):
        return True                                         # o OCR não viu o ponto: "HotancoldM80", "KasonSSG"
    for n in range(len(_OUR_TAG) + 1, 1, -1):
        base, tag = whole[:-n], whole[-n:]
        if _lev(tag, _OUR_TAG) <= 1 and any(_lev(base, o) <= (1 if len(o) < 6 else 2) for o in _OURS):
            return True
    return False


def _single(text: str) -> str:
    """O texto sem as letras dobradas ("Handyy" -> "Handy"), que é como o OCR às vezes o lê."""
    return re.sub(r"(.)\1+", r"\1", text)


def same_nick(a: str, b: str) -> bool:
    """Duas leituras do mesmo nick? (sem contar a sigla, que é igual nos cinco; "GitySSG" é "Gity.SSG" sem o ponto)"""
    x, y = key(stem(a)), key(stem(b))
    if x == y or key(a) == key(b):
        return True
    if (stem(a) == a) != (stem(b) == b) and _lev(key(a), key(b)) <= 1:
        return True                                         # um deles sem o ponto ("MambaSF" e "Mamba.5F")
    n = min(len(x), len(y))
    return n >= 4 and (_lev(x, y) <= (1 if n < 8 else 2) or max(reading_cost(a, b), reading_cost(b, a)) <= SAME_COST)


# ---------------------------------------------------------------- uma tela

@lru_cache(maxsize=1)
def _molds() -> np.ndarray:
    with np.load(Path(__file__).parent / "assets" / "lobby_linhas.npz") as data:
        return data["moldes"].astype(np.float32)


def looks_like(tile: np.ndarray) -> float:
    """Quanto a imagem parece o lobby (0 a 1), só pelas bordas horizontais das linhas dos dois times. Nas telas de treino o
    lobby dá 0,55 a 0,85; o resto quase sempre menos de 0,48, e às vezes (escadas, corrimões) até 0,65: quem decide é o OCR dos
    títulos (``read``)."""
    gray = cv2.cvtColor(tile, cv2.COLOR_BGR2GRAY) if tile.ndim == 3 else tile
    small = cv2.resize(gray, LOOK_SIZE, interpolation=cv2.INTER_AREA).astype(np.float32)
    edge = cv2.GaussianBlur(np.abs(cv2.Sobel(small, cv2.CV_32F, 0, 1, ksize=3)), (0, 0), 0.8)
    edge = np.minimum(edge, LOOK_EDGE)[14:82, 18:146]
    return max(float(cv2.matchTemplate(edge, m, cv2.TM_CCOEFF_NORMED).max()) for m in _molds())


@dataclass
class Screen:
    """O lobby numa tela: os textos lidos em cada linha de cada coluna."""
    t: float
    tile: int
    w: int
    enemy: str                                      # a coluna do título "ENEMY TEAM": "left" ou "right"
    rows: dict = field(default_factory=dict)        # (coluna, linha 0 a 4) -> [(texto, nota), ...]
    box: tuple = ()                                 # o pedaço da tela com os nomes (x0, y0, x1, y1), para o recorte
    grid: tuple = ()                                # (x do nick à esquerda, à direita, altura da 1ª linha, passo, D), em pontos da tela
    times: int = 1                                  # quadros com esta mesma imagem

    def name(self, spot) -> str:
        """O nick da linha: a leitura de maior nota entre as que podem ser um nick."""
        texts = [(score, text) for text, score in self.rows[spot] if NICK.match(text)]
        return max(texts)[1] if texts else ""

    def to_dict(self) -> dict:
        return {"t": round(float(self.t), 2), "tela": int(self.tile), "w": int(self.w), "deles": self.enemy, "vezes": self.times,
                "linhas": [[side[0], int(k), [[text, round(float(score), 3)] for text, score in texts]]
                           for (side, k), texts in sorted(self.rows.items())]}

    @staticmethod
    def from_dict(data: dict) -> "Screen":
        side = {"l": "left", "r": "right"}
        return Screen(float(data["t"]), int(data["tela"]), int(data["w"]), data["deles"],
                      {(side[s], int(k)): [(str(a), float(b)) for a, b in texts] for s, k, texts in data["linhas"]},
                      times=int(data.get("vezes", 1)))


def _grid(ys: list[float], title: float, d: float) -> tuple[float, float] | None:
    """(altura da 1ª linha, passo) da lista de cada time, pelas linhas achadas pelo OCR."""
    if not ys:
        return None
    best = None
    for pitch in np.linspace(PITCH[0] * d, PITCH[1] * d, 33):
        for off in np.linspace(-0.25, 0.25, 11):
            first = title + (FIRST + off) * pitch
            rel = (np.asarray(ys) - first) / pitch
            k = np.round(rel)
            fit = (np.abs(rel - k) <= ROW_TOL) & (k >= 0) & (k < TEAM)
            if not fit.any():
                continue
            cost = (-int(fit.sum()), float(np.abs(rel - k)[fit].mean()) + 0.2 * abs(off))
            if best is None or cost < best[0]:
                best = (cost, first, pitch)
    return best and (best[1], best[2])


def _ink_end(gray: np.ndarray, pitch: float) -> int | None:
    """Onde acaba o nick no recorte da linha (None sem letra nenhuma): no primeiro vão sem tinta."""
    base, top = float(np.median(gray)), float(np.percentile(gray, 99.5))
    if top - base < 40:
        return None
    ink = np.flatnonzero((gray > base + 0.45 * (top - base)).sum(axis=0) > 0)
    if not len(ink):
        return None
    jump = np.flatnonzero(np.diff(ink) > GAP * pitch)
    return int(ink[jump[0]] if len(jump) else ink[-1])


def read(reader, tile: np.ndarray, t: float = 0.0, index: int = 0) -> Screen | None:
    """Os nicks dos dois times numa tela do lobby (uma tela da grade ou a tela cheia); None se não é o lobby."""
    h, w = tile.shape[:2]
    if w < MIN_W or h < 120:
        return None
    y0 = int(BAND[0] * h)
    scale = OCR_W / w
    band = cv2.resize(tile[y0:int(BAND[1] * h)], None, fx=scale, fy=scale,
                      interpolation=cv2.INTER_CUBIC if scale > 1 else cv2.INTER_AREA)
    lines = reader.ocr(band)
    titles: dict[str, tuple] = {}
    marks = 0
    for line in lines:
        x = line.cx / OCR_W
        if _matches(line.text, BACK) and x < 0.25 or _matches(line.text, CUSTOM_GAME) and 0.3 < x < 0.65:
            marks += 1
            continue
        for who, words in (("enemy", ENEMY), ("ours", OURS)):
            if _matches(line.text, words) and not (0.4 < x < 0.6):
                titles.setdefault(who, (line, "left" if x < 0.5 else "right"))
    if not marks or len(titles) < 2 or titles["enemy"][1] == titles["ours"][1]:
        return None
    left, right = sorted((titles["enemy"][0], titles["ours"][0]), key=lambda line: line.cx)
    d = right.right - left.left
    title = ((left.top + left.bottom) + (right.top + right.bottom)) / 4
    if d < 0.45 * OCR_W or abs((left.top + left.bottom) - (right.top + right.bottom)) > 0.05 * d:
        return None
    starts = {"left": left.left + NICK_LEFT * d, "right": right.right + NICK_RIGHT * d}
    found: list[tuple[str, float, str, float]] = []
    for line in lines:
        y = (line.top + line.bottom) / 2
        if not title + 0.6 * PITCH[0] * d < y < title + (FIRST + TEAM - 0.4) * PITCH[1] * d:
            continue
        for side, x in starts.items():
            if LINE_X[0] * d <= line.left - x <= LINE_X[1] * d:
                found.append((side, y, clean(line.text), float(line.score)))
    out = Screen(float(t), int(index), int(w), titles["enemy"][1])
    grid = _grid([y for _, y, _, _ in found], title, d)
    if grid is None:
        grid = (title + FIRST * 0.0555 * d, 0.0555 * d)
    first, pitch = grid
    for side, y, text, score in found:
        k = round((y - first) / pitch)
        if 0 <= k < TEAM and abs((y - first) / pitch - k) <= ROW_TOL and text:
            out.rows.setdefault((side, k), []).append((text, score))
    # as outras leituras: cada linha recortada do começo ao fim do nick, só com o reconhecedor (sem o desenho da esquerda)
    for side, x in starts.items():
        for k in range(TEAM):
            known = (side, k) in out.rows
            if not known and len(found) < TEAM - 1:
                continue                                   # poucas linhas para saber onde está esta
            yc = first + k * pitch
            ys = [y for s, y, _, _ in found if s == side and abs(y - yc) <= ROW_TOL * pitch]
            yc = float(np.mean(ys)) if ys else yc
            c0, c1 = int(max(0, x - 0.004 * d)), int(x + NICK_W * d)
            for half, wide in LOOKS:
                row = band[int(max(0, round(yc - half * pitch))):int(round(yc + half * pitch)) + 1, c0:c1]
                if row.shape[0] < 8 or row.shape[1] < 20:
                    continue
                end = _ink_end(cv2.cvtColor(row, cv2.COLOR_BGR2GRAY), pitch)
                if end is None:
                    continue
                row = row[:, :min(row.shape[1], end + max(4, int(0.15 * pitch)))]
                if wide:                    # alargado, a letra dobrada não some ("Handyy")
                    row = cv2.resize(row, None, fx=float(np.clip(wide * pitch / d, 1.1, 1.6)), fy=1.0, interpolation=cv2.INTER_CUBIC)
                text, score = reader.recognize(row)
                text = clean(text)
                if text and (known or score >= ALONE and NICK.match(text)):
                    out.rows.setdefault((side, k), []).append((text, float(score)))
    top, low = title - 0.6 * pitch, first + (TEAM - 0.4) * pitch
    out.grid = (starts["left"] / scale, starts["right"] / scale, first / scale + y0, pitch / scale, d / scale)
    out.box = (max(0, int((left.left - 0.06 * d) / scale)), max(0, int(top / scale) + y0),
               min(w, int((right.right + 0.06 * d) / scale)), min(h, int(low / scale) + y0))
    return out


# ---------------------------------------------------------------- os nomes de um mapa

@dataclass
class Player:
    """Um jogador que não é nosso, com tudo o que foi lido dele."""
    votes: Counter = field(default_factory=Counter)     # grafia -> quantas leituras
    weight: Counter = field(default_factory=Counter)    # ... e a soma das notas
    images: dict = field(default_factory=dict)          # ... e as imagens, {(t, tela): (largura da tela, as duas leituras são ela?)}
    seen: list = field(default_factory=list)            # (t, tela, está na coluna dos nossos?, (lado, linha)) de cada tela

    def add(self, screen: Screen, texts: list[tuple[str, float, bool]]) -> None:
        """As leituras (texto, nota, pode confirmar?) do jogador numa imagem."""
        for text, score, firm in texts:
            self.votes[text] += 1
            self.weight[text] += score
            images = self.images.setdefault(text, {})
            if firm:
                images[screen.t, screen.tile] = (screen.w, [a for a, *_ in texts].count(text) > 1)

    def spelling(self) -> str:
        return max(self.votes, key=lambda s: (self.votes[s], self.weight[s], s))

    def move(self, text: str, to: str) -> None:
        """As leituras ``text`` contam para ``to``, sem confirmar (a imagem não disse ``to``)."""
        self.votes[to] += self.votes.pop(text)
        self.weight[to] += self.weight.pop(text)
        self.images.pop(text)
        self.images.setdefault(to, {})

    def tidy(self) -> None:
        """Os tropeços certos do OCR: o ponto que ele não vê ("GitySSG" conta para "Gity.SSG"), a sigla com uma letra trocada
        numa leitura ("Rival.SG") e a letra dobrada que ele
        junta ("Handy.FaZe" conta para "Handyy.FaZe", se a dobrada foi lida mais de uma vez: ele come letra, não inventa)."""
        for text in [s for s in self.votes if "." not in s]:
            full = [s for s in self.votes if "." in s and s.replace(".", "") == text and self.votes[s] * 2 >= self.votes[text]]
            if len(full) == 1:
                self.move(text, full[0])
        tags = Counter()
        for text, n in self.votes.items():
            tags[_tag(text)] += n
        tag = max(tags, key=lambda s: (tags[s], s))
        for text in [s for s in self.votes if _tag(s) and _tag(s) != tag and len(tag) >= 2]:
            if _lev(key(_tag(text)), key(tag)) <= 1:
                self.move(text, f"{stem(text)}.{tag}")
        total = sum(self.votes.values())
        for text in sorted(self.votes, key=len):
            full = [s for s in self.votes if len(s) > len(text) and _single(s) == _single(text)
                    and self.votes[s] >= max(2, DOUBLED * total)]
            if full:
                self.move(text, max(full, key=lambda s: (self.votes[s], len(s), s)))

    @staticmethod
    def _agree(images: dict) -> bool:
        """Estas imagens bastam para confirmar o que se leu nelas? Duas telas diferentes, ou duas imagens de uma tela larga."""
        return (len({tile for (_, tile), (w, _) in images.items() if w >= SURE_W}) >= AGREE
                or sum(w >= WIDE_W for w, _ in images.values()) >= AGREE)

    def nick(self) -> tuple[str, bool]:
        """(a grafia, se está confirmada): a mais lida; sem maioria, letra por letra entre as leituras do mesmo tamanho."""
        text, total = self.spelling(), sum(self.votes.values())
        images = self.images[text]
        if self.votes[text] >= SHARE * total and (self._agree(images) or any(w >= SOLO_W and twice for w, twice in images.values())):
            return text, True
        size = Counter()
        for s, n in self.votes.items():
            size[len(s)] += n
        long = max(size, key=lambda n: (size[n], n))
        group = [s for s in self.votes if len(s) == long]
        letters, sure = [], size[long] >= SHARE * total
        for i in range(long):
            count, weight, where = Counter(), Counter(), {}
            for s in group:
                count[s[i]] += self.votes[s]
                weight[s[i]] += self.weight[s]
                where.setdefault(s[i], {}).update(self.images[s])
            letter = max(count, key=lambda c: (count[c], weight[c], c))
            letters.append(letter)
            sure &= self._agree(where[letter]) and count[letter] >= SHARE * size[long]
        voted = "".join(letters)
        return (voted, sure) if NICK.match(voted) else (text, False)


def _tag(nick: str) -> str:
    return nick[len(stem(nick)) + 1:]


def _tail(text: str, common: str, near: bool = False) -> int:
    """Quantas letras do fim de ``text`` (sem ponto) são a sigla ``common``; 0 se não são. ``near``: com uma letra errada."""
    best = min(((_lev(key(text[-n:]), common), abs(n - len(common)), n)
                for n in range(max(2, len(common) - 1), len(common) + 2) if len(text) - n >= 2), default=(9, 9, 0))
    return best[2] if best[0] <= (1 if near and len(common) >= 3 else 0) else 0


def team_tag(screens: list[list[str]]) -> tuple[str, str]:
    """A sigla do time e a chave dela, pelos nicks de cada tela ("" se não há 3 na mesma tela com o mesmo final). O OCR perde o
    ponto nas telas pequenas ("cyberFaZe"): basta uma leitura com ele para saber onde a sigla começa. Escrita como a maioria."""
    tags = {key(_tag(n)) for names in screens for n in names if len(key(_tag(n))) >= 2}
    count = {t: (max(sum(key(_tag(n)) == t or not _tag(n) and _tail(n, t) > 0 for n in names) for names in screens),
                 sum(key(_tag(n)) == t for names in screens for n in names)) for t in tags}
    common = max(count, key=lambda t: (count[t], t), default="")
    if not common or count[common][0] < 3:
        return "", ""
    spelled = Counter()
    for n in (n for names in screens for n in names):
        if key(_tag(n)) == common:
            spelled[_tag(n)] += 1
        elif not _tag(n) and _tail(n, common) == len(common):
            spelled[n[-len(common):]] += 1
    return max(spelled, key=lambda s: (spelled[s], s)), common


def retag(text: str, tag: str, common: str) -> str:
    """A leitura com a sigla do time escrita como a dos outros e com o ponto que o OCR não viu. A sigla diferente mesmo (um
    jogador emprestado) fica como está."""
    if not tag:
        return text
    if _tag(text):
        return f"{stem(text)}.{tag}" if key(_tag(text)) == common else text
    n = _tail(text, common, near=True)
    base = text[:-n].rstrip("._-") if n else ""
    return f"{base}.{tag}" if len(base) >= 2 else text


def _firm(read_as: str, text: str) -> bool:
    """A leitura pode confirmar a grafia? A que ganhou o ponto de volta só vota se o nick acaba em letra fina ou L: ali o OCR junta o
    fim do nick com o ponto ("Mili.oL" sai "MiLoL")."""
    return bool(_tag(read_as)) or not _tag(text) or stem(text)[-1] not in THIN_END


@dataclass
class MapNames:
    """Os adversários de um mapa pelo lobby antes dele."""
    names: list = field(default_factory=list)       # os nicks, com a sigla
    sure: list = field(default_factory=list)        # de cada nick: a grafia está confirmada?
    complete: bool = False                          # os 5, confirmados
    t: float | None = None                          # a hora da última leitura do lobby
    others: list = field(default_factory=list)      # quem passou pelo lobby e não estava mais no fim (nem é nosso)
    screens: list = field(default_factory=list)     # ``Screen``

    def candidates(self) -> list[str]:
        return list(self.names) + [n for n in self.others if n not in self.names]


def _our_side(screen: Screen) -> str | None:
    """A coluna dos nossos nesta tela, quando os times já estão separados: 3 ou mais nossos nela e nenhum na outra."""
    mine = Counter(side for side, k in screen.rows if ours(screen.name((side, k))))
    side = max(mine, key=mine.get, default=None)
    return side if side and mine[side] >= 3 and sum(mine.values()) == mine[side] else None


def players(screens: list[Screen]) -> list[Player]:
    """Os jogadores que não são nossos nessas telas. Dois nicks da mesma tela são dois jogadores, por mais parecidos que
    sejam; entre telas, o mesmo nick é o que se parece (``same_nick``)."""
    out: list[Player] = []
    spots = {id(s): [spot for spot in sorted(s.rows) if s.name(spot) and not ours(s.name(spot))] for s in screens}
    tag, common = team_tag([[s.name(spot) for spot in spots[id(s)]] for s in screens])
    for screen in sorted(screens, key=lambda s: (-s.w, -s.t)):
        mine = _our_side(screen)
        used: set[int] = set()
        for spot in spots[id(screen)]:
            name = retag(screen.name(spot), tag, common)
            rank = sorted((0 if key(p.spelling()) == key(name) else 1 + reading_cost(p.spelling(), name), i)
                          for i, p in enumerate(out) if i not in used and same_nick(p.spelling(), name))
            if rank:
                i = rank[0][1]
            else:
                i = len(out)
                out.append(Player())
            used.add(i)
            texts = [(retag(text, tag, common), score, _firm(text, retag(text, tag, common)))
                     for text, score in screen.rows[spot] if NICK.match(text)]
            out[i].add(screen, [x for x in texts if same_nick(x[0], name)])
            out[i].seen.append((screen.t, screen.tile, mine is not None and spot[0] == mine, spot))
    for p in out:
        p.tidy()
    return out


def _join_rows(people: list[Player], now: list[Screen]) -> list[Player]:
    """O nick lido tão mal que virou um jogador por tela ("Mili.oL": MILoL, MLoL, MnOL): todas as telas mostram o outro time na
    mesma ordem, então quem está sempre na mesma linha, em telas diferentes e sem grafia confirmada, é um só. Sai em dúvida."""
    spots = [{(t, tile): spot for t, tile, _, spot in p.seen} for p in people]
    here = {(s.t, s.tile) for s in now}
    out: list[tuple[Player, dict]] = []
    for p, mine in zip(people, spots):
        rows = {spot for at, spot in mine.items() if at in here}
        twin = next((q for q, other in out if len(rows) == 1 and not set(mine) & set(other)
                     and {spot for at, spot in other.items() if at in here} == rows and not (p.nick()[1] or q.nick()[1])), None)
        if twin is None:
            out.append((p, mine))
            continue
        twin.votes.update(p.votes)
        twin.weight.update(p.weight)
        for text, images in p.images.items():
            twin.images.setdefault(text, {}).update(images)
        twin.seen += p.seen
        next(other for q, other in out if q is twin).update(mine)
    return [p for p, _ in out]


def decide(screens: list[Screen]) -> MapNames:
    """Os adversários do mapa: os que estão no fim do lobby (``FINAL_S``), do lado que não é o nosso."""
    screens = [s for s in screens if s.rows]
    if not screens:
        return MapNames()
    last = max(s.t for s in screens)
    # a última imagem de cada tela no fim do lobby (a tela que saiu dele antes não conta quem entrou depois)
    final = [s for s in screens if last - s.t <= FINAL_S]
    newest = {tile: max(s.t for s in final if s.tile == tile) for tile in {s.tile for s in final}}
    now = [s for s in final if s.t == newest[s.tile]]
    sided = [s for s in now if _our_side(s) is not None]
    everyone = players(screens)
    if len(everyone) > TEAM:
        everyone = _join_rows(everyone, now)
    names, others, sure = [], [], []
    for p in everyone:
        text, ok = p.nick()
        at_end = {(t, tile): mine for t, tile, mine, _ in p.seen}
        there = [at_end[s.t, s.tile] for s in now if (s.t, s.tile) in at_end]
        if there and not (sided and sum(there) * 2 > len(there)):
            names.append(text)
            sure.append(ok)
        elif sum(p.votes.values()) >= AGREE:
            others.append(text)
    complete = all(sure) and len(names) == TEAM and bool(sided)
    return MapNames(names, sure, complete, last, others, screens)


# ---------------------------------------------------------------- a ligação com o kill feed

def _soft() -> dict[tuple[str, str], float]:
    pairs = {}
    for group in LOOKALIKE:
        letters = group.split()
        pairs.update({(a, b): SOFT for a in letters for b in letters if a != b})
    return pairs


_SOFT = _soft()


def _fold(text: str) -> str:
    return re.sub(r"[^a-z0-9._-]", "", text.lower().translate(str.maketrans("01|!", "olll"))).replace("i", "l")


@lru_cache(maxsize=65536)
def reading_cost(nick: str, text: str) -> float:
    """Quanto a leitura ``text`` do kill feed se afasta do nick: 0 é igual, 1 não tem nada dele. O nick pode estar no meio do
    texto (o recorte da linha pega o ícone da arma), e a sigla pesa pouco: ela é a mesma no time todo."""
    base = _fold(stem(nick))
    name, text = base + _fold(nick[len(stem(nick)):]), _fold(text)
    if not base:
        return 1.0
    before, row = None, [EXTRA * j for j in range(len(text) + 1)]
    for i, a in enumerate(name):
        weight = 1.0 if i < len(base) else TAG_W
        gap = weight * (THIN_COST if a in THIN else GAP_COST)
        new = [row[0] + gap]
        for j, b in enumerate(text):
            swap = 0.0 if a == b else _SOFT.get((a, b), 1.0)
            extra = weight * (THIN_COST if b in THIN else GAP_COST)
            best = min(row[j] + weight * swap, row[j + 1] + gap, new[j] + extra)
            if before is not None and (name[i - 1] + a, b) in JOINED:
                best = min(best, before[j] + weight * SOFT)
            if j and (text[j - 1] + b, a) in JOINED:
                best = min(best, row[j - 1] + weight * SOFT)
            new.append(best)
        before, row = row, new
    return min(1.0, min(c + EXTRA * (len(text) - j) for j, c in enumerate(row)) / len(base))


def pick(costs: dict[str, float], top: float = MATCH_MAX, gap: float = MATCH_GAP) -> tuple[str, float]:
    """(o nome de menor custo, a folga para o segundo); "?" se nenhum chega perto ou se dois brigam. Serve para qualquer
    custo na mesma escala (``reading_cost``, ou a distância da imagem do grupo ao nome desenhado)."""
    rank = sorted((cost, name) for name, cost in costs.items())
    if not rank:
        return "?", 0.0
    room = rank[1][0] - rank[0][0] if len(rank) > 1 else 1.0 - rank[0][0]
    return (rank[0][1] if rank[0][0] <= top and room >= gap else "?"), round(room, 3)


def match(readings, names) -> tuple[str, float]:
    """Qual dos nomes do lobby é este grupo de linhas do kill feed: (nome, folga), ou ("?", folga) na dúvida. ``readings``: os
    textos lidos do nick em cada recorte do grupo, ou pares (texto, nota). Quem não estava no lobby (entrou depois) fica longe
    dos cinco e sai "?": nunca vira outro por falta de opção."""
    texts = [(r, 1.0) if isinstance(r, str) else (r[0], float(r[1])) for r in readings]
    texts = [(t, max(0.05, w)) for t, w in texts if len(_fold(t)) >= 2]
    if not texts or not names:
        return "?", 0.0
    total = sum(w for _, w in texts)
    return pick({n: sum(w * min(WORST, reading_cost(n, t)) for t, w in texts) / total for n in names})


# ---------------------------------------------------------------- a busca no vídeo

class LobbyNames:
    """Procura o lobby antes de cada mapa e lê os nicks. Nunca levanta: um erro vira um aviso (``error``)."""

    def __init__(self, path, reader, *, max_height: int, make_tracker, frames=None, interval=None, log=print, on_progress=None):
        from . import video

        self.path, self.reader, self.max_height, self.make_tracker = path, reader, max_height, make_tracker
        self.frames = frames or video.iter_frames
        self.interval = interval or video.keyframe_interval
        self.log, self.on_progress = log, on_progress
        self.maps: dict[int, MapNames] = {}
        self.shots: list[tuple[int, float, int, np.ndarray]] = []       # (mapa, hora, tela, recorte)
        self.seconds, self.reads, self.looked = 0.0, 0, 0
        self.limit = MAX_SECONDS                # do mapa da vez
        self.error = ""

    def run(self, maps, *, start: float = 0.0, end: float | None = None) -> dict[int, MapNames]:
        t0 = time.time()
        todo = windows(maps, start, end)
        for i, (number, lo, hi) in enumerate(todo):
            self.limit = min(MAX_SECONDS, (LIVE_SECONDS - (time.time() - t0)) / (len(todo) - i))
            if self.on_progress is not None:
                self.on_progress(100.0 * i / len(todo), "nomes no lobby")
            try:
                self.maps[number] = self._map(number, lo, hi)
            except Exception as exc:        # noqa: BLE001 (os nomes do lobby são só um campo a mais: a análise segue)
                self.error = f"{type(exc).__name__}: {exc}"
        unify(self.maps)
        self.seconds += time.time() - t0
        return self.maps

    def _map(self, number: int, lo: float, hi: float) -> MapNames:
        t0, reads0 = time.time(), self.reads
        gop = self.interval(self.path, lo, min(60.0, hi - lo))
        quick = gop is not None and gop <= MAX_KEYFRAME_S
        screens: list[Screen] = []
        kept: dict[tuple[float, int], np.ndarray] = {}
        found, b = False, hi
        while b > lo + 1 and time.time() - t0 < self.limit and self.reads - reads0 < MAX_READS:
            a = max(lo, b - CHUNK_S)
            tiles, tracker = [], None
            for t, frame in self.frames(self.path, 1.0 / STEP_S, start=a, end=b, max_height=self.max_height,
                                        keyframes_only=quick):
                if tracker is None:
                    tracker = self.make_tracker(frame)
                for tile in tracker.update(frame):
                    if tile.w < MIN_W or tile.h < 120:
                        continue
                    self.looked += 1
                    img = tile.crop(frame)
                    look = looks_like(img)
                    if look >= LOOK_MIN:
                        tiles.append((t, tile.id, img.copy(), look >= LOOK_SURE))
            before = len(screens)
            self._read(tiles, screens, kept, t0, reads0)
            if len(screens) > before:
                found = True
            names = decide(screens)
            # os 5 confirmados; ou o lobby acabou de aparecer e o pedaço de antes dele já foi visto também
            if names.complete or found and len(screens) == before:
                break
            if found and names.t is not None and names.t - a > 3 * FINAL_S:
                break
            b = a
        names = decide(screens)
        self._keep_shots(number, names, kept)
        return names

    def _read(self, tiles, screens: list[Screen], kept: dict, t0: float, reads0: int) -> None:
        """Lê as telas do pedaço, da última para a primeira (e só depois as que mal parecem o lobby); a imagem igual à já lida da
        mesma tela só conta mais uma vez."""
        seen: dict[int, list[tuple[np.ndarray, Screen | None]]] = {}
        for t, index, img, _ in sorted(tiles, key=lambda x: (not x[3], -x[0], x[1])):
            small = cv2.resize(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (240, 135), interpolation=cv2.INTER_AREA).astype(np.float32)
            twin = next((s for sig, s in seen.get(index, ()) if float(np.abs(sig - small).mean()) <= SAME), False)
            if twin is not False:
                if twin is not None:
                    twin.times += 1
                continue
            if self.reads - reads0 >= MAX_READS or time.time() - t0 >= self.limit:
                return
            self.reads += 1
            screen = read(self.reader, img, t, index)
            seen.setdefault(index, []).append((small, screen))
            if screen is not None:
                screens.append(screen)
                kept[screen.t, screen.tile] = img
            if len(screens) >= TEAM and decide(screens).complete:
                return

    def _keep_shots(self, number: int, names: MapNames, kept: dict) -> None:
        best = sorted((s for s in names.screens if (s.t, s.tile) in kept and s.box),
                      key=lambda s: (-len(s.rows), -s.t, -s.w))[:SHOTS]
        for s in best:
            x0, y0, x1, y1 = s.box
            crop = kept[s.t, s.tile][y0:y1, x0:x1]
            if crop.size and crop.shape[1] > SHOT_W:
                crop = cv2.resize(crop, (SHOT_W, max(1, round(crop.shape[0] * SHOT_W / crop.shape[1]))), interpolation=cv2.INTER_AREA)
            if crop.size:
                self.shots.append((number, s.t, s.tile, crop))

    # ------------------------------------------------------------ gravação

    def to_dict(self) -> dict:
        out = {"formato": FORMAT, "segundos": round(self.seconds, 1), "leituras": self.reads, "mapas": [
            {"mapa": int(n), "nomes": m.names, "certos": m.sure, "completo": m.complete, "t": None if m.t is None else round(m.t, 2),
             "outros": m.others, "telas": [s.to_dict() for s in m.screens]} for n, m in sorted(self.maps.items())]}
        if self.error:
            out["erro"] = self.error[:200]
        return out

    def shot_arrays(self) -> dict | None:
        """Os recortes, em jpg, para o ``FILE``."""
        if not self.shots:
            return None
        jpgs = [cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 88])[1].ravel() for *_, img in self.shots]
        return {"mapa": np.array([s[0] for s in self.shots], np.int32), "t": np.array([s[1] for s in self.shots], np.float64),
                "tela": np.array([s[2] for s in self.shots], np.int32),
                "tamanho": np.array([len(j) for j in jpgs], np.int64), "jpg": np.concatenate(jpgs)}

    def summary(self) -> str:
        text = "; ".join(f"mapa {n}: {', '.join(m.names) or 'lobby não achado'}{' (os 5)' if m.complete else ''}"
                         for n, m in sorted(self.maps.items()))
        return (text or "nenhum mapa") + (f" (erro: {self.error})" if self.error else "")


def windows(maps, start: float = 0.0, end: float | None = None) -> list[tuple[int, float, float]]:
    """(número do mapa, começo, fim) de onde o lobby de cada mapa pode estar no vídeo: do último banner do mapa anterior a
    ``BEFORE_BANNER_S`` antes do primeiro banner deste, sem voltar mais que ``BACK_S``."""
    out, previous = [], start
    for match in maps:
        real = [(k, ev) for k, ev in enumerate(match.rounds) if not ev.placeholder]
        if real:
            k, first = real[0]
            hi = first.t_start - BEFORE_BANNER_S
            if end is not None:
                hi = min(hi, end)
            lo = max(previous, first.t_start - BACK_S - ROUND_S * k)
            if hi - lo > 2:
                out.append((match.number, lo, hi))
            previous = max(ev.t_end for _, ev in real) + AFTER_PREVIOUS_S
    return out


# ---------------------------------------------------------------- das leituras gravadas

def from_readings(data: dict | None) -> dict[int, MapNames]:
    """Os nomes de cada mapa pelas leituras gravadas (``readings["lobby_nomes"]``), decididos de novo."""
    out = {}
    for m in (data or {}).get("mapas", []):
        out[int(m["mapa"])] = decide([Screen.from_dict(s) for s in m.get("telas", [])])
    return unify(out)


def load_shots(path) -> list[tuple[int, float, int, np.ndarray]]:
    """Os recortes do ``FILE``: (mapa, hora, tela, imagem)."""
    with np.load(path) as data:
        ends = np.cumsum(data["tamanho"])
        jpg = data["jpg"]
        return [(int(m), float(t), int(i), cv2.imdecode(jpg[b - n:b], cv2.IMREAD_COLOR))
                for m, t, i, n, b in zip(data["mapa"], data["t"], data["tela"], data["tamanho"], ends)]


def unify(found: dict[int, MapNames]) -> dict[int, MapNames]:
    """O mesmo jogador escrito de um jeito só na live toda: entre os nicks que só mudam no que o OCR troca (maiúscula, 0 e O, l e
    I), vale a grafia mais lida, somando os lobbies de todos os mapas."""
    votes: dict[str, Counter] = {}
    for m in found.values():
        for p in players(m.screens):
            for text, n in p.votes.items():
                votes.setdefault(key(text), Counter())[text] += n
        for name in m.names:
            votes.setdefault(key(name), Counter())[name] += 1
    best = {k: max(v, key=lambda s: (v[s], s)) for k, v in votes.items()}
    kinds = {k: len({n for m in found.values() for n in m.names if key(n) == k}) for k in best}
    for m in found.values():
        m.names = [best[key(n)] if kinds[key(n)] > 1 else n for n in m.names]
    return found


def roster(found: dict[int, MapNames], number: int) -> tuple[list[str], bool]:
    """(nicks candidatos do mapa ``number``, são os 5 deste mapa?). O vídeo quase sempre começa com o 1º mapa andando, sem o
    lobby dele: aí valem os do lobby mais perto, sem a garantia (o time pode ter trocado alguém)."""
    mine = found.get(number)
    if mine is not None and mine.names:
        return mine.candidates(), mine.complete
    near = sorted((abs(n - number), -n) for n, m in found.items() if m.names)
    return (found[-near[0][1]].candidates(), False) if near else ([], False)
