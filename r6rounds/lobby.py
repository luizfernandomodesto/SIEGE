"""Tela de lobby (menu do jogo / partida personalizada).

Para haver remake ou partida nova, os jogadores saem da partida e voltam ao
lobby da partida personalizada::

    PLAY  OPERATORS  BATTLE PASS  LOCKER  CAREER  ESPORTS  SHOP
    BACK                 CUSTOM GAME
    ENEMY TEAM                                   YOUR TEAM
    [jogadores]                                  [jogadores]

Então "lobby entre dois rounds" é a prova de que a partida foi recriada (ou
acabou). Sem lobby, um número de round fora da sequência é leitura errada.
"""

from __future__ import annotations

from difflib import SequenceMatcher

import cv2
import numpy as np

from .banner import crop_fraction, normalize

# Parte de cima da tela: barra do menu, "BACK", "CUSTOM GAME" e os nomes dos times.
LOBBY_BAND = (0.0, 0.0, 1.0, 0.32)

# Palavras do menu: só aparecem fora da partida.
MENU_WORDS = ("CUSTOMGAME", "PARTIDAPERSONALIZADA", "BACK", "VOLTAR", "OPERATORS", "OPERADORES",
              "BATTLEPASS", "PASSEDEBATALHA", "LOCKER", "CAREER", "CARREIRA", "ESPORTS", "PLAY", "JOGAR", "SHOP",
              "LOJA")
# Aparecem no lobby, mas também dentro da partida (banner, tela entre rounds).
TEAM_WORDS = ("ENEMYTEAM", "YOURTEAM", "EQUIPEINIMIGA", "SUAEQUIPE")
# Palavras curtas confundem com qualquer coisa ("BANK" ~ "BACK"): só valem exatas.
SHORT = 5
# Largura do recorte para o OCR. O texto do menu é pequeno: numa tela da grade
# (~420 px de largura) precisa ser ampliado, e ampliar com interpolação suave
# lê bem melhor que o quadro normalizado.
OCR_WIDTHS = (1000, 1300)


def _similar(text: str, word: str) -> bool:
    if text == word:
        return True
    if len(word) < SHORT:
        return False
    if word in text and len(text) <= len(word) + 4:
        return True
    return SequenceMatcher(None, text, word).ratio() >= 0.72


def lobby_words(texts: list[str]) -> set[str]:
    """Palavras do lobby encontradas nos textos do OCR (tolerante a erros de leitura)."""
    found = set()
    for raw in texts:
        text = normalize(raw)
        if not text:
            continue
        for word in MENU_WORDS + TEAM_WORDS:
            if _similar(text, word):
                found.add(word)
    return found


def _is_lobby(found: set[str]) -> bool:
    """Pelo menos duas palavras, e uma delas é do menu (o nome dos times sozinho
    aparece também dentro da partida)."""
    return len(found) >= 2 and any(w in MENU_WORDS for w in found)


def looks_like_lobby(texts: list[str]) -> bool:
    return _is_lobby(lobby_words(texts))


def _prepare(tile: np.ndarray, width: int) -> np.ndarray:
    band = crop_fraction(tile, LOBBY_BAND)
    scale = width / band.shape[1]
    interp = cv2.INTER_LANCZOS4 if scale > 1 else cv2.INTER_AREA
    return cv2.resize(band, None, fx=scale, fy=scale, interpolation=interp)


def read_lobby(reader, tile: np.ndarray) -> bool:
    """A tela (uma POV da grade, no tamanho original) mostra o lobby/menu do jogo?"""
    found: set[str] = set()
    for width in OCR_WIDTHS:
        found |= lobby_words([line.text for line in reader.ocr(_prepare(tile, width))])
        if _is_lobby(found):
            return True
        if not found:
            return False   # nada parecido com o menu: não insiste
    return False
