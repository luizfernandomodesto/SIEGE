"""Os nicks do outro time pela tela do lobby (``lobbynomes``), com telas reais: WC 7/1 e FaZe de maio (grades de 4) e
SSG 8/30 (tela maximizada)."""

import json
import os
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from r6rounds import lobbynomes as L
from r6rounds import readings
from r6rounds.banner import BannerReader

DATA = os.path.join(os.path.dirname(__file__), "data")
WC = ["Bae94.WC", "kanzen.WC", "Adrian.WC", "Spiker.WC", "bbySharKK.WC"]
SSG = ["Aiden.SSG", "Rival.SSG", "Dream.SSG", "Gity.SSG", "Raid.SSG"]
FAZE = ["cyber.FaZe", "soulz1.FaZe", "Handyy.FaZe", "kds.FaZe", "vitaking.FaZe"]
OURS = ["Atom.100T", "SpiriTz.100T", "Hotancold.100T", "Kason.100T", "GMZ.100T"]


def _load(name):
    return cv2.imread(os.path.join(DATA, name))


@pytest.fixture(scope="module")
def reader():
    return BannerReader()


@pytest.fixture(scope="module")
def wc(reader):
    """As duas telas da WC 7/1 no mesmo segundo."""
    return [L.read(reader, _load(f"lobby/wc_7_1_tela{i}.jpg"), 116.0, i) for i in (0, 3)]


# ---------------------------------------------------------------- telas reais

def test_real_grid_gives_the_five_nicks_with_the_tag(wc):
    found = L.decide(wc)
    assert found.names == WC and all(found.sure) and found.complete
    assert not found.others and found.t == 116.0


def test_one_grid_screen_alone_does_not_confirm(wc):
    """Uma tela da grade sozinha lê os cinco, mas só duas telas iguais confirmam a grafia."""
    found = L.decide(wc[:1])
    assert found.names == WC and not any(found.sure) and not found.complete


def test_real_maximized_screen(reader):
    screen = L.read(reader, _load("lobby/ssg_8_30.jpg"), 14.0, 0)
    assert screen.enemy == "right"
    found = L.decide([screen, L.Screen(4.0, 0, screen.w, "right", screen.rows)])
    assert found.names == SSG and found.complete
    assert {k for (side, k) in screen.rows if side == "left"} == {0, 1, 2, 3, 4}


def test_real_grid_with_the_enemy_on_the_left(reader):
    """FaZe de maio: o inimigo na coluna da esquerda, uma linha vermelha (o mouse em cima) e dois dos nossos com outra sigla."""
    screens = [L.read(reader, _load(f"lobby/faze_maio_tela{i}.jpg"), 765.0, i) for i in (0, 2)]
    assert [s.enemy for s in screens] == ["left", "left"]
    assert [screens[0].name(("right", k)) for k in range(5)] == ["Atom.100T", "GMZ.100T", "SpiriTz.100T", "Hotancold.M80", "Kason.SSG"]
    found = L.decide(screens)
    assert found.names == FAZE and not found.others


def test_small_screen_never_confirms(reader):
    """O print de 434 px: o OCR troca letras do mesmo jeito em toda imagem, então repetir não prova nada."""
    img = _load("lobby_custom_game.png")
    screens = [s for s in (L.read(reader, img, t, i) for t, i in ((1.0, 0), (1.0, 1), (5.0, 0))) if s is not None]
    found = L.decide(screens)
    assert not any(found.sure) and not found.complete


def test_looks_like_separates_the_lobby_from_the_game():
    for name in ("lobby/wc_7_1_tela0.jpg", "lobby/wc_7_1_tela3.jpg", "lobby/ssg_8_30.jpg", "lobby/faze_maio_tela0.jpg", "lobby_custom_game.png"):
        assert L.looks_like(_load(name)) >= L.LOOK_MIN
    for name in ("scoreboard_pov0.jpg", "arial_7_10_49m15_antes.jpg", "c9_6_29_bank_round11_tela_1080p.png", "tab_lair_0-3.png",
                 "m80_10_12_tab_na_fase_de_bans_3-3.jpg", "revelacao_round10_clubhouse.png"):
        assert L.looks_like(_load(name)) < L.LOOK_MIN


