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


# ------------------------------------------------------------------ o cadeado dos rounds seguintes


def _match(results: str, sides="ATK", name="Kafe", first=1):
    """Um mapa com um round para cada letra de ``results`` (W, L ou ?), a partir do round ``first``."""
    (match,) = _maps(*([sides] * len(results) if isinstance(sides, str) or sides is None else sides), name=name)
    for ev, letter in zip(match.rounds, results):
        ev.result, ev.round_no = letter, ev.round_no + first - 1
    return match


def _locks(match, locked: dict[int, str], seen: dict[int, str] | None = None, frames=3, tiles=(1, 2)) -> dict:
    """As leituras do mapa: em cada round de ``locked``, a lista com os cadeados dela ("Mining Reading"; "" = nenhum) em cada
    tela de ``tiles``, e no de ``seen``, o aviso com a bomb em duas telas."""
    times = {ev.round_no: ev.t_start for ev in match.rounds}
    names = [label.split(") ")[1] for label in L.order_of(match.name)]
    reads = [(tile, times[n] - 90.0, frames, match.name, -1, "".join("01"[bomb in text.split()] for bomb in names))
             for n, text in locked.items() for tile in tiles]
    short = B.SITES[match.name][0]
    runs = [_run("A", tile, times[n] - 60, times[n] - 56, f"({short}) {bomb}") for n, bomb in (seen or {}).items()
            for tile in (1, 2)]
    return {"nomes": NAMES, "corridas": runs, "listas": _seen(*reads)}


def _bombs(match, data) -> str:
    B.decide([match], data)
    B.decide([match], data)             # (a refação decide de novo: nada pode mudar nem repetir)
    return " ".join(ev.bomb.split(") ")[-1] or "-" for ev in match.rounds)


def test_the_lock_of_the_next_round_gives_the_bomb_nobody_found():
    """O caso do analista (25/12): ninguém achou a bomb no round 1 do Kafe, que perdemos, e no round 2 o Mining estava com o
    cadeado: "no round 1 certamente o bomb era mining"."""
    match = _match("LL")
    assert _bombs(match, _locks(match, {2: "Mining"})) == "Mining ?"
    first, second = match.rounds
    assert first.bomb == "(Kafe) Mining" and not second.notes
    (note,) = first.notes
    assert note.startswith(B.LOCK_NOTE) and note.endswith("do round 2") and not needs_review(first)
    assert B.summary([match]) == 'bomb lida em 1 de 2 rounds, 1 pelo cadeado de um round seguinte, 1 com "?"'
    # sem a lista lida na outra decisão, a observação sai junto com a bomb
    B.decide([match], {"nomes": NAMES, "corridas": []})
    assert first.bomb == "?" and not first.notes


def test_the_lock_lasts_two_rounds():
    """Sem a lista do round seguinte, a do outro também serve; e ela está nas duas metades do mapa."""
    for first in (1, 7):
        match = _match("LWW", first=first)
        assert _bombs(match, _locks(match, {first + 2: "Bar"})) == "Bar ? ?"
        assert match.rounds[0].notes[0].endswith(f"do round {first + 2}")
    # SSG 8/17 Lair: o round 8 (lido) foi no Bunks, e no round 10 estavam trancados o Basement e o Bunks
    match = _match("LLLW", name="Lair", first=7)
    assert _bombs(match, _locks(match, {10: "Basement Bunks"}, {8: "Bunks"})) == "? Bunks Basement ?"
    # três rounds depois, a bomb já está livre: o round 1 não aparece mais em lista nenhuma
    match = _match("LLLW")
    assert _bombs(match, _locks(match, {4: "Mining Bar"}, {2: "Mining"})) == "? Mining Bar ?"


