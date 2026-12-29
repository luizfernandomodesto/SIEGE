"""O kill feed relido linha por linha (``releitura``) e as quatro regras da conferência que o comparam com o que o programa decidiu
(0.17.63, pedido do analista em 29/12: "os erros que você consegue pegar, o programa também tem que pegar").

Tudo aqui é inventado: as linhas, os vídeos, os nomes dos adversários e as "letras" (manchas sorteadas, uma por nome)."""

from __future__ import annotations

import json
import zlib
from types import SimpleNamespace

import numpy as np
import pytest

from r6rounds import conferencia as C
from r6rounds import killfeed as KF
from r6rounds import oponente, readings
from r6rounds import releitura as R
from r6rounds.momentos import DEATH, KILL, Moment
from r6rounds.rounds import MatchMap, RoundEvent

OURS = ["Atom", "GMZ", "Hotancold", "Kason", "Spiritz"]
THEIRS = ["Fulano.XYZ", "Beltrano.XYZ", "Sicrano.XYZ", "Zutano.XYZ", "Mengano.XYZ"]
NAMES = [*OURS, *THEIRS, R.YOU]
REGRAS = ("releitura_kills", "releitura_morte", "releitura_duelo", "releitura_tk", "releitura_nao_feita")


# ------------------------------------------------------------------ as leituras de cada tela, sem imagem

class Feed:
    """As leituras de um vídeo inventado: cada linha física vista nas telas dadas, no formato de ``releitura.read``."""

    def __init__(self):
        self.items, self.lines, self.plays = [], [], []

    def line(self, t, killer, victim, tiles=(0, 1, 2), like=(.95, .95), gap=(200., 200.), pos=0, lag=(0., .5, 1.), part=0):
        """``killer`` e ``victim`` podem ser {tela: nome} ("YOU" na tela do dono)."""
        for tile in tiles:
            k, v = (x if isinstance(x, str) else x.get(tile, x[None]) for x in (killer, victim))
            at = t + lag[tile % len(lag)]
            self.items.append([len(self.lines), part, at, tile, NAMES.index(k), like[0], gap[0], 0, NAMES.index(v), like[1], gap[1], 0])
            self.lines.append({"tela": tile, "t": at, "n": 11, "obs": [[at + q / 2, pos] for q in range(4)]})
        return self

    def unread(self, t, kind, who, tiles=(7, 8)):
        """Um lance do programa ("kill" ou "morte") em telas que o leitor não lê."""
        self.plays.append([0, 2, kind, who, [len(self.lines) + n for n in range(len(tiles))], "?"])
        self.lines += [{"tela": tile, "t": t, "n": 11, "obs": [[t, 0]]} for tile in tiles]
        return self

    def saved(self) -> dict:
        return {"linhas": self.lines, oponente.KEY: {"lances": self.plays},
                R.KEY: {"leitor": R.READER, "nossos": OURS, "deles": THEIRS, "telas": [0, 1, 2], "linhas": self.items, "motivo": "",
                        "trechos": [[0., 1e6]], "tempo": 1.}}

    def rows(self):
        return R.in_order(R.transcribe(self.items, NAMES, R.owners(self.items, NAMES, OURS), self.lines), self.lines)

    def text(self):
        return [f"{r.killer} > {r.victim}" for r in self.rows() if r.sure]


def test_the_same_line_on_three_screens_is_one_row():
    rows = Feed().line(100., "Atom", "Fulano.XYZ").line(110., "Beltrano.XYZ", "Atom").rows()
    assert [(r.killer, r.victim, r.tiles, r.seen) for r in rows] == [("Atom", "Fulano.XYZ", 3, 3), ("Beltrano.XYZ", "Atom", 3, 3)]
    assert rows[0].t == 100.5 and rows[0].gaps == (600., 600.) and len(rows[0].lines) == 3              # (a hora do meio, a folga somada)


def test_a_weak_name_alone_says_nothing_but_the_screens_add_up():
    """A mensagem "Fulano has found the bombs" casa um pouco com um nome, numa tela só: não é linha. As duas telas tapadas que dizem
    fracamente o mesmo, e uma terceira que o lê bem, são."""
    assert Feed().line(100., "Atom", "Fulano.XYZ", tiles=(0,), like=(.95, .65), gap=(200., 30.)).text() == []
    weak = Feed().line(100., "Atom", "Fulano.XYZ", tiles=(0, 1), like=(.80, .70), gap=(22., 25.))
    assert weak.text() == []                                                                 # (nenhuma tela lê o morto bem)
    weak.line(100., "Atom", "Fulano.XYZ", tiles=(2,), like=(.80, .90), gap=(30., 150.))
    assert weak.text() == ["Atom > Fulano.XYZ"]


def test_two_kills_at_the_same_time_stay_two_rows():
    feed = Feed().line(100., "Atom", "Fulano.XYZ", pos=1).line(100., "Atom", "Beltrano.XYZ", pos=0)
    assert feed.text() == ["Atom > Fulano.XYZ", "Atom > Beltrano.XYZ"]


