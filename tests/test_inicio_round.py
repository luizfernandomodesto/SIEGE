"""O começo de cada round (``inicio_round``) e a coluna "Link do round" da planilha.

Os vídeos são inventados: só importa quando cada coisa aparece (banner, tela "ROUND N", revelação dos
bans, lobby). O link tem que cair no começo do round ou um pouco antes, nunca depois."""

import csv
from pathlib import Path

import pytest

from r6rounds import inicio_round, readings
from r6rounds.inicio_round import (
    AFTER_BANNER_S, AFTER_BANNER_START_S, BEFORE_SCREEN_S, LONGEST_FIRST_S, LONGEST_ROUND_S, REVEAL_NEW_GAME_S,
    REVEAL_S, SECOND_REVEAL_S, folder_links, map_links, round_starts,
)
from r6rounds.report import (
    SHEET_COLUMNS, SHEET_FILE, SHEET_HEADER, SheetRow, combined_rows, read_sheet, sheet_rows, write_outputs,
)
from r6rounds.reveal import Reveal
from r6rounds.rounds import MatchMap, RoundEvent, ScoreObs
from r6rounds.video import VideoSource

VIDEO = "abcDEF_123-"
LIVES = Path(__file__).parent / "lives_reais"


def _round(n, t, **more):
    """O round ``n`` com o banner em ``t`` (None = banner não achado)."""
    if t is None:
        return RoundEvent(0.0, 0.0, n, "W", "placar", 0.5, placeholder=True, **more)
    return RoundEvent(t, t + 2.0, n, "W", "texto", 0.9, **more)


def _match(banners, *, number=1, name="Villa", screens=(), lobbies=(), reveals=(), zeros=(), **more):
    """Um mapa: os banners na ordem dos rounds, as telas "ROUND N" (N, segundo), os lobbies, as revelações
    (segundo, nosso, deles) e as leituras do placar em 0 a 0."""
    scores = [ScoreObs(t + d, 0, 0, tile=tile, kind="intro") for _, t in screens for d, tile in ((0.0, 0), (0.5, 1))]
    scores += [ScoreObs(t, 0, 0) for t in zeros]
    shown = [Reveal(t + d, d, ours, "def", theirs, "atk") for t, ours, theirs in reveals for d in range(3)]
    return MatchMap(number, [_round(n, t) for n, t in enumerate(banners, start=1)], name,
                    intro_rounds={n for n, _ in screens}, intro_times={n: t + 0.5 for n, t in screens},
                    scores=scores, lobbies=list(lobbies), reveals=shown, **more)


def _source(video_id=VIDEO, title="SR 6/22"):
    return VideoSource(path=Path("v.mp4"), title=title, video_id=video_id, date="2025-06-22")


# --------------------------------------------------------------------------
# Rounds 2 em diante
# --------------------------------------------------------------------------

def test_the_round_starts_one_second_before_its_screen():
    match = _match([300.0, 520.0, 760.0], screens=[(2, 313.0), (3, 533.0)])
    starts = round_starts(match, 0.0)
    # (a primeira leitura da tela, e não a última)
    assert starts[2] == 313.0 - BEFORE_SCREEN_S and starts[3] == 533.0 - BEFORE_SCREEN_S


def test_without_the_screen_the_round_starts_after_the_previous_banner():
    starts = round_starts(_match([300.0, 520.0]), 0.0)
    assert starts[2] == 302.0 + AFTER_BANNER_S


def test_a_late_reading_of_the_same_screen_does_not_move_the_start():
    """A tela do round lida de novo dentro do round (replay, tela atrasada na grade): vale a primeira vez."""
    match = _match([300.0, 560.0], screens=[(2, 313.0)])
    match.scores.append(ScoreObs(333.0, 1, 0, kind="intro"))
    match.intro_times[2] = 333.0
    assert round_starts(match, 0.0)[2] == 313.0 - BEFORE_SCREEN_S


