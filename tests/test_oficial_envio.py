"""Enviar para a oficial: o envio inteiro (ler, planejar, gravar, perguntar, trocar) com uma planilha inventada
e um script do Google de mentira, na memória. Nada daqui existe, e nada passa pela rede."""

from __future__ import annotations

import csv
import datetime as dt
import json
import threading
import urllib.error
from dataclasses import replace

import pytest
from test_answers import _maps
from test_oficial import FIVE, HEADER, OPS, WLS, block, link, map_out, reply, who

from r6rounds import oficial_envio as E
from r6rounds import oficial_rede
from r6rounds.job import JobResult
from r6rounds.oficial import MARKED, PLAYERS
from r6rounds.report import write_sheet
from r6rounds.video import VideoSource

URL = "https://script.google.com/macros/s/AKfycb_endereco_de_teste/exec"
KEY = "chave-de-teste_" + "k" * 28
FORBIDDEN = {"Strat", "HIGHLIGHT", "Round Number", "Ban 1 Nosso", "Ban 1 Inimigo", "Atom 1vX", ""}


class FakeScript:
    """O script do Google na memória (o de verdade é testado em test_oficial_rede.py): confere a chave, os
    títulos e o valor de antes de cada célula, e grava tudo ou nada. Serve de ``post`` para o cliente.

    ``before_write``: funções chamadas antes de cada gravação (a planilha mudando no meio). ``lost``: o que
    acontece com a resposta de cada gravação: "" chega, "gravou" (gravou e a resposta se perdeu), "nada"
    (não gravou e a resposta se perdeu), "caiu" (gravou, e depois não há mais internet), "404" (gravou, e o Google
    respondeu isso) ou um número (o Google cortou o script depois de gravar tantas células)."""

    def __init__(self, *blocks, **kw):
        self.data = reply(*blocks, **kw)
        self.log: list[str] = []
        self.before_write: list = []
        self.lost: list[str] = []
        self.offline = False
        self.refuse: list[tuple[str, str]] = []       # (código, mensagem) das próximas gravações
        self.by_column = True                         # a ordem da gravação que o Google corta no meio
        self.busy = 0                                 # tantas leituras seguidas pegam outra gravação em andamento
        self.home: dict | None = None                 # a resposta de "ler_homepage"; None: o script é o de antes dela
        self.fresh: list = []                         # as linhas novas de cada gravação da Homepage

    @property
    def rows(self):
        return self.data["linhas"]

    def get(self, line, title):
        return self.rows[line - 2][next(i for i, t in enumerate(HEADER) if " ".join(t.split()) == title)]

    def put(self, line, title, value):
        self.rows[line - 2][next(i for i, t in enumerate(HEADER) if " ".join(t.split()) == title)] = value

    def __call__(self, url, body, timeout):
        if self.offline:
            raise ConnectionRefusedError("sem internet")
        ask = json.loads(body)
        assert url == URL
        if ask["chave"] != KEY:
            return json.dumps({"ok": False, "erro": "chave", "mensagem": "a chave não é a deste script"}).encode()
        self.log.append(ask["acao"])
        if ask["acao"].endswith("_homepage"):
            return json.dumps(self._homepage(ask)).encode()
        if ask["acao"] == "ler":
            if self.busy:
                self.busy -= 1
                return json.dumps({"ok": False, "erro": "ocupado", "mensagem": "outra gravação em andamento"}).encode()
            return json.dumps(self.data).encode()
        if self.before_write:
            self.before_write.pop(0)()
        if self.refuse:
            code, text, *undone = self.refuse.pop(0)
            return json.dumps({"ok": False, "erro": code, "mensagem": text, "desfeito": bool(undone)}
                              if code == "interno" else {"ok": False, "erro": code, "mensagem": text}).encode()
        lost = self.lost.pop(0) if self.lost else ""
        if isinstance(lost, int):
            ask["celulas"] = sorted(ask["celulas"], key=lambda c: (c[1], c[0]) if self.by_column else 0)[:lost]
        answer = {"ok": True, "gravadas": 0} if lost == "nada" else self._write(ask)
        if lost == "404":
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        if lost != "":
            self.offline = lost == "caiu"
            raise TimeoutError("demorou")
        return json.dumps(answer).encode()

    def _homepage(self, ask):
        if self.home is None:
            return {"ok": False, "erro": "interno",
                    "mensagem": "este script é de uma versão antiga e não conhece o pedido do programa"}
        if ask["acao"] == "ler_homepage":
            return self.home
        rows, first = self.home["linhas"], self.home["primeira"]
        self.fresh.append(ask["novas"])
        rows += [[""] * len(self.home["cabecalho"]) for _ in ask["novas"]]
        for r, c, before, after in ask["celulas"]:
            assert rows[r - first][c - 1] == before and self.home["cabecalho"][c - 1] not in ("", "Tier", "OPK & OPD")
            rows[r - first][c - 1] = after
        return {"ok": True, "gravadas": len(ask["celulas"]), "nao_conferidas": [], "aviso": ""}

    def _write(self, ask):
        for col, title in ask["titulos"].items():
            if self.data["cabecalho"][int(col) - 1] != title:
                return {"ok": False, "erro": "cabecalho", "mensagem": "a coluna mudou"}
        seen = [(r, c, before) for r, c, before, _ in ask["celulas"]] + [tuple(x) for x in ask["conferir"]]
        assert len({(r, c) for r, c, *_ in ask["celulas"]}) == len(ask["celulas"])
        changed = [[r, c, self.rows[r - 2][c - 1]] for r, c, before in seen if self.rows[r - 2][c - 1] != before
                   or isinstance(self.rows[r - 2][c - 1], bool) != isinstance(before, bool)]
        if changed:
            return {"ok": False, "erro": "mudou", "mensagem": "a planilha mudou", "diferentes": changed}
        old = OPS if self.data["versao"] < 3 else ()          # (o código de antes não conhece os personagens)
        for r, c, _, after in ask["celulas"]:
            assert " ".join(self.data["cabecalho"][c - 1].split()) not in {*FORBIDDEN, *old}
            self.rows[r - 2][c - 1] = after
        return {"ok": True, "gravadas": len(ask["celulas"]), "nao_conferidas": []}


def sending(script, *maps, folder=None, **kw):
    """O envio destes mapas (``MapOut``), cada um com a pasta do vídeo dele (a que existe em ``folder``)."""
    folders = {m.video: folder / m.video for m in maps} if folder else {}
    for path in folders.values():
        path.mkdir(exist_ok=True)
    return E.Sending(oficial_rede.Oficial(URL, KEY, post=script), [E.Item(m, folders.get(m.video)) for m in maps],
                     pause=0, now=lambda: dt.datetime(2027, 3, 6, 21, 30), **kw)


def sent_file(folder, name=E.SENT_FILE):
    raw = (folder / name).read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf") and raw.count(b"\xef\xbb\xbf") == 1       # abre certo no Excel
    lines = list(csv.reader(raw.decode("utf-8-sig").splitlines(), delimiter=";"))
    assert tuple(lines[0]) == E.SENT_HEADER
    return lines[1:]


def shopify():
    return block("Shopify", "2027-03-01", "Bank", 1, WLS)


