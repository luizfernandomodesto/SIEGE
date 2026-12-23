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
    # um time CONHECIDO no título (TEAMS) que não é o da planilha: sem gabarito (e não ERROU)
    checks = compare(maps, VideoSource(path=tmp_path / "v.mp4", title="TL 6/17", date="2026-06-17"), keys)
    assert all(c.status is None and not c.opponent_note for c in checks)
    assert "contra SESH, não contra TEAM LIQUID" in checks[0].text()


def _two_days(tmp_path, extra=()):
    """Gabarito do SESH em 17/06 (Fortress, Lair, Bank) e da C9 em 16/06 (Fortress, Bank), com ``extra``
    (linhas "time;mapa;resultados;data")."""
    sesh = {"Fortress": "wwwwwwwwlwww", "Lair": "lwlwwwwwwwww", "Bank": "lwwwwwwwlwlw"}
    lines = ["Team Name;Round Number;Mapa;W OR L;Date"]
    for mapa in ("Fortress", "Bank"):
        lines += [f"Cloud9;{n};{mapa};{'l' if n % 2 else 'w'};06/16/26" for n in range(1, 13)]
    for mapa, res in sesh.items():
        lines += [f"SESH;{n};{mapa};{r};06/17/26" for n, r in enumerate(res, start=1)]
    for team, mapa, res, day in extra:
        lines += [f"{team};{n};{mapa};{r};{day}" for n, r in enumerate(res, start=1)]
    path = tmp_path / "g.csv"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return load_answer_keys(path), _maps(*[(res.upper(), mapa) for mapa, res in sesh.items()])


def test_unknown_opponent_in_the_title_is_checked_by_the_day_and_the_map(tmp_path):
    """Pedido do analista (18/12): a live contra um time de nome que o programa não conhece (como o "5 Fears"
    antes de entrar na lista) ficava sem conferência nenhuma. Sem dúvida no dia (um mapa daquele contra um
    time só), o mapa é conferido pelo dia e pelo mapa, e o gabarito.txt diz isso."""
    keys, maps = _two_days(tmp_path)
    checks = compare(maps, VideoSource(path=tmp_path / "v.mp4", title="FaZe 6/17", date="2026-06-17"), keys)
    assert [c.status for c in checks] == [HIT, HIT, HIT] and all(c.key.opponent == "SESH" for c in checks)
    text = checks[0].text()
    assert text.startswith('Mapa 1: o adversário do título ("FaZe") não está na planilha: conferido pelo dia '
                           'e pelo mapa, contra SESH\nMapa 1: ACERTOU (gabarito: SESH, 2026-06-17, Fortress)')
    # só no dia do vídeo: com a data de 18/06, nada (o dia vizinho não entra)
    checks = compare(maps, VideoSource(path=tmp_path / "v.mp4", title="FaZe 6/18", date="2026-06-18"), keys)
    assert all(c.status is None and not c.opponent_note for c in checks)


def test_unknown_opponent_is_checked_in_the_video_sheet_and_in_the_combined_sheet(tmp_path):
    """A planilha do vídeo, a geral (refeita com a planilha de gabaritos) e o gabarito.txt usam a mesma
    regra do adversário desconhecido."""
    from r6rounds.job import JobResult, JobSettings, finish_video
    from r6rounds.report import COMBINED_SHEET_FILE, combined_rows, read_sheet, write_outputs

    keys, maps = _two_days(tmp_path)
    results = tmp_path / "resultados"
    source = VideoSource(path=tmp_path / "v.mp4", title="FaZe 6/17", date="2026-06-17")
    out = write_outputs(source, maps, results / "a")
    result = JobResult(source, maps, out)
    finish_video(result, JobSettings(output_dir=results), str(tmp_path / "g.csv"), log=lambda _: None)
    assert [r[6] for r in read_sheet(out / "planilha.xlsx")] == ["ACERTOU"] * 36
    assert [r[6] for r in read_sheet(results / COMBINED_SHEET_FILE)] == ["ACERTOU"] * 36
    assert [r.mark for r in combined_rows(results, keys)] == ["ACERTOU"] * 36
    assert "conferido pelo dia e pelo mapa, contra SESH" in (out / "gabarito.txt").read_text(encoding="utf-8")


def _faze(tmp_path, keys, maps, day="2026-06-17", title="FaZe", listed=None):
    m, d = int(day[5:7]), int(day[8:])
    source = VideoSource(path=tmp_path / "v.mp4", title=f"{title} {m}/{d}", date=day)
    return compare(maps, source, keys, listed=listed)


def test_unknown_opponent_with_a_doubt_on_the_day_is_not_checked(tmp_path):
    """"Dois Bank no mesmo dia contra dois adversários diferentes" (o exemplo do analista) é dúvida: com
    qualquer dúvida no dia, o vídeo inteiro fica sem conferência (o mapa da dúvida pode ser o do vídeo e
    os outros, de outro jogo), e o gabarito.txt diz por quê."""
    keys, maps = _two_days(tmp_path, [("Outlast", "Bank", "wwwwwwwwwwww", "06/17/26")])
    checks = _faze(tmp_path, keys, maps)
    assert all(c.status is None for c in checks)
    assert checks[0].text().startswith('Mapa 1: o adversário do título ("FaZe") não está na planilha, e a planilha '
                                       'tem Bank contra mais de um time em 2026-06-17 (SESH, Outlast): sem conferência')
    # o time e a academia dele no mesmo dia e mapa também são dois jogos
    keys, maps = _two_days(tmp_path, [("SESH Academy", "Bank", "wwwwwwwwwwww", "06/17/26")])
    assert all(c.status is None for c in _faze(tmp_path, keys, maps))
    # o mesmo time escrito de dois jeitos (uma grafia em cada linha) não é dúvida
    keys, maps = _two_days(tmp_path, [("SESH Esports", "Clubhouse", "wwwwwwwwwwww", "06/17/26")])
    club = _maps(("W" * 12, "Clubhouse"), ("WWWWWWWWLWWW", "Fortress"))
    checks = _faze(tmp_path, keys, club)
    assert [c.status for c in checks] == [HIT, HIT]
    assert [c.key.opponent for c in checks] == ["SESH Esports", "SESH"]
    # os mapas do vídeo batem com times diferentes no dia: nenhum é conferido
    keys, maps = _two_days(tmp_path, [("Outlast", "Lair", "wwwwwwwwwwww", "06/16/26")])
    checks = _faze(tmp_path, keys, maps, "2026-06-16")
    assert all(c.status is None for c in checks)
    assert "batem com times diferentes nesse dia (Cloud9, Outlast): sem conferência" in checks[0].text()
    # um mapa do vídeo que não está no dia: o jogo do dia pode ser outro
    keys, maps = _two_days(tmp_path)
    four = maps + _maps(("W" * 12, "Villa"))
    checks = _faze(tmp_path, keys, four)
    assert all(c.status is None for c in checks)
    assert ("Villa do vídeo não está na planilha em 2026-06-17 (o jogo de SESH nesse dia pode ser outro): "
            "sem conferência") in checks[0].text()
    # outro jogo do dia vizinho com tantos mapas do vídeo quanto o do dia: a live pode ser de outro dia
    fortress_bank = [m for m in maps if m.name in ("Fortress", "Bank")]
    checks = _faze(tmp_path, keys, fortress_bank)
    assert all(c.status is None for c in checks)
    assert ("Cloud9 (2026-06-16) tem tantos mapas do vídeo quanto SESH em 2026-06-17: sem conferência "
            "(a live pode ser de outro dia)") in checks[0].text()
    # o título bate com um time da planilha em outro mapa do dia: procura como sempre (o Clubhouse do
    # SESH não está no dia: não é conferido contra outro time)
    keys, maps = _two_days(tmp_path, [("Outlast", "Clubhouse", "wwwwwwwwwwww", "06/17/26")])
    checks = _faze(tmp_path, keys, _maps(("W" * 12, "Clubhouse")), title="SESH")
    assert checks[0].status is None and "contra Outlast, não contra SESH" in checks[0].text()


