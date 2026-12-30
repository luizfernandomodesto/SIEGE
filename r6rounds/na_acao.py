"""O personagem de cada jogador nosso lido na barra de cima, na fase de ação (o ataque; na defesa, onde os cards falharam).

Regra do analista (22/12): no ataque a tela grande da escolha tem o nome dos jogadores e o personagem por escrito, "MAS VOCÊ
NUNCA DEVE CONFIAR NELA": durante a dronagem os atacantes ainda podem trocar. Os personagens travam a 3 segundos do fim da
dronagem ("OPERATORS LOCKED"); dali em diante valem os cinco ícones da parte de cima, ao lado do placar. Então a tela grande
só diz QUEM está em cada lugar (os nicks); QUAL personagem sai só destes ícones, com a fase de ação já começada.

1. A fase (``minute``): o relógio entre os dois números do placar. "2:xx" e "1:xx" só existem na fase de ação (a escolha e a
   dronagem têm menos de um minuto), e do "operators locked" até o fim do round os personagens são os mesmos: vale qualquer
   um desses momentos (analista, 23/12). Medido em 24 rounds de treino lidos do começo ao fim (12.761 leituras): a ordem dos
   ícones não muda em nenhuma tela até o fim do round, nem depois de o dono dela morrer, e lendo só depois dos primeiros 25
   segundos, ou só no "1:xx", saem os mesmos personagens. (Na dronagem a barra do ataque mostra a ARMA de cada um no lugar do
   personagem; ela volta ao personagem quando trava.)
2. Os ícones (``notes``): cada um dos cinco vira um recorte de tamanho padrão, comparado com os moldes
   (``assets/barra.npz``: o ícone oficial, desenhado como o jogo o põe na barra, e a média dos recortes das lives de treino), na cor
   e com uma folga de posição. O oficial é o que reconhece o personagem que ainda não apareceu no treino: o ícone puro, sobre um
   fundo liso, parecia-se só .78 com o da barra, e a Kali (KAL) saía Twitch ou Montagne nas lives de agosto; com o fundo em degradê, a
   cor borrada e o tamanho ajustados aos personagens que já têm recorte (um molde na barra escura e outro na clara), .95.
   O último ícone é o do dono da tela, e o jogo o destaca com um fundo claro (bem mais claro desde dezembro de 2025): o desenho
   branco e fino do Nomad (NOM) sumia nele, e a tela do próprio jogador dava outro personagem. Ele tem também os moldes com esse
   fundo. No ícone com a marca do defuser vale só a parte que ela não tampa (``marked``).
   O Doc (DOC) tem os dois desenhos, o antigo e o que o jogo passou a usar nas lives de dezembro: só com o antigo, o novo saía
   Caveira (CAV), Ela (ELA) ou, no lugar do dono da tela, Fenrir (FEN).
   ``ActionWatcher`` lê os primeiros ``READS`` quadros de cada tela em que a barra aparece, no começo da ação ou mais tarde (a
   tela tampada pelo TAB, que caiu e voltou...), e guarda a média da metade de maior nota.
3. Quem está em cada lugar: os ícones não têm nome. A ordem deles é a mesma dos cards da escolha naquela tela (o dono é o
   último), e não muda durante o mapa. Vale a ordem lida nos nicks da escolha do próprio round; sem ela, a de outro round do
   mapa.
4. A decisão (``choices``): as notas de todas as telas somadas por jogador, com cinco personagens diferentes. A tela em que
   os mesmos cinco estão noutra ordem (outra transmissão entrou no lugar, os nicks foram mal lidos) sai da conta se as outras são a maioria; senão, quem ficou em lugares diferentes sai em dúvida.
   Quem ficou em dúvida é olhado de novo sem as telas em que o ícone dele não se parece com ninguém (``_seen_well``).
"""

from __future__ import annotations

import itertools
import time
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from .donocard import NAMES as PLAYERS
from .icones import HALF, OWNER_SLOT, PITCH, SLOT0, SLOT_Y

MOLDS_FILE = Path(__file__).resolve().parent / "assets" / "barra.npz"
SIDES = ("atk", "def")

