"""Leitura do placar que aparece entre os rounds.

    BOMB
    VILLA
    YOUR TEAM          (caixa na cor do nosso time)
            6
    ENEMY TEAM         (caixa na cor do adversário)
            5

O placar diz sozinho a que round pertence: nosso + deles = rounds jogados.
"""

from __future__ import annotations

import re
import zipfile
import zlib
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

import cv2
import numpy as np

from .banner import (
    LOSS, WIN, BannerReader, OcrLine, crop_fraction, normalize, normalize_frame, parse_main_line, team_side,
)

# Região (frações da tela) com o nome do mapa, os rótulos e os números.
SCORE_REGION = (0.06, 0.10, 0.52, 0.90)

MAPS = {
    "BANK": "Bank", "BORDER": "Border", "CHALET": "Chalet", "CLUBHOUSE": "Clubhouse",
    "COASTLINE": "Coastline", "CONSULATE": "Consulate", "KAFE": "Kafe", "KAFEDOSTOYEVSKY": "Kafe",
    "KANAL": "Kanal", "OREGON": "Oregon", "OUTBACK": "Outback", "SKYSCRAPER": "Skyscraper",
    "THEMEPARK": "Theme Park", "VILLA": "Villa", "NIGHTHAVENLABS": "Nighthaven Labs",
    "NIGHTHAVEN": "Nighthaven Labs", "EMERALDPLAINS": "Emerald Plains", "LAIR": "Lair",
    "STADIUM": "Stadium", "STADIUMBRAVO": "Stadium Bravo", "STADIUMALPHA": "Stadium Alpha",
    "FORTRESS": "Fortress", "HEREFORDBASE": "Hereford Base", "HEREFORD": "Hereford Base",
    "HOUSE": "House", "PRESIDENTIALPLANE": "Presidential Plane", "FAVELA": "Favela",
    "TOWER": "Tower", "YACHT": "Yacht", "CLOSEQUARTER": "Close Quarter",
    "BARTLETTUNIVERSITY": "Bartlett University", "UNIVERSITY": "Bartlett University",
    "DISTRICT": "District",
}

_DIGITS = re.compile(r"^[0-9]{1,2}$")
_DIGIT_FIX = str.maketrans({"O": "0", "D": "0", "I": "1", "L": "1", "|": "1"})


@dataclass
class Score:
    us: int
    them: int
    map_name: str | None = None
    # Linha do tempo do topo do placar: resultado de cada round já jogado, em
    # ordem (célula colorida em cima = nós, embaixo = eles). Só vem preenchida
    # quando bate com os números do placar.
    timeline: list[str] | None = None
    # Causa de cada round já jogado, pelo ícone branco dentro da célula da linha do
    # tempo, uma letra por round: K = kills, O = objetivo, T = tempo, ? = não deu
    # para ler. Vem de uma leitura própria da grade (``timeline_grid``), que não
    # mexe em ``timeline``: ``cause_results`` é o W/L de cada célula nessa leitura.
    causes: str | None = None
    cause_results: str | None = None
    # Nosso lado na 1ª metade ("ATK" ou "DEF"), pelos rótulos ao lado das fileiras.
    side: str | None = None

    @property
    def rounds_played(self) -> int:
        return self.us + self.them


def match_map(text: str) -> str | None:
    s = normalize(text)
    if len(s) < 4:
        return None
    best, name = 0.0, None
    for key, pretty in MAPS.items():
        ratio = SequenceMatcher(None, s, key).ratio()
        if ratio > best:
            best, name = ratio, pretty
    return name if best >= 0.8 else None


def _digits_from_text(text: str) -> int | None:
    s = normalize(text).translate(_DIGIT_FIX)
    return int(s) if _DIGITS.match(s) else None


