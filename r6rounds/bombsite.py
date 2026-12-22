"""A bomb do round (a coluna Bomb da planilha do analista), lida na tela dos jogadores.

O analista ensinou onde ela aparece (22/12):

- Defesa: "na defesa, o bomb sempre é mostrado na parte de baixo na seleção de personagens". Embaixo
  dos cinco cards há uma faixa "OBJECTIVE LOCATION" com um losango e as duas salas ("1F Bar /
  1F Gaming Room" = "(Chalet) Bar"). Antes de o time escolher, ela mostra "RANDOM", e a escolha pode
  mudar até o fim: vale o que as telas mostram por último. Na grade, o fim só é certo com duas telas mostrando
  a mesma bomb nele; com uma só (os outros já saíram dessa tela), a escolha ainda pode ter mudado depois, e a
  bomb sai "?" (CAG 11/4 Villa round 10: a única tela com a faixa dizia Trophy a 7 s do fim, e o round foi em Maps).
- Ataque: "aparece em todas as telas ao mesmo tempo no momento que spotamos o bomb, mas tem rounds que
  simplesmente não vamos conseguir spotar". É o aviso "BOMBS FOUND" no meio da tela, com o losango e as
  duas salas em amarelo (laranja na tela daltônica) por uns 5 s, em qualquer hora do round, desde a fase
  de drones. Round sem o aviso fica sem bomb: nunca se chuta.
- Round refeito no remake: vale a bomb do refeito, "nada dele conta" (o de antes).

Leitura sem OCR. O texto tem uns 5 px de altura na tela da grade (626 px de largura) e o OCR quase
nunca acerta; mas as respostas possíveis são só 4 por mapa, e um molde de cada uma (``assets/bombas.npz``:
as duas linhas DESENHADAS com uma fonte livre parecida, sem nenhum recorte de live) basta para dizer
qual é:

1. o losango amarelo ou laranja no lugar certo da tela é a porta (barata: um pedaço pequeno da tela). Na
   defesa, ele ainda tem que estar logo abaixo da fileira de cards (``donocard.plate_row``): no ataque a
   mesma faixa mostra os pontos de entrada, sem esse losango;
2. o recorte é normalizado pelo losango (o centro dele em ``ANCHOR``) e pela escala: na defesa, o passo
   entre os cards vale ``STEP_PX``; no ataque, a tela vale ``TILE_PX`` de largura e o tamanho do HUD de
   cada jogador é procurado em ``SCALES``;
3. a nota de cada bomb é a semelhança (NCC) das letras do recorte com o molde, com uma folga de
   ``SLACK`` px.

``BombWatcher`` olha todas as telas na passada do kill feed (que já lê o round inteiro, 2 quadros por
segundo) e grava em ``kills.bomba`` do leituras.json.gz as notas de todas as bombs; ``decide`` dá a bomb de
cada round a partir delas (``ev.bomb``; "" = não lida, ``DOUBT`` = vista, mas em dúvida), e a refação sem o
vídeo chama a mesma função.
"""

from __future__ import annotations

import time
from pathlib import Path

import cv2
import numpy as np

from .cause import ATK, DEF, for_decision

MOLDS_FILE = Path(__file__).resolve().parent / "assets" / "bombas.npz"