def half_done():
    """O bloco do pedido do analista: time, mapa, lado, W/L e data; falta o resto."""
    return block("Five Fears", "2027-03-05", "Border", 1, WLS)


# ------------------------------------------------------------------ preencher sozinho

def test_blank_cells_are_written_and_a_new_map_goes_to_the_next_free_block(tmp_path):
    script = FakeScript(shopify(), half_done())
    said = []
    s = sending(script, map_out(), map_out("Kafe", team="SHOPIFY"), folder=tmp_path, say=said.append)
    s.send()
    assert (s.error, s.warnings, s.waiting, s.clashes, s.left) == ("", [], [], [], 0)
    assert [(m.kind, m.plan.rows) for m in s.maps] == [("existente", (14, 25)), ("novo", (26, 37))]
    assert script.log == ["ler", "gravar"]                    # o mesmo vídeo vai numa gravação só
    assert script.get(14, "Round URL") == link(1) and script.get(20, "OPK OR OPD") == "OPK"
    assert (script.get(26, "Team Name"), script.get(37, "Map"), script.get(37, "Date")) == ("Shopify", "Kafe",
                                                                                            "2027-03-05")
    assert said[0] == "Lendo a planilha..." and said[-1] == "Gravando na planilha: Five Fears 03/05 Border..."
    lines = sent_file(tmp_path / "live")
    assert len(lines) == s.filled == sum(m.filled for m in s.maps)
    assert ["2027-03-06 21:30:00", "14", "Five Fears 03/05 Border", "1", "Atom Kills", "", "2", "gravado"] in lines
    assert ["2027-03-06 21:30:00", "37", "Shopify 03/05 Kafe", "12", "Kason Died", "FALSE", "TRUE", "gravado"] in lines
    # enviar de novo: nada a preencher, nenhuma gravação
    again = sending(script, map_out(), map_out("Kafe", team="SHOPIFY"), folder=tmp_path)
    again.send()
    assert (again.filled, again.clashes, again.error) == (0, [], "") and script.log[2:] == ["ler"]
    assert len(sent_file(tmp_path / "live")) == len(lines)


def test_each_video_is_a_write_and_has_its_own_file(tmp_path):
    script = FakeScript(shopify())
    s = sending(script, map_out("Kafe", date="2027-03-08", video="live 2", team="SHOPIFY"),
                map_out("Labs", date="2027-03-05", video="live 1", team="SHOPIFY"),
                map_out("Mapa 3", video="live 2"), folder=tmp_path)
    s.send()
    assert script.log == ["ler", "gravar", "gravar"]
    # o dia mais antigo primeiro, também na gravação: se parasse no meio, não ficaria um bloco vazio no meio
    assert [m.plan.rows for m in s.maps] == [(26, 37), (14, 25), None]
    assert s.maps[2].outside and s.maps[2].notes == ["o nome do mapa não foi lido"]
    assert {r[2] for r in sent_file(tmp_path / "live 1")} == {"Shopify 03/05 Labs"}
    assert {r[2] for r in sent_file(tmp_path / "live 2")} == {"Shopify 03/08 Kafe"}


def test_the_file_open_in_excel_goes_to_another_one(tmp_path, monkeypatch):
    real = E.Path.open

    def busy(self, *a, **kw):
        if self.name == E.SENT_FILE:
            raise PermissionError(13, "em uso")
        return real(self, *a, **kw)

    monkeypatch.setattr(E.Path, "open", busy)
    s = sending(FakeScript(shopify(), half_done()), map_out(), folder=tmp_path)
    s.send()
    assert not s.warnings and len(sent_file(tmp_path / "live", "enviado_oficial_2.csv")) == s.filled
    # a pasta sumiu: a planilha foi preenchida, e ele fica sabendo que o arquivo não foi escrito
    s = sending(FakeScript(shopify(), half_done()), map_out())
    s.maps[0].item = E.Item(map_out(), tmp_path / "sumiu")
    s.send()
    assert s.filled and s.warnings == ["não consegui gravar o enviado_oficial.csv na pasta sumiu (a pasta mudou de "
                                       "lugar?)"]


# ------------------------------------------------------------------ a planilha mudando no meio

def test_sheet_that_changes_is_read_and_planned_again(tmp_path):
    script = FakeScript(shopify(), half_done())
    script.before_write = [lambda: script.put(14, "Round URL", link(1)), lambda: script.put(15, "Atom Kills", 9)]
    s = sending(script, map_out(), folder=tmp_path)
    s.send()
    assert script.log == ["ler", "gravar"] * 3 and s.error == ""
    # o que alguém preencheu no meio fica como está: igual não é nada, diferente vira pergunta
    assert script.get(15, "Atom Kills") == 9
    assert [(x.what, x.sheet, x.program) for _, x in s.clashes if x.round == 2] == [
        ("Kills", "Atom 9", "Atom 2, GMZ 1"), ("Kason Died", "não morreu", "morreu")]
    assert len(sent_file(tmp_path / "live")) == s.filled
    assert ("14", "Round URL") not in {(r[1], r[4]) for r in sent_file(tmp_path / "live")}


def test_a_line_added_above_does_not_send_values_to_the_wrong_round(tmp_path):
    script = FakeScript(shopify(), half_done())
    script.before_write = [lambda: script.rows.insert(0, list(script.rows[-1][:3]) + [""] + script.rows[-1][4:])]
    s = sending(script, map_out(), folder=tmp_path)
    s.send()
    assert s.error == "" and s.maps[0].plan.rows == (15, 26)
    assert [script.get(14 + n, "Round URL") for n in range(1, 13)] == [link(n) for n in range(1, 13)]
    assert script.get(14, "Round URL") == ""


def test_sheet_that_never_stops_changing_stops_the_sending(tmp_path):
    script = FakeScript(shopify(), half_done(), block())
    script.before_write = [lambda n=n: script.put(14 + n, "Round URL", "ver") for n in range(9)]
    s = sending(script, map_out(), folder=tmp_path)
    s.send()
    assert s.code == "mudou" and "alguém está editando" in s.error and script.log == ["ler", "gravar"] * 3
    assert s.error.endswith("O script do Google disse: a planilha mudou")
    assert s.filled == 0 and s.left > 0 and not (tmp_path / "live" / E.SENT_FILE).exists()
    script.before_write = []
    s.send()                                                  # o "Tentar de novo" da janela
    assert s.error == "" and s.filled > 0 and s.left == 0


def test_two_failures_of_one_video_do_not_count_against_the_next(tmp_path):
    script = FakeScript(shopify())
    script.refuse = [("ocupado", "outra gravação"), ("ocupado", "outra gravação")]
    s = sending(script, *(map_out(n, team="SHOPIFY", video=n) for n in ("Kafe", "Labs")), folder=tmp_path)
    keep = script._write

    def write(ask):
        if script.log.count("gravar") == 3:
            script.refuse = [("ocupado", "outra gravação")] * 2
        return keep(ask)

    script._write = write
    s.send()
    assert s.error == "" and [bool(m.filled) for m in s.maps] == [True, True]


