"""Replay da desativação lido na GRADE (``replaycard.GridReplayWatcher``, ``grid_defuser``,
``apply_grid``): o replay do fim do round passa em todas as telas da grade ao mesmo tempo, com o
mesmo card "WATCHING <nick>". Só preenche o "?" da desativação nossa com o lado DEF firme; na
dúvida continua "?" (o "?" com nome no gabarito já conta ACERTOU, e um nome errado é a única piora
possível). O replay de um round de ATAQUE mostra outro jogador (Falcons 5/5, título "Tryout Kason,
Hotancold and Vivas", Border round 8: o Atom plantou e o replay mostra o Hotancold).

Recortes reais (``data/replay_grade_maio.npz``): o lugar da marca "REPLAY" e o do card de cada tela da
grade de 5 telas, em quadros dos trechos de treino de 18/12 (Weibo 5/6 Lair round 11 e Falcons 5/5
Border round 8). As leituras gravadas das lives inteiras estão em ``objetivo_reais`` (weibo_5_6,
falcons_5_5 e m80_5_26)."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from r6rounds import killfeed as KF
from r6rounds import readings, replaycard as RC
from r6rounds.banner import Reading
from r6rounds.rounds import Detection, MatchMap, RoundEvent

TILE = (626, 352)                       # (largura, altura) da tela da grade de 5 nos trechos de maio


def _round(n, t, result="W", cause="objetivo", side="DEF", reason="", objective=(None, "defuse")):
    ev = RoundEvent(t_start=t, t_end=t + 3, round_no=n, result=result, how="", confidence=1.0)
    if reason:
        ev.readings.append(Detection(t, Reading(n, result, 1.0, f"{result} ROUND {n}", reason_text=reason)))
    ev.cause, ev.side = cause, side
    ev.kills = KF.RoundKills(objective=objective)
    return ev


def _reads(text, tiles=(0, 1), t0=605.0, n=2, marca=0.7, telas_marca=2, watching=True):
    """``n`` leituras do card em cada tela de ``tiles``, no mesmo quadro (de 0,5 em 0,5 s)."""
    return [{"t": t0 + 0.5 * i, "tela": tela, "marca": marca, "telas_marca": telas_marca,
             "watching": ["WATCHING", 0.97] if watching else None, "texto": text, "nota": 0.9}
            for i in range(n) for tela in tiles]


# --- Quais rounds o watcher olha --------------------------------------------------------------------

def test_the_candidates_are_the_rounds_where_our_defuse_can_get_a_name():
    rounds = [_round(1, 100.0), _round(2, 200.0, side="ATK"), _round(3, 300.0, result="L"),
              _round(4, 400.0, cause="kills"), _round(5, 500.0, cause=None), _round(6, 600.0, side=None),
              _round(7, 700.0, cause="tempo", reason="DEFUSER DISABLED"), _round(8, 800.0, reason="BOMB DISARMED"),
              _round(9, 900.0), _round(10, 1000.0)]
    rounds[8].side_weak = True                      # o lado de um placar só: não é firme
    rounds[9].placeholder = True
    assert RC.grid_candidates([MatchMap(1, rounds, name="Lair")]) == [100.0, 500.0, 700.0]


def test_the_window_after_each_candidate_banner():
    w = RC.GridReplayWatcher(None, [100.0, 110.0, 300.0, 305.0, 500.0], [100.0, 300.0, 500.0])
    assert w._window(100.5) is None and w._window(101.0) == 0 and w._window(109.9) == 0
    assert w._window(110.0) is None and w._window(111.0) is None        # o banner 110 não é candidato
    assert w._window(301.0) == 1 and w._window(305.0) is None           # o banner seguinte corta
    assert w._window(513.9) == 2 and w._window(514.0) is None
    # a cauda: só o candidato cuja janela passa do fim do trecho
    assert w.tail_until(101.0) == 110.0 and w.tail_until(301.0) == 305.0 and w.tail_until(501.0) == 514.0
    assert w.tail_until(115.0) is None and w.tail_until(99.0) is None


# --- O watcher (com o OCR de mentira) --------------------------------------------------------------

@pytest.fixture
def fake_ocr(monkeypatch):
    """Marca e card de mentira: a nota da marca vem do primeiro pixel da tela (x 100 = 1,00) e o
    card diz o que ``state["texto"]`` manda."""
    state = {"texto": "Atom.100T", "watching": True, "finds": 0}

    def mark(tile, place=None):
        return float(tile[0, 0, 0]) / 100.0, (1.0, 1400.0, 250.0)

    def find(reader, tile):
        state["finds"] += 1
        return [300.0, 810.0, 430.0, 834.0, 24.0]

    def read(reader, tile, card):
        return (["WATCHING", 0.97] if state["watching"] else None), state["texto"], 0.9, np.zeros((60, 270), np.uint8)

    monkeypatch.setattr(RC, "mark_score", mark)
    monkeypatch.setattr(RC, "find_card", find)
    monkeypatch.setattr(RC, "read_card", read)
    return state


def _tile(score, size=TILE):
    tile = np.zeros((size[1], size[0], 3), np.uint8)
    tile[0, 0, 0] = int(round(score * 100))
    return tile


def _frame(w, t, scores, size=TILE):
    for i, s in enumerate(scores):
        w.look(t, _tile(s, size), i)
    w.end_frame()


def test_the_card_is_read_only_with_the_mark_in_two_tiles_of_the_same_frame(fake_ocr):
    w = RC.GridReplayWatcher(object(), [600.0], [600.0])
    _frame(w, 599.0, [0.8, 0.8, 0.8])                   # antes do banner: nem olha
    _frame(w, 603.0, [0.8, 0.5, 0.3])                   # a marca numa tela só
    _frame(w, 603.5, [0.59, 0.59, 0.59])                # abaixo de GRID_MIN
    assert w.read == 0 and w.window == 6 and fake_ocr["finds"] == 0
    assert w.marks == [[603.0, 0, 0.8], [603.0, 1, 0.5], [603.5, 0, 0.59], [603.5, 1, 0.59], [603.5, 2, 0.59]]
    _frame(w, 604.0, [0.8, 0.62, 0.3])
    got = w.to_dict()
    assert [(r["tela"], r["marca"], r["telas_marca"]) for r in got["leituras"]] == [(0, 0.8, 2), (1, 0.62, 2)]
    assert got["detector"] == 2 and got["candidatos"] == [600.0] and got["quadros"] == 12
    json.dumps(got)                                                     # vai para o leituras.json.gz
    # o card de cada tela é achado uma vez e lido até GRID_STOP_SAME vezes por replay
    for i in range(6):
        _frame(w, 604.5 + 0.5 * i, [0.8, 0.8, 0.3])
    assert fake_ocr["finds"] == 2 and w.read == 2 * RC.GRID_STOP_SAME
    # o replay do round seguinte lê de novo, sem procurar o card de novo
    w2 = RC.GridReplayWatcher(object(), [600.0, 700.0], [600.0, 700.0])
    w2.tiles = {0: {"card": [1, 2, 3, 4, 20.0], "tam": TILE}, 1: {"card": [1, 2, 3, 4, 20.0], "tam": TILE}}
    _frame(w2, 703.0, [0.8, 0.8])
    assert w2.read == 2 and fake_ocr["finds"] == 2


def test_only_the_tiles_of_the_grid_are_looked_at(fake_ocr):
    w = RC.GridReplayWatcher(object(), [600.0], [600.0])
    for size in ((1916, 1076), (944, 530), (626, 290), (626, 600), (400, 352)):
        w.look(603.0, _tile(0.8, size), 0)
        w.look(603.0, _tile(0.8, size), 1)
        w.end_frame()
    # a tela cheia, a tela baixa e as caixas tortas não; a grade de 4 telas (944x530), sim
    assert w.frames == 2 and w.read == 2 and set(w.tiles) == {0, 1} and w.tiles[0]["tam"] == (944, 530)
    # a tela muda de tamanho: o card é procurado de novo
    _frame(w, 604.0, [0.8, 0.8])
    assert w.tiles[0]["tam"] == TILE and fake_ocr["finds"] == 4


def test_a_learned_card_that_stops_saying_watching_is_found_again(fake_ocr):
    w = RC.GridReplayWatcher(object(), [600.0], [600.0])
    fake_ocr["watching"] = False
    for i in range(3):
        _frame(w, 603.0 + 0.5 * i, [0.8, 0.8])
    # 2 leituras seguidas sem "WATCHING": o card da tela é esquecido e o detector procura de novo
    assert w.read == 6 and fake_ocr["finds"] == 4
    assert all(r["watching"] is None for r in w.records)


def test_no_candidate_no_cost_and_errors_never_break_the_feed(fake_ocr, monkeypatch):
    w = RC.GridReplayWatcher(object(), [600.0], [])
    _frame(w, 603.0, [0.8, 0.8])
    assert (w.frames, w.window, w.read, w.seconds) == (0, 0, 0, 0.0) and w.crop_arrays() is None
    w = RC.GridReplayWatcher(None, [600.0], [600.0])        # sem o OCR: só a triagem
    _frame(w, 603.0, [0.8, 0.8])
    assert w.read == 0 and len(w.marks) == 2

    def boom(*_a, **_k):
        raise ValueError("quebrou")

    w = RC.GridReplayWatcher(object(), [600.0], [600.0])
    monkeypatch.setattr(RC, "read_card", boom)
    _frame(w, 603.0, [0.8, 0.8])
    monkeypatch.setattr(RC, "mark_score", boom)
    _frame(w, 603.5, [0.8, 0.8])
    got = w.to_dict()
    assert got["erros"] == 3 and got["erro"] == "ValueError: quebrou"


def test_the_card_crops_go_to_the_replay_cards_file(fake_ocr, tmp_path):
    w = RC.GridReplayWatcher(object(), [600.0], [600.0])
    _frame(w, 603.0, [0.8, 0.8])
    w.crops[1] = (1, np.full((50, 240), 7, np.uint8), w.crops[1][2])    # telas com cards de tamanhos diferentes
    cards = w.crop_arrays()
    assert cards["grade_cartoes"].shape == (2, 60, 270) and cards["grade_tamanho"].tolist() == [[60, 270], [50, 240]]
    assert cards["grade_leitura"].tolist() == [0, 1] and cards["grade_origem"].shape == (2, 2)
    assert cards["grade_cartoes"][1, :50, :240].min() == 7 and cards["grade_cartoes"][1, 50:].max() == 0
    readings.save(tmp_path, {"formato": 1, readings.REPLAY_CROPS_KEY: cards})
    back = readings.load_replay_cards(tmp_path)
    assert set(back) == set(readings.REPLAY_GRID_FIELDS)
    assert all(np.array_equal(back[k], cards[k]) for k in readings.REPLAY_GRID_FIELDS)


# --- A decisão -----------------------------------------------------------------------------------------

def test_the_name_needs_three_reads_from_two_tiles_and_no_other_of_ours():
    def who(reads, died=()):
        return RC.grid_defuser(reads, 600.0, 614.0, set(died))

    assert who(_reads("Atom.100T", (0, 1), n=2)) == ("Atom", "pelo card WATCHING do replay na grade (4 de 4 leituras, 2 telas)")
    assert who(_reads("Atom.100T", (0,), n=3))[0] is None                  # uma tela só
    assert who(_reads("Atom.100T", (0,), n=3)) == (None, "replay (grade): leituras divididas ou poucas (Atom 3 em 1 tela)")
    assert who(_reads("Atom.100T", (0, 1), n=1))[0] is None                # 2 leituras
    assert who(_reads("Atom.100T", (0, 1, 2), n=1))[0] == "Atom"           # 3 leituras de 3 telas
    # outro dos nossos lido, mesmo uma vez: "?"
    assert who(_reads("Atom.100T", (0, 1, 2), n=3) + _reads("Kason.100T", (3,), n=1)) == (
        None, "replay (grade): leituras divididas ou poucas (Atom 9 em 3 telas, Kason 1 em 1 tela)")
    # adversário: a fração
    assert who(_reads("Atom.100T", (0, 1), n=2) + _reads("Fultz.DZ", (2,), n=1))[0] == "Atom"       # 4 de 5
    assert who(_reads("Atom.100T", (0, 1, 2), n=1) + _reads("Fultz.DZ", (3,), n=1))[0] is None      # 3 de 4
    assert who(_reads("Fultz.DZ", (0, 1), n=2)) == (None, "replay (grade): nick de adversário")
    assert who([]) == (None, "replay (grade) não visto")
    # o nosso mal lido não conta como adversário (M80 5/26 Fortress round 3, a tela do GMZ)
    assert RC.near_ours("Hotaneoa.1ooY") and RC.near_ours("Hotancolid.M80") and not RC.near_ours("Fultz.DZ")
    assert who(_reads("Hotancold.100T", (0, 1), n=2) + _reads("Hotaneoa.1ooY", (2, 3), n=2))[0] == "Hotancold"
    # ... mas só ele mesmo: o texto parecido com OUTRO dos nossos conta como adversário (quase todo nick
    # curto com tag lembra um dos 5 com essa folga: "Kasper.SR", "Gaz.DZ", "Aton.SR", "Adam.SSG")
    assert RC.near_ours("Hotaneoa.1ooY", "Hotancold") and not RC.near_ours("Hotaneoa.1ooY", "Atom")
    assert RC.near_ours("Aton.SR", "Atom") and not RC.near_ours("Kasper.SR", "Atom")
    assert all(RC.near_ours(t) and not RC.near_ours(t, "Atom") for t in ("Kasper.SR", "Gaz.DZ", "Bacon.SR"))
    assert who(_reads("Atom.100T", (0, 1, 2), n=1) + _reads("Kasper.SR", (3,), n=1)) == (
        None, "replay (grade): leituras divididas ou poucas (Atom 3 em 3 telas, outros 1)")      # 3 de 4
    assert who(_reads("Atom.100T", (0, 1), n=2) + _reads("Gaz.DZ", (2,), n=1))[0] == "Atom"          # 4 de 5
    assert who(_reads("Kasper.SR", (0, 1), n=2)) == (None, "replay (grade) não visto")   # a nota, sem nenhum nosso
    # só a leitura que vale: a marca da tela, as 2 telas no quadro e a linha "WATCHING"
    assert who(_reads("Atom.100T", (0, 1), n=2, marca=0.59))[0] is None
    assert who(_reads("Atom.100T", (0, 1), n=2, telas_marca=1))[0] is None
    assert who(_reads("Atom.100T", (0, 1), n=2, watching=False))[0] is None
    assert who(_reads("Atom.100T", (0, 1), n=2, t0=590.0))[0] is None      # antes do banner
    assert who(_reads("Atom.100T", (0, 1), n=2), died={"Atom"}) == (None, "replay (grade): Atom, mas ele morreu no feed")


def _decided(round2, reads, banner_next=900.0):
    rounds = [_round(1, 300.0, cause="kills", objective=()), round2, _round(3, banner_next, cause="kills", objective=())]
    m = MatchMap(1, rounds, name="Lair")
    RC.apply_grid([m], None if reads is None else {"versao": 1, "leituras": reads})
    return round2.kills.objective, round2.kills.objective_note


def test_only_our_unnamed_defuse_on_firm_defense_gets_the_name():
    atom = _reads("Atom.100T", (0, 1, 2), n=2)
    assert _decided(_round(2, 600.0), atom) == (("Atom", "defuse"), "pelo card WATCHING do replay na grade (6 de 6 leituras, 3 telas)")
    # o round de ATAQUE ganho pelo nosso plant: o replay mostra outro jogador (Falcons 5/5 Border
    # round 8: o Atom plantou, o replay mostra o Hotancold). Fica como está
    hot = _reads("Hotancold.M80", (0, 1, 2), n=2)
    assert _decided(_round(2, 600.0, side="ATK", objective=(None, "plant")), hot) == ((None, "plant"), "")
    assert _decided(_round(2, 600.0, side="ATK", objective=("Atom", "plant")), hot) == (("Atom", "plant"), "")
    # lado não lido ou de um placar só, round perdido: nada (a tela única aceita o lado não lido)
    weak = _round(2, 600.0)
    weak.side_weak = True
    for ev in (_round(2, 600.0, side=None), weak, _round(2, 600.0, result="L")):
        assert _decided(ev, atom) == ((None, "defuse"), "")
    # nunca troca um nome: com o mesmo nome ou com outro, só a nota
    assert _decided(_round(2, 600.0, objective=("Kason", "defuse")), atom) == (
        ("Kason", "defuse"), "conferir: o replay dá o Atom, pelo card WATCHING do replay na grade (6 de 6 leituras, 3 telas)")
    assert _decided(_round(2, 600.0, objective=("Kason", "defuse")), _reads("Atom.100T", (0,), n=3)) == (("Kason", "defuse"), "")
    assert _decided(_round(2, 600.0, objective=("Atom", "defuse")), atom) == (
        ("Atom", "defuse"), "confirmado pelo card WATCHING do replay na grade (6 de 6 leituras, 3 telas)")
    # a nota de antes (o dono da tela verificado) continua, com a do replay depois
    ev = _round(2, 600.0)
    ev.kills.objective_note = "tela 3: dono Atom pelo card da escolha de operador"
    assert _decided(ev, _reads("Atom.100T", (0,), n=3)) == (
        (None, "defuse"), "tela 3: dono Atom pelo card da escolha de operador; "
                          "replay (grade): leituras divididas ou poucas (Atom 3 em 1 tela)")
    # o banner seguinte antes do fim do replay corta a janela
    assert _decided(_round(2, 600.0), atom, banner_next=604.0)[0] == (None, "defuse")


def test_without_the_readings_nothing_changes():
    atom = _reads("Atom.100T", (0, 1, 2), n=2)
    for reads in (None, []):
        assert _decided(_round(2, 600.0), reads) == ((None, "defuse"), "")
    assert _decided(_round(2, 600.0), atom)[0] == ("Atom", "defuse")
    m = MatchMap(1, [_round(2, 600.0)], name="Lair")
    RC.apply_grid([m], {"versao": 1, "candidatos": [600.0], "leituras": atom})
    line = RC.grid_summary([m], {"versao": 1, "candidatos": [600.0], "marcas": [[603.0, 0, 0.7]] * 6,
                                 "janela": 50, "lidos": 6, "detector": 3, "cauda": 13.0, "segundos": 9.0,
                                 "leituras": atom})
    assert line == ("1 rounds candidatos, 6 telas com a marca em 50 olhadas, 6 cards lidos (3 buscas do card, "
                    "13 s de vídeo a mais, 9 s); nome de quem desativou em 1 de 1 rounds de desativação sem nome")
    m = MatchMap(1, [_round(2, 600.0, objective=("Kason", "defuse"))], name="Lair")
    RC.apply_grid([m], {"versao": 1, "leituras": atom})
    assert RC.grid_summary([m], {"versao": 1, "leituras": atom}).endswith(
        "nome de quem desativou em 0 de 0 rounds de desativação sem nome; o replay dá outro nome em 1")


# --- Na passada do kill feed da grade -----------------------------------------------------------------

class _Grid:
    """Rastreador de mentira: 3 telas da grade de 5 em todo quadro."""
    RECTS = [(10, 180, 626, 352), (648, 180, 626, 352), (1284, 180, 626, 352)]

    def update(self, frame):
        return [SimpleNamespace(rect=r) for r in self.RECTS]


def test_the_kill_feed_pass_is_the_same_with_and_without_the_grid_watcher(monkeypatch, fake_ocr):
    """Com e sem o ``GridReplayWatcher``: as mesmas linhas e os mesmos registros (o watcher só lê
    cópias). O replay do último round do trecho (a janela dele acaba 1 s depois do banner) sai dos
    quadros a mais (``_replay_tail``), só para o watcher; sem candidato, nenhum quadro a mais."""
    from r6rounds import video

    decoded = []
    rng = np.random.default_rng(5)
    base = rng.integers(40, 90, (1080, 1920, 3), dtype=np.uint8)

    def picture(t):
        frame = base.copy()
        for x, y, _, _ in _Grid.RECTS:          # a "marca" (o 1º pixel de cada tela) no replay
            frame[y, x, 0] = 80 if 603.0 <= t < 609.0 else 30
        return frame

    def iter_frames(path, fps, *, start=None, end=None, **_):
        t = start
        while t < end - 1e-6:
            decoded.append(round(t, 2))
            yield t, picture(t)
            t += 1 / fps

    monkeypatch.setattr(video, "iter_frames", iter_frames)

    def run(watcher, segment):
        decoded.clear()
        search = KF.KillFeedSearch("x.mp4", max_height=1080, make_tracker=lambda f: _Grid(), log=lambda *_: None,
                                   grid_replay=watcher)
        search.run([segment])
        return KF.to_readings(search), list(decoded)

    without, frames = run(None, (590.0, 615.0))
    got, frames2 = run(RC.GridReplayWatcher(object(), [600.0], [600.0]), (590.0, 615.0))
    grid = got.pop("replay_grade")
    assert got == without and frames2 == frames
    assert grid["lidos"] == 3 * RC.GRID_STOP_SAME and grid["cauda"] == 0.0
    assert {RC.card_player(r["texto"])[0] for r in grid["leituras"]} == {"Atom"}
    # o trecho acaba 1 s depois do banner (o último round do trecho): o replay sai da cauda
    without, frames = run(None, (590.0, 601.0))
    got, frames2 = run(RC.GridReplayWatcher(object(), [600.0], [600.0]), (590.0, 601.0))
    grid = got.pop("replay_grade")
    assert got == without and frames2[:len(frames)] == frames and frames2[len(frames):][-1] == 613.5
    assert grid["lidos"] == 3 * RC.GRID_STOP_SAME and grid["cauda"] == 13.0
    # sem candidato: nenhum quadro a mais, nada lido, e a chave diz que o replay foi procurado
    got, frames2 = run(RC.GridReplayWatcher(object(), [600.0], []), (590.0, 601.0))
    grid = got.pop("replay_grade")
    assert got == without and frames2 == frames and grid["quadros"] == 0 and grid["candidatos"] == []
    # live de uma tela só: a chave não vai para as leituras
    search = KF.KillFeedSearch("x.mp4", max_height=1080, make_tracker=None,
                               grid_replay=RC.GridReplayWatcher(object(), [600.0], [600.0]))
    search.frame_w = 1920
    full = search._feed((0, 0, 1920, 1080), 0.0)
    full.frames = 10
    assert "replay_grade" not in KF.to_readings(search)


class _Rects:
    """Rastreador de mentira com as caixas dadas em todo quadro."""

    def __init__(self, rects):
        self.rects = rects

    def update(self, frame):
        return [SimpleNamespace(rect=r) for r in self.rects]


def test_the_tail_is_decoded_only_with_two_tiles_the_watcher_looks_at(monkeypatch, fake_ocr):
    """A cauda (``_replay_tail``) só decodifica o vídeo depois do trecho se pelo menos
    ``GRID_FRAME_TILES`` telas do último quadro passam no filtro de tamanho do watcher (``eligible``):
    numa grade de 3 telas baixas (944x250, com painéis) ou com uma tela só da grade, a marca nunca vale
    em 2 telas e os 13 s de vídeo por round candidato seriam decodificados à toa."""
    from r6rounds import video

    decoded = []
    gray = np.full((1080, 1920, 3), 60, np.uint8)

    def iter_frames(path, fps, *, start=None, end=None, **_):
        t = start
        while t < end - 1e-6:
            decoded.append(round(t, 2))
            yield t, gray
            t += 1 / fps

    monkeypatch.setattr(video, "iter_frames", iter_frames)

    def run(rects):
        decoded.clear()
        watcher = RC.GridReplayWatcher(object(), [600.0], [600.0])
        search = KF.KillFeedSearch("x.mp4", max_height=1080, make_tracker=lambda f: _Rects(rects),
                                   log=lambda *_: None, grid_replay=watcher)
        search.run([(590.0, 601.0)])
        return len(decoded), watcher.tail_s

    plain = 22                                          # 590 a 601 s, 2 quadros por segundo
    assert RC.GridReplayWatcher.eligible(626, 352) and RC.GridReplayWatcher.eligible(944, 530)
    assert not RC.GridReplayWatcher.eligible(944, 250) and not RC.GridReplayWatcher.eligible(400, 352)
    assert not RC.GridReplayWatcher.eligible(480, 270) and not RC.GridReplayWatcher.eligible(1280, 720)
    # caixas tortas (nem viram tela do kill feed), telas 16:9 baixas (grade de muitas telas) ou uma
    # tela só que o watcher olha: nenhum quadro a mais
    assert run([(0, 100, 944, 250), (960, 100, 944, 250), (0, 400, 944, 250)]) == (plain, 0.0)
    assert run([(0, 100, 480, 270), (480, 100, 480, 270), (960, 100, 480, 270)]) == (plain, 0.0)
    assert run([(10, 180, 626, 352), (0, 700, 480, 270)]) == (plain, 0.0)
    n, tail = run([(10, 180, 626, 352), (648, 180, 626, 352)])
    assert n > plain and tail == 13.0


def test_the_card_detector_has_a_ceiling_per_tile_and_per_video(fake_ocr, monkeypatch):
    """O detector do OCR (1 a 4 s por chamada) é chamado no máximo ``GRID_FIND_PER_TILE`` vezes por
    tela e por replay, e ``GRID_FIND_TOTAL`` no vídeo inteiro, mesmo sem nunca achar o card."""
    calls = []
    monkeypatch.setattr(RC, "find_card", lambda reader, tile: calls.append(1))
    assert (RC.GRID_FIND_PER_TILE, RC.GRID_FIND_TOTAL) == (3, 60)
    w = RC.GridReplayWatcher(object(), [600.0], [600.0])
    for i in range(10):
        _frame(w, 602.0 + 0.5 * i, [0.8, 0.8])
    assert len(calls) == 2 * RC.GRID_FIND_PER_TILE and w.read == 0
    calls.clear()
    banners = [100.0 * k for k in range(1, 31)]          # 30 replays x 2 telas x 3 = 180 chamadas sem o teto
    w = RC.GridReplayWatcher(object(), banners, banners)
    for b in banners:
        for i in range(4):
            _frame(w, b + 2.0 + 0.5 * i, [0.8, 0.8])
    assert len(calls) == RC.GRID_FIND_TOTAL and w.to_dict()["detector"] == RC.GRID_FIND_TOTAL


CASES = Path(__file__).parent / "objetivo_reais"


def test_the_analysis_of_a_new_video_watches_the_grid_replay_and_names_like_the_replay(monkeypatch):
    """A análise de um vídeo novo (``analyze.read_kills``, com a passada do vídeo trocada pelo que ela
    gravaria) passa o ``GridReplayWatcher`` ao kill feed, com os rounds candidatos e o banner de todos,
    e dá o mesmo objetivo que a refação (``readings.replay``) das leituras com ``kills.replay_grade``:
    Falcons 5/5 Lair round 9, o GMZ pelo replay da grade."""
    import copy

    from r6rounds import analyze, feedmsg
    from r6rounds.video import VideoSource

    data = readings.load(CASES / "falcons_5_5.json.gz")

    def objectives(maps):
        return {(m.name, ev.round_no): (ev.kills.objective, ev.kills.objective_note) if ev.kills else None
                for m in maps for ev in m.rounds}

    replayed = objectives(readings.replay(copy.deepcopy(data)))
    assert replayed[("Lair", 9)] == (("GMZ", "defuse"), "pelo card WATCHING do replay na grade (15 de 15 leituras, 5 telas)")
    bare = copy.deepcopy(data)
    del bare["kills"]
    maps = readings.replay(bare)                        # os rounds montados, sem os kills
    made = {}

    class Search:                                       # a passada do kill feed, sem vídeo
        def __init__(self, path, **kwargs):
            made.update(kwargs)
            self.seconds, self.frame_w = 0.0, 1920
            self.cards, self.replay, self.grid_replay = kwargs.get("cards"), kwargs.get("replay"), kwargs.get("grid_replay")
            self.tab = SimpleNamespace(frames=0)

        def run(self, todo):
            return KF.from_readings(data["kills"])

    monkeypatch.setattr(analyze, "probe", lambda path: (1920, 1080, 30.0))
    monkeypatch.setattr(KF, "KillFeedSearch", Search)
    monkeypatch.setattr(KF, "to_readings", lambda search: copy.deepcopy(data["kills"]))
    monkeypatch.setattr(KF, "single_screen", lambda telas, w: False)
    monkeypatch.setattr(KF, "line_crops", lambda search: {"recortes": []})
    monkeypatch.setattr(feedmsg, "message_lines", lambda crops, which=None: data["kills"].get("mensagens"))
    logged = []
    stats = analyze.ScanStats(readings={})
    analyze.read_kills(VideoSource(path=Path("x.mp4"), title="x"), analyze.Options(), maps, stats,
                       log=logged.append, reader=object())
    watcher = made.get("grid_replay")
    assert isinstance(watcher, RC.GridReplayWatcher)
    assert watcher.candidates == RC.grid_candidates(readings.replay(copy.deepcopy(bare)))
    lair9 = next(ev for m in maps if m.name == "Lair" for ev in m.rounds if ev.round_no == 9)
    assert lair9.t_start in watcher.candidates
    assert watcher.banners == sorted(ev.t_start for m in maps for ev in list(m.rounds) + list(m.discarded)
                                     if not ev.placeholder)
    assert objectives(maps) == replayed
    assert any(line.startswith("  Replay (grade): ") for line in logged)


# --- Recortes reais -------------------------------------------------------------------------------

GRADE_MAIO = Path(__file__).parent / "data" / "replay_grade_maio.npz"
WEIBO, FALCONS_B8 = 0, 1                # os casos do arquivo


@pytest.fixture(scope="module")
def reader():
    from r6rounds.banner import BannerReader

    return BannerReader()


def _frames(case: int) -> dict[float, dict[int, np.ndarray]]:
    """Os quadros do caso refeitos com os recortes: cada tela num fundo preto do tamanho dela, com a
    marca e o card no lugar (a nota da marca sai a mesma da tela inteira, 0,58 a 0,80)."""
    z = np.load(GRADE_MAIO)
    frames: dict[float, dict[int, np.ndarray]] = {}
    for n in np.flatnonzero(z["caso"] == case):
        w, h = (int(v) for v in z["tela_tam"][n])
        tile = frames.setdefault(float(z["t"][n]), {}).setdefault(int(z["tela"][n]), np.zeros((h, w, 3), np.uint8))
        ch, cw = (int(v) for v in z["tamanho"][n])
        x, y = (int(v) for v in z["origem"][n])
        tile[y:y + ch, x:x + cw] = z["recortes"][n][:ch, :cw]
    return frames


def _watch(reader, case: int, banner: float):
    watcher = RC.GridReplayWatcher(reader, [banner], [banner])
    for t, tiles in sorted(_frames(case).items()):
        for index, tile in sorted(tiles.items()):
            watcher.look(t, tile, index)
        watcher.end_frame()
    return watcher.to_dict()


def test_real_grid_replay_gives_the_defuser_and_the_frame_before_it_gives_nothing(reader):
    """Weibo 5/6 Lair round 11 (o Atom desativou; a tela dele não estava na grade): o replay passa
    nas 5 telas. O quadro de antes do replay (+1 s do banner) tem a marca abaixo de 0,45 em todas e
    não lê nenhum card."""
    out = _watch(reader, WEIBO, 9.0)
    assert out["janela"] == out["quadros"] == 20 and "erros" not in out          # 4 quadros x 5 telas
    assert not [r for r in out["leituras"] if r["t"] < 18.0]
    assert not [m for m in out["marcas"] if m[0] < 18.0]           # nenhuma com GRID_KEEP (0,25 a 0,41)
    reads = out["leituras"]
    assert len(reads) >= 6 and len({r["tela"] for r in reads}) >= 3
    # a linha "WATCHING" como o programa a reconhece: o OCR do instalador (1.2.3) lê "WATCHING:" numa tela
    assert all(r["watching"] and RC.is_watching(r["watching"][0]) for r in reads)
    who, note = RC.grid_defuser(reads, 9.0, 23.0)
    assert who == "Atom" and note.startswith("pelo card WATCHING do replay na grade")
    # no round, pela conta de quem desativou
    rounds = [_round(10, 0.0, cause="kills", objective=()), _round(11, 9.0), _round(12, 60.0, cause="kills", objective=())]
    RC.apply_grid([MatchMap(1, rounds, name="Lair")], out)
    assert rounds[1].kills.objective == ("Atom", "defuse")


def test_real_grid_replay_of_an_attack_round_shows_another_player_and_stays_unnamed(reader):
    """Falcons 5/5 Border round 8 (round de ataque ganho pelo plant do Atom): o replay do fim do
    round mostra o Hotancold. A leitura em si sai certa, mas round de ataque não usa o replay: o
    "?" fica "?"."""
    out = _watch(reader, FALCONS_B8, 22.0)
    reads = out["leituras"]
    assert len(reads) >= 6 and len({r["tela"] for r in reads}) >= 2
    assert RC.grid_defuser(reads, 22.0, 36.0)[0] == "Hotancold"
    rounds = [_round(7, 0.0, cause="kills", objective=()),
              _round(8, 22.0, side="ATK", objective=(None, "plant")),
              _round(9, 80.0, cause="kills", objective=())]
    RC.apply_grid([MatchMap(1, rounds, name="Border")], out)
    assert rounds[1].kills.objective == (None, "plant") and rounds[1].kills.objective_note == ""
    # e num round de desativação no DEF, o mesmo replay daria o Hotancold
    rounds[1] = _round(8, 22.0)
    RC.apply_grid([MatchMap(1, rounds, name="Border")], out)
    assert rounds[1].kills.objective == ("Hotancold", "defuse")


def test_real_grid_replay_in_one_tile_only_is_not_read(reader):
    """Com a marca numa tela só (as outras sem a tela no quadro), nenhum card é lido: o mesmo replay
    em pelo menos 2 telas é a prova de que é o replay, e não uma tela qualquer."""
    watcher = RC.GridReplayWatcher(reader, [9.0], [9.0])
    for t, tiles in sorted(_frames(WEIBO).items()):
        watcher.look(t, tiles[0], 0)
        watcher.end_frame()
    out = watcher.to_dict()
    assert out["leituras"] == [] and len([m for m in out["marcas"] if m[2] >= RC.GRID_MIN]) == 3
