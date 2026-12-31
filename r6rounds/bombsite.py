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
  de drones. Round sem o aviso fica sem bomb: nunca se chuta. No Test Server (SSG 17/8) o aviso veio só com "BOMBS FOUND",
  sem o losango nem as salas (o analista: "parece que bugou"): ali não há o que ler no meio da tela.
- "Bombs vazias tem que aparecer como "?" pra eu dar ctrl F" (23/12): no round que está no vídeo e cuja bomb não foi
  achada, na defesa ou no ataque, sai "?" (``DOUBT``). Vazia, só a do round que não está no vídeo e a da live lida
  antes de a bomb existir (0.17.48).
- Às vezes o aviso do ataque some num instante (Packer 8/19 Border round 7, 29:17: Armory em 4 telas, em menos de 0,5 s),
  porque outro aviso entra no lugar. Como ele nasce em todas as telas juntas, duas telas com a mesma bomb no mesmo
  instante bastam, com um quadro só cada uma. A linha "X has found the bombs" nasce no kill feed junto com ele (até 1 s,
  em 70 dos 71 rounds de ataque de treino com o aviso) e fica mais tempo. Com ela, se nenhuma tela leu a bomb, ou uma só,
  aqueles segundos do vídeo são lidos de novo, a 30 quadros por segundo (``look_closer``): é essa segunda olhada que diz
  se a tela sozinha vale.
- Às vezes o jogo mostra só "BOMBS FOUND", sem dizer a bomb (SSG 17/8, no Test Server). Aí ela sai da lista das 4 bombs
  na tela de escolha do ataque (``bomblist``): o losango na frente de um par é a bomb achada, e o cadeado, uma que não
  pode ser a do round ("se ver cadeado aquele bomb não pode ser escolhido"; a falta dele não diz nada da bomb desse
  round). O aviso com o nome continua mandando; quando os dois não combinam, sai "?" com o motivo nas observações do round.