def test_the_owner_of_the_screen_is_named_by_the_others():
    feed = Feed()
    for n, theirs in enumerate(THEIRS[:3]):
        feed.line(100. + 10 * n, {0: "YOU", None: "Kason"}, theirs)
    assert R.owners(feed.items, NAMES, OURS) == {0: "Kason"}
    feed.line(140., "YOU", "Zutano.XYZ", tiles=(0,))                                          # (a linha que só a tela dele mostra)
    assert feed.text()[-1] == "Kason > Zutano.XYZ" and "YOU" not in " ".join(feed.text())
    # sem ninguém que diga quem é o dono, a linha fica com "YOU", e nenhuma regra a conta para ninguém
    assert Feed().line(100., "YOU", "Fulano.XYZ", tiles=(0,)).text() == ["YOU > Fulano.XYZ"]


def test_without_another_screen_the_owner_is_the_only_one_never_named_there():
    feed = Feed()
    for n, who in enumerate(("YOU", "Atom", "GMZ", "Hotancold", "Spiritz")):
        feed.line(100. + 10 * n, who, THEIRS[n], tiles=(0,))
    assert R.owners(feed.items, NAMES, OURS) == {0: "Kason"} and feed.text()[0] == "Kason > Fulano.XYZ"
    assert R.owners(feed.items[:-1], NAMES, OURS) == {}                                       # (faltam dois: não dá para saber)


def test_the_line_sliding_into_the_screen_is_not_a_death_of_the_killer():
    """No quadro em que ela entra, o nome de quem matou passa pelo lugar do morto, sem ninguém antes dele."""
    feed = Feed().line(100., "GMZ", "Fulano.XYZ").line(99.5, "Atom", "GMZ", tiles=(0,), like=(.2, .9), gap=(0., 90.))
    assert [(r.killer, r.victim) for r in feed.rows()] == [("GMZ", "Fulano.XYZ")]
    # em duas telas é linha mesmo: caiu ou se matou logo depois de matar
    feed = Feed().line(100., "GMZ", "Fulano.XYZ").line(101., "Atom", "GMZ", tiles=(0, 1), like=(.2, .9), gap=(0., 90.))
    assert [(r.killer, r.victim) for r in feed.rows()] == [("GMZ", "Fulano.XYZ"), ("", "GMZ")]


def test_nobody_dies_twice():
    """O segundo matador do mesmo morto, lido por pouco numa tela, é a linha dele mal lida; lidos os dois com sobra, ficam as duas."""
    feed = Feed().line(100., "GMZ", "Fulano.XYZ", tiles=(1, 2)).line(100., "Atom", "Fulano.XYZ", tiles=(0,), gap=(45., 200.))
    assert feed.text() == ["GMZ > Fulano.XYZ"]
    feed = Feed().line(100., "GMZ", "Fulano.XYZ", tiles=(1, 2)).line(100., "Atom", "Fulano.XYZ", tiles=(0,), gap=(140., 200.))
    assert sorted(feed.text()) == ["Atom > Fulano.XYZ", "GMZ > Fulano.XYZ"]


def test_two_lines_on_the_screen_at_once_are_two_even_with_the_same_names():
    """Um adversário que o programa não conhece sai com o nome de outro, ou sem nome: as duas linhas do Kason à vista no mesmo quadro."""
    feed = Feed().line(100., "Kason", "Fulano.XYZ", pos=1).line(100., "Kason", "Fulano.XYZ", pos=0, gap=(200., 5.))
    assert [(r.killer, r.sure) for r in feed.rows()] == [("Kason", True), ("Kason", False)]
    maps = video([], [kill("Kason", 500.), kill("Kason", 501.)],
                 feed=Feed().line(500., "Kason", "Fulano.XYZ", pos=1).line(500., "Kason", "Fulano.XYZ", pos=0, gap=(200., 12.)))
    assert alerts(maps) == []


def test_without_the_five_names_the_same_victim_may_be_two():
    rows = [R.transcribe(feed.items, names, {}, feed.lines) for names in (NAMES, [*NAMES[:9], R.YOU])
            for feed in [Feed().line(100., "Kason", "Fulano.XYZ").line(130., "Kason", "Fulano.XYZ")]]
    assert [len(x) for x in rows] == [1, 2]


def test_nobody_in_the_place_of_the_killer_goes_by_most_of_the_screens():
    feed = Feed().line(100., "Atom", "Fulano.XYZ", tiles=(0, 1), like=(.4, .95))
    feed.line(100., "Atom", "Fulano.XYZ", tiles=(2,), like=(.7, .95), gap=(8., 200.))
    [row] = feed.rows()
    assert (row.killer, row.victim, row.sure, row.dead) == ("", "Fulano.XYZ", False, True)
    [row] = Feed().line(100., "Atom", "Fulano.XYZ", like=(.7, .95), gap=(8., 200.)).rows()
    assert row.killer == R.UNKNOWN


@pytest.mark.parametrize("killer, victim, dead", [(200., 36., True), (60., 36., False), (200., 20., False), (0., 45., True)])
def test_the_dead_one_needs_less_when_the_killer_is_clear(killer, victim, dead):
    [row] = Feed().line(100., "Fulano.XYZ", "Atom", tiles=(0,), gap=(killer, victim)).rows()
    assert row.dead is dead and not row.sure


