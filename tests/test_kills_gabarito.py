"""Gabarito dos kills: a aba "Dados das Taticas" do analista (Nome + OPK/OPD do primeiro
duelo e, nas colunas I a AF, Kills | 1vX | OP | Died | Objetivo de cada jogador).

Como os outros gabaritos, só é lida depois da análise, para conferir."""

import datetime as dt

from test_answers import _maps
from test_links import _xlsx

from r6rounds import killfeed as KF
from r6rounds.answers import HIT, MISS, compare, load_kill_keys, read_answer_file
from r6rounds.video import VideoSource

PLAYERS = (("Atom", "Atom", "Atom"), ("GMZ", "GMZ", "Gomez"), ("Hotancold", "Hot", "Hot"),
           ("Spiritz", "Spi", "Spi"), ("Kason", "Kas", "Kas"))
EXCEL_DAY = (dt.date(2026, 5, 3) - dt.date(1899, 12, 30)).days


def _col(n: int) -> str:
    letters = ""
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        letters = chr(65 + r) + letters
    return letters


def _kill_sheet(path, extra_rows=()):
    """Cabeçalho igual ao da planilha do analista (A a AG, com as colunas escondidas)."""
    head = ["Team Name", "", "Round \nNumber", "Nome", "Map", "Date", "OPK OR \nOPD", ""]
    for full, short, op in PLAYERS:
        head += [f"{full}\nKills", f"{short}\n1vX", f"{op}\nOP", f"{full}\nDied",
                 f"{full}\n{'Objetive' if full in ('Atom', 'GMZ') else 'Objetivo'}"]
    cells = [(f"{_col(i)}1", text, "s", None) for i, text in enumerate(head) if text]

    def row(r, team, n, mapa, nome, op, kills=None, died=()):
        out = [(f"A{r}", team, "s", None), (f"C{r}", f"{n}.0", "n", None), (f"E{r}", mapa, "s", None),
               (f"F{r}", f"{EXCEL_DAY}.0", "n", None)]
        if nome:
            out += [(f"D{r}", nome, "s", None), (f"G{r}", op, "s", None)]
        for i, (full, _, _) in enumerate(PLAYERS):
            base = 8 + 5 * i
            k = (kills or {}).get(full, 0)
            if k:
                out.append((f"{_col(base)}{r}", f"{k}.0", "n", None))
            out.append((f"{_col(base + 3)}{r}", "1" if full in died else "0", "n", None))
            if i < 4:
                out.append((f"{_col(base + 4)}{r}", "0", "n", None))
        return out

    r = 2
    # FaZe 03/05, Bank: kills e primeiro duelo nos 3 rounds
    for n, nome, op, kills, died in ((1, "Spiritz", "OPK", {"Spiritz": 2}, {"Atom", "GMZ", "Hotancold", "Kason"}),
                                     (2, "Gomez", "OPD", {"Atom": 1}, {"GMZ"}),
                                     (3, "Not in the VOD", "Not in the VOD", {}, set())):
        cells += row(r, "FaZe", n, "Bank", nome, op, kills, died)
        r += 1
    # FaZe 03/05, Chalet: só o primeiro duelo (as caixinhas de Died ficam desmarcadas)
    for n, nome, op in ((1, "Atom", "OPD"), (2, "Kason", "OPK")):
        cells += row(r, "FaZe", n, "Chalet", nome, op)
        r += 1
    # linhas ainda não preenchidas (o analista deixa a aba pronta, com as caixinhas)
    for _ in range(3):
        cells += [(f"L{r}", "0", "n", None), (f"Q{r}", "0", "n", None)]
        r += 1
    cells += list(extra_rows)
    _xlsx(path, [("Dados das Taticas", cells)])


def test_reads_the_kills_tab(tmp_path):
    _kill_sheet(tmp_path / "kills.xlsx")
    found = read_answer_file(tmp_path / "kills.xlsx")
    assert found.keys is None and found.ban_keys is None          # não é gabarito de W/L nem de bans
    assert found.kind == "kills e OPK/OPD, 2 mapa(s)"
    bank, chalet = load_kill_keys(tmp_path / "kills.xlsx")
    assert (bank.opponent, bank.date.isoformat(), bank.map_name) == ("FaZe", "2026-05-03", "Bank")
    assert bank.rounds[1].kills == {"Atom": 0, "GMZ": 0, "Hotancold": 0, "Spiritz": 2, "Kason": 0}
    assert bank.rounds[1].died == {"Atom", "GMZ", "Hotancold", "Kason"}
    assert bank.rounds[1].opening == ("Spiritz", "OPK") and bank.rounds[2].opening == ("Gomez", "OPD")
    # "Not in the VOD": o round não foi assistido, nada a conferir
    assert bank.rounds[3].opening is None and bank.rounds[3].kills is None
    # mapa só com o primeiro duelo: os kills não entram (as caixinhas estão só desmarcadas)
    assert chalet.rounds[1].kills is None and chalet.rounds[2].opening == ("Kason", "OPK")


