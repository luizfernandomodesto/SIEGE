"""Os erros que o programa cometeu num lote de 16 lives (0.17.65), cada um consertado pela causa: a morte tirada da barra que some no fim do
round, a morte lida na linha da morte de outro, o fogo amigo com a linha achada de novo, a kill que entrou no lugar da outra com o rastreio
parado na fileira, a kill barrada por um pedaço do cenário, a kill de quem morreu na troca de tiros, o "TK" na grade e o lado da live de uma tela
só. Tudo aqui é inventado: as linhas, as horas e os nomes dos adversários."""

from __future__ import annotations

import pytest

from r6rounds import killfeed as KF
from r6rounds import oponente
from r6rounds import releitura as R
from r6rounds.feedocr import sides_by_message
from r6rounds.momentos import DEATH, DOUBT, KILL, Moment
from r6rounds.rounds import MatchMap, RoundEvent
from tests.test_icones import _icon_events, _icon_rows
from tests.test_killfeed_curta import _enemy, _net, _round, _solo
from tests.test_killfeed_tk_rede import _lost, _notes, _ours
from tests.test_killfeed_troca_e_resto import _row
from tests.test_killfeed_ultima import _background, _line

N = len(KF.NAMES)


# ---------------------------------------------------------------- a barra que some na 5ª kill

@pytest.mark.parametrize("fifth, dead", [(302.0, False), (301.5, False), (302.5, True)])
def test_who_disappears_with_the_fifth_kill_did_not_die(fifth, dead):
    """Com os 5 deles mortos o round acabou, e a barra some de todas as telas: ninguém nosso morreu ali. A de antes da 5ª kill vale."""
    kills = [KF.FeedEvent(t, "kill", "Atom", 1, 3) for t in (200.0, 210.0, 220.0, 230.0, fifth)]
    icons = {"quadros": _icon_rows([(302.0, {0: 1, 1: 3, 2: 2, 3: 4, 4: 2})])}
    rk = _icon_events(kills, icons, {3: "GMZ"})
    assert ([w for w, _ in rk.icon_deaths] == ["GMZ"]) == dead


def test_four_kills_or_a_lost_round_do_not_end_it():
    kills = [KF.FeedEvent(200.0 + 10 * i, "kill", "Atom", 1, 3) for i in range(5)]
    ev = RoundEvent(t_start=300.0, t_end=303.0, round_no=1, result="W", how="", confidence=1.0)
    assert KF._fifth_kill(ev, KF.RoundKills(events=kills)) == 240.0
    assert KF._fifth_kill(ev, KF.RoundKills(events=kills[:4])) is None
    spliced = [*kills[:4], KF.FeedEvent(240.0, "kill", "GMZ", 1, 3, spliced=((3, 230.0),))]
    assert KF._fifth_kill(ev, KF.RoundKills(events=spliced)) is None              # (a hora dela é estimada)
    ev.result = "L"
    assert KF._fifth_kill(ev, KF.RoundKills(events=kills)) is None


def _double(*tiles, t=301.0):
    """Um evento de duas kills do Atom, com as linhas de cada tela nestas horas."""
    return KF.FeedEvent(t, "kill", "Atom", 2, 3, lines=tuple(_row(k, birth, kill="Atom") for k, some in enumerate(tiles) for birth in some))


def test_two_kills_in_one_event_have_their_own_times():
    """As duas kills estão num evento só, com a hora da 1ª: o round acaba na 2ª, e quem morreu entre elas morreu mesmo."""
    ev = RoundEvent(t_start=310.0, t_end=313.0, round_no=1, result="W", how="", confidence=1.0)
    kills = [KF.FeedEvent(t, "kill", "Atom", 1, 3) for t in (200.0, 210.0, 220.0)]
    both = (301.0, 303.0)
    for last, over in ((_double(both, both, both), 303.0), (_double(both, both, (301.0,)), 303.0),
                       (_double((301.0, 302.0), (301.5, 303.0)), 302.5),
                       (_double((301.0,), (301.0,)), None), (_double(), None)):          # (nenhuma tela mostra as duas)
        assert KF._fifth_kill(ev, KF.RoundKills(events=[*kills, last])) == over
    first = _double((200.0, 201.0), t=200.0)
    assert KF._fifth_kill(ev, KF.RoundKills(events=[first, *kills[1:], KF.FeedEvent(240.0, "kill", "GMZ", 1, 3)])) == 240.0
    icons = {"quadros": _icon_rows([(302.0, {0: 1, 1: 3, 2: 2, 3: 4, 4: 2})])}
    for births, dead in (((301.0, 303.0), ["GMZ"]), ((301.0, 301.5), []), ((301.0,), ["GMZ"])):
        rk = _icon_events([*kills, _double(births, births, births)], icons, {3: "GMZ"})
        assert [w for w, _ in rk.icon_deaths] == dead


