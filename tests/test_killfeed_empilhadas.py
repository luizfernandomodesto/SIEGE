"""Duas kills seguidas do mesmo jogador, uma em cima da outra na mesma tela, contadas como uma só (``killfeed._stacked_kills``;
M80 8/27 Bank round 3 e Labs round 7, SSG 6/16 pt 2 Bank round 12), e as pilhas parecidas que não são duas kills (ARIAL 6/15
Lair round 7, a linha velha achada de novo, a prova de uma tela só). A regra não tira a kill de um companheiro nem o primeiro
duelo de ninguém. E a kill de quem morre no instante seguinte, com a linha em pedaços nas telas (5F 8/26 Kafe round 11,
``killfeed._trade_kills``).

As linhas são montadas com a tela, a hora, a fileira, quantas vezes foi vista e a nota da rede de cada linha do vídeo."""

from __future__ import annotations

import copy

import pytest

from r6rounds import killfeed as KF
from r6rounds.rounds import MatchMap, RoundEvent
from tests.test_killfeed_curta import BANNER, _net, _round
from tests.test_killfeed_troca_e_resto import _many, _row
from tests.test_killfeed_ultima import _background, _banner_line, _four_kills


def _seen(tile, t, n, rows, kill=None, victim=None, p=0.97, named=True, **others):
    """``_row`` com as notas dos outros nomes que a rede vê na linha (``Atom=0.28``: quem matou)."""
    net = _net(kill, victim, p=p)
    for who, x in others.items():
        net[KF.NAMES.index(who)] = x
    return _row(tile, t, n=n, rows=rows, kill=kill, victim=victim, named=named, net=net)


def _bank():
    """M80 8/27 Bank round 3 (perdido): "Savage -> SpiriTz", "Kason -> Ashn", "Kason -> Gaveni", "Gaveni -> Kason" e
    "Savage -> Atom" em 2 s (o vídeo em 1010,0 é 250,0 aqui)."""
    down = (0, 1, 2, 3)
    first = [_seen(1, 250.0, 18, down, "Kason", p=0.82), _seen(2, 250.0, 9, down, "Kason", p=0.89),
             _seen(3, 250.0, 2, (0, 2), "Kason", p=0.96), _seen(4, 250.0, 11, down, "Kason"),
             _seen(5, 250.0, 2, (0, 1), "Kason", p=0.92)]
    second = [_seen(1, 251.0, 10, (1, 2), "Atom", p=0.55, named=False), _seen(4, 251.0, 10, (1, 2), "Kason", p=0.94),
              _seen(5, 251.0, 10, (1, 2), "Kason", p=0.49, named=False, Atom=0.28)]
    spiritz = [_seen(3, 249.5, 2, (0, 3), victim="Spiritz")] + [_seen(k, 250.0, 3, (1, 2, 3), victim="Spiritz") for k in (1, 2, 4)]
    kason = [_seen(4, 251.5, 10, (1,), victim="Kason")]
    atom = [_seen(k, 251.5, 11, (0,), victim="Atom", p=0.96) for k in (2, 4, 5)] + [_seen(1, 252.0, 9, (0,), victim="Atom")]
    return first, second, spiritz + kason + atom


def _labs():
    """M80 8/27 Labs round 7 (ganho): "SpiriTz -> Gaveni", "Kason -> Ashn" e "SpiriTz -> dfuzr" em 2 s (o vídeo em 8893,0 é
    253,0 aqui). Só a tela 5 mostra as duas do Spiritz, nascidas no mesmo quadro; na tela 2 a primeira tem o nome só da rede."""
    upper = [_seen(2, 251.5, 3, (0,), "Spiritz", p=0.95, named=False), _seen(3, 252.0, 2, (0,), "Spiritz", p=0.85, named=False),
             _seen(4, 253.0, 8, (1, 2), "Spiritz", p=0.66), _seen(5, 253.0, 9, (1, 2), "Spiritz", p=0.92)]
    kason = [_seen(1, 253.0, 11, (0, 1), "Kason"), _seen(2, 253.0, 8, (0, 1), "Kason", p=0.82),
             _seen(3, 253.5, 10, (1,), "Kason", p=0.92), _seen(5, 253.5, 10, (1,), "Kason", p=0.90)]
    lower = [_seen(5, 253.0, 12, (0,), "Spiritz", p=0.90), _seen(1, 253.5, 10, (0,), "Spiritz"),
             _seen(2, 253.5, 10, (0,), "Spiritz"), _seen(3, 253.5, 11, (0,), "Spiritz", p=0.96, named=False)]
    return upper, kason, lower