def test_one_round_helps_the_other():
    """Duas listas que sozinhas não dizem nada: juntas, só há um jeito de as três bombs serem o que elas trancam."""
    match = _match("WLLLLW")
    assert _bombs(match, _locks(match, {4: "Bar Reading", 5: "Reading Kitchen"})) == "? Bar Reading Kitchen ? ?"
    # a bomb do round 1 já podia voltar no 4: ela, e não a do 3, é a que está trancada no 5
    match = _match("LLLLWW")
    assert _bombs(match, _locks(match, {2: "Bar", 3: "Bar Mining", 5: "Bar Kitchen"})) == "Bar Mining Kitchen Bar ? ?"
    # uma só: ou um ou outro
    match = _match("WLLLLW")
    assert _bombs(match, _locks(match, {4: "Bar Reading"})) == "? ? ? ? ? ?"
    # a bomb lida num round (até no que ganhamos) decide os dois de antes: ela não podia estar trancada nele
    match = _match("LLWWWW")
    assert _bombs(match, _locks(match, {3: "Bar Reading"})) == "? ? ? ? ? ?"
    assert _bombs(match, _locks(match, {3: "Bar Reading"}, {1: "Reading"})) == "Reading Bar ? ? ? ?"
    match = _match("WLLWWW")
    assert _bombs(match, _locks(match, {4: "Bar Reading"}, {5: "Bar"})) == "? Bar Reading ? Bar ?"
    # a do round 3 só pode ser a Kitchen (as outras três não cabem), mas nenhuma lista a mostra trancada: não é escrita
    match = _match("LLLW")
    data = _locks(match, {3: "Bar Mining"}, {1: "Bar", 2: "Mining", 4: "Reading"})
    assert _bombs(match, data) == "Bar Mining ? Reading" and not match.rounds[2].notes


def test_the_bomb_that_was_read_never_changes():
    """O que não cabe (a leitura diz outra bomb, ou a lida já estava trancada) não muda nada naquela metade do mapa, e a outra
    metade segue."""
    match = _match("LLLLWWLW")
    seen, right = {1: "Bar"}, {2: "Bar", 3: "Bar Mining"}
    assert _bombs(match, _locks(match, {**right, 8: "Reading"}, seen)) == "Bar Mining ? ? ? ? Reading ?"
    for wrong in ({2: "Mining", 3: "Bar Mining"},                # a lista do round 2 não tem a do round 1
                  {2: "Bar", 3: "Kitchen Mining"},               # a do round 3 não tem a do 1
                  {2: "Bar", 3: "Bar"},                          # um cadeado, e perdemos dois
                  {2: "Bar", 3: "Bar Mining", 1: "Kitchen"},     # o round 1 com cadeado
                  {2: "", 3: "Bar Mining"},                      # as trancas desligadas numa lista só
                  {2: "Bar", 3: "Bar Mining", 4: "Mining Reading", 5: "Mining Bar"}):         # o Reading saiu um round antes
        got = _bombs(match, _locks(match, {**wrong, 8: "Reading"}, seen))
        assert got == "Bar ? ? ? ? ? Reading ?", wrong
        assert not any(ev.notes for ev in match.rounds[:6])
    # três cadeados: o próprio round sai deles (a que sobrou), e os de antes, não
    match = _match("LLLW")
    assert _bombs(match, _locks(match, {2: "Bar", 4: "Mining Bar Kitchen"})) == "? ? ? Reading"
    # a bomb lida num round em que ela devia estar trancada: pela lista dos outros...
    match = _match("LLLW")
    assert _bombs(match, _locks(match, {2: "Bar", 4: "Bar Mining"}, {3: "Bar"})) == "? ? Bar ?"
    # ... ou pela dele: o round que já estava em dúvida por isso continua, com a mesma observação, e a lista dele não vale
    assert _bombs(match, _locks(match, {2: "Bar", 3: "Bar Mining"}, {1: "Bar", 3: "Mining"})) == "Bar ? ? ?"
    data = _locks(match, {2: "Bar"}, {1: "Mining"})
    data["listas"]["corridas"].append([1, 120.0, 121.0, 3, 626, L.molds()[0].index("Kafe"), 65, 0, 0])      # losango no Bar
    assert _bombs(match, data) == "? ? ? ?"
    (note,) = match.rounds[0].notes
    assert note.startswith(B.UNSURE_NOTE) and "o aviso diz (Kafe) Mining" in note


