"""Tela de lobby (menu do jogo / partida personalizada).

Para haver remake ou partida nova, os jogadores saem da partida e voltam ao
lobby da partida personalizada::

    PLAY  OPERATORS  BATTLE PASS  LOCKER  CAREER  ESPORTS  SHOP
    BACK                 CUSTOM GAME
    ENEMY TEAM                                   YOUR TEAM
    [jogadores]                                  [jogadores]

Então "lobby entre dois rounds" é a prova de que a partida foi recriada (ou
acabou). Sem lobby, um número de round fora da sequência é leitura errada.

Não basta achar as palavras: telas da partida também têm "YOUR TEAM",
"ENEMY TEAM" e outros textos. Vale o arranjo do lobby: "BACK" no canto
esquerdo, "CUSTOM GAME" no centro e os nomes dos dois times nas pontas,
logo abaixo.
"""

from __future__ import annotations

from difflib import SequenceMatcher

import cv2
import numpy as np

from .banner import crop_fraction, normalize

# Parte de cima da tela: barra do menu, "BACK", "CUSTOM GAME" e os nomes dos times.
LOBBY_BAND = (0.0, 0.0, 1.0, 0.32)
# Largura do recorte para o OCR. O texto do menu é pequeno: numa tela da grade
# (~420 px de largura) precisa ser ampliado, e ampliar com interpolação suave
# lê bem melhor que o quadro normalizado.
OCR_WIDTHS = (1000, 1300)

CUSTOM_GAME = ("CUSTOMGAME", "PARTIDAPERSONALIZADA", "JOGOPERSONALIZADO")
BACK = ("BACK", "VOLTAR")
TEAMS = ("ENEMYTEAM", "YOURTEAM", "EQUIPEINIMIGA", "SUAEQUIPE")


def _similar(text: str, word: str) -> bool:
    if text == word:
        return True
    if len(word) < 5:      # palavra curta ("BACK") confunde com tudo ("BANK"): só exata
        return False
    if word in text and len(text) <= len(word) + 4:
        return True
    return SequenceMatcher(None, text, word).ratio() >= 0.72


def _matches(text: str, words: tuple[str, ...]) -> bool:
    text = normalize(text)
    return bool(text) and any(_similar(text, w) for w in words)


def lobby_marks(lines, width: float, height: float) -> set[str]:
    """Partes do lobby encontradas no lugar certo (frações do recorte de cima da tela).

    Medidas no print real, em vários tamanhos: BACK em x≈0,09 y≈0,55; CUSTOM
    GAME em x≈0,45 y≈0,59; os times em x≈0,19 e x≈0,81, y≈0,85.
    """
    marks = set()
    for line in lines:
        x, y = line.cx / width, (line.top + line.bottom) / 2 / height
        if _matches(line.text, BACK) and x < 0.25 and 0.35 < y < 0.75:
            marks.add("back")
        elif _matches(line.text, CUSTOM_GAME) and 0.3 < x < 0.65 and 0.35 < y < 0.8:
            marks.add("custom")
        elif _matches(line.text, TEAMS) and y > 0.65:
            if x < 0.35:
                marks.add("team_left")
            elif x > 0.65:
                marks.add("team_right")
    return marks


def is_lobby(marks: set[str]) -> bool:
    teams = {"team_left", "team_right"} <= marks
    return ("back" in marks and ("custom" in marks or teams)) or ("custom" in marks and teams)


def _prepare(tile: np.ndarray, width: int) -> np.ndarray:
    band = crop_fraction(tile, LOBBY_BAND)
    scale = width / band.shape[1]
    interp = cv2.INTER_LANCZOS4 if scale > 1 else cv2.INTER_AREA
    return cv2.resize(band, None, fx=scale, fy=scale, interpolation=interp)


def read_lobby(reader, tile: np.ndarray) -> bool:
    """A tela (uma POV da grade, no tamanho original) mostra o lobby da partida personalizada?"""
    marks: set[str] = set()
    for width in OCR_WIDTHS:
        crop = _prepare(tile, width)
        marks |= lobby_marks(reader.ocr(crop), crop.shape[1], crop.shape[0])
        if is_lobby(marks):
            return True
        if not marks:
            return False   # nada do lobby no lugar certo: não insiste
    return False
