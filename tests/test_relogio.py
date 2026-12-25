"""O relógio do round em cada tela (``relogio``): pedido do analista em 23/12, a hora de cada kill e de cada morte nossa."""

from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from r6rounds import killfeed as KF, relogio as R
from r6rounds.icones import REGION, REGION_W

DATA = Path(__file__).resolve().parent / "data"

# [tela, t0, t1, n, fim, maior]: um round em 3 telas. A ação começa no segundo 1000 do vídeo e acabaria no 1180; a tela 1 chega 2 s
# atrasada; a 2 só foi lida no fim do round; a 0 tem a dronagem antes
SPANS = [[0, 958.0, 999.0, 20, 1000.0, 42.0],
         [0, 1001.0, 1120.0, 60, 1180.0, 179.0],
         [1, 1003.0, 1121.0, 58, 1182.0, 178.0],
         [2, 1130.0, 1140.0, 6, 1181.0, 51.0]]


def test_the_clock_of_a_tile_at_any_second():
    assert [R.text(R.at(SPANS, 0, t)) for t in (1040.0, 1040.5, 1060.0, 1090.0)] == ["2:20", "2:19", "2:00", "1:30"]
    assert R.text(R.at(SPANS, 1, 1040.0)) == "2:22"            # a mesma hora do vídeo, outro atraso
    assert R.text(R.at(SPANS, 0, 1125.0)) == "0:55"            # logo depois da última leitura
    assert R.at(SPANS, 0, 1160.0) is None                      # longe dela
    assert R.at(SPANS, 7, 1040.0) is None                      # tela sem relógio


@pytest.mark.parametrize("seconds, shown", [(180.0, "3:00"), (179.99, "2:59"), (60.0, "1:00"), (59.4, "0:59"), (9.08, "0:09"),
                                            (0.3, "0:00")])
def test_how_the_game_writes_it(seconds, shown):
    assert R.text(seconds) == shown


def test_the_action_phase():
    assert R.action_at(SPANS, 0, 1040.0) is True
    assert R.action_at(SPANS, 0, 980.0) is False               # a dronagem acaba onde a ação começa
    assert R.action_at(SPANS, 2, 1135.0) is True               # abaixo de um minuto, mas a mesma fase das outras telas
    assert R.action_at(SPANS, 1, 980.0) is None
    assert R.is_action(SPANS[3:], SPANS[3]) is None            # sozinho não dá para saber


def test_the_prep_after_a_round_that_ended_early():
    """C9 29/6 Chalet round 12: o round 11 acabou com 0:58 no relógio, e a reta dele chegaria a 0:00 a 2 s de onde a dronagem do
    round 12 acaba. A dronagem virava a ação dele: o relógio "lido" depois do plant, que ficava sem hora."""
    before, prep, action = [0, 1001.0, 1121.0, 60, 1179.0, 178.0], [0, 1136.0, 1179.0, 20, 1181.0, 44.0], [0, 1182.0, 1340.0, 80, 1361.0, 178.0]
    spans = [before, prep, action]
    assert [R.is_action(spans, s) for s in spans] == [True, False, True]
    # a tela que voltou no fim da ação, lida junto com as outras: é ação, com o mesmo fim
    back = [1, 1118.0, 1124.0, 3, 1179.5, 61.0 - 4]
    assert R.is_action([before, back, prep, action], back) is True


def test_a_tile_without_a_clock_uses_the_others():
    """O atraso da tela 1 para a 0 foi medido (2 s); sem medida, vale a hora como está."""
    spans = [*SPANS[:3], [1, 1303.0, 1400.0, 40, 1482.0, 178.0]]
    assert R.at(spans, 0, 1350.0) is None
    seconds, spread = R.from_others(spans, 0, 1350.0)
    assert (R.text(seconds), spread) == ("2:10", 0.0)
    assert R.from_others(spans, 5, 1350.0) == (132.0, 0.0)
    assert R.from_others(spans, 0, 5000.0) is None


# ------------------------------------------------------------------------------------------------ a leitura

