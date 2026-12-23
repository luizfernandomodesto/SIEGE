"""A lista das bombs na tela de escolha do ataque (``bomblist``): o losango é a bomb achada, e o cadeado, uma que não pode
ser a do round, como o analista ensinou (23/12)."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest

from r6rounds import bomblist as L
from r6rounds import bombsite as B
from r6rounds.killfeed import RoundKills
from r6rounds.report import needs_review
from r6rounds.rounds import RoundEvent
from test_bombsite import CASES as STRIPS
from test_bombsite import NAMES, _maps, _run
from test_bombsite import _tile as _strip

DATA = Path(__file__).parent / "data" / "lista_telas.npz"
# O canto esquerdo de telas de verdade (JPEG; o print do analista, sem perda), todas de lives de treino. "lair_print" é o
# print dele (SSG 17/8 Lair round 8: o cadeado no Master e o losango no Bunks); "lair_ssg817" é da mesma live, a tela mais
# esticada das lives de treino (0,79). As sem mapa não são a lista do ataque inteira: a da defesa ("OBJECTIVE LOCATION", com
# os mesmos pares, os votos e os cadeados) em dois mapas, a lista com o placar do TAB na frente dos pares, a aba OPERATORS
# (o risco vermelho começa embaixo do LOCATIONS), um menu do jogo com a mesma linha vermelha, e uma tela cortada na esquerda,
# em que a coluna dos ícones não aparece. "_icones": o centro (x, y) do lugar do ícone de cada par, marcado na tela.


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


LISTS = [c for c in CASES if c[1]]


def _spots(name: str) -> list[tuple[int, int]]:
    with np.load(DATA) as z:
        return [(int(x), int(y)) for x, y in z[name + "_icones"]]


def _icon(name: str, pair: int, colored: bool) -> tuple[np.ndarray, np.ndarray, float]:
    """(o pedaço, os pontos do ícone, os px de um par para o outro) de um losango ou cadeado de verdade."""
    spots = _spots(name)
    x, y = spots[pair]
    part = _tile(name)[y - 7:y + 8, x - 6:x + 7]
    low, high = part.min(axis=2).astype(int), part.max(axis=2).astype(int)
    return part, (high - low > 50 if colored else low > 90), (spots[3][1] - spots[0][1]) / 3


DIAMOND, LOCK = _icon("kafe_amarelo", 1, True), _icon("lair_ssg817", 1, False)


def _put(tile: np.ndarray, name: str, pair: int, icon) -> np.ndarray:
    """A tela com o ícone de verdade colado na frente do par (no lugar do que houver ali), no tamanho dela."""
    part, spot, step = icon
    spots, tile = _spots(name), tile.copy()
    size = (spots[3][1] - spots[0][1]) / 3 / step
    w, h = round(part.shape[1] * size), round(part.shape[0] * size)
    x, y = spots[pair][0] - w // 2, spots[pair][1] - h // 2
    x0 = max(0, x)
    there = tile[y:y + h, x0:x + w]
    there[:] = np.median(there.reshape(-1, 3), axis=0)
    spot = cv2.resize(spot.astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST)[:, x0 - x:] > 0
    there[spot] = cv2.resize(part, (w, h), interpolation=cv2.INTER_CUBIC)[:, x0 - x:][spot]
    return tile


def _read(tile) -> tuple[int, str]:
    _, _, found, locked = L.read(tile)
    return found, "".join(str(locked >> i & 1) for i in range(4))


@pytest.mark.parametrize("name, map_name, mark, locks", LISTS, ids=[c[0] for c in LISTS])
def test_the_mark_is_read_in_front_of_any_open_pair(name, map_name, mark, locks):
    """Um losango de verdade colado na frente de cada par sem cadeado: sai o par certo em todas as telas. No SSG 17/8 (a
    live pedida), a tela com a imagem esticada (0,79) perdia o do Master."""
    if mark >= 0:
        return                                                  # (já tem o losango dela)
    for pair in range(4):
        if locks[pair] == "0":
            assert _read(_put(_tile(name), name, pair, DIAMOND)) == (pair, locks)


@pytest.mark.parametrize("stretch", (1.03, 0.97, 0.94, 0.88, 0.82, 0.79, 0.75))
def test_the_picture_can_be_stretched(stretch):
    """Cada jogador estica a imagem de um jeito, e nem todos estão em ``STRETCH``: a tela do Border (0,92) com a altura
    mudada, com o losango em cada par livre."""
    tile = _tile("border_ordem")
    for pair in (2, 3):
        other = _put(tile, "border_ordem", pair, DIAMOND)
        other = cv2.resize(other, None, fx=1, fy=0.92 / stretch, interpolation=cv2.INTER_CUBIC)
        assert _read(other) == (pair, "1100")


def test_the_icon_and_the_text_have_to_agree():
    """O losango só vale com as duas salas acesas; o cadeado, com elas apagadas; e dois losangos não dizem nada."""
    tile, name = _tile("lair_ssg817"), "lair_ssg817"
    assert _read(tile) == (-1, "0101")
    assert _read(_put(tile, name, 1, DIAMOND)) == (-1, "0001")            # colorido na frente do par apagado
    for pair, locks in ((0, "0101"), (2, "0101")):
        assert _read(_put(tile, name, pair, LOCK)) == (-1, locks)         # branco na frente do par aceso
    assert _read(_put(tile, name, 3, LOCK)) == (-1, "0101")               # (o mesmo cadeado, no par apagado, vale)
    gray = (np.full_like(LOCK[0], 90), LOCK[1], LOCK[2])
    assert _read(_put(tile, name, 3, gray)) == (-1, "0100")               # texto apagado sem o branco do cadeado não tranca
    stained, (x, y) = tile.copy(), _spots(name)[1]
    stained[y - 1:y + 1, x:x + 3] = (0, 120, 255)
    assert _read(stained) == (-1, "0001")                                 # branco e colorido ao mesmo tempo: nenhum dos dois
    both = _put(_put(tile, name, 0, DIAMOND), name, 2, DIAMOND)
    assert _read(both) == (-1, "0101")


@pytest.mark.parametrize("limit, slack", (("DIM", 0.12), ("WHITE", 70), ("DIAMOND", 20)))
def test_the_limits_of_the_icons_have_room(monkeypatch, limit, slack):
    """Nenhuma tela está perto do limite: com ele mais para lá ou mais para cá, sai tudo igual."""
    value = getattr(L, limit)
    for other in (value - slack, value + slack):
        monkeypatch.setattr(L, limit, other)
        for name, _, mark, locks in LISTS:
            assert _read(_tile(name)) == (mark, locks), (name, other)


def test_a_bright_map_behind_a_pair_does_not_turn_it_off():
    """Atrás da lista está o mapa, claro num par e escuro no outro: o texto aceso clareia pouco do fundo claro, mas chega ao
    branco do mesmo jeito."""
    name = "lair_ssg817"
    tile = _put(_tile(name), name, 2, DIAMOND)
    x, y = _spots(name)[2]
    text = tile[y - 8:y + 9, x + 7:x + 90]
    text[:] = (0.45 * text + 0.55 * 255).astype(np.uint8)
    assert _read(tile) == (2, "0101")


def test_no_room_for_the_icons_is_no_list():
    """O bloco encostado na esquerda do recorte: não há onde o ícone estar, e a lista não vale."""
    crop = np.full((*L.BLOCK, 3), 90, np.uint8)
    letters, block = np.zeros(L.BLOCK, np.float32), L.molds()[2][0]
    assert L._icons(crop, letters, block, [5, 8]) is None and L._icons(crop, letters, block, [20, 8]) == (-1, 0)


def _header_note(tile: np.ndarray) -> float:
    """A melhor nota do cabeçalho nesta tela, sem o piso."""
    top, w = L.underline(tile), tile.shape[1]
    gray = cv2.cvtColor(tile[int(top):, :int(0.42 * w)], cv2.COLOR_BGR2GRAY)
    return max(L._header(gray, w, hud)[0] for hud in np.arange(1.0, 1.24, L.HUD_FINE))


def test_the_floors_are_far_from_both_sides(monkeypatch):
    """Os dois pisos, cada um sozinho: o cabeçalho separa a lista do ataque da defesa (a mesma lista de bombs, com os votos)
    e dos menus; o bloco, a lista com outra coisa na frente."""
    for name, map_name, *_ in CASES:
        note = _header_note(_tile(name))
        if map_name or name in ("tab_na_frente", "cortada"):            # (o cabeçalho está na tela)
            assert note >= L.HEAD_FLOOR + 0.05, name
        else:
            assert note <= L.HEAD_FLOOR - 0.05, name
    assert L.read(_tile("tab_na_frente")) is None
    limit = L.FLOOR
    monkeypatch.setattr(L, "FLOOR", -1.0)
    assert L.read(_tile("tab_na_frente"))[1] < limit - 0.05              # sem o piso, o placar viraria uma lista
    monkeypatch.setattr(L, "_block", lambda *a: pytest.fail("passou do cabeçalho"))
    for name in ("defesa_kafe", "defesa_lair", "operadores", "opcoes"):
        assert L.read(_tile(name)) is None


def test_a_flat_screen_has_no_note():
    """A tela lisa embaixo do risco (a que carrega, a escura): sem letra, a conta da nota dá qualquer valor."""
    tile = np.zeros((352, 626, 3), np.uint8)
    for gray in (0, 40, 255):
        tile[:] = gray
        assert max(L._header(tile[:, :, 0], 626, hud)[0] for hud in L.HUDS) == -1.0
        tile[90:93, 20:60] = (0, 0, 255)
        assert L.underline(tile) is not None and L.read(tile) is None


def test_the_size_of_the_hud_is_remembered_but_not_trusted():
    """O tamanho do HUD que leu a tela é tentado primeiro; se ele não serve mais (a grade mudou), os outros são."""
    huds = {1: 1.0}
    want = L.read(_tile("lair_ssg817"))
    assert L.read(_tile("lair_ssg817"), huds, 1)[2:] == want[2:] and huds[1] != 1.0
    assert L.read(_tile("lair_ssg817"), huds, 1) == want


def test_the_order_of_the_list_is_the_one_of_the_game():
    """Só no Border a lista do jogo está em outra ordem."""
    assert L.order_of("Lair") == ["(Lair) Master", "(Lair) Bunks", "(Lair) Armory", "(Lair) Basement"]
    assert L.order_of("Border") == ["(Border) Armory", "(Border) Vents", "(Border) Bathroom", "(Border) Customs"]
    assert all(block.shape[0] == L.PITCH * L.PAIRS - 1 for block in L.molds()[2])        # (o passo é o do desenho)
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


def test_the_mark_that_shows_up_with_the_list_open_is_kept():
    """A lista aberta quando a bomb é achada: o losango aparece no meio da mesma tela. É outra leitura, e não some."""
    before, after = _tile("lair_ssg817"), _put(_tile("lair_ssg817"), "lair_ssg817", 2, DIAMOND)
    watcher = B.BombWatcher()
    for t, tile in ((150.0, before), (150.5, before), (151.0, after), (151.5, before), (160.0, before)):
        watcher.look(t, tile, 1)
    runs = watcher.to_dict()["listas"]["corridas"]
    assert [(r[1], r[2], r[3], r[7]) for r in runs] == [(150.0, 150.5, 2, -1), (151.0, 151.0, 1, 2), (151.5, 151.5, 1, -1),
                                                        (160.0, 160.0, 1, -1)]
    maps = _maps("ATK", name="Lair")
    B.decide(maps, watcher.to_dict())
    assert maps[0].rounds[0].bomb == "(Lair) Armory"


def test_the_screen_with_the_defense_strip_is_not_searched(monkeypatch):
    """A escolha da defesa (a faixa "OBJECTIVE LOCATION" lida) não tem a lista do ataque: nem é procurada."""
    monkeypatch.setattr(L, "read", lambda *a: pytest.fail("procurou a lista na defesa"))
    watcher = B.BombWatcher()
    name = next(c[0] for c in STRIPS if c[1] == B.BOTTOM and c[3])
    watcher.look(10.0, _strip(name), 0)
    assert watcher.reads == 1 and not watcher.lists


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
    # um quadro ruim no meio dos outros não tranca nem deixa sobrar uma; metade deles também não
    assert _bomb((1, 50.0, 2, "Lair", -1, "1001"), (1, 52.0, 2, "Lair", -1, "1101"))[0] == "?"
    assert _bomb((1, 50.0, 4, "Lair", -1, "1001"), (1, 52.0, 1, "Lair", -1, "1101"))[0] == "?"
    # no Border a ordem é a da lista do jogo
    assert _bomb((1, 50.0, 4, "Border", -1, "1101"), name="Border")[0] == "(Border) Bathroom"


def test_the_reason_does_not_touch_the_other_notes_of_the_round():
    """A decisão de novo troca só a observação dela: as outras do round ficam."""
    maps = _maps("ATK", name="Lair")
    (ev,) = maps[0].rounds
    ev.notes = ["banner lido em 1 tela"]
    notice = [_run("A", t, 100, 104, "(Lair) Bunks") for t in (1, 2)]
    data = {"nomes": NAMES, "corridas": notice, "listas": _seen((1, 150.0, 2, "Lair", 0, "0000"))}
    B.decide(maps, data)
    assert ev.bomb == "?" and ev.notes[0] == "banner lido em 1 tela" and ev.notes[1].startswith(B.NOTE) and len(ev.notes) == 2
    B.decide(maps, {"nomes": NAMES, "corridas": notice})
    assert ev.bomb == "(Lair) Bunks" and ev.notes == ["banner lido em 1 tela"]


def test_the_list_counts_when_the_side_of_the_round_is_unknown():
    """Só o ataque tem essa lista: sem o lado do round, o losango vale; com a faixa da defesa lida também, é dúvida."""
    assert _bomb((1, 150.0, 1, "Lair", 1, "1000"), side=None)[0] == "(Lair) Bunks"
    assert _bomb((1, 150.0, 4, "Lair", -1, "1101"), side=None)[0] == "(Lair) Armory"
    strip = [_run("D", t, 100, 104, "(Lair) Master") for t in (1, 2)]
    assert _bomb((1, 150.0, 1, "Lair", 1, "1000"), runs=strip, side=None)[0] == "?"
    assert _bomb((1, 150.0, 1, "Lair", -1, "1000"), runs=strip, side=None)[0] == "(Lair) Master"


def test_the_redone_round_uses_its_own_list():
    """O round com os kills do refeito: valem o losango e a observação da lista do refeito, e não os do original."""
    def redone(*reads, runs=()):
        (match,) = _maps("ATK", "ATK", name="Lair")
        again = RoundEvent(700.0, 703.0, 1, "W", "banner", 0.95)
        again.redone, match.discarded = 2, [again]
        match.rounds[1].kills = RoundKills(redone=700.0)
        data = {"nomes": NAMES, "corridas": list(runs), "listas": _seen(*reads)}
        B.decide([match], data)
        first = match.rounds[1].bomb
        B.decide_redone([match], data)
        return first, match.rounds[1].bomb, match.rounds[1].notes

    old, new = (1, 300.0, 1, "Lair", 0, "0000"), (1, 600.0, 1, "Lair", 1, "0000")
    assert redone(old, new) == ("(Lair) Master", "(Lair) Bunks", []) and redone(old) == ("(Lair) Master", "?", [])
    first, bomb, notes = redone(old, new, runs=[_run("A", t, 600, 604, "(Lair) Armory") for t in (1, 2)])
    assert (first, bomb, len(notes)) == ("(Lair) Master", "?", 1) and notes[0].startswith(B.NOTE)


def test_defense_and_old_folders_stay_the_same():
    line = [_run("D", t, 100, 104, "(Lair) Master") for t in (1, 2)]
    assert _bomb((1, 150.0, 4, "Lair", 1, "1000"), runs=line, side="DEF")[0] == "(Lair) Master"
    assert _bomb((1, 150.0, 4, "Lair", 1, "1101"), side="DEF")[0] == "?"
    maps = _maps("ATK", "DEF", name="Lair")
    B.decide(maps, {"nomes": NAMES, "corridas": [_run("A", t, 100, 104, "(Lair) Bunks") for t in (1, 2)]})
    assert [ev.bomb for ev in maps[0].rounds] == ["(Lair) Bunks", "?"]
