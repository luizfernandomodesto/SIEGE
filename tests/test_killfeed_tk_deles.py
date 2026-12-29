"""O fogo amigo e o suicídio deles contados como kill nossa (0.17.63): o nick de quem atirou se parece com um dos nossos e os
moldes o leem. A cor das caixinhas (``killfeed._same_team`` e ``_all_but_one``, esta com a rede), a linha da nossa morte
(``_own_rows``) e a linha da morte deles (``_on_their_line``) dizem que não é. Ninguém nosso ganha a kill, e a morte deles
entra na conta do round (``RoundKills.theirs``). Na dúvida, a kill fica."""

from __future__ import annotations

import pytest

from r6rounds import killfeed as KF
from r6rounds.rounds import MatchMap, RoundEvent
from tests.test_killfeed_conta import BANNER, _kills
from tests.test_killfeed_conta_round import ALONE, _match
from tests.test_killfeed_tk_rede import _colored, _notes, _others
from tests.test_killfeed_troca_e_resto import _row


def _played(lines_, labeled=(), result="W", cause="kills", deles=()):
    """O round decidido como na refação: ``decide`` e ``close_counts``. ``labeled``: a leitura com os nicks aprendidos."""
    ev = RoundEvent(t_start=BANNER, t_end=BANNER + 3, round_no=1, result=result, how="", confidence=1.0, cause=cause)
    maps = [MatchMap(1, [ev], name="Mapa")]
    KF.decide(maps, lines_ + _others(), labeled=list(labeled))
    KF.close_counts(maps, {"telas": [], "saiu": {"lista": [], "deles": [[t, 5, 0.7] for t in deles]}})
    return ev.kills


def _tk(sides, t=240.0, who="Kason", net=0.60, read=2, **kw):
    """"Zorro.XYZ -> Bigode.XYZ" em cada tela de ``sides`` (o lado pela cor), lida ``who`` pelos moldes nas ``read`` primeiras."""
    return _colored([_row(k, t, kill=who, named=k < read, net=_notes({who: net}, {}), **kw) for k in range(len(sides))], *sides)


# --- a cor das caixinhas

@pytest.mark.parametrize("sides, counts", [
    ((-0.06, 0.00, 0.05, -0.45, -0.02), False),     # uma tela com a cor do fundo (SSG 10/7 Villa round 4)
    ((-0.02, -0.16, -0.04, 1.24), False),           # uma com o molde de quem matou no cenário (SSG 9/30 Fortress round 1)
    ((-0.01, -0.27, -0.20, 0.06), False),           # DZ ACAD 9/8 Villa round 11
    ((0.02, 0.05, 0.01), False),                    # todas as que têm a cor: já bastava, como antes
    ((0.12, 0.99, 0.23, 0.76), True),               # 2 de 4: a vítima de nick curto (5F Lair round 1, uma kill certa)
    ((0.02, 0.05, 1.00), True),                     # 2 de 3
    ((0.02, 0.05, 0.01, 1.00, 0.90), True),         # 3 iguais, mas 2 telas dizem que é kill
    ((0.05, 1.00), True),
    ((0.05,), True),                                # uma tela só não prova
    ((0.90, 1.05, 0.70, 1.10, 1.00), True),
])
def test_one_tile_may_disagree_with_three_of_the_same_color(sides, counts):
    rk = _played(_kills("Atom", n=4) + _tk(sides))
    assert rk.kills == ({"Atom": 4, "Kason": 1} if counts else {"Atom": 4})
    assert rk.theirs == ([] if counts else [(240.0, "morte")])
    ev = RoundEvent(t_start=BANNER, t_end=BANNER + 3, round_no=1, result="W", how="", confidence=1.0, cause="kills", kills=rk)
    assert KF.round_doubts(ev) == []                # com a morte deles, a conta fecha em 5 dos dois jeitos