def test_unknown_opponent_is_never_checked_against_another_squad(tmp_path):
    """A academia (ou o time feminino) não é o time principal: "TL Academy" no título com a Team Liquid na
    planilha fica sem conferência; e "M8" não é "M80", nem "LOS" é "LOS Academy", na hora de contar os
    times do dia."""
    from r6rounds.answers import _same_team

    assert not _same_team("M8", "M80") and not _same_team("LOS", "LOS Academy")
    assert _same_team("Team BDS", "BDS") and _same_team("SESH", "SESH Esports")
    for title, team in [("TL Academy", "Team Liquid"), ("C9 Academy", "Cloud9"), ("FURIA Academy", "FURIA Esports")]:
        lines = ["Team Name;Round Number;Mapa;W OR L;Date"]
        lines += [f"{team};{n};Bank;{'w' if n % 3 else 'l'};06/17/26" for n in range(1, 13)]
        (tmp_path / "g.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
        keys = load_answer_keys(tmp_path / "g.csv")
        maps = _maps(("".join("W" if n % 3 else "L" for n in range(1, 13)), "Bank"))
        checks = _faze(tmp_path, keys, maps, title=title)
        assert checks[0].status is None, (title, team)
        assert "conferido pelo dia e pelo mapa" not in checks[0].text()


def test_unknown_opponent_counts_the_blank_rows_of_the_answer_key(tmp_path):
    """A partida listada na planilha e ainda em branco (sem W/L) também é um jogo do dia: o Bank do Outlast
    em branco no mesmo dia do Bank do SESH é dúvida, como se estivesse preenchido."""
    from r6rounds.answers import listed_rows, read_answer_file

    keys, maps = _two_days(tmp_path)
    text = (tmp_path / "g.csv").read_text(encoding="utf-8")
    text += "".join(f"Outlast;{n};Bank;;06/17/26\n" for n in range(1, 13))
    (tmp_path / "g.csv").write_text(text, encoding="utf-8")
    file = read_answer_file(tmp_path / "g.csv")
    assert all(k.opponent != "Outlast" for k in file.keys)          # em branco: fora do gabarito
    assert [c.status for c in _faze(tmp_path, file.keys, maps)] == [HIT, HIT, HIT]
    checks = _faze(tmp_path, file.keys, maps, listed=listed_rows([file]))
    assert all(c.status is None for c in checks)
    assert "Bank contra mais de um time em 2026-06-17 (SESH, Outlast)" in checks[0].text()


def test_unknown_opponent_with_an_unnamed_map_is_not_checked(tmp_path):
    """O mapa do vídeo sem nome lido pode ser de outro jogo do dia: o vídeo inteiro fica sem conferência,
    na janela, na planilha do vídeo e na geral (a geral tem o mapa como "Mapa 4")."""
    from r6rounds.job import JobResult, JobSettings, finish_video
    from r6rounds.report import COMBINED_SHEET_FILE, read_sheet, write_outputs

    keys, maps = _two_days(tmp_path)
    unnamed = _maps(("W" * 12, "Bank"))[0]
    unnamed.number, unnamed.name = 4, None
    four = maps + [unnamed]
    checks = _faze(tmp_path, keys, four)
    assert all(c.status is None for c in checks)
    assert "um mapa do vídeo ficou sem nome (pode ser outro jogo do dia): sem conferência" in checks[0].text()
    results = tmp_path / "resultados"
    source = VideoSource(path=tmp_path / "v.mp4", title="FaZe 6/17", date="2026-06-17")
    out = write_outputs(source, four, results / "a")
    finish_video(JobResult(source, four, out), JobSettings(output_dir=results), str(tmp_path / "g.csv"),
                 log=lambda _: None)
    assert {r[6] for r in read_sheet(out / "planilha.xlsx")} == {""}
    assert {r[6] for r in read_sheet(results / COMBINED_SHEET_FILE)} == {""}


def test_title_team_listed_on_the_day_is_never_replaced(tmp_path):
    """O time do título que está na planilha no dia (mesmo com o mapa ainda em branco, ou escrito de outro
    jeito, "Team BDS" para "BDS") não é "fora da planilha": procura como sempre, contra ele, e o mapa que
    ele não tem fica sem conferência (nunca é conferido contra o outro time do dia)."""
    from r6rounds.answers import listed_rows, read_answer_file

    for extra in ("Zeta;1;;;06/17/26\n", "Team Zeta;1;Lair;;06/17/26\n"):
        lines = ["Team Name;Round Number;Mapa;W OR L;Date"]
        lines += [f"SESH;{n};Bank;{r};06/17/26" for n, r in enumerate("lwwwwwwwlwlw", start=1)]
        (tmp_path / "g.csv").write_text("\n".join(lines) + "\n" + extra, encoding="utf-8")
        file = read_answer_file(tmp_path / "g.csv")
        checks = _faze(tmp_path, file.keys, _maps(("LWWWWWWWLWLW", "Bank")), title="Zeta",
                       listed=listed_rows([file]))
        assert checks[0].status is None and not checks[0].opponent_note, extra
        assert "contra SESH, não contra Zeta" in checks[0].text()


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


def test_combined_sheet_keeps_the_video_order_with_set_parts(tmp_path):
    """Subpastas do conjunto (0.17.16): na planilha geral, vídeos do mesmo dia continuam na ordem
    do nome do vídeo, como sem as subpastas, e não na da parte (a ordem em que ficaram prontos;
    e 'parte_10' vem antes de 'parte_2' no texto)."""
    from pathlib import Path

    from r6rounds.parts import without_part_folders
    from r6rounds.report import combined_rows, write_outputs

    for title, folder, played, part in [("5F 7/15 pt 1", "5F_7_15_pt_1", ("WWWWWWWLLLLL", "Bank"), "junho_parte_2"),
                                        ("5F 7/15 pt 2", "5F_7_15_pt_2", ("WLWLWLWLWLWL", "Lair"), "junho_parte_1"),
                                        ("5F 7/15 pt 3", "5F_7_15_pt_3", ("LLLLLLLWWWWW", "Border"), "junho_parte_10")]:
        source = VideoSource(path=tmp_path / "v.mp4", title=title, date="2026-07-15")
        write_outputs(source, _maps(played), tmp_path / "solto" / "junho" / folder)
        write_outputs(source, _maps(played), tmp_path / "partes" / "junho" / part / folder)

    def maps(rows):
        return [r.map for r in rows if r.round == 1]

    assert maps(combined_rows(tmp_path / "solto")) == maps(combined_rows(tmp_path / "partes")) == ["Bank", "Lair", "Border"]
    assert without_part_folders(Path("resultados", "junho", "junho_parte_2", "v", "planilha.xlsx")) == \
        Path("resultados", "junho", "v", "planilha.xlsx")
    assert without_part_folders(Path("resultados", "julho", "junho_parte_2")) == \
        Path("resultados", "julho", "junho_parte_2")         # só a subpasta do próprio conjunto


def test_result_sheets_say_labs_like_the_analyst(tmp_path):
    """O analista escreve "Labs": a planilha do vídeo e a geral também (até a de um vídeo
    analisado antes, que tinha "Nighthaven Labs"), e a conferência continua achando o
    gabarito. O rounds.csv (e com ele as lives que viram teste) fica com o nome do jogo."""
    from r6rounds.job import JobResult, JobSettings, finish_video
    from r6rounds.report import COMBINED_SHEET_FILE, SheetRow, _write_xlsx, read_sheet, write_outputs

    _sheet(tmp_path / "gabaritos.xlsx")
    results = tmp_path / "resultados"
    source = VideoSource(path=tmp_path / "v.mp4", title="faze 5/3", date="2026-05-03")
    maps = _maps(("LWLWLWLWLWLW", "Nighthaven Labs"))
    out = write_outputs(source, maps, results / "a")
    assert {r.map for r in read_sheet(out / "planilha.xlsx")} == {"Labs"}
    assert "Nighthaven Labs" in (out / "rounds.csv").read_text(encoding="utf-8-sig")
    old = [SheetRow(n, "Nighthaven Labs", r, "FaZe", "2026-05-03") for n, r in enumerate("LWLWLWLWLWLW", start=1)]
    (results / "b").mkdir(parents=True)
    _write_xlsx(old, results / "b" / "planilha.xlsx")
    finish_video(JobResult(source, maps, out), JobSettings(output_dir=results), str(tmp_path / "gabaritos.xlsx"),
                 log=lambda _: None)
    rows = read_sheet(out / "planilha.xlsx")
    assert {r.map for r in rows} == {"Labs"} and {r.mark for r in rows} == {HIT}
    combined = read_sheet(results / COMBINED_SHEET_FILE)
    assert len(combined) == 24 and {r.map for r in combined} == {"Labs"} and {r.mark for r in combined} == {HIT}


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


def test_combined_sheet_fixes_the_opponent_of_old_videos_with_vs_in_the_title(tmp_path, monkeypatch):
    """Vídeo analisado antes da 0.17.29 com "vs" no meio do título (G2 5/6: "Tryout Kason/Hotancold
    and Vivas vs G2 05/06"): a planilha dele tem o título inteiro como adversário; a geral usa o time
    depois do "vs" e acha o gabarito."""
    from r6rounds import report
    from r6rounds.answers import load_answer_keys

    _sheet(tmp_path / "gabaritos.xlsx")
    keys = load_answer_keys(tmp_path / "gabaritos.xlsx")
    results = tmp_path / "resultados"
    old = "Tryout Kason/Hotancold and Vivas vs faze"             # como a 0.17.28 gravava
    monkeypatch.setattr(report, "source_opponent", lambda source: old)
    report.write_outputs(VideoSource(path=tmp_path / "v.mp4", title=old + " 5/3", date="2026-05-03"),
                         _maps((BANK.upper(), "Bank")), results / "a")
    monkeypatch.undo()
    assert {r.opponent for r in report.read_sheet(results / "a" / report.SHEET_FILE)} == {old}
    rows = report.combined_rows(results, keys)
    assert {r.opponent for r in rows} == {"faze"} and all(r.mark == "ACERTOU" for r in rows)
    # o título sem adversário ("Tryout Kason/Hotancold and Vivas 05/05"): vale só dia + mapa
    old = "Tryout Kason/Hotancold and Vivas"
    monkeypatch.setattr(report, "source_opponent", lambda source: old)
    report.write_outputs(VideoSource(path=tmp_path / "v.mp4", title=old + " 5/3", date="2026-05-03"),
                         _maps((BANK.upper(), "Bank")), results / "a")
    monkeypatch.undo()
    rows = report.combined_rows(results, keys)
    assert {r.opponent for r in rows} == {""} and all(r.mark == "ACERTOU" for r in rows)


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


def test_live_with_the_wrong_opponent_in_the_title_is_checked_against_the_right_one(tmp_path):
    """SSG 8/17: o título diz "8/17 5f ghkymkh", mas o adversário foi o SSG (pelo analista). Sem a
    lista, o gabarito (do SSG) nunca era usado: o vídeo ficava sem conferência de W/L."""
    from r6rounds.report import combined_rows, source_opponent, write_outputs
    from r6rounds.video import TITLE_OPPONENT_FIXES, fixed_opponent

    assert TITLE_OPPONENT_FIXES == {"Cq3jGjl18Yk": "SSG", "c0CVOf1RSGs": "Weibo", "Aip7hWleBzQ": "Tucano"}
    assert fixed_opponent("Cq3jGjl18Yk") == fixed_opponent("8_17_5f_ghkymkh_Cq3jGjl18Yk") == "SSG"
    assert fixed_opponent("adakjdnajkndjanjdnajnd_c0CVOf1RSGs") == "Weibo"
    assert fixed_opponent("ELI_-_EU_05_28_Aip7hWleBzQ") == "Tucano"     # Tucano 5/28 (0.17.31)
    assert fixed_opponent("3HC88bMKgP4") is None and fixed_opponent("x_Cq3jGjl18YkX") is None
    title = "8/17 5f ghkymkh"
    assert opponent_name(title) == "FIVE FEARS"                       # o que o título diz
    by_id = VideoSource(path=tmp_path / "Cq3jGjl18Yk_1080p.mp4", title=title, date="2026-08-17",
                        video_id="Cq3jGjl18Yk")
    by_folder = VideoSource(path=tmp_path / "8_17_5f_ghkymkh_Cq3jGjl18Yk", title=title, date="2026-08-17")
    other = VideoSource(path=tmp_path / "v.mp4", title=title, date="2026-08-17", video_id="abc")
    assert source_opponent(by_id) == source_opponent(by_folder) == "SSG"
    assert source_opponent(other) == "FIVE FEARS" and source_opponent(None) == ""
    assert opponent_name("Weibo") == "WEIBO"
    keys = [AnswerKey("SSG", dt.date(2026, 8, 17), "Bank", {n + 1: x.upper() for n, x in enumerate(BANK)})]
    maps = _maps((BANK.upper(), "Bank"))
    assert compare(maps, other, keys)[0].key is None                   # de outro time: nunca usado
    for source in (by_id, by_folder):
        check = compare(maps, source, keys)[0]
        assert check.key is keys[0] and check.status is not None
    # análise feita antes da lista: a planilha geral passa a dizer SSG
    results = tmp_path / "resultados"
    write_outputs(other, maps, results / "8_17_5f_ghkymkh_Cq3jGjl18Yk")
    assert {r.opponent for r in combined_rows(results)} == {"SSG"}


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
    ("WBG", "WEIBO"), ("Weibo Gaming", "WEIBO"), ("BFX", "FEARX"), ("FearX", "FEARX"), ("BNK FearX", "FEARX"),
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
    # maio: o título real da G2 5/6 tem "vs" no meio; o gabarito escreve "G2"
    assert opponent_score(opponent_name("Tryout Kason/Hotancold and Vivas vs G2 05/06"), "G2") == 3.0
    assert opponent_score(opponent_name("Tryout Kason/Hotancold and Vivas vs WEIBO 05/06"), "Weibo") == 3.0
    assert opponent_score(opponent_name("Tryout Kason/Hotancold and Vivas vs 5 Fears 05/07"), "Five Fears") == 3.0
    assert opponent_name("Tryout Kason/Hotancold and Vivas 05/05") == ""
    # dois adversários na mesma live: o gabarito de cada um bate
    assert opponent_score(opponent_name("100T vs G2 vs Falcons 5/5"), "G2") >= 2.0
    assert opponent_score(opponent_name("100T vs G2 vs Falcons 5/5"), "Falcons") > 0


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
    """DAY | TEAM | MAP | 100T BANS | | | ENEMY BANS | | | 100T BANS | | | ENEMY BANS | |

    Linha com um 5º item (o placar final do mapa): a tabela ganha a coluna RESULT depois dos bans,
    como na Homepage do analista."""
    from r6rounds.report import _column_letter

    head = ["DAY", "TEAM", " MAP", "100T BANS", "", "", "ENEMY BANS", "", "", "100T BANS", "", "", "ENEMY BANS"]
    if any(len(row) > 4 for row in rows):
        head += ["", "", "RESULT"]
    cells = [(f"{_column_letter(i)}1", t, "s", None) for i, t in enumerate(head) if t]
    for r, (day, team, mapa, values, *score) in enumerate(rows, start=2):
        line = [_serial(day), team, mapa, *values, *score]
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


def test_the_tab_of_the_times_is_never_an_answer_key(tmp_path):
    """A aba "Kill Timings" da planilha oficial tem Date, Team, Map, Round, Side, W/L e Bomb em cada linha, uma por kill:
    com ela na planilha, os gabaritos de W/L, bans, kills, placar e bomb são exatamente os de antes."""
    from test_oficial import HEADER, block, translated

    from r6rounds import answers
    from r6rounds.oficial_relogio import HEADER as CLOCK
    from r6rounds.oficial_relogio import TAB
    from r6rounds.report import _column_letter

    def tab(name, rows):
        def cell(value):
            return (_serial(dt.date.fromisoformat(value)), "n") if isinstance(value, str) and value[:4].isdigit() else (
                (str(int(value)), "n") if isinstance(value, (int, float)) else (value, "s"))
        return name, [(f"{_column_letter(i)}{r}", *cell(v), None) for r, row in enumerate(rows, start=1)
                      for i, v in enumerate(row) if v != ""]

    kills = {n: {"Atom Kills": n % 3, "GMZ Kills": 1, "Kason Died": True, "Bomb": "(Fortress) Bedroom / Commanders"}
             for n in range(1, 13)}
    data = [HEADER, *block("LOS", "2026-11-01", "Fortress", 1, "WLWLWLWLWLWL", kills)]
    # (como estaria na oficial: com o resultado trocado e outra bomb, o que se vê se ela for lida)
    clock = [CLOCK, *(["2026-11-01", "LOS", "Fortress", n, "Defesa", "L", "(Fortress) Kitchen / Cafeteria", who, "Kill", "2:20", "",
                       "https://www.youtube.com/watch?v=abcdefghijk&amp;t=300s"] for n in range(1, 13) for who in ("Atom", "GMZ"))]
    bans = [(dt.date(2026, 11, 1), "LOS", "Fortress", LOS_SHEET, "6x6")]
    _ban_sheet(tmp_path / "antes.xlsx", bans, tabs=[tab("Dados das Taticas", data)])
    want = answers.read_answer_file(tmp_path / "antes.xlsx")
    assert want.kind.count("1 mapa(s)") == 3 and want.keys[0].results[1] == "W"
    for i, (rows, name) in enumerate(((clock, TAB), ([["minhas contas"], *clock], TAB), (clock, "Cópia"))):
        file = tmp_path / f"depois{i}.xlsx"
        _ban_sheet(file, bans, tabs=[tab(name, rows), tab("Dados das Taticas", data)])
        assert repr(answers.read_answer_file(file)).replace(file.name, "antes.xlsx") == repr(want)
        assert len(answers.read_tables(file)) == 3 and len(answers.answer_tables(file)) == 2
    # a aba com os nomes em inglês (23/12) é o mesmo gabarito
    english = translated({"cabecalho": data[0], "linhas": data[1:]})
    rows = [english["cabecalho"], *english["linhas"]]
    assert "Player" in rows[0] and rows[1][rows[0].index("Side")] == "Attack"
    _ban_sheet(tmp_path / "inglês.xlsx", bans, tabs=[tab("Round Data", rows), tab(TAB, clock)])
    assert repr(answers.read_answer_file(tmp_path / "inglês.xlsx")).replace("inglês.xlsx", "antes.xlsx") == repr(want)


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
    assert styles["N"] == str(6 + BORDERED) and styles["K"] == styles["O"] == str(5 + BORDERED)   # N = Deles ATK 1
    assert styles["W"] == str(4 + BORDERED)                                                       # Gabarito bans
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


# --------------------------------------------------------------------------
# Gabarito do placar final: a coluna RESULT da linha do mapa (a mesma planilha dos bans)
# --------------------------------------------------------------------------

def test_score_value_reads_the_ways_a_final_score_is_typed():
    from r6rounds.answers import score_value

    assert [score_value(t) for t in ("7x5", "7 X 5", " 07x05 ", "7×5", "7-5", "7:5", "8 – 7")] == ["7x5"] * 6 + ["8x7"]
    assert [score_value(t) for t in ("", "W", "7", "7x", "x5", "7x5 W", "7x5x3", "123x4", "sete a cinco", None)] == [
        ""] * 10


def test_result_column_is_the_final_score_answer_key(tmp_path):
    """A coluna RESULT da linha do mapa (a Homepage do analista) é o gabarito do placar final. O mapa
    só com o placar (bans ainda em branco) entra, e a planilha diz o que tem."""
    from r6rounds.answers import load_ban_keys, read_answer_file

    day = dt.date(2026, 11, 1)
    _ban_sheet(tmp_path / "home.xlsx", [(day, "LOS", "Fortress", LOS_SHEET, "7 X 5"),
                                        (day, "LOS", "Bank", [""] * 12, "5x7"),         # só o placar
                                        (day, "LOS", "Chalet", [""] * 12, ""),          # nada preenchido: fora
                                        (day, "LOS", "Labs", LOS_SHEET, "W")])          # RESULT sem placar
    keys = load_ban_keys(tmp_path / "home.xlsx")
    assert [(k.map_name, k.score, k.has_bans) for k in keys] == [
        ("Fortress", "7x5", True), ("Bank", "5x7", False), ("Nighthaven Labs", "", True)]
    assert [k.position for k in keys] == [0, 1, 2]
    assert read_answer_file(tmp_path / "home.xlsx").kind == "bans e placar final, 3 mapa(s)"


def _los_score(tmp_path, score, values=LOS_SHEET):
    """LOS 11/1, Fortress (o programa: 7x5) com ``score`` no RESULT; o Bank da mesma planilha tem placar."""
    from r6rounds.answers import load_ban_keys

    day = dt.date(2026, 11, 1)
    _ban_sheet(tmp_path / "bans.xlsx", [(day, "LOS", "Fortress", values, score), (day, "LOS", "Bank", LOS_SHEET, "7x3")])
    maps = _maps(("WLWLWLWLWLWW", "Fortress"))
    maps[0].bans = _bans()
    return maps, VideoSource(path=tmp_path / "v.mp4", title="LOS 11/1", date="2026-11-01"), \
        load_ban_keys(tmp_path / "bans.xlsx")


def test_final_score_right_and_wrong(tmp_path):
    maps, source, ban_keys = _los_score(tmp_path, "7x5")
    [check] = compare(maps, source, None, ban_keys)
    assert (check.score_status, check.score_mark, check.score_ours) == (HIT, HIT, "7x5")
    assert check.text().split("\n") == ["Mapa 1, placar final: ACERTOU, 7x5 (gabarito: LOS, 2026-11-01, Fortress)",
                                        "Mapa 1, bans: ACERTOU (gabarito: LOS, 2026-11-01, Fortress)"]
    # o nosso time vem primeiro: 5x7 no gabarito é perder de 7 a 5, não é o 7x5 do programa
    maps, source, ban_keys = _los_score(tmp_path, "5x7")
    [check] = compare(maps, source, None, ban_keys)
    assert (check.score_status, check.score_mark, check.score_ours) == (MISS, "ERROU: gabarito 5x7", "7x5")
    assert check.text().split("\n")[0] == ("Mapa 1, placar final: ERROU, programa 7x5, gabarito 5x7 "
                                           "(gabarito: LOS, 2026-11-01, Fortress)")
    assert check.ban_status == HIT                          # os bans são conferidos à parte


def test_final_score_with_a_round_the_program_did_not_decide_is_wrong(tmp_path):
    """Round com "?" não fecha com placar nenhum: é erro, como o round que o programa não achou no W/L."""
    maps, source, ban_keys = _los_score(tmp_path, "7x5")
    maps[0].rounds[3].result = "?"
    [check] = compare(maps, source, None, ban_keys)
    assert (check.score_mark, check.score_ours) == ("ERROU: gabarito 7x5", "7x4 (1 ?)")
    assert "Mapa 1, placar final: ERROU, programa 7x4 (1 ?), gabarito 7x5 (gabarito: LOS" in check.text()
    # e o mapa em que o programa perdeu o último round
    maps, source, ban_keys = _los_score(tmp_path, "7x5")
    del maps[0].rounds[-1]
    [check] = compare(maps, source, None, ban_keys)
    assert (check.score_mark, check.score_ours) == ("ERROU: gabarito 7x5", "6x5")


def test_final_score_without_an_answer(tmp_path):
    # o mapa está na planilha com o RESULT em branco (outro mapa tem): os bans continuam conferidos
    maps, source, ban_keys = _los_score(tmp_path, "")
    [check] = compare(maps, source, None, ban_keys)
    assert check.score_checked and check.score_status is None and check.score_mark == "" and check.ban_status == HIT
    assert check.text().split("\n")[0] == ("Mapa 1, placar final: sem conferência (o placar final deste mapa "
                                           "está em branco no gabarito)")
    # só o placar (os bans do mapa ainda em branco): o placar é conferido, os bans não
    maps, source, ban_keys = _los_score(tmp_path, "7x5", values=[""] * 12)
    [check] = compare(maps, source, None, ban_keys)
    assert (check.score_status, check.ban_status) == (HIT, None)
    assert check.text().split("\n")[1] == ("Mapa 1, bans: sem conferência (os bans deste mapa estão em branco no "
                                           "gabarito)")
    # o mapa não está na planilha: nem placar nem bans, e os dois dizem por quê
    chalet = _maps(("WLWLWLWLWLWW", "Chalet"))
    [check] = compare(chalet, source, None, ban_keys)
    first, second = check.text().split("\n")
    assert check.score_status is None and check.ban_status is None
    assert first.startswith("Mapa 1, placar final: sem conferência (nenhum gabarito de Chalet contra ")
    assert second.startswith("Mapa 1, bans: sem conferência (nenhum gabarito de Chalet contra ")
    # o placar de outro time (um time conhecido no título) no mesmo dia e mapa não serve
    other = VideoSource(path=tmp_path / "v.mp4", title="TL 11/1", date="2026-11-01")
    [check] = compare(maps, other, None, ban_keys)
    assert check.score_status is None and "placar final: sem conferência (o gabarito de Fortress" in check.text()
    # um nome que o programa não conhece, sem dúvida no dia: é conferido pelo dia e pelo mapa (analista, 18/12)
    other = VideoSource(path=tmp_path / "v.mp4", title="FaZe 11/1", date="2026-11-01")
    [check] = compare(maps, other, None, ban_keys)
    assert check.score_status == HIT and "conferido pelo dia e pelo mapa, contra LOS" in check.text()
    # planilha só de bans (sem a coluna RESULT): nada sobre o placar
    maps, source, ban_keys = _los(tmp_path, LOS_SHEET)
    [check] = compare(maps, source, None, ban_keys)
    assert not check.score_checked and check.score_status is None and "placar" not in check.text()


def _checked_keys(path):
    """Os gabaritos de bans/placar como a análise e a janela usam: sempre passam pelo ``combine``."""
    from r6rounds.answers import combine, read_answer_file

    return combine([read_answer_file(path)])[1]


def test_row_with_only_the_score_never_takes_the_bans_of_the_same_map_away(tmp_path):
    """O mesmo mapa em duas linhas (dia, mapa e adversário iguais), uma com os bans e outra só com
    o placar: os bans são conferidos com a linha que tem bans, como antes de o placar entrar
    (linha sem bans nunca foi gabarito de bans), e o placar com a linha que tem placar. Vale no
    caminho de verdade (``combine``, por onde a análise e a janela passam): na primeira versão
    desta regra o ``combine`` copiava o 7x5 para a linha dos bans, o mapa ficava com dois
    placares e o placar final saía "sem conferência (mais de um gabarito)"."""
    from r6rounds.answers import find_key, find_map_keys, load_ban_keys
    from r6rounds.report import combined_rows, write_outputs

    day = dt.date(2026, 11, 1)
    wrong = list(LOS_SHEET)
    wrong[1] = "mav"
    _ban_sheet(tmp_path / "home.xlsx", [(day, "LOS", "Fortress", wrong, ""), (day, "LOS", "Fortress", [""] * 12, "7x5")])
    maps = _maps(("WLWLWLWLWLWW", "Fortress"))
    maps[0].bans = _bans()
    source = VideoSource(path=tmp_path / "v.mp4", title="LOS 11/1", date="2026-11-01")
    write_outputs(source, maps, tmp_path / "resultados" / "a")
    for ban_keys in (load_ban_keys(tmp_path / "home.xlsx"), _checked_keys(tmp_path / "home.xlsx")):
        assert [(k.has_bans, k.score) for k in ban_keys] == [(True, ""), (False, "7x5")]
        assert find_key(ban_keys, "Fortress", "2026-11-01", "LOS")[0] is None            # as duas linhas juntas: empate
        [check] = compare(maps, source, None, ban_keys)
        assert (check.ban_mark, check.score_mark) == ("ERROU: Nosso DEF 2", HIT)
        assert (check.ban_key, check.score_key) == (ban_keys[0], ban_keys[1])
        assert check.text().split("\n")[:2] == ["Mapa 1, placar final: ACERTOU, 7x5 (gabarito: LOS, 2026-11-01, Fortress)",
                                                "Mapa 1, bans: ERROU (gabarito: LOS, 2026-11-01, Fortress)"]
        # a planilha geral confere do mesmo jeito
        last = combined_rows(tmp_path / "resultados", None, ban_keys)[-1]
        assert (last.ban_check, last.score_check) == ("ERROU: Nosso DEF 2", HIT)
    # sem adversário no título, as duas linhas do mesmo time ainda são o mesmo mapa
    untitled = VideoSource(path=tmp_path / "v.mp4", title="11/1", date="2026-11-01")
    [check] = compare(maps, untitled, None, _checked_keys(tmp_path / "home.xlsx"))
    assert (check.ban_mark, check.score_mark) == ("ERROU: Nosso DEF 2", HIT)
    # dois placares para o mesmo mapa (jogado duas vezes no dia): o placar fica sem conferência
    # e diz por quê; os bans, que só uma linha tem, continuam conferidos
    _ban_sheet(tmp_path / "home.xlsx", [(day, "LOS", "Fortress", wrong, "7x5"), (day, "LOS", "Fortress", [""] * 12, "5x7")])
    for ban_keys in (load_ban_keys(tmp_path / "home.xlsx"), _checked_keys(tmp_path / "home.xlsx")):
        [check] = compare(maps, source, None, ban_keys)
        assert (check.ban_mark, check.score_status, check.score_key) == ("ERROU: Nosso DEF 2", None, None)
        assert check.text().split("\n")[0].startswith("Mapa 1, placar final: sem conferência (mais de um gabarito de "
                                                      "Fortress contra ")
    # os motivos de quando a linha existe e falta só aquilo
    _ban_sheet(tmp_path / "home.xlsx", [(day, "LOS", "Fortress", [""] * 12, "7x5"), (day, "LOS", "Bank", LOS_SHEET, "")])
    for ban_keys in (load_ban_keys(tmp_path / "home.xlsx"), _checked_keys(tmp_path / "home.xlsx")):
        assert find_map_keys(ban_keys, "Fortress", "2026-11-01", "LOS") == (
            None, "os bans deste mapa estão em branco no gabarito", ban_keys[0], "")
        assert find_map_keys(ban_keys, "Bank", "2026-11-01", "LOS") == (
            ban_keys[1], "", None, "o placar final deste mapa está em branco no gabarito")


def test_blank_cell_of_the_map_row_is_never_filled_from_another_row(tmp_path):
    """O que a linha do mapa não tem fica sem conferência ("em branco no gabarito"): não vem da
    linha de outro time de nome parecido no mesmo dia e mapa (o RESULT em branco do "LOS Academy"
    virava o 2x7 do "LOS", e o placar certo saía "ERROU: gabarito 2x7"), nem da linha do dia
    vizinho contra o mesmo time (o mesmo mapa jogado dois dias seguidos)."""
    from r6rounds.answers import BLANK_BANS, BLANK_SCORE, find_map_keys, load_ban_keys

    day, next_day = dt.date(2026, 11, 1), dt.date(2026, 11, 2)
    maps = _maps(("WLWLWLWLWLWW", "Fortress"))
    maps[0].bans = _bans()
    academy = VideoSource(path=tmp_path / "v.mp4", title="LOS Academy 11/1", date="2026-11-01")
    los = VideoSource(path=tmp_path / "v.mp4", title="LOS 11/1", date="2026-11-01")
    _ban_sheet(tmp_path / "home.xlsx", [(day, "LOS Academy", "Fortress", LOS_SHEET, ""),
                                        (day, "LOS", "Fortress", LOS_SHEET, "2x7")])
    for ban_keys in (load_ban_keys(tmp_path / "home.xlsx"), _checked_keys(tmp_path / "home.xlsx")):
        assert [(k.opponent, k.score) for k in ban_keys] == [("LOS Academy", ""), ("LOS", "2x7")]
        [check] = compare(maps, academy, None, ban_keys)
        assert (check.ban_mark, check.ban_key) == (HIT, ban_keys[0])
        assert (check.score_mark, check.score_status, check.score_note) == ("", None, BLANK_SCORE)
        assert check.text().split("\n")[0] == f"Mapa 1, placar final: sem conferência ({BLANK_SCORE})"
        # o vídeo contra o LOS continua com a linha do LOS
        [check] = compare(maps, los, None, ban_keys)
        assert (check.ban_key, check.score_mark) == (ban_keys[1], "ERROU: gabarito 2x7")
    # o dia vizinho: a linha do dia do vídeo é a do mapa, com o que ela tem
    wrong = list(LOS_SHEET)
    wrong[1] = "mav"
    _ban_sheet(tmp_path / "home.xlsx", [(day, "LOS", "Fortress", LOS_SHEET, ""), (next_day, "LOS", "Fortress", wrong, "2x7"),
                                        (day, "LOS", "Bank", [""] * 12, "7x5"), (next_day, "LOS", "Bank", wrong, "2x7")])
    for ban_keys in (load_ban_keys(tmp_path / "home.xlsx"), _checked_keys(tmp_path / "home.xlsx")):
        assert find_map_keys(ban_keys, "Fortress", "2026-11-01", "LOS") == (ban_keys[0], "", None, BLANK_SCORE)
        assert find_map_keys(ban_keys, "Bank", "2026-11-01", "LOS") == (None, BLANK_BANS, ban_keys[2], "")
        # sem linha no dia do vídeo, vale a do dia vizinho inteira (live depois da meia-noite)
        assert find_map_keys(ban_keys, "Fortress", "2026-11-03", "LOS") == (ban_keys[1], "", ban_keys[1], "")
    # empate entre times diferentes (o título serve para os dois): nada é conferido, nem o que só um tem
    _ban_sheet(tmp_path / "home.xlsx", [(day, "LOS Academy", "Fortress", LOS_SHEET, ""),
                                        (day, "LOS Gaming", "Fortress", [""] * 12, "7x5")])
    for ban_keys in (load_ban_keys(tmp_path / "home.xlsx"), _checked_keys(tmp_path / "home.xlsx")):
        bans, why_bans, score, why_score = find_map_keys(ban_keys, "Fortress", "2026-11-01", "LOS")
        assert (bans, score) == (None, None) and why_bans == why_score
        assert why_bans.startswith("mais de um gabarito de Fortress contra LOS")
    bans, why_bans, score, why_score = find_map_keys(ban_keys, "Chalet", "2026-11-01", "LOS")
    assert bans is None and score is None and why_bans == why_score and why_bans.startswith("nenhum gabarito de Chalet")


def test_result_cell_that_is_not_a_score_says_what_it_has(tmp_path):
    """RESULT preenchido que não é um placar ("8x7 OT", ou a data em que a planilha transforma um
    "7-5" digitado): o mapa fica sem a conferência do placar e o motivo diz o que a célula tem
    (dizia "em branco no gabarito", com a célula preenchida). "0x0" é a linha do mapa ainda sem
    os pontos: em branco de verdade, e não um placar que nenhum mapa tem."""
    from r6rounds.answers import BLANK_SCORE, find_map_keys, load_ban_keys, odd_score, score_value

    assert [score_value(t) for t in ("0x0", "00 X 0", "0-0")] == ["", "", ""]
    assert [score_value(t) for t in ("0x1", "7x0", "0x7")] == ["0x1", "7x0", "0x7"]
    day = dt.date(2026, 11, 1)
    _ban_sheet(tmp_path / "home.xlsx", [(day, "LOS", "Fortress", LOS_SHEET, "8x7 OT"),
                                        (day, "LOS", "Bank", LOS_SHEET, "46208"),          # "7-5" digitado: virou data
                                        (day, "LOS", "Chalet", LOS_SHEET, "0x0"),
                                        (day, "LOS", "Border", LOS_SHEET, "7x5"),
                                        (day, "LOS", "Kafe", [""] * 12, "7 a 5")])         # sem bans e sem placar: fora
    source = VideoSource(path=tmp_path / "v.mp4", title="LOS 11/1", date="2026-11-01")
    for ban_keys in (load_ban_keys(tmp_path / "home.xlsx"), _checked_keys(tmp_path / "home.xlsx")):
        assert [(k.map_name, k.score, k.score_text) for k in ban_keys] == [
            ("Fortress", "", "8x7 OT"), ("Bank", "", "46208"), ("Chalet", "", ""), ("Border", "7x5", "")]
        assert find_map_keys(ban_keys, "Fortress", "2026-11-01", "LOS") == (ban_keys[0], "", None, odd_score("8x7 OT"))
        assert find_map_keys(ban_keys, "Bank", "2026-11-01", "LOS") == (ban_keys[1], "", None, odd_score("46208"))
        assert find_map_keys(ban_keys, "Chalet", "2026-11-01", "LOS") == (ban_keys[2], "", None, BLANK_SCORE)
        assert find_map_keys(ban_keys, "Border", "2026-11-01", "LOS") == (ban_keys[3], "", ban_keys[3], "")
        maps = _maps(("WLWLWLWLWLWW", "Fortress"))
        maps[0].bans = _bans()
        [check] = compare(maps, source, None, ban_keys)
        assert (check.score_status, check.score_mark, check.ban_status) == (None, "", HIT)
        assert check.text().split("\n")[0] == (
            'Mapa 1, placar final: sem conferência (o placar final deste mapa no gabarito não foi entendido '
            '("8x7 OT"): escreva só o placar, como em "7x5")')
        assert odd_score("46208") == odd_score("8x7 OT").replace("8x7 OT", "46208").replace(
            'escreva só o placar, como em "7x5"',
            'a planilha transforma "7-5" em data e "7:5" em hora; escreva o placar como "7x5"')
        assert "em data" in odd_score("05/07/2026") and "em data" in odd_score("0.2951388888888889")
        assert "em data" not in odd_score("7 a 5") and "em data" not in odd_score("W")
    # o mesmo mapa em duas linhas, uma com o placar e a outra com a anotação: vale a que tem o placar
    _ban_sheet(tmp_path / "home.xlsx", [(day, "LOS", "Fortress", LOS_SHEET, "ver VOD"),
                                        (day, "LOS", "Fortress", [""] * 12, "7x5")])
    ban_keys = _checked_keys(tmp_path / "home.xlsx")
    assert find_map_keys(ban_keys, "Fortress", "2026-11-01", "LOS") == (ban_keys[0], "", ban_keys[1], "")


def test_result_cell_with_only_a_mark_is_blank_and_a_column_of_unreadable_scores_still_says_so(tmp_path):
    """Dois achados da revisão da 0.17.11. O traço, a interrogação ou o "x" de quem marcou que o
    mapa não tem placar (e o "0" que uma fórmula deixa na célula vazia) são "em branco no
    gabarito": ganhavam o motivo do "7-5" que virou data. E a planilha em que NENHUM placar foi
    entendido (a coluna RESULT inteira digitada como "7-5") não mostrava nada do placar, nem o
    motivo: era justamente o caso em que o aviso mais ajuda."""
    from r6rounds.answers import BLANK_SCORE, blank_score, find_map_keys, odd_score, read_answer_file

    assert all(blank_score(t) for t in ("", " ", "-", "–", "?", "x", "X", "0", "0x0", "00 X 0", "0:00", "- x -", None))
    assert not any(blank_score(t) for t in ("7x5", "46208", "8x7 OT", "W", "ver VOD", "0x1", "10"))
    day = dt.date(2026, 11, 1)
    maps = ["Fortress", "Bank", "Chalet", "Border", "Kafe"]
    _ban_sheet(tmp_path / "home.xlsx", [(day, "LOS", m, LOS_SHEET, cell) for m, cell in zip(maps, ("-", "?", "x", "0", "7x5"))])
    ban_keys = _checked_keys(tmp_path / "home.xlsx")
    assert [(k.score, k.score_text) for k in ban_keys] == [("", "")] * 4 + [("7x5", "")]
    for n, name in enumerate(maps[:4]):
        assert find_map_keys(ban_keys, name, "2026-11-01", "LOS") == (ban_keys[n], "", None, BLANK_SCORE)
    source = VideoSource(path=tmp_path / "v.mp4", title="LOS 11/1", date="2026-11-01")
    played = _maps(("WLWLWLWLWLWW", "Fortress"))
    played[0].bans = _bans()
    # nenhum placar entendido na planilha inteira: o motivo aparece assim mesmo
    _ban_sheet(tmp_path / "home.xlsx", [(day, "LOS", "Fortress", LOS_SHEET, "46208"), (day, "LOS", "Bank", LOS_SHEET, "")])
    assert read_answer_file(tmp_path / "home.xlsx").kind == "bans e placar final, 2 mapa(s)"
    [check] = compare(played, source, None, _checked_keys(tmp_path / "home.xlsx"))
    assert check.text().split("\n")[0] == f"Mapa 1, placar final: sem conferência ({odd_score('46208')})"
    # planilha só de bans, ou com a coluna do placar só com marcas de "não tem": nada do placar, como sempre
    for cells in (("-", "0x0"), ()):
        _ban_sheet(tmp_path / "home.xlsx", [(day, "LOS", "Fortress", LOS_SHEET, *cells[:1]), (day, "LOS", "Bank", LOS_SHEET, *cells[1:])])
        assert read_answer_file(tmp_path / "home.xlsx").kind == "bans, 2 mapa(s)"
        [check] = compare(played, source, None, _checked_keys(tmp_path / "home.xlsx"))
        assert not check.score_checked and "placar final" not in check.text()


def test_two_sheets_never_move_the_score_to_a_team_with_a_similar_name(tmp_path):
    """Duas planilhas juntas: o mapa com os bans numa e o placar final na outra fica com os dois,
    mas só do MESMO time. Com "LOS" e "LOS Academy" no mesmo dia e mapa, o placar de um ia para
    a linha do outro: o 9x3 certo do vídeo contra o LOS Academy saía "ERROU: gabarito 2x10", o LOS
    sem placar em planilha nenhuma ganhava o 9x3 do outro, e o placar que o LOS Academy tinha numa
    planilha saía "em branco no gabarito"."""
    from r6rounds.answers import BLANK_SCORE, combine, read_answer_file

    day = dt.date(2026, 11, 1)
    blank = [""] * 12
    other = ["TAC", "WAM", "AZA", "GLA", "MON", "GRIM", "SNA", "YIN", "GLA", "AZA", "MIR", "-"]
    los = VideoSource(path=tmp_path / "v.mp4", title="LOS 11/1", date="2026-11-01")
    academy = VideoSource(path=tmp_path / "v.mp4", title="LOS Academy 11/1", date="2026-11-01")
    won, lost = _maps(("WWWWWWWWWLLL", "Fortress")), _maps(("WWLLLLLLLLLL", "Fortress"))     # 9x3 e 2x10

    def joined(first, second, reverse):
        _ban_sheet(tmp_path / "a.xlsx", first + [(day, "Outro", "Bank", LOS_SHEET, "7x5")])
        _ban_sheet(tmp_path / "b.xlsx", second + [(day, "Outro", "Bank", LOS_SHEET, "7x5")])
        files = [read_answer_file(tmp_path / name) for name in ("a.xlsx", "b.xlsx")]
        return combine(files[::-1] if reverse else files)[1]

    def score(maps, source, ban_keys):
        [check] = compare(maps, source, None, ban_keys)
        return check.score_mark or check.score_note, check.score_key.opponent if check.score_key else None

    for reverse in (False, True):
        # (a) os bans dos dois times numa planilha, o RESULT dos dois na outra
        ban_keys = joined([(day, "LOS", "Fortress", LOS_SHEET, ""), (day, "LOS Academy", "Fortress", other, "")],
                          [(day, "LOS", "Fortress", blank, "2x10"), (day, "LOS Academy", "Fortress", blank, "9x3")],
                          reverse)
        assert sorted((k.opponent, k.has_bans, k.score) for k in ban_keys if k.map_name == "Fortress") == [
            ("LOS", True, "2x10"), ("LOS Academy", True, "9x3")]
        assert score(won, academy, ban_keys) == (HIT, "LOS Academy") and score(lost, los, ban_keys) == (HIT, "LOS")
        # (b) o LOS não tem placar em planilha nenhuma: fica em branco, não ganha o do LOS Academy
        ban_keys = joined([(day, "LOS", "Fortress", LOS_SHEET, ""), (day, "LOS Academy", "Fortress", blank, "9x3")],
                          [(day, "LOS", "Fortress", LOS_SHEET, ""), (day, "LOS Academy", "Fortress", other, "")],
                          reverse)
        assert score(lost, los, ban_keys) == (BLANK_SCORE, None)
        assert score(won, academy, ban_keys) == (HIT, "LOS Academy")
        # (c) o placar do LOS Academy está numa planilha (a linha do LOS tem o dele): é conferido
        ban_keys = joined([(day, "LOS", "Fortress", LOS_SHEET, ""), (day, "LOS Academy", "Fortress", blank, "9x3")],
                          [(day, "LOS", "Fortress", blank, "2x10"), (day, "LOS Academy", "Fortress", other, "")],
                          reverse)
        assert score(won, academy, ban_keys) == (HIT, "LOS Academy") and score(lost, los, ban_keys) == (HIT, "LOS")
        # o mesmo time escrito de dois jeitos (só ele no dia e mapa) continua juntando os bans e o placar
        ban_keys = joined([(day, "LOS", "Fortress", LOS_SHEET, "")], [(day, "LOS Gaming", "Fortress", blank, "9x3")],
                          reverse)
        assert [(k.has_bans, k.score) for k in ban_keys if k.map_name == "Fortress"] == [(True, "9x3")]
        assert score(won, los, ban_keys)[0] == HIT


def test_map_played_twice_in_the_day_never_takes_the_score_of_the_other_game(tmp_path):
    """O mesmo mapa duas vezes no dia contra o mesmo time: duas linhas com bans diferentes, e o
    RESULT só de um dos jogos digitado. Os bans já saíam "mais de um gabarito" (não se sabe qual
    linha é a do vídeo); o placar era conferido com a linha que tinha RESULT, a do outro jogo, e o
    placar certo do vídeo saía ERROU. Agora fica sem conferência também."""
    from r6rounds.answers import find_map_keys

    day = dt.date(2026, 11, 1)
    other = ["TAC", "WAM", "AZA", "GLA", "MON", "GRIM", "SNA", "YIN", "GLA", "AZA", "MIR", "-"]
    _ban_sheet(tmp_path / "home.xlsx", [(day, "LOS", "Fortress", LOS_SHEET, "7x5"), (day, "LOS", "Fortress", other, "")])
    ban_keys = _checked_keys(tmp_path / "home.xlsx")
    bans, why_bans, score, why_score = find_map_keys(ban_keys, "Fortress", "2026-11-01", "LOS")
    assert (bans, score) == (None, None) and why_bans == why_score
    assert why_score.startswith("mais de um gabarito de Fortress contra LOS")
    maps = _maps(("WWWLLLLLLLLL", "Fortress"))                                             # o segundo jogo: 3x9
    [check] = compare(maps, VideoSource(path=tmp_path / "v.mp4", title="LOS 11/1", date="2026-11-01"), None, ban_keys)
    assert (check.score_status, check.score_mark, check.ban_status) == (None, "", None)
    assert check.text().split("\n")[0].startswith("Mapa 1, placar final: sem conferência (mais de um gabarito de ")
    # a mesma linha repetida (bans iguais) não são dois jogos: o placar que uma delas tem é conferido
    _ban_sheet(tmp_path / "home.xlsx", [(day, "LOS", "Fortress", LOS_SHEET, "3x9"), (day, "LOS", "Fortress", LOS_SHEET, "")])
    ban_keys = _checked_keys(tmp_path / "home.xlsx")
    [check] = compare(maps, VideoSource(path=tmp_path / "v.mp4", title="LOS 11/1", date="2026-11-01"), None, ban_keys)
    assert (check.score_status, check.ban_status) == (HIT, None)


def test_final_score_answer_in_the_result_sheets(tmp_path):
    """A planilha do vídeo e a geral ganham "Gabarito placar" na linha do último round do mapa (a
    mesma do Placar final); o placar que não bate fica em vermelho, como o ban errado."""
    import re
    import zipfile

    from r6rounds.job import JobResult, JobSettings, finish_video
    from r6rounds.report import BORDERED, SHEET_COLUMNS, _column_letter, read_sheet, write_outputs

    day = dt.date(2026, 5, 3)
    _ban_sheet(tmp_path / "home.xlsx", [(day, "FaZe", "Bank", LOS_SHEET, "4x8"),        # o programa: 4x8
                                        (day, "FaZe", "Chalet", LOS_SHEET, "7x5")])     # o programa: 8x4
    maps = _maps((BANK.upper(), "Bank"), (CHALET.upper(), "Chalet"))
    for m in maps:
        m.bans = _bans()
    source = VideoSource(path=tmp_path / "v.mp4", title="faze 5/3", date="2026-05-03")
    results = tmp_path / "resultados"
    out = write_outputs(source, maps, results / "a")
    assert all(r.score_check == "" for r in read_sheet(out / "planilha.xlsx"))          # antes da conferência
    result = JobResult(source, maps, out)
    finish_video(result, JobSettings(output_dir=results), [str(tmp_path / "home.xlsx")], log=lambda *_: None)
    assert [(c.score_status, c.ban_status) for c in result.checks] == [(HIT, HIT), (MISS, HIT)]
    rows = read_sheet(out / "planilha.xlsx")
    assert [(r.round, r.map, r.score, r.score_check) for r in rows if r.score or r.score_check] == [
        (12, "Bank", "4x8", "ACERTOU"), (12, "Chalet", "8x4", "ERROU: gabarito 7x5")]
    # Placar final na coluna G e Gabarito placar na J; certo em verde (3), errado em vermelho (4, e
    # o placar do programa em vermelho também: 6); última linha do mapa: + BORDERED
    letter = {title: _column_letter(i) for i, (title, _, _) in enumerate(SHEET_COLUMNS)}
    assert (letter["Placar final"], letter["Gabarito"], letter["Gabarito placar"]) == ("G", "I", "J")
    sheet = zipfile.ZipFile(out / "planilha.xlsx").read("xl/worksheets/sheet1.xml").decode()

    def styles(line):
        return dict(re.findall(rf'<c r="([A-Z]+){line}"[^>]*? s="(\d+)"', sheet))
    assert (styles(13)["G"], styles(13)["J"]) == (str(5 + BORDERED), str(3 + BORDERED))
    assert (styles(25)["G"], styles(25)["J"]) == (str(6 + BORDERED), str(4 + BORDERED))
    text = (out / "gabarito.txt").read_text(encoding="utf-8")
    assert "home.xlsx (bans e placar final, 2 mapa(s))" in text
    assert "Mapa 1, placar final: ACERTOU, 4x8 (gabarito: FaZe, 2026-05-03, Bank)" in text
    assert "Mapa 2, placar final: ERROU, programa 8x4, gabarito 7x5 (gabarito: FaZe, 2026-05-03, Chalet)" in text
    general = read_sheet(results / "planilha_geral.xlsx")
    assert [r.score_check for r in general if r.score] == ["ACERTOU", "ERROU: gabarito 7x5"]
    assert all(r.score_check == "" for r in general if not r.score)


def test_combined_sheet_checks_the_final_score_of_videos_analyzed_before(tmp_path):
    """Vídeo analisado antes de a planilha ter o placar: a planilha geral confere agora (pelo W/L
    que está na planilha do vídeo), também o mapa que nas planilhas se chama "Labs"."""
    from r6rounds.answers import load_ban_keys
    from r6rounds.report import combined_rows, write_outputs

    day = dt.date(2026, 5, 3)
    _ban_sheet(tmp_path / "home.xlsx", [(day, "FaZe", "Bank", [""] * 12, "4x8"), (day, "FaZe", "Labs", [""] * 12, "5x7")])
    maps = _maps((BANK.upper(), "Bank"), ("LWLW" * 3, "Nighthaven Labs"))
    results = tmp_path / "resultados"
    write_outputs(VideoSource(path=tmp_path / "v.mp4", title="faze 5/3", date="2026-05-03"), maps, results / "a")
    assert all(r.score_check == "" for r in combined_rows(results))                     # analisado sem conferir
    rows = combined_rows(results, None, load_ban_keys(tmp_path / "home.xlsx"))
    assert [(r.map, r.score, r.score_check) for r in rows if r.score] == [
        ("Bank", "4x8", HIT), ("Labs", "6x6", "ERROU: gabarito 5x7")]
    assert all(r.score_check == "" and r.ban_check == "" for r in rows if not r.score)
    assert rows[11].ban_check == rows[23].ban_check == ""            # bans em branco no gabarito: nada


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
