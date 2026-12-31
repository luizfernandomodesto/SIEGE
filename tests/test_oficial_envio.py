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

from r6rounds import oficial as O
from r6rounds import oficial_envio as E
from r6rounds import oficial_rede, scrim_nova
from r6rounds.job import JobResult
from r6rounds.oficial import FRESH, MARKED, NEW_SCRIM, ONLY_FRESH, PLAYERS
from r6rounds.oficial_relogio import HEADER as CLOCK_TITLES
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
        self.clock: list[list] | None = None          # as linhas da aba "Kill Timings" (12 valores); None: ela não existe
        self.clock_plays: list = []                   # o que acontece em cada gravação dela: "gravou", "nada", uma recusa ou uma função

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
        if ask["acao"].endswith("_relogio"):
            return json.dumps(self._relogio(ask)).encode()
        if ask["acao"] == "ler":
            if self.busy:
                self.busy -= 1
                return json.dumps({"ok": False, "erro": "ocupado", "mensagem": "outra gravação em andamento"}).encode()
            return json.dumps(self.data).encode()
        if self.before_write:
            self.before_write.pop(0)()
        if self.refuse:                               # ("interno" com True: falhou no meio, sem dizer a célula, e desfez)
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
        if ask["acao"] == "ordenar_homepage":                # (a ordenação de verdade: test_homepage_ordem.py)
            assert ask["linhas"] == [[r[0], r[1], r[3]] for r in rows] and sorted(ask["ordem"]) == list(range(first, first + len(rows)))
            rows[:] = [rows[n - first] for n in ask["ordem"]]
            return {"ok": True, "ordenadas": len(rows), "aviso": ""}
        self.fresh.append(ask["novas"])
        rows += [[""] * len(self.home["cabecalho"]) for _ in ask["novas"]]
        for r, c, before, after in ask["celulas"]:
            assert rows[r - first][c - 1] == before and self.home["cabecalho"][c - 1] not in ("", "Tier", "OPK & OPD")
            rows[r - first][c - 1] = after
        return {"ok": True, "gravadas": len(ask["celulas"]), "nao_conferidas": [], "aviso": ""}

    def _relogio(self, ask):
        """A aba dos horários (a de verdade é testada com o script de verdade): tudo ou nada, e só com a aba como foi lida."""
        if self.data["versao"] < 3:
            return {"ok": False, "erro": "interno",
                    "mensagem": "este script é de uma versão antiga e não conhece o pedido do programa"}
        if ask["acao"] == "ler_relogio":
            return {"ok": True, "versao": 5, "existe": False} if self.clock is None else {
                "ok": True, "versao": 5, "existe": True, "cabecalho": list(CLOCK_TITLES), "livre": len(self.clock) + 2,
                "linhas": [[n, *row] for n, row in enumerate(self.clock, start=2)]}
        play = self.clock_plays.pop(0) if self.clock_plays else ""
        if callable(play):
            play()
        elif isinstance(play, dict):
            return {"ok": False, **play}
        elif play == "nada":
            raise TimeoutError("demorou")
        rows = self.clock or []
        now = {n: [n, *row] for n, row in enumerate(rows, start=2)}
        if (ask["versao_da_aba"] == "nova") != (self.clock is None) or ask["livre"] != len(rows) + 2 or any(
                now.get(line[0]) != line for swap in ask["trocas"] for line in swap["antes"]):
            return {"ok": False, "erro": "mudou", "mensagem": "a aba mudou", "diferentes": []}
        out: dict[int, list] = {1: [], **{n: [row] for n, row in enumerate(rows, start=2)}}
        below = [group["depois_de"] for group in ask["novas"]]
        assert len(set(below)) == len(below) and all(n in out for n in below)
        for swap in ask["trocas"]:
            lines = sorted(line[0] for line in swap["antes"])
            assert lines and swap["depois"] and len({tuple(r[:4]) for r in swap["depois"]}) == 1
            for n in lines:
                out[n] = []
            for i, row in enumerate(swap["depois"]):
                out[lines[min(i, len(lines) - 1)]].append(row)
            for group in ask["novas"]:                # (embaixo do round todo, já trocado)
                group["depois_de"] = lines[-1] if group["depois_de"] in lines else group["depois_de"]
        for group in ask["novas"]:
            out[group["depois_de"]] += group["linhas"]
        done = [row for part in (*ask["novas"], *ask["trocas"]) for row in part.get("linhas") or part["depois"]]
        reserved = [line[1:10] for swap in ask["trocas"] for line in swap["antes"] if not line[11] and not line[12]]
        for row in done:
            timed = bool(row[10]) != bool(row[11]) or not row[10] and row[:9] in reserved          # (o lugar reservado volta como era)
            assert len(row) == 13 and timed and row[8] in ("Kill", "Died", "Plant"), row
        self.clock = [row for n in sorted(out) for row in out[n]]
        if play == "gravou":
            raise TimeoutError("demorou")
        return {"ok": True, "gravadas": len(done), "aviso": ""}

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


def sending(script, *maps, folder=None, new=False, **kw):
    """O envio destes mapas (``MapOut``), cada um com a pasta do vídeo dele (a que existe em ``folder``).
    ``new``: os vídeos estão marcados como scrim nova (o mapa que não está na planilha vai para o bloco novo sem perguntar)."""
    folders = {m.video: folder / m.video for m in maps} if folder else {}
    for path in folders.values():
        path.mkdir(exist_ok=True)
    return E.Sending(oficial_rede.Oficial(URL, KEY, post=script), [E.Item(m, folders.get(m.video), new) for m in maps],
                     pause=0, now=lambda: dt.datetime(2027, 3, 6, 21, 30), **kw)


def of_video(out, video):
    """O mapa com os links de outro vídeo do YouTube (cada vídeo tem o seu endereço; ``map_out`` dá o mesmo a todos)."""
    return replace(out, rounds=tuple(replace(r, url=link(r.round, video)) for r in out.rounds))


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