# --- O relógio (em ``GAP_PX`` px entre os dois números do placar) ------------------------------------------------------
GAP_PX = 200.0
CLOCK = (100, 44)                       # largura e altura do recorte, no meio dos dois números
DIGIT_AT = (0, 44, 0, 46)               # onde o 1º algarismo e os dois pontos são procurados (y0, y1, x0, x1)
CLOCK_MIN, CLOCK_GAP = 0.60, 0.15       # nota do algarismo e a folga para os outros dois

# --- Os ícones ---------------------------------------------------------------------------------------------------------
ICON = (24, 18)                         # largura e altura do molde (3/4 de cima do ícone: embaixo é a faixa colorida)
SHIFT = (4, 1)                          # folga de posição para cada lado (px do molde)
READS = 14                              # quadros lidos por tela em cada janela...
EVERY_S = 1.0                           # ... a até um por segundo
CLOCK_EVERY_S = 1.0                     # fora das janelas, o relógio de cada tela é olhado uma vez por segundo
MINUTE_S = 62.0                         # quanto dura cada minuto do relógio, com a folga da leitura
AGAIN_S = 45.0                          # a dronagem dura isto: duas ações nunca começam mais perto uma da outra
CONFIRM_S = 3.0                         # as primeiras ``MIN_READS`` leituras vêm seguidas, com no máximo isso entre elas: fora
MIN_READS = 3                           # disso foi um engano do relógio (e nos 3 segundos finais de um round ele vira "2.13")
GEO_FAR = 2.0                           # px: o placar achado longe de onde o relógio já foi lido nesta tela
KEEP_OPS = 12                           # personagens gravados por ícone e lado (os de maior nota)
# o defuser: a marca amarela (ou laranja, conforme as opções) tampa o canto de baixo do ícone de quem o carrega. A nota é a
# média da conta inteira e da conta sem esse canto (com ele, o Zofia do Lair TL 11/3 round 5 empatava com o Montagne). Com a
# marca à vista vale só a conta sem o canto: o Capitão (CAP), escuro, perdia até .20 de nota por causa dela
MARK_HIDES = (11, 12)                   # as linhas a partir desta e as colunas a partir desta, no molde
MARK_HSV = (6, 110, 130), (36, 255, 255)       # a cor da marca (matiz, saturação e brilho)
MARK_AT, MARK_REST = (12, 19, 18, 30), (2, 11, 4, 28)       # y0, y1, x0, x1 no recorte: o canto dela, e o alto do ícone
MARK_MIN, MARK_MORE = 0.12, 0.08        # a parte do canto com essa cor, e quanto ela passa da do alto (o Lion, LIO, é amarelo)
# A Amaru (AMA) só tinha o desenho oficial, e o ícone dela na barra dava 25 a 50 (e na tela da própria jogadora, 77 a 87): saía "?".
# Os moldes dela vieram dos recortes de 4 lives de treino. Ficam à parte porque as leituras gravadas têm as notas de antes deles, e o
# ``_always_first`` compara essas notas com os moldes que as fizeram (``_leads``)
NEWER = "_novo"
OWNER = "_dono"                         # os moldes que só valem para o ícone do dono da tela (``OWNER_SLOT``, o último)


@lru_cache(maxsize=1)
def molds() -> tuple[dict[str, np.ndarray], dict[str, tuple[list[str], np.ndarray, np.ndarray]]]:
    """(algarismo -> molde do relógio, lado -> (sigla de cada molde, os moldes normalizados, e sem o canto do defuser)). Os do
    lado mais ``OWNER`` são os do ícone do dono da tela: os de sempre e, depois deles, os que têm o destaque; no fim de cada
    parte, os do personagem que só ganhou recortes depois (``NEWER``)."""
    with np.load(MOLDS_FILE) as z:
        digits = {str(d): m.astype(np.float32) for d, m in zip(z["algarismos"], z["relogio"])}
        icons = {}
        for side in SIDES:
            for names in ((side,), (side, side + OWNER)):
                key, names = names[-1], [part for name in names for part in (name, name + NEWER) if part in z.files]
                rows = np.concatenate([z[name].reshape(len(z[name]), -1) for name in names]).astype(np.float32)
                icons[key] = ([str(c) for name in names for c in z[f"{name}_de"]], _norm(rows), _norm(rows[:, _uncovered()]))
    return digits, icons


