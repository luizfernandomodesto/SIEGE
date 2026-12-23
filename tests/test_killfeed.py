"""Kill feed (kills e mortes do nosso time): decisão com as notas das linhas, janelas
dos rounds, 'YOU' por eliminação, leituras gravadas e colunas da planilha."""

from __future__ import annotations

import cv2
import numpy as np
import pytest

from r6rounds import killfeed as KF
from r6rounds.rounds import MatchMap, RoundEvent

LOW = (0.30, False, 0.35, False)


def _obs(t, victim=None, killer=None, v=0.92, k=0.90, you=None):
    names = []
    for w in KF.NAMES:
        a = list(LOW)
        if w == victim:
            a[0], a[1] = v, True
        if w == killer:
            a[2], a[3] = k, True
        names.append(tuple(a))
    return KF.Obs(t, 0, names, you or (0.2, False, 0.2, False))


def _line(tile, t, victim=None, killer=None, n=4, **kw):
    return KF.Line(tile, t, n, [_obs(t + 0.5 * i, victim, killer, **kw) for i in range(min(n, KF.KEEP_OBS))])


def _round(n, t, result="W", **kw):
    return RoundEvent(t_start=t, t_end=t + 3, round_no=n, result=result, how="", confidence=1.0, **kw)


def test_same_line_on_several_tiles_is_one_kill_and_two_lines_are_two():
    """A mesma linha vista em 3 telas é uma kill só; duas linhas iguais seguidas
    (duas kills do mesmo jogador) contam 2, pelo 2º maior número por tela."""
    lines = [_line(tile, 100.0 + 0.5 * tile, killer="Atom") for tile in range(3)]
    lines += [_line(tile, 101.0 + 0.5 * tile, killer="Atom") for tile in range(2)]     # 2ª kill, 2 telas
    evs = KF.events(lines, owners={})
    assert [(e.kind, e.who, e.count) for e in evs] == [("kill", "Atom", 2)]


def test_victim_wins_over_killer_and_teamkill_counts_as_death():
    """Linha com um nosso dos dois lados (teamkill): conta a morte, não a kill."""
    lines = [_line(tile, 50.0, victim="GMZ", killer="Kason") for tile in range(3)]
    evs = KF.events(lines, owners={})
    assert [(e.kind, e.who) for e in evs] == [("morte", "GMZ")]


def _teamkill(tile, t, v=0.85, k=0.80, **kw):
    """A linha "Kason [arma] Hotancold" (fogo amigo nosso) lida numa tela com os dois nomes."""
    return _line(tile, t, victim="Hotancold", killer="Kason", v=v, k=k, **kw)


def _teamkill_as_kill(tile, t, v=0.65, **kw):
    """A mesma linha numa tela em que o nome da vítima não passa (0,65): sai como kill do Kason,
    com o Hotancold ainda na frente como vítima (a nota fraca do consenso)."""
    return _line(tile, t, victim="Hotancold", killer="Kason", v=v, k=0.85, **kw)


def test_our_teamkill_is_the_victims_death_on_every_tile():
    """Fogo amigo nosso (regra do analista: TK do nosso time como 1ª kill do round = OPD de quem
    morreu pelo TK). A linha "Kason [arma] Hotancold" firme em 2 telas (os dois nomes com 0,75 ou
    mais) e lida como kill do Kason em 3 (a vítima abaixo do mínimo): pela maioria entre as telas
    virava kill do Kason e "Kason OPK". É a morte do Hotancold em todas, e ninguém ganha kill."""
    lines = [_teamkill(1, 100.0), _teamkill(2, 100.0)] + [_teamkill_as_kill(t, 100.5) for t in (3, 4, 5)]
    evs = KF.events(lines, owners={})
    assert [(e.kind, e.who, e.tiles) for e in evs] == [("morte", "Hotancold", 5)]
    match = MatchMap(1, [_round(1, 300.0, result="L")], name="Kafe")
    KF.decide([match], lines + [_line(t, 130.0, killer="Spiritz") for t in (1, 2, 3)])
    rk = match.rounds[0].kills
    assert rk.opening == ("Hotancold", "OPD") and rk.kills == {"Spiritz": 1} and rk.died == {"Hotancold"}
    # nítida numa tela só (SINGLE_VICTIM e SINGLE_KILLER) também é firme
    sharp = [_teamkill(1, 100.0, v=0.92, k=0.90)] + [_teamkill_as_kill(t, 100.5) for t in (3, 4)]
    assert [(e.kind, e.who, e.tiles) for e in KF.events(sharp, owners={})] == [("morte", "Hotancold", 3)]
    # as outras telas lendo só o Kason fraco como quem matou (sem rótulo): o consenso não dá a kill a ele
    weak = [_teamkill(1, 100.0), _teamkill(2, 100.0)] + [_line(t, 100.5, killer="Kason", k=0.59) for t in (3, 4, 5)]
    assert [(e.kind, e.who) for e in KF.events(weak, owners={})] == [("morte", "Hotancold")]
    # com outra linha do feed junto (duas linhas numa tela): a que ainda mostra o Hotancold como
    # vítima é a linha do fogo amigo; na tela que já mostra o fogo amigo, a kill do Kason é outra linha
    other = [_teamkill(1, 100.0), _teamkill(2, 100.0), _line(1, 100.5, victim="GMZ"), _line(3, 100.5, victim="GMZ")]
    two = other + [_teamkill_as_kill(t, 100.5) for t in (3, 4)]
    assert sorted((e.kind, e.who) for e in KF.events(two, owners={})) == [("morte", "GMZ"), ("morte", "Hotancold")]
    two = other + [_line(t, 100.5, killer="Kason", k=0.90) for t in (1, 4)]
    assert sorted((e.kind, e.who) for e in KF.events(two, owners={})) == [
        ("kill", "Kason"), ("morte", "GMZ"), ("morte", "Hotancold")]
    # a kill do Kason só em telas que não mostram o Hotancold como vítima (nem a nota fraca): é outra linha
    two = other + [_line(t, 100.5, killer="Kason", k=0.90) for t in (4, 5)]
    assert sorted((e.kind, e.who) for e in KF.events(two, owners={})) == [
        ("kill", "Kason"), ("morte", "GMZ"), ("morte", "Hotancold")]


def test_a_weak_teamkill_reading_does_not_change_the_majority():
    """Na morte de um dos nossos, o nick do adversário que matou às vezes parece o molde de outro
    dos nossos (0,60 a 0,75): nas lives de treino em grade, 891 linhas assim, nenhuma com os dois
    nomes com 0,75 ou mais em 2 telas. Abaixo de TEAMKILL_MIN a linha não é fogo amigo firme e
    vale a maioria entre as telas, como antes."""
    lines = [_teamkill(1, 100.0, k=0.70), _teamkill(2, 100.0, k=0.70)] + [_teamkill_as_kill(t, 100.5) for t in (3, 4, 5)]
    assert [(e.kind, e.who) for e in KF.events(lines, owners={})] == [("kill", "Kason")]
    lines = [_teamkill(1, 100.0, v=0.78)] + [_teamkill_as_kill(t, 100.5) for t in (3, 4, 5)]   # numa tela só, sem ser nítida
    assert [(e.kind, e.who) for e in KF.events(lines, owners={})] == [("kill", "Kason")]


def test_our_teamkill_after_the_first_line_does_not_change_the_opening():
    """O fogo amigo nosso depois da 1ª linha do round: o primeiro duelo continua o da 1ª linha, e o
    fogo amigo é só a morte da vítima."""
    match = MatchMap(1, [_round(1, 300.0, result="L")], name="Kafe")
    lines = [_line(t, 90.0, killer="Atom") for t in (1, 2, 3)]
    lines += [_teamkill(1, 100.0), _teamkill(2, 100.0)] + [_teamkill_as_kill(t, 100.5) for t in (3, 4, 5)]
    KF.decide([match], lines)
    rk = match.rounds[0].kills
    assert rk.opening == ("Atom", "OPK") and rk.kills == {"Atom": 1} and rk.died == {"Hotancold"}


def test_one_line_read_with_different_names_keeps_the_majority():
    """C9 29/06 Bank round 2: a kill do Hotancold lida "GMZ" em 2 telas e "Hotancold"
    em 3 (cada tela com uma linha só ali) é uma kill só, do Hotancold."""
    lines = [_line(tile, 478.0, killer="Hotancold", k=0.78) for tile in (2, 4, 5)]
    lines += [_line(tile, 477.5, killer="GMZ", k=0.76) for tile in (3, 6)]
    evs = KF.events(lines, owners={})
    assert [(e.kind, e.who, e.count, e.tiles) for e in evs] == [("kill", "Hotancold", 1, 3)]
    # duas linhas numa tela (duas kills juntas): cada leitura continua valendo
    both = lines + [_line(2, 478.5, killer="GMZ", k=0.76)]
    assert {(e.who, e.tiles) for e in KF.events(both, owners={})} == {("Hotancold", 3), ("GMZ", 3)}
    # empate em telas: vale a soma das folgas
    tie = [_line(0, 10.0, killer="Atom", k=0.90), _line(1, 10.0, killer="Atom", k=0.90),
           _line(2, 10.5, killer="Kason", k=0.70), _line(3, 10.5, killer="Kason", k=0.70)]
    assert [e.who for e in KF.events(tie, owners={})] == ["Atom"]


def test_a_slightly_weaker_victim_counts_on_two_tiles_with_a_clear_margin():
    """Junho (C9 29/06 Chalet round 5): o nome de quem morreu sai com 0,70-0,75 em
    várias telas. Vale com folga para o 2º nome e em 2+ telas; numa tela só, não."""
    two = [_line(tile, 300.0, victim="GMZ", v=0.72) for tile in (2, 4)]
    assert [(e.kind, e.who) for e in KF.events(two, owners={})] == [("morte", "GMZ")]
    assert KF.events(two[:1], owners={}) == []
    assert KF.events([_line(tile, 300.0, victim="GMZ", v=0.68) for tile in (2, 4)], owners={}) == []

    def close(tile):   # GMZ 0,72 e Atom 0,71: sem folga
        obs = []
        for i in range(4):
            o = _obs(300.0 + 0.5 * i, victim="GMZ", v=0.72)
            o.names[0] = (0.71, True, 0.35, False)
            obs.append(o)
        return KF.Line(tile, 300.0, 4, obs)
    assert KF.events([close(2), close(4)], owners={}) == []


def test_the_same_weak_name_on_three_tiles_counts():
    """M80 6/15 Consulate round 12: a morte do Spiritz (o primeiro duelo) saía com 0,77, 0,69 e
    0,64 em 3 telas; só a de 0,77 passava, sozinha, e não contava. O mesmo nome na frente em 3
    telas vale; em 2, abaixo do mínimo do consenso ou com um nome diferente em cada tela, não."""
    weak = [_line(4, 2631.0, victim="Spiritz", v=0.77), _line(3, 2631.0, victim="Spiritz", v=0.69),
            _line(2, 2630.5, victim="Spiritz", v=0.64)]
    assert [(e.kind, e.who, e.tiles) for e in KF.events(weak, owners={})] == [("morte", "Spiritz", 3)]
    assert KF.events(weak[1:], owners={}) == []
    assert KF.events([_line(t, 10.0, victim="Spiritz", v=0.58) for t in (1, 2, 3)], owners={}) == []
    kills = [_line(t, 10.0, killer="Kason", k=0.59) for t in (1, 2, 3)]
    assert [(e.kind, e.who, e.tiles) for e in KF.events(kills, owners={})] == [("kill", "Kason", 3)]
    # linha sem ninguém do time: o nome na frente muda de uma tela para outra
    mixed = [_line(1, 10.0, victim="Atom", v=0.66), _line(2, 10.0, victim="GMZ", v=0.66),
             _line(3, 10.0, victim="Kason", v=0.66), _line(4, 10.0, victim="Atom", v=0.66)]
    assert KF.events(mixed, owners={}) == []
    # empate: 3 telas com um nome e 3 com outro
    tie = [_line(t, 10.0, victim="Atom", v=0.66) for t in (1, 2, 3)]
    tie += [_line(t, 10.0, victim="GMZ", v=0.66) for t in (4, 5, 6)]
    assert KF.events(tie, owners={}) == []


def test_opening_goes_by_the_order_inside_the_tiles_that_show_both_lines():
    """C9 29/06 Chalet round 9: a morte do Kason e a do Spiritz nascem no mesmo segundo
    em telas diferentes; na tela que mostra as duas, a do Spiritz nasceu antes."""
    lines = [_line(3, 100.0, victim="Spiritz"), _line(5, 100.0, victim="Spiritz"),
             _line(2, 100.0, victim="Kason"), _line(5, 101.0, victim="Kason")]
    rk = KF.RoundKills({}, {"Kason", "Spiritz"}, KF.events(lines, owners={}))
    assert [e.who for e in sorted(rk.events, key=lambda e: (e.t, e.kind, e.who))] == ["Kason", "Spiritz"]
    assert rk.opening == ("Spiritz", "OPD")

    # no mesmo quadro, a linha de cima (posição 1) é a mais velha
    def at(tile, t, pos, **kw):
        ln = _line(tile, t, **kw)
        ln.obs = [KF.Obs(o.t, pos, o.names, o.you) for o in ln.obs]
        return ln
    lines = [at(2, 50.0, 1, victim="Kason"), at(2, 50.0, 0, killer="Atom"),
             at(4, 50.0, 1, victim="Kason"), at(4, 50.0, 0, killer="Atom")]
    rk = KF.RoundKills({"Atom": 1}, {"Kason"}, KF.events(lines, owners={}))
    assert rk.opening == ("Kason", "OPD")
    # as telas não concordam (empate): fica a ordem de sempre (o tempo e depois kill antes de morte)
    lines = [at(2, 50.0, 1, victim="Kason"), at(2, 50.0, 0, killer="Atom"),
             at(4, 50.0, 0, victim="Kason"), at(4, 50.0, 1, killer="Atom")]
    rk = KF.RoundKills({"Atom": 1}, {"Kason"}, KF.events(lines, owners={}))
    assert rk.opening == ("Atom", "OPK")


def _at(tile, t, pos, **kw):
    ln = _line(tile, t, **kw)
    ln.obs = [KF.Obs(o.t, pos, o.names, o.you) for o in ln.obs]
    return ln


def test_the_same_window_read_as_victim_and_killer_is_the_killer():
    """ARIAL 6/15 Lair round 2: a kill do GMZ saía com a mesma nota como vítima e como quem matou
    (0,84 e 0,84: a mesma janela, nas colunas que as duas buscas dividem, onde fica quem matou), e
    a regra "vítima ganha" a transformava em morte. A mesma nota não vale como vítima."""
    def same(tile, t, who, s):
        ln = _line(tile, t)
        for o in ln.obs:
            o.names[KF.NAMES.index(who)] = (s, True, s, True)
        return ln
    lines = [same(tile, 396.0, "GMZ", 0.84) for tile in range(3)]
    assert [(e.kind, e.who) for e in KF.events(lines, owners={})] == [("kill", "GMZ")]
    # o empate num quadro só não vale (SSG 6/16 parte 1 Consulate round 5: apagava a morte do Spiritz)
    lines = [_line(tile, 1297.0, victim="Spiritz", v=0.76, n=2) for tile in range(3)]
    for ln in lines:
        ln.obs[1].names[KF.NAMES.index("Spiritz")] = (0.76, True, 0.76, True)
    assert [(e.kind, e.who) for e in KF.events(lines, owners={})] == [("morte", "Spiritz")]
    # notas diferentes: a vítima continua ganhando (teamkill ou leitura dos dois lados)
    lines = [_line(tile, 50.0, victim="GMZ", killer="GMZ", v=0.84, k=0.80) for tile in range(3)]
    assert [(e.kind, e.who) for e in KF.events(lines, owners={})] == [("morte", "GMZ")]


def test_no_kill_in_the_first_75_seconds_after_a_banner_30_after_the_intro():
    """M80 6/15 Consulate round 9: uma "kill do Atom" lida 45 s depois do banner do round 8 virava
    o primeiro duelo (o de verdade era a morte do GMZ, 2 minutos depois). Nas lives de junho, o
    primeiro duelo mais cedo veio 84 s depois do banner. Depois da tela de abertura, 30 s."""
    rounds = [_round(1, 300.0), _round(2, 600.0), KF_placeholder(3, 900.0), _round(4, 1200.0)]
    match = MatchMap(1, rounds, name="Consulate", intro_times={4: 1000.0})
    quiet = {ev.round_no: (lo, q) for ev, lo, _, q in KF._windows([match])}
    assert quiet[1] == (0.0, 0.0)                              # começo do round 1 não conhecido
    assert quiet[2] == (303.0, KF.QUIET_S) and KF.QUIET_S == 75.0
    assert quiet[4] == (995.0, KF.QUIET_INTRO_S) and KF.QUIET_INTRO_S == 30.0
    lines = [_line(tile, 348.0, killer="Atom") for tile in range(3)]          # 45 s depois do banner
    lines += [_line(tile, 470.0, victim="GMZ") for tile in range(3)]
    lines += [_line(tile, 1035.0, killer="Kason") for tile in range(3)]       # 40 s depois da abertura
    KF.decide([match], lines)
    r2, r4 = match.rounds[1].kills, match.rounds[3].kills
    assert r2.opening == ("Gomez", "OPD") and r2.kills == {}
    assert r4.opening == ("Kason", "OPK")


def test_an_older_line_entering_with_another_one_orders_the_opening():
    """M80 6/15 Fortress round 5: na tela 4, duas linhas entram no mesmo quadro: a morte do Kason
    em cima (a mais velha, 0,74, lida só nessa tela) e a do Spiritz embaixo (aceita em 2 telas, na
    tela 2 meio segundo antes). Sozinha, a do Kason não vale; junto com a do Spiritz, ela ordena o
    primeiro duelo: "Kason OPD" (o do gabarito), e a morte dele conta."""
    lines = [_at(2, 4143.5, 0, victim="Spiritz", v=0.81), _at(4, 4144.0, 0, victim="Spiritz", v=0.76),
             _at(4, 4144.0, 1, victim="Kason", v=0.74)]
    evs = KF.events(lines, owners={})
    assert [(e.who, e.order_only) for e in evs] == [("Spiritz", False), ("Kason", True)]
    match = MatchMap(1, [_round(1, 4200.0, result="L")], name="Fortress")
    KF.decide([match], lines)
    rk = match.rounds[0].kills
    assert rk.opening == ("Kason", "OPD") and rk.died == {"Spiritz", "Kason"}
    assert [e.who for e in rk.events] == ["Spiritz"] and [e.who for e in rk.order_only] == ["Kason"]
    # a linha aceita nasceu na mesma tela mais de ORDER_ONLY_GAP_S depois: não vale
    far = [lines[0], _at(4, 4145.0, 0, victim="Spiritz", v=0.76), lines[2]]
    assert [e.who for e in KF.events(far, owners={})] == ["Spiritz"]
    # nota abaixo de ORDER_ONLY_MIN: não vale
    for k, who in ((0.64, ["Spiritz"]), (0.70, ["Spiritz", "Kason"])):
        two = lines[:2] + [_at(4, 4144.0, 1, killer="Kason", k=k)]
        assert [e.who for e in KF.events(two, owners={})] == who
    # a linha que só ordena e não é o primeiro duelo não conta
    first = [_line(tile, 4100.0, killer="Atom") for tile in range(3)]
    match = MatchMap(1, [_round(1, 4200.0, result="L")], name="Fortress")
    KF.decide([match], first + lines)
    rk = match.rounds[0].kills
    assert rk.opening == ("Atom", "OPK") and rk.died == {"Spiritz"}


