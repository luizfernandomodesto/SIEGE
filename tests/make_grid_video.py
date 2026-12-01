"""Gera uma live sintética no formato da grade do Discord para o teste de ponta a ponta.

- 3 partidas no mesmo vídeo; as duas primeiras com 5 telas (3 em cima, 2
  embaixo) e a terceira com 4 telas (2x2), como quando alguém sai da call;
- cada tela atrasada 0-4 s em relação às outras (não sincronizadas) e com
  cores de time próprias;
- round 1 da partida 1 usa os banners reais dos prints;
- placar depois de cada round e a tela entre rounds ("ROUND N" + placar +
  "NO BAN PHASE"/"ROLE SWAP"), que NÃO pode ser contada como round;
- entre as partidas, a tela de lobby (print real);
- casos difíceis: round com WON/LOST e motivo ilegíveis em todas as telas
  (só o placar resolve), round sem banner em nenhuma tela (a reanálise acha
  o placar), uma tela que travou num round e o último round de uma partida
  lido como "ROUND 1" em todas as telas (sem lobby antes: não é remake).

    python tests/make_grid_video.py saida.mp4
"""

from __future__ import annotations

import bisect
import os
import subprocess
import sys

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

import synth  # noqa: E402
from r6rounds.video import ffmpeg_exe  # noqa: E402

CW, CH, FPS = 1280, 720, 5
# Tempos como no vídeo real: a tela entre rounds aparece ~11 s depois do banner.
GAMEPLAY_S, BANNER_S, SCOREBOARD_S, GAP_S, INTRO_S, MAP_GAP_S = 10, 3, 4, 5, 6, 25

MATCHES = [("Villa", "WLLLLLWWLLWW"), ("Clubhouse", "LWWLWLW"), ("Kafe", "WWLW")]
UNREADABLE = {(1, 5)}     # todas as telas: verbo encoberto, motivo neutro, sem brilho
NO_BANNER = {(2, 3)}      # nenhuma tela mostra o banner (só o placar)
FROZEN = {(1, 8): 3}      # (partida, round): tela que travou e não mostra o banner
READ_AS_ONE = {(2, 7)}    # banner do round 7 aparece como "ROUND 1" (número mal lido)

OFFSETS = [0.0, 2.0, 4.0, 1.0, 3.0]
COLORS = [(synth.CYAN, synth.RED), (synth.PURPLE, synth.LIME), (synth.ORANGE, synth.PURPLE),
          (synth.CYAN, synth.RED), (synth.CYAN, synth.RED)]

GRID5 = [(8, 120, 416, 234), (432, 120, 416, 234), (856, 120, 416, 234), (220, 362, 416, 234), (644, 362, 416, 234)]
GRID4 = [(76, 40, 560, 315), (644, 40, 560, 315), (76, 363, 560, 315), (644, 363, 560, 315)]


def build_schedule():
    """Lista de (início, fim, tipo, dados) em tempo "de jogo" (sem atraso das telas)."""
    t, segs = 0.0, []

    def add(dur, kind, **data):
        nonlocal t
        segs.append((t, t + dur, kind, data))
        t += dur

    for m, (name, pattern) in enumerate(MATCHES, start=1):
        us = them = 0
        for i, res in enumerate(pattern, start=1):
            add(GAMEPLAY_S, "play", bg=i + m)
            add(BANNER_S, "banner", match=m, round=i, won=res == "W", bg=i + m)
            us, them = us + (res == "W"), them + (res == "L")
            add(SCOREBOARD_S, "score", us=us, them=them, map=name, bg=i + m, history=pattern[:i])
            add(GAP_S, "play", bg=i + m)
            if i < len(pattern):
                add(INTRO_S, "intro", round=i + 1, us=us, them=them, bg=i + m + 1,
                    text="ROLE SWAP" if i + 1 == 7 else ("BAN PHASE" if i % 3 == 0 else "NO BAN PHASE"))
        add(MAP_GAP_S, "lobby", bg=0)
    return segs, t


def main(path: str) -> None:
    bgs = synth.backgrounds()
    real_won = [synth.load(f"won_round1_pov{k}.jpg") for k in range(5)]
    lobby = synth.load("lobby_custom_game.png")
    segs, total = build_schedule()
    starts = [s[0] for s in segs]
    cache: dict = {}

    def pov(tile: int, t: float) -> np.ndarray:
        t = t - OFFSETS[tile]
        if t < 0:
            return bgs[0]
        start, end, kind, d = segs[max(0, bisect.bisect_right(starts, t) - 1)]
        key = (tile, start)
        if key in cache:
            return cache[key]
        own, enemy = COLORS[tile]
        bg = bgs[d["bg"] % len(bgs)]
        if kind == "banner":
            m, i = d["match"], d["round"]
            if (m, i) in NO_BANNER or FROZEN.get((m, i)) == tile:
                img = bg
            elif (m, i) == (1, 1):
                img = real_won[tile]
            else:
                img = synth.draw_banner(bg, d["won"], 1 if (m, i) in READ_AS_ONE else i, own=own, enemy=enemy,
                                        hide_verb=(m, i) in UNREADABLE, neutral_reason=(m, i) in UNREADABLE,
                                        glow=(m, i) not in UNREADABLE)
        elif kind == "score":
            img = synth.draw_scoreboard(bg, d["us"], d["them"], d["map"], own=own, enemy=enemy, history=d["history"])
        elif kind == "lobby":
            img = lobby
        elif kind == "intro":
            img = synth.draw_intro(bg, d["round"], d["us"], d["them"], own=own, enemy=enemy, big_text=d["text"])
        else:
            img = bg
        cache[key] = img
        return img

    # Em que tempo a partida 3 começa (troca para 4 telas).
    match3_start = next(s[0] for s in segs if s[2] == "banner" and s[3]["match"] == 3) - GAMEPLAY_S - 5
    cmd = [ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24",
           "-s", f"{CW}x{CH}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast",
           # quadro-chave fixo a cada 2 s, como nas lives do YouTube
           "-g", str(2 * FPS), "-keyint_min", str(2 * FPS), "-sc_threshold", "0",
           "-crf", "24", "-pix_fmt", "yuv420p", path]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    resized: dict = {}
    for n in range(int((total + max(OFFSETS)) * FPS)):
        t = n / FPS
        canvas = np.zeros((CH, CW, 3), np.uint8)
        grid = GRID4 if t >= match3_start else GRID5
        for tile, (x, y, w, h) in enumerate(grid):
            src = pov(tile, t)
            key = (id(src), w)
            if key not in resized:
                resized[key] = cv2.resize(src, (w, h), interpolation=cv2.INTER_AREA)
            canvas[y:y + h, x:x + w] = resized[key]
        proc.stdin.write(canvas.tobytes())
    proc.stdin.close()
    proc.wait()
    for _, pattern in MATCHES:
        print(pattern)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "grid.mp4")