def test_blank_cells_are_written_and_a_new_map_waits_for_the_scrim_question(tmp_path):
    """(0.17.62) O mapa que não está na planilha, de vídeo sem a caixinha "Scrim nova", deixou de ir sozinho para o bloco
    novo: espera a resposta dele. O que tem lugar (time, dia e mapa batem) vai como sempre."""
    script = FakeScript(shopify(), half_done())
    said = []
    s = sending(script, map_out(), map_out("Kafe", team="SHOPIFY"), folder=tmp_path, say=said.append)
    s.send()
    assert (s.error, s.warnings, s.waiting, s.clashes, s.left) == ("", [], [1], [], 0)
    assert [(m.kind, m.plan.rows) for m in s.maps] == [("existente", (14, 25)), ("novo", (26, 37))]
    assert script.log == ["ler", "gravar"]
    assert script.get(14, "Round URL") == link(1) and script.get(20, "OPK OR OPD") == "OPK"
    assert said[0] == "Lendo a planilha..." and said[-1] == "Gravando na planilha: Five Fears 03/05 Border..."
    border, kafe = s.maps
    assert (border.exact, border.fresh, kafe.exact) == (True, "", False)
    # a pergunta só tem uma saída, e o sim dela quer dizer "é scrim nova": nada do mapa foi gravado, nem a marca
    assert (kafe.waiting, kafe.fresh, kafe.only_fresh, kafe.filled) == (NEW_SCRIM, ONLY_FRESH, True, 0)
    assert script.get(26, "Team Name") == "" and not scrim_nova.ler(tmp_path / "live") and s.chained() == []
    s.confirm([1])
    assert (s.error, s.warnings, s.waiting, s.clashes, s.left) == ("", [], [], [], 0)
    assert script.log == ["ler", "gravar", "ler", "gravar"] and s.maps[1].plan.rows == (26, 37)
    assert (script.get(26, "Team Name"), script.get(37, "Map"), script.get(37, "Date")) == ("Shopify", "Kafe",
                                                                                            "2027-03-05")
    # a resposta vale como a caixinha da fila: a pasta do vídeo ganha a marca, e a Homepage vai em seguida
    assert scrim_nova.ler(tmp_path / "live") and [m.item.new_scrim for m in s.maps] == [True, True]
    assert [i.out.map for i in s.chained()] == ["Border", "Kafe"]
    lines = sent_file(tmp_path / "live")
    assert len(lines) == s.filled == sum(m.filled for m in s.maps)
    assert ["2027-03-06 21:30:00", "37", "Shopify 03/05 Kafe", "12", "Kason Died", "FALSE", "TRUE", "gravado"] in lines
    # enviar de novo, já sem a caixinha: o bloco está lá (time, dia e mapa), nada a preencher, nenhuma pergunta
    scrim_nova.gravar(tmp_path / "live", False)
    again = sending(script, map_out(), map_out("Kafe", team="SHOPIFY"), folder=tmp_path)
    again.send()
    assert (again.filled, again.clashes, again.waiting, again.error) == (0, [], [], "") and script.log[4:] == ["ler"]
    assert [m.exact for m in again.maps] == [True, True] and len(sent_file(tmp_path / "live")) == len(lines)


def test_blank_cells_are_written_and_a_new_map_of_a_marked_video_goes_to_the_next_free_block(tmp_path):
    """O que valia para todo vídeo até a 0.17.61 vale para o marcado como scrim nova: o mapa novo vai sem pergunta."""
    script = FakeScript(shopify(), half_done())
    said = []
    s = sending(script, map_out(), map_out("Kafe", team="SHOPIFY"), folder=tmp_path, say=said.append, new=True)
    s.send()
    assert (s.error, s.warnings, s.waiting, s.clashes, s.left) == ("", [], [], [], 0)
    assert [(m.kind, m.plan.rows) for m in s.maps] == [("existente", (14, 25)), ("novo", (26, 37))]
    assert script.log == ["ler", "gravar"]                    # o mesmo vídeo vai numa gravação só
    assert script.get(14, "Round URL") == link(1) and script.get(20, "OPK OR OPD") == "OPK"
    assert (script.get(26, "Team Name"), script.get(37, "Map"), script.get(37, "Date")) == ("Shopify", "Kafe",
                                                                                            "2027-03-05")
    assert said[0] == "Lendo a planilha..." and said[-1] == "Gravando na planilha: Five Fears 03/05 Border..."
    assert [i.out.map for i in s.chained()] == ["Border", "Kafe"]
    assert not (tmp_path / "live" / scrim_nova.ARQUIVO).exists()         # (a marca é da fila: o envio só a grava na resposta)
    lines = sent_file(tmp_path / "live")
    assert len(lines) == s.filled == sum(m.filled for m in s.maps)
    assert ["2027-03-06 21:30:00", "14", "Five Fears 03/05 Border", "1", "Atom Kills", "", "2", "gravado"] in lines
    assert ["2027-03-06 21:30:00", "37", "Shopify 03/05 Kafe", "12", "Kason Died", "FALSE", "TRUE", "gravado"] in lines
    # enviar de novo: nada a preencher, nenhuma gravação
    again = sending(script, map_out(), map_out("Kafe", team="SHOPIFY"), folder=tmp_path, new=True)
    again.send()
    assert (again.filled, again.clashes, again.error) == (0, [], "") and script.log[2:] == ["ler"]
    assert len(sent_file(tmp_path / "live")) == len(lines)