def _newer(side: str) -> int:
    """Quantos dos moldes do lado (os últimos) são os que chegaram depois (``NEWER``)."""
    with np.load(MOLDS_FILE) as z:
        return len(z[f"{side}{NEWER}_de"]) if f"{side}{NEWER}_de" in z.files else 0


@lru_cache(maxsize=2)
def _stacked(owner: bool = False) -> tuple[np.ndarray, np.ndarray]:
    """Os moldes dos dois lados juntos (inteiros, e sem o canto do defuser)."""
    return tuple(np.concatenate([molds()[1][side + OWNER * owner][k] for side in SIDES]) for k in (1, 2))


@lru_cache(maxsize=1)
def _uncovered() -> np.ndarray:
    """Os valores do molde que a marca do defuser não tampa."""
    keep = np.ones((ICON[1], ICON[0], 3), bool)
    keep[MARK_HIDES[0]:, MARK_HIDES[1]:] = False
    return np.flatnonzero(keep)


def _norm(rows: np.ndarray) -> np.ndarray:
    rows = rows - rows.mean(axis=-1, keepdims=True)
    return rows / (np.linalg.norm(rows, axis=-1, keepdims=True) + 1e-6)


def clock_crop(top: np.ndarray, geo) -> np.ndarray:
    """O relógio (cinza) em tamanho padrão, na região de cima da tela (``icones.region``)."""
    ours, theirs, y, h = geo
    k = GAP_PX / (theirs - ours)
    m = np.float32([[k, 0, CLOCK[0] / 2 - k * (ours + theirs) / 2], [0, k, CLOCK[1] / 2 - k * (y + h / 2)]])
    return cv2.cvtColor(cv2.warpAffine(top, m, CLOCK, flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE),
                        cv2.COLOR_BGR2GRAY)


def minute(top: np.ndarray, geo) -> str:
    """O 1º algarismo do relógio na fase de ação, "2" ou "1": os personagens já travados. "" no resto (o "0" também é o da
    escolha e o da dronagem) e na dúvida."""
    y0, y1, x0, x1 = DIGIT_AT
    here = clock_crop(top, geo)[y0:y1, x0:x1].astype(np.float32)
    got = {d: float(cv2.matchTemplate(here, m, cv2.TM_CCOEFF_NORMED).max()) for d, m in molds()[0].items()}
    first, second = sorted(got, key=got.get, reverse=True)[:2]
    return first if first != "0" and got[first] >= CLOCK_MIN and got[first] - got[second] >= CLOCK_GAP else ""


def boxes(geo) -> list[tuple[int, int, int, int]]:
    """Os nossos 5 ícones (x0, y0, x1, y1), da esquerda para a direita (o 5º é o do dono). São as caixas do
    ``icones.slot_boxes`` sem o corte na borda: com a barra colada no alto da tela, a caixa cortada virava um ícone achatado, e
    saía outro personagem (SSG 8/30 Chalet)."""
    ours, theirs, y, h = geo
    g = theirs - ours
    y0, y1 = (int(round(y + k * h)) for k in SLOT_Y)
    return [(int(round(x - HALF * g)), y0, int(round(x + HALF * g)), y1)
            for x in (ours - g * (SLOT0 + PITCH * (4 - k)) for k in range(5))]


def icon_crop(top: np.ndarray, box) -> np.ndarray:
    """O ícone (sem a faixa de baixo) em ``ICON`` px, com a folga ``SHIFT`` em volta."""
    x0, y0, x1, y1 = box
    kx, ky = ICON[0] / (x1 - x0), ICON[1] / (0.75 * (y1 - y0))
    m = np.float32([[kx, 0, SHIFT[0] + kx * (0.5 - x0) - 0.5], [0, ky, SHIFT[1] + ky * (0.5 - y0) - 0.5]])
    return cv2.warpAffine(top, m, (ICON[0] + 2 * SHIFT[0], ICON[1] + 2 * SHIFT[1]), flags=cv2.INTER_CUBIC,
                          borderMode=cv2.BORDER_REPLICATE)


def marked(crop: np.ndarray) -> bool:
    """A marca do defuser está no canto deste ícone?"""
    color = cv2.inRange(cv2.cvtColor(crop, cv2.COLOR_BGR2HSV), *MARK_HSV) > 0
    here, rest = (float(color[y0:y1, x0:x1].mean()) for y0, y1, x0, x1 in (MARK_AT, MARK_REST))
    return here >= MARK_MIN and here > rest + MARK_MORE


