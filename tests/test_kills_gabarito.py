"""Gabarito dos kills: a aba "Dados das Taticas" do analista (Nome + OPK/OPD do primeiro
duelo e, nas colunas I a AF, Kills | 1vX | OP | Died | Objetivo de cada jogador).

Como os outros gabaritos, só é lida depois da análise, para conferir."""

import datetime as dt

from test_answers import _maps
from test_links import _xlsx

from r6rounds import killfeed as KF
from r6rounds.answers import (HIT, MISS, OBJ_NOT_IN_KEY, OBJ_NOT_READ, UNSURE, WARN, compare, load_kill_keys,
                              objective_check, read_answer_file)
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


def _kill_sheet(path, extra_rows=(), objective=None, chalet_objective=None):
    """Cabeçalho igual ao da planilha do analista (A a AG, com as colunas escondidas).
    ``objective``: round do Bank -> quem tem a caixinha do Objetivo marcada (sem isso, todas
    desmarcadas, como na maioria dos mapas da planilha); ``chalet_objective``: o mesmo no Chalet."""
    head = ["Team Name", "", "Round \nNumber", "Nome", "Map", "Date", "OPK OR \nOPD", ""]
    for full, short, op in PLAYERS:
        head += [f"{full}\nKills", f"{short}\n1vX", f"{op}\nOP", f"{full}\nDied",
                 f"{full}\n{'Objetive' if full in ('Atom', 'GMZ') else 'Objetivo'}"]
    cells = [(f"{_col(i)}1", text, "s", None) for i, text in enumerate(head) if text]

    def row(r, team, n, mapa, nome, op, kills=None, died=(), obj=()):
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
            if full in obj:
                out.append((f"{_col(base + 4)}{r}", "1", "n", None))
            elif i < 4:
                out.append((f"{_col(base + 4)}{r}", "0", "n", None))
        return out

    r = 2
    # FaZe 03/05, Bank: kills e primeiro duelo nos 3 rounds
    for n, nome, op, kills, died in ((1, "Spiritz", "OPK", {"Spiritz": 2}, {"Atom", "GMZ", "Hotancold", "Kason"}),
                                     (2, "Gomez", "OPD", {"Atom": 1}, {"GMZ"}),
                                     (3, "Not in the VOD", "Not in the VOD", {}, set())):
        cells += row(r, "FaZe", n, "Bank", nome, op, kills, died, (objective or {}).get(n, ()))
        r += 1
    # FaZe 03/05, Chalet: só o primeiro duelo (as caixinhas de Died ficam desmarcadas)
    for n, nome, op in ((1, "Atom", "OPD"), (2, "Kason", "OPK")):
        cells += row(r, "FaZe", n, "Chalet", nome, op, obj=(chalet_objective or {}).get(n, ()))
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
    # (kills lidos sem o Objetivo: só assim o Objetivo fica sem conferência)
    assert chalet.text() == ("Mapa 2, primeiro duelo (OPK/OPD): ACERTOU, 2 de 2 round(s) "
                             "(gabarito: FaZe, 2026-05-03, Chalet)\n"
                             "Mapa 2, objetivo: sem conferência (o Objetivo não foi lido nesta análise)")
    assert bank.obj_marks == {} and chalet.obj_marks == {}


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


# --------------------------------------------------------------------------
# Objetivo (a caixinha de quem plantou ou desativou), na mesma aba
# --------------------------------------------------------------------------

