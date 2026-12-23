"""O round jogado de novo no jogo recriado com o placar: vale o round de verdade (resultado, link, janela das kills), mesmo com o
banner dele lido numa tela só, ou em nenhuma. E o round sem nada nosso lido e com uma parte sem leitura do feed: kills "?",
nunca 0.

``tests/data/round_refeito.json.gz``: o 1º mapa de duas lives reais de treino (banners, placares, lobbies e revelações dos bans; na
primeira, também as telas e os trechos que a leitura das kills viu). ``round_refeito_chalet.json.gz``: o 1º mapa de outra, com as
linhas do kill feed do fim dele (1560 a 2700 s).
"""
import copy
import gzip
import json
from pathlib import Path

import pytest

from r6rounds import inicio_round
from r6rounds import killfeed as KF
from r6rounds import oficial, readings, report
from r6rounds.answers import round_kills
from r6rounds.report import kill_doubt, needs_review, sheet_rows, summary_text
from r6rounds.rounds import (LOSS, UNKNOWN, WIN, ScoreObs, _recreated_opening, _replayed_opening, _score_allows,
                             drop_abandoned_ends, gap_windows, missing_round)
from r6rounds.video import VideoSource

DATA = json.loads(gzip.open(Path(__file__).parent / "data" / "round_refeito.json.gz", "rt", encoding="utf-8").read())
DATA["dz_acad_7_13_chalet"] = json.loads(gzip.open(Path(__file__).parent / "data" / "round_refeito_chalet.json.gz", "rt",
                                                  encoding="utf-8").read())
LINK = "https://www.youtube.com/watch?v=dQw4w9WgXcQ&t={}s"


def _data(name: str, kills: bool = False, **changes) -> dict:
    data = copy.deepcopy(DATA[name])
    if not kills:
        data.pop("kills", None)
    data.update(changes)
    return data


def _one_map(data: dict):
    maps = readings.replay(data)
    assert len(maps) == 1
    return maps[0]


def _source(tmp_path) -> VideoSource:
    return VideoSource(path=tmp_path, title="vs SSG", date="2026-08-17", video_id="dQw4w9WgXcQ")


def _window(maps, ev) -> tuple[float, float]:
    return next((lo, hi) for e, lo, hi in KF.round_windows(maps) if e is ev)


# --------------------------------------------------------------------------
# SSG 17/8 Kafe round 5: o banner de verdade numa tela só
# --------------------------------------------------------------------------

def test_the_replayed_round_with_its_banner_on_one_screen_is_the_real_one(tmp_path):
    # "WON ROUND 5" falso em 2 telas aos 904,5 s (o adversário saiu), lobby, a abertura 0-4 em 5 telas aos 1072 s, o banner
    # de verdade em UMA tela aos 1281 s e a abertura 1-4 em 5 telas aos 1292 s.
    match = _one_map(_data("ssg_17_8_kafe"))
    assert match.letters == "LLLLWWWWWWLW" and match.name == "Kafe" and match.remake
    r5 = match.rounds[4]
    assert (r5.t_start, r5.tiles_total) == (1281.0, 1) and not r5.placeholder
    assert r5.notes[0].startswith("REMAKE: partida recriada com o placar; round 5 jogado de novo (lobby no vídeo em 15:34")
    (fake,) = match.discarded
    assert fake.t_start == 904.5 and fake.notes[-1].startswith("descartado: round falso da saída dos jogadores")
    # o link vai para a abertura do round jogado de novo, e as kills são lidas dela ao banner
    links = [row.link for row in sheet_rows([match], _source(tmp_path))]
    assert links[4] == LINK.format(1071) and links[3] == LINK.format(611) and links[5] == LINK.format(1291)
    assert _window([match], r5) == (1068.0, 1282.0)
    assert any(lo <= 1100 and hi >= 1281 for _, lo, hi in KF.reading_windows([match]))


def _opening(s: dict) -> bool:
    return s["kind"] == "intro" and 1060 < s["t"] < 1100


def test_without_the_opening_the_banner_on_one_screen_is_a_highlight():
    base = _data("ssg_17_8_kafe")
    screens = {s["tile"] for s in base["placares"] if _opening(s)}
    assert len(screens) >= 2

    def seen(**changes):
        match = _one_map(_data("ssg_17_8_kafe", **changes))
        assert match.letters == "LLLLWWWWWWLW"
        assert any(ev.t_start == 1281.0 and ev.notes[0].startswith("ignorado: round 5 de novo") for ev in match.discarded)
        return match.rounds[4]

    # a abertura do jogo recriado não foi lida, ou só numa tela: não há prova, e vale o banner das 2 telas
    for cut in (_opening, lambda s: _opening(s) and s["tile"] != min(screens)):
        assert seen(placares=[s for s in base["placares"] if not cut(s)]).t_start == 904.5
    # outro lobby depois dela: esse jogo também foi largado, e o banner numa tela só é o vídeo assistido nele. O falso não
    # volta (a abertura veio depois dele): o round fica sem banner, com o resultado do placar
    r5 = seen(lobbies=[*base["lobbies"], 1200.0])
    assert r5.placeholder and r5.result == WIN
    # o banner 40 s depois da abertura: nenhum round acaba tão cedo, e ele não é o deste
    for b in base["banners"]:
        if 1280 < b["t"] < 1284:
            b["t"] -= 168
    match = _one_map(_data("ssg_17_8_kafe", banners=base["banners"]))
    assert match.letters == "LLLLWWWWWWLW" and match.rounds[4].placeholder