def _bank_and_chalet():
    maps = _maps(("WLW", "Bank"), ("LW", "Chalet"))
    bank, chalet = maps
    bank.rounds[0].kills = KF.RoundKills({"Spiritz": 2}, {"Atom", "GMZ", "Hotancold", "Kason"},
                                         [KF.FeedEvent(10.0, "kill", "Spiritz", 1, 4)])
    bank.rounds[1].kills = KF.RoundKills({"Atom": 1}, {"GMZ", "Kason"},          # Kason não morreu
                                         [KF.FeedEvent(10.0, "kill", "Atom", 1, 4),  # foi o GMZ que morreu antes
                                          KF.FeedEvent(12.0, "morte", "GMZ", 1, 5)])
    bank.rounds[2].kills = KF.RoundKills({}, set(), [])
    chalet.rounds[0].kills = KF.RoundKills({}, {"Atom"}, [KF.FeedEvent(10.0, "morte", "Atom", 1, 5)])
    chalet.rounds[1].kills = KF.RoundKills({"Kason": 1}, set(), [KF.FeedEvent(10.0, "kill", "Kason", 1, 5)])
    return maps


def test_kills_and_opening_duel_checked_round_by_round(tmp_path):
    _kill_sheet(tmp_path / "kills.xlsx")
    source = VideoSource(path=tmp_path / "v.mp4", title="faze 5/3", date="2026-05-03")
    bank, chalet = compare(_bank_and_chalet(), source, None, None, load_kill_keys(tmp_path / "kills.xlsx"))
    assert bank.kill_marks == {1: HIT, 2: f"{MISS}: Kason Died"}
    assert bank.op_marks == {1: HIT, 2: MISS}
    assert (bank.kill_status, bank.op_status) == (MISS, MISS)
    assert chalet.kill_marks == {} and chalet.op_marks == {1: HIT, 2: HIT}
    assert (chalet.kill_status, chalet.op_status) == (None, HIT)
    text = bank.text()
    assert "Mapa 1, kills: ERROU, 1 de 2 round(s) (gabarito: FaZe, 2026-05-03, Bank)" in text
    assert "Mapa 1, primeiro duelo (OPK/OPD): ERROU, 1 de 2 round(s)" in text
    assert "round 2: Kason morreu, gabarito vivo" in text
    assert "round 2, primeiro duelo: programa Atom OPK, gabarito Gomez OPD" in text
    assert chalet.text() == ("Mapa 2, primeiro duelo (OPK/OPD): ACERTOU, 2 de 2 round(s) "
                             "(gabarito: FaZe, 2026-05-03, Chalet)")


def test_without_the_kill_feed_the_map_is_not_checked(tmp_path):
    _kill_sheet(tmp_path / "kills.xlsx")
    source = VideoSource(path=tmp_path / "v.mp4", title="faze 5/3", date="2026-05-03")
    maps = _maps(("WLW", "Bank"))
    [check] = compare(maps, source, None, None, load_kill_keys(tmp_path / "kills.xlsx"))
    assert check.kill_status is None and "Ler kills e mortes" in check.text()
    # live de uma tela só (M80 10/12): a caixinha estava marcada, o aviso é o da análise
    note = "kills não lidos: live de uma tela só (tela cheia)"
    [check] = compare(maps, source, None, None, load_kill_keys(tmp_path / "kills.xlsx"), note)
    assert check.kill_status is None and note in check.text() and "caixinha" not in check.text()


def test_sheet_and_combined_sheet_get_the_kills_check(tmp_path):
    from r6rounds.job import JobResult, check_answers
    from r6rounds.report import combined_rows, read_sheet, write_outputs, write_sheet

    _kill_sheet(tmp_path / "kills.xlsx")
    maps = _bank_and_chalet()
    source = VideoSource(path=tmp_path / "v.mp4", title="faze 5/3", date="2026-05-03")
    out = write_outputs(source, maps, tmp_path / "res" / "faze")
    result = JobResult(source, maps, out)
    keys, ban_keys, kill_keys = check_answers(result, str(tmp_path / "kills.xlsx"), log=lambda *_: None)
    assert keys is None and ban_keys is None and len(kill_keys) == 2
    assert "Mapa 1, kills: ERROU" in (out / "gabarito.txt").read_text(encoding="utf-8")
    write_sheet(maps, out / "planilha.xlsx", source, result.checks)
    rows = read_sheet(out / "planilha.xlsx")
    assert [(r.kill_check, r.op_name, r.op_kind, r.op_check) for r in rows] == [
        (HIT, "Spiritz", "OPK", HIT), (f"{MISS}: Kason Died", "Atom", "OPK", MISS), ("", "", "", ""),
        ("", "Atom", "OPD", HIT), ("", "Kason", "OPK", HIT)]
    # planilha geral: as colunas de gabarito dos kills são refeitas com a planilha escolhida
    again = combined_rows(tmp_path / "res", kill_keys=kill_keys)
    assert [(r.kill_check, r.op_check) for r in again] == [(r.kill_check, r.op_check) for r in rows]
