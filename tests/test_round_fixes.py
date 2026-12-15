"""Round de resultado fixado pelo analista para uma live (``video.ROUND_FIXES``).

Shopify 6/4, Bank: o vídeo mostra "WON ROUND 12" (8x4), o programa lê isso certo, e o resultado
que vale, o da planilha do time, é derrota (7x5). O analista pediu a exceção só para esse vídeo:
a letra sai L, o placar final 7x5, e a conferência com os gabaritos para de acusar erro. A troca
é feita com a análise pronta (nenhuma decisão dela muda) e também vale, na planilha geral, para a
análise feita antes de a live entrar na lista.
"""

import csv
import datetime as dt

from test_answers import _ban_sheet, _maps
from test_links import _xlsx

from r6rounds import job
from r6rounds.answers import HIT, combine, compare, read_answer_file
from r6rounds.report import FIXED_NOTE, apply_round_fixes, combined_rows, read_sheet, write_outputs, write_sheet
from r6rounds.video import ROUND_FIXES, VideoSource, round_fixes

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