def test_round_without_banner_starts_after_the_previous_one_and_before_the_next():
    match = _match([300.0, None, 900.0])
    starts = round_starts(match, 0.0)
    assert starts[2] == 302.0 + AFTER_BANNER_S
    assert starts[3] == 900.0 - LONGEST_ROUND_S
    # a tela do round seguinte logo depois do banner anterior: o round sem banner não cabe depois dela
    match = _match([300.0, None, 900.0], screens=[(3, 306.0)])
    assert round_starts(match, 0.0) == {1: 0.0, 2: 306.0 - BEFORE_SCREEN_S, 3: 306.0 - BEFORE_SCREEN_S}


def test_the_ban_phase_of_another_round_is_not_the_start():
    """Sem o banner do round 10, a fase de ban vista antes do banner do 11 é a do 10."""
    match = _match([300.0 * n for n in range(1, 10)] + [None, 3250.0], reveals=[(2745.0, "MIR", "ACE")])
    assert round_starts(match, 0.0)[11] == 3250.0 - LONGEST_ROUND_S


def test_the_ban_phase_gives_the_start_of_the_round_after_a_pause():
    """Round 4 com uma pausa longa antes dele e a tela não lida: a revelação diz quando ele começou."""
    match = _match([300.0, 520.0, 740.0, 1600.0], reveals=[(1400.0, "MIR", "ACE")])
    assert round_starts(match, 0.0)[4] == 1400.0 - REVEAL_S


# --------------------------------------------------------------------------
# Round 1
# --------------------------------------------------------------------------

def test_round_1_starts_before_the_first_ban_reveal():
    match = _match([500.0], reveals=[(260.0, "MIR", "ACE"), (283.0, "KAI", "THE")])
    assert round_starts(match, 100.0)[1] == 260.0 - REVEAL_NEW_GAME_S


def test_round_1_with_one_reveal_only_goes_further_back():
    """São duas revelações no round 1: a única vista pode ser a segunda."""
    match = _match([500.0], reveals=[(283.0, "KAI", "THE")])
    assert round_starts(match, 100.0)[1] == 283.0 - REVEAL_NEW_GAME_S - SECOND_REVEAL_S


def test_round_1_ignores_a_reveal_that_never_leaves_the_screen():
    match = _match([500.0], reveals=[(260.0, "MIR", "ACE"), (283.0, "KAI", "THE")])
    match.reveals += [Reveal(110.0 + 5 * i, 7, "SOL", "def", "HIB", "atk") for i in range(70)]
    assert round_starts(match, 100.0)[1] == 260.0 - REVEAL_NEW_GAME_S


def test_round_1_uses_the_bans_of_the_game_that_was_played():
    """Partida aberta, desfeita na fase de ban e criada de novo: o começo é o da segunda, com ou sem o
    lobby visto no meio."""
    both = [(260.0, "MIR", "ACE"), (283.0, "KAI", "THE"), (560.0, "MIR", "IQ"), (583.0, "KAI", "ZOF")]
    for lobbies in ([], [420.0]):
        match = _match([800.0], reveals=both, lobbies=lobbies)
        assert round_starts(match, 100.0)[1] == 560.0 - REVEAL_NEW_GAME_S


def test_round_1_never_starts_before_the_previous_map_nor_the_lobby():
    match = _match([3500.0], reveals=[(3260.0, "MIR", "ACE"), (3283.0, "KAI", "THE")])
    assert round_starts(match, 3250.0)[1] == 3250.0
    # sem os bans: o que um primeiro round dura no máximo, depois do mapa anterior e do último lobby
    match = _match([3500.0])
    assert round_starts(match, 2000.0)[1] == 3500.0 - LONGEST_FIRST_S
    assert round_starts(match, 3300.0)[1] == 3300.0
    assert round_starts(_match([3500.0], lobbies=[2100.0, 3200.0]), 2000.0)[1] == 3200.0


def test_round_1_starts_before_the_first_empty_scoreboard():
    match = _match([3500.0], zeros=[3000.0, 3200.0])
    assert round_starts(match, 2000.0)[1] == 3000.0 - REVEAL_NEW_GAME_S


