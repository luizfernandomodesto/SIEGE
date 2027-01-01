"""As contas novas da conferência (``conferencia_contas``, o grupo 4 das regras): para cada regra, um round que acende,
um que não acende e a borda do limiar. Os rounds são montados à mão; os vídeos e os nomes de adversário são inventados.

As contas só marcam: o teste da pureza guarda que nada dos rounds muda, e nenhum texto pode virar "?" de kills no envio
(``oficial._UNSURE_RE``)."""

from __future__ import annotations

import pickle
import re
from collections import Counter
from pathlib import Path

import pytest

from r6rounds import conferencia as C
from r6rounds import conferencia_contas as CC
from r6rounds import killfeed as KF
from r6rounds.bans import MapBans
from r6rounds.conferencia import CONFERIR, DUVIDA, SABER
from r6rounds.momentos import DEATH, KILL, PLANT, THEIRS, Moment
from r6rounds.releitura import Fix, Row
from r6rounds.rounds import MatchMap, RoundEvent, ScoreObs
from r6rounds.video import VideoSource

VIDEO = "abcDEF_123-"
URL = f"https://www.youtube.com/watch?v={VIDEO}&t=%ds"
LINK = re.compile(r"https://www\.youtube\.com/watch\?v=[A-Za-z0-9_-]{11}&t=([1-9]\d*)s")
GRUPO_4 = C.do_grupo(4)
SALA = "(Villa) Aviator / Games"
OUTRA_SALA = "(Villa) Dining / Kitchen"


def _round(n, t, result="W", **more):
    """O round ``n`` com o banner em ``t``."""
    return RoundEvent(t, t + 2.0, n, result, "texto", 0.9, **more)


def _match(rounds, number=1, name="Villa", screens=(), **more):
    """Um mapa com os rounds dados e as telas "ROUND N" (N, segundo): o round N começa 1 s antes da tela dele."""
    scores = [ScoreObs(t + d, 0, 0, tile=tile, kind="intro") for _, t in screens for d, tile in ((0.0, 0), (0.5, 1))]
    return MatchMap(number, list(rounds), name, intro_rounds={n for n, _ in screens},
                    intro_times={n: t + 0.5 for n, t in screens}, scores=scores, **more)


def _source(video_id=VIDEO):
    return VideoSource(path=Path("v.mp4"), title="Fulanos 7/1", video_id=video_id, date="2025-07-01")


def _kill(who, t, clock="?", opp="Fulano.XYZ"):
    return Moment(who, KILL, clock, t, "", opp)


def _morte(who, t, clock="?", opp="Beltrano.XYZ"):
    return Moment(who, DEATH, clock, t, "", opp)


def _plant(who, t, clock="?"):
    return Moment(who, PLANT, clock, t)


def _rk(*moments, events=(), **more):
    """As kills de um round pelos lances dele: uma kill por lance de kill e uma morte por lance de morte."""
    kills = Counter(m.who for m in moments if m.kind == KILL)
    return KF.RoundKills(dict(kills), {m.who for m in moments if m.kind == DEATH}, list(events), moments=list(moments), **more)


def _linha(tile, t, lado):
    return KF.Line(tile, t, 6, [], side_apart=lado)


def _feed(kind, who, t, tiles=3, **more):
    return KF.FeedEvent(t, kind, who, 1, tiles, {tile: (t, 0) for tile in range(tiles)}, **more)


def _saida(who, t):
    """Quem saiu da partida, como ``killfeed.apply_left`` grava: a morte sem linha do feed."""
    return KF.FeedEvent(t, "morte", who, 1, 1, {}, last=True)


def _um(rk, t=500.0, result="W", **more):
    """Um mapa com o round 2 montado à mão (o 1 só ocupa o lugar): a tela "ROUND 2" aparece 100 s antes do banner, e o
    round começa 1 s antes dela."""
    return [_match([_round(1, t - 150.0), _round(2, t, result, kills=rk, **more)], screens=[(2, t - 100.0)])]


def _inicio(maps, n, mapa=0):
    """O ponto ``round`` (o começo) do round ``n`` do mapa."""
    v = C.Video(maps, _source())
    return v.inicio(v.rounds(maps[mapa])[n - 1])


def _acha(regra, maps, source=None):
    return C.conferir(maps, source or _source(), regras=[regra], estrito=True)


def _motivos(regra, maps):
    return [a.motivo for a in _acha(regra, maps)]


# --------------------------------------------------------------------------
# O registro
# --------------------------------------------------------------------------

def test_every_rule_of_group_4_has_a_count():
    assert len(GRUPO_4) == 38 and set(GRUPO_4) <= set(C.registradas())
    for regra in GRUPO_4:
        assert C._CONTAS[regra].__module__ == CC.__name__, regra
    assert [regra for regra in GRUPO_4 if C.REGRAS[regra].nivel == DUVIDA] == []


def test_an_empty_video_and_rounds_without_kills_light_nothing():
    assert C.conferir([], None, regras=GRUPO_4, estrito=True) == []
    maps = [_match([_round(1, 300.0), _round(2, 520.0, "L"), RoundEvent(0.0, 0.0, 3, "?", "placar", 0.5, placeholder=True),
                    RoundEvent(0.0, 0.0, 4, "?", "placar", 0.5, before_recording=True)])]
    assert C.conferir(maps, _source(), regras=GRUPO_4, estrito=True) == []
    assert C.conferir(_um(KF.RoundKills()), _source(), regras=GRUPO_4, estrito=True) == []


# --------------------------------------------------------------------------
# Kills
# --------------------------------------------------------------------------

def test_kill_after_the_player_died():
    """A linha da kill mal lida (nenhum evento nítido em duas telas): conferir."""
    maps = _um(_rk(_morte("GMZ", 400.0, "2:10"), _kill("GMZ", 409.0, "2:01"), _kill("Atom", 430.0, "1:40")))
    (a,) = _acha("kill_depois_de_morto", maps)
    assert a.motivo == ("GMZ morreu às 2:10 e tem uma kill às 2:01 (9 s depois): pode ser um gadget que ficou, mas a linha foi "
                        "mal lida: a kill pode ser de outro ou a morte ser falsa.")
    assert (a.nivel, a.campos, a.celula, a.jogador, a.mapa, a.round) == (CONFERIR, ("kills",), "Kills", "GMZ", 1, 2)
    assert (a.t, a.link) == (409.0, URL % 404)                        # (o lance da kill, 5 s antes)


def test_kill_after_death_well_read_is_only_for_information():
    """O jogador morto ainda pode matar com um gadget: a kill nítida, em duas telas e com o nome do adversário, desce."""
    def nivel(opp="Fulano.XYZ", tiles=4, clear=True, mais=(), eventos=()):
        maps = _um(_rk(_morte("GMZ", 400.0, "2:10"), _kill("GMZ", 409.0, "2:01", opp), *mais,
                       events=[_feed("kill", "GMZ", 409.0, tiles=tiles, clear=clear), *eventos]))
        (a,) = _acha("kill_depois_de_morto", maps)
        return a.nivel

    assert nivel() == SABER
    assert nivel(tiles=2) == SABER
    assert nivel(tiles=1) == nivel(clear=False) == nivel(opp="?") == nivel(opp="") == CONFERIR
    # duas kills depois da morte, uma delas mal lida
    fraca = _kill("GMZ", 415.0, "1:55")
    assert nivel(mais=[fraca], eventos=[_feed("kill", "GMZ", 415.0, tiles=1)]) == CONFERIR
    assert nivel(mais=[fraca], eventos=[_feed("kill", "GMZ", 415.0, tiles=3, clear=True)]) == SABER
    (a,) = _acha("kill_depois_de_morto", _um(_rk(_morte("GMZ", 400.0, "2:10"), _kill("GMZ", 409.0, "2:01"),
                                                 events=[_feed("kill", "GMZ", 409.0, clear=True)])))
    assert a.motivo.endswith("quem morreu ainda pode matar com um gadget que deixou, e a linha foi bem lida.")


def test_kill_after_death_that_the_count_of_the_round_proves():
    """Sem o nome do adversário, ou na live de uma tela só, quem prova a kill do gadget é a conta: as nossas fecham em 5 no round ganho,
    e na grade também a linha relida."""
    outros = [_kill(who, 380.0 + k, opp=f"Nome{k}.XYZ") for k, who in enumerate(("Atom", "Atom", "Kason", "Hotancold"))]

    def nivel(opp="?", tiles=3, grade=True, clear=True, relida=(409.0, "GMZ", "Fulano.XYZ"), result="W", mais=(), tab=None, pick="?"):
        rk = _rk(*outros[:4 - len(mais)], _morte("GMZ", 400.0, "2:10"), _kill("GMZ", 409.0, "2:01", opp),
                 events=[_feed("kill", "GMZ", 409.0, tiles=tiles, clear=clear), _feed("kill", "Atom", 380.0, tiles=3 if grade else 1)],
                 theirs=list(mais))
        if relida:
            t, a, b = relida
            rk.reread = [Row(t, a, b, 3, 3, (300.0, 300.0))]
        rk.tab = tab
        (a,) = _acha("kill_depois_de_morto", _um(rk, result=result, picks={"GMZ": pick, "Atom": "THO"}))
        return a.nivel

    assert nivel() == SABER
    assert nivel(mais=[(390.0, "morte")]) == SABER                               # uma das 5 foi fogo amigo deles
    assert nivel(relida=None) == nivel(relida=(409.0, "Atom", "Fulano.XYZ")) == CONFERIR
    assert nivel(result="L") == nivel(clear=False) == nivel(tiles=1) == CONFERIR
    # a linha dela relida com o morto por dizer: basta quem matou com sobra em 3 telas (e as linhas dele fechando com as kills)
    maps = _um(_rk(*outros[:3], _kill("GMZ", 390.0, "2:20", "Nome9.XYZ"), _morte("GMZ", 400.0, "2:10"), _kill("GMZ", 409.0, "2:01", "?"),
                   events=[_feed("kill", "GMZ", 409.0, clear=True)]))
    rk = maps[0].rounds[1].kills
    for morto, folga, certo in (("YOU", 30.0, True), ("YOU", 300.0, False)):               # (o morto da outra: por ler, ou fogo amigo)
        rk.reread = [Row(390.0, "GMZ", morto, 0, 4, (900.0, folga)), Row(409.0, "GMZ", "?", 0, 4, (900.0, 0.0))]
        (a,) = _acha("kill_depois_de_morto", maps)
        assert a.nivel == (SABER if certo else CONFERIR)
    # na live de uma tela só toda linha é de uma tela, e a conta não diz quem matou nem quem morreu: precisa também do TAB do round
    # com as mesmas kills e mortes, ou do personagem dele, com armadilha (os dois com o nome do adversário lido ou não)
    uma = {"tiles": 1, "grade": False, "relida": None}
    contas = {"Atom": 2, "Kason": 1, "Hotancold": 1, "GMZ": 1}
    tab = {"kills": contas, "died": ["GMZ"], "mortes_deles": 5, "t": 510.0}
    assert nivel(**uma) == nivel(**uma, opp="Fulano.XYZ") == nivel(**uma, pick="WAM") == CONFERIR
    assert nivel(**uma, tab=tab) == nivel(**uma, pick="THO") == nivel(**uma, pick="KAP", opp="Fulano.XYZ") == SABER
    assert nivel(**uma, tab={**tab, "kills": {**contas, "Atom": 3, "GMZ": 0}}) == nivel(**uma, tab={**tab, "died": ["Atom"]}) == CONFERIR
    for mudar in ({"result": "L"}, {"clear": False}):
        assert nivel(**uma, tab=tab, pick="THO", **mudar) == CONFERIR
    maps = _um(_rk(*outros[:3], _morte("GMZ", 400.0), _kill("GMZ", 409.0, opp="?"), events=[_feed("kill", "GMZ", 409.0, tiles=1, clear=True)]),
               picks={"GMZ": "THO"})
    assert [a.nivel for a in _acha("kill_depois_de_morto", maps)] == [CONFERIR]            # 4 kills: a conta não fecha


def test_kill_after_death_border_is_two_seconds():
    assert _acha("kill_depois_de_morto", _um(_rk(_morte("GMZ", 400.0), _kill("GMZ", 402.0)))) == []
    (motivo,) = _motivos("kill_depois_de_morto", _um(_rk(_morte("GMZ", 400.0, "2:10"), _kill("GMZ", 402.1, "2:08"))))
    assert "(2,1 s depois)" in motivo


