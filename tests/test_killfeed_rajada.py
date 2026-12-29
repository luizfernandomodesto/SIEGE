"""A kill perdida no meio de várias coladas do mesmo jogador (0.17.63): a 4ª, que só entra quando a 1ª já saiu do feed
(``killfeed._chain``); a 2ª que as telas só acham já empurrada pela morte de quem matou (``_stacks``, STACK_NET); a que entra no
lugar da 1ª e é seguida como a mesma linha (``_pushed_kills``); e a que só uma tela leu, com a fileira dela vaga nas outras
(``_hole``). E o contrário de cada uma: a mesma linha vista duas vezes, a tela travada, o aviso de quem morreu sozinho.

As linhas são montadas com a tela, a hora, a fileira, quantas vezes foi vista e a nota da rede de cada linha do vídeo (os segundos
do banner são outros)."""

from __future__ import annotations

from pathlib import Path

import pytest

from r6rounds import conferencia as C
from r6rounds import killfeed as KF
from r6rounds import momentos as M
from r6rounds import oponente as OP
from r6rounds.rounds import MatchMap, RoundEvent
from r6rounds.video import VideoSource
from tests.test_killfeed_conta import BANNER
from tests.test_killfeed_curta import _round
from tests.test_killfeed_empilhadas import _seen
from tests.test_killfeed_troca_e_resto import _many
from tests.test_linhas_seguidas import _decided, _notes
from tests.test_momentos import _decided as _clock
from tests.test_momentos import _event, _rk

WHO = "Hotancold"


def _kills(lines_, **kw):
    return _round(_many() + lines_, **{"result": "L", **kw}).kills


# ---------------------------------------------------------------- 4 kills em 4 s (``_chain``)

def _four(tiles=(1, 2, 3, 6), last=True):
    """C9 9/23 Lair round 2 (o vídeo em 6878,0 é 250,0 aqui): 3 kills do Hotancold, a morte do Kason e a 4ª dele, que entra na
    fileira de baixo quando a 1ª e a 2ª já passaram da 4ª fileira. As telas 1 e 2 acham a 2ª meio segundo depois, a GROUP_GAP_S
    da 3ª: as 4 caem num grupo só."""
    out = []
    for k in tiles:
        second = (251.0, 7, (0, 0, 0, 1, 2, 3)) if k < 3 else (250.5, 7, (0, 0, 0, 0, 1, 2))
        out += [_seen(k, 250.0, 7, (0, 1, 1, 1, 1, 2), WHO), _seen(k, *second, WHO),
                _seen(k, 252.5, 11, (0, 1, 2, 3, 3, 3), WHO), _seen(k, 253.0, 11, (0, 1, 2, 2, 2, 2), victim="Kason")]
        out += [_seen(k, 254.0, 10, (1,), WHO)] if last else []
    return out + [_seen(k, 254.5, 11, (0,), victim=WHO) for k in tiles]


def test_the_fourth_kill_enters_when_the_first_is_gone():
    rk = _round(_many() + _four(), result="L")
    assert rk.kills == {WHO: 4} and rk.died == {"Kason", WHO}
    # nenhuma tela tem as 4 vivas ao mesmo tempo: quem prova é a ordem delas
    mine = [ln for ln in _four(tiles=(1,)) if ln.net_all[KF.NAMES.index(WHO)] > 0.9]
    assert (KF._together(mine), KF._chain(mine)) == (3, 4)
    assert _kills(_four(last=False)) == {WHO: 3}


def test_one_tile_alone_does_not_make_the_fourth():
    """A pilha inteira numa tela só não aumenta a conta: as outras têm as 3."""
    assert _kills(_four(tiles=(1,)) + _four(tiles=(2, 3, 6), last=False)) == {WHO: 3}
    # nem com 4 linhas em outra: a velha achada de novo, na fileira da 3ª, não está embaixo dela
    again = [_seen(2, 254.0, 3, (3,), WHO)]
    assert _kills(_four(tiles=(1,)) + _four(tiles=(2, 3, 6), last=False) + again) == {WHO: 3}