@pytest.mark.parametrize("refusal", [("valor", 'a lista da célula H14 não tem "Border"'),
                                     ("interno", "a planilha recusou a gravação na célula H14 e nada ficou gravado", True)])
def test_a_video_the_sheet_refuses_does_not_hold_the_others(tmp_path, refusal):
    """Uma lista fechada ou uma célula protegida no primeiro vídeo de uma pasta: os outros vão do mesmo jeito."""
    script = FakeScript(shopify())
    script.refuse = [refusal]
    s = sending(script, *(map_out(n, team="SHOPIFY", video=n) for n in ("Border", "Kafe", "Labs")), folder=tmp_path)
    s.send()
    assert (s.error, s.warnings) == ("", []) and script.log.count("gravar") == 3
    assert [(m.refused, bool(m.filled), bool(m.left)) for m in s.maps] == [
        (refusal[1], False, True), ("", True, False), ("", True, False)]
    # e sem deixar no meio o bloco vazio do que não foi
    assert [m.plan.rows[0] for m in s.maps[1:]] == [14, 26] and not (tmp_path / "Border" / E.SENT_FILE).exists()
    s.send()                                                  # ele arrumou a lista: o "Tentar de novo" da janela
    assert not s.maps[0].refused and s.maps[0].plan.rows[0] == 38 and s.left == 0 and s.error == ""


@pytest.mark.parametrize("refusal", [("valor", 'a lista da célula H14 não tem "?"'),
                                     ("interno", "a planilha recusou a gravação e nada ficou gravado", True)])
def test_a_sheet_that_refuses_the_question_mark_gets_everything_else(tmp_path, refusal):
    """Uma caixinha que só aceita sim ou não: a célula em dúvida fica vazia, e o resto do vídeo vai."""
    script = FakeScript(shopify())
    script.refuse = [refusal]
    nobody = {"obj": None, "unsure": frozenset({"obj"})}
    grid = map_out(team="SHOPIFY", video="grade", changes={2: nobody, 3: {"kills": None, "died": None}})
    solo = map_out(team="SHOPIFY", video="tela única")        # (a mesma partida: completa o que a grade não soube)
    s = sending(script, grid, solo, folder=tmp_path)
    s.send()
    assert (s.error, s.left, [m.refused for m in s.maps]) == ("", 0, ["", ""])
    assert len(s.warnings) == 1 and s.warnings[0].startswith('a planilha não aceitou o "?" nas células em dúvida')
    assert script.get(14, "Atom Kills") == script.get(16, "Atom Kills") == 2 and script.get(16, "Kason Died") is True
    assert "?" not in [v for row in script.rows for v in row]
    assert not any(row[6] == "?" for m in ("grade", "tela única") for row in sent_file(tmp_path / m))
    # o "?" era a única coisa que faltava: a janela também diz
    script = FakeScript(shopify())
    for first in (True, False):
        script.refuse = [refusal]
        s = sending(script, grid)
        s.send()
        assert (s.error, s.left, s.filled > 0, s.maps[0].refused, len(s.warnings)) == ("", 0, first, "", 1)
    # recusado também sem o "?", o motivo era outro: o "?" continua valendo para os outros vídeos
    script = FakeScript(shopify())
    script.refuse = [("interno", "a planilha recusou a gravação e nada ficou gravado", True)] * 2
    s = sending(script, map_out(team="SHOPIFY", changes={2: nobody}),
                map_out("Kafe", team="SHOPIFY", video="live 2", changes={2: nobody}))
    s.send()
    assert [bool(m.refused) for m in s.maps] == [True, False] and not s.warnings and not s.error
    assert (script.get(14, "Map"), script.get(15, "Atom Objetive")) == ("Kafe", "?")
    # ela aceitando, o "?" fica, e a leitura certa do outro vídeo entra no lugar dele
    script = FakeScript(shopify())
    s = sending(script, grid)
    s.send()
    assert script.get(15, "Atom Objetive") == script.get(16, "GMZ Kills") == "?" and not s.warnings
    s = sending(script, solo)
    s.send()
    assert s.error == "" and script.get(16, "GMZ Kills") == 1


def test_a_refused_replacement_does_not_hold_the_others(tmp_path):
    script = FakeScript(shopify(), overlapping(), block("Shopify", "2027-03-05", "Kafe", 1, "L" + WLS[1:]))
    s = sending(script, map_out(), map_out("Kafe", team="SHOPIFY", video="outra"), folder=tmp_path)
    s.send()
    script.refuse = [("valor", "a lista da célula L14 não tem isso")]
    s.replace(s.clashes)
    assert s.error == "" and [m.replaced for m in s.maps] == [0, 1] and s.changed == []
    assert [bool(m.refused) for m in s.maps] == [True, False] and len(s.maps[0].clashes) == 3
    assert (script.get(14, "W OR L"), script.get(26, "W OR L")) == ("L", "W")
    s.replace(s.clashes)
    assert s.replaced == 4 and not s.maps[0].refused and script.get(14, "W OR L") == "W"


def test_errors_of_the_connection_stop_the_sending(tmp_path):
    script = FakeScript(shopify(), half_done())
    # chave errada, planilha sem a coluna: nada, e a mensagem pronta
    s = E.Sending(oficial_rede.Oficial(URL, "x" * 40, post=script), [E.Item(map_out())])
    s.send()
    assert s.code == "chave" and "copie o código de novo" in s.error and "x" * 40 not in s.error
    script.data["cabecalho"] = ["Coluna"] * len(HEADER)
    s = sending(script, map_out())
    s.send()
    assert "não achei na aba" in s.error and s.maps[0].plan is None and s.maps[0].label == "Border"


# ------------------------------------------------------------------ resposta que não chega

@pytest.mark.parametrize("lost, writes", [("gravou", 1), ("404", 1), ("nada", 2)])
def test_lost_reply_is_checked_by_reading_again(tmp_path, lost, writes):
    script = FakeScript(shopify(), half_done())
    script.lost = [lost]
    s = sending(script, map_out(), folder=tmp_path)
    s.send()
    assert (s.error, s.warnings, s.left, s.clashes) == ("", [], 0, [])
    assert script.log.count("gravar") == writes and script.get(25, "Atom Kills") == 2
    lines = sent_file(tmp_path / "live")
    assert len(lines) == s.filled > 50 and {r[-1] for r in lines} == {"gravado"}


def test_reading_waits_for_the_write_in_progress(tmp_path):
    script = FakeScript(shopify(), half_done())
    script.busy = 2
    s = sending(script, map_out(), folder=tmp_path)
    s.send()
    assert s.error == "" and s.filled and script.log == ["ler"] * 3 + ["gravar"]
    script.busy = 9
    s = sending(script, map_out(), folder=tmp_path)
    s.send()
    assert s.code == "ocupado" and "em andamento" in s.error and script.log[4:] == ["ler"] * 3


