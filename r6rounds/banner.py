"""Detecção e leitura do banner de fim de round.

O jogo mostra, no centro da tela, algo como::

        YOUR TEAM                 <- sempre a cor do próprio time (vitória e derrota)
      WON ROUND 1                 <- linha principal, branca e grande: WON ou LOST
   ENEMIES ELIMINATED             <- motivo

e na derrota::

        YOUR TEAM
     LOST ROUND 11
 YOUR TEAM HAS BEEN ELIMINATED

O brilho colorido atrás da linha principal tem a cor de quem venceu o round.

Todas as medidas aqui são frações do quadro de gameplay já normalizado para
``FRAME_HEIGHT`` pixels de altura, então funcionam em 360p, 480p, 720p, etc.
"""

from __future__ import annotations

import math
import re
import unicodedata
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
# Centro da linha "ROUND N" acima disso (fração da altura do OCR_BAND) e sem
# WON/LOST: é a tela entre rounds, não o banner de resultado.
BETWEEN_ROUNDS_MAX_Y = 0.40

WIN, LOSS = "W", "L"

# Textos grandes das telas ENTRE os rounds ("ROUND 6 / ... / NO BAN PHASE",
# "ROLE SWAP"...). Nelas "ROUND N" aparece pequeno: não são banner de resultado.
_BETWEEN_ROUNDS_RE = re.compile(r"PHASE|PHA5E|ROLESWAP|SWAP|BANPH")

# Cabeçalhos que indicam quem venceu o round (sem espaços, maiúsculas).
OUR_TEAM_LABELS = ("YOURTEAM", "SUAEQUIPE", "SEUTIME", "SUEQUIPO", "TUEQUIPO", "ALLIES", "ALIADOS")
ENEMY_TEAM_LABELS = (
    "ENEMYTEAM", "ENEMIES", "OPPONENTS", "OPPONENT", "EQUIPEINIMIGA", "TIMEINIMIGO",
    "INIMIGOS", "EQUIPOENEMIGO", "ENEMIGOS", "RIVALES",
)

_ROUND_RE = re.compile(r"(R[O0QDU][UO0Q][NMR][D0O]|RODADA|RONDA)([0-9OILSZBT]{0,2})")
_WON_RE = re.compile(r"W[O0]N|VENCEU|GANHOU|GAN[O0]|VENCIDA|GANADA")
_LOST_RE = re.compile(r"L[O0]ST|PERDEU|PERDI[O0]|PERDIDA|PERDIDO")
_DIGIT_FIX = str.maketrans({"O": "0", "I": "1", "L": "1", "T": "1", "S": "5", "Z": "2", "B": "8"})


def normalize(text: str) -> str:
    """Maiúsculas, só letras e números (remove espaços e pontuação)."""
    return re.sub(r"[^A-Z0-9]", "", text.upper())


def channel_min(px: np.ndarray) -> np.ndarray:
    """O menor dos 3 canais de cada pixel: os mesmos valores, tipo e forma que ``px.min(axis=2)``,
    ~20x mais rápido (o numpy reduz um eixo de 3 elementos devagar)."""
    if px.ndim != 3 or px.shape[2] != 3:
        return px.min(axis=2)
    return np.minimum(np.minimum(px[..., 0], px[..., 1]), px[..., 2])


def channel_max(px: np.ndarray) -> np.ndarray:
    """O maior dos 3 canais de cada pixel: o mesmo que ``px.max(axis=2)``, ~20x mais rápido."""
    if px.ndim != 3 or px.shape[2] != 3:
        return px.max(axis=2)
    return np.maximum(np.maximum(px[..., 0], px[..., 1]), px[..., 2])


def crop_fraction(frame: np.ndarray, band: tuple[float, float, float, float]) -> np.ndarray:
    h, w = frame.shape[:2]
    x0, y0, x1, y1 = band
    return frame[int(h * y0):int(h * y1), int(w * x0):int(w * x1)]


# --------------------------------------------------------------------------
# Pré-filtro barato: procura uma fileira de letras brancas grandes alinhadas.
# --------------------------------------------------------------------------

