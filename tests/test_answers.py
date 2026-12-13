"""Gabaritos: a planilha do analista só é usada para conferir, depois da análise."""

import datetime as dt

from test_links import _xlsx
from test_rounds import _video

from r6rounds.answers import HIT, MISS, canonical_map, compare, load_answer_keys, opponent_score
from r6rounds.rounds import build_rounds
from r6rounds.video import VideoSource

BANK = "lwlwllwwllll"
CHALET = "wlwwllwwwlww"
OUTLAST = "lwwww"          # gabarito pela metade: só os 5 primeiros rounds preenchidos


def _sheet(path):
    """Planilha no modelo do analista: Team Name | Round Number | Mapa | W OR L | Date."""
    cells = [("A1", "Team Name", "s", None), ("B1", "Round Number", "s", None), ("C1", "Mapa", "s", None),
             ("D1", "W OR L", "s", None), ("E1", "Date", "s", None)]
    r = 2

    def block(team, mapa, results, date, kind="s", count=12):
        nonlocal r
        for n in range(1, count + 1):
            res = results[n - 1] if n <= len(results) else ""
            cells.extend([(f"A{r}", team, "s", None), (f"B{r}", str(n), "n", None), (f"C{r}", mapa, "s", None),
                          (f"D{r}", res, "s", None), (f"E{r}", date, kind, None)])
            r += 1
    block("FaZe", "Bank", BANK, "05/03/26")                          # data como texto (mês/dia/ano)
    block("FaZe", "Chalet", CHALET, str((dt.date(2026, 5, 3) - dt.date(1899, 12, 30)).days), kind="n")  # data do Excel
    block("Cloud9", "", "", "10/06/26")                              # sem gabarito: mapa e W/L em branco
    block("Outlast", "Chalet", OUTLAST, "08/27/26")                  # pela metade
    block("FaZe", "Labs", "lwlw" * 3, "05/03/26")
    _xlsx(path, [("Gabaritos", cells)])


def _maps(*patterns_and_names):
    maps = build_rounds(_video(*[p for p, _ in patterns_and_names]))
    for m, (_, name) in zip(maps, patterns_and_names):
        m.name = name
    return maps


def test_reads_the_analyst_spreadsheet(tmp_path):
    _sheet(tmp_path / "gabaritos.xlsx")
    keys = load_answer_keys(tmp_path / "gabaritos.xlsx")
    assert [(k.opponent, k.date.isoformat(), k.map_name, len(k.results)) for k in keys] == [
        ("FaZe", "2026-05-03", "Bank", 12), ("FaZe", "2026-05-03", "Chalet", 12),
        ("Outlast", "2026-08-27", "Chalet", 5), ("FaZe", "2026-05-03", "Nighthaven Labs", 12)]
    assert keys[0].results[1] == "L" and keys[0].results[2] == "W"
    assert keys[2].partial and not keys[0].partial


def test_right_and_wrong_maps(tmp_path):
    _sheet(tmp_path / "gabaritos.xlsx")
    keys = load_answer_keys(tmp_path / "gabaritos.xlsx")
    wrong_chalet = CHALET.upper()[:6] + ("L" if CHALET[6] == "w" else "W") + CHALET.upper()[7:]
    maps = _maps((BANK.upper(), "Bank"), (wrong_chalet, "Chalet"), ("LWLWLWLWLWLW", "Nighthaven Labs"))
    source = VideoSource(path=tmp_path / "v.mp4", title="faze 5/3", date="2026-05-03")
    checks = compare(maps, source, keys)
    assert [c.status for c in checks] == [HIT, MISS, HIT]
    assert checks[1].differences == ["round 7: programa L, gabarito W"]
    assert "ACERTOU" in checks[0].text() and "round 7" in checks[1].text()


def test_partial_answer_key_checks_only_the_filled_rounds(tmp_path):
    _sheet(tmp_path / "gabaritos.xlsx")
    keys = load_answer_keys(tmp_path / "gabaritos.xlsx")
    maps = _maps(("LWWWWLLWWLLW", "Chalet"))
    checks = compare(maps, VideoSource(path=tmp_path / "v.mp4", title="Outlast 8/27", date="2026-08-27"), keys)
    assert checks[0].status == HIT and checks[0].compared == 5 and "parcial" in checks[0].text()


def test_missing_rounds_and_no_answer_key(tmp_path):
    _sheet(tmp_path / "gabaritos.xlsx")
    keys = load_answer_keys(tmp_path / "gabaritos.xlsx")
    maps = _maps((BANK.upper()[:11], "Bank"), ("WWWW", "Oregon"))
    checks = compare(maps, VideoSource(path=tmp_path / "v.mp4", title="faze 5/3", date="2026-05-03"), keys)
    assert checks[0].status == MISS and checks[0].differences == ["round 12: programa não encontrou o round, gabarito L"]
    assert checks[1].status is None and "nenhum gabarito de Oregon" in checks[1].text()
    # vídeo de outro dia: nada a conferir
    other = compare(maps, VideoSource(path=tmp_path / "v.mp4", title="x", date="2026-05-04"), keys)
    assert all(c.status is None for c in other)