@pytest.mark.parametrize("up, low, frames", [
    ((250.0, 11, (0, 0, 1)), (251.0, 10, (0,)), 6),              # a velha em cima da nova
    ((250.0, 11, (0,)), (251.0, 9, (1,)), 0),                    # a nova achada em cima: é a velha outra vez
    ((250.0, 11, (0, 0, 1, 1, 0)), (251.0, 10, (0,)), 0),        # trocam de fileira
    ((250.0, 11, (0, 0, 0, 1, 2)), (253.0, 5, (1,)), 5),         # depois das 6 guardadas, a de cima só sobe
    ((250.0, 11, (0, 0, 0, 0, 0, 0)), (253.0, 5, (0,)), 0),      # e na última fileira guardada não se sabe
    ((250.0, 19, (0, 0, 0, 1, 2)), (253.0, 5, (1,)), 0),         # a trilha de duas linhas emendadas não prova nada
    ((250.0, 7, (0, 0, 0, 1, 2)), (253.5, 5, (1,)), 0),          # a de cima já tinha sumido
])
def test_one_line_above_the_other(up, low, frames):
    a, b = (_seen(1, t, n, rows, WHO) for t, n, rows in (up, low))
    assert KF._over(a, b) == frames
    assert KF._over(a, _seen(2, *low, WHO)) == 0                 # telas diferentes não se comparam
    assert KF._chain([b, a]) == (2 if frames >= KF.STACK_FRAMES else 1)


def test_the_line_found_again_does_not_grow_the_chain():
    """"A", "B" e a "A" perdida e achada de novo em cima da "B": duas linhas, não três."""
    a, b = _seen(1, 250.0, 4, (0, 0, 1), WHO), _seen(1, 251.0, 11, (0, 0, 0, 0, 1), WHO)
    again = _seen(1, 252.5, 6, (1, 2), WHO)
    assert KF._chain([a, b, again]) == 2


def _clocks(rows, count, **more):
    """O relógio de cada kill de um evento do Hotancold: {tela: [(hora em que a linha entrou, fileira, quantas vezes foi vista)]}."""
    return _clock(_rk([_event("kill", WHO, rows, count=count, **more)]))


def test_the_tile_with_one_line_less_still_votes_on_the_clock():
    """C9 9/23 Lair round 2: a tela 0 perdeu a 4ª linha e foi a que viu antes a 3ª. Com 3 kills ela votava, e com 4 a hora da 3ª
    mudava."""
    three = {0: [(1040.0, 0, 11), (1041.0, 0, 11), (1043.0, 0, 11)],
             2: [(1040.5, 0, 11), (1041.5, 0, 11), (1043.5, 0, 11), (1045.5, 0, 11)]}
    assert _clocks({0: three[0], 2: three[2][:3]}, 3) == ["Hotancold kill 2:20", "Hotancold kill 2:19", "Hotancold kill 2:17"]
    assert _clocks(three, 4, piled=True)[:3] == ["Hotancold kill 2:20", "Hotancold kill 2:19", "Hotancold kill 2:17"]
    assert _clocks(three, 4)[2] == "Hotancold kill 2:16"                     # (fora da pilha, a tela com linhas a menos não vota)
    # a linha que pode ser de duas das kills não vota em nenhuma
    twice = {0: [(1040.0, 0, 11)], 2: [(1040.0, 0, 11), (1040.5, 0, 11)]}
    assert _clocks(twice, 2, piled=True) == _clocks(twice, 2)


def test_only_the_pile_marks_the_event():
    assert [e.piled for e in _round(_many() + _four(), result="L").events if e.kind == "kill"] == [True]
    assert [e.piled for e in _round(_many() + _four(last=False), result="L").events if e.kind == "kill"] == [False]
    assert [e.count for e in _round(_many() + _four(tiles=(1, 2)), result="L").events if e.kind == "kill"] == [4]     # (2 telas bastam)


# ---------------------------------------------------------------- a 2ª já empurrada pela morte dele (``_stacks``)

def _pushed(notes):
    """M80 9/6 Bank round 8 (o vídeo em 1951,5 é 250,0 aqui): uma kill do Hotancold, a morte dele e, no meio, a 2ª kill,
    que todas as telas acham já na fileira 1. ``notes``: por tela, a nota da rede na linha de cima e na de baixo. Na tela 1 as duas
    só se encontram depois das 6 observações guardadas da 1ª."""
    out = []
    for k, (p, q) in enumerate(notes):
        first = (250.0, 11, (0, 0, 0, 1, 2, 2)) if k == 1 else (251.5, 8, (1, 2, 2, 2))
        out.append(_seen(k, *first, WHO, p=p, named=k == 1 or p > 0.9))
        out.append(_seen(k, 253.5 if k == 1 else 252.0, 9, (1,), WHO, p=q, named=False))
        out.append(_seen(k, 252.5, 11, (0,), victim=WHO))
    return out + [_seen(k, 250.0, 3, (0,), WHO, p=0.94) for k in (0, 4)]