def test_one_tile_only_needs_a_sharp_reading():
    weak = [_line(0, 10.0, killer="Spiritz", k=0.70)]
    sharp = [_line(0, 10.0, killer="Spiritz", k=0.95)]
    assert KF.events(weak, owners={}) == []
    assert [(e.who, e.count, e.tiles) for e in KF.events(sharp, owners={})] == [("Spiritz", 1, 1)]


def test_you_is_the_name_missing_on_its_own_tile():
    """Na tela do Hotancold o nome dele aparece como 'YOU': ele quase não aparece
    nela e aparece bastante nas outras. A linha com o YOU conta como dele."""
    lines = []
    for i in range(12):
        for tile in range(5):
            if tile == 1:
                lines.append(_line(tile, 20.0 * i, you=(0.93, True, 0.2, False)))
            else:
                lines.append(_line(tile, 20.0 * i, victim="Hotancold"))
            lines.append(_line(tile, 20.0 * i + 5, killer="Atom"))
    assert KF.you_owners(lines) == {1: "Hotancold"}
    victim, _, (score, _), _ = KF.label(lines[2 * 1], "Hotancold")
    assert victim == "Hotancold" and score == pytest.approx(0.93)
    assert KF.label(lines[2 * 1], None)[0] is None


def test_round_windows_from_banner_to_banner():
    """Round 1: até ROUND1_MAX_S antes do banner (ou da tela de abertura); os
    outros: do fim do round anterior até logo depois do banner. Round sem banner
    fica de fora, e o seguinte só entra se a tela de abertura dele foi vista."""
    rounds = [_round(1, 400.0), _round(2, 700.0), KF_placeholder(3, 1000.0), _round(4, 1300.0), KF_placeholder(5, 1600.0),
              _round(6, 1900.0)]
    match = MatchMap(1, rounds, name="Lair", intro_times={1: 150.0, 6: 1650.0})
    wins = {ev.round_no: (lo, hi) for ev, lo, hi in KF.round_windows([match])}
    assert wins[1] == (145.0, 401.0)
    assert wins[2] == (403.0, 701.0)
    assert 3 not in wins and 4 not in wins and 5 not in wins     # 4: depois de um round sem banner
    assert wins[6] == (1645.0, 1901.0)
    assert KF.segments([(None, *w) for w in wins.values()]) == [(145.0, 701.0), (1645.0, 1901.0)]


def KF_placeholder(n, t):
    ev = _round(n, t, result="?")
    ev.placeholder = True
    return ev


def test_decide_puts_kills_in_each_round():
    match = MatchMap(1, [_round(1, 300.0), _round(2, 600.0)], name="Lair")
    lines = [_line(tile, 200.0, killer="Atom") for tile in range(3)]
    lines += [_line(tile, 250.0, victim="GMZ") for tile in range(3)]
    lines += [_line(tile, 500.0, killer="Kason") for tile in range(2)]
    KF.decide([match], lines)
    r1, r2 = (ev.kills for ev in match.rounds)
    assert r1.kills == {"Atom": 1} and r1.died == {"GMZ"}
    assert r2.kills == {"Kason": 1} and r2.died == set()
    assert r1.text() == "Atom 1, GMZ 0 X, Hotancold 0, Spiritz 0, Kason 0; primeiro duelo: Atom OPK"


def test_lines_survive_the_readings_file():
    line = _line(2, 123.5, victim="Spiritz", you=(0.81, True, 0.4, False))
    again = KF.Line.from_dict(line.to_dict())
    assert again.tile == 2 and again.birth == 123.5 and again.seen == line.seen
    assert again.obs[0].names == [tuple(x) for x in line.obs[0].names]
    assert again.obs[0].you == (0.81, True, 0.4, False)


def test_replay_reads_the_kills(tmp_path):
    from r6rounds import readings

    data = {"formato": 1, "max_rounds": 12, "lobbies": [], "banners": [], "placares": []}
    lines = [_line(tile, 200.0, killer="Atom") for tile in range(3)]
    data["kills"] = {"telas": [], "linhas": [ln.to_dict() for ln in lines]}
    # sem banners não há round: a decisão só roda (e não quebra)
    assert readings.replay(data) == []
    data["kills"] = {"nota": "kills não lidos: o vídeo é 720p"}
    assert readings.replay(data) == []


def test_sheet_has_kills_and_died_per_player(tmp_path):
    from r6rounds.report import (KILL_COLUMNS, KILL_HEADER, SHEET_COLUMNS, SHEET_HEADER, _column_letter, killfeed_tsv,
                                 opening_tsv, read_sheet, sheet_rows, write_sheet)

    # do lado do Died de cada um, o Objetivo (plantou ou desativou no round)
    assert KILL_HEADER[:6] == ("Atom Kills", "Atom Died", "Atom Objetivo", "GMZ Kills", "GMZ Died", "GMZ Objetivo")
    # (OPK OR OPD antes do Nome, como na planilha do analista)
    assert SHEET_HEADER[-28:-5] == KILL_HEADER + ("Gabarito kills", "OPK OR OPD", "Nome", "Gabarito OP",
                                                  "Gabarito objetivo", "Conferir kills", "Bomb", "Link do round")
    match = MatchMap(1, [_round(1, 300.0), _round(2, 600.0), _round(3, 900.0)], name="Lair")
    match.rounds[0].kills = KF.RoundKills({"Atom": 2}, {"GMZ", "Kason"},
                                          [KF.FeedEvent(250.0, "morte", "GMZ", 1, 4),
                                           KF.FeedEvent(251.0, "kill", "Atom", 1, 3)], ("Hotancold", "plant"))
    match.rounds[2].kills = KF.RoundKills({}, set(), [], (None, "defuse"))
    rows = sheet_rows([match])
    assert rows[0].kills == (2, "FALSE", 0, "TRUE", 0, "FALSE", 0, "FALSE", 0, "TRUE")
    assert rows[0].obj == ("FALSE", "FALSE", "TRUE", "FALSE", "FALSE")
    assert (rows[0].op_name, rows[0].op_kind) == ("Gomez", "OPD")     # como na coluna Nome do analista
    assert rows[1].kills == () and rows[1].obj == () and rows[1].op_name == ""   # não lido: células vazias
    assert rows[2].obj == ("?",) * 5                                     # desativou, sem saber quem
    # "Copiar Killfeed / objetivos": as colunas X a AL da planilha (Kills, Died e Objetivo de cada
    # um), com os mesmos valores dela, uma linha por round
    start = SHEET_COLUMNS.index(KILL_COLUMNS[0])
    assert (_column_letter(start), _column_letter(start + len(KILL_COLUMNS) - 1)) == ("X", "AL")
    first, second, third = killfeed_tsv(match).split("\n")
    assert first.split("\t") == ["2", "FALSE", "FALSE", "0", "TRUE", "FALSE", "0", "FALSE", "TRUE", "0", "FALSE",
                                  "FALSE", "0", "TRUE", "FALSE"]
    assert second.split("\t") == [""] * 15                        # não lido: vazias, como na planilha
    assert third.split("\t") == ["0", "FALSE", "?"] * 5           # desativou, sem saber quem
    # "Copiar OPK/OPD": OPK OR OPD e Nome, nessa ordem (a da planilha do analista), nas mesmas
    # linhas (vazias onde não foi lido)
    assert opening_tsv(match).split("\n") == ["OPD\tGomez", "\t", "\t"]
    path = tmp_path / "planilha.xlsx"
    write_sheet([match], path)
    again = read_sheet(path)
    assert again[0].kills == rows[0].kills and again[1].kills == ()
    assert again[0].obj == rows[0].obj and again[1].obj == () and again[2].obj == ("?",) * 5
    assert (again[0].op_name, again[0].op_kind) == ("Gomez", "OPD")


def test_opening_duel_is_the_first_line_of_the_round():
    rk = KF.RoundKills({"Spiritz": 1}, {"Atom"}, [KF.FeedEvent(80.0, "morte", "Atom", 1, 5),
                                                   KF.FeedEvent(41.5, "kill", "Spiritz", 1, 4)])
    assert rk.opening == ("Spiritz", "OPK")
    assert KF.RoundKills().opening is None


def _row_event(kind, who, rows):
    """Um evento com uma linha por tela: ``rows`` = {tela: [(hora, fileira), ...]}."""
    lines_ = [KF.Line(t, obs[0][0], len(obs), [KF.Obs(tt, pos, [], (0.0, False, 0.0, False)) for tt, pos in obs])
              for t, obs in rows.items()]
    order = {ln.tile: (ln.birth, -ln.obs[0].pos) for ln in lines_}
    return KF.FeedEvent(min(ln.birth for ln in lines_), kind, who, 1, len(lines_), order, lines=tuple(lines_))


def test_the_upper_row_is_the_older_line():
    """(0.17.48) A linha nova entra sempre embaixo: a morte do Kason, na 2ª fileira, é mais velha que a kill do GMZ
    embaixo dela, mesmo achada meio segundo depois na tela 8 (Tryout 5/6 G2 Bank round 6)."""
    kill = _row_event("kill", "GMZ", {8: [(100.5, 0), (101.0, 0)], 9: [(100.5, 0), (101.0, 0)], 10: [(100.0, 0)]})
    death = _row_event("morte", "Kason", {8: [(101.0, 1), (101.5, 1)], 9: [(100.5, 1), (101.0, 1)]})
    assert KF._came_first(death, kill) is True and KF._came_first(kill, death) is False
    assert KF.RoundKills({"GMZ": 1}, {"Kason"}, [kill, death]).opening == ("Kason", "OPD")
    # sem quadro em comum, vale a que nasceu antes
    late = _row_event("morte", "Kason", {8: [(103.0, 0)], 9: [(103.0, 0)]})
    assert KF._came_first(kill, late) is True


def test_a_death_seen_first_by_one_screen_ahead_does_not_open_the_round():
    """(0.17.49) WC 6/14 Consulate round 12: a tela 6, 2,5 s adiantada, mostra a morte do Hotancold às 6274; as telas 4 e
    3 a mostram às 6276,5, embaixo da do Kason, que é a 1ª do round. Ninguém morre duas vezes: vale a ordem das telas
    que mostram as duas."""
    rows = lambda t0, pos, n=6: [(t0 + 0.5 * i, pos) for i in range(n)]
    ahead = _row_event("morte", "Hotancold", {6: rows(6274.0, 0)})
    hota = _row_event("morte", "Hotancold", {4: rows(6276.5, 0), 3: rows(6277.0, 0), 7: rows(6278.5, 1)})
    kason = _row_event("morte", "Kason", {4: rows(6276.5, 1), 3: rows(6277.0, 1)})
    rounds = lambda *evs: KF.RoundKills({}, {"Hotancold", "Kason"}, list(evs))
    assert rounds(ahead, hota, kason).opening == ("Kason", "OPD")
    # vista antes por duas telas, ou depois por menos de 3, ou mais de LAG_MAX_S depois: vale a primeira
    two = _row_event("morte", "Hotancold", {6: rows(6274.0, 0), 5: rows(6274.0, 0)})
    assert rounds(two, hota, kason).opening == ("Hotancold", "OPD")
    few = _row_event("morte", "Hotancold", {4: rows(6276.5, 0), 3: rows(6277.0, 0)})
    assert rounds(ahead, few, kason).opening == ("Hotancold", "OPD")
    far = _row_event("morte", "Hotancold", {t: rows(6274.5 + KF.LAG_MAX_S, 0) for t in (3, 4, 7)})
    assert rounds(ahead, far, kason).opening == ("Hotancold", "OPD")
    # a kill não: o mesmo jogador mata mais de uma vez
    kills = [_row_event("kill", "Hotancold", {6: rows(6274.0, 0)}), _row_event("kill", "Hotancold", {t: rows(6277.0, 0) for t in (3, 4, 7)})]
    assert rounds(*kills, kason).opening == ("Hotancold", "OPK")
    # sem outra linha em cima da morte nas telas dela, a morte continua sendo a 1ª
    assert rounds(ahead, hota, _row_event("morte", "Kason", {4: rows(6278.5, 0)})).opening == ("Hotancold", "OPD")


def test_the_trade_on_the_screen_ahead_keeps_the_death_first():
    """A troca numa tela 2 a 3,5 s adiantada: a nossa morte e, meio segundo depois, a nossa kill. As outras telas mostram as
    duas depois, na mesma ordem: o primeiro duelo é a morte (tirar só a morte da tela adiantada deixava a kill dela na
    frente). Se a tela adiantada não leu a 1ª linha do round, vale a que as outras têm em cima da morte."""
    def opening(lag, events, unread=()):
        lines = []
        for tile, late in {0: 0.0, 1: lag, 2: lag, 3: lag + 0.5, 4: lag + 0.5}.items():
            births = [t + late for t, *_ in events]
            for i, (_, victim, killer) in enumerate(events):
                read = {} if (tile, i) in unread else {"victim": victim, "killer": killer}
                line = _line(tile, births[i], n=11, **read)
                for o in line.obs:                       # cada linha nova empurra as de antes uma fileira
                    o.pos = sum(b <= o.t for b in births[i + 1:])
                lines.append(line)
        match = MatchMap(1, [_round(1, 200.0, "L")])
        KF.decide([match], sorted(lines, key=lambda ln: ln.birth))
        return match.rounds[0].kills.opening

    trade = [(100.0, "Hotancold", None), (100.5, None, "GMZ")]
    deaths = [(100.0, "Kason", None), (100.5, "Hotancold", None)]
    for lag in (0.0, 1.0, 2.0, 2.5, 3.0, 3.5):
        assert opening(lag, trade) == ("Hotancold", "OPD")
        assert opening(lag, trade[::-1]) == ("Gomez", "OPK")
        assert opening(lag, deaths) == opening(lag, deaths, {(0, 0)}) == ("Kason", "OPD")


def test_a_line_coming_back_right_after_the_banner_is_not_the_next_round():
    """Liquid 03/11, round 10: a morte do GMZ e do Hotancold no fim do round 9 reapareceu
    3 s depois do banner. Nos QUIET_S segundos depois do fim de um round ninguém morre (escolha
    de operador e preparação): o primeiro duelo do round 10 é a kill do Atom, como no gabarito."""
    import gzip
    import json
    from pathlib import Path

    from r6rounds import readings

    data = json.load(gzip.open(Path(__file__).parent / "kills_reais" / "liquid_11_3_lair.json.gz"))
    lair = readings.replay(data)[0]
    r9, r10 = lair.rounds[8], lair.rounds[9]
    assert r10.kills.opening == ("Atom", "OPK")
    assert min(e.t for e in r10.kills.events) > r9.t_start + KF.QUIET_S


def test_profiles_load_and_geometry_picks_the_nearest():
    profiles = KF.profiles()
    assert len(profiles) == 5 and all(set(p.names) == set(KF.NAMES) for p in profiles)
    assert {round(p.pitch, 1) for p in profiles} == {8.7, 9.5, 11.0}
    # HUD do Atom (9,5) 14 px mais à esquerda (live de maio): ainda é o perfil 9,5
    assert profiles[KF.nearest_profile(558, 102.75)].pitch == pytest.approx(9.5)
    assert profiles[KF.nearest_profile(527, 111.75)].pitch == pytest.approx(8.7)


def test_profile_is_chosen_within_the_scale_of_the_feed_position():
    """M80 23/06 (texto do feed menos nítido): a nota dos nomes escolhia perfis de
    outra escala em 3 telas (passo 9,5 numa tela de passo 8,7; 8,7 numa de 11).
    A nota só escolhe entre os perfis da escala da posição."""
    pitch = lambda k: round(KF.profiles()[k].pitch, 1)
    june = {  # tela: (borda medida, notas dos 5 perfis), escolha antiga
        3: ((537, 111.75), [0.71, 0.561, 0.591, 0.756, 0.746]),       # era 9,5 (Spiritz)
        4: ((598, 96.75), [0.667, 0.758, 0.667, 0.71, 0.779]),        # era 8,7 (Kason)
        6: ((543, 110.75), [0.733, 0.67, 0.651, 0.762, 0.72]),        # era 9,5 (Spiritz)
        5: ((596, 96.75), [0.663, 0.658, 0.815, 0.719, 0.706]),
    }
    got = {tile: KF.pick_profile(*geo, fit) for tile, (geo, fit) in june.items()}
    assert got == {3: 4, 4: 1, 6: 0, 5: 2}
    assert [pitch(got[t]) for t in (3, 4, 6, 5)] == [8.7, 11.0, 8.7, 11.0]
    # Liquid 03/11: a escolha de sempre (a nota já batia com a escala)
    liquid = [((540, 112.75), [0.911, 0.519, 0.57, 0.748, 0.711]), ((601, 97.75), [0.655, 0.958, 0.668, 0.688, 0.633]),
              ((600, 97.75), [0.676, 0.645, 0.948, 0.689, 0.635]), ((576, 103.75), [0.737, 0.627, 0.642, 0.931, 0.71]),
              ((545, 110.75), [0.73, 0.62, 0.651, 0.759, 0.879])]
    assert [KF.pick_profile(*geo, fit) for geo, fit in liquid] == [0, 1, 2, 3, 4]
    # tela ampliada (borda longe de todos os perfis): vale a nota sozinha
    assert KF.same_scale(599, 85.75) == [0, 1, 2, 3, 4]
    assert KF.pick_profile(599, 85.75, [0.5, 0.4, 0.4, 0.6, 0.45]) == 3


def test_measure_finds_right_edge_and_bottom_line():
    found = [(113, 400, 541)] * 30 + [(104, 380, 541)] * 25 + [(95, 390, 541)] * 20 + [(60, 200, 300)] * 50
    xr, yb = KF.measure(found, 626)
    assert xr == 539 and yb == pytest.approx(113.75)


