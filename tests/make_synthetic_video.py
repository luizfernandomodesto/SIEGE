"""Gera um VOD sintético de UM POV (sem grade) para o teste de ponta a ponta.

Usa os banners reais de tests/data ("WON ROUND 1" e "LOST ROUND 11") e
desenha banners no mesmo formato para os outros rounds. Casos difíceis:
verbo encoberto (decidido pelo motivo), verbo encoberto com motivo neutro
(decidido pela cor do brilho) e um banner cinza que o pré-filtro não pega (só
a reanálise encontra).

    python tests/make_synthetic_video.py saida.mp4
"""

from __future__ import annotations

import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

import synth  # noqa: E402
from r6rounds.video import ffmpeg_exe  # noqa: E402

FPS = 10
ROUND_GAP_S, BANNER_S, SCOREBOARD_S, MAP_GAP_S = 12, 4, 3, 50

MAP1 = "WLLLLLWWLLWW"           # mesmo padrão da planilha de exemplo
MAP2 = "LWWLWLWWWWLW"
VERB_HIDDEN_REASON = {(1, 7)}   # WON/LOST encoberto -> decide pelo motivo
VERB_HIDDEN_COLOR = {(2, 6)}    # WON/LOST encoberto e motivo neutro -> decide pela cor
FAINT_BANNER = {(2, 4)}         # banner cinza: o pré-filtro falha, a reanálise acha


def main(path: str) -> None:
    bgs = synth.backgrounds()
    real_won_1 = synth.load("won_round1_pov0.jpg")
    real_lost_11 = synth.load("lost_round11_pov3.jpg")
    lobby = synth.load("lobby_custom_game.png")
    cmd = [ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24",
           "-s", f"{synth.W}x{synth.H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast",
           "-crf", "26", "-pix_fmt", "yuv420p", path]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)

    def emit(frame, seconds):
        data = frame.tobytes()
        for _ in range(int(seconds * FPS)):
            proc.stdin.write(data)

    for map_no, pattern in enumerate((MAP1, MAP2), start=1):
        us = them = 0
        for i, res in enumerate(pattern, start=1):
            bg = bgs[(i + map_no) % len(bgs)]
            emit(bg, ROUND_GAP_S)
            key = (map_no, i)
            if i == 1 and res == "W":
                banner = real_won_1
            elif i == 11 and res == "L":
                banner = real_lost_11
            else:
                banner = synth.draw_banner(
                    bg, res == "W", i,
                    hide_verb=key in VERB_HIDDEN_REASON | VERB_HIDDEN_COLOR,
                    neutral_reason=key in VERB_HIDDEN_COLOR,
                    main_gray=170 if key in FAINT_BANNER else None,
                )
            emit(banner, BANNER_S)
            us, them = us + (res == "W"), them + (res == "L")
            emit(synth.draw_scoreboard(bg, us, them, "Villa" if map_no == 1 else "Bank", history=pattern[:i]),
                 SCOREBOARD_S)
        emit(lobby, MAP_GAP_S)
    proc.stdin.close()
    proc.wait()
    print(MAP1)
    print(MAP2)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "synthetic.mp4")