def test_each_video_is_a_write_and_has_its_own_file(tmp_path):
    script = FakeScript(shopify())
    s = sending(script, map_out("Kafe", date="2027-03-08", video="live 2", team="SHOPIFY"),
                map_out("Labs", date="2027-03-05", video="live 1", team="SHOPIFY"),
                map_out("Mapa 3", video="live 2"), folder=tmp_path, new=True)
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
    s = sending(script, *(map_out(n, team="SHOPIFY", video=n) for n in ("Kafe", "Labs")), folder=tmp_path, new=True)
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
    """Uma lista fechada ou uma célula protegida no primeiro vídeo de uma pasta: os outros vão do mesmo jeito. (A gravação
    desfeita sem dizer a célula vai duas vezes: podia ser só um tropeço do Google.)"""
    script = FakeScript(shopify())
    script.refuse = [refusal] * len(refusal[1:])
    s = sending(script, *(map_out(n, team="SHOPIFY", video=n) for n in ("Border", "Kafe", "Labs")), folder=tmp_path,
                new=True)
    s.send()
    assert (s.error, s.warnings) == ("", []) and script.log.count("gravar") == 2 + len(refusal[1:])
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
    script.refuse = [refusal] * len(refusal[1:])              # (desfeita sem dizer a célula: vai duas vezes)
    nobody = {"obj": None, "unsure": frozenset({"obj"})}
    grid = map_out(team="SHOPIFY", video="grade", changes={2: nobody, 3: {"kills": None, "died": None}})
    solo = map_out(team="SHOPIFY", video="tela única")        # (a mesma partida: completa o que a grade não soube)
    s = sending(script, grid, solo, folder=tmp_path, new=True)
    s.send()
    assert (s.error, s.left, [m.refused for m in s.maps]) == ("", 0, ["", ""])
    assert len(s.warnings) == 1 and s.warnings[0].startswith('a planilha não aceitou o "?" nas células em dúvida')
    assert script.get(14, "Atom Kills") == script.get(16, "Atom Kills") == 2 and script.get(16, "Kason Died") is True
    assert "?" not in [v for row in script.rows for v in row]
    assert not any(row[6] == "?" for m in ("grade", "tela única") for row in sent_file(tmp_path / m))
    # o "?" era a única coisa que faltava: a janela também diz
    script = FakeScript(shopify())
    for first in (True, False):
        script.refuse = [refusal] * len(refusal[1:])
        s = sending(script, grid, new=True)
        s.send()
        assert (s.error, s.left, s.filled > 0, s.maps[0].refused, len(s.warnings)) == ("", 0, first, "", 1)
    # recusado também sem o "?", o motivo era outro: o "?" continua valendo para os outros vídeos
    script = FakeScript(shopify())
    script.refuse = [("interno", "a planilha recusou a gravação e nada ficou gravado", True)] * 3
    s = sending(script, map_out(team="SHOPIFY", changes={2: nobody}),
                map_out("Kafe", team="SHOPIFY", video="live 2", changes={2: nobody}), new=True)
    s.send()
    assert [bool(m.refused) for m in s.maps] == [True, False] and not s.warnings and not s.error
    assert (script.get(14, "Map"), script.get(15, "Atom Objetive")) == ("Kafe", "?")
    # ela aceitando, o "?" fica, e a leitura certa do outro vídeo entra no lugar dele
    script = FakeScript(shopify())
    s = sending(script, grid, new=True)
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
    whole = sending(full, map_out("Kafe", team="SHOPIFY"), new=True)
    whole.send()
    for cut in range(whole.filled + 1):
        script = FakeScript(shopify(), spare=4)
        script.lost, script.by_column = [cut], by_column
        s = sending(script, map_out("Kafe", team="SHOPIFY"), new=True)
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
    s = sending(script, of_video(map_out("Kafe", team="TIME NOVO", video="nova"), "novanovanov"), map_out(),
                folder=tmp_path)
    s.send()
    assert s.waiting == [0] and "nunca apareceu" in s.maps[0].waiting and s.maps[0].filled == 0 and s.maps[1].filled
    assert script.get(26, "Team Name") == "" and s.left == 0
    # (0.17.62) o vídeo não está marcado: a pergunta do time novo só tem a saída do espaço novo, e o sim marca o vídeo
    assert (s.maps[0].fresh, s.maps[0].only_fresh) == (ONLY_FRESH, True) and not scrim_nova.ler(tmp_path / "nova")
    s.confirm([0])
    assert s.waiting == [] and s.maps[0].kind == "novo" and s.maps[0].plan.rows == (26, 37)
    assert script.get(26, "Team Name") == "TIME NOVO" and script.get(37, "W OR L") == WLS[-1]
    assert s.maps[0].notes[0].startswith("confirmado por você")
    assert {r[2] for r in sent_file(tmp_path / "nova")} == {"TIME NOVO 03/05 Kafe"}
    assert scrim_nova.ler(tmp_path / "nova") and not scrim_nova.ler(tmp_path / "live")
    assert [i.out.map for i in s.chained()] == ["Kafe"]       # só o vídeo marcado vai em seguida para a Homepage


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
    s = sending(script, *(map_out(n, team="SHOPIFY", video=n) for n in ("Kafe", "Labs")), folder=tmp_path, stop=stop,
                new=True)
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
    s = sending(script, map_out(team="ACME"), of_video(map_out("Kafe", team="ACME", video="live 2"), "live2live2x"),
                folder=tmp_path)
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
    # (0.17.67: quem o programa viu matar fica em branco até a resposta dele, e não com 0)
    assert kills_in(script, 16) == {**NOBODY, "Atom": "", "GMZ": ""} and dead(script, 16) == ["Spiritz"] and not s.error
    assert [(x.what, x.sheet, x.program) for _, x in s.clashes] == [
        ("Kills", "nenhuma", "Atom 2, GMZ 1"), ("Spiritz Died", "morreu", "não morreu"), ("Kason Died", "não morreu", "morreu")]


def test_no_zero_where_the_program_saw_a_kill():
    """(0.17.67) O round que ele preencheu em parte: o Atom estava em branco e recebia 0, com 2 kills lidas pelo programa."""
    script = border(GMZ_Kills=1)
    s = sending(script, map_out())
    s.send()
    assert kills_in(script, 16) == {**NOBODY, "GMZ": 1, "Atom": ""}
    [(_, x)] = [c for c in s.clashes if c[1].what == "Kills"]
    assert (x.sheet, x.program) == ("GMZ 1", "Atom 2, GMZ 1")
    s.replace(s.clashes)
    assert kills_in(script, 16) == {**NOBODY, "GMZ": 1, "Atom": 2} and not s.error
    # com 5 kills postas por ele o round está completo, e o branco é 0
    script = border(GMZ_Kills=3, Kason_Kills=2)
    sending(script, map_out()).send()
    assert kills_in(script, 16) == {**NOBODY, "GMZ": 3, "Kason": 2}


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
    s = E.Sending(Client(script), [E.Item(map_out(team="SHOPIFY"), None, True),
                                   E.Item(map_out("Kafe", team="SHOPIFY", video="live 2"), None, True)], pause=0)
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
    assert said.startswith("os personagens (Atom OP a Kas OP) não foram") and "Ligação com a planilha" in said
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
        s = sending(script, ours, other, new=True)
        s.send()
        assert (s.error, s.left, s.warnings, [m.refused for m in s.maps]) == ("", 0, [], ["", ""])
        assert script.get(15, "Bomb") == "?" and script.get(26, "Map") == "Kafe"
        if "aza" in taken:
            assert ops_in(script, 15) == ["mir", "aza", "", "", ""] and ops_in(script, 26) == list(FIVE.values())
            assert s.no_picks.startswith('o "?" dos personagens não foi, porque a planilha não aceitou (a lista')
        else:
            assert {v for line in range(14, 38) for v in ops_in(script, line)} == {""}
            assert s.no_picks.startswith("os personagens não foram, porque a planilha não aceitou (a lista")