- O cadeado dos rounds seguintes diz a bomb do round de ataque que ficou com "?" (o analista, 25/12, Kafe: ninguém achou a
  bomb no round 1, que perdemos, e no round 2 o Mining estava com o cadeado: "no round 1 certamente o bomb era mining"):
  ``_from_locks``. "A regra do cadeado vale pra gente também na defesa, veja que ganhamos CCTV e ele ficou com cadeado"
  (FearX 3/11 Club: nenhuma tela mostrou a bomb do round 11, e no 12 o CCTV estava trancado): lá é a do round que ganhamos,
  na lista da defesa.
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
segundo) e grava em ``kills.bomba`` do leituras.json.gz as notas de todas as bombs, com as da segunda olhada
(``look_closer``) em "perto" e as das listas do ataque e da defesa em "listas"; ``decide`` dá a bomb de cada round a partir
delas (``ev.bomb``; ``DOUBT`` = não achada), e a refação sem o vídeo chama a mesma função.
"""

from __future__ import annotations

import math
import time
from pathlib import Path

import cv2
import numpy as np

from . import bomblist
from .cause import ATK, DEF, LOSS, WIN, for_decision
from .rounds import ended_rounds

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
# ... e com duas telas nascidas a até isso uma da outra, um quadro de cada basta. A 2ª tela veio até 0,5 s depois da 1ª nos
# 70 rounds de treino com o aviso em duas ou mais. Fora do aviso, o meio da tela deu 366 leituras soltas em 27,8 h de
# vídeo de treino, e nem com os nomes dos 10 mapas duas telas leram a mesma bomb a menos de 4 s uma da outra
SAME_S = 1.0
FULL_W = 1000                   # tela mais larga que isso: a live de uma tela só (ou a tela aberta grande, sem as outras)
RATIO = 3                       # a bomb com pelo menos tantas vezes as leituras da 2ª
SURE_TILES = 2                  # defesa, na grade: as telas que mostram a mesma bomb no fim da escolha (3 a 5 nos 23
                                # rounds de defesa dos vídeos de treino passados inteiros)
DOUBT = "?"                     # o round está no vídeo, e a bomb não foi achada (ou não dá para saber qual ficou)
NOTE = "bomb "                  # o começo das duas observações da bomb no round:
UNSURE_NOTE = NOTE + "em dúvida"            # ... o aviso e a lista do ataque não combinam
LOCK_NOTE = NOTE + "pelo cadeado"           # ... ela saiu do cadeado de um round seguinte (``_from_locks``)

# --- O cadeado dos rounds seguintes ---------------------------------------------------------------------
# A bomb do round que a defesa ganhou (no ataque, o que perdemos; na defesa, o que ganhamos) fica com o cadeado na lista dos
# 2 rounds seguintes da mesma metade do mapa. Nas fotos e nos vídeos de treino, os cadeados eram sempre as bombs desses
# rounds entre os 2 anteriores, todas e só elas (na defesa, em 36 metades de mapa). Na planilha do analista, a bomb de um
# round de ataque perdido volta no seguinte em 0 de 122 vezes, 2 depois em 1 de 99 e 3 depois em 59 de 76; a de um de defesa
# ganho, em 0 de 581, 0 de 467 e 305 de 360 (a do perdido na defesa volta logo no seguinte em 10 de 376). Aquele 1 é de
# verdade: a opção muda de uma partida para outra (5F 8/2 Chalet: Bar em 5 telas no round 9, perdido, e de novo no 11). Por
# isso a lista só vale com o W/L lido de cada round que ela tranca: aí a conta só fecha se a tranca é de 2 rounds, ou se com
# 1 ou 3 ela diria o mesmo
ATK_LISTS, DEF_LISTS = "corridas", "defesa"             # onde ``BombWatcher.to_dict`` guarda as listas de cada lado
# lado do round -> (as listas dele, o resultado que tranca a bomb, e as palavras da observação)
SIDE_LISTS = {ATK: (ATK_LISTS, LOSS, "perdemos", "do ataque"), DEF: (DEF_LISTS, WIN, "ganhamos", "da defesa")}
HALF = 6                        # os rounds de uma metade: o lado troca, e os cadeados do outro time começam do zero
LOCK_ROUNDS = 2                 # por quantos rounds a bomb fica trancada
LOCK_FRAMES = 2                 # quadros da lista do round para os cadeados dela dizerem a bomb de outro round...
LOCK_SURE = 0.9                 # ... e a parte deles com o mesmo cadeado (nos 90 rounds com lista dos vídeos de treino, todos)
# Com a opção de trancar desligada, nada desmentiria um cadeado mal lido na lista de um round só, quando nenhuma outra lista da
# metade vem depois de um round que tranca. Por isso a metade só vale com o cadeado em tantas telas ao mesmo tempo, ou na lista
# de tantos rounds. Nas passadas inteiras de treino ele estava em 3 telas juntas ou mais em 107 dos 109 rounds com cadeado, e
# em 2 nos outros; com uma tela só, como na live de tela única, 2 das 295 bombs escondidas para medir deixam de voltar
LOCK_SEEN = 2

# --- A mensagem do feed e a segunda olhada (ataque) ------------------------------------------------------
# "X has found the bombs" (``feedmsg``) conta quando está em tantas telas da grade, nascida em todas elas em até isso
MSG_TILES, MSG_DT = 2, 1.5
MSG_S = 1.0                     # a tela que lê a bomb a até isso da mensagem: só com ela uma tela sozinha pode valer, ...
ALONE = GOOD                    # ... e com esta nota. Nas 11 lives de treino com a bomb (27,8 h), as telas junto da mensagem
                                # leram a bomb certa 709 vezes e a errada uma: OL 8/28 Labs round 4, Basement num quadro do
                                # começo do aviso, com 0,44 (era CCTV, que a mesma tela leu logo depois com 0,60)
CLOSE_FPS = 30.0                # a segunda olhada lê todos os quadros (a passada lê 2 por segundo)...
CLOSE_S = 1.0                   # ... de tanto antes da mensagem até tanto depois dela na última tela
CLOSE_MAX = 12                  # no máximo tantos trechos por live
CLOSE_RUN = 3                   # quadros da bomb numa tela para ela contar na segunda olhada
# ... e na tela cheia sem a mensagem, o tempo que a passada pede (``MIN_CENTER`` quadros a 2 por segundo): a mira aberta do
# CAG 6/28 Lair round 9, sem aviso nenhum, deu "(Lair) Bunks" em 6 quadros seguidos (0,2 s). Longe da mensagem, as 11
# leituras erradas daquelas 27,8 h duraram no máximo 2 quadros da passada (0,5 s)
CLOSE_FULL = 30
# O aviso que some antes de ``CLOSE_RUN`` quadros (a tela morreu, trocou de jogador ou abriu outra coisa logo que ele nasceu:
# M80 27/8 Fortress round 5, 2 quadros em cada uma de 4 telas) vale quando tantas telas da grade o leram juntas, junto da
# mensagem do feed e todas com a nota de ``ALONE``
BRIEF_TILES = 2
BRIEF_RUN = 2
SPAN_IDS = 100                  # o número da tela na segunda olhada é o dela no trecho mais isto vezes o trecho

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
    quadros, largura da tela, notas do quadro de maior nota (centésimos, na ordem de ``names``)]. ``lists``: as da lista
    das bombs do ataque (``bomblist.read``) seguidas e iguais na mesma tela, [tela, 1ª hora, última hora, quadros, largura
    da tela, mapa, maior nota (centésimos), o par com o losango (-1: nenhum), os trancados (um bit por par)]. ``votes``: as
    da lista da defesa (``bomblist.read_votes``), que não tem losango, do mesmo jeito."""

    def __init__(self, places: tuple[str, ...] = (BOTTOM, CENTER)):
        self.places = places
        self.runs: list[list] = []
        self.lists: list[list] = []
        self.votes: list[list] = []
        self._huds: dict[int, float] = {}
        self._list_huds: dict[int, float] = {}
        self._votes_huds: dict[int, tuple[float, float]] = {}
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
            for place in self.places:
                got = read(tile, place, self._huds, index)
                if got is not None:
                    shown = shown or place == BOTTOM
                    self.reads += 1
                    self._add(place, index, float(t), tile.shape[1], got)
            if BOTTOM in self.places and not shown:
                listed = bomblist.read(tile, self._list_huds, index)
                if listed is not None:
                    self._add_list(self.lists, int(index), round(float(t), 2), tile.shape[1], listed)
                elif (voted := bomblist.read_votes(tile, self._votes_huds, index)) is not None:
                    place, note, locked = voted
                    self._add_list(self.votes, int(index), round(float(t), 2), tile.shape[1], (place, note, -1, locked))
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

    def _add_list(self, runs: list[list], index: int, t: float, w: int, got: tuple[int, float, int, int]) -> None:
        place, note, mark, locked = got
        run = next((r for r in reversed(runs) if r[0] == index), None)
        if run is not None and t - run[2] <= GAP_S and (run[5], *run[7:]) == (place, mark, locked):
            run[2], run[3], run[6] = t, run[3] + 1, max(run[6], int(round(100 * note)))
            return
        runs.append([index, t, t, 1, int(w), place, int(round(100 * note)), mark, locked])

    def to_dict(self) -> dict:
        out = {"nomes": {place: molds()[place][0] for place in (BOTTOM, CENTER)}, "corridas": self.runs}
        if BOTTOM in self.places:
            out["listas"] = {"mapas": bomblist.molds()[0], "corridas": self.lists, DEF_LISTS: self.votes}
        return out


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