def test_measure_ignores_a_frozen_line():
    """Kafe do DZ 12/10, tela de cima à esquerda: a live congelou com uma linha no meio da
    animação (41 quadros iguais, 6 px à direita e 7 px acima). A borda é a do feed."""
    found = ([(103, 388, 546)] * 41 + [(110, 432, 540)] * 27 + [(110, 425, 539)] * 18
             + [(110, 440, 538)] * 5 + [(93, 400, 539)] * 2 + [(102, 410, 540)] * 1)
    xr, yb = KF.measure(found, 624)
    assert xr in (537, 538) and yb == pytest.approx(110.75)
    # o centro da linha varia 1 px: continua sendo a mesma linha (a mais lida)
    found = [(108, 400, 547)] * 80 + [(109, 400, 546)] * 19 + [(100, 400, 547)] * 10
    assert KF.measure(found, 626) == (545, pytest.approx(108.75))


def test_full_calibration_buffer_keeps_the_first_frames(monkeypatch):
    """Tela com pouco feed no começo (Lair): o buffer enche antes das 150 linhas.
    Calibra com o que já tem, em vez de jogar fora os primeiros minutos (o round 1)."""
    monkeypatch.setattr(KF, "CAL_MAX_FRAMES", 20)
    monkeypatch.setattr(KF, "_text_rows", lambda roi, s, x0, y0: [(113, 400, 541, True)] * 2)
    tracked = []
    feed = KF._TileFeed(1, (0, 0, 626, 352), [])
    monkeypatch.setattr(feed, "_track", lambda t, *a: tracked.append(t))
    roi = np.zeros((91, 338), np.uint8)
    for i in range(30):
        feed.frame(i / 2, roi, 0, 0, 626)
    assert feed.prof is not None and tracked == [i / 2 for i in range(30)]
    # sem feed nenhum: aí sim descarta os mais antigos
    monkeypatch.setattr(KF, "_text_rows", lambda roi, s, x0, y0: [])
    empty = KF._TileFeed(2, (0, 0, 626, 352), [])
    for i in range(30):
        empty.frame(i / 2, roi, 0, 0, 626)
    assert empty.prof is None and len(empty.buffer) == 20


def test_each_tile_keeps_one_crop_box():
    """Kafe do DZ 12/10: a caixa achada varia 2 px (às vezes perde o topo escuro,
    626x308). O recorte é sempre o da primeira caixa 16:9 daquela tela."""
    search = KF.KillFeedSearch("x.mp4", max_height=1080, make_tracker=None)
    first = search._feed((10, 180, 626, 352))
    assert search._feed((10, 182, 626, 350)) is first and first.rect == (10, 180, 626, 352)
    assert search._feed((1284, 224, 626, 308)) is None          # caixa cortada, sem tela ainda
    other = search._feed((1284, 180, 626, 352))
    assert other is not first and search._feed((1284, 224, 626, 308)) is other
    assert other.rect == (1284, 180, 626, 352) and len(search.feeds) == 2


def _overlay_frame(letters=(slice(1014, 1042), slice(1100, 1300))):
    """Quadro da grade de 4 telas: a tela de baixo à direita (836x468) e as letras grandes da
    live penduradas na borda de baixo dela ("SPT", 28 fileiras abaixo da tela)."""
    frame = np.zeros((1080, 1920, 3), np.uint8)
    frame[546:1014, 966:1802] = 120
    frame[letters] = 255
    return frame


def test_overlay_letters_hanging_off_a_tile_are_trimmed():
    """5F 6/3 Border (e M80 6/21, CAG 6/28, 5F 10/28 mapa 3), grade de 4 telas: as letras do nome
    do jogador que a live escreve na borda da tela de baixo deixavam a caixa 836x496 (fora de
    16:9), e o feed dessa tela nunca era lido. Sem as fileiras de letra (quase só fundo preto),
    é a tela 836x468."""
    frame = _overlay_frame()
    assert KF._trim_overlay((966, 546, 836, 496), frame) == (966, 546, 836, 468)
    search = KF.KillFeedSearch("x.mp4", max_height=1080, make_tracker=None)
    assert search._feed((966, 546, 836, 496), 0.0) is None            # sem o quadro, como antes
    feed = search._feed((966, 546, 836, 496), 0.0, frame)
    assert feed is not None and feed.rect == (966, 546, 836, 468)
    assert search._feed((966, 546, 836, 496), 0.5, frame) is feed and len(search.feeds) == 1
    # a caixa que já é 16:9 não muda
    assert search._feed((118, 66, 836, 468), 0.0, frame).rect == (118, 66, 836, 468)
    # letras em cima e à direita (a fileira de cima do 5F 6/3: "ATM" e "GMZ" atravessando o vão)
    top = np.zeros((1080, 1920, 3), np.uint8)
    top[66:534, 118:954] = 120
    top[52:120, 900:1026] = 255
    assert KF._trim_overlay((118, 52, 908, 482), top) == (118, 66, 836, 468)
    # tela 4:3 sem borda escura e faixa clara larga demais para ser letra: continuam fora
    tv = np.zeros((1080, 1920, 3), np.uint8)
    tv[100:700, 100:900] = 120
    assert KF._trim_overlay((100, 100, 800, 600), tv) is None
    wide = _overlay_frame(letters=(slice(1014, 1042), slice(966, 1802)))
    assert KF._trim_overlay((966, 546, 836, 496), wide) is None


def test_a_one_second_flash_on_the_grid_is_not_the_opening():
    """WC 7/1 Bank round 11: uma "kill do Spiritz" vista só 1 s (2 quadros) em 2 telas, 40 s antes
    da kill do Hotancold (em 5 telas), dava "Spiritz OPK"; o gabarito é Hotancold OPK. Na grade,
    evento só com linhas de MIN_OBS quadros não é o primeiro duelo se há outro (e ainda conta)."""
    flash = [_line(t, 100.0, killer="Spiritz", n=KF.MIN_OBS) for t in (3, 4)]
    real = [_line(t, 140.0, killer="Hotancold", n=11) for t in (1, 2, 3)]
    match = MatchMap(1, [_round(1, 300.0)], name="Bank")
    KF.decide([match], flash + real)
    rk = match.rounds[0].kills
    assert rk.opening == ("Hotancold", "OPK") and rk.kills == {"Spiritz": 1, "Hotancold": 1}
    # sozinho no round, o relâmpago ainda é o primeiro duelo
    assert KF.RoundKills({}, set(), KF.events(flash, owners={}, grid=True)).opening == ("Spiritz", "OPK")
    # com uma linha mais longa no evento, não é relâmpago
    mixed = [_line(3, 100.0, killer="Spiritz", n=KF.MIN_OBS), _line(4, 100.0, killer="Spiritz", n=5)]
    assert KF.RoundKills({}, set(), KF.events(mixed + real, owners={}, grid=True)).opening == ("Spiritz", "OPK")
    # fora da grade (a live de uma tela só, a linha do OCR com uma leitura): como sempre
    assert KF.RoundKills({}, set(), KF.events(flash + real, owners={})).opening == ("Spiritz", "OPK")


def _kill_line(tile, t, who, note, gap, n):
    """A linha com ``who`` como quem matou, na nota dada e com a folga dada sobre o 2º nome."""
    second = KF.NAMES[(KF.NAMES.index(who) + 1) % 5]
    names = [(0.30, False, {who: note, second: note - gap}.get(w, 0.35), w in (who, second)) for w in KF.NAMES]
    return KF.Line(tile, t, n, [KF.Obs(t + 0.5 * i, 0, names, (0.2, False, 0.2, False)) for i in range(n)])


@pytest.mark.parametrize("births, notes, opening", [
    ((100.0, 100.0, 100.0), [(0.90, 0.50)] * 3, ("Spiritz", "OPK")),                    # 3 telas no mesmo quadro
    ((100.0, 100.0, 100.0, 101.0), [(0.90, 0.50)] * 4, ("Spiritz", "OPK")),
    ((100.0, 100.0, 100.0), [(0.70, 0.05), (0.76, 0.16), (0.70, 0.05)], ("Spiritz", "OPK")),    # nítida numa delas
    ((100.0, 100.0), [(0.90, 0.50)] * 2, ("Hotancold", "OPK")),
    ((100.0, 100.5, 101.0), [(0.90, 0.50)] * 3, ("Hotancold", "OPK")),                  # cada uma na sua hora
    # as notas de "Kason.100T has found the bombs" lida como kill em 3 telas (5F 6/3 Border, 4403,0 s): nenhuma nítida
    ((100.0, 100.0, 100.0), [(0.743, 0.010), (0.737, 0.126), (0.694, 0.142)], ("Hotancold", "OPK")),
])
def test_a_one_second_flash_on_three_tiles_at_once_is_the_opening(births, notes, opening):
    """A linha do feed entra em todas as telas no mesmo quadro. A vista só 1 s em 3 telas ou mais, nítida em pelo menos uma,
    abre o round; as outras não, e todas continuam contando como kill."""
    flash = [_kill_line(tile, t, "Spiritz", *q, KF.MIN_OBS) for tile, (t, q) in enumerate(zip(births, notes), start=1)]
    real = [_line(t, 140.0, killer="Hotancold", n=11) for t in (1, 2, 3)]
    match = MatchMap(1, [_round(1, 300.0)], name="Bank")
    KF.decide([match], flash + real)
    rk = match.rounds[0].kills
    assert rk.opening == opening and rk.kills == {"Spiritz": 1, "Hotancold": 1}


def test_the_crop_follows_a_tile_that_moved_but_not_a_jittering_box():
    """SSG 6/16 parte 1: depois do round 1 a grade subiu 24 px (de y 204 para 180). Com o
    recorte preso na primeira caixa, o feed saía do lugar calibrado: 97% dos nomes lidos no
    round 1 e 1-6% no resto da live. Mudou de lugar (as quatro bordas juntas, 3 quadros
    seguidos): o recorte vai junto, na mesma tela."""
    search = KF.KillFeedSearch("x.mp4", max_height=1080, make_tracker=None)
    feed = search._feed((12, 204, 624, 348), 0.0)
    for i in range(2):
        assert search._feed((12, 180, 624, 350), 10 + i / 2) is feed
    assert feed.rect == (12, 204, 624, 348)                         # 2 quadros: ainda não
    assert search._feed((12, 180, 624, 350), 11.0) is feed
    assert feed.rect == (12, 180, 624, 350) and len(search.feeds) == 1
    info = feed.info()
    assert info["retangulo"] == [12, 204, 624, 348] and info["mudou_de_lugar"] == [[11.0, 12, 180, 624, 350]]
    # a caixa nova volta a ser a de sempre: a tremida dela não move o recorte
    for _ in range(5):
        assert search._feed((12, 182, 624, 348), 12.0) is feed
    assert feed.rect == (12, 180, 624, 350)
    # a mudança some antes de completar os 3 quadros: o recorte fica onde estava
    other = search._feed((648, 204, 624, 348), 0.0)
    search._feed((648, 180, 624, 350), 1.0)
    search._feed((648, 180, 624, 350), 1.5)
    search._feed((648, 204, 624, 348), 2.0)
    search._feed((648, 180, 624, 350), 2.5)
    assert other.rect == (648, 204, 624, 348) and "mudou_de_lugar" not in other.info()


def test_before_the_feed_is_measured_the_crop_follows_a_box_of_another_size():
    """ZAKKILLA 7/15: a grade de 5 telas apareceu aos 29,5 s e as caixas saíram 24 px abaixo do
    lugar; 5 s depois a grade achou as certas, 3 delas com 4 a 8 px a mais de largura ou altura.
    Só as 2 do mesmo tamanho iam junto, e as outras 3 mediam o feed na caixa errada (yb 66,75 e
    80,75 nas telas de baixo, sem nenhuma linha lida numa delas). Antes da medida, a caixa de
    outro tamanho também leva o recorte, se a tela andou inteira; depois da medida, não."""
    seen = {(650, 204, 620, 348): (648, 180, 624, 350),      # as caixas do vídeo, aos 29,5 e 34,5 s
            (332, 572, 620, 342): (330, 544, 624, 348),
            (966, 572, 624, 342): (966, 542, 624, 350)}
    for first, box in seen.items():
        search = KF.KillFeedSearch("x.mp4", max_height=1080, make_tracker=None)
        feed = search._feed(first, 29.5)
        for i in range(KF.MOVE_FRAMES):
            assert search._feed(box, 34.5 + i / 2) is feed
        assert feed.rect == box and feed.first == first
        assert feed.info()["mudou_de_lugar"] == [[35.5, *box]]
        # com o feed já medido, a caixa de outro tamanho não leva o recorte (tiraria o feed do
        # lugar medido); a do mesmo tamanho, sim, como sempre
        search = KF.KillFeedSearch("x.mp4", max_height=1080, make_tracker=None)
        feed = search._feed(first, 29.5)
        feed.prof = KF.profiles()[0]
        for i in range(2 * KF.MOVE_FRAMES):
            search._feed(box, 34.5 + i / 2)
        assert feed.rect == first and not feed.moves
        x, y, w, h = first
        for i in range(KF.MOVE_FRAMES):
            search._feed((x, y - 24, w, h), 40 + i / 2)
        assert feed.rect == (x, y - 24, w, h)
        # fora da janela (LOOSE_FRAMES quadros desde que a tela apareceu ou mudou de lugar) ou
        # depois de uma mudança pela regra solta, a caixa de outro tamanho fica como antes
        for late in ({"seen": KF.LOOSE_FRAMES}, {"loose_moved": True}):
            search = KF.KillFeedSearch("x.mp4", max_height=1080, make_tracker=None)
            feed = search._feed(first, 29.5)
            for k, v in late.items():
                setattr(feed, k, v)
            for i in range(2 * KF.MOVE_FRAMES):
                search._feed(box, 34.5 + i / 2)
            assert feed.rect == first
    # o vídeo com o trecho começando aos 24,5 s (revisão): a caixa baixa dura 2 contas da grade, a
    # 3ª sai fora de 16:9 e a certa só chega no 30º quadro; a decisão é do quadro em que ela aparece
    search = KF.KillFeedSearch("x.mp4", max_height=1080, make_tracker=None)
    feed = search._feed((332, 572, 620, 342), 24.5)
    for i in range(19):
        search._feed((332, 572, 620, 342), 25 + i / 2)
    for i in range(10):
        search._feed((332, 574, 620, 316), 34 + i / 2)
    for i in range(KF.MOVE_FRAMES):
        search._feed((330, 544, 624, 348), 39 + i / 2)
    assert feed.seen == 32 and feed.rect == (330, 544, 624, 348) and feed.loose_moved
    # a tela que apareceu antes da troca de arranjo e foi (pela regra de sempre) para a caixa
    # baixa: a janela recomeça na mudança, e a caixa certa ainda vale
    search = KF.KillFeedSearch("x.mp4", max_height=1080, make_tracker=None)
    feed = search._feed((332, 548, 622, 344), 21.5)
    for i in range(KF.MOVE_FRAMES):
        search._feed((332, 572, 620, 342), 24.5 + i / 2)
    assert feed.rect == (332, 572, 620, 342) and not feed.loose_moved
    for i in range(20):
        search._feed((332, 572, 620, 342), 26 + i / 2)
    for i in range(KF.MOVE_FRAMES):
        search._feed((330, 544, 624, 348), 39.5 + i / 2)
    assert feed.rect == (330, 544, 624, 348) and feed.loose_moved
    # uma vez só: depois de uma mudança pela regra solta, só a de sempre
    for i in range(2 * KF.MOVE_FRAMES):
        search._feed((332, 572, 620, 342), 50 + i / 2)
    assert feed.rect == (330, 544, 624, 348)
    # os quadros e as linhas recortados na caixa errada saem da medida e da leitura quando ela é
    # trocada pela regra solta; numa mudança da regra de sempre, ficam
    for box, kept in (((648, 180, 624, 350), False), ((650, 180, 620, 348), True)):
        search = KF.KillFeedSearch("x.mp4", max_height=1080, make_tracker=None)
        feed = search._feed((650, 204, 620, 348), 29.5)
        feed.found, feed.right_lines, feed.buffer = [(80, 300, 560)] * 5, 5, [None]
        for i in range(KF.MOVE_FRAMES):
            search._feed(box, 34.5 + i / 2)
        assert feed.rect == box and (feed.right_lines == 5) == kept
        assert bool(feed.found) == kept and bool(feed.buffer) == kept
    # a tela parada que perde uma faixa escura embaixo e depois em cima e do lado (revisão, quadros
    # sintéticos): a caixa nova é menor, não é a primeira caixa errada
    search = KF.KillFeedSearch("x.mp4", max_height=1080, make_tracker=None)
    feed = search._feed((14, 182, 620, 338), 0.0)
    for i in range(2 * KF.MOVE_FRAMES):
        search._feed((14, 194, 612, 334), 10 + i / 2)
    assert feed.rect == (14, 182, 620, 338) and not feed.moves
    # uma borda só andando (a caixa crescendo ou encolhendo) ou o tamanho mudando mais do que
    # MOVE_SIZE, ou mais da metade do que a tela andou: não é a tela inteira, nem antes da medida
    for old, new in [((332, 572, 620, 342), (332, 548, 620, 366)),     # só a borda de cima
                     ((332, 572, 620, 342), (330, 540, 624, 356)),     # alturas 342 -> 356 (+14)
                     ((332, 572, 620, 342), (332, 564, 620, 350))]:    # andou 8 e 0: uma borda só
        assert KF._shift(old, new, loose=True) is None
    old = (332, 572, 620, 342)
    assert KF._shift(old, (332, 562, 620, 348), loose=True) is None       # 10 e 4: a de baixo < MOVE_MIN
    assert KF._shift(old, (332, 556, 620, 348), loose=True) is None       # 16 e 10: mudou 6 > 10/2
    assert KF._shift(old, (332, 554, 620, 348), loose=True) == (0, -18)   # 18 e 12: mudou 6 = 12/2
    assert KF._shift(old, (332, 554, 620, 348)) is None                   # depois da medida, não
    assert KF._shift(old, (326, 554, 626, 348), loose=True) is None       # o outro lado andou 6
    assert KF._shift(old, (332, 554, 616, 346), loose=True) is None       # caixa menor (620 -> 616)


FEED_FONT = cv2.FONT_HERSHEY_PLAIN


def _feed_lines(img: np.ndarray, x_right: int, cys) -> None:
    """Linhas com cara de linha do kill feed (nome, arma, nome) na imagem da tela, com o texto
    terminando em ``x_right`` - 2 e o centro em cada ``cys`` (o que ``KF.lines`` acha)."""
    wk = cv2.getTextSize("KILLER", FEED_FONT, 0.7, 1)[0][0]
    wv = cv2.getTextSize("VICTIM", FEED_FONT, 0.7, 1)[0][0]
    x = x_right - wv - 34 - wk
    for cy in cys:
        img[cy - 6:cy + 6, x - 8:x_right + 12] = 25
    for cy in cys:
        cv2.putText(img, "KILLER", (x, cy + 4), FEED_FONT, 0.7, (235, 235, 235), 1, cv2.LINE_8)
        cv2.rectangle(img, (x + wk + 6, cy - 1), (x + wk + 27, cy + 1), (235, 235, 235), -1)
        cv2.putText(img, "VICTIM", (x_right - wv, cy + 4), FEED_FONT, 0.7, (235, 235, 235), 1, cv2.LINE_8)