def test_kill_after_death_does_not_light_up():
    # a kill antes da morte, a kill de outro jogador depois, e o lance sem a hora do vídeo
    assert _acha("kill_depois_de_morto", _um(_rk(_kill("GMZ", 390.0), _morte("GMZ", 400.0), _kill("Atom", 420.0)))) == []
    assert _acha("kill_depois_de_morto", _um(_rk(_morte("GMZ", None), _kill("GMZ", 420.0)))) == []
    assert _acha("kill_depois_de_morto", _um(_rk(_morte("GMZ", 400.0), _kill("GMZ", None)))) == []


def test_kill_after_death_is_one_alert_per_player_with_the_latest_kill():
    maps = _um(_rk(_morte("GMZ", 400.0, "2:10"), _kill("GMZ", 405.0, "2:05"), _kill("GMZ", 420.0, "1:50"),
                   _morte("Atom", 401.0, "2:09"), _kill("Atom", 410.0, "2:00")))
    found = _acha("kill_depois_de_morto", maps)
    assert [a.jogador for a in found] == ["Atom", "GMZ"]
    assert found[1].motivo.startswith("GMZ morreu às 2:10 e tem uma kill às 1:50 (20 s depois)")
    assert found[1].motivo.endswith("Há mais 1 kill do GMZ assim neste round.")


def _na_grade(*moments, tiles=3):
    """Os lances dados num vídeo de grade (as kills lidas em 3 telas) ou, com ``tiles=1``, de uma tela só."""
    return _um(_rk(*moments, events=[_feed("kill", m.who, m.t, tiles=tiles, clear=True) for m in moments if m.kind == KILL]))


def test_the_same_opponent_killed_twice():
    maps = _na_grade(_kill("Atom", 420.0, "1:40", "Tatu.XYZ"), _kill("Kason", 422.0, "1:38", "tatu"),
                     _kill("GMZ", 440.0, "1:20", "Outro.XYZ"))
    (a,) = _acha("mesmo_adversario_2x", maps)
    assert a.motivo == "Tatu aparece morto duas vezes (Atom 1:40 e Kason 1:38): pode ser a mesma linha contada duas vezes."
    assert (a.nivel, a.campos, a.celula, a.t, a.link) == (CONFERIR, ("kills",), "Kills", 420.0, URL % 415)
    tres = _na_grade(*(_kill(who, 420.0 + i, "1:40", "Tatu.XYZ") for i, who in enumerate(("Atom", "Kason", "GMZ"))))
    assert "Tatu aparece morto 3 vezes" in _motivos("mesmo_adversario_2x", tres)[0]
    # dois adversários repetidos no round: um alerta só, com os dois
    dois = _na_grade(_kill("Atom", 420.0, "1:40", "Tatu.XYZ"), _kill("Kason", 422.0, "1:38", "Tatu.XYZ"),
                     _kill("GMZ", 430.0, "1:30", "Outro.XYZ"), _kill("Spiritz", 431.0, "1:29", "Outro.XYZ"))
    assert _motivos("mesmo_adversario_2x", dois) == [
        "Tatu aparece morto duas vezes (Atom 1:40 e Kason 1:38) e Outro aparece morto duas vezes (GMZ 1:30 e Spiritz 1:29): "
        "pode ser a mesma linha contada duas vezes."]


def test_the_same_opponent_does_not_light_up_without_a_name_nor_in_deaths():
    for opp in ("?", "", "TK"):
        assert _acha("mesmo_adversario_2x", _na_grade(_kill("Atom", 420.0, opp=opp), _kill("Kason", 422.0, opp=opp))) == []
    assert _acha("mesmo_adversario_2x", _na_grade(_kill("Atom", 420.0, opp="Tatu.XYZ"), _kill("Kason", 422.0, opp="Tetu.XYZ"))) == []
    # o mesmo adversário matou dois dos nossos: é normal
    assert _acha("mesmo_adversario_2x", _na_grade(_morte("Atom", 420.0, opp="Tatu.XYZ"), _morte("Kason", 422.0, opp="Tatu.XYZ"),
                                                  _kill("GMZ", 425.0, opp="Tatu.XYZ"))) == []


def test_the_same_opponent_only_lights_up_in_the_grid():
    """Na live de uma tela só o nome repetido já sai "?" dos lances (``oponente.once``): a regra é da grade."""
    lances = (_kill("Atom", 420.0, "1:40", "Tatu.XYZ"), _kill("Kason", 422.0, "1:38", "tatu"))
    assert len(_acha("mesmo_adversario_2x", _na_grade(*lances))) == 1
    assert _acha("mesmo_adversario_2x", _na_grade(*lances, tiles=1)) == []
    assert _acha("mesmo_adversario_2x", _um(_rk(*lances))) == []                    # sem linha nenhuma do feed


def _cinco(theirs, n=5):
    lances = [_kill(who, 400.0 + i, opp=f"Fulano{i}.XYZ") for i, who in enumerate(("Atom", "GMZ", "Kason", "Spiritz", "Atom")[:n])]
    return _um(_rk(*lances, theirs=theirs))


def test_six_deaths_of_theirs():
    (a,) = _acha("seis_mortes_deles", _cinco([(4358.0, "morte")]))
    assert a.motivo == ("5 kills nossas e mais 1 morte deles sem kill nossa (fogo amigo ou suicídio) em 1:12:38 do vídeo: "
                        "são 6 mortes deles. Uma das kills pode ser essa linha.")
    assert (a.nivel, a.campos, a.t, a.link) == (CONFERIR, ("kills",), 4358.0, URL % 4353)
    (motivo,) = _motivos("seis_mortes_deles", _cinco([(410.0, "morte"), (415.0, "morte")], n=4))
    assert motivo.startswith("4 kills nossas e mais 2 mortes deles") and motivo.endswith("Uma das kills pode ser uma dessas linhas.")


def test_six_deaths_border_is_five_and_who_left_does_not_count():
    assert _acha("seis_mortes_deles", _cinco([(410.0, "morte")], n=4)) == []          # 4 + 1 = 5
    assert _acha("seis_mortes_deles", _cinco([(410.0, "saiu")])) == []                # (quem saiu não morreu)
    assert _acha("seis_mortes_deles", _cinco([(410.0, "saiu"), (411.0, "saiu")])) == []
    assert _acha("seis_mortes_deles", _cinco([])) == []
    assert len(_acha("seis_mortes_deles", _cinco([(410.0, "saiu"), (412.0, "morte")]))) == 1


def _cores(*lados, who="Atom", kind="kill", opp="Fulano.XYZ", t=4360.0):
    evento = KF.FeedEvent(t, kind, who, 1, len(lados), {i: (t, 0) for i in range(len(lados))},
                          lines=tuple(_linha(i, t, lado) for i, lado in enumerate(lados)))
    lance = _kill(who, t, "1:20", opp) if kind == "kill" else _morte(who, t, "1:20", opp)
    return _um(_rk(lance, events=[evento]))


def test_line_with_both_names_of_the_same_team():
    (a,) = _acha("linha_do_mesmo_time", _cores(0.1, None, None))
    assert a.motivo == ("Kill do Atom em 1:12:40 do vídeo: numa tela os dois nomes da linha têm a cor do mesmo time "
                        "(pode ser adversário matando adversário).")
    assert (a.nivel, a.campos, a.jogador, a.t, a.link) == (CONFERIR, ("kills",), "Atom", 4360.0, URL % 4355)
    assert "em 2 telas os dois nomes" in _motivos("linha_do_mesmo_time", _cores(0.1, -0.2, 0.4))[0]


def _relido(maps, *linhas):
    """O round 2 com o feed relido: (hora, quem matou, quem morreu) e, se diferente de 3, em quantas telas."""
    maps[0].rounds[1].kills.reread = [Row(t, a, b, *(n or [3]) * 2, (300.0, 300.0)) for t, a, b, *n in linhas]
    return maps


def test_same_team_line_that_the_second_reading_confirms_is_only_for_information():
    """Os dois leitores dizem a mesma kill: a cor de uma tela só não é mais dúvida (no treino, 11 rounds assim, nenhum errado)."""
    (a,) = _acha("linha_do_mesmo_time", _relido(_cores(0.1), (4300.0, "Um.XYZ", "GMZ"), (4362.0, "Atom", "Dois.XYZ")))
    assert (a.nivel, a.leu, a.t) == (SABER, "1 tela", 4360.0)
    assert a.motivo == ("Kill do Atom em 1:12:40 do vídeo: numa tela os dois nomes da linha têm a cor do mesmo time, mas relendo o feed "
                        "linha por linha é dele mesmo: Atom > Dois.XYZ (1:12:42).")
    for linhas in ([],                                                                          # não achou a linha
                   [(4360.0, "Um.XYZ", "Dois.XYZ")],                                            # é de outro
                   [(4300.0, "Atom", "Dois.XYZ")],                                              # é outra kill dele, longe
                   [(4360.0, "Atom", "Dois.XYZ"), (4370.0, "Atom", "Um.XYZ")],                  # a conta dele não fecha
                   [(4360.0, "Atom", "GMZ")]):                                                  # fogo amigo não é kill
        (a,) = _acha("linha_do_mesmo_time", _relido(_cores(0.1), *linhas))
        assert a.nivel == CONFERIR and a.motivo.endswith("(pode ser adversário matando adversário)."), linhas


def test_same_team_line_with_the_killer_read_in_three_tiles():
    """A cor de uma tela perde para o nome de quem matou, lido com sobra em 3 telas ou mais, mesmo sem o nome do morto: a linha é dele."""
    def alerta(cores=(0.1, None, None), t=4361.0, who="Atom", victim="", seen=3, gap=300.0):
        maps = _cores(*cores)
        maps[0].rounds[1].kills.reread = [Row(t, who, victim, 0, seen, (gap, 0.0))]
        (a,) = _acha("linha_do_mesmo_time", maps)
        return a

    assert alerta().nivel == alerta(victim="?").nivel == SABER
    assert alerta().motivo.endswith("mas relendo o feed linha por linha é dele mesmo: Atom > alguém (1:12:41).")
    for mudar in ({"who": "Um.XYZ"}, {"who": "?"}, {"victim": "GMZ"}, {"seen": 2}, {"gap": 99.0}, {"t": 4367.0}, {"cores": (0.1, 0.1)}):
        assert alerta(**mudar).nivel == CONFERIR, mudar


def test_same_team_line_borders_are_a_quarter_and_a_half():
    assert _acha("linha_do_mesmo_time", _cores(0.25)) == []                     # 0,25 não é "abaixo de 0,25"
    assert len(_acha("linha_do_mesmo_time", _cores(0.24))) == 1
    assert len(_acha("linha_do_mesmo_time", _cores(-0.24))) == 1
    assert len(_acha("linha_do_mesmo_time", _cores(0.1, 0.5))) == 1             # 0,5 não é "acima de 0,5"
    assert _acha("linha_do_mesmo_time", _cores(0.1, 0.51)) == []                # uma tela com a cor de kill nossa
    # (a conta do desenho só olha as telas com a cor de kill nossa: a de -0,9 não desmente)
    assert len(_acha("linha_do_mesmo_time", _cores(0.1, -0.9))) == 1


def test_same_team_line_does_not_light_up():
    assert _acha("linha_do_mesmo_time", _cores(0.9, 0.8, 1.1)) == []            # kill nossa nas cores
    assert _acha("linha_do_mesmo_time", _cores(None, None)) == []               # sem a cor
    assert _acha("linha_do_mesmo_time", _cores(0.0, kind="morte")) == []        # só as kills
    assert _acha("linha_do_mesmo_time", _cores(0.0, opp="TK")) == []            # o fogo amigo nosso
    assert _acha("linha_do_mesmo_time", _um(_rk(_kill("Atom", 400.0), events=[_feed("kill", "Atom", 400.0)]))) == []


