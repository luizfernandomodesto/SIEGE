"""Round de resultado fixado pelo analista para uma live (``video.ROUND_FIXES``).

Shopify 6/4, Bank: o vídeo mostra "WON ROUND 12" (8x4), o programa lê isso certo, e o resultado
que vale, o da planilha do time, é derrota (7x5). O analista pediu a exceção só para esse vídeo:
a letra sai L, o placar final 7x5, e a conferência com os gabaritos para de acusar erro. A troca
é feita com a análise pronta (nenhuma decisão dela muda) e também vale, na planilha geral, para a
análise feita antes de a live entrar na lista.
"""

import csv
import datetime as dt

import pytest

from test_answers import _ban_sheet, _maps
from test_links import _xlsx

from r6rounds import job
from r6rounds.answers import HIT, combine, compare, read_answer_file
from r6rounds.bans import MapBans
from r6rounds.killfeed import FeedEvent, RoundKills
from r6rounds.report import (
    FIXED_NOTE, apply_ban_fixes, apply_kill_fixes, apply_objective_fixes, apply_opening_fixes, apply_round_fixes,
    combined_rows, kill_doubt, needs_review, read_sheet, write_outputs, write_sheet,
)
from r6rounds.video import (
    BAN_FIXES, KILL_FIXES, OBJECTIVE_FIXES, OPENING_FIXES, ROUND_FIXES, VideoSource, ban_fixes, kill_fixes,
    objective_fixes, opening_fixes, round_fixes,
)

SHOPIFY = "Isws61l1emk"
FOLDER = f"Shopify_6_4_{SHOPIFY}"
BANK_VIDEO = "WLLWWWLWWWLW"       # o que o vídeo mostra (8x4)
BANK_FIXED = "WLLWWWLWWWLL"       # o que vale (7x5)
BORDER = "LWWLLWLWLWLW"
NOTE = "resultado fixado pelo analista para esta live: L (o vídeo mostra W)"


def _source(tmp_path, video_id=SHOPIFY):
    return VideoSource(path=tmp_path / "v.mp4", title="Shopify 6/4", video_id=video_id, date="2026-06-04")


def _video_maps():
    """Os mapas como a análise os dá (o Bank com o W do vídeo no round 12, placar 8-4). O round
    12 do Bank fica sem a confirmação do placar, como no vídeo de verdade: assim é só a
    observação da exceção contar como informação que o tira do "Conferir manualmente" (com o
    placar confirmado, o teste passava sem testar isso: achado da revisão da 0.17.11)."""
    maps = _maps((BORDER, "Border"), (BANK_VIDEO, "Bank"))
    for match in maps:
        us = them = 0
        for ev in match.rounds:
            us, them = us + (ev.result == "W"), them + (ev.result == "L")
            ev.score_after, ev.score_checked = (us, them), not (match.name == "Bank" and ev.round_no == 12)
    return maps


def _answers(tmp_path):
    """Gabaritos inventados no modelo do analista: W/L por round e a Homepage com o RESULT."""
    cells = [("A1", "Team Name", "s", None), ("B1", "Round Number", "s", None), ("C1", "Mapa", "s", None),
             ("D1", "W OR L", "s", None), ("E1", "Date", "s", None)]
    row = 2
    for mapa, letters in (("Border", BORDER), ("Bank", BANK_FIXED)):
        for n, letter in enumerate(letters, start=1):
            cells += [(f"A{row}", "Shopify", "s", None), (f"B{row}", str(n), "n", None), (f"C{row}", mapa, "s", None),
                      (f"D{row}", letter, "s", None), (f"E{row}", "06/04/26", "s", None)]
            row += 1
    _xlsx(tmp_path / "wl.xlsx", [("Dados das Taticas", cells)])
    day = dt.date(2026, 6, 4)
    _ban_sheet(tmp_path / "home.xlsx", [(day, "Shopify", "Border", [""] * 12, "6x6"),
                                        (day, "Shopify", "Bank", [""] * 12, "7x5")])
    return combine([read_answer_file(tmp_path / "wl.xlsx"), read_answer_file(tmp_path / "home.xlsx")])