def test_only_the_round_we_lost_is_written():
    """O round ganho não tranca bomb nenhuma. O de resultado "?" pode ser um ou outro: fica como está, e a lista que o tranca
    não diz a bomb de ninguém."""
    for results, locked, want in (("WL", {2: "Mining"}, "? ?"),              # ganhamos o round 1: o cadeado não cabe
                                  ("LWW", {3: "Mining"}, "Mining ? ?"),
                                  ("?LW", {3: "Mining"}, "? ? ?"),           # o Mining pode ser de um ou do outro
                                  ("?LW", {3: "Mining Bar"}, "? ? ?"),
                                  ("?LW", {2: "Bar", 3: "Mining Bar"}, "? ? ?"),
                                  ("?LLWW", {4: "Mining Bar", 5: "Bar"}, "? Mining Bar ? ?"),       # o round 1 já saiu das trancas
                                  ("?WLW", {4: "Mining"}, "? ? Mining ?"),
                                  ("?W", {2: "Mining"}, "? ?"),
                                  ("L?", {2: "Mining"}, "Mining ?")):        # o "?" do próprio round não atrapalha a lista dele
        match = _match(results)
        assert _bombs(match, _locks(match, locked)) == want, (results, locked)
    # a bomb do round "?" pode estar trancada ou não: só decide a dos seguintes se ele foi perdido
    for results, want in (("LWLLW", "Mining ? Bar Mining ?"), ("?WLLW", "Mining ? ? ? ?")):
        match = _match(results)
        assert _bombs(match, _locks(match, {5: "Bar Mining"}, {1: "Mining"})) == want, results


def test_the_lock_may_last_another_number_of_rounds():
    """A opção muda de uma partida para outra (5F 8/2 Chalet, 25/12: Bar no round 9, perdido, e de novo no 11). Com a tranca
    de 1 ou de 3 rounds, a lista não pode dar a bomb de um round para o outro: com o W/L lido a conta não fecha, e com um "?"
    entre os rounds que ela tranca não dá para saber."""
    # de 1 round: Kitchen no round 1 e Bar no 2, e no 3 só o Bar está trancado
    for results in ("LLW", "L?W", "?LW"):
        match = _match(results)
        assert _bombs(match, _locks(match, {3: "Bar"})) == "? ? ?", results
    match = _match("L?WWWL")
    assert _bombs(match, _locks(match, {3: "Bar", 4: ""})) == "? ? ? ? ? ?"
    match = _match("WLW")               # a lista diz o mesmo com qualquer uma das trancas
    assert _bombs(match, _locks(match, {3: "Bar"})) == "? Bar ?"
    # de 3: Kitchen no 1 e Bar no 2, trancados os dois no round 4, e só o Bar no 5
    for results in ("LLWWW", "LL?WW"):
        match = _match(results)
        assert _bombs(match, _locks(match, {4: "Kitchen Bar", 5: "Bar"})) == "? ? ? ? ?", results
    match = _match("LLW?W")             # a lista do 5 tranca o "?": não serve para dizer quem é quem na do 3
    assert _bombs(match, _locks(match, {3: "Kitchen Bar", 5: "Bar"})) == "? ? ? ? ?"


def test_the_list_that_may_lock_an_unknown_round_still_contradicts():
    """Ela não diz bomb nenhuma, mas se não cabe nem perdendo nem ganhando o round "?", alguma leitura daquela metade está
    errada."""
    match = _match("LWW?WW")
    assert _bombs(match, _locks(match, {2: "Bar", 5: "Kitchen"})) == "Bar ? ? ? ? ?"
    assert _bombs(match, _locks(match, {2: "Bar", 5: "Kitchen Mining"})) == "? ? ? ? ? ?"
    # nem quando a bomb do round é a única que sobra
    match = _match("LLL?W")
    data = _locks(match, {3: "Bar Mining", 5: "Kitchen"}, {1: "Bar", 2: "Mining", 4: "Reading"})
    assert _bombs(match, data) == "Bar Mining ? Reading ?"