def test_objective_boxes_count_in_every_round_the_analyst_filled(tmp_path):
    # nenhuma caixinha marcada (a maioria dos mapas da planilha): no round preenchido (kills,
    # mortes ou o primeiro duelo) é "ninguém plantou nem desativou"; o round sem nada ("Not in
    # the VOD") fica de fora. Até a 0.17.11 o mapa inteiro ficava sem conferência, e a coluna
    # do Objetivo vazia: o analista pediu a conferência sempre
    _kill_sheet(tmp_path / "sem.xlsx")
    assert [{n: r.objective for n, r in key.rounds.items()} for key in load_kill_keys(tmp_path / "sem.xlsx")] == [
        {1: frozenset(), 2: frozenset(), 3: None}, {1: frozenset(), 2: frozenset()}]
    # Bank com o Objetivo do Spiritz no round 1: o round 2, com kills, é "ninguém"; o 3 continua
    # de fora; o Chalet (só o primeiro duelo) também é "ninguém" nos dois rounds
    _kill_sheet(tmp_path / "kills.xlsx", objective={1: {"Spiritz"}})
    bank, chalet = load_kill_keys(tmp_path / "kills.xlsx")
    assert bank.rounds[1].objective == {"Spiritz"} and bank.rounds[2].objective == frozenset()
    assert bank.rounds[3].objective is None
    assert all(r.objective == frozenset() for r in chalet.rounds.values())
    # os kills e o primeiro duelo são lidos do mesmo jeito, com ou sem o Objetivo
    plain = load_kill_keys(tmp_path / "sem.xlsx")
    assert [(k.label, {n: (r.kills, r.died, r.opening) for n, r in k.rounds.items()}) for k in (bank, chalet)] == [
        (k.label, {n: (r.kills, r.died, r.opening) for n, r in k.rounds.items()}) for k in plain]
    # planilha sem as colunas do Objetivo (o formato antigo): nada a conferir, não é "ninguém"
    old = ["Team Name;Round Number;Nome;Map;Date;OPK OR OPD;" + ";".join(
        f"{who} Kills;{who} Died" for who in ("Atom", "GMZ", "Hotancold", "Spiritz", "Kason"))]
    old.append("FaZe;1;Atom;Bank;05/03/26;OPK;2;FALSE;;TRUE;;FALSE;;FALSE;;FALSE")
    (tmp_path / "antiga.csv").write_text("\n".join(old) + "\n", encoding="utf-8")
    [only] = load_kill_keys(tmp_path / "antiga.csv")
    assert only.rounds[1].kills["Atom"] == 2 and only.rounds[1].objective is None
    assert objective_check(only, {1: (None, "plant")}) == ({}, [], OBJ_NOT_IN_KEY)
    # o total do mapa digitado num round (o formato de maio): esses kills não dizem que o round
    # foi assistido, e só o round com o primeiro duelo entra como "ninguém plantou"
    total = ["Team Name;Round Number;Nome;Map;Date;OPK OR OPD;" + ";".join(
        f"{who} Kills;{who} Died;{who} Objetivo" for who in ("Atom", "GMZ", "Hotancold", "Spiritz", "Kason"))]
    total.append("FaZe;1;;Bank;05/03/26;;9;FALSE;FALSE" + ";7;FALSE;FALSE" * 4)
    total.append("FaZe;2;Atom;Bank;05/03/26;OPK" + ";;FALSE;FALSE" * 5)
    (tmp_path / "total.csv").write_text("\n".join(total) + "\n", encoding="utf-8")
    [only] = load_kill_keys(tmp_path / "total.csv")
    assert {n: (r.kills, r.objective) for n, r in only.rounds.items()} == {1: (None, None), 2: (None, frozenset())}
    # mapa com o Objetivo e sem kills marcados: o round da caixinha, e "ninguém" no outro
    _kill_sheet(tmp_path / "chalet.xlsx", chalet_objective={2: {"Kason"}})
    _, chalet = load_kill_keys(tmp_path / "chalet.xlsx")
    assert chalet.rounds[1].objective == frozenset() and chalet.rounds[2].objective == {"Kason"}
    assert chalet.rounds[2].kills is None


def _checked(tmp_path, objectives, **sheet):
    """A conferência do Bank e do Chalet com o Objetivo de cada round do programa (``objectives``:
    um por round, Bank 1-3 e Chalet 1-2, como em ``RoundKills.objective``)."""
    _kill_sheet(tmp_path / "kills.xlsx", **sheet)
    maps = _bank_and_chalet()
    for ev, objective in zip([ev for m in maps for ev in m.rounds], objectives):
        ev.kills.objective = objective
    source = VideoSource(path=tmp_path / "v.mp4", title="faze 5/3", date="2026-05-03")
    return compare(maps, source, None, None, load_kill_keys(tmp_path / "kills.xlsx"))


