"""A linha do kill feed cortada em duas pelo aviso grande do jogo, e o plant que saía sem hora (0.17.60).

- "YOUR TEAM DROPPED THE DEFUSER" passa por cima da metade esquerda do feed. Quando ele some, o rastreio perde a linha que está ali e a
  acha de novo por mais um segundo: a mesma kill contava duas vezes (``killfeed._rest_of``). As trilhas são as de verdade, do Tryout
  5/5: Chalet round 12 (o Atom matou 1, saía 2) e Labs round 10 (o Kason matou 3, saía 4);
- o plant (``momentos._plant``) com o relógio lido uma vez a menos antes do retângulo vermelho (vs JJ 9/12 Bank round 1) e o que acabou o
  round, sem retângulo nenhum (Tryout 5/5 Border round 8)."""

from __future__ import annotations

import pytest

from r6rounds import killfeed as KF
from r6rounds import oponente
from r6rounds.rounds import MatchMap, RoundEvent
from tests.test_killfeed_conta import _decided as _won, _kills, _obs
from tests.test_killfeed_troca_e_resto import _row
from tests.test_killfeed_ultima import _background
from tests.test_momentos import _decided as _fields, _event, _plant, _rk

# Chalet round 12, em segundos desde 9600: (tela, quando nasce, quantas vezes é vista, a fileira de cada quadro). A morte do Hotancold
# entra em 34,5, a kill do Atom em 35,5 (na tela 5, meio segundo depois) e o aviso some em 39,5
DEATH = [(0, 34.5, 11, (0, 0, 1)), (1, 35.5, 9, (1,)), (2, 35.5, 9, (1,)), (3, 35.5, 9, (1,)), (5, 36.0, 9, (1,))]
HEAD = [(0, 35.5, 14, (0,)), (1, 34.5, 10, (0,)), (2, 34.5, 13, (0,)), (3, 34.5, 10, (0,)), (5, 35.0, 10, (0,))]
REST = [(1, 39.5, 3, (0,)), (3, 39.5, 3, (0,)), (5, 40.0, 3, (0,))]


def _line(tile, t, n, rows, kill=None, score=0.92):
    ln = KF.Line(tile, t, n, [])
    for i in range(min(n, KF.KEEP_OBS)):
        ln.obs.append(_obs(t + 0.5 * i, kill={kill: score} if kill else None, pos=rows[min(i, len(rows) - 1)]))
    return ln


def _lines(rows, kill=None, tiles=None, **kw):
    return [_line(*row, kill=kill if tiles is None or row[0] in tiles else None, **kw) for row in rows]


def _same(rest, head, others) -> bool:
    by_tile: dict = {}
    for ln in (*rest, *head, *others):
        by_tile.setdefault(ln.tile, []).append(ln)
    return KF._rest_of(rest, head, by_tile)


def _read(lines_, labeled=(), result="L"):
    """O round com ``lines_`` na leitura de sempre e as kills que a leitura com os nicks aprendidos deu (``labeled``)."""
    ev = RoundEvent(t_start=300.0, t_end=303.0, round_no=1, result=result, how="", confidence=1.0)
    KF.decide([MatchMap(1, [ev], name="Chalet")], lines_, labeled=list(labeled))
    return ev.kills


def _labeled(who, lines_):
    return KF.FeedEvent(min(ln.birth for ln in lines_), "kill", who, 1, len(lines_),
                        {ln.tile: (ln.birth, 0) for ln in lines_}, lines=tuple(lines_))


def _at(rows, t=200.0):
    """As trilhas, com o segundo 9600 do vídeo no ``t``."""
    return [(tile, birth + t, *more) for tile, birth, *more in rows]


# ---------------------------------------------------------------- a mesma linha

def test_the_rest_of_the_line_is_the_same_line():
    head = _lines(HEAD, "Atom")
    assert _same(_lines(REST, "Atom"), [head[0], head[1]], _lines(DEATH) + head[2:])
    # o nome não importa: a prova é a hora em que a linha tinha que sumir
    assert _same(_lines(REST), [head[0]], _lines(DEATH) + _lines(HEAD[1:]))


def _new_kill(n, t=39.5):
    """Outra kill, que entra embaixo da primeira em ``t`` e a empurra para cima."""
    return _lines([(tile, t, n, (0,)) for tile in (1, 3)]), _lines([(tile, t, 3, (1,)) for tile in (1, 3)])