def _lost_round_5(data: dict, late: float = 0.0) -> dict:
    """O round 5 de verdade perdido, com os placares de depois dele certos (e só lidos a partir de ``late``)."""
    for b in data["banners"]:
        if 1280 < b["t"] < 1284:
            b.update(result="L", text="LOSTROUND5", reason="YOUR TEAM HAS BEEN ELIMINATED")
    for s in data["placares"]:
        if s["us"] + s["them"] >= 5:
            s.update(us=s["us"] - 1, them=s["them"] + 1, timeline=None)
    data["placares"] = [s for s in data["placares"] if not 1281 <= s["t"] <= late]
    return data


@pytest.mark.parametrize("lost, late", [(False, 1475), (True, 0), (True, 1320), (True, 1475)])
def test_the_opening_proves_the_replayed_round_without_the_score_after_it(tmp_path, lost, late):
    # a abertura do round 6 não foi lida (o placar só volta no banner dele, aos 1475 s): a do round 5 depois do lobby basta. O
    # round acabou depois dela, e não no banner falso de antes do lobby
    data = _lost_round_5(_data("ssg_17_8_kafe"), late) if lost else _data(
        "ssg_17_8_kafe", placares=[s for s in _data("ssg_17_8_kafe")["placares"] if not 1281 <= s["t"] <= late])
    match = _one_map(data)
    assert match.letters == ("LLLLLWWWWWLW" if lost else "LLLLWWWWWWLW")
    r5 = match.rounds[4]
    assert r5.t_start == 1281.0 and not r5.placeholder and not any("não bate" in n for ev in match.rounds for n in ev.notes)
    assert sheet_rows([match], _source(tmp_path))[4].link == LINK.format(1071)
    assert _window([match], r5) == (1068.0, 1282.0)


@pytest.mark.parametrize("later", [0, 40])
def test_a_score_that_denies_the_banner_leaves_the_round_without_it(later):
    # o placar 0-5 lido depois do "WON ROUND 5" numa tela só: o banner não é o fim deste round, mas o falso também não
    data = _lost_round_5(_data("ssg_17_8_kafe"))
    for b in data["banners"]:
        if 1280 < b["t"] < 1284:
            b.update(result="W", text="WONROUND5", reason="")
    for s in data["placares"]:
        s["t"] += later * (1281 < s["t"] < 1320)
    match = _one_map(data)
    assert match.letters == "LLLLLWWWWWLW"
    assert match.rounds[4].placeholder and [ev.t_start for ev in match.discarded] == [1281.0, 904.5]


# (o mapa acaba no round 5: nenhuma tela "ROUND 6" para confirmar)
def _until_round_5(result: str = "W", banner: bool = True) -> dict:
    data = _data("ssg_17_8_kafe")
    if result == "L":
        data = _lost_round_5(data)
    data["banners"] = [b for b in data["banners"] if b["t"] < (1300 if banner else 1200)]
    data["placares"] = [s for s in data["placares"] if s["t"] < 1281]
    data["lobbies"] = [*data["lobbies"][:2], 1330.0]
    return data


@pytest.mark.parametrize("result", ["W", "L"])
def test_the_replayed_last_round_of_the_map_needs_no_next_opening(tmp_path, result):
    match = _one_map(_until_round_5(result))
    r5 = match.rounds[4]
    assert match.letters == "LLLL" + result and r5.t_start == 1281.0
    assert _window([match], r5) == (1068.0, 1282.0)
    assert sheet_rows([match], _source(tmp_path))[4].link == LINK.format(1071)


def test_the_last_round_with_no_banner_after_its_new_opening_is_flagged(tmp_path):
    # sem o banner de verdade, a abertura pode ser também da partida assistida no lobby em várias telas: o round fica como está,
    # e a nota pede para conferir
    match = _one_map(_until_round_5(banner=False))
    r5 = match.rounds[4]
    assert match.letters == "LLLLW" and r5.t_start == 904.5 and not match.discarded
    assert r5.notes[-1] == ('a tela "ROUND 5" veio de novo em 17:52, depois do lobby, e nenhum banner depois dela: conferir '
                            "se o round 5 foi jogado de novo")
    assert needs_review(r5) and not any("jogado de novo" in n for ev in match.rounds[:4] for n in ev.notes)


def _intro(t, us, them, tile=1):
    return ScoreObs(t, us, them, kind="intro", tile=tile)


