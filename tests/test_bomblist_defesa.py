"""A lista das bombs na tela de escolha da defesa (``bomblist.read_votes``) e o que os cadeados dela dizem (``bombsite``): "a
regra do cadeado vale pra gente também na defesa" (o analista, 25/12, FearX 3/11 Club round 11)."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest

import test_bomblist as attack
from r6rounds import bomblist as L
from r6rounds import bombsite as B
from r6rounds.report import needs_review
from test_bombsite import _run

DATA = Path(__file__).parent / "data" / "lista_defesa_telas.npz"
# O canto esquerdo de telas de verdade (JPEG), todas de lives de treino, com os trancados na ordem da lista ("1" = cadeado).
# "club_print" são duas telas do print do analista (FearX 3/11 Club round 12: só o CCTV com o cadeado, com o risco amarelo
# dele em volta). As outras têm o que muda de uma tela para a outra: a menor (486 px) e a tela cheia, a imagem esticada, a
# linha do mouse (vermelha, 3 px para a esquerda, com voto e sem), a votada sem o mouse (cinza, de letra escura), a ordem do
# Border, e o risco da aba com um resto de linha vermelha embaixo. As sem mapa: a aba READY e a lista do ataque cortada.


def _cases() -> list[tuple[str, str, str]]:
    with np.load(DATA) as z:
        return [tuple(c.split("|")) for c in z["casos"]]


def _tile(name: str) -> np.ndarray:
    with np.load(DATA) as z:
        h, w, y0, x0 = (int(v) for v in z[name + "_geo"])
        part = cv2.imdecode(z[name], cv2.IMREAD_COLOR)
    tile = np.zeros((h, w, 3), np.uint8)
    tile[y0:y0 + part.shape[0], x0:x0 + part.shape[1]] = part
    return tile


CASES = _cases()
LISTS = [c for c in CASES if c[1]]


def _bits(locks: str) -> int:
    return sum(1 << i for i, c in enumerate(locks) if c == "1")


# ------------------------------------------------------------------ a leitura


@pytest.mark.parametrize("name, map_name, locks", CASES, ids=[c[0] for c in CASES])
def test_reads_the_defense_list_on_real_screens(name, map_name, locks):
    tile = _tile(name)
    got = L.read_votes(tile)
    assert L.read(tile) is None                 # (nunca é a do ataque)
    if not map_name:
        assert got is None
        return
    place, note, locked = got
    assert (L.molds()[0][place], locked) == (map_name, _bits(locks)) and note > L.VOTES_FLOOR + 0.05


def test_the_attack_screens_are_not_the_defense_list():
    """As telas da lista do ataque não são lidas aqui; as duas da defesa que já estavam lá, sim."""
    found = {name: L.read_votes(attack._tile(name)) for name, *_ in attack.CASES}
    read = {name: (L.molds()[0][got[0]], got[2]) for name, got in found.items() if got is not None}
    assert read == {"defesa_kafe": ("Kafe", 0b0001), "defesa_lair": ("Lair", 0b1010)}


def _ring_and_lock(monkeypatch) -> list[tuple[int, int, bool]]:
    """Guarda (x, y, votada?) de cada par que ``read_votes`` olhar."""
    seen, real = [], L._padlock
    monkeypatch.setattr(L, "_padlock", lambda crop, x, y, dark: seen.append((x, y, dark)) or real(crop, x, y, dark))
    return seen


def test_the_lock_is_the_icon_and_the_doubt_reads_nothing(monkeypatch):
    """Trocando só o ícone de uma linha, muda só o cadeado dela. Sem ícone, ou com um cadeado na linha vermelha do mouse (que
    nunca foi visto), a lista inteira não é lida: um cadeado a menos diria a bomb errada."""
    crops, real = [], L._block
    monkeypatch.setattr(L, "_block", lambda *a: crops.append(real(*a)) or crops[-1])
    spots = _ring_and_lock(monkeypatch)
    assert L.read_votes(_tile("labs"))[2] == 0b0100
    crop = next(c for c in crops if [L._padlock(c, *s) for s in spots[:4]] == [False, False, True, False])
    spots = spots[:4]
    (x0, x1), (y0, y1) = L.VOTES_ICON

    def icon(n: int) -> tuple[slice, slice]:
        x, y, _ = spots[n]
        return slice(y + y0, y + y1), slice(x + x0, x + x1)

    def after(n: int, new: np.ndarray) -> bool | None:
        changed = crop.copy()
        changed[icon(n)] = new
        return L._padlock(changed, *spots[n])

    ring, lock, hovered = (crop[icon(n)] for n in (0, 2, 3))
    assert after(0, lock) is True and after(2, ring) is False
    assert after(0, np.full_like(ring, int(np.median(ring)))) is None
    red = np.maximum(lock, np.median(hovered.reshape(-1, 3), axis=0).astype(np.uint8))
    assert after(3, hovered) is False and after(3, red) is None


def test_the_floors_are_far_from_both_sides(monkeypatch):
    """Um pouco mais ou menos de exigência não muda nenhuma leitura."""
    want = {name: _bits(locks) for name, _, locks in LISTS}
    for limit, slack in (("VOTES_FLOOR", 0.04), ("VOTES_HEAD_FLOOR", 0.05), ("RING_CLEAR", 0.1),
                         ("LOCK_CLEAR", 0.05), ("EDGE", 0.03), ("ICON_LIGHT", 20)):
        for sign in (-1, 1):
            with monkeypatch.context() as patch:
                patch.setattr(L, limit, getattr(L, limit) + sign * slack)
                got = {name: L.read_votes(_tile(name)) for name, *_ in CASES}
                assert {name: found[2] for name, found in got.items() if found} == want, (limit, sign)


def test_the_size_of_the_hud_is_remembered_but_not_trusted():
    huds: dict[int, tuple[float, float]] = {}
    first = L.read_votes(_tile("labs"), huds, 2)
    assert list(huds) == [2] and L.read_votes(_tile("labs"), huds, 2)[::2] == first[::2]
    huds[2] = (1.0, 0.8)                               # (outro jogador entrou naquela tela)
    assert L.read_votes(_tile("lair_dois"), huds, 2)[::2] == L.read_votes(_tile("lair_dois"))[::2]


# ------------------------------------------------------------------ na passada e na decisão


def test_the_pass_keeps_the_defense_list_apart():
    """O print do analista, ponta a ponta: 3 quadros de duas telas no round 12, e o round 11, que ganhamos, sai do cadeado."""
    match = attack._match("LLWLWW", sides="DEF", name="Clubhouse", first=7)
    start = match.rounds[-1].t_start
    watcher = B.BombWatcher()
    for i in range(3):
        for tile, name in enumerate(("club_print", "club_print2")):
            watcher.look(start - 90 + i / 2, _tile(name), tile)
    data = watcher.to_dict()
    assert not watcher.errors and not data["corridas"] and not data["listas"]["corridas"]
    assert [(r[0], r[3], r[5], *r[7:]) for r in data["listas"]["defesa"]] == [(n, 3, L.molds()[0].index("Clubhouse"), -1, 0b0010)
                                                                             for n in (0, 1)]
    assert attack._bombs(match, dict(data, nomes=attack.NAMES)) == "? ? ? ? CCTV ?"
    (note,) = match.rounds[4].notes
    assert note == f"{B.LOCK_NOTE}: não apareceu neste round, que ganhamos, e está trancada na lista da defesa do round 12"
    assert not needs_review(match.rounds[4]) and "6 com a da defesa" in B.summary([match], watcher)
    # a segunda olhada, que só procura o aviso, não mexe na lista
    close = B.BombWatcher((B.CENTER,))
    close.look(150.0, _tile("club_print"), 0)
    assert "listas" not in close.to_dict() and not close.votes


def test_the_attack_list_comes_first_and_the_strip_closes_both(monkeypatch):
    monkeypatch.setattr(L, "read_votes", lambda *a: pytest.fail("procurou a lista da defesa"))
    watcher = B.BombWatcher()
    watcher.look(10.0, attack._tile("lair_print"), 0)
    assert len(watcher.lists) == 1 and not watcher.votes
    attack.test_the_screen_with_the_defense_strip_is_not_searched(monkeypatch)


# --- a dedução: a defesa é o espelho do ataque

_match, _locks = attack._match, attack._locks


def _defense_match(results: str, sides="ATK", name="Kafe", first=1):
    """O mapa do teste do ataque visto do outro lado: quem perdia ganha."""
    other = {"ATK": "DEF", "DEF": "ATK", None: None}
    sides = other[sides] if isinstance(sides, str) or sides is None else [other[s] for s in sides]
    return _match(results.translate(str.maketrans("WL", "LW")), sides, name, first)


def _defense_locks(match, locked: dict[int, str], seen: dict[int, str] | None = None, frames=3, tiles=(1, 2)) -> dict:
    """Os cadeados na lista da defesa, e a bomb de cada round de ``seen`` na faixa embaixo dos cards em duas telas."""
    data = _locks(match, locked, frames=frames, tiles=tiles)
    times, short = {ev.round_no: ev.t_start for ev in match.rounds}, B.SITES[match.name][0]
    data["corridas"] = [_run("D", tile, times[n] - 60, times[n] - 56, f"({short}) {bomb}") for n, bomb in (seen or {}).items()
                        for tile in (1, 2)]
    data["listas"] = {"mapas": data["listas"]["mapas"], "corridas": [], "defesa": data["listas"]["corridas"]}
    return data


@pytest.mark.parametrize("check", [attack.test_the_lock_lasts_two_rounds, attack.test_one_round_helps_the_other,
                                   attack.test_only_the_round_we_lost_is_written,
                                   attack.test_the_lock_may_last_another_number_of_rounds,
                                   attack.test_the_list_that_may_lock_an_unknown_round_still_contradicts,
                                   attack.test_the_lists_of_the_other_half_and_of_the_extra_rounds_say_nothing,
                                   attack.test_without_any_lock_the_option_may_be_off,
                                   attack.test_one_lock_on_one_screen_does_not_say_that_the_match_locks_the_bombs,
                                   attack.test_the_locks_of_a_new_room_are_not_those_of_the_old_one,
                                   attack.test_the_redone_round_in_the_place_of_one_without_banner_is_out_of_order,
                                   attack.test_the_round_without_its_banner_and_the_one_before_the_recording,
                                   attack.test_the_side_of_the_half_has_to_be_the_attack,
                                   attack.test_the_map_without_a_name_has_no_locks], ids=lambda f: f.__name__[5:])
def test_the_defense_is_the_mirror_of_the_attack(check, monkeypatch):
    """Tudo o que vale para o round perdido no ataque vale para o ganho na defesa, com a lista dela."""
    monkeypatch.setattr(attack, "_match", _defense_match)
    monkeypatch.setattr(attack, "_locks", _defense_locks)
    check()


def test_the_case_of_the_analyst():
    """FearX 3/11 Club: "não teve nome na tela" no round 11, que ganhamos, e no 12 o CCTV estava com o cadeado. O CCTV do round
    8, perdido, não tranca nada, e o Gym do 9 já saiu das trancas."""
    match = attack._match("LLWLWW", sides="DEF", name="Clubhouse", first=7)
    seen = {7: "Church", 8: "CCTV", 9: "Gym", 10: "Church", 12: "Gym"}
    assert attack._bombs(match, _defense_locks(match, {12: "CCTV"}, seen)) == "Church CCTV Gym Church CCTV Gym"
    assert [bool(ev.notes) for ev in match.rounds] == [False] * 4 + [True, False]
    # sem a lista (a leitura de uma versão antiga), fica como estava
    assert attack._bombs(match, _defense_locks(match, {}, seen)) == "Church CCTV Gym Church ? Gym"
    data = _defense_locks(match, {12: "CCTV"}, seen)
    del data["listas"]["defesa"]
    assert attack._bombs(match, data) == "Church CCTV Gym Church ? Gym" and not any(ev.notes for ev in match.rounds)


def test_the_round_lost_on_defense_is_not_written_and_what_was_read_stays():
    match = attack._match("LWWW", sides="DEF")
    assert attack._bombs(match, _defense_locks(match, {2: "Mining"})) == "? ? ? ?"         # perdemos o round 1: não cabe
    # a lista não muda a bomb lida: a que contradiz os cadeados derruba a metade inteira, e as duas ficam como estavam
    match = attack._match("WWWL", sides="DEF")
    right = {2: "Bar", 3: "Bar Mining"}
    assert attack._bombs(match, _defense_locks(match, right)) == "Bar Mining ? ?"
    assert attack._bombs(match, _defense_locks(match, right, {1: "Reading"})) == "Reading ? ? ?"
    assert attack._bombs(match, _defense_locks(match, right, {3: "Bar"})) == "? ? Bar ?"             # trancada no próprio round
    assert not any(ev.notes for ev in match.rounds)


def test_each_side_has_its_own_list():
    """A lista do ataque não diz nada de um round de defesa, nem a da defesa de um de ataque; as duas juntas, cada uma na sua
    metade."""
    match = attack._match("WLLL", sides="DEF")
    assert attack._bombs(match, attack._locks(match, {2: "Mining"})) == "? ? ? ?"
    match = attack._match("LLLL", sides="ATK")
    assert attack._bombs(match, _defense_locks(match, {2: "Mining"})) == "? ? ? ?"
    match = attack._match("WLLLLLLW", sides=["DEF"] * 6 + ["ATK"] * 2)
    data = _defense_locks(match, {2: "Mining"})
    data["listas"]["corridas"] = attack._locks(match, {8: "Bar"})["listas"]["corridas"]
    assert attack._bombs(match, data) == "Mining ? ? ? ? ? Bar ?"
    assert [n.split("lista ")[1] for ev in match.rounds for n in ev.notes] == ["da defesa do round 2", "do ataque do round 8"]


def test_the_defense_list_never_touches_the_bomb_of_its_own_round():
    """Ela só diz a bomb dos rounds de antes: na do próprio round, a faixa embaixo dos cards manda sozinha, e três cadeados
    não deixam "sobrar" uma."""
    match = attack._match("WWL", sides="DEF")
    data = _defense_locks(match, {3: "Mining Bar Kitchen"})
    assert attack._bombs(match, data) == "? ? ?"
    data = _defense_locks(match, {3: "Mining"}, {3: "Mining"})
    assert attack._bombs(match, data) == "? ? Mining" and not match.rounds[2].notes