def test_the_second_kill_found_already_pushed():
    rk = _round(_many() + _pushed([(0.98, 0.79), (0.96, 0.94), (0.22, 0.96), (0.59, 0.52), (0.74, 0.95)]), result="L")
    assert rk.kills == {WHO: 2} and rk.died == {WHO}


@pytest.mark.parametrize("notes", [
    [(0.98, 0.56), (0.96, 0.66), (0.95, 0.66), (0.81, 0.45), (0.98, 0.38)],      # 4FUN 10/23 Lair round 11: a de baixo é o aviso de
    [(0.98, 0.79), (0.80, 0.80), (0.22, 0.96), (0.59, 0.52), (0.74, 0.80)],      # quem morreu sozinho; e nenhuma tela nítida nas duas
    [(0.60, 0.60), (0.96, 0.94), (0.22, 0.96), (0.59, 0.52), (0.60, 0.95)],      # uma tela só com as duas acima de STACK_NET
])
def test_what_the_net_does_not_read_well_is_not_a_second_kill(notes):
    assert _kills(_pushed(notes)) == {WHO: 1}


def test_the_second_line_with_one_of_ours_dead_is_not_a_kill():
    lines_ = _pushed([(0.98, 0.95)] * 4)
    assert _kills(lines_) == {WHO: 2}
    for ln in lines_:
        if ln.obs[0].pos == 1 and ln.birth >= 252.0:
            ln.net_all = _notes(WHO, "GMZ", p=0.5)
    assert _kills(lines_) == {WHO: 1}


# ---------------------------------------------------------------- a 2ª seguida como a mesma linha (``_pushed_kills``)

def _joined(tiles=(1, 2, 3), n=19, above=2, row=1, first=0.97, second=0.97, same=0.80, victim=None, other=()):
    """M80 9/6 Chalet round 6 (o vídeo em 4713,0 é 200,0 aqui): uma kill do Hotancold e, 4 s depois, outra no lugar dela,
    uma trilha só de 19 quadros; a 1ª é achada de novo em cima quando a 2ª entra (``above``: quantas vezes; ``row``: a fileira).
    Devolve as linhas e as segundas metades."""
    long = [_seen(k, 200.0, n, (0,), WHO) for k in tiles]
    t = 200.0 + (n - KF.JOIN_LIFE) * KF.JOIN_STEP_S
    old = [_seen(k, t, above, (row,), WHO, p=0.9, named=False) for k in tiles if above]
    halves = [(ln, _notes(WHO, victim, p=second), _notes(WHO, p=first), same, 0.0) for ln in long]
    return long + old + list(other), halves


def _count(lines_, halves, **kw):
    rk = _decided(_many() + lines_, halves, **{"result": "L", **kw}).kills
    return {w: n for w, n in rk.kills.items() if n}, rk


def test_the_second_kill_takes_the_place_of_the_first():
    lines_, halves = _joined()
    kills, rk = _count(lines_, halves)
    assert kills == {WHO: 2}
    new, = [e for e in rk.events if e.spliced]
    assert new.t == pytest.approx(204.0) and {ln.tile for ln in new.spliced} == {1, 2, 3}
    assert rk.first_event().t == 200.0                              # a 2ª nunca é o primeiro duelo
    assert _count(lines_, [])[0] == {WHO: 1}                        # leituras de antes da 0.17.53: como era


@pytest.mark.parametrize("change", [
    dict(above=0),                          # a tela travou: a mesma linha por mais tempo, e nenhuma em cima
    dict(row=0),                            # a outra linha não está em cima
    dict(above=9),                          # a de cima dura mais que o resto da vida da 1ª: é outra linha
    dict(tiles=(1,)),                       # uma tela só
    dict(same=0.95),                        # o mesmo morto nas duas metades
    dict(second=0.60),                      # a rede sem certeza na 2ª metade
    dict(first=0.50),                       # nem na 1ª (metade dos recortes é de outra linha)
    dict(victim="GMZ"),                     # a vítima da 2ª é nossa
])
def test_what_is_not_the_place_of_the_first(change):
    lines_, halves = _joined(**change)
    assert _count(lines_, halves)[0] == {WHO: 1}


def test_not_twice_with_the_second_kill_already_counted():
    """Duas telas seguem as duas linhas, cada uma na dela: a 2ª já conta, e as emendadas não a contam outra vez."""
    other = [_seen(k, *x, WHO) for k in (5, 6) for x in ((200.0, 11, (0,)), (204.0, 11, (0,)))]
    lines_, halves = _joined(other=other)
    assert _count(lines_, halves)[0] == {WHO: 2} and _count(lines_, [])[0] == {WHO: 2}