@pytest.mark.parametrize("by_column", [True, False])
def test_a_write_cut_in_the_middle_never_makes_a_second_block(by_column):
    """O Google cortou o script com parte de um bloco novo gravada: a leitura seguinte tem que reconhecer o bloco."""
    full = FakeScript(shopify(), spare=4)
    whole = sending(full, map_out("Kafe", team="SHOPIFY"))
    whole.send()
    for cut in range(whole.filled + 1):
        script = FakeScript(shopify(), spare=4)
        script.lost, script.by_column = [cut], by_column
        s = sending(script, map_out("Kafe", team="SHOPIFY"))
        s.send()
        assert s.error == "" and s.maps[0].plan.rows == (14, 25), cut
        if s.waiting:
            s.confirm([0])
        # (o round com parte dos kills é como um que alguém preencheu: vira pergunta)
        assert not s.waiting and s.left == 0 and {x.what.split()[-1] for _, x in s.clashes} <= {
            "Kills", "Died", "Objetivo"}, cut
        s.replace(s.clashes)
        assert script.rows == full.rows, cut


def test_lost_reply_without_internet_after_it_is_said_and_written_down(tmp_path):
    script = FakeScript(shopify(), half_done())
    script.lost = ["caiu"]
    s = sending(script, map_out(), folder=tmp_path)
    s.send()
    assert s.code == "rede" and "confira a internet" in s.error and s.filled == 0
    assert len(s.warnings) == 1 and s.warnings[0].startswith("não sei se") and "Five Fears 03/05 Border" in s.warnings[0]
    lines = sent_file(tmp_path / "live")
    assert {r[-1] for r in lines} == {E.NO_REPLY}
    # a internet voltou: o que tinha sido gravado é reconhecido, sem gravar de novo
    script.offline = False
    s.send()
    assert (s.error, s.warnings, s.left, s.filled) == ("", [], 0, len(lines)) and script.log.count("gravar") == 1
    assert [r[-1] for r in sent_file(tmp_path / "live")] == [E.NO_REPLY] * len(lines) + ["gravado"] * len(lines)


# ------------------------------------------------------------------ confirmação

def test_doubtful_map_is_only_written_after_a_yes(tmp_path):
    script = FakeScript(shopify(), half_done())
    s = sending(script, map_out("Kafe", team="TIME NOVO", video="nova"), map_out(), folder=tmp_path)
    s.send()
    assert s.waiting == [0] and "nunca apareceu" in s.maps[0].waiting and s.maps[0].filled == 0 and s.maps[1].filled
    assert script.get(26, "Team Name") == "" and s.left == 0
    s.confirm([0])
    assert s.waiting == [] and s.maps[0].kind == "novo" and s.maps[0].plan.rows == (26, 37)
    assert script.get(26, "Team Name") == "TIME NOVO" and script.get(37, "W OR L") == WLS[-1]
    assert s.maps[0].notes[0].startswith("confirmado por você")
    assert {r[2] for r in sent_file(tmp_path / "nova")} == {"TIME NOVO 03/05 Kafe"}


def test_yes_does_not_count_for_another_doubt(tmp_path):
    """Entre a pergunta e o sim, a planilha mudou: a dúvida agora é outra, e ele tem que ver."""
    wrong = "LLLL" + WLS[4:]                                    # 3 W/L diferentes: pode ser outra partida
    script = FakeScript(shopify(), block("Five Fears", "2027-03-05", "Border", 1, wrong))
    s = sending(script, map_out(results="WWW" + wrong[3:]), folder=tmp_path)
    s.send()
    first = s.maps[0].waiting
    assert "3 W/L" in first
    script.put(17, "W OR L", "W")
    s.confirm([0])
    assert s.waiting == [0] and "4 W/L" in s.maps[0].waiting and s.filled == 0 and script.log.count("gravar") == 0
    s.confirm([0])
    assert s.waiting == [] and s.filled > 0
    assert [x.what for _, x in s.clashes] == ["W/L"] * 4      # e o que já estava lá continua sendo pergunta


# ------------------------------------------------------------------ trocar o que já estava preenchido

@pytest.mark.parametrize("typed", ["LWLLWWLWLWLL", "WWWWWWLLLLLL", ""])
def test_a_yes_to_a_new_block_never_goes_to_another_one(typed):
    """O mesmo mapa 2 vezes no vídeo, e na planilha só o bloco de um: o sim é para o bloco que a janela mostrava."""
    first = map_out("Clubhouse", "FIVE FEARS", results="WLWWLLWLWLWW")
    second = map_out("Clubhouse", "FIVE FEARS", results="LWLLWWLWLWLL")
    second = replace(second, rounds=tuple(replace(r, url=link(r.round, slip=7200)) for r in second.rounds))
    script = FakeScript(block("Shopify", "2027-03-01", "Bank", 1, WLS),
                        block("Five Fears", "2027-03-05", "Club", 1, typed), spare=4)
    s = sending(script, first, second)
    s.send()
    shown = [m.plan.rows for m in s.maps]
    new = next(i for i, m in enumerate(s.maps) if m.waiting and m.kind == "novo")
    s.confirm([new])
    assert not s.error and s.maps[new].plan.rows == shown[new] and not s.maps[new].clashes and not s.maps[new].waiting
    assert s.maps[new].notes[0].startswith("confirmado por você: o vídeo tem mais de um Club, e o outro já ficou nas")
    while s.waiting:
        s.confirm(s.waiting)
    assert [m.plan.rows for m in s.maps] == shown
    assert sum(script.get(r, "Map") == "Club" for r in (2, 14, 26, 38)) == 2


def overlapping():
    return block("Five Fears", "2027-03-05", "Border", 1, "L" + WLS[1:], {
        2: {"OPK OR OPD": "OPD", "Nome": "Atom"}, 3: {"Atom Kills": 5, "Kason Died": True, "GMZ Kills": 1}})


def test_only_the_marked_ones_are_replaced(tmp_path):
    script = FakeScript(shopify(), overlapping())
    s = sending(script, map_out(), folder=tmp_path)
    s.send()
    found = {(x.round, x.what): (i, x) for i, x in s.clashes}
    assert set(found) == {(1, "W/L"), (2, "Primeiro duelo"), (3, "Kills")}
    before = len(sent_file(tmp_path / "live"))
    s.replace([found[1, "W/L"], found[2, "Primeiro duelo"]])
    assert (s.error, s.changed, s.replaced) == ("", [], 2) and [x for _, x in s.clashes] == [found[3, "Kills"][1]]
    assert (script.get(14, "W OR L"), script.get(15, "OPK OR OPD"), script.get(15, "Nome")) == ("W", "OPK", "Gomez")
    assert script.get(16, "Atom Kills") == 5 and script.log == ["ler", "gravar", "gravar"]
    assert [r[1:] for r in sent_file(tmp_path / "live")[before:]] == [
        ["14", "Five Fears 03/05 Border", "1", "W OR L", "L", "W", "gravado"],
        ["15", "Five Fears 03/05 Border", "2", "OPK OR OPD", "OPD", "OPK", "gravado"],
        ["15", "Five Fears 03/05 Border", "2", "Nome", "Atom", "Gomez", "gravado"]]
    s.replace([])
    assert script.log.count("gravar") == 2