def test_the_proof_of_the_recreated_match():
    lobbies = [300.0, 500.0]
    screens = [_intro(620.0, 2, 1, 1), _intro(620.5, 2, 1, 2)]
    assert _recreated_opening(4, 200.0, 900.0, lobbies, screens) == screens
    assert _recreated_opening(4, 200.0, 900.0, [], screens) == []                       # sem lobby
    assert _recreated_opening(4, 200.0, 900.0, [700.0], screens) == []                  # antes do lobby
    assert _recreated_opening(5, 200.0, 900.0, lobbies, screens) == []                  # a abertura de outro round
    assert _recreated_opening(4, 200.0, 900.0, lobbies, screens[:1]) == []              # numa tela só
    # a mesma tela lida na passada normal e na reanálise (numerada a partir de 1000) é uma tela só
    assert _recreated_opening(4, 200.0, 900.0, lobbies, [screens[0], _intro(620.5, 2, 1, 1001)]) == []
    # o placar pode voltar trocado: o que conta é quantos rounds ele tem
    swapped = [_intro(620.0, 1, 2, 1), _intro(620.5, 1, 2, 2)]
    assert _recreated_opening(4, 200.0, 900.0, lobbies, swapped) == swapped
    assert _recreated_opening(4, 200.0, 660.0, lobbies, screens) == []                  # 40 s antes do banner: não é a dele
    # com vários lobbies, basta um antes dela
    assert _recreated_opening(4, 200.0, 900.0, [300.0, 700.0], screens) == screens
    fake, real = missing_round(1, 4, 200.0), missing_round(1, 4, 900.0)
    assert _replayed_opening(fake, real, lobbies, screens) == screens
    assert _replayed_opening(fake, real, [300.0, 700.0], screens) == []                 # ... mas o banner já é de outro jogo
    after = [_intro(911.0, 3, 1)]
    assert _score_allows((2, 1), WIN, 900.0, 930.0, after) and _score_allows((2, 1), UNKNOWN, 900.0, 930.0, after)
    assert not _score_allows((2, 1), LOSS, 900.0, 930.0, after)
    assert not _score_allows((1, 2), WIN, 900.0, 930.0, after)                          # não é um ponto a mais
    assert not _score_allows((1, 2), UNKNOWN, 900.0, 930.0, after)
    assert _score_allows((1, 2), WIN, 900.0, 910.0, after)                              # nenhum placar lido: não desmente


# --------------------------------------------------------------------------
# 5F 7/7 Labs round 3 (leitura da 0.14.12): o banner de verdade em tela nenhuma
# --------------------------------------------------------------------------

def test_the_replayed_round_with_no_banner_read_does_not_end_at_the_false_one(tmp_path):
    # "WON ROUND 3" falso aos 661,5 s, lobby aos 701,5 s, a abertura 1-1 em 3 telas aos 1065 s e a 2-1 aos 1276 s
    match = _one_map(_data("5f_7_7_labs"))
    assert match.letters == "WLWLLWLLWLLW"
    r3 = match.rounds[2]
    assert r3.placeholder and r3.result == WIN
    (fake,) = match.discarded
    assert fake.t_start == 661.5 and "o banner dele não foi lido" in fake.notes[-1]
    assert sheet_rows([match], _source(tmp_path))[2].link == LINK.format(1064)
    # as kills dele são lidas do jogo recriado, e a reanálise procura o banner que faltou
    (hole,) = KF._holes([match])
    assert hole[0] is r3 and hole[1] is match.rounds[3] and 1000 < hole[2] < 1064 and hole[3] == 1519.0
    assert any(lo <= 1276 <= hi for lo, hi in gap_windows([match], 0.0))
    # a revelação dos bans da escolha seguinte (round 4) conta: ela é de depois do round jogado de novo
    from r6rounds.bans import _remake_gaps

    assert all(hi <= match.intro_times[4] for _, hi in _remake_gaps(match))


def test_the_next_opening_before_the_lobby_says_that_the_round_did_end():
    base = _data("5f_7_7_labs")
    opening = {**next(s for s in base["placares"] if s["kind"] == "intro"), "t": 672.5, "us": 2, "them": 1}
    match = _one_map(_data("5f_7_7_labs", placares=sorted(base["placares"] + [opening], key=lambda s: s["t"])))
    assert match.rounds[2].t_start == 661.5 and not match.rounds[2].placeholder


def test_only_the_banner_that_follows_the_round_before_it_is_abandoned():
    # (o jogo recriado do zero é outro caso: o round 1 vem depois do último do mapa de antes)
    def left(n, before, score, later=()):
        events = [missing_round(1, r, t) for r, t in ((before, 100.0), (n, 250.0), (n + 1, 900.0))]
        scores = [_intro(600.0, *score, 1), _intro(600.5, *score, 2), *(_intro(800.0, *s) for s in later)]
        kept, abandoned = drop_abandoned_ends(events, [300.0], [], scores)
        assert len(kept) + len(abandoned) == 3
        return [fake.round_no for fake, _ in abandoned]

    assert left(3, 2, (1, 1)) == [3]
    assert left(3, 1, (1, 1)) == [] and left(1, 12, (0, 0)) == []
    # e o placar seguinte, se foi lido, é o da abertura com um ponto a mais
    assert left(3, 2, (1, 1), [(2, 1)]) == [3] and left(3, 2, (1, 1), [(3, 0)]) == []