def test_opponent_breaks_ties_on_the_same_day_and_map(tmp_path):
    path = tmp_path / "g.csv"
    path.write_text("Team Name;Round Number;Mapa;W OR L;Date\n"
                    + "".join(f"FaZe;{n};Bank;w;06/16/26\n" for n in range(1, 13))
                    + "".join(f"Cloud9;{n};Bank;l;06/16/26\n" for n in range(1, 13)), encoding="utf-8")
    keys = load_answer_keys(path)
    maps = _maps(("L" * 12, "Bank"))
    checks = compare(maps, VideoSource(path=tmp_path / "v.mp4", title="C9 6/16", date="2026-06-16"), keys)
    assert checks[0].status == HIT and checks[0].key.opponent == "Cloud9"


def test_names():
    assert canonical_map("Labs") == canonical_map("Nighthaven Labs") == "Nighthaven Labs"
    assert canonical_map("Covil") == canonical_map("LAIR") == "Lair"
    assert canonical_map("Club") == canonical_map("Club House") == canonical_map("Clube") == "Clubhouse"


def _falcons_sheet(path, club_name):
    """Falcons 11/04 (título "falcons 11-5"): a planilha põe os 3 mapas no dia 11/05."""
    text = "Team Name;Round Number;Mapa;W OR L;Date\n"
    for name, results in ((club_name, "WLLLLLWWLLWW"), ("Bank", "WLWLLLWLWWLL"), ("Fortress", "LWLLLLWLWWLW")):
        text += "".join(f"Falcons;{n};{name};{r};11/05/26\n" for n, r in enumerate(results, start=1))
    path.write_text(text, encoding="utf-8")
    return load_answer_keys(path)


def test_club_in_the_answer_key_is_the_clubhouse(tmp_path):
    # Falcons 11/04: Bank e Fortress saíam ACERTOU e o Club, igual ao gabarito, "sem gabarito":
    # a planilha escreve "Club" e o programa só conhecia "Clubhouse", "Clube" e "Casa de Campo".
    keys = _falcons_sheet(tmp_path / "g.csv", "Club")
    maps = _maps(("WLLLLLWWLLWW", "Clubhouse"), ("WLWLLLWLWWLL", "Bank"), ("LWLLLLWLWWLW", "Fortress"))
    source = VideoSource(path=tmp_path / "v.mp4", title="falcons 11-5 mdsjmnfj", date="2026-11-04")
    assert [c.status for c in compare(maps, source, keys)] == [HIT, HIT, HIT]


def test_map_without_answer_key_shows_what_the_sheet_has_for_that_team(tmp_path):
    # Nome de mapa que o programa não conhece: a mensagem mostra o que a planilha tem, e por quê.
    keys = _falcons_sheet(tmp_path / "g.csv", "Clb")
    maps = _maps(("WLLLLLWWLLWW", "Clubhouse"))
    source = VideoSource(path=tmp_path / "v.mp4", title="falcons 11-5 mdsjmnfj", date="2026-11-04")
    [check] = compare(maps, source, keys)
    assert check.status is None
    assert check.note == ("nenhum gabarito de Clubhouse contra FALCONS em 2026-11-04; contra esse time, a planilha "
                          "tem: Clb (2026-11-05) - nome de mapa que o programa não conhece, Bank (2026-11-05), "
                          "Fortress (2026-11-05)")
    assert opponent_score("C9", "Cloud9") > 0 and opponent_score("SR", "Shopify Rebellion") > 0
    assert opponent_score("faze", "FaZe") > opponent_score("C9", "FaZe") == 0


def test_answer_keys_never_reach_the_analysis():
    """O gabarito só é usado para conferir depois: nada na análise recebe a planilha."""
    import dataclasses
    import inspect

    from r6rounds.analyze import Options, scan
    from r6rounds.job import JobSettings, analyze_video
    from r6rounds.rounds import build_rounds

    for fn in (scan, build_rounds, analyze_video):
        assert not any(w in p for p in inspect.signature(fn).parameters for w in ("answer", "gabarito", "key"))
    for cls in (Options, JobSettings):
        assert not any(w in f.name for f in dataclasses.fields(cls) for w in ("answer", "gabarito"))
    # os bans também: a leitura e a decisão não recebem gabarito nenhum
    from r6rounds.analyze import read_bans
    from r6rounds.bans import BanSearch, decide, decide_all

    for fn in (read_bans, BanSearch.__init__, decide, decide_all):
        assert not any(w in p for p in inspect.signature(fn).parameters for w in ("answer", "gabarito"))


def test_check_writes_gabarito_txt_after_the_analysis(tmp_path):
    from r6rounds.job import JobResult, check_answers
    from r6rounds.report import write_outputs

    _sheet(tmp_path / "gabaritos.xlsx")
    maps = _maps((BANK.upper(), "Bank"))
    source = VideoSource(path=tmp_path / "v.mp4", title="faze 5/3", date="2026-05-03")
    out = write_outputs(source, maps, tmp_path / "out")
    before = (out / "planilha.xlsx").read_bytes()
    result = JobResult(source, maps, out)
    logs = []
    check_answers(result, str(tmp_path / "gabaritos.xlsx"), log=logs.append)
    assert result.checks[0].status == HIT
    assert "ACERTOU" in (out / "gabarito.txt").read_text() and "Gabarito:" in (out / "resultado.txt").read_text()
    assert (out / "planilha.xlsx").read_bytes() == before            # resultado da análise intocado
    check_answers(result, str(tmp_path / "nao_existe.xlsx"), log=logs.append)   # planilha sumiu: só avisa
    assert any("não está mais em" in line for line in logs)
    assert result.answers_error.startswith("a planilha de gabaritos não está mais em")   # aparece na tela