def test_a_screen_that_reads_another_killer_takes_from_the_gap():
    feed = Feed().line(100., {0: "Atom", None: "GMZ"}, "Fulano.XYZ")
    # (dois nomes certos e diferentes para o mesmo morto: são duas linhas lidas, nenhuma some calada)
    assert sorted(feed.text()) == ["Atom > Fulano.XYZ", "GMZ > Fulano.XYZ"]
    feed = Feed().line(100., "GMZ", "Fulano.XYZ", tiles=(1, 2)).line(100., "Atom", "Fulano.XYZ", tiles=(0,), like=(.70, .95), gap=(30., 200.))
    [row] = feed.rows()
    assert (row.killer, row.tiles, row.seen, row.gaps) == ("GMZ", 2, 3, (370., 600.))


def test_the_order_is_the_one_the_screens_show():
    """A tela 2 atrasa: pela hora do meio a morte viria antes. Quem decide é a tela que mostra as duas: a de cima entrou antes."""
    feed = Feed().line(102., "Atom", "Fulano.XYZ", tiles=(0,), pos=1).line(101., "Beltrano.XYZ", "Atom", tiles=(0,), lag=(1.,), pos=0)
    assert feed.text() == ["Atom > Fulano.XYZ", "Beltrano.XYZ > Atom"]
    feed = Feed().line(100., "Atom", "Fulano.XYZ", tiles=(0,)).line(103., "Beltrano.XYZ", "Atom", tiles=(1,), lag=(0.,))
    assert feed.text() == ["Atom > Fulano.XYZ", "Beltrano.XYZ > Atom"]                        # (nenhuma tela com as duas: a hora)


# ------------------------------------------------------------------ a transcrição nos rounds, na análise e na refação

def video(*rounds, feed: Feed, read=True):
    """Um mapa: cada round é (os lances do programa, o 1º duelo); o banner do round n em 400 x n."""
    evs = []
    for n, moments in enumerate(rounds, 1):
        kills: dict[str, int] = {}
        for m in moments:
            if m.kind == KILL:
                kills[m.who] = kills.get(m.who, 0) + 1
        events = [KF.FeedEvent(m.t, "kill" if m.kind == KILL else "morte", m.who, 1, 3, {i: (m.t, 0) for i in range(3)},
                               lines=(KF.Line(0, m.t, 11, []),)) for m in moments if m.t is not None]
        rk = KF.RoundKills(kills, {m.who for m in moments if m.kind == DEATH}, events, moments=list(moments))
        evs.append(RoundEvent(400. * n, 400. * n + 2, n, "W", "", .9, kills=rk))
    maps = [MatchMap(1, evs, "Villa")]
    if read:
        R.fill(maps, feed.saved())
    return maps


def kill(who, t):
    return Moment(who, KILL, "1:00", t, "", "Fulano.XYZ")


def death(who, t):
    return Moment(who, DEATH, "1:00", t, "", "Fulano.XYZ")


def alerts(maps):
    return [(a.regra, a.round, a.jogador, a.motivo, a.t) for a in C.conferir(maps, regras=REGRAS, estrito=True)]


def test_nothing_lights_when_the_feed_says_the_same():
    feed = Feed().line(500., "Atom", "Fulano.XYZ").line(510., "Beltrano.XYZ", "GMZ").line(520., "Sicrano.XYZ", "Beltrano.XYZ")
    maps = video([], [kill("Atom", 500.), death("GMZ", 510.)], feed=feed)
    assert [len(ev.kills.reread) for ev in maps[0].rounds] == [0, 3] and alerts(maps) == []


def test_without_the_key_the_rules_never_light():
    feed = Feed().line(500., "Atom", "Fulano.XYZ")
    maps = video([], [kill("GMZ", 500.)], feed=feed, read=False)
    R.fill(maps, {"linhas": feed.lines})                                                      # (leitura de antes da 0.17.63)
    assert maps[0].rounds[1].kills.reread is None and alerts(maps) == []


def test_the_video_that_was_not_reread_says_so():
    """Sem este alerta, o silêncio das outras regras pareceria que as duas leituras concordam. É um só, da live inteira."""
    maps = video([], [kill("GMZ", 500.)], feed=Feed(), read=False)
    R.fill(maps, {"linhas": [], R.KEY: R.nothing("não li o nick de Kason")})
    [(regra, n, who, motivo, _)] = alerts(maps)
    assert (regra, n, who) == ("releitura_nao_feita", 0, "")
    assert motivo == ("Não consegui reler o kill feed desta live linha por linha (não li o nick de Kason): kills, mortes e 1º duelo dela "
                      "ficaram sem essa segunda conferência.")


def test_a_broken_reading_leaves_the_rounds_without_it():
    feed = Feed().line(500., "Atom", "Fulano.XYZ")
    maps = video([], [kill("GMZ", 500.)], feed=feed)
    saved = feed.saved()
    saved[R.KEY]["linhas"] = [["torto"]]
    R.fill(maps, saved)
    assert all(ev.kills.reread is None for ev in maps[0].rounds)
    [(regra, *_, motivo, _)] = alerts(maps)
    assert regra == "releitura_nao_feita" and "linha por linha (a releitura parou no meio):" in motivo