FEW = [*WLS[:2], *[""] * 10]          # com tão poucos W/L lidos, o programa não sabe que os dois vídeos são a mesma partida


def without(*players):
    return {who: pick for who, pick in FIVE.items() if who not in players}


def kafe(his=None):
    return [row[:HEADER.index("Map")] + ["Kafe"] + row[HEADER.index("Map") + 1:] for row in half(his)]


def half(his=None):
    return block("Five Fears", "2027-03-05", "Border", 1, WLS, his)


def test_a_mark_of_one_video_never_stops_the_other():
    """Dois vídeos da mesma partida: um põe "?" no que não soube, e o outro, que sabe, tem uma célula numa linha mais em cima
    (o primeiro não tem o round 1). O "?" ainda não estava lá quando a sigla ia, e o envio inteiro parava com "a planilha está
    mudando", para sempre, junto com os vídeos seguintes. Com ``FEW`` um não aprende do outro: só a ordem das gravações
    resolve, como na Bomb e nas kills."""
    for blind, title, right in (({"picks": without("Atom")}, "Atom OP", "mir"), ({"bomb": ""}, "Bomb", "(Border) Armory"),
                                ({"kills": None, "died": None}, "Atom Kills", 2)):
        for results in (WLS, FEW):
            script = FakeScript(half())
            grid = map_out(video="grade", results=results, picks=FIVE, changes={1: {"in_video": False}, 3: blind})
            s = sending(script, grid, map_out(video="tela", picks=FIVE), map_out("Kafe", video="outro dia", picks=FIVE))
            s.send()
            s.confirm(s.waiting)
            assert (s.error, s.left) == ("", 0) and script.get(4, title) == right and script.get(14, "Map") == "Kafe"


def test_two_videos_that_wait_for_each_other():
    """Cada um soube o que o outro não soube, em mapas diferentes: vai primeiro a parte que não espera por ninguém. E a grade
    em duas partes com a tela única da partida inteira."""
    unread = {5: {"bomb": ""}}
    script = FakeScript(half(), kafe())
    s = sending(script, map_out(video="grade", changes=unread), map_out(video="tela"),
                map_out("Kafe", video="tela", changes=unread), map_out("Kafe", video="grade"))
    s.send()
    assert (s.error, s.left) == ("", 0) and script.get(6, "Bomb") == script.get(18, "Bomb") == "(Border) Armory"
    script = FakeScript(half(), kafe())
    s = sending(script, map_out(video="5F pt 1", picks=FIVE, changes={4: {"picks": without("Atom")}}),
                map_out("Kafe", video="5F pt 2", picks=FIVE, changes={6: {"picks": without("Kason")}}),
                map_out(video="tela", picks=FIVE), map_out("Kafe", video="tela", picks=FIVE))
    s.send()
    assert not s.error and ops_in(script, 5) == ops_in(script, 19) == list(FIVE.values())
    # (e ninguém manda ele conferir no vídeo o que o outro soube)
    assert not [n for m in s.maps for n in m.notes if "?" in n]


def list_in_the_picks(script, *taken):
    """As colunas dos personagens com uma lista fechada que só tem estes."""
    real = script._write

    def write(ask):
        bad = [[r, c, ""] for r, c, _, after in ask["celulas"] if " ".join(HEADER[c - 1].split()) in OPS and after not in taken]
        return {"ok": False, "erro": "valor", "mensagem": "a lista não tem isso", "diferentes": bad} if bad else real(ask)

    script._write = write
    return script


def test_a_list_without_the_mark_and_two_videos():
    """O "?" que a lista não aceitou nunca foi gravado: a sigla do outro vídeo entra na célula vazia. E a nota não diz que o
    pôs."""
    script = list_in_the_picks(FakeScript(half()), *FIVE.values())
    s = sending(script, map_out(video="grade", results=FEW, picks=FIVE, changes={3: {"picks": without("Atom", "GMZ")}}),
                map_out(video="tela", picks=FIVE, changes={3: {"picks": without("GMZ")}}))
    s.send()
    assert not s.error and ops_in(script, 4) == ["mir", "", "smo", "sol", "sent"]
    assert s.no_picks.startswith('o "?" dos personagens não foi')
    said = 'a planilha não aceitou o "?" em algum personagem do round 3: confira no vídeo'
    assert [[n for n in m.notes if "personagem" in n] for m in s.maps] == [[said], []]
    # sem a sigla, nada deles vai, e não há nota nenhuma sobre eles
    s = sending(list_in_the_picks(FakeScript(half())), map_out(picks=FIVE, changes={3: {"picks": without("GMZ")}}))
    s.send()
    assert s.no_picks.startswith("os personagens não foram") and not [n for n in s.maps[0].notes if "personagem" in n]