def test_never_compares_with_another_teams_answer_key(tmp_path):
    """"SESH 6/16" (o título errou o dia): a live foi em 17/06, contra o SESH.
    No dia 16 havia gabaritos de Fortress e Bank contra a C9: antes o programa
    comparou com eles e deu ERROU em tudo."""
    sesh = {"Fortress": "wwwwwwwwlwww", "Lair": "lwlwwwwwwwww", "Bank": "lwwwwwwwlwlw"}
    lines = ["Team Name;Round Number;Mapa;W OR L;Date"]
    for mapa in ("Fortress", "Bank"):
        lines += [f"Cloud9;{n};{mapa};{'l' if n % 2 else 'w'};06/16/26" for n in range(1, 13)]
    for mapa, res in sesh.items():
        lines += [f"SESH;{n};{mapa};{r};06/17/26" for n, r in enumerate(res, start=1)]
    path = tmp_path / "g.csv"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    keys = load_answer_keys(path)
    maps = _maps(*[(res.upper(), mapa) for mapa, res in sesh.items()])
    # data de publicação (certa): 17/06
    checks = compare(maps, VideoSource(path=tmp_path / "v.mp4", title="SESH 6/16", date="2026-06-17"), keys)
    assert [c.status for c in checks] == [HIT, HIT, HIT] and all(c.key.opponent == "SESH" for c in checks)
    # mesmo se a data viesse um dia antes, nunca compara com o gabarito da C9
    checks = compare(maps, VideoSource(path=tmp_path / "v.mp4", title="SESH 6/16", date="2026-06-16"), keys)
    assert [c.status for c in checks] == [HIT, HIT, HIT] and all(c.key.opponent == "SESH" for c in checks)
    # outro adversário no título: sem gabarito (e não ERROU)
    checks = compare(maps, VideoSource(path=tmp_path / "v.mp4", title="FaZe 6/17", date="2026-06-17"), keys)
    assert all(c.status is None for c in checks)
    assert "contra SESH, não contra FaZe" in checks[0].text()


def test_gabarito_column_marks_each_round(tmp_path):
    """Coluna Gabarito: ACERTOU/ERROU de cada round (só onde o gabarito tem o round);
    as outras colunas ficam exatamente como a análise deixou."""
    from r6rounds.job import JobResult, JobSettings, finish_video
    from r6rounds.report import COMBINED_SHEET_FILE, read_sheet, write_outputs

    _sheet(tmp_path / "gabaritos.xlsx")
    wrong_bank = BANK.upper()[:2] + ("L" if BANK[2] == "w" else "W") + BANK.upper()[3:]     # round 3 errado
    outlast = "LWWWWLLWWLWW"                                    # gabarito do Outlast só tem 5 rounds
    results = tmp_path / "resultados"
    runs = [(_maps((wrong_bank, "Bank"), ("LWLWLWLWLWLW", "Villa")), "faze 5/3", "2026-05-03", "a"),
            (_maps((outlast, "Chalet")), "Outlast 8/27", "2026-08-27", "b")]
    finished = []
    for maps, title, date, folder in runs:
        source = VideoSource(path=tmp_path / "v.mp4", title=title, date=date)
        out = write_outputs(source, maps, results / folder)
        before = [r[:6] for r in read_sheet(out / "planilha.xlsx")]
        result = JobResult(source, maps, out)
        finish_video(result, JobSettings(output_dir=results), str(tmp_path / "gabaritos.xlsx"), log=lambda _: None)
        rows = read_sheet(out / "planilha.xlsx")
        assert [r[:6] for r in rows] == before                     # W/L, data etc. intocados
        finished.append(rows)
    bank, villa = finished[0][:12], finished[0][12:]
    assert [r[6] for r in bank] == ["ACERTOU"] * 2 + ["ERROU"] + ["ACERTOU"] * 9
    assert all(r[6] == "" for r in villa)                          # Villa: sem gabarito
    assert [r[6] for r in finished[1]] == ["ACERTOU"] * 5 + [""] * 7    # gabarito pela metade
    combined = read_sheet(results / COMBINED_SHEET_FILE)
    assert [r[6] for r in combined] == [r[6] for r in finished[0] + finished[1]]


def test_result_sheets_follow_the_answer_key_order(tmp_path):
    """Com a planilha de gabaritos, os mapas das planilhas de resultado vêm na
    ordem dela (FaZe 5/3: Bank, Chalet, Labs), cada um com os seus rounds; mapa
    sem gabarito vem depois. A análise não muda (resultado.txt, rounds.csv)."""
    from r6rounds.answers import load_answer_keys
    from r6rounds.job import JobResult, JobSettings, finish_video
    from r6rounds.report import COMBINED_SHEET_FILE, combined_rows, read_sheet, write_outputs

    _sheet(tmp_path / "gabaritos.xlsx")
    played = [("LWLWLWLWLWLW", "Labs"), ("WWWWWWLLLLLL", "Villa"), (CHALET.upper(), "Chalet"), (BANK.upper(), "Bank")]
    results = tmp_path / "resultados"
    source = VideoSource(path=tmp_path / "v.mp4", title="faze 5/3", date="2026-05-03")
    maps = _maps(*played)
    out = write_outputs(source, maps, results / "a")
    analysis = (out / "rounds.csv").read_bytes()

    def order(rows):
        return [(r.map, "".join(x.result for x in rows if x.map == r.map)) for r in rows if r.round == 1]

    assert order(read_sheet(out / "planilha.xlsx")) == [(n, p) for p, n in played]    # sem conferência
    assert order(combined_rows(results)) == [(n, p) for p, n in played]
    finish_video(JobResult(source, maps, out), JobSettings(output_dir=results), str(tmp_path / "gabaritos.xlsx"),
                 log=lambda _: None)
    expected = [(n, p) for n in ("Bank", "Chalet", "Labs", "Villa") for p, m in played if m == n]
    assert order(read_sheet(out / "planilha.xlsx")) == expected
    assert order(read_sheet(results / COMBINED_SHEET_FILE)) == expected
    # vídeo analisado sem a planilha: a planilha geral também segue a ordem do gabarito
    write_outputs(source, maps, results / "a")
    assert order(combined_rows(results, load_answer_keys(tmp_path / "gabaritos.xlsx"))) == expected
    assert (out / "rounds.csv").read_bytes() == analysis