def test_the_list_has_only_the_shopify_round():
    assert ROUND_FIXES == {SHOPIFY: {("Bank", 12): "L"}}
    assert round_fixes(SHOPIFY) == round_fixes(FOLDER) == {("Bank", 12): "L"}
    for other in ("3fws9JLWGSY", "Shopify_6_4", "", None, f"x_{SHOPIFY}X", f"{SHOPIFY}_2"):
        assert round_fixes(other) == {}


def test_the_fixed_round_changes_only_the_letter_and_the_score(tmp_path):
    maps = _video_maps()
    kills = maps[1].rounds[11].kills = object()         # o que o kill feed deu no round: não muda
    maps[1].rounds[11].cause, maps[1].rounds[11].side = "kills", "ATK"
    [(match, ev)] = apply_round_fixes(maps, FOLDER)
    assert (match.name, ev.round_no, ev.result, ev.fixed_from) == ("Bank", 12, "L", "W")
    assert [m.letters for m in maps] == [BORDER, BANK_FIXED]
    assert (maps[1].wins, maps[1].losses) == (7, 5)
    assert ev.score_after == (7, 5) and maps[1].rounds[10].score_after == (7, 4)   # só do round fixado em diante
    assert ev.notes == [NOTE] and NOTE.startswith(FIXED_NOTE)
    assert (ev.kills, ev.cause, ev.side) == (kills, "kills", "ATK")
    assert maps[0].rounds[11].result == "W" and maps[0].rounds[11].fixed_from is None    # o round 12 de outro mapa
    assert apply_round_fixes(maps, FOLDER) == []                                    # de novo: nada a trocar
    assert [m.letters for m in maps] == [BORDER, BANK_FIXED] and ev.score_after == (7, 5) and ev.notes == [NOTE]
    # qualquer outro vídeo, com os mesmos mapas: nada muda
    for other in ("abcdefghijk", "Shopify_6_4", None):
        maps = _video_maps()
        assert apply_round_fixes(maps, other) == []
        assert [m.letters for m in maps] == [BORDER, BANK_VIDEO] and maps[1].rounds[11].score_after == (8, 4)
    # o vídeo que já dá L nesse round (se um dia a leitura mudar): fica como está, sem observação
    maps = _maps((BANK_FIXED, "Bank"))
    assert apply_round_fixes(maps, SHOPIFY) == [] and maps[0].rounds[11].notes == []


def test_a_fixed_round_in_the_middle_of_the_map_moves_the_score_of_the_next_rounds(monkeypatch):
    from r6rounds import video

    monkeypatch.setitem(video.ROUND_FIXES, "meio_da_live", {("Labs", 3): "W"})
    maps = _maps(("WLLWLW", "Nighthaven Labs"))          # o mapa da lista é o nome das planilhas
    for ev, score in zip(maps[0].rounds, ((1, 0), (1, 1), (1, 2), None, (2, 3), (3, 3))):
        ev.score_after = score
    [(_, ev)] = apply_round_fixes(maps, "meio_da_live")
    assert (ev.round_no, ev.result, ev.fixed_from) == (3, "W", "L")
    assert [e.score_after for e in maps[0].rounds] == [(1, 0), (1, 1), (2, 1), None, (3, 2), (4, 2)]
    assert ev.notes == ["resultado fixado pelo analista para esta live: W (o vídeo mostra L)"]


