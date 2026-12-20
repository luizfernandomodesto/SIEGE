"""A última kill do round ganho por eliminação na grade (ÚLTIMA-F, ``killfeed._last_kills``): a linha do feed que
nasce com o banner, votada com o fundo de cada tela (a nota de cada nome menos a mediana da nota desse nome nas
linhas da tela), quando o round ainda precisa dela.

Os casos reais (``data/feed_ultima_kill.json.gz``) são as linhas do feed (com as mensagens do jogo e o perfil de
moldes de cada tela) do round anterior até logo depois do banner, mais 120 linhas de cada tela espalhadas pela live
(o fundo do voto), cortadas das leituras das lives de treino do censo da última kill (19/12); o round dá no corte o
mesmo que na live inteira."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import pytest

from r6rounds import killfeed as KF
from r6rounds.cause import OBJECTIVE
from r6rounds.rounds import MatchMap, RoundEvent

LOW = (0.30, False, 0.35, False)
BANNER = 300.0


def _obs(t, kill=None, victim=None, pos=0):
    """``kill``/``victim``: nome -> nota como quem matou / como vítima (palavra inteira)."""
    names = []
    for w in KF.NAMES:
        a = list(LOW)
        if victim and w in victim:
            a[0], a[1] = victim[w], True
        if kill and w in kill:
            a[2], a[3] = kill[w], True
        names.append(tuple(a))
    return KF.Obs(t, pos, names, (0.2, False, 0.2, False))


def _line(tile, t, n=11, pos=0, **kw):
    return KF.Line(tile, t, n, [_obs(t + 0.5 * i, pos=pos, **kw) for i in range(min(n, KF.KEEP_OBS))])


def _background(tiles=range(5)):
    """40 linhas sem ninguém nosso em cada tela, depois do round (o fundo do voto: 0,35 para todos)."""
    return [_line(tile, 1000.0 + 10.0 * i) for tile in tiles for i in range(40)]


def _four_kills(who="Kason", n=4):
    """``n`` kills nítidas de ``who`` no meio do round, nas telas 0 a 2."""
    return [_line(tile, 200.0 + 10.0 * i, kill={who: 0.90}) for i in range(n) for tile in range(3)]


def _banner_line(tiles=range(3), t=BANNER, kill=None, n=11, **kw):
    """A última linha do round, nascida com o banner, com o nome de quem matou abaixo do limiar (0,55: nenhuma
    regra de sempre a rotula)."""
    return [_line(tile, t, n=n, kill=kill or {"Atom": 0.55}, **kw) for tile in tiles]


def _round(lines_, result="W", cause="kills", messages=None):
    ev = RoundEvent(t_start=BANNER, t_end=BANNER + 3, round_no=1, result=result, how="", confidence=1.0, cause=cause)
    KF.decide([MatchMap(1, [ev], name="Bank")], lines_, messages=messages)
    return ev


def _decided(lines_, result="W", cause="kills", messages=None):
    return _round(lines_, result, cause, messages).kills


def test_the_last_kill_at_the_banner_counts_by_the_vote_against_the_background():
    """Round ganho por eliminação com 4 kills lidas e a linha do banner com o Atom 0,20 acima do fundo em 3 telas
    (nenhuma regra de sempre a rotula): a 5ª kill é do Atom. Ela conta, mas não é o primeiro duelo."""
    lines_ = _background() + _four_kills() + _banner_line()
    rk = _decided(lines_)
    assert rk.kills == {"Kason": 4, "Atom": 1}
    last = [e for e in rk.events if e.last]
    assert [(e.t, e.who, e.tiles) for e in last] == [(BANNER, "Atom", 3)]
    assert rk.opening == ("Kason", KF.OPK) and not rk.first_event().last
    # só a linha do banner: o round sem outra linha fica sem primeiro duelo
    rk = _decided(_background() + _banner_line())
    assert rk.kills == {"Atom": 1} and rk.opening is None


def test_the_last_kill_needs_a_round_that_still_needs_it():
    """Só no round ganho por eliminação com menos de 5 kills e sem kill contada no banner (``_needs_last_kill``)."""
    base = _background() + _banner_line()
    assert _decided(base + _four_kills(), result="L").kills == {"Kason": 4}
    assert _decided(base + _four_kills(), cause=OBJECTIVE).kills == {"Kason": 4}
    assert _decided(base + _four_kills(n=5)).kills == {"Kason": 5}
    read = [_line(tile, BANNER - 1.5, kill={"Spiritz": 0.90}) for tile in range(3)]     # a última já lida
    assert _decided(base + _four_kills(n=3) + read).kills == {"Kason": 3, "Spiritz": 1}
    # na tela única não há voto com fundo (o OCR lê o nome)
    ev = RoundEvent(t_start=BANNER, t_end=BANNER + 3, round_no=1, result="W", how="", confidence=1.0, cause="kills")
    KF.decide([MatchMap(1, [ev], name="Bank")], base + _four_kills(), single=True)
    assert "Atom" not in ev.kills.kills


def test_the_last_kill_line_must_be_seen_well():
    """A linha do banner: na fileira de baixo, em ULTIMA_TILES telas ou mais, vista ULTIMA_SEEN quadros, a até
    ULTIMA_LINE_S do banner (o TAIL aceitava 2 quadros numa tela só)."""
    base = _background() + _four_kills()
    assert _decided(base + _banner_line(tiles=range(2))).kills == {"Kason": 4}
    assert _decided(base + _banner_line(n=5)).kills == {"Kason": 4}
    assert _decided(base + _banner_line(pos=1)).kills == {"Kason": 4}
    assert _decided(base + _banner_line(t=BANNER - 1.5)).kills == {"Kason": 4}
    assert _decided(base + _banner_line(t=BANNER + 0.5)).kills == {"Kason": 4, "Atom": 1}


def test_the_last_kill_vote_needs_margin_and_two_tiles():
    """O 1º da soma com fundo passa o 2º por mais de ULTIMA_MARGIN e é o maior em ULTIMA_LEAD_TILES telas."""
    base = _background() + _four_kills()
    close = _banner_line(kill={"Atom": 0.55, "GMZ": 0.52})                  # 0,09 na soma
    assert _decided(base + close).kills == {"Kason": 4}
    one = [_line(0, BANNER, kill={"Atom": 0.59}),                         # Atom 0,54 x GMZ 0,34, mas só a tela 0
           _line(1, BANNER, kill={"Atom": 0.50, "GMZ": 0.52}),
           _line(2, BANNER, kill={"Atom": 0.50, "GMZ": 0.52})]
    assert _decided(base + one).kills == {"Kason": 4}
    assert _decided(base + _banner_line(kill={"Atom": 0.53, "GMZ": 0.47})).kills == {"Kason": 4, "Atom": 1}


def test_the_last_kill_guards():
    """Não vale: para quem morreu antes da linha; para quem tem kill a até ULTIMA_OWN_KILL_S dela (a mesma linha
    vista atrasada noutra tela); com a maioria das telas lendo nome nosso como vítima nela; com uma mensagem do
    jogo junto; com linha de evento contado nela (a morte de um dos nossos)."""
    base = _background() + _four_kills(n=3)
    assert _decided(base + _banner_line()).kills == {"Kason": 3, "Atom": 1}
    dead = [_line(tile, 250.0, victim={"Atom": 0.92}) for tile in range(3)]
    assert _decided(base + dead + _banner_line()).kills == {"Kason": 3}
    near = [_line(tile, BANNER - 2.5, kill={"Atom": 0.90}) for tile in range(3)]
    assert _decided(base + near + _banner_line()).kills == {"Kason": 3, "Atom": 1}
    victims = [_line(0, BANNER, kill={"Atom": 0.55}, victim={"GMZ": 0.78}),
               _line(1, BANNER, kill={"Atom": 0.55}, victim={"Hotancold": 0.78}),
               _line(2, BANNER, kill={"Atom": 0.55})]
    assert _decided(base + victims).kills == {"Kason": 3}
    said = _line(4, BANNER + 0.5, kill={"Atom": 0.62})
    lines_ = base + _banner_line() + [said]
    assert _decided(lines_, messages=[len(lines_) - 1]).kills == {"Kason": 3}
    death = _banner_line(tiles=(1, 2, 4)) + [_line(tile, BANNER, victim={"Spiritz": 0.92}) for tile in (0, 3)]
    rk = _decided(base + death)
    assert rk.kills == {"Kason": 3} and "Spiritz" in rk.died


def test_the_last_kill_is_not_counted_twice_with_its_late_copy():
    """A linha do banner (votada, sem rótulo) e a mesma kill achada de novo, já subida, nas telas 3 e 4 (LATE,
    rotulada) 3 a 4 s depois: passa da ULTIMA_OWN_KILL_S, mas com a kill do LATE no round ele já não precisa da
    última kill (``_needs_last_kill``) e ela conta uma vez só. A 0.17.34 em montagem dava Atom 2 (revisão de
    19/12)."""
    for t_line, t_late in ((300.5, 303.6), (300.0, 304.0), (299.5, 303.0)):
        lines_ = _background() + _four_kills(n=3) + _banner_line(t=t_line)
        lines_ += [_line(tile, t_late, pos=1, kill={"Atom": 0.90}) for tile in (3, 4)]
        rk = _decided(lines_)
        assert rk.kills == {"Kason": 3, "Atom": 1}, (t_line, t_late)
        assert not any(e.last for e in rk.events) and [e.late for e in rk.events if e.t > 290] == [True]


def test_the_last_kill_margin_is_decided_on_the_saved_scores():
    """A folga é tirada das notas com 3 casas (as gravadas na leitura, ``Line.to_dict``) e arredondada em 6 casas:
    a análise (notas cheias) e a refação (as gravadas) decidem igual, e a folga de exatamente ULTIMA_MARGIN vale
    (SSG 6/16 pt 2 Bank r6: o GMZ com folga 0,15, a kill certa no recorte, passava só pelo resto do ponto
    flutuante). Idem o aviso, a partir de ULTIMA_HINT_MARGIN."""
    base = _background() + _four_kills()
    exact = _banner_line(kill={"Atom": 0.40})                       # 0,05 acima do fundo em 3 telas: 0,15
    assert _decided(base + exact).kills == {"Kason": 4, "Atom": 1}
    assert _decided(base + _banner_line(kill={"Atom": 0.399})).kills == {"Kason": 4}       # 0,147
    # fundo do Atom 0,33: 0,04 + 0,04 + 0,07 dá 0,14999999999999997 no ponto flutuante, 0,15 arredondado
    low = [_line(tile, 1000.0 + 10.0 * i, kill={"Atom": 0.33}) for tile in range(5) for i in range(40)]
    under = [_line(tile, BANNER, kill={"Atom": x}) for tile, x in enumerate((0.37, 0.37, 0.40))]
    assert _decided(low + _four_kills() + under).kills == {"Kason": 4, "Atom": 1}
    # notas cheias que a leitura grava como 0,400 (0,3996: 0,1488 com as cheias)
    full = base + _banner_line(kill={"Atom": 0.3996})
    saved = [KF.Line.from_dict(ln.to_dict()) for ln in full]
    assert _decided(full).kills == _decided(saved).kills == {"Kason": 4, "Atom": 1}
    # o aviso com folga de exatamente ULTIMA_HINT_MARGIN (0,033 + 0,033 + 0,034)
    hint = [_line(tile, BANNER, kill={"Atom": x}) for tile, x in enumerate((0.383, 0.383, 0.384))]
    ev = _round(base + hint)
    assert ev.kills.kills == {"Kason": 4} and ev.kills.last_hint == ("Atom", BANNER)


def test_at_most_the_kills_that_are_missing():
    """Duas linhas no banner: com 4 kills, só a de mais telas; com 3, as duas."""
    two = _banner_line(t=BANNER - 0.5) + _banner_line(tiles=range(4), t=BANNER + 1.0, kill={"Spiritz": 0.55})
    assert _decided(_background() + _four_kills() + two).kills == {"Kason": 4, "Spiritz": 1}
    assert _decided(_background() + _four_kills(n=3) + two).kills == {"Kason": 3, "Atom": 1, "Spiritz": 1}


# ---------------------------------------------------------------- casos reais

def _case(name):
    with gzip.open(Path(__file__).parent / "data" / "feed_ultima_kill.json.gz", "rt", encoding="utf-8") as fh:
        c = json.load(fh)[name]
    return ([KF.Line.from_dict(d) for d in c["linhas"]], c["mensagens"], {int(k): v for k, v in c["perfis"].items()},
            c["rounds"])


def _real(name):
    lines_, messages, profiles, rounds = _case(name)
    evs = [RoundEvent(t_start=t, t_end=t + 3, round_no=n, result=res, how="", confidence=1.0, cause="kills")
           for n, t, res in rounds]
    KF.decide([MatchMap(1, evs, name="Mapa")], lines_, messages=messages, profiles=profiles)
    return evs[-1].kills


@pytest.mark.parametrize("name, kills, who", [
    # SR 12/16 Border r9 (banner 9240,5): "Atom.100T -> Spiker.SR" nítido nos recortes; a tela 6 dava GMZ 0,742 >
    # Atom 0,687 e a tela 5 Atom 0,811 com folga 0,146, logo abaixo do "nítido"
    ("sr_12_16_border_r9", {"Kason": 2, "Atom": 2, "Hotancold": 1}, "Atom"),
    # Tryout 5/5 Fortress r4 (banner 4622,5; gabarito: Hotancold 1): o nick "Hotancold.M80" de maio
    ("tryout_5_5_fortress_r4", {"GMZ": 1, "Spiritz": 2, "Hotancold": 1}, "Hotancold"),
    # FaZe 5/3 Chalet r4 (banner 4078,5; gabarito: Hotancold 2)
    ("faze_5_3_chalet_r4", {"Hotancold": 2, "Spiritz": 2, "GMZ": 1}, "Hotancold"),
])
def test_the_last_kill_in_real_rounds(name, kills, who):
    """Os rounds ganhos por eliminação de treino em que a última kill não era lida (a 0.17.33 dava uma kill a
    menos) e a ÚLTIMA-F dá a do recorte / do gabarito, sem mexer no primeiro duelo."""
    rk = _real(name)
    assert rk.kills == kills
    assert [e.who for e in rk.events if e.last] == [who]
    assert not rk.first_event().last


def test_the_tail_case_stays_without_the_last_kill():
    """Outlast 6/4 Consulate r12 (banner 8867; a última kill é do Spiritz): o TAIL (18/12, tirado) dava a kill
    ao GMZ por uma tela só, com a linha vista 2 quadros. As linhas do banner aparecem 2 a 4 quadros em 2 ou 3
    telas: nenhuma chega ao voto, e o round fica com a kill que já tinha (sem a do GMZ).

    A CONTA-F (0.17.39) completa a conta deste trecho (sem a segunda leitura dos nomes) com duas linhas bem lidas
    numa tela só, 10 a 20 s antes do banner (8847 e 8857,5); na live de verdade, com a segunda leitura, essas
    duas já contam (Hotancold 8847, Atom 8857) e o round 12 fica igual. Nenhuma kill sai das linhas do banner."""
    rk = _real("outlast_6_4_consulate_r12")
    assert rk.kills["Hotancold"] == 1
    assert [(e.t, e.who) for e in rk.events if e.kind == "kill" and e.t >= 8860] == [(8862.5, "Hotancold")]
    assert [e.t for e in rk.events if e.filled] == [8847.0, 8857.5]
    assert not any(e.last for e in rk.events)


def test_the_warning_names_the_likely_last_kill_below_the_margin():
    """O aviso: no round ganho por eliminação com 4 kills que ficou com 4, a linha do banner com candidata que passa
    nas guardas e folga acima de ULTIMA_HINT_MARGIN (0,10), abaixo da ULTIMA_MARGIN (0,15), põe "provável X às m:ss"
    na dúvida do round (a coluna "Conferir kills"), sem mexer nos kills."""
    base = _background() + _four_kills()
    ev = _round(base + _banner_line(kill={"Atom": 0.39}))           # Atom 0,04 acima do fundo em 3 telas: 0,12
    assert ev.kills.kills == {"Kason": 4} and ev.kills.last_hint == ("Atom", BANNER)
    assert KF.round_doubts(ev) == ["round ganho por eliminação com 4 kills (falta 1; provável Atom às 5:00)"]
    # outra soma a conferir (a do TAB): o nome é da linha do banner com as 4 kills lidas, fica fora
    assert KF.round_doubts(ev, 3) == ["round ganho por eliminação com 3 kills (faltam 2)"]
    ev = _round(base + _banner_line(kill={"Atom": 0.38}))           # 0,09: sem nome
    assert ev.kills.last_hint is None and KF.round_doubts(ev) == ["round ganho por eliminação com 4 kills (falta 1)"]
    dead = [_line(tile, 250.0, victim={"Atom": 0.92}) for tile in range(3)]                   # já morto: sem nome
    assert _round(base + dead + _banner_line(kill={"Atom": 0.39})).kills.last_hint is None
    ev = _round(_background() + _four_kills(n=3) + _banner_line(kill={"Atom": 0.39}))         # 3 kills: sem nome
    assert ev.kills.last_hint is None and KF.round_doubts(ev) == ["round ganho por eliminação com 3 kills (faltam 2)"]
    ev = _round(base + _banner_line(kill={"Atom": 0.39}), cause=OBJECTIVE)                     # fora do portão
    assert ev.kills.last_hint is None and KF.round_doubts(ev) == []