def test_thick_line_under_the_last_round_of_each_map(tmp_path):
    """Borda grossa embaixo da linha do último round de cada partida (separa os mapas)."""
    import re
    import zipfile

    from r6rounds.report import BORDERED, SHEET_COLUMNS, write_outputs

    maps = _maps(("WLWLWLWLWLWL", "Bank"), ("WWWWWWLLLLL", "Lair"))      # o Lair com 11 rounds
    out = write_outputs(VideoSource(path=tmp_path / "v.mp4", title="faze 5/3", date="2026-05-03"), maps,
                        tmp_path / "a")
    sheet = zipfile.ZipFile(out / "planilha.xlsx").read("xl/worksheets/sheet1.xml").decode()
    edged = []
    for number, body in re.findall(r'<row r="(\d+)">(.*?)</row>', sheet):
        styles = [int(s) for s in re.findall(r' s="(\d+)"', body)]
        if any(s >= BORDERED for s in styles):
            assert len(styles) == len(SHEET_COLUMNS) and all(s >= BORDERED for s in styles)  # a linha inteira
            edged.append(int(number) - 1)                                      # linha 1 = títulos
    assert edged == [12, 23]


def test_combined_sheet_marks_old_videos_too(tmp_path):
    """Vídeo analisado antes (sem coluna Gabarito): a planilha geral confere com a planilha de gabaritos."""
    from r6rounds.answers import load_answer_keys
    from r6rounds.report import combined_rows, write_outputs

    _sheet(tmp_path / "gabaritos.xlsx")
    keys = load_answer_keys(tmp_path / "gabaritos.xlsx")
    results = tmp_path / "resultados"
    write_outputs(VideoSource(path=tmp_path / "v.mp4", title="faze 5/3", date="2026-05-03"),
                  _maps((BANK.upper(), "Bank")), results / "a")
    assert all(r[6] == "" for r in combined_rows(results))           # sem a planilha de gabaritos
    assert all(r[6] == "ACERTOU" for r in combined_rows(results, keys))
    # outro adversário no mesmo dia e mapa: nunca usa o gabarito da FaZe
    write_outputs(VideoSource(path=tmp_path / "v.mp4", title="SR 5/3", date="2026-05-03"),
                  _maps((BANK.upper(), "Bank")), results / "b")
    assert [r[6] for r in combined_rows(results, keys) if r[3] == "SHOPIFY"] == [""] * 12


def test_match_date_is_the_publication_date_not_the_title():
    import time

    from r6rounds.video import video_date

    start = time.mktime((2026, 6, 17, 21, 30, 0, 0, 0, -1))        # 21h30 deste PC, 17/06
    assert video_date("SESH 6/16", start) == "2026-06-17"           # o título errou o dia
    assert video_date("x", None, "20260617") == "2026-06-17"
    assert video_date("x", None, None) is None


# As lives do Japão (planilha jp.xlsx do analista: link e data de cada uma).
# Nenhum outro vídeo é do Japão.
JAPAN = {
    "c0CVOf1RSGs": "2026-10-31",   # Weibo: Border, Club, Lair, Fortress
    "DqrYlVf1RzE": "2026-11-05",   # Falcons: Fortress, Bank, Club
    "-dLtCbLEPeI": "2026-11-04",   # Cyclops: Villa, Bank
    "edLh24A8LeU": "2026-11-04",   # FaZe: Bank, Fortress, Lair
    "m9hdltEhrSc": "2026-11-03",   # FearX: Club, Chalet, Border
    "rGBGqzgLtwk": "2026-11-03",   # Team Liquid: Villa, Lair
    "lAAsUft1bos": "2026-11-02",   # LOS: Chalet, Villa
    "TYbZEVulyh8": "2026-11-02",   # Virtus Pro: Border, Bank, Kafe
    "WEV3xWHRMk4": "2026-11-01",   # LOS: Labs, Fortress
    "2JwEiAVEjBI": "2026-11-01",   # Team Liquid: Kafe, Chalet, Club
}


def test_japan_lives_have_the_date_of_the_list():
    from r6rounds.video import JAPAN_LIVES, japan_date

    assert JAPAN_LIVES == JAPAN
    for video_id, date in JAPAN.items():
        assert japan_date(video_id) == date
        assert japan_date(f"FALCONS_VS_W7M_{video_id}") == date            # pasta de resultados do vídeo
    for other in ("3fws9JLWGSY", "partida", "", None, "x_c0CVOf1RSGsX", "c0CVOf1RSGs_2"):
        assert japan_date(other) is None


