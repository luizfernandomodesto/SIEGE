"""Gera um VOD sintético para testar o pipeline de ponta a ponta.

Usa os banners reais de tests/data ("WON ROUND 1" e "LOST ROUND 11") e o
placar pós-round, e desenha banners no mesmo formato para os outros rounds:

    YOUR TEAM / WON ROUND N  / ENEMIES ELIMINATED               (brilho ciano)
    YOUR TEAM / LOST ROUND N / YOUR TEAM HAS BEEN ELIMINATED    (brilho vermelho)

Casos difíceis incluídos: verbo encoberto (decidido pelo motivo), verbo
encoberto com motivo neutro (decidido pela cor do brilho) e um banner cinza
que o pré-filtro não pega (só a reanálise de lacunas encontra).

    python tests/make_synthetic_video.py saida.mp4

Imprime o gabarito esperado (um mapa por linha).
"""

from __future__ import annotations

import os
import subprocess
import sys

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
sys.path.insert(0, os.path.dirname(HERE))

from r6rounds.video import ffmpeg_exe  # noqa: E402

W, H, FPS = 854, 480, 10
ROUND_GAP_S, BANNER_S, SCOREBOARD_S, MAP_GAP_S = 12, 4, 3, 50

MAP1 = "WLLLLLWWLLWW"           # mesmo padrão da planilha de exemplo
MAP2 = "LWWLWLWWWWLW"
VERB_HIDDEN_REASON = {(1, 7)}   # WON/LOST encoberto -> decide pelo motivo
VERB_HIDDEN_COLOR = {(2, 6)}    # WON/LOST encoberto e motivo neutro -> decide pela cor
FAINT_BANNER = {(2, 4)}         # banner cinza: o pré-filtro falha, a reanálise acha

OUR_COLOR = (230, 200, 60)      # BGR ciano (cor do nosso time neste POV)
ENEMY_COLOR = (60, 60, 230)     # BGR vermelho

BOLD = ["/usr/share/fonts/opentype/inter/InterDisplay-Bold.otf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "C:/Windows/Fonts/arialbd.ttf"]


def _font(size):
    for p in BOLD:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default(size)


def _load(name):
    return cv2.resize(cv2.imread(os.path.join(DATA, name)), (W, H))


def backgrounds() -> list[np.ndarray]:
    out = []
    for name in sorted(os.listdir(DATA)):
        if "_round" not in name:
            continue
        img = _load(name)
        y0, y1, x0, x1 = int(H * 0.2), int(H * 0.7), int(W * 0.15), int(W * 0.85)
        img[y0:y1, x0:x1] = cv2.GaussianBlur(img[y0:y1, x0:x1], (0, 0), 12)
        out.append(img)
    return out


def draw_banner(bg: np.ndarray, won: bool, round_no: int, *, hide_verb=False,
                neutral_reason=False, main_gray=None) -> np.ndarray:
    y_head, y_main, y_reason = int(H * 0.37), int(H * 0.405), int(H * 0.48)
    glow_color = np.array(OUR_COLOR if won else ENEMY_COLOR, np.float32)
    mask = np.zeros((H, W), np.float32)
    cv2.ellipse(mask, (W // 2, y_main + 18), (150, 18), 0, 0, 360, 1.0, -1)
    alpha = cv2.GaussianBlur(mask, (0, 0), 10)[..., None] * 0.8
    base = (bg.astype(np.float32) * (1 - alpha) + glow_color * alpha).astype(np.uint8)

    img = Image.fromarray(cv2.cvtColor(base, cv2.COLOR_BGR2RGB))
    d = ImageDraw.Draw(img)
    f_main, f_head, f_reason = _font(30), _font(15), _font(10)
    cx = W // 2

    def centered(text, font, y, rgb):
        w = d.textlength(text, font=font)
        d.text((cx - w / 2, y), text, font=font, fill=rgb)
        return cx - w / 2

    verb = "WON" if won else "LOST"
    main = f"{verb} ROUND {round_no}"
    if neutral_reason:
        reason = "TIME EXPIRED"
    else:
        reason = "ENEMIES ELIMINATED" if won else "YOUR TEAM HAS BEEN ELIMINATED"
    centered("YOUR TEAM", f_head, y_head, tuple(int(c) for c in OUR_COLOR[::-1]))
    x_main = centered(main, f_main, y_main, (main_gray,) * 3 if main_gray else (255, 255, 255))
    centered(reason, f_reason, y_reason, (235, 235, 235))
    if hide_verb:  # algo na frente do texto (arma, fumaça, overlay da live)
        verb_w = d.textlength(verb + " ", font=f_main)
        d.rectangle([x_main - 4, y_main + 2, x_main + verb_w, y_main + 31], fill=(35, 35, 38))
    return cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2BGR)


def main(path: str) -> None:
    bgs = backgrounds()
    real_won_1 = _load("won_round1_pov0.jpg")
    real_lost_11 = _load("lost_round11_pov3.jpg")
    scoreboards = [_load("scoreboard_pov0.jpg"), _load("scoreboard_pov1.jpg")]
    cmd = [ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24",
           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast",
           "-crf", "26", "-pix_fmt", "yuv420p", path]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)

    def emit(frame, seconds):
        data = frame.tobytes()
        for _ in range(int(seconds * FPS)):
            proc.stdin.write(data)

    for map_no, pattern in enumerate((MAP1, MAP2), start=1):
        for i, res in enumerate(pattern, start=1):
            bg = bgs[(i + map_no) % len(bgs)]
            emit(bg, ROUND_GAP_S)
            key = (map_no, i)
            if i == 1 and res == "W":
                banner = real_won_1
            elif i == 11 and res == "L":
                banner = real_lost_11
            else:
                banner = draw_banner(
                    bg, res == "W", i,
                    hide_verb=key in VERB_HIDDEN_REASON | VERB_HIDDEN_COLOR,
                    neutral_reason=key in VERB_HIDDEN_COLOR,
                    main_gray=170 if key in FAINT_BANNER else None,
                )
            emit(banner, BANNER_S)
            emit(scoreboards[i % 2], SCOREBOARD_S)   # placar pós-round (não é banner)
        emit(bgs[0], MAP_GAP_S)
    proc.stdin.close()
    proc.wait()
    print(MAP1)
    print(MAP2)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "synthetic.mp4")