def test_the_score_of_the_abandoned_try_does_not_decide_the_round():
    # o banner falso com o ponto dele no placar (1-2), e a primeira tela "ROUND 3" (498 s) e a "ROUND 4" de verdade não lidas
    base = _data("5f_7_7_labs")
    for b in base["banners"]:
        if b["t"] == 661.5:
            b.update(result="L", text="LOST ROUND3", reason="YOUR TEAM HAS BEEN ELIMINATED")
    placares = [s for s in base["placares"] if not (s["kind"] == "intro" and 490 < s["t"] < 505) and not 1270 < s["t"] < 1290]
    placares.append({**placares[0], "t": 662.5, "us": 1, "them": 2, "timeline": None})
    match = _one_map(_data("5f_7_7_labs", banners=base["banners"], placares=sorted(placares, key=lambda s: s["t"])))
    assert match.letters == "WLWLLWLLWLLW" and match.rounds[2].placeholder and match.remake


@pytest.mark.parametrize("misread", [1, 2])
def test_a_misread_banner_before_the_remake_does_not_make_the_recreated_score_another(misread):
    # o banner do round 1 (ou do 2) lido ao contrário: o placar conserta esse round, e a partida recriada voltou com o mesmo
    # placar da abertura do round 3 de antes dela (1-1). Os rounds seguintes não mudam
    base = _data("5f_7_7_labs")
    for b in base["banners"]:
        if b["round"] == misread and b["t"] < 600:
            won = b["result"] == "L"
            b.update(result="W" if won else "L", text=f"{'WON' if won else 'LOST'} ROUND{misread}", reason="")
    match = _one_map(base)
    assert match.letters == "WLWLLWLLWLLW"
    assert not any("voltou com o placar" in n for n in match.rounds[2].notes)
    # sem as aberturas de antes do remake, não há com o que conferir: valem os banners, como antes
    base["placares"] = [s for s in base["placares"] if not (s["kind"] == "intro" and s["t"] < 600)]
    assert any("voltou com o placar 1-1" in n for n in _one_map(base).rounds[2].notes)


def test_a_misread_first_opening_does_not_count_the_round_that_was_starting():
    # uma tela leu a primeira abertura do round 3 (1-1) com um ponto a mais (1-2), e a abertura do round 4 não foi lida
    base = _data("5f_7_7_labs")
    placares = [s for s in base["placares"] if not 1270 < s["t"] < 1290]
    first = next(s for s in placares if s["kind"] == "intro" and s["t"] == 498.5)
    match = _one_map(_data("5f_7_7_labs", placares=sorted([*placares, {**first, "tile": 6, "them": 2}], key=lambda s: s["t"])))
    assert match.letters == "WLWLLWLLWLLW"


# --------------------------------------------------------------------------
# DZ ACAD 7/13 Chalet round 9: o jogo novo recria só a 2ª metade, com o placar de antes do round
# --------------------------------------------------------------------------

def _chalet(cut=None, more=(), kills=True):
    base = _data("dz_acad_7_13_chalet", kills=kills)
    scores = [s for s in base["placares"] if cut is None or not cut(s)] + list(more)
    base["placares"] = sorted(scores, key=lambda s: s["t"])
    return _one_map(base)


def _again(match):
    (new,) = [ev for ev in match.discarded if ev.redone == 9]
    return new


def test_the_round_played_again_in_the_second_half_game_has_its_own_kills_and_link(tmp_path):
    # Alguém caiu e todos saíram: o "WON ROUND 9" de 1727,5 s veio da saída, sem kill nenhuma. Lobby aos 1772 s, o jogo novo
    # abre em 2-0 (os rounds 7 e 8) aos 2081 s, e o round de verdade acaba aos 2324 s.
    match = _chalet()
    assert match.letters == "LLWWWWWWWWWL" and match.remake
    r9, r10 = match.rounds[8:10]
    assert _again(match).replayed and _again(match).t_start == 2324.0 and r9.t_start == 1727.5
    rk = r9.kills
    assert rk.kills == {"Atom": 1, "Hotancold": 2, "Spiritz": 2} and rk.died == {"GMZ", "Spiritz"}
    assert rk.opening == ("Spiritz", "OPK") and rk.redone == 2324.0
    rows = sheet_rows([match], _source(tmp_path))
    assert rows[8].kills == (1, "FALSE", 0, "TRUE", 2, "FALSE", 2, "TRUE", 0, "FALSE")
    assert "round refeito no remake" in rows[8].kill_doubt and oficial._kills_read(oficial._round_out(rows[8], rows[8].link, 9))
    assert [row.link for row in rows[7:11]] == [LINK.format(t) for t in (1376, 2080, 2332, 2504)]
    # o round 10, sem banner nem abertura lidos, vem logo depois do refeito: a passada do feed lê do banner dele ao do 11
    assert r10.placeholder and [(ev is r10, lo, hi) for ev, _, lo, hi in KF._holes([match])] == [(True, 2325.0, 2679.5)]
    assert any(lo == 2325.0 and hi == 2679.5 for _, lo, hi in KF.reading_windows([match]))