def test_the_lists_of_the_other_half_and_of_the_extra_rounds_say_nothing():
    """O lado troca no round 7 e as trancas começam do zero; do 13 em diante não há metade."""
    match = _match("L" * 13, sides=["DEF"] * 6 + ["ATK"] * 7)
    assert _bombs(match, _locks(match, {7: "", 8: "Bar", 13: "Mining Bar"})) == "? ? ? ? ? ? Bar ? ? ? ? ? ?"
    match = _match("LLL", first=5)
    assert _bombs(match, _locks(match, {7: "Bar Mining"})) == "? ? ?"
    match = _match("LLL", first=12)
    assert _bombs(match, _locks(match, {13: "Bar", 14: "Bar Mining"})) == "? ? ?"


def test_without_any_lock_the_option_may_be_off():
    match = _match("LLLLLL")
    assert _bombs(match, _locks(match, {n: "" for n in range(1, 7)}, {1: "Bar", 3: "Bar"})) == "Bar ? Bar ? ? ?"


def test_the_screens_have_to_agree_on_the_locks():
    """Um quadro só não basta, nem uma tela só (``test_one_lock_on_one_screen_...``); telas que discordam não valem, nem a lista
    de outro mapa ou de outro round."""
    match = _match("LL")
    kafe = L.molds()[0].index("Kafe")

    def bombs(*reads) -> str:
        """``reads``: (tela, hora, quadros, mapa, trancados)."""
        data = _locks(match, {})
        data["listas"]["corridas"] = [[tile, t, t, n, 626, place, 65, -1, bits] for tile, t, n, place, bits in reads]
        return _bombs(match, data)

    bar, mining = 0b0001, 0b0010
    assert bombs((1, 300.0, 1, kafe, mining)) == "? ?"
    assert bombs((1, 300.0, 1, kafe, mining), (2, 300.0, 1, kafe, mining)) == "Mining ?"
    assert bombs((1, 300.0, 2, kafe, mining)) == "? ?"
    assert bombs((1, 300.0, 5, kafe, mining), (2, 301.0, 5, kafe, bar)) == "? ?"
    assert bombs((1, 300.0, 5, kafe, mining), (2, 301.0, 2, kafe, 0)) == "? ?"
    assert bombs((1, 300.0, 5, kafe, mining), (2, 301.0, 2, kafe, mining | bar)) == "? ?"
    assert bombs((1, 300.0, 20, kafe, mining), (3, 300.0, 20, kafe, mining), (2, 301.0, 1, kafe, 0)) == "Mining ?"
    assert bombs(*((tile, 300.0, 5, kafe + 1, mining) for tile in (1, 2))) == "? ?"
    # o fim do round 1 não é a lista do 2, e a do 1 com cadeado não cabe
    assert bombs(*((tile, 190.0, 5, kafe, mining) for tile in (1, 2))) == "? ?"


def test_one_lock_on_one_screen_does_not_say_that_the_match_locks_the_bombs():
    """Com a opção de trancar desligada, um cadeado mal lido numa tela só, na única lista depois de um round perdido, não era
    desmentido por nenhuma outra: o round 5 saía Kitchen, e a bomb era outra."""
    match = _match("WWWWLW")
    lists = {**{n: "" for n in range(1, 6)}, 6: "Kitchen"}
    assert _bombs(match, _locks(match, lists, tiles=(1,))) == "? ? ? ? ? ?" and not match.rounds[4].notes
    assert _bombs(match, _locks(match, lists)) == "? ? ? ? Kitchen ?"                # (em duas telas é cadeado mesmo)
    # na live de tela única, o cadeado na lista de dois rounds confirma
    match = _match("LWW")
    for locked, want in (({2: "Bar"}, "? ? ?"), ({3: "Bar"}, "? ? ?"), ({2: "Bar", 3: "Bar"}, "Bar ? ?")):
        assert _bombs(match, _locks(match, locked, tiles=(1,))) == want, locked