# mapa (o nome do programa) -> (nome na planilha, {bomb na planilha: as duas linhas na tela}). Os textos são os
# da lista "Objective can be found in one of these locations" da tela LOCATIONS do ataque
SITES = {
    "Bank": ("Bank", {"CEO": ("2F Executive Lounge", "2F CEO Office"), "Open Area": ("1F Staff Room", "1F Open Area"),
                      "Tellers": ("1F Tellers' Office", "1F Archives"), "Basement": ("B Lockers", "B CCTV Room")}),
    "Border": ("Border", {"Armory": ("2F Armory Lockers", "2F Archives"), "Bathroom": ("1F Bathroom", "1F Tellers"),
                          "Customs": ("1F Customs Inspections", "1F Supply Room"),
                          "Vents": ("1F Ventilation Room", "1F Workshop")}),
    "Chalet": ("Chalet", {"Master": ("2F Master Bedroom", "2F Office"), "Bar": ("1F Bar", "1F Gaming Room"),
                          "Dining": ("1F Kitchen", "1F Dining Room"),
                          "Garage": ("B Wine Cellar", "B Snowmobile Garage")}),
    "Clubhouse": ("Club", {"Gym": ("2F Gym", "2F Bedroom"), "CCTV": ("2F CCTV Room", "2F Cash Room"),
                           "Bar": ("1F Bar", "1F Stage"), "Church": ("B Church", "B Arsenal Room")}),
    "Consulate": ("Consulate", {"CEO": ("2F Consul Office", "2F Meeting Room"),
                                "Piano": ("1F Exposition Room", "1F Piano Room"),
                                "Tellers": ("B Servers", "1F Tellers"), "Garage": ("B Cafeteria", "B Garage")}),
    "Fortress": ("Fortress", {"Office": ("2F Bathroom", "2F Commander's Office"),
                              "Games": ("2F Dormitory", "2F Games Room"),
                              "Kitchen": ("1F Waiting Room", "1F Cafeteria"),
                              "Hammam": ("1F Hammam", "1F Sitting Room")}),
    "Kafe": ("Kafe", {"Bar": ("3F Bar", "3F Cocktail Lounge"), "Mining": ("2F Fireplace Hall", "2F Mining Room"),
                      "Reading": ("2F Reading Room", "2F Fireplace Hall"),
                      "Kitchen": ("1F Kitchen Service", "1F Kitchen Cooking")}),
    "Nighthaven Labs": ("Labs", {"CCTV": ("2F Command Center", "2F Servers"), "Kitchen": ("1F Kitchen", "1F Cafeteria"),
                                 "Storage": ("1F Storage", "1F Control Room"), "Basement": ("B Assembly", "B Tank")}),
    "Lair": ("Lair", {"Master": ("2F Master Office", "2F R6 Room"), "Bunks": ("1F Bunks", "1F Briefing"),
                      "Armory": ("1F Weapon Maintenance", "1F Armory"), "Basement": ("B Lab Support", "B Lab")}),
    "Villa": ("Villa", {"Maps": ("2F Aviator Room", "2F Games Room"), "Trophy": ("2F Trophy Room", "2F Statuary Room"),
                        "Kitchen": ("1F Kitchen", "1F Dining Room"), "Basement": ("B Art Storage", "B Old Office")}),
}
RANDOM = "RANDOM"               # a faixa da defesa antes de o time escolher a bomb
BOTTOM, CENTER = "D", "A"       # onde a leitura foi feita: a faixa embaixo dos cards (defesa), o aviso no meio (ataque)


def label(short: str, site: str) -> str:
    """"(Club) Bar": como o analista escreve na coluna Bomb."""
    return f"({short}) {site}"


def labels_of(map_name: str | None) -> list[str]:
    short, sites = SITES.get(map_name or "", ("", {}))
    return [label(short, site) for site in sites]


# --- O losango -----------------------------------------------------------------------------------------
MIN_TILE_W = 400
# as cores dele (matiz, saturação e brilho mínimos). Na faixa da defesa o fundo é cinza: amarelo ou laranja (a tela
# daltônica) numa busca só. No meio da tela o fundo é o jogo (parede marrom): uma cor de cada vez, mais fortes
COLORS = {BOTTOM: (((5, 110, 130), (36, 255, 255)),),
          CENTER: (((21, 150, 150), (35, 255, 255)), ((4, 110, 170), (17, 255, 255)))}
