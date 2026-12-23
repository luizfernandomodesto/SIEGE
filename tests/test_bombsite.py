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
# "YOUR TEAM DROPPED THE DEFUSER", no mesmo lugar do "BOMBS FOUND" e também com um losango amarelo. Os 3 últimos são da foto
# do analista (23/12, Packer 8/19 Border round 7, 29:17): o aviso que ficou um instante; ``DIM`` é a 4ª tela dela, clara
# demais para o texto ser lido.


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
DIM = "c38"
QUICK = [c[0] for c in CASES if c[2] == "Border" and c[1] == B.CENTER]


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


def test_the_notice_of_the_analyst_photo_is_read_with_one_frame():
    """Packer 8/19 Border round 7 (29:17): "aparece na tela por um rápido período". Um quadro de cada tela basta: as três
    leem Armory no mesmo instante, e a 4ª, que não chega à nota mínima, também a tem na frente."""
    assert len(QUICK) == 3
    watcher = B.BombWatcher()
    for i, name in enumerate([DIM, *QUICK]):
        watcher.look(1757.5, _tile(name), i)
    data = watcher.to_dict()
    sites = [B._site(r, data["nomes"][B.CENTER], B.labels_of("Border")) for r in data["corridas"]]
    assert [r[4] for r in data["corridas"]] == [1] * 4 and sites == [None] + ["(Border) Armory"] * 3
    assert data["nomes"][B.CENTER][int(np.argmax(data["corridas"][0][6]))] == "(Border) Armory"
    maps = _maps("ATK", name="Border")
    maps[0].rounds[0].t_start, maps[0].rounds[0].t_end = 1780.0, 1783.0
    for tiles, want in ((data["corridas"], "(Border) Armory"), (data["corridas"][2:], "(Border) Armory"),
                        (data["corridas"][3:], "?")):
        B.decide(maps, dict(data, corridas=tiles))
        assert maps[0].rounds[0].bomb == want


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


def _decide(maps, *runs, told=(), close=()):
    data = {"nomes": NAMES, "corridas": list(runs)}
    B.decide(maps, dict(data, perto={"trechos": [], "corridas": list(close)}) if close else data, told)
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
                  _run("D", 4, 820, 820, "(Villa) Trophy", n=1))          # (um quadro solto não conta)
    assert got == ["?", "(Villa) Trophy", "(Villa) Trophy", "?", "?"]
    assert 'lida em 2 de 5 rounds, 3 com "?"' in B.summary(maps)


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
    assert _decide(maps, *before)[1] == "?"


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
    for redone, runs, want in ((700.0, old + new, "(Fortress) Office"), (700.0, old, "?"),
                               (None, old + new, "(Fortress) Kitchen")):
        game, data = maps(redone), {"nomes": NAMES, "corridas": runs}
        B.decide(game, data)
        assert game[0].rounds[1].bomb == "(Fortress) Kitchen"
        B.decide_redone(game, data)
        assert [ev.bomb for ev in game[0].rounds] == ["?", want]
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
        assert bomb(game(**between), *left) == "?" and bomb(game(**between), *left, *right) == "(Fortress) Office"
    assert bomb(game(extra=[(600.0, 2)], redone=600.0), *left, *right) == "(Fortress) Kitchen"


def test_attack_needs_the_message_on_the_screens():
    """Round sem o "BOMBS FOUND" sai "?"; um quadro solto de uma tela não vale; duas bombs diferentes também não."""
    maps = _maps("ATK", "ATK", "ATK", "ATK")
    got = _decide(maps, _run("A", 1, 90, 94, "(Chalet) Bar", n=9), _run("A", 3, 90, 94, "(Chalet) Bar", n=8),
                  _run("A", 2, 300, 300, "(Chalet) Garage", n=1),
                  _run("A", 1, 500, 503, "(Chalet) Bar", n=6), _run("A", 2, 520, 523, "(Chalet) Master", n=6))
    assert got == ["(Chalet) Bar", "?", "?", "?"]


def test_two_screens_together_are_enough():
    """O aviso de um instante: um quadro só de duas telas diferentes, a até ``SAME_S`` uma da outra, basta. Uma tela só,
    duas fora de hora, bombs diferentes ou a mesma tela duas vezes não bastam."""
    one = lambda tile, t, bomb="(Chalet) Bar": _run("A", tile, t, t, bomb, n=1, note=47)       # noqa: E731
    assert _decide(_maps("ATK"), one(1, 90), one(3, 90.0 + B.SAME_S)) == ["(Chalet) Bar"]
    for runs in ([one(1, 90)], [one(1, 90), one(3, 91.5)], [one(1, 90), one(3, 90, "(Chalet) Master")],
                 [one(1, 90), one(1, 90.5)]):
        assert _decide(_maps("ATK"), *runs) == ["?"]
    # duas bombs, cada uma em duas telas: dúvida; uma leitura solta de outra, longe dali, não atrapalha
    both = [one(1, 90), one(2, 90), one(3, 90, "(Chalet) Master"), one(4, 90, "(Chalet) Master")]
    assert _decide(_maps("ATK"), *both) == ["?"]
    assert _decide(_maps("ATK"), *both[:2], one(5, 150, "(Chalet) Master")) == ["(Chalet) Bar"]
    # as duas telas juntas não passam por cima do aviso inteiro
    whole = [_run("A", t, 60, 64, "(Chalet) Master", n=9) for t in (1, 2, 3)]
    assert _decide(_maps("ATK"), *both[:2], *whole) == ["(Chalet) Master"]


