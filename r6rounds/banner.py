"""Detecção e leitura do banner de fim de round.

O jogo mostra, no centro da tela, algo como::

        YOUR TEAM            <- cabeçalho colorido (cor do time vencedor)
      WON ROUND 1            <- linha principal, branca e grande
   ENEMIES ELIMINATED        <- motivo

Todas as medidas aqui são frações do quadro de gameplay já normalizado para
``FRAME_HEIGHT`` pixels de altura, então funcionam em 360p, 480p, 720p, etc.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher

import cv2
import numpy as np

FRAME_HEIGHT = 480

# (x0, y0, x1, y1) em frações do quadro.
PREFILTER_BAND = (0.25, 0.26, 0.75, 0.60)
OCR_BAND = (0.15, 0.18, 0.85, 0.68)
# Altura de uma letra da linha "WON ROUND 1" em relação à altura do quadro.
GLYPH_HEIGHT = 0.05
MIN_ALIGNED_GLYPHS = 6

WIN, LOSS = "W", "L"

# Cabeçalhos que indicam quem venceu o round (sem espaços, maiúsculas).
OUR_TEAM_LABELS = ("YOURTEAM", "SUAEQUIPE", "SEUTIME", "SUEQUIPO", "TUEQUIPO", "ALLIES", "ALIADOS")
ENEMY_TEAM_LABELS = (
    "ENEMYTEAM", "ENEMIES", "OPPONENTS", "OPPONENT", "EQUIPEINIMIGA", "TIMEINIMIGO",
    "INIMIGOS", "EQUIPOENEMIGO", "ENEMIGOS", "RIVALES",
)

_ROUND_RE = re.compile(r"(R[O0QD]U[NM][D0O]|RODADA|RONDA)([0-9OILSZB]{0,2})")
_WON_RE = re.compile(r"W[O0]N|VENCEU|GANHOU|GAN[O0]|VENCIDA|GANADA")
_LOST_RE = re.compile(r"L[O0]ST|PERDEU|PERDI[O0]|PERDIDA|PERDIDO")
_DIGIT_FIX = str.maketrans({"O": "0", "I": "1", "L": "1", "S": "5", "Z": "2", "B": "8"})


def normalize(text: str) -> str:
    """Maiúsculas, só letras e números (remove espaços e pontuação)."""
    return re.sub(r"[^A-Z0-9]", "", text.upper())


def crop_fraction(frame: np.ndarray, band: tuple[float, float, float, float]) -> np.ndarray:
    h, w = frame.shape[:2]
    x0, y0, x1, y1 = band
    return frame[int(h * y0):int(h * y1), int(w * x0):int(w * x1)]


# --------------------------------------------------------------------------
# Pré-filtro barato: procura uma fileira de letras brancas grandes alinhadas.
# --------------------------------------------------------------------------

def _longest_glyph_chain(stats: np.ndarray, glyph_h: float) -> int:
    comps = [
        s for s in stats
        if 0.55 * glyph_h <= s[3] <= 1.6 * glyph_h          # altura de letra
        and s[2] <= 1.9 * glyph_h                            # não muito larga
        and s[4] >= 0.12 * s[2] * s[3]                       # preenchimento mínimo
    ]
    if len(comps) < MIN_ALIGNED_GLYPHS:
        return len(comps)
    best = 0
    for ref in comps:
        base = ref[1] + ref[3]
        row = sorted(
            (c for c in comps if abs((c[1] + c[3]) - base) <= 0.25 * glyph_h),
            key=lambda c: c[0],
        )
        chain = 1
        for prev, cur in zip(row, row[1:]):
            gap = cur[0] - (prev[0] + prev[2])
            chain = chain + 1 if gap <= 1.3 * glyph_h else 1
            best = max(best, chain)
        best = max(best, chain)
    return best


def aligned_white_glyphs(frame: np.ndarray) -> int:
    """Quantas letras brancas grandes alinhadas existem na faixa do banner.

    "WON ROUND 1" dá 9. Gameplay normal dá 0-2. Custa ~1 ms por quadro.
    """
    band = crop_fraction(frame, PREFILTER_BAND).astype(np.int16)
    glyph_h = frame.shape[0] * GLYPH_HEIGHT
    mn = band.min(axis=2)
    spread = band.max(axis=2) - mn
    best = 0
    # Dois limiares: o mais alto separa o texto branco de fundos claros.
    for threshold in (185, 225):
        mask = ((mn > threshold) & (spread < 45)).astype(np.uint8)
        _, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
        best = max(best, _longest_glyph_chain(stats[1:], glyph_h))
        if best >= MIN_ALIGNED_GLYPHS:
            break
    return best


def looks_like_banner(frame: np.ndarray) -> bool:
    return aligned_white_glyphs(frame) >= MIN_ALIGNED_GLYPHS


# --------------------------------------------------------------------------
# OCR e interpretação do texto
# --------------------------------------------------------------------------

@dataclass
class OcrLine:
    box: np.ndarray  # 4x2 (x, y)
    text: str
    score: float

    @property
    def norm(self) -> str:
        return normalize(self.text)

    @property
    def top(self) -> float:
        return float(self.box[:, 1].min())

    @property
    def bottom(self) -> float:
        return float(self.box[:, 1].max())

    @property
    def left(self) -> float:
        return float(self.box[:, 0].min())

    @property
    def right(self) -> float:
        return float(self.box[:, 0].max())

    @property
    def height(self) -> float:
        return self.bottom - self.top

    @property
    def cx(self) -> float:
        return (self.left + self.right) / 2


@dataclass
class Reading:
    """Leitura de um único quadro com banner."""

    round_no: int | None
    result: str | None          # "W", "L" ou None (não deu para decidir pelo texto)
    confidence: float
    main_text: str
    team_text: str = ""
    reason_text: str = ""
    header_hue: float | None = None   # matiz (0-360) da cor do cabeçalho
    how: str = ""                     # como o resultado foi decidido
    extra: dict = field(default_factory=dict)


def team_side(text: str) -> tuple[str | None, float]:
    """Classifica o texto do cabeçalho como nosso time (W) ou inimigo (L)."""
    s = normalize(text)
    if len(s) < 4:
        return None, 0.0

    def best(labels):
        score = 0.0
        for label in labels:
            score = max(score, SequenceMatcher(None, s, label).ratio())
            if len(s) > len(label):  # cabeçalho pode vir grudado em outro texto
                for i in range(len(s) - len(label) + 1):
                    score = max(score, SequenceMatcher(None, s[i:i + len(label)], label).ratio())
        return score

    ours, theirs = best(OUR_TEAM_LABELS), best(ENEMY_TEAM_LABELS)
    if max(ours, theirs) < 0.7 or abs(ours - theirs) < 0.12:
        return None, 0.0
    return (WIN, ours) if ours > theirs else (LOSS, theirs)


def parse_main_line(text: str) -> tuple[int | None, str | None, str, bool] | None:
    """Interpreta a linha "WON ROUND 3".

    Retorna (número do round, verbo "won"/"lost"/None, texto antes do verbo,
    verbo vem depois de ROUND?) ou None se o texto não parece ser o banner.
    """
    s = normalize(text)
    m = _ROUND_RE.search(s)
    if not m:
        return None
    digits = m.group(2).translate(_DIGIT_FIX)
    round_no = int(digits) if digits.isdigit() and 0 < int(digits) <= 40 else None
    lost = _LOST_RE.search(s)
    won = _WON_RE.search(s)
    verb = "lost" if lost else ("won" if won else None)
    verb_match = lost or won
    verb_after = bool(verb_match and verb_match.start() >= m.end())
    prefix = s[:verb_match.start()] if verb_match and not verb_after else ""
    return round_no, verb, prefix, verb_after


def header_hue(image: np.ndarray, x0: float, y0: float, x1: float, y1: float) -> float | None:
    """Matiz dominante (graus 0-360) dos pixels coloridos de uma região."""
    h, w = image.shape[:2]
    x0, x1 = max(0, int(x0)), min(w, int(x1))
    y0, y1 = max(0, int(y0)), min(h, int(y1))
    if x1 - x0 < 4 or y1 - y0 < 3:
        return None
    hsv = cv2.cvtColor(image[y0:y1, x0:x1], cv2.COLOR_BGR2HSV).reshape(-1, 3).astype(np.float64)
    mask = (hsv[:, 1] >= 80) & (hsv[:, 2] >= 90)
    if mask.sum() < 12:
        return None
    px = hsv[mask]
    # O texto costuma ser o que há de mais saturado na região.
    keep = px[px[:, 1] >= np.percentile(px[:, 1], 60)]
    ang = keep[:, 0] * 2 * math.pi / 180  # OpenCV usa H em 0-179
    weights = keep[:, 1] * keep[:, 2]
    deg = math.degrees(math.atan2((np.sin(ang) * weights).sum(), (np.cos(ang) * weights).sum()))
    return deg % 360


def hue_distance(a: float, b: float) -> float:
    d = abs(a - b) % 360
    return min(d, 360 - d)


def interpret(lines: list[OcrLine], image: np.ndarray) -> Reading | None:
    """Transforma as linhas do OCR (de um recorte ``image``) numa leitura."""
    candidates = []
    for line in lines:
        parsed = parse_main_line(line.text)
        if parsed:
            candidates.append((line.height, line, parsed))
    if not candidates:
        return None
    _, main, (round_no, verb, prefix, verb_after) = max(candidates, key=lambda c: c[0])

    def overlaps(line: OcrLine) -> bool:
        return line.right > main.left and line.left < main.right

    above = [
        ln for ln in lines
        if ln is not main and overlaps(ln) and ln.bottom <= main.top + 0.3 * main.height
        and main.top - ln.bottom <= 1.6 * main.height
    ]
    below = [
        ln for ln in lines
        if ln is not main and overlaps(ln) and ln.top >= main.bottom - 0.3 * main.height
        and ln.top - main.bottom <= 2.0 * main.height
    ]

    side, side_score, team_line = None, 0.0, None
    for ln in above:
        s, sc = team_side(ln.text)
        if s and sc > side_score:
            side, side_score, team_line = s, sc, ln
    if side is None and prefix:
        side, side_score = team_side(prefix)

    if team_line is not None:
        hue = header_hue(image, team_line.left, team_line.top, team_line.right, team_line.bottom)
    else:
        hue = header_hue(
            image,
            main.left + 0.15 * (main.right - main.left), main.top - 1.3 * main.height,
            main.right - 0.15 * (main.right - main.left), main.top - 0.05 * main.height,
        )

    result, how = None, ""
    if side is not None:
        result = side if verb != "lost" else (LOSS if side == WIN else WIN)
        how = "texto do cabeçalho"
    elif verb == "lost":
        result, how = LOSS, "texto 'LOST'"
    elif verb == "won" and verb_after:
        # Interface antiga: "ROUND WON" sem cabeçalho.
        result, how = WIN, "texto 'ROUND WON'"

    confidence = main.score * (side_score if side is not None else 0.6)
    return Reading(
        round_no=round_no,
        result=result,
        confidence=round(float(confidence), 3),
        main_text=main.text,
        team_text=(team_line.text if team_line is not None else prefix),
        reason_text=" ".join(ln.text for ln in sorted(below, key=lambda l: l.top)),
        header_hue=hue,
        how=how,
    )


class BannerReader:
    """OCR do banner (RapidOCR / ONNX Runtime, roda só na CPU)."""

    def __init__(self):
        from rapidocr_onnxruntime import RapidOCR

        self._engine = RapidOCR()

    def ocr(self, image: np.ndarray) -> list[OcrLine]:
        result, _ = self._engine(image, use_cls=False)
        return [
            OcrLine(np.asarray(box, dtype=np.float32), str(text), float(score))
            for box, text, score in (result or [])
        ]

    def read(self, frame: np.ndarray) -> Reading | None:
        crop = crop_fraction(frame, OCR_BAND)
        lines = self.ocr(crop)
        reading = interpret(lines, crop)
        if reading is not None and reading.result is None:
            # Segunda tentativa: cabeçalho pequeno/colorido, ampliado e em cinza.
            extra = self._header_lines(lines, crop)
            if extra:
                reading = interpret(lines + extra, crop) or reading
        return reading

    def _header_lines(self, lines: list[OcrLine], crop: np.ndarray) -> list[OcrLine]:
        mains = [ln for ln in lines if parse_main_line(ln.text)]
        if not mains:
            return []
        main = max(mains, key=lambda ln: ln.height)
        w = main.right - main.left
        x0, x1 = int(max(0, main.left + 0.05 * w)), int(main.right - 0.05 * w)
        y0, y1 = int(max(0, main.top - 1.5 * main.height)), int(main.top)
        if y1 - y0 < 4 or x1 - x0 < 8:
            return []
        scale = 3.0
        gray = cv2.cvtColor(crop[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)
        big = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        found = []
        for ln in self.ocr(cv2.cvtColor(big, cv2.COLOR_GRAY2BGR)):
            if team_side(ln.text)[0] is None:
                continue
            box = ln.box / scale + np.array([x0, y0], dtype=np.float32)
            # Garante que fique "acima" da linha principal na interpretação.
            box[:, 1] = np.minimum(box[:, 1], main.top)
            found.append(OcrLine(box, ln.text, ln.score))
        return found


def normalize_frame(frame: np.ndarray) -> np.ndarray:
    """Redimensiona um quadro qualquer para a altura padrão."""
    h, w = frame.shape[:2]
    if h == FRAME_HEIGHT:
        return frame
    new_w = int(round(w * FRAME_HEIGHT / h / 2) * 2)
    return cv2.resize(frame, (new_w, FRAME_HEIGHT), interpolation=cv2.INTER_AREA)