def test_recording_that_started_with_round_1_running():
    """O primeiro banner logo no começo do vídeo, sem ban nem lobby: o link é o do começo do vídeo."""
    assert round_starts(_match([470.0, 700.0]), 0.0) == {1: 0.0, 2: 472.0 + AFTER_BANNER_S}
    assert round_starts(_match([40.0]), 0.0)[1] == 0.0


def test_rounds_before_the_recording_have_no_start():
    match = _match([None, None, 150.0, 380.0], screens=[(4, 163.0)])
    for ev in match.rounds[:2]:
        ev.before_recording = True
    assert round_starts(match, 0.0) == {3: 0.0, 4: 163.0 - BEFORE_SCREEN_S}


# --------------------------------------------------------------------------
# Remake e mapa repetido
# --------------------------------------------------------------------------

def test_remake_uses_the_screen_of_the_round_that_counted():
    """O round 3 começou, a partida caiu e foi recriada: vale a segunda tela, depois do lobby (mesmo com a
    numeração do jogo novo, que não entra no ``intro_times`` do round)."""
    match = _match([300.0, 520.0, 1100.0], screens=[(2, 313.0), (3, 533.0)], lobbies=[650.0], remake=True)
    match.scores += [ScoreObs(900.0 + d, 0, 0, kind="intro") for d in (0.0, 0.5)]
    assert round_starts(match, 0.0)[3] == 900.0 - BEFORE_SCREEN_S


def test_remake_seen_without_the_lobby_uses_the_last_screen():
    match = _match([300.0, 720.0], screens=[(2, 500.0)], remake=True)
    match.scores += [ScoreObs(313.0, 1, 0, kind="intro")]        # a do round abandonado
    assert round_starts(match, 0.0)[2] == 500.0 - BEFORE_SCREEN_S


def test_remake_that_restarted_from_round_1_is_like_a_new_game():
    """Recriada do zero (o round 3 da planilha é o round 1 do jogo novo, sem a tela "ROUND N")."""
    more = dict(screens=[(2, 313.0), (3, 533.0)], lobbies=[650.0], remake=True)
    match = _match([300.0, 520.0, 1200.0], reveals=[(900.0, "MIR", "ACE"), (922.0, "KAI", "THE")], **more)
    assert round_starts(match, 0.0)[3] == 900.0 - REVEAL_NEW_GAME_S
    assert round_starts(_match([300.0, 520.0, 1200.0], **more), 0.0)[3] == 1200.0 - LONGEST_FIRST_S
    # nunca antes do lobby
    assert round_starts(_match([300.0, 520.0, 900.0], **more), 0.0)[3] == 650.0


@pytest.mark.parametrize("more, start", [
    ({"screens": [(4, 1333.0)]}, 1100.0 - BEFORE_SCREEN_S),                                 # a tela de abertura do refeito
    ({"reveals": [(1105.0, "MIR", "ACE"), (1127.0, "KAI", "THE")]}, 1105.0 - REVEAL_NEW_GAME_S),    # ... ou a fase de ban
    ({}, 1050.0),                                                                           # ... ou, sem elas, o lobby
])
def test_the_round_with_the_kills_of_the_one_played_again_has_its_link_too(more, start):
    """O round 3 acabou na saída dos adversários e foi jogado de novo no jogo recriado, com o mesmo resultado
    (``killfeed._from_redone``): "se o round foi refeito, nada dele conta", e o link é o do refeito, depois do lobby. Os
    outros rounds ficam como estavam. Sem as kills do refeito (o original teve duelo), o link é o do original."""
    from r6rounds.killfeed import RoundKills

    match = _match([300.0, 520.0, 562.0, 1600.0], lobbies=[600.0, 1050.0], remake=True, **more)
    match.scores += [ScoreObs(t, 2, 0, kind="intro") for t in (533.0, *((1100.0, 1101.0) if "screens" in more else ()))]
    match.intro_times[3] = 533.0
    again = _round(1, 1320.0)
    again.redone, match.discarded = 3, [again]
    before = round_starts(match, 0.0)
    assert before[3] == 533.0 - BEFORE_SCREEN_S
    match.rounds[2].kills = RoundKills()
    assert round_starts(match, 0.0) == before
    match.rounds[2].kills = RoundKills(redone=1320.0)
    after = round_starts(match, 0.0)
    assert after[3] == start and [after[n] for n in (1, 2)] == [before[n] for n in (1, 2)]
    assert after[4] == (1333.0 - BEFORE_SCREEN_S if "screens" in more else 1322.0 + AFTER_BANNER_S)
    assert match.rounds[2].t_start == 562.0 and match.discarded == [again]                 # o mapa não muda