def test_new_analysis_of_the_live_comes_out_fixed_and_the_check_is_right(tmp_path, monkeypatch):
    monkeypatch.setattr(job, "scan", lambda *_a, **_k: _video_maps())
    settings = job.JobSettings(output_dir=tmp_path / "out", videos_dir=tmp_path / "videos")
    logs: list[str] = []
    result = job.analyze_video(job.Fetched(f"https://youtu.be/{SHOPIFY}", _source(tmp_path), 1.0), None, settings,
                               log=logs.append)
    assert [m.letters for m in result.maps] == [BORDER, BANK_FIXED]
    assert logs == [f"Mapa 2 (Bank), round 12: {NOTE}"]
    out = tmp_path / "out" / FOLDER
    assert out == result.out_dir
    assert (out / "mapa2.txt").read_text(encoding="utf-8").split() == list(BANK_FIXED)
    text = (out / "resultado.txt").read_text(encoding="utf-8")
    assert "Mapa 2 (Bank): 12 rounds  (7 W / 5 L)" in text and f"\nRound 12: {NOTE}\n" in text
    assert "Conferir manualmente" not in text            # é informação, não dúvida
    with open(out / "rounds.csv", encoding="utf-8-sig", newline="") as fh:
        rows = [r for r in csv.DictReader(fh, delimiter=";") if r["nome_mapa"] == "Bank"]
    assert [r["resultado"] for r in rows] == list(BANK_FIXED)
    assert (rows[11]["placar_apos"], rows[11]["placar_confirmou"], rows[11]["observacoes"]) == ("7-5", "", NOTE)
    assert (rows[10]["placar_apos"], rows[10]["placar_confirmou"]) == ("7-4", "sim")
    html = (out / "relatorio.html").read_text(encoding="utf-8")
    assert "7 W / 5 L" in html and NOTE in html
    bank = [r for r in read_sheet(out / "planilha.xlsx") if r.map == "Bank"]
    assert [r.result for r in bank] == list(BANK_FIXED)
    assert (bank[11].score, bank[11].note) == ("7x5", "")        # a planilha fica limpa: só a letra e o placar
    # conferência com os gabaritos (depois da análise): W/L e placar final acertam
    keys, ban_keys, _ = _answers(tmp_path)
    border, bank_check = compare(result.maps, result.source, keys, ban_keys)
    assert (bank_check.status, bank_check.score_status, bank_check.score_ours) == (HIT, HIT, "7x5")
    assert (border.status, border.score_status) == (HIT, HIT)
    # o tests/add_live.py guarda no caso a letra do vídeo (a que a análise das leituras dá)
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).parent))
    import add_live

    with open(out / "rounds.csv", encoding="utf-8-sig", newline="") as fh:
        case = add_live._maps(list(csv.DictReader(fh, delimiter=";")))
    assert [(m["nome"], m["resultado"]) for m in case] == [("Border", BORDER), ("Bank", BANK_VIDEO)]
    # o mesmo vídeo sem o id da lista (outro link): sai como o vídeo mostra
    other = job.analyze_video(job.Fetched("https://youtu.be/abcdefghijk", _source(tmp_path, "abcdefghijk"), 1.0), None,
                              settings, log=logs.append)
    assert [m.letters for m in other.maps] == [BORDER, BANK_VIDEO] and len(logs) == 1
    [check] = compare(other.maps[1:], other.source, keys, ban_keys)
    assert (check.status, check.score_mark) != (HIT, HIT) and check.score_ours == "8x4"


def test_general_sheet_fixes_the_round_of_the_analysis_made_before(tmp_path):
    """A pasta do Shopify 6/4 analisada antes da lista (W no round 12, 8x4, e os gabaritos acusando
    erro): na planilha geral sai L e 7x5; a planilha do vídeo só muda analisando de novo."""
    results = tmp_path / "resultados"
    keys, ban_keys, _ = _answers(tmp_path)
    for folder, video_id in ((FOLDER, SHOPIFY), ("Shopify_6_4_abcdefghijk", "abcdefghijk")):
        maps, source = _video_maps(), _source(tmp_path, video_id)
        write_outputs(source, maps, results / folder)
        write_sheet(maps, results / folder / "planilha.xlsx", source, compare(maps, source, keys, ban_keys))
    old = [r for r in read_sheet(results / FOLDER / "planilha.xlsx") if r.map == "Bank"]
    assert (old[11].result, old[11].score, old[11].mark) == ("W", "8x4", "ERROU")
    assert old[11].score_check == "ERROU: gabarito 7x5"

    def bank(rows, folder_rows):
        return [r for r in rows if r.map == "Bank"][folder_rows]

    # sem gabaritos escolhidos: a letra e o placar mudam; o que conferia a letra antiga fica em branco
    rows = combined_rows(results)
    fixed, other = bank(rows, slice(0, 12)), bank(rows, slice(12, 24))
    if [r.result for r in fixed] != list(BANK_FIXED):
        fixed, other = other, fixed                       # (a ordem das pastas na planilha geral)
    assert [r.result for r in fixed] == list(BANK_FIXED) and [r.result for r in other] == list(BANK_VIDEO)
    assert (fixed[11].score, fixed[11].mark, fixed[11].score_check) == ("7x5", "", "")
    assert [r.mark for r in fixed[:11]] == ["ACERTOU"] * 11 and all(r.score == "" for r in fixed[:11])
    assert (other[11].score, other[11].mark, other[11].score_check) == ("8x4", "ERROU", "ERROU: gabarito 7x5")
    border = [r for r in rows if r.map == "Border"]
    assert [r.result for r in border] == list(BORDER) * 2 and {r.mark for r in border} == {"ACERTOU"}
    # com os gabaritos: tudo conferido de novo, e a live da lista acerta o round e o placar
    rows = combined_rows(results, keys, ban_keys)
    fixed, other = bank(rows, slice(0, 12)), bank(rows, slice(12, 24))
    if [r.result for r in fixed] != list(BANK_FIXED):
        fixed, other = other, fixed
    assert [r.mark for r in fixed] == ["ACERTOU"] * 12 and (fixed[11].score, fixed[11].score_check) == ("7x5", "ACERTOU")
    assert (other[11].mark, other[11].score, other[11].score_check) == ("ERROU", "8x4", "ERROU: gabarito 7x5")
    # a análise já feita com a lista (a planilha do vídeo já tem o L): nada a trocar, os gabaritos ficam
    maps, source = _video_maps(), _source(tmp_path)
    apply_round_fixes(maps, FOLDER)
    write_sheet(maps, results / FOLDER / "planilha.xlsx", source, compare(maps, source, keys, ban_keys))
    fixed = [r for r in combined_rows(results) if r.map == "Bank" and r.score == "7x5"]
    assert [(r.result, r.mark, r.score_check) for r in fixed] == [("L", "ACERTOU", "ACERTOU")]


