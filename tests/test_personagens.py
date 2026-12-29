"""O personagem de cada jogador nosso na defesa (``personagens``), lido nos cards da escolha de operador, como o analista
ensinou (22/12): o nome do personagem em letras grandes e, na plaquinha de baixo, o nick do jogador."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest

from r6rounds import bombsite, readings
from r6rounds import personagens as P
from r6rounds.rounds import MatchMap, RoundEvent
from r6rounds.video import VideoSource

HERE = Path(__file__).parent
DATA = HERE / "data" / "personagens_telas.npz"
# A faixa dos cards (o nome e a plaquinha) de telas de lives de treino, de 616 a 1916 px de largura, e o exemplo do analista
# (583 px): o card sem escolha ainda, o "YOU" do dono da tela, a tela cortada na borda e os nicks de maio ("Kason.SSG",
# "Hotancold.M80"). O certo foi lido a olho em cada uma. JOGADOR:SIGLA, da esquerda para a direita.


def _cases() -> list[tuple[str, str, str]]:
    with np.load(DATA) as z:
        return [tuple(c.split("|")) for c in z["casos"]]


def _tile(name: str) -> np.ndarray:
    """A tela no tamanho original, preta fora da faixa gravada."""
    with np.load(DATA) as z:
        h, w, y0 = (int(v) for v in z[name + "_geo"])
        part = cv2.imdecode(z[name], cv2.IMREAD_COLOR)
    tile = np.zeros((h, w, 3), np.uint8)
    tile[y0:y0 + part.shape[0]] = part
    return tile


CASES = _cases()


@pytest.fixture(scope="module")
def reader():
    from r6rounds.banner import BannerReader

    return BannerReader()


def _read(tile, reader=None) -> tuple[dict, P.PickWatcher]:
    watcher = P.PickWatcher(reader)
    watcher.look(10.0, tile, 0)
    runs = watcher.to_dict()["corridas"]
    people = P._people(runs)
    return {people.get(run[1]): run[6] for run in runs}, watcher


@pytest.mark.parametrize("name, kind, truth", CASES, ids=[f"{c[0]}-{c[1]}" for c in CASES])
def test_reads_who_picked_what_on_real_screens(name, kind, truth, reader):
    got, watcher = _read(_tile(name), reader)
    assert watcher.errors == 0
    assert got == dict(pair.split(":") for pair in truth.split())


def test_a_bigger_name_is_read_without_the_ocr():
    """O nome com nota no molde não gasta OCR; o que não tem, sem leitor, fica sem leitura (nunca um palpite)."""
    for name, _, truth in CASES:
        right = dict(pair.split(":") for pair in truth.split())
        got, _ = _read(_tile(name))
        assert all(code in (right[who], P.UNREAD) for who, code in got.items() if who)
        assert list(got.values()).count(P.UNREAD) <= 2


def test_a_screen_without_the_cards_is_nothing():
    watcher = P.PickWatcher()
    watcher.look(1.0, np.zeros((352, 626, 3), np.uint8), 0)
    assert (watcher.frames, watcher.errors, watcher.to_dict()["corridas"]) == (0, 0, [])
    watcher.look(1.0, None, 0)                    # imagem estranha: conta o erro e segue
    assert watcher.errors == 1


def test_the_text_of_the_ocr():
    assert [P.by_text(t) and P.by_text(t)[0] for t in ("ELAATS", "NOORIIN", "JÄGER", "TUBARÃO", "YALKYRIE", "THDRN")] == \
        ["ELA", "NOO", "JAG", "TUB", "VAL", "THO"]
    assert [P.by_text(t) for t in ("", "u", "OBJECTIVE", "KA")] == [None] * 4


def test_every_defender_of_the_bans_has_a_name():
    ops = Path(P.MOLDS_FILE).parent / "operadores"
    assert {f.stem[4:] for f in ops.glob("def_???.png")} <= set(P.NAMES)
    assert (P.name_of("MIR"), P.name_of("JAG"), P.name_of("NOO")) == ("Mira", "Jäger", "Noor")
    assert (P.sigla("MIR"), P.sigla("JAG"), P.sigla("GRID"), P.sigla("BB")) == ("mir", "jag", "grid", "bb")
    assert set(P.molds()["nomes"][0]) <= set(P.NAMES) and set(P.molds()["nicks"][0]) == {*P.PLAYERS, P.YOU}


# ------------------------------------------------------------------ a decisão do round

FIVE = dict(zip(P.PLAYERS, ("MIR", "AZA", "SMO", "SOL", "ELA")))


def _run(tile, who, t0, t1, code, n=6, w=626, slot=None, note=92):
    k = P.PLAYERS.index(who)
    notes = [70] * len(P.PLAYERS) + [30]
    notes[k] = note
    return [tile, k if slot is None else slot, t0, t1, n, w, code, 90, notes]


def _screen(tile, t0, t1, w=626, **other):
    return [_run(tile, who, t0, t1, other.get(who, code), w=w) for who, code in FIVE.items() if other.get(who, code) is not None]


def _maps(*sides, name="Chalet"):
    """Um mapa com um round a cada 200 s (o banner em 200, 400...)."""
    rounds = []
    for i, side in enumerate(sides, start=1):
        ev = RoundEvent(200.0 * i, 200.0 * i + 3, i, "W", "banner", 0.95)
        ev.side = side
        rounds.append(ev)
    return [MatchMap(1, rounds, name=name)]


def _data(*runs):
    return {"jogadores": list(P.PLAYERS), "corridas": list(runs)}


def _decide(maps, *runs):
    P.decide(maps, _data(*runs))
    return [ev.picks for m in maps for ev in m.rounds]


def test_the_five_of_the_round():
    assert _decide(_maps("DEF"), *_screen(0, 20, 40), *_screen(1, 20, 40)) == [FIVE]


def test_the_last_choice_is_the_one_that_counts():
    """Trocar de personagem até o fim da escolha vale o último, também quando a outra tela mostra a troca com atraso."""
    first = [*_screen(0, 20, 38, GMZ=None), *_screen(1, 20, 39, GMZ=None)]
    swap = [_run(0, "GMZ", 20, 35, "CAS"), _run(0, "GMZ", 35.5, 38, "AZA"),
            _run(1, "GMZ", 20, 36, "CAS"), _run(1, "GMZ", 36.5, 39, "AZA")]
    assert _decide(_maps("DEF"), *first, *swap) == [FIVE]


def test_seen_on_one_screen_only_or_in_disagreement_is_a_doubt():
    assert _decide(_maps("DEF"), *_screen(0, 20, 40)) == [{who: P.DOUBT for who in FIVE}]
    # ... menos na tela cheia, que é a do próprio jogo do começo ao fim
    assert _decide(_maps("DEF"), *_screen(0, 20, 40, w=1916)) == [FIVE]
    got = _decide(_maps("DEF"), *_screen(0, 20, 40), *_screen(1, 20, 40, Atom="CAS"))
    assert got == [{**FIVE, "Atom": P.DOUBT}]


def test_a_swap_that_could_not_be_read_is_a_doubt():
    """O nome ilegível no fim (um operador novo no jogo): o jogador trocou, e o personagem de antes não vale mais. Numa tela
    só das três, ou num quadro só (a tela sumindo), as leituras certas valem."""
    first = [_run(tile, "GMZ", 20, 35, "CAS") for tile in range(3)]
    rest = [run for tile in range(3) for run in _screen(tile, 20, 40, GMZ=None)]
    unread = [_run(tile, "GMZ", 35.5, 40, P.UNREAD) for tile in range(3)]
    assert _decide(_maps("DEF"), *rest, *first, *unread) == [{**FIVE, "GMZ": P.DOUBT}]
    known = [_run(tile, "GMZ", 35.5, 40, "AZA") for tile in range(3)]
    assert _decide(_maps("DEF"), *rest, *first, unread[0], *known[1:]) == [FIVE]
    fading = [_run(tile, "GMZ", 40.5, 40.5, P.UNREAD, n=1) for tile in range(3)]
    assert _decide(_maps("DEF"), *rest, *first, *known, *fading) == [FIVE]
    alone = [*_screen(0, 20, 40, w=1916, GMZ=None), _run(0, "GMZ", 20, 35, "CAS", w=1916)]
    assert _decide(_maps("DEF"), *alone, _run(0, "GMZ", 35.5, 40, P.UNREAD, w=1916)) == [{**FIVE, "GMZ": P.DOUBT}]


def test_a_swap_seen_on_a_single_frame_is_a_doubt():
    alone = [*_screen(0, 20, 40, w=1916, GMZ=None), _run(0, "GMZ", 20, 39.5, "CAS", w=1916)]
    assert _decide(_maps("DEF"), *alone, _run(0, "GMZ", 40, 40, "AZA", n=1, w=1916)) == [{**FIVE, "GMZ": P.DOUBT}]


def test_another_player_on_the_same_place_of_the_grid():
    """Outra transmissão no mesmo lugar no meio da escolha: a ordem dos cards muda, e cada um fica com o seu."""
    order = [1, 0, 2, 4, 3]
    later = [_run(tile, who, 40.5, 50, FIVE[who], slot=order[k]) for tile in (0, 1) for k, who in enumerate(P.PLAYERS)]
    before = [*_screen(0, 20, 40, GMZ="CAS"), *_screen(1, 20, 40, GMZ="CAS")]
    assert _decide(_maps("DEF"), *before, *later) == [FIVE]
    assert len(P._orders([run for run in [*before, *later] if run[0] == 0])) == 2
    assert len(P._orders(before[:5])) == 1


def test_a_substitute_does_not_get_the_name_of_who_is_missing():
    """O nick de fora no lugar do quinto: a tag igual dá 0,80 a 0,83 em qualquer nick (o dono certo, 0,82 para cima)."""
    runs = [_run(tile, who, 20, 40, FIVE[who], note=81 if who == "Atom" else 90) for tile in (0, 1) for who in P.PLAYERS]
    assert _decide(_maps("DEF"), *runs) == [{**FIVE, "Atom": P.DOUBT}]


def test_who_never_picked_is_a_doubt_and_who_was_not_seen_is_left_out():
    """O card vazio até o fim: o jogo dá um personagem qualquer, que a tela da escolha não mostra."""
    assert _decide(_maps("DEF"), *_screen(0, 20, 40, Kason=""), *_screen(1, 20, 40, Kason="")) == [{**FIVE, "Kason": P.DOUBT}]
    got = _decide(_maps("DEF"), *_screen(0, 20, 40, Kason=None), *_screen(1, 20, 40, Kason=None))
    assert got == [{who: code for who, code in FIVE.items() if who != "Kason"}]


def test_two_players_never_have_the_same_operator():
    got = _decide(_maps("DEF"), *_screen(0, 20, 40, Kason="MIR"), *_screen(1, 20, 40, Kason="MIR"))
    assert got == [{**FIVE, "Atom": P.DOUBT, "Kason": P.DOUBT}]


def test_only_the_rounds_we_defend_and_each_one_with_its_own():
    runs = [r for i in range(3) for tile in (0, 1) for r in _screen(tile, 200 * i + 20, 200 * i + 40)]
    assert _decide(_maps("DEF", "ATK", None), *runs) == [FIVE, {}, FIVE]
    maps = _maps("DEF")
    P.decide(maps, None)
    P.decide(maps, _data())
    broken = [run[:8] for run in runs], [[*run[:8], run[8][:3]] for run in runs], [[run[0], 7, *run[2:]] for run in runs]
    for bad in broken:                                          # leituras estragadas ou de outra versão: sem personagens
        P.decide(maps, _data(*bad))
    P.decide(maps, {"jogadores": ["Outro", *P.PLAYERS[1:]], "corridas": runs})
    assert maps[0].rounds[0].picks == {}


def test_five_people_on_five_cards():
    """O nick borrado que sozinho empata sai pelos outros quatro; o "YOU" é quem sobrou; o nick de fora do time não vira
    ninguém."""
    runs = _screen(0, 20, 40)
    runs[0][8] = [88, 86, 70, 70, 88, 30]                    # Atom e Kason empatados neste card; o Kason está certo no dele
    assert P._people(runs) == dict(enumerate(P.PLAYERS))
    runs = [_run(0, who, 20, 40, FIVE[who]) for who in P.PLAYERS]
    you = P.PLAYERS[4]
    runs[4][8] = [50, 62, 40, 48, 48, 98]
    assert P._people(runs)[4] == you
    runs[4][8] = [50, 62, 40, 48, 48, 60]
    assert 4 not in P._people(runs)


def test_the_round_with_the_kills_of_the_redone_one_has_its_picks_too(monkeypatch):
    from types import SimpleNamespace

    from r6rounds import killfeed as KF

    maps = _maps("DEF")
    ev, new = maps[0].rounds[0], RoundEvent(900.0, 903.0, 1, "W", "banner", 0.95)
    maps[0].discarded = [new]
    ev.kills = SimpleNamespace(redone=900.0)
    other = {who: code for who, code in zip(P.PLAYERS, ("CAS", "WAM", "MUT", "THO", "GOY"))}
    data = _data(*_screen(0, 20, 40), *_screen(1, 20, 40), *_screen(0, 720, 740, **other), *_screen(1, 720, 740, **other))
    monkeypatch.setattr(KF, "_redone_rounds", lambda m: [(0, 0, 0)])
    monkeypatch.setattr(KF, "redone_start", lambda m, e, n: 700.0)
    P.decide(maps, data)
    assert ev.picks == FIVE
    P.decide_redone(maps, data)
    assert ev.picks == other


# ------------------------------------------------------------------ da passada à planilha

def test_the_kill_feed_pass_reads_the_cards_only_with_the_bomb_strip(tmp_path, reader):
    """A passada do kill feed entrega a tela ao ``PickWatcher`` só quando ela mostra a faixa da bomb da defesa, e as outras
    leituras são as mesmas sem ele. Dois quadros iguais são uma corrida só, sem ler o nome de novo."""
    from r6rounds import killfeed as KF

    name, _, truth = next(c for c in CASES if c[1] == "1916")
    tile = _tile(name)
    got = []
    for picks in (None, P.PickWatcher(reader)):
        search = KF.KillFeedSearch(tmp_path / "v.mp4", max_height=1080, make_tracker=None, bombs=bombsite.BombWatcher(),
                                   picks=picks)
        search.frame_w = 1920
        feed = KF._TileFeed(0, (0, 0, tile.shape[1], tile.shape[0]), search.lines)
        search.feeds.append(feed)
        for i in range(4):
            search.bombs.look = lambda t, tile, index, i=i: i > 0
            search._read_tile(feed, 50.0 + i / 2, tile)
        got.append(KF.to_readings(search))
    assert "personagens" not in got[0]
    data = got[1].pop("personagens")
    assert got[0] == got[1]
    assert [run[:6] for run in data["corridas"]] == [[0, k, 50.5, 51.5, 3, 1916] for k in range(5)]
    assert picks.names == 5
    assert P.choices(data["corridas"]) == dict(pair.split(":") for pair in truth.split())


def test_the_bomb_strip_says_when_the_cards_are_on_the_screen():
    from test_bombsite import CASES as BOMBS
    from test_bombsite import _tile as bomb_tile

    watcher = bombsite.BombWatcher()
    for name, place, _, truth in BOMBS:
        assert watcher.look(1.0, bomb_tile(name), 0) is (place == bombsite.BOTTOM and truth != "")


def test_readings_with_and_without_the_picks(tmp_path):
    """O leituras.json.gz guarda as leituras e a refação dá os mesmos personagens; o de antes abre igual."""
    from r6rounds.banner import Reading
    from r6rounds.rounds import Detection, ScoreObs

    detections, scores = [], []
    for i in range(1, 4):
        t = 200.0 * i
        detections += [Detection(t + d, Reading(i, "W", 0.95, "ROUND WON"), tile=0) for d in (0.0, 0.5, 1.0)]
        scores += [ScoreObs(t - 60 + d, i - 1, 0, "Chalet") for d in (0, 5, 10)]
    data = readings.dump(detections, scores, max_rounds=12, lobbies=[], in_lobby=[], start=0.0)
    old = [ev for m in readings.replay(data) for ev in m.rounds]
    assert not any(ev.picks for ev in old)
    data["kills"] = {"personagens": {"jogadores": list(P.PLAYERS), "corridas": [*_screen(1, 230, 240), *_screen(2, 230, 240)]}}
    readings.save(tmp_path, data)
    new = [ev for m in readings.replay(readings.load(tmp_path / "leituras.json.gz")) for ev in m.rounds]
    assert [ev.picks for ev in new if ev.round_no == 2] == [FIVE]
    for a, b in zip(old, new):          # só os personagens mudam
        b.picks = a.picks
        assert a == b


def test_the_sheet_has_the_picks_last(tmp_path):
    from r6rounds.killfeed import NAMES
    from r6rounds.report import PICK_TITLES, SHEET_HEADER, read_sheet, sheet_rows, write_sheet

    maps = _maps("DEF", "ATK")
    maps[0].rounds[0].picks = {**FIVE, "GMZ": P.DOUBT, "Atom": "JAG"}
    del maps[0].rounds[0].picks["Kason"]
    assert SHEET_HEADER[-6:-1] == PICK_TITLES and SHEET_HEADER[-7] == "Link do round"
    assert set(NAMES) == set(P.PLAYERS)
    source = VideoSource(path=tmp_path / "v.mp4", title="treino")
    wanted = {"Atom": "jag", "GMZ": "?", "Hotancold": "smo", "Spiritz": "sol", "Kason": ""}
    right = [tuple(wanted[who] for who in NAMES), ()]
    assert [r.picks for r in sheet_rows(maps, source)] == right
    write_sheet(maps, tmp_path / "planilha.xlsx", source)
    assert [r.picks for r in read_sheet(tmp_path / "planilha.xlsx")] == right


def test_the_sigla_of_each_character():
    """Uma sigla para cada um, a dos bans em minúsculas; no ataque o Sens é "sen", e na defesa a Sentry é "sent"."""
    from r6rounds.reveal import ATK, DEF
    from r6rounds.reveal import NAMES as OPS

    assert (P.sigla(P.SENS), P.sigla("SEN"), P.sigla(P.DOUBT), P.sigla("")) == ("sen", "sent", "?", "")
    codes = [*P.NAMES, *P.ATK_NAMES]
    assert len({P.sigla(c) for c in codes}) == len(codes) == len({*OPS[ATK], *OPS[DEF], "NOO"}) + 1      # (SEN é de dois)
    assert all(P.sigla(c) == c.lower() for c in codes if c not in ("SEN", P.SENS))
    for code in codes:                              # a sigla e o nome inteiro, de qualquer jeito
        for text in (P.sigla(code), P.sigla(code).upper(), P.name_of(code), P.name_of(code).upper()):
            assert P.read_sigla(text) == P.sigla(code), text
    assert [P.read_sigla(t) for t in ("Jager", "Skopos", "Nokk", "?", "", "Mirra")] == ["jag", "sko", "nok", "", "", ""]


def test_a_sheet_with_the_whole_names_is_read_with_the_siglas(tmp_path, monkeypatch):
    """Uma versão de teste escreveu o nome inteiro na planilha.xlsx: a pasta dela vale, com as siglas."""
    from r6rounds import report

    monkeypatch.setattr(report, "pick_values", lambda ev: ("Jäger", "?", "Sentry", "Sens", "alguma coisa"))
    report.write_sheet(_maps("DEF"), tmp_path / "planilha.xlsx", VideoSource(path=tmp_path / "v.mp4", title="treino"))
    # (o que não é um personagem fica como está: quem envia para a oficial é que não o leva)
    assert [r.picks for r in report.read_sheet(tmp_path / "planilha.xlsx")] == [("jag", "?", "sent", "sen", "alguma coisa")]


def test_the_summary_counts_the_full_rounds():
    maps = _maps("DEF", "DEF", "ATK")
    _decide(maps, *_screen(0, 20, 40), *_screen(1, 20, 40), *_screen(0, 220, 240))
    assert P.summary(maps) == "os 5 lidos em 1 de 3 rounds, 5 em dúvida (?)"


def test_the_card_that_grew_at_the_end_of_the_choice():
    """Nos 2 segundos finais da escolha o card cresce uns 5% e o passo não: o nick é recortado na escala do card. (Lair, TL 11/3,
    ataque: na escala do passo o Spiritz saía com .71 e o Hotancold com .75.)"""
    tile = _tile("fim")
    _, step, _, size = P.cards(tile)
    assert 1.03 < size / step < 1.07
    watcher = P.PickWatcher()
    for s in range(3):
        watcher.nicks(10.0 + s, tile, 0)
    row, = watcher.to_dict()["lugares"]
    assert [P.PLAYERS[int(np.argmax(notes))] for notes in row[4]] == ["Hotancold", "GMZ", "Atom", "Spiritz", "Kason"]
    assert min(max(notes) for notes in row[4]) >= 78 and np.mean([max(notes) for notes in row[4]]) >= 84
    # ... nos cards parados nada muda (o exemplo do analista também é do fim da escolha)
    assert [name for name, *_ in CASES if len(set(P.cards(_tile(name))[1::2])) > 1] == ["tela11"]


def test_the_end_of_the_choice_does_not_spoil_the_nicks():
    """Nos 2 segundos finais da escolha a imagem se aproxima e a nota dos nicks cai: valem os quadros em que eles se leem melhor."""
    good, bad = np.full((P.CARDS, len(P.PLAYERS) + 1), 0.6), np.full((P.CARDS, len(P.PLAYERS) + 1), 0.6)
    for k in range(P.CARDS):
        good[k, k], bad[k, k] = 0.92, 0.75
    bad[0] = 0.0                                                # o card da esquerda já saiu da tela
    got = P._best_nicks([good, good, bad, bad])
    assert np.allclose(got.max(axis=1), 0.92) and list(got.argmax(axis=1)) == list(range(P.CARDS))
    assert not P._other_order(got, bad)