# ---------------------------------------------------------------- uma linha, um morto

def test_the_learned_nicks_do_not_kill_another_one_on_the_same_line():
    """4 telas dão a morte do Kason; com os nicks aprendidos, 2 delas leem Atom na mesma linha. Morre um só."""
    lines_ = [_row(k, 200.0, victim="Kason", net=[0.05] * (2 * N)) for k in range(4)]
    real = KF.FeedEvent(200.0, "morte", "Kason", 1, 4, lines=tuple(lines_))
    rk = KF.RoundKills(died={"Kason"}, events=[real])
    KF._add_extra(rk, [KF.FeedEvent(200.0, "morte", "Atom", 1, 2, lines=tuple(lines_[1:3]))], {})
    assert rk.died == {"Kason"}
    # numa linha que não é a da morte do Kason, a do Atom conta
    other = _row(1, 230.0, victim="Atom")
    KF._add_extra(rk, [KF.FeedEvent(230.0, "morte", "Atom", 1, 2, lines=(other, lines_[2]))], {})
    assert rk.died == {"Kason", "Atom"}


# ---------------------------------------------------------------- o fogo amigo com a linha achada de novo

def _at(tile, times, pos, net, t=None):
    """Uma linha vista só nos quadros ``times``, na fileira ``pos``."""
    ln = _row(tile, times[0] if t is None else t, n=len(times), named=False, net=net)
    ln.obs = [KF.Obs(at, pos, o.names, o.you) for at, o in zip(times, [ln.obs[0]] * len(times))]
    return ln


def _again(p=0.87, times=(241.0, 242.0), pos=0, tile=2):
    """A linha do fogo amigo na tela 2, que o rastreio perdeu e achou de novo no meio dela."""
    return _at(tile, times, pos, _notes({}, {"Hotancold": p}))


def _weak():
    """O fogo amigo que a regra de sempre não pega: nenhuma tela dá a vítima com TK_CLEAR, e a tela que deu a kill lê mal o morto."""
    lines_ = _ours(victims=(0.17, 0.60, 0.62), killers=(0.74, 0.55, 0.30))
    lines_[1] = _row(1, 240.0, kill="Kason", named=False, net=_notes({"Kason": 0.55}, {"Hotancold": 0.60}))
    lines_[2] = _at(2, (240.0, 240.5, 241.5, 242.5, 243.0), 0, _notes({"Kason": 0.30}, {"Hotancold": 0.62}))
    return lines_


def test_the_same_line_found_again_says_who_died():
    assert _lost(_weak()).kills == {"Kason": 1}
    rk = _lost(_weak() + [_again()])
    assert rk.kills == {} and rk.died == {"Hotancold"}
    assert [(e.t, e.kind, e.who) for e in rk.events] == [(240.0, "morte", "Hotancold")]       # uma vez, na hora em que a linha nasceu
    assert _lost(_weak() + [_again(p=0.60)]).kills == {"Kason": 1}                             # nem nela o morto é nítido


def test_two_tracks_of_the_same_row_are_the_same_line():
    a = _at(2, (240.0, 240.5, 241.5, 242.5), 1, _notes({}, {}))
    assert KF._woven(a, _again(times=(241.0, 242.0), pos=1))
    assert not KF._woven(a, _again(times=(241.0, 242.0), pos=0))                 # outra fileira: outra linha
    assert not KF._woven(a, _again(times=(243.0, 243.5), pos=1))                 # só depois dela: pode ser a seguinte
    assert not KF._woven(a, _again(times=(241.5, 242.0), pos=1))                 # as duas no mesmo quadro
    assert not KF._woven(a, _again(times=(241.0, 242.0), pos=1, tile=3))


# ---------------------------------------------------------------- a kill que entrou com o rastreio parado na fileira