def _ssg(last=BANNER):
    """SSG 6/16 pt 2 Bank round 12: "Atom -> Gity", "Atom -> Dream" e "Atom -> Aiden" nos 2 s antes do banner. As telas 14 e 12
    mostram as duas primeiras juntas; a tela 11 lê a de cima, já apagando, como Kason."""
    lost = _seen(11, last - 2, 4, (0, 0, 2, 2), "Atom", p=0.85)
    lost.obs = [KF.Obs(o.t + (1.0 if i > 1 else 0.0), o.pos, o.names, o.you) for i, o in enumerate(lost.obs)]    # sumiu por 1 s
    return [lost, _seen(14, last - 2, 2, (0,), "Atom"),
            _seen(10, last - 1.5, 5, (0,), "Atom", p=0.95),
            _seen(11, last - 1, 2, (0,), "Atom", p=0.98, named=False), _seen(11, last - 1, 2, (1,), "Kason", p=0.83, named=False),
            _seen(14, last - 1, 4, (0, 0, 1, 1), "Atom"), _seen(14, last - 1, 4, (1, 1, 2, 2), "Atom", p=0.91, named=False),
            _seen(12, last, 2, (0,), "Atom", p=0.95, named=False), _seen(12, last, 2, (1,), "Atom", p=0.86)]


def test_two_kills_in_a_row_one_above_the_other():
    first, second, deaths = _bank()
    rk = _round(_many() + first + second + deaths, result="L")
    assert rk.kills == {"Kason": 2} and rk.died == {"Spiritz", "Atom", "Kason"}
    assert sorted(e.t for e in rk.events if e.kind == "kill") == [250.0, 251.0]
    assert _round(_many() + first + deaths, result="L").kills == {"Kason": 1}        # sem a 2ª linha, uma


def test_two_kills_with_a_mate_in_between():
    upper, kason, lower = _labs()
    rk = _round(_many() + upper + kason + lower)
    assert rk.kills == {"Spiritz": 2, "Kason": 1}
    # a 1ª do Spiritz está em cima da do Kason em todas as telas: é ela o primeiro duelo, e a linha da 2ª não vota
    assert rk.opening == ("Spiritz", "OPK")
    # cada linha é de um evento só
    a, b = (e for e in rk.events if e.who == "Spiritz")
    assert not {id(x) for x in a.lines} & {id(x) for x in b.lines} and {x.obs[0].pos for x in a.lines} == {1}
    assert _round(_many() + kason + lower).kills == {"Spiritz": 1, "Kason": 1}


def test_the_same_two_lines_in_two_tiles():
    back = _background(tiles=(10, 11, 12, 13, 14))
    assert _round(back + _ssg()).kills == {"Atom": 2}
    assert _round(back + [ln for ln in _ssg() if ln.tile != 12]).kills == {"Atom": 1}    # uma tela só, e outra lê o Kason


@pytest.mark.parametrize("tiles", [1, 2, 5])
@pytest.mark.parametrize("t, rows", [(BANNER - 1, (1, 1, 2, 2)), (BANNER - 2, (0, 0, 1, 1, 2, 2))])
def test_two_tiles_reading_a_mate_beat_the_same_two_lines_in_two_tiles(tiles, t, rows):
    """A pilha está em duas telas, mas a linha de cima é do Kason em duas telas ou mais (a 11 e as outras): a tela 12 a mostra 1 s
    depois, e as telas contra não se veem dela, só da 14. Com a linha nascida 1 s antes da pilha (o rastreio a achou de novo),
    também."""
    back = _background(tiles=(10, 11, 12, 13, 14, *range(20, 20 + tiles)))
    kason = [_seen(k, t, len(rows), rows, "Kason", p=0.98, named=False) for k in range(20, 20 + tiles)]
    assert _round(back + _ssg() + kason).kills == {"Atom": 1}


