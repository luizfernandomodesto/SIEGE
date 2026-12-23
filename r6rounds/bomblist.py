"""A lista das bombs na tela de escolha do ataque (a aba LOCATIONS): a bomb achada e as trancadas.

O analista ensinou (23/12): "quando já achamos a bomba e o jogador aperta para trocar o spawn ou personagem aparece uma
tela assim e fica um prisma na frente do bomb que foi achado". Embaixo dos pontos de entrada o jogo escreve "Objective
can be found in one of these locations." e as 4 bombs do mapa, cada uma com as duas salas:

- o losango na frente de um par é a bomb do round: amarelo, ou laranja na tela daltônica (``DIAMOND``: vale qualquer cor
  forte, porque o cadeado é branco). Só aparece depois de o time achar a bomb, na fase de drones;
- o cadeado branco, com as duas salas apagadas, é a bomb que NÃO pode ser a do round. "Quando a equipe adversária
  defensora ganha um round em um bomb, em tese ele não pode ser repetido, aí aparece esse cadeado, mas nem sempre essa
  configuração está ativada": a falta do cadeado não diz nada.

É o que resolve a live em que o jogo mostrou só "BOMBS FOUND", sem dizer a bomb (SSG 17/8, no Test Server). Na defesa
a mesma aba tem outra lista ("OBJECTIVE LOCATION", com os votos), que não é lida: o cabeçalho é outro.

Leitura sem OCR, como a do ``bombsite``, com moldes desenhados (``assets/lista_bombas.npz``, de
``tests/make_bomb_molds.py``; nenhum recorte de live):

1. a porta barata: o risco vermelho embaixo da aba LOCATIONS (``underline``), num pedaço pequeno da tela;
2. o cabeçalho ("Objective can be found...") dá o lugar da lista e o tamanho do HUD do jogador (``HUDS``);
3. embaixo dele, o bloco das 4 bombs de cada um dos 10 mapas, na ordem em que o jogo as escreve (``ORDER``), nas
   proporções da tela (``STRETCH``: há quem jogue com a imagem esticada). A melhor nota diz o mapa, que tem que ser o do
   round (``bombsite._in_list``);
4. na frente de cada par, a cor forte com o texto aceso é o losango, e o branco com o texto apagado é o cadeado.

Nas fotos de 95 rounds e em 7 vídeos de treino, o cabeçalho da lista teve nota de 0,54 para cima, e o resto das telas (a
lista da defesa e os menus com a mesma linha vermelha), até 0,44; o mapa saiu certo em todas. O losango foi visto em 8
rounds, sempre na frente da bomb certa, e em 53 rounds com gabarito (36 com cadeado) a certa nunca estava trancada.
"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

MOLDS_FILE = Path(__file__).resolve().parent / "assets" / "lista_bombas.npz"

# a ordem das bombs na lista do jogo, quando não é a de ``bombsite.SITES``
ORDER = {"Border": ("Armory", "Vents", "Bathroom", "Customs")}
PAIRS = 4

# --- A porta: o risco vermelho da aba (frações da largura e da altura da tela) ----------------------------
LINE_AREA = ((0.0, 0.19), (0.15, 0.35))     # nas listas de treino, x 0,01 a 0,15 e y 0,19 a 0,30
LINE_X = 0.108                  # o risco começa até aqui (na lista, até 0,104; o da aba OPERATORS, daqui para a frente)
LINE_LOOK_W = 640               # a tela maior que isso é olhada pulando pontos
LINE_RED = 32                   # o vermelho menos a maior das outras duas cores (56 no print do analista, a mais fraca)
LINE_W, LINE_H = (0.028, 0.115), 0.022      # largura e altura máxima do risco (0,03 a 0,11 da largura)

# --- O tamanho normal: 20 px de um par para o outro ------------------------------------------------------
PITCH = 20
TILE_PX = 934.6                 # a largura da tela vale isso vezes o tamanho do HUD
HUDS = tuple(round(1.0 + 0.025 * i, 3) for i in range(10))      # 1,025 a 1,175 nas lives de treino
STRETCH = (1.03, 0.91, 0.86)    # a altura vezes isso (1,03 = a imagem sem esticar)
LETTERS_W = 15                  # "só letras": o cinza menos a média de 15 px na horizontal
HEAD_AREA = (0.36, (0.06, 0.30))            # onde ele é procurado, em larguras da tela: até x, e y embaixo do risco
                                # (nas listas de treino, x até 0,33 e y de 0,09 a 0,26)
HEAD_FLOOR = 0.48               # nota do cabeçalho (com a lista na tela, 0,54 ou mais; sem ela, até 0,44)
FLOOR = 0.38                    # nota do bloco das 4 bombs (0,46 ou mais; embaixo de outra coisa, até 0,28)
FLAT = 1.0                      # o pedaço liso (sem letra) não tem nota: a conta lá dá qualquer valor
SURE = 0.50                     # nota que guarda o tamanho do HUD da tela, tentado antes dos outros
BLOCK = (110, 152)              # altura e largura do recorte embaixo do cabeçalho
BLOCK_AT = (4, 16)              # onde o meio do cabeçalho e o começo dele caem nesse recorte
HEAD_MIDDLE = 6.5               # o meio do cabeçalho no molde dele

# --- Os ícones na frente dos pares -------------------------------------------------------------------------
ICON_AT = (-13, 7)              # o centro do ícone de um par, do canto do bloco (x, y)
ICON_R = 4                      # o quadrado olhado em volta dele
DIAMOND = 60                    # a cor forte (maior menos menor canal): losango 175 ou mais (81 no print do analista,
                                # muito borrado), o resto até 24
WHITE = 170                     # o branco do cadeado (menor canal): 248 ou mais, o resto até 59
DIM = 0.52                      # o texto apagado, perto do par mais claro: trancado até 0,47, os outros 0,55 ou mais

_molds: tuple | None = None


def molds() -> tuple[list[str], np.ndarray, list[np.ndarray]]:
    """(os mapas, as letras do cabeçalho, as do bloco das 4 bombs de cada mapa)."""
    global _molds
    if _molds is None:
        with np.load(MOLDS_FILE) as z:
            _molds = ([str(n) for n in z["mapas"]], _letters(z["cabecalho"]), [_letters(m) for m in z["blocos"]])
    return _molds


def order_of(map_name: str | None) -> list[str]:
    """As bombs do mapa como o analista as escreve, na ordem da lista do jogo."""
    from .bombsite import SITES, label

    short, sites = SITES.get(map_name or "", ("", {}))
    return [label(short, site) for site in ORDER.get(map_name or "", tuple(sites))]


def _letters(gray: np.ndarray) -> np.ndarray:
    g = cv2.GaussianBlur(gray.astype(np.float32), (0, 0), 0.6)
    return g - cv2.blur(g, (LETTERS_W, 1), borderType=cv2.BORDER_REFLECT)


def _match(letters: np.ndarray, mold: np.ndarray) -> tuple[float, int, int]:
    """(nota, x, y) do melhor lugar do molde nas letras do pedaço."""
    h, w = mold.shape
    notes = cv2.matchTemplate(letters, mold, cv2.TM_CCOEFF_NORMED)
    power = cv2.boxFilter(letters * letters, -1, (w, h), anchor=(0, 0), borderType=cv2.BORDER_REFLECT)
    notes[power[:notes.shape[0], :notes.shape[1]] < FLAT] = -1.0
    _, note, _, (x, y) = cv2.minMaxLoc(notes)
    return note, x, y


def underline(tile: np.ndarray) -> float | None:
    """A altura (px) do risco vermelho embaixo da aba LOCATIONS; None sem ele."""
    h, w = tile.shape[:2]
    (fx0, fx1), (fy0, fy1) = LINE_AREA
    step = max(1, round(w / LINE_LOOK_W))
    y0 = int(fy0 * h)
    part = tile[y0:int(fy1 * h):step, int(fx0 * w):int(fx1 * w):step]
    b, g, r = cv2.split(part)
    red = cv2.compare(cv2.subtract(r, cv2.max(b, g)), LINE_RED, cv2.CMP_GT)
    if cv2.countNonZero(red) < LINE_W[0] * w / step:
        return None
    n, _, stats, _ = cv2.connectedComponentsWithStats(red, connectivity=8)
    lines = [(bw, y + bh / 2) for x, y, bw, bh, _ in stats[1:n]
             if (LINE_W[0] * w <= bw * step <= LINE_W[1] * w and bh * step <= max(3 * step, LINE_H * h)
                 and x * step <= LINE_X * w)]
    return y0 + max(lines)[1] * step if lines else None


def _header(gray: np.ndarray, w: int, hud: float) -> tuple[float, float, float, float]:
    """(nota, x e y em px do pedaço ``gray``, escala) do melhor lugar do cabeçalho com este tamanho de HUD."""
    head = molds()[1]
    k = TILE_PX / w / hud
    x1, (y0, y1) = HEAD_AREA
    y0 = int(y0 * w)
    gray = gray[y0:int(y1 * w), :int(x1 * w)]
    if not gray.size:
        return -1.0, 0.0, 0.0, k
    small = cv2.resize(gray, None, fx=k, fy=k, interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC)
    if small.shape[0] < head.shape[0] or small.shape[1] < head.shape[1]:
        return -1.0, 0.0, 0.0, k
    note, x, y = _match(_letters(small), head)
    return note, x / k, y0 + (y + HEAD_MIDDLE) / k, k


def _block(part: np.ndarray, x: float, y: float, k: float, stretch: float) -> np.ndarray:
    """O recorte normalizado (colorido) embaixo do cabeçalho, preto fora da tela."""
    m = np.float32([[k, 0, BLOCK_AT[1] - x * k], [0, k * stretch, BLOCK_AT[0] - y * k * stretch]])
    if k < 0.7:                 # tela cheia: reduz com média, senão o texto fino serrilha
        half = cv2.resize(part, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
        m[:, :2] *= 2
        part = half
    return cv2.warpAffine(part, m, (BLOCK[1], BLOCK[0]), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT)


def read(tile: np.ndarray, huds: dict | None = None, index: int = 0) -> tuple[int, float, int, int] | None:
    """(mapa, nota, o par com o losango, os pares com cadeado) da lista na tela; None sem a lista.

    O mapa é o número dele em ``molds``; o par com o losango, 0 a 3 na ordem da lista (-1: nenhum); os trancados, um bit
    por par. ``huds``: {tela: o tamanho do HUD que leu a última lista dela}, tentado antes dos outros."""
    top = underline(tile)
    if top is None:
        return None
    names, _, blocks = molds()
    w = tile.shape[1]
    part = tile[int(top):, :int(0.42 * w)]
    gray = cv2.cvtColor(part, cv2.COLOR_BGR2GRAY)
    known = (huds or {}).get(index)
    found = _header(gray, w, known) + (known,) if known is not None else None
    if found is None or found[0] < SURE:
        found = max(_header(gray, w, hud) + (hud,) for hud in HUDS)
    note, x, y, k, hud = found
    if note < HEAD_FLOOR:
        return None
    best = None
    for stretch in STRETCH:
        crop = _block(part, x, y, k, stretch)
        letters = _letters(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY))
        for i, block in enumerate(blocks):
            got, *at = _match(letters, block)
            if best is None or got > best[0]:
                best = (got, i, at, crop, letters)
    got, i, at, crop, letters = best
    if got < FLOOR:
        return None
    if huds is not None and note >= SURE:
        huds[index] = hud
    icons = _icons(crop, letters, blocks[i], at)
    return None if icons is None else (i, got, *icons)


def _icons(crop: np.ndarray, letters: np.ndarray, block: np.ndarray, at: list[int]) -> tuple[int, int] | None:
    """(o par com o losango ou -1, os bits dos trancados); None se a coluna dos ícones está fora da tela."""
    height = PITCH - 3
    light, color, white = [], [], []
    for i in range(PAIRS):
        x, y = at[0] + ICON_AT[0], at[1] + PITCH * i + ICON_AT[1]
        icon = crop[max(0, y - ICON_R):y + ICON_R + 1, max(0, x - ICON_R):x + ICON_R + 1]
        if x - ICON_R < 0 or icon.shape[0] <= ICON_R or not icon.any():
            return None
        low, high = icon.min(axis=2), icon.max(axis=2)
        color.append(int((high - low).max()))
        white.append(int(low.max()))
        shown = letters[at[1] + PITCH * i:at[1] + PITCH * i + height, at[0]:at[0] + block.shape[1]]
        mold = block[PITCH * i:PITCH * i + height][:shown.shape[0]]
        mold = mold - mold.mean()
        light.append(float((shown * mold).sum() / (mold * mold).sum()))
    dim = [v < DIM * max(light) for v in light]
    found = [i for i in range(PAIRS) if color[i] >= DIAMOND and not dim[i]]
    locked = sum(1 << i for i in range(PAIRS) if dim[i] and white[i] >= WHITE and color[i] < DIAMOND)
    return found[0] if len(found) == 1 else -1, locked