def test_the_note_of_a_refused_mark_does_not_say_it_was_put():
    """O "?" da Bomb que a planilha não aceitou, no vídeo em que ela o recusou e nos seguintes."""
    script = FakeScript(half())
    real = script._write

    def write(ask):
        bad = [[r, c, ""] for r, c, _, after in ask["celulas"] if after == "?"]
        return {"ok": False, "erro": "valor", "mensagem": "a lista não tem isso", "diferentes": bad} if bad else real(ask)

    script._write = write
    s = sending(script, map_out(changes={3: {"bomb": ""}}), map_out("Kafe", video="outro", changes={5: {"bomb": ""}}))
    s.send()
    s.confirm(s.waiting)
    assert not s.error and [[n for n in m.notes if "Bomb" in n] for m in s.maps] == [
        [f'a planilha não aceitou o "?" na Bomb do round {n}: confira no vídeo'] for n in (3, 5)]


def test_a_cut_replacement_of_the_picks_finishes_the_round():
    """O Google corta a troca no meio: o round não fica com os personagens de antes misturados com os novos (as kills já se
    completavam)."""
    his = dict(zip(OPS, ("ela", "jag", "doc", "ali", "sent")))
    for cut in (1, 2, 3):
        script = FakeScript(half({3: his}))
        s = sending(script, map_out(picks=FIVE))
        s.send()
        script.lost = [cut]
        s.replace(s.clashes)
        assert (ops_in(script, 4), s.replaced, s.changed, s.clashes, s.error) == (list(FIVE.values()), 1, [], [], "")


def test_the_question_of_the_picks_does_not_choose_the_video_of_the_others():
    """A grade (de uma versão que não lia personagem) leu o W/L do round que ele deixou de fora, e a tela única não. A pergunta
    dos personagens de um mapa de cima, que só a tela única tem, não faz a dela ir na frente e pôr "?" no W/L."""
    held = {5: {title: "Not in the VOD" for title in ("Side", "W OR L", "OPK OR OPD", "Nome")}}
    for version in (2, 3):
        script = FakeScript(half({2: {"Atom OP": "ela"}}), kafe(held))
        script.data["versao"] = version
        s = sending(script, map_out(video="grade"), map_out(video="tela", picks=FIVE), map_out("Kafe", video="grade"),
                    map_out("Kafe", video="tela", results=[*WLS[:4], "", *WLS[5:]], picks=FIVE,
                            changes={5: {"unsure": frozenset({"result"})}}))
        s.send()
        s.replace(s.clashes)
        assert not s.error and script.get(18, "W OR L") == WLS[4] and script.get(3, "Atom OP") == ("ela" if version == 2 else "mir")


def test_the_new_code_in_the_middle_takes_the_picks_left_behind():
    """Ele cola o código novo com a janela aberta e confirma o mapa que esperava: os personagens do que já tinha ido vão
    junto, e o que ele apagou nele não volta."""
    script = FakeScript(half())
    script.data["versao"] = 2
    s = sending(script, map_out(picks=FIVE), map_out("Kafe", team="TIME NOVO", video="outra", picks=FIVE))
    s.send()
    assert s.no_picks == oficial_rede.UPDATE_PICKS and "envie de novo" in s.no_picks and s.waiting == [1]
    script.data["versao"] = 3
    script.put(2, "Bomb", "")
    s.confirm(s.waiting)
    assert (s.error, s.no_picks, s.left) == ("", "", 0)
    assert all(ops_in(script, line) == list(FIVE.values()) for line in range(2, 26)) and script.get(2, "Bomb") == ""
    # e o que ele apagar depois de ir também não volta
    script.put(2, "Atom OP", "")
    s.retry()
    assert ops_in(script, 2)[:2] == ["", "aza"] and not s.error


def test_the_old_code_is_said_also_when_every_pick_is_in_doubt():
    nobody = {"picks": {}, "unsure": frozenset(f"pick:{who}" for who in PLAYERS)}
    for version in (2, 3):
        script = FakeScript(half())
        script.data["versao"] = version
        s = sending(script, map_out(changes=dict.fromkeys(range(1, 13), nobody)))
        s.send()
        assert s.no_picks == (oficial_rede.UPDATE_PICKS if version == 2 else "")
        assert ops_in(script, 2) == ([""] if version == 2 else ["?"]) * 5


def test_a_stumble_of_google_blames_nobody():
    """Uma falha passageira, já desfeita: o mesmo pedido vai de novo, e o "?" continua valendo em todos os vídeos."""
    script = FakeScript(half())
    script.refuse = [("interno", "a planilha recusou a gravação e nada ficou gravado (Service error)", True)]
    s = sending(script, map_out(picks=FIVE, changes={2: {"picks": without("Atom")}}),
                map_out("Kafe", video="outro", picks=FIVE, changes={2: {"bomb": ""}}))
    s.send()
    s.confirm(s.waiting)
    assert (s.error, s.warnings, s.no_picks, s.left) == ("", [], "", 0)
    assert script.get(3, "Atom OP") == script.get(15, "Bomb") == "?"


def protected(script, *titles):
    """Colunas protegidas: a mensagem do Google não diz a célula."""
    real = script._write

    def write(ask):
        if any(" ".join(HEADER[c - 1].split()) in titles for _, c, *_ in ask["celulas"]):
            return {"ok": False, "erro": "interno", "mensagem": "célula protegida", "desfeito": True, "diferentes": []}
        return real(ask)

    script._write = write
    return script


def test_protected_columns_of_the_picks_do_not_hold_the_rest():
    """Com o "?" ou sem ele no vídeo: vai tudo menos os personagens, e o "?" da Bomb continua valendo."""
    for blind in ({}, {2: {"picks": without("Atom"), "bomb": ""}}):
        script = protected(FakeScript(half()), *OPS)
        s = sending(script, map_out(picks=FIVE, changes=blind), map_out("Kafe", video="outro", picks=FIVE, changes={3: {"bomb": ""}}))
        s.send()
        s.confirm(s.waiting)
        assert (s.error, s.warnings, s.left, [m.refused for m in s.maps]) == ("", [], 0, ["", ""])
        assert s.no_picks.startswith("os personagens não foram, porque a planilha não aceitou (célula protegida")
        assert script.get(3, "Bomb") == ("?" if blind else "(Border) Armory") and script.get(16, "Bomb") == "?"
        assert {v for line in range(2, 26) for v in ops_in(script, line)} == {""}
    # a internet caiu no meio da tentativa: nada ficou provado, e o "Tentar de novo" leva os personagens
    script = protected(FakeScript(half()), *OPS)
    s = sending(script, map_out(picks=FIVE))
    script.before_write = [lambda: None, lambda: setattr(script, "busy", 9)]
    s.send()
    assert s.error and s.no_picks
    script.busy = 0
    del script._write                                         # (ele tirou a proteção)
    s.retry()
    assert not s.error and not s.no_picks and ops_in(script, 2) == list(FIVE.values())
    # a protegida é outra: o vídeo fica de fora, e os personagens continuam valendo para os seguintes
    script = protected(FakeScript(half({n: {"Bomb": "(Border) Armory"} for n in range(1, 13)}), kafe()), "Bomb")
    s = sending(script, map_out("Kafe", video="outro", picks=FIVE, changes={2: {"picks": without("Atom")}}),
                map_out(video="live", picks=FIVE))
    s.send()
    assert not s.error and [bool(m.refused) for m in s.maps] == [True, False] and not s.no_picks and not s.warnings
    assert ops_in(script, 2) == list(FIVE.values()) and ops_in(script, 14) == [""] * 5