def test_their_teamkill_before_our_first_line_does_not_open_the_round():
    """O primeiro duelo é a 1ª linha com um dos nossos, e o aviso diz onde olhar (a regra do analista)."""
    rk = _played(_kills("Atom", n=4) + _tk((0.0, 0.0, 0.05, -0.45), t=130.0))
    assert rk.opening == ("Atom", KF.OPK) and rk.their_teamkill == 130.0
    assert all(e.t != 130.0 for e in rk.events)


def test_the_line_of_the_same_color_does_not_come_back_by_another_rule():
    """A linha achada de novo 2,5 s depois na fileira de cima, numa tela só, não completa a conta do round ganho."""
    again = [_row(0, 242.5, n=6, rows=(1,), kill="Kason", net=_notes({"Kason": 0.60}, {}))]
    rk = _played(_kills("Atom", n=4) + _tk((0.0, 0.0, 0.05, -0.45)) + again)
    assert rk.kills == {"Atom": 4} and rk.theirs == [(240.0, "morte")]


@pytest.mark.parametrize("net", [
    {"Kason": 0.95},                    # a rede tem certeza do nome: a cor é que errou em três telas
    {"Kason": 0.82},
])
def test_the_color_of_three_tiles_does_not_beat_a_sure_net(net):
    """Com uma tela dizendo outra coisa, a cor sozinha não tira a kill: a de três telas também erra."""
    rows = [_row(k, 240.0, kill="Kason", named=k < 2, net=_notes(net, {})) for k in range(4)]
    rk = _played(_kills("Atom", n=4) + _colored(rows, 0.02, 0.05, 0.01, 1.00))
    assert rk.kills == {"Atom": 4, "Kason": 1} and rk.theirs == []


def test_two_lines_of_the_same_name_in_one_event_are_left_alone():
    """"Zorro -> Bigode" lida "Kason" e, meio segundo depois, uma kill do Kason: um evento de duas linhas. A cor é a de uma delas,
    e o evento não sai inteiro."""
    shot = _tk((0.0, 0.0, 0.05, -0.45, 0.02), read=5, rows=(0, 1))
    kill = _colored([_row(k, 240.5, kill="Kason") for k in range(5)], *[1.0] * 5)
    rk = _played(_kills("Atom", n=3) + shot + kill)
    assert rk.kills == {"Atom": 3, "Kason": 2} and rk.theirs == []


def test_our_own_teamkill_is_not_a_death_of_theirs():
    """O nosso matando o nosso também tem as duas caixinhas da mesma cor: a kill sai pela cor, como antes, e a conta não ganha
    uma morte deles, porque a rede vê a vítima nossa. Nem com a rede certa de que quem matou é nosso: a vítima pode ser um dos
    nossos com outro nick. Com uma tela dizendo outra coisa, nada muda."""
    def shot(net, *sides):
        return _colored([_row(k, 240.0, kill="Kason", named=k < 2, net=net) for k in range(4)], *sides)
    for net in (_notes({"Kason": 0.60}, {"GMZ": 0.40}), _notes({"Kason": 0.90}, {})):
        rk = _played(_kills("Atom", n=4) + shot(net, 0.0, 0.0, 0.05, -0.05))
        assert rk.kills == {"Atom": 4} and rk.theirs == [], net
        rk = _played(_kills("Atom", n=4) + shot(net, 0.0, 0.0, 0.05, -0.45))
        assert rk.kills == {"Atom": 4, "Kason": 1} and rk.theirs == [], net
    # e com menos de TK_TILES telas da linha não se sabe: a kill sai pela cor, como antes, e a conta fica aberta
    rk = _played(_kills("Atom", n=4) + _tk((0.02, 0.05)))
    assert rk.kills == {"Atom": 4} and rk.theirs == []


# --- a leitura com os nicks aprendidos na linha da nossa morte

def _death(t=240.0, victim="Atom", tiles=range(4), **kw):
    """"Zorro.XYZ -> Atom.100T", a nossa morte."""
    return _colored([_row(k, t, victim=victim, **kw) for k in tiles], *[-1.0] * len(tiles))