@pytest.mark.parametrize("rest, others, why", [
    ([(1, 39.5, 11, (0,)), (3, 39.5, 11, (0,))], [], "viveu os 5 s dela"),
    ([(1, 39.5, 6, (0,)), (3, 39.5, 6, (0,))], [], "some depois da hora da primeira"),
    ([(1, 37.5, 3, (0,)), (3, 37.5, 3, (0,))], [], "some antes"),
    ([(1, 39.5, 3, (0,)), (3, 39.5, 3, (0,))], [(1, 39.5, 3, (1,))], "a primeira subiu: entrou uma nova"),
    ([(1, 39.5, 3, (1,)), (3, 39.5, 3, (1,))], [], "não está na fileira de baixo"),
    ([(4, 39.5, 3, (0,)), (1, 39.5, 3, (0,))], [], "a tela 4 não seguia linha nenhuma ali"),
])
def test_another_line_is_not_the_rest(rest, others, why):
    head = _lines(HEAD, "Atom")
    assert not _same(_lines(rest, "Atom"), head[:2], head[2:] + _lines(DEATH + others)), why


# ---------------------------------------------------------------- a conta do round

def test_the_line_read_in_two_halves_by_the_two_readings_is_one_kill():
    """Chalet round 12: a leitura de sempre só tem nome no fim da linha, e a com os nicks aprendidos só no começo. As duas juntas davam
    2 kills ao Atom; vale a hora do começo."""
    whole = _lines(_at(HEAD), "Atom", tiles=())
    feed = whole + _lines(_at(DEATH)) + _lines(_at(REST), "Atom")
    assert _read(feed).kills == {"Atom": 1}
    rk = _read(feed, [_labeled("Atom", _lines(_at(HEAD)[:2], "Atom"))])
    assert rk.kills == {"Atom": 1} and [e.t for e in rk.events if e.kind == "kill"] == [234.5]


def test_the_rest_found_only_by_the_other_reading_is_not_a_new_kill():
    """Labs round 10: a de sempre conta a kill pelo começo da linha, e a com os nicks aprendidos só vê o fim."""
    feed = _lines(_at(HEAD), "Atom", tiles=(0, 1)) + _lines(_at(DEATH)) + _lines(_at(REST))
    rk = _read(feed, [_labeled("Atom", _lines(_at(REST), "Atom"))])
    assert rk.kills == {"Atom": 1} and [e.t for e in rk.events if e.kind == "kill"] == [234.5]


def test_the_rest_inside_one_reading_is_the_same_kill():
    """A mesma leitura vê as duas metades, com o nome tampado no começo em duas das telas que acham o fim."""
    feed = _lines(_at(HEAD), "Atom", tiles=(0, 1)) + _lines(_at(DEATH)) + _lines(_at(REST), "Atom")
    assert _read(feed).kills == {"Atom": 1}


def test_two_kills_almost_together_are_two():
    """A 2ª kill entra 4 s depois, na mesma hora em que o fim da 1ª seria achado de novo, com a 1ª uma fileira acima: são duas, nas duas
    leituras e em cada uma."""
    new, up = _new_kill(11, 239.5)
    second = _lines([(tile, 239.5, 11, (0,)) for tile in (0, 1, 3)], "Atom")
    feed = _lines(_at(HEAD), "Atom", tiles=(0, 1)) + _lines(_at(DEATH)) + up
    assert _read(feed + second).kills == {"Atom": 2}
    assert _read(feed + new, [_labeled("Atom", second)]).kills == {"Atom": 2}


def test_the_beginning_of_a_counted_line_does_not_complete_the_round():
    """Round ganho por eliminação com 4 kills: o começo da linha, lido fraco numa tela só, não é a 5ª kill se o fim dela já conta. Com o
    fim sem nome, é (``killfeed._fill_kills``)."""
    head = [_line(*row, kill="Atom" if row[0] == 3 else None, score=0.70) for row in _at(HEAD)]
    feed = _kills(n=3) + head + _lines(_at(DEATH))
    assert _won(feed + _lines(_at(REST), "Atom")).kills == {"Kason": 3, "Atom": 1}
    assert _won(feed + _lines(_at(REST))).kills == {"Kason": 3, "Atom": 1}