def crops():
    """Recortes reais (lives de treino): a barra de cima entre os dois números do placar, em resolução cheia, de volta numa tela
    preta do tamanho da original, com a geometria do ``icones.IconWatcher``."""
    with np.load(DATA / "relogio_telas.npz") as z:
        images = np.split(z["png"], z["corte"][1:-1])
        for name, png, (w, h), (a, b, y, high), seconds in zip(z["nomes"], images, z["tela"], z["geo"], z["segundos"]):
            part = cv2.imdecode(png, cv2.IMREAD_COLOR)
            tile = np.zeros((h, w, 3), np.uint8)
            x0, y0 = w // 2 - part.shape[1] // 2, 4
            tile[y0:y0 + part.shape[0], x0:x0 + part.shape[1]] = part
            rx, ry = int(REGION[0] * w), int(REGION[2] * h)
            rw, rh = int(REGION[1] * w) - rx, int(REGION[3] * h) - ry
            sx, sy = rw / REGION_W, rh / max(1, int(round(REGION_W * rh / rw)))
            yield str(name), tile, ((a + x0 + 0.5 - rx) / sx - 0.5, (b + x0 + 0.5 - rx) / sx - 0.5,
                                    (y + y0 + 0.5 - ry) / sy - high / sy / 2, high / sy), int(seconds)


@pytest.mark.parametrize("name, tile, geo, seconds", list(crops()), ids=lambda one: one if isinstance(one, str) else "")
def test_real_clocks(name, tile, geo, seconds):
    """Branco, vermelho, rosa e branco no fundo vermelho, com centésimos, em telas de 468 a 1920 px; -1: não é relógio, ou não dá
    para ter certeza."""
    assert R.read(tile, geo) == (None if seconds < 0 else seconds)


def test_a_crop_out_of_the_tile_is_an_error_the_watcher_swallows():
    watcher = R.ClockWatcher()
    watcher.look(10.0, np.zeros((352, 626, 3), np.uint8), (900.0, 1000.0, 10.0, 8.0), 0)
    assert watcher.errors == 1 and "relógio fora da tela" in watcher.error
    assert watcher.to_list() == [] and "1 erros" in R.summary(watcher)


# ------------------------------------------------------------------------------------------------ os trechos

def shown(end: float, t: float) -> int:
    return int(end - t)


def test_reads_become_spans():
    """A dronagem, a ação e a transmissão que atrasou 3 s no meio: 3 retas; a leitura errada no meio fica de fora."""
    prep = [(t, shown(100.0, t)) for t in np.arange(60.0, 99.0, 4.5)]
    first = [(t, shown(280.4, t)) for t in np.arange(101.5, 150.0, 4.5)]
    late = [(t, shown(283.4, t)) for t in np.arange(153.0, 200.0, 4.5)]
    first[4] = (first[4][0], first[4][1] - 60)
    spans = R.spans_of(3, prep + first + late)
    assert [s[R.TILE] for s in spans] == [3, 3, 3]
    assert [s[R.N] for s in spans] == [len(prep), len(first) - 1, len(late)]
    assert [s[R.END] for s in spans] == pytest.approx([100.0, 280.4, 283.4], abs=0.5)
    assert [s[R.T0] for s in spans] == [60.0, 101.5, 153.0] and spans[1][R.TOP] == 178.0


def test_loose_reads_are_not_a_span():
    assert R.spans_of(0, []) == []
    assert R.spans_of(0, [(10.0, 50), (14.5, 46)]) == []                       # menos de MIN_READS
    assert R.spans_of(0, [(10.0, 50), (14.5, 12), (19.0, 99), (23.5, 3)]) == []


def test_a_gap_in_the_same_line_does_not_split_it():
    reads = [(t, shown(180.3, t)) for t in (1.5, 3.0, 4.5, 6.0, 40.0, 44.5, 49.0)]
    assert len(R.spans_of(0, reads)) == 1


# ------------------------------------------------------------------------------------------------ a passada

@pytest.fixture
def fake_clock(monkeypatch):
    """O relógio de mentira: a "imagem" é o que ele marca (None: nada na tela)."""
    monkeypatch.setattr(R, "notes", lambda tile, geo, heights=R.STRETCH: (tile, 1.0))
    monkeypatch.setattr(R, "value", lambda got: got[0])


def test_the_watcher_reads_less_once_the_line_is_steady(fake_clock):
    watcher = R.ClockWatcher()
    for t in np.arange(0.0, 170.0, 0.5):
        for tile, end in ((0, 180.3), (1, 182.1)):
            watcher.look(float(t), shown(end, t), (1.0, 2.0, 3.0, 4.0), tile)
    assert watcher.errors == 0 and watcher.tries < 90                           # de 680 telas vistas
    assert [(s[R.TILE], s[R.END]) for s in watcher.to_list()] == [(0, pytest.approx(180.3, abs=0.5)), (1, pytest.approx(182.1, abs=0.5))]