def _event(who, *rows, side=None):
    """A kill de ``who`` que a leitura com os nicks aprendidos deu, nas linhas (tela, hora, fileira), com o lado pela cor."""
    lines_ = tuple(_row(k, t, kill=who, rows=(pos,)) for k, t, pos in rows)
    for ln in lines_:
        ln.net_all, ln.side_apart = None, side
    order = {ln.tile: (ln.birth, -ln.obs[0].pos) for ln in lines_}
    return KF.FeedEvent(min(t for _, t, _ in rows), "kill", who, 1, len(order), order, lines=lines_)


def test_the_line_of_our_death_does_not_prove_a_kill():
    """SSG 10/7 Villa round 1: "Zorro -> Atom.100T" e, meio segundo depois, "Zorro -> Bigode". A leitura com os nicks aprendidos
    juntava as duas linhas numa kill do Atom: sem as da morte dele, sobram as duas do fogo amigo, com a mesma cor."""
    death = _death(rows=(1,))
    shot = _colored([_row(k, 240.5, net=_notes({"Atom": 0.10}, {})) for k in range(5)], -0.20, -0.05, 0.10, -0.03, 0.01)
    lines_ = _kills("GMZ", n=4) + death + shot
    rk = _played(lines_, [_event("Atom", (2, 240.0, 1), (3, 240.0, 1), (0, 240.5, 0), (4, 240.5, 0))])
    assert rk.kills == {"GMZ": 4} and rk.died == {"Atom"} and rk.theirs == [(240.5, "morte")]


def _pushed(net):
    """SSG 10/7 Kafe round 2: "Zorro -> Bigode", empurrada na hora por "Zorro -> Atom.100T": sem a cor (só a fileira de baixo é
    medida). ``net``: a nota da rede para o GMZ em cada tela."""
    shot = [_row(k, 240.0, rows=(1,), net=_notes({"GMZ": p}, {})) for k, p in enumerate(net)]
    return _kills("Kason", n=4) + _death() + shot


def test_what_is_left_in_one_tile_needs_the_net():
    """Sem a linha da nossa morte, a kill fica numa tela só, e a rede nela tem de dar o nome (NET_CONFIRM)."""
    extra = [_event("GMZ", (2, 240.0, 1), (3, 240.0, 0))]
    rk = _played(_pushed((0.07, 0.30, 0.05, 0.06, 0.30)), extra)
    assert rk.kills == {"Kason": 4} and rk.died == {"Atom"} and rk.theirs == [(240.0, "morte")]
    # com ela, é a troca de tiros: a kill do GMZ e, embaixo, a morte do Atom
    rk = _played(_pushed((0.07, 0.30, KF.NET_CONFIRM, 0.06, 0.30)), extra)
    assert rk.kills == {"Kason": 4, "GMZ": 1} and rk.died == {"Atom"} and rk.theirs == []


def test_the_kill_of_the_learned_nicks_with_its_own_lines_stays():
    """Os casos contrários: a linha dela sem nossa morte nenhuma, e a que perdeu uma tela para a morte e ainda tem duas."""
    line = [_row(k, 240.0, rows=(1,), net=_notes({"GMZ": 0.20}, {})) for k in range(5)]
    lines_ = _kills("Kason", n=4) + line
    assert _played(lines_, [_event("GMZ", (1, 240.0, 1), (2, 240.0, 1))]).kills == {"Kason": 4, "GMZ": 1}
    rk = _played(lines_ + _death(), [_event("GMZ", (1, 240.0, 1), (2, 240.0, 1), (3, 240.0, 0))])
    assert rk.kills == {"Kason": 4, "GMZ": 1} and rk.died == {"Atom"} and rk.theirs == []
    kill, = [e for e in rk.events if e.who == "GMZ"]
    assert (kill.t, kill.tiles, kill.order) == (240.0, 2, {1: (240.0, -1), 2: (240.0, -1)})
    # a cor de dois times confirma, a do mesmo tira
    for side, kills in ((1.0, {"Kason": 4, "GMZ": 1}), (0.02, {"Kason": 4})):
        shown = _kills("Kason", n=4) + _colored([_row(k, 240.0, net=_notes({"GMZ": 0.20}, {})) for k in range(3)], *[side] * 3)
        assert _played(shown, [_event("GMZ", (1, 240.0, 0), (2, 240.0, 0), side=side)]).kills == kills


