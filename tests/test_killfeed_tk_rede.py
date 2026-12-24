"""O fogo amigo que a rede vê e os moldes não (0.17.57, ``killfeed._net_teamkill``): a linha "nosso -> nosso" é só a morte da
vítima, e a "deles -> deles" não é de ninguém. Na dúvida, a kill fica."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import pytest

from r6rounds import killfeed as KF
from r6rounds.rounds import MatchMap, RoundEvent
from tests.test_killfeed_conta import BANNER, _decided, _kills, _line
from tests.test_killfeed_troca_e_resto import _row


def _played(name: str, banner: float, result: str, cause: str, color: bool = True):
    """O round de uma live de treino: as linhas do feed da grade com a nota da rede e o lado pela cor."""
    with gzip.open(Path(__file__).parent / "data" / "feed_tk_rede.json.gz", "rt", encoding="utf-8") as fh:
        rows = json.load(fh)[name]
    lines_ = []
    for d in rows:
        ln = KF.Line.from_dict(d)
        if "alt" in d:
            ln.alt, ln.alt_net = KF.Line.from_dict({**d, "obs": d["alt"]}).obs, d["alt_net"]
        ln.net_p, ln.net_all, ln.side_apart = d.get("net_p"), d.get("net_all"), d.get("lado") if color else None
        lines_.append(ln)
    ev = RoundEvent(t_start=banner, t_end=banner + 3, round_no=1, result=result, how="", confidence=1.0, cause=cause)
    KF.decide([MatchMap(1, [ev], name="Mapa")], lines_)
    return ev.kills


def _seen(rk) -> list[tuple]:
    return [(e.t, e.kind, e.who) for e in rk.events]


# --- os rounds de verdade

def test_our_teamkill_pushed_up_at_once_is_only_the_death():
    """Shopify 6/4 Fortress round 10 (perdido): "Kason.100T -> Hotancold.100T" (6060,5) e, meio segundo depois,
    "Spoit.SR -> Kason.100T". Contava 1 kill do Kason, e a morte do Hotancold só em 6062,0, numa tela."""
    rk = _played("shopify_6_4_fortress_r10", 6074.0, "L", "objetivo")
    assert rk.kills == {"Spiritz": 1} and rk.died == set(KF.NAMES) and rk.opening == ("Gomez", "OPD")
    assert _seen(rk) == [(6057.0, "morte", "GMZ"), (6057.5, "morte", "Atom"), (6058.0, "kill", "Spiritz"),
                         (6060.0, "morte", "Hotancold"), (6060.5, "morte", "Kason"), (6074.5, "morte", "Spiritz")]


def test_their_teamkill_with_a_nick_like_two_of_ours_is_nobodys():
    """SSG 8/30 Villa round 11 (ganho por eliminação): "Dream.SSG -> Gity.SSG" (3366,0) contava como kill do Kason. São 4
    kills nossas, e nenhuma regra procura a 5ª no lugar dela."""
    rk = _played("ssg_8_30_villa_r11", 3379.5, "W", "kills")
    assert rk.kills == {"GMZ": 1, "Hotancold": 1, "Kason": 2}
    assert [e.t for e in rk.events if e.who == "Kason"] == [3375.0, 3379.5]


@pytest.mark.parametrize("color", [True, False])
def test_the_kill_of_an_opponent_with_our_tag_stays(color):
    """C9 5/29 Chalet round 1: "GMZ.100T -> Panbazou.100T" (174,5), o adversário com a nossa tag. A rede dá o Hotancold como
    vítima com 0,53, 0,50 e 0,31 em 3 das 5 telas, e é kill, com a cor ou sem ela."""
    rk = _played("c9_5_29_chalet_r1", 237.5, "W", "kills", color)
    assert rk.kills == {"GMZ": 1, "Hotancold": 2, "Spiritz": 1, "Kason": 1} and "Hotancold" not in rk.died
    assert (174.5, "kill", "GMZ") in _seen(rk)


# --- o nosso

def _notes(killers: dict, victims: dict) -> tuple:
    return tuple(killers.get(n, 0.02) for n in KF.NAMES) + tuple(victims.get(n, 0.02) for n in KF.NAMES)


def _others(clear=8, dull=0, tiles=range(5)):
    """As outras linhas da live, depois do round: em cada tela, ``clear`` kills nossas que a rede lê bem e ``dull`` borradas."""
    out = [_line(k, 600.0 + 10 * i) for i in range(clear + dull) for k in tiles]
    for n, ln in enumerate(out):
        ln.net_all = _notes({"Atom": 0.95 if n < clear * len(tiles) else 0.45}, {})
    return out


def _ours(tiles=(0, 1, 2), victims=(0.55, 0.60, 0.75), killers=(0.60, 0.55, 0.30), t=240.0, **kw):
    """"Kason -> Hotancold": os moldes leem quem matou nas 2 primeiras telas, e a rede a vítima em cada uma."""
    return [_row(k, t, kill="Kason", named=n < 2, net=_notes({"Kason": q}, {"Hotancold": v}), **kw)
            for n, (k, v, q) in enumerate(zip(tiles, victims, killers))]


def _lost(lines_):
    return _decided(lines_, result="L", cause="objetivo")


def test_the_victim_dies_and_nobody_kills():
    rk = _lost(_ours())
    assert rk.kills == {} and rk.died == {"Hotancold"} and rk.opening == ("Hotancold", "OPD")
    # no round ganho que precisa da 5ª kill, a linha não volta por outra regra
    rk = _decided(_kills("Atom", n=4) + _ours())
    assert rk.kills == {"Atom": 4} and rk.died == {"Hotancold"}


def test_the_teamkill_line_found_again_does_not_complete_the_round():
    """A linha some 2,5 s depois e é achada de novo na fileira de cima: em 2 telas é a cópia (``_count_copies``), numa só é a
    kill lida numa tela (``_fill_kills``). No round ganho com 4 kills, nenhuma das duas volta."""
    for n in (2, 1):
        first = _ours(n=5)
        again = [_row(k, 242.5, n=6, rows=(1,), kill="Kason", net=_notes({"Kason": 0.55}, {"Hotancold": 0.40})) for k in range(n)]
        new = [_row(k, 242.5, victim="Atom") for k in (0, 1, 2)]
        rk = _decided(_kills("Atom", n=4) + first + again + new)
        assert rk.kills == {"Atom": 4} and rk.died == {"Hotancold", "Atom"}, n


def _colored(lines_, *sides):
    for ln, side in zip(lines_, sides):
        ln.side_apart = side
    return lines_


def test_the_color_of_two_teams_keeps_the_kill():
    assert _lost(_colored(_ours(), 1.0)).kills == {"Kason": 1}
    assert _lost(_colored(_ours(), KF.SAME_TEAM_CUT)).kills == {"Kason": 1}
    assert _lost(_colored(_ours(), 0.1)).kills == {}


@pytest.mark.parametrize("victims, killers, teamkill", [
    ((0.55, 0.60, 0.75), (0.60, 0.55, 0.30), True),
    ((0.55, 0.60, 0.69), (0.60, 0.55, 0.30), False),        # nenhuma tela vê a vítima com TK_CLEAR
    ((0.49, 0.40, 0.75), (0.60, 0.55, 0.30), False),        # só uma tela com TK_HALF
    ((0.50, 0.04, 0.75), (0.60, 0.55, 0.30), False),        # a média abaixo de TK_VICTIM
    ((0.02, 0.75, 0.75), (0.85, 0.55, 0.30), False),        # uma tela lê a kill com certeza
    ((0.75, 0.75, 0.02), (0.30, 0.55, 0.85), False),        # também a que os moldes não leem
])
def test_the_net_has_to_see_the_victim(victims, killers, teamkill):
    assert _lost(_ours(victims=victims, killers=killers)).kills == ({} if teamkill else {"Kason": 1})


def test_two_tiles_are_not_enough():
    assert _lost(_ours(tiles=(0, 1), victims=(0.60, 0.75), killers=(0.60, 0.55))).kills == {"Kason": 1}


def test_two_kills_together_are_left_alone():
    """O evento de duas linhas juntas do Kason não sai inteiro por causa de uma delas."""
    twice = [_row(k, 240.0, n=10, kill="Kason", rows=(1,), net=_notes({"Kason": 0.60}, {})) for k in (0, 1)]
    assert _lost(_ours() + twice).kills == {"Kason": 2}


@pytest.mark.parametrize("dt", [0.5, 1.0, 1.5])
def test_the_kill_of_the_shooter_right_after_the_teamkill_is_not_lost(dt):
    """O Kason mata o Hotancold e, até 1,5 s depois, um deles. O evento junta a linha do fogo amigo, com o rótulo na tela 0, e
    a da kill, com o rótulo na tela 3: são duas linhas, e não dá para tirar o evento inteiro."""
    shot = [_row(k, 240.0, kill="Kason", named=k == 0, rows=(0, 0, 1), net=_notes({"Kason": 0.5}, {"Hotancold": 0.75}))
            for k in (0, 1, 2)]
    kill = [_row(k, 240.0 + dt, kill="Kason", named=k == 3, net=_notes({"Kason": 0.70}, {})) for k in (0, 1, 2, 3)]
    assert _lost(shot + kill).kills == {"Kason": 1}


def _same_color(t=240.0):
    """O fogo amigo do Kason que a cor já tirava (``_same_team``)."""
    return _colored([_row(k, t, kill="Kason", p=0.90) for k in (0, 1, 2)], 0.05, 0.02, -0.03)


def test_the_next_line_of_the_shooter_completes_the_won_round():
    """6 s depois do fogo amigo, uma linha nova dele, lida numa tela só: nasce na fileira de baixo em 3 telas, e é a 5ª kill do
    round ganho, como na 0.17.55. A mesma leitura na fileira de cima é a linha velha achada de novo."""
    def read(pos):
        return [_line(3, 246.0, pos=pos, kill={"Kason": 0.74})] + [_line(k, 246.0) for k in (4, 5)]
    rk = _decided(_kills("Atom", n=4) + _same_color() + read(0))
    assert rk.kills == {"Atom": 4, "Kason": 1} and [e.t for e in rk.events if e.filled] == [246.0]
    assert _decided(_kills("Atom", n=4) + _same_color() + read(1)).kills == {"Atom": 4}
    # uma só das outras telas mostra a linha nascer: não há prova de que ela é nova
    old = [_line(3, 246.0, kill={"Kason": 0.74}), _line(4, 246.0), _line(5, 246.0, n=KF.FILL_SEEN - 1)]
    assert _decided(_kills("Atom", n=4) + _same_color() + old).kills == {"Atom": 4}


@pytest.mark.parametrize("t", [300.5, 301.0, 302.5, 303.5])
def test_the_teamkill_after_the_banner_is_not_the_last_kill(t):
    """O fogo amigo que nasce depois do banner (300,0), no round ganho com 4 kills: nem a rede nem a cor deixam a R4
    (``_fresh_kills``) contar a linha."""
    four = _kills("Atom", n=4)
    split = [{"Kason": 0.27, "Hotancold": 0.34}, {"Kason": 0.29, "Atom": 0.28}, {"Kason": 0.25, "Atom": 0.47}]
    theirs = [_row(k, t, kill="Kason", named=k < 2, net=_notes(q, {})) for k, q in enumerate(split)]
    for lines_ in (theirs, _ours(t=t), _same_color(t)):
        assert _decided(four + lines_ + _others()).kills == {"Atom": 4}
    assert _decided(four + [_row(k, t, kill="Kason") for k in (0, 1, 2)]).kills == {"Atom": 4, "Kason": 1}


def test_the_teamkill_at_the_banner_is_not_the_last_kill_of_somebody_else():
    """A linha do adversário matando o adversário junto com o banner: os moldes leem "Kason" em 2 telas e "GMZ" em 3. Sem o
    evento dela, a ÚLTIMA-F (``_last_kills``) votava na linha e dava a kill, com outro nome."""
    split = [{"Kason": 0.27, "Hotancold": 0.34}, {"Kason": 0.29, "Hotancold": 0.28}, {"Kason": 0.25, "Hotancold": 0.47}]

    def banner(nets):
        out = [_row(k, 300.0, kill="Kason", net=nets[k]) for k in (0, 1)]
        for k in (2, 3, 4):
            ln = _line(k, 300.0, kill={"GMZ": 0.60, "Kason": 0.30})
            ln.net_all = nets[k % 3]
            out.append(ln)
        return out
    empty = [_line(k, 100.0 + 3 * i) for i in range(12) for k in range(5)]
    four = _kills("Atom", n=4) + empty + _others()
    assert _decided(four + banner([_notes(q, {}) for q in split])).kills == {"Atom": 4}
    # sem a rede, a linha vale pelos moldes, como antes
    assert sum(_decided(four + banner([None] * 3)).kills.values()) == 5


def test_the_reading_with_the_learned_nicks_does_not_bring_the_teamkill_back():
    """O evento da mesma linha na leitura com os nicks aprendidos (``labeled``): nem com o nome de quem atirou nem com outro."""
    ev = RoundEvent(t_start=BANNER, t_end=BANNER + 3, round_no=1, result="L", how="", confidence=1.0, cause="objetivo")

    def played(*extra):
        KF.decide([MatchMap(1, [ev], name="Mapa")], _ours(), labeled=list(extra))
        return ev.kills.kills

    def again(who, t):
        lines_ = [_line(k, t, kill={who: 0.90}) for k in (0, 1)]
        return KF.FeedEvent(t, "kill", who, 1, 2, {k: (t, 0) for k in (0, 1)}, lines=tuple(lines_))
    assert played(again("Kason", 240.0)) == played(again("GMZ", 240.0)) == played(again("Kason", 243.0)) == {}
    assert played(again("GMZ", 243.0)) == {"GMZ": 1}            # outra linha, de outro


def test_the_victim_that_dies_in_another_line_or_kills_later_is_a_misread():
    """Quem morre em outra linha, ou mata depois, não morreu nesta: a kill fica."""
    for t in (230.0, 247.0):
        rk = _lost(_ours() + [_row(k, t, victim="Hotancold") for k in (0, 1, 2)])
        assert rk.kills == {"Kason": 1}, t
    assert _lost(_ours() + [_row(k, 250.0, kill="Hotancold") for k in (0, 1, 2)]).kills == {"Kason": 1, "Hotancold": 1}
    # a kill dele de antes não atrapalha
    assert _lost(_ours() + [_row(k, 230.0, kill="Hotancold") for k in (0, 1, 2)]).kills == {"Hotancold": 1}


def test_the_trade_with_the_two_lines_on_the_screen_stays():
    """"Kason -> fora" e, na fileira de baixo, "fora -> Hotancold": são duas linhas, e a kill conta."""
    kill = [_row(k, 240.0, kill="Kason", rows=(0, 1), p=0.70) for k in (0, 1, 2)]
    death = [_row(k, 240.5, victim="Hotancold", p=0.97) for k in (0, 1, 2)]
    rk = _lost(kill + death)
    assert rk.kills == {"Kason": 1} and rk.died == {"Hotancold"}


def test_the_trade_seen_one_line_per_tile_stays():
    """2 telas só mostram a linha da kill, e outras 2 só a da morte, na mesma hora e na mesma fileira: a tela da kill não lê a
    vítima, e não dá para dizer que é uma linha só."""
    trade = {"tiles": (0, 1, 2, 3), "victims": (0.02, 0.02, 0.95, 0.95)}
    assert _lost(_ours(**trade, killers=(0.75, 0.75, 0.02, 0.02))).kills == {"Kason": 1}


def test_two_lines_joined_on_a_tile_are_not_a_teamkill():
    """O rastreio emenda a linha da kill e a da morte que entra no lugar dela: metade dos quadros tem quem matou, e a outra
    metade a vítima. As notas de quem matou e da vítima não passam de 1 juntas."""
    joined = {"victims": (0.50, 0.50, 0.75), "killers": (0.50, 0.50, 0.02)}
    assert _lost(_ours(**joined)).kills == {"Kason": 1}
    assert _lost(_ours(victims=(0.56, 0.50, 0.75), killers=(0.56, 0.50, 0.02))).kills == {}


# --- o deles

def _theirs(killers, sides=(), others=None):
    """A linha que os moldes leem "Kason" em 2 telas; ``killers``: as notas da rede de cada tela para quem matou."""
    rows = [_row(k, 240.0, kill="Kason", named=k < 2, net=_notes(q, {})) for k, q in enumerate(killers)]
    return _colored(rows, *sides) + (_others() if others is None else others)


@pytest.mark.parametrize("killers, counts", [
    ([{"Kason": 0.27, "Hotancold": 0.34}, {"Kason": 0.29, "Atom": 0.28}, {"Kason": 0.25, "Atom": 0.47}], False),
    ([{"Kason": 0.50, "Hotancold": 0.34}, {"Kason": 0.29, "Hotancold": 0.28}, {"Kason": 0.25}], True),     # uma tela lê o nome
    ([{"Kason": 0.23, "Hotancold": 0.07}, {"Kason": 0.21}, {"Kason": 0.26}], True),         # fraca, mas só um nome
    ([{"Kason": 0.12, "Hotancold": 0.09}, {"Kason": 0.12, "Hotancold": 0.09}, {"Hotancold": 0.09}], True),  # quase muda
])
def test_the_net_split_between_two_of_ours_reads_nobody(killers, counts):
    rk = _lost(_theirs(killers))
    assert rk.kills == ({"Kason": 1} if counts else {}) and rk.died == set()


@pytest.mark.parametrize("clear, dull, counts", [(8, 0, False), (5, 3, False), (4, 4, True), (0, 8, True), (3, 0, True)])
def test_a_blurred_tile_does_not_say_whose_the_nick_is(clear, dull, counts):
    """Com a imagem borrada, a nota de uma kill nossa também se divide entre dois dos nossos: a kill só sai se a rede lê bem as
    outras linhas das telas (``_reads_well``), e com poucas linhas não dá para saber. As telas que não mostram a linha não
    contam."""
    split = [{"Kason": 0.27, "Hotancold": 0.30}] * 3
    lines_ = _theirs(split, others=_others(clear, dull, range(3)) + _others(0 if clear else 8, 0 if dull else 8, (3, 4)))
    assert _lost(lines_).kills == ({"Kason": 1} if counts else {})


def test_their_teamkill_before_our_first_line_is_flagged():
    """O primeiro duelo é a 1ª linha com um dos nossos, e o aviso diz onde olhar (a regra do analista para o fogo amigo deles)."""
    split = [{"Kason": 0.27, "Hotancold": 0.34}, {"Kason": 0.29, "Atom": 0.28}, {"Kason": 0.25, "Atom": 0.47}]
    first = [_row(k, 240.0, kill="GMZ") for k in (0, 1, 2)]
    before = _theirs(split)
    for ln in before[:3]:
        ln.birth, ln.obs = 230.0, [KF.Obs(o.t - 10.0, o.pos, o.names, o.you) for o in ln.obs]
    rk = _lost(before + first)
    assert rk.kills == {"GMZ": 1} and rk.opening == ("Gomez", "OPK") and rk.their_teamkill == 230.0
    assert _lost(_theirs(split) + [_row(k, 230.0, kill="GMZ") for k in (0, 1, 2)]).their_teamkill is None


def test_the_color_keeps_the_weak_kill():
    split = [{"Kason": 0.27, "Hotancold": 0.30}] * 3
    assert _lost(_theirs(split)).kills == {}
    assert _lost(_theirs(split, (1.0,))).kills == {"Kason": 1}


def test_without_the_net_nothing_changes():
    lines_ = _ours()
    for ln in lines_:
        ln.net_all = None
    assert _lost(lines_).kills == {"Kason": 1}