def test_the_name_from_the_line_below_is_not_a_kill():
    """ARIAL 6/15 Lair round 7: "Kason -> Godville" em cima de "Atom -> lenz4NOW", e a tela 2 lê o Atom nas duas."""
    atom = [_seen(k, 250.0, 11, (0,), "Atom", p=0.95) for k in (2, 3, 4, 5, 7)]
    kason = [_seen(k, 250.0, 11, (1,), "Kason") for k in (3, 4, 7)]
    wrong = _seen(2, 250.0, 6, (1,), "Atom", p=0.87)
    assert _round(_many() + atom + kason + [wrong]).kills == {"Atom": 1, "Kason": 1}
    # sem as telas que leem o Kason, a linha de cima só tem a tela 2: também não conta
    assert _round(_many() + atom + [wrong]).kills == {"Atom": 1}


def _pair(tiles=(1,), p=0.95, low=None, up=None, helps=0.6, who="Atom", t=250.0, gap=1.0):
    """"Atom -> X" (``t``) e "Atom -> Y" (``gap`` depois), as duas juntas em ``tiles``; as outras telas leem a 1ª com nome e a 2ª só
    com ``helps`` pela rede. ``up`` e ``low`` mudam as duas linhas da pilha."""
    out = []
    for k in range(4):
        n, rows, q = (11, (0, 0, 1), p) if k in tiles else (3, (0, 0, 1), 0.9)
        out.append(_seen(k, t, **{**dict(n=n, rows=rows, kill=who, p=q), **(up or {} if k in tiles else {})}))
        if k in tiles or helps:
            row = dict(n=10, rows=(0,), kill=who, p=p if k in tiles else helps, named=k in tiles)
            out.append(_seen(k, t + gap, **{**row, **(low or {} if k in tiles else {})}))
    return out


def _kills(lines_, **kw):
    return _round(_many() + lines_, **{"result": "L", **kw}).kills


def test_a_sharp_pair_in_one_tile_confirmed_by_the_others():
    assert _kills(_pair()) == {"Atom": 2}


@pytest.mark.parametrize("change", [
    dict(helps=0),                                  # nenhuma outra tela dá o nome dele na 2ª linha
    dict(helps=0.35),                               # abaixo de NET_CONFIRM
    dict(p=0.80),                                   # a rede sem certeza
    dict(low=dict(n=3)),                            # um relâmpago
    dict(low=dict(victim="GMZ")),                   # a vítima é nossa
    dict(low=dict(rows=(2,))),                      # a mais nova em cima
    dict(gap=0.5, up=dict(n=3, rows=(0, 1))),       # a de cima é que é o relâmpago
    # as duas trocam de fileira: numa hora a de baixo está em cima
    dict(tiles=(1, 2), up=dict(rows=(0, 0, 1, 1, 0)), low=dict(rows=(0, 0, 1), named=False), helps=0),
    dict(tiles=(1, 2), up=dict(n=3), low=dict(named=False), helps=0),       # juntas num quadro só
])
def test_what_is_not_a_second_kill(change):
    assert _kills(_pair(**change)) == {"Atom": 1}


def test_the_old_line_found_again_above_the_new_one():
    """O rastreio da linha do Atom seguiu com a linha nova, na fileira de baixo, e a de cima é a própria do Atom achada de novo
    (``_leftover``), em todas as telas: uma kill."""
    old = [_seen(k, 250.0, 11, (0,), "Atom", p=0.95) for k in range(4)]
    again = [_seen(k, 251.0, 9, (1,), "Atom", p=0.95, named=False) for k in range(4)]
    assert _kills(old + again) == {"Atom": 1}


def test_a_mate_in_the_same_line_of_another_tile():
    mate = [_seen(5, 251.0, 10, (0,), "GMZ", p=0.7, named=False)]
    assert _kills(_pair() + mate) == {"Atom": 1}
    assert _kills(_pair() + [_seen(5, 251.0, 10, (0,), "GMZ", p=0.55, named=False)]) == {"Atom": 2}
    # a pilha em duas telas (na linha de baixo, o nome só da rede): uma tela só com outro nosso não derruba, duas sim
    two = _pair(tiles=(1, 2), helps=0, low=dict(named=False))
    assert _kills(two + mate) == {"Atom": 2}
    assert _kills(two + mate + [_seen(6, 251.0, 10, (0,), "GMZ", p=0.7, named=False)]) == {"Atom": 1}