def notes(crop: np.ndarray, owner: bool = False) -> dict[str, np.ndarray]:
    """Lado -> a nota de cada molde (a melhor posição) no recorte de um ícone. ``owner``: é o do dono da tela."""
    img = crop.astype(np.float32)
    w, h = ICON
    views = np.stack([img[dy:dy + h, dx:dx + w].ravel() for dy in range(2 * SHIFT[1] + 1) for dx in range(2 * SHIFT[0] + 1)])
    whole, bare = _stacked(owner)
    # (cv2.gemm, e não @: a conta é pequena, e a biblioteca de matrizes disputaria os núcleos com o resto da análise)
    clean = cv2.gemm(_norm(views[:, _uncovered()]), bare, 1, None, 0, flags=cv2.GEMM_2_T)
    both = (cv2.gemm(_norm(views), whole, 1, None, 0, flags=cv2.GEMM_2_T) + clean).max(axis=0) / 2
    first = len(molds()[1][SIDES[0] + OWNER * owner][0])
    # (só o ataque carrega o defuser)
    return {SIDES[0]: clean[:, :first].max(axis=0) if marked(crop) else both[:first], SIDES[1]: both[first:]}


class ActionWatcher:
    """Lê os cinco ícones do nosso time em cada tela na fase de ação, na passada do kill feed (``look`` para cada tela de cada
    quadro, com a região de cima e a geometria do ``icones.IconWatcher``).

    ``to_list``: uma linha por tela e fase de ação, [tela, 1ª hora, última hora, quadros lidos, o minuto do relógio na 1ª (2 ou
    1), {lado: para cada um dos 5 ícones, as ``KEEP_OPS`` maiores notas, [[sigla, centésimos], ...]}]."""

    def __init__(self):
        self.windows: list[dict] = []
        self._open: dict[int, dict] = {}           # tela -> a janela dela
        self._looked: dict[int, float] = {}        # tela -> a última hora em que o relógio dela foi olhado
        self._good: dict[int, tuple] = {}          # tela -> a geometria com que o relógio dela foi lido
        self.reads = 0
        self.errors = 0
        self.error = ""
        self.seconds = 0.0

    def began(self, index: int) -> float | None:
        """Quando os ícones começaram a ser lidos na última fase de ação desta tela (None sem nenhuma lida)."""
        now = self._open.get(index)
        return now["t0"] if now is not None and len(now["notes"]) >= MIN_READS else None

    def look(self, t: float, top: np.ndarray, geo, index: int) -> None:
        now = self._open.get(index)
        if now is not None and (t < now["t0"] or (len(now["notes"]) < MIN_READS and t - now["t1"] > CONFIRM_S)):
            now = None
        if now is not None and (t - now["t1"] < EVERY_S - 1e-3 or (len(now["notes"]) >= READS and t - now["t0"] <= MINUTE_S)):
            return
        if 0 <= t - self._looked.get(index, -1e9) < CLOCK_EVERY_S - 1e-3:
            return
        self._looked[index] = t
        t0 = time.perf_counter()
        try:
            here, geo, icons = self._clock(top, geo, index)
            if not here:
                return
            if now is not None and not _same_action(now["minute"], now["t0"], int(here), t):
                now = None
            if now is None:
                now = self._open[index] = {"tile": int(index), "minute": int(here), "t0": float(t), "notes": []}
                self.windows.append(now)
            if len(now["notes"]) >= READS:
                return
            now["t1"] = float(t)
            now["notes"].append(icons or read_icons(top, geo))
            if len(now["notes"]) >= MIN_READS:
                self._good[index] = geo
            self.reads += 1
        except Exception as exc:      # noqa: BLE001 (o personagem é só mais uma coluna: o kill feed segue)
            self.errors += 1
            self.error = f"{type(exc).__name__}: {exc}"
        finally:
            self.seconds += time.perf_counter() - t0

    def _clock(self, top: np.ndarray, geo, index: int) -> tuple[str, tuple, list | None]:
        """(``minute``, a geometria usada, os ícones se já foram lidos). O placar às vezes é achado no lugar errado (um número da
        imagem, os segundos do relógio): nessa hora vale o lugar em que o relógio desta tela já foi lido. Com o relógio legível
        nos dois (a largura da barra muda com a transmissão e o meio dela não), fica o lugar em que os ícones se parecem mais
        com algum personagem."""
        good = self._good.get(index)
        tries = [geo]
        if good is not None and max(abs(a - b) for a, b in zip(good, geo)) > GEO_FAR:
            tries = [good, geo]
        read = [(got, g) for g in tries for got in [minute(top, g)] if got]
        if len(read) < 2:
            return (*read[0], None) if read else ("", geo, None)
        both = [(got, g, read_icons(top, g)) for got, g in read]
        return max(both, key=lambda one: sum(max(float(by[side].max()) for side in SIDES) for by in one[2]))

    def to_list(self) -> list[list]:
        return [window_row(w["tile"], w["t0"], w["t1"], w["minute"], w["notes"]) for w in self.windows if w["notes"]]


