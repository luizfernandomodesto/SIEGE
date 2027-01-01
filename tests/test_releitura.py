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


def test_two_screens_that_read_two_victims_in_the_same_second_show_one_line():
    """O mesmo matador, no mesmo segundo, com um morto em cada tela, e nenhuma tela mostra as duas linhas: é uma só."""
    feed = Feed().line(100., "GMZ", "Fulano.XYZ", tiles=(0, 1)).line(100., "GMZ", "Sicrano.XYZ", tiles=(2,), gap=(200., 90.))
    [row] = feed.rows()
    assert (row.killer, row.victim, row.either, row.seen, len(row.lines)) == ("GMZ", "Fulano.XYZ", "Sicrano.XYZ", 3, 3)
    # uma tela mostra as duas, ou as horas estão longe, ou quem matou é outro: são duas
    for tiles, t, who in ((0, 2), 100., "GMZ"), ((2,), 104., "GMZ"), ((2,), 100., "Kason"):
        feed = Feed().line(100., "GMZ", "Fulano.XYZ", tiles=(0, 1), pos=1).line(t, who, "Sicrano.XYZ", tiles=tiles)
        assert len(feed.text()) == 2
    # o morto que ainda joga depois, ou que já tinha morrido, não era o da linha, nem com mais folga
    for later in (110., "Fulano.XYZ", "Atom"), (110., "Atom", "Fulano.XYZ"), (90., "Atom", "Fulano.XYZ"):
        feed = Feed().line(100., "GMZ", "Fulano.XYZ", tiles=(0, 1)).line(100., "GMZ", "Sicrano.XYZ", tiles=(2,)).line(*later)
        assert "GMZ > Sicrano.XYZ" in feed.text() and "GMZ > Fulano.XYZ" not in feed.text()
    # nenhum dos dois podia ter morrido ali: a linha é uma kill dele, sem o nome do morto, e não some com a outra do mesmo morto
    feed = Feed().line(100., "GMZ", "Fulano.XYZ", tiles=(0, 1)).line(100., "GMZ", "Sicrano.XYZ", tiles=(2,))
    feed.line(60., "GMZ", "Sicrano.XYZ").line(130., "Atom", "Fulano.XYZ")
    assert feed.text() == ["GMZ > Sicrano.XYZ", "GMZ > ?", "Atom > Fulano.XYZ"]
    # os nossos nomes são certos: dois nossos mortos no mesmo segundo são duas mortes
    feed = Feed().line(500., "Fulano.XYZ", "Atom", tiles=(0, 1)).line(500., "Fulano.XYZ", "GMZ", tiles=(2,))
    maps = video([], [death("Atom", 500.)], feed=feed)
    assert [(x[0], x[2]) for x in alerts(maps)] == [("releitura_morte", "GMZ")]


def test_one_line_with_two_victims_speaks_for_the_program():
    feed = Feed().line(500., "GMZ", "Fulano.XYZ", tiles=(0, 1)).line(500., "GMZ", "Sicrano.XYZ", tiles=(2,))
    for n, found in (0, 1), (1, 0), (2, 0), (3, 1):
        assert len([x for x in alerts(video([], [kill("GMZ", 500.)] * n, feed=feed)) if x[0] == "releitura_kills"]) == found


def test_who_still_plays_did_not_die_alone():
    """"Reverse Friendly Fire has been activated for Fulano": a linha sem quem matou, e o Fulano ainda mata depois."""
    message = Feed().line(480., "Atom", "Fulano.XYZ", like=(.4, .95), gap=(3., 200.))
    for later in ("Fulano.XYZ", "GMZ"), ("GMZ", "Fulano.XYZ"):
        message.line(500., *later)
        assert ("", "Fulano.XYZ") not in [(r.killer, r.victim) for r in message.rows()]
        del message.items[3:], message.lines[3:]
    assert [(r.killer, r.victim) for r in message.rows()] == [("", "Fulano.XYZ")]


def test_nothing_happens_before_the_action_phase():
    """O relógio dos lances diz quando a fase de ação começou: o que o feed mostra antes não é kill."""
    moments = [Moment("GMZ", KILL, "2:50", 510., "", "Fulano.XYZ"), Moment("Atom", DEATH, "2:30", 530., "", "Beltrano.XYZ")]
    assert R.action_start(moments) == 495. and R.action_start(moments[:1]) == -np.inf
    assert R.action_start([*moments, Moment("Kason", KILL, "plant +0:03", 600., "", "?")]) == 495.
    assert R.action_start([moments[0], Moment("Atom", DEATH, "0:30", 530., "", "Beltrano.XYZ")]) == -np.inf        # (não concordam)
    feed = Feed().line(480., "Sicrano.XYZ", "Zutano.XYZ").line(510., "GMZ", "Fulano.XYZ").line(530., "Beltrano.XYZ", "Atom")
    assert alerts(video([], moments, feed=feed)) == []
    # o lance que o próprio programa contou ali não some da conta
    early = Moment("Kason", KILL, "?", 480., "", "Zutano.XYZ")
    feed = Feed().line(480., "Kason", "Zutano.XYZ").line(510., "GMZ", "Fulano.XYZ").line(530., "Beltrano.XYZ", "Atom")
    assert alerts(video([], [early, *moments], feed=feed)) == []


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


