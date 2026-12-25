"""Desenha os moldes do nome das bombs (``r6rounds/assets/bombas.npz``, ``r6rounds/bombsite.py``) e os das listas da tela de
escolha, a do ataque e a da defesa (``r6rounds/assets/lista_bombas.npz``, ``r6rounds/bomblist.py``).

As duas linhas de cada bomb (``bombsite.SITES``) com a fonte livre Inter (https://rsms.me/inter, OFL), no
tamanho e no lugar em que o jogo as escreve no recorte normalizado: a faixa "OBJECTIVE LOCATION" da defesa e
o aviso "BOMBS FOUND" do ataque. Nenhum recorte de live entra nos moldes. Medidas acertadas pela semelhança
com o texto das lives de treino (22/12; as da lista do ataque, 23/12; as da defesa, 25/12). Só precisa rodar de novo se
o jogo mudar um nome ou a fonte:

    python tests/make_bomb_molds.py <pasta com Inter-SemiBold.otf, InterDisplay-Medium.otf, Inter-Bold.otf e Inter-Regular.otf>
"""

from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from r6rounds import bomblist as L  # noqa: E402
from r6rounds import bombsite as B  # noqa: E402

# fonte, altura da maiúscula (px), largura (vezes), onde o texto começa (depois de ``TEXT_X``), linha de base
# das duas linhas e desfoque
STYLE = {B.BOTTOM: ("Inter-SemiBold.otf", 8.2, 1.00, 2.5, (20.0, 34.5), 1.0),
         B.CENTER: ("InterDisplay-Medium.otf", 10.6, 0.86, 4.0, (19.0, 36.5), 1.0)}
RANDOM_BASE = 27.0
# a lista do ataque: o cabeçalho e o bloco das 4 bombs (``PITCH`` px de um par para o outro; as linhas de base do 1º par)
HEADER = "Objective can be found in one of these locations."
HEADER_STYLE, HEADER_SHAPE, HEADER_BASE = ("Inter-Bold.otf", 5.2, 1.00, 2.3, None, 0.8), (13, 178), 5.9
LIST_STYLE, LIST_SHAPE, LIST_BASES = ("Inter-Regular.otf", 5.2, 1.09, 2.0, None, 0.8), (79, 104), (7.0, 15.3)
# a da defesa: o cabeçalho, o bloco (``VOTES_PITCH``) e os ícones, com as medidas em px
VOTES_HEADER = "OBJECTIVE LOCATION"
VOTES_HEADER_STYLE, VOTES_HEADER_SHAPE = ("Inter-Bold.otf", 5.36, 1.00, 2.3, None, 0.8), (13, 96)
VOTES_STYLE, VOTES_SHAPE, VOTES_BASES = ("Inter-Regular.otf", 5.4, 1.04, 2.0, None, 0.8), (92, 104), (7.0, 14.7)
ICON_PX, ICON_BLUR = 13, 0.8
RING = ((4.6, 3.7), 1.3)                    # a bolinha: os dois raios e a espessura
LOCK = ((6.2, 4.2), (2.2, 2.3), 1.05)       # o cadeado: o corpo, os raios do arco e a espessura dele


def render(lines, bases, folder: Path, style, shape=(B.CROP[0], B.CROP[1] - B.TEXT_X)) -> np.ndarray:
    from PIL import Image, ImageDraw, ImageFont

    font_name, cap, wide, x0, _, blur = style
    font = ImageFont.truetype(str(Path(folder) / font_name), 64)
    s = cap / -font.getbbox("H", anchor="ls")[1]
    out = np.zeros(shape, np.float32)
    for text, base in zip(lines, bases):
        im = Image.new("L", (int(font.getlength(text)) + 20, 110), 0)
        ImageDraw.Draw(im).text((5, 80), text, font=font, fill=255, anchor="ls")
        big = cv2.GaussianBlur(np.asarray(im, np.float32), (0, 0), blur / s)
        m = np.float32([[s * wide, 0, x0 - 5 * s * wide], [0, s, base - 80 * s]])
        out = np.maximum(out, cv2.warpAffine(big, m, shape[::-1], flags=cv2.INTER_AREA))
    return np.clip(np.rint(out), 0, 255).astype(np.uint8)


