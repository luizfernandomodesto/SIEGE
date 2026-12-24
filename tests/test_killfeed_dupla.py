"""A kill contada duas vezes no mesmo round (0.17.57): a cópia (a mesma linha do feed, achada de novo) é o último recurso da
conta do round ganho, e duas trilhas da mesma tela só são duas linhas quando algum quadro mostra as duas."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import pytest

from r6rounds import killfeed as KF
from r6rounds.rounds import MatchMap, RoundEvent
from tests.test_killfeed_conta import BANNER, _decided, _kills, _line, _single


def _case(name: str) -> list:
    """As linhas do feed da grade de um round de live de treino (o formato do leituras.json.gz)."""
    with gzip.open(Path(__file__).parent / "data" / "feed_dupla.json.gz", "rt", encoding="utf-8") as fh:
        return [KF.Line.from_dict(d) for d in json.load(fh)[name]]


def _played(name: str, banner: float, result: str = "W"):
    ev = RoundEvent(t_start=banner, t_end=banner + 3, round_no=1, result=result, how="", confidence=1.0, cause="kills")
    KF.decide([MatchMap(1, [ev], name="Mapa")], _case(name))
    return ev.kills


def _twice(who="GMZ", t=240.0):
    """A kill de ``who`` nas telas 0 e 1, que o rastreio perde 2,5 s depois e acha de novo na fileira de cima."""
    return [_line(tile, t, n=5, kill={who: 0.90}) for tile in (0, 1)] + [
        _line(tile, t + 2.5, n=6, pos=1, kill={who: 0.90}) for tile in (0, 1)]


def _where(rk) -> list[tuple[float, str, int]]:
    return [(e.t, e.who, e.count) for e in rk.events if e.kind == "kill"]


# --- a cópia por último

def test_the_copy_only_counts_when_no_real_line_completes_the_round():
    """3 kills do Kason, 1 do GMZ e a cópia dela: com a linha do Atom que uma tela lê, a 5ª é a do Atom; sem nenhuma linha,
    a cópia volta, como antes."""
    rk = _decided(_kills(n=3) + _twice() + _single())
    assert rk.kills == {"Kason": 3, "GMZ": 1, "Atom": 1}
    assert not any(t == 242.5 for t, *_ in _where(rk))
    rk = _decided(_kills(n=3) + _twice())
    assert rk.kills == {"Kason": 3, "GMZ": 2} and (242.5, "GMZ", 1) in _where(rk) and rk.last_hint is None


def test_the_last_kill_at_the_banner_comes_before_the_copy():
    """vs DZ 6/11 Labs round 7: "GMZ.100T -> Shuttle.DZ" (8498,5) subiu e uma tela a achou de novo em 8501,0: contava duas
    vezes, e "Hotancold.100T -> Solo.DZ" (8501,0, nas 5 telas, junto com o banner) ficava de fora."""
    rk = _played("dz_6_11_labs_r7", 8501.0)
    assert rk.kills == {"Spiritz": 1, "Kason": 2, "GMZ": 1, "Hotancold": 1}
    assert (8501.0, "Hotancold", 1) in _where(rk) and (8501.0, "GMZ", 1) not in _where(rk)


def test_the_copy_does_not_count_in_the_round_that_does_not_need_it():
    assert _decided(_kills(n=3) + _twice(), result="L").kills == {"Kason": 3, "GMZ": 1}
    assert _decided(_kills(n=4) + _twice()).kills == {"Kason": 4, "GMZ": 1}


# --- a linha com o nome em dúvida não tira a cópia

def _contested(names=("Spiritz", "Spiritz")):
    """A linha lida "Atom" na tela 3, com outro dos nossos na frente, sem nota para o nome, nas telas 0 e 1."""
    return [_line(3, 250.0, kill={"Atom": 0.74})] + [
        _line(tile, 250.0, kill={who: 0.55, "Kason": 0.50}) for tile, who in enumerate(names)]


def test_a_line_with_another_name_ahead_on_more_tiles_does_not_replace_the_copy():
    """Mais telas da linha têm o Spiritz na frente do que o Atom: o nome está em dúvida, e o round fica como estava."""
    assert _decided(_kills(n=3) + _twice() + _contested()).kills == {"Kason": 3, "GMZ": 2}
    # uma tela para cada nome: a que leu vale
    assert _decided(_kills(n=3) + _twice() + _contested(("Spiritz", "Hotancold"))).kills == {
        "Kason": 3, "GMZ": 1, "Atom": 1}
    # sem cópia à espera, a CONTA-F continua a de sempre
    assert _decided(_kills(n=4) + _contested()).kills == {"Kason": 4, "Atom": 1}


@pytest.mark.parametrize("kill, replaces", [
    ({"Atom": KF.RENAME_MIN}, True), ({"Atom": KF.RENAME_MIN - 0.01}, False),
    ({"Atom": 0.75, "GMZ": 0.75 - KF.RENAME_MARGIN}, True), ({"Atom": 0.75, "GMZ": 0.75 - KF.RENAME_MARGIN + 0.01}, False)])
def test_the_name_needs_the_score_of_a_change_of_name(kill, replaces):
    """Para tirar a cópia, a nota e a folga da troca de nome (``_rename``). vs M80 6/30 Lair round 7: a linha lida "Atom" com
    0,67 e 0,06 de folga entrava, e o round tem 6 linhas para 5 kills: não dá para saber qual é a que falta."""
    rk = _decided(_kills(n=3) + _twice() + _single(kill=kill))
    assert rk.kills == ({"Kason": 3, "GMZ": 1, "Atom": 1} if replaces else {"Kason": 3, "GMZ": 2})
    # sem cópia à espera, a CONTA-F continua a de sempre
    assert _decided(_kills(n=4) + _single(kill=kill)).kills == {"Kason": 4, "Atom": 1}


def test_the_doubtful_name_still_counts_when_the_copy_also_fits():
    """Faltam duas kills: a linha fraca e a cópia entram, como antes. vs Shopify 6/4 Border round 12: 2 kills do GMZ,
    uma delas a cópia, e 3 linhas fracas."""
    weak = _single(kill={"Atom": KF.RENAME_MIN - 0.01})
    assert _decided(_kills(n=2) + _twice() + weak).kills == {"Kason": 2, "GMZ": 2, "Atom": 1}


def test_the_doubtful_name_of_a_real_round_leaves_it_as_it_was():
    """vs DZ 6/11 Border round 8: a kill do Atom de 2004,5 é achada de novo em 2006,5, e a que falta é
    "Kason.100T -> Kiru4KT.DZ" (1984,5), que os moldes leem "Spiritz" numa tela e têm o Kason na frente em três. Sem a rede
    dos nomes não dá para dizer: o Spiritz não ganha a kill."""
    assert _played("dz_6_11_border_r8", 2019.5).kills == {"Atom": 3, "GMZ": 2}


# --- a cópia que outra tela mostra como linha nova

def test_the_line_beside_the_old_one_on_another_tile_is_not_a_copy():
    """A kill do GMZ achada de novo nas telas 0 e 1; a tela 2, sem nota para o nome, mostra a de 240,0 ainda viva e outra dele
    nascendo na fileira de baixo às 242,5: são duas kills, e a linha do Atom não tira a 2ª."""
    def his(tile, birth, **kw):
        return _line(tile, birth, kill={"GMZ": 0.55, "Kason": 0.54}, **kw)
    others = _kills(n=3) + _twice() + _single()
    old = his(2, 240.0)
    assert _decided(others + [old, his(2, 242.5)]).kills == {"Kason": 3, "GMZ": 2}
    copied = {"Kason": 3, "GMZ": 1, "Atom": 1}
    assert _decided(others + [old]).kills == copied                                 # a tela só mostra uma
    assert _decided(others + [his(2, 242.5)]).kills == copied                       # a tela atrasada: uma só
    assert _decided(others + [old, his(2, 242.5, pos=1)]).kills == copied           # linha nova entra embaixo
    assert _decided(others + [old, his(2, 242.5, n=KF.FILL_SEEN - 1)]).kills == copied     # vista pouco


def test_the_second_kill_of_a_real_round_stays():
    """vs SSG 6/3 Labs round 7: "Kason.100T" às 7107,0 e às 7109,0, a 2ª com nota numa tela só. As telas 0 e 4 mostram as duas
    juntas. A linha do Hotancold (7108,0) não entra no lugar dela."""
    rk = _played("ssg_6_3_labs_r7", 7120.5)
    assert rk.kills == {"Atom": 2, "Spiritz": 1, "Kason": 2} and (7109.0, "Kason", 1) in _where(rk)


# --- as duas não contam juntas

def _event(t, who, lines, **kw):
    return KF.FeedEvent(t, "kill", who, kw.pop("count", 1), len(lines), lines=tuple(lines), **kw)


def _won():
    return RoundEvent(t_start=BANNER, t_end=BANNER + 3, round_no=1, result="W", how="", confidence=1.0, cause="kills")


@pytest.mark.parametrize("who, t, back", [("GMZ", 244.0, False), ("GMZ", 260.0, True), ("Atom", 244.0, True)])
def test_a_kill_put_by_another_rule_next_to_the_copy_is_the_copy(who, t, back):
    """A kill do mesmo jogador que outra regra pôs a até REBORN_S da cópia é a linha dela: a cópia não conta também."""
    old = _event(240.0, "GMZ", [_line(0, 240.0, n=5)])
    copy = _event(242.5, "GMZ", [_line(0, 242.5, n=6, pos=1)], reborn=True)
    new = _event(t, who, [_line(2, t)], solo=True)
    rk = KF.RoundKills({"Kason": 2, "GMZ": 1}, events=[old, new])
    rk.kills[who] = rk.kills.get(who, 0) + 1
    before = sum(rk.kills.values())
    assert KF._count_copies(_won(), rk, [copy], [old]) is back
    assert sum(rk.kills.values()) == before + back and any(e.t == 242.5 for e in rk.events) is back


def test_the_copies_of_an_event_go_to_whoever_has_it_now():
    """As ``copies`` de um evento que outra regra trocou no meio (o nome, ``_rename``) contam no evento que ficou; do que saiu
    do round, não contam."""
    lines_ = [_line(0, 240.0, n=5)]
    fe = _event(240.0, "GMZ", lines_, copies=1)
    now = _event(240.0, "Atom", lines_, copies=1)
    rk = KF.RoundKills({"Kason": 3, "Atom": 1}, events=[now])
    assert KF._count_copies(_won(), rk, [fe], [fe])
    assert rk.kills == {"Kason": 3, "Atom": 2} and [(e.who, e.count, e.copies) for e in rk.events] == [("Atom", 2, 0)]
    rk = KF.RoundKills({"Kason": 4}, events=[])
    assert not KF._count_copies(_won(), rk, [fe], [fe]) and rk.kills == {"Kason": 4}


# --- duas linhas vivas juntas

def _track(birth, times, seen=None):
    return KF.Line(0, birth, seen or len(times), [_line(0, t, n=1).obs[0] for t in times])


def test_a_track_in_the_missing_frames_of_the_other_is_the_same_line():
    """vs DZ 6/11 Border round 11, tela 19: a trilha de 2621,0 a 2626,0 não tem os quadros 2622,0 e 2622,5, e a outra só tem
    esses dois. Nenhum quadro mostra as duas: uma linha só."""
    long = _track(2621.0, [2621.0, 2621.5, 2623.0, 2623.5, 2624.0, 2624.5], seen=9)
    gap = _track(2622.0, [2622.0, 2622.5])
    assert KF._together([long, gap]) == 1
    # com um quadro em comum, são duas
    assert KF._together([long, _track(2622.5, [2622.5, 2623.0])]) == 2
    # depois das observações guardadas, a linha seguiu quadro a quadro (como em ``_last_seen``)
    assert KF._together([long, _track(2625.0, [2625.0, 2625.5])]) == 2
    # juntas passam da vida de uma linha: são duas
    assert KF._together([long, _track(2622.0, [2622.0, 2622.5, 2622.75], seen=5)]) == 2


def test_the_round_with_one_line_counts_one_kill():
    """vs SSG 5/21 Labs round 4 (perdido): "SpiriTz.100T -> Raid.SSG" (858,5) subiu com a morte dele em 860,5, e duas telas
    acham a linha de novo; na tela 6 a outra trilha está nos dois quadros que faltam na primeira. Contava 2."""
    assert _played("ssg_5_21_labs_r4", 906.5, "L").kills == {"Spiritz": 1}