def test_the_screen_that_changes_size_is_still_one_screen():
    """Na grade ela ganha outro número: as duas, uma depois da outra, são o mesmo jogador, e não confirmam o cadeado."""
    match = _match("LWW")
    data, kafe = _locks(match, {}), L.molds()[0].index("Kafe")
    for start, want in ((302.0, "? ? ?"), (301.0, "Bar ? ?")):
        data["listas"]["corridas"] = [[1, 300.0, 301.0, 3, 626, kafe, 65, -1, 1], [2, start, 303.0, 3, 700, kafe, 65, -1, 1]]
        assert _bombs(match, data) == want


def test_the_locks_of_a_new_room_are_not_those_of_the_old_one():
    """Na sala recriada, os cadeados são os dos rounds jogados (ou refeitos às pressas) nela: a lista só fala dos rounds da
    mesma sala. Dois rounds depois do remake ela já vale de novo."""
    def bombs(change, locked=None) -> str:
        match = _match("LLLLL")
        change(match)
        return _bombs(match, _locks(match, locked or {2: "Bar", 3: "Bar Mining", 4: "Reading Mining", 5: "Reading Bar"}))

    assert bombs(lambda match: None) == "Bar Mining Reading Bar ?"
    # no jogo novo, o round 3 tranca as bombs dos rounds refeitos nele: não são as dos rounds 1 e 2
    remade = {2: "Bar", 3: "Kitchen Reading", 4: "Kitchen Reading", 5: "Mining Reading"}

    def lobby(match):
        match.lobbies = [100.0, 450.0, 1200.0]

    def redone(match):
        match.discarded = [RoundEvent(430.0, 433.0, 1, "L", "banner", 0.95)]

    def note(match):
        match.rounds[2].notes.append("REMAKE: a partida foi recriada aqui")

    for change in (lobby, redone, note):
        # a do round 2 é da sala velha (o round 1); a do 5, dos rounds 3 e 4 da nova; as do 3 e do 4 misturam as duas
        assert bombs(change, remade) == "Bar ? ? ? ?", change
    # o mapa teve remake e nada diz onde
    def somewhere(match):
        match.remake = True

    assert bombs(somewhere) == "? ? ? ? ?"

    def known(match):
        match.remake, match.lobbies = True, [450.0]

    assert bombs(known, remade) == "Bar ? ? ? ?"
    # o round 4 lido depois do remake: a lista do 5 dá o 3
    match = _match("LLLLL")
    lobby(match)
    assert _bombs(match, _locks(match, remade, {4: "Mining"})) == "Bar ? Reading Mining ?"


def test_the_redone_round_in_the_place_of_one_without_banner_is_out_of_order():
    """O round 8 ficou sem banner na sala velha, e no lugar dele entrou o refeito na sala nova, que vem no vídeo depois do 9 e
    do 10 (``rounds._merge_half_remake``): a lista do 10, da sala velha, não tranca a bomb desse 8."""
    def redone():
        match = _match("LLLLL", first=7)
        for ev, t in zip(match.rounds, (1400.0, 3000.0, 1800.0, 2000.0, 3300.0)):
            ev.t_start, ev.t_end = t, t + 3
        match.lobbies, match.remake, match.intro_times = [2300.0], True, {11: 3100.0}
        match.discarded = [RoundEvent(2700.0, 2703.0, 7, "L", "banner", 0.95)]
        return match

    match = redone()
    assert _bombs(match, _locks(match, {10: "Mining Bar"}, {8: "Mining"})) == "? Mining ? ? ?"
    assert [n for n in range(7, 12) if B._same_room(match, max(7, n - 2), n)] == [7]
    # em ordem, sem remake, a mesma lista diz a do 9
    match = _match("LLLLL", first=7)
    assert _bombs(match, _locks(match, {10: "Mining Bar"}, {8: "Mining"})) == "? Mining Bar ? ?"


