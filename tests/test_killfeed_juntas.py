"""As regras do kill feed da 0.17.63 juntas: situações por que passam duas ou mais das frentes dela, montadas à mão a partir de um
sorteio de partidas inventadas. A regra de uma não pode desfazer nem repetir a da outra."""

from __future__ import annotations

import pytest

from r6rounds import killfeed as KF
from tests.test_killfeed_conta import _kills
from tests.test_killfeed_curta import BANNER, _round
from tests.test_killfeed_empilhadas import _seen
from tests.test_killfeed_tk_deles import _event, _played
from tests.test_killfeed_tk_rede import _colored, _notes
from tests.test_killfeed_troca_e_resto import _many, _row
from tests.test_killfeed_ultima_morte import BLURRED


# --- a linha da nossa morte (``_own_rows``) que é a nossa própria kill

def _alike(*sides):
    """"GMZ.100T -> Atomic.XYZ": duas telas leem a morte do Atom, pelo nick parecido, e a leitura com os nicks aprendidos dá a kill
    do GMZ nas quatro. ``sides``: o lado pela cor em cada tela."""
    net = _notes({"GMZ": 0.60}, {"Atom": 0.50})
    rows = [_row(k, 240.0, victim="Atom", net=net) if k < 2 else _row(k, 240.0, named=False, net=_notes({"GMZ": 0.35}, {}))
            for k in range(4)]
    return _colored(rows, *sides), [_event("GMZ", *((k, 240.0, 0) for k in range(4)))]


@pytest.mark.parametrize("sides, counts", [
    ((1.0, 0.95, 0.98, 1.05), True),            # a cor é a de uma kill nossa: a "morte" é ela mesma
    ((1.0, 0.05, 0.98, 1.05), True),            # uma tela com a cor do fundo não muda isso
    ((-1.0, -0.95, -0.98, -1.05), False),       # é mesmo a morte dele: a linha não prova kill nenhuma
    ((1.0, -0.95, -0.98, -1.05), False),
    ((None, None, None, None), False),          # sem a cor não se sabe
])
def test_a_victim_with_a_nick_like_ours_does_not_cost_the_kill(sides, counts):
    lines_, extra = _alike(*sides)
    assert _played(_kills("Kason", n=4) + lines_, extra).kills == ({"Kason": 4, "GMZ": 1} if counts else {"Kason": 4})


@pytest.mark.parametrize("sides, counts", [
    ((0.14, None, -0.21, -0.13, 0.78), False),  # fogo amigo: a cor de uma tela só, a do fundo, não faz dela kill
    ((1.0, None, 0.10, 0.98, 0.78), True),
])
def test_one_tile_with_a_wrong_color_does_not_make_a_kill_of_our_teamkill(sides, counts):
    """"GMZ.100T -> Atom.100T", com outro fogo amigo nosso embaixo no mesmo quadro nas telas 1, 3 e 4, e a leitura com os nicks aprendidos
    dá a kill do GMZ na 1 e na 4, que a rede quase não lê."""
    up, sure, weak = (1, 3, 4), _notes({"GMZ": 0.93}, {"Atom": 0.95}), _notes({"GMZ": 0.31}, {"Atom": 0.28})
    lines_ = _colored([_row(k, 240.0, rows=(k in up,), victim="Atom", net=weak if k == 4 else sure) for k in range(5)], *sides)
    lines_ += [_row(k, 240.0, victim="Kason") for k in up]
    extra = [_event("GMZ", (1, 240.0, 1), (4, 240.0, 1))]
    assert _played(_kills("Hotancold", n=3) + lines_, extra).kills == ({"Hotancold": 3, "GMZ": 1} if counts else {"Hotancold": 3})


# --- a pilha de kills (``_chain``) nas telas atrasadas

def _late(tiles, n=3):
    """Três kills do Spiritz, com a morte do Hotancold entre a 1ª e a 2ª. As telas 1 a 3 mostram a 1ª em 250,0; as ``tiles``, atrasadas,
    só em 253,0, a menos de GROUP_GAP_S da 2ª das outras, e nelas as três formam uma pilha."""
    out = []
    for k in (1, 2, 3):
        out += [_seen(k, 250.0, 10, (0, 0, 0, 0, 1, 1), "Spiritz"), _seen(k, 252.0, 10, (0, 0, 0, 1), victim="Hotancold"),
                _seen(k, 253.5, 10, (0, 0, 0, 0, 0, 1), "Spiritz")]
        out += [_seen(k, 256.0, 7, (0,), "Spiritz")] if n == 3 else []
    for k in tiles:
        out += [_seen(k, 253.0, 7, (0, 0, 1, 1, 2, 2), "Spiritz"), _seen(k, 254.0, 10, (0, 1), victim="Hotancold"),
                _seen(k, 254.5, 10, (0, 0, 0, 0, 0, 1), "Spiritz")]
        out += [_seen(k, 257.0, 7, (0,), "Spiritz")] if n == 3 else []
    return out