def test_combined_sheet_uses_the_japan_date_for_videos_analyzed_before(tmp_path):
    """Live do Japão analisada antes (com a data daqui): na planilha geral vale a data da lista."""
    from r6rounds.report import combined_rows, write_outputs

    results = tmp_path / "resultados"
    write_outputs(VideoSource(path=tmp_path / "v.mp4", title="faze 11/3", date="2026-11-03",
                              video_id="edLh24A8LeU"), _maps((BANK.upper(), "Bank")), results / "faze_11_3_edLh24A8LeU")
    write_outputs(VideoSource(path=tmp_path / "v.mp4", title="faze 5/3", date="2026-05-03", video_id="abc"),
                  _maps((BANK.upper(), "Bank")), results / "faze_5_3_abc")
    dates = {r.date for r in combined_rows(results)}
    assert dates == {"2026-11-04", "2026-05-03"}


def test_live_with_the_wrong_date_in_the_title_gets_the_date_of_the_list(tmp_path):
    """Arial: o título diz 07/10, mas a partida foi em 07/12 (a data do gabarito)."""
    from r6rounds.report import combined_rows, write_outputs
    from r6rounds.video import TITLE_DATE_FIXES, fixed_date, japan_date

    assert TITLE_DATE_FIXES == {"3HC88bMKgP4": "2026-07-12"}
    assert fixed_date("3HC88bMKgP4") == fixed_date("vs_ARIAL_-_7_10_3HC88bMKgP4") == "2026-07-12"
    assert japan_date("3HC88bMKgP4") is None                         # não é do Japão
    assert fixed_date("edLh24A8LeU") == "2026-11-04"                 # as do Japão continuam
    assert fixed_date("3fws9JLWGSY") is None and fixed_date("x_3HC88bMKgP4X") is None
    results = tmp_path / "resultados"
    write_outputs(VideoSource(path=tmp_path / "v.mp4", title="vs ARIAL - 7/10", date="2026-07-10",
                              video_id="3HC88bMKgP4"), _maps((BANK.upper(), "Bank")),
                  results / "vs_ARIAL_-_7_10_3HC88bMKgP4")
    assert {r.date for r in combined_rows(results)} == {"2026-07-12"}  # analisada antes da lista


# ---------------------------------------------------------------- abreviações dos times

import pytest  # noqa: E402

from r6rounds.answers import AnswerKey, find_key, known_team  # noqa: E402
from r6rounds.report import opponent_name  # noqa: E402


@pytest.mark.parametrize("short, team", [
    ("SR", "SHOPIFY"), ("4F", "PACKER"), ("FF", "PACKER"), ("4FUN", "PACKER"), ("5F", "FIVE FEARS"),
    ("C9", "CLOUD9"), ("WC", "WILDCARD"), ("FLC", "FALCONS"), ("TL", "TEAM LIQUID"), ("DZ", "DARKZERO"),
    ("DZ AC", "DARKZERO AC"), ("dz ac", "DARKZERO AC"), ("OL", "OUTLAST"), ("FX", "FLUXO"),
    ("Shopify Rebellion", "SHOPIFY"), ("Cloud 9", "CLOUD9"), ("DarkZero AC", "DARKZERO AC"),
    ("Five Fears", "FIVE FEARS"), ("DarkZero Academy", "DARKZERO AC"), ("CAG", "CYCLOPS"),
    ("Cyclops", "CYCLOPS"), ("DZ ACAD", "DARKZERO AC"), ("HKM", "HAKIKIMORI"), ("Hakikimori", "HAKIKIMORI"),
    ("HKKM", "HAKIKIMORI"), ("ALX", "AELIX"), ("Aelix", "AELIX"), ("ADAK", "WEIBO"), ("Weibo", "WEIBO"),
    ("WBG", "WEIBO"), ("Weibo Gaming", "WEIBO"),
])
def test_team_abbreviations_from_the_analyst(short, team):
    assert known_team(short) == team
    assert opponent_score(short, team) == 3.0


def test_team_abbreviations_in_titles_become_full_names():
    assert opponent_name("SR 6/22") == "SHOPIFY"
    assert opponent_name("vs 4FUN - 7/1") == "PACKER"
    assert opponent_name("DZ AC 7/2") == "DARKZERO AC"
    assert opponent_name("faze 11-4") == "faze"                     # time que não está na lista: como veio
    assert opponent_score("FF", "Packer") == 3.0 and opponent_score("5F", "Five Fears") == 3.0
    # títulos reais de junho: o gabarito escreve "Cyclops", "DarkZero AC" e "Shopify"
    assert opponent_name("CAG 6/14") == opponent_name("vs CAG 6/28") == "CYCLOPS"
    assert opponent_score(opponent_name("DZ ACAD 6/11"), "DarkZero AC") == 3.0
    assert opponent_score(opponent_name("SR 6/22"), "Shopify") == 3.0
    # setembro: HKM = Hakikimori (pedido do analista); data só com espaço; "M80 - 9/2"
    assert opponent_name("vs HKM 9 30") == "HAKIKIMORI"
    assert opponent_score(opponent_name("vs HKM 9 30"), "Hakikimori") == 3.0
    assert opponent_name("vs SSG 9 30") == "SSG"
    assert opponent_name("vs M80 - 9/2") == "M80"
    # outubro: "HKKM" no título também é a Hakikimori; ALX = Aelix
    assert opponent_name("vs HKKM 10/13") == "HAKIKIMORI"
    assert opponent_name("vs ALX 10/5") == "AELIX"