def test_a_mate_in_the_upper_line_of_another_tile():
    """Uma tela só com a pilha: basta outra ler outro nosso na linha de cima, mesmo com as demais lendo o nome dele."""
    lines_ = _pair()
    lines_[0] = _seen(0, 250.0, 3, (0, 0, 1), "GMZ", p=0.7, named=False)
    assert _kills(lines_) == {"Atom": 1}
    lines_[0] = _seen(0, 250.0, 3, (0, 0, 1), "GMZ", p=0.55, named=False)
    assert _kills(lines_) == {"Atom": 2}


def test_the_line_counted_for_a_mate():
    """A linha de baixo já conta para o Kason em 3 telas (a rede não tem certeza do nome): não é do Atom."""
    kason = [_seen(k, 251.0, 10, (0,), "Kason", p=0.5) for k in (5, 6, 7)]
    assert _kills(_pair() + kason) == {"Atom": 1, "Kason": 1}
    # com a kill do Kason noutra fileira, são 3 linhas
    other = [_seen(k, 251.0, 10, (1,), "Kason", p=0.5) for k in (5, 6, 7)]
    assert _kills(_pair() + other) == {"Atom": 2, "Kason": 1}


def test_the_mate_line_in_a_tile_that_is_late():
    """"Atom -> X", "Kason -> Z" e "Atom -> Y": a tela 5 ainda mostra a linha do Kason na fileira onde as outras já têm a última
    do Atom. A kill do Kason tem linha própria nas telas da pilha: a última é outra linha."""
    lines_ = _pair(tiles=(1, 2), up=dict(rows=(0, 1, 2)), low=dict(named=False), helps=0)
    lines_ += [_seen(k, 250.5, 11, (0, 1), "Kason") for k in (1, 2, 3)] + [_seen(5, 251.0, 11, (0,), "Kason")]
    assert _kills(lines_) == {"Atom": 2, "Kason": 1}


def test_a_line_from_after_the_round_is_not_the_second_kill():
    late = dict(tiles=(1, 2), low=dict(named=False), helps=0)
    assert _kills(_pair(t=BANNER, gap=KF.EDGE_S, **late)) == {"Atom": 2}
    assert _kills(_pair(t=BANNER, gap=KF.EDGE_S + 0.5, **late)) == {"Atom": 1}


def _same_color(lines_):
    for ln in lines_:
        ln.side_apart = 0.0
    return lines_


def test_friendly_fire_is_not_the_second_kill():
    # a linha de baixo tem as duas caixinhas da mesma cor em duas telas que não leem o nome
    grey = _same_color([_seen(k, 251.0, 10, (0,)) for k in (5, 6)])
    assert _kills(_pair() + grey) == {"Atom": 1}
    # outra tela lê a vítima, um dos nossos, na mesma linha (sem nota para contar a morte dele)
    mate = _seen(5, 251.0, 10, (0,), "Atom", "GMZ", p=0.5)
    for o in mate.obs:
        o.names[KF.NAMES.index("GMZ")] = (0.74, True, 0.35, False)
    rk = _round(_many() + _pair() + [mate], result="L")
    assert rk.kills == {"Atom": 1} and not rk.died
    # uma kill dele por perto já saiu do round pela cor: a 2ª linha pode ser a dela
    out = _same_color([_seen(k, 256.0, 10, (0,), "Atom") for k in (5, 6, 7)])
    assert _kills(_pair() + out) == {"Atom": 1}


def test_the_pair_without_any_counted_kill_of_his():
    """Nenhuma das duas linhas conta (os moldes não leem o nome dele): a pilha não põe uma kill sozinha."""
    two = _pair(tiles=(1, 2), helps=0, up=dict(named=False), low=dict(named=False))
    two = [ln for ln in two if ln.tile in (1, 2)]
    assert _kills(two + _four_kills(n=1)) == {"Kason": 1}


def test_the_missing_kill_is_the_upper_line():
    """A contada é a de baixo (os moldes só leem o nome nela): a que entra é a de cima, com a hora dela."""
    two = [ln for ln in _pair(tiles=(1, 2), up=dict(named=False)) if ln.tile in (1, 2)]
    rk = _round(_many() + two, result="L")
    assert rk.kills == {"Atom": 2}
    assert [(e.t, {x.birth for x in e.lines}) for e in rk.events] == [(250.0, {250.0}), (251.0, {251.0})]


