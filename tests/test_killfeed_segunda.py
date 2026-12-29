"""O kill feed da grade com a segunda leitura dos nomes (``feedalt``) em casos reais: as regras que impedem a segunda
leitura de errar o que a 0.17.34 acertava.

Os casos (``data/feed_segunda_leitura.json.gz``) são as linhas do feed de lives de treino (com as mensagens do jogo, o
perfil de moldes de cada tela e as observações da segunda leitura de cada linha, ``Line.alt``), do banner do round
anterior até 6 s depois do banner do round (ou o mapa até o round, quando o corte menor não dava o mesmo que a live
inteira; no JJ 12/11 e no CAG 12/4, mais as linhas nascidas perto das kills aceitas na live, o fundo de
``_tile_recall``, e no DZ 7/7 as nascidas até 8 s depois delas); o round dá no corte o mesmo que na live inteira, com
a regra e sem ela. Nos casos da DZ 12/10, a
segunda leitura da tela 3 é a que ela teria sem ``feedalt.SWITCH_MIN_FRAC`` (a tela lê pouco e hoje não troca): as
regras de ``killfeed`` valem para qualquer tela que use a segunda leitura."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import pytest

from r6rounds import killfeed as KF
from r6rounds.feedalt import attach
from r6rounds.rounds import MatchMap, RoundEvent


def _case(name):
    with gzip.open(Path(__file__).parent / "data" / "feed_segunda_leitura.json.gz", "rt", encoding="utf-8") as fh:
        c = json.load(fh)[name]
    lines_ = attach([KF.Line.from_dict(d) for d in c["linhas"]], {"linhas": c["alt"]})
    return lines_, c


def _round(name):
    lines_, c = _case(name)
    evs = [RoundEvent(t_start=t, t_end=t + 3, round_no=n, result=res, how="", confidence=1.0, cause=cause)
           for n, t, res, cause in c["rounds"]]
    KF.decide([MatchMap(1, evs, name="Mapa")], lines_, messages=c["mensagens"],
              profiles={int(k): v for k, v in c["perfis"].items()})
    return evs[-1].kills


def _line(lines_, tile, birth, pos=0):
    return next(ln for ln in lines_ if ln.tile == tile and ln.birth == birth and ln.obs and ln.obs[0].pos == pos)


def test_the_second_reading_is_read_without_the_you_of_the_tile_owner():
    """DZ 12/10 Kafe round 12 (gabarito: Spiritz 0 kills) e Fortress round 12 (gabarito: Kason morreu): na tela 3, do
    Spiritz, o molde 'YOU' na escala da segunda leitura casa com qualquer nick curto (0,60 a 0,63 como quem matou,
    contra 0,36 do nome) e a linha virava kill do Spiritz. A segunda leitura é lida sem o 'YOU' (``_alt_view``)."""
    for case, birth, pos in (("dz_12_10_kafe_r12", 9902.5, 1), ("dz_12_10_fortress_r12", 6341.0, 0)):
        lines_, _ = _case(case)
        ln = _line(lines_, 3, birth, pos)
        assert KF._label_one(KF._alt_view(ln), "Spiritz")[1] == "Spiritz"      # com o 'YOU': kill do Spiritz
        assert KF._label_one(KF._alt_view(ln), None)[1] is None
        assert KF.label(ln, "Spiritz")[1] != "Spiritz"
    assert _round("dz_12_10_kafe_r12").kills.get("Spiritz", 0) == 0
    assert "Kason" in _round("dz_12_10_fortress_r12").died


def test_the_line_support_reads_the_tile_with_the_reading_it_uses():
    """JJ 12/11 Labs round 2 (gabarito: Atom 1): na tela 5 a kill do Atom de 3659 é Atom 0,59 x 0,48 na segunda
    leitura e GMZ 0,65 na de sempre; a tela, que com a segunda lê bem as kills do Atom, vetava a kill dele pela
    linha física (``_line_support``) lendo as notas de sempre. Ela usa as da segunda (``_tile_scores``)."""
    lines_, _ = _case("jj_12_11_labs_r2")
    ln = _line(lines_, 5, 3659.0)
    v, vok, k, kok = KF._tile_scores(ln, None)
    assert KF.NAMES[max(range(len(k)), key=k.__getitem__)] == "Atom"
    v, vok, k, kok = KF._line_scores(ln, None)
    assert KF.NAMES[max(range(len(k)), key=k.__getitem__)] == "GMZ"
    assert _round("jj_12_11_labs_r2").kills.get("Atom") == 1


def test_an_old_line_found_again_with_the_other_counted_line_still_alive_is_a_copy():
    """CAG 12/4 Villa round 8 (gabarito: Kason 2): a 2ª kill da dupla do Kason (1821), empurrada uma fileira para
    cima pela morte dele, renascia na tela 7 com a 1ª ainda viva (as duas vivas juntas: "outra linha") e virava uma
    3ª kill. A linha velha achada de novo (nascida acima da fileira de baixo) continua a contada que já sumiu."""
    rk = _round("cag_12_4_villa_r8")
    assert rk.kills.get("Kason") == 2


def test_a_copy_inside_the_group_of_a_new_kill_does_not_count_as_another_line():
    """Packer 5/24 Bank round 6 (gabarito: Atom 4): a kill do Atom de 1441,5 renascia subida junto com a de 1444, e
    as telas 3 e 4 davam 2 linhas na kill nova (2 kills). A cópia sai do grupo; e, das duas linhas contadas que somem
    no mesmo quadro, a que continua é a mais nova (a de baixo, empurrada para cima)."""
    rk = _round("packer_5_24_bank_r6")
    assert rk.kills.get("Atom") == 4
    assert [e.count for e in rk.events if e.kind == "kill" and e.who == "Atom" and e.t == 1444.0] == [1]


def test_a_weak_second_reading_loses_to_the_other_tiles_but_a_sure_one_stays():
    """SSG 5/26 Kafe round 10 (gabarito: Atom OPD): a segunda leitura da tela 6 lia "Gilty.SSG -> Atom.100T" como
    kill do GMZ (0,69, folga 0,05), contra a morte do Atom nas telas 7 e 9; o primeiro duelo virava "Gomez OPK".
    O rótulo só da segunda leitura, sem ser leitura segura, perde para 2 telas com outro rótulo na linha física
    (``_alt_outvoted``). Tryout 5/5 Consulate round 3 (gabarito: Kason morreu): a tela 2 lê "Kason.SSG" morto com
    0,86 e folga 0,17, e as telas de sempre leem "Atom" morto (o mesmo erro nas duas): a leitura segura fica."""
    assert _round("ssg_5_26_kafe_r10").opening == ("Atom", "OPD")
    assert "Kason" in _round("tryout_5_5_consulate_r3").died


def test_a_copy_that_would_leave_the_new_kill_on_one_tile_counts_only_when_the_round_needs_it():
    """A cópia tirada do grupo de uma kill nova (o caso do Packer 5/24 acima), nas lives que não usam a segunda leitura,
    nos rounds ganhos por eliminação: DZ 6/8 Labs round 1 (Spiritz 2: na tela 3 as duas linhas do Spiritz ficam vivas
    juntas) e DZ 7/7 Consulate round 5 (Kason 3). No Labs, sem a cópia (tela 0) a kill nova ficava só na tela 3 e caía:
    o grupo inteiro vale como cópia, que volta no round que precisa dela (``_reborn_needed``), e a conta fecha (5).
    No Consulate, a cópia tirada do grupo deixava de ser linha de kill aceita do nome e baixava o acerto da tela em
    ``_tile_recall``: a kill do Kason lida numa tela só perdia o apoio da linha física."""
    rk = _round("dz_6_8_labs_r1")
    assert rk.kills.get("Spiritz") == 2 and sum(rk.kills.values()) == 5
    rk = _round("dz_7_7_consulate_r5")
    assert rk.kills.get("Kason") == 3 and sum(rk.kills.values()) == 5


# --- casos sintéticos: as cópias dentro do grupo, o rótulo fraco da segunda leitura e a análise igual à refação ----

N = KF.NAMES


def _kobs(t, pos, who, score, kind="kill", low=0.30):
    """Uma observação com ``who`` lido com ``score`` como quem matou (``kind="kill"``) ou como vítima; o resto em ``low``."""
    names = []
    for w in N:
        v = score if (w == who and kind == "morte") else low
        k = score if (w == who and kind == "kill") else low
        names.append((v, w == who and kind == "morte", k, w == who and kind == "kill"))
    return KF.Obs(t, pos, names, (0.1, False, 0.1, False))


def _kline(tile, birth, seen, pos, score, who="Atom", kind="kill"):
    """Uma linha vista ``seen`` vezes (a cada 0,5 s), parada na fileira ``pos``."""
    return KF.Line(tile, birth, seen, [_kobs(birth + 0.5 * i, pos, who, score, kind) for i in range(min(seen, 6))])


def _kills(evs, who="Atom"):
    return [(e.t, e.count, e.reborn) for e in evs if e.kind == "kill" and e.who == who and not e.order_only]


def _lost_round(lines_):
    """As kills de um round perdido (o 2º do mapa: do banner de 10 s ao de 200 s) com as linhas ``lines_``."""
    evs = [RoundEvent(t_start=10.0, t_end=13.0, round_no=1, result="W", how="", confidence=1.0),
           RoundEvent(t_start=200.0, t_end=203.0, round_no=2, result="L", how="", confidence=1.0)]
    KF.decide([MatchMap(1, evs, name="Mapa")], lines_)
    return evs[-1].kills


def _counted():
    """A kill do Atom de 100 s, contada nas telas 0 e 1 (vista até 103,5 s)."""
    return [_kline(0, 100.0, 8, 0, 0.80), _kline(1, 100.0, 8, 0, 0.80)]


def test_a_sharp_new_kill_left_on_one_tile_by_the_copy_still_counts():
    """A cópia dentro do grupo (a linha velha achada de novo, subida, na tela 0) não leva junto a kill nova nítida que
    sobra numa tela só (tela 1, 0,90 com 0,60 de folga, acima de SINGLE_KILLER): sozinha ela já contava. Antes, o grupo
    inteiro virava cópia e a kill nova sumia no round perdido. Sem nitidez (0,70), o grupo continua valendo como cópia
    (``FeedEvent.reborn``), que só volta no round ganho que precisa dela."""
    copy = _kline(0, 104.0, 4, 1, 0.80)                     # continua a de 100 s da tela 0, uma fileira acima
    sharp = _counted() + [copy, _kline(1, 104.0, 10, 0, 0.90)]
    assert _kills(KF.events(sharp, owners={}, grid=True)) == [(100.0, 1, False), (104.0, 1, False)]
    assert _lost_round(sharp).kills.get("Atom") == 2
    weak = _counted() + [copy, _kline(1, 104.0, 10, 0, 0.70)]
    assert _kills(KF.events(weak, owners={}, grid=True)) == [(100.0, 1, False), (104.0, 1, True)]
    assert _lost_round(weak).kills.get("Atom") == 1


def test_a_line_born_on_the_bottom_row_is_not_a_copy():
    """Só a linha nascida acima da fileira de baixo é cópia dentro do grupo: linha nova sempre entra embaixo. A da
    tela 0 nasce embaixo meio segundo depois de a de 100 s sumir (``_continues`` diz que ela continua aquela), e com a
    tela 1 a kill nova vale em 2 telas: conta, sem virar cópia."""
    lines_ = _counted() + [_kline(0, 104.0, 4, 0, 0.70), _kline(1, 104.0, 10, 0, 0.70)]
    assert KF._continues(lines_[2], lines_[:2], [])
    assert _kills(KF.events(lines_, owners={}, grid=True)) == [(100.0, 1, False), (104.0, 1, False)]


def _copy_of_copy(extra=()):
    """A kill do Atom de 100 s nas telas 0, 1 e 2; a de 104 s nas telas 1 e 2, com a linha de 100 s achada de novo na tela
    0 (fileira 1) dentro do grupo; e, às 106 s, a mesma linha achada mais uma vez na tela 0 (fileira 2)."""
    return [_kline(t, 100.0, 8, 0, 0.80) for t in (0, 1, 2)] + [
        _kline(0, 104.0, 4, 1, 0.80), _kline(1, 104.0, 10, 0, 0.80), _kline(2, 104.0, 10, 0, 0.80),
        _kline(0, 106.0, 3, 2, 0.90), *extra]


def test_the_copy_taken_out_of_the_group_is_still_a_counted_line():
    """A cópia tirada do grupo de uma kill nova continua contada (``counted``): a linha que a continua depois (achada
    de novo mais uma vez, mais acima) também é cópia, mesmo nítida, e não vira uma 3ª kill."""
    assert _kills(KF.events(_copy_of_copy(), owners={}, grid=True)) == [
        (100.0, 1, False), (104.0, 1, False), (106.0, 1, True)]


def test_the_copy_taken_out_of_the_group_still_orders_the_lines_above_it():
    """A cópia tirada do grupo continua linha aceita da tela (``accepted``): a morte lida só nessa tela, sem nitidez,
    que entra junto acima dela vale para ordenar o primeiro duelo (``_order_only``)."""
    death = _kline(0, 104.0, 6, 2, 0.78, who="Spiritz", kind="morte")
    evs = KF.events(_copy_of_copy([death]), owners={}, grid=True)
    assert [(e.t, e.kind, e.who) for e in evs if e.order_only] == [(104.0, "morte", "Spiritz")]


# --- o rótulo só da segunda leitura, sem ser leitura segura, perde para as outras telas (``_alt_outvoted``) ---

def _outvote(alt_q, others, same=0):
    """O rótulo da linha 0 (tela 0) depois de ``_alt_outvoted``: ela só tem o rótulo da segunda leitura ("Kason
    morreu", nota e folga ``alt_q``; a de sempre não lê nada); ``others`` telas dizem "Atom morreu" e ``same`` telas
    dizem o mesmo que ela, na mesma linha física."""
    base = [_kobs(10.0 + 0.5 * i, 0, "Atom", 0.30, "morte") for i in range(6)]
    lines_ = [KF.Line(0, 10.0, 6, base, alt=base[:2])]
    labs = {0: ("Kason", None, alt_q, (0.3, 0.0))}
    for k in range(others + same):
        lines_.append(KF.Line(1 + k, 10.1, 6, base))
        labs[1 + k] = ("Atom" if k < others else "Kason", None, (0.85, 0.20), (0.3, 0.0))
    KF._alt_outvoted(lines_, labs, {})
    return labs[0][0]


def test_a_weak_second_reading_needs_two_tiles_more_than_hers_against_it():
    weak = (0.79, 0.06)                          # não é leitura segura (folga < feedalt.SURE_MARGIN)
    assert _outvote(weak, 2) is None             # 2 telas contra: fica a leitura de sempre (nada)
    assert _outvote(weak, 1) == "Kason"          # 1 tela contra 1 (a dela): fica
    assert _outvote(weak, 2, same=2) == "Kason"  # empate em telas: fica
    assert _outvote(weak, 3, same=2) is None


def test_a_sure_second_reading_is_not_outvoted_and_its_margin_is_read_in_decimal():
    from r6rounds.feedalt import SURE_MARGIN

    assert _outvote((0.79, SURE_MARGIN + 0.02), 3) == "Kason"
    assert _outvote((0.85, 0.06), 2) is None     # nota de segura, sem a folga: não é segura
    # folga de 0,08 exata em decimal (0,75 - 0,67 = 0,07999999999999996 no ponto flutuante): é segura
    assert 0.75 - 0.67 < SURE_MARGIN
    assert _outvote((0.75, 0.75 - 0.67), 2) == "Kason"


# --- a análise decide com as linhas que grava (as mesmas da refação) ---------------------------------------------

def _analysis(monkeypatch, native, alt=None, single=False, labeled=None, colors=None):
    """Roda ``analyze.read_kills`` com a passada do vídeo trocada por ``native`` (as linhas como o vídeo as dá, com
    as notas cheias) e devolve (os mapas da análise, as leituras que ela grava, as linhas que chegaram à decisão). ``alt``: a segunda
    leitura, ou a função que a dá (com a rede ou não); ``colors``: a da regra das cores."""
    from types import SimpleNamespace

    from r6rounds import analyze, feedalt, feedcor, feedmsg
    from r6rounds.video import VideoSource

    seen = {}

    class Search:
        def __init__(self, path, **kwargs):
            self.seconds, self.frame_w = 0.0, 1920
            self.cards, self.replay, self.grid_replay = kwargs.get("cards"), kwargs.get("replay"), kwargs.get("grid_replay")
            self.tab = SimpleNamespace(frames=0)
            self.lines = native

        def run(self, todo):
            return native

    telas = [{"tela": t, "perfil": 1, "quadros": 10, "retangulo": [0, 0, 640, 360]} for t in sorted({ln.tile for ln in native})]
    monkeypatch.setattr(analyze, "probe", lambda path: (1920, 1080, 30.0))
    monkeypatch.setattr(KF, "KillFeedSearch", Search)
    monkeypatch.setattr(KF, "to_readings", lambda search: {"telas": telas, "linhas": [ln.to_dict() for ln in search.lines],
                                                           "objetivo": [], "desarme": [], "dono": [], "plant_aviso": []})
    monkeypatch.setattr(KF, "single_screen", lambda t, w: single)
    monkeypatch.setattr(KF, "line_crops", lambda search: {"recortes": []})
    monkeypatch.setattr(feedmsg, "message_lines", lambda crops, which=None: None)
    monkeypatch.setattr(feedalt, "second_reading",
                        lambda kills, crops, labels=None, net=False: (labeled or None) if labels is not None
                        else alt(net) if callable(alt) else alt)
    if colors is not None:
        monkeypatch.setattr(feedcor, "color_vetoes", lambda kills, crops: colors)
    if single:
        from r6rounds import feedocr, replaycard, tabkd

        for name in ("entries", "feed_lines", "their_teamkills"):
            monkeypatch.setattr(feedocr, name, lambda lines_, *a, _n=name: seen.setdefault(_n, lines_) and [])
        monkeypatch.setattr(feedocr, "read", lambda reader, crops: [])
        monkeypatch.setattr(feedocr, "keep_read", lambda crops, texts: crops)
        monkeypatch.setattr(feedocr, "read_neighbors", lambda reader, crops: [])
        monkeypatch.setattr(tabkd, "apply", lambda *a: None)
        monkeypatch.setattr(replaycard, "apply", lambda *a: None)
    evs = [RoundEvent(t_start=10.0, t_end=13.0, round_no=1, result="W", how="", confidence=1.0),
           RoundEvent(t_start=200.0, t_end=203.0, round_no=2, result="L", how="", confidence=1.0)]
    maps = [MatchMap(1, evs, name="Mapa")]
    stats = analyze.ScanStats(readings={})
    analyze.read_kills(VideoSource(path=Path("x.mp4"), title="x"), analyze.Options(), maps, stats,
                       log=lambda *_: None, reader=object())
    return maps, stats.readings["kills"], seen


def test_the_analysis_decides_like_the_replay_of_what_it_saves(monkeypatch):
    """A análise de um vídeo novo decide com as linhas como o leituras.json.gz as guarda (notas com 3 casas), as
    mesmas da refação (``readings.replay``) e da conferência. Aqui a morte da linha das telas 0 e 1 é GMZ 0,8004 na
    leitura de sempre e Spiritz 0,800 na segunda: com as notas cheias a de sempre passava 0,0504 da nota mínima da
    vítima e ganhava; gravada (0,800) empata, e no empate vale a segunda. A análise entregava "GMZ morreu" e a
    refação das leituras dela, "Spiritz morreu" (o Shopify 6/4 Bank round 1 dependia disso: folga de quem matou
    0,02975 gravada contra KILLER_MARGIN 0,03)."""
    from r6rounds import feedalt

    def obs(t, scores):
        return KF.Obs(t, 0, [(scores.get(w, 0.30), w in scores, 0.30, False) for w in N], (0.1, False, 0.1, False))

    native = [KF.Line(t, 104.0, 6, [obs(104.0 + 0.5 * i, {"GMZ": 0.8004}) for i in range(6)]) for t in (0, 1)]
    second = [feedalt._flat(obs(0, {"Spiritz": 0.800, "Atom": 0.70}).names, (0.1, False, 0.1, False), 104.5 + k, 0)
              for k in (0, 1)]
    alt = {"telas": {str(t): {"perfil": 1, "escala": 1.0, "seguras": [0, 20], "usa": True, "sem_tag": []} for t in (0, 1)},
           "linhas": {"0": second, "1": second}}
    maps, saved, _ = _analysis(monkeypatch, native, alt)
    evs = [RoundEvent(t_start=10.0, t_end=13.0, round_no=1, result="W", how="", confidence=1.0),
           RoundEvent(t_start=200.0, t_end=203.0, round_no=2, result="L", how="", confidence=1.0)]
    KF.decide([MatchMap(1, evs, name="Mapa")], feedalt.attach(KF.from_readings(saved), saved[feedalt.KEY]),
              saved["objetivo"], saved["desarme"], saved["dono"], prompts=saved["plant_aviso"],
              profiles=KF.tile_profiles(saved["telas"]))
    assert list(maps[0].rounds[-1].kills.died) == list(evs[-1].kills.died) == ["Spiritz"]
    # (com as linhas do vídeo, a leitura de sempre ganharia)
    feedalt.attach(native, alt)
    assert KF.label(native[0])[0] == "GMZ"


def test_the_labeled_reading_completes_the_analysis_as_in_the_replay(monkeypatch):
    """A leitura com os nicks aprendidos (``feedalt.labeled_reading``) vai para o leituras.json.gz, e o que ela decide
    completa a decisão da análise igual na refação (``readings.replay``): aqui ela lê a vítima da linha do round 2
    como Kason, e a morte do Kason entra junto com a do Spiritz (a da leitura de sempre, que fica)."""
    import copy

    from r6rounds import feedalt

    def obs(t, scores):
        return KF.Obs(t, 0, [(scores.get(w, 0.30), w in scores, 0.30, False) for w in N], (0.1, False, 0.1, False))

    native = [KF.Line(t, 104.0, 6, [obs(104.0 + 0.5 * i, {"Spiritz": 0.90}) for i in range(6)]) for t in (0, 1)]
    other = [feedalt._flat(obs(0, {"Kason": 0.90}).names, (0.1, False, 0.1, False), 104.5 + k, 0) for k in (0, 1)]
    tiles = {str(t): {"perfil": 1, "escala": 1.0, "seguras": [0, 20], "usa": True, "sem_tag": []} for t in (0, 1)}
    labeled = {"telas": tiles, "linhas": {"0": other, "1": other}}
    maps, saved, _ = _analysis(monkeypatch, native, {"telas": tiles, "linhas": {}}, labeled=labeled)
    assert saved[feedalt.LBL_KEY] == labeled
    assert maps[0].rounds[-1].kills.died == {"Spiritz", "Kason"}
    assert maps[0].rounds[-1].kills.opening == ("Spiritz", "OPD")

    def rounds():
        return [MatchMap(1, [RoundEvent(t_start=10.0, t_end=13.0, round_no=1, result="W", how="", confidence=1.0),
                             RoundEvent(t_start=200.0, t_end=203.0, round_no=2, result="L", how="", confidence=1.0)],
                         name="Mapa")]

    args = dict(objective=saved["objetivo"], devices=saved["desarme"], slots=saved["dono"], prompts=saved["plant_aviso"],
                profiles=KF.tile_profiles(saved["telas"]))
    first = rounds()
    KF.decide(first, feedalt.attach(KF.from_readings(saved), saved[feedalt.LBL_KEY]), **args)
    again = rounds()
    KF.decide(again, feedalt.attach(KF.from_readings(saved), saved[feedalt.KEY]), labeled=feedalt.extra_events(first, saved[feedalt.LBL_KEY]),
              **args)
    assert again[0].rounds[-1].kills.died == maps[0].rounds[-1].kills.died
    assert copy.copy(again[0].rounds[-1].kills.events) == maps[0].rounds[-1].kills.events


def test_the_reading_of_the_network_goes_through_the_color_rule_as_in_the_replay(monkeypatch):
    """A regra das cores (``feedcor``) vale para a leitura que decide. A análise a passava nas linhas com a leitura de moldes e punha
    a da rede por cima, sem passar de novo: aqui a rede dá "Kason morreu", a cor diz que quem morreu é adversário, e a análise contava a
    morte que a refação das leituras dela não contava."""
    from r6rounds import feedalt, feedcor

    def obs(t, scores):
        return KF.Obs(t, 0, [(scores.get(w, 0.30), w in scores, 0.30, False) for w in N], (0.1, False, 0.1, False))

    native = [KF.Line(t, 104.0, 6, [obs(104.0 + 0.5 * i, {}) for i in range(6)]) for t in (0, 1)]
    tiles = {str(t): {"perfil": 1, "escala": 1.0, "seguras": [0, 20], "usa": True, "sem_tag": []} for t in (0, 1)}
    read = [feedalt._flat(obs(0, {"Kason": 0.90}).names, (0.1, False, 0.1, False), 104.5 + k, 0) for k in (0, 1)]
    molds = {"telas": tiles, "linhas": {}}
    net = {"telas": tiles, "linhas": {"0": read, "1": read}, "linhas_rede": [0, 1], "rede": feedalt.NET_TAG}
    for vetoes, dead in ({}, {"Kason"}), ({"0": [["Kason", "v"]], "1": [["Kason", "v"]]}, set()):
        maps, saved, _ = _analysis(monkeypatch, native, lambda net_too: net if net_too else molds,
                                   colors={"telas": {}, "linhas": vetoes})
        assert saved[feedalt.KEY] == net
        evs = [RoundEvent(t_start=10.0, t_end=13.0, round_no=1, result="W", how="", confidence=1.0),
               RoundEvent(t_start=200.0, t_end=203.0, round_no=2, result="L", how="", confidence=1.0)]
        again = feedcor.attach(feedalt.attach(KF.from_readings(saved), saved[feedalt.KEY]), saved[feedcor.KEY])
        KF.decide([MatchMap(1, evs, name="Mapa")], again, saved["objetivo"], saved["desarme"], saved["dono"],
                  prompts=saved["plant_aviso"], profiles=KF.tile_profiles(saved["telas"]))
        assert set(maps[0].rounds[-1].kills.died) == set(evs[-1].kills.died) == dead


def test_the_single_screen_analysis_reads_the_lines_it_saves(monkeypatch):
    """Na live de uma tela só, as linhas que vão para o OCR do feed (``feedocr.entries``, ``feed_lines`` e
    ``their_teamkills``) também são as gravadas, como na refação."""
    native = [_kline(0, 104.004, 6, 0, 0.8004)]
    _, saved, seen = _analysis(monkeypatch, native, single=True)
    assert set(seen) == {"entries", "feed_lines", "their_teamkills"}
    for lines_ in seen.values():
        assert [ln.to_dict() for ln in lines_] == saved["linhas"]
        assert lines_[0].birth == 104.0 and lines_[0].obs[0].names[0][2] == 0.8
