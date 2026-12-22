"""TAB (o placar aberto pelo jogador) na live de uma tela só: eliminações e mortes de cada um
lidas pelos números, os kills e mortes de cada round pela diferença entre o retrato do fim dele e o
do round anterior, e o conserto dos kills do round em que a conta do kill feed não fecha
(``killfeed.round_doubts``). Na dúvida vale o kill feed: o TAB dá a kill a quem derrubou, o feed a
quem finalizou."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from r6rounds import killfeed as KF
from r6rounds import readings, report, tabkd
from r6rounds.banner import Reading
from r6rounds.rounds import Detection, MatchMap, RoundEvent

DATA = Path(__file__).parent / "data"
ORIGIN = (280, 290)         # onde o recorte (x 280-1470, y 290-810) estava na tela 1920x1080


def _frame(name: str, dx: int = 0, dy: int = 0) -> np.ndarray:
    """A tela 1080p com o recorte de uma live no lugar dele (o resto preto), ou ``dx``/``dy`` px
    ao lado."""
    crop = cv2.imread(str(DATA / name))
    frame = np.zeros((1080, 1920, 3), np.uint8)
    x, y = ORIGIN[0] + dx, ORIGIN[1] + dy
    frame[y:y + crop.shape[0], x:x + crop.shape[1]] = crop
    return frame


@pytest.fixture(scope="module")
def reader():
    from r6rounds.banner import BannerReader

    return BannerReader()


# Os números de cada TAB, como estão na tela (as 5 linhas de cima são o nosso time, em ordem de
# pontos; as de baixo, os adversários)
REAL = {
    "tab_tela_unica_cag_12_4_villa_depois_do_round1.jpg": (
        {"GMZ": (2, 0), "Kason": (1, 1), "Spiritz": (1, 0), "Hotancold": (1, 1), "Atom": (0, 0)},
        ((1, 1), (0, 1), (1, 1), (0, 1), (0, 1))),
    "tab_tela_unica_cag_12_4_villa_depois_do_round11.jpg": (
        {"Atom": (15, 8), "Kason": (13, 8), "Spiritz": (13, 5), "GMZ": (7, 5), "Hotancold": (7, 6)},
        ((9, 11), (9, 10), (6, 11), (4, 12), (4, 11))),
    "tab_tela_unica_dz_12_10_fortress_depois_do_round1.jpg": (
        {"GMZ": (3, 0), "Atom": (1, 1), "Spiritz": (1, 1), "Hotancold": (0, 1), "Kason": (0, 1)},
        ((2, 1), (1, 1), (1, 1), (0, 1), (0, 1))),
    "tab_tela_unica_dz_12_10_fortress_depois_do_round4.jpg": (
        {"GMZ": (8, 2), "Hotancold": (3, 3), "Kason": (3, 3), "Atom": (2, 4), "Spiritz": (1, 3)},
        ((5, 3), (6, 4), (2, 3), (1, 4), (1, 3))),
}

# Quadros da mesma live sem o TAB (jogo, câmera de quem morreu, fim de round)
WITHOUT = ["sem_tab_tela_unica_cag_12_4_villa_30s.jpg", "sem_tab_tela_unica_cag_12_4_villa_58s.jpg",
           "sem_tab_tela_unica_dz_12_10_fortress_181s.jpg", "sem_tab_tela_unica_dz_12_10_fortress_600s.jpg"]


def test_real_tab_screens_are_read_number_by_number(reader):
    """Os 20 números (eliminações e mortes das 10 linhas) e os 5 nicks do nosso time de quatro
    TABs de duas lives de uma tela só (CAG 12/4 Villa e DZ 12/10 Fortress)."""
    for name, (ours, theirs) in REAL.items():
        watcher = tabkd.TabWatcher(reader)
        rec = watcher.look(10.0, _frame(name))
        assert rec is not None and rec["ok"], name
        (shot,) = tabkd.shots({"leituras": [rec]})
        assert shot.ours == ours and shot.theirs == theirs, name
        assert watcher.accepted == 1 and watcher.frames == 1 and not watcher.errors
        # os nicks lidos: um jogador por linha, o nick do jogo
        assert sorted(tabkd.players([r[0] for r in rec["linhas"][:tabkd.ROWS]])) == sorted(KF.NAMES)


def test_a_tab_in_another_place_is_found_by_its_labels(reader):
    """TAB fora do lugar de sempre (HUD de outro tamanho): a leitura do lugar de sempre sai
    recusada (30 px acima) ou aceita mas sem dar para usar (60 px à esquerda: os números da coluna
    ao lado com nota boa; 30 px: os nicks cortados). No quadro em que a varredura leu um placar, o
    OCR acha os rótulos YOUR TEAM / ENEMY TEAM e o TAB passa a ser lido no lugar novo."""
    name = "tab_tela_unica_dz_12_10_fortress_depois_do_round4.jpg"
    ours, theirs = REAL[name]
    for dx, dy in ((0, -30), (-60, 0), (-30, 0), (-150, 0)):
        frame = _frame(name, dx, dy)
        before = tabkd.TabWatcher(reader).look(10.0, frame)     # sem placar lido por perto
        assert before is None or not tabkd.usable(before), (dx, dy)
        watcher = tabkd.TabWatcher(reader, hints=[10.0])
        rec = watcher.look(10.0, frame)
        (shot,) = tabkd.shots({"leituras": [rec]})
        assert shot.ours == ours and shot.theirs == theirs, (dx, dy)
        assert watcher.anchor != tabkd.ANCHOR and watcher.learn_left == tabkd.LEARN_TRIES - 1
        # o lugar novo fica: o quadro seguinte (sem placar lido por perto) sai certo
        (later,) = tabkd.shots({"leituras": [watcher.look(200.0, frame)]})
        assert later.key() == shot.key() and watcher.learn_left == tabkd.LEARN_TRIES - 1
    # no lugar de sempre, nenhuma tentativa gasta
    watcher = tabkd.TabWatcher(reader, hints=[10.0])
    assert tabkd.usable(watcher.look(10.0, _frame(name)))
    assert watcher.anchor == tabkd.ANCHOR and watcher.learn_left == tabkd.LEARN_TRIES


def test_screens_without_the_tab_give_nothing(reader):
    watcher = tabkd.TabWatcher(reader)
    for name in WITHOUT:
        assert watcher.look(10.0, _frame(name)) is None, name
    assert watcher.records == [] and watcher.accepted == 0 and watcher.frames == len(WITHOUT)
    # tela da grade (pequena demais para os números): nem olha
    assert watcher.look(10.0, np.zeros((352, 626, 3), np.uint8)) is None and watcher.frames == len(WITHOUT)
    # um erro na leitura do TAB não derruba nada: conta, guarda o motivo e segue
    broken = tabkd.TabWatcher(reader)
    broken._read = lambda *a: 1 / 0
    assert broken.look(10.0, _frame(WITHOUT[0])) is None
    assert broken.errors == 1 and "ZeroDivisionError" in broken.error
    assert broken.to_dict()["erros"] == 1


def test_the_same_opening_reads_the_nicks_once_and_keeps_one_strip(reader):
    """Mesma abertura do TAB com os mesmos números: os nicks não são lidos de novo, e só a
    primeira faixa vai para o tab_faixas.npz."""
    frame = _frame("tab_tela_unica_dz_12_10_fortress_depois_do_round1.jpg")
    watcher = tabkd.TabWatcher(reader)
    calls = []
    nicks = watcher._nicks
    watcher._nicks = lambda *a: calls.append(1) or nicks(*a)
    for t in (100.0, 100.5, 101.0):
        assert watcher.look(t, frame)["ok"]
    assert len(calls) == 1 and len(watcher.strips) == 1
    assert [r["linhas"] for r in watcher.records][1:] == [watcher.records[0]["linhas"]] * 2
    # outra abertura (mais de OPENING_GAP_S depois): outra faixa
    watcher.look(110.0, frame)
    assert len(watcher.strips) == 2


def test_the_strips_are_saved_and_read_again_without_the_video(reader, tmp_path):
    watcher = tabkd.TabWatcher(reader)
    rec = watcher.look(10.0, _frame("tab_tela_unica_cag_12_4_villa_depois_do_round11.jpg"))
    strips = watcher.strip_arrays()
    assert strips["faixas"].ndim == 3 and list(strips["leitura"]) == [0]
    readings.save(tmp_path, {"formato": 1, readings.TAB_STRIPS_KEY: strips})
    again = readings.load_tab_strips(tmp_path)
    assert again is not None and np.array_equal(again["faixas"], strips["faixas"])
    rows = tabkd.reread(again["faixas"][0], again["origem"][0], rec["geo"])
    assert [(r[0], r[3]) for r in rows] == [(r[2], r[5]) for r in rec["linhas"]]
    # análise nova sem TAB: o arquivo velho não fica
    readings.save(tmp_path, {"formato": 1})
    assert readings.load_tab_strips(tmp_path) is None


# --- Do TAB ao round ----------------------------------------------------------------------------

def _rec(t: float, ours: dict, theirs: list, nicks: dict | None = None, ok: bool = True) -> dict:
    """Uma leitura aceita do TAB: ``ours`` {jogador: (eliminações, mortes)} acumulado no mapa."""
    nicks = nicks or {}
    rows = [[nicks.get(w, f"{w}.100T"), 0.95, k, 0.95, [], d, 0.95, []] for w, (k, d) in ours.items()]
    rows += [[f"Inimigo{i}.ABC", 0.95, k, 0.95, [], d, 0.95, []] for i, (k, d) in enumerate(theirs)]
    return {"t": t, "tela": 0, "ok": ok, "forca": [0.9, 0.9, 0.9], "geo": [], "linhas": rows}


def _ours(**kd) -> dict:
    return {w: kd.get(w, (0, 0)) for w in KF.NAMES}


def _round(n: int, t: float, result: str = "W", reason: str = "") -> RoundEvent:
    reading = Reading(n, result, 0.9, f"{'WON' if result == 'W' else 'LOST'} ROUND {n}", "", reason, None, "")
    return RoundEvent(t_start=t, t_end=t + 3, round_no=n, result=result, how="", confidence=1.0,
                      readings=[Detection(t, reading)])


ELIMINATED = "ENEMIES ELIMINATED"


def _theirs(deaths: int, kills: int = 0) -> list:
    """Os 5 adversários com ``deaths`` mortes e ``kills`` eliminações no total."""
    return [(kills // 5 + (i < kills % 5), deaths // 5 + (i < deaths % 5)) for i in range(5)]


def test_round_with_six_kills_in_the_feed_takes_the_kills_of_the_tab():
    """CAG 12/4 Villa round 1: o feed leu 6 kills (impossível); o TAB depois do banner mostra 5,
    uma a menos para o Spiritz. Os kills do round passam a ser os do TAB, e o texto do round diz
    o que o feed tinha lido."""
    ev = _round(1, 57.0, "W", ELIMINATED)
    ev.kills = KF.RoundKills({"GMZ": 2, "Hotancold": 1, "Spiritz": 2, "Kason": 1}, {"Hotancold", "Kason"})
    match = MatchMap(1, [ev])
    tab = {"leituras": [_rec(59.0, _ours(GMZ=(2, 0), Kason=(1, 1), Spiritz=(1, 0), Hotancold=(1, 1)),
                             _theirs(5, 2))]}
    assert KF.round_doubts(ev)
    tabkd.apply([match], tab)
    rk = ev.kills
    assert rk.kills == {"GMZ": 2, "Hotancold": 1, "Spiritz": 1, "Kason": 1}
    assert rk.feed_kills == {"GMZ": 2, "Hotancold": 1, "Spiritz": 2, "Kason": 1}
    assert KF.round_doubts(ev) == []
    assert "pelo TAB: Spiritz 1 (o feed leu 2)" in rk.text()
    assert tabkd.note(ev) == "kills pelo TAB: Spiritz 1 (o feed leu 2)"
    assert tabkd.summary([match], tab).endswith("conferiu 1 rounds, consertou 1")
    lines = tabkd.map_lines(match)
    assert lines[1] == "  round 1: a conta do feed não fechava: kills pelo TAB: Spiritz 1 (o feed leu 2)"


def test_round_won_by_elimination_with_a_kill_missing_gets_it_from_the_tab():
    """Round ganho por eliminação com 4 kills no feed: o TAB mostra a quinta; só completa, não
    tira de ninguém. A morte que só o TAB mostra não entra (as mortes ficam as do feed), só
    aparece na conferência. O round 1 (ganho sem saber como) tem 4 kills no feed e 5 no TAB: a
    conta do feed fecha, fica o feed, e o resultado.txt mostra a diferença."""
    first = _round(1, 300.0, "W")
    first.kills = KF.RoundKills({"Atom": 2, "GMZ": 1, "Kason": 1}, set())
    second = _round(2, 600.0, "W", ELIMINATED)
    second.kills = KF.RoundKills({"Atom": 3, "Spiritz": 1}, {"Kason"})
    match = MatchMap(1, [first, second])
    after1 = _ours(Atom=(2, 0), GMZ=(1, 0), Kason=(1, 0), Spiritz=(1, 0))
    after2 = _ours(Atom=(5, 0), GMZ=(1, 0), Kason=(1, 1), Spiritz=(3, 0), Hotancold=(0, 1))
    tab = {"leituras": [_rec(302.0, after1, _theirs(5)), _rec(450.0, after1, _theirs(5)),   # no meio do round 2
                        _rec(602.0, after2, _theirs(10, 2))]}
    tabkd.apply([match], tab)
    assert first.kills.feed_kills is None and first.kills.tab["kills"]["Spiritz"] == 1
    assert first.kills.kills == {"Atom": 2, "GMZ": 1, "Kason": 1}                        # o feed fica
    assert tabkd.note(first) == ""
    rk = second.kills
    assert rk.kills == {"Atom": 3, "Spiritz": 2} and rk.feed_kills == {"Atom": 3, "Spiritz": 1}
    assert rk.died == {"Kason"} and rk.tab["died"] == ["Hotancold", "Kason"]
    assert tabkd.fix_text(rk) == "Spiritz 2 (o feed leu 1)"
    assert tabkd.map_lines(match)[1:] == [
        "  round 1: TAB diferente: Spiritz 1 kill (feed 0)",
        "  round 2: a conta do feed não fechava: kills pelo TAB: Spiritz 2 (o feed leu 1)"]
    assert tabkd.map_lines(match)[0].startswith("Conferência pelo TAB (placar aberto pelo jogador) em 2 de 2 rounds.")


def test_the_tab_completes_the_missing_kill():
    ev = _round(1, 300.0, "W", ELIMINATED)
    ev.kills = KF.RoundKills({"Atom": 2, "GMZ": 2}, set())
    match = MatchMap(1, [ev])
    tabkd.apply([match], {"leituras": [_rec(301.0, _ours(Atom=(2, 0), GMZ=(2, 0), Kason=(1, 0)), _theirs(5))]})
    assert ev.kills.kills == {"Atom": 2, "GMZ": 2, "Kason": 1}
    assert ev.kills.feed_kills == {"Atom": 2, "GMZ": 2}
    assert tabkd.note(ev) == "kills pelo TAB: Kason 1 (o feed leu 0)"


def test_the_feed_wins_when_its_count_closes_or_the_tab_moves_a_kill():
    """Conta do feed que fecha: fica o feed, mesmo com o TAB diferente (finalização: o TAB dá a
    kill a quem derrubou). Conta que não fecha, mas o TAB põe kill num e tira de outro: não dá
    para saber de quem é a que falta, fica o feed com o aviso do que o TAB mostra."""
    ev = _round(1, 300.0, "W", ELIMINATED)
    ev.kills = KF.RoundKills({"Atom": 2, "Spiritz": 1, "Kason": 2}, set())
    match = MatchMap(1, [ev])
    tabkd.apply([match], {"leituras": [_rec(301.0, _ours(Atom=(2, 0), Spiritz=(2, 0), Kason=(1, 0)), _theirs(5))]})
    assert ev.kills.feed_kills is None and ev.kills.kills == {"Atom": 2, "Spiritz": 1, "Kason": 2}
    assert ev.kills.tab["kills"]["Spiritz"] == 2 and tabkd.note(ev) == ""
    assert tabkd.map_lines(match)[1] == ("  round 1: TAB diferente: Spiritz 2 kills (feed 1); "
                                         "Kason 1 kill (feed 2)")
    # 4 no feed, o TAB com 5 mas tirando do Atom
    ev = _round(1, 300.0, "W", ELIMINATED)
    ev.kills = KF.RoundKills({"Atom": 2, "GMZ": 2}, set())
    match = MatchMap(1, [ev])
    tabkd.apply([match], {"leituras": [_rec(301.0, _ours(Atom=(1, 0), GMZ=(2, 0), Kason=(2, 0)), _theirs(5))]})
    assert ev.kills.feed_kills is None and ev.kills.kills == {"Atom": 2, "GMZ": 2}
    assert "pode ser finalização" in ev.kills.tab["motivo"]
    assert tabkd.note(ev).startswith("TAB do round: Atom 1, GMZ 2, Hotancold 0, Spiritz 0, Kason 2 (")
    assert "round ganho por eliminação com 4 kills" in KF.round_doubts(ev)[0]


def _cut_round(banner=15.0, second=None):
    """JJ 11/12 STATS Border: a gravação começa no meio do round 1 (banner aos 15 s; o feed só mostra 3 kills do Atom e a
    morte do GMZ), e o TAB só abre depois do round 2, com o acumulado dos dois."""
    one = _round(1, banner, "W", ELIMINATED)
    one.kills = KF.RoundKills({"Atom": 3}, {"GMZ"}, [KF.FeedEvent(banner - 12.0, "kill", "Atom", 1, 1),
                                                     KF.FeedEvent(banner - 8.5, "morte", "GMZ", 1, 1)])
    two = _round(2, banner + 229.0, "W", ELIMINATED)
    two.kills = KF.RoundKills(second or {"Kason": 2, "Spiritz": 2, "Atom": 1}, {"Hotancold"})
    return MatchMap(1, [one, two])


AFTER_TWO = {"Atom": (4, 0), "Spiritz": (2, 1), "Hotancold": (1, 1), "Kason": (2, 1), "GMZ": (1, 1)}


def test_a_round_without_the_tab_comes_from_the_one_after_the_next_round():
    """(0.17.49) O retrato do fim do round 2 menos o que o feed leu nele dá o round 1 inteiro: as kills do GMZ e do
    Hotancold e as mortes do Spiritz e do Kason, de antes do vídeo. O primeiro duelo também foi antes: fica sem nome."""
    match = _cut_round()
    tab = {"leituras": [_rec(t, _ours(**AFTER_TWO), _theirs(10, 4)) for t in (252.0, 306.5)]}
    assert match.rounds[0].kills.opening == ("Atom", "OPK")
    tabkd.apply([match], tab)
    one, two = (ev.kills for ev in match.rounds)
    assert one.kills == {"Atom": 3, "GMZ": 1, "Hotancold": 1} and one.died == {"GMZ", "Spiritz", "Kason"}
    assert KF.round_doubts(match.rounds[0]) == [] and one.opening is None
    assert tabkd.fix_text(one) == ("GMZ 1 (o feed leu 0); Hotancold 1 (o feed leu 0); Spiritz morreu (no feed não); "
                                   "Kason morreu (no feed não); o primeiro duelo foi antes do começo do vídeo")
    assert two.kills == {"Kason": 2, "Spiritz": 2, "Atom": 1} and two.died == {"Hotancold"} and two.tab is None
    # o round 1 inteiro no vídeo (o banner bem depois do começo): o primeiro duelo é o do feed
    match = _cut_round(200.0)
    tabkd.apply([match], {"leituras": [_rec(437.0, _ours(**AFTER_TWO), _theirs(10, 4))]})
    assert match.rounds[0].kills.kills["GMZ"] == 1 and match.rounds[0].kills.opening == ("Atom", "OPK")


def test_the_round_after_only_gives_the_one_before_when_both_counts_close():
    """O round seguinte com a conta aberta no feed (não dá para saber de qual round é a kill), a kill que muda de dono
    (quem derrubou e quem finalizou), a morte sem kill e a conta do round que já fecha: nada muda."""
    full = [_rec(252.0, _ours(**AFTER_TWO), _theirs(10, 4))]
    moved = dict(AFTER_TWO, Atom=(3, 0), Spiritz=(3, 1))                # uma kill do Atom no feed é do Spiritz no TAB
    for match, reads in ((_cut_round(second={"Kason": 2, "Spiritz": 2}), full),
                         (_cut_round(), [_rec(252.0, _ours(**moved), _theirs(10, 4))]),
                         (_cut_round(), [_rec(252.0, _ours(**AFTER_TWO), _theirs(10, 3))])):
        tabkd.apply([match], {"leituras": reads})
        one = match.rounds[0].kills
        assert one.kills == {"Atom": 3} and one.died == {"GMZ"} and one.opening == ("Atom", "OPK")
    match = _cut_round()
    match.rounds[0].kills.kills = {"Atom": 3, "GMZ": 2}
    tabkd.apply([match], {"leituras": full})
    assert match.rounds[0].kills.kills == {"Atom": 3, "GMZ": 2} and match.rounds[0].kills.tab is None


def test_the_tab_does_not_fix_what_it_cannot_close():
    # o TAB também não fecha (4 no round ganho por eliminação, e só 4 mortes deles)
    ev = _round(1, 300.0, "W", ELIMINATED)
    ev.kills = KF.RoundKills({"Atom": 2, "GMZ": 1}, set())
    match = MatchMap(1, [ev])
    tabkd.apply([match], {"leituras": [_rec(301.0, _ours(Atom=(2, 0), GMZ=(2, 0)), _theirs(4))]})
    assert ev.kills.feed_kills is None and ev.kills.tab["motivo"] == "a conta do TAB também não fecha"
    assert ev.kills.tab["mortes_deles"] == 4 and KF.unkilled_deaths(ev) == 0
    # 6 no feed e 4 no TAB, num round que não foi por eliminação: tira mais do que sobra
    ev = _round(1, 300.0, "L")
    ev.kills = KF.RoundKills({"Atom": 3, "GMZ": 3}, set())
    match = MatchMap(1, [ev])
    tabkd.apply([match], {"leituras": [_rec(301.0, _ours(Atom=(2, 0), GMZ=(2, 0)), _theirs(4))]})
    assert ev.kills.feed_kills is None and ev.kills.tab["motivo"] == "o TAB tira mais kills do que sobram no feed"


def test_a_round_needs_the_picture_of_the_round_before():
    """O round 2 sem o retrato do fim do round 1: não dá para saber o que foi de cada round. Os
    números que diminuem, ou que andam para trás no meio do round, também não valem."""
    r1, r2, r3 = _round(1, 300.0, "W"), _round(2, 600.0, "W"), _round(3, 900.0, "W")
    for ev in (r1, r2, r3):
        ev.kills = KF.RoundKills({"Atom": 1}, set())
    match = MatchMap(1, [r1, r2, r3])
    tabkd.apply([match], {"leituras": [_rec(601.0, _ours(Atom=(2, 0)), _theirs(2)),
                                       _rec(901.0, _ours(Atom=(3, 0)), _theirs(3))]})
    assert r1.kills.tab is None and r2.kills.tab is None
    assert r3.kills.tab["kills"] == {**{w: 0 for w in KF.NAMES}, "Atom": 1}
    # número que diminui de um retrato para o outro
    deltas = tabkd.round_deltas([match], {"leituras": [_rec(301.0, _ours(Atom=(1, 0)), _theirs(1)),
                                                        _rec(601.0, _ours(Atom=(2, 0)), _theirs(2)),
                                                        _rec(901.0, _ours(Atom=(1, 0)), _theirs(3))]})
    assert id(r1) in deltas and id(r2) in deltas and id(r3) not in deltas
    # no meio do round 2, um número maior que o do fim dele
    deltas = tabkd.round_deltas([match], {"leituras": [_rec(301.0, _ours(Atom=(1, 0)), _theirs(1)),
                                                        _rec(500.0, _ours(Atom=(3, 0)), _theirs(3)),
                                                        _rec(601.0, _ours(Atom=(2, 0)), _theirs(2))]})
    assert id(r2) not in deltas
    # duas mortes do mesmo jogador num round, ou mais de 5 kills: não é retrato de um round só
    deltas = tabkd.round_deltas([match], {"leituras": [_rec(301.0, _ours(Atom=(1, 2)), _theirs(1, 2))]})
    assert id(r1) not in deltas
    deltas = tabkd.round_deltas([match], {"leituras": [_rec(301.0, _ours(Atom=(6, 0)), _theirs(6))]})
    assert id(r1) not in deltas


def test_reads_that_do_not_make_sense_are_left_out():
    good = _ours(Atom=(1, 0))
    # nick que não é de ninguém do time (duas linhas lidas iguais): fora
    assert tabkd.shots({"leituras": [_rec(1.0, good, _theirs(1), nicks={"GMZ": "xxxxx", "Kason": "yyyyy"})]}) == []
    # um só que não casou: é o jogador que sobrou
    (shot,) = tabkd.shots({"leituras": [_rec(1.0, good, _theirs(1), nicks={"Kason": "K4s0n?"})]})
    assert shot.ours == good
    # nossas eliminações acima das mortes deles: leitura errada
    assert tabkd.shots({"leituras": [_rec(1.0, _ours(Atom=(3, 0)), _theirs(1))]}) == []
    # leitura recusada, ou número com nota baixa
    assert tabkd.shots({"leituras": [_rec(1.0, good, _theirs(1), ok=False)]}) == []
    weak = _rec(1.0, good, _theirs(1))
    weak["linhas"][3][3] = 0.5
    assert tabkd.shots({"leituras": [weak]}) == []
    assert tabkd.shots(None) == [] and tabkd.round_deltas([], None) == {}


def test_the_picture_of_the_round_is_the_most_advanced_read_after_the_banner():
    """O retrato do fim do round é a leitura mais adiantada depois do banner (até o round seguinte
    começar): ali o TAB só sobe, e o número do último kill pode entrar depois das primeiras
    leituras. Sem nenhuma depois, vale a de até EARLY_S antes dele (o jogador fecha o TAB quando o
    banner aparece: DZ 12/10 Fortress round 3), mas só se a conta do round fecha com ela: senão o
    kill que faltou nela iria para o round seguinte."""
    r1 = _round(1, 300.0, "W")
    r1.kills = KF.RoundKills({"Atom": 1}, set())
    match = MatchMap(1, [r1])
    one, two = _ours(Atom=(1, 0)), _ours(Atom=(2, 0))
    deltas = tabkd.round_deltas([match], {"leituras": [_rec(301.0, one, _theirs(1)), _rec(301.5, one, _theirs(1)),
                                                        _rec(302.0, two, _theirs(2))]})
    assert deltas[id(r1)]["kills"]["Atom"] == 2 and deltas[id(r1)]["t"] == 302.0
    deltas = tabkd.round_deltas([match], {"leituras": [_rec(299.5, one, _theirs(1))]})
    assert deltas[id(r1)]["kills"]["Atom"] == 1
    assert tabkd.round_deltas([match], {"leituras": [_rec(300.0 - tabkd.EARLY_S - 0.5, one, _theirs(1))]}) == {}
    # depois do fim da janela do round (QUIET_S, ou o banner seguinte): já pode ser do round seguinte
    assert tabkd.round_deltas([match], {"leituras": [_rec(300.0 + KF.QUIET_S + 1, one, _theirs(1))]}) == {}
    # o de antes do banner num round ganho por eliminação com 4 kills (faltou o último): nem
    # este round, nem o seguinte (para ele, o retrato de antes não vale)
    r1 = _round(1, 300.0, "W", ELIMINATED)
    r1.kills = KF.RoundKills({"Atom": 4}, set())
    r2 = _round(2, 600.0, "W")
    r2.kills = KF.RoundKills({"Atom": 2}, set())
    match = MatchMap(1, [r1, r2])
    early = [_rec(299.5, _ours(Atom=(4, 0)), _theirs(4)), _rec(601.0, _ours(Atom=(7, 0)), _theirs(7))]
    # (0.17.49: a conta do round 1 sai do retrato do round 2 menos o feed dele, que mostra o último kill)
    deltas = tabkd.round_deltas([match], {"leituras": early})
    assert list(deltas) == [id(r1)] and deltas[id(r1)]["kills"]["Atom"] == 5 and deltas[id(r1)]["seguinte"]
    # com a conta fechando (5), vale para os dois
    good = [_rec(299.5, _ours(Atom=(5, 0)), _theirs(5)), _rec(601.0, _ours(Atom=(7, 0)), _theirs(7))]
    deltas = tabkd.round_deltas([match], {"leituras": good})
    assert deltas[id(r1)]["kills"]["Atom"] == 5 and deltas[id(r2)]["kills"]["Atom"] == 2


def test_real_round_with_six_kills_is_fixed_by_the_tab_in_the_replay():
    """CAG 12/4 Villa round 1 (trecho 3:33-4:50 da live): o leituras.json.gz do trecho na
    0.17.13. O feed lê 6 kills (o Spiritz com 2); o TAB aberto depois do banner, 5, com 1 do
    Spiritz. Sem o TAB gravado (análise antiga), sai a kill mais fraca (``killfeed.cap_kills``: 6 é
    impossível), que é a mesma: a 2ª linha do Spiritz, vista 3 vezes, com o aviso."""
    data = json.load(gzip.open(DATA / "tab_cag_12_4_villa_round1_leituras.json.gz"))
    (villa,) = readings.replay(data)
    ev = villa.rounds[0]
    assert ev.kills.kills == {"GMZ": 2, "Hotancold": 1, "Spiritz": 1, "Kason": 1}
    assert ev.kills.feed_kills["Spiritz"] == 2 and KF.round_doubts(ev) == []
    assert ev.kills.died == {"Hotancold", "Kason"}
    assert [e for e in villa.rounds[1:] if e.kills is not None and e.kills.tab] == []
    data["kills"].pop("tab")
    (villa,) = readings.replay(data)
    ev = villa.rounds[0]
    assert ev.kills.kills == {"GMZ": 2, "Hotancold": 1, "Spiritz": 1, "Kason": 1} and ev.kills.tab is None
    assert KF.round_doubts(ev) == ["o feed deu 6 kills do time no round e o máximo é 5: saiu a mais fraca (Spiritz às 0:57)"]


# --- Na passada do kill feed ---------------------------------------------------------------------

def test_tab_frames_after_the_segment_only_in_a_single_screen_live(monkeypatch):
    """O TAB do último round do mapa abre depois do banner, quando o trecho do kill feed já
    acabou: na live de uma tela só, os ``tab_tail_s`` segundos seguintes vão só para o TAB (até o
    trecho seguinte começar). Na grade, nada."""
    from r6rounds import video

    def iter_frames(path, fps, *, start=None, end=None, **_):
        t = start
        while t < end:
            yield t, np.zeros((4, 4, 3), np.uint8)
            t += 1 / fps

    monkeypatch.setattr(video, "iter_frames", iter_frames)
    search = KF.KillFeedSearch("x.mp4", max_height=1080, make_tracker=None, tab=object(), tab_tail_s=20.0)
    search.frame_w = 1920
    full = search._feed((0, 0, 1920, 1080), 0.0)
    full.frames = 100
    assert search._full_screen() is full
    segments = [(100.0, 200.0), (230.0, 400.0)]
    times = [t for t, _ in search._tab_frames(segments, 0, 204.5)]
    assert times[0] == 205.0 and times[-1] == 219.5
    assert [t for t, _ in search._tab_frames(segments, 1, 404.0)][-1] == 419.5
    search.tail_end = 210.0
    assert [t for t, _ in search._tab_frames(segments, 0, 204.5)][-1] == 209.5
    assert list(search._tab_frames(segments, 0, None)) == []
    # na grade (as telas pequenas com quase todos os quadros), nem o TAB nem a tela cheia
    grid = KF.KillFeedSearch("x.mp4", max_height=1080, make_tracker=None, tab=object(), tab_tail_s=20.0)
    grid.frame_w = 1920
    tile = grid._feed((10, 180, 626, 352), 0.0)
    tile.frames = 100
    assert grid._full_screen() is None and list(grid._tab_frames(segments, 0, 204.5)) == []
    # sem ninguém olhando o TAB
    search.tab = None
    assert list(search._tab_frames(segments, 0, 204.5)) == []


def test_the_tab_goes_to_the_readings_only_when_it_saw_a_full_screen(reader):
    search = KF.KillFeedSearch("x.mp4", max_height=1080, make_tracker=None, tab=tabkd.TabWatcher(reader))
    assert "tab" not in KF.to_readings(search)
    search.frame_w = 1920
    full = search._feed((0, 0, 1920, 1080), 0.0)
    full.frames = 10
    search._look_tab(full, 59.0, _frame("tab_tela_unica_cag_12_4_villa_depois_do_round1.jpg"))
    got = KF.to_readings(search)["tab"]
    assert got["aceitas"] == 1 and got["quadros"] == 1 and len(got["leituras"]) == 1
    # tela pequena (a grade): o TAB não olha
    tile = search._feed((10, 180, 626, 352), 0.0)
    search._look_tab(tile, 60.0, np.zeros((1080, 1920, 3), np.uint8))
    assert search.tab.frames == 1
    # live em grade com uma tela maximizada de passagem: nem olha, nem vai para as leituras
    tile.frames, full.frames = 100, 3
    search._look_tab(full, 61.0, _frame("tab_tela_unica_cag_12_4_villa_depois_do_round1.jpg"))
    assert search.tab.frames == 1 and "tab" not in KF.to_readings(search)


def test_the_fix_and_the_check_go_to_the_summary_and_to_the_sheet(tmp_path):
    """O round consertado pelo TAB continua no bloco "Conferir os kills" e na coluna "Conferir
    kills" (com o que o feed tinha lido), e o resultado.txt tem a conferência do mapa pelo TAB."""
    from r6rounds.report import sheet_rows, summary_text
    from r6rounds.video import VideoSource

    ev = _round(1, 300.0, "W", ELIMINATED)
    ev.kills = KF.RoundKills({"GMZ": 2, "Hotancold": 1, "Spiritz": 2, "Kason": 1}, set())
    match = MatchMap(1, [ev], name="Villa")
    tabkd.apply([match], {"leituras": [_rec(301.0, _ours(GMZ=(2, 0), Kason=(1, 0), Spiritz=(1, 0), Hotancold=(1, 0)),
                                            _theirs(5))]})
    text = summary_text(VideoSource(path=tmp_path / "v.mp4", title="CAG 4 - 12 STATS"), [match])
    assert "  round 1: a conta do feed não fechava: kills pelo TAB: Spiritz 1 (o feed leu 2)" in text
    tail = text[text.index("Conferir os kills (a conta do round não fecha, ou o TAB consertou os kills do round):"):]
    assert tail.splitlines()[1] == "  Mapa 1 round 1 (o round acaba em 5:00): kills pelo TAB: Spiritz 1 (o feed leu 2)"
    (row,) = sheet_rows([match])
    assert row.kill_doubt == "kills pelo TAB: Spiritz 1 (o feed leu 2)"
    assert row.kills[6] == 1                     # Spiritz Kills na planilha: o do TAB