@pytest.mark.parametrize("presence", ["o refeito sem tela lida", "sem a presença gravada"])
def test_the_round_played_again_without_its_feed_read_warns_that_the_kills_are_of_the_abandoned_one(presence, tmp_path):
    # Uma kill nossa antes de todos saírem, e o trecho do refeito sem leitura (o vídeo em tela cheia, ou a leitura de antes da
    # 0.17.15, que não gravava ``presenca``): do refeito só há as linhas que ainda estavam na tela no banner dele.
    data = _data("dz_acad_7_13_chalet", kills=True)
    kills = data["kills"]
    _copy_kill(kills, 2321.5, (0, 11, 12), 1700.0)
    for i, line in enumerate(kills["linhas"]):
        if 1735 < line["t"] < 2318:                 # (para depois do mapa: fora de qualquer round)
            line["t"] += 5000
            for obs in line["obs"] + kills["segunda_leitura"]["linhas"].get(str(i), []):
                obs[0] += 5000
    spans = kills.pop("presenca")
    if presence == "o refeito sem tela lida":
        kills["presenca"] = [[t, a, min(b, 1735.0)] for t, a, b in spans if a < 1735] + [p for p in spans if p[1] >= 2324]
    match = _one_map(data)
    rk = match.rounds[8].kills
    assert rk.kills == {"Hotancold": 1} and not rk.died and rk.redone is None and rk.abandoned == 2324.0
    row = sheet_rows([match], _source(tmp_path))[8]
    assert row.link == LINK.format(2080) and row.kill_doubt.endswith(
        "kills não lidas: o round foi jogado de novo no remake (acabou em 38:44), mas o feed dele não foi lido (estas "
        "são as da tentativa abandonada)")
    assert "kills" in oficial._round_out(row._replace(kill_doubt=KF.round_notes(match.rounds[8])[-1]), row.link, 9).unsure
    text = report.summary_text(_source(tmp_path), [match])
    assert "ou os kills são os da tentativa abandonada antes do remake" in text and "kills são os do round refeito" not in text
    assert "se o feed dele foi lido)" in text and _chalet().rounds[8].kills.abandoned is None


def test_the_link_of_the_round_played_again_does_not_need_the_kills(tmp_path):
    rows = sheet_rows([_chalet(kills=False)], _source(tmp_path))
    assert rows[8].link == LINK.format(2080) and rows[8].result == WIN


def test_the_opening_of_a_new_game_that_was_also_abandoned_is_not_the_proof():
    # O jogo recriado que abriu em 2-0 também foi largado (outro lobby depois da abertura), e do seguinte, em que o round
    # acabou, não há abertura lida: ele pode ter refeito os rounds desde o primeiro
    data = _data("dz_acad_7_13_chalet")
    data["lobbies"] = sorted(data["lobbies"] + [2150.0])
    match = _one_map(data)
    assert _again(match).t_start == 2324.0 and not _again(match).replayed and match.letters == "LLWWWWWWWWWL"


def _copy_kill(kills: dict, src: float, tiles, at: float, who: str | None = None) -> None:
    """Copia as linhas da kill nascida em ``src`` nas telas ``tiles`` para o segundo ``at``. ``who``: com o nome trocado pelo dele."""
    alt, names = kills["segunda_leitura"], KF.NAMES
    lines_ = [(str(i), x) for i, x in enumerate(kills["linhas"]) if x["t"] == src and x["tela"] in tiles]
    for i, line in [(i, x) for i, x in lines_ if i in alt["rede_media"]]:
        old = max(range(len(names)), key=alt["rede_media"][i].__getitem__)
        order = list(range(len(names)))
        if who is not None:
            order[old], order[names.index(who)] = names.index(who), old

        def moved(obs):
            return [[o[0] + at - src, o[1], *(v for n in order for v in o[2 + 4 * n:6 + 4 * n]), *o[2 + 4 * len(names):]] for o in obs]

        def net(vals):
            return [vals[n] for n in order] + [vals[n + len(names)] for n in order]

        new = len(kills["linhas"])
        kills["linhas"].append({**line, "t": at, "obs": moved(line["obs"])})
        alt["linhas"][str(new)] = moved(alt["linhas"][i])
        alt["linhas_rede"].append(new)
        alt["rede_media"][str(new)], alt["rede_todas"][str(new)] = net(alt["rede_media"][i]), net(alt["rede_todas"][i])