def _tile_frame(top: int, rect=(648, 180, 624, 350), seed: int = 7, feed=(), hud_up: int = 0) -> np.ndarray:
    """Quadro 1080p com a imagem de uma tela (textura fixa) a partir da linha ``top``, com linhas do
    feed nas alturas ``feed`` (régua 574/103,75 do perfil 3) e a barra de cima ``hud_up`` px acima."""
    x, _, w, h = rect
    rng = np.random.default_rng(seed)
    img = cv2.GaussianBlur(rng.integers(0, 255, (h, w, 3), dtype=np.uint8), (5, 5), 0)
    _feed_lines(img, 578, feed)
    frame = np.zeros((1080, 1920, 3), np.uint8)
    frame[top:top + h, x:x + w] = img
    if hud_up:
        frame[top - hud_up:top + 48 - hud_up, x:x + w] = img[:48]
    return frame


FEED = (103, 94, 84)


def test_the_crop_goes_where_the_image_is_not_where_the_box_is():
    """SSG 8/30 aos 8291 s e SR 8/31 (trechos de vídeo de 17/12): a caixa que a grade acha nem sempre
    anda junto com a imagem (2 px cortados em cima, ou a imagem andou 12 px e a caixa ficou). Com o
    feed medido, a tela guarda a barra de cima do HUD (a âncora) e o recorte vai para onde ela está."""
    rect = (648, 180, 624, 350)
    search = KF.KillFeedSearch("x.mp4", max_height=1080, make_tracker=None)
    feed = search._feed(rect, 0.0)
    feed.start(574, 103.75, 3)
    frame = _tile_frame(180)
    feed.anchor, feed.anchor_rect = KF._anchor_crop(frame, rect), rect
    assert feed.anchor is not None
    # a imagem no mesmo lugar: nada muda
    feed.align(frame, 1.0)
    assert feed.rect == rect and not feed.aligned and feed.pending is None
    # a imagem desceu 12 px e a caixa ficou: sem linha do feed no quadro, a mudança espera; com
    # linha, o feed confirma (a linha de baixo 12 px abaixo da régua) e o recorte vai junto com a imagem
    feed.align(_tile_frame(192), 2.0)
    assert feed.rect == rect and feed.pending == (648, 192, 624, 350)
    feed.align(_tile_frame(192, feed=FEED[:1]), 2.5)
    assert feed.rect == (648, 192, 624, 350) and feed.aligned == [[2.5, 648, 192, 624, 350]]
    assert feed.info()["pela_imagem"] == [[2.5, 648, 192, 624, 350]] and feed.pending is None
    # a caixa velha, que a imagem desmentiu, não leva o recorte de volta
    feed.box = rect
    feed.align(_tile_frame(192), 3.0)
    assert feed.ignore == rect
    for i in range(2 * KF.MOVE_FRAMES):
        search._feed(rect, 4 + i / 2)
    assert feed.rect == (648, 192, 624, 350)
    # a imagem desce 12 px e a caixa nova desce 14 em cima e 12 embaixo (cortada 2 px em cima, como
    # no SSG 8/30): o recorte muda de lugar com a caixa, a âncora é procurada e ele vai para a imagem
    for i in range(KF.MOVE_FRAMES):
        search._feed((648, 206, 624, 348), 10 + i / 2)
    assert feed.rect == (648, 206, 624, 348) and feed.check == KF.ANCHOR_TRIES
    feed.align(_tile_frame(204, feed=FEED), 12.0)
    assert feed.rect == (648, 204, 624, 350) and feed.check == 0
    for i in range(2 * KF.MOVE_FRAMES):                 # a caixa cortada segue achada: fica onde está
        search._feed((648, 206, 624, 348), 11 + i / 2)
    assert feed.rect == (648, 204, 624, 350)
    # tela preta (entre os rounds): a âncora não é achada, a caixa vale como antes e a procura
    # continua nos quadros seguintes
    feed.check = 3
    feed.align(np.zeros((1080, 1920, 3), np.uint8), 13.0)
    assert feed.check == 2 and feed.rect == (648, 204, 624, 350)
    assert KF._find_anchor(np.zeros((1080, 1920, 3), np.uint8), feed.anchor, feed.anchor_rect, feed.rect) is None
    # outra imagem na tela: nota baixa, nada muda
    assert KF._find_anchor(_tile_frame(204, seed=8), feed.anchor, feed.anchor_rect, feed.rect) is None
    # a barra lisa (tela preta no quadro da medida) não vira âncora
    assert KF._anchor_crop(np.zeros((1080, 1920, 3), np.uint8), rect) is None


def test_the_anchor_does_not_pull_the_crop_against_the_feed():
    """DZ Acad 6/11 (tela 19, leituras de 17/12): a barra de cima do HUD não é igual em todas as fases
    do round, e a âncora tirada numa fase achava a barra da outra 6 px acima. O recorte ia para lá (a
    caixa e a imagem não tinham mudado de lugar), 30 vezes na live, e nos trechos errados quase nenhum
    nome do feed era lido (Labs r7: o OPK do Spiritz virou OPD do Atom). A mudança que a âncora pede só
    vale com as linhas do próprio feed na régua."""
    rect = (648, 180, 624, 350)
    search = KF.KillFeedSearch("x.mp4", max_height=1080, make_tracker=None)
    feed = search._feed(rect, 0.0)
    feed.start(574, 103.75, 3)
    feed.anchor, feed.anchor_rect = KF._anchor_crop(_tile_frame(180), rect), rect
    # a barra 6 px acima e nenhuma linha do feed: a âncora pede o recorte 6 px acima, que espera o feed
    feed.align(_tile_frame(180, hud_up=6), 1.0)
    assert feed.pending == (648, 174, 624, 350) and feed.rect == rect
    # entre as procuras só o feed é olhado (a procura não conta): sem linha, continua esperando
    feed.since_check = 1
    feed.align(_tile_frame(180, hud_up=6), 1.5)
    assert feed.pending == (648, 174, 624, 350) and feed.since_check == 1
    # a primeira linha do feed está na régua do recorte atual (no pedido, ficaria abaixo da linha de
    # baixo): o pedido é recusado
    feed.align(_tile_frame(180, feed=FEED[:1], hud_up=6), 2.0)
    assert feed.rect == rect and feed.pending is None and not feed.aligned
    assert feed.info()["ancora_recusada"] == [[2.0, 648, 174, 624, 350]]
    # com as linhas de cima também; o mesmo pedido de novo não repete a anotação
    feed.align(_tile_frame(180, feed=FEED, hud_up=6), 3.0)
    assert feed.rect == rect and feed.refused == [[2.0, 648, 174, 624, 350]]
    assert "pela_imagem" not in feed.info()
    # só as linhas de cima (a de baixo não achada): elas também ficam na régua, recusado
    feed.align(_tile_frame(180, feed=FEED[1:], hud_up=6), 3.5)
    assert feed.rect == rect
    # a barra de volta: a âncora bate no recorte e nada muda
    feed.align(_tile_frame(180, feed=FEED), 4.0)
    assert feed.rect == rect and feed.pending is None
    # a imagem toda 6 px acima (a tela andou de verdade, com o feed junto): o recorte vai junto
    feed.align(_tile_frame(174, feed=FEED), 5.0)
    assert feed.rect == (648, 174, 624, 350) and feed.aligned == [[5.0, 648, 174, 624, 350]]


def test_a_new_tile_of_another_size_borrows_the_ruler_of_the_same_stream():
    """SR 8/31 Bank r4 (771 s): a grade de 5 virou 3 telas grandes por uns segundos, e o feed delas nunca
    juntava linhas para ser medido (a morte do GMZ, o primeiro duelo, não era lida). A tela nova procura a
    âncora das telas já medidas, com ela reduzida à escala de cada uma: achada (a mesma transmissão),
    fica com a régua daquela tela, levada para onde a imagem está."""
    small = (648, 180, 624, 350)
    big = (966, 66, 836, 468)
    rng = np.random.default_rng(3)
    img = cv2.GaussianBlur(rng.integers(0, 255, (350, 624, 3), dtype=np.uint8), (5, 5), 0)
    search = KF.KillFeedSearch("x.mp4", max_height=1080, make_tracker=None)
    search.frame_w = 1920
    c = search._feed(small, 0.0)
    frame = np.zeros((1080, 1920, 3), np.uint8)
    frame[180:530, 648:1272] = img
    c.start(574, 103.75, 3)
    c.anchor, c.anchor_rect = KF._anchor_crop(frame, small), small
    # a mesma imagem na tela grande, 3 px abaixo da caixa
    frame = np.zeros((1080, 1920, 3), np.uint8)
    frame[69:69 + 468, 966:966 + 836] = cv2.resize(img, (836, 468), interpolation=cv2.INTER_CUBIC)
    n = search._feed(big, 10.0)
    search._borrow(n, 10.0, frame)
    assert n.prof is None and n.borrow_tries == 1           # 1 quadro: ainda não
    search._borrow(n, 10.5, frame)
    assert n.profile == 3 and n.geo[0] == 574 and abs(n.geo[1] - (103.75 + 3 * 624 / 836)) <= 1
    assert n.info()["regua_de"][:2] == [10.5, c.index]
    # outra imagem na tela grande: nada; uma tela nova do mesmo tamanho: mede o feed como sempre
    other = KF.KillFeedSearch("x.mp4", max_height=1080, make_tracker=None)
    other.frame_w = 1920
    c2 = other._feed(small, 0.0)
    c2.start(574, 103.75, 3)
    c2.anchor, c2.anchor_rect = c.anchor, small
    n2 = other._feed(big, 10.0)
    noise = cv2.GaussianBlur(rng.integers(0, 255, (1080, 1920, 3), dtype=np.uint8), (5, 5), 0)
    for i in range(4):
        other._borrow(n2, 10 + i / 2, noise)
    assert n2.prof is None and n2.borrow_tries == 4
    same = other._feed((10, 180, 624, 350), 10.0)
    other._borrow(same, 10.0, frame)
    assert same.borrow_tries == 0


def test_box_jitter_seen_in_june_does_not_move_the_crop():
    """As variações da caixa nos trechos de junho (C9 6/29: a borda esquerda anda 8 px e a
    direita 2; a de baixo sobe 14; DZ 12/10: perde o topo) nunca são a tela inteira andando."""
    boxes = {(1284, 180, 624, 350): [(1292, 180, 614, 348), (1286, 180, 622, 350)],
             (330, 542, 624, 350): [(332, 542, 620, 336)],
             (12, 180, 624, 350): [(12, 180, 624, 348)],
             (10, 180, 626, 352): [(10, 182, 626, 350), (10, 224, 626, 308)]}
    for first, seen in boxes.items():
        search = KF.KillFeedSearch("x.mp4", max_height=1080, make_tracker=None)
        feed = search._feed(first, 0.0)
        for i, box in enumerate(seen * 10):
            assert search._feed(box, i / 2) is feed
        assert feed.rect == first and not feed.moves


def test_small_tiles_are_not_read():
    """Grade de 5 em 720p (telas de 417 px): o kill feed não é lido (em 720p a
    leitura erra muito)."""
    assert KF.roi_gray(np.zeros((233, 417, 3), np.uint8)) is None
    got = KF.roi_gray(np.zeros((350, 626, 3), np.uint8))
    assert got is not None and got[3] == 1.0


@pytest.mark.parametrize("size", [(504, 282), (472, 262)])
def test_the_grid_beside_the_channel_list_is_read(size):
    """(0.17.49) CAG 11/4 Villa rounds 9 e 10, FearX 11/3 Chalet round 4: com a lista de canais do Discord aberta, a mesma
    grade fica com telas de 504x282 (472x262 com a barra do Windows). O feed é lido como nas de 626 px, na mesma régua."""
    big = np.full((1056, 1878, 3), 40, np.uint8)
    for y in (300, 336):                                    # letras de 4x7 px na escala de 626, e a arma no meio
        for x in [*range(1180, 1390, 21), *range(1470, 1680, 21)]:
            cv2.rectangle(big, (x, y), (x + 11, y + 20), (250, 250, 250), -1)
        cv2.rectangle(big, (1402, y + 4), (1456, y + 15), (250, 250, 250), -1)

    def found(w, h):
        gray, x0, y0, f = KF.roi_gray(cv2.resize(big, (w, h), interpolation=cv2.INTER_AREA))
        assert abs(gray.shape[1] - 338) <= 2 and f == pytest.approx(626 / w)
        return sorted(KF.lines(gray, 1.0, x0, y0))

    normal, small = found(626, 352), found(*size)
    assert len(normal) == len(small) == 2
    assert np.abs(np.array(normal) - np.array(small)).max() <= 2


def test_full_screen_line_is_cropped_at_full_resolution():
    """Live de uma tela só (M80 10/12): a tela é reduzida para a largura da grade para
    achar e seguir as linhas, e cada linha também sai recortada da tela cheia, no mesmo
    lugar (para montar a leitura dessas lives sem o vídeo)."""
    rng = np.random.default_rng(3)
    small = cv2.GaussianBlur(rng.integers(0, 255, (60, 200)).astype(np.uint8), (0, 0), 2)
    tile = cv2.resize(small, (1916, 1076), interpolation=cv2.INTER_CUBIC)
    tile = np.dstack([tile] * 3)
    roi, x0, y0, f, full = KF._roi(tile)
    assert f == pytest.approx(626 / 1916) and full.shape == (int(0.40 * 1076) - int(0.14 * 1076),
                                                             int(0.99 * 1916) - int(0.45 * 1916))
    assert KF.roi_gray(tile)[0].shape == roi.shape
    feed = KF._TileFeed(0, (2, 2, 1916, 1076), [])
    feed.geo = (560, 110.75, 8.7)
    for j in range(3):
        crop = feed._crop((full, f), j, x0, y0)
        pad = KF.CROP_PAD
        assert crop.shape == (round((KF.ROW_H + 2 * pad) / f), round((KF.CROP_LEFT + KF.CROP_RIGHT + 2 * pad) / f))
        ry, rx = int(round(110.75 - j * 8.7 - 6)) - y0 - pad, 560 - KF.CROP_LEFT - x0 - pad
        want = roi[ry:ry + KF.ROW_H + 2 * pad, rx:rx + KF.CROP_LEFT + KF.CROP_RIGHT + 2 * pad].astype(np.float32)
        got = cv2.resize(crop, (want.shape[1], want.shape[0]), interpolation=cv2.INTER_AREA).astype(np.float32)
        assert np.corrcoef(got.ravel(), want.ravel())[0, 1] > 0.95
    # fora do quadro: preto, do mesmo tamanho
    edge = feed._crop((full[:40], f), 0, x0, y0)
    assert edge.shape == crop.shape and edge.max() == 0