def test_a_kill_not_counted_gives_the_second_of_the_line(monkeypatch):
    monkeypatch.setattr(R, "correct", lambda *a: False)                                       # (o que não dá para consertar sozinho)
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


@pytest.mark.parametrize("tiles, gap, icons, result, found", [
    ((0,), 46., [], "W", 0), ((0,), 46., [450.], "W", 0), ((0,), 200., [], "W", 1), ((0, 1), 46., [], "W", 1),
    ((0,), 46., None, "W", 1), ((0,), 46., [499.5], "W", 1), ((0,), 46., [450.], "L", 1)])
def test_a_faded_message_on_one_screen_is_not_a_death(tiles, gap, icons, result, found):
    """Uma tela só, quem matou ilegível e o morto lido por pouco: pode ser uma mensagem do jogo que apagava ("X has found the bombs"). Se
    os ícones da barra foram lidos no round ganho e ninguém nosso apagou ali, fica só para saber, com a linha e o link."""
    feed = Feed().line(490., "Atom", "Fulano.XYZ").line(500., "Sicrano.XYZ", "Hotancold", tiles=tiles, like=(.81, .79), gap=(5., gap))
    maps = video([], [kill("Atom", 490.)], feed=feed)
    maps[0].rounds[1].result = result
    maps[0].rounds[1].kills.bar = None if icons is None else ({}, [(t, {0: 1}, ["Hotancold"]) for t in icons])
    (a,) = C.conferir(maps, regras=REGRAS, estrito=True)
    assert (a.regra, a.jogador, a.t) == ("releitura_morte", "Hotancold", 500.0) and (a.nivel != C.SABER) == bool(found)
    assert a.motivo.endswith("ela está lá: alguém > Hotancold (8:20)." if found else
                             "uma tela só mostra o que pode ser ela, e nos ícones da barra ninguém morreu ali: alguém > Hotancold (8:20).")


def test_a_faded_line_with_a_clear_killer_speaks_for_the_program():
    """A linha borrada em que só dá para ler quem matou: não é a de outro matador nosso, de 8 s antes na mesma tela, e fala a favor."""
    feed = Feed().line(500., "GMZ", "Fulano.XYZ").line(508., "Spiritz", "Beltrano.XYZ", tiles=(0,), like=(.74, .79), gap=(60., 13.))
    maps = video([], [kill("GMZ", 500.), kill("Spiritz", 508.)], feed=feed)
    assert [(r.killer, r.sure) for ev in maps[0].rounds for r in ev.kills.reread] == [("GMZ", True), ("Spiritz", False)]
    assert not alerts(maps)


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
    assert alerts(maps) == [] and [ev.kills.kills for ev in maps[0].rounds[1:]] == [{"Atom": 1}, {"Kason": 2}]     # (consertada)
    # um dos dois sem lance com hora: não dá para saber onde um acaba, e a conferência diz que não os releu
    maps[0].rounds[1].kills.moments = []
    R.fill(maps, feed.saved())
    assert [ev.kills.reread is None for ev in maps[0].rounds] == [False, True, True]
    assert [x[0] for x in alerts(maps)] == ["releitura_nao_feita"]


def test_their_teamkill_that_opens_the_round_and_the_program_did_not_see():
    # (numa tela só o programa não conta, e quem avisa é a releitura; em mais, ``add_their_teamkills``)
    feed = Feed().line(480., "Fulano.XYZ", "Sicrano.XYZ", tiles=(0,)).line(490., "GMZ", "Fulano.XYZ")
    maps = video([], [kill("GMZ", 490.)], feed=feed)
    [(regra, n, _, motivo, t)] = alerts(maps)
    assert (regra, n, t) == ("releitura_tk", 2, 480.)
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