def test_the_round_after_the_one_played_again_is_read_with_one_more_screen_on_the_grid():
    # O round 10 dessa live, com a resposta do analista: Hotancold, Kason, Spiritz, GMZ e Atom mataram um cada, nessa ordem, e
    # ninguém nosso morreu. Nas últimas kills entrou uma tela a mais: as 4 telas de até 2330 s são 5, de outro tamanho, em
    # 2501,5 s. A leitura gravada não tem esse trecho (a passada do feed o pulava): as linhas são de outras kills da live.
    data = _data("dz_acad_7_13_chalet", kills=True)
    kills = data["kills"]
    big, small = (0, 11, 12), (6, 7, 8, 9, 10)
    _copy_kill(kills, 2321.5, big, 2440.0)
    _copy_kill(kills, 2602.5, small, 2470.0)
    _copy_kill(kills, 2636.5, small, 2478.0)
    _copy_kill(kills, 2672.0, small, 2484.0, "GMZ")
    _copy_kill(kills, 2672.0, small, 2491.0)
    kills["presenca"] += [[t, 2330.5, 2465.0] for t in big] + [[t, 2466.0, 2501.0] for t in small]
    before, match = _chalet(), _one_map(data)
    rk = match.rounds[9].kills
    assert rk.kills == dict.fromkeys(KF.NAMES, 1) and not rk.died and rk.opening == ("Hotancold", "OPK")
    assert [(e.t, e.who) for e in rk.events] == [(2440.0, "Hotancold"), (2470.0, "Kason"), (2478.0, "Spiritz"), (2484.0, "GMZ"),
                                                 (2491.0, "Atom")]
    for i in (8, 10):                       # o 9 (o refeito) e o 11 não mudam
        a, b = before.rounds[i].kills, match.rounds[i].kills
        assert (a.kills, a.died, a.opening) == (b.kills, b.died, b.opening)


def _opening_2_0(s):
    return s["kind"] == "intro" and 2050 < s["t"] < 2100


@pytest.mark.parametrize("case", ["sem a abertura", "abertura numa tela só", "o original acabou mesmo", "refeito desde o 1º round"])
def test_without_the_proof_in_the_score_the_round_was_not_played_again(case):
    first = next(s for s in DATA["dz_acad_7_13_chalet"]["placares"] if _opening_2_0(s))
    cut, more = None, []
    if case == "sem a abertura":
        cut = _opening_2_0
    elif case == "abertura numa tela só":
        cut = lambda s: _opening_2_0(s) and s["tile"] != first["tile"]     # noqa: E731
    elif case == "o original acabou mesmo":                            # a tela do round 10 depois do banner do 9
        more = [{**first, "t": 1739.0, "us": 7, "them": 2, "tile": tile} for tile in (0, 1)]
    else:                                                              # o jogo novo passou pelo placar 1-0 antes
        more = [{**first, "t": 1950.0, "us": 1, "them": 0}]
    match = _chalet(cut, more)
    assert not _again(match).replayed and match.letters == "LLWWWWWWWWWL"
    # sem a prova do placar vale a do feed: o original foi lido na ação inteira, sem kill nem morte nossa. Os 4 s que sobram
    # no começo da ação (1633,5 a 1637,5 s, sem linha nenhuma) não são falta de leitura
    assert match.rounds[8].kills.redone == 2324.0


# --------------------------------------------------------------------------
# A janela sem leitura: "?", nunca 0
# --------------------------------------------------------------------------

UNREAD_5 = "kills não lidas: nenhuma linha nossa no feed do round, que ficou sem leitura de 18:18 a 21:21"


def test_a_round_whose_window_was_not_read_has_no_zeros(tmp_path):
    # a leitura gravada pulou de 910,5 a 1288 s (a janela de então acabava no banner falso)
    maps = readings.replay(_data("ssg_17_8_kafe", kills=True))
    (match,) = maps
    # (as linhas do feed guardadas no teste vão até o round 6)
    assert [ev.round_no for ev in match.rounds[:6] if ev.kills.not_read] == [5]
    r5 = match.rounds[4]
    assert r5.kills.unread == [(1098.0, 1281.0)]
    assert kill_doubt(r5) == UNREAD_5 and "o feed não foi lido, ou quase nada dele):" in summary_text(_source(tmp_path), maps)
    rows = sheet_rows(maps, _source(tmp_path))
    assert rows[4].kills == ("?", "") * 5 and (rows[4].op_name, rows[4].op_kind) == ("", "")
    assert sum(match.rounds[5].kills.kills.values()) == 5 and "?" not in rows[5].kills
    assert round_kills(match)[5] is None and round_kills(match)[6] is not None
    assert "Atom ?" in r5.kills.text()
    out = oficial._round_out(rows[4], rows[4].link, 5)
    assert "kills" in out.unsure and not oficial._kills_read(out)
    assert out.op is None and out.url == LINK.format(1071)