def _center(seen: list[tuple], told: list[list[float]] = ()) -> tuple[str, float | None]:
    """Ataque: (a bomb do aviso "BOMBS FOUND", None), somando os quadros das telas (``seen``, ``_seen``). Ele aparece em
    todas ao mesmo tempo (o analista): na grade, a tela sozinha não vale (pode ser o jogador vendo outra partida). O aviso
    de um instante vale com um quadro de duas telas juntas. A bomb de uma tela só, lida junto com a mensagem do feed
    (``told``, ``message_times``), sai com a hora dela no lugar do None: a segunda olhada ainda pode desmentir."""
    votes: dict[str, int] = {}
    quick: dict[str, int] = {}
    pairs = set()
    alone: dict[str, tuple[int, float]] = {}        # bomb -> (a melhor nota dela, a hora) nas telas junto com a mensagem
    for run, site, note in seen:
        apart = _apart(run, site, seen)
        with_message = run[5] < FULL_W and _near(run, told)
        if run[5] >= FULL_W or apart <= TOGETHER_S:
            votes[site] = votes.get(site, 0) + run[4]
        elif not with_message:
            continue
        quick[site] = quick.get(site, 0) + run[4]
        if run[5] < FULL_W and apart <= SAME_S:
            pairs.add(site)
        if with_message:
            alone[site] = max(alone.get(site, (0, 0.0)), (note, run[2]))
    got = _winner(votes, MIN_CENTER)
    if got:
        return got, None
    got = _winner(quick, 1)
    if got in pairs:
        return got, None
    note, t = alone.get(got, (0, None))
    return (got, t) if note >= 100 * ALONE else ("", None)


def _apart(run: list, site: str, seen: list[tuple]) -> float:
    """O tempo entre o começo da corrida e o da outra tela mais próxima que leu a mesma bomb."""
    return min((abs(other[2] - run[2]) for other, name, _ in seen if other[1] != run[1] and name == site),
               default=float("inf"))


def _near(run: list, told: list[list[float]]) -> bool:
    return any(lo - MSG_S <= run[2] <= hi + MSG_S for lo, hi in told)


