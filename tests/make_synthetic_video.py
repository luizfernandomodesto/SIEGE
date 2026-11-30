"""Gera um VOD sintético para testar o pipeline de ponta a ponta.

Usa os 5 banners reais de tests/data (round 1, vitória) e desenha banners
parecidos para os outros rounds, incluindo derrotas ("ENEMY TEAM WON ROUND N"),
um cabeçalho ilegível (decidido pela cor) e um banner cinza que o pré-filtro
não pega (força a reanálise de lacunas).

    python tests/make_synthetic_video.py saida.mp4

Imprime o gabarito esperado (um mapa por linha).
"""

from __future__ import annotations

import glob
import os
import subprocess
import sys

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from r6rounds.video import ffmpeg_exe  # noqa: E402

W, H, FPS = 854, 480, 10
ROUND_GAP_S, BANNER_S, MAP_GAP_S = 14, 4, 50

MAP1 = "WLLLLLWWLLWW"          # mesmo padrão da planilha de exemplo
MAP2 = "LWWLWLWWW"
ILLEGIBLE_HEADER = {(1, 7)}    # (mapa, round) com cabeçalho borrado -> decide pela cor
FAINT_BANNER = {(2, 4)}        # banner cinza: o pré-filtro falha, a reanálise acha

OUR_COLOR = (230, 200, 60)     # BGR ciano
ENEMY_COLOR = (40, 140, 245)   # BGR laranja


def _font(path_candidates, size):
    for p in path_candidates:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default(size)


BOLD = ["/usr/share/fonts/opentype/inter/InterDisplay-Bold.otf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "C:/Windows/Fonts/arialbd.ttf"]


def backgrounds() -> list[np.ndarray]:
    out = []
    for p in sorted(glob.glob(os.path.join(HERE, "data", "*.jpg"))):
        img = cv2.resize(cv2.imread(p), (W, H))
        y0, y1, x0, x1 = int(H * 0.2), int(H * 0.7), int(W * 0.15), int(W * 0.85)
        img[y0:y1, x0:x1] = cv2.GaussianBlur(img[y0:y1, x0:x1], (0, 0), 12)
        out.append(img)
    return out


def draw_banner(bg: np.ndarray, header: str, header_bgr, main: str, reason: str,
                *, blur_header=False, main_gray=None) -> np.ndarray:
    img = Image.fromarray(cv2.cvtColor(bg, cv2.COLOR_BGR2RGB))
    d = ImageDraw.Draw(img)
    f_main, f_head, f_reason = _font(BOLD, 30), _font(BOLD, 15), _font(BOLD, 10)
    cx = W // 2

    def centered(text, font, y, rgb):
        w = d.textlength(text, font=font)
        d.text((cx - w / 2, y), text, font=font, fill=rgb)

    hdr_rgb = tuple(int(c) for c in header_bgr[::-1])
    main_rgb = (main_gray,) * 3 if main_gray else (255, 255, 255)
    centered(header, f_head, int(H * 0.37), hdr_rgb)
    centered(main, f_main, int(H * 0.405), main_rgb)
    centered(reason, f_reason, int(H * 0.48), (235, 235, 235))
    out = cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2BGR)
    if blur_header:
        y0, y1 = int(H * 0.36), int(H * 0.405)
        x0, x1 = int(W * 0.40), int(W * 0.60)
        out[y0:y1, x0:x1] = cv2.GaussianBlur(out[y0:y1, x0:x1], (0, 0), 3)
    return out


def main(path: str) -> None:
    bgs = backgrounds()
    real = [cv2.resize(cv2.imread(p), (W, H)) for p in sorted(glob.glob(os.path.join(HERE, "data", "*.jpg")))]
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
            if i == 1 and res == "W":
                banner = real[0]        # banner real do print (POV ciano)
            elif res == "W":
                banner = draw_banner(bg, "YOUR TEAM", OUR_COLOR, f"WON ROUND {i}", "ENEMIES ELIMINATED",
                                     blur_header=(map_no, i) in ILLEGIBLE_HEADER,
                                     main_gray=170 if (map_no, i) in FAINT_BANNER else None)
            else:
                banner = draw_banner(bg, "ENEMY TEAM", ENEMY_COLOR, f"WON ROUND {i}", "YOUR TEAM ELIMINATED",
                                     blur_header=(map_no, i) in ILLEGIBLE_HEADER,
                                     main_gray=170 if (map_no, i) in FAINT_BANNER else None)
            emit(banner, BANNER_S)
        emit(bgs[0], MAP_GAP_S)
    proc.stdin.close()
    proc.wait()
    print(MAP1)
    print(MAP2)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "synthetic.mp4")