def test_the_cause_of_a_fixed_round_is_the_one_of_the_video():
    """O ícone do placar descreve o round que o vídeo mostrou (a vitória), não a letra fixada."""
    from r6rounds.report import cause_lines, cause_text, needs_review

    maps = _video_maps()
    ev = maps[1].rounds[11]
    ev.cause, ev.cause_votes, ev.side = "objetivo", (3, 3), "ATK"
    before = cause_text(ev)
    assert "plantamos e ganhamos o round" in before
    apply_round_fixes(maps, SHOPIFY)
    assert cause_text(ev) == before and not needs_review(ev)
    assert cause_lines(maps[1])[-1] == f"  round 12: W  {before}  [{NOTE}]"
    # outra observação do round, que o placar não confirmou, continua pedindo conferência
    ev.notes.insert(0, "visto em uma tela só")
    ev.score_checked = False
    assert needs_review(ev)


# ---------------------------------------------------------------- o primeiro duelo dado pelo analista

M80 = "CtfI9QzdeJs"
M80_FOLDER = f"M80_6_21_{M80}"
OPENING = "primeiro duelo dado pelo analista para esta live: OPK Gomez"
KILLS = "kills dadas pelo analista para esta live: GMZ 2, Hotancold 1, Kason 2"


def _kafe_maps():
    """O Kafe do M80 6/21 como o vídeo o mostra: a gravação começa com o round 1 andando, e a 1ª linha na tela é uma
    morte nossa."""
    maps = _maps(("WWLW", "Kafe"), ("WLLW", "Border"))
    for match in maps:
        for ev in match.rounds[:2]:
            ev.kills = RoundKills(kills={"GMZ": 1}, died={"Kason"},
                                  events=[FeedEvent(39.5, "morte", "Kason", 1, 2), FeedEvent(45.0, "kill", "GMZ", 1, 3)])
    return maps


def test_the_first_duel_the_video_does_not_show_comes_from_the_list():
    """M80 6/21 Kafe round 1 (o analista: "a OPK não apareceu no vídeo, então pode lançar como exceção")."""
    assert OPENING_FIXES == {M80: {("Kafe", 1): ("Gomez", "OPK")}}
    assert opening_fixes(M80) == opening_fixes(M80_FOLDER) == {("Kafe", 1): ("Gomez", "OPK")}
    assert opening_fixes(SHOPIFY) == opening_fixes(None) == opening_fixes("") == {}
    maps = _kafe_maps()
    assert [ev.kills.opening for ev in maps[0].rounds[:2]] == [("Kason", "OPD")] * 2
    [(match, ev)] = apply_opening_fixes(maps, M80_FOLDER)
    assert (match.name, ev.round_no, ev.kills.opening, ev.notes) == ("Kafe", 1, ("Gomez", "OPK"), [OPENING])
    assert (ev.kills.kills, ev.kills.died, ev.result) == ({"GMZ": 1}, {"Kason"}, "W")       # só o primeiro duelo
    assert maps[0].rounds[1].kills.opening == maps[1].rounds[0].kills.opening == ("Kason", "OPD")
    assert apply_opening_fixes(maps, M80_FOLDER) == [] and ev.notes == [OPENING] and not needs_review(ev)
    # o texto do round não diz que o duelo dado veio dos ícones da barra
    ev.kills.icon_opening = ("Kason", "OPD")
    assert "primeiro duelo: Gomez OPK" in ev.kills.text() and "ícones" not in ev.kills.text()
    # sem o kill feed lido, não se inventa a linha; outro vídeo, nada
    maps = _kafe_maps()
    maps[0].rounds[0].kills = None
    assert apply_opening_fixes(maps, M80) == [] and maps[0].rounds[0].notes == []
    assert apply_opening_fixes(_kafe_maps(), "abcdefghijk") == []