def test_the_round_without_its_banner_and_the_one_before_the_recording():
    """O round sem banner no meio do mapa (perdido, pelo placar) também sai do cadeado. O de antes da gravação fica vazio."""
    match = _match("LLLW")
    match.rounds[1].placeholder, match.intro_times = True, {3: 450.0}
    assert _bombs(match, _locks(match, {4: "Mining Bar"}, {3: "Bar"})) == "? Mining Bar ?"
    match = _match("LLW")
    match.rounds[0].placeholder = match.rounds[0].before_recording = True
    assert _bombs(match, _locks(match, {2: "Mining", 3: "Mining Bar"})) == "- Bar ?"
    assert not match.rounds[0].notes
    # um round que nem está na lista do mapa: não se sabe se foi perdido, como o de resultado "?"
    match = _match("LLW")
    del match.rounds[0]
    assert _bombs(match, _locks(match, {3: "Mining Bar"})) == "? ?"
    assert _bombs(match, _locks(match, {3: "Mining"})) == "? ?"


def test_the_side_of_the_half_has_to_be_the_attack():
    """Um placar com o nosso ataque basta (a lista é só do ataque); com um lado de defesa na metade, ou sem nenhum lido, nada."""
    for sides, want in ((["ATK", "ATK"], "Mining ?"), ([None, "ATK"], "Mining ?"), (["ATK", None], "Mining ?"),
                        ([None, None], "? ?"), (["DEF", "ATK"], "? ?"), (["ATK", "DEF"], "? ?")):
        match = _match("LL", sides=sides)
        assert _bombs(match, _locks(match, {2: "Mining"})) == want, sides
        for ev in match.rounds:
            ev.side_weak = True
        assert _bombs(match, _locks(match, {2: "Mining"})) == want, sides


def test_the_map_without_a_name_has_no_locks():
    match = _match("LL")
    data = _locks(match, {2: "Mining"})
    match.name = None
    assert _bombs(match, data) == "? ?"


def test_the_second_look_still_searches_the_round_that_came_from_a_lock():
    """A tela vem primeiro: o trecho da mensagem do feed é lido de novo como antes, e a bomb do aviso achada ali fica."""
    match, told = _match("LL"), [[150.0, 150.5]]
    data = _locks(match, {2: "Mining"})
    B.decide([match], data, told)
    assert match.rounds[0].bomb == "(Kafe) Mining" and B.close_spans([match], data, told) == [(149.0, 151.5)]
    for bomb in ("Mining", "Bar"):
        close = [_run("A", tile, 150.0, 151.0, f"(Kafe) {bomb}", n=20) for tile in (1, 2)]
        B.decide([match], dict(data, perto={"trechos": [[149.0, 151.5]], "corridas": close}), told)
        assert match.rounds[0].bomb == f"(Kafe) {bomb}" and not match.rounds[0].notes


def test_the_original_round_and_the_redone_one_are_in_different_rooms():
    """O round 2 refeito no remake: a bomb dele passa a ser a do refeito, e a lista do 3, da sala nova, não fala do original."""
    match = _match("LLLW")
    again = RoundEvent(500.0, 503.0, 1, "L", "banner", 0.95)
    again.redone, match.discarded = 2, [again]
    match.rounds[1].kills = RoundKills(redone=500.0)
    data = _locks(match, {2: "Bar", 3: "Mining Kitchen"})
    B.decide([match], data)
    B.decide_redone([match], data)
    assert [ev.bomb for ev in match.rounds] == ["(Kafe) Bar", "?", "?", "?"]