def test_links_of_each_map_even_when_the_map_repeats():
    maps = [_match([300.0, 520.0], number=1, name="Villa"),
            _match([1400.0, 1700.0], number=2, name="Bank"),
            _match([2900.0, 3100.0], number=3, name="Villa", screens=[(2, 2913.0)])]
    links = map_links(maps, _source())
    assert list(links) == [(1, 1), (1, 2), (2, 1), (2, 2), (3, 1), (3, 2)]
    link = "https://www.youtube.com/watch?v=" + VIDEO + "&t={}s"
    assert links[1, 1] == link.format(0) and links[1, 2] == link.format(310)
    assert links[2, 1] == link.format(1040) and links[3, 1] == link.format(2540)
    assert links[3, 2] == link.format(2912)
    # o fim do mapa anterior segura o começo do seguinte
    maps[2].rounds[0].t_start = 1900.0
    assert map_links(maps, _source())[3, 1] == link.format(1702)


def test_the_round_played_again_also_ends_the_map():
    """O último round do mapa foi jogado de novo no remake: o mapa seguinte começa depois do banner do refeito, com as kills
    dele valendo ou não. O descartado que não é um refeito (uma live assistida no fim) não conta."""
    maps = [_match([300.0, 520.0], number=1, name="Villa"), _match([1240.0, 1500.0], number=2, name="Bank")]
    again = _round(1, 1000.0)
    maps[0].discarded = [again]
    link = "https://www.youtube.com/watch?v=" + VIDEO + "&t={}s"
    before = map_links(maps, _source())
    assert before[2, 1] == link.format(1240 - int(LONGEST_FIRST_S))
    again.redone = 2
    after = map_links(maps, _source())
    assert after[2, 1] == link.format(1002)
    assert {k: v for k, v in after.items() if k != (2, 1)} == {k: v for k, v in before.items() if k != (2, 1)}


def test_no_link_without_youtube_or_before_the_recording():
    match = _match([None, 150.0])
    match.rounds[0].before_recording = True
    assert map_links([match], _source())[1, 1] == ""
    assert map_links([match], _source())[1, 2].endswith("&t=0s")
    assert set(map_links([match], _source(video_id=None)).values()) == {""}
    assert set(map_links([match], None).values()) == {""}


# --------------------------------------------------------------------------
# A coluna da planilha
# --------------------------------------------------------------------------

def test_the_link_comes_after_the_bomb_in_the_sheet(tmp_path):
    # (depois dele, só os personagens da 0.17.53)
    assert SHEET_HEADER[-8:-5] == ("Conferir kills", "Bomb", "Link do round")
    assert SheetRow._fields[-2] == "link" and SheetRow._field_defaults["link"] == ""
    maps = [_match([300.0, 520.0], screens=[(2, 313.0)]), _match([1400.0], number=2, name="Bank")]
    expected = [f"https://www.youtube.com/watch?v={VIDEO}&t={t}s" for t in (0, 312, 1040)]
    assert [r.link for r in sheet_rows(maps, _source())] == expected
    out = write_outputs(_source(), maps, tmp_path / "res" / f"SR_6_22_{VIDEO}")
    assert [r.link for r in read_sheet(out / SHEET_FILE)] == expected
    assert [r.link for r in combined_rows(tmp_path / "res")] == expected