# (x, y, lado do losango, parte da caixa dele coberta): o centro em frações da largura e da altura da tela, o lado em
# fração da largura. Nas 1.198 faixas de treino, x 0,415-0,498 e y 0,712-0,876; nos avisos do ataque, x 0,455-0,475 (o
# nome comprido empurra para a esquerda) e y 0,357-0,388
PLACES = {BOTTOM: ((0.385, 0.525), (0.66, 0.91), (0.006, 0.022), (0.40, 0.92)),
          CENTER: ((0.410, 0.500), (0.320, 0.430), (0.012, 0.026), (0.40, 0.80))}
SQUARE = (0.65, 1.35)           # largura / altura da caixa
MAX_FOUND = 4                   # candidatos por tela (os maiores)
UNDER = (0.04, 0.26)            # na defesa, o centro dele abaixo das plaquinhas (em passos entre cards; 0,08 a 0,16)
LOOK_W = 640                    # a tela maior que isso tem o pedaço reduzido antes de procurar

# --- O recorte e a nota -------------------------------------------------------------------------------
ANCHOR = (16, 22)               # o centro do losango no recorte normalizado
CROP = (44, 176)
TEXT_X = 28                     # o texto começa depois do losango
STEP_PX = 240.0                 # defesa: o passo entre os cards vale isso (o texto fica com ~8 px)
TILE_PX = 1000.0                # ataque: a largura da tela vale isso vezes...
SCALES = (1.0, 1.06, 1.12, 1.18, 1.25)     # ... o tamanho do HUD (1,0 a 1,18 nas 10 telas dos 2 vídeos)
SLACK = 4
LETTERS_W = 15                  # "só letras": o cinza menos a média de 15 px na horizontal
# nota mínima e folga para a 2ª bomb do mesmo mapa. Defesa: nas telas de treino, 99% com nota >= 0,45 e folga
# >= 0,10. Ataque: 95% das telas com o aviso têm nota >= 0,43; sem o aviso, a maior foi 0,38
FLOOR = {BOTTOM: 0.32, CENTER: 0.42}
MARGIN = {BOTTOM: 0.06, CENTER: 0.08}
GOOD = 0.50                     # ataque: nota que confirma o tamanho do HUD da tela (``read``)
KEEP = {BOTTOM: 0.20, CENTER: 0.35}        # abaixo disso a leitura nem é gravada
OTHER_MAP = 0.12                # bomb de outro mapa melhor que isso acima: o mapa ou a leitura está errada

# --- A decisão ----------------------------------------------------------------------------------------
TIE = 2                         # centésimos: a mesma melhor bomb do último quadro (``BombWatcher._add``)
GAP_S = 1.6                     # leituras da mesma bomb até isso uma da outra: a mesma corrida
LAST_S = 6.0                    # defesa: as telas cuja última leitura é até isso antes da última de todas
LAG_S = 3.0                     # o atraso de uma tela da grade para a outra (a de abertura: mediana 1,0 s, p90 2,0 s)
MIN_BOTTOM = 2                  # leituras (quadros) da bomb na defesa
MIN_CENTER = 3                  # ... e no ataque (o aviso dura ~10 quadros em cada tela)
TOGETHER_S = 4.0                # o aviso nasce em todas as telas juntas (folga: a tela lida só no fim dele)
FULL_W = 1000                   # tela mais larga que isso: a live de uma tela só (ou a tela aberta grande, sem as outras)
RATIO = 3                       # a bomb com pelo menos tantas vezes as leituras da 2ª
SURE_TILES = 2                  # defesa, na grade: as telas que mostram a mesma bomb no fim da escolha (3 a 5 nos 23
                                # rounds de defesa dos vídeos de treino passados inteiros)
DOUBT = "?"                     # a bomb da defesa apareceu, mas não dá para saber qual ficou

_molds: dict | None = None


def molds() -> dict[str, tuple[list[str], list[np.ndarray]]]:
    """Os moldes de cada lugar (``BOTTOM``, ``CENTER``): (nomes, letras do molde sem a folga)."""
    global _molds
    if _molds is None:
        with np.load(MOLDS_FILE) as z:
            _molds = {place: ([str(n) for n in z[f"nomes_{place}"]],
                              [_letters(m)[SLACK:-SLACK, SLACK:-SLACK] for m in z[f"moldes_{place}"]])
                      for place in (BOTTOM, CENTER)}
    return _molds