def test_one_screen_counts_with_the_message_of_the_feed():
    """5F 8/2 Chalet round 12: uma tela só leu Dining, num quadro (nota 0,54), no instante em que "X has found the bombs"
    nasceu no kill feed de 4 telas. A mesma leitura longe da mensagem fica "?" (uma falsa teve nota 0,56)."""
    alone = _run("A", 2, 90, 90, "(Chalet) Dining", n=1, note=54)
    assert _decide(_maps("ATK"), alone) == _decide(_maps("ATK"), alone, told=[[60.0, 60.5]]) == ["?"]
    assert _decide(_maps("ATK"), alone, told=[[90.0, 90.5]]) == _decide(_maps("ATK"), alone, told=[[88.5, 89.0]]) == [
        "(Chalet) Dining"]
    other = _run("A", 3, 90, 90, "(Chalet) Bar", n=1, note=54)
    assert _decide(_maps("ATK"), alone, other, told=[[90.0, 90.5]]) == ["?"]
    assert _decide(_maps("DEF"), alone, told=[[90.0, 90.5]]) == ["?"]


def test_when_the_message_of_the_feed_was_born():
    """``message_times``: a mensagem em duas telas ou mais da grade; na live de uma tela só, a linha lida pelo OCR."""
    lines = [{"t": t, "tela": tile} for t, tile in ((50, 1), (90, 1), (90.5, 2), (91, 3), (200, 1), (200, 1), (300, 1), (303, 2))]
    everything = {"linhas": lines, "mensagens": {"linhas": list(range(8))}}
    assert B.message_times(everything) == [[90, 91]]
    assert B.message_times(everything, [1, 7]) == [] and B.message_times(everything, {1, 2}) == [[90, 90.5]]
    assert B.message_times(dict(everything, bomba={"mensagem": [[1.0, 2.0]]})) == [[1.0, 2.0]]
    assert B.message_times(dict(everything, bomba={"mensagem": []})) == []
    ocr = [[0, 0, "SpiriTz.100T has found the bombs", 0.9], [1, 0, "Kason.100T", 0.9], [4, 1, "hasfoundthebornbs", 0.8]]
    assert B.message_times({"linhas": lines, "ocr": ocr}) == [[50, 50], [200, 200]]
    assert B.message_times(None) == B.message_times({}) == []


def test_the_second_look_only_counts_when_the_first_found_nothing():
    close = [_run("A", t, 90 + t / 10, 90.4, "(Chalet) Bar", n=5) for t in (1, 2)]
    assert _decide(_maps("ATK"), close=close) == ["(Chalet) Bar"]
    first = [_run("A", t, 100, 104, "(Chalet) Master", n=9) for t in (1, 2)]
    assert _decide(_maps("ATK"), *first, close=close) == ["(Chalet) Master"]
    assert _decide(_maps("DEF"), close=close) == ["?"]
    # ela lê todos os quadros: um ou dois soltos, mesmo com a mensagem, não bastam
    alone = lambda n: [_run("A", 1, 90, 90.1, "(Chalet) Bar", n=n)]        # noqa: E731
    assert _decide(_maps("ATK"), close=alone(2), told=[[90.0, 90.5]]) == ["?"]
    assert _decide(_maps("ATK"), close=alone(3), told=[[90.0, 90.5]]) == ["(Chalet) Bar"]
    assert _decide(_maps("ATK"), close=alone(9)) == ["?"]


def test_where_the_second_look_goes():
    """Só nos rounds de ataque sem bomb, em volta da mensagem do feed e das leituras soltas de uma tela."""
    maps = _maps("ATK", "ATK", "DEF", "ATK", None)
    data = {"nomes": NAMES, "corridas": [*(_run("A", t, 90, 94, "(Chalet) Bar", n=9) for t in (1, 2)),
                                         _run("A", 1, 250, 250, "(Chalet) Bar", n=1), _run("A", 1, 700, 700, "(Lair) Bunks")]}
    told = [[90.0, 91.0], [300.0, 300.5], [301.0, 301.5], [500.0, 500.5], [900.0, 900.5]]
    B.decide(maps, data, told)
    assert B.close_spans(maps, data, told) == [(249.0, 251.0), (299.0, 302.5), (899.0, 901.5)]
    assert B.close_spans(maps, data, []) == [(249.0, 251.0)] and B.close_spans(maps, None, told) == []
    many = [[210.0 + 3 * i, 210.0 + 3 * i] for i in range(40)]
    assert len(B.close_spans(maps, data, many)) == B.CLOSE_MAX