def test_a_sheet_without_the_column_still_reads(tmp_path, monkeypatch):
    """Planilha feita por uma versão de antes: as mesmas linhas, com o link vazio."""
    from r6rounds import report

    maps = [_match([300.0, 520.0])]
    old = tuple(c for c in SHEET_COLUMNS if c[1] != "link")
    monkeypatch.setattr(report, "SHEET_COLUMNS", old)
    monkeypatch.setattr(report, "SHEET_HEADER", tuple(title for title, _, _ in old))
    report.write_sheet(maps, tmp_path / SHEET_FILE, _source())
    monkeypatch.undo()
    rows = read_sheet(tmp_path / SHEET_FILE)
    assert [(r.round, r.map, r.result, r.link) for r in rows] == [(1, "Villa", "W", ""), (2, "Villa", "W", "")]


# --------------------------------------------------------------------------
# Pastas de versões antigas
# --------------------------------------------------------------------------

def _folder(tmp_path, maps, name=f"SR_6_22_{VIDEO}"):
    return write_outputs(_source(), maps, tmp_path / name)


def _seconds(links):
    return {key: int(link.split("&t=")[1][:-1]) for key, link in links.items()}


def test_folder_links_from_the_rounds_csv(tmp_path):
    maps = [_match([300.0, 520.0, None, 1000.0]),
            _match([1800.0, 2000.0], number=2, name="Nighthaven Labs"),
            _match([2100.0], number=3, name=None)]
    folder = _folder(tmp_path, maps)
    (folder / SHEET_FILE).unlink()
    assert _seconds(folder_links(folder)) == {
        ("Villa", 1): 0, ("Villa", 2): 300 + AFTER_BANNER_START_S, ("Villa", 3): 520 + AFTER_BANNER_START_S,
        ("Villa", 4): 1000 - LONGEST_ROUND_S,
        ("Labs", 1): 1800 - LONGEST_FIRST_S, ("Labs", 2): 1800 + AFTER_BANNER_START_S,
        ("Mapa 3", 1): 2000}                    # nunca antes do fim do mapa anterior
    assert all(f"watch?v={VIDEO}&t=" in link for link in folder_links(folder).values())


def test_folder_links_leave_out_what_is_not_in_the_video(tmp_path):
    maps = [_match([None, 150.0, 400.0])]
    maps[0].rounds[0].before_recording = True
    maps[0].rounds[0].notes.append("a gravação começou depois do início da partida")
    maps[0].discarded = [_round(3, 390.0)]
    assert _seconds(folder_links(_folder(tmp_path, maps))) == {
        ("Villa", 2): 0, ("Villa", 3): 150 + AFTER_BANNER_START_S}


def test_folder_links_of_an_old_version_that_did_not_know_the_recording_started_late(tmp_path, monkeypatch):
    """CAG 12/4 "STATS 2" (0.17.32): o vídeo começa no fim do round 5, e os rounds 1 a 4 saíam com o link em 0:00."""
    import r6rounds.inicio_round as module

    folder = _folder(tmp_path, [_match([None, None, 168.0, 441.0])])
    seen = _match([None, None, 168.0, 441.0])
    seen.rounds[0].before_recording = seen.rounds[1].before_recording = True
    monkeypatch.setattr(readings, "replay", lambda _: [seen])
    monkeypatch.setattr(readings, "load", lambda _: {})
    (folder / readings.FILE).write_bytes(b"x")
    got = _seconds(module.folder_links(folder))
    assert set(got) == {("Villa", 3), ("Villa", 4)} and got["Villa", 3] == 0


def test_folder_links_after_a_remake_wait_for_the_lobby(tmp_path):
    maps = [_match([300.0, 520.0, 1200.0], remake=True)]
    maps[0].rounds[2].notes.append("REMAKE: a partida foi recriada aqui (lobby no vídeo em 0:16:40)")
    assert _seconds(folder_links(_folder(tmp_path, maps)))["Villa", 3] == 1000