def test_the_rest_does_not_close_the_round_either():
    """Round ganho por eliminação com 4 kills: a cópia volta para fechar a conta (``killfeed._count_copies``), mas o fim de uma linha já
    contada não: é ela mesma, e a kill que falta é outra."""
    feed = _kills(n=3) + _lines(_at(HEAD), "Atom", tiles=(0, 1)) + _lines(_at(DEATH)) + _lines(_at(REST), "Atom")
    assert _won(feed).kills == {"Kason": 3, "Atom": 1}


# ---------------------------------------------------------------- a hora e o nome da kill

def test_the_rest_of_the_line_gives_the_time_of_the_kill():
    """Chalet round 12 (conferido nos quadros: 1:16): a tela 1 seguia a linha do Atom desde a morte de antes, 1 s antes dela entrar (1:17).
    O fim da linha diz quando ela entrou: 5 s antes de sumir. As linhas dele também vão para a leitura do nome do adversário."""
    spans = [[k, 9550.0, 9670.0, 40, 9712.0 + (k == 5) / 2, 162.0] for k in (0, 1, 3, 5)]
    head, rest = _lines(HEAD[:2]), _lines(REST)
    kill = KF.FeedEvent(34.5 + 9600, "kill", "Atom", 1, 2, {1: (9634.5, 0), 0: (9635.5, 0)},
                        lines=tuple(_lines(_at(HEAD[:2], 9600.0))))
    assert _fields(_rk([kill]), spans, t=9684.0, cause="kills") == ["Atom kill 1:17"]
    kill.ends = tuple(_lines(_at(REST, 9600.0)))
    assert _fields(_rk([kill]), spans, t=9684.0, cause="kills") == ["Atom kill 1:16"]
    assert len(oponente._lines(kill, 0)) == len(head) + len(rest)


def test_the_kill_that_stays_keeps_the_rest_of_its_line():
    """Nas três formas de juntar as metades, a kill que conta guarda o fim da linha (``FeedEvent.ends``)."""
    named = _lines(_at(HEAD), "Atom", tiles=(0, 1)) + _lines(_at(DEATH))
    blank = _lines(_at(HEAD), "Atom", tiles=()) + _lines(_at(DEATH))
    rest = _lines(_at(REST), "Atom")
    for rk in (_read(named + rest), _read(named + _lines(_at(REST)), [_labeled("Atom", rest)]),
               _read(blank + rest, [_labeled("Atom", _lines(_at(HEAD)[:2], "Atom"))])):
        kill, = [e for e in rk.events if e.kind == "kill"]
        assert kill.t == 234.5 and {ln.tile for ln in kill.ends} == {1, 3, 5}


# ---------------------------------------------------------------- a hora do plant

def test_the_plant_after_one_missed_reading_of_the_clock():
    """vs JJ 9/12 Bank round 1 (conferido nos quadros: 0:35): a contagem da fase seguinte caiu na mesma reta em 4 telas, que não dizem se
    o relógio parou no vermelho. A 5ª foi lida 6 s antes dele: o relógio firme só é lido a cada 4,5 s, e uma leitura se perdeu."""
    spans = [[k, 3469.5, 3648.0, 40, 3648.75, 179.0] for k in range(1, 5)]
    rk = lambda: _rk([_event("morte", "Hotancold", {0: [(3616.0, 0, 11)]})], died={"Hotancold"}, objective=())
    red = lambda support: [_plant(3613.5, range(5), support=support)]
    how = dict(t=3620.0, result="L", cause="objetivo", side="DEF")
    alone = [[0, 3469.5, 3607.5, 41, 3648.75, 179.0]]
    assert _fields(rk(), alone + spans, red(26), **how) == ["Adversário plant 0:35", "Hotancold morreu plant +0:02"]
    # o vermelho fraco (solto) pede uma tela que parou nele, como sempre
    assert "Adversário plant ?" in _fields(rk(), alone + spans, red(10), **how)
    # e quem foi lida muito antes não diz nada
    assert "Adversário plant ?" in _fields(rk(), [[0, 3469.5, 3600.0, 41, 3648.75, 179.0]] + spans, red(26), **how)


