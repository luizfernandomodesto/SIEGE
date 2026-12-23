"""Kills que o programa inventava na grade: a mesma linha do feed contada duas vezes.

- a linha achada de novo por telas que a tinham perdido, e que some junto com a linha inteira das outras telas
  (``killfeed._same_end``; SCARZ 5/27 Clubhouse round 6, Tryout 5/5 Lair round 9 e SSG 6/16 parte 1 Fortress round 9);
- a linha que nasceu na faixa de um aviso do jogo, segundos antes da kill (``killfeed._late_name``; OL 9/1 Border round 4);
- a kill do fim de um round contada de novo no começo do seguinte, quando ele é comprido (``killfeed._windows``; SSG 8/17
  Lair round 7).

As linhas de ``data/feed_kills_a_mais.json.gz`` são das lives de treino, com a segunda leitura (as notas da rede)."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import pytest

from r6rounds import killfeed as KF
from r6rounds.cause import OBJECTIVE
from r6rounds.rounds import MatchMap
from tests.test_killfeed import _decided, _round as _banner, _reborn_case
from tests.test_killfeed_curta import _round
from tests.test_killfeed_troca_e_resto import _many, _row

DATA = Path(__file__).parent / "data" / "feed_kills_a_mais.json.gz"


def _case(name: str) -> list[KF.Line]:
    with gzip.open(DATA, "rt", encoding="utf-8") as fh:
        rows = json.load(fh)[name]
    out = []
    for d in rows:
        ln = KF.Line.from_dict(d)
        if "alt" in d:
            ln.alt, ln.alt_net = KF.Line.from_dict({**d, "obs": d["alt"]}).obs, d["alt_net"]
        ln.net_p, ln.net_all = d.get("net_p"), d.get("net_all")
        out.append(ln)
    return out


# ---------------------------------------------------------------- os rounds de verdade

def test_the_kill_found_again_above_our_death_is_the_same_kill():
    """SCARZ 5/27 Clubhouse round 6 (perdido): "GMZ.100T -> Nina666.SCARZ" (1433,0) é a única kill do GMZ. A morte dele a
    empurra para cima em 1436,0, e as telas 4 e 6 a acham de novo: saía GMZ 2."""
    lines_ = _case("scarz_5_27_clubhouse_r6")
    rk = _decided(lines_, [(6, 1438.5, "L")])
    assert rk.kills == {"Spiritz": 1, "GMZ": 1, "Atom": 1}
    assert [e.t for e in rk.events if (e.kind, e.who) == ("kill", "GMZ")] == [1433.0]


def test_the_kill_under_the_defuser_message_is_one():
    """Tryout 5/5 Lair round 9 (ganho na desativação): "DROPPED DEFUSER FOUND" na altura do feed em 16919,5 e "GMZ.100T ->
    Yuzus.Falcon" em 16921. As telas 1, 3 e 5 a seguem desde o aviso (a kill de 16919,5), e a 1 e a 3 a acham de novo em
    16924,5; ela some em 16926,5 com a das telas 0 e 2. Saía GMZ 4; são 3."""
    round_ = _banner(9, 16937.0, cause=OBJECTIVE)
    KF.decide([MatchMap(1, [round_], name="Lair")], _case("tryout_5_5_lair_r9"))
    assert round_.kills.kills == {"Atom": 1, "GMZ": 3}


def test_the_kill_that_came_over_a_message_of_the_game_is_one():
    """OL 9/1 Border round 4 (perdido): "PLANTED THE DEFUSER" na altura do feed em 4257,0; "GMZ.100T -> Trevmak" entra no
    lugar dele em 4258,5 nas telas 3, 4 e 5 e nasce sozinha nas telas 2 e 4. O GMZ matou 2 no round (saía 3)."""
    rk = _decided(_case("ol_9_1_border_r4"), [(4, 4260.5, "L")])
    assert rk.kills == {"Spiritz": 1, "GMZ": 2}
    assert [e.t for e in rk.events if (e.kind, e.who) == ("kill", "GMZ")] == [4232.5, 4257.0]


def test_the_last_kill_of_a_round_is_not_the_first_of_a_long_one():
    """SSG 8/17 Lair: o round 6 acaba com 2 kills do Atom em 5005,5, e a tela 8 mostra a 2ª em 5006,0, o 1º instante da janela
    do round 7. O round 7 durou 471 s, e só o round de até 420 s tinha os 75 s sem kills do começo: a linha contava também no
    7 (Atom 2, OPK dele). O round 7: WATERMAN mata o GMZ (OPD), Kason 2 e Atom 1."""
    before, long_ = _banner(6, 5005.0, cause="kills"), _banner(7, 5476.0, result="L", cause="kills")
    before.t_end = 5005.5                           # (como na live: o banner some logo)
    KF.decide([MatchMap(1, [before, long_], name="Lair")], _case("ssg_8_17_lair_r6_r7"))
    assert before.kills.kills["Atom"] == 2
    rk = long_.kills
    assert rk.kills == {"Kason": 2, "Atom": 1}
    assert rk.opening == ("Gomez", "OPD")


def test_a_real_second_kill_that_ends_with_the_first_counts():
    """C9 12/6 Kafe round 10 (gabarito: GMZ 2, Kason 1): a 2ª kill do GMZ (8619,0) sai do lugar dela 2 s depois, quase junto com
    o fim da 1ª (8615,5 a 8620,5). As telas mostram as duas vivas: são duas."""
    rk = _decided(_case("c9_12_6_kafe_r10"), [(10, 8663.5, "L")])
    assert rk.kills["GMZ"] == 2


def test_a_long_round_has_the_quiet_seconds_too():
    match = MatchMap(1, [_banner(1, 400.0), _banner(2, 900.0), _banner(3, 1100.0)], name="Lair")
    assert {ev.round_no: q for ev, _, _, q in KF._windows([match])} == {1: 0.0, 2: KF.QUIET_S, 3: KF.QUIET_S}


# ---------------------------------------------------------------- as duas regras

KEY = ("kill", "GMZ")


def _same(rule, first, again, others=()):
    """``rule`` (``_same_end`` ou ``_late_name``) diz que as linhas ``again`` são as da kill já contada ``first``?"""
    lines_ = [*first, *again, *others]
    by_tile = {k: [ln for ln in lines_ if ln.tile == k] for k in {ln.tile for ln in lines_}}
    keyof = {id(ln): KEY for ln in (*first, *again)} | {id(ln): None for ln in others}
    return rule([(ln, (0.9, 0.2)) for ln in again], [first], by_tile, keyof, KEY)


def _again(tiles=(3, 4), t=253.0, n=5, **kw):
    return [_row(k, t, n=n, kill="GMZ", **kw) for k in tiles]


@pytest.mark.parametrize("again, others, same", [
    (_again(), (), True),
    (_again(n=11), (), False),              # viveu uma vida inteira: é outra kill
    (_again(n=7), (), False),               # acabou depois da 1ª
    (_again(n=3), (), False),               # a leitura acabou ali: o fim junto não prova nada
    (_again((1, 3, 4)), (), False),         # a tela 1 mostra as duas vivas
    (_again(), (1,), True),                 # uma tela inteira calada basta
    (_again(), (1, 2), False),              # as telas da 1ª têm uma linha nova sem nome na hora: pode ser a 2ª kill
])
def test_the_line_that_ends_with_a_whole_one_is_the_same(again, others, same):
    first = [_row(k, 250.0, kill="GMZ") for k in (1, 2)]
    assert _same(KF._same_end, first, again, [_row(k, 253.0, n=5, named=False) for k in others]) is same


def test_a_joined_line_does_not_show_two_kills():
    """SCARZ 5/27 Clubhouse round 6: a tela 4 seguiu a linha do GMZ pela da kill do Atom, nascida no lugar dela (18 quadros), e
    acha a do GMZ de novo em cima. Não são as duas vivas: a comprida é uma emendada."""
    first = [_row(1, 250.0, kill="GMZ"), _row(4, 250.0, n=18, kill="GMZ")]
    assert _same(KF._same_end, first, _again(rows=(1,)))


def _over_message(tile, t=250.0, name_at=251.5, n=8):
    """A linha nascida com um aviso em ``t``; o nome só aparece em ``name_at``."""
    ln, blank = _row(tile, t, n=n, kill="GMZ"), _row(tile, t, n=n, named=False)
    ln.obs = [o if o.t >= name_at else b for o, b in zip(ln.obs, blank.obs)]
    return ln


def test_when_the_name_shows_up_in_the_line():
    w = KF.NAMES.index("GMZ")
    assert KF._name_shown(_row(1, 250.0, kill="GMZ"), w) == 250.0
    assert KF._name_shown(_over_message(1), w) == 251.5
    assert KF._name_shown(_over_message(1, name_at=250.5), w) == 250.0          # a linha que ainda aparecia
    assert KF._name_shown(_row(1, 250.0, named=False), w) == 250.0              # sem o nome em nenhum quadro
    # o nome só na segunda leitura
    ln, seen = _row(1, 250.0, named=False), _row(1, 250.0, kill="GMZ")
    ln.alt = [o for o in seen.obs if o.t == 251.5]
    assert KF._name_shown(ln, w) == 251.5


@pytest.mark.parametrize("again, others, same", [
    (_again(t=252.0), (), True),
    (_again((2, 3), t=253.0), (), True),
    (_again(t=253.5), (), False),           # bem depois de o nome aparecer: outra kill
    (_again((2, 3), t=252.0), (), False),   # a tela 2 mostra as duas vivas
    (_again(t=252.0), (1,), False),         # linha nova sem nome numa tela da 1ª
])
def test_a_line_born_with_the_message_is_the_kill_of_the_other_tiles(again, others, same):
    first = [_over_message(1), _over_message(2, n=5)]
    blank = [_row(k, 252.0, n=5, named=False) for k in others]
    assert _same(KF._late_name, first, again, blank) is same
    # com o nome à vista desde o começo numa tela, a 2ª linha é outra kill
    assert not _same(KF._late_name, [first[0], _row(2, 250.0, n=5, kill="GMZ")], again, blank)


def test_the_kill_found_again_after_the_message_without_a_name():
    """SSG 6/16 parte 1 Fortress round 9: a kill do Spiritz de 5716,0 entra nas telas 4 e 5 na faixa de um aviso, some e volta
    em 5718,5, e acaba com a das telas 2 e 3: uma kill."""
    evs = [e for e in KF.events(_reborn_case("ssg_6_16_p1_fortress_r9"), owners={}, grid=True) if e.kind == "kill"]
    assert [(e.t, e.reborn) for e in evs if not e.needed_only] == [(5716.0, False), (5718.5, True)]


def test_the_copy_counts_again_in_the_won_round_that_needs_it():
    """As duas regras só marcam a cópia (``FeedEvent.reborn``): no round ganho por eliminação com 4 kills, ela é a 5ª."""
    other = [_row(k, t, kill=who) for who, t in (("Atom", 200.0), ("Kason", 210.0), ("Spiritz", 220.0)) for k in (1, 2, 3)]
    lines_ = _many() + other + [_over_message(k) for k in (1, 2)] + _again(t=252.0)
    assert _round(lines_, result="W").kills == {"Atom": 1, "Kason": 1, "Spiritz": 1, "GMZ": 2}
    assert _round(lines_, result="L").kills == {"Atom": 1, "Kason": 1, "Spiritz": 1, "GMZ": 1}