def _closer(seen: list[tuple], told: list[list[float]] = ()) -> str:
    """A bomb da segunda olhada (``look_closer``), que lê 15 vezes mais quadros: só contam as corridas com ``CLOSE_RUN``
    quadros. Cada trecho é decidido sozinho (o número das telas recomeça em cada um: a mesma tela em dois trechos não são
    duas), com duas telas, ou com uma e a mensagem do feed. A tela cheia sem a mensagem tem que mostrar o aviso pelo
    mesmo tempo que a passada pede (``CLOSE_FULL``). Trechos com bombs diferentes: nenhuma. Sem nenhuma corrida desse
    tamanho, o aviso curto que várias telas leram juntas (``_brief``)."""
    spans: dict[int, list[tuple]] = {}
    for run, site, note in seen:
        if run[4] >= CLOSE_RUN:
            spans.setdefault(run[1] // SPAN_IDS, []).append((run, site, note))
    if not spans:
        return _brief(seen, told)
    found = set()
    for group in spans.values():
        votes: dict[str, int] = {}
        for run, site, note in group:
            shown = run[4] >= CLOSE_FULL if run[5] >= FULL_W else _apart(run, site, group) <= TOGETHER_S
            if shown or (note >= 100 * ALONE and _near(run, told)):
                votes[site] = votes.get(site, 0) + run[4]
        found.add(_winner(votes, CLOSE_RUN))
    found.discard("")
    return found.pop() if len(found) == 1 else ""


def _brief(seen: list[tuple], told: list[list[float]]) -> str:
    """A bomb do aviso que durou menos que ``CLOSE_RUN`` quadros em todas as telas: ``BRIEF_TILES`` telas da grade no mesmo
    trecho, a até ``SAME_S`` uma da outra e junto da mensagem do feed, cada uma com a nota que uma tela sozinha pede
    (``ALONE``). Qualquer outra bomb lida, mesmo com nota baixa ou num quadro só: nenhuma."""
    if len({site for _, site, _ in seen}) != 1:
        return ""
    sure = [run for run, _, note in seen
            if run[5] < FULL_W and run[4] >= BRIEF_RUN and note >= 100 * ALONE and _near(run, told)]
    for a in sure:
        tiles = {run[1] for run in sure if run[1] // SPAN_IDS == a[1] // SPAN_IDS and 0 <= run[2] - a[2] <= SAME_S}
        if len(tiles) >= BRIEF_TILES:
            return seen[0][1]
    return ""


def _lists_of(data: dict, wanted: list[str], lo: float, hi: float, which: str):
    """(corrida da lista, as bombs na ordem dela) de cada tela do round jogado de ``lo`` a ``hi`` com a lista do mapa dele."""
    lists = data.get("listas") or {}
    for run in lists.get(which) or []:
        names = bomblist.order_of(lists["mapas"][run[5]])
        if lo <= run[1] < hi and set(names) == set(wanted):
            yield run, names


def _count_list(data: dict, wanted: list[str], lo: float, hi: float,
                which: str = ATK_LISTS) -> tuple[int, dict[str, int], dict[str, int]]:
    """A lista das 4 bombs na tela de escolha (``bomblist``), a do ataque ou a da defesa (``which``), no round jogado de
    ``lo`` a ``hi``: (quadros dela, {bomb com o losango: quadros}, {bomb com o cadeado: quadros}). Só vale a lista do mapa
    do round."""
    marked: dict[str, int] = {}
    locks: dict[str, int] = {}
    frames = 0
    for (*_, n, _, _, _, mark, locked), names in _lists_of(data, wanted, lo, hi, which):
        frames += n
        if mark >= 0:
            marked[names[mark]] = marked.get(names[mark], 0) + n
        for i, name in enumerate(names):
            if locked >> i & 1:
                locks[name] = locks.get(name, 0) + n
    return frames, marked, locks


def _in_list(data: dict, wanted: list[str], lo: float, hi: float) -> tuple[dict[str, int], set[str]]:
    """({bomb com o losango: quadros}, as bombs trancadas) da lista do round: o cadeado, com a maioria dos quadros dela."""
    frames, marked, locks = _count_list(data, wanted, lo, hi)
    return marked, {name for name, n in locks.items() if 2 * n > frames}


def _sure_locks(data: dict, wanted: list[str], lo: float, hi: float, which: str = ATK_LISTS) -> set[str] | None:
    """As bombs trancadas na lista do round, quando ela pode dizer a bomb de outro: ``LOCK_FRAMES`` quadros ou mais, e todos
    (``LOCK_SURE``) com os mesmos cadeados. None sem a lista, ou com telas que discordam."""
    frames, _, locks = _count_list(data, wanted, lo, hi, which)
    if frames < LOCK_FRAMES or any(1 - LOCK_SURE < n / frames < LOCK_SURE for n in locks.values()):
        return None
    return {name for name, n in locks.items() if n >= LOCK_SURE * frames}


def _locks_on(data: dict, wanted: list[str], spans: list[tuple[float, float]], which: str) -> bool:
    """A partida tranca mesmo as bombs? O cadeado apareceu em ``LOCK_SEEN`` telas na mesma hora, ou na lista de tantos rounds.
    ``spans``: a janela de cada round com cadeado na lista."""
    for lo, hi in spans:
        shown: dict[int, tuple[float, float]] = {}              # tela -> de quando a quando ela mostrou um cadeado
        for run, _ in _lists_of(data, wanted, lo, hi, which):
            if run[8]:
                start, end = shown.get(run[0], run[1:3])
                shown[run[0]] = min(start, run[1]), max(end, run[2])
        if shown and _together(list(shown.values())) >= LOCK_SEEN:
            return True
    return len(spans) >= LOCK_SEEN


def _attack(notice: str, marked: dict[str, int], locked: set[str], wanted: list[str]) -> tuple[str, str]:
    """(a bomb do round de ataque, o motivo da dúvida): o aviso no meio da tela e, sem ele, o losango da lista (um quadro de
    uma tela basta). O cadeado só tira uma bomb: a trancada nunca sai, e com três trancadas sobra a quarta."""
    seen = _winner(marked, 1)
    if marked and not seen:
        return DOUBT, f"a lista do ataque marcou {' e '.join(sorted(marked))}"
    if notice and seen and notice != seen:
        return DOUBT, f"o aviso diz {notice}, e a lista do ataque, {seen}"
    name = notice or seen
    if name in locked:
        return DOUBT, f"li {name}, mas ela está com o cadeado na lista do ataque"
    free = [n for n in wanted if n not in locked]
    return name or (free[0] if len(free) == 1 else ""), ""


def message_times(kills: dict | None, which=None) -> list[list[float]]:
    """Quando "X has found the bombs" nasceu no kill feed: [[na 1ª tela, na última], ...]. ``kills``: o "kills" do
    leituras.json.gz. ``which``: as linhas dessa mensagem (``feedmsg.message_lines``). Sem elas, vale o que a análise
    gravou ("mensagem"); nas leituras de antes da 0.17.53, as linhas de todas as mensagens, sem o tipo. Na grade a mensagem
    tem que estar em ``MSG_TILES`` telas; na live de uma tela só, as linhas saem do OCR."""
    kills = kills or {}
    saved = (kills.get("bomba") or {}).get("mensagem")
    if which is None and saved is not None:
        return saved
    lines, least = kills.get("linhas") or [], MSG_TILES
    if which is None and "ocr" in kills:
        from .feedocr import found_the_bombs

        which, least = {row[0] for row in kills["ocr"] or [] if found_the_bombs(row[2])}, 1
    elif which is None:
        which = (kills.get("mensagens") or {}).get("linhas") or []
    groups: list[list] = []
    for t, tile in sorted((lines[j]["t"], lines[j]["tela"]) for j in which if j < len(lines)):
        if groups and t - groups[-1][0] <= MSG_DT:
            groups[-1][1] = t
            groups[-1][2].add(tile)
        else:
            groups.append([t, t, {tile}])
    return [[first, last] for first, last, tiles in groups if len(tiles) >= least]


def decide(maps, data: dict | None, told: list[list[float]] = ()) -> None:
    """Põe em cada round a bomb (``ev.bomb``, "(Chalet) Bar"; ``DOUBT`` se não foi achada; "" no round que não está no
    vídeo), pelas leituras de ``BombWatcher.to_dict`` e pela hora da mensagem do feed (``message_times``). Só mexe em
    ``ev.bomb`` e na observação dela (``NOTE``): nenhuma outra decisão usa a bomb. As leituras de cada round são as
    da janela dele na passada do kill feed (``killfeed._windows``). O lado do round, quando é firme
    (``cause.for_decision``), diz qual leitura vale; sem ele vale a única que houver. Por último, a do round que ficou com
    "?" pode sair do cadeado dos seguintes (``_from_locks``). Sem ``data`` (a live de antes da 0.17.48), nada muda."""
    if not data:
        return
    for match in maps:
        for ev in match.rounds:
            _give(ev, "" if ev.before_recording else DOUBT)
    for ev, wanted, lo, hi in _spans(maps):
        _give(ev, *_between(data, wanted, lo, hi, for_decision(ev)[1], told))
    _from_locks(maps, data)


def _give(ev, bomb: str, why: str = "") -> None:
    """A bomb do round e a observação da dúvida, no lugar das de uma decisão anterior."""
    ev.bomb = bomb
    ev.notes[:] = [note for note in ev.notes if not note.startswith(NOTE)] + ([f"{UNSURE_NOTE}: {why}"] if why else [])


def _by_lock(ev) -> bool:
    return any(note.startswith(LOCK_NOTE) for note in ev.notes)


def _from_locks(maps, data: dict) -> None:
    """A bomb do round que ficou com "?", pelos cadeados da lista dos 2 rounds seguintes: no ataque, a do round que perdemos;
    na defesa, a do que ganhamos (a tranca é da bomb que o time da defesa acabou de segurar, e cada lado tem a sua lista:
    ``SIDE_LISTS``). O que foi lido na tela nunca muda, e a observação do round diz de qual lista a bomb veio.

    A lista de um round tranca a bomb de cada round que a defesa ganhou entre os ``LOCK_ROUNDS`` anteriores da mesma metade, e
    nenhuma outra; a do próprio round nunca está trancada. Em cada metade ficam as combinações de bombs (``_explained``) em
    que isso vale em TODAS as listas lidas, e só é escrita a bomb que é a mesma em todas as combinações. Assim um round
    resolvido ajuda o vizinho, e o que não cabe (um cadeado a mais ou a menos, uma bomb lida quando devia estar trancada) não
    deixa combinação nenhuma: aquela metade fica como estava, como a que tem um round em dúvida (``UNSURE_NOTE``). Sem nenhum
    cadeado na metade, ou com ele numa tela só de um round só (``_locks_on``), não há o que dizer: a opção de trancar pode estar
    desligada na partida. A lista que tranca um round de resultado "?" ainda pode contradizer as outras, mas não diz bomb
    nenhuma (``LOCK_ROUNDS``). Na sala recriada os cadeados são os dos rounds jogados nela: a lista só vale quando os rounds
    que ela tranca são da mesma sala (``_same_room``)."""
    if not any((data.get("listas") or {}).get(which) for which, *_ in SIDE_LISTS.values()):
        return
    spans = {id(ev): (lo, hi) for ev, _, lo, hi in _spans(maps)}
    for match in maps:
        wanted = labels_of(match.name)
        if not wanted or _remake_somewhere(match):
            continue
        for first in (1, HALF + 1):
            half = {ev.round_no: ev for ev in match.rounds if ev.round_no in range(first, first + HALF)}
            sides = {ev.side for ev in half.values()} - {None}
            if len(sides) != 1:                 # (a lista já é de um lado só: basta um placar)
                continue
            which, locker, won, whose = SIDE_LISTS[sides.pop()]
            if any(note.startswith(UNSURE_NOTE) for ev in half.values() for note in ev.notes):
                continue                # (a tela disse duas coisas num round: uma das leituras daqui está errada)
            rooms = {n for n in half if _same_room(match, max(first, n - LOCK_ROUNDS), n)}
            lists = {n: _sure_locks(data, wanted, *spans[id(half[n])], which) for n in rooms if id(half[n]) in spans}
            lists = {n: locks for n, locks in lists.items() if locks is not None}
            known = {n: locks for n, locks in lists.items()
                     if all(k in half and half[k].result in (WIN, LOSS) for k in range(max(first, n - LOCK_ROUNDS), n))}
            locked = [spans[id(half[n])] for n, locks in lists.items() if locks]
            if (not any(known.values()) or not _locks_on(data, wanted, locked, which)
                    or not _explained(first, half, lists, rooms, wanted, locker)):
                continue
            ways = _explained(first, half, known, rooms, wanted, locker)
            for n, ev in half.items():
                names = {way[n - first][0] for way in ways}
                if len(names) != 1 or ev.bomb != DOUBT or ev.result != locker:
                    continue
                where = [m for m in range(n + 1, n + 1 + LOCK_ROUNDS) if names <= known.get(m, set())]
                if where:
                    (ev.bomb,) = names
                    ev.notes.append(f"{LOCK_NOTE}: não apareceu neste round, que {won}, e está trancada na lista {whose} "
                                    f"do round {where[0]}")


def _explained(first: int, half: dict, lists: dict[int, set[str]], rooms: set[int], wanted: list[str],
               locker: str) -> list[tuple]:
    """As combinações ((bomb, trancada?) de cada round da metade, desde ``first``) que explicam as listas. O round sem bomb
    lida pode ter qualquer uma do mapa; ``locker``: o resultado que tranca a bomb do round, e o "?", ou o round que falta, pode
    ter trancado ou não. ``rooms``: os rounds com os ``LOCK_ROUNDS`` anteriores na mesma sala (nos outros não se sabe o que
    estava trancado)."""
    ways: list[tuple] = [()]
    for n in range(first, max(half) + 1):
        ev = half.get(n)
        bombs = wanted if ev is None or ev.bomb in ("", DOUBT) else [ev.bomb]
        locks = (ev.result == locker,) if ev is not None and ev.result in (WIN, LOSS) else (True, False)
        longer = []
        for way in ways:
            locked = [bomb for bomb, lock in way[-LOCK_ROUNDS:] if lock] if n in rooms else []
            if n not in lists or sorted(locked) == sorted(lists[n]):
                longer += [(*way, (bomb, lock)) for bomb in bombs if bomb not in locked for lock in locks]
        ways = longer
    return ways


def _same_room(match, a: int, b: int) -> bool:
    """Do banner do round ``a`` ao do ``b`` a sala foi a mesma: nenhum lobby, nenhum round descartado (o refeito no remake, o
    falso da saída) e nenhum aviso de remake no meio, e os rounds na ordem do vídeo (o que ficou sem banner na sala velha pode
    dar lugar ao refeito na nova, que vem depois dos seguintes: ``rounds._merge_half_remake``). O round sem banner vale pelo
    anterior (``a``) ou pelo seguinte (``b``). O remake que não deixou nenhum desses sinais não é percebido."""
    real = {ev.round_no: ev.t_start for ev in match.rounds if not ev.placeholder and ev.round_no is not None}
    start, end = max((n for n in real if n <= a), default=None), min((n for n in real if n >= b), default=None)
    times = [-math.inf if start is None else real[start], *(real[n] for n in range(a + 1, b) if n in real),
             math.inf if end is None else real[end]]
    return (times == sorted(times) and not any(times[0] < t < times[-1] for t in _room_changes(match))
            and not any(ev.round_no is not None and a < ev.round_no <= b and _remade(ev) for ev in match.rounds))


def _room_changes(match) -> list[float]:
    return [*match.lobbies, *(ev.t_start for ev in ended_rounds(match))]


def _remade(ev) -> bool:
    return any("REMAKE" in note for note in ev.notes)


def _remake_somewhere(match) -> bool:
    """O mapa teve remake e nada diz onde foi: nenhuma lista dele vale para outro round."""
    real = [ev.t_start for ev in match.rounds if not ev.placeholder]
    return (match.remake and not any(map(_remade, match.rounds))
            and not any(min(real) < t < max(real) for t in _room_changes(match) if real))


def _spans(maps) -> list[tuple]:
    """(round, as bombs do mapa dele, começo e fim da janela) de cada round com banner."""
    from .killfeed import _windows

    where = {id(ev): match for match in maps for ev in match.rounds}
    return [(ev, labels_of(where[id(ev)].name), lo, hi) for ev, lo, hi, _ in _windows(maps)]


def _between(data: dict, wanted: list[str], lo: float, hi: float, side: str | None,
             told: list[list[float]] = ()) -> tuple[str, str]:
    """(a bomb do round jogado de ``lo`` a ``hi``, entre as do mapa (``wanted``), ``DOUBT`` se não foi achada; o motivo da
    dúvida entre o aviso e a lista do ataque)."""
    if not wanted:                      # (o nome do mapa não foi lido)
        return DOUBT, ""

    shown = [r for r in data.get("corridas") or [] if r[0] == BOTTOM and lo <= r[2] < hi]
    bottom = last_shown(shown, [_site(r, data["nomes"][BOTTOM], wanted) for r in shown])
    center, t = _center(_seen(data, data, wanted, lo, hi), told)
    if not center or t is not None:
        # a segunda olhada acha a que faltou, confirma ou troca a de uma tela só, e desmente a que ela não viu
        close = data.get("perto") or {}
        again = t is not None and any(a <= t <= b for a, b in close.get("trechos") or [])
        center = _closer(_seen(data, close, wanted, lo, hi), told) or ("" if again else center)
    if side == DEF:
        return bottom or DOUBT, ""
    attack, why = _attack(center, *_in_list(data, wanted, lo, hi), wanted)
    if side == ATK or why:
        return attack or DOUBT, why
    if attack and bottom not in ("", DOUBT):
        return DOUBT, ""
    return attack or bottom or DOUBT, ""


def _seen(data: dict, source: dict, wanted: list[str], lo: float, hi: float) -> list[tuple]:
    """(corrida, bomb, nota dela em centésimos) das leituras do meio da tela na janela, da passada (``source`` = ``data``) ou
    da segunda olhada (``data["perto"]``), sem as que não dão nenhuma bomb do mapa."""
    names, out = data["nomes"][CENTER], []
    for run in source.get("corridas") or []:
        if run[0] == CENTER and lo <= run[2] < hi and (site := _site(run, names, wanted)) is not None:
            out.append((run, site, run[6][names.index(site)]))
    return out


def decide_redone(maps, data: dict | None, told: list[list[float]] = ()) -> None:
    """O round com os kills do refeito no remake (``killfeed._from_redone``): a bomb também é a desse refeito,
    mesmo que ela não tenha sido lida (do round de antes, nada conta). Depois da decisão dos kills."""
    if not data:
        return
    from .killfeed import END_PAD_S, _redone_rounds, redone_start

    for n, i, k in _redone_rounds(maps):
        ev, new = maps[n].rounds[i], maps[n].discarded[k]
        if getattr(ev.kills, "redone", None) == new.t_start:
            _give(ev, *_between(data, labels_of(maps[n].name), redone_start(maps[n], ev, new), new.t_start + END_PAD_S,
                                for_decision(ev)[1], told))


def summary(maps, watcher: BombWatcher | None = None) -> str:
    rounds = [ev for match in maps for ev in match.rounds if not ev.placeholder]
    doubts = sum(ev.bomb == DOUBT for ev in rounds)
    text = f"bomb lida em {sum(bool(ev.bomb) for ev in rounds) - doubts} de {len(rounds)} rounds"
    locks = sum(map(_by_lock, rounds))
    text += f", {locks} pelo cadeado de um round seguinte" if locks else ""
    text += f', {doubts} com "?"' if doubts else ""
    if watcher is not None:
        text += f" ({watcher.reads} telas com a bomb, {sum(r[3] for r in watcher.lists)} com a lista do ataque, "
        text += f"{sum(r[3] for r in watcher.votes)} com a da defesa, {watcher.seconds:.0f} s"
        text += f"; {watcher.errors} erros: {watcher.error})" if watcher.errors else ")"
    return text


# ---------------------------------------------------------------------------- a segunda olhada

def close_spans(maps, data: dict | None, told: list[list[float]]) -> list[tuple[float, float]]:
    """Os trechos do vídeo a ler de novo: nos rounds de ataque que ficaram sem bomb, ou com a bomb de uma tela só, em volta
    da mensagem do feed e das leituras soltas de uma tela (``CLOSE_S`` antes e depois)."""
    if not data:
        return []
    out: list[tuple[float, float]] = []
    for ev, wanted, lo, hi in _spans(maps):
        if not wanted or for_decision(ev)[1] == DEF:
            continue
        seen = _seen(data, data, wanted, lo, hi)
        # (a do cadeado de outro round é procurada como a que falta: o que a tela diz vem primeiro)
        if ev.bomb != DOUBT and not _by_lock(ev) and _center(seen, told)[1] is None:
            continue
        near = [(a, b) for a, b in told if lo <= a < hi]
        near += [(run[2], run[3]) for run, _, _ in seen]
        for a, b in sorted((max(lo, a - CLOSE_S), min(hi, b + CLOSE_S)) for a, b in near):
            if out and a <= out[-1][1]:
                out[-1] = (out[-1][0], max(out[-1][1], b))
            else:
                out.append((a, b))
    return out[:CLOSE_MAX]


def look_closer(path, spans: list[tuple[float, float]], data: dict, *, max_height: int, make_tracker) -> BombWatcher:
    """Lê o aviso do ataque em todos os quadros de ``spans``, com o vídeo aberto só nesses segundos, e grava em
    ``data["perto"]``: {"trechos": os lidos, "corridas": como as da passada}. O número das telas é só deste trecho."""
    from .video import iter_frames

    watcher = BombWatcher((CENTER,))
    done: list[list[float]] = []
    data["perto"] = {"trechos": done, "corridas": watcher.runs}
    for n, (lo, hi) in enumerate(spans):
        tracker = None
        for t, frame in iter_frames(path, CLOSE_FPS, start=lo, end=hi, max_height=max_height):
            tracker = tracker or make_tracker(frame)
            for i, tile in enumerate(tracker.update(frame)):
                x, y, w, h = tile.rect
                watcher.look(t, frame[y:y + h, x:x + w], SPAN_IDS * n + getattr(tile, "id", i))
        done.append([round(lo, 2), round(hi, 2)])
    return watcher