def test_other_screens_are_not_read(reader):
    assert L.read(reader, _load("scoreboard_pov0.jpg")) is None
    assert L.read(reader, _load("tab_lair_0-3.png")) is None
    assert L.read(reader, np.zeros((60, 100, 3), np.uint8)) is None


# ---------------------------------------------------------------- quem é do outro time

def _screen(left, right, *, t=100.0, tile=0, w=806, enemy="right"):
    rows = {("left", k): [(n, 0.95), (n, 0.9)] for k, n in enumerate(left) if n}
    rows.update({("right", k): [(n, 0.95), (n, 0.9)] for k, n in enumerate(right) if n})
    return L.Screen(t, tile, w, enemy, rows)


@pytest.mark.parametrize("nick, mine", [
    ("Atom.100T", True), ("SpiTz.10T", True), ("Kason100T", True), ("Hotancokd.100T", True), ("Kason.SSG", True),
    ("Hotancold.M80", True), ("GMZ", True), ("YOU", True), ("Aiden.SSG", False), ("Raid.SSG", False), ("Mason.WC", False),
    ("Ashn.M80", False), ("Adrian.WC", False), ("Atomic.WC", False),
])
def test_ours(nick, mine):
    assert L.ours(nick) is mine


def test_our_player_under_enemy_team_is_never_an_enemy():
    """O lobby enchendo: o GMZ debaixo de ENEMY TEAM e um deles do nosso lado."""
    filling = [_screen(["Atom.100T", "Bae94.WC"], ["GMZ.100T", "kanzen.WC"], tile=i) for i in (0, 1)]
    found = L.decide(filling)
    assert sorted(found.names) == ["Bae94.WC", "kanzen.WC"] and not found.complete


def test_the_full_lobby_decides():
    """Quem saiu antes do fim não é um dos cinco; as colunas podem estar trocadas."""
    early = [_screen(["Bae94.WC", "Outro.WC"], OURS, t=60.0, tile=i, enemy="left") for i in (0, 1)]
    full = [_screen(WC, OURS, t=100.0, tile=i, enemy="left") for i in (0, 1)]
    found = L.decide(early + full)
    assert found.names == WC and found.complete and found.others == ["Outro.WC"]
    assert found.candidates() == WC + ["Outro.WC"]


def test_our_substitute_on_our_side_is_not_an_enemy():
    mine = ["Atom.100T", "SpiriTz.100T", "Hotancold.100T", "Kason.100T", "NovoNick"]
    found = L.decide([_screen(mine, WC, tile=i) for i in (0, 1)])
    assert found.names == WC and found.complete


def test_letters_are_voted_between_screens():
    texts = ["Forrest.5F", "Fomest.5F", "Forrest.5F", "Forrest.SF"]
    screens = [_screen(OURS, [t, "Rival.5F", "Znef.5F", "Mamba.5F", "JJBlaztful.5F"], tile=i) for i, t in enumerate(texts)]
    found = L.decide(screens)
    assert found.names == ["Forrest.5F", "Rival.5F", "Znef.5F", "Mamba.5F", "JJBlaztful.5F"]


def test_the_double_letter_the_ocr_ate_comes_back():
    """"Handyy" lido "Handy" na maioria das vezes (FaZe de maio): o OCR junta a letra dobrada, mas não inventa uma."""
    texts = ["Handyy.FaZe", "Handy.FaZe", "Handy.Faze", "Handyy.FaZe", "Handy.FaZe"]
    found = L.decide([_screen(OURS, FAZE[:2] + [t] + FAZE[3:], tile=i) for i, t in enumerate(texts)])
    assert found.names == FAZE and found.complete
    screens = [_screen(OURS, FAZE[:2] + ["Handy.FaZe"] + FAZE[3:], tile=i) for i in range(3)]
    screens[0].rows["right", 2].append(("Handyy.FaZe", 0.9))
    assert L.decide(screens).names[2] == "Handy.FaZe"       # uma leitura só com a dobrada é pouco