# --- Fogo amigo e suicídio deles -----------------------------------------------------------------
# O analista: "round ganho por eliminação com 4 kills" nem sempre é erro. Se um adversário morre
# pelo próprio time (fogo amigo) ou sozinho (queda, o próprio explosivo), ganhamos por eliminação
# com 4 kills nossas. O TAB mostra isso: as mortes deles (as 5) passam das nossas eliminações.

def test_won_by_elimination_with_four_kills_and_an_enemy_dead_without_our_kill_closes():
    """Feed com 4 kills, TAB com as mesmas 4 eliminações nossas e as 5 mortes deles: a conta fecha
    (uma morte deles sem kill nossa). Não é "falta", é o aviso de fogo amigo, suicídio ou kill não lida, e
    ninguém ganha kill."""
    ev = _round(1, 300.0, "W", ELIMINATED)
    ev.kills = KF.RoundKills({"Atom": 2, "GMZ": 1, "Kason": 1}, set())
    match = MatchMap(1, [ev])
    assert KF.round_doubts(ev) == ["round ganho por eliminação com 4 kills (falta 1)"]   # sem o TAB
    tabkd.apply([match], {"leituras": [_rec(301.0, _ours(Atom=(2, 0), GMZ=(1, 0), Kason=(1, 0)), _theirs(5))]})
    rk = ev.kills
    assert rk.tab["mortes_deles"] == 5 and KF.unkilled_deaths(ev) == 1
    assert rk.kills == {"Atom": 2, "GMZ": 1, "Kason": 1} and rk.feed_kills is None
    assert KF.round_doubts(ev) == []
    assert KF.round_notes(ev) == ["round ganho por eliminação com 4 kills: o TAB mostra 1 morte deles sem kill "
                                  "nossa (fogo amigo, suicídio ou kill não lida?)"]
    assert tabkd.note(ev) == ""
    assert report.kill_doubt(ev) == KF.round_notes(ev)[0]
    # as mesmas 4 kills com o TAB dando 5 eliminações nossas (a 5ª que o feed não leu): falta
    # kill, e o TAB completa (como antes)
    ev = _round(1, 300.0, "W", ELIMINATED)
    ev.kills = KF.RoundKills({"Atom": 2, "GMZ": 1, "Kason": 1}, set())
    tabkd.apply([MatchMap(1, [ev])], {"leituras": [_rec(301.0, _ours(Atom=(2, 0), GMZ=(1, 0), Kason=(1, 0),
                                                                     Spiritz=(1, 0)), _theirs(5))]})
    assert ev.kills.kills["Spiritz"] == 1 and KF.unkilled_deaths(ev) == 0 and KF.round_notes(ev) == []