def test_the_window_read_by_the_new_analysis_counts_as_usual():
    data = _data("ssg_17_8_kafe", kills=True)
    data["kills"]["presenca"].append([data["kills"]["telas"][0]["tela"], 1068.0, 1282.0])
    (match,) = readings.replay(data)
    assert not match.rounds[4].kills.not_read
    assert kill_doubt(match.rounds[4]).startswith("round ganho por eliminação com 0 kills (faltam 5")
    # o round 7 acabou pela bomba, e o teste não guarda as linhas dele: jogado e sem nada nosso, faltou leitura
    assert match.rounds[6].cause == "objetivo" and match.rounds[6].kills.not_read
    assert kill_doubt(match.rounds[6]) == "kills não lidas: nenhuma linha nossa no feed do round"


@pytest.mark.parametrize("unread, seen, expected", [
    ([(100.0, 200.0)], {}, True),
    ([(100.0, 120.0), (180.0, 200.0)], {}, True),                        # a parte lida não mostrou nada nosso
    ([(110.0, 116.0)], {}, True),                                        # (uma linha inteira cabe aí)
    ([(110.0, 114.0)], {}, False),
    ([(-300.0, -41.0)], {}, False),                                      # antes da ação: a espera do round 1
    ([], {}, False),
    ([], {"cause": "kills"}, False),                                     # o adversário pode ter saído do jogo ...
    ([], {"cause": "objetivo"}, True),                                   # ... mas aí não há bomba nem tempo esgotado
    ([], {"cause": "tempo"}, True),
    ([], {"cause": "objetivo", "weak": True}, False),
    ([], {"cause": "objetivo", "kills": {"Atom": 1}}, False),
    ([], {"start_missing": True}, True),                                 # o começo do round não está no vídeo
    ([(100.0, 200.0)], {"kills": {"Atom": 1}}, False),
    ([(100.0, 200.0)], {"events": [KF.FeedEvent(150.0, "morte", "Atom", 2, 0, {})]}, False),
    ([(100.0, 200.0)], {"icon_deaths": [("Atom", 150.0)]}, False),
    ([(100.0, 200.0)], {"died": {"Atom"}, "wiped": ["Atom"]}, True),     # (a morte que só o placar deu)
])
def test_when_a_round_was_not_read(unread, seen, expected):
    ev = missing_round(1, 1, 200.0)
    ev.cause, ev.cause_weak = seen.get("cause"), seen.get("weak", False)
    ev.kills = KF.RoundKills(**{k: v for k, v in seen.items() if k not in ("cause", "weak")})
    assert KF._not_read(ev, unread, 200.0) is expected


def test_the_objective_of_a_round_whose_end_was_not_read_is_blank(tmp_path):
    # sem o motivo do banner nem o ícone do placar, só a barra de cima (a passada do Objetivo) diria que ninguém plantou, e ela
    # não foi lida no round: vazio, e não FALSE (SSG 17/8 Bank round 1)
    def row(*read):
        data = _data("ssg_17_8_kafe", kills=True)
        data["kills"].update(objetivo=[], desarme=[], dono=None)
        data["kills"]["presenca"] += [[data["kills"]["telas"][0]["tela"], *span] for span in read]
        for b in data["banners"]:
            b["reason"] = ""
        for s in data["placares"]:
            s.pop("causas", None)
        maps = readings.replay(data)
        assert maps[0].rounds[4].kills.not_read
        return sheet_rows(maps, _source(tmp_path))[4]

    assert row().obj == () and row().kills == ("?", "") * 5
    assert row((1068.0, 1230.0)).obj == ()                    # os últimos 45 s sem leitura: o plant pode ser desse trecho
    assert row((1230.0, 1282.0)).obj == ("FALSE",) * 5        # lidos: a bomba plantada antes ainda estaria na barra


@pytest.mark.parametrize("result", ["W", "L"])
def test_a_recording_that_starts_in_the_middle_of_an_unread_round_has_no_zeros(tmp_path, result):
    # a gravação começa aos 1100 s, com o round 5 andando, e o feed só foi lido a partir do round 6
    data = _data("ssg_17_8_kafe", kills=True, inicio=1100.0)
    if result == "L":
        data = _lost_round_5(data)
    data["placares"] = [s for s in data["placares"] if s["t"] >= 1281]
    for key in ("banners", "revelacoes"):
        data[key] = [x for x in data[key] if x["t"] >= 1100]
    data["lobbies"] = [t for t in data["lobbies"] if t >= 1100]
    maps = readings.replay(data)
    r5 = maps[0].rounds[4]
    assert (r5.result, r5.kills.start_missing, r5.kills.not_read) == (result, True, True)
    assert kill_doubt(r5).startswith("kills não lidas: ") and kill_doubt(r5).endswith(" e o começo do round não está no vídeo")
    row = sheet_rows(maps, _source(tmp_path))[4]
    assert row.kills == ("?", "TRUE" if result == "L" else "") * 5
    assert "kills" in oficial._round_out(row, row.link, 5).unsure
    # na live de uma tela só (sem os trechos lidos gravados) também
    alone = readings.replay({**data, "kills": None})
    KF.decide(alone, [ln for ln in KF.from_readings(data["kills"]) if ln.birth > 1282], single=True)
    assert alone[0].rounds[4].kills.not_read and not alone[0].rounds[5].kills.not_read