def _letters(gray: np.ndarray) -> np.ndarray:
    g = cv2.GaussianBlur(gray.astype(np.float32), (0, 0), 0.6)
    return g - cv2.blur(g, (LETTERS_W, 1), borderType=cv2.BORDER_REFLECT)


def diamonds(tile: np.ndarray, place: str) -> list[tuple[float, float, np.ndarray]]:
    """(x, y, cor BGR) do centro de cada losango possível no lugar ``place`` da tela, do maior para o menor."""
    fx, fy, side, fill = PLACES[place]
    h, w = tile.shape[:2]
    x0, y0 = int(fx[0] * w), int(fy[0] * h)
    part = tile[y0:int(fy[1] * h), x0:int(fx[1] * w)]
    if part.shape[0] < 8 or part.shape[1] < 8:
        return []
    k = min(1.0, LOOK_W / w)
    if k < 1.0:
        part = cv2.resize(part, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(part, cv2.COLOR_BGR2HSV)
    lo, hi = max(3.0, side[0] * w * k), side[1] * w * k
    found = []
    for low, high in COLORS[place]:
        mask = cv2.inRange(hsv, low, high)
        if not mask.any():
            continue
        n, marks, stats, centers = cv2.connectedComponentsWithStats(mask, connectivity=4)
        for i in range(1, n):
            _, _, bw, bh, area = stats[i]
            if (lo <= bw <= hi and lo <= bh <= hi and fill[0] <= area / (bw * bh) <= fill[1]
                    and SQUARE[0] <= bw / bh <= SQUARE[1]):
                cx, cy = centers[i]
                found.append((int(area), x0 + (cx + 0.5) / k - 0.5, y0 + (cy + 0.5) / k - 0.5,
                              part[marks == i].mean(0)))
    found.sort(key=lambda f: -f[0])
    return [f[1:] for f in found[:MAX_FOUND]]


def _step(tile: np.ndarray, center: tuple[float, float]) -> float | None:
    """Defesa: o passo entre os cards, se o losango está logo abaixo da fileira deles."""
    from .donocard import plate_row

    row = plate_row(tile)
    if row is None:
        return None
    starts = [a for a, _ in row["plates"]]
    steps = [b - a for a, b in zip(starts, starts[1:])]
    step = float(np.median([s for s in steps if s < 1.5 * min(steps)]))     # (o card de quem caiu deixa um vão de 2)
    return step if UNDER[0] <= (center[1] - row["y"][1]) / step <= UNDER[1] else None


def crop_at(tile: np.ndarray, center: tuple[float, float], scale: float) -> np.ndarray:
    """O recorte normalizado (colorido): o losango em ``ANCHOR``, a tela vezes ``scale``."""
    h, w = CROP
    if scale < 0.7:        # tela cheia: reduz com média, senão o texto fino serrilha
        k = 2.0 * scale
        x0, y0 = int(max(0, center[0] - 40 / scale)), int(max(0, center[1] - 60 / scale))
        part = tile[y0:int(center[1] + 60 / scale), x0:int(center[0] + (w + 40) / scale)]
        small = cv2.resize(part, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
        kx, ky = small.shape[1] / part.shape[1], small.shape[0] / part.shape[0]
        center = ((center[0] - x0 + 0.5) * kx - 0.5, (center[1] - y0 + 0.5) * ky - 0.5)
        tile, scale = small, scale / k
    m = np.float32([[scale, 0, ANCHOR[0] - center[0] * scale], [0, scale, ANCHOR[1] - center[1] * scale]])
    return cv2.warpAffine(tile, m, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def like(crop: np.ndarray, color: np.ndarray) -> np.ndarray:
    """O quanto cada ponto tem a cor do losango (255 = igual). No ataque o texto tem a cor dele e o fundo é o jogo:
    numa parede clara o cinza das letras some (no exemplo do analista e no Lair, 141 de 141 telas com o aviso certas
    pela cor, 137 pelo cinza)."""
    d = crop.astype(np.float32) - np.asarray(color, np.float32)
    return 255.0 - np.minimum(255.0, np.sqrt((d * d).sum(axis=2)))


def scores(plane: np.ndarray, place: str) -> np.ndarray:
    """A nota (NCC das letras) de cada molde de ``place`` no recorte normalizado (cinza na defesa, ``like`` no
    ataque)."""
    img = _letters(plane)[:, TEXT_X:]
    return np.array([float(cv2.matchTemplate(img, m, cv2.TM_CCOEFF_NORMED).max()) for m in molds()[place][1]])


def read(tile: np.ndarray, place: str, huds: dict | None = None, index: int = 0) -> np.ndarray | None:
    """As notas de cada molde de ``place`` na tela; None se o lugar não mostra o losango da bomb.

    ``huds``: {tela: tamanho do HUD}, o de ``SCALES`` que leu o último aviso dela. Ele é tentado antes dos outros (o
    tamanho é uma opção do jogador, não muda no meio da live), e os outros só quando ele não dá uma nota boa."""
    best = None
    for x, y, color in diamonds(tile, place):
        if place == BOTTOM:
            step = _step(tile, (x, y))
            if step is None:
                continue
            tries = [(None, STEP_PX / step)]
        else:
            known = (huds or {}).get(index)
            tries = [(s, TILE_PX / tile.shape[1] * s) for s in sorted(SCALES, key=lambda s: (s != known, s))]
        for hud, scale in tries:
            crop = crop_at(tile, (x, y), scale)
            got = scores(like(crop, color) if place == CENTER else cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), place)
            if best is None or got.max() > best[0].max():
                best = (got, hud)
            if huds is not None and hud is not None and hud == huds.get(index) and got.max() >= GOOD:
                return got
    if best is None:
        return None
    if huds is not None and best[1] is not None and best[0].max() >= GOOD:
        huds[index] = best[1]
    return best[0]


class BombWatcher:
    """Lê a bomb em todas as telas, na passada do kill feed (``look`` para cada tela de cada quadro).

    ``runs``: as leituras seguidas da mesma tela com a mesma melhor bomb, [lugar, tela, 1ª hora, última hora,
    quadros, largura da tela, notas do quadro de maior nota (centésimos, na ordem de ``names``)]."""

    def __init__(self):
        self.runs: list[list] = []
        self._huds: dict[int, float] = {}
        self._open: dict[tuple[str, int], list] = {}       # (lugar, tela) -> a corrida de agora
        self.frames = 0
        self.reads = 0
        self.errors = 0
        self.error = ""
        self.seconds = 0.0

    def look(self, t: float, tile: np.ndarray, index: int) -> bool:
        """True se a tela mostra a faixa da bomb da defesa (a escolha de operador)."""
        shown = False
        if tile.shape[1] < MIN_TILE_W:
            return shown
        t0 = time.perf_counter()
        try:
            self.frames += 1
            for place in (BOTTOM, CENTER):
                got = read(tile, place, self._huds, index)
                if got is not None:
                    shown = shown or place == BOTTOM
                    self.reads += 1
                    self._add(place, index, float(t), tile.shape[1], got)
        except Exception as exc:      # noqa: BLE001 (a bomb é só mais uma coluna: o kill feed segue)
            self.errors += 1
            self.error = f"{type(exc).__name__}: {exc}"
        finally:
            self.seconds += time.perf_counter() - t0
        return shown

    def _add(self, place: str, index: int, t: float, w: int, got: np.ndarray) -> None:
        top = int(got.argmax())
        if got[top] < KEEP[place]:
            return
        notes = [int(round(100 * v)) for v in got]
        run = self._open.get((place, index))
        # (duas bombs com quase o mesmo texto em mapas diferentes empatam e se alternam na frente: a mesma corrida)
        if run is not None and t - run[3] <= GAP_S and run[6][top] + TIE >= max(run[6]):
            run[3], run[4] = round(t, 2), run[4] + 1
            if max(notes) > max(run[6]):
                run[6] = notes
            return
        run = [place, int(index), round(t, 2), round(t, 2), 1, int(w), notes]
        self._open[(place, index)] = run
        self.runs.append(run)

    def to_dict(self) -> dict:
        return {"nomes": {place: molds()[place][0] for place in (BOTTOM, CENTER)}, "corridas": self.runs}


# ---------------------------------------------------------------------------- decisão

def _site(run: list, names: list[str], wanted: list[str]) -> str | None:
    """A bomb da corrida entre as do mapa (``wanted``); "RANDOM" na faixa sem escolha; None na dúvida."""
    place, notes = run[0], dict(zip(names, run[6]))
    here = sorted(((notes.get(n, -100), n) for n in wanted + [RANDOM]), reverse=True)
    top, name = here[0]
    if top < 100 * FLOOR[place] or top - here[1][0] < 100 * MARGIN[place]:
        return None
    if max(notes.values()) - top > 100 * OTHER_MAP:
        return None
    return name


def _winner(votes: dict[str, int], least: int) -> str:
    ranked = sorted(votes.items(), key=lambda kv: -kv[1])
    if not ranked or ranked[0][1] < least or (len(ranked) > 1 and ranked[0][1] < RATIO * ranked[1][1]):
        return ""
    return ranked[0][0]


def last_shown(runs: list[list], sites: list[str | None]) -> str:
    """Defesa: a última bomb de cada tela, nas telas que ainda mostravam a faixa perto do fim dela. ``DOUBT`` quando
    a faixa foi lida e não dá para saber qual bomb ficou: uma tela só da grade, telas que discordam, ou o RANDOM até
    o fim."""
    last: dict[int, list] = {}          # tela -> [bomb, última hora, quadros seguidos dela, desde quando, tela cheia]
    for run, site in sorted(zip(runs, sites), key=lambda rs: rs[0][3]):
        if site is None:
            continue
        now = last.get(run[1])
        if now is not None and now[0] == site:
            now[1], now[2], now[4] = run[3], now[2] + run[4], run[5] >= FULL_W
        else:
            last[run[1]] = [site, run[3], run[4], run[2], run[5] >= FULL_W]
    votes: dict[str, int] = {}
    shown: dict[str, list[tuple[float, float]]] = {}        # os trechos das telas que mostram a bomb no fim
    full = set()
    for site, end, n, start, whole in last.values():
        if max(now[1] for now in last.values()) - end > LAST_S:
            continue
        # a escolha é a mesma para o time todo: outras telas que passaram a mostrar outra bomb no fim desta (com a folga
        # do atraso entre elas) e continuaram depois dela mostram que ela já tinha mudado
        newer: dict[str, int] = {}
        for other, until, count, since, _ in last.values():
            if other != site and since > max(start, end - LAG_S) and until > end:
                newer[other] = newer.get(other, 0) + count
        if max(newer.values(), default=0) >= MIN_BOTTOM:
            continue
        votes[site] = votes.get(site, 0) + n
        shown.setdefault(site, []).append((start, end))
        full |= {site} if whole else set()
    if sum(votes.values()) < MIN_BOTTOM:
        return ""
    name = _winner(votes, MIN_BOTTOM)
    return name if name not in ("", RANDOM) and (name in full or _together(shown[name]) >= SURE_TILES) else DOUBT


def _together(spans: list[tuple[float, float]]) -> int:
    """Quantas telas mostraram a bomb na mesma hora, no máximo: a tela que muda de tamanho na grade ganha outro número, e
    as duas, uma depois da outra, são de um jogador só."""
    return max(sum(a <= start <= b for a, b in spans) for start, _ in spans)


def _center(runs: list[list], sites: list[str | None]) -> str:
    """Ataque: a bomb do aviso "BOMBS FOUND", somando os quadros das telas. Ele aparece em todas ao mesmo tempo (o
    analista): na grade, a tela sozinha não vale (pode ser o jogador vendo outra partida)."""
    seen = [(run, site) for run, site in zip(runs, sites) if site is not None]
    votes: dict[str, int] = {}
    for run, site in seen:
        if run[5] >= FULL_W or any(other[1] != run[1] and name == site and abs(other[2] - run[2]) <= TOGETHER_S
                                   for other, name in seen):
            votes[site] = votes.get(site, 0) + run[4]
    return _winner(votes, MIN_CENTER)


def decide(maps, data: dict | None) -> None:
    """Põe em cada round a bomb (``ev.bomb``, "(Chalet) Bar"; "" se não foi lida; ``DOUBT`` na dúvida), pelas
    leituras de ``BombWatcher.to_dict``. Só mexe em ``ev.bomb``: nenhuma outra decisão usa a bomb. As leituras de cada round são
    as da janela dele na passada do kill feed (``killfeed._windows``). O lado do round, quando é firme
    (``cause.for_decision``), diz qual leitura vale; sem ele vale a única que houver."""
    if not data or not data.get("corridas"):
        return
    from .killfeed import _windows

    where = {id(ev): match for match in maps for ev in match.rounds}
    for ev, lo, hi, _ in _windows(maps):
        match = where.get(id(ev))
        wanted = labels_of(match.name if match is not None else None)
        if wanted:
            ev.bomb = _between(data, wanted, lo, hi, for_decision(ev)[1])


def _between(data: dict, wanted: list[str], lo: float, hi: float, side: str | None) -> str:
    """A bomb do round jogado de ``lo`` a ``hi``, entre as do mapa (``wanted``)."""
    got = {}
    for place, choose in ((BOTTOM, last_shown), (CENTER, _center)):
        runs = [r for r in data["corridas"] if r[0] == place and lo <= r[2] < hi]
        got[place] = choose(runs, [_site(r, data["nomes"][place], wanted) for r in runs])
    if side == DEF:
        return got[BOTTOM]
    if side == ATK:
        return got[CENTER]
    if got[CENTER] and got[BOTTOM] not in ("", DOUBT):
        return ""
    return got[CENTER] or got[BOTTOM]


def decide_redone(maps, data: dict | None) -> None:
    """O round com os kills do refeito no remake (``killfeed._from_redone``): a bomb também é a desse refeito,
    mesmo que ela não tenha sido lida (do round de antes, nada conta). Depois da decisão dos kills."""
    if not data or not data.get("corridas"):
        return
    from .killfeed import END_PAD_S, _redone_rounds, redone_start

    for n, i, k in _redone_rounds(maps):
        ev, new = maps[n].rounds[i], maps[n].discarded[k]
        wanted = labels_of(maps[n].name)
        if wanted and getattr(ev.kills, "redone", None) == new.t_start:
            ev.bomb = _between(data, wanted, redone_start(maps[n], ev, new), new.t_start + END_PAD_S, for_decision(ev)[1])


def summary(maps, watcher: BombWatcher | None = None) -> str:
    rounds = [ev for match in maps for ev in match.rounds if not ev.placeholder]
    doubts = sum(ev.bomb == DOUBT for ev in rounds)
    text = f"bomb lida em {sum(bool(ev.bomb) for ev in rounds) - doubts} de {len(rounds)} rounds"
    text += f", {doubts} em dúvida (?)" if doubts else ""
    if watcher is not None:
        text += f" ({watcher.reads} telas com a bomb, {watcher.seconds:.0f} s"
        text += f"; {watcher.errors} erros: {watcher.error})" if watcher.errors else ")"
    return text