def test_impossible_clock():
    assert _motivos("relogio_impossivel", _um(_rk(_kill("Atom", 450.0, "39:00")))) == [
        "Kill do Atom com o relógio em 39:00: a linha pode não ser deste round."]
    (a,) = _acha("relogio_impossivel", _um(_rk(_morte("Kason", 450.0, "3:01"))))
    assert a.motivo.startswith("Morte do Kason com o relógio em 3:01")
    assert (a.nivel, a.campos, a.celula, a.jogador, a.link) == (CONFERIR, ("kills",), "Kills", "Kason", URL % 445)
    for clock in ("3:00", "2:59", "0:00", "?", "plant +3:30"):
        assert _acha("relogio_impossivel", _um(_rk(_kill("Atom", 450.0, clock)))) == [], clock
    assert _acha("relogio_impossivel", _um(_rk(_plant("Atom", 450.0, "3:30")))) == []      # (o plant é do plant_cedo)


def test_moment_before_the_start_of_the_round():
    """O round 2 começa em 399 (1 s antes da tela "ROUND 2", vista em 400)."""
    maps = _um(_rk(_kill("Atom", 393.9, "?")))
    assert C.Video(maps, _source()).inicio_s(maps[0], 2) == 399.0
    (a,) = _acha("relogio_impossivel", maps)
    assert a.motivo == "Kill do Atom em 6:33 do vídeo, 5,1 s antes do começo do round: a linha pode não ser deste round."
    assert (a.t, a.link) == (393.9, URL % 388)
    assert _acha("relogio_impossivel", _um(_rk(_kill("Atom", 394.0)))) == []       # 5,0 s antes: não acende
    assert _acha("relogio_impossivel", _um(_rk(_kill("Atom", 450.0)))) == []
    assert _acha("relogio_impossivel", _um(_rk(_kill("Atom", None)))) == []


def test_clock_that_does_not_follow_the_video():
    """No mesmo round a hora do vídeo mais o relógio dá sempre a mesma soma: 450 + 1:40 = 460 + 1:30."""
    lances = (_kill("Atom", 450.0, "1:40"), _morte("Kason", 460.0, "1:30"), _kill("GMZ", 470.0, "1:20"))
    assert _acha("relogio_contra_o_video", _um(_rk(*lances))) == []
    (a,) = _acha("relogio_contra_o_video", _um(_rk(*lances, _plant(THEIRS, 410.0, "0:46"))))
    assert a.motivo == ("Plant deles às 0:46, mas a hora do vídeo dá 94 s de diferença para os outros lances do round: o relógio "
                        "pode estar errado, ou o lance ser de outro round.")
    assert (a.nivel, a.campos, a.celula, a.jogador, a.leu, a.t, a.link) == (
        CONFERIR, (), "Relógio", THEIRS, "0:46", 410.0, URL % 405)
    # 5 s acendem, menos não
    assert len(_acha("relogio_contra_o_video", _um(_rk(*lances, _kill("Spiritz", 480.0, "1:15"))))) == 1
    assert _acha("relogio_contra_o_video", _um(_rk(*lances, _kill("Spiritz", 480.0, "1:14")))) == []
    assert _acha("relogio_contra_o_video", _um(_rk(*lances, _kill("Spiritz", 480.0, "39:00")))) == []      # é o relogio_impossivel
    # o 0:00 espera quem ainda planta, e o lance sem a hora do vídeo ou sem o relógio não entra na conta
    assert _acha("relogio_contra_o_video", _um(_rk(*lances, _kill("Spiritz", 560.0, "0:00")), t=600.0)) == []
    assert _acha("relogio_contra_o_video", _um(_rk(*lances, _kill("Spiritz", None, "0:20"), _kill("Spiritz", 490.0, "?")))) == []
    assert _acha("relogio_contra_o_video", _um(_rk(_kill("Atom", 450.0, "1:40")))) == []                  # um só: sem com o que comparar


def test_time_since_the_plant_that_does_not_follow_the_video():
    plant = _plant("Kason", 440.0, "0:40")
    assert _acha("relogio_contra_o_video", _um(_rk(plant, _kill("Atom", 460.0, "plant +0:20")))) == []
    (a,) = _acha("relogio_contra_o_video", _um(_rk(plant, _kill("Atom", 464.0, "plant +0:13"), _kill("Atom", 465.0, "plant +0:14"))))
    assert a.motivo == ("Kill do Atom 0:13 depois do plant, mas a hora do vídeo dá 11 s de diferença para os outros lances do round: "
                        "o relógio pode estar errado, ou o lance ser de outro round. Há mais 1 lance do Atom assim neste round.")
    # sem a hora do plant, vale a dos outros lances de depois dele
    (a,) = _acha("relogio_contra_o_video", _um(_rk(_plant("Kason", None, "?"), _kill("Atom", 460.0, "plant +0:20"),
                                                   _kill("Atom", 461.0, "plant +0:21"), _kill("GMZ", 470.0, "plant +0:10"))))
    assert a.jogador == "GMZ" and "20 s de diferença" in a.motivo


def _dois(comeco, *lances, **more):
    """O round 1 com os lances dados, sem o banner achado, e o round 2 começando 1 s antes da tela "ROUND 2"."""
    um = RoundEvent(500.0, 500.0, 1, "L", "placar", 0.5, kills=_rk(*lances, **more), placeholder=True)
    return [_match([um, _round(2, 500.0, kills=_rk())], screens=[(2, comeco + 1.0)])]


def test_link_that_opens_in_the_round_before():
    lances = (_kill("Atom", 280.0, "1:20"), _morte("GMZ", 299.0, "1:01"))
    maps = _dois(301.0, *lances)
    assert C.Video(maps, _source()).inicio_s(maps[0], 2) == 301.0
    (a,) = _acha("link_no_round_de_antes", maps)
    assert a.motivo == ("O link do round 2 abre em 5:01 do vídeo, 2 s depois do último lance do round 1 (Morte do GMZ, 1:01): "
                        "ele pode abrir no round errado.")
    assert (a.round, a.nivel, a.campos, a.celula, a.leu, a.t, a.link) == (
        2, CONFERIR, (), "Link do round", "5:01", 301.0, URL % 301)
    (a,) = _acha("link_no_round_de_antes", _dois(290.0, *lances))
    assert "abre em 4:50 do vídeo, 9 s antes do último lance" in a.motivo
    assert len(_acha("link_no_round_de_antes", _dois(302.5, *lances))) == 1
    assert _acha("link_no_round_de_antes", _dois(303.0, *lances)) == []                   # 4 s depois: o jogo já passou de round
    assert _acha("link_no_round_de_antes", _dois(301.0)) == []                            # nada lido no round de antes
    assert _acha("link_no_round_de_antes", _dois(301.0, *lances, redone=900.0)) == []     # os lances são os do refeito, de depois


def _mapa_de_siglas(siglas, number=1):
    """Um mapa com um lance de kill por sigla (o nome muda de lance para lance), um round por lance."""
    rounds = [_round(n, 300.0 + 220.0 * n, kills=_rk(_kill("Spiritz", 250.0 + 220.0 * n, "1:10", f"Nome{n}{sigla}")))
              for n, sigla in enumerate(siglas, start=1)]
    return _match(rounds, number=number)


def test_nick_of_another_team():
    maps = [_mapa_de_siglas([".XYZ", ".XYZ", ".ABC", ".XYZ", ".XYZ"])]
    (a,) = _acha("nick_de_outro_time", maps)
    assert a.motivo == 'Kill do Spiritz em "Nome3.ABC" no round 3; os outros adversários do mapa são ".XYZ".'
    assert (a.nivel, a.campos, a.celula, a.round, a.jogador, a.leu) == (SABER, (), "Adversário", 0, "", "Nome3.ABC")
    assert (a.t, a.link, a.filhos) == (910.0, URL % 905, ((3, 910.0, URL % 905),))


def test_a_stand_in_from_another_team_is_one_alert_per_map_with_every_moment_inside():
    """O jogador emprestado de outro time aparece em todos os rounds: eram 30 alertas "conferir" numa live só (um por
    jogador nosso e round), e a pergunta é uma. Um alerta por mapa, com um filho por lance (a hora e o link de cada um)."""
    rounds = [_round(n, 300.0 + 220.0 * n, kills=_rk(
        _kill("Spiritz", 250.0 + 220.0 * n, "1:10", "Lontra.ABC"), _morte("Atom", 255.0 + 220.0 * n, "1:05", "Lontra.ABC"),
        *(_kill("GMZ", 260.0 + 220.0 * n + i, opp=f"Nome{i}.XYZ") for i in range(8)))) for n in (1, 2, 3)]
    (a,) = _acha("nick_de_outro_time", [_match(rounds)])
    assert a.motivo == '6 lances com "Lontra.ABC" (r1 ×2, r2 ×2, r3 ×2); os outros adversários do mapa são ".XYZ".'
    assert (a.nivel, a.campos, a.celula, a.round, a.jogador, a.leu) == (SABER, (), "Adversário", 0, "", "Lontra.ABC")
    assert [f[:2] for f in a.filhos] == [(1, 470.0), (1, 475.0), (2, 690.0), (2, 695.0), (3, 910.0), (3, 915.0)]
    assert (a.t, a.link) == (470.0, URL % 465) and [f[2] for f in a.filhos][::5] == [URL % 465, URL % 910]
    # dois nicks de fora no mesmo mapa: um alerta só, com os dois (a chave do "Já vi" é uma por mapa)
    (a,) = _acha("nick_de_outro_time", [_mapa_de_siglas([".XYZ"] * 8 + [".ABC", ".DEF"])])
    assert a.motivo == '2 lances com "Nome9.ABC" (r9) e "Nome10.DEF" (r10); os outros adversários do mapa são ".XYZ".'
    assert (a.leu, [f[0] for f in a.filhos]) == ("Nome9.ABC e Nome10.DEF", [9, 10])
    # cada mapa com o seu alerta
    dois = [_mapa_de_siglas([".XYZ"] * 4 + [".ABC"]), _mapa_de_siglas([".XYZ"] * 4 + [".ABC"], number=2)]
    assert [(a.mapa, a.round) for a in _acha("nick_de_outro_time", dois)] == [(1, 0), (2, 0)]
    assert len({C.chave(a) for a in _acha("nick_de_outro_time", dois)}) == 2


def test_nick_of_another_team_border_is_eighty_percent():
    assert len(_acha("nick_de_outro_time", [_mapa_de_siglas([".XYZ"] * 4 + [".ABC"])])) == 1          # 4 de 5 = 80%
    assert len(_acha("nick_de_outro_time", [_mapa_de_siglas([".XYZ"] * 8 + [".ABC", ".DEF"])])) == 1  # 8 de 10
    assert _acha("nick_de_outro_time", [_mapa_de_siglas([".XYZ"] * 3 + [".ABC"])]) == []              # 3 de 4 = 75%
    assert _acha("nick_de_outro_time", [_mapa_de_siglas([".XYZ"] * 7 + [".ABC", ".DEF"])]) == []      # 7 de 9 = 78%
    assert _acha("nick_de_outro_time", [_mapa_de_siglas([".XYZ", ".ABC", ".DEF", ".GHI", ".JKL"])]) == []   # time misto


def test_nick_of_another_team_only_counts_names_with_a_tag_and_each_map_by_itself():
    # o lance sem sigla, "?" e "TK" não entram na conta nem acendem; maiúsculas e minúsculas são a mesma sigla
    assert _acha("nick_de_outro_time", [_mapa_de_siglas([".XYZ"] * 4 + ["", "", ".xyz", ".Xyz"])]) == []
    maps = [_match([_round(1, 500.0, kills=_rk(_kill("Atom", 450.0, opp="?"), _kill("GMZ", 451.0, opp="TK"),
                                               _kill("Kason", 452.0, opp="Solto"), _kill("Spiritz", 453.0, opp="Um.XYZ")))])]
    assert _acha("nick_de_outro_time", maps) == []
    # cada mapa tem a sua sigla: o segundo é todo de outro time, e nada acende
    assert _acha("nick_de_outro_time", [_mapa_de_siglas([".XYZ"] * 5), _mapa_de_siglas([".ABC"] * 5, number=2)]) == []
    # a morte também conta
    maps = [_match([_round(1, 500.0, kills=_rk(*(_kill("Atom", 440.0 + i, opp=f"Nome{i}.XYZ") for i in range(4)),
                                               _morte("Atom", 460.0, "0:50", "Lontra.ABC")))])]
    assert _motivos("nick_de_outro_time", maps) == [
        'Morte do Atom para "Lontra.ABC" no round 1; os outros adversários do mapa são ".XYZ".']