def test_the_given_first_duel_goes_to_the_sheets_new_and_old(tmp_path, monkeypatch):
    monkeypatch.setattr(job, "scan", lambda *_a, **_k: _kafe_maps())
    source = VideoSource(path=tmp_path / "v.mp4", title="M80 6/21", video_id=M80, date="2026-06-21")
    logs: list[str] = []
    result = job.analyze_video(job.Fetched(f"https://youtu.be/{M80}", source, 1.0), None,
                               job.JobSettings(output_dir=tmp_path / "out", videos_dir=tmp_path / "videos"),
                               log=logs.append)
    assert logs == [f"Mapa 1 (Kafe), round 1: {OPENING}", f"Mapa 1 (Kafe), round 1: {KILLS}"]
    assert result.out_dir.name == M80_FOLDER
    duels = [("Gomez", "OPK"), ("Kason", "OPD"), ("", ""), ("", "")]
    rows = [r for r in read_sheet(result.out_dir / "planilha.xlsx") if r.map == "Kafe"]
    assert [(r.op_name, r.op_kind) for r in rows] == duels and {r.note for r in rows} == {""}
    # a pasta analisada antes da lista: a planilha geral sai com o duelo dado, sem a marca que conferia o antigo
    results = tmp_path / "resultados"
    write_outputs(source, _kafe_maps(), results / M80_FOLDER)
    old = [r for r in read_sheet(results / M80_FOLDER / "planilha.xlsx") if r.map == "Kafe"]
    assert (old[0].op_name, old[0].op_kind) == ("Kason", "OPD")
    new = [r for r in combined_rows(results) if r.map == "Kafe"]
    assert [(r.op_name, r.op_kind) for r in new] == duels and new[0].op_check == ""
    assert [r._replace(op_name="", op_kind="", op_check="") for r in new[:1]] == [
        r._replace(op_name="", op_kind="", op_check="") for r in combined_rows(results) if (r.map, r.round) == ("Kafe", 1)]


# ---------------------------------------------------------------- as kills dadas pelo analista

def _short_maps():
    """O Kafe do M80 6/21 com a conta do round 1 aberta: ganho por eliminação com 2 kills lidas; o round 2, igual, é nosso
    "de controle"."""
    maps = _kafe_maps()
    for ev in maps[0].rounds[:2]:
        ev.reason, ev.cause = "ENEMIES ELIMINATED", "kills"
        ev.kills.kills, ev.kills.died = {"GMZ": 1, "Hotancold": 1}, {"Atom", "GMZ", "Kason"}
    return maps