def test_known_team_followed_by_junk_in_the_title():
    # Título real: "x 5f dbnhdbhcbhb" (sem data, com letras soltas depois do time).
    assert opponent_name("x 5f dbnhdbhcbhb") == "FIVE FEARS"
    assert opponent_score(opponent_name("x 5f dbnhdbhcbhb"), "Five Fears") == 3.0
    assert opponent_name("DZ AC xyz 7/2") == "DARKZERO AC"      # o nome mais longo da lista vale
    # palavra de outro time do mesmo clube depois: não é o time principal
    assert opponent_name("TL ACADEMY 7/2") == "TL ACADEMY"
    assert opponent_score(opponent_name("TL ACADEMY 7/2"), "Team Liquid") == 0
    assert opponent_name("faze clan 11-4") == "faze clan"            # time que não está na lista: como veio


def test_old_sheet_with_junk_after_the_team_finds_its_answer_key(tmp_path):
    """planilha.xlsx analisada na 0.12.1 com adversário "5f dbnhdbhcbhb": na planilha geral vira FIVE FEARS."""
    from test_links import _xlsx

    from r6rounds.report import combined_rows

    titles = ["Adversário", "Round", "Mapa", "Resultado", "Data", "Placar final", "Observação", "Gabarito"]
    head = [(f"{c}1", t, "s", None) for c, t in zip("ABCDEFGH", titles)]
    body = []
    for r, (n, res) in enumerate([(1, "W"), (2, "L")], start=2):
        body += [(f"A{r}", "5f dbnhdbhcbhb", "s", None), (f"B{r}", str(n), "n", None),
                 (f"C{r}", "Fortress", "s", None), (f"D{r}", res, "s", None), (f"E{r}", "46180", "n", None)]
    (tmp_path / "res" / "v").mkdir(parents=True)
    _xlsx(tmp_path / "res" / "v" / "planilha.xlsx", [("Rounds", head + body)])
    assert {row[3] for row in combined_rows(tmp_path / "res")} == {"FIVE FEARS"}


def test_known_teams_never_match_another_known_team():
    assert opponent_score("DZ", "DARKZERO AC") == 0 and opponent_score("DZ AC", "DarkZero") == 0
    assert opponent_score("DZ", "DarkZero Academy") == 0
    assert opponent_score("TL", "FALCONS") == 0 and opponent_score("SR", "SESH") == 0
    # mesmo dia e mapa, DarkZero e DarkZero Academy na planilha: cada vídeo pega o seu
    day = dt.date(2026, 7, 2)
    main = AnswerKey("DARKZERO", day, "Bank", {1: "W"})
    academy = AnswerKey("DarkZero AC", day, "Bank", {1: "L"})
    assert find_key([main, academy], "Bank", "2026-07-02", opponent_name("DZ 7/2"))[0] is main
    assert find_key([main, academy], "Bank", "2026-07-02", opponent_name("DZ AC 7/2"))[0] is academy
    # live depois da meia-noite: a abreviação conta como o nome certo
    assert find_key([academy], "Bank", "2026-07-03", opponent_name("DZ AC 7/2"))[0] is academy


# ---------------------------------------------------------------- gabarito dos bans
# Planilha de gabarito dos bans do analista: uma linha por mapa, DAY | TEAM | MAP e
# os 12 bans (nossos DEF, deles ATK, nossos ATK, deles DEF), maiúsculas e minúsculas misturadas.

LOS_HALVES = ["SNA", "YIN", "GLA", "AZA", "SMO", "MIR", "AZA", "WAM", "NOO", "MON", "SNA", "GRIM"]   # ordem dos tempos
LOS_SHEET = ["AZA", "WAM", "NOO", "MON", "SNA", "GRIM", "SNA", "YIN", "GLA", "AZA", "SMO", "MIR"]    # ordem da planilha


def _serial(day: dt.date) -> str:
    return str((day - dt.date(1899, 12, 30)).days)


def _ban_sheet(path, rows, tabs=()):
    """DAY | TEAM | MAP | 100T BANS | | | ENEMY BANS | | | 100T BANS | | | ENEMY BANS | |"""
    from r6rounds.report import _column_letter

    head = ["DAY", "TEAM", " MAP", "100T BANS", "", "", "ENEMY BANS", "", "", "100T BANS", "", "", "ENEMY BANS"]
    cells = [(f"{_column_letter(i)}1", t, "s", None) for i, t in enumerate(head) if t]
    for r, (day, team, mapa, values) in enumerate(rows, start=2):
        line = [_serial(day), team, mapa, *values]
        cells += [(f"{_column_letter(i)}{r}", v, "n" if i == 0 else "s", None) for i, v in enumerate(line) if v]
    _xlsx(path, [("(Scrim) Homepage", cells), *tabs])


def _bans(values=LOS_HALVES, we_defended_first=True):
    from r6rounds.bans import MapBans

    return MapBans(list(values), we_defended_first, [20] * 12)