def _mapa_de_nomes(nomes):
    return [_match([_round(1, 500.0, kills=_rk(*(_kill("Atom", 440.0 + i, "1:00", nome) for i, nome in enumerate(nomes[:5])))),
                    _round(2, 720.0, kills=_rk(*(_kill("GMZ", 660.0 + i, "1:00", nome) for i, nome in enumerate(nomes[5:]))))],
                   name="Bank")]


def test_too_many_names_in_a_map():
    nomes = ["Aba.XYZ", "Bebe.XYZ", "Caco.XYZ", "Dedo.XYZ", "Eixo.XYZ", "Aba.XYZ", "Fuso.XYZ"]
    (a,) = _acha("nomes_demais", _mapa_de_nomes(nomes))
    assert a.motivo == '6 nomes de adversário neste mapa. O mais raro é "Fuso.XYZ" (1 lance).'
    assert (a.nivel, a.campos, a.celula, a.mapa, a.mapa_nome, a.round) == (CONFERIR, (), "Adversário", 1, "Bank", 0)
    assert (a.t, a.link, a.filhos) == (661.0, URL % 656, ((2, 661.0, URL % 656),))      # o lance do nome mais raro
    # 5 nomes é o time inteiro: não acende (a sigla e as maiúsculas não fazem outro nome)
    assert _acha("nomes_demais", _mapa_de_nomes(nomes[:6])) == []
    assert _acha("nomes_demais", _mapa_de_nomes([*nomes[:5], "?", "TK", ""])) == []


def test_two_spellings_of_the_same_name():
    nomes = ["Cutia.XYZ", "Bebe.XYZ", "Caco.XYZ", "Cutia.XYZ", "Cutia.XYZ", "Cutia.0YZ"]
    (a,) = _acha("nomes_demais", _mapa_de_nomes(nomes))
    assert a.motivo == '"Cutia.XYZ" (3 lances) e "Cutia.0YZ" (1) podem ser o mesmo.'
    assert a.round == 0 and (a.t, a.link) == (660.0, URL % 655)
    # um alerta por mapa, mesmo com nomes demais e duas grafias
    nomes = ["Aba.XYZ", "Bebe.XYZ", "Caco.XYZ", "Dedo.XYZ", "Eixo.XYZ", "Fuso.XYZ", "Aba.XYZ", "aba.xyz"]
    (a,) = _acha("nomes_demais", _mapa_de_nomes(nomes))
    assert a.motivo == '6 nomes de adversário neste mapa. "Aba.XYZ" (2 lances) e "aba.xyz" (1) podem ser o mesmo.'


def test_death_seen_only_in_the_icons_of_the_bar():
    maps = _um(_rk(_morte("Atom", 420.0, "1:22", "?"), icon_deaths=[("Atom", 420.0)]))
    (a,) = _acha("morte_so_pelos_icones", maps)
    assert a.motivo == "Morte do Atom às 1:22 sem adversário lido (só pelos ícones da barra): pode não ser kill."
    assert (a.nivel, a.campos, a.celula, a.jogador, a.link) == (CONFERIR, ("kills",), "Morte", "Atom", URL % 415)
    # com o adversário lido, com a linha do feed em várias telas, e a morte que só o fim do round deu
    assert _acha("morte_so_pelos_icones", _um(_rk(_morte("Atom", 420.0, "1:22", "Fulano.XYZ"), icon_deaths=[("Atom", 420.0)]))) == []
    assert _acha("morte_so_pelos_icones", _um(_rk(_morte("Atom", 420.0, opp="?"), events=[_feed("morte", "Atom", 420.0)]))) == []
    assert _acha("morte_so_pelos_icones", _um(_rk(_morte("Atom", None, opp="?"), wiped=["Atom"]))) == []
    assert _acha("morte_so_pelos_icones", _um(_rk(_morte("Atom", 420.0, opp="?"), icon_deaths=[("Atom", 420.0)], wiped=["Atom"]))) == []
    # quem saiu da partida não tem adversário mesmo
    assert _acha("morte_so_pelos_icones", _um(_rk(_morte("Atom", 420.0, opp=""), events=[_saida("Atom", 420.0)]))) == []


def test_death_read_on_one_tile_only_counts_in_the_grid():
    uma = _rk(_morte("Atom", 420.0, "1:22", "?"), _kill("GMZ", 430.0), events=[_feed("morte", "Atom", 420.0, tiles=1),
                                                                               _feed("kill", "GMZ", 430.0, tiles=4)])
    assert _motivos("morte_so_pelos_icones", _um(uma)) == [
        "Morte do Atom às 1:22 sem adversário lido (lida numa tela só): pode não ser kill."]
    # a linha que o feed relido mostra é só para saber; a de outro, a de longe e a queda vista numa tela só não respondem
    (a,) = _acha("morte_so_pelos_icones", _relido(_um(uma), (421.0, "Um.XYZ", "Atom", 1), (430.0, "GMZ", "Um.XYZ")))
    assert (a.nivel, a.leu) == (SABER, "lida numa tela só")
    assert a.motivo == ("Morte do Atom às 1:22 sem adversário lido (lida numa tela só): relendo o feed linha por linha, ela está lá: "
                        "Um.XYZ > Atom (7:01).")
    for linha in ((421.0, "Um.XYZ", "Kason"), (440.0, "Um.XYZ", "Atom"), (421.0, "", "Atom", 1)):
        (a,) = _acha("morte_so_pelos_icones", _relido(_um(uma), linha))
        assert a.nivel == CONFERIR and a.motivo.endswith("pode não ser kill."), linha
    # na live de uma tela só toda linha é de uma tela: não diz nada
    so = _rk(_morte("Atom", 420.0, "1:22", "?"), _kill("GMZ", 430.0), events=[_feed("morte", "Atom", 420.0, tiles=1),
                                                                              _feed("kill", "GMZ", 430.0, tiles=1)])
    assert _acha("morte_so_pelos_icones", _um(so)) == []


FRACAS = {"completada": dict(filled=True), "emendada": dict(filled=True, spliced=("linha longa",)), "uma_tela": dict(solo=True),
          "pela_linha": dict(by_line=True), "renascida": dict(copies=1), "fileira_vaga": dict(solo=True, vacant=True)}
FRASES = {
    "completada": "Kill do GMZ em 1:31 do vídeo que só entrou para fechar a conta do round ganho por eliminação.",
    "emendada": "Kill do GMZ em 1:31 do vídeo lida na segunda metade de uma linha longa do feed (a hora é estimada).",
    "uma_tela": "Kill do GMZ em 1:31 do vídeo lida numa tela só.",
    "pela_linha": "Kill do GMZ em 1:31 do vídeo lida numa tela só, que valeu pela mesma linha em outra tela.",
    "renascida": "Kill do GMZ em 1:31 do vídeo com mais 1 linha igual nas telas que não foi contada (a mesma linha renascida no feed).",
    "fileira_vaga": ("Kill do GMZ em 1:31 do vídeo que é uma de duas quase juntas: uma tela só leu as duas, e nas outras a linha "
                     "dessa hora não deu para ler."),
}


@pytest.mark.parametrize("marca", sorted(FRACAS))
def test_weak_kill_of_each_mark(marca):
    maps = _um(_rk(_kill("GMZ", 91.0), _kill("Atom", 95.0), events=[_feed("kill", "GMZ", 91.0, tiles=1, **FRACAS[marca]),
                                                                    _feed("kill", "Atom", 95.0, clear=True)]), t=200.0)
    found = C.conferir(maps, _source(), regras=[f"kill_fraca_{m}" for m in FRACAS], estrito=True)
    assert [(a.regra, a.motivo) for a in found] == [(f"kill_fraca_{marca}", FRASES[marca])]      # uma regra só por kill
    (a,) = found
    nivel = CONFERIR if marca == "fileira_vaga" else SABER
    assert (a.nivel, a.campos, a.celula, a.jogador, a.t, a.link) == (nivel, ("kills",), "Kills", "GMZ", 91.0, URL % 86)
    assert _acha(f"kill_fraca_{marca}", maps) == found


def test_weak_kill_on_one_tile_without_a_sharp_reading_only_in_the_grid():
    def video(tiles_da_outra, **marcas):
        return _um(_rk(_kill("GMZ", 91.0), _kill("Atom", 95.0), events=[_feed("kill", "GMZ", 91.0, tiles=1, **marcas),
                                                                        _feed("kill", "Atom", 95.0, tiles=tiles_da_outra, clear=True)]))

    assert len(_acha("kill_fraca_uma_tela", video(4))) == 1                 # 1 tela, sem nitidez, na grade
    assert _acha("kill_fraca_uma_tela", video(4, clear=True)) == []         # nítida: valeria sozinha
    assert _acha("kill_fraca_uma_tela", video(1)) == []                     # live de uma tela só
    assert len(_acha("kill_fraca_uma_tela", video(1, solo=True))) == 1      # a marca do evento vale sempre
    # a morte fraca e a kill comum não acendem
    comum = _um(_rk(_kill("GMZ", 91.0), _morte("Atom", 95.0), events=[_feed("kill", "GMZ", 91.0), _feed("morte", "Atom", 95.0, solo=True)]))
    assert C.conferir(comum, _source(), regras=[f"kill_fraca_{m}" for m in FRACAS], estrito=True) == []


def test_weak_kill_given_by_several_tiles_together_does_not_say_one_tile_only():
    """A marca ``solo`` também é a da kill que entrou pelas telas juntas (``killfeed._net_joint``, ``_trade_kills``,
    ``_stacked_kills``: o evento tem 2 telas ou mais). A frase dizia "lida numa tela só" ao lado de "4 telas"."""
    maps = _um(_rk(_kill("GMZ", 91.0), _kill("Atom", 95.0), events=[_feed("kill", "GMZ", 91.0, tiles=4, solo=True),
                                                                    _feed("kill", "Atom", 95.0, tiles=1, solo=True)]))
    juntas, uma = sorted(_acha("kill_fraca_uma_tela", maps), key=lambda a: a.t)
    assert (juntas.jogador, juntas.leu) == ("GMZ", "4 telas") and "tela só" not in juntas.motivo
    assert juntas.motivo == "Kill do GMZ em 1:31 do vídeo que nenhuma tela leu sozinha: valeu pelas 4 telas juntas."
    assert (uma.leu, uma.motivo) == ("1 tela", "Kill do Atom em 1:35 do vídeo lida numa tela só.")


def test_weak_kill_that_the_second_reading_confirms_is_only_for_information():
    vaga = _um(_rk(_kill("GMZ", 91.0), _kill("Atom", 95.0), events=[_feed("kill", "GMZ", 91.0, solo=True, vacant=True),
                                                                    _feed("kill", "Atom", 95.0, clear=True)]), t=200.0)
    assert [a.nivel for a in _acha("kill_fraca_fileira_vaga", vaga)] == [CONFERIR]
    assert [a.nivel for a in _acha("kill_fraca_fileira_vaga", _relido(vaga, (91.0, "GMZ", "Um.XYZ")))] == [SABER]
    assert [a.nivel for a in _acha("kill_fraca_fileira_vaga", _relido(vaga, (91.0, "Atom", "Um.XYZ")))] == [CONFERIR]


def test_missing_kill_that_the_second_reading_explains():
    """O "?" continua (a resposta é do analista); a frase já diz quem matou o que falta."""
    def motivo(*linhas):
        maps = _um(_rk(_kill("Atom", 410.0), _kill("GMZ", 420.0), _kill("GMZ", 430.0), _kill("Kason", 440.0)), cause="kills")
        (a,) = _acha("kills_faltam", _relido(maps, *linhas) if linhas else maps)
        assert a.nivel == DUVIDA
        return a.motivo.split("sem kill nossa lida.")[1]

    quatro = [(410.0, "Atom", "Um.XYZ"), (420.0, "GMZ", "Dois.XYZ"), (430.0, "GMZ", "Tres.XYZ"), (440.0, "Kason", "Quatro.XYZ")]
    assert motivo() == motivo(*quatro) == ""
    assert motivo(*quatro, (450.0, "Um.XYZ", "Cinco.XYZ")) == (
        " Relendo o feed linha por linha, quem falta morreu sem kill nossa: Um.XYZ > Cinco.XYZ (7:30).")
    assert motivo(*quatro, (450.0, "", "Cinco.XYZ")).endswith("Cinco.XYZ, sem ninguém no lugar de quem matou (7:30).")
    assert motivo(*quatro[:3], (450.0, "Um.XYZ", "Cinco.XYZ")) == ""                    # as duas leituras não dão as mesmas kills
    assert motivo(*quatro, (450.0, "Um.XYZ", "Cinco.XYZ"), (451.0, "Um.XYZ", "Seis.XYZ")) == ""        # sobra: não explica


