"""A conta do round no kill feed da grade: as dúvidas "falta 1" e "6 kills" das lives de treino, resolvidas uma a uma
olhando os recortes de todas as telas (22/12).

Os casos (``data/feed_conta_do_round.json.gz``) são as leituras de verdade do round (linhas, mensagens, as leituras da rede
e com os nicks aprendidos, as telas lidas e o "saiu"), do banner do round anterior até 6 s depois do dele; o round dá no
corte o mesmo que na live inteira. Os recortes (``data/feed_deles.npz``) são de linhas que nascem juntas em várias telas."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import numpy as np
import pytest

from r6rounds import killfeed as KF
from r6rounds.feedalt import KEY as ALT_KEY, LBL_KEY, attach, extra_events, rename_events
from r6rounds.feedcor import KEY as COR_KEY, attach as color_attach
from r6rounds.rounds import MatchMap, RoundEvent

DATA = Path(__file__).parent / "data"


def _round(name):
    """O round do caso decidido como em ``readings.replay``."""
    with gzip.open(DATA / "feed_conta_do_round.json.gz", "rt", encoding="utf-8") as fh:
        case = json.load(fh)[name]
    kills = case["kills"]
    evs = [RoundEvent(t_start=a, t_end=b, round_no=n, result=res, how="", confidence=1.0, cause=cause)
           for a, b, n, res, cause in case["rounds"]]
    maps = [MatchMap(1, evs, name="Mapa")]
    args = dict(presence=kills["presenca"], messages=(kills.get("mensagens") or {}).get("linhas"),
                profiles=KF.tile_profiles(kills["telas"]))
    first = KF.scratch_maps(maps)
    KF.decide(first, color_attach(attach(KF.from_readings(kills), kills[LBL_KEY]), kills.get(COR_KEY)), **args)
    KF.decide(maps, color_attach(attach(KF.from_readings(kills), kills[ALT_KEY]), kills.get(COR_KEY)),
              labeled=extra_events(first, kills[LBL_KEY]), renames=rename_events(first, kills[LBL_KEY]), **args)
    KF.close_counts(maps, kills)
    return evs[-1]


def _kills(ev):
    return {w: n for w, n in ev.kills.kills.items() if n}


@pytest.mark.parametrize("case, kills, died", [
    # a linha com dois nomes nossos nos moldes em que a rede vê quem matou e uma vítima de fora: "GMZ.100T -> gmz-parecido"
    ("shopify_6_4_fortress_r11", {"GMZ": 3, "Spiritz": 2}, {"Atom", "Kason"}),
    ("ssg_6_16_bank_r10", {"GMZ": 3, "Kason": 1, "Spiritz": 1}, {"Atom", "GMZ"}),
    # a kill lida pelos moldes numa tela só, com a rede certa nela e a mesma leitura noutra tela
    ("outlast_6_4_kafe_r4", {"Atom": 3, "Hotancold": 1, "Spiritz": 1}, {"GMZ", "Hotancold", "Spiritz", "Kason"}),
    # a linha empurrada lida com o nome errado contava como outra kill (6 no round)
    ("s5f_6_3_bank_r1", {"Atom": 1, "GMZ": 1, "Hotancold": 1, "Spiritz": 2}, set()),
    # a linha perdida e achada de novo atrás de um aviso contava como outra kill (6 no round), e a mesma linha como a
    # morte do Atom na leitura com os nicks aprendidos
    ("tucano_5_28_consulate_r5", {"Atom": 1, "GMZ": 1, "Hotancold": 1, "Spiritz": 1, "Kason": 1},
     {"GMZ", "Hotancold", "Spiritz"}),
])
def test_the_round_whose_count_did_not_close(case, kills, died):
    ev = _round(case)
    assert _kills(ev) == kills and ev.kills.died == died
    assert KF.round_doubts(ev) == []


def test_a_kill_line_read_as_the_death_of_its_killer_does_not_kill_him():
    """Weibo 5/6 Chalet round 8: a morte do Kason de 5148,5 entrava também como a do Atom, na leitura com os nicks
    aprendidos; a rede lê "Kason" como vítima em todas as telas (``_net_denies``)."""
    ev = _round("weibo_5_6_chalet_r8")
    assert ev.kills.died == {"Hotancold", "Spiritz", "Kason"} and sum(ev.kills.kills.values()) == 5


def test_a_death_with_their_line_under_it_is_of_the_one_the_net_sees():
    """Weibo 5/6 Chalet round 1: a morte do Hotancold (3463,0) com o fogo amigo deles entrando por baixo 1,5 s depois: a
    leitura com os nicks aprendidos a dava também ao Kason. A conta continua em 4, e o aviso diz onde olhar."""
    ev = _round("weibo_5_6_chalet_r1")
    assert ev.kills.died == {"Hotancold"} and _kills(ev) == {"Atom": 1, "GMZ": 3}
    text, = KF.round_doubts(ev)
    assert "falta 1" in text and "a linha da morte de Hotancold em 57:43 ficou na tela o tempo de duas" in text


def test_their_death_without_our_kill_closes_the_count():
    """ARIAL 6/15 Labs round 7: 4 kills nossas e a queda do Godville (8291,0, em 5 telas): a conta fecha em 5, e a dúvida
    "falta 1" vira o aviso com a hora."""
    ev = _round("arial_6_15_labs_r7")
    assert sum(ev.kills.kills.values()) == 4 and ev.kills.theirs == [(8291.0, "morte")]
    assert KF.round_doubts(ev) == []
    note, = KF.round_notes(ev)
    assert "4 kills" in note and "2:18:11" in note and "fogo amigo ou suicídio deles" in note


def test_their_team_kill_before_our_first_line_is_signaled():
    """Liquid 11/3 Villa round 10: "Jv92.TLAW -> Maia.TLAW" (5842,0) antes da morte do Atom (5878,5): o primeiro duelo
    continua o do Atom, com o aviso para o analista (os rounds com TK deles na abertura ele guarda à parte)."""
    ev = _round("liquid_11_3_villa_r10")
    assert ev.kills.opening == ("Atom", "OPD") and ev.kills.their_teamkill == 5842.0
    assert KF.round_doubts(ev) == [] and any("a 1ª linha do feed" in x and "1:37:22" in x for x in KF.round_notes(ev))


def test_their_line_read_as_our_kill_on_one_tile_is_not_ours():
    """SSG 6/16 pt 2 Border round 11: "Raid.SSG -> Dream.SSG" (5480,5), a 1ª linha do round, lida numa tela só como
    kill do GMZ: a conta do round a punha nele. As outras quatro telas não leem nome nosso (``feeddeles``)."""
    ev = _round("ssg_6_16_border_r11")
    assert _kills(ev) == {"GMZ": 1, "Hotancold": 2, "Kason": 1} and ev.kills.opening == ("Hotancold", "OPK")
    assert ev.kills.their_teamkill == 5480.5 and KF.round_doubts(ev) == []


def test_the_enemy_who_left_the_game_explains_the_missing_kill():
    """ZAKKILLA 7/16 Border round 3: "ZakKilla.BD has left the game" (6839,5) e 4 kills nossas."""
    ev = _round("zakkilla_7_16_border_r3")
    assert ev.kills.theirs == [(6839.5, "saiu")] and KF.round_doubts(ev) == []
    assert any("um adversário saiu do jogo em 1:53:59" in x for x in KF.round_notes(ev))


def test_the_missing_kill_with_the_feed_unread_is_of_the_only_one_alive():
    """Tryout 5/5 Labs round 7: o vídeo em tela cheia de 12664 a 12672 e só o Atom vivo: a 5ª kill é dele."""
    ev = _round("tryout_5_5_labs_r7")
    assert _kills(ev) == {"Atom": 2, "Hotancold": 2, "Spiritz": 1}
    assert [e.filled for e in ev.kills.events if e.kind == "kill" and e.who == "Atom"].count(True) == 1
    assert ev.kills.opening == ("Gomez", "OPD") and KF.round_doubts(ev) == []


def _match(events, died=(), result="W", cause="kills"):
    """O 2º round do mapa (do banner de 10 s ao de 200 s), decidido com ``events``: (hora, tipo, quem)."""
    evs = [RoundEvent(t_start=10.0, t_end=13.0, round_no=1, result="W", how="", confidence=1.0),
           RoundEvent(t_start=200.0, t_end=203.0, round_no=2, result=result, how="", confidence=1.0, cause=cause)]
    rk = KF.RoundKills()
    for t, kind, who in events:
        rk.events.append(KF.FeedEvent(t, kind, who, 1, 3, {}))
        if kind == "kill":
            rk.kills[who] = rk.kills.get(who, 0) + 1
        else:
            rk.died.add(who)
    evs[1].kills = rk
    return [MatchMap(1, evs, name="Mapa")], evs[1]


ALONE = [(100.0, "kill", "Atom"), (101.0, "kill", "GMZ"), (102.0, "kill", "Kason"), (103.0, "kill", "Kason"),
         (110.0, "morte", "GMZ"), (111.0, "morte", "Hotancold"), (112.0, "morte", "Spiritz"), (113.0, "morte", "Kason")]


@pytest.mark.parametrize("events, presence, added", [
    (ALONE, [[0, 0.0, 130.0], [1, 0.0, 128.0], [0, 140.0, 210.0]], 1),        # 10 s sem tela nenhuma, só o Atom vivo
    (ALONE, [[0, 0.0, 130.0], [1, 0.0, 210.0]], 0),                           # uma tela seguiu o feed
    (ALONE, [[0, 0.0, 130.0], [0, 132.0, 210.0]], 0),                         # 2 s: a linha duraria até a volta
    (ALONE, None, 0),                                                         # leitura antiga: não dá para saber
    (ALONE[:-1], [[0, 0.0, 130.0], [0, 140.0, 210.0]], 0),                    # o Kason também vivo
    (ALONE[1:], [[0, 0.0, 130.0], [0, 140.0, 210.0]], 0),                     # faltam 2
    (ALONE, [[0, 0.0, 105.0], [0, 112.5, 210.0]], 0),                         # no trecho ainda havia outros vivos
])
def test_only_one_missing_kill_with_only_one_alive_in_the_gap_is_filled(monkeypatch, events, presence, added):
    monkeypatch.setattr(KF, "tile_profiles", lambda tiles: {0: 0, 1: 0, 2: 0})
    maps, ev = _match(events)
    assert KF.close_counts(maps, {"telas": [], "presenca": presence}) == added
    assert ev.kills.kills.get("Atom", 0) == sum(k == "kill" and w == "Atom" for _, k, w in events) + added


def test_their_deaths_only_count_inside_the_round_and_the_leaver_alone(monkeypatch):
    monkeypatch.setattr(KF, "tile_profiles", lambda tiles: {})
    # (102,5: meio segundo depois de uma kill nossa, como no SSG 7/31 Labs round 2)
    said = {"lista": [[150.0, None, 0.1]], "deles": [[5.0, 5, 0.7], [102.5, 5, 0.7], [300.0, 5, 0.7]]}
    maps, ev = _match(ALONE[:3])
    KF.close_counts(maps, {"saiu": said})
    assert ev.kills.theirs == [(102.5, "morte"), (150.0, "saiu")] and KF.round_doubts(ev) == []
    # mais de um saindo: a partida acabou ou foi recriada
    maps, ev = _match(ALONE[:3])
    KF.close_counts(maps, {"saiu": {"lista": [[150.0, None, 0.1], [155.0, "Atom", 0.9]], "deles": []}})
    assert ev.kills.theirs == [] and "faltam 2" in KF.round_doubts(ev)[0]


def test_the_summary_says_who_shows_their_death(monkeypatch, tmp_path):
    """resultado.txt: na grade não há TAB; quem mostra a morte deles é o feed. E o round refeito no remake é explicado."""
    from r6rounds.report import summary_text
    from r6rounds.video import VideoSource

    monkeypatch.setattr(KF, "tile_profiles", lambda tiles: {})
    maps, ev = _match(ALONE[:4])
    KF.close_counts(maps, {"saiu": {"lista": [], "deles": [[102.5, 5, 0.7]]}})
    assert KF.round_doubts(ev) == [] and len(KF.round_notes(ev)) == 1
    source = VideoSource(path=tmp_path / "v.mp4", title="x")
    assert "Conferir os kills (a conta do round não fecha, ou o feed mostra morte ou saída deles sem kill nossa):" in (
        summary_text(source, maps))
    maps, ev = _match([*ALONE[:4], (104.0, "kill", "Atom")])
    ev.kills.redone = 900.0
    assert "(a conta do round não fecha, ou os kills são os do round refeito no remake):" in summary_text(source, maps)


def test_the_doubt_says_which_line_stayed_the_time_of_two():
    maps, ev = _match(ALONE)
    ev.kills.events[0].lines = [KF.Line(t, 100.0, 22, []) for t in (1, 2, 3)]
    text, = KF.round_doubts(ev)
    assert "falta 1" in text and "a linha da kill de Atom em 1:40 ficou na tela o tempo de duas" in text
    ev.kills.events[0].lines = [KF.Line(1, 100.0, 22, []), KF.Line(2, 100.0, 11, [])]          # numa tela só: a tela travou
    assert "tempo de duas" not in KF.round_doubts(ev)[0]


# ------------------------------------------------------------------ as linhas deles pelos recortes (feeddeles)

def _found(cases):
    from r6rounds import feeddeles

    with np.load(DATA / "feed_deles.npz") as z:
        keep = [i for c in cases for i in np.flatnonzero(z["caso"] == c)]
        lines_ = []
        for i in keep:
            t = float(z["t"][i])
            ln = KF.Line(int(z["tela"][i]), t, int(z["n"][i]),
                         [KF.Obs(t, 0, [(0.0, False, 0.0, False)] * len(KF.NAMES), (0.0, False, 0.0, False))])
            if not np.isnan(z["rede"][i]).any():
                ln.net_all = [float(x) for x in z["rede"][i]]
            lines_.append(ln)
        crops = {"recortes": [z[f"r{i}"] for i in keep], "linha": np.arange(len(keep)), "obs": np.zeros(len(keep), int),
                 "t": z["t"][keep], "tela": z["tela"][keep]}
    return feeddeles.find({}, crops, lines_)


@pytest.mark.parametrize("case, t", [("queda", 8291.0), ("fogo_amigo", 5842.0)])
def test_their_suicide_and_team_kill_are_found_on_the_feed(case, t):
    out, gone = _found([case])
    assert [round(x[0]) for x in out] == [round(t)] and out[0][1] >= 3 and gone == []


@pytest.mark.parametrize("case", ["aviso_grande", "boneco", "bomb_sites", "chat", "kill_nossa", "morte_nossa"])
def test_what_is_the_same_on_every_tile_but_is_not_their_death(case):
    assert _found([case]) == ([], [])


def test_a_message_repeated_in_the_live_is_not_a_death():
    """"Friendly Fire is now active", uma por round: o mesmo desenho longe no tempo."""
    assert _found(["ff"])[0] == []


def test_the_left_the_game_message_missed_by_feedmsg_goes_to_who_left():
    out, gone = _found(["saiu"])
    assert out == [] and len(gone) == 1 and round(gone[0][0], 1) == 6839.5 and len(gone[0][1]) >= 3


# ------------------------------------------------------------------ revisão da 0.17.49

@pytest.mark.parametrize("presence, added", [
    ([[0, 0.0, 130.0], [0, 134.0, 210.0]], 0),        # 4 s: a linha (5,5 s) apareceria na volta do feed
    ([[0, 0.0, 130.0], [0, 135.5, 210.0]], 1),
    ([[0, 0.0, 196.0], [0, 199.0, 210.0]], 0),        # o fim do round, 3 s
    ([[0, 0.0, 196.0], [0, 202.0, 210.0]], 1),        # ... e o feed só volta 2 s depois do banner
    ([[0, 0.0, 201.0]], 0),                          # a leitura acaba com o banner: não há trecho escondido
])
def test_the_gap_must_hide_a_whole_line(monkeypatch, presence, added):
    monkeypatch.setattr(KF, "tile_profiles", lambda tiles: {0: 0})
    maps, ev = _match(ALONE)
    assert KF.close_counts(maps, {"telas": [], "presenca": presence}) == added


def test_the_only_one_alive_is_not_the_one_the_icons_saw_dying(monkeypatch):
    monkeypatch.setattr(KF, "tile_profiles", lambda tiles: {0: 0})
    maps, ev = _match(ALONE)
    ev.kills.died.add("Atom")
    ev.kills.icon_deaths.append(("Atom", 120.0))
    assert KF.close_counts(maps, {"telas": [], "presenca": [[0, 0.0, 130.0], [0, 140.0, 210.0]]}) == 0


@pytest.mark.parametrize("side, kills", [(0.02, 4), (None, 4), (0.95, 5)])
def test_our_kill_with_their_fall_at_the_same_time_stays(monkeypatch, side, kills):
    """A kill da CONTA-F na linha da morte só deles sai; com a cor de kill nossa é outra linha, que entrou junto."""
    monkeypatch.setattr(KF, "tile_profiles", lambda tiles: {})
    maps, ev = _match(ALONE)
    ev.kills.events.append(KF.FeedEvent(150.0, "kill", "Atom", 1, 1, {}, filled=True, side=side))
    ev.kills.kills["Atom"] += 1
    KF.close_counts(maps, {"saiu": {"lista": [], "deles": [[150.0, 5, 0.7]]}})
    assert sum(ev.kills.kills.values()) == kills


def test_the_round_with_the_kills_of_the_redone_one_ignores_the_feed_of_the_original(monkeypatch):
    """5F 5/25 Fortress round 7: o fogo amigo deles é do original, que não valeu; as kills são do round refeito."""
    monkeypatch.setattr(KF, "tile_profiles", lambda tiles: {})
    maps, ev = _match([(500.0, "kill", "Atom")])
    ev.kills.redone = 520.0
    KF.close_counts(maps, {"saiu": {"lista": [], "deles": [[190.0, 5, 0.7]]}})
    assert ev.kills.theirs == [] and ev.kills.their_teamkill is None


def _twice(gap=2.5, pushed=True, both=(2, 3, 4)):
    """Duas kills do Kason a ``gap`` s: as telas de ``both`` mostram as duas linhas (a velha empurrada para cima) e as
    outras emendaram a 2ª na 1ª, numa trilha só de até HELD_LIFE quadros."""
    from tests.test_killfeed_ultima import _line

    out, n = [], int(gap * 2)
    for tile in range(5):
        ln = _line(tile, 250.0, n=n, kill={"Kason": 0.90})
        if tile not in both:
            ln.seen = 11 + n
            ln.obs = [KF.Obs(250.0 + 0.5 * i, 0, ln.obs[0].names, ln.obs[0].you) for i in range(6)]
            out.append(ln)
            continue
        out += [ln, _line(tile, 250.0 + gap, kill={"Kason": 0.90})]
        if pushed:
            out.append(_line(tile, 250.0 + gap, n=11 - n, pos=1, kill={"Kason": 0.90}))
    return out


@pytest.mark.parametrize("gap", [2.0, 2.5])
def test_two_kills_in_a_row_on_the_tiles_with_both_lines_are_two(gap):
    """``_held``: três telas mostram as duas linhas do Kason ao mesmo tempo, e as outras duas seguem uma trilha só (a 2ª
    emendada na 1ª). São duas kills. Sem a linha velha empurrada em nenhuma tela, é a mesma linha achada de novo."""
    from tests.test_killfeed_curta import _round as decided
    from tests.test_killfeed_ultima import _background

    assert decided(_background() + _twice(gap), result="L").kills == {"Kason": 2}
    assert decided(_background() + _twice(gap, pushed=False), result="L").kills == {"Kason": 1}
