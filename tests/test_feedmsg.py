"""Mensagens do jogo no kill feed da grade ("X has found the bombs", "Friendly Fire turned off until
Action Phase"), achadas pelo molde que cada live aprende de si mesma (``feedmsg``), ficam de fora da
decisão dos kills.

Os recortes são do Outlast 6/4 (live de treino, leitura da 0.17.24), com a parte da esquerda (que o
detector não olha) apagada: 30 linhas de "has found the bombs", 35 de "Friendly Fire", 32 kills
nossas que o molde da live mais confunde (olhadas uma a uma) e 260 linhas comuns sorteadas; de cada
recorte, o momento (``t``) e a tela da grade (``tela``)."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest

from r6rounds import feedmsg as FM
from r6rounds import killfeed as KF

DATA = Path(__file__).parent / "data" / "feedmsg_outlast_6_4.npz"
RARE = Path(__file__).parent / "data" / "feedmsg_rara_packer_5_24.npz"
BOMBS, FF, HARD, PLAIN = 1, 2, 3, 0


@pytest.fixture(scope="module")
def outlast():
    with np.load(DATA) as z:
        return {k: z[k] for k in z.files}


def _found(z, recortes=None, keep=None):
    rec, line, obs = z["recortes"], z["linha"], z["obs"]
    if keep is not None:
        rec, line, obs = rec[keep], line[keep], obs[keep]
    if recortes is not None:
        rec = recortes
    got = FM.message_lines({"recortes": rec, "linha": line, "obs": obs, "t": z["t"], "tela": z["tela"]})
    lab = z["rotulo"]
    found = set(got["linhas"])
    return {k: sum(int(j) in found for j in np.where(lab == k)[0]) for k in (BOMBS, FF, HARD, PLAIN)}, got


def test_the_two_game_messages_are_found_and_no_kill_is(outlast):
    count, got = _found(outlast)
    assert count == {BOMBS: 30, FF: 35, HARD: 0, PLAIN: 0}
    assert got["tipos"]["bombs"]["linhas"] == 30 and got["tipos"]["ff"]["linhas"] == 35


@pytest.mark.parametrize("scale, blur", [(1.3, 0.0), (1.3, 1.0), (0.8, 0.0), (1.6, 1.2), (1.0, 0.8)])
def test_another_recording_size_or_blur_still_works(outlast, scale, blur):
    """Quem grava muda, a tela muda de tamanho no OBS, a live sai mais borrada: o molde da live é
    aprendido de novo e o corte sobe sozinho quando tudo fica parecido."""
    rec = []
    for c in outlast["recortes"]:
        x = cv2.resize(c, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        rec.append(cv2.GaussianBlur(x, (0, 0), blur) if blur else x)
    count, _ = _found(outlast, recortes=np.stack(rec))
    assert count[HARD] == 0 and count[PLAIN] == 0
    assert count[FF] == 35 and count[BOMBS] >= 28


def _warp(c, scale, dy, blur):
    """A mesma linha vista numa tela de outro tamanho (texto maior ou menor, recorte deslocado)."""
    h, w = c.shape
    m = np.float32([[scale, 0, (1 - scale) * (w - 30)], [0, scale, (1 - scale) * h / 2 + dy]])
    x = cv2.warpAffine(c, m, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    return cv2.GaussianBlur(x, (0, 0), blur) if blur else x


def _two_tiles(z, scale, dy, blur, shift=0.0):
    """Uma tela como a da fixture e outra que mostra as mesmas linhas (nascidas ``shift`` s depois)
    desenhadas de outro jeito; as linhas da segunda são as da primeira + n."""
    n = len(z["rotulo"])
    other = np.stack([_warp(c, scale, dy, blur) for c in z["recortes"]])
    return n, {"recortes": np.concatenate([z["recortes"], other]),
               "linha": np.concatenate([z["linha"], z["linha"] + n]),
               "obs": np.concatenate([z["obs"], z["obs"]]),
               "t": np.concatenate([z["t"], z["t"] + shift]),
               "tela": np.repeat(np.array([0, 1], np.int32), len(other))}


def _count(z, got, offset=0):
    found = set(got["linhas"])
    lab = z["rotulo"]
    return {k: sum(int(j) + offset in found for j in np.where(lab == k)[0]) for k in (BOMBS, FF, HARD, PLAIN)}


@pytest.mark.parametrize("scale, dy, blur", [(1.2, 0, 0.0), (1.3, 3, 0.8), (0.85, -2, 0.0), (1.15, -3, 0.5)])
def test_each_tile_learns_its_own_drawing_of_the_message(outlast, scale, dy, blur):
    """Na mesma live, uma tela mostra a frase de outro tamanho (Outlast 6/4: as telas 5 e 7 não batiam
    no molde da tela 6). O molde da live inteira não acha nada nela; o da própria tela, com as
    sementes nas linhas nascidas junto com as mensagens das outras telas, acha todas."""
    n, crops = _two_tiles(outlast, scale, dy, blur)
    got = FM.message_lines(crops)
    assert _count(outlast, got) == {BOMBS: 30, FF: 35, HARD: 0, PLAIN: 0}
    other = _count(outlast, got, n)
    assert other[BOMBS] == 30 and other[FF] >= 34 and other[HARD] == 0 and other[PLAIN] == 0
    assert got["tipos"]["bombs"]["telas"]["1"]["linhas"] == 30
    # sem saber a tela de cada recorte, fica só o molde da live inteira, que não acha a outra tela
    crops.pop("tela")
    alone = _count(outlast, FM.message_lines(crops), n)
    assert alone[BOMBS] + alone[FF] <= 2


def test_a_tile_learns_only_from_the_moments_of_the_messages(outlast):
    """As sementes da tela vêm das linhas nascidas junto com as mensagens já achadas: com a outra
    tela deslocada no tempo, ela não aprende nada (nenhuma linha dela sai)."""
    n, crops = _two_tiles(outlast, 1.2, 0, 0.0, shift=100.0)
    got = FM.message_lines(crops)
    assert _count(outlast, got, n) == {BOMBS: 0, FF: 0, HARD: 0, PLAIN: 0}
    assert "1" not in got["tipos"]["bombs"]["telas"]


def test_a_live_without_messages_stays_as_it_was(outlast):
    lab = outlast["rotulo"]
    keep = [i for i, j in enumerate(outlast["linha"]) if lab[j] in (HARD, PLAIN)]
    _, got = _found(outlast, keep=keep)
    assert got["linhas"] == []


def test_the_indices_of_the_message_lines_go_to_the_decision():
    assert FM.indices({"linhas": [1, 3], "tipos": {}}) == [1, 3]
    assert FM.indices([0]) == [0]
    assert FM.indices(None) == [] and FM.indices({"linhas": [], "tipos": {}}) == []


def test_old_grid_readings_get_the_messages_from_the_crops(outlast):
    crops = {"recortes": outlast["recortes"], "linha": outlast["linha"], "obs": outlast["obs"]}
    grid = {"kills": {"linhas": [{}]}}
    FM.add_to_readings(grid, crops)
    assert len(grid["kills"]["mensagens"]["linhas"]) == 65
    # tela cheia (OCR), leitura sem kills, mensagens já gravadas ou sem recortes: nada muda
    single = {"kills": {"linhas": [{}], "ocr": []}}
    assert "mensagens" not in FM.add_to_readings(single, crops)["kills"]
    done = {"kills": {"linhas": [{}], "mensagens": {"linhas": [], "tipos": {}}}}
    assert FM.add_to_readings(done, crops)["kills"]["mensagens"]["linhas"] == []
    assert "mensagens" not in FM.add_to_readings({"kills": {"linhas": [{}]}}, None)["kills"]
    assert FM.add_to_readings({"kills": {"linhas": [], "nota": "x"}}, crops) == {"kills": {"linhas": [], "nota": "x"}}


def test_only_the_first_crops_of_each_line_count(outlast):
    """Os recortes tardios (``CROP_OBS_LATE``, da tela cheia) não entram na conta da grade."""
    assert set(int(k) for k in outlast["obs"]) <= set(KF.CROP_OBS)


# ---------------------------------------------------------------- mensagens raras (RARE_*)
# Recortes do Packer 5/24 (live de treino, leitura da 0.17.27), com a parte da esquerda apagada: as 13 linhas
# de "X has left the game" das 5 telas (3 momentos: 1901, 8303 e 9890 s; em 1901 a do "Spiritz.100T" era
# lida como kill do Spiritz nas telas 1 e 3, Bank round 8) e 40 linhas comuns sorteadas de cada tela.


@pytest.fixture(scope="module")
def packer():
    with np.load(RARE) as z:
        return {k: z[k] for k in z.files}


def _crops(z, keep=None):
    keep = np.arange(len(z["linha"])) if keep is None else np.asarray(keep)
    return {k: z[k][keep] for k in ("recortes", "linha", "obs", "t", "tela")}


def test_has_left_the_game_is_found_on_every_tile_and_no_plain_line_is(packer):
    """A frase só passa de RARE_STRONG em 2 telas (0 e 2); nas outras ela sai mais fraca (0,69 na tela 1),
    mas ainda acima das linhas comuns da própria tela: as 13 são mensagem, nenhuma comum."""
    got = FM.message_lines(_crops(packer))
    lab = packer["rotulo"]
    assert sorted(int(j) for j in got["linhas"]) == sorted(int(j) for j in np.where(lab == 1)[0])
    assert got["tipos"]["left"] == {"momentos": 5, "linhas": 13}
    assert got["tipos"]["leader"]["linhas"] == 0
    assert "has left the game" in FM.summary(got)


def test_a_rare_message_needs_two_tiles_with_the_sharp_phrase(packer):
    """Sem as telas 0 e 2 (as nítidas), nenhum momento fica confirmado e nada sai: uma tela só, ou a frase
    fraca em várias, não basta (a regra não arrisca tirar uma kill de verdade)."""
    keep = [i for i, k in enumerate(packer["tela"]) if k not in (0, 2)]
    got = FM.rare_lines(_crops(packer, keep))
    assert got["linhas"] == [] and got["tipos"]["left"]["momentos"] == 0


def test_rare_messages_are_added_to_readings_that_already_had_messages(packer):
    """Leituras da 0.17.27 à 0.17.32 já têm "mensagens" (bombs/ff), sem as raras: só elas são procuradas e
    juntadas; leitura que já tem as raras fica como está."""
    crops = _crops(packer)
    old = {"kills": {"linhas": [{}], "mensagens": {"linhas": [7], "tipos": {"bombs": {"linhas": 1}}}}}
    FM.add_to_readings(old, crops)
    msgs = old["kills"]["mensagens"]
    assert set(msgs["tipos"]) == {"bombs", "left", "leader"}
    assert set(msgs["linhas"]) == {7} | {int(j) for j in np.where(packer["rotulo"] == 1)[0]}
    again = {"kills": {"linhas": [{}], "mensagens": {"linhas": [], "tipos": {"left": {}, "leader": {}}}}}
    assert FM.add_to_readings(again, crops)["kills"]["mensagens"]["linhas"] == []


def test_outlast_has_no_rare_message(outlast):
    """O Outlast 6/4 (fixture das mensagens comuns) não tem "has left the game" nem "Squad Leader"."""
    got = FM.rare_lines({k: outlast[k] for k in ("recortes", "linha", "obs", "t", "tela")})
    assert got["linhas"] == []


FAZE = Path(__file__).parent / "data" / "feedmsg_ff_faze_5_3.npz"


@pytest.fixture(scope="module")
def faze():
    """FaZe 5/3 (live de treino de maio, leitura da 0.17.39): 50 linhas da frase "Friendly Fire turned off until Action
    Phase" (com a caixa escura atrás, o desenho de maio), 80 de "has found the bombs", as 5 linhas da kill do Kason de
    4631 ("Kason.SSG -> cyber.FaZe", Chalet round 7) e 260 linhas comuns sorteadas; a parte da esquerda apagada."""
    with np.load(FAZE) as z:
        return {k: z[k] for k in z.files}


def test_a_message_the_general_mold_misses_is_found_by_the_fallback(faze, monkeypatch):
    """No desenho de maio o molde geral da frase FF dá 0,55-0,69: nenhum candidato acima de ``CAND``, e a frase virava
    kill (a CONTA-F do FaZe 5/3 Chalet round 7 contava a de 4526,5, na fase de preparação, como kill do Kason). Desde a
    0.17.45 os ``FALLBACK_N`` recortes de maior nota acima de ``FALLBACK_FLOOR``, fora das outras mensagens, procuram o
    grupo semente; nenhuma linha comum nem a kill do Kason vira mensagem."""
    count, got = _found(faze)
    assert got["tipos"]["ff"]["candidatos"] == 0 and got["tipos"]["ff"]["recurso"] == FM.FALLBACK_N
    assert count[FF] > 0 and count[HARD] == 0 and count[PLAIN] == 0
    monkeypatch.setattr(FM, "FALLBACK_N", 0)
    count, got = _found(faze)
    assert count[FF] == 0 and got["tipos"]["ff"]["linhas"] == 0


def test_old_readings_without_enough_candidates_get_the_messages_again(faze):
    crops = {k: faze[k] for k in ("recortes", "linha", "obs", "t", "tela")}
    before = {"kills": {"linhas": [{}], "mensagens": {"linhas": [], "tipos": {
        "bombs": {"candidatos": 99, "linhas": 0}, "ff": {"candidatos": 0, "linhas": 0}}}}}
    after = FM.add_to_readings(before, crops)["kills"]["mensagens"]
    assert "recurso" in after["tipos"]["ff"] and after["linhas"]
    # já com o recurso (0.17.45 em diante), ou com candidatos bastantes: fica como estava
    done = {"kills": {"linhas": [{}], "mensagens": {"linhas": [], "tipos": {
        "ff": {"candidatos": 0, "recurso": 120, "linhas": 0}}}}}
    assert FM.add_to_readings(done, crops)["kills"]["mensagens"]["linhas"] == []
