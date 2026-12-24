"""O TAB aberto numa tela da grade: achar, guardar e ler os nicks do adversário (``tabgrade`` e ``tabnomes``)."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from r6rounds import killfeed as KF
from r6rounds import readings
from r6rounds import tabgrade as G
from r6rounds import tabnomes as N

DATA = Path(__file__).parent / "data"
WITH_TAB = ("tab_lair_0-3.png", "scoreboard_pov0.jpg")
KAFE = DATA / "tab_grade_dz_12_10_kafe.npz"     # 10 aberturas do DZ 12/10 (3 telas da grade), 4 px por letra
KAFE_NICKS = {"Kyno.DZ", "njr.DZ", "Fultz.DZ", "Nuers.DZ", "J90.DZ"}      # (os da tela única da mesma partida)


def _tile(name: str = WITH_TAB[0]) -> np.ndarray:
    return cv2.imread(str(DATA / name))


def _in_grid() -> np.ndarray:
    """A mesma tela no tamanho de uma da grade de 5 (o recorte do teste perdeu as bordas)."""
    tab = _tile()
    out = np.full((352, 626, 3), 40, np.uint8)
    y, x = (352 - tab.shape[0]) // 2, (626 - tab.shape[1]) // 2
    out[y:y + tab.shape[0], x:x + tab.shape[1]] = tab
    return out


def _kafe() -> tuple[dict, dict]:
    with np.load(KAFE) as z:
        return json.loads(str(z["leituras"])), {k: z[k] for k in readings.TAB_GRID_FIELDS}


# --- achar --------------------------------------------------------------------------------------

@pytest.mark.parametrize("name", WITH_TAB)
def test_the_open_tab_is_found_in_a_grid_tile(name):
    tile = _tile(name)
    note, k, _ = G.quick(tile)
    spot = G.locate(tile, k)
    assert note >= G.QUICK_MIN and spot is not None and spot.score >= G.MATCH_MIN
    h, w = tile.shape[:2]
    assert abs(spot.cx - w / 2) < 4 and abs(spot.cy - h / 2) < 4       # preso no centro da tela


def test_no_other_screen_passes_for_a_tab():
    seen = 0
    for path in sorted(DATA.glob("*.[jp][pn]g")):
        tile = cv2.imread(str(path))
        if path.name in WITH_TAB or tile.shape[0] < G.MIN_TILE_H or tile.shape[1] < 1.5 * tile.shape[0]:
            continue
        watcher = G.GridTabWatcher()
        assert watcher.look(1.0, tile) is None and not watcher.crops and not watcher.errors, path.name
        seen += 1
    assert seen > 35


def test_the_same_opening_is_averaged_and_another_one_is_kept_apart():
    tile = _tile()
    watcher = G.GridTabWatcher()
    rng = np.random.default_rng(1)
    for i in range(4):
        noisy = np.clip(tile + rng.normal(0, 6, tile.shape), 0, 255).astype(np.uint8)
        assert watcher.look(10 + 0.5 * i, noisy, 3) is watcher.crops[0]
    assert len(watcher.crops) == 1 and watcher.crops[0].n == 4 and watcher.crops[0].last == 11.5
    watcher.look(30.0, tile, 3)                                        # fechou e abriu de novo
    watcher.look(30.0, tile, 4)                                        # outra tela
    other = tile.copy()                                                # as linhas trocaram de ordem
    spot = watcher.crops[1].source
    a, b = (int(round(spot.y(G.ROWS_Y[5 + i] - 17))) for i in (0, 2))
    size = int(37 * spot.s)
    other[a:a + size], other[b:b + size] = tile[b:b + size], tile[a:a + size]
    watcher.look(30.5, other, 3)
    assert [(c.t, c.tile, c.n) for c in watcher.crops] == [(10, 3, 4), (30, 3, 1), (30, 4, 1), (30.5, 3, 1)]


def test_an_error_never_stops_the_reading(monkeypatch):
    watcher = G.GridTabWatcher()
    monkeypatch.setattr(G, "locate", lambda *a: 1 / 0)
    assert watcher.look(1.0, _tile()) is None
    assert watcher.errors == 1 and "ZeroDivisionError" in watcher.to_dict()["erro"]
    assert watcher.look(1.0, np.zeros((100, 178, 3), np.uint8)) is None and watcher.errors == 1    # tela pequena


# --- guardar ------------------------------------------------------------------------------------

def test_the_crops_go_to_the_readings_and_come_back(tmp_path):
    watcher = G.GridTabWatcher()
    for name in WITH_TAB:
        watcher.look(5.0, _tile(name), WITH_TAB.index(name))
    data = json.loads(json.dumps(watcher.to_dict()))
    assert data["achados"] == 2 and len(data["aberturas"]) == 2
    readings.save(tmp_path, {"formato": 1, readings.TAB_GRID_KEY: watcher.arrays()})
    assert (tmp_path / readings.TAB_GRID_FILE).stat().st_size < 60_000
    back = G.load(data, readings.load_tab_grid(tmp_path))
    for a, b in zip(watcher.crops, back):
        assert (a.t, a.tile, a.n) == (b.t, b.tile, b.n)
        assert np.abs(a.nicks - b.nicks).max() <= 0.5 and np.abs(a.numbers - b.numbers).max() <= 0.5
        assert abs(a.source.cx - b.source.cx) < 1e-3 and abs(a.spot.s - b.spot.s) < 1e-4
    readings.save(tmp_path, {"formato": 1})                            # refeita sem TAB: o arquivo velho sai
    assert readings.load_tab_grid(tmp_path) is None
    assert G.GridTabWatcher().arrays() is None


@pytest.mark.parametrize("key, name, writer", [(readings.TAB_GRID_KEY, readings.TAB_GRID_FILE, "savez_compressed"),
                                               (readings.LOBBY_SHOTS_KEY, readings.LOBBY_SHOTS_FILE, "savez")])
def test_no_room_for_the_extra_file_does_not_stop_the_live(tmp_path, monkeypatch, key, name, writer):
    """O disco enche ao guardar o TAB ou o lobby, que só servem para ler os nomes de novo: a live segue até a planilha."""
    def full(path, **arrays):
        Path(path).write_bytes(b"PK meio arquivo")
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(np, writer, full)
    assert readings.save(tmp_path, {"formato": 1, key: {k: np.zeros(1) for k in readings.TAB_GRID_FIELDS}}).exists()
    assert not (tmp_path / name).exists()


def test_the_tab_goes_to_the_readings_only_in_a_grid():
    tab, frame = _in_grid(), np.zeros((1080, 1920, 3), np.uint8)
    h, w = tab.shape[:2]
    frame[180:180 + h, 10:10 + w] = tab
    search = KF.KillFeedSearch("x.mp4", max_height=1080, make_tracker=None, grid_tab=G.GridTabWatcher())
    search.frame_w = 1920
    tile = search._feed((10, 180, w, h), 0.0)
    tile.frames = 10
    assert "tab_grade" not in KF.to_readings(search)                   # nenhum TAB aberto
    search._look_grid_tab(tile, 59.0, frame)
    assert KF.to_readings(search)["tab_grade"]["aberturas"][0][:4] == [59.0, 59.0, tile.index, 1]
    search._feed((0, 0, 1920, 1080), 0.0).frames = 100                 # live de uma tela só
    assert "tab_grade" not in KF.to_readings(search)


def test_the_kill_feed_reads_the_same_with_the_tab_reader(monkeypatch):
    """Os mesmos quadros e as mesmas leituras do kill feed com e sem quem olha o TAB da grade."""
    from r6rounds import video

    tab = _in_grid()
    h, w = tab.shape[:2]
    rects = [(10, 180, w, h), (648, 180, w, h)]
    base = np.random.default_rng(5).integers(40, 90, (1080, 1920, 3), dtype=np.uint8)
    decoded = []

    def iter_frames(path, fps, *, start=None, end=None, **_):
        t = start
        while t < end - 1e-6:
            decoded.append(round(t, 2))
            frame = base.copy()
            if 603.0 <= t < 606.0:
                frame[180:180 + h, 648:648 + w] = tab
            yield t, frame
            t += 1 / fps

    monkeypatch.setattr(video, "iter_frames", iter_frames)

    def run(watcher):
        decoded.clear()
        tracker = SimpleNamespace(update=lambda frame: [SimpleNamespace(rect=r) for r in rects])
        search = KF.KillFeedSearch("x.mp4", max_height=1080, make_tracker=lambda f: tracker, log=lambda *_: None,
                                   grid_tab=watcher)
        search.run([(600.0, 610.0)])
        return KF.to_readings(search), list(decoded)

    without, frames = run(None)
    got, frames2 = run(G.GridTabWatcher())
    tabs = got.pop("tab_grade")
    assert got == without and frames == frames2
    assert [(a[0], a[1], a[3]) for a in tabs["aberturas"]] == [(603.0, 605.5, 6)]


def test_a_live_already_read_gives_its_tabs_from_the_black_box():
    """A caixa-preta só tem o lado esquerdo das telas vermelhas (o card da morte)."""
    from r6rounds.caixapreta import CARD

    tab = _tile()
    h, w = tab.shape[:2]
    part = tab[int(round(CARD[2] * h)):int(round(CARD[3] * h)), :int(round(CARD[1] * w))]
    box = SimpleNamespace(videos={"feed": {"cards": [[], [[7, 0, 0, w, h]]]}},
                          frames=lambda name: iter([(0, 1.0, None), (1, 2.0, None)]),
                          tiles=lambda i: [[7, 100, 180, w, h, 0, 0, 0, 0]], cards=lambda i, image: {7: part})
    watcher = G.from_box(box)
    assert [(c.t, c.tile) for c in watcher.crops] == [(2.0, 7)] and not watcher.errors
    whole = G.GridTabWatcher()
    spot, near = whole.look(2.0, tab).source, watcher.crops[0].source
    assert abs(near.cx - spot.cx) < 1.0 and abs(near.cy - spot.cy) < 0.6 and abs(near.s / spot.s - 1) < 0.01
    assert not G.from_box(SimpleNamespace(videos={})).crops             # caixa-preta sem o feed


# --- ler ----------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def read():
    """A leitura do Kafe, uma vez só (é o que demora)."""
    return N.read_names(G.load(*_kafe()))


@pytest.fixture(scope="module")
def kafe(read):
    data, arrays = _kafe()
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(N, "read_names", lambda crops: read)
        return N.live_names(data, arrays, ["Kyna.DZ", "Kyno.DZ", "JGO.DZ", "J90.DZ", "Nuers.DZ", "Spoit.SR"])


def test_the_five_nicks_of_a_real_match_come_out_letter_by_letter(kafe):
    """Nenhum nome entra: as letras saem dos recortes, e as 5 são as da tela única da mesma partida."""
    assert "erro" not in kafe
    assert {p["melhor"] for p in kafe["jogadores"]} == KAFE_NICKS
    assert all(p["semelhanca"] > 0.95 and p["aberturas"] == 10 for p in kafe["jogadores"])
    # o que se mostra é o nick inteiro ou "?": com uma letra em dúvida (o "l" que pode ser "I") não sai nome
    shown = {p["nick"] for p in kafe["jogadores"]} - {"?"}
    assert shown <= KAFE_NICKS and {"Kyno.DZ", "njr.DZ"} <= shown
    assert all(("?" in p["letras"]) == (p["nick"] == "?") for p in kafe["jogadores"])


def test_our_own_rows_say_where_the_text_starts(monkeypatch):
    """M80 8/27: com o TAB medido 0,3 px ao lado, "dfuzr" saía "rifuzr" com folga. As nossas 5 linhas dão o começo."""
    letters, crops = N.Letters.load(), G.load(*_kafe())
    ids = max(N.groups(crops), key=len)
    dx, _, like = N.ruler(letters, crops, ids)
    assert like > 0.85 and abs(dx) < 1
    for c in crops:
        for spot in {id(c.spot): c.spot, id(c.source): c.source}.values():
            spot.cx -= 1.2 * spot.s
    moved = N.ruler(letters, crops, ids)
    assert abs(moved[0] - dx - 1.2) < 0.25
    g = N.begin(letters, [o for ls in N.lines_of(crops, ids, N.order_rows(crops, ids), 0).values() for o in ls], moved)
    assert g.dx == g.near == moved[0] and g.far(g.dx + 0.5) and not g.far(g.dx + 0.2)
    monkeypatch.setattr(N, "OURS", ("Aiden.", "Dream.", "Gity.", "Raid.", "Zorrex."))      # não são os nossos: sem régua
    assert N.ruler(letters, crops, ids) is None


def test_each_row_of_each_opening_has_its_player(kafe):
    by = {p["jogador"]: p["melhor"] for p in kafe["jogadores"]}
    assert len(kafe["ordem"]) == 10 and all(sorted(o) == sorted(by) for o in kafe["ordem"].values())
    data, _ = _kafe()
    assert {p["melhor"] for p in N.in_span(kafe, data["aberturas"], 0, 5000)} == KAFE_NICKS
    assert N.in_span(kafe, data["aberturas"], 4000, 5000) == []


def test_names_from_elsewhere_are_ordered_by_the_image(kafe):
    """As grafias do kill feed ou do lobby: a certa fica colada na leitura, a de outro jogador muito longe."""
    for p in kafe["jogadores"]:
        near = p["candidatos"]
        if p["melhor"] in ("Kyno.DZ", "J90.DZ", "Nuers.DZ"):
            assert near[0] == [p["melhor"], 0.0] and near[1][1] > 0.2
        else:
            assert near[0][1] > 1.0


def test_the_order_of_the_rows_says_who_is_who_without_reading_a_name():
    """Prova independente: quem mata mais fica em cima no TAB. Os grupos do kill feed (A a E) caem nos jogadores certos,
    e com as kills de outro mapa, ou sem kill nenhuma, a ordem não diz nada."""
    kills, total = [], {"A": 9, "B": 6, "C": 4, "D": 2, "E": 1}
    for g, n in total.items():
        kills += [(1000.0 + 1500.0 * (i + 1) / n, g) for i in range(n)]
    times = {i: 1200.0 + 200 * i for i in range(8)}
    person = {"A": 3, "B": 0, "C": 4, "D": 1, "E": 2}
    order = {i: tuple(person[g] for g in sorted(total, key=lambda g: -sum(t < at for t, x in kills if x == g)))
             for i, at in times.items()}
    link, gap, used = N.order_link(order, times, kills + [(1100.0, "?")], [(1000.0, 2600.0)])
    assert link == person and gap > N.ORDER_MIN and used >= 5
    assert N.order_link(order, times, kills, [(5000.0, 9000.0)]) == ({}, 0.0, 0)
    assert N.order_link(order, times, [], [(1000.0, 2600.0)]) == ({}, 0.0, 0)


def test_live_names_never_raises():
    data, arrays = _kafe()
    assert N.live_names(data, None)["jogadores"] == []
    got = N.live_names(data, {**arrays, "nicks": arrays["nicks"][:100]})
    assert got["jogadores"] == [] and "erro" in got and "parou no meio" in N.summary(got)
    assert N.summary(None) == "não lido"


def _drawn(names: list[str], noise: float, blur: float, frames: int = 6) -> list[G.Crop]:
    """Aberturas de mentira: os nomes desenhados com as letras do jogo, no tamanho da grade, com borrão e ruído."""
    A = N.Letters.load()
    rng = np.random.default_rng(3)
    s = 0.2885
    out = []
    for f in range(frames):
        order = rng.permutation(5)
        spot = G.Spot(s, 106.3, 47.1, 0.5)
        im = np.full((115, 81), 45.0, np.float32)
        x = (np.arange(im.shape[1]) + 0.5 - spot.cx) / s
        for r, p in enumerate(order):
            y = (np.arange(im.shape[0]) + 0.5 - spot.cy) / s - G.ROWS_Y[5 + r]
            rows = np.abs(y) < 15
            text = N._sampler(y[rows], N.VT, N.GH, blur) @ A.draw(names[p])[0] @ N._sampler(x, N.XL, N.WIDE, blur).T
            im[rows] += 150 * text
        im += rng.normal(0, noise, im.shape)
        out.append(G.Crop(100.0 * f, 0, spot, im.astype(np.float32), im[:, :34].astype(np.float32), 160.0, 3,
                          100.0 * f + 1, 0.885, G.Spot(s, 312.3, 174.1, 0.5)))
    return out


def test_names_never_seen_before_are_read_and_a_blurred_one_becomes_doubt():
    """Nomes inventados, de um time que não existe: saem iguais com a imagem boa; com ela ruim, só letra com "?"."""
    names = ["Zurban.BWK", "Tpek4.BWK", "monheR.BWK", "Xavro.BWK", "GBL.BWK"]
    good, _ = N.read_names(_drawn(names, 3.0, 0.6))
    assert {n.raw for n in good} == set(names) and sum(n.sure for n in good) >= 3
    bad, _ = N.read_names(_drawn(names, 40.0, 2.2, 1))
    assert all(n.name in names or n.name == "?" for n in (*good, *bad))


def test_the_tab_confirms_the_names_of_the_kill_feed_and_refuses_the_others(read):
    """A segunda prova: cada nome certo cai num jogador só; nome de outro time não cai em nenhum; e quando a ordem das
    linhas aponta firme outro jogador, ninguém é confirmado."""
    names, used = read
    who = {n.raw: n.player for n in names}
    got = N.confirm(used, [*sorted(KAFE_NICKS), "Spoit.SR", "Rivalluka.5F"])
    for name in KAFE_NICKS:
        assert got[name]["prova"] is True and got[name]["jogador"] == who[name] and got[name]["folga"] <= 0.1, name
    assert got["Spoit.SR"]["prova"] is False and got["Rivalluka.5F"]["prova"] is False
    # uma letra trocada passa (a prova diz quem é, não cada letra), e um nome com sinal que o jogo não tem fica sem prova
    near = N.confirm(used, ["Kyuo.DZ", "J90.DZ", "K@no.DZ"])
    assert near["Kyuo.DZ"]["jogador"] == who["Kyno.DZ"] and near["Kyuo.DZ"]["prova"] is True
    assert near["K@no.DZ"] == {"jogador": None, "folga": None, "prova": None}
    swap = {"Kyno.DZ": who["J90.DZ"], "J90.DZ": who["Kyno.DZ"]}
    both = N.confirm(used, ["Kyno.DZ", "J90.DZ", "njr.DZ"], (swap, 0.3, 9))
    assert both["Kyno.DZ"]["prova"] is None and both["J90.DZ"]["prova"] is None and both["njr.DZ"]["prova"] is True
    assert N.confirm(used, ["Kyno.DZ"], (swap, 0.05, 9))["Kyno.DZ"]["prova"] is True        # ordem fraca não desmente


def test_letters_with_the_same_drawing_never_come_out_as_certain():
    """i, l e I (e O, 0, D, Q) só mudam na largura: "AmbI" ganhou de "Ambi" por 0,38 numa partida (SR 8/31)."""
    good, _ = N.read_names(_drawn(["Ambil.BWK", "Zorro.BWK", "Tpek4.BWK", "Xavra.BWK", "GBL.BWK"], 6.0, 0.8, 3))
    first = next(n for n in good if n.raw.translate(N.TWINS) == "Ambii.BWK")
    assert first.text[3:5] == "??" and first.name == "?"
    assert N._tax("AmbI.SR", 100.0) > N._tax("Ambi.SR", 100.0) == N._tax("IGL7.SR", 100.0)


def test_which_letters_are_in_doubt():
    assert N.doubtful("Kyno.DZ", "Kyna.DZ") == {3}
    assert N.doubtful("Rival", "Rivai") == {4}
    assert N.doubtful("lLc", "llLc") and N.doubtful("Handyy", "Handyy") == set()
    assert N.split("Kyno.DZ") == ("Kyno", "DZ") and N.split("vitaking") == ("vitaking", "")
    assert N.split("Panbazou.100T") == ("Panbazou", "100T")


def test_the_letters_cover_what_a_nick_can_have():
    A = N.Letters.load()
    assert set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789.-_") <= set(A.chars)