def _glyphs(region: np.ndarray, min_height: float, adaptive: bool = False) -> list[tuple[int, int, np.ndarray, float]]:
    """Caracteres brancos grandes da região, da esquerda p/ direita:
    (x0, x1, imagem preto-no-branco de ~40 px, largura/altura original)."""
    if region.size == 0:
        return []
    if adaptive:
        # Texto claro mas não branco puro (ex.: "ROUND N" pequeno): limiar automático (Otsu).
        gray = cv2.cvtColor(region, cv2.COLOR_BGR2GRAY)
        _, mask = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        if mask.mean() > 127:  # o texto tem que ser a parte clara e minoritária
            return []
    else:
        px = region.astype(np.int16)
        mn = px.min(axis=2)
        mask = ((mn > 165) & (px.max(axis=2) - mn < 70)).astype(np.uint8) * 255
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    if n <= 1:
        return []
    tallest = stats[1:, 3].max()
    if tallest < min_height:
        return []
    comps = [k for k in range(1, n) if stats[k, 3] >= 0.6 * tallest and stats[k, 2] <= 1.2 * tallest]
    # Pedaços que se sobrepõem na horizontal são o mesmo caractere (ex.: um "5" partido).
    groups: list[list[int]] = []
    for k in sorted(comps, key=lambda k: stats[k, 0]):
        if groups and stats[k, 0] <= max(stats[j, 0] + stats[j, 2] for j in groups[-1]) + 1:
            groups[-1].append(k)
        else:
            groups.append([k])
    out = []
    for group in groups:
        keep = np.isin(labels, group).astype(np.uint8) * 255
        ys, xs = np.nonzero(keep)
        glyph = 255 - keep[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
        aspect = glyph.shape[1] / glyph.shape[0]
        glyph = cv2.resize(glyph, None, fx=40.0 / glyph.shape[0], fy=40.0 / glyph.shape[0],
                           interpolation=cv2.INTER_NEAREST)
        out.append((int(xs.min()), int(xs.max()) + 1, glyph, aspect))
    return out


def _digit_images(region: np.ndarray, min_height: float) -> list[np.ndarray]:
    return [g[2] for g in _glyphs(region, min_height)]


def _read_digit(reader: BannerReader, glyph: np.ndarray) -> str | None:
    """Um dígito sozinho confunde o reconhecedor ("0" vira "o"/"α"); duplicado ("00") ele acerta."""
    gap = np.full((glyph.shape[0], max(6, glyph.shape[1] // 3)), 255, np.uint8)
    for img in (np.hstack([glyph, gap, glyph]), glyph):
        padded = cv2.copyMakeBorder(img, 12, 12, 24, 24, cv2.BORDER_CONSTANT, value=255)
        text, _ = reader.recognize(cv2.cvtColor(padded, cv2.COLOR_GRAY2BGR))
        text = normalize(text).translate(_DIGIT_FIX)
        if len(text) == 2 and text[0] == text[1] and text[0].isdigit():
            return text[0]
        if len(text) == 1 and text.isdigit():
            return text
    return None


def _number_for(label: OcrLine, lines: list[OcrLine], image: np.ndarray, reader: BannerReader) -> int | None:
    # 1) O OCR às vezes lê "YOURTEAM6" numa linha só.
    tail = re.search(r"(\d{1,2})$", normalize(label.text))
    if tail:
        return int(tail.group(1))
    h = label.height
    w = label.right - label.left
    x0, x1 = label.left + 0.25 * w, label.right + 0.25 * w
    y0, y1 = label.bottom - 0.1 * h, label.bottom + 2.6 * h
    # 2) Linha só de dígitos logo abaixo do rótulo.
    for ln in lines:
        cy, cx = (ln.top + ln.bottom) / 2, (ln.left + ln.right) / 2
        if y0 <= cy <= y1 and x0 <= cx <= x1:
            value = _digits_from_text(ln.text)
            if value is not None:
                return value
    # 3) Dígitos isolados: o detector do OCR costuma não enxergar 1 caractere sozinho.
    region = image[max(0, int(y0)):int(y1), max(0, int(x0)):int(x1)]
    digits = [_read_digit(reader, g) for g in _digit_images(region, min_height=0.8 * h)]
    if not digits or len(digits) > 2 or any(d is None for d in digits):
        return None
    return int("".join(digits))


def read_scoreboard(reader: BannerReader, tile: np.ndarray) -> Score | None:
    """Lê o placar de uma tela. None se a tela não está mostrando o placar."""
    frame = normalize_frame(tile)
    crop = crop_fraction(frame, SCORE_REGION)
    lines = reader.ocr(crop)
    labels: dict[str, tuple[float, OcrLine]] = {}
    found: dict[str, list[OcrLine]] = {WIN: [], LOSS: []}
    for ln in lines:
        side, score = team_side(ln.text)
        if side:
            found[side].append(ln)
        if side and score > labels.get(side, (0.0, None))[0]:
            labels[side] = (score, ln)
    if WIN not in labels or LOSS not in labels:
        return None
    # O par de sempre primeiro (o rótulo mais parecido de cada lado). Só se ele não der
    # placar e houver mais de um rótulo de algum lado é que os outros pares são tentados.
    pairs = [(labels[WIN][1], labels[LOSS][1])]
    if len(found[WIN]) > 1 or len(found[LOSS]) > 1:
        pairs += [p for p in _stacked_labels(found[WIN], found[LOSS])
                  if p[0] is not pairs[0][0] or p[1] is not pairs[0][1]]
    for attempt, (ours, theirs) in enumerate(pairs):
        if not ours.bottom < theirs.top:  # YOUR TEAM fica acima de ENEMY TEAM
            continue
        us = _number_for(ours, lines, crop, reader)
        them = _number_for(theirs, lines, crop, reader) if us is not None else None
        if us is None or them is None or us > 20 or them > 20:
            continue
        # Por um par alternativo o 0-0 fica sem leitura, como sempre ficou: não tem round
        # nem ícone para dar, e antes do 1º banner do mapa só traria o nome dele, que sem
        # o lobby achado a montagem dos rounds entrega ao mapa anterior.
        if attempt == 0 or us + them > 0:
            break
    else:
        return None
    map_lines = [ln for ln in lines if ln.bottom <= ours.top and match_map(ln.text)]
    name = match_map(map_lines[0].text) if map_lines else None
    timeline = None
    # Por um par alternativo (TAB por cima da fase de bans) a linha do tempo fica de fora:
    # com o fundo claro dessa tela ela sai com células a mais ou na fileira errada, só a
    # contagem de W e L a seguraria, e é ela que passa por cima do banner na montagem.
    if map_lines and attempt == 0:
        # A linha do tempo passa da metade da tela: lê no quadro inteiro.
        ox, oy = int(frame.shape[1] * SCORE_REGION[0]), int(frame.shape[0] * SCORE_REGION[1])
        line = map_lines[0]
        shifted = OcrLine(line.box + np.array([ox, oy], dtype=np.float32), line.text, line.score)
        timeline = read_timeline(frame, shifted)
        if timeline is not None and (timeline.count(WIN), timeline.count(LOSS)) != (us, them):
            timeline = None  # não bate com o placar: descarta
    score = Score(us, them, name, timeline)
    # Causa de cada round e nosso lado: informação a mais, lida na tela como veio
    # (os ícones são pequenos demais para a altura padrão). Não muda o que está acima.
    anchor = map_lines[0] if map_lines else _map_like_line(lines, ours)
    if anchor is not None and us + them > 0 and _CAUSE_FILE.exists():
        ox, oy = int(frame.shape[1] * SCORE_REGION[0]), int(frame.shape[0] * SCORE_REGION[1])
        box = (anchor.box + np.array([ox, oy], dtype=np.float32)) * (tile.shape[0] / frame.shape[0])
        try:
            grid = timeline_grid(tile, box, us, them)
            if grid is not None:
                causes, side = read_causes(tile, grid)
                score.causes, score.cause_results, score.side = causes, grid.results, side
        except (cv2.error, ValueError, IndexError, ArithmeticError,
                OSError, EOFError, KeyError, zipfile.BadZipFile):
            pass      # imagem estranha, ou o arquivo dos moldes estragado: fica sem a causa;
                      # o placar lido continua valendo
    return score


def _stacked_labels(ours: list[OcrLine], theirs: list[OcrLine]) -> list[tuple[OcrLine, OcrLine]]:
    """Pares ("YOUR TEAM", "ENEMY TEAM") com a cara do placar: um logo em cima do outro, na
    mesma coluna e da mesma largura; os mais próximos primeiro. Com o TAB aberto na fase
    de bans, na escolha de operador ou na preparação, a barra de cima da tela também diz
    "YOUR TEAM a | b ENEMY TEAM", e o rótulo dela pode ser o mais parecido (M80 10/12,
    Fortress, 3-3). Nos placares lidos de tests/data os centros dos dois rótulos diferem em
    até 8% da largura do rótulo, as larguras em até 17% e o vão entre eles vai de 0,75 a
    1,04 largura; o rótulo da barra de cima fica a mais de uma largura e meia para o lado.
    Cada rótulo só entra no par mais próximo dele: um "YOUR TEAM" solto mais acima (ou a
    frase da fase de bans, que o OCR às vezes dá como rótulo) não forma par com o "ENEMY
    TEAM" de um placar que já tem o seu."""
    def width(ln: OcrLine) -> float:
        return ln.right - ln.left

    pairs = sorted((b.top - a.bottom, i, j) for i, a in enumerate(ours) for j, b in enumerate(theirs)
                   if 0 < b.top - a.bottom <= 2.0 * max(width(a), width(b))
                   and max(width(a), width(b)) <= 1.5 * min(width(a), width(b))
                   and abs(a.cx - b.cx) <= 0.25 * max(width(a), width(b)))
    out, used_ours, used_theirs = [], set(), set()
    for _, i, j in pairs:
        if i not in used_ours and j not in used_theirs:
            used_ours.add(i)
            used_theirs.add(j)
            out.append((ours[i], theirs[j]))
    return out


def _map_like_line(lines: list[OcrLine], ours: OcrLine) -> OcrLine | None:
    """Nome do mapa mal lido (ex.: "KAFEUUSTUYEVSXY" numa tela pequena): a linha acima
    do "YOUR TEAM" mais parecida com um nome de mapa. Não serve para dar nome ao
    mapa, só para achar a linha do tempo, que fica ao lado dela."""
    best, found = 0.0, None
    for ln in lines:
        text = normalize(ln.text)
        if ln.bottom > ours.top or len(text) < 4:
            continue
        ratio = max(SequenceMatcher(None, text, key).ratio() for key in MAPS)
        if ratio > best:
            best, found = ratio, ln
    return found if best >= 0.55 else None


def read_timeline(image: np.ndarray, map_line: OcrLine) -> list[str] | None:
    """Lê a linha do tempo ao lado do nome do mapa.

    Cada round jogado é uma célula na cor do time que venceu: na fileira de cima
    se fomos nós, na de baixo se foram eles. Rounds não jogados são losangos
    pequenos e o round atual fica branco nas duas fileiras, então só as células
    coloridas contam, da esquerda para a direita (os rounds são jogados em ordem).
    As células são mais claras que o fundo do painel; algumas cores de time
    (azul acinzentado) quase não são saturadas, por isso o critério é brilho.
    """
    h = map_line.height
    x0 = int(map_line.right + 0.5 * h)
    x1 = int(min(image.shape[1], map_line.left + 0.62 * image.shape[1]))
    y0 = int(max(0, map_line.top - 1.3 * h))
    y1 = int(min(image.shape[0], map_line.bottom + 0.2 * h))  # a fileira de baixo acaba com o nome do mapa
    if x1 - x0 < 3 * h or y1 - y0 < h:
        return None
    hsv = cv2.cvtColor(image[y0:y1, x0:x1], cv2.COLOR_BGR2HSV)
    value = hsv[:, :, 2].astype(np.int16)
    background = np.percentile(value, 40)
    mask = ((value >= background + 35) & (hsv[:, :, 1] >= 25)).astype(np.uint8) * 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    n, _, stats, centroids = cv2.connectedComponentsWithStats(mask, connectivity=8)
    comps = []
    for k in range(1, n):
        x, y, w, ch, area = (int(v) for v in stats[k])
        if (area >= 0.12 * h * h and w >= 0.4 * h and 0.25 * h <= ch <= 1.5 * h and w <= 12 * h
                and area >= 0.35 * w * ch):  # o ícone branco no meio da célula abre um buraco
            comps.append((float(centroids[k][0]), float(centroids[k][1]), x, w, ch))
    if not comps:
        return None
    comps.sort(key=lambda c: c[0])
    # Largura de UMA célula: as células têm ~1,6x a altura; blocos mais largos são
    # várias células da mesma cor encostadas.
    single = sorted(w for _, _, _, w, ch in comps if w <= 2.2 * ch)
    cell_w = single[len(single) // 2] if single else 1.6 * sorted(ch for *_, ch in comps)[len(comps) // 2]
    centers = [cx for cx, _, _, w, _ in comps if w <= 1.4 * cell_w]
    diffs = sorted(b - a for a, b in zip(centers, centers[1:]) if b - a > 0.5 * cell_w)
    pitch = diffs[len(diffs) // 2] if diffs else 1.25 * cell_w
    # Células vizinhas da mesma cor (ex.: dois W seguidos) podem virar um bloco só: divide pelo espaçamento.
    cells: list[tuple[float, float]] = []
    for cx, cy, left, w, _ in comps:
        count = max(1, int(round((w + (pitch - cell_w)) / pitch)))
        for i in range(count):
            cells.append((left + w * (i + 0.5) / count, cy))
    cells.sort()
    middle = (map_line.top - y0) + 0.1 * h
    ys = [cy for _, cy in cells]
    if max(ys) - min(ys) > 0.5 * h:
        middle = (min(ys) + max(ys)) / 2  # células nas duas fileiras: separa pelo meio
    # Coluna com as duas fileiras acesas é o round atual: ele e o que vem depois não contam.
    result: list[str] = []
    for i, (cx, cy) in enumerate(cells):
        same_column = [c for c in cells if abs(c[0] - cx) < 0.4 * pitch]
        if any(c[1] < middle for c in same_column) and any(c[1] >= middle for c in same_column):
            break
        if result and cx - cells[i - 1][0] > 2.4 * pitch:
            # Vão grande: acabou a linha do tempo (o que vem depois é outra coisa).
            # Se faltou uma célula no meio, a contagem não bate com o placar e a
            # leitura é descartada por quem chamou.
            break
        result.append(WIN if cy < middle else LOSS)
    return result or None


# --------------------------------------------------------------------------
# Causa de cada round (ícone da célula) e nosso lado (rótulos ATK/DEF)
# --------------------------------------------------------------------------
#
# A linha do tempo tem 14 colunas (6 + 6 + 2 de prorrogação) e duas fileiras; em
# toda coluna cada fileira tem um ponto ou ícone claro. No round jogado, a célula do
# time que venceu fica colorida e com um ícone branco: mira = o round acabou nas
# kills, losango = acabou no objetivo (a bomba explodiu ou foi desativada),
# ampulheta = o tempo acabou. Acima da fileira de cima e abaixo da de baixo, no meio
# de cada metade, está o lado de cada time ("ATK"/"DEF"): o de cima é o nosso.
# Numa tela da grade (626 px de largura) a coluna tem ~17 px, o ícone ~7 px e o
# rótulo ~11x5 px; numa live de uma tela só (1916 px), 3x isso; e cada jogador usa
# uma escala de interface. Por isso a grade é medida na própria imagem (pente de
# colunas) e ícones e rótulos são comparados com moldes numa escala fixa.

CAUSE_KILLS, CAUSE_OBJECTIVE, CAUSE_TIME, CAUSE_UNREAD = "K", "O", "T", "?"
ATK, DEF = "ATK", "DEF"

_CAUSE_FILE = Path(__file__).resolve().parent / "assets" / "placar_causa.npz"
# Distância entre colunas (px) na escala dos moldes, e quanto cada molde é ampliado.
_REF_PITCH = 17.0
_ICON_ZOOM, _ICON_W, _ICON_H = 1.5, 24, 18
_LABEL_ZOOM = 3.0
_HALF = 6                      # colunas por metade
# Diferença mínima de cor entre as duas fileiras, na coluna mais fraca, para a
# leitura da grade valer (abaixo disso o W/L das células não é confiável).
GRID_MIN_STRENGTH = 25.0
# Placar com as células todas do mesmo resultado (1-0, 0-3...): o W/L não confere a grade. O
# espaçamento é conferido pelas marcas das 14 colunas (diferença máxima entre os dois) e a coluna
# do round 1 pelo lugar: fica a 5,4 colunas da borda esquerda do nome do mapa (entre 4,0 e 6,5
# em 1495 das 1496 grades conferidas pelo W/L no estudo, nas 3 escalas de vídeo e nas 4 de
# interface; aqui, o máximo aceito: a coluna do round 2 ainda passa, a do round 3 não).
GRID_PITCH_TOLERANCE = 0.08
GRID_FIRST_COLUMN_MAX = 6.9
# Correlação mínima com o molde, e vantagem mínima sobre o segundo, para o ícone valer.
ICON_MIN_SCORE = 0.45
ICON_MIN_MARGIN = 0.06
# Vantagem média mínima (correlação com "ATK" menos com "DEF") para o lado valer.
SIDE_MIN_MARGIN = 0.04

_templates: dict | None = None


def cause_templates() -> dict:
    """Moldes dos ícones (K, O, T) e dos rótulos (ATK, DEF): médias de recortes reais."""
    global _templates
    if _templates is None:
        try:
            with np.load(_CAUSE_FILE) as z:
                _templates = {key: z[key].astype(np.float32) for key in z.files}
        except (zlib.error, NotImplementedError, RuntimeError) as exc:
            # arquivo com o tamanho certo e um pedaço do meio estragado: o zip abre, mas o molde
            # não descomprime. Sai como os outros erros de arquivo (``read_scoreboard`` fica sem a causa)
            raise OSError(f"{_CAUSE_FILE.name} estragado: {exc!r}") from exc
    return _templates


@dataclass
class TimelineGrid:
    """Grade da linha do tempo, em pixels da tela: centro da coluna do round 1,
    distância entre colunas, altura das duas fileiras de ícones e o W/L de cada
    round já jogado (a célula do round N fica na coluna N)."""

    first: float
    pitch: float
    top: float
    bottom: float
    results: str
    strength: float = 0.0


def _comb(profile: np.ndarray, lo: float, hi: float, unit: float) -> tuple[float, float] | None:
    """Pente que melhor casa com o perfil: (distância entre dentes, posição do 1º).
    Mede o contraste entre os dentes e os vãos em 12 dentes SEGUIDOS (a linha do
    tempo é contínua; meio espaçamento alterna coluna/vão e perde)."""
    xs = np.arange(len(profile), dtype=np.float64)
    best = None
    for pitch in np.arange(lo, hi, 0.05 * unit):
        teeth = int((len(profile) - 1 - pitch / 2) / pitch) + 1
        if teeth < 6:
            continue
        phases = np.arange(0.0, pitch, 0.25 * unit)
        at = phases[:, None] + pitch * np.arange(teeth)[None, :]
        valid = at < len(profile) - 1 - pitch / 2
        diff = np.where(valid, np.interp(at, xs, profile) - np.interp(at + pitch / 2, xs, profile), 0.0)
        count = valid.sum(axis=1)
        if teeth >= 12:
            run = np.cumsum(np.pad(diff, ((0, 0), (1, 0))), axis=1)
            windows = (run[:, 12:] - run[:, :-12]) / 12.0
            starts = np.arange(windows.shape[1])[None, :]
            windows = np.where(starts + 12 <= count[:, None], windows, -np.inf)
            value = windows.max(axis=1)
            short = count < 12
            if short.any():
                value = np.where(short, diff.sum(axis=1) / np.maximum(count, 1), value)
        else:
            value = diff.sum(axis=1) / np.maximum(count, 1)
        value = np.where(count >= 6, value, -np.inf)
        k = int(np.argmax(value))
        if best is None or value[k] > best[0]:
            best = (float(value[k]), float(pitch), float(phases[k]))
    return None if best is None or not np.isfinite(best[0]) else (best[1], best[2])


def _refine_comb(profile: np.ndarray, pitch: float, phase: float) -> tuple[float, float]:
    """Ajusta o pente pelos centros de massa das colunas (reta x = a + b*k)."""
    xs = np.arange(len(profile), dtype=np.float64)
    for _ in range(2):
        centers = np.arange(phase, len(profile) - 0.5 * pitch, pitch)
        ks, cs, ws = [], [], []
        for k, c in enumerate(centers):
            a, b = int(round(c - 0.3 * pitch)), int(round(c + 0.3 * pitch)) + 1
            if a < 0 or b > len(profile):
                continue
            mass = float(profile[a:b].sum())
            if mass > 0:
                ks.append(k)
                cs.append(float((profile[a:b] * xs[a:b]).sum()) / mass)
                ws.append(mass)
        if len(ks) < 4:
            break
        top = np.argsort(ws)[::-1][:14]
        slope, start = np.polyfit(np.array(ks)[top], np.array(cs)[top], 1, w=np.sqrt(np.array(ws)[top]))
        if not 0.7 * pitch < slope < 1.3 * pitch:
            break
        pitch, phase = float(slope), float(start)
        while phase - pitch >= -0.3 * pitch:
            phase -= pitch
        while phase < -0.3 * pitch:
            phase += pitch
    return pitch, phase


def timeline_grid(tile: np.ndarray, map_box: np.ndarray, us: int, them: int) -> TimelineGrid | None:
    """Acha a grade da linha do tempo ao lado do nome do mapa (``map_box``: os 4
    cantos da linha do nome, em pixels de ``tile``) e o W/L de cada round jogado.
    None se a grade não aparece ou as células não fecham com o placar ``us``-``them``."""
    box = np.asarray(map_box, dtype=np.float32)
    (mx0, my0), (mx1, my1) = box.min(axis=0), box.max(axis=0)
    h = float(my1 - my0)
    played = us + them
    if h < 4 or played < 1:
        return None
    by0, by1 = int(max(0, my0 - 0.75 * h)), int(min(tile.shape[0], my1 + 0.25 * h))
    bx0, bx1 = int(mx1 + 0.3 * h), int(min(tile.shape[1], mx0 + 30 * h))
    if bx1 - bx0 < 8 * h or by1 - by0 < h:
        return None
    hsv = cv2.cvtColor(tile[by0:by1, bx0:bx1], cv2.COLOR_BGR2HSV)
    value, sat = hsv[:, :, 2], hsv[:, :, 1]
    white = ((value >= 165) & (sat <= 110)).astype(np.float64)
    # 1) colunas: o branco de cada coluna de pixels, na faixa das duas fileiras
    ya, yb = max(0, int(my0 - 0.5 * h) - by0), int(my0 + 0.9 * h) - by0
    profile = white[ya:yb].sum(axis=0)
    found = _comb(profile, 0.75 * h, 2.2 * h, h / 10.8)
    if found is None:
        return None
    pitch, phase = _refine_comb(profile, *found)
    checked = us > 0 and them > 0     # com round ganho e perdido, o W/L do passo 3 confere a grade
    if not checked:
        # Só os ícones dos rounds jogados e os losangos mais claros passam no branco: com 1 a 3
        # rounds o pente casa com outra coisa (as linhas entre as metades, a 6 colunas uma da
        # outra, e um losango a cada 3 colunas: 1,5x o espaçamento). As marcas claras das 14
        # colunas (toda coluna tem uma em cada fileira, jogada ou não) dão o espaçamento em
        # qualquer placar: se for outro, vale o delas.
        k = max(3, int(round(0.7 * h)) | 1)
        marks = cv2.morphologyEx(value, cv2.MORPH_TOPHAT, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
        marks = marks[ya:yb].astype(np.float64).sum(axis=0)
        marks = np.minimum(marks, np.percentile(marks, 90))   # a linha fina não pesa mais que uma coluna
        other = _comb(marks, 0.75 * h, 2.2 * h, h / 10.8)
        if other is not None:
            by_marks = _refine_comb(marks, *other)
            if abs(pitch / by_marks[0] - 1) > GRID_PITCH_TOLERANCE:
                pitch, phase = by_marks
    centers = np.arange(phase, len(profile) - 0.5 * pitch, pitch)
    if len(centers) < played:
        return None
    # 2) fileiras: brilho "de ícone" (o que some numa abertura morfológica; pega até
    #    os pontinhos cinza), só nas colunas
    in_column = np.zeros(len(profile), bool)
    for c in centers:
        in_column[max(0, int(round(c - 0.3 * pitch))):int(round(c + 0.3 * pitch)) + 1] = True
    k = max(3, int(round(0.5 * pitch)) | 1)
    tophat = cv2.morphologyEx(value, cv2.MORPH_TOPHAT, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    rows = np.convolve(tophat[:, in_column].astype(np.float64).sum(axis=1), np.ones(3) / 3, mode="same")
    best = None
    for top in range(int(my0 - 0.5 * h) - by0, int(my0 + 0.25 * h) - by0 + 1):
        for gap in range(int(np.floor(0.55 * pitch)), int(np.ceil(0.74 * pitch)) + 1):
            if top < 0 or top + gap >= len(rows):
                continue
            a, b = rows[top], rows[top + gap]
            score = min(a, b) + 0.25 * (a + b)
            if best is None or score > best[0]:
                best = (score, top, top + gap)
    if best is None:
        return None
    _, top, bottom = best
    # 3) em cada coluna, qual fileira está colorida: cor (brilho + saturação fora do
    #    branco) e tamanho do ícone branco (a outra fileira só tem um pontinho)
    half_w, half_h = 0.42 * pitch, 0.48 * (bottom - top)

    def colour(cx: float, cy: float) -> float:
        x0, x1 = max(0, int(round(cx - half_w))), int(round(cx + half_w)) + 1
        y0, y1 = max(0, int(round(cy - half_h))), int(round(cy + half_h)) + 1
        v, s_ = value[y0:y1, x0:x1].astype(np.float32).ravel(), sat[y0:y1, x0:x1].astype(np.float32).ravel()
        if v.size == 0:
            return 0.0
        icon = (v >= 165) & (s_ <= 110)
        rest = ~icon if (~icon).sum() > 3 else np.ones(v.size, bool)
        return float(v[rest].mean() + s_[rest].mean() + 300.0 * icon.mean())

    diff = np.array([colour(c, top) - colour(c, bottom) for c in centers])
    best = None
    for start in range(0, len(centers) - played + 1):
        if not checked and bx0 + centers[start] > mx0 + GRID_FIRST_COLUMN_MAX * pitch:
            break      # células todas iguais: mais à direita só há os losangos amarelos (match point)
                       # e o jogo atrás do painel, que também "fecham" com o placar
        d = diff[start:start + played]
        results = "".join(WIN if x > 0 else LOSS for x in d)
        if (results.count(WIN), results.count(LOSS)) != (us, them):
            continue
        strength = float(np.abs(d).min())
        # antes da coluna do round 1 não há célula colorida
        score = strength - 0.5 * (abs(float(diff[start - 1])) if start else 0.0)
        if best is None or score > best[0]:
            best = (score, start, results, strength)
    if best is None or best[3] < GRID_MIN_STRENGTH:
        return None
    _, start, results, strength = best
    return TimelineGrid(bx0 + float(centers[start]), float(pitch), float(by0 + top), float(by0 + bottom),
                        results, strength)


def _patch(image: np.ndarray, cx: float, cy: float, w: float, h: float) -> np.ndarray:
    """Recorte w x h centrado em (cx, cy); fora da imagem repete a borda."""
    x0, y0 = int(round(cx - w / 2)), int(round(cy - h / 2))
    x1, y1 = x0 + max(2, int(round(w))), y0 + max(2, int(round(h)))
    pad = max(0, -x0, -y0, x1 - image.shape[1], y1 - image.shape[0])
    if pad:
        image = cv2.copyMakeBorder(image, pad, pad, pad, pad, cv2.BORDER_REPLICATE)
    return image[y0 + pad:y1 + pad, x0 + pad:x1 + pad]


def _zoom(patch: np.ndarray, k: float) -> np.ndarray:
    return cv2.resize(patch, None, fx=k, fy=k, interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC)


def _whiteness(bgr: np.ndarray, top_percentile: float = 99.0, floor: float = 25.0) -> np.ndarray:
    """0..1: quanto cada pixel é mais branco que o fundo do recorte (a cor do time
    ou o painel): o menor dos três canais, descontada a mediana."""
    px = bgr.astype(np.float32)
    low, high = px.min(axis=2), px.max(axis=2)
    base = float(np.median(low))
    span = max(floor, float(np.percentile(low, top_percentile)) - base)
    white = (low - base) / span
    white *= np.clip(1.3 - (high - low) / np.maximum(high, 1.0), 0.0, 1.0)   # cor forte não é branco
    return np.clip(white, 0.0, 1.0)


def icon_map(tile: np.ndarray, x: float, y: float, pitch: float) -> np.ndarray:
    """O ícone da célula centrada em (x, y), na escala dos moldes (_ICON_W x _ICON_H, centrado no ícone)."""
    k = _REF_PITCH / pitch * _ICON_ZOOM
    white = _whiteness(_zoom(_patch(tile, x, y, pitch, 0.75 * pitch), k))
    h, w = white.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    # centro do ícone: centro de massa do branco forte perto do meio
    weight = white ** 2 * np.exp(-(((xx - w / 2) / (0.3 * w)) ** 2 + ((yy - h / 2) / (0.35 * h)) ** 2))
    total = float(weight.sum())
    cx, cy = w / 2, h / 2
    if total >= 1e-3:
        cx, cy = float((weight * xx).sum() / total), float((weight * yy).sum() / total)
    shift = np.float32([[1, 0, _ICON_W / 2 - cx], [0, 1, _ICON_H / 2 - cy]])
    return cv2.warpAffine(white, shift, (_ICON_W, _ICON_H), flags=cv2.INTER_LINEAR, borderValue=0)


def _correlation(image: np.ndarray, template: np.ndarray, slack: int = 0) -> float:
    """Maior correlação normalizada do molde com a imagem (deslizando até ``slack`` px para fora dela)."""
    if slack:
        image = cv2.copyMakeBorder(image, slack, slack, slack, slack, cv2.BORDER_CONSTANT, value=0)
    if image.shape[0] < template.shape[0] or image.shape[1] < template.shape[1] or float(image.std()) < 1e-4:
        return 0.0
    return float(cv2.matchTemplate(image.astype(np.float32), template, cv2.TM_CCOEFF_NORMED).max())


def classify_icon(canon: np.ndarray, templates: dict | None = None) -> tuple[str, dict[str, float]]:
    """A causa pelo ícone (K, O, T; ? se nenhum molde ganha com folga) e a correlação com cada molde."""
    templates = templates or cause_templates()
    scores = {key: _correlation(canon, templates[key], slack=2)
              for key in (CAUSE_KILLS, CAUSE_OBJECTIVE, CAUSE_TIME)}
    ranked = sorted(scores, key=scores.get, reverse=True)
    if scores[ranked[0]] < ICON_MIN_SCORE or scores[ranked[0]] - scores[ranked[1]] < ICON_MIN_MARGIN:
        return CAUSE_UNREAD, scores
    return ranked[0], scores


def label_map(tile: np.ndarray, x: float, y: float, pitch: float, gap: float) -> np.ndarray | None:
    """O rótulo ("ATK"/"DEF") centrado perto de (x, y), na escala dos moldes; None se cai fora da tela."""
    w, h = 2.4 * pitch, 1.0 * gap
    if x - w / 2 < 0 or y - h / 2 < 0 or x + w / 2 > tile.shape[1] or y + h / 2 > tile.shape[0]:
        return None
    return _whiteness(_zoom(_patch(tile, x, y, w, h), _REF_PITCH / pitch * _LABEL_ZOOM), 99.5, 30.0)


def label_maps(tile: np.ndarray, grid: TimelineGrid) -> list[tuple[bool, np.ndarray]]:
    """Os rótulos das duas metades, acima e abaixo das fileiras: (é o nosso lado na
    1ª metade?, rótulo). O de cima de cada metade é o nosso lado nela, o de baixo é
    o do adversário, e a 2ª metade troca: os 4 respondem à mesma pergunta."""
    gap = grid.bottom - grid.top
    out = []
    for half in (0, 1):
        x = grid.first + (2.5 + _HALF * half) * grid.pitch
        for above in (True, False):
            label = label_map(tile, x, grid.top - 0.85 * gap if above else grid.bottom + 0.85 * gap, grid.pitch, gap)
            if label is not None:
                out.append((above == (half == 0), label))
    return out


def side_margin(tile: np.ndarray, grid: TimelineGrid, templates: dict | None = None) -> tuple[float, int]:
    """Quanto os rótulos dizem que somos ATK na 1ª metade (positivo) ou DEF (negativo), e quantos entraram."""
    templates = templates or cause_templates()
    total, count = 0.0, 0
    for ours, label in label_maps(tile, grid):
        diff = _correlation(label, templates[ATK]) - _correlation(label, templates[DEF])
        total += diff if ours else -diff
        count += 1
    return (total / count if count else 0.0), count


def read_causes(tile: np.ndarray, grid: TimelineGrid) -> tuple[str, str | None]:
    """A causa de cada round da grade (uma letra por round: K, O, T ou ?) e o nosso
    lado na 1ª metade ("ATK", "DEF" ou None se os rótulos não deram para ler)."""
    templates = cause_templates()
    causes = "".join(
        classify_icon(icon_map(tile, grid.first + n * grid.pitch, grid.top if result == WIN else grid.bottom,
                               grid.pitch), templates)[0]
        for n, result in enumerate(grid.results))
    margin, count = side_margin(tile, grid, templates)
    side = None
    if count >= 2 and abs(margin) >= SIDE_MIN_MARGIN:
        side = ATK if margin > 0 else DEF
    return causes, side


# --------------------------------------------------------------------------
# Tela entre rounds: "ROUND N" + "YOUR TEAM [ícone] a | b [ícone] ENEMY TEAM"
# --------------------------------------------------------------------------

@dataclass
class RoundIntro:
    """Tela antes do round N (fase de ban, troca de lado...): placar a-b depois do round N-1."""

    round_no: int
    us: int
    them: int


def _label_edge(line: OcrLine, label: str, other: OcrLine, other_label: str, side: str) -> float:
    """Borda interna do rótulo ("YOUR TEAM" -> direita, "ENEMY TEAM" -> esquerda).

    O OCR às vezes junta o rótulo com o placar ("2XENEMYTEAM"); aí a largura do
    rótulo é estimada pela do outro rótulo (ou pela altura), não pela caixa.
    """
    def clean(ln: OcrLine, lab: str) -> bool:
        return len(normalize(ln.text)) <= len(lab) + 1

    if clean(line, label):
        return line.right if side == "right" else line.left
    if clean(other, other_label):
        width = (other.right - other.left) * len(label) / len(other_label)
    else:
        width = line.height * 0.62 * len(label)
    return line.left + width if side == "right" else line.right - width


def _digit_options(reader: BannerReader, glyph: np.ndarray, aspect: float) -> list[str]:
    options = []
    digit = _read_digit(reader, glyph)
    if digit is not None:
        options.append(digit)
    # O "1" dessa fonte é bem mais estreito que os outros dígitos e que os ícones,
    # e o reconhecedor às vezes não o lê (ou lê "7").
    if aspect < 0.45 and "1" not in options:
        options.append("1")
    return options


def _side_numbers(reader: BannerReader, glyphs: list[tuple[np.ndarray, float]], left_side: bool) -> list[int]:
    """Números possíveis de um lado, lendo a partir do centro (os ícones ficam do lado de fora)."""
    if not glyphs:
        return []
    numbers = []
    firsts = _digit_options(reader, *glyphs[0])
    numbers += [int(d) for d in firsts]
    if len(glyphs) > 1:
        for second in _digit_options(reader, *glyphs[1]):
            for first in firsts:
                numbers.append(int(second + first) if left_side else int(first + second))
    return numbers


def _text_numbers(reader: BannerReader, region: np.ndarray, left_side: bool, limit: int = 15) -> list[int]:
    """Números de um lado do placar lendo o trecho inteiro com o reconhecedor de texto.

    Serve quando o dígito está num quadro claro (pouco contraste) e não sai
    como caractere isolado. O ícone do lado de fora às vezes vira "1", "4" ou
    "X" no texto ("X1", "14", "31"), mas o dígito do placar é sempre o mais
    perto do centro: é ele que vale (e, para placar de 2 dígitos, os dois).
    """
    if region.size == 0 or region.shape[1] < 4:
        return []
    text, _ = reader.recognize(region)
    digits = [c for c in normalize(text).translate(_DIGIT_FIX) if c.isdigit()]
    if not digits:
        return []
    if left_side:
        options = [digits[-1]] + (["".join(digits[-2:])] if len(digits) >= 2 else [])
    else:
        options = [digits[0]] + (["".join(digits[:2])] if len(digits) >= 2 else [])
    return [n for n in dict.fromkeys(int(o) for o in options) if n <= limit]


def _round_numbers(reader: BannerReader, line: OcrLine, image: np.ndarray) -> list[int]:
    """Números possíveis do "ROUND N": o do texto do OCR e os dos últimos caracteres da linha.

    O "ROUND N" dessa tela é pequeno e o número às vezes sai como letra
    ("ROUNDG", "ROUNOg"); lendo os caracteres isolados (como no placar) dá
    para recuperar. Quem decide entre as opções é a soma do placar.
    """
    numbers = []
    parsed = parse_main_line(line.text)
    if parsed and parsed[0] is not None:
        numbers.append(parsed[0])
    pad = 0.15 * line.height
    region = image[int(max(0, line.top - pad)):int(line.bottom + pad),
                   int(max(0, line.left - pad)):int(line.right + pad)]
    glyphs = _glyphs(region, min_height=0.5 * line.height)
    if len(glyphs) < 4:  # letras de "ROUND" não apareceram: texto acinzentado
        glyphs = _glyphs(region, min_height=0.5 * line.height, adaptive=True)
    if glyphs:
        last = _digit_options(reader, glyphs[-1][2], glyphs[-1][3])
        numbers += [int(d) for d in last]
        if len(glyphs) >= 3:
            for tens in _digit_options(reader, glyphs[-2][2], glyphs[-2][3]):
                numbers += [int(tens + d) for d in last]
    return [n for n in dict.fromkeys(numbers) if 2 <= n <= 40]


def _looks_like_round(text: str) -> bool:
    s = normalize(text)
    if len(s) < 4:
        return False
    parsed = parse_main_line(text)
    if parsed and parsed[1] is None:
        return True
    return SequenceMatcher(None, s[:5], "ROUND").ratio() >= 0.6


def read_round_intro(reader: BannerReader, lines: list[OcrLine], image: np.ndarray) -> RoundIntro | None:
    labels: dict[str, tuple[float, OcrLine]] = {}
    for ln in lines:
        side, score = team_side(ln.text)
        if side and score > labels.get(side, (0.0, None))[0]:
            labels[side] = (score, ln)
    if WIN not in labels or LOSS not in labels:
        return None
    ours, theirs = labels[WIN][1], labels[LOSS][1]
    labels_top = min(ours.top, theirs.top)
    # "ROUND N" fica logo acima da linha do placar.
    above = [ln for ln in lines if ln.bottom <= labels_top + 2 and _looks_like_round(ln.text)]
    if not above:
        return None
    round_line = max(above, key=lambda ln: ln.bottom)
    round_options = _round_numbers(reader, round_line, image)
    if not round_options:
        return None

    x0 = _label_edge(ours, "YOURTEAM", theirs, "ENEMYTEAM", "right")
    x1 = _label_edge(theirs, "ENEMYTEAM", ours, "YOURTEAM", "left")
    if x1 - x0 < 10:
        return None
    h = (ours.height + theirs.height) / 2
    y0 = int(max(0, labels_top - 0.7 * h))
    y1 = int(max(ours.bottom, theirs.bottom) + 0.7 * h)
    region = image[y0:y1, int(max(0, x0)):int(x1)]
    glyphs = _glyphs(region, min_height=0.6 * h)
    center = (x1 - x0) / 2
    left = [(img, asp) for a, b, img, asp in glyphs if (a + b) / 2 < center][::-1]   # do centro para fora
    right = [(img, asp) for a, b, img, asp in glyphs if (a + b) / 2 >= center]
    us_options = _side_numbers(reader, left, left_side=True)
    them_options = _side_numbers(reader, right, left_side=False)
    found = _match_score(round_options, us_options, them_options)
    if found is not None:
        return found
    # Segunda tentativa: cada lado lido como texto, a partir do centro (o
    # "ROUND N" fica centralizado em cima da divisão do placar).
    mid = int(round(round_line.cx))
    ty0 = int(max(0, labels_top - 0.3 * h))
    ty1 = int(max(ours.bottom, theirs.bottom) + 0.3 * h)
    us_options = list(dict.fromkeys(us_options + _text_numbers(
        reader, image[ty0:ty1, int(max(0, x0)):mid], left_side=True)))
    them_options = list(dict.fromkeys(them_options + _text_numbers(
        reader, image[ty0:ty1, mid:int(x1)], left_side=False)))
    return _match_score(round_options, us_options, them_options)


def _match_score(round_options: list[int], us_options: list[int], them_options: list[int]) -> RoundIntro | None:
    """A primeira combinação em que o placar fecha com o round: nós + eles = N - 1."""
    for n in round_options:
        for us in us_options:
            for them in them_options:
                if us + them == n - 1:
                    return RoundIntro(n, us, them)
    return None
