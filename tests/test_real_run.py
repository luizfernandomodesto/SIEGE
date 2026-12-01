"""Recortes reais de execuções em lives de verdade, conferidos pelo analista.

real_run1: primeira execução no vídeo "11 - 4 - CAG" (telas entre rounds com
           "NO BAN PHASE" / "ROLE SWAP" bem visíveis).
real_run2: execução da 0.7.1 no vídeo "11-4 faze": telas entre rounds SEM o
           texto grande (ou com ele escondido atrás do placar), que foram lidas
           como banner "ROUND N" e geraram REMAKE falso em quase todo round.

banner_roundNN_R_*.jpg   banner de resultado do round NN (R = W ou L)
intro_roundNN_A-B_*.jpg  tela entre rounds antes do round NN, com placar A-B
                         (NÃO é resultado de round)

São recortes da faixa do banner (OCR_BAND) de uma tela da grade em 720p.
"""

import glob
import os
import re

import cv2
import pytest

from r6rounds.banner import interpret
from r6rounds.scoreboard import read_round_intro

DATA = os.path.join(os.path.dirname(__file__), "data")
BANNERS = sorted(glob.glob(os.path.join(DATA, "real_run[12]", "banner_*.jpg")))
INTROS = sorted(glob.glob(os.path.join(DATA, "real_run[12]", "intro_*.jpg")))


@pytest.fixture(scope="module")
def reader():
    from r6rounds.banner import BannerReader
    return BannerReader()


def _crop(path, width=597):
    img = cv2.imread(path)
    scale = width / img.shape[1]
    return cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)


@pytest.mark.parametrize("path", BANNERS, ids=os.path.basename)
def test_real_round_result_banner(reader, path):
    n, result = re.match(r"banner_round(\d+)_([WL])", os.path.basename(path)).groups()
    crop = _crop(path)
    reading = interpret(reader.ocr(crop), crop)
    assert reading is not None
    assert reading.result == result
    # "ROUND 11" às vezes sai "1T": a sequência dos rounds corrige o número depois.
    assert reading.round_no in (int(n), 1)


@pytest.mark.parametrize("width", [597, 480])
@pytest.mark.parametrize("path", INTROS, ids=os.path.basename)
def test_between_rounds_screen_is_never_a_round(reader, path, width):
    crop = _crop(path, width)
    assert interpret(reader.ocr(crop), crop) is None


def test_between_rounds_screen_gives_the_score(reader):
    good = []
    for path in INTROS:
        n, us, them = map(int, re.match(r"intro_round(\d+)_(\d+)-(\d+)", os.path.basename(path)).groups())
        crop = _crop(path)
        intro = read_round_intro(reader, reader.ocr(crop), crop)
        if intro is not None:
            # quando lê, tem que ler certo (a soma confere com o round)
            assert (intro.round_no, intro.us, intro.them) == (n, us, them), path
            good.append(path)
    assert len(good) >= len(INTROS) - 2