def test_a_round_the_analysis_did_not_have_is_left_alone():
    """Só os trechos dos rounds da análise foram relidos: o round que a refação pôs em outro lugar fica sem a transcrição."""
    feed = Feed().line(500., "Atom", "Fulano.XYZ")
    maps, saved = video([], [kill("GMZ", 500.)], [kill("GMZ", 1000.)], feed=feed, read=False), feed.saved()
    saved[R.KEY]["trechos"] = [[0., 810.]]
    R.fill(maps, saved)
    assert [ev.kills.reread is None for ev in maps[0].rounds] == [False, False, True]
    [alert] = C.conferir(maps, regras=["releitura_nao_feita"], estrito=True)
    assert (alert.mapa, alert.round, [n for n, *_ in alert.filhos]) == (1, 0, [3])
    assert alert.motivo == ("Não consegui reler o kill feed linha por linha no round 3: kills, mortes e 1º duelo ficaram sem essa segunda "
                            "conferência.")


def test_the_first_seconds_still_show_the_round_before():
    """A linha do fim do round 1, achada de novo logo depois do banner dele, não é do round 2."""
    feed = Feed().line(398., "Atom", "Fulano.XYZ").line(404., "Atom", "Beltrano.XYZ").line(600., "GMZ", "Fulano.XYZ")
    maps = video([kill("Atom", 398.), kill("Atom", 402.)], [kill("GMZ", 600.)], feed=feed)
    assert [[str(x.victim) for x in ev.kills.reread] for ev in maps[0].rounds] == [["Fulano.XYZ", "Beltrano.XYZ"], ["Fulano.XYZ"]]
    assert alerts(maps) == []


def test_a_kill_too_many_says_what_the_feed_shows_there():
    feed = Feed().line(500., "Kason", "Fulano.XYZ").line(520., "Sicrano.XYZ", "Beltrano.XYZ")
    [(regra, n, who, motivo, t)] = alerts(video([], [kill("Kason", 500.), kill("Kason", 521.)], feed=feed))
    assert (regra, n, who, t) == ("releitura_kills", 2, "Kason", 521.)
    assert motivo == ("O programa contou 2 kills do Kason; relendo o feed linha por linha, vejo 1 (Fulano.XYZ em 8:20 do vídeo). "
                      "Perto de 8:41 do vídeo o feed diz Sicrano.XYZ > Beltrano.XYZ.")
    [(*_, motivo, _)] = alerts(video([], [kill("Kason", 500.), kill("Kason", 600.)], feed=feed))
    assert motivo.endswith("Não achei a linha do lance de 10:00 do vídeo.")


def test_a_kill_not_counted_gives_the_second_of_the_line():
    feed = Feed().line(500., "Kason", "Fulano.XYZ").line(520., "Kason", "Beltrano.XYZ")
    [(regra, _, who, motivo, t)] = alerts(video([], [kill("Kason", 500.)], feed=feed))
    assert (regra, who, t) == ("releitura_kills", "Kason", 520.5)
    assert motivo.endswith("vejo 2 (Fulano.XYZ em 8:20 e Beltrano.XYZ em 8:40 do vídeo). "
                           "A que o programa não contou: Beltrano.XYZ em 8:40 do vídeo.")
    # duas a mais, no plural; e nenhuma contada, sem repetir a lista
    feed.line(540., "Kason", "Sicrano.XYZ")
    [(*_, motivo, _)] = alerts(video([], [kill("Kason", 500.)], feed=feed))
    assert motivo.endswith("As que o programa não contou: Beltrano.XYZ em 8:40 e Sicrano.XYZ em 9:00 do vídeo.")
    [motivo] = [motivo for regra, *_, motivo, _ in alerts(video([], [], feed=feed)) if regra == "releitura_kills"]
    assert motivo == ("O programa não contou nenhuma kill do Kason; relendo o feed linha por linha, vejo 3 (Fulano.XYZ em 8:20, "
                      "Beltrano.XYZ em 8:40 e Sicrano.XYZ em 9:00 do vídeo).")


def test_the_line_that_could_not_be_read_speaks_for_the_program():
    """Uma linha com quem matou ilegível pode ser a kill que o programa contou: não é alerta."""
    feed = Feed().line(500., "Kason", "Fulano.XYZ").line(520., "Atom", "Beltrano.XYZ", like=(.7, .95), gap=(5., 200.))
    assert alerts(video([], [kill("Kason", 500.), kill("Kason", 520.)], feed=feed)) == []
    # ... mas a de um adversário que já tinha morrido, não (é a mesma linha, mal lida), nem a que ninguém matou
    for like, victim in ((.7, "Fulano.XYZ"), (.3, "Beltrano.XYZ")):
        feed = Feed().line(500., "Kason", "Fulano.XYZ").line(520., "Atom", victim, like=(like, .95), gap=(5., 200.))
        assert [x[0] for x in alerts(video([], [kill("Kason", 500.), kill("Kason", 520.)], feed=feed))] == ["releitura_kills"]


def test_a_death_with_no_killer_on_one_screen_does_not_accuse_the_program():
    """Quem morre sozinho no treino, antes do round 1: só a tela dele mostra. Com quem matou, ou em duas telas, é morte."""
    alone, killed = {"like": (.3, .95), "gap": (0., 200.)}, {}
    for how, tiles, found in (alone, (0,), []), (alone, (0, 1), ["releitura_morte"]), (killed, (0,), ["releitura_morte", "releitura_duelo"]):
        feed = Feed().line(500., "Sicrano.XYZ", "GMZ", tiles=tiles, **how).line(520., "Atom", "Fulano.XYZ")
        assert [x[0] for x in alerts(video([], [kill("Atom", 520.)], feed=feed))] == found
    # e a morte que o programa contou, com só essa linha, continua sem alerta
    assert alerts(video([], [death("GMZ", 500.)], feed=Feed().line(500., "Sicrano.XYZ", "GMZ", tiles=(0,), **alone))) == []