def test_objective_checked_round_by_round(tmp_path):
    sheet = {"objective": {1: {"Spiritz"}}}
    bank, chalet = _checked(tmp_path, [("Spiritz", "plant"), (), (), (), ()], **sheet)
    assert bank.obj_marks == {1: HIT, 2: HIT} and bank.obj_status == HIT and bank.obj_differences == []
    assert "Mapa 1, objetivo: ACERTOU, 2 de 2 round(s) (gabarito: FaZe, 2026-05-03, Bank)" in bank.text()
    # mapa sem nenhum Objetivo marcado no gabarito, e nenhum no programa: acerto nos dois rounds
    assert chalet.obj_marks == {1: HIT, 2: HIT} and chalet.obj_status == HIT and chalet.obj_note == ""
    assert chalet.text() == ("Mapa 2, primeiro duelo (OPK/OPD): ACERTOU, 2 de 2 round(s) "
                             "(gabarito: FaZe, 2026-05-03, Chalet)\n"
                             "Mapa 2, objetivo: ACERTOU, 2 de 2 round(s) (gabarito: FaZe, 2026-05-03, Chalet)")
    # os kills e o primeiro duelo não mudam com o Objetivo
    assert bank.kill_marks == {1: HIT, 2: f"{MISS}: Kason Died"} and bank.op_marks == {1: HIT, 2: MISS}
    assert "Mapa 1, kills: ERROU, 1 de 2 round(s) (gabarito: FaZe, 2026-05-03, Bank)" in bank.text()

    # nome errado é erro; a desativação que o gabarito não tem é "conferir" (a caixinha pode só
    # não ter sido marcada): fora da conta dos acertos, e o erro do outro round manda no mapa
    bank, _ = _checked(tmp_path, [("Kason", "plant"), ("Atom", "defuse"), (), (), ()], **sheet)
    assert bank.obj_marks == {1: f"{MISS}: Spiritz Objetivo, Kason Objetivo", 2: f"{WARN}: Atom Objetivo"}
    assert bank.obj_status == MISS
    text = bank.text()
    assert ("Mapa 1, objetivo: ERROU, 0 de 1 round(s), mais 1 com plant ou desativação que o gabarito "
            "não tem (gabarito: FaZe, 2026-05-03, Bank)") in text
    assert "round 1, objetivo: programa Kason (plantou), gabarito Spiritz" in text
    assert "round 2, objetivo: programa Atom (desativou), gabarito ninguém" in text
    # sem erro no mapa, o "conferir" é o que aparece (a bola amarela da janela)
    bank, chalet = _checked(tmp_path, [("Spiritz", "plant"), ("Atom", "defuse"), (), ("Kason", "plant"), ()], **sheet)
    assert bank.obj_marks == {1: HIT, 2: f"{WARN}: Atom Objetivo"} and bank.obj_status == WARN
    assert ("Mapa 1, objetivo: CONFERIR, 1 de 1 round(s), mais 1 com plant ou desativação que o gabarito "
            "não tem (gabarito: FaZe, 2026-05-03, Bank)") in bank.text()
    assert chalet.obj_marks == {1: f"{WARN}: Kason Objetivo", 2: HIT} and chalet.obj_status == WARN
    assert "round 1, objetivo: programa Kason (plantou), gabarito ninguém" in chalet.text()
    # plant não visto
    bank, _ = _checked(tmp_path, [(), (), (), (), ()], **sheet)
    assert bank.obj_marks == {1: f"{MISS}: Spiritz Objetivo", 2: HIT} and bank.obj_status == MISS
    assert "round 1, objetivo: programa ninguém, gabarito Spiritz" in bank.text()


def test_objective_seen_without_knowing_who_is_neither_right_nor_wrong(tmp_path):
    sheet = {"objective": {1: {"Spiritz"}}}
    bank, _ = _checked(tmp_path, [(None, "plant"), (), (), (), ()], **sheet)
    # "?" do programa: a marca própria, com o nome do gabarito; o mapa não sai ERROU por isso
    assert bank.obj_marks == {1: f"{UNSURE}: Spiritz", 2: HIT} and bank.obj_status == HIT
    text = bank.text()
    assert ("Mapa 1, objetivo: ACERTOU, 1 de 1 round(s), mais 1 sem saber de quem (?) "
            "(gabarito: FaZe, 2026-05-03, Bank)") in text
    assert "round 1, objetivo: alguém do time plantou e o programa não sabe quem (?), gabarito Spiritz" in text
    # "?" onde o gabarito não tem ninguém: é para conferir (a bola amarela), não erro
    bank, _ = _checked(tmp_path, [("Spiritz", "plant"), (None, "defuse"), (), (), ()], **sheet)
    assert bank.obj_marks == {1: HIT, 2: f"{WARN}: {UNSURE}"} and bank.obj_status == WARN
    assert "round 2, objetivo: programa diz que alguém do time desativou (?), gabarito ninguém" in bank.text()
    # mapa em que só o round do "?" é conferido (o outro, o programa não leu): nem ✔ nem ✘
    _, chalet = _checked(tmp_path, [(), (), (), None, (None, "plant")], chalet_objective={2: {"Kason"}})
    assert chalet.obj_marks == {2: f"{UNSURE}: Kason"} and chalet.obj_status == UNSURE
    assert ("Mapa 2, objetivo: ?, 0 de 0 round(s), mais 1 sem saber de quem (?) "
            "(gabarito: FaZe, 2026-05-03, Chalet)") in chalet.text()