def icons() -> list[np.ndarray]:
    """A bolinha vazada (o par livre) e o cadeado com o risco do número dentro (os rounds que faltam para ele abrir)."""
    n, out = 16, []                         # (desenhados 16 vezes maiores)
    c = ICON_PX * n / 2

    def oval(plane, y, rx, ry, value):
        cv2.ellipse(plane, ((c, y), (2 * rx * n, 2 * ry * n), 0), value, -1)

    (rx, ry), thick = RING
    ring = np.zeros((ICON_PX * n, ICON_PX * n), np.float32)
    oval(ring, c, rx, ry, 255)
    oval(ring, c, rx - thick, ry - thick, 0)
    (w, h), (rx, ry), thick = LOCK
    lock = np.zeros_like(ring)
    y1 = c + 4 * n
    y0 = y1 - h * n
    oval(lock, y0, rx, ry, 255)
    oval(lock, y0, rx - thick, ry - thick, 0)
    lock[round(y0):round(y1), round(c - w * n / 2):round(c + w * n / 2)] = 255
    lock[round(y0 + n):round(y1 - n), round(c - 0.45 * n):round(c + 0.45 * n)] = 0
    for plane in (ring, lock):
        small = cv2.resize(cv2.GaussianBlur(plane, (0, 0), ICON_BLUR * n), (ICON_PX, ICON_PX), interpolation=cv2.INTER_AREA)
        out.append(np.clip(np.rint(small), 0, 255).astype(np.uint8))
    return out


def build(folder: Path) -> dict:
    out = {}
    for place, style in STYLE.items():
        sites = {B.label(short, site): lines for short, group in B.SITES.values() for site, lines in group.items()}
        items = [(name, lines, style[4]) for name, lines in sites.items()]
        if place == B.BOTTOM:
            items.append((B.RANDOM, (B.RANDOM,), (RANDOM_BASE,)))
        out[f"nomes_{place}"] = np.array([name for name, _, _ in items])
        out[f"moldes_{place}"] = np.stack([render(lines, bases, folder, style) for _, lines, bases in items])
    return out


def build_list(folder: Path) -> dict:
    def blocks(pitch, line_bases, style, shape):
        out = []
        for name, (_, sites) in B.SITES.items():
            pairs = [sites[site] for site in L.ORDER.get(name, tuple(sites))]
            lines = [line for pair in pairs for line in pair]
            out.append(render(lines, [base + pitch * i for i in range(len(pairs)) for base in line_bases], folder, style, shape))
        return np.stack(out)

    return {"mapas": np.array(list(B.SITES)), "blocos": blocks(L.PITCH, LIST_BASES, LIST_STYLE, LIST_SHAPE),
            "cabecalho": render((HEADER,), (HEADER_BASE,), folder, HEADER_STYLE, HEADER_SHAPE),
            "blocos_defesa": blocks(L.VOTES_PITCH, VOTES_BASES, VOTES_STYLE, VOTES_SHAPE),
            "cabecalho_defesa": render((VOTES_HEADER,), (HEADER_BASE,), folder, VOTES_HEADER_STYLE, VOTES_HEADER_SHAPE),
            "icones_defesa": np.stack(icons())}


if __name__ == "__main__":
    np.savez_compressed(B.MOLDS_FILE, **build(Path(sys.argv[1])))
    print(B.MOLDS_FILE, B.MOLDS_FILE.stat().st_size)
    np.savez_compressed(L.MOLDS_FILE, **build_list(Path(sys.argv[1])))
    print(L.MOLDS_FILE, L.MOLDS_FILE.stat().st_size)