def window_row(tile: int, t0: float, t1: float, minute0: int, frames: list) -> list:
    """Uma linha de ``ActionWatcher.to_list``; ``frames``: ``read_icons`` de cada quadro."""
    return [tile, round(t0, 2), round(t1, 2), len(frames), minute0,
            {side: [_top_ops(side + OWNER * (k == OWNER_SLOT), np.stack([frame[k][side] for frame in frames])) for k in range(5)]
             for side in SIDES}]


def read_icons(top: np.ndarray, geo) -> list[dict[str, np.ndarray]]:
    """``notes`` de cada um dos nossos cinco ícones."""
    return [notes(icon_crop(top, box), k == OWNER_SLOT) for k, box in enumerate(boxes(geo))]


def _same_action(minute0: int, t0: float, minute1: int, t1: float) -> bool:
    """O relógio em ``minute1`` na hora ``t1`` é da mesma fase de ação em que ele marcava ``minute0`` em ``t0``: ele só anda
    para trás, e cada minuto dura 60 s."""
    return minute1 <= minute0 and 0 <= t1 - t0 <= MINUTE_S * (minute0 - minute1 + 1)


def by_action(rows: list[list]) -> list[list[list]]:
    """As linhas de ``ActionWatcher.to_list``, em ordem de hora, separadas por fase de ação (a do round abandonado e a do que foi
    refeito).

    A tela que congela (a transmissão de quem caiu) continua mostrando "2:xx" depois de o minuto acabar, e parecia outra ação: no SSG
    5/21 Labs round 3 só ficavam ela e as telas da grade nova, e três personagens saíam "?". As outras telas dizem que não é: com
    elas, a "outra" ação teria começado segundos depois da primeira, sem tempo para uma escolha e uma dronagem no meio (``AGAIN_S``)."""
    out: list[list[list]] = []
    for row in sorted(rows, key=lambda row: row[1]):
        if out and _same_action(out[-1][0][4], out[-1][0][1], row[4], row[1]):
            out[-1].append(row)
        else:
            out.append([row])
    for i in range(len(out) - 1, 0, -1):
        if _latest_start(out[i]) - _latest_start(out[i - 1]) < AGAIN_S:
            out[i - 1] += out.pop(i)
    return out


def _latest_start(rows: list[list]) -> float:
    """O mais tarde que a fase de ação destas linhas pode ter começado: o "1:xx" vem um minuto depois."""
    return min(row[1] - (60.0 if row[4] == 1 else 0.0) for row in rows)