def test_the_plant_that_ended_the_round():
    """Tryout 5/5 Border round 8 (conferido nos quadros): o relógio ainda andava, em 6 s, meio segundo antes do banner, com o Atom
    plantando. Não há retângulo vermelho: a hora é a última lida, e o que veio com o banner é de depois do plant."""
    spans = [[1, 20290.5, 20461.5, 39, 20467.75, 177.0], [5, 20290.0, 20461.5, 48, 20468.75, 178.0],
             [0, 20288.5, 20452.5, 24, 20467.75, 179.0], [3, 20288.5, 20457.0, 44, 20467.75, 179.0]]
    rk = lambda: _rk([_event("kill", "Hotancold", {k: [(20462.0, 0, 11)] for k in (0, 1, 3)})], objective=("Atom", "plant"))
    assert _fields(rk(), spans, t=20462.0) == ["Atom plant 0:06", "Hotancold kill plant +0:00"]
    # o relógio lido só até bem antes do fim não diz quando foi
    early = [[*s[:2], min(s[2], 20457.0), *s[3:]] for s in spans]
    assert "Atom plant ?" in _fields(rk(), early, t=20462.0)
    # nem a tela atrasada, que ainda mostra o relógio andando depois do plant
    late = [[*s[:2], 20452.5, *s[3:]] if s[0] != 5 else [5, 20293.0, 20461.5, 48, 20471.75, 178.0] for s in spans]
    assert "Atom plant ?" in _fields(rk(), late, t=20462.0)
    # o round perdido com plant nosso foi desativado, e isso leva uns segundos sem relógio: ele não podia estar andando
    assert "Atom plant ?" in _fields(rk(), spans, t=20462.0, result="L")
    # o plant deles, pelo ícone do placar: o mesmo
    theirs = _rk([], objective=())
    assert _fields(theirs, spans, t=20462.0, result="L", cause="objetivo", side="DEF") == ["Adversário plant 0:06"]


# ---------------------------------------------------------------- a 2ª kill do mesmo jogador, com o feed cortado logo depois

def _second_kill(late, gap, seen, result, others, screens=True):
    """O Kason mata duas vezes com ``gap`` segundos no meio, em telas com atraso (``late``), e o feed some em todas ao mesmo tempo
    (o placar do fim do round), com a 2ª linha vista por ``seen`` quadros na tela mais atrasada."""
    t, cut = 293.5, 293.5 + gap + max(late) + (seen - 1) / 2
    lines = [_row(k, 170.0 + 15 * i, kill=who) for i, who in enumerate(("Atom", "GMZ", "Hotancold")[:others]) for k in range(5)]
    for k, a in enumerate(late):
        lines += [_row(k, t + a, n=min(11, int((gap - 0.5) * 2) + 1), kill="Kason"),
                  _row(k, t + gap + a, n=int((cut - t - gap - a) * 2) + 1, kill="Kason")]
    evs = [RoundEvent(t_start=b, t_end=b + 3, round_no=n, result=r, how="", confidence=1.0, cause=c)
           for n, b, r, c in ((1, 60.0, "W", "kills"), (2, t + gap + 0.5, result, "kills" if result == "W" else "objetivo"))]
    m = [MatchMap(1, evs, name="Chalet")]
    there = [[k, 60.0, cut] for k in range(5)] + [[k, cut + 12, 1500.0] for k in range(5)]
    KF.decide(m, _background() + lines, presence=there if screens else None)
    KF.cap_kills(m)
    return evs[-1].kills.kills


@pytest.mark.parametrize("late", ((0, 0.5, 1, 1, 1), (0, 1, 1), (0, 1, 1, 1, 1), (0, 1)))
@pytest.mark.parametrize("gap, seen", ((5.0, 2), (4.5, 3)))
def test_the_second_kill_cut_by_the_scoreboard_is_not_the_rest_of_the_first(late, gap, seen):
    """A 0.17.59 acertava. A 1ª linha some de velha quando a 2ª entra, e o corte no mesmo instante em todas as telas fazia a hora
    em que o "resto" teria entrado cair perto da 1ª kill."""
    assert _second_kill(late, gap, seen, "W", 3) == {"Atom": 1, "GMZ": 1, "Hotancold": 1, "Kason": 2}


@pytest.mark.parametrize("screens", (True, False))
def test_the_second_kill_cut_by_the_scoreboard_counts_in_the_lost_round(screens):
    assert _second_kill((0, 0.5, 1, 1, 1), 5.0, 2, "L", 1, screens) == {"Atom": 1, "Kason": 2}