def test_the_kill_of_somebody_who_is_not_in_the_match():
    """Um bot do treino antes do round: só a tela dele mostra, e o morto não é nenhum dos dez."""
    feed = Feed().line(500., "Kason", "Fulano.XYZ").line(480., "Kason", "Beltrano.XYZ", tiles=(1,), like=(.95, .5), gap=(300., 30.))
    [(regra, _, who, motivo, _)] = alerts(video([], [kill("Kason", 480.5), kill("Kason", 500.)], feed=feed))
    assert (regra, who) == ("releitura_kills", "Kason")
    assert motivo.endswith("Na linha de 8:00 do vídeo o morto não é nenhum dos dez nomes da partida, e só uma tela a mostra.")
    # em mais de uma tela pode ser um adversário que o programa não conhece: fica com o programa
    feed = Feed().line(500., "Kason", "Fulano.XYZ").line(480., "Kason", "Beltrano.XYZ", like=(.95, .5), gap=(300., 30.))
    assert alerts(video([], [kill("Kason", 480.5), kill("Kason", 500.)], feed=feed)) == []


def test_a_line_of_an_unknown_owner_speaks_for_the_program():
    feed = Feed().line(500., "YOU", "Fulano.XYZ", tiles=(0,)).line(520., "Beltrano.XYZ", "YOU", tiles=(0,))
    assert alerts(video([], [kill("Kason", 500.), death("Kason", 520.)], feed=feed)) == []


def test_the_screens_the_reader_cannot_read_speak_for_the_program():
    """A grade de um round só não dá os recortes que medem a letra dela: o que o programa contou nela não é alerta."""
    moments = [kill("Kason", 480.), death("GMZ", 490.), kill("Atom", 500.)]
    feed = Feed().unread(480., "kill", "Kason").unread(490., "morte", "GMZ").line(500., "Atom", "Fulano.XYZ")
    maps = video([], moments, feed=feed)
    assert maps[0].rounds[1].kills.opening == ("Kason", KF.OPK)
    assert [(x.killer, x.victim, x.seen) for x in maps[0].rounds[1].kills.reread] == [
        ("Kason", "?", 0), ("?", "GMZ", 0), ("Atom", "Fulano.XYZ", 3)] and alerts(maps) == []
    # ... mas o lance é de quem o programa disse, e a tela que o leitor lê não o mostra: a kill a mais de outro continua alerta
    feed = Feed().unread(480., "kill", "Kason").line(500., "Atom", "Fulano.XYZ")
    assert [x[2] for x in alerts(video([], [*moments, kill("Atom", 520.)], feed=feed))] == ["Atom", "GMZ"]
    # a kill deles que abriu o round também pode ter ficado nela
    feed = Feed().unread(480., "kill", "Kason").line(500., "Fulano.XYZ", "Beltrano.XYZ")
    assert alerts(video([], moments[:1], feed=feed)) == []


def test_the_hour_of_a_play_without_lines_tells_the_screen_it_was_on():
    """O lance que veio sem as linhas dele: na hora dele, só as telas que o leitor não lê ganharam uma linha."""
    moments = [kill("Kason", 481.), kill("Atom", 500.)]
    feed = Feed().unread(480., "kill", "Kason").line(500., "Atom", "Fulano.XYZ")
    feed.plays.clear()
    assert alerts(video([], moments, feed=feed)) == []
    feed.line(481., "Fulano.XYZ", "Beltrano.XYZ")                                            # (as outras também: e mostram outra coisa)
    assert ("releitura_kills", "Kason") in [(x[0], x[2]) for x in alerts(video([], moments, feed=feed))]


def test_what_the_feed_did_not_show_is_not_denied():
    """Com um trecho do round sem tela nenhuma com o feed, a kill que veio de outra conta pode ter caído nele."""
    feed = Feed().line(500., "Atom", "Fulano.XYZ")
    maps = video([], [kill("Atom", 500.), kill("Atom", None), death("GMZ", 703.)], feed=feed)
    assert [x[2] for x in alerts(maps)] == ["Atom", "GMZ"]
    maps[0].rounds[1].kills.unread = [(700., 710.)]
    assert alerts(maps) == []
    maps[0].rounds[1].kills.moments.append(kill("Kason", 520.))                             # (longe dele, com o feed à vista)
    maps[0].rounds[1].kills.kills["Kason"] = 1
    assert [x[2] for x in alerts(maps)] == ["Kason"]


def test_our_teamkill_is_a_death_and_never_a_kill():
    feed = Feed().line(500., "Kason", "GMZ")
    assert alerts(video([], [death("GMZ", 500.)], feed=feed)) == []


def test_the_owner_of_an_unknown_screen_is_ours_too():
    """Fogo amigo nosso numa tela que ninguém diz de quem é: o morto sai "YOU", e a linha não é kill de quem matou."""
    feed = Feed().line(500., "Kason", "YOU", tiles=(0,))
    assert alerts(video([], [death("GMZ", 500.)], feed=feed)) == []