def test_a_new_line_in_the_feed_reads_the_clock_right_away(fake_clock):
    watcher = R.ClockWatcher()
    geo = (1.0, 2.0, 3.0, 4.0)
    for t in np.arange(0.0, 8.0, 0.5):
        watcher.look(float(t), shown(100.2, t), geo, 0)
    before = list(watcher.reads[0])
    watcher.look(8.0, shown(100.2, 8.0), geo, 0)
    assert watcher.reads[0] == before
    watcher.look(8.0, shown(100.2, 8.0), geo, 0, now=True)
    watcher.look(8.0, shown(100.2, 8.0), geo, 0, now=True)                      # duas linhas no mesmo quadro: uma leitura
    assert watcher.reads[0] == before + [(8.0, 92)]


def test_a_broken_clock_never_stops_the_pass(monkeypatch):
    def boom(*_):
        raise RuntimeError("quebrou")
    monkeypatch.setattr(R, "notes", boom)
    watcher = R.ClockWatcher()
    watcher.look(1.0, None, (1.0, 2.0, 3.0, 4.0), 0)
    assert watcher.to_list() == [] and watcher.error == "RuntimeError: quebrou"


def test_a_tile_whose_reads_break_does_not_stop_the_readings(monkeypatch):
    """O fim da passada (``killfeed.to_readings`` e o registro) não tem ``try`` em volta: um erro aqui perdia a análise da live
    inteira, com os kills já lidos."""
    real = R.spans_of

    def boom(tile, reads):
        if tile == 2:
            raise RuntimeError("quebrou")
        return real(tile, reads)
    monkeypatch.setattr(R, "spans_of", boom)
    search = KF.KillFeedSearch("x.mp4", max_height=1080, make_tracker=None)
    for tile in (1, 2):
        search.clock.reads[tile] = [(t, shown(180.3, t)) for t in (1.0, 2.5, 4.0, 5.5)]
    assert [span[0] for span in KF.to_readings(search)["relogio"]] == [1]
    assert R.summary(search.clock).endswith("a tela 2 ficou sem relógio (RuntimeError: quebrou)")


def test_the_first_frames_of_the_box_wait_for_the_place_of_the_scoreboard(monkeypatch):
    """M80 6/21 Kafe round 1: o vídeo começa no meio do round, e a caixa-preta tem 6 quadros dele. O lugar do placar só fica certo no
    5º (``icones.GEO_MIN``): os de antes ficavam sem ler, e as 5 kills e mortes do round, sem hora."""
    monkeypatch.setattr(R, "notes", lambda tile, geo, heights=R.STRETCH: (int(tile[5, 5, 0]), 1.0))
    monkeypatch.setattr(R, "value", lambda got: got[0] or None)
    looks = []

    class Icons:
        def look(self, t, tile, index):
            looks.append(t)
            return (None, (1.0, 2.0, 3.0, 4.0)) if len(looks) >= 5 else None
    monkeypatch.setattr(R, "IconWatcher", Icons)

    class Box:
        index = {"regiao": (0.0, 1.0, 0.0, 1.0)}
        videos = {"feed": {"t": [23.0, 27.0, 43.0, 47.0, 48.0, 49.5]}}

        def frames(self, name):
            for i, t in enumerate(self.videos[name]["t"]):
                yield i, t, np.full((40, 60, 3), 0 if t == 27.0 else shown(110.5, t), np.uint8)    # (27 s: a tela preta)

        def tiles(self, i):
            return [[3, 0, 0, 60, 40, 0, 0, 60, 40], [-6, 0, 0, 60, 40, 0, 0, 60, 40]]
    (span,) = R.from_box(Box())
    assert span[:4] == [3, 23.0, 49.5, 5] and span[R.END] == pytest.approx(110.5, abs=0.5)


def test_the_readings_keep_the_clock():
    """``kills.relogio``: os trechos, e a lista vazia quando nada foi lido (a chave diz que o leitor rodou)."""
    search = KF.KillFeedSearch("x.mp4", max_height=1080, make_tracker=None)
    assert KF.to_readings(search)["relogio"] == []
    search.clock.reads[2] = [(t, shown(180.3, t)) for t in (1.0, 2.5, 4.0, 5.5)]
    assert KF.to_readings(search)["relogio"] == [[2, 1.0, 5.5, 4, pytest.approx(180.3, abs=0.5), 179.0]]
    json.dumps(KF.to_readings(search)["relogio"])
    del search.clock
    assert "relogio" not in KF.to_readings(search)
