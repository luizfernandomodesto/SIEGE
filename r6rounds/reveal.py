"""Tela de revelação dos bans: o nome do operador banido escrito em letras grandes.

Depois de cada fase de ban (rounds 1, 4, 7 e 10) o jogo mostra, na tela de cada
jogador::

    [retrato]      THERMITE      ⊘      NO BAN
                ------------------◆----------------------
                          ROUND 10 | REVEAL

À esquerda o ban do nosso time ("YOUR TEAM", em azul), à direita o do
adversário; "NO BAN" quando o time não baniu ninguém. É uma confirmação muito
mais forte que os ícones de 8 px do HUD (que se confundem: YIN/ZOF, MIR/LES...):
na decisão (``bans.decide``) o nome revelado ganha dos ícones na vaga, por mais
leituras que eles tenham; os ícones só põem na ordem os 2 nomes revelados dos
rounds 1 e 7 (aí cada leitura desta tela vale ``REVEAL_WEIGHT`` leituras deles), a não
ser que mostrem os mesmos 2 operadores trocados: aí vale a ordem em que esta tela os
mostrou, que é a dos bans sendo feitos (``bans._reveal_order``).

A procura acontece na varredura principal, que já decodifica o vídeo inteiro:
nenhum quadro a mais. Em cada tela, um filtro de ~0,2 ms (duas fileiras de
letras brancas grandes na mesma linha, uma de cada lado do centro); só quando
ele passa, o OCR dos dois nomes (~20 ms). Vale só se os DOIS lados forem um
nome de operador (ou "NO BAN"): o resto (escolha de operador, avisos) não passa.
Medido na tela do round 10 do Clubhouse que o analista mandou, em 610, 416 e
320 px de largura.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from difflib import SequenceMatcher

import cv2
import numpy as np

# Linha dos nomes, em frações da altura da tela: letras de 0,048 de altura com a
# base em 0,737 (medido em 610x336). A faixa tem folga para telas com outra proporção.
GLYPH_H = 0.048
BAND = (0.645, 0.785)
# Lados: o centro de cada letra tem que estar de um lado do símbolo do meio.
LEFT_MAX, RIGHT_MIN = 0.48, 0.52
MIN_GLYPHS = 2                      # "IQ" tem 2 letras
MIN_TILE_W = 300                    # telas menores: letras de menos de ~8 px
# Leituras (quadro x tela) concordando para a tela de revelação valer.
MIN_READS = 2
# Entre os 2 nomes revelados de um round 1 ou 7: uma leitura da tela de revelação
# vale tantas leituras dos ícones do HUD (contra nomes não revelados, o revelado ganha sempre).
REVEAL_WEIGHT = 10
# Semelhança mínima do texto lido com o nome do operador.
MIN_SIMILARITY = 0.8
# OCR no máximo a cada tantos segundos por tela (a revelação fica uns segundos).
EVERY_S = 1.0
# Fotos de telas que passaram no filtro mas não deram dois nomes (para conferir
# o formato das revelações de 2 bans): no máximo tantas por vídeo, espaçadas.
UNREAD_PHOTOS = 6
UNREAD_PHOTO_GAP_S = 30.0

NO_BAN = "-"
ATK, DEF = "atk", "def"

# Sigla (a da planilha de gabarito do analista) -> nomes como o jogo escreve.
NAMES = {
    ATK: {
        "ACE": ("ACE",), "AMA": ("AMARU",), "ASH": ("ASH",), "BB": ("BLACKBEARD",), "BLI": ("BLITZ",),
        "BRA": ("BRAVA",), "BUC": ("BUCK",), "CAP": ("CAPITAO",), "DEI": ("DEIMOS",), "DOK": ("DOKKAEBI",),
        "FIN": ("FINKA",), "FLO": ("FLORES",), "FUZ": ("FUZE",), "GLA": ("GLAZ",), "GRID": ("GRIDLOCK",),
        "GRIM": ("GRIM",), "HIB": ("HIBANA",), "IAN": ("IANA",), "IQ": ("IQ", "IO"), "JAC": ("JACKAL",),
        "KAL": ("KALI",), "LIO": ("LION",), "MAV": ("MAVERICK",), "MON": ("MONTAGNE",), "NOK": ("NOKK",),
        "NOM": ("NOMAD",), "OSA": ("OSA",), "RAM": ("RAM",), "RAU": ("RAUORA",), "SEN": ("SENS",),
        "SLE": ("SLEDGE",), "SNA": ("SOLIDSNAKE", "SNAKE"), "STR": ("STRIKER",), "THA": ("THATCHER",),
        "THE": ("THERMITE",), "TWI": ("TWITCH",), "YIN": ("YING",), "ZER": ("ZERO",), "ZOF": ("ZOFIA",),
    },
    DEF: {
        "ALI": ("ALIBI",), "ARU": ("ARUNI",), "AZA": ("AZAMI",), "BAN": ("BANDIT",), "CAS": ("CASTLE",),
        "CAV": ("CAVEIRA",), "CLA": ("CLASH",), "DEN": ("DENARI",), "DOC": ("DOC",), "ECH": ("ECHO",),
        "ELA": ("ELA",), "FEN": ("FENRIR",), "FRO": ("FROST",), "GOY": ("GOYO",), "JAG": ("JAGER",),
        "KAI": ("KAID",), "KAP": ("KAPKAN",), "LES": ("LESION",), "MAE": ("MAESTRO",), "MEL": ("MELUSI",),
        "MIR": ("MIRA",), "MOZ": ("MOZZIE",), "MUT": ("MUTE",), "ORY": ("ORYX",), "PUL": ("PULSE",),
        "ROO": ("ROOK",), "SEN": ("SENTRY",), "SKO": ("SKOPOS",), "SMO": ("SMOKE",), "SOL": ("SOLIS",),
        "TAC": ("TACHANKA",), "THO": ("THORN",), "THU": ("THUNDERBIRD",), "TUB": ("TUBARAO",),
        "VAL": ("VALKYRIE",), "VIG": ("VIGIL",), "WAM": ("WAMAI",), "WAR": ("WARDEN",),
    },
}
# Algarismos que o OCR lê no lugar de letras nos nomes: o IQ (só 2 letras) sai "10" ou
# "1Q" quase sempre (WC 7/29: 1 leitura em vez de ~15 nas revelações do IQ, e os ícones
# davam BLI).
DIGIT_LETTERS = str.maketrans({"1": "I", "0": "O"})
# Siglas de ícone sem o nome completo aqui (operador novo): vale o nome lido que começa com a sigla.
NO_BAN_NAMES = ("NOBAN", "SEMBAN", "SEMBANIMENTO", "NENHUMBAN")


def _plain(text: str) -> str:
    """Maiúsculas sem acento e só letras ("Jäger" -> "JAGER", "NØKK" -> "NOKK")."""
    text = unicodedata.normalize("NFKD", text.upper().replace("Ø", "O"))
    return re.sub(r"[^A-Z]", "", "".join(c for c in text if not unicodedata.combining(c)))


def match_name(text: str, icon_codes: dict[str, set[str]] | None = None) -> tuple[str, str | None] | None:
    """Texto lido -> (sigla, lado) do operador, (NO_BAN, None) ou None se não é um nome.

    ``icon_codes``: lado -> siglas que têm ícone (operadores novos, sem nome aqui,
    batem pelo começo do nome)."""
    plain = _plain(text.translate(DIGIT_LETTERS))
    if len(plain) < 2:
        return None
    best, best_ratio = None, 0.0
    for name in NO_BAN_NAMES:
        ratio = SequenceMatcher(None, plain, name).ratio()
        if ratio > best_ratio:
            best, best_ratio = (NO_BAN, None), ratio
    for side, codes in NAMES.items():
        for code, names in codes.items():
            for name in names:
                ratio = SequenceMatcher(None, plain, name).ratio()
                if ratio > best_ratio:
                    best, best_ratio = (code, side), ratio
    if best_ratio >= MIN_SIMILARITY:
        return best
    for side, codes in (icon_codes or {}).items():
        for code in codes:
            if code not in NAMES[side] and len(code) >= 3 and plain.startswith(code) and len(plain) <= len(code) + 5:
                return code, side
    return None


# --------------------------------------------------------------------------
# Filtro barato: duas fileiras de letras brancas, uma de cada lado do centro
# --------------------------------------------------------------------------

def _chains(comps: list, glyph_h: float) -> list[tuple[int, int, int, int, int]]:
    """Fileiras de letras alinhadas pela base: (x0, y0, x1, y1, letras)."""
    out = []
    used = set()
    for i, ref in sorted(enumerate(comps), key=lambda c: c[1][0]):
        if i in used:
            continue
        base = ref[1] + ref[3]
        row = sorted(((j, c) for j, c in enumerate(comps)
                      if j not in used and abs((c[1] + c[3]) - base) <= 0.25 * glyph_h), key=lambda c: c[1][0])
        run = []
        for j, c in row:
            if run and c[0] - (run[-1][1][0] + run[-1][1][2]) > 1.3 * glyph_h:
                if len(run) >= MIN_GLYPHS:
                    break
                run = []
            run.append((j, c))
        if len(run) >= MIN_GLYPHS:
            used.update(j for j, _ in run)
            cs = [c for _, c in run]
            out.append((min(c[0] for c in cs), min(c[1] for c in cs),
                        max(c[0] + c[2] for c in cs), max(c[1] + c[3] for c in cs), len(cs)))
    return out


def name_boxes(img: np.ndarray) -> tuple[tuple[int, int, int, int], tuple[int, int, int, int]] | None:
    """Onde estão os dois nomes (esquerda, direita) em coordenadas da tela, ou None."""
    h, w = img.shape[:2]
    if w < MIN_TILE_W:
        return None
    glyph_h = GLYPH_H * h
    y0 = int(BAND[0] * h)
    band = np.ascontiguousarray(img[y0:int(BAND[1] * h)])
    b, g, r = cv2.split(band)
    mn = cv2.min(cv2.min(b, g), r)
    grayish = cv2.compare(cv2.subtract(cv2.max(cv2.max(b, g), r), mn), 45, cv2.CMP_LT)
    for threshold in (185, 225):
        mask = cv2.bitwise_and(cv2.compare(mn, threshold, cv2.CMP_GT), grayish)
        if cv2.countNonZero(mask) < 2 * MIN_GLYPHS * glyph_h * 2:
            continue
        _, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
        comps = [s for s in stats[1:]
                 if 0.55 * glyph_h <= s[3] <= 1.6 * glyph_h and s[2] <= 1.9 * glyph_h
                 and s[4] >= 0.12 * s[2] * s[3]
                 and not LEFT_MAX * w <= s[0] + s[2] / 2 <= RIGHT_MIN * w]     # o símbolo do meio
        chains = _chains(comps, glyph_h)
        left = [c for c in chains if (c[0] + c[2]) / 2 < w / 2]
        right = [c for c in chains if (c[0] + c[2]) / 2 > w / 2]
        # Um nome de cada lado, na mesma linha. A tela de "pronto" depois da escolha
        # de operador tem os 5 operadores do time numa fileira na mesma altura: não passa.
        if len(left) == 1 and len(right) == 1 and abs(left[0][3] - right[0][3]) <= 0.3 * glyph_h:
            a, b_ = left[0], right[0]
            return (a[0], a[1] + y0, a[2], a[3] + y0), (b_[0], b_[1] + y0, b_[2], b_[3] + y0)
    return None


# Nome curto (o IQ: mais estreito que tanto a altura das letras): o reconhecedor lê
# melhor com o fundo esticado dos lados (36 de 36 nas fotos do WC 7/29, de 624 a 320 px
# de largura; sem isso, 27, e nos vídeos 1 leitura por revelação).
SHORT_NAME_W = 1.5
SHORT_NAME_PAD = 3.0


def _line_crop(img: np.ndarray, box: tuple[int, int, int, int]) -> np.ndarray:
    """Recorte de um nome, com margem, na altura que o reconhecedor de texto usa (48 px)."""
    h, w = img.shape[:2]
    gh = GLYPH_H * h
    x0, y0, x1, y1 = box
    crop = img[max(0, int(y0 - 0.45 * gh)):min(h, int(y1 + 0.45 * gh)),
               max(0, int(x0 - 0.8 * gh)):min(w, int(x1 + 0.8 * gh))]
    if x1 - x0 < SHORT_NAME_W * (y1 - y0):
        pad = int(SHORT_NAME_PAD * gh)
        crop = cv2.copyMakeBorder(crop, 0, 0, pad, pad, cv2.BORDER_REPLICATE)
    scale = 48 / crop.shape[0]
    return cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)


@dataclass
class Reveal:
    """Uma tela de revelação lida: o ban do nosso time e o do adversário."""

    t: float
    tile: int
    ours: str                       # sigla ou NO_BAN
    ours_side: str | None           # "atk"/"def" (None para NO_BAN)
    theirs: str
    theirs_side: str | None
    text: str = ""                  # o que o OCR leu ("THERMITE | NO BAN")

    def to_dict(self) -> dict:
        return {"t": round(self.t, 3), "tile": self.tile, "nosso": self.ours, "nosso_lado": self.ours_side,
                "deles": self.theirs, "deles_lado": self.theirs_side, "texto": self.text}

    @classmethod
    def from_dict(cls, d: dict) -> Reveal:
        return cls(d["t"], d["tile"], d["nosso"], d.get("nosso_lado"), d["deles"], d.get("deles_lado"),
                   d.get("texto", ""))


def read_reveal(reader, img: np.ndarray, t: float = 0.0, tile: int = 0,
                icon_codes: dict[str, set[str]] | None = None) -> tuple[Reveal | None, bool]:
    """(leitura, passou no filtro). A leitura só sai com os dois lados reconhecidos."""
    boxes = name_boxes(img)
    if boxes is None:
        return None, False
    texts, found = [], []
    for box in boxes:
        text, _ = reader.recognize(_line_crop(img, box))
        texts.append(text)
        found.append(match_name(text, icon_codes))
    if found[0] is None or found[1] is None:
        return None, True
    # Não há ban "dos dois lados" com o mesmo operador: atacantes de um lado, defensores do outro.
    if found[0][1] is not None and found[0][1] == found[1][1]:
        return None, True
    (ours, ours_side), (theirs, theirs_side) = found
    return Reveal(t, tile, ours, ours_side, theirs, theirs_side, " | ".join(texts)), True


@dataclass
class RevealWatch:
    """Procura a tela de revelação durante a varredura principal (só observa: não
    muda nada na montagem dos rounds)."""

    reader: object
    icon_codes: dict[str, set[str]] | None = None
    reveals: list[Reveal] = field(default_factory=list)
    # fotos: (segundo, nome curto, imagem da tela)
    photos: list[tuple[float, str, np.ndarray]] = field(default_factory=list)
    candidates: int = 0
    ocr: int = 0
    _last: dict = field(default_factory=dict)
    _last_photo: dict = field(default_factory=dict)

    def look(self, t: float, tile: int, img: np.ndarray) -> None:
        if img.shape[1] < MIN_TILE_W or t - self._last.get(tile, -1e9) < EVERY_S:
            return
        if name_boxes(img) is None:
            return
        self._last[tile] = t
        self.candidates += 1
        self.ocr += 1
        reveal, _ = read_reveal(self.reader, img, t, tile, self.icon_codes)
        if reveal is not None:
            self.reveals.append(reveal)
            key = (reveal.ours, reveal.theirs)
            if t - self._last_photo.get(key, -1e9) > UNREAD_PHOTO_GAP_S:
                self._last_photo[key] = t
                self.photos.append((t, "lida", img.copy()))
        else:
            unread = [p for p in self.photos if p[1] == "nao_lida"]
            if len(unread) < UNREAD_PHOTOS and (not unread or t - unread[-1][0] >= UNREAD_PHOTO_GAP_S):
                self.photos.append((t, "nao_lida", img.copy()))