def test_their_teamkill_seen_only_by_the_second_reading_closes_the_round():
    """0.17.67: a vitória por eliminação com 4 kills nossas e a 5ª morte deles por um colega, que só o feed relido mostrou."""
    def theirs(*lines, plays=((490., "GMZ"),), edit=None):
        feed = Feed()
        for line, more in lines:
            feed.line(*line, **more)
        maps = video([], [kill(who, t) for t, who in plays], feed=feed, read=False)
        rk = maps[0].rounds[1].kills
        if edit:
            edit(rk)
        kills, opening = dict(rk.kills), rk.opening
        R.fill(maps, feed.saved())
        once = rk.theirs
        R.fill(maps, feed.saved())                                  # (a refação por cima não conta outra vez)
        assert rk.theirs == once and (rk.kills, rk.opening) == (kills, opening)
        return rk.theirs, rk.their_teamkill

    ours = (490., "GMZ", "Fulano.XYZ"), {}
    foes = (480., "Fulano.XYZ", "Sicrano.XYZ")
    late = [(510., "morte")], None
    assert theirs(ours, ((510., *foes[1:]), {"lag": (0., 0., 0.)})) == late
    assert theirs(ours, (foes, {"lag": (0., 0., 0.)})) == ([(480., "morte")], 480.)          # (abre o round: o aviso de sempre)
    nada = [], None
    assert theirs(ours, (foes, {"tiles": (0,)})) == nada                                     # uma tela só
    assert theirs(ours, (foes, {"gap": (200., 3.)})) == nada                                 # o morto lido sem folga
    assert theirs(ours, ((480., "Sicrano.XYZ", "Sicrano.XYZ"), {})) == nada                  # leitura torta
    assert theirs(ours, ((480., "Sicrano.XYZ", "Fulano.XYZ"), {})) == nada                   # o Fulano morre duas vezes
    assert theirs(ours, (foes, {}), edit=lambda rk: setattr(rk, "theirs", [(478., "morte")])) == ([(478., "morte")], None)     # já visto
    assert theirs(ours, (foes, {}), edit=lambda rk: setattr(rk, "not_read", "sem feed")) == nada
    # o programa contou uma kill ali, e a releitura só mostra o fogo amigo: quem avisa é a conferência
    assert theirs(ours, (foes, {}), plays=((481., "Atom"), (490., "GMZ"))) == nada
    five = [(490. + n, "GMZ") for n in range(5)]
    assert theirs(ours, (foes, {}), plays=five) == nada                                      # (passaria de 5 mortos)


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


def test_the_message_that_ends_in_a_name_is_not_a_line():
    reader = FakeReader()
    lines = [("activated", "Fulano.XYZ"), ("Atom", "Fulano.XYZ"), ("Atom", "Policy")]
    found = R.read([reader], THEIRS, {w: w for w in OURS}, crops_of(reader, *lines), 100. + 10 * np.arange(3), asked={0})
    assert [x[0] for x in found] == [1]


