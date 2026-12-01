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
from dataclasses import dataclass
from difflib import SequenceMatcher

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
    for ln in lines:
        side, score = team_side(ln.text)
        if side and score > labels.get(side, (0.0, None))[0]:
            labels[side] = (score, ln)
    if WIN not in labels or LOSS not in labels:
        return None
    ours, theirs = labels[WIN][1], labels[LOSS][1]
    if not ours.bottom < theirs.top:  # YOUR TEAM fica acima de ENEMY TEAM
        return None
    us = _number_for(ours, lines, crop, reader)
    them = _number_for(theirs, lines, crop, reader)
    if us is None or them is None or us > 20 or them > 20:
        return None
    map_lines = [ln for ln in lines if ln.bottom <= ours.top and match_map(ln.text)]
    name = match_map(map_lines[0].text) if map_lines else None
    timeline = None
    if map_lines:
        # A linha do tempo passa da metade da tela: lê no quadro inteiro.
        ox, oy = int(frame.shape[1] * SCORE_REGION[0]), int(frame.shape[0] * SCORE_REGION[1])
        line = map_lines[0]
        shifted = OcrLine(line.box + np.array([ox, oy], dtype=np.float32), line.text, line.score)
        timeline = read_timeline(frame, shifted)
        if timeline is not None and (timeline.count(WIN), timeline.count(LOSS)) != (us, them):
            timeline = None  # não bate com o placar: descarta
    return Score(us, them, name, timeline)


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