@pytest.mark.parametrize("net", [0.95, 0.45])
def test_the_line_of_a_counted_kill_is_not_a_death_of_theirs(net):
    """A kill do Kason empurrada pela morte do Atom, e a leitura com os nicks aprendidos dando "GMZ" numa tela de cada linha (SSG 10/7
    Clubhouse round 10). A do GMZ não entra, e a linha, que já é a kill do Kason, não é também a morte de um deles, por mais
    fraca que a rede seja nela: o aviso de que falta uma kill continua."""
    kill = [_row(k, 240.0, rows=(1,), kill="Kason", net=_notes({"Kason": net}, {})) for k in range(5)]
    ev = RoundEvent(t_start=BANNER, t_end=BANNER + 3, round_no=1, result="W", how="", confidence=1.0, cause="kills")
    ev.kills = rk = _played(_kills("Spiritz", n=3) + kill + _death(tiles=range(5)), [_event("GMZ", (2, 240.0, 1), (3, 240.0, 0))])
    assert rk.kills == {"Spiritz": 3, "Kason": 1} and rk.died == {"Atom"} and rk.theirs == []
    assert "falta 1" in KF.round_doubts(ev)[0]


def test_one_line_read_with_two_names_is_one_death_of_theirs():
    shot = _colored([_row(k, 240.0, net=_notes({"Kason": 0.30, "GMZ": 0.30}, {})) for k in range(5)], 0.0, 0.02, 0.01, -0.03, 0.05)
    rk = _played(_kills("Atom", n=3) + shot, [_event("GMZ", (0, 240.0, 0), (1, 240.0, 0)), _event("Kason", (2, 240.0, 0), (3, 240.0, 0))])
    assert rk.kills == {"Atom": 3} and rk.theirs == [(240.0, "morte")]


def test_a_reading_over_two_of_our_kills_is_not_a_death_of_theirs():
    """A leitura com os nicks aprendidos dá "Spiritz" a três linhas de uma tela: a morte do GMZ, a kill dele achada de novo em cima
    dela e a kill do Kason, 2,5 s depois (WC 7/29 Bank round 6). A média das duas kills não dá nenhum dos dois nomes, e nem
    por isso um deles morreu: a conta que não fecha continua avisando."""
    gmz, kas = _notes({"GMZ": 0.97}, {}), _notes({"Kason": 0.80}, {})
    shown = [_row(k, 237.5, n=6, kill="GMZ", net=gmz) for k in range(5)] + [_row(k, 240.0, n=5, rows=(1,), net=gmz) for k in (2, 3)]
    shown += [_row(k, 240.0, n=5, victim="GMZ", net=_notes({}, {"GMZ": 0.96})) for k in range(5)]
    shown += [_row(k, 242.5, n=3 if k in (2, 3) else 11, kill="Kason", net=kas) for k in range(5)]
    ev = RoundEvent(t_start=BANNER, t_end=BANNER + 3, round_no=1, result="W", how="", confidence=1.0, cause="kills")
    ev.kills = rk = _played(_kills("Atom", n=2) + shown, [_event("Spiritz", (2, 240.0, 0), (2, 240.0, 1), (2, 242.5, 0))])
    assert rk.kills == {"Atom": 2, "GMZ": 1, "Kason": 1} and rk.theirs == []
    assert "falta 1" in KF.round_doubts(ev)[0]