def test_folder_links_skip_the_map_that_repeats(tmp_path):
    """Pelo nome não dá para saber de qual das duas partidas é o round."""
    maps = [_match([300.0]), _match([1400.0], number=2, name="Bank"), _match([2900.0], number=3)]
    assert set(folder_links(_folder(tmp_path, maps))) == {("Bank", 1)}


def test_folder_links_without_youtube_or_without_files(tmp_path):
    folder = write_outputs(_source(video_id=None), [_match([300.0])], tmp_path / "uma_gravacao_do_computador")
    assert folder_links(folder) == {}
    (tmp_path / f"vazia_{VIDEO}").mkdir()
    assert folder_links(tmp_path / f"vazia_{VIDEO}") == {}


def test_folder_links_survive_broken_readings(tmp_path):
    folder = _folder(tmp_path, [_match([300.0, 520.0])])
    before = folder_links(folder)
    (folder / readings.FILE).write_bytes(b"isto nao e um gzip")
    assert folder_links(folder) == before and len(before) == 2


# --------------------------------------------------------------------------
# Leituras de lives de verdade
# --------------------------------------------------------------------------

@pytest.mark.parametrize("case", ["faze_11_4", "jj_12_11", "cag_12_4_stats"])
def test_real_readings_give_every_round_a_start_in_order(case, tmp_path):
    """Todo round do vídeo tem começo, na ordem, antes do banner dele e na tela "ROUND N" quando ela foi lida;
    e a pasta antiga (com as leituras gravadas) dá os mesmos links."""
    import gzip
    import json

    path = LIVES / f"{case}.json.gz"
    data = json.loads(gzip.decompress(path.read_bytes()))
    data["kills"] = None
    maps = readings.replay(data)
    last, banner, seen = 0.0, 0.0, 0
    for match, starts in inicio_round._all_starts(maps):
        assert set(starts) == {n for n, ev in enumerate(match.rounds, start=1) if not ev.before_recording}
        for n, start in starts.items():
            ev = match.rounds[n - 1]
            assert start >= last, (match.name, n)
            assert ev.placeholder or start < ev.t_start - 60, (match.name, n)
            screens = [o.t for o in match.scores
                       if o.kind == "intro" and banner < o.t <= match.intro_times.get(n, -1.0)]
            if screens and not match.remake:
                assert start == min(screens) - BEFORE_SCREEN_S, (match.name, n)
                seen += 1
            last, banner = start, banner if ev.placeholder else ev.t_end
    assert seen >= 9        # (a conta de cima foi mesmo feita)
    folder = tmp_path / f"live_{VIDEO}"
    write_outputs(_source(), maps, folder)
    (folder / readings.FILE).write_bytes(path.read_bytes())
    from r6rounds.report import sheet_map_name

    names = {m.number: sheet_map_name(m.name) for m in maps}
    assert folder_links(folder) == {(names[number], n): link
                                    for (number, n), link in map_links(maps, _source()).items() if link}


def test_the_links_change_no_result():
    """Os campos novos do mapa são só informação: guardados na montagem, sem mudar a decisão."""
    import gzip
    import json

    data = json.loads(gzip.decompress((LIVES / "faze_11_4.json.gz").read_bytes()))
    data["kills"] = None
    maps = readings.replay(data)
    before = [(m.name, m.letters, [ev.t_start for ev in m.rounds]) for m in maps]
    map_links(maps, _source())
    assert [(m.name, m.letters, [ev.t_start for ev in m.rounds]) for m in maps] == before
    assert all(m.lobbies == [float(t) for t in data.get("lobbies") or []] for m in maps)


def test_the_csv_of_the_folder_has_the_columns_used_here(tmp_path):
    folder = _folder(tmp_path, [_match([300.0])])
    with open(folder / "rounds.csv", newline="", encoding="utf-8-sig") as fh:
        row = next(csv.DictReader(fh, delimiter=";"))
    assert {"mapa", "nome_mapa", "round", "segundos", "link", "observacoes"} <= set(row)
