"""A morte nossa que faltava ou sobrava (0.17.63), uma causa de cada vez:

- o round perdido na defesa pouco depois do plant deles é o time eliminado (``killfeed._wiped_after_plant``), e a linha miúda
  que as telas leem juntas dá a hora da morte (``_wiped_when``), ou a saída da partida (``apply_left``);
- a morte que entrou no lugar de outra linha, no quadro em que ela sumia (``_joined_deaths``);
- a linha que uma tela viu entrar e as outras só acharam depois, já subida (``_net_alone``);
- a morte dos nicks aprendidos que a rede desmente, com outra linha nascida no mesmo quadro (``_net_denies``);
- o nome dado pela ordem dos ícones que a tela da própria pessoa e o feed desmentem (``_own_tile_denies``, ``_never_written``).

Tudo com dados inventados."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from r6rounds import killfeed as KF
from r6rounds.cause import ATK, DEF
from r6rounds.objective import CARRIER_DX_MAX, OWNER_DX
from r6rounds.rounds import MatchMap, RoundEvent
from tests.test_icones import OTHER, _icon_rows
from tests.test_killfeed_curta import _net, _upper
from tests.test_killfeed_troca_e_resto import _many, _row
from tests.test_killfeed_ultima import BANNER

N = len(KF.NAMES)
CARRIER = (OWNER_DX[0] + CARRIER_DX_MAX) / 2         # o quadradinho de quem leva o desativador, na largura da tela
DEAD = ("Atom", "GMZ", "Hotancold", "Spiritz")


def _four_dead(last=BANNER - 40.0):
    return [_row(k, last - 10.0 * i, victim=w) for i, w in enumerate(reversed(DEAD)) for k in range(5)]


def _faint(tile, t, who="Kason", p=0.54, rest=0.09, n=11, rows=(0,)):
    """A linha miúda: a rede dá a morte a ``who`` com ``p``, longe do 2º nome, e ``rest`` para "outro": nenhuma regra a lê."""
    v = [(1 - p - rest) / (N - 1)] * N
    v[KF.NAMES.index(who)] = p
    return _with_net(_row(tile, t, n=n, rows=rows, named=False), [0.02] * N + v)


def _with_net(ln, notes):
    ln.net_p = ln.net_all = tuple(notes)
    return ln


def _plant(before, tiles=range(5), frames=6, badge=()):
    """O relógio vermelho do plant na ação, ``before`` segundos antes do banner, visto por ``tiles`` desde ``frames`` quadros
    antes dele. ``badge``: o quadradinho de quem leva o desativador (o ataque é nosso)."""
    t = BANNER - before
    return {"t": t, "apoio": 18, "telas": {str(k): {"caixa": [0, 0, 1, 1], "quadros": [
        [t + 0.5 * i, list(badge) if i < 0 else []] for i in range(-frames, 10)]} for k in tiles}}


def _lost(lines_, plants=(), side=DEF, reason="", result="L", joined=None):
    ev = RoundEvent(t_start=BANNER, t_end=BANNER + 3, round_no=1, result=result, how="", confidence=1.0, cause="objetivo",
                    side=side)
    if reason:
        ev.readings = [SimpleNamespace(t=BANNER, reading=SimpleNamespace(reason_text=reason, team_text=""))]
    KF.decide([MatchMap(1, [ev], name="Bank")], lines_, objective=list(plants), joined=joined)
    return ev.kills


# ---------------------------------------------------------------- o plant deles que não teve tempo de explodir

def test_the_round_lost_soon_after_their_plant_killed_everyone():
    """Do plant à explosão passam 45 s: perdido na defesa 2 s depois do plant deles, o time foi eliminado. A 5ª morte está no
    feed, miúda: as telas juntas dão a hora dela."""
    lines_ = _many() + _four_dead() + [_faint(k, BANNER - 3.5) for k in range(5)]
    rk = _lost(lines_, [_plant(2.0)])
    assert rk.died == set(KF.NAMES) and rk.wiped == []
    assert [(e.t, e.tiles) for e in rk.events if e.who == "Kason"] == [(BANNER - 3.5, 5)]
    # sem a linha, a morte conta sem hora
    rk = _lost(_many() + _four_dead(), [_plant(2.0)])
    assert rk.died == set(KF.NAMES) and rk.wiped == ["Kason"] and "Kason" not in {e.who for e in rk.events}
    assert "mortes só pelo plant deles (time eliminado): Kason" in rk.text()


@pytest.mark.parametrize("before, dead", [(2.0, True), (39.5, True), (41.0, False), (45.0, False), (49.0, False)])
def test_the_bomb_that_may_have_exploded_leaves_the_fifth_alive(before, dead):
    assert ("Kason" in _lost(_many() + _four_dead(), [_plant(before)]).died) == dead


@pytest.mark.parametrize("plants, kw", [
    ([], {}),                                                            # sem plant, o fim do round pode ser outro
    ([_plant(2.0)], {"side": ATK}),                                      # no ataque o plant é nosso
    ([_plant(2.0)], {"side": None}),                                     # não se sabe o lado
    ([_plant(2.0, badge=(CARRIER,))], {}),                               # o desativador estava com um dos nossos
    ([_plant(2.0, frames=2)], {}),                                       # as telas podem ter pegado o plant no meio
    ([_plant(2.0, tiles=(0, 1))], {}),
    ([_plant(45.0), _plant(2.0)], {}),                                   # outro vermelho a 45 s do banner
    ([_plant(53.0), _plant(20.0)], {}),                                  # ... ou antes: o banner lido com atraso
    ([_plant(2.0)], {"reason": "FAILED TO DISABLE THE DEFUSER"}),        # o motivo do banner diz que explodiu
])
def test_without_the_proof_of_the_plant_nobody_else_dies(plants, kw):
    assert _lost(_many() + _four_dead(), plants, **kw).died == set(DEAD)


def test_the_icons_tell_the_time_before_the_plant_does(monkeypatch):
    """A 5ª morte que os ícones da barra viram tem hora: o plant só completa a que ninguém viu (Border round 1, 2 de treino: a
    hora sumia com o plant antes dos ícones)."""
    def rules(windows, *_, **__):
        for ev, *_ in windows:
            if ev.t_start == BANNER:
                ev.kills.died.add("Kason")
                ev.kills.icon_deaths.append(("Kason", BANNER - 60.0))
        return {}

    ev = RoundEvent(t_start=BANNER, t_end=BANNER + 3, round_no=1, result="L", how="", confidence=1.0, cause="objetivo", side=DEF)
    monkeypatch.setattr(KF, "_icon_rules", rules)
    KF.decide([MatchMap(1, [ev], name="Bank")], _many() + _four_dead(), objective=[_plant(2.0)], icons={"quadros": [[0.0]]})
    assert ev.kills.wiped == [] and ev.kills.icon_deaths == [("Kason", BANNER - 60.0)] and ev.kills.died == set(KF.NAMES)


def test_two_missing_deaths_are_not_filled():
    """Com 3 mortes lidas falta mais de uma: o feed deixou de mostrar alguma coisa, e o round fica como foi lido."""
    lines_ = _many() + [ln for ln in _four_dead() if ln.birth > BANNER - 65.0]
    assert _lost(lines_, [_plant(2.0)]).died == {"GMZ", "Hotancold", "Spiritz"}


def test_who_left_and_only_died_by_the_count_has_the_time_he_left():
    """Quem saiu da partida com o round valendo morreu nele. Se a morte só vinha do fim do round, sem hora, a hora é a da saída; a
    que o feed deu fica como está."""
    ev = RoundEvent(t_start=BANNER, t_end=BANNER + 3, round_no=1, result="L", how="", confidence=1.0, cause="objetivo", side=DEF)
    after = RoundEvent(t_start=BANNER + 300.0, t_end=BANNER + 303.0, round_no=2, result="W", how="", confidence=1.0)
    maps = [MatchMap(1, [ev, after], name="Bank")]
    KF.decide(maps, _many() + _four_dead(), objective=[_plant(2.0)])
    rk = ev.kills
    assert rk.wiped == ["Kason"] and "Kason" not in {e.who for e in rk.events}
    assert KF.apply_left(maps, [[BANNER - 60.0, "Kason", 0.9]]) == 1
    assert rk.died == set(KF.NAMES) and rk.wiped == []
    assert [(e.t, e.kind) for e in rk.events if e.who == "Kason"] == [(BANNER - 60.0, "morte")]
    before = list(rk.events)
    assert KF.apply_left(maps, [[BANNER - 60.0, "GMZ", 0.9]]) == 0 and rk.events == before


# ---------------------------------------------------------------- a morte que entrou no lugar de outra linha

def _long(tiles=range(5), t=200.0, n=22, first="GMZ"):
    return [_row(k, t, n=n, victim=first) for k in tiles]


def _halves(lines_, long, who="Kason", p=0.97, first="GMZ", same=0.7, kill=None):
    at = {id(ln): i for i, ln in enumerate(lines_)}
    return {"rede": "x", "lista": [[at[id(ln)], _net(kill, who, p=p), _net(None, first), same, 0.0] for ln in long]}


def _joined(long, extra=(), result="L", **kw):
    lines_ = _many() + list(extra) + long
    return _lost(lines_, result=result, joined=_halves(lines_, long, **kw))


def test_the_death_in_the_second_half_of_a_long_line_counts():
    """A linha do GMZ dura duas vidas nas 5 telas: na segunda metade é a do Kason. A hora é estimada e ela nunca abre o round."""
    rk = _joined(_long())
    assert rk.died == {"GMZ", "Kason"} and rk.first_event().who == "GMZ"
    dead, = [e for e in rk.events if e.who == "Kason"]
    assert dead.t == pytest.approx(205.5) and dead.tiles == 5 and len(dead.spliced) == 5


def test_the_line_alone_in_another_tile_gives_the_time():
    """Cortada pelo fim do round, a metade daria a hora cedo demais: se noutra tela a mesma linha nasce sozinha, na fileira de baixo,
    com o nome dele pela rede, a hora é a dela. Só diz quando: sem as metades ela não conta."""
    alone = _with_net(_row(8, 207.0, named=False), _net(None, "Kason", p=0.94))
    rk = _joined(_long(n=20), extra=[alone])
    dead, = [e for e in rk.events if e.who == "Kason"]
    assert (dead.t, dead.tiles, dead.spliced) == (207.0, 6, ()) and dead.filled and rk.first_event().who == "GMZ"
    for other in (_with_net(_row(8, 207.0, named=False), _net(None, "Kason", p=0.80)),                  # sem certeza
                  _with_net(_row(8, 207.0, rows=(1,), named=False), _net(None, "Kason", p=0.94)),       # achada depois de subir
                  _with_net(_row(8, 214.0, named=False), _net(None, "Kason", p=0.94))):                 # longe demais
        dead, = [e for e in _joined(_long(n=20), extra=[other]).events if e.who == "Kason"]
        assert dead.t == pytest.approx(204.5) and dead.spliced


def test_the_dead_man_does_not_kill_after_it():
    """A kill que só a rede leu, bem depois, não é dele: o nome do adversário é que parece o dele. Já a que os moldes também
    leem diz que ele estava vivo, e a morte não conta."""
    net = [_upper(k, 270.0, who="Kason", pos=0, n=11) for k in (0, 1)]
    rk = _joined(_long(), extra=net)
    assert "Kason" in rk.died and not rk.kills.get("Kason")
    rk = _joined(_long(), extra=[_row(k, 270.0, kill="Kason") for k in (0, 1, 2)])
    assert "Kason" not in rk.died and rk.kills == {"Kason": 1}


@pytest.mark.parametrize("tiles, kw", [
    ((0,), {}),                                  # uma tela só
    (range(5), {"p": 0.60}),                     # nenhuma tela com certeza
    (range(5), {"who": "GMZ"}),                  # a mesma morte, parada na tela
    (range(5), {"same": 0.95}),                  # a mesma imagem nas duas metades
    (range(5), {"kill": "Atom"}),                # nome nosso dos dois lados: fogo amigo
])
def test_the_long_line_that_proves_nothing(tiles, kw):
    assert _joined(_long(tiles), **kw).died == {"GMZ"}


def test_a_death_already_read_and_the_last_one_alive_of_a_won_round():
    seen = [_row(k, 206.0, victim="Kason") for k in (8, 9)]
    rk = _joined(_long(), extra=seen)
    assert [e.t for e in rk.events if e.who == "Kason"] == [206.0]          # a linha inteira de outras telas é a hora de verdade
    others = [_row(k, 150.0 + 8 * i, victim=w) for i, w in enumerate(("Atom", "Hotancold", "Spiritz")) for k in range(5)]
    assert "Kason" not in _joined(_long(), extra=others, result="W").died
    assert "Kason" in _joined(_long(), extra=others, result="L").died


# ---------------------------------------------------------------- a linha que as outras telas só acharam subida

def _entering(tile, t, rows, who="Atom", n=11, notes=None):
    """A linha da morte de ``who`` que só a rede lê, com a fileira de cada quadro."""
    ln = _row(tile, t, n=n, rows=rows, named=False)
    ln.alt = _row(tile, t, n=n, rows=rows, victim=who).obs
    ln.alt_net = True
    return _with_net(ln, notes or _net(None, who, p=0.83))


def _climb(row=1, late=1.0, who="Atom"):
    """A tela 1 vê a linha entrar em 200 e subir 1 s depois; as telas 0, 3 e 4 só a acham em 200 + ``late``, já em ``row``."""
    return [_entering(1, 200.0, (0, 0, 1))] + [_entering(k, 200.0 + late, (row,), who=who, n=9) for k in (0, 3, 4)]


def _dead_labels(lines_):
    labs = {n: KF.label(ln, None) for n, ln in enumerate(lines_)}
    KF._net_alone(lines_, labs, {})
    return [labs[n][0] for n in range(len(lines_))]


def test_the_line_the_other_tiles_find_already_up_confirms_the_first():
    assert _dead_labels(_climb())[0] == "Atom"
    assert _dead_labels(_climb(row=2))[0] is None                    # outra fileira: não é a mesma linha
    assert _dead_labels(_climb(who="Kason"))[0] is None              # outro nome
    assert _dead_labels(_climb()[:1]) == [None]                      # ninguém confirma
    assert _dead_labels(_climb(late=2.0))[0] is None                 # tarde demais: as telas não contam como o mesmo lance
    assert _dead_labels(_climb(late=7.0))[0] is None                 # a da tela 1 já tinha saído do feed


def test_the_line_other_tiles_saw_being_born_later_does_not_confirm_the_early_one():
    """A tela 1 dá a linha 1 s antes, no lugar da que entrou antes dela. Se outra tela a viu nascer na fileira de baixo, a hora é a
    dessa tela: a da tela 1 não vale por uma terceira, que só a achou já subida."""
    born = _entering(2, 201.0, (0, 1))
    assert _dead_labels(_climb() + [born])[0] is None
    assert _dead_labels(_climb() + [_entering(2, 201.0, (0, 1), who="Kason")])[0] == "Atom"      # a de outro nome não diz nada


def test_the_death_goes_to_who_the_tiles_read_and_not_to_the_owner_of_one():
    """Na tela 2 a linha diz "YOU", que a rede lê como outro dos nossos, com certeza: a mesma linha, na mesma fileira, já é a do Atom."""
    you = _entering(2, 200.0, (0, 0, 1), who="Hotancold", notes=_net(None, "Hotancold", p=0.91))
    lines_ = _many() + _climb() + [you] + [_row(k, 210.0, victim="GMZ") for k in range(5)]
    assert _lost(lines_).died == {"Atom", "GMZ"}


# ---------------------------------------------------------------- os nicks aprendidos contra a rede

def test_the_message_born_in_the_same_frame_does_not_hide_the_line():
    """As telas leem "-> Kason" com certeza na rede, e a mensagem do jogo nasceu no mesmo quadro na fileira de cima: a morte que os
    nicks aprendidos deram ao Atom, nas mesmas linhas, não conta."""
    dead = [_row(k, 200.0, victim="Kason") for k in (0, 4)]
    said = [_row(k, 200.0, rows=(1,), named=False, net=[0.01] * (2 * N)) for k in (0, 4)]
    index = {(ln.tile, ln.birth): ln for ln in dead + said}
    fe = KF.FeedEvent(200.0, "morte", "Atom", 1, 2, lines=tuple(dead))
    assert not KF._net_denies(fe, index)                       # só pela tela e pelo nascimento, era a mensagem que se olhava
    index |= {KF._line_key(ln): ln for ln in dead + said}
    assert KF._net_denies(fe, index)
    rk = KF.RoundKills()
    KF._add_extra(rk, [fe], index)
    assert rk.died == set()
    # na decisão do round, o mesmo
    ev = RoundEvent(t_start=BANNER, t_end=BANNER + 3, round_no=1, result="L", how="", confidence=1.0)
    KF.decide([MatchMap(1, [ev], name="Bank")], _many() + dead + said, labeled=[fe])
    assert ev.kills.died == {"Kason"}
    # a rede vendo o Atom numa delas não desmente
    dead[0].net_all = _net(None, "Atom", p=0.30)
    assert not KF._net_denies(fe, index)


# ---------------------------------------------------------------- o nome dado pela ordem dos ícones

def _named(monkeypatch, feed=(), owner="GMZ", slots=OTHER, killed=True, others=(), gone=()):
    """Um round em que os ícones veem uma morte nossa em 302, sem tela de dono, que a ordem dos ícones dá ao GMZ. ``owner``: de
    quem é a tela 3, em que apagou o 1º ícone, e não o dela; ``feed``: as linhas que nenhum evento usou; ``gone``: as telas que
    ficam sem a barra meio segundo depois."""
    monkeypatch.setattr(KF, "_icon_order", lambda items: {frozenset(OTHER.items()): "GMZ"})
    kill = [_row(k, 302.5, kill="Atom") for k in range(5)] if killed else []
    events = [KF.FeedEvent(302.5, "kill", "Atom", 1, 5, lines=tuple(kill))] if killed else []
    rk = KF.RoundKills(events=events)
    ev = RoundEvent(t_start=500.0, t_end=503.0, round_no=1, result="W", how="", confidence=1.0, cause="kills", kills=rk)
    icons = {"quadros": [r if r[1] not in gone or r[0] <= 302.0 else [r[0], r[1], 0, r[3]]
                         for r in _icon_rows([(302.0, slots), *others])]}
    KF._icon_rules([(ev, 0.0, 500.0, 75.0)], icons, {3: owner}, maps=[0], feed=[*kill, *feed])
    return "GMZ" in rk.died


def test_the_name_by_the_order_falls_only_when_his_tile_and_the_feed_deny_it(monkeypatch):
    """A tela 3 é do GMZ e nela apagou o ícone de outro; o feed, lido nas 5 telas nessa hora, só tem a kill do Atom."""
    assert not _named(monkeypatch)
    assert _named(monkeypatch, owner="Kason")                                        # a tela 3 não é a dele
    assert _named(monkeypatch, killed=False)                                         # o feed não foi lido nessa hora
    loose = [_row(k, 302.5, rows=(1,), named=False) for k in range(2)]
    assert _named(monkeypatch, feed=loose)                                           # duas telas com uma linha que sobra
    assert not _named(monkeypatch, feed=loose[:1])
    assert _named(monkeypatch, feed=[_faint(k, 303.0, who="GMZ") for k in (0, 1)])   # e que pode ser a dele
    theirs = [_row(k, 303.0, named=False, net=_net(None, "Kason")) for k in range(5)]
    assert not _named(monkeypatch, feed=theirs)                                      # a que sobra é a morte de outro


def test_his_own_icon_dimmed_with_another_is_his_death(monkeypatch):
    """Duas mortes nossas no mesmo meio segundo: na tela do GMZ apagaram o 1º e o 5º ícone. O 5º é o dele, e a morte fica."""
    assert _named(monkeypatch, others=[(302.0, {3: 4, 0: 4, 1: 4, 2: 4})])


def test_the_bar_gone_at_the_end_of_the_round_does_not_show_him_alive(monkeypatch):
    """No fim do round a barra some das telas, e o ícone dele não volta aceso: basta o de outro ter apagado na tela dele, e não o 5º
    (CAG 10/4 Villa round 2). Com o 5º apagado na hora, fica."""
    assert not _named(monkeypatch, gone=(3, 4))
    assert _named(monkeypatch, gone=(3, 4), owner="Kason")
    assert _named(monkeypatch, gone=(3, 4), others=[(302.0, {3: 4, 0: 4, 1: 4, 2: 4})])


def test_the_line_that_lasted_two_lives_may_hide_his_death(monkeypatch):
    """Toda morte escreve a sua linha, mas a que entra no quadro em que outra some vira uma só com ela no rastreio: a tela com uma
    linha emendada cuja 2ª nasceu nessa hora não prova que ninguém escreveu. A de antes, a que durou só um pouco mais que uma vida
    e a de uma tela só não mudam nada."""
    long = [_row(k, 297.0, n=22, kill="Atom") for k in range(2)]
    assert _named(monkeypatch, feed=long)
    assert not _named(monkeypatch, feed=long[:1])
    assert not _named(monkeypatch, feed=[_row(k, 280.0, n=22, kill="Atom") for k in range(2)])
    assert not _named(monkeypatch, feed=[_row(k, 296.0, n=14, kill="Atom") for k in range(2)])
