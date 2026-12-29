"""A última kill curta (ÚLTIMA-C, ``killfeed._short_last``): no fim do mapa o vídeo corta para o placar logo depois do
banner e a kill que fechou o round aparece só ~1 s, em 1 a 3 telas. Conta quando os moldes e a rede (``Line.net_all``)
leem o mesmo nome nosso como quem matou e o adversário como vítima, no round ganho a que falta kill."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from r6rounds import killfeed as KF
from r6rounds.rounds import MatchMap, RoundEvent
from tests.test_killfeed_ultima import BANNER, _background, _four_kills, _line


def _net(kill=None, victim=None, p=0.95):
    """As notas da rede na ordem de ``killfeed.NAMES``: quem matou e, depois, a vítima."""
    out = [0.01] * (2 * len(KF.NAMES))
    if kill:
        out[KF.NAMES.index(kill)] = p
    if victim:
        out[len(KF.NAMES) + KF.NAMES.index(victim)] = p
    return out


def _short(tile, t=BANNER, who="Atom", score=0.95, p=0.95, n=2, pos=0, net=True):
    """A linha curta que os moldes leem abaixo do limiar (0,50) e a leitura da rede (``Line.alt``) dá com ``score``:
    vista só MIN_OBS vezes e numa tela só, ``_net_alone`` a deixa com a leitura de sempre."""
    ln = _line(tile, t, n=n, pos=pos, kill={who: 0.50})
    ln.alt = _line(tile, t, n=n, pos=pos, kill={who: score}).obs
    ln.alt_net = True
    if net:
        ln.net_all = _net(who, p=p)
    return ln


def _round(lines_, result="W", cause=None, reason=""):
    ev = RoundEvent(t_start=BANNER, t_end=BANNER + 3, round_no=12, result=result, how="", confidence=1.0, cause=cause)
    if reason:
        ev.readings = [SimpleNamespace(t=BANNER, reading=SimpleNamespace(reason_text=reason, team_text=""))]
    KF.decide([MatchMap(1, [ev], name="Bank")], lines_)
    return ev.kills


def test_a_sharp_short_line_with_the_banner_closes_the_round_of_unknown_cause():
    """O último round do mapa (nada diz como acabou) com 4 kills e a linha curta nítida numa tela: é a 5ª kill. Ela
    conta, mas nunca é o primeiro duelo."""
    rk = _round(_background() + _four_kills() + [_short(3)])
    assert rk.kills == {"Kason": 4, "Atom": 1}
    assert [e.who for e in rk.events if e.last] == ["Atom"]
    assert rk.first_event().who == "Kason"


def test_two_tiles_are_enough_without_a_sharp_line():
    rk = _round(_background() + _four_kills() + [_short(1, score=0.70, p=0.85), _short(3, score=0.70, p=0.85)])
    assert rk.kills == {"Kason": 4, "Atom": 1}


@pytest.mark.parametrize("extra", [
    dict(p=0.60),               # a rede não tem certeza
    dict(net=False),            # sem a leitura da rede na tela
    dict(pos=1),                # não é a linha nova (fileira de cima)
    dict(t=BANNER - 3.0),       # longe do banner
])
def test_a_weak_short_line_does_not_count(extra):
    rk = _round(_background() + _four_kills() + [_short(3, **extra)])
    assert not [e for e in rk.events if e.last]


def test_unknown_cause_needs_the_exact_five():
    """Sem saber como o round acabou, a kill curta só entra se fecha as 5: com 3 lidas, não."""
    assert _round(_background() + _four_kills(n=3) + [_short(3)]).kills == {"Kason": 3}
    assert _round(_background() + _four_kills(n=3) + [_short(3)], cause="kills").kills == {"Kason": 3, "Atom": 1}


@pytest.mark.parametrize("kw", [
    dict(result="L"),
    dict(cause="objetivo"),
    dict(reason="ATTACKERS FAILED TO COMPLETE THEIR OBJECTIVE"),
])
def test_only_the_won_round_that_may_have_ended_by_elimination(kw):
    rk = _round(_background() + _four_kills() + [_short(3)], **kw)
    assert not [e for e in rk.events if e.last]


def test_the_dead_do_not_get_the_short_kill():
    dead = [_line(tile, 150.0, victim={"Atom": 0.90}) for tile in range(3)]
    rk = _round(_background() + dead + _four_kills() + [_short(3)])
    assert rk.kills == {"Kason": 4}


@pytest.mark.parametrize("both, kasons", [(False, 1), (True, 2)])
def test_his_last_kill_seen_late_in_another_tile_is_not_one_more(both, kasons):
    """A 4ª kill, do Kason, 2,5 s antes do banner; a tela 3 só mostra a linha dele no banner. É a mesma, atrasada, a
    não ser que a tela mostre as duas ao mesmo tempo (JJ 12/9 Bank round 10)."""
    kills = [_line(tile, t, kill={who: 0.90}) for who, t in (("GMZ", 200.0), ("Atom", 220.0), ("Spiritz", 240.0))
             for tile in range(3)]
    kills += [_line(tile, BANNER - 2.5, kill={"Kason": 0.90}) for tile in range(4 if both else 3)]
    late = _short(3, who="Kason")
    assert _round(_background() + kills + [late]).kills == {"GMZ": 1, "Atom": 1, "Spiritz": 1, "Kason": kasons}


def test_a_kill_already_counted_at_the_banner_stops_it():
    normal = [_line(tile, BANNER - 1.0, kill={"GMZ": 0.90}) for tile in range(3)]
    rk = _round(_background() + _four_kills(n=3) + normal + [_short(4)])
    assert rk.kills == {"Kason": 3, "GMZ": 1}


def _upper(tile, t, who="GMZ", pos=1, n=4):
    """A linha que só a rede lê (os moldes ficam abaixo do limiar), já nascida na fileira ``pos``."""
    ln = _line(tile, t, n=n, pos=pos, kill={who: 0.50})
    ln.alt = _line(tile, t, n=n, pos=pos, kill={who: 0.90}).obs
    ln.alt_net = True
    ln.net_p = ln.net_all = _net(who)
    return ln


def _labels(lines_):
    labs = {n: KF.label(ln, None) for n, ln in enumerate(lines_)}
    KF._net_alone(lines_, labs, {})
    return [labs[n][1] for n in range(len(lines_))]


def test_an_upper_line_confirms_the_upper_line_of_another_tile():
    """(0.17.48) A linha que já nasce na 2ª fileira foi achada depois de entrar, em horas diferentes em cada tela: 1 s
    entre as duas não a tira (Shopify 6/4 Border round 1 e Tryout 5/5 Labs round 2, a kill que abre o round)."""
    assert _labels([_upper(2, 100.0), _upper(5, 101.0)])[0] == "GMZ"
    # a linha nova (fileira de baixo) entra em todas as telas quase juntas: a 1 s de distância não é a mesma
    assert _labels([_upper(2, 100.0, pos=0), _upper(5, 101.0, pos=0)]) == [None, None]
    # outro nome, ou a linha que já tinha saído do feed, não confirma
    assert _labels([_upper(2, 100.0), _upper(5, 101.0, who="Kason")]) == [None, None]
    assert _labels([_upper(2, 100.0, n=2), _upper(5, 101.4)]) == [None, None]


def _edge(t, tiles=range(4), who="Kason", pos=0):
    return [_line(tile, t, pos=pos, kill={who: 0.95}) for tile in tiles]


def test_a_new_line_in_many_tiles_just_after_the_window_belongs_to_the_round():
    """(0.17.48) LIQUID 11/3 Lair round 1: a kill do Kason entra no feed com o banner do round perdido, 1,0 s depois da
    1ª tela que mostrou o banner (um quadro fora da janela). Conta, e não é o primeiro duelo."""
    base = _background()
    rk = _round(base + _edge(BANNER + 1.0), result="L")
    assert rk.kills == {"Kason": 1} and rk.events[0].late and rk.first_event() is None
    assert _round(base + _edge(BANNER + 1.0, tiles=range(2)), result="L").kills == {}      # poucas telas
    assert _round(base + _edge(BANNER + 2.5), result="L").kills == {}                      # longe do banner
    assert _round(base + _edge(BANNER + 1.0, pos=1), result="W").kills == {"Kason": 1}      # a velha achada de novo (LATE)
    # a kill dele já contada pouco antes é a mesma linha
    assert _round(base + _edge(BANNER - 3.0) + _edge(BANNER + 1.0), result="L").kills == {"Kason": 1}


def _death(tile, t, who, score, second=None, net=None, p=0.9):
    """A morte de ``who`` lida pelos moldes com ``score`` (e outro nome logo atrás: ``second`` = (nome, nota)) e a rede
    lendo ``net`` com ``p``."""
    names = {who: score}
    if second:
        names[second[0]] = second[1]
    ln = _line(tile, t, victim=names)
    ln.net_all = _net(victim=net or who, p=p)
    return ln


def _victims(lines_):
    labs = {n: KF.label(ln, None) for n, ln in enumerate(lines_)}
    KF._net_other(lines_, labs)
    return [labs[n][0] for n in range(len(lines_))]


def test_the_net_and_another_tile_correct_a_doubtful_name():
    """(0.17.48) Tryout 5/5 Labs round 7: a morte do Kason, lida "Atom" 0,82 com folga 0,04 numa tela, matava os dois."""
    doubt = _death(1, 100.0, "Atom", 0.82, ("Kason", 0.78), net="Kason", p=0.66)
    assert KF.label(doubt, None)[0] == "Atom"
    assert _victims([doubt, _death(2, 100.0, "Kason", 0.95)]) == ["Kason", "Kason"]
    assert _victims([doubt]) == ["Atom"]                                             # sem outra tela, 0,66 não basta
    assert _victims([doubt, _death(2, 102.0, "Kason", 0.95)])[0] == "Atom"           # longe no tempo
    assert _victims([doubt, _death(2, 100.0, "Kason", 0.95), _death(3, 100.0, "Atom", 0.95)])[0] == "Atom"
    sure = _death(1, 100.0, "Atom", 0.82, ("Kason", 0.78), net="Kason", p=0.92)
    assert _victims([sure]) == ["Kason"]
    # com folga nos moldes, fica o nome deles
    assert _victims([_death(1, 100.0, "Atom", 0.95, net="Kason", p=0.92)]) == ["Atom"]


def test_a_renamed_line_alone_does_not_become_another_kill():
    """(0.17.48) FaZe 5/3 Labs round 4: a kill do GMZ achada de novo 3 s depois numa tela só, com o nome duvidoso corrigido
    pela rede, não é outra kill: a nota e a folga dela continuam as duvidosas dos moldes."""
    again = _line(1, 203.0, kill={"Hotancold": 0.80, "GMZ": 0.76})
    again.net_all = _net("GMZ", p=0.82)
    base = [_line(tile, 200.0, kill={"GMZ": 0.90}) for tile in range(3)]
    assert _round(_background() + base + [again], result="L").kills == {"GMZ": 1}


def _flipped(tile, t=100.0, who="Hotancold", score=0.88, p=0.93):
    """A kill de ``who`` lida pelos moldes como a morte dele, com a rede lendo o nome como quem matou."""
    ln = _line(tile, t, victim={who: score})
    ln.net_all = _net(who, p=p)
    return ln


def test_the_net_and_another_tile_turn_a_death_back_into_a_kill():
    """(0.17.48) Packer 6/1 Labs round 10: "Hotancold.100T -> Beeno" lida como a morte do Hotancold em 2 telas."""
    right = _line(3, 100.0, kill={"Hotancold": 0.92})
    right.net_all = _net("Hotancold", p=0.97)
    rk = _round(_background() + [_flipped(1), _flipped(2), right], result="L")
    assert rk.kills == {"Hotancold": 1} and rk.died == set()
    # sem a tela certa, ou com outra tela mostrando a morte com certeza, fica a morte
    assert _round(_background() + [_flipped(1), _flipped(2)], result="L").died == {"Hotancold"}
    dead = _death(3, 100.0, "Hotancold", 0.92, p=0.97)
    assert _round(_background() + [_flipped(1), _flipped(2), dead], result="L").died == {"Hotancold"}


def _solo(tile=1, t=250.0, who="Atom", kind="kill", p=0.95, n=8, pos=0, score=0.80):
    """A linha que só uma tela tem, com pouca folga nos moldes (sozinha não vale) e a rede certa do nome."""
    names = {who: score, "Spiritz" if who != "Spiritz" else "Kason": score - 0.06}
    ln = _line(tile, t, n=n, pos=pos, **{"kill" if kind == "kill" else "victim": names})
    ln.net_all = _net(who, p=p) if kind == "kill" else _net(victim=who, p=p)
    return ln


def test_a_sharp_line_of_a_single_tile_counts():
    """(0.17.48) ``_net_solo``: a kill e a morte que só uma tela leu, com os moldes e a rede de acordo."""
    base = _background()
    assert _round(base + [_solo()], result="L").kills == {"Atom": 1}
    assert _round(base + [_solo(kind="morte")], result="L").died == {"Atom"}
    for weak in (dict(p=0.80), dict(n=3), dict(n=14)):       # a rede sem certeza, um relâmpago, a tela parada
        assert _round(base + [_solo(**weak)], result="L").kills == {}


def test_a_sharp_line_of_a_single_tile_needs_nothing_against_it():
    base = _background()
    atom = [_line(tile, 247.0, kill={"Atom": 0.90}) for tile in range(2, 5)]
    assert _round(base + atom + [_solo()], result="L").kills == {"Atom": 1}                    # a mesma, achada de novo
    dead = [_death(tile, 240.0, "Atom", 0.95) for tile in range(2, 5)]
    assert _round(base + dead + [_solo()], result="L").kills == {}                             # ele já tinha morrido
    other = _line(3, 250.0)
    other.net_all = _net(victim="Atom", p=0.70)
    assert _round(base + [other, _solo()], result="L").kills == {}                             # outra tela vê a morte dele
    assert _round(base + _four_kills(n=5) + [_solo()]).kills == {"Kason": 5}                    # já são as 5
    wiped = [_death(tile, 210.0 + 10 * i, w, 0.95) for i, w in enumerate(("GMZ", "Hotancold", "Spiritz", "Kason"))
             for tile in range(2, 5)]
    assert "Atom" not in _round(base + wiped + [_solo(kind="morte")]).died                      # o round foi ganho


def _enemy(tile, t, n=11, pos=0):
    """Uma linha do feed sem nenhum dos nossos: só mostra que a tela olha o feed."""
    return _line(tile, t, n=n, pos=pos)


def test_a_line_no_watching_tile_shows_is_the_scenery():
    """(0.17.48) Packer 5/19 Lair round 2: uma luminária do teto lida "GMZ" numa tela, com as outras quatro olhando o
    feed e sem nenhuma linha na hora. A kill de verdade aparece em todas."""
    base = _background()
    watch = [_enemy(tile, t) for tile in range(2, 5) for t in (215.0, 230.0, 270.0)]
    assert _round(base + watch + [_solo()], result="L").kills == {}
    assert _round(base + watch + [_solo(kind="morte")], result="L").died == set()
    assert _round(base + watch + [_enemy(3, 250.5), _solo()], result="L").kills == {"Atom": 1}   # outra tela a mostra
    assert _round(base + watch + [_enemy(3, 250.5, n=2), _solo()], result="L").kills == {}       # só um relâmpago
    assert _round(base + watch[:6] + [_solo()], result="L").kills == {"Atom": 1}                 # só duas telas olham
    # uma das telas emendou a kill na linha de antes (vista 21 vezes): ela não é muda (CAG 11/4 Villa round 2)
    assert _round(base + watch + [_enemy(4, 244.0, n=21), _solo()], result="L").kills == {"Atom": 1}


def test_the_teamkill_another_tile_reads_is_not_a_kill():
    """(0.17.48) SSG 5/20 Fortress round 9, "Atom.100T -> Hotancold.M80": a tela 6 lê os dois nomes e a 7 só o Atom. A
    vítima que já tinha morrido é a linha de cima lida junto (SECRET 5/28 round 1): a kill vale."""
    base = _background()
    both = _line(3, 250.0, kill={"Atom": 0.74, "Spiritz": 0.60}, victim={"Hotancold": 0.74, "Kason": 0.60})
    both.net_all = _net("Atom", p=0.80)
    alone = [x for x in base]
    assert _round(alone + [_solo()], result="L").kills == {"Atom": 1}
    assert _round(alone + [both, _solo()], result="L").kills == {}
    dead = [_death(tile, 240.0, "Hotancold", 0.95) for tile in range(2, 5)]
    assert _round(alone + dead + [both, _solo()], result="L").kills == {"Atom": 1}


def _netted(tile, t, who, kind, p, score=0.90, n=10, pos=0):
    """Uma linha com os moldes (``score``) e a rede (``p``) no mesmo nome e no mesmo papel."""
    ln = _line(tile, t, n=n, pos=pos, **{"kill" if kind == "kill" else "victim": {who: score}})
    ln.net_all = _net(who, p=p) if kind == "kill" else _net(victim=who, p=p)
    return ln


@pytest.mark.parametrize("kind, other", [("kill", "morte"), ("morte", "kill")])
def test_the_same_line_read_with_the_role_flipped_is_not_a_second_event(kind, other):
    """(0.17.48) M80 5/26 Fortress round 1: três telas nítidas mostram a morte do GMZ, e duas borradas leem a linha dele
    como kill. Com o papel contrário também (Kafe round 2 de L8YYPY3J4Iw)."""
    base = _background()
    real = [_netted(tile, 250.0, "Atom", other, 0.95) for tile in (2, 3, 4)]
    wrong = [_netted(tile, 251.0, "Atom", kind, 0.60) for tile in (0, 1)]
    count = lambda rk: (rk.kills.get("Atom", 0), "Atom" in rk.died)
    only = (1, False) if other == "kill" else (0, True)
    assert count(_round(base + real + wrong, result="L")) == only
    # uma tela nítida no evento, ou só uma tela contra, ou uma das nítidas mostrando as duas linhas: valem os dois
    sharp = [_netted(0, 251.0, "Atom", kind, 0.95), wrong[1]]
    assert count(_round(base + real + sharp, result="L")) == (1, True)
    assert count(_round(base + real[:1] + wrong, result="L")) == (1, True)
    both = [_netted(tile, 251.0, "Atom", kind, 0.60, pos=0) for tile in (2, 3)]
    assert count(_round(base + real + wrong + both, result="L")) == (1, True)
    # as telas contra com a linha emendada (vista 22 vezes: Tryout 5/5 Border round 1, "SpiriTz -> GMZ") não provam nada
    fused = [_netted(tile, 246.0, "Atom", other, 0.95, n=22) for tile in (2, 3)]
    assert count(_round(base + fused + wrong, result="L")) == (1, True)
    # a emendada de outro jogador não diz nada do Atom: a prova das telas vale (Consulate round 6 de L8YYPY3J4Iw)
    others = [_netted(tile, 246.0, "Kason", "kill", 0.95, n=22) for tile in (2, 3, 4)]
    early = [_netted(tile, 249.0, "Atom", other, 0.95) for tile in (2, 3, 4)]
    assert count(_round(base + others + early + wrong, result="L")) == only


def _four_deaths(last=BANNER, tiles=range(3)):
    names = ("GMZ", "Hotancold", "Spiritz", "Kason")
    return [_death(tile, t, w, 0.95) for w, t in zip(names, (200.0, 215.0, 230.0, last)) for tile in tiles]


def test_the_fourth_death_at_the_banner_of_a_round_of_unknown_cause_wipes_the_team():
    """(0.17.48) DZ 12/14 Villa round 12: o último round do mapa, sem o motivo e sem o placar depois, com a 4ª morte junto
    com o banner: o time foi eliminado."""
    base = _background()
    rk = _round(base + _four_deaths(), result="L")
    assert rk.died == set(KF.NAMES) and rk.wiped == ["Atom"]
    assert "Atom" not in _round(base + _four_deaths(last=BANNER - 3.0), result="L").died        # longe do banner
    assert "Atom" not in _round(base + _four_deaths(), result="L", cause="tempo").died          # o tempo acabou
    assert "Atom" not in _round(base + _four_deaths(), result="L", reason="FAILED TO DISARM THE BOMB").died
    assert "Atom" not in _round(base + _four_deaths(), result="W").died


def test_a_planted_round_of_unknown_cause_does_not_wipe_the_team():
    ev = RoundEvent(t_start=BANNER, t_end=BANNER + 3, round_no=12, result="L", how="", confidence=1.0)
    rec = {"t": 280.0, "telas": {}}
    KF.decide([MatchMap(1, [ev], name="Bank")], _background() + _four_deaths(), objective=[rec])
    assert "Atom" not in ev.kills.died


def test_the_same_row_sharp_in_two_tiles_corrects_the_tile_that_disagrees():
    """(0.17.48) ELI 5/28 Consulate round 5: "Atom.100T -> tucanq", nítida em 3 telas, era lida na tela 7 como a morte do
    Atom, com folga nos moldes e sem certeza da rede."""
    odd = _line(7, 100.0, victim={"Atom": 0.78})
    odd.net_all = _net("Atom", p=0.45)
    right = [_line(tile, 100.0, kill={"Atom": 0.92}) for tile in range(3)]
    for ln in right:
        ln.net_all = _net("Atom", p=0.95)

    def labels(*lines_):
        labs = {n: KF.label(ln, None) for n, ln in enumerate(lines_)}
        KF._net_other(list(lines_), labs)
        return labs[0][:2]

    assert labels(odd, *right) == (None, "Atom")
    assert labels(odd, right[0]) == ("Atom", None)                                    # só uma tela contra
    assert labels(odd, *right, _death(4, 100.0, "Atom", 0.92, p=0.95)) == ("Atom", None)      # outra tela com ela
    high = [_line(tile, 100.0, pos=1, kill={"Atom": 0.92}) for tile in range(3)]
    for ln in high:
        ln.net_all = _net("Atom", p=0.95)
    assert labels(odd, *high) == ("Atom", None)                                       # noutra fileira: outra linha
    sure = _line(7, 100.0, victim={"Atom": 0.78})
    sure.net_all = _net(victim="Atom", p=0.70)
    assert labels(sure, *right) == ("Atom", None)                                     # a rede também lê a morte


# --- o round sem banner lido no meio do mapa ---


def _hole(lines_, gap=("?",), discarded=()):
    """Um mapa com o banner do round 1 em 300 e o do último em 700, e os do meio (``gap``) sem banner lido."""
    rounds = [RoundEvent(t_start=300.0, t_end=303.0, round_no=1, result="W", how="", confidence=1.0)]
    for i, result in enumerate(gap):
        ev = RoundEvent(t_start=500.0 + i, t_end=500.0 + i, round_no=2 + i, result=result, how="", confidence=0.5)
        ev.placeholder = True
        rounds.append(ev)
    rounds.append(RoundEvent(t_start=700.0, t_end=703.0, round_no=2 + len(gap), result="L", how="", confidence=1.0))
    match = MatchMap(1, rounds, name="Bank")
    match.discarded = list(discarded)
    KF.decide([match], _background() + lines_)
    return match


def _two_rounds():
    out = [_line(tile, 400.0, kill={"Kason": 0.90}) for tile in range(3)]
    out += [_line(tile, 430.0, victim={"GMZ": 0.90}) for tile in range(3)]
    out += [_line(tile, 545.0, kill={"GMZ": 0.90}) for tile in range(3)]
    return out + [_line(tile, 580.0, victim={"Kason": 0.90}) for tile in range(3)]


def test_the_feed_splits_the_round_without_banner_from_the_next():
    """(0.17.48) CAG 11/4 Bank rounds 7 e 8: sem o banner do 7, os dois ficavam sem kills. O GMZ, morto aos 430, mata aos
    545: são dois rounds, e a maior pausa separa um do outro."""
    match = _hole(_two_rounds(), gap=("W",))
    r2, r3 = match.rounds[1:]
    assert r2.kills.kills == {"Kason": 1} and r2.kills.died == {"GMZ"}
    assert r3.kills.kills == {"GMZ": 1} and r3.kills.died == {"Kason"}
    assert (r2.kills.first_event().who, r3.kills.first_event().who) == ("Kason", "GMZ")
    # o round continua sem banner para o resto do programa
    assert r2.placeholder and (r2.t_start, r2.t_end) == (500.0, 500.0) and not r3.placeholder


def test_the_hole_is_read_from_the_video():
    match = _hole([], gap=("W",))
    assert [(ev.round_no, lo, hi) for ev, lo, hi in KF.reading_windows([match])] == [(1, 0.0, 301.0), (3, 303.0, 701.0)]
    assert [ev.round_no for ev, *_ in KF.round_windows([match])] == [1]


@pytest.mark.parametrize("case", ["um round só", "dois sem banner", "round descartado no meio", "pausa curta"])
def test_the_hole_that_can_not_be_split_stays_unread(case):
    lines_, gap, gone = _two_rounds(), ("W",), ()
    if case == "um round só":
        lines_ = lines_[:6]
    elif case == "dois sem banner":
        gap = ("W", "L")
    elif case == "round descartado no meio":
        gone = [RoundEvent(t_start=480.0, t_end=483.0, round_no=2, result="W", how="", confidence=1.0)]
    else:
        lines_ = lines_[:6] + [_line(tile, 500.0, kill={"GMZ": 0.90}) for tile in range(3)]
    match = _hole(lines_, gap=gap, discarded=gone)
    assert all(ev.placeholder for ev in match.rounds[1:-1])
    assert all(ev.kills is None or ev.kills.first_event() is None for ev in match.rounds[1:])


# --- o último round antes do remake, refeito no jogo novo ---


def _redone(lines_, *, original="W", again="W", redone=2, decide=True, action=55.0, replayed=False):
    """Round 1 em 300; round 2 em 430 (acabou com o outro time saindo do jogo) refeito no jogo novo em 760; round 3 em 1000."""
    def ev(t, n, result):
        return RoundEvent(t_start=t, t_end=t + 3.0, round_no=n, result=result, how="", confidence=1.0)

    first = 430.0 - KF.QUIET_S - action
    match = MatchMap(1, [ev(first, 1, "W"), ev(430.0, 2, original), ev(1000.0, 3, "L")], name="Fortress")
    new = ev(760.0, 1, again)
    new.redone, new.replayed = redone, replayed
    match.discarded = [new]
    if decide:
        KF.decide([match], _background() + lines_, presence=[[0, 0.0, 1005.0]] if replayed else None)
    return match


def _redone_lines(original=(385.0, 410.0, 425.0)):
    # o original lido: as linhas do outro time saindo do jogo, sem ninguém nosso
    out = [_line(tile, t) for t in original for tile in range(3)]
    out += [_line(tile, 700.0, kill={"Atom": 0.90}) for tile in range(3)]
    out += [_line(tile, 730.0, victim={"GMZ": 0.90}) for tile in range(3)]
    return out + [_line(tile, 930.0, victim={"Kason": 0.90}) for tile in range(3)]


def test_the_round_without_any_duel_takes_the_kills_of_the_round_played_again():
    """5F 5/25 Fortress round 7: o time deles inteiro saiu do jogo ("WON ROUND 7" sem kill nenhuma nossa), e o round foi
    jogado de novo no jogo recriado: o duelo dele é o de lá."""
    match = _redone(_redone_lines())
    r1, r2, r3 = match.rounds
    assert r2.kills.kills == {"Atom": 1} and r2.kills.died == {"GMZ"} and r2.kills.opening == ("Atom", "OPK")
    assert r2.kills.redone == 760.0 and "refeito no remake" in KF.round_notes(r2)[0]
    assert (r2.t_start, r2.result, r2.round_no) == (430.0, "W", 2)                     # o W/L continua o do original
    assert r3.kills.died == {"Kason"} and not r3.kills.kills and r3.kills.redone is None and not KF.round_notes(r3)
    assert match.discarded[0].kills is None and match.discarded[0].round_no == 1
    # quem saiu do jogo saiu do original: não morreu no refeito
    assert KF.apply_left([match], [[400.0, "Spiritz", 0.7]]) == 0


def test_the_round_played_again_starts_in_its_opening_screen():
    """Tryout 5/07 Fortress round 8: o primeiro jogo recriado foi abandonado no meio, e as kills dele não são do refeito, que
    começa na última tela de abertura antes do banner."""
    from r6rounds.rounds import ScoreObs

    abandoned = [_line(tile, 560.0, kill={"Hotancold": 0.90}) for tile in range(3)]
    without = _redone(_redone_lines() + abandoned)
    assert without.rounds[1].kills.opening == ("Hotancold", "OPK")
    match = _redone([], decide=False)
    match.scores = [ScoreObs(500.0, 1, 0, kind="intro"), ScoreObs(640.0, 1, 0, kind="intro"), ScoreObs(750.0, 1, 0)]
    times = dict(match.intro_times)
    KF.decide([match], _background() + _redone_lines() + abandoned)
    rk = match.rounds[1].kills
    assert (rk.opening, rk.kills, rk.died, rk.redone) == (("Atom", "OPK"), {"Atom": 1}, {"GMZ"}, 760.0)
    assert match.intro_times == times


@pytest.mark.parametrize("presence, taken", [
    (None, True),                                                          # não se sabe quando o feed foi lido
    ([[0, 0.0, 1005.0]], True),
    ([[0, 0.0, 431.0], [1, 520.0, 1005.0]], True),                         # só o começo da preparação ficou de fora
    ([[0, 0.0, 431.0], [0, 758.0, 1005.0]], False),                        # leitura de antes da 0.17.49: o trecho pulado
])
def test_the_round_played_again_only_counts_when_its_feed_was_read(presence, taken):
    """5F 5/25 Fortress round 7 na leitura da 0.17.27: do refeito só há as linhas na tela depois do banner, e a 1ª delas não
    é o primeiro duelo."""
    match = _redone([], decide=False)
    KF.decide([match], _background() + _redone_lines(), presence=presence)
    rk = match.rounds[1].kills
    assert (rk.opening, rk.redone) == ((("Atom", "OPK"), 760.0) if taken else (None, None))


READ = [[tile, 0.0, 1005.0] for tile in range(3)]        # as telas lidas o vídeo todo (``presence``)


@pytest.mark.parametrize("since, presence, taken", [
    (42.0, READ, True), (74.5, READ, True),
    (75.5, READ, False),            # a ação já podia ter começado: sem linhas não dá para saber
    (42.0, None, False),            # leitura de antes da 0.17.15: não se sabe se o trecho do refeito foi lido
])
def test_the_round_that_ended_before_the_action_has_nothing_to_read(since, presence, taken):
    """O outro time saiu do jogo ainda na escolha de operador: o round acabou antes de a ação poder começar (a menos de
    ``QUIET_S`` do banner anterior), e ninguém matou nem morreu nele. Não há ação para ler, e vale o refeito, mesmo sem
    nenhuma linha do feed no original."""
    match = _redone([], decide=False, action=since - KF.QUIET_S)
    assert match.rounds[1].t_start - match.rounds[0].t_start == since
    KF.decide([match], _background() + _redone_lines(()), presence=presence)
    rk = match.rounds[1].kills
    assert (rk.opening, rk.kills, rk.died, rk.redone) == ((("Atom", "OPK"), {"Atom": 1}, {"GMZ"}, 760.0) if taken
                                                          else (None, {}, set(), None))


@pytest.mark.parametrize("case", ["descartado", "abertura", "gravação"])
def test_the_window_that_does_not_start_at_the_banner_before_does_not_prove_a_round_without_action(case):
    """A janela do round também começa num banner descartado, na tela de abertura (que vem uns 65 s antes da ação) ou no
    começo da gravação: acabar menos de ``QUIET_S`` depois disso não prova que ninguém jogou, e o round sem o feed lido
    continua vazio."""
    from r6rounds.rounds import ScoreObs

    match = _redone([], decide=False, action=200.0)
    if case == "descartado":
        match.discarded.insert(0, RoundEvent(t_start=395.0, t_end=398.0, round_no=2, result="W", how="", confidence=1.0))
    elif case == "abertura":
        match.scores, match.intro_times = [ScoreObs(364.0, 1, 0, kind="intro")], {2: 364.0}
    else:
        match.rounds[0] = RoundEvent(0.0, 0.0, 1, "W", "placar", 0.5, placeholder=True, before_recording=True)
        match.rounds[1].t_start, match.rounds[1].t_end = 57.0, 60.0
    (lo,) = [lo for ev, lo, _ in KF.round_windows([match]) if ev is match.rounds[1]]
    assert match.rounds[1].t_start - lo < KF.QUIET_S
    KF.decide([match], _background() + _redone_lines(()), presence=READ)
    rk = match.rounds[1].kills
    assert (rk.opening, rk.kills, rk.died, rk.redone) == (None, {}, set(), None)


def test_what_the_feed_says_of_the_original_round_is_not_of_the_round_played_again(monkeypatch):
    """A morte deles sem kill nossa e o adversário que saiu no round original não entram na conta do refeito; os do refeito
    entram, com a hora dele."""
    monkeypatch.setattr(KF, "tile_profiles", lambda tiles: {0: 0})
    match = _redone(_redone_lines())
    rk = match.rounds[1].kills
    KF.close_counts([match], {"saiu": {"lista": [[400.0, None, 0.1]], "deles": [[390.0, 5, 0.7]]}})
    assert rk.theirs == [] and rk.their_teamkill is None
    KF.close_counts([match], {"saiu": {"lista": [], "deles": [[720.0, 5, 0.7]]}})
    assert rk.theirs == [(720.0, "morte")] and rk.their_teamkill is None and rk.kills == {"Atom": 1}


@pytest.mark.parametrize("case", ["jogado", "outro resultado", "não é o último de antes do remake", "sem linhas"])
def test_the_round_played_before_the_remake_keeps_its_own_kills(case):
    lines_, args = _redone_lines(), {}
    if case == "jogado":
        lines_ += [_line(tile, 410.0, victim={"Spiritz": 0.90}) for tile in range(3)]
    elif case == "outro resultado":
        args = {"again": "L"}
    elif case == "não é o último de antes do remake":
        args = {"redone": None}
    else:
        lines_ = [ln for ln in lines_ if not 600.0 < ln.birth < 760.0]
    rk = _redone(lines_, **args).rounds[1].kills
    assert rk.redone is None and not rk.kills and rk.died == ({"Spiritz"} if case == "jogado" else set())


@pytest.mark.parametrize("original, tiles", [((), 3), ((425.0,), 1), ((409.0,), 3), ((425.0,), 3), ((340.0, 380.0, 409.0), 3)])
def test_the_original_without_feed_read_does_not_take_the_kills_of_the_round_played_again(original, tiles):
    """O original "sem duelo" só porque o feed dele não foi lido (tela cheia, telas pequenas, trecho sem leitura): as kills
    do refeito são de outro jogo, e ele fica vazio como sempre. A ação lida só no fim ou só no começo também não prova."""
    lines_ = [ln for ln in _redone_lines(original) if ln.birth > 600.0 or ln.tile < tiles]
    match = _redone(lines_, action=100.0)
    rk = match.rounds[1].kills
    assert rk.redone is None and not rk.kills and not rk.died and rk.opening is None
    # com a ação inteira lida, vale o refeito
    assert _redone(_redone_lines((340.0, 380.0, 409.0, 425.0)), action=100.0).rounds[1].kills.kills == {"Atom": 1}


def test_the_round_that_the_score_proves_played_again_has_nothing_of_the_original():
    """O placar prova que o round foi jogado de novo (``RoundEvent.replayed``): a morte de antes de todos saírem e a ação não
    lida do original não seguram o refeito ("se o round foi refeito, nada dele conta"). Sem o refeito lido, nada muda."""
    death = [_line(tile, 410.0, victim={"Spiritz": 0.90}) for tile in range(3)]
    for lines_ in (_redone_lines() + death, _redone_lines(original=())):
        rk = _redone(lines_, replayed=True).rounds[1].kills
        assert (rk.kills, rk.died, rk.opening, rk.redone) == ({"Atom": 1}, {"GMZ"}, ("Atom", "OPK"), 760.0)
    # o refeito lido e sem kill nem morte nossa: a do original também não conta
    rk = _redone(death, replayed=True).rounds[1].kills
    assert (rk.kills, rk.died, rk.opening, rk.redone) == ({}, set(), None, 760.0)
    # nem o trecho pulado pela leitura, nem a leitura de antes da 0.17.15, que não diz o que leu: as linhas do refeito são as
    # que sobraram na tela depois do banner dele. Ficam as do original, com o aviso
    for presence in ([[0, 0.0, 431.0], [0, 758.0, 1005.0]], None):
        match = _redone([], decide=False, replayed=True)
        KF.decide([match], _background() + _redone_lines() + death, presence=presence)
        rk = match.rounds[1].kills
        assert (rk.kills, rk.died, rk.redone, rk.abandoned) == ({}, {"Spiritz"}, None, 760.0)
        assert "kills não lidas: o round foi jogado de novo no remake (acabou em 12:40)" in KF.round_notes(match.rounds[1])[-1]


@pytest.mark.parametrize("action, births, read", [
    (94.0, (426.0, 390.0, 360.0), True),                # sobram 4 s no começo da ação: sem linha neles é o normal
    (94.0, (426.0, 390.0), False),                      # o pedaço de antes, com os 4 s junto, não foi lido
    (102.0, (426.0, 390.0, 360.0), False),              # 12 s já são um pedaço: sem linha nenhuma, não prova
    (102.0, (426.0, 390.0, 360.0, 335.0), True),
])
def test_the_few_seconds_left_at_the_start_of_the_action_are_not_a_piece(action, births, read):
    lines_ = [_line(tile, t) for t in births for tile in range(3)]
    assert KF._action_read(lines_, 430.0 - action - KF.QUIET_S, 430.0) is read


def test_the_hole_after_the_round_played_again_starts_at_its_end():
    """DZ ACAD 7/13 Chalet round 10, sem banner lido: o 9 acabou na saída de todos e foi refeito no jogo novo. O trecho do 10
    começa no banner do refeito, e a passada do feed o lê."""
    def ev(t, n, result):
        return RoundEvent(t_start=t, t_end=t + 3.0, round_no=n, result=result, how="", confidence=1.0)

    hidden = ev(1000.0, 3, "W")
    hidden.placeholder = True
    match = MatchMap(1, [ev(300.0, 1, "W"), ev(430.0, 2, "W"), hidden, ev(1200.0, 4, "L")], name="Chalet",
                     intro_times={4: 1010.0})
    new = ev(760.0, 2, "W")
    match.discarded = [new]
    assert KF._holes([match]) == []                                           # um banner no meio, de não se sabe o quê
    new.redone = 2
    assert [(a.round_no, b.round_no, lo, hi) for a, b, lo, hi in KF._holes([match])] == [(3, 4, 763.0, 1201.0)]
    lines_ = _redone_lines()[:-3] + [_line(tile, 900.0, kill={"Hotancold": 0.90}) for tile in range(3)]
    lines_ += [_line(tile, 1150.0, victim={"Kason": 0.90}) for tile in range(3)]
    KF.decide([match], _background() + lines_)
    r2, r3, r4 = match.rounds[1:]
    assert r2.kills.kills == {"Atom": 1} and r2.kills.died == {"GMZ"} and r2.kills.redone == 760.0
    assert r3.kills.kills == {"Hotancold": 1} and not r3.kills.died and r3.placeholder
    assert r4.kills.died == {"Kason"} and not r4.kills.kills


@pytest.mark.parametrize("case", ["saiu", "o refeito não foi lido", "com kill no feed"])
def test_who_leaves_the_original_round_did_not_die_there(monkeypatch, case):
    """O ícone de quem sai do jogo também apaga nas outras telas, e a tela dele perde a barra (Tryout 5/7 Fortress round 8:
    o Spiritz). Essa morte só pelos ícones, sem linha no feed, não segura as kills do round refeito; se ele não foi lido,
    ou se o feed do original deu uma kill nossa, o original fica como está."""
    from tests.test_icones import OTHER, _icon_rows

    rules = KF._icon_rules
    monkeypatch.setattr(KF, "_icon_rules", lambda w, icons, owners, maps=None, **kw: rules(w, icons, {3: "Spiritz"}, maps, **kw))
    icons = {"quadros": _icon_rows([(415.0, OTHER)], t0=300.0, t1=440.0, lost=(3, 415.5))}
    more = [_line(tile, 400.0, kill={"Kason": 0.90}) for tile in range(3)] if case == "com kill no feed" else []
    match = _redone([], decide=False)
    KF.decide([match], _background() + _redone_lines() + more, [], icons=icons,
              presence=[[0, 0.0, 431.0], [0, 758.0, 1005.0]] if case == "o refeito não foi lido" else None)
    rk = match.rounds[1].kills
    if case == "saiu":
        assert (rk.opening, rk.kills, rk.died, rk.redone) == (("Atom", "OPK"), {"Atom": 1}, {"GMZ"}, 760.0)
    else:
        assert rk.redone is None and rk.died == {"Spiritz"} and rk.kills == ({"Kason": 1} if more else {})


def test_the_round_played_again_is_read_from_the_video():
    match = _redone([], decide=False)
    more = [(ev.t_start, lo, hi) for ev, lo, hi in KF.reading_windows([match]) if ev not in match.rounds]
    assert more == [(760.0, 433.0, 761.0)]
    match.discarded[0].redone = None
    assert [ev for ev, *_ in KF.reading_windows([match]) if ev not in match.rounds] == []


# --- a linha que durou mais que uma vida: duas kills emendadas ---


def _feed_frame(victim):
    """Uma tela cheia com "Kason.100T -> <victim>" na fileira de baixo do feed, encostada na direita."""
    tile = np.full((1076, 1916, 3), 40, np.uint8)
    f = 626 / 1916
    for text, right in (("Kason.100T", 470), (victim, 556)):
        w = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 2)[0][0]
        cv2.putText(tile, text, (int(right / f) - w, int(114 / f)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (240, 240, 240), 2)
    return KF._roi(tile)


def test_the_second_half_of_a_long_line_goes_to_the_crops_file():
    """(0.17.48) Duas kills seguidas do mesmo jogador emendadas numa linha de 10 s: o recorte da segunda metade mostra
    a outra vítima, e vai à parte no kills_linhas.npz."""
    feed = KF._TileFeed(0, (2, 2, 1916, 1076), [])
    feed.geo, feed.top = (560, 110.75, 8.7), int(round(110.75 - 3 * 8.7 - 7))
    feed.prof = KF.profiles()[0]
    for i in range(22):
        roi, x0, y0, f, full = _feed_frame("Spiker.WC" if i < 11 else "Kanzen.WC")
        feed._track(100.0 + i / 2, roi, x0, y0, (full, f, None))
    feed._flush()
    (ln,) = feed.out
    assert ln.seen == 22 and [x[0] for x in ln.again] == list(KF.CROP_OBS_AGAIN)
    search = KF.KillFeedSearch("x.mp4", max_height=1080, make_tracker=None)
    search.lines = [ln]
    got = KF.line_crops(search)
    # os recortes de sempre continuam só do começo da linha
    assert set(got["obs"].tolist()) <= set(KF.CROP_OBS + KF.CROP_OBS_LATE) and len(got["recortes"]) == len(ln.crops)
    assert got["emendas"].shape == (2, *got["recortes"].shape[1:])
    assert got["emenda_linha"].tolist() == [0, 0] and got["emenda_t"].tolist() == [106.5, 107.5]
    diff = np.abs(got["emendas"][0].astype(int) - got["recortes"][0].astype(int)).max(axis=0) > 60
    assert diff[len(diff) // 2:].any() and not diff[:len(diff) // 2].any()           # só a vítima mudou


# ---------------------------------------------------------------- três linhas entrando juntas (BURST_S, 0.17.49)

def _stack_frame(rows):
    """Uma tela cheia com o feed: ``rows`` de baixo para cima, cada uma (quem matou, quem morreu), ou None na fileira vazia."""
    tile = np.full((1076, 1916, 3), 40, np.uint8)
    f = 626 / 1916
    for j, row in enumerate(rows):
        for text, right in zip(row or (), (470, 556)):
            w = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 2)[0][0]
            cv2.putText(tile, text, (int(right / f) - w, int((114 - 8.7 * j) / f)), cv2.FONT_HERSHEY_SIMPLEX, 0.6,
                        (240, 240, 240), 2)
    return KF._roi(tile)


THREE = (("JJBlaztful.5F", "Hotancold.T"), ("Kason.100T", "Spiff.EVX"), ("Hotancold.T", "ATKRival.5F"))


def _tracked(frames):
    """As linhas rastreadas de uma sequência de quadros (meio segundo cada) numa tela cheia, por ordem de nascimento."""
    feed = KF._TileFeed(0, (2, 2, 1916, 1076), [])
    feed.geo, feed.top = (560, 110.75, 8.7), int(round(110.75 - 3 * 8.7 - 7))
    feed.prof = KF.profiles()[0]
    for i, rows in enumerate(frames):
        roi, x0, y0, f, full = _stack_frame(rows)
        feed._track(100.0 + i / 2, roi, x0, y0, (full, f, None))
    feed._flush()
    return sorted((ln.birth, ln.obs[0].pos) for ln in feed.out)


def test_three_lines_entering_together_are_all_tracked():
    """JJ 12/11 Labs round 3: três kills no mesmo meio segundo. A de cima, a 1ª (o 1º duelo do round), já aparece na
    fileira 2, onde nenhuma linha nascia, e em 4 das 5 telas ela não era seguida."""
    empty = [()] * 4
    assert _tracked(empty + [THREE] * 10) == [(102.0, 0), (102.0, 1), (102.0, 2)]
    # vista menos de BURST_MIN_OBS vezes, a de cima não conta (o fundo da tela também enche as três fileiras)
    assert _tracked(empty + [THREE] * (KF.BURST_MIN_OBS - 1)) == [(102.0, 0), (102.0, 1)]
    # duas num quadro e a terceira no outro: cada uma nasce embaixo, como sempre
    assert _tracked(empty + [THREE[1:]] + [THREE] * 9) == [(102.0, 0), (102.0, 1), (102.5, 0)]
    # uma linha nasceu na última vida: a da fileira 2 pode ser ela, achada de novo
    old = [(THREE[2],)] * 2 + [()] * 4 + [THREE] * 8
    assert _tracked(old) == [(100.0, 0), (103.0, 0), (103.0, 1)]
    # sem as duas de baixo, o que está na fileira 2 não é linha entrando
    assert _tracked(empty + [(None, None, THREE[2])] * 8) == []
    assert _tracked(empty + [(THREE[0], None, THREE[2])] * 8) == [(102.0, 0)]


def test_three_lines_entering_together_on_the_five_real_tiles():
    """JJ 12/11 Labs round 3 (prints do analista, 23/12): nas 5 telas a kill do Hotancold, o 1º duelo, está na 3ª fileira,
    empurrada pela kill do Kason e pela morte do Hotancold. A leitura antiga só a seguia numa tela."""
    z = np.load(Path(__file__).parent / "data" / "feed_tres_linhas.npz")
    for tile in range(2, 7):
        roi, (right, bottom, pitch, prof, x0, y0) = z[f"tela{tile}"], z[f"geo{tile}"]
        feed = KF._TileFeed(tile, (0, 0, 626, 352), [])
        feed.geo, feed.top = (int(right), bottom, pitch), int(round(bottom - 3 * pitch - 7))
        feed.prof = KF.profiles()[int(prof)]
        for i in range(14):
            img = roi if i >= 4 else np.full_like(roi, 40)
            feed._track(100.0 + i / 2, img, int(x0), int(y0), (img, 1.0, None))
        feed._flush()
        assert sorted((ln.birth, ln.obs[0].pos) for ln in feed.out) == [(102.0, 0), (102.0, 1), (102.0, 2)], tile


# ---------------------------------------------------------------- o fim do trecho na grade (GRID_TAIL_S, 0.17.49)

def _search(monkeypatch, rects, *, frame_w=1920, **kw):
    """Um KillFeedSearch com as telas ``rects`` já lidas e o leitor de vídeo falso (1 quadro a cada meio segundo)."""
    from r6rounds import video

    def iter_frames(path, fps, *, start=None, end=None, **_):
        t = start
        while t < end - 1e-6:
            yield t, None
            t += 1 / fps

    monkeypatch.setattr(video, "iter_frames", iter_frames)
    search = KF.KillFeedSearch("x.mp4", max_height=1080, make_tracker=None, **kw)
    search.frame_w = frame_w
    for i, rect in enumerate(rects):
        feed = KF._TileFeed(i, rect, search.lines)
        feed.frames = 100
        search.feeds.append(feed)
    return search


GRID = [(10, 180, 626, 352), (648, 180, 626, 352), (1284, 180, 626, 352)]


def test_the_grid_is_read_past_the_last_banner_of_the_map(monkeypatch):
    """O último round do mapa acaba o trecho END_PAD_S depois do banner; a leitura do feed segue até caber a linha nova
    que nasce até LATE_NEW_S depois dele, com os recortes dela, como nos outros rounds (LIQUID 11/3 Villa round 12)."""
    banner = 100.0
    seg = [(50.0, banner + KF.END_PAD_S)]
    search = _search(monkeypatch, GRID, tail_s=KF.SINGLE_TAIL_S, grid_tail_s=KF.GRID_TAIL_S)
    ts = [t for t, _ in search._frames(seg, 0)]
    assert ts == sorted(set(ts)) and max(b - a for a, b in zip(ts, ts[1:])) == 0.5      # nenhum quadro repetido nem pulado
    assert ts[-1] >= banner + KF.LATE_NEW_S + 1.0
    # sem a folga da grade (quem não pede), acaba no fim do trecho
    old = _search(monkeypatch, GRID, tail_s=KF.SINGLE_TAIL_S)
    assert max(t for t, _ in old._frames(seg, 0)) < seg[0][1]


def test_the_grid_tail_stops_at_the_end_of_the_video_and_at_the_next_segment(monkeypatch):
    seg = [(50.0, 101.0), (103.0, 150.0)]
    search = _search(monkeypatch, GRID, grid_tail_s=KF.GRID_TAIL_S, tail_end=152.0)
    assert max(t for t, _ in search._frames(seg, 0)) < 103.0
    assert 151.0 <= max(t for t, _ in search._frames(seg, 1)) < 152.0


def test_a_single_screen_keeps_its_own_tail(monkeypatch):
    search = _search(monkeypatch, [(0, 0, 1920, 1080)], tail_s=2.0, grid_tail_s=KF.GRID_TAIL_S)
    assert max(t for t, _ in search._frames([(50.0, 101.0)], 0)) < 103.0


# --- a grade troca de tamanho com a linha da kill na tela ---


def _regrid_round(kill_lines):
    """Telas 10 a 14: a grade pequena (a lista de canais do Discord aberta); 0 a 4: a normal, de 203 s em diante."""
    before = [_line(tile, 190.0, n=4, kill={"GMZ": 0.90}) for tile in range(10, 13)]
    return _round(_background() + _background(range(10, 15)) + before + kill_lines, result="L").kills


@pytest.mark.parametrize("gap", [0.5, 1.0, 2.0])
def test_the_line_on_the_screen_when_the_grid_changes_size_is_one_kill(gap):
    """Desde que a grade pequena é lida (0.17.49), a kill com a linha no feed na hora em que a lista de canais fecha (ou
    abre) nascia de novo nas telas da outra grade e contava duas vezes (em 18 de 64 trocas simuladas com as leituras reais
    do Lair do LIQUID 11/3 nos dois tamanhos). Com a pequena sem ler, só a normal contava."""
    small = [_line(tile, 200.0, n=6, kill={"Atom": 0.90}) for tile in range(10, 13)]
    again = [_line(tile, 202.5 + gap, n=int(6 - 2 * gap), kill={"Atom": 0.90}) for tile in range(5)]
    assert _regrid_round(small + again) == {"GMZ": 1, "Atom": 1}
    # a linha que vive os 5 s dela na grade nova é outra kill
    second = [_line(tile, 202.5 + gap, n=11, kill={"Atom": 0.90}) for tile in range(5)]
    assert _regrid_round(small + second) == {"GMZ": 1, "Atom": 2}
    # e com uma tela que segue nas duas, a grade não trocou: fica como sempre
    same = [_line(12, 206.0, victim={"Kason": 0.90})]
    assert _regrid_round(small + again + same)["Atom"] == 2