def test_weak_kills_of_the_same_player_are_one_alert():
    maps = _um(_rk(_kill("GMZ", 91.0), _kill("GMZ", 99.0), _kill("Atom", 95.0),
                   events=[_feed("kill", "GMZ", 91.0, tiles=1, solo=True), _feed("kill", "GMZ", 99.0, tiles=1, solo=True),
                           _feed("kill", "Atom", 95.0, tiles=1, solo=True)]))
    found = _acha("kill_fraca_uma_tela", maps)
    assert [(a.jogador, a.t) for a in found] == [("Atom", 95.0), ("GMZ", 91.0)]
    assert found[1].motivo == "Kill do GMZ em 1:31 do vídeo lida numa tela só. Há mais 1 kill do GMZ assim neste round."
    assert len({C.chave(a) for a in found}) == 2


def test_the_reborn_kill_that_counted_again_has_no_mark():
    """O limite do que existe: ``killfeed._count_copies`` grava a renascida que voltou a contar sem as marcas."""
    contada = KF.FeedEvent(91.0, "kill", "GMZ", 2, 3, reborn=False, copies=0)
    assert CC._marca_fraca(contada, True) is None
    assert CC._marca_fraca(KF.FeedEvent(91.0, "kill", "GMZ", 1, 3, reborn=True), True) == "renascida"


# --------------------------------------------------------------------------
# 1º duelo
# --------------------------------------------------------------------------

def test_opening_not_read():
    maps = _um(_rk(_kill("Atom", 420.0), _morte("Kason", 430.0)))
    (a,) = _acha("duelo_nao_lido", maps)
    assert a.motivo == "1º duelo não lido (há kills e mortes no round)."
    assert (a.nivel, a.campos, a.celula, a.t, a.link) == (CONFERIR, (), "1º duelo", 399.0, URL % 399)     # o começo do round
    assert (a.t, a.link) == _inicio(maps, 2)
    assert _motivos("duelo_nao_lido", _um(_rk(_kill("Atom", 420.0)))) == ["1º duelo não lido (há kills no round)."]
    assert _motivos("duelo_nao_lido", _um(_rk(_morte("Atom", 420.0)))) == ["1º duelo não lido (há mortes no round)."]


def test_opening_not_read_does_not_light_up():
    lido = _rk(_kill("Atom", 420.0), events=[_feed("kill", "Atom", 420.0)])
    assert lido.opening == ("Atom", "OPK") and _acha("duelo_nao_lido", _um(lido)) == []
    assert _acha("duelo_nao_lido", _um(_rk())) == []                                       # round sem duelo
    assert _acha("duelo_nao_lido", _um(_rk(_kill("Atom", 420.0)), before_recording=True)) == []
    assert _acha("duelo_nao_lido", _um(_rk(_kill("Atom", 420.0), not_read=True))) == []    # kills "?": o alerta é o delas


def _fora(t_morte, t_kill=410.0, **more):
    """O 1º duelo saiu OPK do Atom (a única linha do feed), e a lista de lances tem a morte do Kason."""
    return _um(_rk(_morte("Kason", t_morte, "2:31"), _kill("Atom", t_kill, "2:26"), events=[_feed("kill", "Atom", t_kill)], **more))


def test_opening_out_of_order():
    maps = _fora(405.0)
    assert maps[0].rounds[1].kills.opening == ("Atom", "OPK")
    (a,) = _acha("duelo_fora_da_ordem", maps)
    assert a.motivo == "1º duelo: OPK do Atom, mas o 1º lance da lista é a morte do Kason às 2:31."
    assert (a.nivel, a.campos, a.celula, a.t, a.link) == (CONFERIR, (), "1º duelo", 405.0, URL % 400)
    assert C.marcas([a]) == {}


def test_opening_out_of_order_in_the_same_second_says_so():
    """Era só para saber; na medição de 29/12, 3 dos 4 rounds assim tinham o 1º duelo ou a ordem dos lances acertados à mão."""
    (a,) = _acha("duelo_fora_da_ordem", _fora(409.5))
    assert a.nivel == CONFERIR
    assert a.motivo == ("1º duelo: OPK do Atom, mas o 1º lance da lista é a morte do Kason às 2:31, "
                        "no mesmo segundo que o lance seguinte.")
    assert ["mesmo segundo" in m for m in _motivos("duelo_fora_da_ordem", _fora(409.1))] == [True]      # 0,9 s
    assert ["mesmo segundo" in m for m in _motivos("duelo_fora_da_ordem", _fora(409.0))] == [False]     # 1,0 s: já não é


def test_opening_in_the_same_second_follows_the_order_of_the_list():
    """CAG 12/10 Clubhouse round 2: a morte e a kill, as duas em 1:17. A lista já começa pela morte, que é o 1º duelo, com a hora do
    vídeo meio segundo depois da outra: não há o que conferir, e a frase dizia que o 1º lance da lista era a kill."""
    igual = _rk(_morte("Hotancold", 410.5, "1:17"), _kill("Spiritz", 410.0, "1:17"), events=[_feed("morte", "Hotancold", 410.5)])
    assert igual.opening == ("Hotancold", "OPD") and _acha("duelo_fora_da_ordem", _um(igual)) == []
    # com um segundo entre as duas, a hora do vídeo manda
    longe = _rk(_morte("Hotancold", 411.0, "1:17"), _kill("Spiritz", 410.0, "1:17"), events=[_feed("morte", "Hotancold", 411.0)])
    assert _motivos("duelo_fora_da_ordem", _um(longe)) == [
        "1º duelo: OPD do Hotancold, mas o 1º lance da lista é a kill do Spiritz às 1:17."]
    # o nomeado é o 1º da lista, e não o da hora do vídeo
    tres = _rk(_kill("GMZ", 410.5, "1:17"), _kill("Spiritz", 410.0, "1:17"), _morte("Atom", 410.8, "1:16"),
               events=[_feed("morte", "Atom", 410.8)])
    assert _motivos("duelo_fora_da_ordem", _um(tres)) == [
        "1º duelo: OPD do Atom, mas o 1º lance da lista é a kill do GMZ às 1:17, no mesmo segundo que o lance seguinte."]


def test_opening_out_of_order_does_not_light_up():
    assert _acha("duelo_fora_da_ordem", _fora(415.0)) == []                                 # a kill do Atom é o 1º lance
    assert _acha("duelo_fora_da_ordem", _fora(None)) == []                                  # sem a hora, não entra na ordem
    for fora in (dict(their_teamkill=380.0), dict(start_cut=True), dict(start_missing=True), dict(fixed_opening=("Atom", "OPK"))):
        assert _acha("duelo_fora_da_ordem", _fora(405.0, **fora)) == [], fora
    assert _acha("duelo_fora_da_ordem", _um(_rk(_kill("Atom", 420.0)))) == []               # sem 1º duelo: é o duelo_nao_lido
    # o nome do 1º duelo é o da planilha ("Gomez"); o lance é do GMZ
    gomez = _rk(_kill("GMZ", 410.0), _morte("Atom", 415.0), events=[_feed("kill", "GMZ", 410.0)])
    assert gomez.opening == ("Gomez", "OPK") and _acha("duelo_fora_da_ordem", _um(gomez)) == []


def test_the_same_wrong_opening_is_one_alert():
    """A releitura e a ordem dos lances dizendo o mesmo 1º duelo eram dois alertas do mesmo erro: fica o da releitura, que traz a
    linha do feed. Dizendo duelos diferentes, ou com o feed do lado do programa, ficam os dois avisos que houver."""
    regras = ["duelo_fora_da_ordem", "releitura_duelo"]

    def acesas(*linhas):
        maps = _fora(405.0)                                                 # o programa dá OPK do Atom, e o 1º lance é a morte do Kason
        return [a.regra for a in C.conferir(_relido(maps, *linhas) if linhas else maps, _source(), regras=regras, estrito=True)]

    assert acesas() == ["duelo_fora_da_ordem"]
    assert acesas((405.0, "Um.XYZ", "Kason"), (410.0, "Atom", "Um.XYZ")) == ["releitura_duelo"]
    assert sorted(acesas((404.0, "Um.XYZ", "Spiritz"))) == sorted(regras)                   # um terceiro duelo: ficam os dois
    assert acesas((410.0, "Atom", "Um.XYZ")) == ["duelo_fora_da_ordem"]


def _abre(e, clock="1:40", outro="1:30"):
    """O round em que o evento ``e`` do feed é o 1º duelo, com uma morte 10 s depois; a grade tem um lance lido em 3 telas."""
    lance = _kill if e.kind == "kill" else _morte
    return _um(_rk(lance(e.who, e.t, clock), _morte("Kason", 460.0, outro), events=[e, _feed("morte", "Kason", 460.0)]))


def test_opening_given_by_a_weak_kill():
    (a,) = _acha("duelo_de_prova_fraca", _abre(_feed("kill", "GMZ", 450.0, solo=True, tiles=1)))
    assert a.motivo == "O 1º duelo é a kill do GMZ em 7:30 do vídeo, lida numa tela só. Se ela não valer, o 1º duelo é outro."
    assert (a.nivel, a.campos, a.celula, a.jogador, a.leu, a.t, a.link) == (
        CONFERIR, (), "1º duelo", "GMZ", "OPK Gomez", 450.0, URL % 445)
    # a kill que o feed relido confirma é só para saber
    relido = _relido(_abre(_feed("kill", "GMZ", 450.0, solo=True, tiles=1)), (450.0, "GMZ", "Um.XYZ"))
    assert [a.nivel for a in _acha("duelo_de_prova_fraca", relido)] == [SABER]
    # o lance sem a hora do relógio, num vídeo que tem relógio
    assert _motivos("duelo_de_prova_fraca", _abre(_feed("morte", "Atom", 450.0), clock="?")) == [
        "O 1º duelo é a morte do Atom em 7:30 do vídeo, sem a hora do relógio lida. Se ela não valer, o 1º duelo é outro."]


def test_opening_given_by_a_good_line_does_not_light_up():
    assert _acha("duelo_de_prova_fraca", _abre(_feed("kill", "Atom", 450.0))) == []
    assert _acha("duelo_de_prova_fraca", _abre(_feed("kill", "Atom", 450.0), clock="?", outro="?")) == []     # leitura sem relógio
    assert _acha("duelo_de_prova_fraca", _abre(_feed("kill", "Atom", 450.0, copies=1))) == []        # a dúvida é quantas kills são
    # o 1º lance não é o 1º duelo: é o duelo_fora_da_ordem
    assert _acha("duelo_de_prova_fraca", _um(_rk(_kill("GMZ", 440.0), _kill("Atom", 450.0, "1:40"),
                                                 events=[_feed("kill", "Atom", 450.0)]))) == []
    dado = _abre(_feed("kill", "GMZ", 450.0, solo=True, tiles=1))
    dado[0].rounds[1].kills.fixed_opening = ("Gomez", "OPK")
    assert _acha("duelo_de_prova_fraca", dado) == []                                                # dado pelo analista


def _saiu(t_saida, t_kill=422.0):
    return _um(_rk(_morte("Hotancold", t_saida, "2:02", ""), _kill("Atom", t_kill, "1:42"),
                   events=[_saida("Hotancold", t_saida), _feed("kill", "Atom", t_kill)]))


def test_someone_left_before_the_opening():
    (a,) = _acha("duelo_saiu_antes", _saiu(402.0))
    assert a.motivo == "Hotancold saiu da partida às 2:02, antes da 1ª kill (Atom 1:42). O 1º duelo saiu OPK do Atom."
    assert (a.nivel, a.campos, a.celula, a.jogador, a.t, a.link) == (CONFERIR, (), "1º duelo", "Hotancold", 402.0, URL % 397)
    # a saída não é duelo: o 1º duelo continua certo pela lista
    assert _acha("duelo_fora_da_ordem", _saiu(402.0)) == []