def test_lines_of_a_full_screen_go_to_the_crops_file(tmp_path, monkeypatch):
    """Os recortes vão das linhas (observações CROP_OBS) para o kills_linhas.npz, com a
    linha, o segundo, a tela e a posição de cada um; uma análise sem recorte apaga o
    arquivo de uma análise anterior na mesma pasta."""
    from r6rounds import readings as R

    obs = [KF.Obs(10 + i / 2, i // 3, [(0.0, False, 0.0, False)] * 5, (0.0, False, 0.0, False)) for i in range(6)]
    crop = lambda v: np.full((58, 643), v, np.uint8)
    search = KF.KillFeedSearch("x.mp4", max_height=1080, make_tracker=None)
    bar = np.full((43, 479, 3), 7, np.uint8)
    search.lines = [KF.Line(0, 10.0, 6, obs, [crop(1), crop(2)], bar), KF.Line(0, 20.0, 2, obs[:2], [crop(3)]),
                    KF.Line(0, 30.0, 2, obs[:2])]
    got = KF.line_crops(search)
    # a barra de cima vai uma vez por linha, no segundo da última observação recortada
    assert got["barras"].shape == (1, 43, 479, 3) and list(got["barra_linha"]) == [0]
    assert list(got["barra_t"]) == [11.5]
    assert got["recortes"].shape == (3, 58, 643) and list(got["recortes"][:, 0, 0]) == [1, 2, 3]
    assert list(got["linha"]) == [0, 0, 1] and list(got["obs"]) == [1, 3, 1]
    assert list(got["t"]) == [10.5, 11.5, 10.5] and list(got["pos"]) == [0, 1, 0] and list(got["tela"]) == [0, 0, 0]
    R.save(tmp_path, {"formato": 1, R.KILL_CROPS_KEY: got})
    back = R.load_kill_crops(tmp_path)
    assert set(back) == set(R.KILL_CROPS_FIELDS + R.KILL_BAR_FIELDS)
    assert all(np.array_equal(back[k], got[k]) for k in back)
    assert "kills_linhas" not in R.load(tmp_path / R.FILE)
    R.save(tmp_path, {"formato": 1})
    assert R.load_kill_crops(tmp_path) is None
    search.lines = search.lines[2:]
    assert KF.line_crops(search) is None


def test_single_screen_live_is_told_apart_from_a_grid():
    """M80 10/12: uma tela de 1916 px em quase todos os quadros. Numa grade, alguém
    maximiza uma tela por uns segundos (tela cheia em ~100 de ~75 mil quadros): é grade."""
    tela = lambda i, w, n: {"tela": i, "retangulo": [0, 0, w, int(w * 9 / 16)], "quadros": n}
    assert KF.single_screen([tela(0, 1916, 11925)], 1920)
    grid = [tela(i, 626, 15000) for i in range(5)] + [tela(5, 1916, 104)]
    assert not KF.single_screen(grid, 1920)
    assert not KF.single_screen([], 1920) and not KF.single_screen([tela(0, 1916, 10)], 0)


def test_full_screen_lines_keep_their_crops_through_calibration(monkeypatch):
    """Os quadros guardados até a geometria sair (comprimidos) também dão recorte: as
    linhas do começo da live (o round 1) não ficam sem."""
    monkeypatch.setattr(KF, "_text_rows", lambda roi, s, x0, y0: [(113, 400, 541, True)] * 6)
    f = 626 / 1916
    tile = np.full((1076, 1916, 3), 20, np.uint8)
    rng = np.random.default_rng(5)
    for x in range(400, 538, 6):                       # "letras" na linha de baixo do feed
        if rng.random() < 0.8:
            a, c = int((113.75 - 4) / f), int(x / f)
            tile[a:a + int(8 / f), c:c + int(4 / f)] = 255
    tile[30:90, 700:1200] = (40, 40, 200)                # a barra de cima (em cores)
    out = []
    feed = KF._TileFeed(0, (2, 2, 1916, 1076), out)
    roi, x0, y0, ff, full = KF._roi(tile)
    bar = KF.bar_crop(tile)
    assert bar.shape == ((int(0.16 * 1076) - int(0.0 * 1076)) // 2, (int(0.78 * 1916) - int(0.22 * 1916)) // 2, 3)
    for i in range(40):
        feed.frame(i / 2, roi, x0, y0, int(round(1916 * ff)), (full, ff, bar))
        if i == 10:
            assert feed.prof is None and isinstance(feed.buffer[-1][4][0], np.ndarray)
    assert feed.prof is not None
    feed.end_segment()
    # (os dois recortes de sempre e o tardio, de quando o TAB já fechou)
    assert out and out[0].birth == 0.0 and all(len(ln.crops) == len(KF.CROP_OBS + KF.CROP_OBS_LATE) for ln in out)
    crop = out[0].crops[0]
    assert crop.shape == (round((KF.ROW_H + 2 * KF.CROP_PAD) / f), round((KF.CROP_LEFT + KF.CROP_RIGHT + 2 * KF.CROP_PAD) / f))
    assert crop.max() == 255 and (crop == 20).any()
    assert all(np.array_equal(ln.bar, bar) for ln in out)    # a barra, também a dos quadros guardados


def _counted(result, kills, cause=None, reason="", **kw):
    from r6rounds.banner import Reading
    from r6rounds.rounds import Detection

    ev = _round(1, 300.0, result, **kw)
    ev.cause = cause
    if reason:
        ev.readings = [Detection(300.0, Reading(1, result, 0.9, "WON ROUND 1", "", reason, None, ""))]
    ev.kills = KF.RoundKills(dict(kills))
    return ev


def test_round_doubts_flag_the_rounds_whose_kill_count_does_not_add_up():
    """Os "desconfiômetros" do analista: num round há 5 adversários, então mais de 5 kills do time
    é impossível (CAG 12/4 Villa round 1: 0+2+1+2+1 = 6); o round ganho por eliminação (a mira no
    placar, ou "ENEMIES ELIMINATED" no banner) tem as 5 (CAG 12/4 Villa round 12, lido com 4); e o
    perdido por eliminação não tem 5 nossas. O que não dá para saber não é marcado."""
    five = {"Atom": 2, "GMZ": 1, "Spiritz": 1, "Kason": 1}
    four = {"Atom": 1, "GMZ": 1, "Spiritz": 1, "Kason": 1}
    six = {"GMZ": 2, "Hotancold": 1, "Spiritz": 2, "Kason": 1}
    assert KF.round_doubts(_counted("W", six, "kills")) == ["6 kills do time no round (o máximo é 5)"]
    assert KF.round_doubts(_counted("L", six)) == ["6 kills do time no round (o máximo é 5)"]
    assert KF.round_doubts(_counted("W", four, "kills")) == ["round ganho por eliminação com 4 kills (falta 1)"]
    assert KF.round_doubts(_counted("W", {"Atom": 1}, "kills")) == ["round ganho por eliminação com 1 kill (faltam 4)"]
    assert KF.round_doubts(_counted("W", four, "objetivo", reason="ENEMIES ELIMINATED")) == [
        "round ganho por eliminação com 4 kills (falta 1)"]
    assert KF.round_doubts(_counted("L", five, "kills")) == ["round perdido por eliminação com 5 kills do time"]
    # contas que fecham, ou que o vídeo não diz
    assert KF.round_doubts(_counted("W", five, "kills")) == []
    assert KF.round_doubts(_counted("W", four)) == []                    # sem o ícone nem o motivo
    assert KF.round_doubts(_counted("W", four, "objetivo")) == []         # plantamos e a bomba explodiu
    assert KF.round_doubts(_counted("W", four, "tempo")) == []
    assert KF.round_doubts(_counted("L", five, "objetivo")) == []         # matamos os 5 e a bomba deles explodiu
    assert KF.round_doubts(_counted("L", four, "kills")) == []
    # o ícone de voto fraco não decide (``cause.for_decision``)
    assert KF.round_doubts(_counted("W", four, "kills", cause_weak=True)) == []
    # outro motivo lido no banner do round vale mais que o ícone
    assert KF.round_doubts(_counted("L", five, "kills", reason="FAILED TO DISARM A BOMB")) == []
    assert KF.round_doubts(_counted("W", four, "kills", reason="DEFUSER DISABLED")) == []
    assert KF.round_doubts(_counted("L", five, "objetivo", reason="YOUR TEAM HAS BEEN ELIMINATED")) == [
        "round perdido por eliminação com 5 kills do time"]
    # round de resultado fixado pelo analista: vale o que o vídeo mostrou
    assert KF.round_doubts(_counted("L", four, "kills", fixed_from="W")) == [
        "round ganho por eliminação com 4 kills (falta 1)"]
    # sem os kills lidos, nada
    ev = _round(1, 300.0)
    ev.cause = "kills"
    assert KF.round_doubts(ev) == []


def test_round_doubts_count_the_enemy_deaths_without_our_kill():
    """Fogo amigo deles, queda, o próprio explosivo: o adversário morre sem kill nossa, e o round
    ganho por eliminação tem menos de 5 kills nossas. Quando o TAB do round mostra as 5 mortes
    deles e as nossas eliminações (``unkilled_deaths``), a conta fecha com elas: o aviso deixa de
    ser "falta" e passa a ser o de ``round_notes``. Sem as 5 mortes deles no TAB, nada muda. A
    sigla do time no nick não entra (o nosso com a sigla antiga, na janela de transferências)."""
    four = {"Atom": 1, "GMZ": 1, "Spiritz": 1, "Kason": 1}
    three = {"Atom": 1, "GMZ": 1, "Spiritz": 1}

    def with_tab(result, kills, ours, deaths, **kw):
        ev = _counted(result, kills, **kw)
        ev.kills.tab = {"kills": ours, "died": [], "mortes_deles": deaths, "t": 301.0}
        return ev

    ev = with_tab("W", four, four, 5, cause="kills")
    assert KF.unkilled_deaths(ev) == 1 and KF.round_doubts(ev) == []
    assert KF.round_notes(ev) == ["round ganho por eliminação com 4 kills: o TAB mostra 1 morte deles sem kill nossa "
                                  "(fogo amigo, suicídio ou kill não lida?)"]
    ev = with_tab("W", three, three, 5, reason="ENEMIES ELIMINATED")
    assert KF.round_doubts(ev) == [] and KF.round_notes(ev)[0].startswith(
        "round ganho por eliminação com 3 kills: o TAB mostra 2 mortes deles")
    # o feed perdeu uma kill que o TAB tem: ainda falta 1
    ev = with_tab("W", three, four, 5, cause="kills")
    assert KF.round_doubts(ev) == ["round ganho por eliminação com 3 kills (falta 1; o TAB mostra 1 morte deles sem "
                                   "kill nossa)"]
    assert KF.round_notes(ev) == []
    assert KF.round_doubts(ev, 4) == [] and KF.round_doubts(ev, 4, unkilled=0) == [
        "round ganho por eliminação com 4 kills (falta 1)"]
    # o TAB sem as 5 mortes deles (retrato incompleto, ou a conta dele não fecha): como antes
    ev = with_tab("W", four, four, 4, cause="kills")
    assert KF.unkilled_deaths(ev) == 0 and KF.round_doubts(ev) == ["round ganho por eliminação com 4 kills (falta 1)"]
    # mortes sem kill nossa que passam dos 5 com os kills do feed: não entram na conta
    ev = with_tab("W", four, three, 5, cause="kills")
    assert KF.round_doubts(ev) == ["round ganho por eliminação com 4 kills (falta 1)"] and KF.round_notes(ev) == []
    # round perdido, ou ganho por outro motivo: nada muda
    assert KF.round_notes(with_tab("W", four, four, 5, cause="tempo")) == []
    assert KF.round_doubts(with_tab("L", four, four, 5, cause="kills")) == []
    assert KF.round_notes(with_tab("L", four, four, 5, cause="kills")) == []
    five = {"Atom": 2, "GMZ": 1, "Spiritz": 1, "Kason": 1}
    assert KF.round_doubts(with_tab("L", five, five, 5, cause="kills")) == [
        "round perdido por eliminação com 5 kills do time"]


def test_round_doubts_go_to_the_summary_and_to_the_sheet(tmp_path):
    """O aviso sai no resultado.txt (na linha do round e num bloco no fim) e na coluna "Conferir
    kills", com a "Bomb", o "Link do round" e os personagens depois dela (as outras não mudam de lugar), também na planilha geral."""
    from r6rounds.report import SHEET_HEADER, read_sheet, sheet_rows, summary_text, write_sheet
    from r6rounds.video import VideoSource

    match = MatchMap(1, [_counted("W", {"GMZ": 2, "Hotancold": 1, "Spiritz": 2, "Kason": 1}, "kills"),
                         _counted("W", {"Atom": 5}, "kills")], name="Villa")
    match.rounds[1].round_no = 2
    text = summary_text(VideoSource(path=tmp_path / "v.mp4", title="CAG 4 - 12 STATS"), [match])
    line1, line2 = [ln for ln in text.splitlines() if ln.startswith("  round ") and "Atom" in ln]
    assert line1.endswith("[CONFERIR: 6 kills do time no round (o máximo é 5)]") and "CONFERIR" not in line2
    tail = text[text.index("Conferir os kills (a conta do round não fecha):"):].splitlines()
    assert tail[1:] == ["  Mapa 1 round 1 (o round acaba em 5:00): 6 kills do time no round (o máximo é 5)"]
    assert "Conferir os kills" not in summary_text(VideoSource(path=tmp_path / "v.mp4", title="x"),
                                                   [MatchMap(1, match.rounds[1:], name="Villa")])
    assert SHEET_HEADER[-8:-5] == ("Conferir kills", "Bomb", "Link do round")
    rows = sheet_rows([match])
    assert [r.kill_doubt for r in rows] == ["6 kills do time no round (o máximo é 5)", ""]
    write_sheet([match], tmp_path / "planilha.xlsx")
    assert [r.kill_doubt for r in read_sheet(tmp_path / "planilha.xlsx")] == [r.kill_doubt for r in rows]


def _fake_map(number, name, rounds):
    from types import SimpleNamespace

    return SimpleNamespace(number=number, name=name, rounds=[SimpleNamespace(kills=rk) for rk in rounds])


def test_player_without_kills_or_deaths_in_a_map_is_flagged():
    """Nick com outra tag (maio: Hotancold.M80, Kason.SSG) não bate com o molde (.100T): o jogador
    sai quase sem kill nem morte no mapa, o que nunca acontece numa live lida certa (o menor é 8)."""
    normal = [KF.RoundKills(kills={"Atom": 1, "GMZ": 1}, died={"Hotancold", "Spiritz", "Kason"}) for _ in range(12)]
    may = [KF.RoundKills(kills={"Atom": 1, "GMZ": 1, "Kason": 1 if i == 3 else 0}, died={"Spiritz"})
           for i in range(12)]
    short = [KF.RoundKills(kills={"Atom": 1}) for _ in range(KF.SILENT_MIN_ROUNDS - 1)]
    maps = [_fake_map(1, "Lair", normal), _fake_map(2, "Kafe", may), _fake_map(3, "Bank", short)]
    silent = KF.silent_players(maps)
    assert [(m.number, ws) for m, ws in silent] == [(2, ["Hotancold", "Kason"])]
    text = KF.silent_text(silent)
    assert "mapa 2 (Kafe): Hotancold e Kason" in text and "kills_linhas.npz" in text
    # os 5 sem nada: ou o feed não foi lido no mapa, ou o time todo trocou de tag
    empty = KF.silent_players([_fake_map(4, "Villa", [KF.RoundKills() for _ in range(12)])])
    assert [ws for _, ws in empty] == [list(KF.NAMES)]
    assert "mapa 4 (Villa): os 5" in KF.silent_text(empty) and "trocou de tag" in KF.silent_text(empty)


def test_deaths_completed_by_the_eliminated_team_do_not_hide_the_silent_player():
    """As mortes completadas pelo time eliminado (o banner, a mira do ícone do placar) vêm para os 5
    em todo round perdido assim: não são mortes lidas no feed e não escondem o aviso. Liquid 11/3
    Lair com os ícones lidos (4 rounds perdidos com a mira): sem nenhuma linha do Kason no feed,
    ele saía com 4 "mortes" e sem o aviso."""
    from r6rounds.banner import Reading
    from r6rounds.rounds import Detection, MatchMap, RoundEvent

    def death(who, t):
        return KF.Line(0, t, 4, [KF.Obs(t + 0.5 * i, 0, [(1.0, True, 0.0, False) if w == who else (0.0, False, 0.0, False)
                                                         for w in KF.NAMES], (0, False, 0, False)) for i in range(4)])

    rounds, lines = [], []
    for n in range(1, 13):
        t = 300.0 * n
        ev = RoundEvent(t_start=t, t_end=t + 3, round_no=n, result="L" if n % 2 else "W", how="", confidence=1.0,
                        readings=[Detection(t, Reading(n, "L" if n % 2 else "W", 0.9, f"ROUND {n}", "", "", None, ""))])
        ev.cause = "kills"                       # a mira: nos 6 perdidos, os 5 morreram
        rounds.append(ev)
        lines += [death(who, t - 60.0 + 5 * i) for i, who in enumerate(("Atom", "GMZ", "Hotancold", "Spiritz"))]
    match = MatchMap(1, rounds, "Lair")
    KF.decide([match], lines)
    assert all(ev.kills.wiped == ["Kason"] and "Kason" in ev.kills.died for ev in rounds if ev.result == "L")
    assert [(m.number, ws) for m, ws in KF.silent_players([match])] == [(1, ["Kason"])]
    # com as mortes dele lidas no feed, sem aviso
    KF.decide([match], lines + [death("Kason", 300.0 * n - 30.0) for n in range(1, 13)])
    assert KF.silent_players([match]) == []


def test_a_weak_death_on_one_tile_dates_a_death_of_the_eliminated_team():
    """SR 8/31 Bank round 4: o GMZ morreu com a grade mudando para 3 telas grandes, e a linha só foi
    lida numa delas, com 0,844 e o Atom em 2º (folga 0,089, abaixo de SINGLE_VICTIM). O round foi
    perdido com o time eliminado: o GMZ morreu, e a linha diz quando. O primeiro duelo era "Gomez
    OPD", não a morte seguinte (a do Hotancold, lida em 3 telas). Sem o time eliminado, ela não vale;
    e não dá outra hora para quem o feed já deu a morte."""
    from r6rounds.banner import Reading
    from r6rounds.rounds import Detection

    def weak(t, who="GMZ", v=0.844, second=0.755):
        names = [(v, True, 0.3, False) if w == who else (second if w == "Atom" else 0.3, False, 0.35, False)
                 for w in KF.NAMES]
        return KF.Line(9, t, 4, [KF.Obs(t + 0.5 * i, 0, names, (0.2, False, 0.2, False)) for i in range(4)])

    def lost(cause):
        ev = RoundEvent(t_start=900.0, t_end=903.0, round_no=4, result="L", how="", confidence=1.0,
                        readings=[Detection(900.0, Reading(4, "L", 0.9, "ROUND 4", "", "", None, ""))])
        ev.cause = cause
        return ev

    gmz = weak(772.0)
    hot = [_line(tile, 790.0, victim="Hotancold") for tile in range(3)]
    assert [e.who for e in KF.events([gmz] + hot, owners={})] == ["Hotancold"]
    assert [(e.who, e.wiped_only) for e in KF.events([gmz] + hot, owners={}, wiped=True)] == [
        ("GMZ", True), ("Hotancold", False)]
    for cause, opening in (("kills", ("Gomez", "OPD")), (None, ("Hotancold", "OPD"))):
        ev = lost(cause)
        KF.decide([MatchMap(1, [ev], name="Bank")], [gmz] + hot)
        assert ev.kills.opening == opening
    assert "GMZ" not in ev.kills.died                       # sem o time eliminado, nem a morte
    ev = lost("kills")
    KF.decide([MatchMap(1, [ev], name="Bank")], [gmz] + hot)
    assert ev.kills.died == set(KF.NAMES) and "GMZ" not in ev.kills.wiped
    # a folga abaixo de WIPED_VICTIM, ou a morte do GMZ já lida em outra hora: não vale
    for lines in ([weak(772.0, second=0.83)] + hot,
                  [gmz] + hot + [_line(tile, 800.0, victim="GMZ") for tile in range(3)]):
        ev = lost("kills")
        KF.decide([MatchMap(1, [ev], name="Bank")], lines)
        assert ev.kills.opening == ("Hotancold", "OPD")


def test_conferred_kills_lives_have_no_silent_player():
    """Nas lives de kills conferidas, ninguém sai com o aviso (nem perto: o menor é 8 por mapa)."""
    import gzip
    import json
    from pathlib import Path

    from r6rounds import readings

    cases = sorted((Path(__file__).parent / "kills_reais").glob("*.json.gz"))
    assert cases
    for case in cases:
        data = json.loads(gzip.decompress(case.read_bytes()))
        # o caso guarda só as linhas do mapa conferido
        maps = [m for m in readings.replay(data) if m.number == data["gabarito_kills"]["mapa"]]
        assert maps and KF.silent_players(maps) == [], case.name


def test_grid_lines_are_cropped_from_the_read_region():
    """Na grade, cada linha também vai recortada (da região lida, do mesmo tamanho em toda tela)
    para o kills_linhas.npz."""
    roi = np.zeros((92, 338), np.uint8)
    roi[40:60, 50:300] = np.arange(250, dtype=np.uint8)[None, :]
    feed = KF._TileFeed(0, (0, 0, 626, 352), [])
    feed.geo = (300, 110.0, 8.7)
    x0, y0 = 281, 49
    crop = feed._crop((roi, 1.0, None), 0, x0, y0)
    pad = KF.CROP_PAD
    assert crop.shape == (KF.ROW_H + 2 * pad, KF.CROP_LEFT + KF.CROP_RIGHT + 2 * pad)
    ry, rx = int(round(110.0 - 6)) - y0 - pad, 300 - KF.CROP_LEFT - x0 - pad
    want = np.zeros_like(crop)
    a0, c0 = max(0, ry), max(0, rx)
    a1, c1 = min(roi.shape[0], ry + crop.shape[0]), min(roi.shape[1], rx + crop.shape[1])
    want[a0 - ry:a1 - ry, c0 - rx:c1 - rx] = roi[a0:a1, c0:c1]
    assert np.array_equal(crop, want)


def test_grid_lines_keep_their_crops_through_calibration(monkeypatch):
    """Na grade, os quadros guardados até calibrar não levam uma cópia da região (o recorte sai
    dela mesma), e as linhas saem com os recortes do tamanho da grade."""
    monkeypatch.setattr(KF, "_text_rows", lambda roi, s, x0, y0: [(113, 400, 541, True)] * 6)
    tile = np.full((352, 626, 3), 20, np.uint8)
    rng = np.random.default_rng(5)
    for x in range(400, 538, 6):                       # "letras" na linha de baixo do feed
        if rng.random() < 0.8:
            tile[int(113.75 - 4):int(113.75 - 4) + 8, x:x + 4] = 255
    out = []
    feed = KF._TileFeed(0, (0, 0, 626, 352), out)
    roi, x0, y0, f, full = KF._roi(tile)
    assert f == 1.0 and full is roi
    for i in range(40):
        feed.frame(i / 2, roi, x0, y0, 626, (roi, 1.0, None))
        if i == 10:
            assert feed.prof is None and feed.buffer[-1][4][0] is None
    assert feed.prof is not None
    feed.end_segment()
    assert out and all(len(ln.crops) == len(KF.CROP_OBS) and ln.bar is None for ln in out)
    crop = out[0].crops[0]
    assert crop.shape == (KF.ROW_H + 2 * KF.CROP_PAD, KF.CROP_LEFT + KF.CROP_RIGHT + 2 * KF.CROP_PAD)
    assert crop.max() == 255 and (crop == 20).any()


# Linha colorida (ideia do analista, 18/12): o texto branco e, atrás de cada nome, uma caixinha na cor
# do time (no SSG 8/30, numa tela o adversário em vermelho e o nosso em azul). Na escala da grade
# (626 px): borda direita do feed em COLOR_XR, linha de baixo em COLOR_YB.
COLOR_XR, COLOR_YB, COLOR_P = 600, 110.75, 8.7
RED, BLUE = (40, 40, 200), (200, 90, 30)               # BGR
KILLER_BOX, VICTIM_BOX = (COLOR_XR - 190, COLOR_XR - 120), (COLOR_XR - 60, COLOR_XR - 2)


def _colored_tile(width: int, rows=(0,)) -> np.ndarray:
    """Tela 16:9 com a largura dada e, em cada linha do feed de ``rows`` (0 = a de baixo), o nome de
    quem matou numa caixinha vermelha e o de quem morreu numa azul, com "letras" brancas."""
    ref = np.full((352, 626, 3), 30, np.uint8)
    for j in rows:
        y = int(round(COLOR_YB - j * COLOR_P - 6))
        for (a, b), color in ((KILLER_BOX, RED), (VICTIM_BOX, BLUE)):
            ref[y + 1:y + KF.ROW_H - 1, a:b] = color
            for x in range(a + 3, b - 3, 5):
                ref[y + 3:y + KF.ROW_H - 3, x:x + 2] = 255
    if width == 626:
        return ref
    return cv2.resize(ref, (width, round(width * 352 / 626)), interpolation=cv2.INTER_NEAREST)


def _box_colors(color_crop: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """A cor média (BGR) das caixinhas de quem matou e de quem morreu no recorte em cores (a linha de baixo)."""
    left = COLOR_XR - KF.CROP_LEFT - KF.CROP_PAD           # a coluna 0 do recorte, na escala da grade
    s = color_crop.shape[1] / (KF.CROP_LEFT + KF.CROP_RIGHT + 2 * KF.CROP_PAD)
    mid = color_crop.shape[0] // 2

    def mean(box):
        a, b = int(round((box[0] - left) * s)) + 2, int(round((box[1] - left) * s)) - 2
        return color_crop[mid - 1:mid + 2, a:b].reshape(-1, 3).mean(axis=0)

    return mean(KILLER_BOX), mean(VICTIM_BOX)


@pytest.mark.parametrize("width", [626, 640, 958, 1916])
def test_each_line_is_also_cropped_in_color(width):
    """O recorte de cada linha também sai em cores, com COLOR_SCALE do tamanho do recorte em cinza e no
    mesmo lugar: na grade de 5 (626 px, lida como está), na de 6 (640 px) e na de 4 (958 px), da
    região em resolução cheia, e na tela cheia (1916 px). O recorte em cinza não muda."""
    tile = _colored_tile(width)
    roi, x0, y0, f, full = KF._roi(tile)
    color = KF.roi_color(tile)
    assert color.shape[:2] == full.shape and np.array_equal(KF.channel_min(color), full)
    feed = KF._TileFeed(0, (0, 0) + tile.shape[1::-1], [])
    feed.geo = (COLOR_XR, COLOR_YB, COLOR_P)
    plain = (full, f, None) if f < KF.NATIVE_MAX_F else (roi, 1.0, None)
    native = plain + (color, f)
    gray = feed._crop(native, 0, x0, y0)
    assert np.array_equal(gray, feed._crop(plain, 0, x0, y0))
    got = feed._crop_color(native, 0, x0, y0, gray.shape)
    assert got.shape == (*KF.color_shape(gray.shape), 3) and got.dtype == np.uint8
    assert KF.color_shape(gray.shape) == (round(gray.shape[0] * KF.COLOR_SCALE), round(gray.shape[1] * KF.COLOR_SCALE))
    killer, victim = _box_colors(got)
    assert killer[2] > killer[0] + 80 and victim[0] > victim[2] + 80          # vermelho e azul
    # no mesmo lugar do recorte em cinza (o mínimo dos 3 canais, reduzido): parecidos, e mais do que com
    # o recorte em cores 1 px para o lado
    small = cv2.blur(cv2.resize(gray, got.shape[1::-1], interpolation=cv2.INTER_AREA), (3, 3)).astype(np.float32)
    mins = cv2.blur(KF.channel_min(got), (3, 3)).astype(np.float32)
    corr = [np.corrcoef(np.roll(mins, d, axis=1).ravel(), small.ravel())[0, 1] for d in (-1, 0, 1)]
    assert corr[1] > 0.95 and corr[1] > max(corr[0], corr[2])
    # sem a região em cores (leitura antiga, imagem cinza): sem recorte em cores
    assert feed._crop_color(plain, 0, x0, y0, gray.shape) is None
    assert KF.roi_color(tile[..., 0]) is None


@pytest.mark.parametrize("width", [626, 1916])
def test_lines_keep_their_colors_through_calibration(monkeypatch, width):
    """Os quadros guardados até a régua da tela sair também dão o recorte em cores (a região já
    reduzida, em JPEG): as linhas do começo da live também têm a cor."""
    monkeypatch.setattr(KF, "_text_rows", lambda roi, s, x0, y0: [(113, 400, 541, True)] * 6)
    monkeypatch.setattr(KF, "measure", lambda found, width: (COLOR_XR, COLOR_YB))
    tile = _colored_tile(width)
    out = []
    feed = KF._TileFeed(0, (0, 0) + tile.shape[1::-1], out)
    roi, x0, y0, f, full = KF._roi(tile)
    color = KF.roi_color(tile)
    native = ((full, f, KF.bar_crop(tile)) if f < KF.NATIVE_MAX_F else (roi, 1.0, None)) + (color, f)
    for i in range(40):
        feed.frame(i / 2, roi, x0, y0, int(round(tile.shape[1] * f)), native)
        if i == 10:
            assert feed.prof is None and isinstance(feed.buffer[-1][4][3], np.ndarray)
    assert feed.prof is not None
    feed.end_segment()
    assert out and out[0].birth == 0.0
    for ln in out:
        assert len(ln.colors) == len(ln.crops)
        for gray, got in zip(ln.crops, ln.colors):
            assert got.shape == (*KF.color_shape(gray.shape), 3)
    killer, victim = _box_colors(out[0].colors[0])            # de um quadro guardado (JPEG)
    assert killer[2] > killer[0] + 80 and victim[0] > victim[2] + 80


def test_crops_file_keeps_the_color_of_each_crop(tmp_path):
    """No kills_linhas.npz, "cores" tem um recorte em cores por recorte em cinza, na mesma ordem
    (preto no que não tem cor); sem cor nenhuma, o campo não vai. Ida e volta pelo arquivo."""
    from r6rounds import feedocr
    from r6rounds import readings as R

    obs = [KF.Obs(10 + i / 2, 0, [(0.0, False, 0.0, False)] * 5, (0.0, False, 0.0, False)) for i in range(6)]
    gray = lambda v: np.full((19, 286), v, np.uint8)
    color = lambda v: np.full((*KF.color_shape((19, 286)), 3), v, np.uint8)
    search = KF.KillFeedSearch("x.mp4", max_height=1080, make_tracker=None)
    search.lines = [KF.Line(0, 10.0, 6, obs, [gray(1), gray(2)], colors=[color(5), color(6)]),
                    KF.Line(1, 20.0, 2, obs[:2], [gray(3)]),
                    KF.Line(0, 30.0, 6, obs, [gray(4), gray(7)], colors=[color(8), None])]
    got = KF.line_crops(search)
    assert got["cores"].shape == (5, *KF.color_shape((19, 286)), 3)
    assert [int(c[0, 0, 0]) for c in got["cores"]] == [5, 6, 0, 8, 0]
    assert list(got["linha"]) == [0, 0, 1, 2, 2]
    R.save(tmp_path, {"formato": 1, R.KILL_CROPS_KEY: got})
    back = R.load_kill_crops(tmp_path)
    assert set(back) == set(R.KILL_CROPS_FIELDS + R.KILL_COLOR_FIELDS)
    assert all(np.array_equal(back[k], got[k]) for k in back)
    # o filtro dos recortes tardios do OCR leva a cor junto
    back["obs"] = np.array([1, 3, 1, 1, 5], np.int32)
    kept = feedocr.keep_read(back, [[0, 1, "", 0.0]])
    assert list(kept["linha"]) == [0, 0, 1, 2] and [int(c[0, 0, 0]) for c in kept["cores"]] == [5, 6, 0, 8]
    for ln in search.lines:
        ln.colors = []
    assert "cores" not in KF.line_crops(search)


def _scored(tile, t, killers=None, victims=None, n=4):
    """Linha com as notas dadas: ``killers``/``victims`` = {nome: nota} (palavra inteira)."""
    names = []
    for w in KF.NAMES:
        a = list(LOW)
        if w in (victims or {}):
            a[0], a[1] = victims[w], True
        if w in (killers or {}):
            a[2], a[3] = killers[w], True
        names.append(tuple(a))
    obs = [KF.Obs(t + 0.5 * i, 0, list(names), (0.2, False, 0.2, False)) for i in range(min(n, KF.KEEP_OBS))]
    return KF.Line(tile, t, n, obs)


def _calibration_live(weak=0.80, tiles=(1, 2, 3)):
    """Fundo de uma live de grade: 12 kills de cada nome, vistas em todas as telas, a 0,92; na
    tela 2 o Kason fica mais apagado (``weak``; a 0,80 ainda conta como visto nela, senão viraria o
    dono da tela, ``you_owners``) e o GMZ quase igual aos outros (0,89)."""
    lines, t = [], 0.0
    for _ in range(12):
        for w in KF.NAMES:
            t += 10.0
            for tile in tiles:
                s = weak if (tile == 2 and w == "Kason") else 0.89 if (tile == 2 and w == "GMZ") else 0.92
                lines.append(_scored(tile, t, killers={w: s}))
    return lines


def test_calibration_raises_on_one_tile_the_name_that_scores_low_there():
    """Outlast 6/4: nas telas borradas o Kason pontuava pouco até nas linhas dele e era lido
    "Atom". A calibração, aprendida na própria live, sobe o nome que fica bem abaixo dos outros
    naquela tela (até CAL_MAX), igual como vítima e como quem matou; o resto não muda."""
    lines = _calibration_live()
    cal = KF.calibrate_names(lines)
    ki, gi = KF.NAMES.index("Kason"), KF.NAMES.index("GMZ")
    for ln, c in zip(lines, cal):
        for o, oc in zip(ln.obs, c.obs):
            for i, (a, b) in enumerate(zip(o.names, oc.names)):
                up = KF.NAMECAL_MAX if (ln.tile == 2 and i == ki) else 0.0       # 0,12 abaixo: sobe 0,10
                assert b[0] == pytest.approx(a[0] + up) and b[2] == pytest.approx(a[2] + up)
                assert b[1] == a[1] and b[3] == a[3]
    assert lines[0].obs[0].names[gi] == _calibration_live()[0].obs[0].names[gi]  # nada mexido no original
    # 0,08 abaixo sobe 0,08; menos que CAL_DEAD (o GMZ, 0,03) não sobe
    cal = KF.calibrate_names(_calibration_live(weak=0.84))
    tile2 = [c for c in cal if c.tile == 2]
    assert max(c.obs[0].names[ki][2] for c in tile2) == pytest.approx(0.92)
    assert max(c.obs[0].names[gi][2] for c in tile2) == pytest.approx(0.89)
    # poucas linhas na tela: não aprende nada
    few = _calibration_live()[:KF.NAMECAL_MIN_LINES]
    assert KF.calibrate_names(few) == few


def test_calibration_leaves_the_tile_owner_name_alone(monkeypatch):
    """O nome do dono da tela ('YOU') quase não aparece nela: a nota dele ali não diz nada."""
    lines = _calibration_live()
    monkeypatch.setattr(KF, "you_owners", lambda _lines: {2: "Kason"})
    assert all(a.obs == b.obs for a, b in zip(lines, KF.calibrate_names(lines)))


def test_calibration_only_changes_the_feed_lines_where_the_tiles_disagree():
    """A nota calibrada só vale na linha que as telas leram com nomes diferentes: lá, a tela 2
    (Kason apagado) passa a ler Kason, como a tela 1, e a maioria muda. Onde as telas concordam,
    nada muda; e a calibração nunca apaga uma leitura nem inventa TK (SSG 6/16 parte 2 Border
    round 1: o Kason subindo na tela 2 virava vítima da kill do Atom)."""
    base = _calibration_live()

    def run(extra):
        lines = base + extra
        old = [(e.kind, e.who) for e in KF.events(lines, owners={}) if e.t >= 2000]
        new = [(e.kind, e.who) for e in KF.events(lines, owners={}, calibrated=KF.calibrate_names(lines)) if e.t >= 2000]
        return old, new

    blurry = {"Atom": 0.70, "Kason": 0.66}
    # disputada: tela 1 lê Kason, telas 2 e 3 leem Atom; calibrada, a tela 2 lê Kason
    disputed = [_scored(1, 2000.0, killers={"Kason": 0.90}), _scored(2, 2000.0, killers=blurry),
                _scored(3, 2000.0, killers=blurry)]
    assert run(disputed) == ([("kill", "Atom")], [("kill", "Kason")])
    # as telas concordam (Atom nas duas): fica Atom
    agreed = [_scored(2, 2000.0, killers=blurry), _scored(3, 2000.0, killers=blurry)]
    assert run(agreed) == ([("kill", "Atom")], [("kill", "Atom")])
    # a nota calibrada tiraria a folga de quem matou (Atom 0,70 x Kason 0,62+0,10): não apaga
    close = {"Atom": 0.70, "Kason": 0.62}
    keep = [_scored(1, 2000.0, killers={"Spiritz": 0.90}), _scored(2, 2000.0, killers=close),
            _scored(3, 2000.0, killers=close)]
    old, new = run(keep)
    assert old == new
    # nem põe o Kason de vítima numa linha em que um nosso (Atom) matou: seria um TK
    tk = [_scored(1, 2000.0, killers={"Spiritz": 0.90}),
          _scored(2, 2000.0, killers={"Atom": 0.80}, victims={"Kason": 0.68}),
          _scored(3, 2000.0, killers={"Atom": 0.80})]
    old, new = run(tk)
    assert ("morte", "Kason") not in new and old == new


_BLINK_TILES = [(12, 180, 624, 350), (648, 180, 624, 350), (1284, 180, 624, 350)]


def _blink_video(monkeypatch, kind: str) -> list:
    """Vídeo falso de 3 telas (2 quadros por segundo, como a leitura): a da direita tem imagem até
    5 s; depois, ``kind`` = "pisca" (preta nos quadros lidos e com imagem 0,04 s depois, como a do
    Hotancold no 5F 7/7), "preta" (preta nos dois) ou "normal" (imagem sempre). Devolve as
    aberturas do vídeo: (início, fim) de cada uma."""
    from r6rounds import video

    opened = []

    def frame_at(t):
        frame = np.zeros((1080, 1920, 3), np.uint8)
        on_grid = abs(t * 2 - round(t * 2)) < 1e-6
        for i, (x, y, w, h) in enumerate(_BLINK_TILES):
            lit = i < 2 or t < 5 or kind == "normal" or (kind == "pisca" and not on_grid)
            if lit:
                frame[y:y + h, x:x + w] = 90 + 10 * i
        return frame

    def fake_iter(path, fps, *, start=None, end=None, max_height=1080, **kw):
        start = start or 0.0
        opened.append((round(start, 3), end))
        i = 0
        while end is None or start + i / fps < end - 1e-9:
            yield start + i / fps, frame_at(start + i / fps)
            i += 1

    monkeypatch.setattr(video, "iter_frames", fake_iter)
    return opened


class _NoCards:
    reads: list = []

    def look(self, *a, **k):
        pass


def test_a_blinking_tile_is_read_in_the_frame_right_after(monkeypatch):
    """Tela que pisca (5F 7/7 Bank r3, WC 7/1 Fortress r8): a transmissão do Hotancold alternava 4
    quadros de imagem e 2 pretos, e a leitura de 1 a cada 30 quadros caía sempre no preto. A tela
    sumia da grade por até 1,5 min, com as kills, as mortes e o plant dele. A tela já vista que fica
    preta no quadro lido é lida no quadro BLINK_S depois, se ali tem imagem, também depois que a grade
    deixou de achá-la; preta nos dois, fica como era; e numa live sem tela preta nada muda (o outro
    leitor do vídeo nem abre)."""
    from r6rounds.layout import LayoutTracker

    def run(kind, end=20.0):
        opened = _blink_video(monkeypatch, kind)
        search = KF.KillFeedSearch("x.mp4", max_height=1080, make_tracker=lambda fr: LayoutTracker(),
                                   log=lambda *a: None, cards=_NoCards())
        search.run([(0.0, end)])
        return search, opened, KF.to_readings(search)

    search, opened, data = run("pisca")
    right = next(f.index for f in search.feeds if f.first == (1286, 182, 620, 346))
    # a grade deixa de achar a tela aos 9,5 s (o brilho máximo dos 10 últimos quadros, todos pretos)
    # e ela continua lida até o fim, no quadro de depois: da tela ainda achada (5 a 9 s) e da perdida
    assert [p for p in data["presenca"] if p[0] == right] == [[right, 0.0, 19.5]]
    assert search.blinks == {right: 30} and data["pisca"] == {"quadros": {str(right): 30}, "leitor_aberto": 1}
    assert opened == [(0.0, 20.0), (5.04, 20.04)]
    # preta nos dois: depois de BLINK_MISS quadros, o outro leitor fecha e a tela descansa
    search, opened, data = run("preta")
    assert search.blinks == {} and "pisca" not in data
    assert [p for p in data["presenca"] if p[0] == right] == [[right, 0.0, 9.0]]
    assert opened == [(0.0, 20.0), (5.04, 20.04)]
    # preta por muito tempo: cada descanso é o dobro do anterior (30, 60, 120 s...), e o outro leitor
    # reabre 3 vezes em 6 min, não a cada 30 s (cada reabertura volta para um quadro-chave do vídeo)
    search, opened, data = run("preta", 400.0)
    assert search.blinks == {} and opened == [(0.0, 400.0), (5.04, 400.04), (37.54, 400.04), (100.04, 400.04),
                                              (222.54, 400.04)]
    # nenhuma tela preta: as mesmas leituras de antes, sem abrir o vídeo de novo
    search, opened, data = run("normal")
    assert opened == [(0.0, 20.0)] and search.blinks == {} and "pisca" not in data
    assert [p for p in data["presenca"] if p[0] == right] == [[right, 0.0, 19.5]]


# ---------------------------------------------------------------- linha renascida (REBORN_*)

def _reborn_case(case: str) -> list:
    """Linhas reais do feed da grade (sem as mensagens do jogo) de um trecho de live de treino, de
    ``data/feed_renascida.json.gz`` (o formato do leituras.json.gz)."""
    import gzip
    import json
    from pathlib import Path

    with gzip.open(Path(__file__).parent / "data" / "feed_renascida.json.gz", "rt", encoding="utf-8") as fh:
        return [KF.Line.from_dict(d) for d in json.load(fh)[case]]


def _feed_kills(case: str) -> list[tuple[float, str, int, bool, int]]:
    evs = KF.events(_reborn_case(case), owners={}, grid=True)
    # as kills de uma tela só que ficam para a conta do round (``needed_only``, CONTA-F) não contam aqui
    return [(e.t, e.who, e.count, e.reborn, e.copies) for e in evs
            if e.kind == "kill" and not e.order_only and not e.needed_only]


def test_a_reborn_line_is_the_same_kill():
    """JJ 12/11 Labs round 1 (gabarito: Kason 2 no round): a kill do Kason de 3440 subiu uma fileira, o
    rastreio a perdeu e ela "nasceu" de novo em 3442,5, logo depois da última vez que a anterior foi
    vista, sem as duas vivas juntas: é a mesma kill, e não conta (a 0.17.32 dava Kason 3)."""
    assert _feed_kills("jj_12_11_labs_r1") == [(3440.0, "Kason", 1, False, 0), (3442.5, "Kason", 1, True, 0)]


def test_two_kills_together_need_a_tile_showing_both_lines_alive():
    """SSG 5/21 Labs round 1 (gabarito: Atom 1): a kill do Atom renasceu em duas telas (2 linhas em
    cada), mas nenhuma tela mostrou as duas vivas ao mesmo tempo: uma kill, e a outra fica como cópia
    (``copies``). ELI 5/28 Consulate round 4: o GMZ matou 2 em 2 s e uma tela mostrou as duas linhas
    vivas juntas: as duas contam."""
    assert _feed_kills("ssg_5_21_labs_r1") == [(212.5, "Atom", 1, False, 1)]
    assert _feed_kills("eli_5_28_consulate_r4") == [(4225.0, "GMZ", 2, False, 0)]


def test_a_tile_seeing_the_line_late_is_a_copy_unless_its_own_line_was_already_there():
    """CAG 7/5 Fortress round 10 (perdido por eliminação): a tela 9 viu a kill do GMZ de 2695,5 atrasada
    (a linha dela que vinha antes era a morte do Atom) e ela sumiu junto com a das outras telas: cópia (a
    0.17.32 dava 5 kills do time num round perdido por eliminação). SSG 6/16 parte 1 Fortress round 9: a
    linha das telas 4 e 5 vem de um aviso de 5714,0, antes da kill do Spiritz (5716,0), e com a que veio logo
    depois passa da vida de uma linha; mas a 2ª acaba em 5721,0 com a das telas 2 e 3, nascida em 5716,0: é
    a mesma kill (``_same_end``; até a 0.17.52 contava como outra)."""
    cag = _feed_kills("cag_7_5_fortress_r10")
    assert [(t, who, reborn) for t, who, _, reborn, _ in cag] == [
        (2687.5, "GMZ", False), (2695.5, "GMZ", False), (2698.5, "GMZ", True)]
    assert _feed_kills("ssg_6_16_p1_fortress_r9") == [(5716.0, "Spiritz", 1, False, 0),
                                                     (5718.5, "Spiritz", 1, True, 0)]


def test_the_same_kill_on_tiles_that_lag_behind_is_one_kill():
    """Telas atrasadas (0.17.46): cada tela é a transmissão de um jogador, e as telas 3 e 4 chegam 2,5 s depois
    das outras (SSG 6/16 pt 2 Lair round 5, "Kason.100T -> Dream.SSG" às 7541 nas telas 11 e 12 e às 7543,5 nas
    10 e 13). A kill igual a uma contada até LAG_MAX_S antes, só em outras telas, com as telas da contada olhando o
    feed sem linha nova na hora dela, é a mesma linha atrasada (``reborn``: volta só no round que precisa dela).
    Uma 2ª kill de verdade entra também nas telas da 1ª, e as telas que já mostravam a 1ª têm as duas linhas."""
    def kills(lines):
        return [(e.t, e.who, e.reborn) for e in KF.events(lines, owners={}, grid=True) if e.kind == "kill"]

    first = [_line(tile, 100.0, killer="Kason", n=11) for tile in (0, 1, 2)]
    late = [_line(tile, 102.5, killer="Kason", n=11) for tile in (3, 4)]
    assert kills(first + late) == [(100.0, "Kason", False), (102.5, "Kason", True)]
    # a 2ª kill também nas telas da 1ª: duas kills
    again = [_line(tile, 102.5, killer="Kason", n=11) for tile in (0, 1, 2)]
    assert kills(first + late + again) == [(100.0, "Kason", False), (102.5, "Kason", False)]
    # as telas atrasadas já mostravam a 1ª kill (mesmo rótulo antes): a linha delas é outra kill
    shown = [_line(tile, 99.5, killer="Kason", n=11) for tile in (3, 4)]
    assert [r for _, _, r in kills(first + late + shown)] == [False, False]
    # depois de LAG_MAX_S, outra kill
    assert kills(first + [_line(tile, 104.5, killer="Kason", n=11) for tile in (3, 4)]) == [
        (100.0, "Kason", False), (104.5, "Kason", False)]


def test_reborn_kills_count_again_only_where_the_won_round_needs_them():
    """SSG 6/16 parte 2 Bank round 4 (ganho, sem motivo lido no banner nem ícone no placar): a kill do
    Spiritz de 693,5 renasceu numa tela, mas estava no lugar de outra kill dele que o feed só mostrou na
    fileira de cima; sem ela o round ganho fecha com 4. No round ganho por eliminação (ou sem nada que
    diga como acabou) com menos de 5 kills, a cópia volta a contar; no perdido, no ganho pelo objetivo e
    no que já tem 5, não."""
    from types import SimpleNamespace

    from r6rounds.cause import KILLS, OBJECTIVE

    evs = KF.events(_reborn_case("ssg_6_16_bank_r4"), owners={}, grid=True)
    reborn = [e for e in evs if e.reborn]
    assert [(e.t, e.who) for e in reborn] == [(693.5, "Spiritz")]
    rk = KF.RoundKills(kills={"GMZ": 2, "Spiritz": 2})
    won = SimpleNamespace(result="W", reason_text="", cause=None)
    assert KF._reborn_needed(won, rk, 1)
    assert KF._reborn_needed(SimpleNamespace(result="W", reason_text="", cause=KILLS), rk, 1)
    assert not KF._reborn_needed(SimpleNamespace(result="W", reason_text="", cause=OBJECTIVE), rk, 1)
    assert not KF._reborn_needed(SimpleNamespace(result="L", reason_text="", cause=KILLS), rk, 1)
    assert not KF._reborn_needed(won, KF.RoundKills(kills={"GMZ": 2, "Spiritz": 3}), 1)
    assert not KF._reborn_needed(won, rk, 2)       # passaria de 5


def test_decide_keeps_the_reborn_kill_only_in_the_won_round_that_needs_it():
    """O mesmo trecho (SSG 6/16 parte 2 Bank round 4, linhas de 688,5 a 699 s) pelo ``decide``: no round ganho sem
    nada que diga como acabou, a cópia de 693,5 volta (Spiritz 2 no trecho, como a 0.17.32); se o round
    fosse perdido, ela não contaria."""
    lines_ = _reborn_case("ssg_6_16_bank_r4")

    def kills(result):
        match = MatchMap(1, [_round(1, 700.0, result=result)], name="Bank")
        KF.decide([match], lines_)
        return dict(match.rounds[0].kills.kills)

    assert kills("W") == {"GMZ": 2, "Spiritz": 2}
    assert kills("L") == {"GMZ": 2, "Spiritz": 1}


# ---------------------------------------------------------------- fim do round na grade (LATE_S)

def _end_case(case: str) -> list:
    """Linhas reais do feed da grade (sem as mensagens do jogo) de um trecho de live de treino, de
    ``data/feed_fim_do_round.json.gz`` (o formato do leituras.json.gz)."""
    import gzip
    import json
    from pathlib import Path

    with gzip.open(Path(__file__).parent / "data" / "feed_fim_do_round.json.gz", "rt", encoding="utf-8") as fh:
        return [KF.Line.from_dict(d) for d in json.load(fh)[case]]


def _decided(lines_, rounds, cause="kills", single=False):
    """``decide`` com os rounds (número, banner, resultado) do mapa; o RoundKills do último."""
    evs = [_round(n, t, result=result, cause=cause) for n, t, result in rounds]
    KF.decide([MatchMap(1, evs, name="Clubhouse")], lines_, single=single)
    return evs[-1].kills


def test_a_line_found_again_after_the_banner_counts_in_the_round_that_ended():
    """C9 12/6 Clubhouse round 8 (banner 1818,5; gabarito: GMZ 1 kill): a kill do GMZ nasceu antes do banner,
    mas as telas só a acharam 3,5 s depois dele, já uma fileira acima: contava em nenhum round (a 0.17.32 dava
    GMZ 0). JJ 12/9 Clubhouse round 1 (perdido por eliminação): a morte do Spiritz, achada 3 s depois do banner,
    ganha a hora dela (ele saía só completado pela eliminação)."""
    rk = _decided(_end_case("c9_clubhouse_r8"), [(7, 1608.0, "L"), (8, 1818.5, "L")])
    assert rk.kills == {"Spiritz": 1, "Kason": 1, "GMZ": 1}
    assert [(e.t, e.kind, e.who) for e in rk.events if e.t > 1818.5] == [(1819.0, "morte", "GMZ"),
                                                                        (1822.0, "kill", "GMZ")]
    rk = _decided(_end_case("jj_clubhouse_r1"), [(1, 7119.5, "L")])
    assert (7122.5, "morte", "Spiritz") in [(e.t, e.kind, e.who) for e in rk.events]
    assert "Spiritz" not in rk.wiped and rk.died == set(KF.NAMES)


def test_the_lines_found_again_after_the_banner_confirmed_by_the_analyst():
    """SSG 6/16 pt 2, Bank (confirmados pelo analista em 19/12, sem gabarito na planilha): no round 3 o GMZ
    faz 2 kills (a 2ª só achada de novo depois do banner; a 0.17.32 dava 1) e no round 10 o GMZ morre (a
    0.17.32 o dava vivo)."""
    rk = _decided(_end_case("ssg_bank_r3"), [(2, 244.5, "L"), (3, 462.5, "W")])
    assert rk.kills == {"GMZ": 2, "Kason": 1, "Atom": 1} and rk.opening == ("Spiritz", "OPD")
    # a 2ª do GMZ vem da linha do banner: achada de novo depois dele (LATE) ou, desde a 0.17.48 (a kill numa tela só
    # nascida acima da fileira de baixo não conta sozinha, R1), pela ÚLTIMA-F; o resultado é o mesmo
    assert [(e.who, e.kind) for e in rk.events if e.late or e.last] == [("GMZ", "kill")]
    rk = _decided(_end_case("ssg_bank_r10"), [(9, 1830.5, "L"), (10, 2037.0, "W")])
    assert "GMZ" in rk.died
    assert ("GMZ", "morte") in [(e.who, e.kind) for e in rk.events if e.late]


def _row(line, pos):
    return KF.Line(line.tile, line.birth, line.seen, [KF.Obs(o.t, pos, o.names, o.you) for o in line.obs])


def test_only_an_old_line_after_the_banner_counts_and_only_once():
    """Depois do fim da janela (END_PAD_S) e até LATE_S depois do banner, só conta no round o evento com
    todas as linhas nascidas acima da fileira de baixo (a linha velha achada de novo); a linha nova na
    fileira de baixo é do round seguinte (ou de nenhum), e a mesma kill já contada no round não conta de novo.
    (A linha nova só conta no round que ainda precisa da última kill, R4: ver o teste seguinte.)"""
    def kills(lines_, cause="kills"):
        rk = _decided(lines_, [(1, 300.0, "W")], cause=cause)
        return rk.kills

    from r6rounds.cause import OBJECTIVE

    old = [_row(_line(tile, 303.0, killer="Atom"), 1) for tile in range(3)]
    new = [_line(tile, 303.0, killer="Atom") for tile in range(3)]
    before = [_line(tile, 298.0, killer="Atom") for tile in range(3)]
    assert kills(old) == {"Atom": 1}
    assert kills(new, OBJECTIVE) == {}      # ganho pelo objetivo: não precisa da última kill
    assert kills(before + old) == {"Atom": 1}
    assert kills([_row(_line(tile, 305.0, killer="Atom"), 1) for tile in range(3)]) == {}     # passou de LATE_S


def test_a_new_line_after_the_banner_counts_only_in_the_round_that_needs_the_last_kill():
    """R4: a kill aceita com linha nova na fileira de baixo, nascida depois da janela e até LATE_NEW_S depois do
    banner, conta no round ganho por eliminação que ainda não tem a última kill (soma < 5 e nenhuma kill contada
    no banner), como a do LATE (fora do primeiro duelo); não conta no round ganho pelo objetivo, nem no round
    perdido, nem depois de LATE_NEW_S, nem quando a última kill já foi lida, nem para quem já morreu, nem com o
    mesmo rótulo contado nos REBORN_S antes, nem além das 5 kills do round."""
    from r6rounds.cause import OBJECTIVE

    def kills(lines_, result="W", cause="kills"):
        return _decided(lines_, [(1, 300.0, result)], cause=cause)

    new = [_line(tile, 303.0, killer="Atom") for tile in range(3)]
    rk = kills(new)
    assert rk.kills == {"Atom": 1} and [e.late for e in rk.events] == [True] and rk.opening is None
    assert kills(new, cause=OBJECTIVE).kills == {}
    assert kills(new, result="L").kills == {}
    assert kills([_line(tile, 305.0, killer="Atom") for tile in range(3)]).kills == {}     # passou de LATE_NEW_S
    last = [_line(tile, 299.5, killer="Kason") for tile in range(3)]                       # a última já lida
    assert kills(last + new).kills == {"Kason": 1}
    dead = [_line(tile, 250.0, victim="Atom") for tile in range(3)]
    assert kills(dead + new).kills == {}
    again = [_line(tile, 297.0, killer="Atom") for tile in range(3)]                       # 6 s antes: rótulo igual
    assert kills(again + new).kills == {"Atom": 1}
    four = [_line(tile, 200.0 + 10.0 * i, killer="Kason") for i in range(4) for tile in range(3)]
    gmz = [_line(tile, 304.0, killer="GMZ") for tile in range(3)]
    assert kills(four + new + gmz).kills == {"Kason": 4, "Atom": 1}                       # no máximo as que faltam


def test_a_new_line_after_the_banner_is_not_counted_twice_with_its_late_copy():
    """R4 + LATE: a linha nova do Atom na fileira de baixo nas telas 0 a 2 e a mesma linha achada de novo, já
    subida (LATE), nas telas 3 e 4, 2 a 2,5 s depois. A kill conta uma vez só: com a do LATE no round, ele já não
    precisa da última kill (``_needs_last_kill``). A 0.17.34 em montagem dava Atom 2 (revisão de 19/12)."""
    three = [_line(tile, 200.0 + 10.0 * i, killer="Kason") for i in range(3) for tile in range(3)]
    for lag in (2.0, 2.5):
        new = [_line(tile, 302.0, killer="Atom") for tile in range(3)]
        old = [_row(_line(tile, 302.0 + lag, killer="Atom"), 1) for tile in (3, 4)]
        rk = _decided(three + new + old, [(1, 300.0, "W")])
        assert rk.kills == {"Kason": 3, "Atom": 1}, lag
        assert [e.who for e in rk.events if e.t > 290] == ["Atom"]


def test_a_new_line_after_the_banner_in_a_real_round():
    """R4, SSG 6/16 pt 2 Bank r10 (banner 2037; ganho por eliminação, a 0.17.33 dava GMZ 1, Kason 1): a última kill,
    "SpiriTz.100T -> Gity.SSG" nos recortes das telas 10, 12 e 13, nasce 2 s depois do banner na fileira de baixo e
    conta no round (com a morte do GMZ achada de novo, LATE), sem mexer no primeiro duelo."""
    rk = _decided(_end_case("ssg_bank_r10"), [(9, 1830.5, "L"), (10, 2037.0, "W")])
    assert rk.kills == {"GMZ": 1, "Kason": 1, "Spiritz": 1}
    assert [(e.t, e.who) for e in rk.events if e.late and e.kind == "kill" and not e.old_lines] == [(2039.0, "Spiritz")]
    first = rk.first_event()
    assert not first.late and first.t < 2037.0


def test_a_line_found_again_after_the_banner_is_not_the_opening_duel():
    """A hora do evento achado depois do banner é a de quando a tela o achou de novo, não a de quando ele
    nasceu: ele conta como kill (ou morte), mas o primeiro duelo fica o mesmo de quando ele ficava fora do
    round. Um relâmpago (2 quadros) continua o primeiro duelo do round que só tem ele; o round sem outra linha
    fica sem primeiro duelo."""
    flash = [_line(tile, 200.0, victim="Kason", n=2) for tile in range(3)]
    old = [_row(_line(tile, 303.0, killer="Atom"), 1) for tile in range(3)]
    rk = _decided(flash, [(1, 300.0, "W")])
    assert rk.opening == ("Kason", KF.OPD)
    rk = _decided(flash + old, [(1, 300.0, "W")])
    assert rk.kills == {"Atom": 1} and rk.died == {"Kason"}
    assert [e.late for e in rk.events] == [False, True]
    assert rk.opening == ("Kason", KF.OPD)
    rk = _decided(old, [(1, 300.0, "W")])
    assert rk.kills == {"Atom": 1} and rk.opening is None
    # C9 12/6 Clubhouse round 8: a kill do GMZ achada 3,5 s depois do banner não mexe no primeiro duelo
    lines_ = _end_case("c9_clubhouse_r8")
    rk = _decided(lines_, [(7, 1608.0, "L"), (8, 1818.5, "L")])
    assert [(e.who, e.kind) for e in rk.events if e.late] == [("GMZ", "kill")]
    first = rk.first_event()
    assert not first.late and first.t < 1818.5


def test_the_line_found_again_after_the_banner_is_only_for_the_grid():
    """Na tela única nenhum evento é a linha velha achada de novo (``FeedEvent.old_lines``): a janela do
    round já vai até END_PAD_SINGLE_S depois do banner, e a linha conta uma vez, pela janela."""
    old = [_row(_line(tile, 303.0, killer="Atom"), 1) for tile in range(3)]
    assert [e.old_lines for e in KF.events(old, owners={}, grid=True)] == [True]
    assert [e.old_lines for e in KF.events(old, owners={}, grid=False)] == [False]
    rk = _decided(old, [(1, 300.0, "W")], single=True)
    assert rk.kills == {"Atom": 1} and not any(e.late for e in rk.events)


def test_the_labeled_reading_only_completes_the_round():
    """A leitura com os nicks aprendidos (``feedalt.extra_events``) só completa o round (``_add_extra``): a kill sem
    kill nossa a até 1,5 s (a mesma linha lida com outro nome fica de fora: o Atom.100T lido como Spiritz), de quem
    estava vivo; a morte de quem ainda não morreu, que não vira o primeiro duelo. Nada do que já estava sai."""
    def fe(t, kind, who):
        return KF.FeedEvent(t, kind, who, 1, 2)

    rk = KF.RoundKills(kills={"Atom": 1}, events=[fe(100.0, "kill", "Atom")])
    extra = [fe(90.0, "morte", "GMZ"), fe(100.5, "kill", "Spiritz"), fe(110.0, "kill", "Kason"),
             fe(130.0, "kill", "GMZ"), fe(104.0, "morte", "Kason")]
    assert KF._add_extra(rk, extra)
    assert rk.kills == {"Atom": 1, "Kason": 1}
    assert rk.died == {"GMZ"}                    # o Kason tem kill depois da morte lida: fica vivo
    rk.events.sort(key=lambda e: (e.t, e.kind, e.who))
    assert rk.opening == ("Atom", "OPK")         # a morte do GMZ em 90 não é o primeiro duelo
    full = KF.RoundKills(kills={w: 1 for w in KF.NAMES}, events=[fe(10.0 * k, "kill", w) for k, w in enumerate(KF.NAMES)])
    assert not KF._add_extra(full, [fe(200.0, "kill", "Atom")])      # já tem as 5 kills do round


# ---------------------------------------------------------------- 0.17.47: kill dupla, fogo amigo, pausa, morte dos ícones

def _net(line, killer=None, victim=None, k=0.6, v=0.6):
    """A média da rede na linha (``Line.net_p``: quem matou e vítima, na ordem de NAMES)."""
    p = [0.02] * (2 * len(KF.NAMES))
    if killer:
        p[KF.NAMES.index(killer)] = k
    if victim:
        p[len(KF.NAMES) + KF.NAMES.index(victim)] = v
    line.net_p = p
    return line


def test_two_kills_of_the_same_player_in_one_group_count_two():
    """WC 5/22 Labs round 11: "GMZ -> kanzen" e, 1,5 s depois, "GMZ -> Bad04". As duas linhas caem no mesmo grupo e
    o rastreio das outras telas toma a 2ª pela 1ª: o grupo dava 1 kill. Duas telas mostrando as duas linhas vivas
    juntas (a 2ª sem rótulo, com a rede dando o GMZ) fazem 2 kills (``_double``)."""
    def kills(lines):
        return [(e.who, e.count) for e in KF.events(lines, owners={}, grid=True) if e.kind == "kill"]

    first = [_line(tile, 100.0, killer="GMZ", n=11) for tile in range(3)]
    second = [_line(0, 101.5, killer="GMZ", n=11), _net(_line(1, 101.5, n=11), killer="GMZ")]
    assert kills(first + second) == [("GMZ", 2)]
    # uma tela só mostrando as duas: 1 kill
    assert kills(first + second[:1]) == [("GMZ", 1)]
    # a rede não dá o GMZ na 2ª linha da tela 1: 1 kill
    assert kills(first + second[:1] + [_net(_line(1, 101.5, n=11), killer="GMZ", k=0.30)]) == [("GMZ", 1)]


def test_the_older_kill_pushed_up_is_not_a_second_kill():
    """FaZe 5/3 Labs round 10: a kill do Kason de 8585,5, subida para a fileira 1 quando a nova entrou (8588,5), foi
    vista pelo rastreio como linha nova e fazia a nova (8589,0) contar 2 (``_pushed``)."""
    def kills(lines):
        return [(e.t, e.who, e.count) for e in KF.events(lines, owners={}, grid=True) if e.kind == "kill"]

    old = [_line(tile, 95.0, killer="Kason", n=10) for tile in range(3)]          # vista até 99,5
    new = [_line(tile, 100.0, killer="Kason", n=11) for tile in range(3)]
    pushed = []
    for tile in (0, 1):
        ln = _net(_line(tile, 99.5, n=11), killer="Kason", k=0.5)
        ln.obs = [KF.Obs(o.t, 1, o.names, o.you) for o in ln.obs]                  # nasce na fileira 1
        pushed.append(ln)
    assert kills(old + new + pushed) == [(95.0, "Kason", 1), (100.0, "Kason", 1)]
    # nascida na fileira de baixo, ela é outra linha: 2 kills
    below = [_net(_line(tile, 99.5, n=11), killer="Kason", k=0.5) for tile in (0, 1)]
    assert [c for _, _, c in kills(old + new + below)] == [1, 2]


def test_a_line_that_blinks_behind_a_game_message_is_not_a_second_kill():
    """Tryout 5/5 Border round 9: a kill do Kason atrás do "DROPPED THE DEFUSER" some e volta nas telas 1 e 3; o
    rastreio abre outra linha nos quadros que faltam na primeira, e a kill contava 2 (6 kills no round)."""
    def kills(lines):
        return [(e.who, e.count) for e in KF.events(lines, owners={}, grid=True) if e.kind == "kill"]

    def shown():                                   # a tela 2 mostra a linha um quadro depois
        return [_line(tile, 100.0 + 0.5 * (tile == 2), killer="Kason", n=11) for tile in range(3)]

    whole = shown()
    blink = [_net(_line(tile, 101.0, n=2), killer="Kason") for tile in (0, 1)]
    for ln in whole[:2]:
        ln.obs = [o for o in ln.obs if o.t not in (101.0, 101.5)]
        ln.seen = len(ln.obs)
    assert kills(whole + blink) == [("Kason", 1)]
    # as duas vistas nos mesmos quadros são duas linhas do feed: 2 kills
    assert kills(shown() + blink) == [("Kason", 2)]


def _pushed_by_a_death(old_n, at):
    """O Spiritz mata em 95,0 (a linha dura ``old_n`` quadros); a linha dele que nasce em ``at`` já na fileira 1, só a
    rede lê, com a morte dele logo embaixo."""
    out = []
    for tile in range(3):
        ln = _net(_line(tile, at, n=11), killer="Spiritz", k=0.95)
        ln.obs = [KF.Obs(o.t, 1, o.names, o.you) for o in ln.obs]
        alt = _line(tile, at, killer="Spiritz", n=11)
        ln.alt, ln.alt_net = [KF.Obs(o.t, 1, o.names, o.you) for o in alt.obs], True
        out += [_line(tile, 95.0, killer="Spiritz", n=old_n), ln, _line(tile, at + 0.5, victim="Spiritz", n=11)]
    return [(e.t, e.kind) for e in KF.events(out, owners={}, grid=True) if not e.reborn and not e.needed_only]


def test_the_line_born_when_the_other_ended_its_life_is_another_kill():
    """SSG 6/16 pt 2 Bank round 7: "SpiriTz.100T -> Gilty.SSG" viveu a vida inteira e, no quadro em que ela sumiu,
    "SpiriTz.100T -> Reid.SSG" entrou, já subida pela morte dele. Cada uma viveu inteira: são duas kills, e não a
    velha achada de novo."""
    assert _pushed_by_a_death(11, 100.5) == [(95.0, "kill"), (100.5, "kill"), (101.0, "morte")]
    # a velha que sumiu cedo, achada de novo no quadro seguinte: a mesma kill
    old, again = _line(0, 95.0, killer="Spiritz", n=4), _line(0, 97.0, killer="Spiritz", n=6)
    again.obs = [KF.Obs(o.t, 1, o.names, o.you) for o in again.obs]
    assert KF._refound(again, [old]) and not KF._another(again, old)
    # a velha empurrada no fim da vida (SCARZ 5/27 Lair round 12) e a da tela que trava (DZ Acad 6/11 Bank round 10)
    for old_n, new_n in ((10, 4), (8, 9)):
        old = _line(0, 95.0, killer="Spiritz", n=old_n)
        assert not KF._another(_line(0, 95.0 + old_n / 2, killer="Spiritz", n=new_n), old)


def test_the_friendly_fire_side_is_read_on_the_line_with_most_tiles():
    """O lado pela cor da kill (``_event_sides``) vem da linha física do evento com mais linhas dele, não da 1ª:
    no CAG 11/4 Villa round 12, a kill do Spiritz (5 telas, lado +1) tinha numa tela a morte do Hotancold de 1,5 s
    antes lida "Spiritz" (lado perto de 0), e a kill caía como fogo amigo."""
    early = _line(0, 100.0, killer="Spiritz", n=11)
    early.side_apart = 0.02
    kill = [_line(tile, 101.5, killer="Spiritz", n=11) for tile in range(5)]
    for ln in kill:
        ln.side_apart = 1.0
    fe = KF.FeedEvent(100.0, "kill", "Spiritz", 1, 5, lines=tuple([early] + kill))
    sd = KF._event_sides(fe, KF._apart_index([early] + kill))
    assert len(sd) == 5 and min(sd) > 0.9
    # todas as linhas na mesma hora e com as duas caixinhas da mesma cor: fogo amigo
    tk = [_line(tile, 100.0, killer="Atom", n=11) for tile in range(3)]
    for ln in tk:
        ln.side_apart = 0.03
    sd = KF._event_sides(KF.FeedEvent(100.0, "kill", "Atom", 1, 3, lines=tuple(tk)), KF._apart_index(tk))
    assert len(sd) >= KF.SAME_TEAM_TILES and max(abs(x) for x in sd) < KF.SAME_TEAM_CUT


def test_a_long_pause_between_rounds_starts_the_window_at_the_intro():
    """WC 5/22 Clubhouse round 3: banner do round 2 em 540, pausa, tela de abertura do round 3 em 1167. A linha de
    641,0, no meio da pausa, virava o 1º duelo do round 3. A janela começa na abertura quando ela dá o começo mais
    tarde que os 75 s depois do banner; sem pausa, nada muda."""
    rounds = [_round(1, 300.0), _round(2, 540.0), _round(3, 1379.0), _round(4, 1604.0)]
    match = MatchMap(1, rounds, name="Clubhouse", intro_times={3: 1167.0, 4: 1392.5})
    win = {ev.round_no: (lo, q) for ev, lo, _, q in KF._windows([match])}
    assert win[3] == (1162.0, KF.QUIET_INTRO_S)
    assert win[4] == (1382.0, KF.QUIET_S)            # abertura 13 s depois do banner: os 75 s do banner valem
    lines = [_line(tile, 641.0, victim="GMZ") for tile in range(3)]
    lines += [_line(tile, 1257.0, killer="Hotancold") for tile in range(3)]
    KF.decide([match], lines)
    assert match.rounds[2].kills.opening == ("Hotancold", "OPK")


def test_a_death_known_only_from_the_icon_takes_its_line_from_the_net():
    """Round perdido por eliminação com a morte do Kason só pelo ícone (``wiped``): (a) Tryout 5/7 Fortress round 11,
    a linha "-> Kason" lida "Atom" pelos moldes, com a rede dando o Kason (0,92/0,67/0,59), vira a morte do Kason;
    (b) FaZe 5/3 Labs round 8, a linha "soulz1.FaZe -> Kason.SSG" (rede 0,43 e 0,69) fora de evento, meio segundo
    antes da kill do Spiritz, só ordena o 1º duelo. As mortes do round não mudam."""
    def fe(t, kind, who, lines):
        return KF.FeedEvent(t, kind, who, 1, len(lines), lines=tuple(lines))

    lines = [_net(_line(tile, 100.0, n=11), victim="Kason", v=0.75) for tile in range(3)]
    rk = KF.RoundKills(died=set(KF.NAMES), events=[fe(100.0, "morte", "Atom", lines[:2]),
                                                   fe(150.0, "morte", "Atom", [_line(0, 150.0, n=11)])])
    rk.wiped = ["Kason"]
    KF._wiped_lines(rk, lines)
    assert [(e.t, e.who) for e in rk.events] == [(100.0, "Kason"), (150.0, "Atom")] and rk.wiped == []
    assert rk.opening == ("Kason", "OPD")
    # a rede sem folga sobre o nome do evento: fica
    weak = [_net(_line(tile, 100.0, n=11), victim="Kason", v=0.55) for tile in range(3)]
    for ln in weak:
        ln.net_p[len(KF.NAMES) + KF.NAMES.index("Atom")] = 0.40
    rk = KF.RoundKills(died=set(KF.NAMES), events=[fe(100.0, "morte", "Atom", weak[:2])])
    rk.wiped = ["Kason"]
    KF._wiped_lines(rk, weak)
    assert rk.events[0].who == "Atom"
    # (b) a linha antes do 1º evento
    early = [_net(_line(tile, 100.0, n=11), victim="Kason", v=0.55) for tile in (0, 3)]
    kill = [_line(tile, 100.5, killer="Spiritz", n=11) for tile in range(5)]
    rk = KF.RoundKills(kills={"Spiritz": 1}, died=set(KF.NAMES), events=[fe(100.5, "kill", "Spiritz", kill)])
    rk.wiped = ["Kason"]
    KF._wiped_lines(rk, early + kill)
    assert rk.opening == ("Kason", "OPD") and rk.kills == {"Spiritz": 1}
    # com um nosso como quem matou na rede (fogo amigo ou outra kill nossa), não
    ff = [_net(_line(tile, 100.0, n=11), killer="GMZ", victim="Kason", k=0.5, v=0.55) for tile in (0, 3)]
    rk = KF.RoundKills(kills={"Spiritz": 1}, died=set(KF.NAMES), events=[fe(100.5, "kill", "Spiritz", kill)])
    rk.wiped = ["Kason"]
    KF._wiped_lines(rk, ff + kill)
    assert rk.opening == ("Spiritz", "OPK")


def _up(ln, pos=1):
    """A linha nascida acima da fileira de baixo (``pos``)."""
    ln.obs = [KF.Obs(o.t, pos, o.names, o.you) for o in ln.obs]
    return ln


def test_the_net_reading_our_death_or_another_killer_vetoes_a_weak_kill():
    """F1/F3/F4: a leitura fraca "fulano matou" dos moldes não vale numa linha que a rede lê como morte nossa (FaZe 5/3
    Labs round 12: a morte do Kason subida para a fileira 1 lida "Spiritz matou") nem numa em que a rede dá, com folga,
    outro nosso como quem matou (FaZe 5/3 Chalet round 11: a kill do Kason lida "GMZ")."""
    death = _net(_line(0, 100.0, n=11), victim="Atom", v=0.8)
    assert KF._net_says_death(death, ("kill", "Spiritz"))
    other = _net(_line(0, 100.0, n=11), killer="Kason", k=0.85)
    assert KF._net_says_death(other, ("kill", "GMZ"))
    same = _net(_line(0, 100.0, n=11), killer="GMZ", k=0.85)
    assert not KF._net_says_death(same, ("kill", "GMZ"))
    assert not KF._net_says_death(_line(0, 100.0, n=11), ("kill", "GMZ"))        # sem a rede, nada muda


def test_a_sharp_kill_on_one_tile_also_needs_the_net_on_the_same_name():
    """G1: a kill numa tela só, com os moldes em SINGLE_KILLER sem a folga, vale com a rede dando o mesmo nome na frente
    com feedalt.NET_LINE_SURE (SSG 5/20 Clubhouse round 3: Atom 0,786 com folga 0,1497, rede 0,85)."""
    assert KF._net_names(_net(_line(0, 100.0, n=11), killer="Atom", k=0.85), "Atom")
    assert not KF._net_names(_net(_line(0, 100.0, n=11), killer="Atom", k=0.60), "Atom")
    assert not KF._net_names(_net(_line(0, 100.0, n=11), killer="GMZ", k=0.85), "Atom")


def test_a_kill_on_one_tile_born_above_the_bottom_row_only_completes_the_round():
    """R1: a kill numa tela só com todas as linhas nascidas acima da fileira de baixo não é linha nova (a velha achada de
    novo, ou um recorte fora do feed: Tryout 5/5 Fortress round 11, retratos da escolha de operador lidos "Hotancold"):
    fica só para completar a conta (``needed_only``). Entrando junto com uma linha nova embaixo, na mesma tela, é linha
    nova (FaZe 5/3 Labs round 9: a kill do Kason na fileira 1 junto com a do Atom)."""
    def hot(lines):
        return [e.needed_only for e in KF.events(lines, owners={}, grid=True) if e.who == "Hotancold" and e.kind == "kill"]

    base = [_line(tile, 100.0, killer="Atom", n=11) for tile in range(3)]
    old = _up(_line(3, 130.0, killer="Hotancold", n=11))
    assert hot(base + [old]) == [True]
    # entrou junto com a kill do Spiritz embaixo, na mesma tela
    new = [_line(tile, 130.0, killer="Spiritz", n=11) for tile in range(4)]
    assert hot(base + new + [_up(_line(3, 130.0, killer="Hotancold", n=11))]) == [False]
    # a kill numa tela só de quem tem a morte lida em 2 telas na mesma hora: a morte lida ao contrário
    dead = [_line(tile, 130.0, victim="Hotancold", n=11) for tile in range(2)]
    assert hot(base + dead + [_line(3, 130.0, killer="Hotancold", n=11)]) in ([], [True])
    assert KF._death_seen([(_line(3, 130.0, killer="Hotancold", n=11), None)], [(ln, None) for ln in dead])


def test_a_track_following_the_bottom_row_is_not_a_second_kill_line():
    """R6: a trilha vista mais que a vida de uma linha, com a rede lendo mal o nome, seguiu a fileira de baixo com
    outras linhas passando e não conta como 2ª linha da kill (DZ 12/10 Kafe round 9: GMZ 0,55 em 15 quadros)."""
    zombie = _net(_line(0, 100.0, killer="GMZ", n=15), killer="GMZ", k=0.55)
    real = _net(_up(_line(0, 102.0, killer="GMZ", n=10)), killer="GMZ", k=0.94)
    assert KF._tile_lines([zombie, real], "GMZ") == 1
    sure = _net(_line(0, 100.0, killer="GMZ", n=15), killer="GMZ", k=0.95)
    assert KF._tile_lines([sure, real], "GMZ") == 2
