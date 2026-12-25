"""A lista das bombs na tela de escolha (a aba LOCATIONS): no ataque, a bomb achada e as trancadas; na defesa, as trancadas.

No ataque (``read``), o analista ensinou (23/12): "quando já achamos a bomba e o jogador aperta para trocar o spawn ou
personagem aparece uma tela assim e fica um prisma na frente do bomb que foi achado". Embaixo dos pontos de entrada o
jogo escreve "Objective can be found in one of these locations." e as 4 bombs do mapa, cada uma com as duas salas:

- o losango na frente de um par é a bomb do round: amarelo, ou laranja na tela daltônica (``DIAMOND``: vale qualquer cor
  forte, porque o cadeado é branco). Só aparece depois de o time achar a bomb, na fase de drones;
- o cadeado branco, com as duas salas apagadas, é a bomb que NÃO pode ser a do round. "Quando a equipe adversária
  defensora ganha um round em um bomb, em tese ele não pode ser repetido, aí aparece esse cadeado, mas nem sempre essa
  configuração está ativada": para a bomb do próprio round, a falta do cadeado não diz nada. Para a dos rounds de antes ela
  conta, quando a metade do mapa tem pelo menos um cadeado (``bombsite._from_locks``).

É o que resolve a live em que o jogo mostrou só "BOMBS FOUND", sem dizer a bomb (SSG 17/8, no Test Server).

Na defesa (``read_votes``, no fim deste arquivo) a mesma aba tem outra lista, "OBJECTIVE LOCATION" com os votos: "NO VOTE" e
as mesmas 4 bombs, na mesma ordem, com uma bolinha na frente de cada par, ou o cadeado branco com um número dentro. O
analista (25/12, FearX 3/11 Club round 11): "a regra do cadeado vale pra gente também na defesa, veja que ganhamos
CCTV e ele ficou com cadeado". Ela só diz as trancadas: os votos não são a bomb do round, que sai na faixa embaixo dos cards
(``bombsite``).

Leitura da lista do ataque, sem OCR, como a do ``bombsite``, com moldes desenhados (``assets/lista_bombas.npz``, de
``tests/make_bomb_molds.py``; nenhum recorte de live):

1. a porta barata: o risco vermelho embaixo da aba LOCATIONS (``underline``), num pedaço pequeno da tela;
2. o cabeçalho ("Objective can be found...") dá o lugar da lista e o tamanho do HUD do jogador (``HUDS``);
3. embaixo dele, o bloco das 4 bombs de cada um dos 10 mapas, na ordem em que o jogo as escreve (``ORDER``), nas
   proporções da tela (``STRETCH``: há quem jogue com a imagem esticada). A melhor nota diz o mapa, que tem que ser o do
   round (``bombsite._in_list``);
4. cada par é achado de novo em volta do lugar dele (``_pairs_at``), e na frente dele a cor forte com o texto aceso é o
   losango, e o branco com o texto apagado é o cadeado.

Nas fotos de 95 rounds de treino, a lista foi lida em 126 telas, com o mapa certo em todas; as folgas, medidas nelas, estão
ao lado de cada número. O losango foi visto em 8 rounds de treino (dos vídeos), sempre na frente da bomb certa, e nos 53
rounds com gabarito (36 com cadeado) a certa nunca estava trancada.

A da defesa é lida do mesmo jeito, com os moldes dela e estas diferenças:

- a linha onde o mouse está é vermelha: o risco da aba é o vermelho mais de cima, e a linha anda 3 px para a esquerda;
- a linha votada, sem o mouse, é cinza clara com a letra escura (``_votes_pair``);
- o texto da trancada não apaga: só o ícone diz (``_padlock``), pelo desenho e pela largura. Na dúvida em um dos pares, a
  lista inteira não é lida, porque um cadeado a menos daria a bomb de outro round.

Nas fotos de 86 lives de treino (uma por momento), 47 telas de 27 delas (9 mapas, de 486 a 1916 px de largura), todas com o
mapa e os cadeados certos, e nenhuma lista inventada nas outras 590 telas com risco vermelho.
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
HUD_FINE = 0.0125               # o melhor deles é tentado também com isso a mais e a menos
STRETCH = (1.03, 0.91, 0.86, 0.79)      # a altura vezes isso (1,03 = a imagem sem esticar; 0,79, uma tela do SSG 17/8)
LETTERS_W = 15                  # "só letras": o cinza menos a média de 15 px na horizontal
HEAD_AREA = (0.36, (0.06, 0.30))            # onde ele é procurado, em larguras da tela: até x, e y embaixo do risco
                                # (nas listas de treino, x até 0,33 e y de 0,09 a 0,26)
HEAD_FLOOR = 0.51               # nota do cabeçalho (com a lista na tela, 0,57 ou mais; sem ela, até 0,45)
FLOOR = 0.38                    # nota do bloco das 4 bombs (0,46 ou mais; embaixo de outra coisa, até 0,28)
FLAT = 1.0                      # o pedaço liso (sem letra) não tem nota: a conta lá dá qualquer valor
SURE = 0.55                     # nota que guarda o tamanho do HUD da tela, tentado antes dos outros
BLOCK = (110, 152)              # altura e largura do recorte embaixo do cabeçalho
BLOCK_AT = (4, 16)              # onde o meio do cabeçalho e o começo dele caem nesse recorte
HEAD_MIDDLE = 6.5               # o meio do cabeçalho no molde dele

# --- Os ícones na frente dos pares -------------------------------------------------------------------------
ICON_AT = (-11, 8)              # o centro do ícone de um par, do canto do bloco (x, y)
ICON_R = 4                      # o quadrado olhado em volta dele
DIAMOND = 60                    # a cor forte (maior menos menor canal): losango 161 ou mais (81 no print do analista,
                                # muito borrado), o resto até 26
WHITE = 170                     # o branco do cadeado (menor canal): 248 ou mais, o resto até 59
SHIFT = (1, 3)                  # quanto cada par pode estar fora do lugar dele no bloco (x, y)
PAIR_H = PITCH - 3              # a altura das duas linhas de um par
BRIGHT = 98                     # o branco do texto é este percentil do pedaço dele
DIM = 0.58                      # o texto apagado: quanto ele clareia do fundo para o branco, perto do par mais claro
                                # (trancado até 0,42, os outros 0,78 ou mais)

# --- A lista da defesa ("OBJECTIVE LOCATION" | "VOTES") ---------------------------------------------------
# Mesmo tamanho normal da do ataque (``TILE_PX``, ``HUDS``), com os pares mais separados. Medido em 47 telas de 27 lives de
# treino, de 486 a 1916 px de largura
VOTES_LINE_RED = 56             # o risco no fundo avermelhado (Fortress, Chalet), onde com ``LINE_RED`` ele se junta com o mapa
VOTES_PITCH = 23                # px de um par para o outro
VOTES_AREA = (0.27, (0.0, 0.062))           # o cabeçalho: x até 0,08 e y de 0,021 a 0,029 embaixo do risco
VOTES_HEAD_FLOOR = 0.45         # nota do cabeçalho (0,65 ou mais; 0,49 em telas de 500 px, muito borradas)
VOTES_FLOOR = 0.41              # nota média dos 4 pares, cada um no lugar dele (0,47 ou mais; em outra tela, até 0,36)
VOTES_STRETCH = (1.02, 0.905, 0.855, 0.80)  # como ``STRETCH``
VOTES_BLOCK = (150, 160)        # o recorte embaixo do cabeçalho, com ele no mesmo ``BLOCK_AT``...
VOTES_AT = ((36, 47), (29, 43))             # ... e o canto do bloco dos pares nele: x 41 +- 1, y 35 +- 2
VOTES_SHIFT = (4, 3)            # a linha onde o mouse está anda 3 px para a esquerda
VOTES_PAIR_H = VOTES_PITCH - 3
VOTES_ICON = ((-18, 1), (2, 18))            # o pedaço do ícone, do canto do par: x, y
RING_CLEAR = 0.10               # bolinha ou cadeado: quanto a nota de um tem que passar a do outro. A bolinha passa 0,32 ou
LOCK_CLEAR = 0.20               # mais; o cadeado, 0,31 (0,27 no print, com o risco do analista em volta). Numa tela na metade
                                # do tamanho, uma bolinha borrada passou por cadeado com 0,13
LOCK_W = 7                      # a largura do cadeado, em px (6 e 7; a bolinha, de 8 a 11)
ICON_LIGHT = 60                 # quanto o ícone clareia do fundo, pelo menos (87 ou mais)
EDGE = 0.45                     # ... contada onde o ícone clareia tanto do que o ponto mais claro dele clareia

_molds: tuple | None = None
_votes_molds: tuple | None = None


def molds() -> tuple[list[str], np.ndarray, list[np.ndarray]]:
    """(os mapas, as letras do cabeçalho, as do bloco das 4 bombs de cada mapa)."""
    global _molds
    if _molds is None:
        with np.load(MOLDS_FILE) as z:
            _molds = ([str(n) for n in z["mapas"]], _letters(z["cabecalho"]), [_letters(m) for m in z["blocos"]])
    return _molds


def votes_molds() -> tuple[np.ndarray, list[np.ndarray], tuple[np.ndarray, np.ndarray]]:
    """Os da lista da defesa: (as letras do cabeçalho, as do bloco das 4 bombs de cada mapa, (a bolinha, o cadeado))."""
    global _votes_molds
    if _votes_molds is None:
        with np.load(MOLDS_FILE) as z:
            _votes_molds = (_letters(z["cabecalho_defesa"]), [_letters(m) for m in z["blocos_defesa"]],
                            tuple(z["icones_defesa"].astype(np.float32)))
    return _votes_molds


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
    lines = _red_lines(tile)
    return max(lines)[1] if lines else None


def _red_lines(tile: np.ndarray, least: int = LINE_RED) -> list[tuple[float, float]]:
    """(largura, altura na tela), em px, de cada risco vermelho (``least`` ou mais) que pode ser o da aba."""
    h, w = tile.shape[:2]
    (fx0, fx1), (fy0, fy1) = LINE_AREA
    step = max(1, round(w / LINE_LOOK_W))
    y0 = int(fy0 * h)
    part = tile[y0:int(fy1 * h):step, int(fx0 * w):int(fx1 * w):step]
    b, g, r = cv2.split(part)
    red = cv2.compare(cv2.subtract(r, cv2.max(b, g)), least, cv2.CMP_GT)
    if cv2.countNonZero(red) < LINE_W[0] * w / step:
        return []
    n, _, stats, _ = cv2.connectedComponentsWithStats(red, connectivity=8)
    return [(bw * step, y0 + (y + bh / 2) * step) for x, y, bw, bh, _ in stats[1:n]
            if (LINE_W[0] * w <= bw * step <= LINE_W[1] * w and bh * step <= max(3 * step, LINE_H * h)
                and x * step <= LINE_X * w)]


def _header(gray: np.ndarray, w: int, hud: float, head: np.ndarray | None = None,
            area: tuple = HEAD_AREA) -> tuple[float, float, float, float]:
    """(nota, x e y em px do pedaço ``gray``, escala) do melhor lugar do cabeçalho com este tamanho de HUD: o da lista do
    ataque, ou o molde ``head`` no lugar ``area``."""
    head = molds()[1] if head is None else head
    k = TILE_PX / w / hud
    x1, (y0, y1) = area
    y0 = int(y0 * w)
    gray = gray[y0:int(y1 * w), :int(x1 * w)]
    if not gray.size:
        return -1.0, 0.0, 0.0, k
    small = cv2.resize(gray, None, fx=k, fy=k, interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC)
    if small.shape[0] < head.shape[0] or small.shape[1] < head.shape[1]:
        return -1.0, 0.0, 0.0, k
    note, x, y = _match(_letters(small), head)
    return note, x / k, y0 + (y + HEAD_MIDDLE) / k, k


def _find_header(gray: np.ndarray, w: int, known: float | None, *where) -> tuple[float, float, float, float, float]:
    """(..., como em ``_header``, e o tamanho do HUD) do melhor tamanho: o ``known``, se ele der uma nota ``SURE``."""
    if known is not None:
        found = _header(gray, w, known, *where)
        if found[0] >= SURE:
            return *found, known
    found = max(_header(gray, w, hud, *where) + (hud,) for hud in HUDS)
    return max(found, *(_header(gray, w, hud, *where) + (hud,) for hud in (found[4] - HUD_FINE, found[4] + HUD_FINE)))


def _block(part: np.ndarray, x: float, y: float, k: float, stretch: float, size: tuple[int, int] = BLOCK) -> np.ndarray:
    """O recorte normalizado (colorido) embaixo do cabeçalho, preto fora da tela."""
    m = np.float32([[k, 0, BLOCK_AT[1] - x * k], [0, k * stretch, BLOCK_AT[0] - y * k * stretch]])
    if k < 0.7:                 # tela cheia: reduz com média, senão o texto fino serrilha
        half = cv2.resize(part, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
        m[:, :2] *= 2
        part = half
    return cv2.warpAffine(part, m, (size[1], size[0]), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT)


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
    note, x, y, k, hud = _find_header(gray, w, (huds or {}).get(index))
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


def _pairs_at(letters: np.ndarray, block: np.ndarray, at: list[int]) -> list[tuple[int, int]]:
    """O canto (x, y) de cada par no recorte: o do bloco, acertado par a par (até ``SHIFT``), porque num esticamento que não
    está em ``STRETCH`` os de baixo caem fora do lugar."""
    (sx, sy), out = SHIFT, []
    wide = cv2.copyMakeBorder(letters, sy, sy, sx, sx, cv2.BORDER_CONSTANT, value=0)
    for i in range(PAIRS):
        x, y = at[0], at[1] + PITCH * i
        area = wide[y:y + PAIR_H + 2 * sy, x:x + block.shape[1] + 2 * sx]
        note, dx, dy = _match(area, block[PITCH * i:PITCH * i + PAIR_H])
        out.append((x + dx - sx, y + dy - sy) if note > 0 else (x, y))
    return out


def _icons(crop: np.ndarray, letters: np.ndarray, block: np.ndarray, at: list[int]) -> tuple[int, int] | None:
    """(o par com o losango ou -1, os bits dos trancados); None se a coluna dos ícones está fora da tela."""
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY).astype(np.float32)
    light, color, white = [], [], []
    for i, (x0, y0) in enumerate(_pairs_at(letters, block, at)):
        x, y = x0 + ICON_AT[0], y0 + ICON_AT[1]
        icon = crop[max(0, y - ICON_R):y + ICON_R + 1, max(0, x - ICON_R):x + ICON_R + 1]
        if x - ICON_R < 0 or icon.shape[0] <= ICON_R or not icon.any():
            return None
        low, high = icon.min(axis=2), icon.max(axis=2)
        color.append(int((high - low).max()))
        white.append(int(low.max()))
        text = block[PITCH * i:PITCH * i + PAIR_H].max(axis=0)
        shown = gray[max(0, y0):y0 + PAIR_H, x0:x0 + int(np.flatnonzero(text > text.max() / 5)[-1]) + 1]
        back = float(np.median(shown))
        light.append((float(np.percentile(shown, BRIGHT)) - back) / max(1.0, 255 - back))
    dim = [v < DIM * max(light) for v in light]
    found = [i for i in range(PAIRS) if color[i] >= DIAMOND and not dim[i]]
    locked = sum(1 << i for i in range(PAIRS) if dim[i] and white[i] >= WHITE and color[i] < DIAMOND)
    return found[0] if len(found) == 1 else -1, locked


# ---------------------------------------------------------------------------- a lista da defesa

def read_votes(tile: np.ndarray, huds: dict | None = None, index: int = 0) -> tuple[int, float, int] | None:
    """(mapa, nota, os pares com cadeado) da lista da defesa na tela, como em ``read``; None sem a lista, ou com uma linha
    dela em que não dá para saber se há cadeado. ``huds``: {tela: (tamanho do HUD, esticamento) da última lista dela}."""
    head, blocks, _ = votes_molds()
    known, shape = (huds or {}).get(index) or (None, None)
    w = tile.shape[1]
    top = None
    for least in (LINE_RED, VOTES_LINE_RED):
        # (a linha onde o mouse está também é vermelha: o risco da aba é o de cima)
        line = min((int(y) for _, y in _red_lines(tile, least)), default=None)
        if line is None or line == top:
            continue
        top = line
        part = tile[top:, :int(0.42 * w)]
        gray = cv2.cvtColor(part, cv2.COLOR_BGR2GRAY)
        note, x, y, k, hud = _find_header(gray, w, known, head, VOTES_AREA)
        if note >= VOTES_HEAD_FLOOR:
            break
    else:
        return None
    (ax0, ax1), (ay0, ay1) = VOTES_AT
    best = None
    for stretch in sorted(VOTES_STRETCH, key=lambda s: s != shape):
        crop = _block(part, x, y, k, stretch, VOTES_BLOCK)
        letters = _letters(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY))
        for i, block in enumerate(blocks):
            got, dx, dy = _match(letters[ay0:ay1 + block.shape[0], ax0:ax1 + block.shape[1]], block)
            if best is None or got > best[0]:
                best = (got, i, (ax0 + dx, ay0 + dy), crop, letters, stretch)
        if stretch == shape and best[0] >= SURE:                # (o mesmo da última: não precisa tentar os outros)
            break
    _, i, at, crop, letters, stretch = best
    pairs = [_votes_pair(letters, blocks[i], at, n) for n in range(PAIRS)]
    got = sum(pair[0] for pair in pairs) / PAIRS
    if got < VOTES_FLOOR:
        return None
    if huds is not None and note >= SURE:
        huds[index] = hud, stretch
    locks = [_padlock(crop, *pair[1:]) for pair in pairs]
    return None if None in locks else (i, got, sum(1 << n for n, locked in enumerate(locks) if locked))


def _votes_pair(letters: np.ndarray, block: np.ndarray, at: tuple[int, int], n: int) -> tuple[float, int, int, bool]:
    """(nota, x e y do canto, letra escura?) do par ``n`` do bloco. A linha votada, sem o mouse, fica cinza clara com a letra
    escura: lá vale a semelhança ao contrário."""
    (sx, sy), (x, y) = VOTES_SHIFT, (at[0], at[1] + VOTES_PITCH * n)
    mold = block[VOTES_PITCH * n:VOTES_PITCH * n + VOTES_PAIR_H]
    area = letters[y - sy:y + VOTES_PAIR_H + sy, x - sx:x + block.shape[1] + sx]
    low, high, (lx, ly), (hx, hy) = cv2.minMaxLoc(cv2.matchTemplate(area, mold, cv2.TM_CCOEFF_NORMED))
    dark = -low > high
    dx, dy = (lx, ly) if dark else (hx, hy)
    return max(high, -low), x - sx + dx, y - sy + dy, dark


def _padlock(crop: np.ndarray, x: int, y: int, dark: bool) -> bool | None:
    """O par com o canto do texto em (x, y) tem o cadeado no lugar da bolinha? None na dúvida. O texto dele não apaga, como na
    lista do ataque: só o ícone diz."""
    if dark:                                    # (a votada)
        return False
    (x0, x1), (y0, y1) = VOTES_ICON
    icon = crop[y + y0:y + y1, x + x0:x + x1]
    white = icon.min(axis=2).astype(np.float32)             # (o fundo vermelho some)
    ring, lock = (float(cv2.matchTemplate(white, mold, cv2.TM_CCOEFF_NORMED).max()) for mold in votes_molds()[2])
    light = white.max(axis=0) - np.median(white)
    if light.max() < ICON_LIGHT:
        return None
    if ring >= lock + RING_CLEAR:
        return False
    red = icon[:, :, 2].astype(np.float32) - icon[:, :, :2].max(axis=2)
    wide = np.flatnonzero(light > EDGE * light.max())
    if np.median(red) > LINE_RED:               # a linha do mouse: a bolinha cheia da votada, ou um cadeado (não se sabe)
        return False if wide[-1] - wide[0] >= LOCK_W else None
    return True if lock >= ring + LOCK_CLEAR and wide[-1] - wide[0] < LOCK_W else None