def test_the_tab_never_fixes_with_a_count_that_only_closes_with_a_death_without_our_kill():
    """Feed com 3 kills, TAB com 4 eliminações nossas e as 5 mortes deles. A conta do TAB só
    fecharia com a morte deles sem kill nossa (4 + 1), e ela é sempre 5 menos as eliminações do
    TAB: a 4ª pode ser a kill que o feed perdeu ou a de um adversário derrubado pelo Spiritz e
    finalizado pelo próprio time (o TAB dá a quem derrubou). Fica o feed, como na 0.17.14, com o
    aviso de falta. Com duas mortes deles sem kill nossa e o TAB igual ao feed, a conta fecha e
    só o aviso muda."""
    ev = _round(1, 300.0, "W", ELIMINATED)
    ev.kills = KF.RoundKills({"Atom": 2, "GMZ": 1}, set())
    match = MatchMap(1, [ev])
    tab = {"leituras": [_rec(301.0, _ours(Atom=(2, 0), GMZ=(1, 0), Spiritz=(1, 0)), _theirs(5))]}
    ev.kills.tab = {"kills": {"Atom": 2, "GMZ": 1, "Spiritz": 1}, "died": [], "mortes_deles": 5, "t": 301.0}
    assert KF.round_doubts(ev) == ["round ganho por eliminação com 3 kills (falta 1; o TAB mostra 1 morte deles "
                                   "sem kill nossa)"]
    ev.kills.tab = None
    tabkd.apply([match], tab)
    rk = ev.kills
    assert rk.kills == {"Atom": 2, "GMZ": 1} and rk.feed_kills is None
    assert rk.tab["motivo"] == "a conta do TAB só fecha com morte deles sem kill nossa"
    assert KF.round_doubts(ev) == ["round ganho por eliminação com 3 kills (falta 1; o TAB mostra 1 morte deles "
                                   "sem kill nossa)"]
    assert KF.round_notes(ev) == []
    # 3 no feed e no TAB, com as 5 mortes deles: duas sem kill nossa, a conta fecha
    ev = _round(1, 300.0, "W", ELIMINATED)
    ev.kills = KF.RoundKills({"Atom": 2, "GMZ": 1}, set())
    tabkd.apply([MatchMap(1, [ev])], {"leituras": [_rec(301.0, _ours(Atom=(2, 0), GMZ=(1, 0)), _theirs(5))]})
    assert ev.kills.feed_kills is None and KF.round_doubts(ev) == []
    assert KF.round_notes(ev) == ["round ganho por eliminação com 3 kills: o TAB mostra 2 mortes deles sem kill "
                                  "nossa (fogo amigo, suicídio ou kill não lida?)"]