def test_objective_not_read_in_the_analysis_is_not_checked(tmp_path):
    # live de uma tela só: kills lidos pelo OCR, Objetivo não (None em todos os rounds)
    bank, chalet = _checked(tmp_path, [None] * 5, objective={1: {"Spiritz"}})
    assert bank.obj_marks == {} and bank.obj_status is None and bank.obj_note == OBJ_NOT_READ
    assert "Mapa 1, objetivo: sem conferência (o Objetivo não foi lido nesta análise)" in bank.text()
    assert bank.kill_marks == {1: HIT, 2: f"{MISS}: Kason Died"}      # os kills, como sempre
    assert chalet.obj_marks == {} and chalet.obj_note == OBJ_NOT_READ
    # (o outro motivo, o mapa sem nenhum round preenchido no gabarito, só com o gabarito vazio)
    for r in chalet.kill_key.rounds.values():
        r.objective = None
    assert objective_check(chalet.kill_key, {1: (), 2: ()}) == ({}, [], OBJ_NOT_IN_KEY)
    # lido só em parte (uma tela: o último round sem o ícone): o round não lido em que o gabarito
    # diz "ninguém" fica sem conferência; com nome no gabarito, é plant que o programa não leu
    bank, _ = _checked(tmp_path, [("Spiritz", "plant"), None, (), (), ()], objective={1: {"Spiritz"}})
    assert bank.obj_marks == {1: HIT} and bank.obj_status == HIT and bank.obj_differences == []
    bank, _ = _checked(tmp_path, [None, (), (), (), ()], objective={1: {"Spiritz"}})
    assert bank.obj_marks == {1: f"{MISS}: não lido", 2: HIT} and bank.obj_status == MISS
    assert "round 1, objetivo: não lido no round, gabarito Spiritz" in bank.text()


def test_sheet_and_combined_sheet_get_the_objective_check(tmp_path):
    import re
    import zipfile

    from r6rounds.job import JobResult, check_answers
    from r6rounds.report import SHEET_HEADER, combined_rows, killfeed_tsv, read_sheet, write_outputs, write_sheet

    # por último (e depois só o "Conferir kills" da 0.17.12): as outras não mudam de lugar
    assert SHEET_HEADER[-3:] == ("Gabarito OP", "Gabarito objetivo", "Conferir kills")
    _kill_sheet(tmp_path / "kills.xlsx", objective={1: {"Spiritz"}, 2: {"Atom"}}, chalet_objective={2: {"Kason"}})
    maps = _bank_and_chalet()
    for ev, objective in zip([ev for m in maps for ev in m.rounds],
                             [("Spiritz", "plant"), ("Kason", "plant"), (), (), (None, "defuse")]):
        ev.kills.objective = objective
    source = VideoSource(path=tmp_path / "v.mp4", title="faze 5/3", date="2026-05-03")
    out = write_outputs(source, maps, tmp_path / "res" / "faze")
    paste = [killfeed_tsv(m) for m in maps]
    result = JobResult(source, maps, out)
    _, _, kill_keys = check_answers(result, str(tmp_path / "kills.xlsx"), log=lambda *_: None)
    text = (out / "gabarito.txt").read_text(encoding="utf-8")
    assert "Mapa 1, objetivo: ERROU, 1 de 2 round(s) (gabarito: FaZe, 2026-05-03, Bank)" in text
    assert "Mapa 2, objetivo: ACERTOU, 1 de 1 round(s), mais 1 sem saber de quem (?)" in text
    assert "Mapa 1, objetivo: ERROU" in (out / "resultado.txt").read_text(encoding="utf-8")
    write_sheet(maps, out / "planilha.xlsx", source, result.checks)
    rows = read_sheet(out / "planilha.xlsx")
    wrong = f"{MISS}: Atom Objetivo, Kason Objetivo"
    # (Bank 3, "Not in the VOD": fora; Chalet 1: ninguém plantou nos dois, acerto)
    assert [r.obj_check for r in rows] == [HIT, wrong, "", HIT, f"{UNSURE}: Kason"]
    # as colunas de antes continuam iguais, e o "Copiar Killfeed / objetivos" não muda com a conferência
    assert [(r.kill_check, r.op_check) for r in rows] == [
        (HIT, HIT), (f"{MISS}: Kason Died", MISS), ("", ""), ("", HIT), ("", HIT)]
    assert [killfeed_tsv(m) for m in maps] == paste
    # no Excel: ACERTOU em verde (3), ERROU em vermelho (4) e as caixinhas erradas em vermelho (6)
    sheet = zipfile.ZipFile(out / "planilha.xlsx").read("xl/worksheets/sheet1.xml").decode()
    styles = {ref: int(style) for ref, style in re.findall(r'<c r="([A-Z]+\d+)"[^>]*? s="(\d+)"', sheet)}
    column = {title: _col(i) for i, title in enumerate(SHEET_HEADER)}
    assert styles[f"{column['Gabarito objetivo']}2"] == 3 and styles[f"{column['Gabarito objetivo']}3"] == 4
    assert styles[f"{column['Atom Objetivo']}3"] == 6 and styles[f"{column['Kason Objetivo']}3"] == 6
    assert styles[f"{column['Spiritz Objetivo']}3"] == 5 and styles[f"{column['Spiritz Objetivo']}2"] == 5
    # planilha geral: a coluna é refeita com a planilha escolhida, pelas colunas de Objetivo do vídeo
    again = combined_rows(tmp_path / "res", kill_keys=kill_keys)
    assert [r.obj_check for r in again] == [r.obj_check for r in rows]
    assert [(r.kill_check, r.op_check) for r in again] == [(r.kill_check, r.op_check) for r in rows]