def test_a_replacement_with_the_picks_protected_does_not_blame_the_sheet():
    """As marcadas dos personagens que a planilha não aceita não "mudaram": o aviso diz o que foi."""
    script = FakeScript(half({2: {"Atom OP": "ela", "Bomb": "(Border) Vents"}}))
    s = sending(script, map_out(picks=FIVE))
    s.send()
    protected(script, *OPS)
    s.replace(s.clashes)
    assert not s.error and not s.changed and s.no_picks and not s.clashes
    assert script.get(3, "Bomb") == "(Border) Armory" and script.get(3, "Atom OP") == "ela"
    # provado que eram eles: a troca de outra coluna, depois, não os tenta de novo
    script = protected(FakeScript(half({2: {"Bomb": "(Border) Vents"}})), *OPS)
    s = sending(script, map_out(picks=FIVE))
    s.send()
    said, writes = s.no_picks, script.log.count("gravar")
    s.replace(s.clashes)
    assert said and s.no_picks == said and script.log.count("gravar") == writes + 1
    assert script.get(3, "Bomb") == "(Border) Armory"


# ------------------------------------------------------------------ scrim nova (0.17.62)

def reserved():
    """O espaço que ele deixou reservado para o dia: o time e a data, sem o mapa."""
    return block("Five Fears", "2027-03-05", tier=1)


def test_the_mark_of_the_folder_goes_with_the_maps(tmp_path):
    """A caixinha "Scrim nova" da fila fica na pasta do vídeo: o envio com a fila aberta e o "Enviar uma pasta" leem dela."""
    root = tmp_path / "resultados"
    marked = video_result(root / "a" / "live 1")
    plain = video_result(root / "a" / "live 2", date="2027-03-09", video_id="zyxwvutsrqp")
    scrim_nova.gravar(marked.out_dir, True)
    assert [i.new_scrim for i in E.result_items(marked)] == [True, True]
    assert [i.new_scrim for i in E.result_items(plain)] == [False, False]
    assert [(i.folder.name, i.new_scrim) for i in E.folder_items(root)] == [("live 1", True)] * 2 + [("live 2", False)] * 2
    scrim_nova.gravar(marked.out_dir, False)
    assert not any(i.new_scrim for i in [*E.folder_items(root), *E.result_items(marked)])


def test_the_plan_is_told_the_marked_videos_and_the_answers(tmp_path):
    """O plano recebe os mapas de vídeo marcado (``marked``) e os que ele mandou para o espaço novo (``fresh``), pela
    posição entre os mapas do plano, em todas as leituras."""
    seen = []

    def plan(sheet, maps, yes=(), hold=None, around=(), **kw):
        seen.append(kw)
        return E.DADOS.plan(sheet, maps, yes, hold, around, **kw)

    script = FakeScript(shopify(), reserved(), spare=6)
    items = [E.Item(of_video(map_out("Kafe", team="SHOPIFY", video="outra"), "outraoutrao"), None, True),
             E.Item(map_out(), tmp_path / "live")]
    s = E.Sending(oficial_rede.Oficial(URL, KEY, post=script), items, tab=replace(E.DADOS, plan=plan), pause=0)
    s.send()
    assert seen and all(kw == {"marked": [0], "fresh": []} for kw in seen) and s.waiting == [1]
    seen.clear()
    s.confirm([], fresh=[1])
    assert seen and all(kw == {"marked": [0, 1], "fresh": [1]} for kw in seen) and not s.waiting
    # o botão de um mapa só: os outros do vídeo só ajudam a achar o lugar, e a marca deles vai junto
    seen.clear()
    one = E.Sending(oficial_rede.Oficial(URL, KEY, post=script), [replace(i, new_scrim=True) for i in items],
                    tab=replace(E.DADOS, plan=plan), only=1, pause=0)
    one.send()
    assert seen and all(kw == {"marked": [0, 1], "fresh": []} for kw in seen)


def test_a_block_that_matches_in_part_has_two_ways_out(tmp_path):
    """O espaço reservado do dia (time e data, sem o mapa) bate só em parte: nada é gravado, e a pergunta tem as duas saídas.
    "É este bloco": completa o que falta nele, e o vídeo não vira scrim nova."""
    script = FakeScript(shopify(), reserved(), spare=6)
    s = sending(script, map_out(), folder=tmp_path)
    s.send()
    m = s.maps[0]
    assert (s.error, s.waiting, script.log) == ("", [0], ["ler"]) and (m.kind, m.plan.rows) == ("reservado", (14, 25))
    assert "tem o time e o dia, mas não o mapa" in m.waiting and (m.fresh, m.only_fresh, m.filled) == (FRESH, False, 0)
    s.confirm([0])
    assert (s.error, s.waiting, s.left) == ("", [], 0) and script.get(14, "Map") == script.get(25, "Map") == "Border"
    assert script.get(26, "Team Name") == "" and not scrim_nova.ler(tmp_path / "live") and s.chained() == []
    assert not s.maps[0].item.new_scrim and s.maps[0].notes[0].startswith("confirmado por você")