def test_the_same_screen_twice_confirms_only_when_wide():
    """Na grade de 5 (626 px) o mesmo erro se repete de um quadro para o outro: só outra tela confirma."""
    def found(w, tiles):
        return L.decide([_screen(OURS, SSG, tile=i, t=100.0 + n, w=w) for n, i in enumerate(tiles)])
    assert not found(626, [0, 0]).complete and found(626, [0, 1]).complete and found(806, [0, 0]).complete
    assert not found(560, [0, 1]).complete


def test_the_dot_the_ocr_missed_comes_back():
    """Nas telas pequenas o OCR quase nunca vê o ponto: a sigla é a do time, e uma leitura com ela inteira basta."""
    small = ["cyber.FaZe", "soulz1FaZe", "HandyyFaZe", "kdsFazo", "vitakingFae"]
    assert L.decide([_screen(OURS, small, tile=i) for i in (0, 1)]).names == FAZE
    assert L.decide([_screen(["Atom.100T", "GMZ.100T", "SpiriTz.100T", "HotancoldM80", "KasonSSG"], FAZE)]).names == FAZE
    no_tag = ["Tyrant", "JoyStiCK", "Trevmak", "iconic", "Mili"]
    assert L.decide([_screen(OURS, no_tag, tile=i) for i in (0, 1)]).names == no_tag


def test_a_thin_letter_next_to_the_missed_dot_does_not_confirm():
    """"Mili.oL" numa grade de 5 real (Outlast, telas de 625 px): o OCR junta o fim do nick com o ponto. O nome sai em dúvida."""
    reads = [["MICOL", "MIOL", "MINOL", "MnOL"], ["MLOL", "MLoL", "MLoL", "MLOL"], ["MiLoL", "MILoL", "MILoL", "MILoL"]]
    team = ["Trevmak.oL", "iconic.oL", "Tyrant.oL", "Surf.oL"]
    screens = [_screen(OURS, [None] + team, tile=i, w=625) for i in range(3)]
    for screen, texts in zip(screens, reads):
        screen.rows["right", 0] = [(t, 0.8) for t in texts]
    found = L.decide(screens)
    assert found.names[1:] == team and found.sure == [False, True, True, True, True] and not found.complete
    found = L.decide([_screen(OURS, ["MiLoL"] + team, tile=i, w=625) for i in range(3)])      # o mesmo erro nas três telas
    assert not found.sure[0] and not found.complete
    assert L.decide([_screen(OURS, ["Mili.oL"] + team, tile=i, w=625) for i in range(3)]).complete


def test_the_tag_is_written_the_same_for_the_team():
    names = ["Bae94.WC", "kanzen.wc", "Adrian.WC", "Spiker.WC", "bbySharKK.WC"]
    assert L.decide([_screen(OURS, names, tile=i) for i in (0, 1)]).names == WC
    lent = ["Bae94.WC", "Kyno.DZ", "Adrian.WC", "Spiker.WC", "bbySharKK.WC"]          # emprestado: fica com a dele
    assert L.decide([_screen(OURS, lent, tile=i) for i in (0, 1)]).names == lent


def test_one_player_is_written_the_same_in_every_map():
    first = L.decide([_screen(OURS, ["RivaI.WC"] + WC[1:], tile=0, w=1900)])
    second = L.decide([_screen(OURS, ["Rival.WC"] + WC[1:], tile=i) for i in (0, 1, 2)])
    found = L.unify({2: first, 3: second})
    assert found[2].names == found[3].names == ["Rival.WC"] + WC[1:]