def test_the_second_line_can_be_the_death_of_one_of_ours():
    """Uma kill dele e, 4 s depois, fogo amigo: a vítima sai apagada na 2ª metade (0,25), e duas telas que não emendaram leem a
    morte do Kason na mesma hora. É a mesma linha. A morte lida também numa tela emendada é outra linha."""
    def dead(*tiles):
        lines_, halves = _joined(other=[_seen(k, 204.0, 11, (0,), victim="Kason") for k in tiles])
        halves = [(ln, list(second), *rest) for ln, second, *rest in halves]
        for _, second, *_ in halves:
            second[len(KF.NAMES) + KF.NAMES.index("Kason")] = 0.25
        return _count(lines_, halves)[0]

    assert dead(5, 6) == {WHO: 1}
    assert dead(1, 5, 6) == {WHO: 2}


def test_who_is_dead_does_not_kill_again_and_never_six():
    long, _ = _joined(above=0)
    halves = [(204.0, ln, WHO) for ln in long]
    first = KF.FeedEvent(200.0, "kill", WHO, 1, 3, {}, lines=tuple(long))
    for dead, kills in ((201.0, 1), (204.0, 2)):                    # (morto no mesmo instante, ainda mata)
        rk = KF.RoundKills(events=[first, KF.FeedEvent(dead, "morte", WHO, 1, 3, {})], kills={WHO: 1}, died={WHO})
        assert KF._pushed_kills(rk, halves) is (kills == 2) and rk.kills == {WHO: kills}
    # o fogo amigo dele, tirado pela cor, pode ser a 2ª linha
    rk = KF.RoundKills(events=[first], kills={WHO: 1})
    assert not KF._pushed_kills(rk, halves, friendly=[KF.FeedEvent(204.0, "kill", WHO, 1, 2, {})])
    four = [_seen(k, t, 11, (0,), "Kason") for t in (120.0, 140.0, 160.0, 180.0) for k in (1, 2, 3)]
    lines_, halves = _joined(other=four)
    assert _count(lines_, halves, result="W")[0] == {"Kason": 4, WHO: 1}
    lines_, halves = _joined(other=four[3:])
    assert _count(lines_, halves, result="W")[0] == {"Kason": 3, WHO: 2}


def test_the_line_of_a_mate_in_the_other_tiles_is_not_his():
    """As telas que não emendaram leem a 2ª linha como do Kason."""
    lines_, halves = _joined(other=[_seen(k, 204.0, 11, (0,), "Kason") for k in (5, 6)])
    assert _count(lines_, halves)[0] == {WHO: 1, "Kason": 1}


# ---------------------------------------------------------------- a que só uma tela leu (``_hole``)

def _same_second(vacant=(7, 8), up=0.99, reads=()):
    """ARIAL 7/10 Kafe round 11 (o vídeo em 2667,5 é 250,0 aqui): "Kason -> ...", "GMZ -> ...", "GMZ -> ..." e "Hotancold -> ...". A tela
    6 lê as duas do GMZ; em ``vacant`` a 1ª não foi seguida: a fileira dela, entre a do Kason e a 2ª, está vaga. ``reads``: as
    linhas que essas telas seguem ali."""
    out = [_seen(6, 250.0, 11, (0, 0, 0, 0, 1, 2), "Kason"), _seen(6, 252.5, 11, (1, 2), "GMZ", p=up),
           _seen(6, 253.0, 9, (1,), "GMZ"), _seen(6, 253.0, 9, (0,), WHO)]
    for k in vacant:
        kason = _seen(k, 250.0, 9, (0, 0, 0, 0, 3, 3), "Kason")
        kason.obs = [KF.Obs(o.t + (1.0 if i > 3 else 0.0), o.pos, o.names, o.you) for i, o in enumerate(kason.obs)]
        out += [kason, _seen(k, 253.0, 11, (1,), "GMZ"), _seen(k, 253.5, 11, (0,), WHO)]
    return out + list(reads)


def test_the_row_that_two_tiles_leave_vacant():
    assert _kills(_same_second()) == {"Kason": 1, "GMZ": 2, WHO: 1}
    assert _kills(_same_second(vacant=(7,))) == {"Kason": 1, "GMZ": 1, WHO: 1}               # uma tela só com a fileira vaga
    assert _kills(_same_second(up=0.80)) == {"Kason": 1, "GMZ": 1, WHO: 1}                   # e a que a leu, sem certeza