def test_the_kills_the_recording_cuts_come_from_the_list():
    """M80 6/21 Kafe round 1 (o analista: o placar aberto no fim do round mostra Kason 2, GMZ 2 e Hotancold 1, "pode pôr
    como exceção"): a conta fecha em 5, sem aviso, e as mortes e o primeiro duelo não mudam."""
    assert KILL_FIXES == {M80: {("Kafe", 1): {"GMZ": 2, "Hotancold": 1, "Kason": 2}}}
    assert kill_fixes(M80) == kill_fixes(M80_FOLDER) == KILL_FIXES[M80]
    assert kill_fixes(CAG) == kill_fixes(None) == kill_fixes("") == {}
    maps = _short_maps()
    first, second = maps[0].rounds[:2]
    assert "faltam 3" in kill_doubt(first) and "faltam 3" in kill_doubt(second)
    [(match, ev)] = apply_kill_fixes(maps, M80_FOLDER)
    assert ev is first and match.name == "Kafe" and ev.notes == [KILLS] and not needs_review(ev)
    assert (ev.kills.kills, ev.kills.died, ev.kills.opening) == (
        {"GMZ": 2, "Hotancold": 1, "Kason": 2}, {"Atom", "GMZ", "Kason"}, ("Kason", "OPD"))
    assert kill_doubt(first) == "" and "faltam 3" in kill_doubt(second) and second.kills.kills_of("Kason") == 0
    assert apply_kill_fixes(maps, M80_FOLDER) == [] and ev.notes == [KILLS]
    assert KILL_FIXES[M80]["Kafe", 1] is not ev.kills.kills             # mexer no round não muda a lista
    # sem o kill feed lido, não se inventa a linha; outro vídeo, nada
    maps = _short_maps()
    maps[0].rounds[0].kills = None
    assert apply_kill_fixes(maps, M80) == [] and apply_kill_fixes(_short_maps(), "abcdefghijk") == []


def test_the_given_kills_go_to_the_sheets_new_and_old(tmp_path, monkeypatch):
    monkeypatch.setattr(job, "scan", lambda *_a, **_k: _short_maps())
    source = VideoSource(path=tmp_path / "v.mp4", title="M80 6/21", video_id=M80, date="2026-06-21")
    result = job.analyze_video(job.Fetched(f"https://youtu.be/{M80}", source, 1.0), None,
                               job.JobSettings(output_dir=tmp_path / "out", videos_dir=tmp_path / "videos"),
                               log=lambda _t: None)
    given = (0, "TRUE", 2, "TRUE", 1, "FALSE", 0, "FALSE", 2, "TRUE")
    read = (0, "TRUE", 1, "TRUE", 1, "FALSE", 0, "FALSE", 0, "TRUE")
    rows = [r for r in read_sheet(result.out_dir / "planilha.xlsx") if r.map == "Kafe"][:2]
    assert [r.kills for r in rows] == [given, read] and not rows[0].kill_doubt and "faltam 3" in rows[1].kill_doubt
    # a pasta analisada antes da lista: a planilha geral (e o botão da oficial, que parte dela) sai com as kills dadas
    results = tmp_path / "resultados"
    write_outputs(source, _short_maps(), results / M80_FOLDER)
    old = read_sheet(results / M80_FOLDER / "planilha.xlsx")[0]
    assert old.kills == read and "faltam 3" in old.kill_doubt
    rows = [r for r in combined_rows(results) if r.map == "Kafe"][:2]
    assert [r.kills for r in rows] == [given, read] and not rows[0].kill_doubt and "faltam 3" in rows[1].kill_doubt


# ---------------------------------------------------------------- quem plantou ou desativou, dado pelo analista

CAG = "-dLtCbLEPeI"
CAG_FOLDER = f"11_-_4_-_CAG_{CAG}"
WHO = "quem fez o objetivo foi dado pelo analista para esta live: Hotancold"


def _bank_maps(objective=(None, "defuse")):
    """O Bank do CAG 11/4: no round 7 desativamos e o vídeo não mostra quem; no round 3 também não se sabe quem foi."""
    maps = _maps(("WWWLLLWW", "Bank"), ("WLLWWLWW", "Villa"))
    for match in maps:
        for ev in match.rounds:
            ev.kills = RoundKills(kills={"Atom": 2}, died=set(), events=[FeedEvent(45.0, "kill", "Atom", 1, 3)],
                                  objective=())
        for n in (3, 7):
            match.rounds[n - 1].kills.objective = objective
            match.rounds[n - 1].kills.objective_note = "não deu para ver a tela"
    return maps