def test_the_kills_the_analyst_gave_are_not_disputed():
    feed = Feed().line(500., "Kason", "Fulano.XYZ")
    maps = video([], [kill("GMZ", 500.)], feed=feed)
    assert {x[0] for x in alerts(maps)} == {"releitura_kills", "releitura_duelo"}
    maps[0].rounds[1].notes.append(f"{C.NOTA_KILLS_DADAS}: GMZ 1")
    assert {x[0] for x in alerts(maps)} == {"releitura_duelo"}


def test_the_death_given_to_the_wrong_player():
    feed = Feed().line(490., "GMZ", "Beltrano.XYZ").line(500., "Fulano.XYZ", "Atom")
    got = alerts(video([], [kill("GMZ", 490.), death("Hotancold", 500.)], feed=feed))
    assert [(regra, who) for regra, _, who, *_ in got] == [("releitura_morte", "Atom"), ("releitura_morte", "Hotancold")]
    assert got[0][3] == "O programa não contou a morte do Atom; relendo o feed linha por linha, ela está lá: Fulano.XYZ > Atom (8:20)."
    assert got[1][3] == ("O programa contou a morte do Hotancold; relendo o feed linha por linha, não vejo a linha dela. "
                         "Perto de 8:20 do vídeo o feed diz Fulano.XYZ > Atom.")


@pytest.mark.parametrize("how, asked", [("wiped", False), ("saiu", False), ("icon_deaths", True)])
def test_the_death_that_never_had_a_line_is_not_asked_for(how, asked):
    feed = Feed().line(490., "GMZ", "Beltrano.XYZ")
    maps = video([], [kill("GMZ", 490.), death("Atom", 500.)], feed=feed)
    rk = maps[0].rounds[1].kills
    if how == "wiped":
        rk.wiped = ["Atom"]
    elif how == "icon_deaths":
        rk.icon_deaths = [("Atom", 500.)]
    else:
        rk.events[1] = KF.FeedEvent(500., "morte", "Atom", 1, 1, {}, last=True)
    assert [(regra, who) for regra, _, who, *_ in alerts(maps)] == [("releitura_morte", "Atom")] * asked


def test_the_first_duel_is_the_first_line_with_one_of_ours():
    feed = Feed().line(490., "GMZ", "Fulano.XYZ").line(500., "Kason", "Beltrano.XYZ")
    maps = video([], [kill("Kason", 481.), kill("GMZ", 490.), kill("Kason", 500.)], feed=feed)
    got = {regra: motivo for regra, *_, motivo, _ in alerts(maps)}
    assert set(got) == {"releitura_kills", "releitura_duelo"}
    assert got["releitura_duelo"] == ("1º duelo: o programa deu OPK do Kason; relendo o feed linha por linha, a 1ª linha com um dos "
                                      "nossos é GMZ > Fulano.XYZ (8:10), OPK do GMZ.")
    maps[0].rounds[1].kills.fixed_opening = ("Kason", "OPK")                                 # (dado pelo analista: não se discute)
    assert {regra for regra, *_ in alerts(maps)} == {"releitura_kills"}


def test_a_doubtful_line_before_the_first_sure_one_speaks_for_the_program():
    """Quem morreu é certo e quem matou não se lê, em duas telas: é o 1º duelo que o programa deu. Numa tela só não diz nada."""
    moments = [death("Kason", 480.), kill("GMZ", 490.)]
    for tiles, found in ((0, 1), []), ((0,), ["releitura_duelo"]):
        feed = Feed().line(480., "Atom", "Kason", tiles=tiles, like=(.7, .95), gap=(8., 200.)).line(490., "GMZ", "Fulano.XYZ")
        assert [x[0] for x in alerts(video([], moments, feed=feed))] == found
    # (e, no lugar da 1ª certa, um fogo amigo deles: a duvidosa de antes, com um dos nossos, é a que abriu o round)
    feed = Feed().line(480., "Atom", "Kason", like=(.7, .95), gap=(8., 200.)).line(490., "Fulano.XYZ", "Beltrano.XYZ")
    assert alerts(video([], moments[:1], feed=feed)) == []


def test_the_round_played_again_is_read_where_it_was_played():
    """As kills do round são as do que o refez no jogo recriado (``RoundKills.redone``): as linhas também."""
    feed = Feed().line(600., "Fulano.XYZ", "Beltrano.XYZ").line(1300., "Atom", "Fulano.XYZ")
    maps = video([], [kill("Atom", 1300.)], feed=feed, read=False)
    maps[0].discarded = [RoundEvent(1400., 1402., 2, "W", "", .9, redone=2)]
    maps[0].rounds[1].kills.redone = 1400.
    R.fill(maps, feed.saved())
    assert [(x.killer, x.victim) for x in maps[0].rounds[1].kills.reread] == [("Atom", "Fulano.XYZ")] and alerts(maps) == []