def _swap(first=0.95, second=0.95, up=0.97, up_pos=1, n=9, who="Hotancold", start=0.5):
    """A tela 1 mostra "Spiritz -> X" e, ``start`` s depois, "<who> -> Y" no lugar dela: uma trilha só na fileira de baixo, e a linha do
    Spiritz achada de novo na de cima."""
    low = _row(1, 250.0, n=n, named=False, net=_notes({"Spiritz": 0.49, who: 0.49} if who != "Spiritz" else {"Spiritz": 0.95}, {}))
    seen = [("Spiritz", first)] + [(who, second)] * 2
    low.alt = [KF.Obs(250.0 + i, 0, [(0.01, False, p if w == name else 0.01, False) for name in KF.NAMES], low.obs[0].you)
               for i, (w, p) in enumerate(seen)]
    low.alt_net = True
    top = _row(1, 250.0 + start, n=10, rows=(up_pos,), kill="Spiritz", net=_notes({"Spiritz": up}, {}))
    return [low, top]


def test_the_kill_that_took_the_place_of_the_other_counts():
    rk = _round(_background() + _swap(), result="L")
    assert rk.kills == {"Spiritz": 1, "Hotancold": 1}
    assert [(e.t, e.who) for e in rk.events if e.who == "Hotancold"] == [(250.5, "Hotancold")]


@pytest.mark.parametrize("kw", [dict(first=0.60), dict(second=0.60), dict(up=0.80), dict(up_pos=2), dict(n=4), dict(who="Spiritz"),
                                dict(start=2.5)])
def test_the_second_half_needs_the_whole_proof(kw):
    """As fotos nítidas dos dois lados, a linha que subiu logo em cima e logo em seguida, a trilha durando depois dela, e outro nome."""
    halves = KF._swapped_halves(_swap())
    assert halves and halves[0][0].unteaching and not KF._swapped_halves(_swap(**kw))     # (não ensina os nicks: ``_unteach``)


def test_the_second_half_with_one_of_ours_dying_is_no_kill():
    lines_ = _swap()
    for o in lines_[0].alt[1:]:
        o.names[0] = (0.80, True, *o.names[0][2:])
    assert not KF._swapped_halves(lines_)


# ---------------------------------------------------------------- o pedaço do cenário

def test_a_piece_of_the_scenery_does_not_deny_the_kill():
    """Outra tela lê "morte do Atom" num pedaço solto na 3ª fileira, sem nenhuma linha embaixo dele: a linha do feed entra embaixo."""
    air = _line(3, 250.0, pos=2)
    air.net_all = _net(victim="Atom", p=0.70)
    kill = _solo()
    assert _round(_background() + [air, kill], result="L").kills == {"Atom": 1} and kill.unteaching      # (não ensina os nicks: ``_unteach``)
    # com uma linha embaixo, ou na mesma fileira da kill, é linha do feed: vale contra
    below = [_enemy(3, 250.0, pos=0), _enemy(3, 250.0, pos=1)]
    assert _round(_background() + [air, *below, _solo()], result="L").kills == {}
    air = _line(3, 250.0, pos=0)
    air.net_all = _net(victim="Atom", p=0.70)
    assert _round(_background() + [air, _solo()], result="L").kills == {}


# ---------------------------------------------------------------- a troca de tiros com a morte nascida antes

def _net_only(lines_):
    for ln in lines_:
        ln.net_only = True
    return lines_


def test_the_kill_over_the_line_of_his_own_death_came_before_it():
    kills = _net_only([_row(k, 240.5, rows=(1,), kill="Kason") for k in (0, 1, 2)])
    dead = [_row(k, 240.5, victim="Kason") for k in (0, 1)]
    fe = KF.FeedEvent(240.5, "kill", "Kason", 1, 3, lines=tuple(kills))
    rk = KF.RoundKills(died={"Kason"}, events=[KF.FeedEvent(240.0, "morte", "Kason", 1, 2, lines=tuple(dead))])
    assert KF._over_death(fe, rk)
    rk.events[0] = KF.FeedEvent(240.0, "morte", "Kason", 1, 1, lines=tuple(dead[:1]))          # uma tela só não prova
    assert not KF._over_death(fe, rk)
    under = [_row(k, 240.5, rows=(2,), victim="Kason") for k in (0, 1)]                        # a kill embaixo: ele já tinha morrido
    rk.events[0] = KF.FeedEvent(240.0, "morte", "Kason", 1, 2, lines=tuple(under))
    assert not KF._over_death(fe, rk)


# ---------------------------------------------------------------- "TK" na grade

OURS = list(KF.NAMES)


def _reread(killer="Kason", victim="GMZ", gaps=(200.0, 400.0), t=100.0, tiles=3):
    return R.Row(t=t, killer=killer, victim=victim, tiles=tiles, seen=3, gaps=gaps)


def _named(rows, *moments):
    rk = KF.RoundKills(moments=list(moments), reread=rows if isinstance(rows, list) else [rows])
    R.name_teamkills(rk, OURS)
    return [m.opponent for m in rk.moments]