def _longest_glyph_chain(stats: np.ndarray, glyph_h: float, band_w: int, min_chain: int) -> int:
    """Maior fileira de letras alinhadas que esteja CENTRALIZADA na faixa.

    O banner de resultado e a tela entre rounds são sempre centralizados; texto
    branco do HUD, kill feed etc. fica fora do centro e não dispara o OCR.
    """
    comps = [
        s for s in stats
        if 0.55 * glyph_h <= s[3] <= 1.6 * glyph_h          # altura de letra
        and s[2] <= 1.9 * glyph_h                            # não muito larga
        and s[4] >= 0.12 * s[2] * s[3]                       # preenchimento mínimo
    ]
    if len(comps) < min_chain:
        return 0
    best = 0
    center = band_w / 2
    for ref in comps:
        base = ref[1] + ref[3]
        row = sorted(
            (c for c in comps if abs((c[1] + c[3]) - base) <= 0.25 * glyph_h),
            key=lambda c: c[0],
        )
        start = 0
        for i in range(1, len(row) + 1):
            if i == len(row) or row[i][0] - (row[i - 1][0] + row[i - 1][2]) > 1.3 * glyph_h:
                run = row[start:i]
                left, right = run[0][0], run[-1][0] + run[-1][2]
                if abs((left + right) / 2 - center) <= 0.2 * band_w:
                    best = max(best, len(run))
                start = i
    return best


def aligned_white_glyphs(frame: np.ndarray, min_chain: int = MIN_ALIGNED_GLYPHS) -> int:
    """Quantas letras brancas grandes alinhadas e centralizadas existem na faixa do banner.

    "WON ROUND 1" dá 9. Gameplay normal dá 0-2. Custa ~1 ms por quadro.
    """
    band = crop_fraction(frame, PREFILTER_BAND)
    glyph_h = frame.shape[0] * GLYPH_HEIGHT
    # Mínimo e máximo entre os canais de cor com o OpenCV (bem mais rápido que
    # numpy .min(axis=2), e dá o mesmo resultado).
    b, g, r = cv2.split(np.ascontiguousarray(band))
    mn = cv2.min(cv2.min(b, g), r)
    spread = cv2.subtract(cv2.max(cv2.max(b, g), r), mn)  # max >= min, sem estouro
    grayish = cv2.compare(spread, 45, cv2.CMP_LT)
    best = 0
    # Dois limiares: o mais alto separa o texto branco de fundos claros.
    for threshold in (185, 225):
        mask = cv2.bitwise_and(cv2.compare(mn, threshold, cv2.CMP_GT), grayish)
        if cv2.countNonZero(mask) < min_chain * glyph_h * 2:
            continue  # pouco branco: não há letras suficientes
        _, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
        best = max(best, _longest_glyph_chain(stats[1:], glyph_h, band.shape[1], min_chain))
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
    # Cor (matiz 0-360) do brilho atrás de "WON/LOST ROUND": é a cor de quem
    # venceu o round. O cabeçalho "YOUR TEAM" tem sempre a cor do próprio time,
    # tanto na vitória quanto na derrota, então não serve para decidir.
    glow_hue: float | None = None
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


def _team_row_below(lines: list["OcrLine"], main: "OcrLine") -> bool:
    """Tela entre rounds: embaixo do "ROUND N" vem a linha do placar, com
    "YOUR TEAM" à esquerda e "ENEMY TEAM" à direita, lado a lado. Nenhum banner
    de resultado tem isso (embaixo dele vem um motivo só, centralizado)."""
    below = [ln for ln in lines if ln is not main and ln.top >= main.bottom - 0.3 * main.height]
    ours = [ln for ln in below if team_side(ln.text)[0] == WIN and ln.cx < main.cx]
    theirs = [ln for ln in below if team_side(ln.text)[0] == LOSS and ln.cx > main.cx]
    for a in ours:
        for b in theirs:
            same_row = abs((a.top + a.bottom) - (b.top + b.bottom)) / 2 <= 0.7 * max(a.height, b.height)
            if same_row and a.right <= main.cx <= b.left:
                return True
    return False


# Motivos de fim de round que só acontecem de um lado.
_REASONS = ((WIN, "ENEMIESELIMINATED"), (LOSS, "YOURTEAMHASBEENELIMINATED"))


def reason_side(text: str) -> str | None:
    """'ENEMIES ELIMINATED' -> W, 'YOUR TEAM HAS BEEN ELIMINATED' -> L."""
    s = normalize(text)
    if len(s) < 8:
        return None
    scores = sorted(((SequenceMatcher(None, s, label).ratio(), side) for side, label in _REASONS), reverse=True)
    (best, side), (second, _) = scores[0], scores[1]
    return side if best >= 0.75 and best - second >= 0.1 else None


# (0.17.63) No banner de um round perdido o motivo é "YOUR TEAM HAS BEEN ELIMINATED" ou um destes. Nas lives de treino (29/12, 78
# textos de derrota que ``reason_side`` recusa), todos os que têm 0,41 ou mais de semelhança com o primeiro são ele, borrado;
# os "FAILED TO ..." não passam de 0,33, e o "ENEMIES ELIMINATED", inteiro ou borrado, é sempre mais parecido com ele mesmo.
# Nos 32 rounds de treino em que só o texto borrado diz isso, os 5 morreram mesmo.
_LOST_BY_OTHER = ("FAILEDTOPROTECTTHEDEFUSER", "FAILEDTODISABLETHEDEFUSER", "FAILEDTODISARMABOMB", _REASONS[0][1])
LOST_REASON_MIN, LOST_REASON_LEAD = 0.50, 0.05