def _top_ops(side: str, frames: np.ndarray) -> list[list]:
    """As maiores notas de um ícone (``side``: o lado, mais ``OWNER`` no do dono da tela): a média da metade dos quadros em que ele
    mais se parece com alguém (o ícone que escureceu, porque o jogador morreu cedo, ou que ficou tampado sai da conta)."""
    best = np.argsort(-frames.max(axis=1), kind="stable")[:max(1, (len(frames) + 1) // 2)]
    mean = frames[best].mean(axis=0)
    ops: dict[str, float] = {}
    for code, note in zip(molds()[1][side][0], mean):
        ops[code] = max(ops.get(code, -1.0), float(note))
    return [[code, int(round(100 * note))] for code, note in sorted(ops.items(), key=lambda kv: -kv[1])[:KEEP_OPS]]


# ---------------------------------------------------------------------------- decisão

NOTE_MIN, GAP_MIN = 0.50, 0.03          # nota média do personagem nas telas, e quanto a melhor distribuição ganha da melhor com
                                        # outro personagem para o jogador
FEW = 2                                 # com até isso de telas a conta tem menos quadros diferentes, e a exigência é maior:
FEW_NOTE_MIN, FEW_GAP_MIN = 0.60, 0.05
LOW_NOTE, GAPS = 0.88, 3.0              # nota baixa pede folga maior (a nota mais 3 folgas): é o que segura o personagem novo no
                                        # jogo, ainda sem molde, que sairia como o mais parecido com ele. Moldes a mais o deixam mais
                                        # parecido com alguém: sobe junto com eles (com .85, 16,5% saíam com o nome de outro; com .88,
                                        # 14,5%, como antes dos moldes do dono; nenhuma das 3.400 respostas certas do treino se perde)
MOLDS_NOW, LOW_NOTE_THEN = 2, 0.85      # as leituras gravadas dizem os moldes com que foram feitas (2: com os do dono da tela). As de
                                        # antes não têm esses moldes a mais, e seguem com a nota de antes: com a de agora, o Nomad do
                                        # GMZ no SR 16/12 Border round 7 (.71 com .05 de folga: a tela dele mesmo lia .50) virava "?"
ORDER_GAP = 0.10                        # a tela está noutra ordem: quanto a melhor troca de lugar dos mesmos cinco ganha da ordem
                                        # dos cards nela (nas lives de treino, na ordem certa, nunca mais de 0,05)
CANDIDATES = 6                          # personagens testados por jogador
CLEAR, MIN_CLEAR = 60, 2                # quem ficou em dúvida: a tela em que o ícone dele não chega a ``CLEAR`` (centésimos) com nenhum
                                        # personagem sai da conta dele, se sobram ``MIN_CLEAR`` ou mais (``_seen_well``)
NEAT = 80                                # a tela nítida: a nota do 1º personagem do ícone do meio dela (a mediana dos cinco, em centésimos). Nas
                                        # lives de treino o 1º personagem do ícone está certo em 99,9% dos que passam de 80 e em 40% a 65% dos
                                        # que não chegam a 70: a tela apagada, ou com a barra fora do lugar, erra os cinco e não pode desmentir
                                        # duas nítidas (``_neat_only``)
# O personagem que só tem o molde do ícone oficial (``DRAWN`` moldes ou menos: nunca apareceu nas lives em que os moldes foram feitos)
# tira nota baixa mesmo quando é ele, uns 50 a 60, e a folga para os parecidos some: ver ``_always_first``
DRAWN = 2
FIRST_NEAR, FIRST_SEEN, FIRST_BEST = 2, 40, 60          # (centésimos) a distância do 1º lugar, a nota do 1º para a tela contar, e a da melhor tela
FIRST_TILES, FIRST_GAP = 3, 0.10
DOUBT = "?"


def low_note(data: dict) -> float:
    """A nota abaixo da qual a folga tem de ser maior, conforme os moldes com que as leituras (``kills.personagens``) foram feitas."""
    return LOW_NOTE if data.get("moldes", 1) >= MOLDS_NOW else LOW_NOTE_THEN


def choices(tiles: list[tuple[dict[int, str], list[list]]], strict: tuple[float, float] = (0.0, 0.0),
            low: float = LOW_NOTE) -> dict[str, str]:
    """Jogador -> sigla, ou ``DOUBT``. ``tiles``: de cada tela, (lugar -> jogador, as notas dos cinco ícones de um lado);
    ``strict``: a nota e a folga pedidas, se maiores que as de sempre. ``low``: ``low_note``.

    Cada tela mostra os cinco: a nota de um personagem para um jogador é a média das telas, e os cinco são diferentes."""
    lost = set()
    got = _joint(tiles, strict, low)
    away = [moved(people, icons, {who: code for who, (code, _) in got.items()}) for people, icons in tiles]
    if any(away):
        agree = [tile for tile, who in zip(tiles, away) if not who]
        if 2 * len(agree) > len(tiles):
            tiles, got = agree, _joint(agree, strict, low)
        else:
            lost = set().union(*away)
            got = {who: (code, sure and who not in lost) for who, (code, sure) in got.items()}
    out = {who: code if sure else DOUBT for who, (code, sure) in got.items()}
    for who in [who for who, code in out.items() if code == DOUBT and who not in lost]:
        code = _seen_well(tiles, who, strict)
        if code not in out.values():
            out[who] = code
    out = _neat_only(tiles, out, strict, low) if DOUBT in out.values() else out
    for who in [who for who, code in out.items() if code == DOUBT and who not in lost and strict == (0.0, 0.0)]:
        code = _always_first(tiles, who)
        if code not in out.values():
            out[who] = code
    return out


def neat(icons: list[list]) -> bool:
    """A tela se vê bem: o ícone do meio dela (pela nota) se parece mesmo com um personagem."""
    return float(np.median([icon[0][1] for icon in icons])) >= NEAT


def _neat_only(tiles, out: dict[str, str], strict: tuple[float, float], low: float) -> dict[str, str]:
    """Quem ficou em dúvida, só pelas telas nítidas (``neat``): a apagada e a que teve a barra achada fora do lugar dão uns 60 a 75 para o
    personagem errado nos cinco ícones, e uma só derrubava a conta de duas ou três telas boas que diziam o mesmo. As nítidas têm de ser
    ``MIN_CLEAR`` ou mais, com a exigência de sempre, e não podem desmentir ninguém que a conta de todas já sabia."""
    good = [tile for tile in tiles if neat(tile[1])]
    if not MIN_CLEAR <= len(good) < len(tiles):
        return out
    again = choices(good, strict, low)
    if any(DOUBT not in (code, again.get(who, DOUBT)) and again[who] != code for who, code in out.items()):
        return out
    return {who: again.get(who, DOUBT) if code == DOUBT else code for who, code in out.items()}


@lru_cache(maxsize=1)
def _leads() -> tuple[set[str], dict[tuple[str, str], float]]:
    """(os personagens que só têm o molde do ícone oficial, {(de verdade, outro): a parte da nota que o molde do personagem de verdade tem a mais
    que o do outro, no recorte dele}), pelos próprios moldes."""
    drawn, lead = set(), {}
    for side in SIDES:
        names, molds_of, _ = molds()[1][side]
        names = names[:len(names) - _newer(side)]
        at = {code: [i for i, name in enumerate(names) if name == code] for code in names}
        drawn |= {code for code, rows in at.items() if len(rows) <= DRAWN}
        for true, rows in at.items():
            for other, columns in at.items():
                if other != true:
                    alike = cv2.gemm(molds_of[rows], molds_of[columns], 1, None, 0, flags=cv2.GEMM_2_T)
                    lead[true, other] = 1.0 - float(alike.max(axis=1).mean())
    return drawn, lead


def _always_first(tiles, who: str) -> str:
    """O personagem sem recorte de live nos moldes (``_leads``), quando ele é o 1º, ou empata com o 1º, em todas as ``FIRST_TILES`` ou mais
    telas que mostram o ícone, e ninguém mais é.

    A Amaru (AMA) de verdade dá 50 no molde dela e 49 no do Capitão (CAP): parecia empate, e saía "?". Mas o Capitão de verdade passa a
    Amaru por 6 a 20 centésimos em toda tela: se fosse ele, o molde dele, que tem recortes de lives, estaria bem na frente. Então a folga é
    contada até o meio do caminho entre o que se vê e o que se veria se fosse o outro. Medido nas lives de treino (9.927 jogadores em rounds
    conferidos): sem o corte de ``DRAWN``, 8.173 respostas e nenhuma errada; com o personagem certo tirado das notas, ele responderia
    19% das vezes, e por isso só vale para quem não tem recorte (aí, 1%)."""
    seen = [dict(icons[k]) for people, icons in tiles for k, player in people.items() if player == who and icons[k][0][1] >= FIRST_SEEN]
    if len(seen) < FIRST_TILES or max(max(one.values()) for one in seen) < FIRST_BEST:
        return DOUBT
    drawn, lead = _leads()
    near = [code for code in seen[0] if all(one.get(code, -1) >= max(one.values()) - FIRST_NEAR for one in seen)]
    if len(near) != 1 or near[0] not in drawn:
        return DOUBT
    code = near[0]
    gaps = [np.mean([one[code] - one.get(other, min(one.values())) + lead.get((other, code), 0.0) * one[code] / 2 for one in seen])
            for other in {other for one in seen for other in one} - {code}]
    return code if min(gaps, default=0.0) >= 100 * FIRST_GAP else DOUBT


def _seen_well(tiles, who: str, strict: tuple[float, float]) -> str:
    """O personagem de quem ficou em dúvida, sem as telas em que o ícone dele não se parece com ninguém (tampado, escurecido, o
    desenho que some no fundo claro): a nota baixa delas derruba a média das telas em que ele se vê bem (Packer 17/12, Border round
    12: o Nomad com .67 a .77 em quatro telas e o lixo da quinta). As telas boas têm de ser ``MIN_CLEAR`` ou mais, todas com o mesmo
    personagem em primeiro, e a exigência é a de sempre (a maior, se só sobram ``FEW``)."""
    seen = [icons[k] for people, icons in tiles for k, player in people.items() if player == who]
    good = [icon for icon in seen if icon[0][1] >= CLEAR]
    if not MIN_CLEAR <= len(good) < len(seen) or len({icon[0][0] for icon in good}) > 1:
        return DOUBT
    if len(good) <= FEW:
        strict = max(strict[0], FEW_NOTE_MIN), max(strict[1], FEW_GAP_MIN)
    kept = [({k: player for k, player in people.items() if player != who or icons[k][0][1] >= CLEAR}, icons) for people, icons in tiles]
    code, sure = _joint(kept, strict).get(who, (DOUBT, False))
    return code if sure and code == good[0][0][0] else DOUBT


def _joint(tiles, strict: tuple[float, float], low: float = LOW_NOTE) -> dict[str, tuple[str, bool]]:
    """Jogador -> (sigla, se a nota e a folga bastam), pela soma das telas."""
    notes_of: dict[str, list[dict[str, float]]] = {}
    for people, icons in tiles:
        for k, who in people.items():
            notes_of.setdefault(who, []).append({code: note / 100 for code, note in icons[k]})
    who_all = [who for who in PLAYERS if who in notes_of]
    mean = {}
    for who in who_all:
        seen = notes_of[who]
        codes = {code for got in seen for code in got}
        mean[who] = {code: sum(got.get(code, min(got.values())) for got in seen) / len(seen) for code in codes}
    options = [sorted(mean[who], key=lambda code: (-mean[who][code], code))[:CANDIDATES] for who in who_all]
    ranked = [(sum(mean[who][code] for who, code in zip(who_all, combo)), combo)
              for combo in itertools.product(*options) if len(set(combo)) == len(combo)]
    if not who_all or not ranked:
        return {}
    ranked.sort(key=lambda r: (-r[0], r[1]))
    top, best = ranked[0]
    note_min, gap_min = (max(a, b) for a, b in zip(strict, (FEW_NOTE_MIN, FEW_GAP_MIN) if len(tiles) <= FEW else (NOTE_MIN, GAP_MIN)))
    out = {}
    for k, who in enumerate(who_all):
        second = next((total for total, combo in ranked if combo[k] != best[k]), top - 1.0)
        note, gap = mean[who][best[k]], top - second
        out[who] = best[k], note >= note_min and gap >= gap_min and note + GAPS * gap >= low
    return out


def moved(people: dict[int, str], icons: list[list], picks: dict[str, str]) -> set[str]:
    """Quem, nesta tela, está com o ícone de outro dos cinco: os mesmos personagens, com folga, noutra ordem."""
    here = [(k, who) for k, who in people.items() if who in picks]
    table = [[dict((c, n / 100) for c, n in icons[k]).get(picks[other], min(n for _, n in icons[k]) / 100) for _, other in here]
             for k, _ in here]
    total = {order: sum(row[i] for row, i in zip(table, order)) for order in itertools.permutations(range(len(here)))}
    best = max(total, key=lambda order: (total[order], order == tuple(range(len(here)))))
    if total[best] - total[tuple(range(len(here)))] < ORDER_GAP:
        return set()
    return {here[k][1] for k, i in enumerate(best) if i != k} | {here[i][1] for k, i in enumerate(best) if i != k}