def test_each_answer_file_is_recognized_by_its_titles(tmp_path):
    """Quantas planilhas o analista quiser: cada aba é de W/L ou de bans, pelos títulos."""
    from r6rounds.answers import read_answer_file

    _sheet(tmp_path / "wl.xlsx")
    _ban_sheet(tmp_path / "bans.xlsx", [(dt.date(2026, 11, 1), "LOS", "Fortress", [v.lower() for v in LOS_SHEET])])
    _xlsx(tmp_path / "links.xlsx", [("Links", [("A1", "https://youtu.be/abc", "s", None)])])
    wl, ban, other = (read_answer_file(tmp_path / f) for f in ("wl.xlsx", "bans.xlsx", "links.xlsx"))
    assert (wl.kind, wl.ban_keys) == ("W/L, 4 mapa(s)", None)
    assert (ban.kind, ban.keys) == ("bans, 1 mapa(s)", None)
    assert other.kind == ""
    # as duas coisas na mesma planilha, em abas diferentes
    _ban_sheet(tmp_path / "tudo.xlsx", [(dt.date(2026, 11, 1), "LOS", "Fortress", LOS_SHEET)],
               tabs=[("W/L", [("A1", "Team Name", "s", None), ("B1", "Mapa", "s", None), ("C1", "W OR L", "s", None),
                              ("D1", "Date", "s", None), ("A2", "LOS", "s", None), ("B2", "Fortress", "s", None),
                              ("C2", "w", "s", None), ("D2", "11/01/26", "s", None)])])
    assert read_answer_file(tmp_path / "tudo.xlsx").kind == "W/L, 1 mapa(s) + bans, 1 mapa(s)"


def test_ban_answer_key_in_the_analyst_layout(tmp_path):
    from r6rounds.answers import load_ban_keys

    values = ["wam", "Aza", "-", "", "?", "grim", "SNA", "yin", "gla", "kai", "mir", "ban"]
    _ban_sheet(tmp_path / "bans.xlsx", [(dt.date(2026, 11, 5), "Falcons", "Labs", values),
                                        (dt.date(2026, 11, 5), "Falcons", "", values),        # sem mapa: fora
                                        (dt.date(2026, 11, 5), "Falcons", "Bank", [""] * 12)])  # sem bans: fora
    [key] = load_ban_keys(tmp_path / "bans.xlsx")
    assert (key.opponent, key.date, key.map_name) == ("Falcons", dt.date(2026, 11, 5), "Nighthaven Labs")
    assert key.values == ["WAM", "AZA", "-", "", "?", "GRIM", "SNA", "YIN", "GLA", "KAI", "MIR", "BAN"]


def _los(tmp_path, values):
    from r6rounds.answers import load_ban_keys

    _ban_sheet(tmp_path / "bans.xlsx", [(dt.date(2026, 11, 1), "LOS", "Fortress", values)])
    maps = _maps(("WLWLWLWLWLWL", "Fortress"))
    maps[0].bans = _bans()
    return maps, VideoSource(path=tmp_path / "v.mp4", title="LOS 11/1", date="2026-11-01"), \
        load_ban_keys(tmp_path / "bans.xlsx")


def test_bans_right(tmp_path):
    maps, source, ban_keys = _los(tmp_path, [v.lower() for v in LOS_SHEET])
    [check] = compare(maps, source, None, ban_keys)
    assert check.ban_status == HIT and check.ban_mark == HIT
    assert check.text() == "Mapa 1, bans: ACERTOU (gabarito: LOS, 2026-11-01, Fortress)"   # sem gabarito de W/L


def test_bans_wrong_say_which_ones(tmp_path):
    values = list(LOS_SHEET)
    values[1] = "mav"                  # Nosso DEF 2: o programa leu WAM
    values[11] = "?"                   # Deles DEF 3: "?" no gabarito não é conferido
    values[3] = "-"                    # Deles ATK 1: o gabarito diz que não baniram
    maps, source, ban_keys = _los(tmp_path, values)
    [check] = compare(maps, source, None, ban_keys)
    assert check.ban_mark == "ERROU: Nosso DEF 2, Deles ATK 1"
    assert check.ban_differences == ["Nosso DEF 2: programa WAM, gabarito MAV",
                                     "Deles ATK 1: programa MON, gabarito -"]


def test_ban_the_program_did_not_see_is_wrong(tmp_path):
    from r6rounds.answers import ban_marks

    maps, source, ban_keys = _los(tmp_path, LOS_SHEET)
    seen = list(LOS_SHEET)
    seen[6:9] = ["?"] * 3
    assert ban_marks(ban_keys[0], seen)[0] == "ERROU: Nosso ATK 1, Nosso ATK 2, Nosso ATK 3"
    assert ban_marks(ban_keys[0], ())[0] == ""             # vídeo analisado sem ler os bans: nada a conferir
    maps[0].bans = None
    [check] = compare(maps, source, None, ban_keys)
    assert check.ban_status is None and "não foram lidos" in check.text()