def test_the_objective_only_the_program_has_is_amber_in_the_sheet(tmp_path):
    """O plant (ou a desativação) que o programa tem e o gabarito não: "CONFERIR" em amarelo na
    coluna "Gabarito objetivo" e na caixinha do jogador (as 5, com "?", se o programa não sabe de
    quem foi). Não é o vermelho do erro: a caixinha do gabarito pode só não ter sido marcada."""
    import re
    import zipfile

    from r6rounds.job import JobResult, check_answers
    from r6rounds.report import BORDERED, SHEET_HEADER, combined_rows, read_sheet, write_outputs, write_sheet

    _kill_sheet(tmp_path / "kills.xlsx")
    maps = _bank_and_chalet()
    for ev, objective in zip([ev for m in maps for ev in m.rounds],
                             [(), ("Kason", "defuse"), (), (None, "plant"), ()]):
        ev.kills.objective = objective
    source = VideoSource(path=tmp_path / "v.mp4", title="faze 5/3", date="2026-05-03")
    out = write_outputs(source, maps, tmp_path / "res" / "faze")
    result = JobResult(source, maps, out)
    _, _, kill_keys = check_answers(result, str(tmp_path / "kills.xlsx"), log=lambda *_: None)
    assert [c.obj_status for c in result.checks] == [WARN, WARN]
    text = (out / "gabarito.txt").read_text(encoding="utf-8")
    assert ("Mapa 1, objetivo: CONFERIR, 1 de 1 round(s), mais 1 com plant ou desativação que o gabarito "
            "não tem (gabarito: FaZe, 2026-05-03, Bank)") in text
    write_sheet(maps, out / "planilha.xlsx", source, result.checks)
    rows = read_sheet(out / "planilha.xlsx")
    assert [r.obj_check for r in rows] == [HIT, f"{WARN}: Kason Objetivo", "", f"{WARN}: {UNSURE}", HIT]
    sheet = zipfile.ZipFile(out / "planilha.xlsx").read("xl/worksheets/sheet1.xml").decode()
    styles = {ref: int(style) for ref, style in re.findall(r'<c r="([A-Z]+\d+)"[^>]*? s="(\d+)"', sheet)}
    column = {title: _col(i) for i, title in enumerate(SHEET_HEADER)}
    # ACERTOU em verde (3); CONFERIR em amarelo (7), e a caixinha dele também (8); as outras, sem cor (5)
    # (a última linha de cada mapa tem a borda embaixo: os mesmos formatos, ``BORDERED`` adiante)
    assert [styles[f"{column['Gabarito objetivo']}{r}"] % BORDERED for r in (2, 3, 5, 6)] == [3, 7, 7, 3]
    assert styles[f"{column['Kason Objetivo']}3"] == 8 and styles[f"{column['Atom Objetivo']}3"] == 5
    assert all(styles[f"{column[f'{p} Objetivo']}5"] == 8 for p in ("Atom", "GMZ", "Hotancold", "Spiritz", "Kason"))
    assert styles[f"{column['Kason Objetivo']}2"] == 5
    # planilha geral: a mesma coluna, refeita com a planilha escolhida
    again = combined_rows(tmp_path / "res", kill_keys=kill_keys)
    assert [r.obj_check for r in again] == [r.obj_check for r in rows]