def test_who_defused_comes_from_the_list_when_the_video_does_not_show():
    """CAG 11/4 Bank round 7 (o analista: "Hotancold, mas o programa não conseguiria detectar, pode lançar como exceção")."""
    assert OBJECTIVE_FIXES == {CAG: {("Bank", 7): "Hotancold"}}
    assert objective_fixes(CAG) == objective_fixes(CAG_FOLDER) == {("Bank", 7): "Hotancold"}
    assert objective_fixes(M80) == objective_fixes(None) == objective_fixes("") == {}
    maps = _bank_maps()
    [(match, ev)] = apply_objective_fixes(maps, CAG_FOLDER)
    assert (match.name, ev.round_no, ev.kills.objective, ev.notes) == ("Bank", 7, ("Hotancold", "defuse"), [WHO])
    assert "desativou: Hotancold" in ev.kills.text() and "não deu para ver" not in ev.kills.text()
    assert (ev.kills.kills, ev.kills.died, ev.result) == ({"Atom": 2}, set(), "W") and not needs_review(ev)
    # os outros rounds sem dono, do mesmo mapa e do outro, continuam sem dono
    assert [m.rounds[n].kills.objective for m, n in ((maps[0], 2), (maps[1], 2), (maps[1], 6))] == [(None, "defuse")] * 3
    assert apply_objective_fixes(maps, CAG_FOLDER) == [] and ev.notes == [WHO]
    assert apply_objective_fixes(_bank_maps(), "abcdefghijk") == []


@pytest.mark.parametrize("seen", [("Atom", "defuse"), (), None])
def test_the_given_name_never_replaces_what_the_video_shows(seen):
    """Nome lido no vídeo, round sem plant nem desativação nossa e round não lido ficam como estão."""
    maps = _bank_maps(seen)
    assert apply_objective_fixes(maps, CAG) == []
    assert maps[0].rounds[6].kills.objective == seen and maps[0].rounds[6].notes == []


def test_the_given_name_goes_to_the_sheets_new_and_old(tmp_path, monkeypatch):
    monkeypatch.setattr(job, "scan", lambda *_a, **_k: _bank_maps())
    source = VideoSource(path=tmp_path / "v.mp4", title="11 - 4 - CAG", video_id=CAG, date="2026-11-04")
    logs: list[str] = []
    result = job.analyze_video(job.Fetched(f"https://youtu.be/{CAG}", source, 1.0), None,
                               job.JobSettings(output_dir=tmp_path / "out", videos_dir=tmp_path / "videos"),
                               log=logs.append)
    assert logs == [f"Mapa 1 (Bank), round 7: {WHO}"]
    given, unknown = ("FALSE", "FALSE", "TRUE", "FALSE", "FALSE"), ("?",) * 5
    rows = {(r.map, r.round): r.obj for r in read_sheet(result.out_dir / "planilha.xlsx")}
    assert rows["Bank", 7] == given and rows["Bank", 3] == rows["Villa", 7] == unknown
    # a pasta analisada antes da lista: a planilha geral (e o botão da oficial, que parte dela) sai com o nome dado
    results = tmp_path / "resultados"
    write_outputs(source, _bank_maps(), results / CAG_FOLDER)
    assert {(r.map, r.round): r.obj for r in read_sheet(results / CAG_FOLDER / "planilha.xlsx")}["Bank", 7] == unknown
    rows = {(r.map, r.round): r.obj for r in combined_rows(results)}
    assert rows["Bank", 7] == given and rows["Bank", 3] == rows["Villa", 7] == unknown


# ---------------------------------------------------------------- o ban dado pelo analista

OUTLAST = "VC4GysYKoHU"
OUTLAST_FOLDER = f"vs_OL_9_7_{OUTLAST}"
GIVEN_BAN = "ban dado pelo analista para esta live: Deles DEF 1 KAI"
SEEN_TWICE = "Deles DEF 1: KAI pela tela de revelação (os ícones davam MIR)"


def _lair_maps(first="KAI", notes=(SEEN_TWICE, "Nosso ATK 2: SNA em só 4 de 9 leituras")):
    """O Lair começado na defesa (os bans de defesa deles são os do 1º tempo) e um Villa com a mesma dúvida."""
    maps = _maps(("WWWWWLLL", "Lair"), ("WLLWWLWW", "Villa"))
    for match in maps:
        match.bans = MapBans(["DEI", "SNA", "GLA", first, "BAN", "SMO", "KAI", "BAN", "MIR", "THA", "YIN", "ACE"], True,
                             [20] * 12, list(notes))
    return maps