def test_the_kill_without_the_lines_of_our_deaths_is_not_counted_again():
    """Sem a rede e sem a cor, as duas leituras dão a kill do Spiritz de 242,0 junto com as linhas da morte do Atom e da
    do GMZ numa tela (SR 7/14 Kafe round 12). A dos nicks aprendidos perde essas linhas e começa 2 s depois, nas mesmas telas."""
    shown = [_row(k, t, victim=who) for t, who in ((240.0, "Atom"), (241.0, "GMZ")) for k in (0, 1, 2)]
    shown += [_row(4, t, kill="Spiritz") for t in (240.0, 241.0)]
    shown += [_row(k, 242.0, kill="Spiritz") for k in range(4)]
    for ln in shown:
        ln.net_all = None
    rows = ((4, 240.0, 0), (4, 241.0, 0), *((k, 242.0, 0) for k in range(4)))
    assert _played(shown, result="L").kills == {"Spiritz": 1}
    assert _played(shown, [_event("Spiritz", *rows)], result="L").kills == {"Spiritz": 1}


def test_without_the_color_one_sure_tile_keeps_the_line_out_of_their_deaths():
    lines_ = [_row(0, 240.0, net=_notes({"GMZ": 0.96}, {}))] + [_row(k, 240.0, net=_notes({"GMZ": 0.20}, {})) for k in range(1, 5)]
    index = KF._net_index(lines_)
    fe = KF.FeedEvent(240.0, "kill", "GMZ", 1, 1, {1: (240.0, 0)}, lines=(lines_[1],))
    assert not KF._foe_died(fe, [], index, False) and KF._foe_died(fe, [], KF._net_index(lines_[1:]), False)


# --- a kill da conta do round na linha da morte deles

def _filled(birth=150.0, pos=0, net=0.17, side=0.95, who="Atom"):
    """A 5ª kill (CONTA-F), lida numa tela só com a cor de kill nossa."""
    ln = _row(3, birth, kill=who, rows=(pos,), net=None if net is None else _notes({who: net}, {}))
    if net is None:
        ln.net_all = None
    return KF.FeedEvent(birth, "kill", who, 1, 1, {3: (birth, -pos)}, filled=True, side=side, lines=(ln,))


@pytest.mark.parametrize("fe, kills", [
    (_filled(), 4),                                 # C9 9/23 Lair round 5: o suicídio, com o molde de quem matou no cenário
    (_filled(birth=150.5), 4),                      # a tela que a viu um quadro depois
    (_filled(net=KF.NET_CONFIRM), 5),               # a rede dá o nome: a kill e a queda entraram juntas
    (_filled(net=None), 5),                         # sem a rede, a cor decide, como antes
    (_filled(birth=149.5), 5),                      # nasceu antes da linha deles: é outra
    (_filled(pos=1), 5),                            # em cima dela: é outra
    (_filled(net=0.90, side=0.02), 4),              # a cor de dois do mesmo time tira, como antes
])
def test_the_filled_kill_on_the_very_line_of_their_death(monkeypatch, fe, kills):
    monkeypatch.setattr(KF, "tile_profiles", lambda tiles: {})
    maps, ev = _match(ALONE)
    ev.kills.events.append(fe)
    ev.kills.kills["Atom"] += 1
    KF.close_counts(maps, {"saiu": {"lista": [], "deles": [[150.0, 5, 0.7]]}})
    assert sum(ev.kills.kills.values()) == kills and ev.kills.theirs == [(150.0, "morte")]


def test_the_death_the_decision_saw_counts_once(monkeypatch):
    """A mesma morte deles pela decisão (``RoundKills.foes``) e pelos recortes ("deles") é uma só; a leitura de antes da
    0.17.48, sem "saiu", tem a da decisão."""
    monkeypatch.setattr(KF, "tile_profiles", lambda tiles: {})
    for said, seen in (([[150.0, 5, 0.7]], [150.0]), ([[120.0, 5, 0.7]], [120.0, 150.5]), (None, [150.5])):
        maps, ev = _match(ALONE)
        ev.kills.foes = [150.5]
        KF.close_counts(maps, {} if said is None else {"saiu": {"lista": [], "deles": said}})
        assert ev.kills.theirs == [(t, "morte") for t in seen]
