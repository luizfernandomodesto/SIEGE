"""A mensagem do jogo que o ``feedmsg`` não reconheceu, lida pelos moldes como kill ou morte de um dos nossos: a rede leu a
linha em todas as telas e não vê nome nosso em nenhuma (``killfeed._net_silent``), e ela não conta.

O caso real (``data/feed_mensagem_sem_molde.json.gz``) é o pedaço das leituras do 5F 7/7 que vai do fim do mapa anterior ao
fim do Bank round 1, um round que passou inteiro numa grade de 4 telas grandes que só durou ele."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import pytest

from r6rounds import killfeed as KF, readings
from r6rounds.rounds import MatchMap, RoundEvent
from tests.test_killfeed_curta import _net
from tests.test_killfeed_ultima import BANNER, _background, _line


def _case():
    path = Path(__file__).parent / "data" / "feed_mensagem_sem_molde.json.gz"
    return json.loads(gzip.decompress(path.read_bytes()))["casos"][0]


def _bank_round_1():
    maps = readings.replay(_case())
    return next(ev for m in maps if m.name == "Bank" for ev in m.rounds if ev.round_no == 1).kills


def test_friendly_fire_message_is_not_a_kill_of_kason():
    """5F 7/7 Bank round 1, conferido nos recortes das 4 telas: "Friendly Fire turned off until Action Phase" (7410,5) virava
    kill do Kason e o OPK do round; com 6 kills, a trava das 5 tirava a do Hotancold (7630,0), que era de verdade."""
    rk = _bank_round_1()
    assert rk.kills == {"Atom": 1, "GMZ": 1, "Hotancold": 1, "Spiritz": 2}
    assert rk.died == {"Atom", "GMZ", "Kason"}
    assert rk.opening == ("Atom", "OPK")
    assert not rk.over


def test_the_case_goes_wrong_without_the_rule(monkeypatch):
    """O pedaço cortado da live reproduz o erro de antes (senão o teste de cima não prova nada)."""
    monkeypatch.setattr(KF, "NET_SILENT", 0.0)
    rk = _bank_round_1()
    assert rk.kills == {"Kason": 1, "Atom": 1, "GMZ": 1, "Spiritz": 2} and rk.opening == ("Kason", "OPK")


def _read(tile, t, net, kind="kill", who="Kason", n=11):
    """A linha que os moldes leem com certeza, com as notas ``net`` da rede (None: a rede não leu a linha)."""
    ln = _line(tile, t, n=n, **{"kill" if kind == "kill" else "victim": {who: 0.90}})
    if net is not None:
        ln.net_all = net
    return ln


def _decide(lines_, labeled=None, known=KF.NAMES):
    """``known``: os nossos que a rede lê no resto da live."""
    ev = RoundEvent(t_start=BANNER, t_end=BANNER + 3, round_no=1, result="L", how="", confidence=1.0, cause="objetivo")
    rest = [_line(tile, 2000.0 + 10.0 * i) for i in range(len(known)) for tile in range(KF.NET_KNOWN_LINES)]
    for ln, who in zip(rest, [w for w in known for _ in range(KF.NET_KNOWN_LINES)]):
        ln.net_all = _net(who)
    KF.decide([MatchMap(1, [ev], name="Bank")], _background() + rest + lines_, labeled=labeled)
    return ev.kills


@pytest.mark.parametrize("kind", ["kill", "morte"])
def test_an_event_the_net_sees_in_no_tile_does_not_count(kind):
    """A mensagem lida como kill ou como morte, em 3 telas ou numa só: não conta, nem é o 1º duelo."""
    real = [_read(tile, 250.0, _net("Atom"), who="Atom") for tile in range(3)]
    for tiles in (range(3), range(1)):
        rk = _decide([_read(tile, 200.0, _net(), kind) for tile in tiles] + real)
        assert rk.kills == {"Atom": 1} and not rk.died and rk.opening == ("Atom", "OPK")
        assert not rk.order_only


@pytest.mark.parametrize("nets", [
    [_net(), _net(), _net("Kason", p=0.23)],        # uma tela ainda vê o nome, mesmo fraco (a kill de verdade mais fraca)
    [_net(), _net(), _net("Atom", p=0.60)],         # vê outro dos nossos: é uma linha nossa, o nome é outra conta
    [_net(), _net(), _net(victim="GMZ", p=0.60)],   # ou um dos nossos morrendo
    [_net(), _net(), None],                         # uma tela sem a leitura da rede: não prova
    [None, None, None],                             # as leituras de antes da 0.17.48
])
def test_any_sign_of_our_names_or_a_missing_reading_keeps_the_event(nets):
    rk = _decide([_read(tile, 200.0, p) for tile, p in enumerate(nets)])
    assert sum(rk.kills.values()) == 1


@pytest.mark.parametrize("score, died", [(0.92, {"Hotancold"}), (0.70, set())])
def test_our_teamkill_the_net_does_not_see_is_not_a_message(score, died):
    """Fogo amigo nosso: os moldes leem os dois nomes na linha, e a rede, fraca nele, nenhum. Mensagem só tem um nome (o
    segundo com menos de TEAMKILL_MIN é um pedaço da frase)."""
    lines_ = [_line(tile, 200.0, kill={"Atom": score}, victim={"Hotancold": score}) for tile in range(2)]
    for ln in lines_:
        ln.net_all = _net()
    rk = _decide(lines_)
    assert not rk.kills and rk.died == died


def test_the_reading_with_the_learned_nicks_does_not_bring_it_back():
    """A leitura com os nicks aprendidos não tem a rede: vale a das mesmas linhas (tela, hora e fileira) na de sempre."""
    lines_ = [_line(tile, 200.0) for tile in range(3)]          # (os moldes de sempre não leem nome na linha)
    again = [_line(tile, 200.0, kill={"Kason": 0.90}) for tile in range(3)]
    extra = [KF.FeedEvent(200.0, "kill", "Kason", 1, 3, lines=tuple(again))]
    for ln in lines_:
        ln.net_all = _net()
    assert _decide(lines_, labeled=extra).kills == {}
    lines_[2].net_all = _net("Kason")
    assert _decide(lines_, labeled=extra).kills == {"Kason": 1}


def test_another_line_born_in_the_same_frame_does_not_answer_for_it():
    """Duas linhas da mesma tela nascidas no mesmo quadro: a mensagem, numa fileira, não tira a kill da outra."""
    message = [_line(tile, 200.0) for tile in range(3)]
    kill = [_line(tile, 200.0, pos=1) for tile in range(3)]
    again = [_line(tile, 200.0, pos=1, kill={"Kason": 0.90}) for tile in range(3)]
    for ln in message:
        ln.net_all = _net()
    for ln in kill:
        ln.net_all = _net("Kason")
    extra = [KF.FeedEvent(200.0, "kill", "Kason", 1, 3, lines=tuple(again))]
    for lines_ in (message + kill, kill + message):
        assert _decide(lines_, labeled=extra).kills == {"Kason": 1}


def test_a_line_without_reading_is_never_silent():
    assert not KF._net_silent([]) and not KF._net_silent(None) and not KF._net_silent([None])


def test_the_silence_says_nothing_of_a_nick_the_net_does_not_know():
    """O Kason com um nick novo: a rede não lê nome nosso em nenhuma linha dele na live. As kills e as mortes que os moldes
    ou os nicks aprendidos acham dele continuam contando; dos outros, que ela lê, a linha calada continua fora."""
    others = [w for w in KF.NAMES if w != "Kason"]
    lines_ = [_line(tile, 200.0) for tile in range(3)]
    again = [_line(tile, 200.0, kill={"Kason": 0.90}) for tile in range(3)]
    extra = [KF.FeedEvent(200.0, "kill", "Kason", 1, 3, lines=tuple(again))]
    for ln in lines_:
        ln.net_all = _net()
    assert _decide(lines_, labeled=extra, known=others).kills == {"Kason": 1}
    assert _decide([_read(tile, 200.0, _net()) for tile in range(3)], known=others).kills == {"Kason": 1}
    assert _decide([_read(tile, 200.0, _net(), "morte") for tile in range(3)], known=others).died == {"Kason"}
    assert not _decide([_read(tile, 200.0, _net(), who="GMZ") for tile in range(3)], known=others).kills


def test_the_names_the_net_reads_in_the_live():
    """Matando ou morrendo, com certeza, em NET_KNOWN_LINES linhas ou mais, cada uma com outra tela no mesmo momento; a
    linha sem a leitura da rede não conta."""
    n = KF.NET_KNOWN_LINES
    lines_ = [_read(tile, 100.0, _net("Atom")) for tile in range(n)]
    lines_ += [_read(tile, 200.0 + KF.GROUP_GAP_S * (tile > 0), _net(victim="GMZ")) for tile in range(n)]
    lines_ += [_read(tile, 300.0, _net("Kason")) for tile in range(n - 1)]                      # faltam telas
    lines_ += [_read(0, 400.0 + 10.0 * i, _net("Hotancold")) for i in range(3 * n)]             # uma tela só, sozinha
    lines_ += [_read(tile, 500.0, _net("Spiritz", p=KF.NET_KNOWN - 0.01)) for tile in range(n)]
    lines_ += [_read(tile, 600.0, None) for tile in range(n)]
    assert KF._net_knows(lines_) == {"Atom", "GMZ"}
    assert KF._net_knows([]) == set()


@pytest.mark.parametrize("nets", [_net("Kason"), _net("Kason", p=0.60)])
def test_the_message_does_not_swallow_the_kill_that_comes_right_after(nets):
    """A mensagem lida "Kason matou" em 2 telas e, 3 s depois, uma kill dele de verdade em outras 2: contada, a mensagem
    fazia da kill uma cópia dela (a mesma linha vista atrasada, ``_lagged``), e depois as duas saíam."""
    message = [_read(tile, 200.0, _net(), n=10) for tile in (0, 1)]
    kill = [_read(tile, 203.0, nets, n=10) for tile in (3, 4)]
    rk = _decide(message + kill)
    assert rk.kills == {"Kason": 1} and rk.opening == ("Kason", "OPK")
    assert [(e.t, e.tiles) for e in rk.events] == [(203.0, 2)]