@pytest.mark.parametrize("n", [2, 3])
def test_the_late_tiles_do_not_add_the_kill_before_to_the_pile(n):
    """A 1ª kill já conta sozinha, pelas telas em dia: a linha dela nas atrasadas não é mais uma da pilha."""
    assert _round(_many() + _late((4, 5, 6), n), result="L").kills == {"Spiritz": n}
    assert _round(_many() + _late((), n), result="L").kills == {"Spiritz": n}


@pytest.mark.parametrize("side, net, n", [(0.05, None, 2), (0.05, 0.24, 2), (0.05, 0.69, 3), (1.0, None, 3), (None, None, 3)])
def test_their_teamkill_next_to_our_kill_is_not_one_more_of_the_pile(side, net, n):
    """"SpiriTo.XYZ -> Gomes.XYZ", lida Spiritz, em cima da kill dele no mesmo quadro, e outra kill dele 3 s depois, embaixo da morte do
    Kason, quando a do fogo amigo já saiu: com os dois nomes da mesma cor, ela não é mais uma da pilha, a não ser que a rede dê o nome dele
    como quem matou. (As telas 2 a 4 são atrasadas.)"""
    lines_ = []
    for k in range(5):
        t = 250.0 + (1.5 if k > 1 else 0.0)
        lines_ += _colored([_seen(k, t, 5, (1, 1, 1, 2, 2), "Spiritz")], side)
        lines_[-1].net_all = None if net is None else _notes({"Spiritz": net}, {})
        lines_ += _colored([_seen(k, t, 11, (0, 0, 0, 1, 1, 2), "Spiritz"), _seen(k, t + 3.0, 11, (0,), "Spiritz")], 1.0, 1.0)
        lines_ += [_seen(k, t + 1.5, 11, (0, 0, 0, 1, 1, 1), victim="Kason")]
    assert _round(_many() + lines_, result="L").kills == {"Spiritz": n}


def _pile(late=(), again=()):
    """Três kills do Spiritz em 3 s, com a morte do Hotancold entre a 1ª e a 2ª: a 3ª entra quando a 1ª já saiu. As telas 1 a 3 mostram a
    pilha inteira. Nas ``late``, 2,5 s atrasadas, a 2ª não tem nome, e a 3ª vem mais de GROUP_GAP_S depois das outras. As ``again``
    acham a 3ª de novo."""
    out = []
    for k, wait in [(k, 0.0) for k in (1, 2, 3)] + [(k, 2.5) for k in late]:
        out += [_seen(k, 250.0 + wait, 5, (0, 1, 1, 2, 2), "Spiritz"), _seen(k, 250.5 + wait, 5, (0, 0, 1, 1, 1), victim="Hotancold"),
                _seen(k, 253.0 + wait, 11, (0,), "Spiritz")]
        out += [_seen(k, 251.5 + wait, 11, (0, 0, 0, 1), "Spiritz")] if not wait else [_row(k, 251.5 + wait, rows=(0, 0, 0, 1))]
    return out + [_seen(k, 256.0, 2, (0,), "Spiritz") for k in again]


@pytest.mark.parametrize("more", [{}, dict(late=(4,)), dict(late=(4, 5, 6)), dict(again=(2,))])
def test_the_last_of_the_pile_seen_later_is_not_one_more(more):
    assert _round(_many() + _pile(**more), result="L").kills == {"Spiritz": 3}


@pytest.mark.parametrize("rows, kills", [
    (((1, 253.0, 0), (2, 253.0, 0)), 3),                # as linhas da 3ª da pilha
    (((4, 255.5, 0), (5, 255.5, 0)), 3),                # as mesmas nas telas atrasadas
    (((1, 246.0, 0), (2, 246.0, 0)), 4),                # uma kill de antes
])
def test_the_reading_with_learned_nicks_does_not_count_the_pile_again(rows, kills):
    assert _played(_pile((4, 5)), [_event("Spiritz", *rows)], result="L", cause=None).kills == {"Spiritz": kills}