def test_similar_nicks_on_the_same_screen_are_two_players():
    names = ["Rival.SSG", "Rivas.SSG", "Dream.SSG", "Gity.SSG", "Raid.SSG"]
    assert L.decide([_screen(OURS, names, tile=i) for i in (0, 1)]).names == names


def test_readings_round_trip(wc):
    search = L.LobbyNames("x", None, max_height=1080, make_tracker=None)
    search.maps = {2: L.decide(wc)}
    data = json.loads(json.dumps(search.to_dict()))
    again = L.from_readings(data)
    assert again[2].names == WC and again[2].complete
    assert data["mapas"][0]["nomes"] == WC and data["mapas"][0]["completo"]
    # o 1º mapa quase nunca tem lobby no vídeo: valem os nomes do lobby mais perto, sem a garantia dos cinco
    assert L.roster(again, 2) == (WC, True)
    assert L.roster(again, 1) == (WC, False)
    assert L.roster({}, 1) == ([], False)
    assert L.from_readings(None) == {}


# ---------------------------------------------------------------- a busca no vídeo

def _maps(*spans):
    ev = lambda a, b: SimpleNamespace(placeholder=False, t_start=a, t_end=b)      # noqa: E731
    return [SimpleNamespace(number=i + 1, rounds=[ev(a, a + 3), ev(b, b + 3)]) for i, (a, b) in enumerate(spans)]


def _video(shows):
    """``iter_frames`` de mentira: (começo, fim, imagem de cada tela) por trecho; fora deles, tela preta."""
    calls = []

    def frames(path, fps, *, start, end, max_height, keyframes_only):
        calls.append((start, end))
        t = np.ceil(start * fps) / fps
        while t < end:
            tiles = next((im for a, b, im in shows if a <= t < b), None)
            frame = np.zeros((450, 1612, 3), np.uint8)
            for i, im in enumerate(tiles or ()):
                frame[:im.shape[0], 806 * i:806 * i + 806] = im
            yield float(t), frame
            t += 1 / fps
    return frames, calls


class _Tracker:
    def update(self, frame):
        def crop(i):
            return lambda f: f[:442, 806 * i:806 * i + 806]
        return [SimpleNamespace(w=806, h=442, id=i, crop=crop(i)) for i in (0, 1)]


def _search(reader, shows):
    frames, calls = _video(shows)
    return L.LobbyNames("x.mp4", reader, max_height=1080, make_tracker=lambda frame: _Tracker(), frames=frames,
                        interval=lambda *a: 2.0, log=lambda *a: None), calls


def test_search_goes_back_from_the_map_and_stops_when_the_five_are_confirmed(reader):
    lobby = [_load(f"lobby/wc_7_1_tela{i}.jpg")[:442] for i in (0, 3)]
    search, calls = _search(reader, [(900.0, 1500.0, lobby)])
    found = search.run(_maps((700.0, 800.0), (1700.0, 2500.0)))
    assert found[2].names == WC and found[2].complete
    assert found[1].names == []                                       # o vídeo começou com o 1º mapa andando
    assert search.reads <= 4 and not search.error                     # duas telas, uma imagem cada: a tela parada não é relida
    assert min(a for a, _ in calls if a > 800) > 1400                 # parou no pedaço do fim do lobby
    shots = search.shot_arrays()
    assert set(shots["mapa"].tolist()) == {2} and len(shots["tamanho"]) == L.SHOTS and len(shots["jpg"]) < 200_000


def test_windows():
    maps = _maps((700.0, 800.0), (1700.0, 2500.0), (9000.0, 9500.0))
    assert L.windows(maps) == [(1, 100.0, 580.0), (2, 1100.0, 1580.0), (3, 8400.0, 8880.0)]
    maps[1].rounds[0].placeholder = True              # o banner do 1º round não foi lido: volta mais
    assert L.windows(maps)[1][1] == max(800.0 + 3 + L.AFTER_PREVIOUS_S, 2500.0 - L.BACK_S - L.ROUND_S)
    assert L.windows(maps[:1], start=650.0) == []