def test_the_weak_line_that_opens_the_round_is_one_of_the_two():
    """"Atom -> X" em cima de "Kason -> Y" e, 2 s depois, "Atom -> Z". A linha fraca de cima, que só ordenava (``order_only``),
    virou o primeiro duelo e já conta como kill do Atom: com a de baixo, são as duas."""
    rows = (1, 1, 1, 1, 2)
    weak = _seen(1, 250.0, 11, rows, "Atom", p=0.5, named=False)
    for o in weak.obs:
        o.names[KF.NAMES.index("Atom")] = (0.30, False, 0.70, True)
    others = [_seen(k, 250.0, 11, rows, "Atom", named=False) for k in (2, 3)]
    others += [_seen(k, 250.0, 11, (0, 0, 0, 0, 1), "Kason") for k in range(1, 5)]
    others += [_seen(k, 252.0, 11, (0,), "Atom") for k in range(1, 5)]
    rk = _round(_many() + [weak] + others, result="L")
    assert rk.kills == {"Atom": 2, "Kason": 1} and [e.who for e in rk.order_only] == ["Atom"]
    rk = _round(_many() + others, result="L")                       # sem ela, a pilha das telas 2 e 3 dá a 1ª
    assert rk.kills == {"Atom": 2, "Kason": 1} and rk.opening == ("Atom", "OPK")


def test_who_died_long_before_does_not_kill_twice():
    dead = [_seen(k, 248.0, 11, (0, 0, 0, 0, 1, 1, 2), victim="Atom") for k in range(5)]
    assert _kills(_pair() + dead) == {"Atom": 1}


def test_the_second_kill_found_later_is_not_a_third():
    """Tryout 5/6 Clubhouse round 10: a 2ª kill, atrás do aviso do jogo, contou 2,5 s depois, quando duas telas a acharam."""
    late = [_seen(k, 254.5, 5, (0,), "Atom") for k in (0, 2, 3)]
    rk = _round(_many() + _pair() + late, result="L")
    assert rk.kills == {"Atom": 2} and [e.t for e in rk.events] == [250.0, 254.5]


def test_the_stack_never_makes_six_kills():
    # (as 4 do Kason e a do Atom fecham as 5; com 3 do Kason, a 2ª do Atom ainda cabe)
    assert _round(_background() + _four_kills(n=4) + _pair()).kills == {"Kason": 4, "Atom": 1}
    assert _round(_background() + _four_kills(n=3) + _pair()).kills == {"Kason": 3, "Atom": 2}
    # duas pilhas, de jogadores diferentes, num round com 4 kills: só uma entra
    two = _round(_background() + _four_kills(n=2) + _pair() + _pair(who="GMZ", t=265.0)).kills
    assert sum(two.values()) == 5 and two["Kason"] == 2


def test_the_hint_of_the_last_kill_goes_away_with_the_five_counted():
    base = _background() + _four_kills(n=3)
    weak = _banner_line(kill={"Spiritz": 0.39})
    one = _round(base + _pair()[:-6] + weak, cause="kills")
    assert sum(one.kills.values()) == 4 and one.last_hint == ("Spiritz", BANNER)
    both = _round(base + _pair() + weak, cause="kills")
    assert sum(both.kills.values()) == 5 and both.last_hint is None


def test_the_kill_of_who_dies_right_after():
    """5F 8/26 Kafe round 11 (perdido): "GMZ -> JJP1PMFUL" e, no mesmo segundo, "Forrest -> GMZ" (o vídeo em 6619,0 é 250,0
    aqui). As telas acham a linha da kill em horas diferentes, já em cima da linha da morte."""
    mate = [_seen(k, 247.0, 5, (0,), victim="Hotancold") for k in (0, 3, 5)] + [_seen(1, 247.0, 10, (0, 0, 0, 0, 1, 2), victim="Hotancold")]
    pieces = [_seen(1, 249.0, 2, (0,), "GMZ", named=False), _seen(0, 249.5, 2, (1,), "GMZ", named=False),
              _seen(3, 249.5, 11, (1,), "GMZ", named=False), _seen(5, 250.0, 10, (1,), "GMZ", p=0.87, named=False),
              _seen(1, 250.0, 10, (1,), "GMZ", p=0.59, named=False), _seen(0, 250.0, 8, (1,), Atom=0.22, Kason=0.15)]
    dead = [_seen(k, 250.0, 11, (0,), victim="GMZ") for k in (0, 1, 3, 5)] + [_seen(2, 250.5, 10, (0,), victim="GMZ")]
    rk = _round(_many() + mate + pieces + dead, result="L")
    assert rk.kills == {"GMZ": 1} and rk.died == {"Hotancold", "GMZ"}
    assert [(e.kind, e.who) for e in rk.events] == [("morte", "Hotancold"), ("kill", "GMZ"), ("morte", "GMZ")]