@pytest.mark.parametrize("sign", "=+-@")
def test_text_that_excel_would_run_goes_with_an_apostrophe(tmp_path, sign):
    note = f"{sign}ver depois"
    script = FakeScript(shopify(), block("Five Fears", "2027-03-05", "Border", 1, WLS, {1: {"Round URL": note}}))
    s = sending(script, map_out(), folder=tmp_path)
    s.send()
    s.replace(s.clashes)
    assert [r[4:7] for r in sent_file(tmp_path / "live") if r[1] == "14" and r[4] == "Round URL"] == [
        ["Round URL", f"'{note}", link(1)]]


def test_what_changed_after_he_saw_it_is_not_replaced(tmp_path):
    script = FakeScript(shopify(), overlapping())
    s = sending(script, map_out(), folder=tmp_path)
    s.send()
    found = {x.what: (i, x) for i, x in s.clashes}
    script.put(16, "Atom Kills", 4)                             # ele viu 5
    s.replace(list(found.values()))
    assert script.get(16, "Atom Kills") == 4 and s.replaced == 2 and s.error == ""
    assert [x.what for _, x in s.changed] == ["Kills"]
    assert [(x.what, x.sheet) for _, x in s.clashes] == [("Kills", "Atom 4, GMZ 1")]       # de novo na lista, com o de agora


def test_lost_reply_while_replacing(tmp_path):
    script = FakeScript(shopify(), overlapping())
    s = sending(script, map_out(), folder=tmp_path)
    s.send()
    script.lost = ["gravou"]
    s.replace(s.clashes)
    assert (s.error, s.changed, s.replaced, s.clashes) == ("", [], 3, []) and script.log.count("gravar") == 2
    script = FakeScript(shopify(), overlapping())
    s = sending(script, map_out(), folder=tmp_path)
    s.send()
    script.offline = True
    s.replace(s.clashes)
    assert "confira a internet" in s.error and s.replaced == 0 and len(s.clashes) == 3 and script.get(14, "W OR L") == "L"


def test_two_videos_of_the_same_match_that_disagree(tmp_path):
    """A mesma partida em grade e em tela única: as duas querem trocar a mesma célula. Vale a primeira marcada; a
    outra não some nem grava por cima calada."""
    script = FakeScript(shopify(), overlapping())
    one = map_out(video="grade")
    two = map_out(video="tela unica", changes={3: {"kills": {**map_out().rounds[0].kills, "Atom": 4}}})
    s = sending(script, one, two, folder=tmp_path)
    s.send()
    same = [(i, x) for i, x in s.clashes if x.what == "Kills" and x.round == 3]
    assert [(i, x.sheet, x.program) for i, x in same] == [(0, "Atom 5, GMZ 1", "Atom 2, GMZ 1"),
                                                          (1, "Atom 5, GMZ 1", "Atom 4, GMZ 1")]
    s.replace([t for t in s.clashes])
    assert script.get(16, "Atom Kills") == 2 and script.get(14, "W OR L") == "W"
    assert [(x.sheet, x.program, x.note) for _, x in s.clashes] == [
        ("Atom 2, GMZ 1", "Atom 4, GMZ 1", 'trocado agora pelo vídeo "grade"')]
    assert s.changed == s.clashes and s.replaced == 3
    s.replace(s.clashes)                                        # visto de novo e marcado: agora troca
    assert script.get(16, "Atom Kills") == 4 and s.clashes == [] and s.error == ""


def kills_in(script, line):
    return {w: script.get(line, f"{w} Kills") for w in ("Atom", "GMZ", "Hotancold", "Spiritz", "Kason")}


def test_two_videos_never_leave_a_round_with_the_kills_of_both(tmp_path):
    """Cada um quer mudar as kills de um jogador diferente: trocadas as duas, o round ficaria com as somadas (6)."""
    his = {"Atom Kills": 2, "Kason Kills": 2, "Kason Died": True}
    script = FakeScript(shopify(), block("Five Fears", "2027-03-05", "Border", 1, WLS, {3: his}))
    read = dict.fromkeys(("Atom", "GMZ", "Hotancold", "Spiritz", "Kason"), 0)
    one = map_out(video="grade", changes={3: {"kills": {**read, "Atom": 3, "Kason": 2}}})
    two = map_out(video="tela unica", changes={3: {"kills": {**read, "Atom": 2, "Kason": 3}}})
    s = sending(script, one, two, folder=tmp_path)
    s.send()
    assert kills_in(script, 16) == {**read, "Atom": 2, "Kason": 2}
    s.replace(s.clashes)
    assert kills_in(script, 16) == {**read, "Atom": 3, "Kason": 2} and s.replaced == 1
    [(_, x)] = s.clashes
    assert (x.sheet, x.program) == ("Atom 3, Kason 2", "Atom 2, Kason 3") and s.changed == s.clashes
    s.replace(s.clashes)
    assert kills_in(script, 16) == {**read, "Atom": 2, "Kason": 3} and not s.clashes and not s.error


def test_someone_typing_another_kill_of_the_round_stops_the_replacement(tmp_path):
    """O programa só troca a do Atom, mas a pergunta era o round inteiro: a kill que alguém pôs no meio muda a pergunta."""
    script = FakeScript(shopify(), block("Five Fears", "2027-03-05", "Border", 1, WLS, {
        3: {"Atom Kills": 1, "GMZ Kills": 1, "Kason Died": True}}))
    s = sending(script, map_out(), folder=tmp_path)
    s.send()
    [(_, x)] = s.clashes
    assert [c.column for c in x.cells] == ["Atom Kills"]
    script.before_write = [lambda: script.put(16, "Spiritz Kills", 3)]
    s.replace(s.clashes)
    assert kills_in(script, 16) == {"Atom": 1, "GMZ": 1, "Hotancold": 0, "Spiritz": 3, "Kason": 0} and not s.replaced
    assert [x.sheet for _, x in s.changed] == ["Atom 1, GMZ 1"] and [x.sheet for _, x in s.clashes] == ["Atom 1, GMZ 1, Spiritz 3"]


def test_the_kills_can_be_replaced_when_the_zeros_were_not_written(tmp_path):
    """A planilha recusou uma célula do vídeo (a Bomb fora da lista), e nenhum 0 entrou: a troca marcada vai assim mesmo."""
    script = FakeScript(shopify(), block("Five Fears", "2027-03-05", "Border", 1, WLS, {3: {"Atom Kills": 1, "Kason Died": True}}))
    script.refuse = [("valor", "a lista da célula F14 não tem isso")]
    s = sending(script, map_out(), folder=tmp_path)
    s.send()
    assert s.maps[0].refused and kills_in(script, 16)["GMZ"] == ""
    s.replace(s.clashes)
    assert (s.replaced, s.changed, s.error) == (1, [], "")
    assert kills_in(script, 16) == {"Atom": 2, "GMZ": 1, "Hotancold": "", "Spiritz": "", "Kason": ""}
    s.send()
    assert kills_in(script, 16) == {"Atom": 2, "GMZ": 1, "Hotancold": 0, "Spiritz": 0, "Kason": 0} and not s.clashes