# --- as linhas que a leitura com os nicks aprendidos perde ou troca

def test_the_line_left_without_our_death_can_be_a_late_copy():
    """A kill do GMZ nas telas 0 a 3 e, 2,5 s depois, na 4 e na 5. A leitura com os nicks aprendidos junta a da tela 4 com a morte do
    Atom na 2: sem a morte, sobra a cópia que a leitura de sempre já descartou."""
    lines_ = [_row(k, 240.0 + (2.5 if k > 3 else 0.0), kill="GMZ") for k in range(6)]
    lines_ += [_row(k, 244.5 + (2.5 if k > 3 else 0.0), victim="Atom") for k in range(6)]
    rk = _played(lines_, [_event("GMZ", (4, 242.5, 0), (2, 244.5, 0))], result="L", cause=None)
    assert rk.kills == {"GMZ": 1} and rk.died == {"Atom"}


def test_the_line_of_a_counted_kill_is_not_the_one_of_our_death_at_the_same_time():
    """A kill do GMZ sai em 240,0 na tela 3 e em 241,5 na 4, na hora em que as telas 2 e 3 mostram a morte do Kason. A leitura com os
    nicks aprendidos vê essa linha da tela 4 e as das telas 1 e 0, mais atrasadas: sem a da tela 4 a kill mudava de hora e contava outra vez."""
    lines_ = [_row(3, 240.0, kill="GMZ"), _row(4, 241.5, kill="GMZ")] + [_row(k, t, victim="Kason") for k, t in ((3, 241.5), (2, 241.5), (1, 243.0), (0, 243.5))]
    late = [_row(1, 242.0, rows=(0, 0, 1, 1, 1, 1), kill="GMZ"), _row(0, 243.5, rows=(1,), kill="GMZ")]     # (a morte entra embaixo delas)
    fe = KF.replace(_event("GMZ", (4, 241.5, 0), (1, 242.0, 0), (0, 243.5, 1)), lines=(_row(4, 241.5, kill="GMZ"), *late))
    rk = _played(lines_, [fe], result="L", cause=None)
    assert rk.kills == {"GMZ": 1} and rk.died == {"Kason"}


@pytest.mark.parametrize("rows", [
    [(2, 244.0, 0)],                                            # só a tela atrasada
    [(0, 242.5, 0), (1, 242.5, 0), (2, 244.0, 0)],              # a segunda kill, nas telas que a leitura com os nicks aprendidos acha
])
@pytest.mark.parametrize("also", [False, True])
def test_one_of_two_kills_already_counted_together_is_not_a_third(also, rows):
    """Duas kills do Hotancold em 2,5 s, nas 5 telas, com a tela 2 atrasada, contadas juntas a partir de 240,0. A leitura com os nicks
    aprendidos dá a segunda sozinha, longe dessa hora: as linhas dela já contam, também com a morte do Spiritz nas outras telas ali."""
    lines_ = [_row(k, 240.0 + d + (1.5 if k == 2 else 0.0), rows=(0,) if d else (0,) * 5 + (1,), kill="Hotancold")
              for d in (0.0, 2.5) for k in range(5)]
    if also:
        lines_ += [_row(k, 244.0, victim="Spiritz") for k in (1, 3)]
    rk = _played(lines_, [_event("Hotancold", *rows)], result="L", cause=None)
    assert rk.kills == {"Hotancold": 2} and rk.died == ({"Spiritz"} if also else set())


def _of(who, kind, count, *rows, **kw):
    """Um evento do round com as linhas (tela, hora, fileira)."""
    lines_ = tuple(_row(k, t, rows=(pos,), **{"kill" if kind == "kill" else "victim": who}) for k, t, pos in rows)
    return KF.FeedEvent(min(x.birth for x in lines_), kind, who, count, len({x.tile for x in lines_}), lines=lines_, **kw)


@pytest.mark.parametrize("count, same", [(2, False), (3, True)])
def test_a_kill_the_main_reading_left_out_of_the_count_still_enters(count, same):
    """Três kills do Kason em 5,5 s, com três linhas em cada tela: contadas duas, a que a outra leitura dá sozinha é a que falta."""
    e = _of("Kason", "kill", count, *((k, 240.0 + d, 0) for k in range(3) for d in (0.0, 1.5, 5.5)))
    assert KF._one_of(_of("Kason", "kill", 1, *((k, 245.5, 0) for k in range(3))), e) is same