def test_the_second_way_out_is_a_new_scrim(tmp_path):
    """"Não é: é scrim nova, usar espaço novo": o bloco que o programa achou fica como estava, o mapa vai para o espaço novo
    depois de tudo, e a pasta do vídeo ganha a marca (a Homepage vai em seguida). Enviar de novo não grava nada."""
    script = FakeScript(shopify(), reserved(), spare=6)
    before = [list(row) for row in script.rows[12:24]]
    s = sending(script, map_out(), map_out("Kafe"), folder=tmp_path)
    s.send()
    # (o reservado é um só: o segundo mapa do vídeo não tem lugar, e a pergunta dele é a da scrim nova)
    assert s.waiting == [0, 1] and [m.fresh for m in s.maps] == [FRESH, ONLY_FRESH] and script.log == ["ler"]
    s.confirm([], fresh=[0])                                  # (o outro mapa do vídeo continua esperando)
    assert (s.error, s.waiting, s.left) == ("", [1], 0) and s.maps[0].plan.rows == (26, 37) and s.maps[0].kind == "novo"
    # ... e agora é ele que pode ser o do reservado: marcado ou não, o que bate em parte é sempre perguntado
    assert (s.maps[1].kind, s.maps[1].plan.rows, s.maps[1].fresh) == ("reservado", (14, 25), FRESH)
    assert (script.get(26, "Team Name"), script.get(26, "Map"), script.get(37, "Date")) == ("Five Fears", "Border",
                                                                                            "2027-03-05")
    assert script.rows[12:24] == before and script.log == ["ler", "ler", "gravar"]
    assert scrim_nova.ler(tmp_path / "live") and [m.item.new_scrim for m in s.maps] == [True, True]
    assert s.chained() == []                                  # um mapa do vídeo ainda espera a resposta dele
    s.confirm([1])                                            # "é este bloco" para o outro: o reservado é dele
    assert (s.error, s.waiting, s.left) == ("", [], 0) and script.get(14, "Map") == "Kafe"
    assert [i.out.map for i in s.chained()] == ["Border", "Kafe"]
    writes = script.log.count("gravar")
    for again in (sending(script, map_out(), map_out("Kafe"), folder=tmp_path, new=True),
                  sending(script, map_out(), map_out("Kafe"), folder=tmp_path)):
        again.send()
        assert (again.error, again.waiting, again.filled, script.log.count("gravar")) == ("", [], 0, writes)
        assert [m.plan.rows for m in again.maps] == [(26, 37), (14, 25)] and [m.exact for m in again.maps] == [True, True]


def typed_ahead():
    """As strats que ele adiantou para o dia: o time e a data, sem o mapa, com o lado e a strat de cada round."""
    return block("Five Fears", "2027-03-05", tier=1, rounds={
        n: {"Side": "Ataque" if n <= 6 else "Defesa", "Strat": f"strat {n}"} for n in range(1, 13)})


def later(out, rounds=20):
    """Outro mapa do mesmo vídeo: os rounds dele começam mais adiante."""
    return replace(out, rounds=tuple(replace(r, url=link(r.round + rounds)) for r in out.rounds))


@pytest.mark.parametrize("new", [True, False])
@pytest.mark.parametrize("stale", [False, True])
def test_a_yes_never_writes_in_a_block_the_window_did_not_offer(tmp_path, monkeypatch, new, stale):
    """Achado do revisor. Dois mapas do vídeo e um bloco só que bate em parte com os dois (as strats que ele adiantou, sem o
    mapa): a janela oferece o bloco ao primeiro e o espaço novo ao segundo. Com o vídeo marcado, o "não é" no primeiro e o sim
    no segundo no mesmo envio gravavam o segundo DENTRO do bloco dele, que a janela não tinha oferecido a esse mapa.

    ``stale``: mesmo que a pergunta do segundo voltasse a ser a do bloco (como era), o sim não vale para um bloco da planilha
    que não é o lugar que a janela mostrava: o mapa volta a esperar, com a pergunta do bloco e as duas saídas."""
    if stale:
        monkeypatch.setattr(O._Planner, "_still", lambda self, why, alone, p: why)
    script = FakeScript(shopify(), typed_ahead(), spare=6)
    before = [list(row) for row in script.rows[12:24]]
    s = sending(script, map_out(), later(map_out("Kafe", results="LLLLLWWWWWWL")), folder=tmp_path, new=new)
    s.send()
    border, kafe = s.maps
    assert (s.error, s.waiting, script.log) == ("", [0, 1], ["ler"])
    assert (border.kind, border.plan.rows, border.fresh) == ("existente", (14, 25), FRESH)
    assert (kafe.kind, kafe.plan.rows) == ("novo", (26, 37))
    if not stale:
        assert kafe.only_fresh and kafe.waiting.startswith("as linhas 14 a 25 também podem ser deste mapa, e a pergunta delas "
                                                           "está no Border")
    s.confirm([1], fresh=[0])                    # "não é" no Border e o sim (o do espaço novo) no Kafe, de uma vez
    assert s.error == "" and script.rows[12:24] == before         # o bloco dele fica como estava
    assert (border.kind, border.plan.rows, border.left) == ("novo", (26, 37), [])
    assert (script.get(26, "Map"), script.get(37, "Team Name")) == ("Border", "Five Fears")
    if stale and new:                            # (a pergunta era a do bloco: o sim dela não cria o bloco novo nem usa o dele)
        assert s.waiting == [1] and (kafe.kind, kafe.plan.rows, kafe.fresh, kafe.filled) == ("existente", (14, 25), FRESH, 0)
        assert script.get(38, "Team Name") == ""
    else:
        assert s.waiting == [] and (kafe.kind, kafe.plan.rows, kafe.left) == ("novo", (38, 49), [])
        assert (script.get(38, "Map"), script.get(49, "Date")) == ("Kafe", "2027-03-05")
        assert [i.out.map for i in s.chained()] == ["Border", "Kafe"] and scrim_nova.ler(tmp_path / "live")