def test_the_first_round_of_the_map_with_its_action_not_read_has_no_zeros(tmp_path):
    # o começo do round 1 não é conhecido, e a janela dele (420 s) pega a espera pelos jogadores: lida até 556 s, e os 170 s
    # antes do banner não
    data = _data("ssg_17_8_kafe", kills=True)
    for item in (*data["banners"], *data["placares"], *data["revelacoes"], *data["kills"]["linhas"]):
        item["t"] += 600
    data["lobbies"] = [t + 600 for t in data["lobbies"]]
    data["kills"]["presenca"] = [[t, a + 600, b + 600] for t, a, b in data["kills"]["presenca"] if a > 200] + [
        [data["kills"]["telas"][0]["tela"], 300.0, 556.0]]
    maps = readings.replay(data)
    r1 = maps[0].rounds[0]
    assert r1.result == LOSS and _window(maps, r1) == (306.0, 727.0)
    assert kill_doubt(r1) == "kills não lidas: nenhuma linha nossa no feed do round, que ficou sem leitura de 9:16 a 12:06"
    row = sheet_rows(maps, _source(tmp_path))[0]
    assert row.kills == ("?", "TRUE") * 5
    assert "kills" in oficial._round_out(row, row.link, 1).unsure


def test_the_tab_gives_the_kills_that_the_feed_did_not(monkeypatch):
    from r6rounds import tabkd

    maps = readings.replay(_data("ssg_17_8_kafe", kills=True))
    r5 = maps[0].rounds[4]
    kills = {}
    monkeypatch.setattr(tabkd, "round_deltas", lambda maps, tab: {
        id(r5): {"kills": kills, "died": [], "mortes_deles": 5, "t": 1283.0, "seguinte": False, "inicio": False}})
    assert r5.kills.not_read
    kills.update(Atom=2, GMZ=1)                                # (3 kills não fecham o round ganho por eliminação)
    tabkd.apply(maps, {})
    assert r5.kills.not_read
    kills.update(GMZ=3)
    tabkd.apply(maps, {})
    assert not r5.kills.not_read and r5.kills.kills == kills and "?" not in r5.kills.text()


def test_the_tab_that_shows_no_kills_makes_them_zero(monkeypatch):
    from r6rounds import tabkd

    maps = readings.replay(_lost_round_5(_data("ssg_17_8_kafe", kills=True)))
    r5 = maps[0].rounds[4]
    monkeypatch.setattr(tabkd, "round_deltas", lambda maps, tab: {
        id(r5): {"kills": {}, "died": [], "mortes_deles": 0, "t": 1283.0, "seguinte": False, "inicio": False}})
    assert r5.result == LOSS and r5.kills.not_read
    tabkd.apply(maps, {})
    assert not r5.kills.not_read and kill_doubt(r5) == ""


def test_the_unread_round_is_checked_as_not_read_in_the_general_sheet(tmp_path):
    # as planilhas gerais releem a de cada live, e o "?" do round não lido não é número (``report.with_kill_marks``)
    import datetime as dt

    from r6rounds.answers import MISS, KillKey, KillRound
    from r6rounds.report import combined_rows, write_outputs

    folder = tmp_path / "resultados" / "vs SSG_dQw4w9WgXcQ"
    write_outputs(_source(folder), readings.replay(_data("ssg_17_8_kafe", kills=True)), folder)
    key = KillKey("SSG", dt.date(2026, 8, 17), "Kafe", {
        5: KillRound(kills={"Atom": 2, "GMZ": 3}, died={"Atom"}, opening=("Atom", "OPK")),
        6: KillRound(kills={"Atom": 5}, died=set(), opening=None)})
    rows = combined_rows(tmp_path / "resultados", None, None, [key])
    assert [r.round for r in rows] == list(range(1, 13)) and rows[4].kills == ("?", "") * 5
    assert rows[4].kill_check.startswith(MISS) and "não lido" in rows[4].kill_check
    assert rows[5].kill_check and "não lido" not in rows[5].kill_check


def test_the_deaths_of_the_wiped_team_stay_in_the_unread_round():
    from r6rounds.report import kill_values
    from r6rounds.rounds import RoundEvent

    ev = RoundEvent(200.0, 201.0, 3, LOSS, "texto", 0.9)
    ev.kills = KF.RoundKills(died={"Atom", "Kason"}, unread=[(100.0, 200.0)], not_read=True)
    values = kill_values(ev)
    assert values[::2] == ("?",) * 5 and sum(v == "TRUE" for v in values[1::2]) == 2 and "FALSE" not in values