def test_the_five_of_the_lobby_close_the_list():
    """O kill feed deixou descobrir 4 dos 5 e uma mancha que não é ninguém: quem falta está no lobby do vídeo."""
    reader = FakeReader()
    five = [*THEIRS[:4], "Perengano.XY"]
    reader.font.index |= dict.fromkeys("." + "".join(five))
    crops = crops_of(reader, *(("Atom", five[n % 5]) for n in range(15)))
    feed = R.nomegrade.Feed(crops["recortes"], crops["linha"], crops["tela"], crops["pos"], crops["t"])
    events = [R.nomegrade.Event("kill", "Atom", 0, n // 5 + 1, 100. + 10 * n, [(0, n)]) for n in range(15)]

    def closed(names, lobby, same, bad=()):
        got = SimpleNamespace(reader=reader, events=events, names=names, ok={n: n not in bad for n in names})
        return R.nomegrade.closed(got, feed, lobby, same)

    same, junk = {n: n for n in five[:4]}, [*five[:4], "lixo-lixo"]
    assert closed(junk, five, same, ["lixo-lixo"]) == (five, same)
    assert closed(junk, [], {})[0] == junk and closed(junk, five[:4], same)[0] == junk                # (sem os 5 do lobby: como estava)
    assert closed(junk, five, {five[0]: five[0]})[0] == junk                                          # (o lobby de outro time)
    # sobra um de cada lado: só é o mesmo jogador, com a grafia do lobby, se a imagem aceita as duas; e nunca pelo que o OCR dele troca
    assert closed(five, [*five[:4], "Berengano.XY"], same) == (five, same)
    draw = reader.draw
    reader.draw = lambda name, key: draw("Perengano.XY" if name == "Berengano.XY" else name, key) + (name == "Berengano.XY") * (
        np.random.default_rng(1).normal(0, 4, (12, 206)).astype(np.float32))
    assert closed(five, [*five[:4], "Berengano.XY"], same) == (five, same | {"Perengano.XY": "Berengano.XY"})
    assert closed(five, [*five[:4], "perenganoXY"], same) == (five, same)
    # o bem lido no feed que não é de nenhum dos 5 (o time trocou alguém) continua com eles
    assert closed([*five[:4], "outrodia"], five, same)[0] == [*five[:4], "outrodia", five[4]]
    # sobram dois de cada lado: cada um é o que a imagem diz, com o sinal do fim que o lobby não lê
    reader.draw = draw
    two = [*five[:3], "Zutano.XYZ-", "Perengano.XY"]
    reader.font.index["-"] = None
    crops = crops_of(reader, *(("Atom", two[n % 5]) for n in range(15)))
    feed = R.nomegrade.Feed(crops["recortes"], crops["linha"], crops["tela"], crops["pos"], crops["t"])
    alias = {"Zutamo.XYZ-": "Zutano.XYZ-", "Peremgano.XY": "Perengano.XY"}
    reader.draw = lambda name, key: draw(alias.get(name, name), key)
    names, same = closed([*five[:3], *alias], five, {n: n for n in five[:3]})
    assert names == [*five[:3], *alias] and same == {n: n for n in five[:3]} | alias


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


# ------------------------------------------------------------------ o que a releitura conserta sozinha (``correct``, 0.17.66)

def fixed(maps, n=2):
    """O round n: (kills, 1º duelo, os lances de kill) e os alertas da releitura, com o "só para saber" do que mudou."""
    rk = maps[0].rounds[n - 1].kills
    found = C.conferir(maps, regras=[*REGRAS, "releitura_corrigiu"], estrito=True)
    return rk.kills, rk.opening, [(a.regra, a.nivel, a.jogador, a.t, a.motivo) for a in found]


def test_the_kill_the_program_missed_is_added():
    feed = Feed().line(500., "Kason", "Fulano.XYZ").line(510., "Sicrano.XYZ", "Atom").line(520., "Kason", "Beltrano.XYZ")
    maps = video([], [kill("Kason", 500.), death("Atom", 510.)], feed=feed)
    assert fixed(maps) == ({"Kason": 2}, ("Kason", "OPK"), [
        ("releitura_corrigiu", C.SABER, "Kason", 520.5,
         "Olhei o kill feed de novo e corrigi as kills do Kason de 1 para 2. O que prova: Kason > Beltrano.XYZ (8:40), em 3 telas.")])
    rk = maps[0].rounds[1].kills
    assert [(m.who, m.kind, m.clock, m.opponent) for m in rk.moments] == [
        ("Kason", KILL, "1:00", "Fulano.XYZ"), ("Atom", DEATH, "1:00", "Fulano.XYZ"), ("Kason", KILL, "?", "Beltrano.XYZ")]
    R.fill(maps, feed.saved())                                                                 # (de novo: nada muda)
    assert rk.kills == {"Kason": 2} and len(rk.reread_fixes) == 1


def test_the_missing_kill_that_opens_the_round_gives_the_duel():
    feed = Feed().line(500., "Kason", "Fulano.XYZ").line(510., "Sicrano.XYZ", "Atom")
    kills, duel, found = fixed(video([], [death("Atom", 510.)], feed=feed))
    assert (kills, duel) == ({"Kason": 1}, ("Kason", "OPK"))
    assert [x[4].split(".")[0] for x in found] == [
        "Olhei o kill feed de novo e corrigi as kills do Kason de 0 para 1 e o 1º duelo de OPD Atom para OPK Kason"]


def test_the_missing_kill_that_came_with_another_line_goes_by_the_screens():
    """As duas linhas no mesmo segundo: a da kill estava na tela antes (mais embaixo no feed), então ela é o 1º duelo."""
    feed = Feed().line(500., "Kason", "Fulano.XYZ", pos=1).line(500., "Sicrano.XYZ", "Atom")
    maps = video([], [death("Atom", 500.)], feed=feed)
    assert fixed(maps)[:2] == ({"Kason": 1}, ("Kason", "OPK"))
    feed = Feed().line(500., "Kason", "Fulano.XYZ").line(500., "Sicrano.XYZ", "Atom", pos=1)
    assert fixed(video([], [death("Atom", 501.)], feed=feed))[:2] == ({"Kason": 1}, ("Atom", "OPD"))


@pytest.mark.parametrize("clock", ["?", "1:01"])
@pytest.mark.parametrize(("killer", "gap"), [("Sicrano.XYZ", (8., 200.)), ("Sicrano.XYZ", (200., 200.))], ids=["matador borrado", "certa"])
def test_the_missing_kill_under_an_older_line_never_takes_the_duel(killer, gap, clock):
    """No mesmo segundo, a linha de cima (a mais velha) é a morte do Atom, com quem matou borrado ou não: o 1º duelo continua dele, com
    a hora da kill nova lida ou não."""
    feed = Feed().line(500., "Kason", "Fulano.XYZ").line(500., killer, "Atom", pos=1, gap=gap)
    maps = video([], [death("Atom", 501.)], feed=feed)
    rk = maps[0].rounds[1].kills
    rk.moments = [m._replace(clock=clock) if m.clock == "?" else m for m in rk.moments]
    kills, duel, found = fixed(maps)
    assert (kills, duel) == ({"Kason": 1}, ("Atom", "OPD"))
    assert [x.kind for x in rk.reread_fixes] == ["kill"] and "1º duelo" not in "".join(x[4] for x in found)


def test_the_missing_kill_after_an_unread_line_is_not_its_own_proof():
    """A linha de cima, de três telas, não diz quem morreu: o 1º duelo do programa fica, e a conferência avisa."""
    feed = Feed().line(500., "Kason", "Fulano.XYZ").line(500., "Sicrano.XYZ", "Beltrano.XYZ", pos=1, gap=(200., 8.))
    feed.line(510., "Sicrano.XYZ", "Atom")
    kills, duel, found = fixed(video([], [death("Atom", 510.)], feed=feed))
    assert (kills, duel) == ({"Kason": 1}, ("Atom", "OPD"))
    assert ("releitura_duelo", C.CONFERIR) in [x[:2] for x in found]


@pytest.mark.parametrize("why", ["uma tela só", "nome fraco", "outro jogador diferente", "kill que a releitura não vê", "a sexta",
                                 "duas a mais", "sem os cinco nomes"])
def test_the_kill_without_the_whole_proof_is_only_told(why):
    feed = Feed().line(500., "Kason", "Fulano.XYZ")
    mine = [kill("Kason", 500.)]
    if why == "uma tela só":
        feed.line(520., "Kason", "Beltrano.XYZ", tiles=(0,))
    elif why == "nome fraco":
        feed.line(520., "Kason", "Beltrano.XYZ", tiles=(0,)).line(520., "Kason", "Beltrano.XYZ", tiles=(1,), gap=(20., 200.))
    else:
        feed.line(520., "Kason", "Beltrano.XYZ")
    if why == "outro jogador diferente":
        mine += [kill("Atom", 520.)]
    elif why == "kill que a releitura não vê":
        mine = [kill("Kason", 600.)]
    elif why == "duas a mais":
        feed.line(540., "Kason", "Sicrano.XYZ")
    elif why == "a sexta":                     # (já são 5 deles mortos: a linha a mais é um nome lido errado)
        maps = video([], mine, feed=feed, read=False)
        maps[0].rounds[1].kills.theirs = [(505. + i, "x") for i in range(4)]
        R.fill(maps, feed.saved())
    saved = feed.saved()
    if why == "sem os cinco nomes":
        saved[R.KEY]["deles"] = saved[R.KEY]["deles"][:4]
    if why != "a sexta":
        maps = video([], mine, feed=feed, read=False)
        R.fill(maps, saved)
    before = {m.who: sum(x.who == m.who for x in mine) for m in mine}
    kills, _, found = fixed(maps)
    assert kills == before and not maps[0].rounds[1].kills.reread_fixes
    assert "releitura_kills" in [x[0] for x in found] or why == "kill que a releitura não vê"


def test_a_kill_too_many_and_a_death_are_never_changed():
    feed = Feed().line(500., "Kason", "Fulano.XYZ").line(520., "Sicrano.XYZ", "Atom")
    maps = video([], [kill("Kason", 500.), kill("Kason", 521.), death("GMZ", 530.)], feed=feed)
    kills, _, found = fixed(maps)
    assert kills == {"Kason": 2} and maps[0].rounds[1].kills.died == {"GMZ"}
    assert sorted({x[0] for x in found}) == ["releitura_kills", "releitura_morte"]


def swapped(feed, first=("Kason", KILL), icon=("Gomez", "OPD")):
    """O round em que a barra de ícones deu o 1º duelo do GMZ, e a lista de lances do programa começa pela kill do Kason."""
    plays = [kill("Kason", 500.), death("GMZ", 501.)]
    maps = video([], plays if first == ("Kason", KILL) else plays[::-1], feed=feed, read=False)
    maps[0].rounds[1].kills.icon_opening = icon
    R.fill(maps, feed.saved())
    return maps


def test_the_first_duel_of_the_icons_goes_by_the_first_line():
    feed = Feed().line(500., "Kason", "Fulano.XYZ", pos=1).line(501., "Beltrano.XYZ", "GMZ")
    kills, duel, found = fixed(swapped(feed))
    assert (kills, duel) == ({"Kason": 1}, ("Kason", "OPK"))
    assert found == [("releitura_corrigiu", C.SABER, "Kason", 500.5,
                      "Olhei o kill feed de novo e corrigi o 1º duelo de OPD Gomez para OPK Kason. O que prova: "
                      "Kason > Fulano.XYZ (8:20), em 3 telas.")]


def test_the_first_duel_without_the_whole_proof_is_only_told():
    one = Feed().line(500., "Kason", "Fulano.XYZ", tiles=(0,), pos=1).line(501., "Beltrano.XYZ", "GMZ")
    both = Feed().line(500., "Kason", "Fulano.XYZ", pos=1).line(501., "Beltrano.XYZ", "GMZ")
    for maps in (swapped(one), swapped(both, first=("GMZ", DEATH))):                          # (uma tela só; a lista do programa discorda)
        _, duel, found = fixed(maps)
        assert duel == ("Gomez", "OPD") and [x[0] for x in found] == ["releitura_duelo"]


def test_what_the_analyst_gave_is_never_corrected():
    feed = Feed().line(500., "Kason", "Fulano.XYZ", pos=1).line(501., "Beltrano.XYZ", "GMZ")
    maps = video([], [kill("Kason", 500.), death("GMZ", 501.)], feed=feed, read=False)
    maps[0].rounds[1].kills.fixed_opening = ("Gomez", "OPD")
    R.fill(maps, feed.saved())
    assert fixed(maps)[1:] == (("Gomez", "OPD"), [])
    maps = swapped(feed)
    maps[0].rounds[1].kills.fixed_opening = ("Gomez", "OPD")                                   # (a lista dele chega depois)
    assert fixed(maps)[1:] == (("Gomez", "OPD"), [])


# ------------------------------------------------------------------ o adversário que ficou "?", por exclusão (``name_left``, 0.17.66)

def play(who, kind, t, name="?"):
    return Moment(who, kind, "1:00", t, "", name)


SURE = 5                               # (rounds de prova que bastam para 2 lances sem nome ficarem abaixo de ``BLANK``)


def proof(feed: Feed, names=THEIRS, times=SURE):
    """Os rounds que provam os nomes da live: o Atom mata os cinco, com o nome no programa e no feed (do round 2 em diante)."""
    out = []
    for n in range(2, 2 + times):
        out.append([play("Atom", KILL, 400. * n - 300 + 10 * i, x) for i, x in enumerate(names)])
        for m in out[-1]:
            feed.line(m.t, "Atom", m.opponent)
    return out


AT = 400. * (2 + SURE) - 300        # o começo do round seguinte aos da prova


def names_of(plays, feed, edit=None, names=THEIRS):
    """Os adversários dos lances ``plays`` depois da releitura, no round logo depois dos que provam os nomes."""
    maps = video([], *proof(feed, names), plays, feed=feed, read=False)
    ev = maps[0].rounds[-1]
    assert ev.round_no == SURE + 2 and len(ev.kills.moments) == len(plays)
    saved = feed.saved()
    if edit:
        edit(ev.kills, saved)
    kills, died, before = dict(ev.kills.kills), set(ev.kills.died), list(ev.kills.moments)
    R.fill(maps, saved)
    assert (ev.kills.kills, ev.kills.died) == (kills, died) and [m._replace(opponent="") for m in ev.kills.moments] == [
        m._replace(opponent="") for m in before]
    assert all(b.opponent in ("?", a.opponent) for a, b in zip(ev.kills.moments, before))      # (nome já dado nunca muda)
    return [m.opponent for m in ev.kills.moments]


def test_the_play_without_a_name_gets_the_one_left():
    feed = Feed().line(AT, "Kason", "Fulano.XYZ").line(AT + 10, "Kason", "Beltrano.XYZ").line(AT + 20, "Sicrano.XYZ", "GMZ")
    plays = [play("Kason", KILL, AT, "Fulano.XYZ"), play("Kason", KILL, AT + 10), play("GMZ", DEATH, AT + 20)]
    assert names_of(plays, feed) == ["Fulano.XYZ", "Beltrano.XYZ", "Sicrano.XYZ"]


def test_two_plays_without_a_name_go_by_the_order_of_the_lines():
    feed = Feed().line(AT, "Kason", "Fulano.XYZ").line(AT + 1.5, "Kason", "Beltrano.XYZ")
    plays = [play("Kason", KILL, AT), play("Kason", KILL, AT + 1.5)]
    assert names_of(plays, feed) == ["Fulano.XYZ", "Beltrano.XYZ"]


@pytest.mark.parametrize("line, second", [(0., 1.5), (1.5, 0.), (1.5, None)])
def test_two_plays_that_may_be_each_other_stay_unnamed(line, second):
    """As duas linhas, ou os dois lances, no mesmo quadro (ou um lance sem hora): qual é o de qual?"""
    feed = Feed().line(AT, "Kason", "Fulano.XYZ", pos=1).line(AT + line, "Kason", "Beltrano.XYZ")
    plays = [play("Kason", KILL, AT), play("Kason", KILL, None if second is None else AT + second)]
    assert names_of(plays, feed) == ["?", "?"]


@pytest.mark.parametrize("why", ["uma linha a mais", "uma linha a menos", "linha sem nome", "nome fraco", "longe", "morto por outro",
                                 "nome dado que a linha não diz", "kills que não batem", "quem matou já tinha morrido", "round não lido",
                                 "sem os cinco nomes", "nome dado trocado", "nome dado longe da linha"])
def test_the_account_that_does_not_close_leaves_the_doubt(why):
    feed, edit = Feed(), None
    plays = [play("Kason", KILL, AT, "Fulano.XYZ"), play("Kason", KILL, AT + 10)]
    if why != "uma linha a menos":
        feed.line(AT, "Kason", "Fulano.XYZ")
    if why == "nome fraco":
        feed.line(AT + 10, "Kason", "Beltrano.XYZ", tiles=(0,), gap=(200., 20.))
    elif why == "linha sem nome":
        feed.line(AT + 10, "Kason", "Beltrano.XYZ", like=(.95, .7), gap=(200., 5.))
    else:
        feed.line(AT + (40 if why == "longe" else 10), "Kason", "Beltrano.XYZ")
    if why == "uma linha a mais":                                                             # (de uma tela só: não vira kill)
        feed.line(AT + 30, "Kason", "Sicrano.XYZ", tiles=(0,))
    elif why == "morto por outro":
        feed.line(AT + 5, "GMZ", "Beltrano.XYZ")
        plays.append(play("GMZ", KILL, AT + 5, "Beltrano.XYZ"))
    elif why == "nome dado que a linha não diz":
        plays[0] = play("Kason", KILL, AT, "Zutano.XYZ")
    elif why == "nome dado trocado":                                                          # (o Beltrano é o segundo a morrer)
        feed = Feed().line(AT, "Kason", "Fulano.XYZ").line(AT + 5, "Kason", "Beltrano.XYZ")
        plays = [play("Kason", KILL, AT, "Beltrano.XYZ"), play("Kason", KILL, AT + 5)]
    elif why == "nome dado longe da linha":
        plays[0] = play("Kason", KILL, AT - 20, "Fulano.XYZ")
    elif why == "kills que não batem":
        def edit(rk, saved): rk.kills["Kason"] = 3
    elif why == "quem matou já tinha morrido":
        feed.line(AT + 40, "Beltrano.XYZ", "GMZ")
        plays[1] = play("GMZ", DEATH, AT + 40)
        feed.items = [x for x in feed.items if not (x[2] >= AT + 10 and NAMES[x[4]] == "Kason")]
        feed.line(AT + 10, "Spiritz", "Beltrano.XYZ")
        plays.append(play("Spiritz", KILL, AT + 10, "Beltrano.XYZ"))
    elif why == "round não lido":
        def edit(rk, saved): rk.not_read = "sem feed"
    elif why == "sem os cinco nomes":
        def edit(rk, saved): saved[R.KEY]["deles"] = [*THEIRS[:4], THEIRS[0]]
    assert names_of(plays, feed, edit)[1] == "?"


def test_a_nick_learned_wrong_never_names_anybody():
    """Um dos cinco nomes não é de ninguém: as linhas de quem falta saem com o nome mais parecido. O programa nunca deu aquele nome a
    lance nenhum, então a partida não tem os cinco provados."""
    def feed(): return Feed().line(AT, "Kason", "Fulano.XYZ")
    plays = [play("Kason", KILL, AT)]
    assert names_of(plays, feed()) == ["Fulano.XYZ"]
    assert names_of(plays, feed(), names=THEIRS[:4]) == ["?"]                                  # (o quinto nunca aparece)


def test_a_player_seen_as_two_leaves_too_many_doubts():
    """O mesmo jogador aprendido com dois nicks: os cinco nomes têm prova, mas os lances de quem ficou de fora são todos "?"."""
    feed = Feed().line(AT, "Kason", "Fulano.XYZ").line(AT + 10, "GMZ", "Beltrano.XYZ")
    feed.line(AT + 20, "GMZ", "Sicrano.XYZ")
    plays = [play("Kason", KILL, AT), play("GMZ", KILL, AT + 10), play("GMZ", KILL, AT + 20)]   # (3 de 28 lances)
    assert names_of(plays, feed) == ["?", "?", "?"]
    assert names_of(plays[:1], feed) == ["Fulano.XYZ"]


@pytest.mark.parametrize("more, named", [(1, True), (6, False)])
def test_a_match_full_of_doubts_does_not_hold_the_names_of_the_others(more, named):
    """A live passa de ``BLANK`` por causa de uma partida ruim: a outra, com poucos "?", ainda ganha o nome. A ruim, não."""
    feed = Feed().line(AT, "Kason", "Fulano.XYZ").line(AT + 10, "GMZ", "Beltrano.XYZ")
    bad = [play("Spiritz", KILL, AT + 4000 + 60 * i) for i in range(6)]
    plays = [play("Kason", KILL, AT)] + [play("GMZ", KILL, AT + 10 + 60 * i) for i in range(1, more)]
    one, two = video([], *proof(feed), plays, feed=feed, read=False), video([], *proof(feed), bad, feed=feed, read=False)
    R.fill([*one, *two], feed.saved())
    assert one[0].rounds[-1].kills.moments[0].opponent == ("Fulano.XYZ" if named else "?")
    assert {m.opponent for m in two[0].rounds[-1].kills.moments} == {"?"}


def test_a_match_over_the_limit_keeps_its_names_when_the_live_has_few_doubts():
    """O limite por partida só soma: a live com poucos "?" preenche como antes, mesmo na partida com mais deles."""
    feed = Feed().line(AT, "Kason", "Fulano.XYZ")
    plays = [play("Kason", KILL, AT), *(play("GMZ", KILL, AT + 60 * i) for i in (1, 2))]          # (3 de 28: passa do limite)
    one, two = video([], *proof(feed), plays, feed=feed, read=False), video([], *proof(feed), *proof(feed), feed=feed, read=False)
    R.fill([*one, *two], feed.saved())
    assert one[0].rounds[-1].kills.moments[0].opponent == "Fulano.XYZ"


@pytest.mark.parametrize("like, gap, rounds, named", [(.9, 200., 1, True), (.9, 200., 2, False), (.95, 90., 2, False), (.95, 200., 2, True)])
def test_the_substitute_of_a_few_rounds_gets_nobodys_name(like, gap, rounds, named):
    """O reserva joga só o fim da partida: os cinco têm prova nos outros rounds, e a linha dele casa mais ou menos com o nome do titular
    mais parecido. O nome que não casa com sobra só vale para o "?" sozinho entre os rounds vizinhos."""
    feed = Feed()
    before = proof(feed)
    plays = [[play("Kason", KILL, AT + 400. * n)] for n in range(rounds)]
    for (m,) in plays:
        feed.line(m.t, "Kason", "Fulano.XYZ", like=(.95, like), gap=(200., gap))
    maps = video([], *before, *plays, feed=feed, read=False)
    R.fill(maps, feed.saved())
    assert [ev.kills.moments[0].opponent for ev in maps[0].rounds[-rounds:]] == ["Fulano.XYZ" if named else "?"] * rounds


def test_the_names_left_are_the_same_in_the_redo():
    """A análise e a refação passam pela mesma ``fill``, e de novo por cima nada muda."""
    feed = Feed().line(AT, "Kason", "Fulano.XYZ")
    rounds = proof(feed)
    one, two = (video([], *rounds, [play("Kason", KILL, AT)], feed=feed, read=False) for _ in range(2))
    R.fill(one, feed.saved())
    R.fill(two, json.loads(json.dumps(feed.saved())))
    first = [ev.kills.moments for ev in one[0].rounds]
    assert first == [ev.kills.moments for ev in two[0].rounds] and first[-1][0].opponent == "Fulano.XYZ"
    R.fill(one, feed.saved())
    assert first == [ev.kills.moments for ev in one[0].rounds]


def test_our_death_read_by_little_on_one_screen_is_the_line_of_the_others():
    """0.17.67 (Outlast 1/9 Border round 7): 3 telas com o Atom morto, e uma, que não mostra essa linha, com "Kason" borrado no lugar
    dele, no mesmo segundo e do mesmo matador. O alerta dizia que o Kason morreu, e ele estava vivo."""
    def feed(tiles=(2,), t=500., gap=28., like=.67, who="Fulano.XYZ", more=(0, 1)):
        out = Feed().line(500., "Fulano.XYZ", "Atom", tiles=more, pos=1)
        return out.line(t, who, "Kason", tiles=tiles, like=(.89, like), gap=(210., gap))

    def told(feed):
        return [(x[0], x[2]) for x in alerts(video([], [death("Atom", 500.)], feed=feed))]

    def rows(feed):
        return R.transcribe(feed.items, NAMES, {}, feed.lines, OURS)

    [row] = rows(feed())
    assert (row.killer, row.victim, row.either, row.seen, len(row.lines), row.gaps[1]) == ("Fulano.XYZ", "Atom", "", 3, 3, 400.)
    assert told(feed()) == []
    # o nome lido com folga, a tela que mostra as duas linhas, outro segundo, outro matador, ou o Atom também numa tela só: duas mortes
    for other in (feed(gap=200., like=.95), feed(tiles=(1,)), feed(t=503.), feed(who="Sicrano.XYZ"), feed(more=(0,))):
        assert len(rows(other)) == 2 and told(other) == [("releitura_morte", "Kason")]
