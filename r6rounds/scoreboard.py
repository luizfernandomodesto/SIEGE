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

from .banner import LOSS, WIN, BannerReader, OcrLine, crop_fraction, normalize, normalize_frame, team_side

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


def _digit_images(region: np.ndarray, min_height: float) -> list[np.ndarray]:
    """Recorta cada dígito branco grande, preto-no-branco, ~40 px de altura, da esquerda para a direita."""
    if region.size == 0:
        return []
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
    # Pedaços que se sobrepõem na horizontal são o mesmo dígito (ex.: um "5" partido).
    groups: list[list[int]] = []
    for k in sorted(comps, key=lambda k: stats[k, 0]):
        x0, x1 = stats[k, 0], stats[k, 0] + stats[k, 2]
        if groups and x0 <= max(stats[j, 0] + stats[j, 2] for j in groups[-1]) + 1:
            groups[-1].append(k)
        else:
            groups.append([k])
    images = []
    for group in groups:
        keep = np.isin(labels, group).astype(np.uint8) * 255
        ys, xs = np.nonzero(keep)
        glyph = 255 - keep[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
        glyph = cv2.resize(glyph, None, fx=40.0 / glyph.shape[0], fy=40.0 / glyph.shape[0],
                           interpolation=cv2.INTER_NEAREST)
        images.append(glyph)
    return images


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
    names = [m for m in (match_map(ln.text) for ln in lines if ln.bottom <= ours.top) if m]
    return Score(us, them, names[0] if names else None)