def test_both_answer_files_after_the_analysis(tmp_path):
    """W/L e bans em planilhas separadas: as duas conferidas, a planilha do vídeo
    ganha "Gabarito bans" (bans errados em vermelho) e a planilha geral também."""
    import re
    import zipfile

    from r6rounds.job import JobResult, JobSettings, finish_video
    from r6rounds.report import BORDERED, read_sheet, write_outputs

    _sheet(tmp_path / "wl.xlsx")
    values = list(LOS_SHEET)
    values[3] = "thatcher"                                                  # Deles ATK 1 errado
    _ban_sheet(tmp_path / "bans.xlsx", [(dt.date(2026, 5, 3), "FaZe", "Bank", values)])
    maps = _maps((BANK.upper(), "Bank"))
    maps[0].bans = _bans()
    source = VideoSource(path=tmp_path / "v.mp4", title="faze 5/3", date="2026-05-03")
    results = tmp_path / "resultados"
    out = write_outputs(source, maps, results / "a")
    result = JobResult(source, maps, out)
    logs = []
    finish_video(result, JobSettings(output_dir=results), [str(tmp_path / "wl.xlsx"), str(tmp_path / "bans.xlsx")],
                 log=logs.append)
    [check] = result.checks
    assert (check.status, check.ban_status) == (HIT, MISS)
    rows = read_sheet(out / "planilha.xlsx")
    assert rows[-1].ban_check == "ERROU: Deles ATK 1" and rows[-1].bans == tuple(LOS_SHEET)
    assert all(r.ban_check == "" for r in rows[:-1])
    # célula do ban errado em vermelho (estilo 6), as outras centralizadas (5); última linha: + BORDERED
    sheet = zipfile.ZipFile(out / "planilha.xlsx").read("xl/worksheets/sheet1.xml").decode()
    styles = dict(re.findall(r'<c r="([A-Z]+)13"[^>]*? s="(\d+)"', sheet))
    assert styles["L"] == str(6 + BORDERED) and styles["I"] == styles["M"] == str(5 + BORDERED)   # L = Deles ATK 1
    assert styles["U"] == str(4 + BORDERED)                                                       # Gabarito bans
    text = (out / "gabarito.txt").read_text(encoding="utf-8")
    assert "wl.xlsx (W/L, 4 mapa(s))" in text and "bans.xlsx (bans, 1 mapa(s))" in text
    assert "Mapa 1: ACERTOU" in text and "Mapa 1, bans: ERROU" in text and "Deles ATK 1: programa MON" in text
    general = read_sheet(results / "planilha_geral.xlsx")
    assert general[-1].ban_check == "ERROU: Deles ATK 1"


def test_combined_sheet_checks_the_bans_of_videos_analyzed_before(tmp_path):
    from r6rounds.answers import load_ban_keys
    from r6rounds.report import combined_rows, write_outputs

    _ban_sheet(tmp_path / "bans.xlsx", [(dt.date(2026, 5, 3), "FaZe", "Bank", LOS_SHEET)])
    maps = _maps((BANK.upper(), "Bank"))
    maps[0].bans = _bans()
    results = tmp_path / "resultados"
    write_outputs(VideoSource(path=tmp_path / "v.mp4", title="faze 5/3", date="2026-05-03"), maps, results / "a")
    assert combined_rows(results)[-1].ban_check == ""                       # analisado sem conferir
    rows = combined_rows(results, None, load_ban_keys(tmp_path / "bans.xlsx"))
    assert rows[-1].ban_check == HIT and all(r.ban_check == "" for r in rows[:-1])


def test_sheet_from_0_14_0_is_read_in_the_new_ban_order(tmp_path):
    """Na 0.14.0 os bans iam na ordem dos tempos ("Ban 1 nosso"...): lidos de volta na ordem de agora."""
    from r6rounds.report import _HALF_ORDER_TITLES, _column_letter, read_sheet

    titles = ["Adversário", "Round", "Mapa", "Resultado", "Data", "Placar final", "Observação", "Gabarito",
              *_HALF_ORDER_TITLES]
    line = ["LOS", "12", "Fortress", "W", "46327", "7x5", "", "", *LOS_HALVES]
    cells = [(f"{_column_letter(i)}1", t, "s", None) for i, t in enumerate(titles)]
    cells += [(f"{_column_letter(i)}2", v, "n" if v.isdigit() else "s", None) for i, v in enumerate(line) if v]
    (tmp_path / "v").mkdir()
    _xlsx(tmp_path / "v" / "planilha.xlsx", [("Rounds", cells)])
    [row] = read_sheet(tmp_path / "v" / "planilha.xlsx")
    assert row.bans == tuple(LOS_SHEET)
    # começando atacando: os nossos bans do 1º tempo são defensores
    line[8:20] = ["MIR", "KAI", "AZA", "SNA", "ACE", "-", "ASH", "THE", "BB", "WAM", "VAL", "?"]
    cells = [c for c in cells if not c[0].endswith("2")]
    cells += [(f"{_column_letter(i)}2", v, "n" if v.isdigit() else "s", None) for i, v in enumerate(line) if v]
    _xlsx(tmp_path / "v" / "planilha.xlsx", [("Rounds", cells)])
    [row] = read_sheet(tmp_path / "v" / "planilha.xlsx")
    assert row.bans == ("MIR", "KAI", "AZA", "SNA", "ACE", "-", "ASH", "THE", "BB", "WAM", "VAL", "?")


def test_file_that_is_not_an_answer_key(tmp_path):
    from r6rounds.job import JobResult, check_answers
    from r6rounds.report import write_outputs

    _xlsx(tmp_path / "links.xlsx", [("Links", [("A1", "https://youtu.be/abc", "s", None)])])
    _sheet(tmp_path / "wl.xlsx")
    maps = _maps((BANK.upper(), "Bank"))
    source = VideoSource(path=tmp_path / "v.mp4", title="faze 5/3", date="2026-05-03")
    result = JobResult(source, maps, write_outputs(source, maps, tmp_path / "out"))
    logs = []
    keys, ban_keys, kill_keys = check_answers(result, [str(tmp_path / "links.xlsx"), str(tmp_path / "wl.xlsx")], log=logs.append)
    assert result.answers_error == "não achei gabarito de W/L, de bans nem de kills em links.xlsx"
    assert len(keys) == 4 and ban_keys is None and kill_keys is None and result.checks[0].status == HIT  # a outra foi conferida
    assert not result.checks[0].bans_checked


def test_command_line_takes_any_number_of_answer_files():
    from r6rounds.cli import build_parser

    args = build_parser().parse_args(["v.mp4", "--gabarito", "wl.xlsx", "--gabarito", "bans.xlsx"])
    assert args.gabarito == ["wl.xlsx", "bans.xlsx"]