def test_a_yes_to_the_new_space_of_the_second_map_leaves_the_first_waiting(tmp_path):
    """O sim só no segundo mapa (a única saída dele é o espaço novo): ele vai para o bloco novo, o primeiro continua com a
    pergunta do bloco, nada é escrito no bloco e a Homepage espera o vídeo inteiro."""
    script = FakeScript(shopify(), typed_ahead(), spare=6)
    before = [list(row) for row in script.rows[12:24]]
    s = sending(script, map_out(), later(map_out("Kafe", results="LLLLLWWWWWWL")), folder=tmp_path, new=True)
    s.send()
    s.confirm([1])
    assert (s.error, s.waiting) == ("", [0]) and script.rows[12:24] == before
    assert (s.maps[1].kind, s.maps[1].plan.rows, script.get(26, "Map")) == ("novo", (26, 37), "Kafe")
    assert (s.maps[0].plan.rows, s.maps[0].fresh) == ((14, 25), FRESH) and s.chained() == []
    s.confirm([0])                               # "é este bloco" no primeiro: só o vazio é preenchido, a strat dele fica
    assert (s.error, s.waiting) == ("", []) and script.get(14, "Map") == "Border"
    assert [script.get(r, "Strat") for r in (14, 25)] == ["strat 1", "strat 12"]
    assert [i.out.map for i in s.chained()] == ["Border", "Kafe"]


def test_the_answer_without_a_folder_or_with_a_folder_that_is_gone(tmp_path):
    """A resposta "é scrim nova" vale para o envio mesmo sem ter onde guardar a marca; se a pasta não aceita, ele é avisado."""
    script = FakeScript(shopify(), spare=6)
    s = sending(script, map_out("Kafe", team="SHOPIFY"))
    s.send()
    s.confirm([0])
    assert (s.error, s.warnings, s.waiting) == ("", [], []) and s.maps[0].item.new_scrim and len(s.chained()) == 1
    script = FakeScript(shopify(), spare=6)
    s = sending(script, map_out("Kafe", team="SHOPIFY"), folder=tmp_path)
    s.send()
    (tmp_path / "live").rmdir()
    (tmp_path / "live").write_text("não é mais uma pasta", encoding="utf-8")
    s.confirm([0])
    assert s.error == "" and script.get(14, "Map") == "Kafe" and s.maps[0].item.new_scrim
    assert any(w.startswith("não consegui gravar a marca de scrim nova na pasta live") for w in s.warnings)


def test_only_the_marked_videos_that_are_done_go_on_to_the_homepage(tmp_path):
    """Depois da "Dados das Taticas", vão para a Homepage os mapas dos vídeos marcados em que ela ficou pronta: erro no envio,
    mapa do vídeo esperando resposta ou vídeo recusado seguram o vídeo; o desmarcado fica como era (só pelo botão)."""
    def videos(script, **kw):
        new = [of_video(map_out(n, team="SHOPIFY", video="nova"), "novanovanov") for n in ("Kafe", "Labs")]
        s = E.Sending(oficial_rede.Oficial(URL, KEY, post=script),
                      [*(E.Item(m, tmp_path / "nova", True) for m in new), E.Item(map_out(), tmp_path / "live")],
                      pause=0, now=lambda: dt.datetime(2027, 3, 6, 21, 30), **kw)
        for name in ("nova", "live"):
            (tmp_path / name).mkdir(exist_ok=True)
        return s

    script = FakeScript(shopify(), half_done(), spare=6)
    s = videos(script)
    s.send()
    assert (s.error, s.waiting) == ("", []) and [(i.out.map, i.new_scrim) for i in s.chained()] == [("Kafe", True),
                                                                                                    ("Labs", True)]
    assert E.Sending(oficial_rede.Oficial(URL, KEY, post=script), s.chained(), tab=E.HOMEPAGE, pause=0).chained() == []
    # erro na Dados: nada vai para a Homepage
    script = FakeScript(shopify(), half_done(), spare=6)
    script.refuse = [("ocupado", "outra gravação")] * 9
    s = videos(script)
    s.send()
    assert s.error and s.chained() == []
    script = FakeScript(shopify(), half_done(), spare=6)
    script.offline = True
    s = videos(script)
    s.send()
    assert s.code == "rede" and s.chained() == []
    # a planilha recusou um dos vídeos marcados: só o outro vai; arrumado, vão os dois
    script = FakeScript(shopify(), spare=6)
    script.refuse = [("valor", 'a lista da célula H14 não tem "Kafe"')]
    s = sending(script, *(of_video(map_out(n, team="SHOPIFY", video=n), n.ljust(11, "x")) for n in ("Kafe", "Labs")),
                folder=tmp_path, new=True)
    s.send()
    assert s.error == "" and [bool(m.refused) for m in s.maps] == [True, False]
    assert [i.out.map for i in s.chained()] == ["Labs"]
    s.send()
    assert s.error == "" and not s.maps[0].refused and [i.out.map for i in s.chained()] == ["Kafe", "Labs"]
    # um mapa do vídeo marcado espera a resposta dele (o time nunca apareceu): o vídeo inteiro espera
    script = FakeScript(shopify(), half_done(), spare=6)
    odd = of_video(map_out("Labs", team="ACME", video="nova"), "novanovanov")
    s = E.Sending(oficial_rede.Oficial(URL, KEY, post=script),
                  [E.Item(of_video(map_out("Kafe", team="SHOPIFY", video="nova"), "novanovanov"), tmp_path / "nova", True),
                   E.Item(odd, tmp_path / "nova", True)], pause=0)
    s.send()
    assert (s.error, s.waiting) == ("", [1]) and s.maps[0].filled and s.chained() == []
    assert "nunca apareceu" in s.maps[1].waiting and (s.maps[1].fresh, s.maps[1].only_fresh) == ("", False)
    s.confirm([1])
    assert (s.error, s.waiting) == ("", []) and [i.out.map for i in s.chained()] == ["Kafe", "Labs"]
    # o mapa que não vai para a planilha (o nome não foi lido) não segura os outros do vídeo, nem vai junto
    script = FakeScript(shopify(), spare=6)
    s = sending(script, map_out("Kafe", team="SHOPIFY"), map_out("Mapa 3"), new=True)
    s.send()
    assert s.maps[1].outside and [i.out.map for i in s.chained()] == ["Kafe"]