def test_the_message_shows_on_all_the_screens_together():
    """Na grade, o aviso numa tela só não vale (um jogador vendo outra partida no intervalo); na live de uma tela só,
    vale. Uma tela fora da hora das outras também não conta."""
    alone = _run("A", 2, 20, 24, "(Chalet) Bar", n=9)
    full = _run("A", 0, 220, 224, "(Chalet) Master", n=9, w=1920)
    late = [_run("A", 1, 420, 424, "(Chalet) Bar", n=9), _run("A", 2, 450, 454, "(Chalet) Bar", n=9)]
    assert _decide(_maps("ATK", "ATK", "ATK"), alone, full, *late) == ["?", "(Chalet) Master", "?"]


def test_the_side_of_the_round_picks_the_place():
    """No ataque a faixa da defesa não vale (nem o contrário); lado em dúvida: vale a única leitura."""
    runs = [_run("D", tile, 20, 30, "(Chalet) Bar") for tile in (1, 2)]
    center = [_run("A", tile, 230, 234, "(Chalet) Bar") for tile in (1, 2)]
    late = [_run("D", tile, 420, 430, "(Chalet) Bar") for tile in (1, 2)]
    assert _decide(_maps("ATK", "DEF", None), *runs, *center, *late) == ["?", "?", "(Chalet) Bar"]
    maps = _maps("ATK")
    maps[0].rounds[0].side_weak = True
    assert _decide(maps, *runs) == ["(Chalet) Bar"]
    # lado em dúvida com os dois lugares lidos: a faixa em dúvida não apaga o aviso do ataque, a certa sim
    both = [_run("A", tile, 100, 104, "(Chalet) Master") for tile in (1, 2)]
    assert _decide(_maps(None), runs[0], *both) == ["(Chalet) Master"]
    assert _decide(_maps(None), *runs, *both) == ["?"]


def test_the_bomb_that_was_not_found_is_a_question_mark():
    """"Bombs vazias tem que aparecer como "?" pra eu dar ctrl F" (o analista, 23/12)."""
    low = _run("D", 1, 20, 30, "(Chalet) Bar", note=25)
    tie = _run("D", 1, 220, 230, "(Chalet) Bar", note=60, second=58)
    other_map = _run("D", 1, 420, 430, "(Chalet) Bar", note=45)
    other_map[6][NAMES["D"].index("(Lair) Bunks")] = 70
    assert _decide(_maps("DEF", "DEF", "DEF"), low, tie, other_map) == ["?", "?", "?"]
    assert _decide(_maps("DEF", name=None), _run("D", 1, 20, 30, "(Chalet) Bar")) == ["?"]      # mapa não lido
    assert _decide(_maps("DEF", "ATK")) == ["?", "?"]                        # (nenhuma leitura na live)
    # vazia: o round que não está no vídeo, e a live lida antes de a bomb existir
    maps = _maps("ATK", "ATK", "ATK")
    maps[0].rounds[0].before_recording = maps[0].rounds[0].placeholder = True
    maps[0].rounds[1].placeholder = True                                     # (o banner dele não foi achado)
    assert _decide(maps) == ["", "?", "?"]
    maps = _maps("ATK")
    B.decide(maps, None)
    B.decide_redone(maps, None)
    assert maps[0].rounds[0].bomb == ""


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
    assert [ev.bomb for m in new for ev in m.rounds if ev.round_no != 2] == ["?", "?"]
    # só a bomb muda
    for a, b in zip([ev for m in old for ev in m.rounds], [ev for m in new for ev in m.rounds]):
        b.bomb = a.bomb
        assert a == b


def test_the_sheet_has_the_bomb_after_the_kill_doubts(tmp_path):
    from r6rounds.report import SHEET_HEADER, read_sheet, sheet_rows, write_sheet

    maps = _maps("DEF", "ATK", "ATK")
    maps[0].rounds[0].bomb, maps[0].rounds[1].bomb, maps[0].rounds[2].bomb = "(Chalet) Bar", "?", "?"
    maps[0].rounds[2].before_recording = True          # (o OCR do feed às vezes só diz isso depois da bomb)
    assert SHEET_HEADER[-8:-5] == ("Conferir kills", "Bomb", "Link do round")
    source = VideoSource(path=tmp_path / "v.mp4", title="treino")
    assert [r.bomb for r in sheet_rows(maps, source)] == ["(Chalet) Bar", "?", ""]
    write_sheet(maps, tmp_path / "planilha.xlsx", source)
    assert [r.bomb for r in read_sheet(tmp_path / "planilha.xlsx")] == ["(Chalet) Bar", "?", ""]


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