def test_someone_left_does_not_light_up_after_the_opening_nor_alone():
    assert _acha("duelo_saiu_antes", _saiu(430.0)) == []                                    # saiu depois da 1ª kill
    assert _acha("duelo_saiu_antes", _saiu(422.0)) == []                                    # na mesma hora: não é antes
    assert _acha("duelo_saiu_antes", _um(_rk(_morte("Hotancold", 402.0, opp=""), events=[_saida("Hotancold", 402.0)]))) == []
    # a morte comum (com linha do feed) antes da 1ª kill não é saída
    assert _acha("duelo_saiu_antes", _um(_rk(_morte("Hotancold", 402.0), _kill("Atom", 422.0),
                                             events=[_feed("morte", "Hotancold", 402.0), _feed("kill", "Atom", 422.0)]))) == []


# --------------------------------------------------------------------------
# Objetivo, personagem e bomb
# --------------------------------------------------------------------------

def test_objective_against_the_icon_of_the_round():
    plant = _rk(_plant("Kason", 480.0, "1:15"), objective=("Kason", "plant"))
    (a,) = _acha("objetivo_contra_o_icone", _um(plant, cause="kills", side="ATK"))
    assert a.motivo == "Plant do Kason lido em 1:15, mas o ícone do round diz que ele acabou por eliminação, sem plant."
    assert (a.nivel, a.campos, a.celula, a.jogador, a.t, a.link) == (CONFERIR, ("obj",), "Objetivo", "Kason", 480.0, URL % 470)
    assert _motivos("objetivo_contra_o_icone", _um(plant, cause="tempo", side="ATK")) == [
        "Plant do Kason lido em 1:15, mas o ícone do round diz que ele acabou por tempo, sem plant."]
    desativou = _rk(objective=("Atom", "defuse"))
    assert _motivos("objetivo_contra_o_icone", _um(desativou, result="L", cause="objetivo", side="DEF")) == [
        "Desativação do Atom lida, mas o ícone do round diz que o plant foi deles e nós perdemos o round."]
    # o ícone diz plant ou desativação nossa, e o Objetivo saiu sem nada
    (a,) = _acha("objetivo_contra_o_icone", _um(_rk(objective=()), cause="objetivo", side="ATK"))
    assert a.motivo == "O ícone do round diz que houve plant nosso, mas nenhum plant nosso foi lido."
    assert (a.campos, a.t, a.link) == (("obj",), 500.0, URL % 475)                       # sem plant lido: 25 s antes do fim
    assert _motivos("objetivo_contra_o_icone", _um(_rk(objective=()), cause="objetivo", side="DEF")) == [
        "O ícone do round diz que houve desativação nossa, mas nenhuma desativação nossa foi lida."]


def test_objective_against_the_icon_does_not_light_up():
    plant = _rk(_plant("Kason", 480.0, "1:15"), objective=("Kason", "plant"))
    assert _acha("objetivo_contra_o_icone", _um(plant, cause="objetivo", side="ATK")) == []       # os dois de acordo
    assert _acha("objetivo_contra_o_icone", _um(plant, cause=None, side="ATK")) == []             # ícone não lido
    assert _acha("objetivo_contra_o_icone", _um(plant, cause="kills", side="ATK", cause_weak=True)) == []   # voto fraco não decide
    assert _acha("objetivo_contra_o_icone", _um(_rk(objective=()), cause="kills", side="ATK")) == []
    assert _acha("objetivo_contra_o_icone", _um(_rk(objective=None), cause="objetivo", side="ATK")) == []   # Objetivo não lido
    assert _acha("objetivo_contra_o_icone", _um(_rk(objective=()), cause="objetivo", side=None)) == []      # sem o lado
    assert _acha("objetivo_contra_o_icone", _um(_rk(objective=()), result="L", cause="objetivo", side="DEF")) == []
    assert _acha("objetivo_contra_o_icone", _um(_rk(objective=(None, "plant")), cause="kills", side="ATK")) == []   # sem nome
    # no round refeito o ícone é o do round original
    refeito = _rk(_plant("Kason", 480.0, "1:15"), objective=("Kason", "plant"), redone=900.0)
    assert _acha("objetivo_contra_o_icone", _um(refeito, cause="kills", side="ATK")) == []


def test_objective_empty_with_a_plant_among_the_moments():
    """O ícone do placar fraco não decide o Objetivo, e ele saía vazio com o plant na lista de lances."""
    nosso = _rk(_kill("Kason", 440.0, "0:58"), _plant("?", 445.0, "0:53"), objective=())
    (a,) = _acha("objetivo_contra_os_lances", _um(nosso, cause="objetivo", side="ATK", cause_weak=True))
    assert a.motivo == "O programa viu um plant nosso às 0:53, mas o Objetivo saiu sem ninguém."
    assert (a.nivel, a.campos, a.celula, a.leu, a.t, a.link) == (CONFERIR, ("obj",), "Objetivo", "nada nosso", 445.0, URL % 435)
    deles = _rk(_plant(THEIRS, 445.0, "0:11"), objective=())
    assert _motivos("objetivo_contra_os_lances", _um(deles, side="DEF")) == [
        "O plant deles foi visto às 0:11 e nós ganhamos o round, o que só dá com a desativação, mas o Objetivo saiu sem ninguém."]
    # com um só dos nossos vivo, a frase diz quem (só avisa: o Objetivo fica como está)
    um = _rk(_plant(THEIRS, 445.0, "0:11"), objective=())
    um.died = {"Atom", "Hotancold", "Spiritz", "Kason"}
    assert _motivos("objetivo_contra_os_lances", _um(um, side="DEF"))[0].endswith(
        "mas o Objetivo saiu sem ninguém. Dos nossos, só o GMZ estava vivo.")
    assert um.objective == ()
    assert _motivos("objetivo_contra_os_lances", _um(deles)) == [
        "Um plant foi visto às 0:11 e nós ganhamos o round, mas o Objetivo saiu sem ninguém: ou o plant é nosso, ou nós desativamos."]
    assert _motivos("objetivo_contra_os_lances", _um(_rk(_plant("?", None, "?"), objective=()))) == [
        "O programa viu um plant nosso, mas o Objetivo saiu sem ninguém."]


def test_objective_against_the_moments_does_not_light_up():
    deles = lambda **more: _rk(_plant(THEIRS, 445.0, "0:11"), **more)
    assert _acha("objetivo_contra_os_lances", _um(deles(objective=()), result="L", side="DEF")) == []     # eles ganharam com o plant
    assert _acha("objetivo_contra_os_lances", _um(deles(objective=(None, "defuse")), side="DEF")) == []    # é o objetivo_sem_autor
    assert _acha("objetivo_contra_os_lances", _um(deles(objective=("Atom", "defuse")), side="DEF")) == []
    assert _acha("objetivo_contra_os_lances", _um(deles(objective=None), side="DEF")) == []                # Objetivo não lido
    assert _acha("objetivo_contra_os_lances", _um(_rk(_kill("Atom", 440.0, "1:00"), objective=()))) == []  # sem plant nenhum
    # com o ícone firme, o alerta é o do objetivo_contra_o_icone
    firme = _um(deles(objective=()), cause="objetivo", side="DEF")
    assert _acha("objetivo_contra_os_lances", firme) == [] and len(_acha("objetivo_contra_o_icone", firme)) == 1


def test_plant_too_early():
    (a,) = _acha("plant_cedo", _um(_rk(_plant("Atom", 408.0, "2:52"), objective=("Atom", "plant"))))
    assert a.motivo == "Plant do Atom aos 2:52 de relógio (8 s de round): pode ser falso."
    assert (a.nivel, a.campos, a.celula, a.t, a.link) == (CONFERIR, (), "Objetivo", 408.0, URL % 398)
    assert _motivos("plant_cedo", _um(_rk(_plant(THEIRS, 408.0, "2:36")))) == [
        "Plant deles aos 2:36 de relógio (24 s de round): pode ser falso."]
    for clock in ("2:35", "2:34", "0:38", "?"):
        assert _acha("plant_cedo", _um(_rk(_plant("Atom", 408.0, clock)))) == [], clock
    assert _acha("plant_cedo", _um(_rk(_kill("Atom", 408.0, "2:52")))) == []                 # só o plant


def test_author_dead_before_the_plant():
    def video(t_morte):
        return _um(_rk(_morte("Atom", t_morte, "1:05"), _plant("Atom", 480.0, "0:38"), objective=("Atom", "plant")))

    (a,) = _acha("autor_morto_antes", video(453.0))
    assert a.motivo == "Plant do Atom às 0:38, e o Atom morreu às 1:05 (27 s antes)."
    assert (a.nivel, a.campos, a.celula, a.jogador, a.t, a.link) == (CONFERIR, ("obj",), "Objetivo", "Atom", 480.0, URL % 470)
    assert "(8,1 s antes)" in _motivos("autor_morto_antes", video(471.9))[0]
    assert _acha("autor_morto_antes", video(472.0)) == []                    # 8,0 s: não acende
    assert _acha("autor_morto_antes", video(485.0)) == []                    # morreu depois de plantar
    # a morte de outro jogador, o plant sem autor e o plant sem a hora
    assert _acha("autor_morto_antes", _um(_rk(_morte("GMZ", 440.0), _plant("Atom", 480.0), objective=("Atom", "plant")))) == []
    assert _acha("autor_morto_antes", _um(_rk(_morte("Atom", 440.0), _plant("?", 480.0), objective=(None, "plant")))) == []
    assert _acha("autor_morto_antes", _um(_rk(_morte("Atom", 440.0), _plant("Atom", None), objective=("Atom", "plant")))) == []


def test_author_dead_before_the_defuse():
    """A desativação é o fim do round (o banner em 500)."""
    def video(t_morte):
        return _um(_rk(_morte("Atom", t_morte, "0:20"), _plant(THEIRS, 450.0, "0:40"), objective=("Atom", "defuse")))

    (a,) = _acha("autor_morto_antes", video(485.0))
    assert a.motivo == "Desativação do Atom no fim do round, e o Atom morreu às 0:20 (15 s antes do fim)."
    assert (a.t, a.link) == (500.0, URL % 475)
    assert len(_acha("autor_morto_antes", video(491.9))) == 1 and _acha("autor_morto_antes", video(492.0)) == []


def test_plant_without_the_time():
    (a,) = _acha("plant_sem_hora", _um(_rk(_kill("GMZ", 450.0, "1:10"), _plant("Atom", None, "?"), objective=("Atom", "plant"))))
    assert a.motivo == "Plant do Atom sem a hora lida."
    assert (a.nivel, a.campos, a.celula, a.t, a.link) == (CONFERIR, (), "Objetivo", 399.0, URL % 399)   # o começo do round
    # a leitura sem relógio nenhum (de antes da 0.17.53): só para saber
    assert [a.nivel for a in _acha("plant_sem_hora", _um(_rk(_kill("GMZ", 450.0), _plant("Atom", None, "?"))))] == [SABER]
    assert _motivos("plant_sem_hora", _um(_rk(_plant(THEIRS, 470.0, "?")))) == ["Plant deles sem a hora lida."]
    assert _motivos("plant_sem_hora", _um(_rk(_plant("?", 470.0, "?")))) == ["Plant nosso (sem autor) sem a hora lida."]
    assert _acha("plant_sem_hora", _um(_rk(_plant("Atom", 470.0, "0:38")))) == []
    assert _acha("plant_sem_hora", _um(_rk(_kill("Atom", 470.0, "?")))) == []


# --- plant_longe_do_fim ---

def test_the_bomb_explodes_45_s_after_the_plant():
    maps = _um(_rk(_kill("GMZ", 450.0, "1:10"), _plant("Atom", 439.9, "1:20"), objective=("Atom", "plant")))
    (a,) = _acha("plant_longe_do_fim", maps)
    assert a.motivo == ("Plant do Atom em 7:19 do vídeo, 60 s antes do fim do round, e a bomba explode em 45 s: a hora do plant está "
                        "errada, ou não foi um plant.")
    assert (a.nivel, a.campos, a.celula, a.leu, a.round) == (CONFERIR, (), "Objetivo", "1:20", 2)
    assert (a.t, a.link) == (439.9, URL % 429)                                      # 10 s antes do plant
    # vale sem relógio nenhum no vídeo, e para o plant deles e o sem autor
    assert [a.nivel for a in _acha("plant_longe_do_fim", _um(_rk(_plant(THEIRS, 300.0)), result="L"))] == [CONFERIR]
    assert len(_acha("plant_longe_do_fim", _um(_rk(_plant("?", 300.0))))) == 1