def test_a_death_without_our_kill_never_takes_a_kill_from_the_feed():
    """Feed com 4 kills e o TAB com 3 eliminações nossas e as 5 mortes deles: o TAB tiraria uma
    kill do feed para dar lugar a duas mortes sem kill nossa. Não vale (o TAB pode ter dado a
    kill a outro): fica o feed, com o aviso de falta (4 + 2 passa de 5, as mortes sem kill nossa
    não entram na conta)."""
    ev = _round(1, 300.0, "W", ELIMINATED)
    ev.kills = KF.RoundKills({"Atom": 2, "GMZ": 2}, set())
    match = MatchMap(1, [ev])
    tabkd.apply([match], {"leituras": [_rec(301.0, _ours(Atom=(2, 0), GMZ=(1, 0)), _theirs(5))]})
    rk = ev.kills
    assert rk.feed_kills is None and rk.kills == {"Atom": 2, "GMZ": 2}
    assert rk.tab["motivo"] == "a conta do TAB só fecha com morte deles sem kill nossa"
    assert KF.round_doubts(ev) == ["round ganho por eliminação com 4 kills (falta 1)"]
    assert KF.round_notes(ev) == []


def test_deaths_without_our_kill_only_matter_in_a_round_won_by_elimination():
    """Round perdido, ou ganho de outro jeito (tempo, objetivo): as mortes deles sem kill nossa
    não mudam nada; no perdido por eliminação com 5 kills nossas, continua sobrando kill."""
    lost = _round(1, 300.0, "L", "YOUR TEAM HAS BEEN ELIMINATED")
    lost.kills = KF.RoundKills({"Atom": 2, "GMZ": 1}, set(KF.NAMES))
    other = _round(2, 600.0, "W")
    other.kills = KF.RoundKills({"Atom": 1, "GMZ": 1, "Kason": 1}, set())
    match = MatchMap(1, [lost, other])
    tabkd.apply([match], {"leituras": [_rec(301.0, _ours(Atom=(2, 1), GMZ=(1, 1), Kason=(0, 1), Spiritz=(0, 1),
                                                         Hotancold=(0, 1)), _theirs(4, 5)),
                                       _rec(601.0, _ours(Atom=(3, 1), GMZ=(2, 1), Kason=(1, 1), Spiritz=(0, 1),
                                                         Hotancold=(0, 1)), _theirs(9, 5))]})
    assert lost.kills.tab["mortes_deles"] == 4 and other.kills.tab["mortes_deles"] == 5
    assert KF.round_doubts(lost) == KF.round_notes(lost) == []
    assert KF.unkilled_deaths(other) == 2 and KF.round_doubts(other) == KF.round_notes(other) == []


def test_the_picture_before_the_banner_does_not_count_deaths_without_our_kill():
    """O retrato de até EARLY_S antes do banner só vale com a conta do round fechando, e ela é
    feita sem as mortes deles sem kill nossa (o retrato pode ser de antes da última eliminação):
    4 eliminações nossas e as 5 mortes deles não valem; 5 e 5 valem."""
    r1 = _round(1, 300.0, "W", ELIMINATED)
    r1.kills = KF.RoundKills({"Atom": 4}, set())
    match = MatchMap(1, [r1])
    assert tabkd.round_deltas([match], {"leituras": [_rec(299.5, _ours(Atom=(4, 0)), _theirs(5))]}) == {}
    deltas = tabkd.round_deltas([match], {"leituras": [_rec(299.5, _ours(Atom=(5, 0)), _theirs(5))]})
    assert deltas[id(r1)]["kills"]["Atom"] == 5 and deltas[id(r1)]["mortes_deles"] == 5