# ------------------------------------------------------------------ a segunda olhada, num vídeo montado

GRID = [(6, 180), (646, 180), (1286, 180), (326, 542), (966, 542)]       # as 5 telas (canto), como na foto do analista


def _grid_video(path, notice, seconds=4.0, fps=30):
    """Um vídeo de 1920x1080 com 5 telas; ``notice``: (começo, fim) do aviso da foto, em 4 delas."""
    import subprocess

    from r6rounds.video import ffmpeg_exe

    pictures = [_tile(name) for name in [DIM, *QUICK]] + [np.zeros((354, 629, 3), np.uint8)]
    rng = np.random.default_rng(7)
    frames = []
    for with_notice in (False, True):
        frame = np.zeros((1080, 1920, 3), np.uint8)
        for (x, y), picture in zip(GRID, pictures):
            tile = cv2.GaussianBlur(rng.integers(40, 110, (354, 629, 3), np.uint8), (0, 0), 6)
            if with_notice and picture.any():
                ys, xs = np.nonzero(picture.any(axis=2))
                box = slice(ys.min(), ys.max() + 1), slice(xs.min(), xs.max() + 1)
                tile[box] = picture[box]
            frame[y:y + 354, x:x + 629] = tile
        frames.append(frame.tobytes())
    cmd = [ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", "1920x1080", "-r", str(fps),
           "-i", "-", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "16", "-pix_fmt", "yuv420p", str(path)]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as proc:
        for i in range(int(seconds * fps)):
            proc.stdin.write(frames[notice[0] <= i / fps < notice[1]])
    assert proc.returncode == 0


def test_the_second_look_finds_the_notice_between_two_frames_of_the_pass(tmp_path):
    """O aviso da foto por 0,2 s, entre dois quadros da passada (2 por segundo): ela não o vê, a mensagem do feed diz onde
    olhar, e a segunda olhada acha a bomb. A refação, com o que ficou gravado, dá a mesma."""
    import json
    from types import SimpleNamespace

    from r6rounds import analyze as A
    from r6rounds.layout import LayoutTracker
    from r6rounds.video import iter_frames

    path = tmp_path / "v.mp4"
    _grid_video(path, (2.3, 2.5))
    first = B.BombWatcher()
    tracker = LayoutTracker()
    for t, frame in iter_frames(path, 2.0, start=0.0, end=4.0, max_height=1080):
        for tile in tracker.update(frame):
            first.look(t, tile.crop(frame), tile.id)
    assert first.frames >= 35 and not first.runs

    def maps():
        (match,) = _maps("ATK", "ATK", name="Border")
        match.rounds[0].t_start, match.rounds[0].t_end = 60.0, 63.0
        return [match]

    lines = [{"t": 2.5, "tela": k} for k in (0, 1, 2)] + [{"t": 100.0, "tela": 0}]
    source, opts, stats = SimpleNamespace(path=path), A.Options(), A.ScanStats()
    said = []

    def look(where, data):
        game = maps()
        B.decide(game, data["bomba"])
        assert [ev.bomb for ev in game[0].rounds] == ["?", "?"]
        A.bombs_with_message(where, opts, game, data, stats, (0, 1, 2, 3), log=said.append)
        return [ev.bomb for ev in game[0].rounds]

    data = {"linhas": lines, "bomba": first.to_dict()}
    assert look(source, data) == ["(Border) Armory", "?"]
    assert data["bomba"]["mensagem"] == [[2.5, 2.5]] and data["bomba"]["perto"]["trechos"] == [[1.5, 3.5]]
    assert "1 trecho(s) lidos de novo" in said[-1] and "lida em 1 de 2 rounds" in said[-1]
    saved, again = json.loads(json.dumps(data)), maps()
    B.decide(again, saved["bomba"], B.message_times(saved))
    assert [ev.bomb for ev in again[0].rounds] == ["(Border) Armory", "?"]
    # um erro na segunda olhada (o vídeo sumiu) não para a análise: fica o "?"
    said.clear()
    assert look(SimpleNamespace(path=tmp_path / "nada.mp4"), {"linhas": lines, "bomba": first.to_dict()}) == ["?", "?"]
    assert said


def test_the_live_without_the_bombs_is_left_alone():
    from r6rounds import analyze as A

    data = {"linhas": [{"t": 2.5, "tela": 0}]}
    maps = _maps("ATK")
    A.bombs_with_message(None, A.Options(), maps, data, A.ScanStats(), (0,))
    assert maps[0].rounds[0].bomb == "" and "bomba" not in data