def test_a_plant_near_the_end_or_of_a_round_without_banner_does_not_light_up():
    assert _acha("plant_longe_do_fim", _um(_rk(_plant("Atom", 454.5)))) == []        # a explosão: 45,5 s
    assert _acha("plant_longe_do_fim", _um(_rk(_plant("Atom", 440.0)))) == []        # a borda: 60 s
    assert _acha("plant_longe_do_fim", _um(_rk(_plant("Atom", None)))) == []         # sem a hora do vídeo
    assert _acha("plant_longe_do_fim", _um(_rk(_plant("Atom", 300.0)), placeholder=True)) == []
    assert _acha("plant_longe_do_fim", _um(_rk(_kill("Atom", 300.0)))) == []


# --- wl_contra_as_mortes ---

CINCO = ["Um.XYZ", "Dois.XYZ", "Tres.XYZ", "Quatro.XYZ", "Seis.XYZ"]
NOSSOS = ["Atom", "GMZ", "Hotancold", "Spiritz", "Kason"]


def _placar(deles, nossos, *mais, **more):
    """As kills de um round com tantos deles e tantos nossos mortos."""
    return _rk(*[_kill("Atom", 440.0 + i, opp=CINCO[i]) for i in range(deles)], *[_morte(NOSSOS[i], 450.0 + i) for i in range(nossos)],
               *mais, **more)


def test_the_result_that_the_deaths_do_not_allow():
    regra = "wl_contra_as_mortes"
    (a,) = _acha(regra, _um(_placar(2, 4), result="L", side="DEF"))
    assert a.motivo == ('"L" na defesa, com 4 dos 5 nossos mortos e sem plant deles: o resultado está errado, ou falta uma morte ou '
                        'um plant.')
    assert (a.nivel, a.campos, a.celula, a.leu, a.round) == (CONFERIR, (), "W/L", "L", 2)
    assert (a.t, a.link) == (500.0, URL % 497)                                      # o fim do round
    assert _motivos(regra, _um(_placar(5, 3), result="L", side="ATK")) == [
        '"L" com os 5 deles mortos e sem plant deles: o resultado está errado, ou falta uma morte ou um plant.']
    assert _motivos(regra, _um(_placar(4, 5), side="DEF")) == [
        '"W" com os 5 nossos mortos, 4 deles e sem plant nosso: o resultado está errado, ou falta uma morte ou um plant.']
    # quem saiu da partida também não está vivo
    assert len(_acha(regra, _um(_placar(4, 3, theirs=[(445.0, "saiu")]), result="L", side="ATK"))) == 1


def test_the_result_that_the_deaths_allow_does_not_light_up():
    regra = "wl_contra_as_mortes"
    deles, nosso = _plant(THEIRS, 455.0), _plant("Kason", 455.0)
    for rk, result, side in ((_placar(2, 5), "L", "DEF"), (_placar(2, 3, deles), "L", "DEF"),      # eliminados; a bomba deles
                             (_placar(2, 3), "L", "ATK"),                                          # o tempo acabou
                             (_placar(2, 3), "L", None),                                           # sem o lado, não se sabe
                             (_placar(5, 3, deles), "L", "DEF"),                                   # a bomba explodiu depois
                             (_placar(5, 5), "L", "DEF"), (_placar(5, 5), "W", "DEF"),             # os dois times: quem foi o último?
                             (_placar(3, 5, nosso), "W", "ATK"),                                   # a nossa bomba
                             (_placar(5, 2), "W", "DEF"), (_placar(3, 2), "?", "DEF")):
        assert _acha(regra, _um(rk, result=result, side=side)) == [], (result, side)


def test_the_result_is_not_judged_without_all_the_deaths():
    regra = "wl_contra_as_mortes"
    assert _acha(regra, _um(None, result="L", side="DEF")) == []
    assert _acha(regra, _um(_placar(2, 4, not_read=True), result="L", side="DEF")) == []
    assert _acha(regra, _um(_placar(2, 4), result="L", side="DEF", placeholder=True)) == []
    assert _acha(regra, _um(_placar(2, 4), result="L", side="DEF", before_recording=True)) == []
    assert _acha(regra, _um(_placar(2, 4), result="L", side="DEF", fixed_from="W")) == []          # o analista já disse


# --- personagem_contra_o_cartao ---

def test_the_written_card_against_the_icon():
    maps = _um(_rk(), picks={"Atom": "MIR", "GMZ": "ROO"}, picks_over={"Atom": ("JAG", "MIR")})
    (a,) = _acha("personagem_contra_o_cartao", maps)
    assert a.motivo == 'Atom com "mir" pelo ícone da barra de cima, e o cartão da escolha dele dizia "jag".'
    assert (a.nivel, a.campos, a.celula, a.jogador, a.leu, a.round) == (CONFERIR, ("pick:Atom",), "Personagem", "Atom", "mir", 2)
    # o que ficou já não é o da barra (corrigido para esta live), e o round de antes deste campo
    assert _acha("personagem_contra_o_cartao", _um(_rk(), picks={"Atom": "JAG"}, picks_over={"Atom": ("JAG", "MIR")})) == []
    assert _acha("personagem_contra_o_cartao", _um(_rk(), picks={"Atom": "MIR"})) == []


BANS = ["WAM", "PUL", "SOL", "MIR", "SEN", "KAI",       # 1º tempo: nossos 1-3, deles 1-3
        "ACE", "THA", "IQ", "JAG", "?", "-"]            # 2º tempo


def _picks(n, picks, defended_first=True, bans=BANS):
    """Um mapa de 12 rounds com os personagens lidos só no round ``n`` (None: um round sem número)."""
    lidos = MapBans(list(bans), defended_first) if bans is not None else None
    if n is None:
        return [_match([_round(None, 500.0, picks=picks)], bans=lidos)]
    return [_match([_round(k, 300.0 + 220.0 * k, picks=picks if k == n else {}) for k in range(1, 13)],
                   screens=[(k, 200.0 + 220.0 * k) for k in range(2, 13)], bans=lidos)]


def test_banned_operator():
    maps = _picks(2, {"GMZ": "MIR", "Atom": "ROO"})
    (a,) = _acha("personagem_banido", maps)
    assert a.motivo == 'GMZ com "mir" no round 2, e "mir" está nos bans do mapa (Deles DEF 1): um dos dois está errado.'
    assert (a.nivel, a.campos, a.celula, a.jogador, a.leu, a.round) == (CONFERIR, ("pick:GMZ",), "Personagem", "GMZ", "mir", 2)
    assert (a.t, a.link) == _inicio(maps, 2) == (639.0, URL % 639)                  # o começo do round
    # sem saber quem defendeu primeiro, a frase não diz a coluna
    assert _motivos("personagem_banido", _picks(2, {"GMZ": "MIR"}, defended_first=None)) == [
        'GMZ com "mir" no round 2, e "mir" está nos bans do mapa: um dos dois está errado.']
    # no ataque o Sens é "SENS" e nos bans é "SEN"; começando no ataque, os bans deles do 1º tempo são de atacantes
    assert _motivos("personagem_banido", _picks(1, {"Kason": "SENS"}, defended_first=False)) == [
        'Kason com "sen" no round 1, e "sen" está nos bans do mapa (Deles ATK 2): um dos dois está errado.']


def test_banned_operator_third_ban_only_from_the_fourth_round_of_the_half():
    assert _acha("personagem_banido", _picks(3, {"GMZ": "KAI"})) == []             # o 3º ban ainda não foi feito
    assert len(_acha("personagem_banido", _picks(4, {"GMZ": "KAI"}))) == 1
    assert len(_acha("personagem_banido", _picks(6, {"GMZ": "KAI"}))) == 1
    assert _acha("personagem_banido", _picks(7, {"GMZ": "KAI"})) == []             # outro tempo, outros bans
    assert len(_acha("personagem_banido", _picks(7, {"GMZ": "JAG"}))) == 1
    assert _acha("personagem_banido", _picks(6, {"GMZ": "JAG"})) == []


def test_banned_operator_does_not_light_up():
    assert _acha("personagem_banido", _picks(2, {"GMZ": "WAM"})) == []             # o ban é nosso: é do outro papel
    assert _acha("personagem_banido", _picks(2, {"GMZ": "ACE"})) == []             # nosso, do outro tempo
    assert _acha("personagem_banido", _picks(8, {"GMZ": "?", "Atom": "-"})) == []  # o "?" e o "-" não são personagem
    assert _acha("personagem_banido", _picks(2, {"GMZ": "ROO"})) == []
    assert _acha("personagem_banido", _picks(2, {})) == []
    assert _acha("personagem_banido", _picks(2, {"GMZ": "MIR"}, bans=None)) == []  # bans não procurados
    assert _acha("personagem_banido", _picks(None, {"GMZ": "MIR"})) == []          # round sem número


def _bombs(*rounds, number=1):
    """(round, lado, resultado, bomb) dos rounds com a bomb lida; os outros, até o último, ficam sem bomb e sem lado."""
    dados = {n: resto for n, *resto in rounds}
    vazio = (None, "W", "")
    return [_match([_round(n, 300.0 + 220.0 * n, dados.get(n, vazio)[1], side=dados.get(n, vazio)[0], bomb=dados.get(n, vazio)[2])
                    for n in range(1, max(dados) + 1)],
                   number=number, screens=[(n, 200.0 + 220.0 * n) for n in range(2, max(dados) + 1)])]


def test_the_lock_of_the_bombs():
    maps = _bombs((10, "DEF", "W", SALA), (11, "DEF", "L", OUTRA_SALA), (12, "DEF", "L", SALA))
    (a,) = _acha("cadeado_das_bombs", maps)
    assert a.motivo == ("Rounds 10 e 12 com Aviator / Games, e a defesa ganhou o 10: o cadeado não deixaria repetir. "
                        "Nada foi trocado.")
    assert (a.nivel, a.campos, a.celula, a.round, a.leu) == (CONFERIR, (), "Bomb", 12, "Aviator / Games")
    # o link dos dois rounds (o começo de cada um); o alerta fica no de depois
    assert a.filhos == ((10, 2399.0, URL % 2399), (12, 2839.0, URL % 2839)) and (a.t, a.link) == (2839.0, URL % 2839)
    assert (a.t, a.link) == _inicio(maps, 12)
    # no ataque a defesa ganha o round que nós perdemos; e vale também o round seguinte
    (a,) = _acha("cadeado_das_bombs", _bombs((1, "ATK", "L", SALA), (2, "ATK", "W", SALA)))
    assert a.motivo.startswith("Rounds 1 e 2 com Aviator / Games, e a defesa ganhou o 1:")
    # três seguidos: cada repetição é um alerta, no round de depois
    tres = _acha("cadeado_das_bombs", _bombs((1, "DEF", "W", SALA), (2, "DEF", "W", SALA), (3, "DEF", "W", SALA)))
    assert [(a.round, a.motivo.split(":")[0]) for a in tres] == [
        (2, "Rounds 1 e 2 com Aviator / Games, e a defesa ganhou o 1"),
        (3, "Rounds 1, 2 e 3 com Aviator / Games, e a defesa ganhou o 1 e o 2")]


def test_the_lock_does_not_light_up():
    assert _acha("cadeado_das_bombs", _bombs((10, "DEF", "L", SALA), (12, "DEF", "W", SALA))) == []     # a defesa perdeu o 10
    assert _acha("cadeado_das_bombs", _bombs((1, "ATK", "W", SALA), (2, "ATK", "L", SALA))) == []       # ganhamos no ataque
    assert _acha("cadeado_das_bombs", _bombs((9, "DEF", "W", SALA), (12, "DEF", "W", SALA))) == []      # 3 rounds depois
    assert _acha("cadeado_das_bombs", _bombs((6, "DEF", "W", SALA), (7, "DEF", "W", SALA))) == []       # outra metade
    assert _acha("cadeado_das_bombs", _bombs((6, "ATK", "L", SALA), (7, "DEF", "W", SALA))) == []
    assert _acha("cadeado_das_bombs", _bombs((1, "DEF", "W", SALA), (2, "DEF", "W", OUTRA_SALA))) == []
    assert _acha("cadeado_das_bombs", _bombs((1, "DEF", "W", "?"), (2, "DEF", "W", "?"))) == []          # bomb em dúvida
    assert _acha("cadeado_das_bombs", _bombs((1, "DEF", "W", ""), (2, "DEF", "W", ""))) == []
    assert _acha("cadeado_das_bombs", _bombs((1, None, "W", SALA), (2, None, "W", SALA))) == []          # sem o lado
    assert _acha("cadeado_das_bombs", _bombs((1, "DEF", "?", SALA), (2, "DEF", "W", SALA))) == []        # W/L não lido
    # cada mapa por si
    assert _acha("cadeado_das_bombs", [*_bombs((1, "DEF", "W", SALA)), *_bombs((2, "DEF", "W", SALA), number=2)]) == []