def test_the_round_whose_banner_was_not_seen_is_read_too():
    """O banner do round 2 não apareceu: ele e o 3 dividem um trecho só, separados na pausa entre a última linha de um e a 1ª do outro."""
    feed = Feed().line(500., "Atom", "Fulano.XYZ").line(600., "Beltrano.XYZ", "GMZ").line(1000., "Kason", "Fulano.XYZ")
    feed.line(1010., "Kason", "Beltrano.XYZ")
    maps = video([], [kill("Atom", 500.), death("GMZ", 600.)], [kill("Kason", 1000.)], feed=feed, read=False)
    maps[0].rounds[1].placeholder, maps[0].rounds[1].t_start, maps[0].rounds[1].t_end = True, 1200., 1200.
    R.fill(maps, feed.saved())
    assert [[(x.killer, x.victim) for x in ev.kills.reread] for ev in maps[0].rounds[1:]] == [
        [("Atom", "Fulano.XYZ"), ("Beltrano.XYZ", "GMZ")], [("Kason", "Fulano.XYZ"), ("Kason", "Beltrano.XYZ")]]
    assert [x[:3] for x in alerts(maps)] == [("releitura_kills", 3, "Kason")]
    # um dos dois sem lance com hora: não dá para saber onde um acaba, e a conferência diz que não os releu
    maps[0].rounds[1].kills.moments = []
    R.fill(maps, feed.saved())
    assert [ev.kills.reread is None for ev in maps[0].rounds] == [False, True, True]
    assert [x[0] for x in alerts(maps)] == ["releitura_nao_feita"]


def test_their_teamkill_that_opens_the_round_and_the_program_did_not_see():
    feed = Feed().line(480., "Fulano.XYZ", "Sicrano.XYZ").line(490., "GMZ", "Fulano.XYZ")
    maps = video([], [kill("GMZ", 490.)], feed=feed)
    [(regra, n, _, motivo, t)] = alerts(maps)
    assert (regra, n, t) == ("releitura_tk", 2, 480.5)
    assert motivo == ("Relendo o feed linha por linha, a 1ª linha do round é fogo amigo deles: Fulano.XYZ > Sicrano.XYZ (8:00). O "
                      "programa não viu. O 1º duelo é o da 1ª linha com um dos nossos.")
    maps[0].rounds[1].kills.their_teamkill = 480.                                            # (visto: ``tk_deles_na_abertura``)
    assert alerts(maps) == []
    # o suicídio deles também (ninguém no lugar de quem matou), se mais de uma tela o mostra
    for tiles, found in ((0, 1, 2), ["releitura_tk"]), ((0,), []):
        feed = Feed().line(480., "Atom", "Sicrano.XYZ", tiles=tiles, like=(.4, .95), gap=(3., 200.)).line(490., "GMZ", "Fulano.XYZ")
        got = alerts(video([], [kill("GMZ", 490.)], feed=feed))
        assert [x[0] for x in got] == found and (not got or "é suicídio deles: Sicrano.XYZ, sem ninguém no lugar de quem matou (8:00). O" in got[0][3])
    # no meio do round ele não muda o 1º duelo, e a linha com o mesmo nome dos dois lados é uma leitura torta
    for feed in (Feed().line(480., "GMZ", "Fulano.XYZ").line(490., "Sicrano.XYZ", "Zutano.XYZ"),
                 Feed().line(470., "Sicrano.XYZ", "Sicrano.XYZ").line(480., "GMZ", "Fulano.XYZ")):
        assert alerts(video([], [kill("GMZ", 480.)], feed=feed)) == []


def test_the_round_of_unread_kills_has_its_own_alert():
    feed = Feed().line(500., "Kason", "Fulano.XYZ")
    maps = video([], [], feed=feed)
    maps[0].rounds[1].kills.not_read = "sem feed"
    assert alerts(maps) == []


def test_the_redo_gives_the_same_as_the_analysis(monkeypatch):
    """O que vai para as leituras passa por json e dá a mesma transcrição."""
    feed = Feed().line(500., "Atom", "Fulano.XYZ").line(510., "Beltrano.XYZ", "GMZ")
    one = video([], [kill("Atom", 500.)], feed=feed)
    two = video([], [kill("Atom", 500.)], feed=feed, read=False)
    R.fill(two, json.loads(json.dumps(feed.saved())))
    as_text = [[(r.t, r.killer, r.victim, r.tiles, r.seen, r.gaps) for r in ev.kills.reread] for ev in one[0].rounds]
    assert as_text == [[(r.t, r.killer, r.victim, r.tiles, r.seen, r.gaps) for r in ev.kills.reread] for ev in two[0].rounds]
    assert readings is not None and alerts(one) == alerts(two) != []


# ------------------------------------------------------------------ a leitura de um recorte

ROWS, WIDE = 19, 286


class FakeReader:
    """Um leitor já treinado de mentira: cada nome é uma mancha sorteada de 10 px de altura, com 8 colunas por letra."""

    def __init__(self):
        self.screens = {(0, 0): {"p": (WIDE - 6., 1.)}}
        self.font = SimpleNamespace(index=dict.fromkeys("abcdefghijklmnopqrstuvwxyzPL"))
        self.x = {(0, 0): np.arange(-200., 6.)} | {(0, 0, q): np.arange(-200., 6.) for q in range(6)}
        self.window = {(0, 0): (WIDE - 206, WIDE)}
        self.rows = {(0, 0): np.r_[np.zeros(1), np.ones(10), np.zeros(1)]}

    def left(self, name):
        return -8. * len(name)

    def draw(self, name, key):
        img = np.zeros((12, len(self.x[(0, 0)])), np.float32)
        rng = np.random.default_rng(zlib.crc32(name.encode()))
        n = 8 * len(name)
        img[1:11, -6 - n:-6] = rng.uniform(0, 255, (10, n))
        return img


