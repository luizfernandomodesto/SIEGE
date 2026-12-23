"""A lista das bombs na tela de escolha do ataque (``bomblist``): o losango é a bomb achada, e o cadeado, uma que não pode
ser a do round, como o analista ensinou (23/12)."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest

from r6rounds import bomblist as L
from r6rounds import bombsite as B
from r6rounds.report import needs_review
from test_bombsite import NAMES, _maps, _run

DATA = Path(__file__).parent / "data" / "lista_telas.npz"
# O canto esquerdo de telas de verdade (JPEG; o print do analista, sem perda), todas de lives de treino. "lair_print" é o
# print dele (SSG 17/8 Lair round 8: o cadeado no Master e o losango no Bunks). As três últimas não são a lista do ataque:
# a da defesa ("OBJECTIVE LOCATION", com os votos), um menu do jogo com a mesma linha vermelha, e uma tela cortada na
# esquerda, em que a coluna dos ícones não aparece.


def _cases() -> list[tuple[str, str, int, str]]:
    with np.load(DATA) as z:
        return [(name, map_name, int(mark), locks) for name, map_name, mark, locks in (c.split("|") for c in z["casos"])]


def _tile(name: str) -> np.ndarray:
    with np.load(DATA) as z:
        h, w, y0, x0 = (int(v) for v in z[name + "_geo"])
        part = cv2.imdecode(z[name], cv2.IMREAD_COLOR)
    tile = np.zeros((h, w, 3), np.uint8)
    tile[y0:y0 + part.shape[0], x0:x0 + part.shape[1]] = part
    return tile


CASES = _cases()


@pytest.mark.parametrize("name, map_name, mark, locks", CASES, ids=[c[0] for c in CASES])
def test_reads_the_list_on_real_screens(name, map_name, mark, locks):
    """``locks``: os quatro pares na ordem da lista, "1" = trancado."""
    got = L.read(_tile(name))
    if not map_name:
        assert got is None
        return
    place, note, found, locked = got
    assert L.molds()[0][place] == map_name and note > L.FLOOR + 0.05
    assert (found, "".join(str(locked >> i & 1) for i in range(4))) == (mark, locks)


def test_the_order_of_the_list_is_the_one_of_the_game():
    """Só no Border a lista do jogo está em outra ordem."""
    assert L.order_of("Lair") == ["(Lair) Master", "(Lair) Bunks", "(Lair) Armory", "(Lair) Basement"]
    assert L.order_of("Border") == ["(Border) Armory", "(Border) Vents", "(Border) Bathroom", "(Border) Customs"]
    assert set(L.molds()[0]) == set(B.SITES) and L.order_of(None) == L.order_of("Mapa novo") == []
    for name in B.SITES:
        assert sorted(L.order_of(name)) == sorted(B.labels_of(name))


def test_a_screen_without_the_red_line_is_not_read(monkeypatch):
    """A porta barata: sem o risco da aba LOCATIONS, nada mais é olhado."""
    tile = _tile("kafe_amarelo")
    assert L.underline(tile) is not None
    monkeypatch.setattr(L, "_header", lambda *a: pytest.fail("leu sem o risco"))
    for other in (np.zeros_like(tile), np.full_like(tile, 90), tile[:, ::-1].copy()):
        assert L.underline(other) is None and L.read(other) is None


# ------------------------------------------------------------------ na passada e na decisão


def _seen(*reads) -> dict:
    """``listas`` de kills.bomba: (tela, hora, quadros, mapa, par com o losango, trancados "0110")."""
    maps = L.molds()[0]
    return {"mapas": maps, "corridas": [[tile, t, t, n, 626, maps.index(name), 65, mark,
                                         sum(1 << i for i, c in enumerate(locks) if c == "1")]
                                        for tile, t, n, name, mark, locks in reads]}


def _bomb(*reads, runs=(), side="ATK", name="Lair"):
    maps = _maps(side, name=name)
    data = {"nomes": NAMES, "corridas": list(runs), "listas": _seen(*reads)}
    B.decide(maps, data)
    B.decide(maps, data)            # (a refação decide de novo: a observação não pode repetir)
    ev = maps[0].rounds[0]
    return ev.bomb, ev


def test_the_pass_keeps_the_list_and_the_mark_gives_the_bomb():
    """O caso do SSG 17/8: o jogo escreveu só "BOMBS FOUND", e a bomb sai da lista do print do analista."""
    watcher = B.BombWatcher()
    for t in (150.0, 150.5, 151.0):
        watcher.look(t, _tile("lair_print"), 3)
    watcher.look(160.0, _tile("lair_ssg817"), 1)
    data = watcher.to_dict()
    assert not data["corridas"] and not watcher.errors
    first, second = data["listas"]["corridas"]
    assert first[:5] == [3, 150.0, 151.0, 3, 611] and first[7:] == [1, 1] and second[7:] == [-1, 0b1010]
    maps = _maps("ATK", name="Lair")
    B.decide(maps, dict(data, listas=dict(data["listas"], corridas=[first])))
    assert maps[0].rounds[0].bomb == "(Lair) Bunks" and not maps[0].rounds[0].notes
    # a segunda olhada, que só procura o aviso, não mexe na lista
    close = B.BombWatcher((B.CENTER,))
    close.look(150.0, _tile("lair_print"), 3)
    assert "listas" not in close.to_dict() and not close.lists


def test_one_reading_of_the_mark_is_enough_and_the_notice_still_rules():
    notice = [_run("A", t, 100, 104, "(Lair) Bunks") for t in (1, 2)]
    assert _bomb((1, 150.0, 1, "Lair", 1, "1000"))[0] == "(Lair) Bunks"
    assert _bomb(runs=notice)[0] == "(Lair) Bunks"
    assert _bomb((1, 150.0, 1, "Lair", 1, "1000"), runs=notice)[0] == "(Lair) Bunks"
    # a lista de outro mapa, a de antes e a de depois do round não valem
    assert _bomb((1, 150.0, 1, "Kafe", 1, "0000"))[0] == "?"
    assert _bomb((1, 250.0, 1, "Lair", 1, "0000"))[0] == "?"


def test_what_does_not_match_is_a_question_mark_with_the_reason():
    notice = [_run("A", t, 100, 104, "(Lair) Bunks") for t in (1, 2)]
    for reads, runs, why in ((((1, 150.0, 2, "Lair", 0, "0000"),), notice, "o aviso diz (Lair) Bunks"),
                             (((1, 150.0, 2, "Lair", 0, "0000"), (2, 151.0, 2, "Lair", 2, "0000")), (), "marcou"),
                             (((1, 50.0, 2, "Lair", -1, "0100"),), notice, "cadeado")):
        bomb, ev = _bomb(*reads, runs=runs)
        assert bomb == "?" and len(ev.notes) == 1 and ev.notes[0].startswith(B.NOTE) and why in ev.notes[0]
        assert not needs_review(ev)


def test_the_lock_only_takes_bombs_away():
    """"Se ver cadeado aquele bomb não pode ser escolhido", mas a falta dele não diz nada."""
    assert _bomb((1, 50.0, 4, "Lair", -1, "1101"))[0] == "(Lair) Armory"          # sobrou uma
    for locks in ("0000", "1000", "1001"):
        assert _bomb((1, 50.0, 4, "Lair", -1, locks))[0] == "?"
    # um quadro ruim no meio dos outros não tranca nem deixa sobrar uma
    assert _bomb((1, 50.0, 4, "Lair", -1, "1001"), (1, 52.0, 1, "Lair", -1, "1101"))[0] == "?"
    # no Border a ordem é a da lista do jogo
    assert _bomb((1, 50.0, 4, "Border", -1, "1101"), name="Border")[0] == "(Border) Bathroom"


def test_defense_and_old_folders_stay_the_same():
    line = [_run("D", t, 100, 104, "(Lair) Master") for t in (1, 2)]
    assert _bomb((1, 150.0, 4, "Lair", 1, "1000"), runs=line, side="DEF")[0] == "(Lair) Master"
    assert _bomb((1, 150.0, 4, "Lair", 1, "1101"), side="DEF")[0] == "?"
    maps = _maps("ATK", "DEF", name="Lair")
    B.decide(maps, {"nomes": NAMES, "corridas": [_run("A", t, 100, 104, "(Lair) Bunks") for t in (1, 2)]})
    assert [ev.bomb for ev in maps[0].rounds] == ["(Lair) Bunks", "?"]
