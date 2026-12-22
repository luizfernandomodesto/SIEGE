"""A bomb do round lida na tela (``bombsite``): a faixa "OBJECTIVE LOCATION" embaixo dos cards da escolha de
operador (defesa) e o aviso "BOMBS FOUND" no meio de todas as telas (ataque), como o analista ensinou (22/12)."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest

from r6rounds import bombsite as B
from r6rounds import readings
from r6rounds.rounds import MatchMap, RoundEvent
from r6rounds.video import VideoSource

HERE = Path(__file__).parent
DATA = HERE / "data" / "bomba_telas.npz"
# Pedaços pequenos de telas (JPEG; os dois exemplos do analista, sem perda): da defesa, a faixa das plaquinhas e do
# "OBJECTIVE LOCATION", em telas de 416 a 1916 px de largura (a de 611 é o exemplo dele); do ataque, o meio da tela
# (o exemplo dele, com a tela daltônica laranja, e dois avisos do TL 11/3 Lair). O nome certo é o das salas escritas
# na própria tela. "" = sem bomb: a escolha de operador do ataque (os pontos de entrada no lugar da faixa) e o aviso
# "YOUR TEAM DROPPED THE DEFUSER", no mesmo lugar do "BOMBS FOUND" e também com um losango amarelo.


def _cases() -> list[tuple[str, str, str, str]]:
    with np.load(DATA) as z:
        return [tuple(c.split("|")) for c in z["casos"]]


def _tile(name: str) -> np.ndarray:
    """A tela no tamanho original, preta fora do pedaço gravado."""
    with np.load(DATA) as z:
        h, w, y0, x0 = (int(v) for v in z[name + "_geo"])
        part = cv2.imdecode(z[name], cv2.IMREAD_COLOR)
    tile = np.zeros((h, w, 3), np.uint8)
    tile[y0:y0 + part.shape[0], x0:x0 + part.shape[1]] = part
    return tile


CASES = _cases()


def _name(tile, place, map_name) -> str | None:
    got = B.read(tile, place)
    if got is None:
        return None
    run = [place, 0, 0.0, 0.0, 1, tile.shape[1], [int(round(100 * v)) for v in got]]
    return B._site(run, B.molds()[place][0], B.labels_of(map_name))


@pytest.mark.parametrize("name, place, map_name, truth", CASES, ids=[f"{c[0]}-{c[1]}-{c[3] or 'nada'}" for c in CASES])
def test_reads_the_bomb_on_real_screens(name, place, map_name, truth):
    tile = _tile(name)
    assert (_name(tile, place, map_name) or "") == truth
    # o outro lugar da mesma tela não mostra nada
    other = B.CENTER if place == B.BOTTOM else B.BOTTOM
    assert _name(tile, other, map_name) is None


def test_the_small_screen_of_the_analyst_example_reads_smaller_too():
    """O exemplo da defesa (tela de 611 px) reduzido até 460 px continua dando a mesma bomb."""
    name = next(c[0] for c in CASES if c[1] == B.BOTTOM and c[3] == "(Chalet) Bar")
    tile = _tile(name)
    assert tile.shape[1] == 611
    for k in (0.9, 0.8, 0.76):
        small = cv2.resize(tile, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
        assert _name(small, B.BOTTOM, "Chalet") == "(Chalet) Bar"


def test_every_map_of_the_program_has_its_four_bombs():
    from r6rounds.scoreboard import MAPS

    assert set(B.SITES) <= set(MAPS.values())
    for short, sites in B.SITES.values():
        assert len(sites) == 4 and len(set(sites.values())) == 4
    sites = {B.label(short, s) for short, group in B.SITES.values() for s in group}
    assert set(B.molds()[B.CENTER][0]) == sites and set(B.molds()[B.BOTTOM][0]) == sites | {B.RANDOM}


# ------------------------------------------------------------------ a decisão do round

NAMES = {place: B.molds()[place][0] for place in (B.BOTTOM, B.CENTER)}


def _run(place, tile, t0, t1, bomb, n=4, note=70, second=30, w=626):
    notes = [second if name.startswith(bomb[:5]) or name == B.RANDOM else 20 for name in NAMES[place]]
    notes[NAMES[place].index(bomb)] = note
    return [place, tile, t0, t1, n, w, notes]


def _maps(*sides, name="Chalet"):
    """Um mapa com um round a cada 200 s (o banner em 200, 400...)."""
    rounds = []
    for i, side in enumerate(sides, start=1):
        ev = RoundEvent(200.0 * i, 200.0 * i + 3, i, "W", "banner", 0.95)
        ev.side = side
        rounds.append(ev)
    return [MatchMap(1, rounds, name=name)]


def _decide(maps, *runs):
    B.decide(maps, {"nomes": NAMES, "corridas": list(runs)})
    return [ev.bomb for m in maps for ev in m.rounds]


def test_defense_takes_the_last_bomb_shown():
    """O time troca a escolha (ou ela sai do RANDOM): vale a que as telas mostram por último."""
    maps = _maps("DEF", "DEF", "DEF")
    got = _decide(maps, _run("D", 1, 20, 24, B.RANDOM), _run("D", 1, 24.5, 30, "(Chalet) Bar"),
                  _run("D", 2, 20, 31, "(Chalet) Bar"),
                  _run("D", 1, 230, 240, "(Chalet) Garage", n=20), _run("D", 1, 241, 246, "(Chalet) Master", n=9),
                  _run("D", 2, 230, 239, "(Chalet) Garage", n=18), _run("D", 3, 242, 246, "(Chalet) Master"),
                  # só RANDOM: não se sabe qual saiu
                  _run("D", 1, 430, 440, B.RANDOM, n=20))
    assert got == ["(Chalet) Bar", "(Chalet) Master", "?"]


def test_defense_seen_on_one_screen_only_is_a_doubt():
    """CAG 11/4 Villa round 10: a única tela da grade que ainda mostrava a faixa dizia Trophy, e o time acabou no Maps (o
    analista: "poderia ter colocado ?"). Com outra tela mostrando a mesma bomb no fim da escolha, ou na live de uma
    tela só, vale; uma que saiu dela bem antes não confirma o fim."""
    maps = _maps("DEF", "DEF", "DEF", "DEF", "DEF", name="Villa")
    got = _decide(maps, _run("D", 4, 20, 30, "(Villa) Trophy", n=20),
                  _run("D", 4, 220, 230, "(Villa) Trophy", n=20), _run("D", 2, 226, 227, "(Villa) Trophy", n=2),
                  _run("D", 0, 420, 430, "(Villa) Trophy", n=20, w=1920),
                  _run("D", 4, 620, 640, "(Villa) Trophy", n=20), _run("D", 2, 620, 630, "(Villa) Trophy", n=20),
                  _run("D", 4, 820, 820, "(Villa) Trophy", n=1))          # (um quadro solto: nem dúvida)
    assert got == ["?", "(Villa) Trophy", "(Villa) Trophy", "?", ""]
    assert "lida em 2 de 5 rounds, 2 em dúvida (?)" in B.summary(maps)


def test_the_same_screen_with_another_size_is_not_a_second_screen():
    """A grade que muda de tamanho no meio da escolha dá outro número à mesma tela: uma depois da outra, contam como uma."""
    small = _run("D", 4, 20, 26, "(Villa) Trophy", n=13)
    assert _decide(_maps("DEF", name="Villa"), small, _run("D", 9, 26.5, 30, "(Villa) Trophy", n=8, w=470)) == ["?"]
    assert _decide(_maps("DEF", name="Villa"), small, _run("D", 9, 25.5, 30, "(Villa) Trophy", n=8)) == ["(Villa) Trophy"]
    # a tela que volta ao tamanho de antes já não está grande no fim
    big = _run("D", 9, 20, 26, "(Villa) Trophy", n=13, w=1916)
    assert _decide(_maps("DEF", name="Villa"), big, _run("D", 9, 26.5, 30, "(Villa) Trophy", n=8)) == ["?"]


def test_defense_choice_changed_in_the_last_seconds():
    """A escolha é uma só para o time: a tela que saiu dela antes da troca (mesmo a menos de LAST_S, e com muito mais
    quadros) não vota contra as que mostram a bomb nova; se só uma viu a troca, fica a dúvida."""
    old = [_run("D", 1, 20, 40, "(Chalet) Garage", n=40), _run("D", 2, 20, 41, "(Chalet) Garage", n=42)]
    new = [_run("D", 3, 42, 44, "(Chalet) Bar"), _run("D", 4, 42, 44, "(Chalet) Bar")]
    assert _decide(_maps("DEF"), *old, *new) == ["(Chalet) Bar"]
    assert _decide(_maps("DEF"), *old, new[0]) == ["?"]
    # um quadro solto de outra bomb no fim não derruba a que todas mostraram
    assert _decide(_maps("DEF"), *old, _run("D", 3, 42, 42, "(Chalet) Bar", n=1)) == ["(Chalet) Garage"]
    # com o atraso entre as telas, a nova já aparece numas quando as outras ainda mostram a antiga
    for since in (39.0, 40.0, 41.0):
        late = [_run("D", t, since, 44, "(Chalet) Bar", n=7) for t in (3, 4)]
        assert _decide(_maps("DEF"), *old, *late) == ["(Chalet) Bar"]
        assert _decide(_maps("DEF"), *old, late[0]) == ["?"]
    # a troca no último quadro de três telas vale; a tela que discorda desde bem antes não tira o voto das outras
    last = [_run("D", t, 41.5, 41.5, "(Chalet) Bar", n=1) for t in (3, 4, 5)]
    assert _decide(_maps("DEF"), *old, *last) == ["(Chalet) Bar"]
    assert _decide(_maps("DEF"), *old, _run("D", 3, 25, 42, "(Chalet) Bar", n=10)) == ["(Chalet) Garage"]
    # telas que discordam na mesma hora: dúvida
    assert _decide(_maps("DEF"), old[0], _run("D", 3, 20, 40, "(Chalet) Bar", n=30)) == ["?"]


def test_the_bomb_seen_before_a_remake_does_not_count():
    """M80 12/10 Villa round 11: Kitchen na escolha de antes do remake, Basement na do round refeito (lobby e tela de
    abertura no meio). A janela do round começa na abertura, e só o refeito conta."""
    maps = _maps("DEF", "DEF", name="Villa")
    maps[0].rounds[1].t_start, maps[0].rounds[1].t_end = 600.0, 603.0
    maps[0].intro_times = {2: 400.0}
    before = [_run("D", t, 215, 225, "(Villa) Kitchen", n=20) for t in (1, 2, 3, 4)]
    after = [_run("D", t, 415, 425, "(Villa) Basement") for t in (1, 2)]
    assert _decide(maps, *before, *after)[1] == "(Villa) Basement"
    maps[0].rounds[1].bomb = ""
    assert _decide(maps, *before)[1] == ""


def test_the_round_with_the_kills_of_the_redone_one_has_its_bomb_too():
    """5F 5/25 Fortress round 7 (o analista: "se o round foi refeito, nada dele conta"): com os kills do refeito, a bomb
    é a do refeito; a do original não fica nem quando a do refeito não foi lida. Sem os kills do refeito, nada muda."""
    from r6rounds.killfeed import RoundKills

    def maps(redone):
        (match,) = _maps("ATK", "ATK", name="Fortress")
        again = RoundEvent(700.0, 703.0, 1, "W", "banner", 0.95)
        again.redone = 2
        match.discarded = [again]
        match.rounds[1].kills = RoundKills(redone=redone)
        return [match]

    old = [_run("A", t, 300, 304, "(Fortress) Kitchen") for t in (1, 2)]
    new = [_run("A", t, 600, 604, "(Fortress) Office") for t in (1, 2)]
    for redone, runs, want in ((700.0, old + new, "(Fortress) Office"), (700.0, old, ""),
                               (None, old + new, "(Fortress) Kitchen")):
        game, data = maps(redone), {"nomes": NAMES, "corridas": runs}
        B.decide(game, data)
        assert game[0].rounds[1].bomb == "(Fortress) Kitchen"
        B.decide_redone(game, data)
        assert [ev.bomb for ev in game[0].rounds] == ["", want]
    B.decide_redone(maps(700.0), None)


def test_the_bomb_of_the_redone_round_comes_after_what_was_played_in_between():
    """Tryout 5/07 Fortress round 8: o primeiro jogo recriado foi abandonado no round 2, e o refeito que vale é o do
    segundo. A janela começa na última tela de abertura e depois do round descartado no meio; com dois refeitos do mesmo
    round, vale a bomb do que deu os kills."""
    from r6rounds.killfeed import RoundKills, redone_start
    from r6rounds.rounds import ScoreObs

    def game(intros=(), extra=(), redone=900.0):
        (match,) = _maps("ATK", "ATK", name="Fortress")
        again = RoundEvent(900.0, 903.0, 2, "W", "banner", 0.95)
        match.discarded = [RoundEvent(t, t + 3, n, "W", "banner", 0.95) for t, n in extra] + [again]
        for ev in match.discarded:
            ev.redone = 2 if ev is again or ev.round_no == 2 else None
        match.scores = [ScoreObs(t, 1, 0, kind="intro") for t in intros] + [ScoreObs(850.0, 1, 0)]
        match.rounds[1].kills = RoundKills(redone=redone)
        return match

    def bomb(match, *runs):
        B.decide_redone([match], {"nomes": NAMES, "corridas": list(runs)})
        return match.rounds[1].bomb

    left = [_run("A", t, 550, 554, "(Fortress) Kitchen") for t in (1, 2)]
    right = [_run("A", t, 800, 804, "(Fortress) Office") for t in (1, 2)]
    start = lambda match: redone_start(match, match.rounds[1], match.discarded[-1])     # noqa: E731
    assert (start(game()), start(game(intros=(500.0, 700.0))), start(game(extra=[(650.0, 1)]))) == (480.0, 695.0, 653.0)
    for between in ({"intros": (500.0, 700.0)}, {"extra": [(650.0, 1)]}):
        assert bomb(game(**between), *left) == "" and bomb(game(**between), *left, *right) == "(Fortress) Office"
    assert bomb(game(extra=[(600.0, 2)], redone=600.0), *left, *right) == "(Fortress) Kitchen"


def test_attack_needs_the_message_on_the_screens():
    """Round sem o "BOMBS FOUND" fica sem bomb; um quadro solto não vale; duas bombs diferentes também não."""
    maps = _maps("ATK", "ATK", "ATK", "ATK")
    got = _decide(maps, _run("A", 1, 90, 94, "(Chalet) Bar", n=9), _run("A", 3, 90, 94, "(Chalet) Bar", n=8),
                  _run("A", 2, 300, 300, "(Chalet) Garage", n=1),
                  _run("A", 1, 500, 503, "(Chalet) Bar", n=6), _run("A", 2, 520, 523, "(Chalet) Master", n=6))
    assert got == ["(Chalet) Bar", "", "", ""]


def test_the_message_shows_on_all_the_screens_together():
    """Na grade, o aviso numa tela só não vale (um jogador vendo outra partida no intervalo); na live de uma tela só,
    vale. Uma tela fora da hora das outras também não conta."""
    alone = _run("A", 2, 20, 24, "(Chalet) Bar", n=9)
    full = _run("A", 0, 220, 224, "(Chalet) Master", n=9, w=1920)
    late = [_run("A", 1, 420, 424, "(Chalet) Bar", n=9), _run("A", 2, 450, 454, "(Chalet) Bar", n=9)]
    assert _decide(_maps("ATK", "ATK", "ATK"), alone, full, *late) == ["", "(Chalet) Master", ""]


def test_the_side_of_the_round_picks_the_place():
    """No ataque a faixa da defesa não vale (nem o contrário); lado em dúvida: vale a única leitura."""
    runs = [_run("D", tile, 20, 30, "(Chalet) Bar") for tile in (1, 2)]
    center = [_run("A", tile, 230, 234, "(Chalet) Bar") for tile in (1, 2)]
    late = [_run("D", tile, 420, 430, "(Chalet) Bar") for tile in (1, 2)]
    assert _decide(_maps("ATK", "DEF", None), *runs, *center, *late) == ["", "", "(Chalet) Bar"]
    maps = _maps("ATK")
    maps[0].rounds[0].side_weak = True
    assert _decide(maps, *runs) == ["(Chalet) Bar"]
    # lado em dúvida com os dois lugares lidos: a faixa em dúvida não apaga o aviso do ataque, a certa sim
    both = [_run("A", tile, 100, 104, "(Chalet) Master") for tile in (1, 2)]
    assert _decide(_maps(None), runs[0], *both) == ["(Chalet) Master"]
    assert _decide(_maps(None), *runs, *both) == [""]


def test_doubt_leaves_it_empty():
    low = _run("D", 1, 20, 30, "(Chalet) Bar", note=25)
    tie = _run("D", 1, 220, 230, "(Chalet) Bar", note=60, second=58)
    other_map = _run("D", 1, 420, 430, "(Chalet) Bar", note=45)
    other_map[6][NAMES["D"].index("(Lair) Bunks")] = 70
    assert _decide(_maps("DEF", "DEF", "DEF"), low, tie, other_map) == ["", "", ""]
    assert _decide(_maps("DEF", name=None), _run("D", 1, 20, 30, "(Chalet) Bar")) == [""]      # mapa não lido
    assert _decide(_maps("DEF")) == [""]


# ------------------------------------------------------------------ as leituras e a planilha

def test_the_watcher_groups_the_frames_and_never_breaks_the_pass():
    cases = {c[0]: c for c in CASES}
    name = next(k for k, c in cases.items() if c[1] == B.CENTER and c[3] == "(Chalet) Bar")
    tile, empty = _tile(name), np.zeros((352, 626, 3), np.uint8)
    watcher = B.BombWatcher()
    for i in range(12):
        watcher.look(100 + i / 2, tile if 3 <= i <= 8 else empty, 2)
    (run,) = watcher.to_dict()["corridas"]
    assert run[:6] == [B.CENTER, 2, 101.5, 104.0, 6, 629] and all(isinstance(v, int) for v in run[6])
    assert (watcher.frames, watcher.reads, watcher.errors) == (12, 6, 0)
    watcher.look(110.0, np.zeros((352, 626), np.uint8), 2)       # imagem estranha: conta o erro e segue
    assert watcher.errors == 1 and len(watcher.runs) == 1


def test_readings_with_and_without_the_bombs(tmp_path):
    """O leituras.json.gz guarda as leituras e a refação dá a mesma bomb; o de antes (sem "bomba") abre igual."""
    from r6rounds.banner import Reading
    from r6rounds.rounds import Detection, ScoreObs

    detections, scores = [], []
    for i in range(1, 4):
        t = 200.0 * i
        detections += [Detection(t + d, Reading(i, "W", 0.95, "ROUND WON"), tile=0) for d in (0.0, 0.5, 1.0)]
        scores += [ScoreObs(t - 60 + d, i - 1, 0, "Chalet") for d in (0, 5, 10)]
    data = readings.dump(detections, scores, max_rounds=12, lobbies=[], in_lobby=[], start=0.0)
    old = readings.replay(data)
    assert [ev.bomb for m in old for ev in m.rounds] == [""] * sum(len(m.rounds) for m in old)
    data["kills"] = {"bomba": {"nomes": NAMES, "corridas": [_run("D", 1, 230, 240, "(Chalet) Dining"),
                                                            _run("D", 2, 230, 240, "(Chalet) Dining")]}}
    readings.save(tmp_path, data)
    new = readings.replay(readings.load(tmp_path / "leituras.json.gz"))
    assert [ev.bomb for m in new for ev in m.rounds if ev.round_no == 2] == ["(Chalet) Dining"]
    # só a bomb muda
    for a, b in zip([ev for m in old for ev in m.rounds], [ev for m in new for ev in m.rounds]):
        b.bomb = a.bomb
        assert a == b


def test_the_sheet_has_the_bomb_after_the_kill_doubts(tmp_path):
    from r6rounds.report import SHEET_HEADER, read_sheet, sheet_rows, write_sheet

    maps = _maps("DEF", "ATK")
    maps[0].rounds[0].bomb = "(Chalet) Bar"
    assert SHEET_HEADER[-8:-5] == ("Conferir kills", "Bomb", "Link do round")
    source = VideoSource(path=tmp_path / "v.mp4", title="treino")
    assert [r.bomb for r in sheet_rows(maps, source)] == ["(Chalet) Bar", ""]
    write_sheet(maps, tmp_path / "planilha.xlsx", source)
    assert [r.bomb for r in read_sheet(tmp_path / "planilha.xlsx")] == ["(Chalet) Bar", ""]


def test_the_kill_feed_pass_reads_every_screen(tmp_path):
    """A passada do kill feed entrega cada tela ao ``BombWatcher``, na grade e na tela cheia, e o que ele leu vai para
    as leituras; as outras leituras são as mesmas sem ele."""
    from r6rounds import killfeed as KF

    name = next(c[0] for c in CASES if c[1] == B.CENTER and c[3] == "(Chalet) Bar")
    tile = _tile(name)
    full = cv2.resize(tile, (1920, 1080), interpolation=cv2.INTER_CUBIC)
    for image in (tile, full):
        h, w = image.shape[:2]
        got = []
        for bombs in (None, B.BombWatcher()):
            search = KF.KillFeedSearch(tmp_path / "v.mp4", max_height=1080, make_tracker=None, bombs=bombs)
            search.frame_w = 1920
            feed = KF._TileFeed(0, (0, 0, w, h), search.lines)
            search.feeds.append(feed)
            for i in range(4):
                search._read_tile(feed, 50.0 + i / 2, image)
            got.append(KF.to_readings(search))
        assert "bomba" not in got[0]
        (run,) = got[1].pop("bomba")["corridas"]
        assert run[:6] == [B.CENTER, 0, 50.0, 51.5, 4, w]
        assert B._site(run, NAMES[B.CENTER], B.labels_of("Chalet")) == "(Chalet) Bar"
        assert got[0] == got[1]