def test_closing_the_program_stops_between_two_writes(tmp_path):
    script = FakeScript(shopify())
    stop = threading.Event()
    script.before_write = [stop.set]
    s = sending(script, *(map_out(n, team="SHOPIFY", video=n) for n in ("Kafe", "Labs")), folder=tmp_path, stop=stop)
    s.send()
    assert script.log == ["ler", "gravar"] and "foi fechado" in s.error
    assert len(sent_file(tmp_path / "Kafe")) == s.filled and s.left > 0 and not (tmp_path / "Labs" / E.SENT_FILE).exists()


# ------------------------------------------------------------------ os mapas da janela e de uma pasta

def video_result(folder, title="vs SR - 3/5", date="2027-03-05", maps=((WLS, "Bank"), (WLS[::-1], "Border")),
                 video_id="abcdefghijk"):
    """Um vídeo analisado, como o da janela, com a planilha.xlsx dele na pasta."""
    maps = _maps(*maps)
    source = VideoSource(path=folder / "v.mp4", title=title, date=date, video_id=video_id)
    folder.mkdir(parents=True)
    write_sheet(maps, folder / "planilha.xlsx", source)
    return JobResult(source, maps, folder)


def test_maps_of_the_window_and_of_a_folder(tmp_path):
    root = tmp_path / "resultados"
    result = video_result(root / "a" / "a_parte_1" / "live 2")
    video_result(root / "a" / "a_parte_1" / "live 1", date="2027-03-02")
    video_result(root / "b" / "live 1", date="2027-03-09")               # o mesmo nome de pasta em outro conjunto
    (root / "b" / "estragada").mkdir()
    (root / "b" / "estragada" / "planilha.xlsx").write_bytes(b"PK\x03\x04 cortado")
    ours = E.result_items(result)
    assert [(i.out.map, i.folder) for i in ours] == [("Bank", result.out_dir), ("Border", result.out_dir)]
    items = E.folder_items(root)
    assert [i.out for i in items] == E.maps_from_folder(root)           # a mesma lista, na mesma ordem
    assert [(i.folder.relative_to(root).as_posix(), i.out.date) for i in items] == [
        ("b/estragada", None), *[("a/a_parte_1/live 1", "2027-03-02")] * 2, *[("a/a_parte_1/live 2", "2027-03-05")] * 2,
        *[("b/live 1", "2027-03-09")] * 2]
    assert len(E.folder_sheets(root)) == 4 and E.folder_items(tmp_path / "resultados" / "a" / "nada") == []


def test_maps_left_unmarked_keep_waiting(tmp_path):
    """Os dois mapas são de um time novo, e ele marca só o segundo. Gravado, o time passa a existir na planilha, e a
    dúvida do primeiro some: nem por isso ele vai junto."""
    script = FakeScript(shopify(), spare=30)
    s = sending(script, map_out(team="ACME"), map_out("Kafe", team="ACME", video="live 2"), folder=tmp_path)
    s.send()
    assert s.waiting == [0, 1] and "nunca apareceu" in s.maps[0].waiting
    s.confirm([1])
    assert (s.error, s.waiting) == ("", [0]) and [script.get(n, "Map") for n in (14, 26)] == ["Kafe", ""]
    s.confirm([0])
    assert (s.error, s.waiting) == ("", []) and script.get(26, "Map") == "Border"


def boxes(script, row):
    return [who for who, word in zip(PLAYERS, ("Objetive", "Objetive", "Objetivo", "Objetivo", "Objetivo"), strict=True)
            if script.get(row, f"{who} {word}") is True]


def test_an_objective_marked_in_the_middle_is_never_joined_by_another():
    """Ele marca a bola laranja na planilha com a janela aberta (ou durante o envio): ninguém mais é marcado no round."""
    script = FakeScript(shopify(), block("Five Fears", "2027-03-05", "Border", 1, WLS, {3: {"Atom Kills": 2}}))
    s = sending(script, map_out(changes={3: {"obj": who("Atom")}, 5: {"obj": who("GMZ")}}))
    script.before_write = [lambda: script.put(18, "Spiritz Objetivo", True)]
    s.send()
    assert boxes(script, 18) == ["Spiritz"] and not s.error
    assert {x.what: (x.sheet, x.program) for _, x in s.clashes if x.round == 5} == {MARKED: ("Spiritz", "GMZ")}
    [asked] = [t for t in s.clashes if t[1].round == 3 and t[1].what == "Objetivo"]
    script.put(16, "Kason Objetivo", True)
    s.replace([asked])
    assert boxes(script, 16) == ["Kason"] and len(s.changed) == 1
    assert [(x.sheet, x.program) for _, x in s.clashes if x.round == 3 and x.what == MARKED] == [("Kason", "Atom")]


def test_two_videos_with_another_objective_mark_only_one_player():
    kills = {3: {"Atom Kills": 2, "GMZ Kills": 1, "Kason Died": True}}
    maps = [map_out(video="grade", changes={3: {"obj": who("Kason")}}), map_out(video="tela", changes={3: {"obj": who("Atom")}})]
    for pick in (slice(None), slice(0, 1), slice(1, 2)):
        script = FakeScript(shopify(), block("Five Fears", "2027-03-05", "Border", 1, WLS, kills))
        s = sending(script, *maps)
        s.send()
        asked = [t for t in s.clashes if t[1].what == "Objetivo"]
        assert [(x.sheet, x.program) for _, x in asked] == [("ninguém", "Kason"), ("ninguém", "Atom")]
        s.replace(asked[pick])
        assert not s.error and len(boxes(script, 16)) == 1
        # a outra volta dizendo quem está marcado, e fora do "Marcar todas"
        [x] = [x for _, x in s.clashes if x.round == 3]
        assert (x.what, x.sheet, {x.program}) == (MARKED, *boxes(script, 16), {"Atom", "Kason"} - set(boxes(script, 16)))
        s.replace(s.clashes)
        assert boxes(script, 16) == [x.program] and not s.error


NOBODY = dict.fromkeys(PLAYERS, 0)


def border(**round_3):
    """A planilha com o Border do pedido e, se vier, o round 3 (a linha 16) já preenchido por ele."""
    return FakeScript(shopify(), block("Five Fears", "2027-03-05", "Border", 1, WLS, {
        3: {name.replace("_", " "): value for name, value in round_3.items()}}))


def dead(script, line):
    return [w for w in PLAYERS if script.get(line, f"{w} Died") is True]


def test_a_death_marked_in_the_middle_makes_the_round_his():
    """Ele começa a preencher o round (uma morte) enquanto o programa grava: as kills viram pergunta."""
    script = border()
    script.before_write = [lambda: script.put(16, "Spiritz Died", True)]
    s = sending(script, map_out())
    s.send()
    assert kills_in(script, 16) == NOBODY and dead(script, 16) == ["Spiritz"] and not s.error
    assert [(x.what, x.sheet, x.program) for _, x in s.clashes] == [
        ("Kills", "nenhuma", "Atom 2, GMZ 1"), ("Spiritz Died", "morreu", "não morreu"), ("Kason Died", "não morreu", "morreu")]


