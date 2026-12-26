"""A frase "X has left the game" nas telas de quem joga com a imagem esticada (a letra tem a mesma altura e é mais larga): desde a
0.17.60 ela é procurada em todas as larguras (``feedmsg._left_at``), e não só na do molde.

Recortes de lives de treino (a parte da esquerda, que o detector não olha, apagada), ``caso``:
0  SSG 5/21 Labs round 3, 582 s: "Hotancold.M80 has left the game" nas três telas; com a largura do molde ela dava 0,70, 0,71 e 0,81,
   abaixo do que o momento pede (0,80 em duas telas), e o Hotancold saía vivo do round;
1  outra live, 7083 s: "has found the bombs" bem borrado, que em duas telas dá 0,82 com o molde da saída mais estreito;
2  1434 s e 3 6256 s de outras duas: uma kill de um adversário no fundo branco, 0,83 a 0,85 com o molde esticado."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from r6rounds import feedalt
from r6rounds import feedmsg as FM

CROPS = Path(__file__).parent / "data" / "feedmsg_larguras.npz"


def _case(case: int) -> tuple[dict, dict]:
    """(os recortes do caso, tela -> o passo das fileiras dela)."""
    with np.load(CROPS) as z:
        keep = z["caso"] == case
        crops = {k: z[k][keep] for k in ("recortes", "linha", "obs", "t", "tela")}
        return crops, dict(zip(crops["tela"].tolist(), z["passo"][keep].tolist()))


def test_the_exit_is_found_on_the_stretched_screens():
    crops, pitch = _case(0)
    got = FM.rare_lines(crops)
    assert got["tipos"]["left"]["quais"] == sorted({int(j) for j in crops["linha"]}) == got["linhas"]
    assert got["tipos"]["left"][FM.WIDTHS_KEY] == len(FM.WIDTHS)
    # a coluna em que o molde começa (no meio da sigla) anda com a largura da letra de cada tela
    kills = {"mensagens": got, "telas": [{"tela": k, "geometria": [0, 0, p]} for k, p in pitch.items()]}
    (when, found), = FM.left_crops(kills, crops)
    at = {int(crops["tela"][i]): x for i, x in found}
    assert when == pytest.approx(581.5, abs=1.0) and at == {3: pytest.approx(184, abs=3), 4: pytest.approx(192, abs=3),
                                                           10: pytest.approx(200, abs=3)}
    if feedalt._net() is not None:
        (_, who, note), = feedalt.who_left(kills, crops)["lista"]
        assert who == "Hotancold" and note >= feedalt.LEFT_MIN


@pytest.mark.parametrize("case", [1, 2, 3])
def test_what_looks_like_an_exit_only_at_some_other_width_is_not_one(case):
    crops, _ = _case(case)
    got = FM.rare_lines(crops)
    assert got["linhas"] == [] and got["tipos"]["left"] == {"momentos": 0, "linhas": 0, "quais": [], FM.WIDTHS_KEY: len(FM.WIDTHS)}


def test_one_screen_alone_is_not_enough():
    crops, _ = _case(0)
    for tile in set(crops["tela"].tolist()):
        keep = crops["tela"] == tile
        assert FM.rare_lines({k: v[keep] for k, v in crops.items()})["linhas"] == []


def test_the_phrase_is_told_from_the_other_messages():
    """Na largura certa a frase da saída ganha das outras; o "has found the bombs" e o "Friendly Fire" desenhados com o molde deles
    nunca passam por ela, em largura nenhuma."""
    crops, _ = _case(0)
    assert min(FM.phrase_at(c)[0] for c in crops["recortes"]) >= 0.85
    for mold in FM.molds().values():
        for wide in FM._wide(mold):
            crop = np.zeros(FM.SHAPE, np.float32)
            crop[6:6 + wide.shape[0], 276 - wide.shape[1]:276] = np.clip(wide, 0, None) / wide.max() * 180
            top = FM._tophat(crop.astype(np.uint8))
            assert FM._left_at(top, FM._letters(top))[0] < FM.RARE_STRONG


def test_readings_searched_with_one_width_are_searched_again():
    crops, _ = _case(0)
    old = {"kills": {"linhas": [{}], "saiu": {"lista": []}, "mensagens": {"linhas": [7], "tipos": {"left": {"quais": [], "linhas": 0}, "leader": {}}}}}
    msgs = FM.add_to_readings(old, crops)["kills"]["mensagens"]
    assert msgs["tipos"]["left"]["quais"] == [308, 309, 310] and msgs["linhas"] == [7, 308, 309, 310]
    assert "saiu" not in old["kills"]                           # (quem saiu é lido de novo, feedalt.add_to_readings)
    msgs["tipos"]["left"]["quais"] = []                         # (já procurada em todas: fica como está)
    assert FM.add_to_readings(old, crops)["kills"]["mensagens"]["tipos"]["left"]["quais"] == []