def crop(reader, killer: str, victim: str, noise: float = 20.) -> np.ndarray:
    """Um recorte de 19 x 286 com "matador  arma  morto" encostado à direita."""
    img = np.random.default_rng(7).normal(60, noise, (ROWS, WIDE))
    end = WIDE - 6
    for name, right in ((victim, end), (killer, end - 8 * len(victim) - 40)):
        if name:
            n = 8 * len(name)
            img[R.Y0 + 1:R.Y0 + 11, right - n:right] = reader.draw(name, None)[1:11, -6 - n:-6]
    return np.clip(img, 0, 255).astype(np.uint8)


def crops_of(reader, *lines):
    return {"recortes": np.array([crop(reader, *x) for x in lines]), "linha": np.arange(len(lines)), "tela": np.zeros(len(lines), int),
            "pos": np.zeros(len(lines), int), "t": 100. + 10 * np.arange(len(lines))}


def test_the_crop_is_compared_with_the_ten_names():
    reader = FakeReader()
    lines = [("Atom", "Fulano.XYZ"), ("Beltrano.XYZ", "Hotancold"), ("Sicrano.XYZ", "Zutano.XYZ"), ("", "GMZ"), ("", ""), ("Kason", "bombs")]
    found = R.read([reader], THEIRS, {w: w for w in OURS}, crops_of(reader, *lines), 100. + 10 * np.arange(6))
    assert [x[0] for x in found] == [0, 1, 2, 3]                       # (sem nome nenhum, ou "Kason has found the bombs": não é kill)
    assert [(NAMES[x[4]], NAMES[x[8]]) for x in found[:3]] == lines[:3]
    assert NAMES[found[3][8]] == "GMZ" and R._side(found[3], 4, NAMES)[2] == 0.               # (morreu, e ninguém no lugar do matador)
    assert json.loads(json.dumps(found)) == found
    # só as linhas dos trechos pedidos
    assert [x[0] for x in R.read([reader], THEIRS, {w: w for w in OURS}, crops_of(reader, *lines), 100. + 10 * np.arange(6),
                                 spans=[(105., 115.)])] == [1]


def test_one_track_with_two_lines_gives_two_readings():
    """O rastreio seguiu a linha nova no lugar da velha: os recortes da mesma linha dizem, com certeza, nomes diferentes."""
    reader = FakeReader()
    crops = crops_of(reader, ("Atom", "Fulano.XYZ"), ("Atom", "Fulano.XYZ"), ("Atom", "Beltrano.XYZ"))
    crops["linha"], crops["t"] = np.zeros(3, int), np.array([100.5, 101.5, 107.])
    found = R.read([reader], THEIRS, {w: w for w in OURS}, crops, [100.])
    assert [(NAMES[x[8]], x[2]) for x in found] == [("Fulano.XYZ", 100.), ("Beltrano.XYZ", 106.)]


def test_an_error_never_takes_the_names_away():
    maps = video([], [kill("Atom", 500.)], feed=Feed())
    none = R.of_video(maps, SimpleNamespace(reader=None, names=[], why="poucas linhas"), {}, [], {})
    assert none["linhas"] == [] and none["motivo"] == "poucas linhas" and "não deu" in R.summary(none)
    broken = R.of_video(maps, SimpleNamespace(reader=object(), few=[], names=THEIRS, ours={w: w for w in OURS}, events=[], why=""), {}, [], {})
    assert broken["linhas"] == [] and broken["motivo"].startswith("erro: ")
    good = FakeReader()
    lines = [{"tela": 0, "t": 500., "n": 11, "obs": [[500., 0]]}]
    crops = crops_of(good, ("Atom", "Fulano.XYZ")) | {"t": np.array([500.5])}
    kills = {"linhas": lines, R.KEY: R.of_video(maps, SimpleNamespace(reader=good, few=[], names=THEIRS, ours={w: f"{w}.ABC" for w in OURS} | {
        "Atom": "Atom"}, events=[], why=""), crops, lines, {"Fulano.XYZ": "Fulano.XYZ"})}
    assert "1 leituras de 1 telas" in R.summary(kills[R.KEY])
    R.fill(maps, kills)
    assert [(r.killer, r.victim) for r in maps[0].rounds[1].kills.reread] == [("Atom", "Fulano.XYZ")] and alerts(maps) == []


def test_a_video_with_one_of_our_nicks_unread_is_not_told(monkeypatch):
    """Sem o nick de um dos nossos (outra sigla que o leitor não achou), as linhas dele sairiam com o nome de outro."""
    got = SimpleNamespace(reader=FakeReader(), few=[], names=THEIRS, ours={w: w for w in OURS}, events=[], why="")
    maps, crops = video([], [kill("Atom", 500.)], feed=Feed()), crops_of(got.reader, ("Atom", "Fulano.XYZ")) | {"t": np.array([500.5])}
    for like, found, why in ((.59, 0, "não li o nick de Kason"), (.80, 1, "")):
        monkeypatch.setattr(R.nomegrade, "own_likes", lambda *_, like=like: {"Atom": .96, "Kason": like})
        out = R.of_video(maps, got, crops, [{"tela": 0, "t": 500., "n": 11, "obs": [[500., 0]]}], {})
        assert (len(out["linhas"]), out["motivo"]) == (found, why)