def test_a_write_cut_in_the_middle_finishes_the_round():
    """O Google corta o script no meio: o que ele deixou pela metade é do programa, que termina o que começou."""
    kills = {**NOBODY, "Atom": 3, "GMZ": 2}
    for cut in (1, 2, 3):
        script = border(Atom_Kills=2, Kason_Kills=3, Kason_Died=True)
        s = sending(script, map_out(changes={3: {"kills": kills}}))
        s.send()
        script.lost = [cut]
        s.replace(s.clashes)
        assert (kills_in(script, 16), s.replaced, s.changed, s.clashes, s.error) == (kills, 1, [], [], "")
    # no preenchimento, a kill de um jogador não faz do round um round dele
    blank = border().rows
    for cut in range(1, 200, 7):
        script = border()
        s = sending(script, map_out(), map_out(video="tela unica"))
        script.lost = [cut]
        s.send()
        assert not s.clashes and not s.error and s.filled == len({
            (r, c) for r, row in enumerate(script.rows) for c, v in enumerate(row) if v != blank[r][c] or v is True})
        assert all(kills_in(script, n) == {**NOBODY, "Atom": 2, "GMZ": 1} and dead(script, n) == ["Kason"] for n in range(14, 26))


def test_a_cut_write_does_not_hide_what_the_other_video_says():
    script = border()
    s = sending(script, map_out(), map_out(video="tela unica", changes={1: {"kills": {**NOBODY, "Spiritz": 1}}}))
    script.lost = [60]
    s.send()
    assert kills_in(script, 14) == {**NOBODY, "Atom": 2, "GMZ": 1} and not s.error
    assert [(i, x.round, x.sheet, x.program) for i, x in s.clashes] == [(1, 1, "Atom 2, GMZ 1", "Spiritz 1")]


def test_the_question_is_about_what_he_saw(tmp_path):
    """A planilha mudou depois da pergunta (uma leitura no meio não a refaz): a troca não mistura as kills dos dois."""
    for typed in (1, 3):
        script = border(Atom_Kills=1, GMZ_Kills=1, Kason_Died=True)
        script.before_write = [lambda: script.put(16, "Spiritz Kills", typed)]     # noqa: B023 - usada já
        script.refuse = [("valor", "a lista da célula F14 não tem isso")]
        s = sending(script, map_out())
        s.send()
        s.replace(s.clashes)
        assert kills_in(script, 16)["Spiritz"] == typed and kills_in(script, 16)["Atom"] == 1 and not s.error
        assert not s.replaced and [x.sheet for _, x in s.clashes] == [f"Atom 1, GMZ 1, Spiritz {typed}"]
        s.replace(s.clashes)
        assert kills_in(script, 16) == {"Atom": 2, "GMZ": 1, "Hotancold": "", "Spiritz": 0, "Kason": ""} and not s.error


def test_a_yes_to_another_map_does_not_stop_the_replacement():
    """Ele apagou uma kill entre o envio e o sim de outro mapa: o 0 dela não foi gravado, e a troca sabe disso."""
    script = FakeScript(shopify(), block("Five Fears", "2027-03-05", "Border", 1, WLS), spare=2)
    s = sending(script, map_out(), map_out("Kafe", team="ACME", video="live 2"))
    s.send()
    script.put(15, "GMZ Kills", "")
    script.put(15, "Atom Kills", 3)
    s.confirm([1])
    assert [(i, x.sheet, x.program) for i, x in s.clashes] == [(0, "Atom 3", "Atom 2, GMZ 1")]
    s.replace(s.clashes)
    assert (s.error, s.replaced, s.changed) == ("", 1, []) and kills_in(script, 15) == {**NOBODY, "Atom": 2, "GMZ": 1}


def test_the_other_video_is_compared_again_after_a_replacement():
    """O segundo vídeo sabe que não viu todas as kills: depois da troca pelo primeiro, ele só acrescenta."""
    script = border(Kason_Died=True)
    s = sending(script, map_out(video="grade", changes={3: {"kills": {**NOBODY, "Atom": 1, "Kason": 2}}}),
                map_out(video="tela", changes={3: {"kills": {**NOBODY, "Hotancold": 1}, "doubt": "faltam 4 kills"}}))
    s.send()
    s.replace([t for t in s.clashes if t[0] == 0])
    assert [(x.sheet, x.program) for _, x in s.clashes] == [("Atom 1, Kason 2", "Atom 1, Hotancold 1, Kason 2")]
    s.replace(s.clashes)
    assert kills_in(script, 16) == {**NOBODY, "Atom": 1, "Hotancold": 1, "Kason": 2} and not s.clashes and not s.error


def test_the_opening_of_the_other_video_never_mixes_the_pair():
    """OPK/OPD e Nome são um par: um vídeo troca só o OPK, o outro só o nome."""
    script = border(OPK_OR_OPD="OPK", Nome="Atom", Atom_Kills=2, GMZ_Kills=1, Kason_Died=True)
    s = sending(script, map_out(video="grade", changes={3: {"op": ("OPD", "Atom")}}),
                map_out(video="tela", changes={3: {"op": ("OPK", "Gomez")}}))
    s.send()
    s.replace(s.clashes)
    assert (script.get(16, "OPK OR OPD"), script.get(16, "Nome")) == ("OPD", "Atom")
    assert [(x.sheet, x.program) for _, x in s.clashes] == [("OPD Atom", "OPK Gomez")] and s.changed == s.clashes
    s.replace(s.clashes)
    assert (script.get(16, "OPK OR OPD"), script.get(16, "Nome")) == ("OPK", "Gomez") and not s.clashes


def test_two_videos_that_do_not_know_the_planter_agree():
    """Um diz que ninguém plantou, o outro viu o plant sem saber de quem (ou nem leu): o segundo envio não muda nada."""
    nobody, seen, unread = {}, {"obj": None, "unsure": frozenset({"obj"})}, {"obj": None}
    for one, two, mark in ((nobody, seen, "?"), (seen, nobody, "?"), (nobody, unread, False), (unread, nobody, False),
                           (seen, {"obj": who("Atom")}, True), ({"obj": who("Atom")}, seen, True)):
        script = border()
        maps = [map_out(video="grade", changes={3: one}), map_out(video="tela", changes={3: two})]
        s = sending(script, *maps)
        s.send()
        assert script.get(16, "Atom Objetive") == mark and not s.clashes and not s.error
        writes = script.log.count("gravar")
        sending(script, *maps).send()
        assert script.log.count("gravar") == writes


def test_lost_replies_in_a_row_count_once(tmp_path):
    script = border(Atom_Kills=1, GMZ_Kills=1, Kason_Died=True)
    script.lost = ["nada", "gravou"]
    s = sending(script, map_out(), folder=tmp_path)
    s.send()
    lines = sent_file(tmp_path / "live")
    assert not s.error and s.filled == len(lines) == len({(x[1], x[4]) for x in lines})
    script.lost = ["nada", "gravou"]
    s.replace(s.clashes)
    assert (s.replaced, s.clashes, s.error) == (1, [], "") and len(sent_file(tmp_path / "live")) == len(lines) + 1


def test_what_the_other_video_filled_is_not_missing():
    script = border()
    script.refuse = [("valor", "a lista da célula F14 não tem isso")]
    s = sending(script, map_out(video="grade"), map_out(video="tela unica", changes={3: {"kills": {**NOBODY, "Atom": 2}}}))
    s.send()
    assert s.maps[0].refused and s.maps[1].filled and s.left == 0