def lost_by_elimination(text: str) -> bool:
    """O motivo lido no banner de um round PERDIDO é "YOUR TEAM HAS BEEN ELIMINATED"? Aceita o texto mais borrado que
    ``reason_side``, que não sabe quem ganhou (e também decide o W/L): aqui a derrota já é certa, e sobra separar dos outros
    motivos dela. WC 6/14 Consulate round 12, o banner sobre um fundo branco: "DUHTEAMHASEEELUNIANE"."""
    s = normalize(text)
    if len(s) < 8 or "FAIL" in s or "ENEMY" in s:             # ("YOUR TEAM 5 ENEMY TEAM 7": o placar, não o motivo)
        return False
    ours, *others = (SequenceMatcher(None, s, label).ratio() for label in (_REASONS[1][1], *_LOST_BY_OTHER))
    return ours >= LOST_REASON_MIN and ours - max(others) >= LOST_REASON_LEAD


def parse_main_line(text: str) -> tuple[int | None, str | None, str, bool] | None:
    """Interpreta a linha "WON ROUND 3" / "LOST ROUND 11".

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
    if verb_match:
        verb_after = verb_match.start() >= m.end()
        prefix = "" if verb_after else s[:verb_match.start()]
        return round_no, verb, prefix, verb_after
    # OCR errou uma letra do verbo ("WCN", "LCST", "IOST")?
    pre = s[:m.start()]
    w_score = SequenceMatcher(None, pre[-3:], "WON").ratio() if pre else 0.0
    l_score = SequenceMatcher(None, pre[-4:], "LOST").ratio() if pre else 0.0
    if max(w_score, l_score) >= 0.6 and abs(w_score - l_score) >= 0.2:
        verb = "won" if w_score > l_score else "lost"
        return round_no, verb, pre[:-(3 if verb == "won" else 4)], False
    return round_no, None, "", False


def dominant_hue(image: np.ndarray, x0: float, y0: float, x1: float, y1: float,
                 min_pixels: int = 40) -> float | None:
    """Matiz dominante (graus 0-360) dos pixels coloridos de uma região."""
    h, w = image.shape[:2]
    x0, x1 = max(0, int(x0)), min(w, int(x1))
    y0, y1 = max(0, int(y0)), min(h, int(y1))
    if x1 - x0 < 4 or y1 - y0 < 3:
        return None
    hsv = cv2.cvtColor(image[y0:y1, x0:x1], cv2.COLOR_BGR2HSV).reshape(-1, 3).astype(np.float64)
    mask = (hsv[:, 1] >= 70) & (hsv[:, 2] >= 80)
    if mask.sum() < min_pixels:
        return None
    px = hsv[mask]
    keep = px[px[:, 1] >= np.percentile(px[:, 1], 50)]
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
    _, main, (round_no, verb, prefix, _verb_after) = max(candidates, key=lambda c: c[0])
    # No banner de resultado, "WON/LOST ROUND N" é o maior texto da tela. Nas
    # telas entre rounds (fase de ban, troca de lado) "ROUND N" é pequeno e há
    # um texto bem maior embaixo: isso não é resultado de round.
    if any(_BETWEEN_ROUNDS_RE.search(ln.norm) for ln in lines):
        return None
    if main.height < 0.8 * max(ln.height for ln in lines):
        return None
    # Sem WON/LOST e com a linha "YOUR TEAM a | b ENEMY TEAM" embaixo: é a tela
    # entre rounds (às vezes sem o texto grande da fase de ban, ou com ele ainda
    # escondido atrás do placar).
    if verb is None and _team_row_below(lines, main):
        return None
    # Mesmo sem a linha do placar (a tela ainda entrando, só numa tela da
    # grade): o "ROUND N" da tela entre rounds fica bem mais alto que a linha
    # "WON/LOST ROUND N" do banner (centro a ~29% do recorte, contra ~50%).
    if verb is None and (main.top + main.bottom) / 2 < BETWEEN_ROUNDS_MAX_Y * image.shape[0]:
        return None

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
    reason = " ".join(ln.text for ln in sorted(below, key=lambda l: l.top))

    side, team_line = None, None
    for ln in above:
        s, _ = team_side(ln.text)
        if s:
            side, team_line = s, ln
            break
    if side is None and prefix:
        side, _ = team_side(prefix)

    width = main.right - main.left
    glow = dominant_hue(image, main.left - 0.2 * width, main.top,
                        main.right + 0.2 * width, main.bottom + 0.3 * main.height)

    # O cabeçalho é "YOUR TEAM" tanto na vitória quanto na derrota:
    #   YOUR TEAM / WON ROUND 1 / ENEMIES ELIMINATED
    #   YOUR TEAM / LOST ROUND 11 / YOUR TEAM HAS BEEN ELIMINATED
    # Quem decide é o verbo. Se o cabeçalho for do inimigo ("ENEMY TEAM WON"),
    # inverte.
    if verb is not None:
        won = verb == "won"
        if side == LOSS:
            won = not won
        result = WIN if won else LOSS
        how = "texto 'WON'" if verb == "won" else "texto 'LOST'"
        confidence = main.score
    else:
        result = reason_side(reason)
        how = "texto do motivo" if result else ""
        confidence = main.score * (0.7 if result else 0.5)

    return Reading(
        round_no=round_no,
        result=result,
        confidence=round(float(confidence), 3),
        main_text=main.text,
        team_text=(team_line.text if team_line is not None else prefix),
        reason_text=reason,
        glow_hue=glow,
        how=how,
    )


def _limit_onnx_threads(threads: int) -> None:
    """Limita os núcleos usados pelo ONNX Runtime no OCR.

    O padrão usa todos os núcleos físicos; com imagens pequenas, 2 núcleos são
    tão rápidos quanto (às vezes mais) e gastam metade da CPU.
    """
    import sys

    import onnxruntime

    original = onnxruntime.SessionOptions

    def limited_options():
        options = original()
        options.intra_op_num_threads = threads
        options.inter_op_num_threads = 1
        return options

    for name, module in list(sys.modules.items()):
        if name.startswith("rapidocr_onnxruntime") and getattr(module, "SessionOptions", None) is original:
            module.SessionOptions = limited_options


class BannerReader:
    """OCR do banner (RapidOCR / ONNX Runtime, roda só na CPU)."""

    def __init__(self, threads: int = 2):
        from rapidocr_onnxruntime import RapidOCR

        _limit_onnx_threads(threads)
        try:
            # O padrão amplia a imagem até o lado menor ter 736 px (o recorte de
            # ~600x240 vira ~1800x736): 360 acerta o mesmo nos recortes reais e
            # gasta menos da metade do tempo.
            self._engine = RapidOCR(det_limit_side_len=360, det_limit_type="min",
                                    det_model_path=None, use_angle_cls=False)
        except Exception:  # outra versão do RapidOCR, com outros parâmetros
            self._engine = RapidOCR()

    def ocr(self, image: np.ndarray) -> list[OcrLine]:
        result, _ = self._engine(image, use_cls=False)
        return [
            OcrLine(np.asarray(box, dtype=np.float32), str(text), float(score))
            for box, text, score in (result or [])
        ]

    def recognize(self, image: np.ndarray) -> tuple[str, float]:
        """Reconhece uma única linha já recortada, sem filtro de confiança.

        O filtro padrão do RapidOCR descarta textos de 1 caractere (os dígitos
        grandes do placar), por isso chamamos o reconhecedor direto.
        """
        # O nome mudou entre versões do RapidOCR (text_recognizer -> text_rec).
        recognizer = getattr(self._engine, "text_rec", None) or getattr(self._engine, "text_recognizer")
        result, _ = recognizer([image])
        if not result:
            return "", 0.0
        text, score = result[0][0], result[0][1]
        return unicodedata.normalize("NFKC", str(text)).strip(), float(score)

    def read(self, frame: np.ndarray) -> Reading | None:
        return self.scan(frame)[0]

    def scan(self, frame: np.ndarray):
        """Um OCR só, duas leituras possíveis: (banner de resultado, tela entre rounds).

        A tela entre rounds ("ROUND N / YOUR TEAM a | b ENEMY TEAM") traz o
        placar antes do round N. Devolve (Reading | None, RoundIntro | None).
        """
        crop = crop_fraction(frame, OCR_BAND)
        lines = self.ocr(crop)
        reading = interpret(lines, crop)
        if reading is None:
            from .scoreboard import read_round_intro

            return None, read_round_intro(self, lines, crop)
        if reading.result is None:
            # Segunda tentativa com o recorte ampliado (texto pequeno/borrado).
            big = cv2.resize(crop, None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)
            second = interpret(self.ocr(big), big)
            if second is not None and second.result is not None:
                if second.round_no is None:
                    second.round_no = reading.round_no
                reading = second
        return reading, None


def normalize_frame(frame: np.ndarray) -> np.ndarray:
    """Redimensiona um quadro qualquer para a altura padrão."""
    h, w = frame.shape[:2]
    if h == FRAME_HEIGHT:
        return frame
    new_w = int(round(w * FRAME_HEIGHT / h / 2) * 2)
    return cv2.resize(frame, (new_w, FRAME_HEIGHT), interpolation=cv2.INTER_AREA)