def test_the_ban_the_analyst_gave_stays_and_brings_no_alert():
    """Outlast 9/7 Lair, a sala recriada com a Mira no lugar do Kaid (o analista: "Deixe kaid mesmo e lance com exceção pra
    não dar alerta nesse caso")."""
    from r6rounds.conferencia import conferir

    def alerts(maps):
        return [(a.mapa_nome, a.regra) for a in conferir(maps, regras=("ban_revelacao_discorda", "ban_poucas_leituras"),
                                                         estrito=True)]

    assert BAN_FIXES == {OUTLAST: {("Lair", "Deles DEF 1"): "KAI"}}
    assert ban_fixes(OUTLAST) == ban_fixes(OUTLAST_FOLDER) == BAN_FIXES[OUTLAST]
    assert ban_fixes(CAG) == ban_fixes(None) == ban_fixes("") == {}
    maps = _lair_maps()
    before = [list(m.bans.values) for m in maps]
    assert alerts(maps) == [("Lair", "ban_poucas_leituras"), ("Lair", "ban_revelacao_discorda"),
                            ("Villa", "ban_poucas_leituras"), ("Villa", "ban_revelacao_discorda")]
    assert apply_ban_fixes(maps, OUTLAST_FOLDER) == [(maps[0], GIVEN_BAN)]
    # nenhum ban muda, só a dúvida daquela vaga sai; a outra dúvida do mapa e a do outro mapa ficam
    assert [m.bans.values for m in maps] == before
    assert maps[0].bans.notes == ["Nosso ATK 2: SNA em só 4 de 9 leituras", GIVEN_BAN]
    assert alerts(maps) == [("Lair", "ban_poucas_leituras"), ("Villa", "ban_poucas_leituras"),
                            ("Villa", "ban_revelacao_discorda")]
    assert apply_ban_fixes(maps, OUTLAST) == [] and maps[0].bans.notes[-1] == GIVEN_BAN          # de novo: nada a fazer
    # em outra live, o mesmo mapa com a mesma leitura continua com o alerta
    other = _lair_maps()
    assert apply_ban_fixes(other, "abcdefghijk") == [] and len(alerts(other)) == 4


def test_the_given_ban_wins_whatever_was_read():
    """Lida a Mira da sala nova (ou nada), sai o Kaid; lido em outra vaga do grupo, fica a ordem lida."""
    for read in ("MIR", "?"):
        maps = _lair_maps(read, notes=())
        assert apply_ban_fixes(maps, OUTLAST) == [(maps[0], GIVEN_BAN)]
        assert maps[0].bans.by_side()["deles_def"] == ["KAI", "BAN", "SMO"] and maps[1].bans.values[3] == read
        assert maps[0].bans.by_side()["nosso_def"] == ["KAI", "BAN", "MIR"]
    maps = _lair_maps()
    maps[0].bans.values[3:5] = ["BAN", "KAI"]
    maps[0].bans.notes = ["Deles DEF 2: KAI pela tela de revelação (os ícones davam MIR)"]
    [(_, note)] = apply_ban_fixes(maps, OUTLAST)
    assert maps[0].bans.values[3:6] == ["BAN", "KAI", "SMO"] and maps[0].bans.notes == [note]
    assert note.endswith("Deles DEF 2 KAI")
    # sem os bans do mapa, ou sem o lado em que começamos, não há onde pôr
    maps[0].bans = None
    maps[1].bans.we_defended_first = None
    maps[1].name = "Lair"
    assert apply_ban_fixes(maps, OUTLAST) == []


def test_the_given_ban_goes_through_the_analysis(tmp_path, monkeypatch):
    """Na análise da live: a observação no registro, o ban na pasta e nenhum alerta dele gravado."""
    from r6rounds.conferencia import ARQUIVO

    monkeypatch.setattr(job, "scan", lambda *_a, **_k: _lair_maps()[:1])
    source = VideoSource(path=tmp_path / "v.mp4", title="vs OL 9 7", video_id=OUTLAST, date="2026-09-07")
    logs: list[str] = []
    result = job.analyze_video(job.Fetched(f"https://youtu.be/{OUTLAST}", source, 1.0), None,
                               job.JobSettings(output_dir=tmp_path / "out", videos_dir=tmp_path / "videos"),
                               log=logs.append)
    assert logs == [f"Mapa 1 (Lair): {GIVEN_BAN}"]
    assert "ban_revelacao_discorda" not in {a.regra for a in result.alerts}
    assert "ban_revelacao_discorda" not in (result.out_dir / ARQUIVO).read_text("utf-8")