def test_only_the_last_notice_of_the_script_stays(tmp_path):
    notices = iter(["o filtro vai só até a linha 7", "o filtro vai só até a linha 8"])

    class Client:
        unverified = ()
        notice = ""

        def __init__(self, script):
            self.real = oficial_rede.Oficial(URL, KEY, post=script)

        def read(self):
            return self.real.read()

        def write(self, *args):
            self.notice = next(notices)
            return self.real.write(*args)

    script = FakeScript(shopify(), spare=30)
    s = E.Sending(Client(script), [E.Item(map_out(team="SHOPIFY"), None),
                                   E.Item(map_out("Kafe", team="SHOPIFY", video="live 2"), None)], pause=0)
    s.send()
    assert not s.error and s.warnings == ["o filtro vai só até a linha 8"]


# ------------------------------------------------------------------ os personagens ("Atom OP" a "Kas OP")

def ops_in(script, line):
    return [script.get(line, title) for title in OPS]


def test_the_picks_are_written_and_kept_in_the_file(tmp_path):
    script = border()
    ours = map_out(picks=FIVE, changes={3: {"picks": {"Atom": "jag"}}})
    s = sending(script, ours, folder=tmp_path)
    s.send()
    assert (s.error, s.warnings, s.no_picks, s.clashes) == ("", [], "", [])
    assert ops_in(script, 14) == list(FIVE.values()) and ops_in(script, 16) == ["jag", "?", "?", "?", "?"]
    lines = sent_file(tmp_path / "live")
    assert ["2027-03-06 21:30:00", "14", "Five Fears 03/05 Border", "1", "Kas OP", "", "sent", "gravado"] in lines
    assert ["2027-03-06 21:30:00", "16", "Five Fears 03/05 Border", "3", "Gomez OP", "", "?", "gravado"] in lines
    assert s.maps[0].to_check == 1                            # o round com o "?" está entre os para conferir
    writes = script.log.count("gravar")
    again = sending(script, ours, folder=tmp_path)
    again.send()
    assert script.log.count("gravar") == writes and again.maps[0].to_check == 1


def test_the_old_script_gets_everything_but_the_picks(tmp_path):
    """O código do Google de antes: as mesmas células de hoje, sem erro, e o aviso com o que fazer. A pasta de uma versão
    antiga, que não tem personagem nenhum, não avisa nada."""
    his = {"Bomb": "(Border) Vents", "Atom_OP": "ela"}
    new, old = border(**his), border(**his)
    old.data["versao"] = 2
    for script in (new, old):
        s = sending(script, map_out(picks=FIVE), folder=tmp_path)
        s.send()
        assert (s.error, s.left, s.warnings) == ("", 0, []) and script.log == ["ler", "gravar"]
        s.replace(s.clashes)                                  # (o aviso continua na janela depois da troca)
        assert s.error == "" and s.no_picks == ("" if script is new else oficial_rede.UPDATE_PICKS)
    first = HEADER.index("Atom\nOP")
    assert ops_in(old, 14) == [""] * 5 and ops_in(old, 16) == ["ela", "", "", "", ""] and ops_in(new, 16) == list(FIVE.values())
    assert [row[:first] + row[first + 5:] for row in old.rows] == [row[:first] + row[first + 5:] for row in new.rows]
    said = oficial_rede.UPDATE_PICKS
    assert said.startswith("os personagens (Atom OP a Kas OP) não foram") and oficial_rede.UPDATE_STEPS in said
    script = border()
    script.data["versao"] = 2
    s = sending(script, map_out())
    s.send()
    assert s.filled and not s.no_picks


def test_a_sheet_without_the_column_of_a_pick_says_so():
    script = border()
    script.data["cabecalho"] = [h if h != "Hot\nOP" else "Hot" for h in HEADER]
    s = sending(script, map_out(picks=FIVE))
    s.send()
    assert not s.error and not s.left and s.no_picks == ('os personagens de Hot OP não foram: não achei a coluna na aba "Dados '
                                                         'das Taticas", ou há duas com o mesmo título')
    assert script.get(14, "Kas OP") == "sent"


def test_two_videos_never_leave_a_round_with_the_picks_of_both():
    """Os dois discordam da planilha em jogadores diferentes: trocados os dois, o round ficaria com o mesmo personagem duas
    vezes. Vale o primeiro marcado, e o outro volta com o que há agora."""
    script = border(**{title.replace(" ", "_"): pick for title, pick in zip(OPS, ("mir", "ela", "smo", "sol", "sent"))})
    s = sending(script, map_out(video="grade", changes={3: {"picks": FIVE}}),
                map_out(video="tela", changes={3: {"picks": {**FIVE, "Atom": "aza", "GMZ": "ela"}}}))
    s.send()
    assert [(i, x.what, x.sheet, x.program) for i, x in s.clashes] == [
        (0, "Personagens", "GMZ ela", "GMZ aza"), (1, "Personagens", "Atom mir", "Atom aza")]
    s.replace(s.clashes)
    assert ops_in(script, 16) == list(FIVE.values()) and s.replaced == 1
    assert [(x.sheet, x.program) for _, x in s.clashes] == [("Atom mir, GMZ aza", "Atom aza, GMZ ela")] and s.changed == s.clashes
    s.replace(s.clashes)
    assert ops_in(script, 16)[:2] == ["aza", "ela"] and not s.clashes and not s.error


def test_a_pick_the_sheet_does_not_take_never_holds_the_rest():
    """Uma lista na coluna do personagem: sem o "?", vão as siglas; sem a sigla, os personagens ficam de fora. O "?" da
    Bomb e o resto do vídeo vão do mesmo jeito."""
    ours = map_out(picks=FIVE, changes={2: {"picks": {who: FIVE[who] for who in ("Atom", "GMZ")}, "bomb": ""}})
    other = map_out("Kafe", team="SHOPIFY", video="live 2", picks=FIVE)
    for taken in ({"mir", "aza", "smo", "sol", "sent"}, {"mir", "?"}):
        script = border()
        real = script._write

        def write(ask, real=real, taken=taken):
            bad = [[r, c, ""] for r, c, _, after in ask["celulas"] if c - 1 in {HEADER.index(t.replace(" ", "\n")) for t in OPS}
                   and after not in taken]
            if bad:
                return {"ok": False, "erro": "valor", "mensagem": "a lista da célula não tem isso", "diferentes": bad}
            return real(ask)

        script._write = write
        s = sending(script, ours, other)
        s.send()
        assert (s.error, s.left, s.warnings, [m.refused for m in s.maps]) == ("", 0, [], ["", ""])
        assert script.get(15, "Bomb") == "?" and script.get(26, "Map") == "Kafe"
        if "aza" in taken:
            assert ops_in(script, 15) == ["mir", "aza", "", "", ""] and ops_in(script, 26) == list(FIVE.values())
            assert s.no_picks.startswith('o "?" dos personagens não foi, porque a planilha não aceitou (a lista')
        else:
            assert {v for line in range(14, 38) for v in ops_in(script, line)} == {""}
            assert s.no_picks.startswith("os personagens não foram, porque a planilha não aceitou (a lista")