def test_the_kill_of_the_vacant_row_is_marked_to_check():
    """Uma tela só leu a linha: a kill conta, e vai para a aba "Alertas" (a pilha que duas telas leem, não)."""
    rk = _round(_many() + _same_second(), result="L")
    new, = [e for e in rk.events if e.vacant]
    assert (new.who, new.count) == ("GMZ", 1)
    ev = RoundEvent(BANNER, BANNER + 3, 1, "L", "", 0.9, kills=rk)
    a, = C.conferir([MatchMap(1, [ev], name="Bank")], VideoSource(path=Path("v.mp4"), title="Fulanos 6/22", video_id="AbCdEfGhIjK"),
                    regras=["kill_fraca_fileira_vaga"], estrito=True)
    assert (a.nivel, a.jogador, a.campos) == (C.CONFERIR, "GMZ", ("kills",)) and "uma tela só" in a.motivo
    assert not any(e.vacant for e in _round(_many() + _pushed([(0.98, 0.95)] * 4), result="L").events)


def test_the_row_is_not_vacant_with_another_line_in_it():
    """As outras telas seguem uma linha ali, sem nome nosso: "GMZ" na tela 6 é a borda da linha de baixo."""
    reads = [_seen(k, 253.0, 10, (2,), named=False) for k in (7, 8)]
    assert _kills(_same_second(reads=reads)) == {"Kason": 1, "GMZ": 1, WHO: 1}


@pytest.mark.parametrize("older, rows, vacant", [
    ((250.0, 11), (0, 0, 3), True),
    ((250.0, 11), (0, 0, 1), False),         # a mais velha está logo acima: nada no meio
    ((250.0, 11), (0, 0, 2), True),
    ((251.5, 9), (3,), False),               # a de cima não é mais velha
])
def test_the_feed_leaves_no_row_vacant(older, rows, vacant):
    low = _seen(1, 251.0, 9, (0,), "GMZ")
    assert KF._hole(low, 1, [low, _seen(1, *older, rows, "Kason")]) is vacant
    assert not KF._hole(low, 1, [low])                           # sem nenhuma acima, não se sabe


# ---------------------------------------------------------------- o adversário das duas, nas leituras de antes

def _names(asks, plays, kind=M.KILL):
    """Os nomes que a refação dá aos lances do GMZ, cada um com as linhas ``asks`` dele, pelos lances gravados ``plays`` (os índices
    das linhas e o nome lido)."""
    feed = [_seen(k, 100.0, 11, (0,), "GMZ") for k in range(4)]
    said = [M.Moment("GMZ", kind, "1:00", 100.0, "", OP.Ask(feed[i] for i in at)) for at in asks]
    ev = RoundEvent(110.0, 113.0, 1, "W", "", 0.9, kills=KF.RoundKills({}, set(), [], moments=said))
    raw = [{"tela": ln.tile, "t": ln.birth, "n": 11, "obs": [[o.t, o.pos] for o in ln.obs]} for ln in feed]
    OP.fill([MatchMap(1, [ev], name="Bank")], {"linhas": raw, OP.KEY: {"lances": [
        [0, 1, OP.KINDS[kind], "GMZ", list(at), name] for at, name in plays]}})
    return [m.opponent for m in ev.kills.moments]


@pytest.mark.parametrize("asks, plays, names", [
    ([(0, 1, 2)], [((0, 1, 2), "Zed.XYZ")], ["Zed.XYZ"]),
    ([(0, 1, 2), ()], [((0, 1, 2), "Zed.XYZ")], ["Zed.XYZ", "?"]),                        # a kill achada depois não tem linha dela
    ([(0,), (1, 2)], [((0, 1, 2), "Zed.XYZ")], ["?", "Zed.XYZ"]),                         # a linha que contava junto virou outra kill
    ([(0,), (1, 2)], [((0,), "Ive.XYZ"), ((1, 2), "Zed.XYZ")], ["Ive.XYZ", "Zed.XYZ"]),
    ([(0, 1, 2)], [((0,), "?"), ((1, 2), "Zed.XYZ")], ["Zed.XYZ"]),                       # dois lances gravados que hoje são um
    ([(3,)], [((0, 1, 2), "Zed.XYZ")], ["?"]),
])
def test_one_name_already_read_is_of_one_kill(asks, plays, names):
    assert _names(asks, plays) == names


def test_the_death_without_a_line_keeps_the_only_name():
    assert _names([()], [((0, 1), "Zed.XYZ")], kind=M.DEATH) == ["Zed.XYZ"]