@pytest.mark.parametrize("two, enters", [(False, False), (True, True)])
def test_the_late_copy_of_a_kill_with_more_lines_than_the_count_can_be_the_missing_one(two, enters):
    """Uma kill do Kason nas telas 0 a 2 e, 2,5 s depois, na 3, que a leitura de sempre deu como cópia. Com duas linhas dele ao mesmo
    tempo na tela 1 e uma só contada, a da tela 3, sem a linha da morte do Atom, pode ser a outra."""
    kill = _of("Kason", "kill", 1, (0, 240.0, 0), (1, 240.0, 1), *([(1, 240.0, 0)] if two else []), (2, 240.0, 0))
    death, copy = _of("Atom", "morte", 1, (0, 243.5, 0), (2, 243.5, 0)), _of("Kason", "kill", 1, (3, 242.5, 0), reborn=True)
    rk = KF.RoundKills({"Kason": 1}, events=[kill, death], died={"Atom"})
    extra = [_of("Kason", "kill", 1, (3, 242.5, 0), (1, 243.5, 0))]
    good, bad = KF._own_extra(extra, rk, KF._apart_index([]), {}, [copy])
    assert not bad and [[x.tile for x in fe.lines] for fe in good] == ([[3]] if enters else [])


@pytest.mark.parametrize("sides, dies", [
    ((1.0, 0.95, None, 1.05, 0.98), False),             # a cor é a de uma kill nossa: o nick é do adversário
    ((None,) * 5, True),                                # sem a cor não se sabe
    ((-1.0, -0.95, None, -1.05, -0.98), True),
])
def test_nobody_of_ours_dies_in_a_line_with_the_color_of_our_kill(sides, dies):
    """"SpiriTz.100T -> Gomes.XYZ", com a morte do Atom embaixo no mesmo quadro: a leitura com os nicks aprendidos dá a do GMZ."""
    shot = _colored([_row(k, 240.0, rows=(1,), kill="Spiritz", net=_notes({"Spiritz": 0.70}, {"GMZ": 0.25})) for k in range(5)], *sides)
    fe = _event("Spiritz", (1, 240.0, 1), (3, 240.0, 1))
    fe = KF.replace(fe, kind="morte", who="GMZ")
    rk = _played(shot + [_row(k, 240.0, victim="Atom") for k in range(5)], [fe], result="L", cause=None)
    assert rk.kills == {"Spiritz": 1} and rk.died == ({"Atom", "GMZ"} if dies else {"Atom"})


# --- a morte fraca de uma tela só (``WIPED_VICTIM``) no round que o motivo borrado diz que foi perdido por eliminação

def _two_in_one(tile, t, first, then):
    """Uma trilha com duas mortes: 3 quadros da de ``first`` e os outros da de ``then``, que entrou na mesma fileira."""
    ln = _seen(tile, t, 14, (0, 1, 1, 1, 2, 2), victim=then)
    for i, ob in enumerate(ln.obs):
        who, x = (first, 0.83) if i < 3 else (then, 0.93)
        ob.names[:] = [(x if w == who else 0.42, w == who, 0.3, False) for w in KF.NAMES]
    ln.net_all = _notes({}, {first: 0.47, then: 0.48})
    return ln


@pytest.mark.parametrize("t, opening, wiped", [
    (BANNER - 60.0, ("Spiritz", "OPD"), ["GMZ"]),              # na mesma hora e fileira da morte do Spiritz: a trilha começa nela
    (BANNER - 70.0, ("Gomez", "OPD"), []),                     # sem ninguém ali: a linha diz a hora da morte do GMZ
])
def test_the_weak_line_that_starts_in_another_death_does_not_open_the_round(t, opening, wiped):
    """Os 5 morreram, e a morte do GMZ só foi lida numa tela em que a trilha é a da morte do Spiritz emendada na dele: a hora é a da
    primeira, e ela não faz dele o 1º duelo. (Com o motivo borrado, o 1º duelo da 0.17.62 saía certo.)"""
    rest = [_row(k, BANNER - 60.0 + (1.5 if k else 0.0), victim="Spiritz") for k in range(3)]           # (as telas 1 e 2 são atrasadas)
    rest += [_row(k, BANNER - 58.5 + 10.0 * i, victim=w) for i, w in enumerate(("Kason", "Hotancold", "Atom")) for k in (0, 1, 2, 9)]
    rk = _round(_many() + rest + [_two_in_one(9, t, "Spiritz", "GMZ")], result="L", reason=BLURRED)
    assert rk.died == set(KF.NAMES) and rk.opening == opening and rk.wiped == wiped
