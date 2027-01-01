"""Os personagens das lives já rodadas, pela caixa-preta (``personagens_lives``): do botão "Relógio das kills" até o que o "Enviar para
a oficial" manda.

A live de várias telas é a de ``test_relogio_lives``, um trecho de verdade: DZ 12/10 Kafe, o round 8 inteiro (ataque: Ace, Snake,
Striker, Ram e Grid, vistos no vídeo) e o fim do 7. O trecho é curto demais para o programa saber de quem é cada tela (sai do kill
feed do mapa inteiro): aqui os donos são dados."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_oficial import OPS, block
from test_oficial_envio import FakeScript, sending
from test_relogio_lives import GRID, ONE, SEEN, clocks, near, prints, put, rewrite

from r6rounds import na_acao, oficial, personagens, personagens_lives as L, relogio, relogio_lives, report

OWNERS = {0: "Atom", 1: "GMZ", 2: "Hotancold", 3: "Spiritz", 4: "Kason"}
PICKS = {"Atom": "ACE", "GMZ": "RAM", "Hotancold": "STR", "Spiritz": "GRID", "Kason": "SNA"}       # o 5º ícone de cada tela


@pytest.fixture
def owners(monkeypatch):
    """O kill feed do mapa disse de quem é cada tela (``RoundKills.bar``) e mostrou os cinco jogando."""
    real = personagens.by_owner

    def known(maps, data):
        rounds = [ev for match in maps for ev in match.rounds if ev.kills is not None]
        events = [ev.kills.events for ev in rounds]
        for ev in rounds:
            ev.kills.bar = (dict(OWNERS), [])
            ev.kills.events = [*ev.kills.events, *(SimpleNamespace(who=who) for who in personagens.PLAYERS)]
        real(maps, data)
        for ev, was in zip(rounds, events):
            ev.kills.events = was
    monkeypatch.setattr(personagens, "by_owner", known)


def no_reading(monkeypatch) -> None:
    monkeypatch.setattr(L, "from_box", lambda *_: pytest.fail("a caixa-preta foi lida"))


def sent(root: Path) -> dict[int, tuple[dict, frozenset]]:
    """Round -> (os personagens que vão para a oficial, em sigla; o que vai como "?") do vídeo de várias telas."""
    out, = [m for m in oficial.maps_from_folder(root) if m.map == "Kafe"]
    return {r.round: (r.picks, {x for x in r.unsure if x.startswith("pick:")}) for r in out.rounds}


def notes(root: Path) -> list[str]:
    return [m.no_picks for m in oficial.maps_from_folder(root)]


def test_the_picks_of_a_live_already_run_go_from_the_box_to_the_sheet(tmp_path, owners):
    folder = put(tmp_path / "dezembro", GRID, "dezembro_parte_1")
    root, before = tmp_path / "dezembro", prints(tmp_path)
    assert not any(picks or doubts for picks, doubts in sent(root).values())
    said = []
    result = relogio_lives.make(root, lambda text, done: said.append((text, done)))
    codes = {who: code.lower() for who, code in PICKS.items()}
    got = sent(root)
    assert {who: code.lower() for who, code in got[8][0].items()} == codes and not got[8][1]
    assert not got[7][0]                                                                # (do round 7 o trecho não tem a ação)
    assert "Personagens do nosso time: 5 de 10 lidos." in result.text() and result.lives[0].picks == (5, 10)
    # a hora das kills é a mesma, e nada do que já existia muda
    near(clocks(result.path, "DARKZERO", 8), SEEN[GRID])
    after = prints(tmp_path)
    assert {k: after[k] for k in before} == before
    assert sorted(Path(k).name for k in after if k not in before) == ["personagens.json", "relogio.json", "relogio_das_kills.xlsx"]
    assert (folder / L.FILE).exists() and not any(row.picks for row in report.read_sheet(folder / "planilha.xlsx"))
    done = [d for _, d in said]
    assert done == sorted(done) and any("lendo os personagens na caixa-preta" in text for text, _ in said)


def test_the_button_writes_them_only_where_the_cell_is_blank(tmp_path, owners):
    """Da caixa-preta à "Dados das Taticas" (o script do Google de mentira de ``test_oficial_envio``): a sigla em cada "OP" vazio; o que
    ele já escreveu fica, e o diferente é uma pergunta. Mandar de novo não muda nada."""
    put(tmp_path, GRID)
    relogio_lives.make(tmp_path)
    out, = oficial.maps_from_folder(tmp_path)
    results = "".join(r.result or "W" for r in out.rounds)
    his = {8: {"Gomez OP": "MIR", "Hot OP": "str"}}
    script = FakeScript(block("DarkZero", out.date, "Kafe", 1, results.ljust(12, "W"), his, ("Defesa", "Ataque")))
    sending(script, out).send()
    row = 9                                                                              # (o round 1 é a linha 2)
    assert [script.get(row, title) for title in OPS] == ["ace", "MIR", "str", "grid", "sna"]
    again = sending(script, out)
    again.send()
    assert [script.get(row, title) for title in OPS] == ["ace", "MIR", "str", "grid", "sna"] and not again.filled
    clash, = [x for _, x in again.clashes if x.what == "Personagens"]
    assert (clash.round, clash.sheet, clash.program) == (8, "GMZ MIR", "GMZ ram")


def test_the_box_is_opened_only_once(tmp_path, owners, monkeypatch):
    folder = put(tmp_path, GRID)
    relogio_lives.make(tmp_path)
    first = sent(tmp_path)
    no_reading(monkeypatch)
    monkeypatch.setattr(relogio, "from_box", lambda *_: pytest.fail("a caixa-preta foi lida"))
    assert relogio_lives.make(tmp_path).lives[0].picks == (5, 10) and sent(tmp_path) == first
    # a conta mudou numa versão nova: os personagens são refeitos no envio, com o que já foi lido
    monkeypatch.setattr(L, "COUNT", L.COUNT + 1)
    (folder / L.FILE).write_text((folder / L.FILE).read_text().replace('"STR"]', '"SLE"]'), encoding="utf-8")
    assert sent(tmp_path) == first and json.loads((folder / L.FILE).read_text())["conta"] == L.COUNT
    # a caixa-preta apagada depois de lida: vale o que ficou guardado
    (folder / "caixa_preta.zip").unlink()
    assert sent(tmp_path) == first and relogio_lives.make(tmp_path).lives[0].picks == (5, 10)


def test_the_lowest_note_is_the_one_of_the_molds_the_icons_were_read_with(tmp_path, owners, monkeypatch):
    """O personagens.json diz com quais moldes os ícones foram lidos: o de antes da 0.17.58 (sem o "moldes") segue com a nota mínima de
    antes, em vez de perder um personagem que já saía (SR 16/12 Border round 7)."""
    folder, lows, real = put(tmp_path, GRID), [], personagens.from_bar
    monkeypatch.setattr(personagens, "from_bar", lambda seats, **k: (lows.append(k.get("low")), real(seats, **k))[1])
    first = relogio_lives.make(tmp_path) and sent(tmp_path)
    saved = json.loads((folder / L.FILE).read_text(encoding="utf-8"))
    assert saved["moldes"] == na_acao.MOLDS_NOW and na_acao.LOW_NOTE in lows and na_acao.LOW_NOTE_THEN not in lows
    # refeito no envio, com o que já foi lido: a nota é a do arquivo
    monkeypatch.setattr(L, "COUNT", L.COUNT + 1)
    for molds, low, other in (({"moldes": na_acao.MOLDS_NOW}, na_acao.LOW_NOTE, na_acao.LOW_NOTE_THEN),
                              ({}, na_acao.LOW_NOTE_THEN, na_acao.LOW_NOTE)):
        rest = {k: v for k, v in saved.items() if k != "moldes"}
        (folder / L.FILE).write_text(json.dumps({**rest, **molds}), encoding="utf-8")
        lows.clear()
        assert sent(tmp_path) == first and low in lows and other not in lows
        assert json.loads((folder / L.FILE).read_text(encoding="utf-8")).get("moldes") == molds.get("moldes")


@pytest.mark.parametrize("text", ["{", "[]", '{"leitor": 1}', '{"leitor": 0, "caixa_preta": 1, "acao": []}'])
def test_a_broken_file_is_read_again(tmp_path, owners, text):
    folder = put(tmp_path, GRID)
    (folder / L.FILE).write_text(text, encoding="utf-8")
    assert not sent(tmp_path)[8][0]                                                     # no envio, é como não ter
    relogio_lives.make(tmp_path)
    assert len(sent(tmp_path)[8][0]) == 5


def test_the_sheet_says_what_is_missing(tmp_path, owners, monkeypatch):
    """O botão já tinha passado pela live numa versão de antes dos personagens: a hora está lá, e falta passar de novo."""
    folder = put(tmp_path, GRID)
    assert notes(tmp_path) == [""]                                                      # (sem a hora, o aviso dela já diz o que fazer)
    relogio_lives.make(tmp_path)
    assert notes(tmp_path) == [""]
    (folder / L.FILE).unlink()
    assert notes(tmp_path) == [oficial.PICKS_NOT_YET]
    relogio_lives.make(tmp_path)
    assert notes(tmp_path) == [""] and len(sent(tmp_path)[8][0]) == 5
    (folder / L.FILE).unlink()
    (folder / "caixa_preta.zip").unlink()
    assert notes(tmp_path) == [""]                                                      # sem a caixa-preta não há o que ler


def test_what_is_in_the_sheet_is_never_changed(tmp_path, owners, monkeypatch):
    """A live rodada desde a 0.17.53 (ou a planilha que ele escreveu) já tem os personagens: valem os dela."""
    folder = put(tmp_path, GRID)
    relogio_lives.make(tmp_path)
    rows = report.read_sheet(folder / "planilha.xlsx")
    mine = ("?", "FLO", "NOM", "BB", "DOK")
    report._write_xlsx([row._replace(picks=mine if row.round == 8 else ()) for row in rows], folder / "planilha.xlsx")
    assert {who: code.upper() for who, code in sent(tmp_path)[8][0].items()} == dict(zip(personagens.PLAYERS[1:], mine[1:]))


def test_a_live_of_one_screen_has_nothing_to_compare(tmp_path, monkeypatch):
    """Uma tela só: fica guardado que não há o que ler, e o aviso de clicar no botão não aparece."""
    folder = put(tmp_path, ONE)
    rewrite(folder, lambda kills: kills.pop("personagens"))
    no_reading(monkeypatch)
    result = relogio_lives.make(tmp_path)
    assert json.loads((folder / L.FILE).read_text())["acao"] == [] and notes(tmp_path) == [""]
    assert "Personagens" not in result.text() and not L.waiting(folder)


def test_a_live_whose_picks_the_analysis_did_not_find_is_not_asked_again(tmp_path):
    """Live da 0.17.53 em diante em que a análise procurou os personagens e não achou nenhum: o botão não tem o que ler, e o envio
    pedia para clicar nele para sempre."""
    folder = put(tmp_path, GRID)
    rewrite(folder, lambda kills: kills.update(personagens={"jogadores": list(personagens.PLAYERS), "corridas": [], "lugares": [], "acao": []}))
    assert L.waiting(folder)
    relogio_lives.make(tmp_path)
    assert not L.waiting(folder) and notes(tmp_path) == [""]


def test_without_knowing_whose_each_screen_is_nothing_is_said(tmp_path):
    """Com o trecho como está (sem os donos), os ícones são lidos e ninguém ganha personagem: vai "?", nunca um palpite."""
    put(tmp_path, GRID)
    result = relogio_lives.make(tmp_path)
    picks, doubts = sent(tmp_path)[8]
    assert not picks and len(doubts) == 5 and result.lives[0].picks[0] == 0


def test_a_box_that_breaks_does_not_take_the_clocks(tmp_path, owners, monkeypatch):
    put(tmp_path, GRID)

    def broken(*_):
        raise ValueError("quadro estragado")
    monkeypatch.setattr(L, "from_box", broken)
    result = relogio_lives.make(tmp_path)
    near(clocks(result.path, "DARKZERO", 8), SEEN[GRID])
    assert not sent(tmp_path)[8][0]


@pytest.mark.parametrize("text", ["{cortado", "[]", '{"leitor": 1}'])
def test_a_broken_file_of_picks_is_said_and_goes_with_a_question_mark(tmp_path, owners, caplog, text):
    """O personagens.json estragado (e a caixa-preta já apagada): antes, as células iam em branco, sem aviso."""
    folder = put(tmp_path, GRID)
    relogio_lives.make(tmp_path)
    (folder / L.FILE).write_text(text, encoding="utf-8")
    rows = relogio_lives.with_picks(report.read_sheet(folder / "planilha.xlsx"), folder)
    assert any(row.kills for row in rows) and {row.picks for row in rows if row.kills} == {("?",) * 5}
    assert len([r for r in caplog.records if "personagens" in r.getMessage()]) == 1 and f"live {GRID}" in caplog.text


def test_picks_that_could_not_be_kept_are_said(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(L.os, "replace", lambda *_: (_ for _ in ()).throw(PermissionError(13, "em uso")))
    L._write(tmp_path / L.FILE, {})
    assert "não consegui guardar os personagens" in caplog.text and "PermissionError" in caplog.text