def test_the_second_kill_does_not_take_the_mate_in_between():
    """"Atom -> X", "GMZ -> Y" e "Atom -> Z" em 1 s; só a leitura com os nicks aprendidos dá o GMZ, e ela só aceita uma kill
    nossa por perto (``_two_kills``): a 2ª do Atom entra depois dela."""
    ours, gmz = [], []
    for k in range(5):
        full = k == 1
        ours.append(_seen(k, 250.0, 11 if full else 4, (0, 1, 2), "Atom", p=0.95))
        ours.append(_seen(k, 251.0, 10, (0,), "Atom", p=0.95 if full else 0.6, named=full))
        gmz.append(_seen(k, 250.5, 10, (0, 1), "GMZ", p=0.3 if full else 0.45, named=False))
    learned = []
    for ln in gmz[:2]:
        ln = copy.copy(ln)
        ln.alt = [KF.Obs(o.t, o.pos, [(0, 0, 0.85 if n == "GMZ" else 0.3, 0) for n in KF.NAMES], 0.0) for o in ln.obs]
        learned.append(ln)
    extra = KF.FeedEvent(250.5, "kill", "GMZ", 1, 2, {x.tile: (x.birth, 0) for x in learned}, lines=tuple(learned))
    ev = RoundEvent(t_start=BANNER, t_end=BANNER + 3, round_no=3, result="L", how="", confidence=1.0)
    KF.decide([MatchMap(1, [ev], name="Bank")], _many() + ours + gmz, labeled=[extra])
    assert ev.kills.kills == {"Atom": 2, "GMZ": 1}


def test_the_second_kill_does_not_take_the_last_kill_of_the_round():
    """Ganho por eliminação: a pilha do GMZ logo antes do banner e a última kill, do Atom, na linha do banner (ÚLTIMA-F), que só
    vale sem kill contada nos 2 s antes dele."""
    rk = _round(_background() + _four_kills(n=2) + _pair(who="GMZ", t=BANNER - 3) + _banner_line(), cause="kills")
    assert rk.kills == {"Kason": 2, "GMZ": 2, "Atom": 1} and rk.last_hint is None
    assert [(e.who, e.last) for e in rk.events][-2:] == [("GMZ", False), ("Atom", True)]


def test_a_flash_of_two_lines_is_not_the_first_duel():
    """A pilha vista só 2 quadros, em duas telas: conta, mas não toma o primeiro duelo da kill de verdade (WC 7/1 Bank round 11)."""
    flash = [x for k in (1, 2) for x in (_seen(k, 150.0, 2, (1,), "Spiritz", p=0.9, named=False),
                                         _seen(k, 150.0, 2, (0,), "Spiritz", p=0.95))]
    real = [_seen(k, 210.0, 11, (0,), "Hotancold") for k in range(5)]
    rk = _round(_many() + flash + real, result="L")
    assert rk.kills == {"Spiritz": 2, "Hotancold": 1}
    assert rk.opening == ("Hotancold", "OPK")


@pytest.mark.parametrize("rows, other, t, same", [
    ((1, 2, 2, 2), (1, 2, 2, 2), 0.0, True),
    ((1, 2, 2, 2), (1, 1, 2, 2), 0.0, True),        # uma tela um quadro na frente
    ((1, 2, 2, 2), (1, 1, 1, 1), 0.0, False),       # nasceram na mesma fileira, e só uma subiu
    ((0, 0, 0, 0), (0, 0, 0, 0), 1.0, False),       # longe na hora
])
def test_the_same_row(rows, other, t, same):
    a, b = _row(1, 250.0, n=4, rows=rows, kill="Atom"), _row(2, 250.0 + t, n=4, rows=other, kill="Atom")
    assert KF._same_row(a, b) is same
    assert not KF._same_row(a, _row(1, 250.0, n=4, rows=rows, kill="Atom"))
