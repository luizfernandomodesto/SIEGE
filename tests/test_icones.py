"""Leitura dos 10 ícones da barra de cima (``r6rounds.icones``, 0.17.39): só grava, nenhuma decisão usa."""
import base64

import cv2
import numpy as np

from r6rounds import icones as I

ALIVE_OURS = (200, 140, 40)      # BGR: fundo colorido do ícone vivo
ALIVE_THEIRS = (40, 60, 210)
DEAD = (45, 45, 45)              # apagado


def _bar(dead_ours=(), dead_theirs=(), tower=True):
    """Uma barra desenhada na escala da região (``REGION_W``): a torre, o nosso número, o relógio, o número
    deles e os 10 ícones nos lugares da geometria medida (``SLOT0``/``PITCH`` em G)."""
    img = np.full((110, I.REGION_W, 3), 30, np.uint8)
    y, h = 20, 12
    if tower:
        cv2.rectangle(img, (138, y), (145, y + h - 1), (255, 255, 255), -1)
    cv2.rectangle(img, (150, y), (157, y + h - 1), (255, 255, 255), -1)          # nosso número (8 x 12)
    for x in (172, 180, 188, 196):                                               # relógio, mais baixo
        cv2.rectangle(img, (x, y + 2), (x + 5, y + 10), (255, 255, 255), -1)
    cv2.rectangle(img, (214, y), (218, y + h - 1), (255, 255, 255), -1)          # o "1" deles (5 x 12)
    geo = (154.0, 216.5, y, h)
    for k, (x0, y0, x1, y1) in enumerate(I.slot_boxes(geo, img.shape[0])):
        ours = k < 5
        dead = (k in dead_ours) if ours else (k - 5 in dead_theirs)
        color = DEAD if dead else (ALIVE_OURS if ours else ALIVE_THEIRS)
        cv2.rectangle(img, (x0 + 1, y0 + 1), (x1 - 1, y1 - 1), color, -1)
    return img, geo


def test_the_score_pair_has_the_clock_in_the_middle():
    """O par é o nosso número e o deles, com o relógio (brancos mais baixos) no meio; a torre do lado, da
    altura do número, não fecha par com o número deles (o nosso número fica dentro)."""
    img, geo = _bar()
    found = I.score_pair(img)
    assert found is not None
    assert abs(found[0] - geo[0]) <= 1 and abs(found[1] - geo[1]) <= 1 and found[3] == geo[3]
    no_clock = img.copy()
    no_clock[:, 165:205] = 30                                                     # sem o relógio (a bomba)
    assert I.score_pair(no_clock) is None


def test_the_dead_icon_is_dark_and_without_color():
    img, geo = _bar(dead_ours=(0,), dead_theirs=(3,))
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    code = I.slot_code(hsv, I.slot_boxes(geo, img.shape[0]))
    vals = I.decode(code)
    assert vals.shape == (10, 4)
    assert vals[0, 0] < 60 and vals[0, 2] < 0.05                  # nosso 1º: morto
    assert vals[1:5, 0].min() > 120 and vals[1:5, 2].min() > 0.5  # os outros 4 vivos
    assert vals[8, 0] < 60 and vals[8, 2] < 0.05                  # o 4º deles: morto
    assert vals[[5, 6, 7, 9], 2].min() > 0.5


def test_the_watcher_records_each_frame_after_the_geometry_settles():
    """Com o par achado em GEO_MIN quadros, cada quadro vira uma linha [tempo, tela, achado, código]; a
    miniatura dos nossos 5 sai a cada THUMB_S; a geometria nova recomeça quando a tela muda de tamanho."""
    img, _ = _bar(dead_ours=(2,))
    tile = np.full((354, 629, 3), 30, np.uint8)
    reg = cv2.resize(img, (int(0.8 * 629) - int(0.2 * 629), int(0.3 * 354)), interpolation=cv2.INTER_LINEAR)
    tile[0:reg.shape[0], int(0.2 * 629):int(0.2 * 629) + reg.shape[1]] = reg
    w = I.IconWatcher()
    for k in range(8):
        w.look(k * 0.5, tile, 3)
    assert len(w.rows) == 8 - I.GEO_MIN + 1
    t, tela, found, code = w.rows[-1]
    assert (t, tela, found) == (3.5, 3, 1)
    vals = I.decode(code)
    assert vals[2, 2] < 0.05 and vals[[0, 1, 3, 4], 2].min() > 0.5
    assert len(w.thumbs) == 1 and w.thumbs[0][:2] == [2.0, 3]
    assert len(base64.b64decode(w.thumbs[0][2])) == 5 * I.THUMB * I.THUMB * 3
    w.look(4.0, tile[:300], 3)                                    # outro tamanho: sem geometria ainda
    assert len(w.rows) == 4
    out = w.to_dict()
    assert out["formato"] == 1 and len(out["quadros"]) == 4 and out["geometria"][0][1] == 3