def test_our_teamkill_is_named_on_the_grid():
    dead = Moment("GMZ", DEATH, "1:20", 101.0, opponent=DOUBT)
    assert _named(_reread(), dead) == [oponente.TK]
    assert _named(_reread(gaps=(20.0, 400.0)), dead) == [DOUBT]                   # quem matou não é certo
    assert _named(_reread(killer="Fulano.XYZ"), dead) == [DOUBT]                  # um adversário: o nome é assunto do ``oponente``
    assert _named(_reread(killer="GMZ"), dead) == [DOUBT]
    assert _named(_reread(t=140.0), dead) == [DOUBT]                              # outra hora
    assert _named(_reread(), dead._replace(opponent="Fulano.XYZ")) == [oponente.TK]   # (o nome saiu de quem só escolhe entre os 5 deles)


@pytest.mark.parametrize("tiles", [0, 1])
def test_an_unknown_opponent_read_as_one_of_ours_is_no_teamkill(tiles):
    """O adversário que não está entre os dez nomes da partida casa um pouco com um nosso em cada tela: a soma passa, tela nenhuma lê."""
    assert _named(_reread(tiles=tiles), Moment("GMZ", DEATH, "1:20", 101.0, opponent=DOUBT)) == [DOUBT]


def test_the_killer_with_another_kill_at_the_same_time():
    """Uma kill contada dele na mesma hora só atrapalha se nenhuma outra linha a explica: aí ela pode ser a do fogo amigo."""
    dead, shot = Moment("GMZ", DEATH, "1:20", 101.0, opponent=DOUBT), Moment("Kason", KILL, "1:20", 100.5, opponent=DOUBT)
    assert _named(_reread(), dead, shot) == [DOUBT, DOUBT]
    assert _named([_reread(), _reread(victim="Fulano.XYZ")], dead, shot) == [oponente.TK, DOUBT]
    assert _named([_reread(), _reread(victim="Fulano.XYZ", t=140.0)], dead, shot) == [DOUBT, DOUBT]


# ---------------------------------------------------------------- o lado pela mensagem "X has found the bombs"

def _map(side=None, weak=True, n=12):
    evs = [RoundEvent(t_start=400.0 * i, t_end=400.0 * i + 3, round_no=i, result="W", how="", confidence=1.0) for i in range(1, n + 1)]
    for i, ev in enumerate(evs):
        ev.side, ev.side_weak = (side if i < 6 else {"ATK": "DEF", "DEF": "ATK"}.get(side)), weak
    return MatchMap(1, evs, name="Bank")


def _said(who: dict) -> dict:
    """{round: quem achou a bomb} -> o "kills" com a mensagem 200 s antes do banner de cada um."""
    lines_ = [{"tela": 0, "t": 400.0 * n - 200, "n": 9, "obs": []} for n in who]
    return {"linhas": lines_, "ocr": [[j, 0, f"{name} has found the bombs", 0.9] for j, name in enumerate(who.values())]}


THEM = {n: "Fulano.XYZ" for n in (1, 2, 4)}
US = {n: "Kason.100T" for n in (7, 9)}


def test_who_finds_the_bombs_is_attacking():
    """O único placar que deu o lado diz o contrário: não vale mais que os rounds que mostram quem atacou."""
    match = _map("ATK")
    assert sides_by_message([match], _said({**THEM, **US})) == [match]
    assert [(ev.side, ev.side_weak) for ev in match.rounds] == [("DEF", False)] * 6 + [("ATK", False)] * 6
    match = _map(None, weak=False)                                               # nenhum rótulo lido
    assert sides_by_message([match], _said({1: "Atom.100T", 2: "GMZ.100T", 8: "Fulano.XYZ"}))
    assert match.rounds[0].side == "ATK" and match.rounds[11].side == "DEF"


@pytest.mark.parametrize("who, weak", [
    ({**THEM, **US}, False),                              # o placar deu o lado firme: é ele que vale
    ({1: "Fulano.XYZ", 7: "Kason.100T"}, True),           # 2 rounds só
    ({**THEM, 5: "Atom.100T"}, True),                     # os rounds não concordam
    (THEM, True),                                         # nenhum nick nosso lido: pode ser um dos nossos ilegível
    ({}, True),
])
def test_without_the_whole_proof_the_side_stays(who, weak):
    match = _map("ATK", weak=weak)
    assert sides_by_message([match], _said(who)) == []
    assert [(ev.side, ev.side_weak) for ev in match.rounds] == [("ATK", weak)] * 6 + [("DEF", weak)] * 6