def test_the_lock_never_changes_erases_or_suggests_a_bomb():
    maps = _bombs((10, "DEF", "W", SALA), (11, "DEF", "W", "?"), (12, "DEF", "L", SALA))
    before = [ev.bomb for ev in maps[0].rounds]
    found = C.conferir(maps, _source(), regras=GRUPO_4, estrito=True)
    assert [ev.bomb for ev in maps[0].rounds] == before and before[9:] == [SALA, "?", SALA]
    (a,) = found
    assert a.regra == "cadeado_das_bombs" and a.campos == () and C.marcas(found) == {}
    assert not C.REGRAS["cadeado_das_bombs"].pode_subir
    assert "Dining" not in a.motivo and a.motivo.endswith("Nada foi trocado.")      # nenhuma outra bomb na frase


# --------------------------------------------------------------------------
# O vídeo inteiro: os níveis, os textos e a pureza
# --------------------------------------------------------------------------

def test_ban_read_in_two_ways():
    """A tela de revelação dá um operador e os ícones da barra, outro: na sala recriada com outro ban, o certo é o dos ícones."""
    nota = "Nosso ATK 3: DOK pela tela de revelação (os ícones davam BRA)"
    maps = [_match([_round(1, 300.0)], bans=MapBans(list(BANS), True, notes=[nota, "Deles DEF 1: KAI em só 4 de 12 leituras"]))]
    (a,) = _acha("ban_revelacao_discorda", maps)
    assert a.motivo == ("Ban lido de dois jeitos (Nosso ATK 3: DOK na tela de revelação e BRA nos ícones): vale o da revelação, a não "
                        "ser que a sala tenha sido recriada com outros bans.")
    assert (a.mapa, a.round, a.nivel, a.campos, a.celula, a.leu) == (1, 0, CONFERIR, (), "Bans", "DOK")
    for notas in ([], ["Nosso ATK 3: DOK pela tela de revelação"], ["Nosso DEF: a sala foi recriada com os mesmos bans em outra "
                                                                    "ordem (MIR AZA WAM); vale a da sala inicial"]):
        maps[0].bans.notes = notas
        assert _acha("ban_revelacao_discorda", maps) == [], notas
    maps[0].bans = None
    assert _acha("ban_revelacao_discorda", maps) == []


# --------------------------------------------------------------------------

def _video():
    """Um vídeo de dois mapas em que todas as regras do grupo 4 acendem pelo menos uma vez."""
    t = 4360.0
    r1 = _rk(_morte("GMZ", 400.0, "2:10"), _kill("GMZ", 409.0, "2:01", "Tatu.XYZ"), _kill("Atom", 430.0, "39:00", "tatu"),
             _kill("Kason", 432.0, "1:38", "Lontra.ABC"), _kill("Spiritz", 434.0, "1:36", "Aba.XYZ"),
             _kill("Hotancold", 436.0, "1:34", "Bebe.XYZ"), theirs=[(438.0, "morte")])
    r2 = _rk(_morte("Atom", 720.0, "1:22", "?"), _kill("GMZ", 725.0, "1:17", "Caco.XYZ"), _kill("GMZ", 726.0, "1:16", "Dedo.XYZ"),
             _kill("Kason", 727.0, "1:15", "Eixo.XYZ"), _kill("Spiritz", 728.0, "1:14", "Fuso.XYZ"),
             _kill("Hotancold", 729.0, "1:13", "Aba.xyz"), _plant("Kason", 700.0, "2:52"),
             icon_deaths=[("Atom", 720.0)], objective=("Kason", "plant"),
             events=[_feed("kill", "GMZ", 725.0, filled=True), _feed("kill", "GMZ", 726.0, filled=True, spliced=("x",)),
                     _feed("kill", "Kason", 727.0, solo=True), _feed("kill", "Spiritz", 728.0, by_line=True),
                     _feed("kill", "Hotancold", 729.0, copies=1), _feed("kill", "Atom", 730.0, solo=True, vacant=True)])
    r3 = _rk(_morte("Hotancold", 1002.0, "2:02", ""), _morte("Kason", 1005.0, "2:31"), _kill("Atom", 1010.0, "2:26"),
             _plant("Atom", 1040.0, "?"),
             events=[_saida("Hotancold", 1002.0), KF.FeedEvent(1010.0, "kill", "Atom", 1, 2, {0: (1010.0, 0), 1: (1010.0, 0)},
                                                                lines=(_linha(0, 1010.0, 0.1), _linha(1, 1010.0, None)))],
             objective=("Atom", "plant"))
    r1.reread_why = "o trecho dele não foi relido"
    r1.reread_fixes = [Fix("kill", "GMZ", "0", Row(400.0, "GMZ", "Lontra.XYZ", 3, 3, (300.0, 300.0)))]
    r3.reread = [Row(1004.0, "Lontra.XYZ", "Kason", 3, 3, (300.0, 300.0)), Row(1006.0, "GMZ", "Lontra.XYZ", 3, 3, (300.0, 300.0)),
                 Row(1010.0, "Atom", "Um.XYZ", 3, 3, (300.0, 300.0)), Row(1011.0, "Atom", "Tres.XYZ", 3, 3, (300.0, 300.0)),
                 Row(1012.0, "Dois.XYZ", "Spiritz", 3, 3, (300.0, 300.0))]
    r4 = _rk(_kill("Atom", 1300.0, "1:00"), _morte("Kason", 1250.0, "1:50"), _plant("Kason", 1290.0, "1:10"),
             _kill("Atom", 1329.0, "0:31"), objective=("Kason", "plant"))
    r5 = _rk(_kill("GMZ", 1400.0, "2:00"), _plant("?", 1450.0, "1:10"), events=[_feed("kill", "GMZ", 1400.0, solo=True, tiles=1)],
             objective=())                                                   # (o link dele abre 2 s depois da última kill do r4)
    villa = _match([_round(1, 500.0, kills=r1, side="DEF", bomb=SALA, picks={"GMZ": "MIR", "Atom": "?"}),
                    _round(2, 760.0, kills=r2, side="DEF", bomb=SALA, cause="kills", notes=["observação do round"]),
                    _round(3, 1101.0, "L", kills=r3, side="DEF", bomb=OUTRA_SALA, picks={"Atom": "MIR"},
                           picks_over={"Atom": ("ROO", "MIR")}),
                    _round(4, 1330.0, kills=r4, side="DEF", bomb="?"), _round(5, 1500.0, kills=r5, side="ATK", bomb="?")],
                   screens=[(2, 600.0), (3, 900.0), (4, 1200.0), (5, 1332.0)],
                   bans=MapBans(list(BANS), True, notes=["Nosso ATK 3: DOK pela tela de revelação (os ícones davam BRA)"],
                                strange=[True] + [False] * 11))
    relido = _rk(_kill("Atom", t, "1:20"), _kill("GMZ", t + 5.0, "1:15", "Um.XYZ"))
    relido.reread = [Row(t - 9.0, "Tres.XYZ", "Quatro.XYZ", 3, 3, (300.0, 300.0)), Row(t, "Atom", "Dois.XYZ", 3, 3, (300.0, 300.0)),
                 Row(t + 5.0, "GMZ", "Um.XYZ", 3, 3, (300.0, 300.0))]
    bank = _match([_round(1, t + 140.0, kills=relido),
                   RoundEvent(0.0, 0.0, 2, "?", "placar", 0.5, placeholder=True)], number=2, name="Bank")
    return [villa, bank]


def test_every_rule_lights_up_in_the_whole_video_with_the_level_of_the_table():
    found = C.conferir(_video(), _source(), regras=GRUPO_4, estrito=True)
    assert {a.regra for a in found} == set(GRUPO_4)
    for a in found:
        tabela = C.REGRAS[a.regra]
        assert a.nivel == tabela.nivel, a
        assert a.nivel != DUVIDA and a.celula == C.CELULAS[a.regra], a
        assert a.campos == tuple(C.pick(a.jogador) if c == C.PICK else c for c in tabela.campos), a
        assert a.mapa in (1, 2) and a.mapa_nome in ("Villa", "Bank"), a
    assert C.marcas(found) == {}                                         # nenhuma nasce "?": nada muda no envio
    assert C.conferir(_video(), _source(), regras=GRUPO_4) == found      # (fora do modo estrito, a mesma lista)


def test_no_text_looks_like_a_kill_doubt_of_the_upload_and_every_link_is_whole():
    from r6rounds.oficial import _UNSURE_RE

    found = C.conferir(_video(), _source(), regras=GRUPO_4, estrito=True)
    for a in found:
        for text in (a.motivo, a.leu, a.celula):
            assert not _UNSURE_RE.search(text), (a.regra, text)
        assert a.motivo.strip() == a.motivo and a.motivo.endswith(".") and "\n" not in a.motivo, a
        assert a.link == "" or LINK.fullmatch(a.link), a
        assert all(link == "" or LINK.fullmatch(link) for _, _, link in a.filhos), a
    assert not _UNSURE_RE.search(C.texto(found))
    # as frases fixas das kills fracas também
    for marca in FRACAS:
        assert not _UNSURE_RE.search(CC._frase_fraca(marca, KF.FeedEvent(1.0, "kill", "GMZ", 1, 1, copies=3)))


def test_a_video_from_a_file_has_no_link_and_keeps_the_time():
    found = C.conferir(_video(), _source(video_id=None), regras=GRUPO_4, estrito=True)
    assert {a.regra for a in found} == set(GRUPO_4)
    assert all(a.link == "" and all(link == "" for _, _, link in a.filhos) for a in found)
    assert any(a.t is not None for a in found)


def test_the_counts_change_nothing_and_give_the_same_list_twice():
    """A pureza: kills, mortes, eventos, W/L, bomb, 1º duelo, objetivo, personagens, bans e notas iguais antes e depois."""
    def kept(maps):
        return [(ev.result, ev.bomb, dict(ev.picks), list(ev.notes), ev.side, ev.cause, ev.kills and (
            dict(ev.kills.kills), set(ev.kills.died), list(ev.kills.events), ev.kills.objective, ev.kills.opening,
            list(ev.kills.moments), list(ev.kills.theirs), list(ev.kills.icon_deaths))) for m in maps for ev in m.rounds]

    maps, source = _video(), _source()
    before, source_before, was = pickle.dumps(maps), pickle.dumps(source), kept(maps)
    bans = [list(m.bans.values) if m.bans is not None else None for m in maps]
    first = C.conferir(maps, source, regras=GRUPO_4, estrito=True)
    second = C.conferir(maps, source, regras=GRUPO_4, estrito=True)
    assert first and first == second
    assert pickle.dumps(maps) == before and pickle.dumps(source) == source_before and kept(maps) == was
    assert bans == [list(m.bans.values) if m.bans is not None else None for m in maps]
    for regra in GRUPO_4:                                         # cada conta sozinha dá o mesmo que junto das outras
        assert C.conferir(maps, source, regras=[regra], estrito=True) == [a for a in first if a.regra == regra], regra
    assert pickle.dumps(maps) == before


def test_the_counts_bring_no_list_of_names():
    """Nenhum nome de adversário, de time ou de vídeo vem pronto: o módulo só tem as palavras das frases."""
    source = Path(CC.__file__).read_text(encoding="utf-8")
    assert "youtube" not in source.lower() and "docs.google" not in source.lower() and "http" not in source.lower()
    for nome in KF.NAMES:                                          # (nem os nossos: as contas leem os lances)
        assert not re.search(rf"\b{re.escape(nome)}\b", re.sub(r'""".*?"""', "", source, flags=re.S)), nome
