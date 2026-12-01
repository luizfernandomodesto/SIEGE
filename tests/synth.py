"""Desenho de telas sintéticas (banner de fim de round e placar) para os testes."""

from __future__ import annotations

import os

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
W, H = 854, 480  # resolução do "POV" antes de ir para a grade

CYAN = (230, 200, 60)        # BGR
RED = (60, 60, 230)
PURPLE = (200, 60, 170)
ORANGE = (40, 140, 245)
LIME = (40, 210, 170)

BOLD = ["/usr/share/fonts/opentype/inter/InterDisplay-Bold.otf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "C:/Windows/Fonts/arialbd.ttf"]


def font(size):
    for p in BOLD:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default(size)


def load(name, size=(W, H)):
    return cv2.resize(cv2.imread(os.path.join(DATA, name)), size)


def backgrounds() -> list[np.ndarray]:
    """Cenas de gameplay sem banner (os prints reais com o centro borrado)."""
    out = []
    for name in sorted(os.listdir(DATA)):
        if not (name.endswith(".jpg") and name.startswith(("won_round", "lost_round"))):
            continue
        img = load(name)
        y0, y1, x0, x1 = int(H * 0.2), int(H * 0.7), int(W * 0.15), int(W * 0.85)
        img[y0:y1, x0:x1] = cv2.GaussianBlur(img[y0:y1, x0:x1], (0, 0), 12)
        out.append(img)
    return out


def _rgb(bgr):
    return tuple(int(c) for c in bgr[::-1])


def draw_banner(bg: np.ndarray, won: bool, round_no: int, *, own=CYAN, enemy=RED, hide_verb=False,
                neutral_reason=False, main_gray=None, glow=True) -> np.ndarray:
    """YOUR TEAM / WON|LOST ROUND N / motivo, com brilho na cor de quem venceu."""
    y_head, y_main, y_reason = int(H * 0.37), int(H * 0.405), int(H * 0.48)
    base = bg
    if glow:
        color = np.array(own if won else enemy, np.float32)
        mask = np.zeros((H, W), np.float32)
        cv2.ellipse(mask, (W // 2, y_main + 18), (150, 18), 0, 0, 360, 1.0, -1)
        alpha = cv2.GaussianBlur(mask, (0, 0), 10)[..., None] * 0.8
        base = (bg.astype(np.float32) * (1 - alpha) + color * alpha).astype(np.uint8)
    img = Image.fromarray(cv2.cvtColor(base, cv2.COLOR_BGR2RGB))
    d = ImageDraw.Draw(img)
    f_main, f_head, f_reason = font(30), font(15), font(10)
    cx = W // 2

    def centered(text, f, y, rgb):
        w = d.textlength(text, font=f)
        d.text((cx - w / 2, y), text, font=f, fill=rgb)
        return cx - w / 2

    verb = "WON" if won else "LOST"
    if neutral_reason:
        reason = "TIME EXPIRED"
    else:
        reason = "ENEMIES ELIMINATED" if won else "YOUR TEAM HAS BEEN ELIMINATED"
    centered("YOUR TEAM", f_head, y_head, _rgb(own))
    x_main = centered(f"{verb} ROUND {round_no}", f_main, y_main,
                      (main_gray,) * 3 if main_gray else (255, 255, 255))
    centered(reason, f_reason, y_reason, (235, 235, 235))
    if hide_verb:  # algo na frente do texto (arma, fumaça, overlay da live)
        verb_w = d.textlength(verb + " ", font=f_main)
        d.rectangle([x_main - 4, y_main + 2, x_main + verb_w, y_main + 31], fill=(35, 35, 38))
    return cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2BGR)


def draw_scoreboard(bg: np.ndarray, us: int, them: int, map_name: str, *, own=CYAN, enemy=RED,
                    history: str | None = None) -> np.ndarray:
    """Placar entre rounds no mesmo arranjo do jogo (rótulos à esquerda, tabela à direita).

    ``history`` ("WLW..."): desenha a linha do tempo ao lado do nome do mapa, com
    a célula do round na cor do vencedor (em cima = nós, embaixo = eles), losangos
    nos rounds não jogados e o round seguinte destacado em branco.
    """
    base = (bg.astype(np.float32) * 0.55).astype(np.uint8)
    img = Image.fromarray(cv2.cvtColor(base, cv2.COLOR_BGR2RGB))
    d = ImageDraw.Draw(img)
    x0, x1 = int(W * 0.20), int(W * 0.33)
    d.text((x0 + 70, int(H * 0.22)), "BOMB", font=font(9), fill=(220, 220, 220))
    name_xy = (x0 + 70, int(H * 0.245))
    d.text(name_xy, map_name.upper(), font=font(18), fill=(255, 255, 255))
    if history is not None:
        _, name_top, name_right, name_bottom = d.textbbox(name_xy, map_name.upper(), font=font(18))
        sx, pitch, cw, ch = name_right + 30, 22, 17, 10
        for slot in range(12):
            cx = sx + slot * pitch + (8 if slot >= 6 else 0)   # divisória no meio do tempo
            top_cell = [cx, name_top - ch - 2, cx + cw, name_top - 2]
            bottom_cell = [cx, name_top + 2, cx + cw, name_top + 2 + ch]
            if slot < len(history):
                won = history[slot] == "W"
                d.rectangle(top_cell if won else bottom_cell, fill=_rgb(own if won else enemy))
                d.ellipse([cx + 6, (top_cell if won else bottom_cell)[1] + 2, cx + 11,
                           (top_cell if won else bottom_cell)[1] + 7], outline=(255, 255, 255))
            elif slot == len(history):
                d.rectangle(top_cell, fill=(200, 200, 205))
                d.rectangle(bottom_cell, fill=(200, 200, 205))
            else:
                for cell in (top_cell, bottom_cell):
                    mx, my = (cell[0] + cell[2]) // 2, (cell[1] + cell[3]) // 2
                    d.polygon([(mx, my - 2), (mx + 2, my), (mx, my + 2), (mx - 2, my)], fill=(170, 170, 170))
    for (ya, yb), color, label, value in (((0.36, 0.52), own, "YOUR TEAM", us),
                                          ((0.56, 0.72), enemy, "ENEMY TEAM", them)):
        top, bottom = int(H * ya), int(H * yb)
        dark = tuple(int(c * 0.75) for c in _rgb(color))
        d.rectangle([x0, top, x1, bottom], fill=dark)
        f_label, f_digit = font(14), font(34)
        lw = d.textlength(label, font=f_label)
        d.text((x1 - lw - 6, top + 6), label, font=f_label, fill=(255, 255, 255))
        dw = d.textlength(str(value), font=f_digit)
        d.text((x1 - dw - 6, top + 26), str(value), font=f_digit, fill=(255, 255, 255))
    for i in range(10):
        y = int(H * 0.36) + i * 17 + (12 if i >= 5 else 0)
        d.rectangle([x1 + 6, y, x1 + 260, y + 14], fill=(40, 40, 44))
        d.text((x1 + 30, y + 2), f"Player{i + 1}.{'100T' if i < 5 else 'CAG'}", font=font(9), fill=(230, 230, 230))
    return cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2BGR)


def draw_intro(bg: np.ndarray, round_no: int, us: int, them: int, *, own=CYAN, enemy=RED,
               big_text: str = "NO BAN PHASE") -> np.ndarray:
    """Tela entre rounds: "ROUND N" pequeno, placar com ícones e um texto grande (fase de ban, troca de lado).

    Proporções medidas nas telas reais (quadro de 854x480).
    """
    img = Image.fromarray(cv2.cvtColor(bg, cv2.COLOR_BGR2RGB))
    d = ImageDraw.Draw(img)
    cx = W // 2

    def centered(text, f, y, rgb=(255, 255, 255)):
        w = d.textlength(text, font=f)
        d.text((cx - w / 2, y), text, font=f, fill=rgb)

    centered(f"ROUND {round_no}", font(17), int(H * 0.245))
    top, bottom = int(H * 0.31), int(H * 0.38)
    d.rectangle([cx - 175, top, cx, bottom], fill=tuple(int(c * 0.6) for c in _rgb(own)))
    d.rectangle([cx, top, cx + 175, bottom], fill=tuple(int(c * 0.6) for c in _rgb(enemy)))
    f_label, f_digit = font(16), font(24)
    y_label, y_digit = top + 8, top + 2
    d.text((cx - 170, y_label), "YOUR TEAM", font=f_label, fill=(255, 255, 255))
    lw = d.textlength("ENEMY TEAM", font=f_label)
    d.text((cx + 170 - lw, y_label), "ENEMY TEAM", font=f_label, fill=(255, 255, 255))
    # dígitos colados no centro, ícones do lado de fora
    uw = d.textlength(str(us), font=f_digit)
    d.text((cx - 10 - uw, y_digit), str(us), font=f_digit, fill=(255, 255, 255))
    d.text((cx + 10, y_digit), str(them), font=f_digit, fill=(255, 255, 255))
    ix = int(cx - 24 - uw - 20)
    d.line([ix, top + 6, ix + 17, bottom - 6], fill=(255, 255, 255), width=3)          # espadas
    d.line([ix + 17, top + 6, ix, bottom - 6], fill=(255, 255, 255), width=3)
    tw = d.textlength(str(them), font=f_digit)
    rx = int(cx + 24 + tw)
    d.rectangle([rx, top + 11, rx + 11, bottom - 6], fill=(255, 255, 255))          # torre
    d.rectangle([rx - 2, top + 7, rx + 13, top + 12], fill=(255, 255, 255))
    centered(big_text, font(30), int(H * 0.41))
    return cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2BGR)