def test_an_error_is_only_a_note(reader):
    def broken(*args, **kwargs):
        raise RuntimeError("vídeo cortado")
        yield

    search = L.LobbyNames("x.mp4", reader, max_height=1080, make_tracker=None, frames=broken, interval=lambda *a: 2.0)
    assert search.run(_maps((700.0, 800.0))) == {}
    assert "vídeo cortado" in search.error and search.to_dict()["erro"]
    assert search.shot_arrays() is None


def test_the_analysis_goes_on_without_the_names(monkeypatch):
    from r6rounds import analyze

    logs = []
    stats = SimpleNamespace(readings={"banners": []}, stages={})
    monkeypatch.setattr(analyze, "probe", lambda path: (1920, 1080, 100.0))
    monkeypatch.setattr(L, "LobbyNames", lambda *a, **k: 1 / 0)
    analyze.read_lobby_names(SimpleNamespace(path="x"), analyze.Options(), [], stats, object(), log=logs.append)
    assert stats.readings == {"banners": []} and "ZeroDivisionError" in logs[0]


def test_the_shots_are_saved_next_to_the_readings(tmp_path):
    search = L.LobbyNames("x", None, max_height=1080, make_tracker=None)
    search.shots = [(2, 116.0, 3, np.full((40, 200, 3), 90, np.uint8)), (3, 200.5, 0, np.zeros((30, 100, 3), np.uint8))]
    readings.save(tmp_path, {"banners": [], L.KEY: search.to_dict(), L.SHOTS_KEY: search.shot_arrays()})
    shots = L.load_shots(tmp_path / L.FILE)
    assert [(m, t, i, im.shape[:2]) for m, t, i, im in shots] == [(2, 116.0, 3, (40, 200)), (3, 200.5, 0, (30, 100))]
    assert L.KEY in readings.load(tmp_path / readings.FILE) and L.SHOTS_KEY not in readings.load(tmp_path / readings.FILE)
    readings.save(tmp_path, {"banners": []})
    assert not (tmp_path / L.FILE).exists()


# ---------------------------------------------------------------- a ligação com o kill feed

FIVE = ["Rival.5F", "Mamba.5F", "Znef.5F", "Forrest.5F", "JJBlaztful.5F"]


@pytest.mark.parametrize("texts, name", [
    (["Fomart.5F"], "Forrest.5F"), (["IJBlaztfui.5F", "JJBiaztfuLSF"], "JJBlaztful.5F"), (["Rivai.5F"], "Rival.5F"),
    (["Msmba.5r"], "Mamba.5F"), (["Znel.5F", "Zncf.F"], "Znef.5F"), (["7 Mamba.5F", ("xx", 0.1)], "Mamba.5F"),
    ([], "?"), ([""], "?"), (["5F"], "?"), ([".."], "?"),
])
def test_match_picks_one_of_the_five(texts, name):
    assert L.match(texts, FIVE)[0] == name


@pytest.mark.parametrize("text", ["Kyno.5F", "Panbazou.5F", "Gunnar.5F", "Tyrant", "Savage.5F", "iconic", "Mili"])
def test_who_was_not_in_the_lobby_is_never_another(text):
    assert L.match([text, text], FIVE)[0] == "?"


def test_two_close_names_are_a_doubt():
    assert L.match(["Rald"], ["Raid.SSG", "Rald.SSG"])[0] == "?"
    assert L.match(["ATKRival.5F"], ["Rival.5F", "ATKRival.5F"])[0] == "ATKRival.5F"
    assert L.pick({"a": 0.1, "b": 0.12})[0] == "?" and L.pick({"a": 0.1, "b": 0.6}) == ("a", 0.5)
    assert L.pick({}) == ("?", 0.0)
