"""Desfazer (0.17.67) quando há mais de um envio, a mesma partida duas vezes no dia, ou o Google que falha no meio. O script é o de
verdade, no Node, contra a planilha de mentira; tudo aqui é inventado."""

from __future__ import annotations

from dataclasses import replace

import pytest
from test_homepage import OTHER
from test_homepage import later as home_later
from test_oficial import WLS, block, link
from test_oficial_desfazer import CLOCK_TAB, DADOS_TAB, LAIR, NOW, OLD, cell_of, edit, look, ours, send, tab, undo, world
from test_oficial_rede import KEY, URL, needs_node

from r6rounds import oficial_desfazer as U
from r6rounds import oficial_envio as E
from r6rounds.oficial import FRESH
from r6rounds.oficial_rede import Oficial

pytestmark = needs_node

LATER_WLS = "LLWLLWWLLWLL"


def second_game():
    """O mesmo mapa contra o mesmo time, mais tarde no mesmo vídeo: outros W/L, outros bans, outros links."""
    out = home_later(ours(bans=OTHER, results=LATER_WLS), 5400)
    return replace(out, rounds=tuple(replace(r, moments=tuple(
        x._replace(link=x.link and link(0, "abcdefghijk", int(x.link.split("t=")[1][:-1]) + 5400)) for x in r.moments)) for r in out.rounds))


class Broken:
    """O script com um defeito nas gravações: ``lost`` = a resposta da n-ésima se perde (ela foi feita); ``never`` = nenhuma chega;
    ``fault`` = a chamada ao Google em que ele falha na primeira, ``down`` vezes seguidas."""

    def __init__(self, script, action, lost=0, never=False, fault=0, down=1):
        self.down = down
        self.script, self.action, self.lost, self.never, self.fault, self.count, self.calls = script, action, lost, never, fault, 0, 0

    def __call__(self, url, body, timeout):
        if f'"acao":"{self.action}"' not in body.decode():
            return self.script(url, body, timeout)
        if self.never:
            raise TimeoutError("demorou")
        self.count += 1
        self.script.faults = {"queda": {"chamada": self.fault, "seguidas": self.down}} if self.fault and self.count == 1 else {}
        out = self.script(url, body, timeout)
        if self.count == 1:
            self.calls = sum(self.script.calls.values())
        self.script.faults = {}
        if self.count == self.lost:
            raise TimeoutError("demorou")
        return out


def record(script, out, folder, new=True) -> tuple[E.Sending, U.Diary]:
    """Só a "Dados das Taticas" e os horários, sem conferir se deu certo."""
    diary = U.Diary("folha", "t", NOW)
    (folder / out.video).mkdir(parents=True, exist_ok=True)
    s = E.Sending(Oficial(URL, KEY, post=script), [E.Item(out, folder / out.video, new)], pause=0, now=NOW, diary=diary)
    s.send()
    return s, diary


def clock_rows(script, game):
    """As linhas da "Kill Timings" da 1ª partida (0) ou da 2ª (1), pelo segundo do link."""
    return [[x[1] for x in r] for r in tab(script, CLOCK_TAB) if (int(r[12][1].split("t=")[1][:-1]) > 5000) == bool(game)]


@pytest.mark.parametrize("action, part", [("gravar", 0.62), ("gravar", 0.69), ("gravar", 0.76), ("gravar_relogio", 0.12)])
def test_google_goes_down_in_the_middle_and_does_not_come_back(tmp_path, action, part):
    """Nem o que já entrou ele tira: o desfazer tira tudo depois, mesmo a data que ficou sem o formato e a aba que ficou em branco."""
    script = world()
    before = look(script)
    fine = Broken(script, action)
    record(fine, ours(), tmp_path / "x")
    script = world()
    s, diary = record(Broken(script, action, fault=round(fine.calls * part), down=9999), ours(), tmp_path / "y")
    assert any("não sei se" in x for x in [*s.warnings, s.no_clock, s.error])
    u = undo(script, diary, tmp_path / "y")
    assert u.error == "" and look(script)[:3] == before[:3] and not any(x[1] for r in look(script)[3][1:] for x in r)
    assert [k.text for k in u.kept] == (["essa aba ficou em branco na planilha: apague você, se não for usar"]
                                        if action == "gravar_relogio" else [])


@pytest.mark.parametrize("back", [0, 1, 2])
def test_google_fails_after_writing(tmp_path, back):
    """O Google cai numa das últimas conferências, com tudo já escrito: o envio não pode dizer "recusado" e sumir do Desfazer."""
    script = world()
    before = look(script)
    fine = Broken(script, "gravar")
    record(fine, ours(), tmp_path / "x")
    script = world()
    (tmp_path / "y").mkdir()
    s, diary = record(Broken(script, "gravar", fault=fine.calls - back), ours(), tmp_path / "y")
    if look(script) != before:
        assert undo(script, diary, tmp_path / "y").error == ""
    assert look(script)[1] == before[1], s.error


@pytest.mark.parametrize("lost", [0, 1])
def test_the_other_match_of_the_day_is_left_alone(tmp_path, lost):
    """O envio completou o W/L de um round da 1ª partida; desfeito, as linhas da 2ª partida do mesmo mapa e dia não mudam."""
    script, first = world(), ours()
    half = replace(first, rounds=tuple(replace(r, result="") if r.round == 2 else r for r in first.rounds))
    for name in "ab":
        (tmp_path / name).mkdir()
    send(script, half, folder=tmp_path / "a")
    record(script, second_game(), tmp_path / "a")[0].confirm((), [0])
    was = clock_rows(script, 0), clock_rows(script, 1)
    diary = send(script, first, folder=tmp_path / "b")
    assert len(was[1]) == 60 and clock_rows(script, 0) != was[0]
    u = undo(Broken(script, "gravar_relogio", lost=lost), diary, tmp_path / "b")
    assert (u.error, u.kept) == ("", []) and clock_rows(script, 1) == was[1]
    assert [r[5] for r in clock_rows(script, 0)] == [r[5] for r in was[0]]


def test_what_he_typed_after_a_send_that_never_arrived_stays(tmp_path):
    """O programa não soube se gravou (e não gravou). A célula que ele digitou depois, com o mesmo valor, é dele."""
    script = world(LAIR, blocks=[OLD, block("Five Fears", "2027-03-05", "Border", 2, WLS)])
    s, diary = record(Broken(script, "gravar", never=True), ours(), tmp_path)
    assert s.error
    row = next(i for i, r in enumerate(tab(script, DADOS_TAB), 1) if r[7][1] == "Border")
    edit(script, DADOS_TAB, row, 9, "(Border) Armory")
    before = look(script)
    u = undo(script, diary, tmp_path)
    assert cell_of(script, DADOS_TAB, row, 9)["v"] == "(Border) Armory" and look(script) == before
    assert not u.error and any(k.text for k in u.kept)


def test_the_newer_send_of_the_same_match_comes_out_first(tmp_path):
    """O 2º envio completou o 1º. Desfazer o 1º antes poria de volta o que o 2º pôs: ele espera, e a janela diz qual desfazer."""
    script, full = world(), ours()
    before = look(script)
    poor = replace(full, bans=("grim",) + ("",) * 11, rounds=tuple(
        replace(r, bomb="", kills=None, died=None, moments=r.moments[:2]) if r.round % 2 else r for r in full.rounds))
    first, second = send(script, poor, folder=tmp_path), send(script, full, folder=tmp_path)
    both = look(script)
    u = undo(script, first, tmp_path)
    assert "desfaça primeiro" in u.error.lower() and look(script) == both
    for diary in (second, first):
        u = undo(script, diary, tmp_path)
        assert (u.error, u.kept) == ("", [])
    assert look(script)[1:3] == before[1:3] and not U.all_sends(tmp_path, "folha")


@pytest.mark.parametrize("new", [True, False])
def test_the_second_match_of_the_day_has_a_way_out(tmp_path, new):
    """O mesmo mapa duas vezes no dia, em envios separados: a pergunta "pode ser outra partida" tem a saída do espaço novo, e a 1ª
    partida fica como estava. Enviado de novo, o programa acha as duas sem perguntar."""
    script = world()
    send(script, ours(), folder=tmp_path)
    was = clock_rows(script, 0), [r for r in tab(script, DADOS_TAB) if r[7][1] == "Border"]
    s, _ = record(script, second_game(), tmp_path / "b", new)
    assert s.waiting == [0] and "outra partida" in s.maps[0].waiting and s.maps[0].fresh == FRESH
    s.confirm((), [0])
    assert (s.error, s.waiting, s.clashes) == ("", [], [])
    rows = [r for r in tab(script, DADOS_TAB) if r[7][1] == "Border"]
    assert len(rows) == 24 and rows[:12] == was[1]
    assert clock_rows(script, 0) == was[0] and len(clock_rows(script, 1)) == 60
    full = look(script)
    for out in (ours(), second_game()):
        s, _ = record(script, out, tmp_path / "c")
        assert (s.waiting, s.clashes, s.error) == ([], [], "") and look(script) == full


@pytest.mark.parametrize("which", [0, 1])
def test_one_of_the_two_matches_of_the_day_comes_out(tmp_path, which):
    """Cada partida num envio: desfeita uma, em qualquer ordem, a outra fica inteira e nada é avisado."""
    script = world()
    diaries = [send(script, ours(), folder=tmp_path)]
    s, diary = record(script, second_game(), tmp_path / "b")
    s.confirm((), [0])
    was = clock_rows(script, 1 - which)
    u = undo(Broken(script, "gravar_relogio", lost=which), [*diaries, diary][which], [tmp_path, tmp_path / "b"][which])
    assert (u.error, u.kept) == ("", []) and clock_rows(script, 1 - which) == was and not clock_rows(script, which)
    assert len([r for r in tab(script, DADOS_TAB) if r[7][1] == "Border"]) == 12


def test_the_newer_send_that_stopped_in_the_middle_still_comes_first(tmp_path):
    """O Google caiu no meio de desfazer o mais novo: o mais velho espera, e no fim não sobra nada dos dois."""
    script, full = world(), ours()
    before = look(script)
    poor = replace(full, bans=("grim",) + ("",) * 11, rounds=tuple(
        replace(r, bomb="", kills=None, died=None, moments=r.moments[:2]) if r.round % 2 else r for r in full.rounds))
    first, second = send(script, poor, folder=tmp_path), send(script, full, folder=tmp_path)
    assert undo(Broken(script, "gravar", never=True), second, tmp_path).left
    half = look(script)
    assert undo(script, first, tmp_path).error and look(script) == half
    for diary in (second, first):
        assert not undo(script, diary, tmp_path).error
    now = look(script)
    assert not U.all_sends(tmp_path, "folha") and all(now[t] == before[t] for t in (1, 2))


def test_one_equal_cell_does_not_prove_the_line_is_of_the_send(tmp_path):
    """O 2º envio completou uma célula da 1ª partida, e ele limpou o bloco dela à mão: a outra partida do dia fica inteira."""
    script, full = world(), ours()
    same = next(i + 1 for i, (a, b) in enumerate(zip(WLS, LATER_WLS)) if a == b)
    for name in "ab":
        (tmp_path / name).mkdir()
    send(script, replace(full, rounds=tuple(replace(r, result="") if r.round == same else r for r in full.rounds)), folder=tmp_path / "a")
    record(script, second_game(), tmp_path / "a")[0].confirm((), [0])
    diary = send(script, full, folder=tmp_path / "b")
    lines = [r for r in next(t for t in script.sheet["abas"] if t["nome"] == DADOS_TAB)["linhas"] if r[7]["v"] == "Border"]
    assert len(lines) == 24
    for line in lines[:12]:
        for j, cell in enumerate(line):
            if j != 3:                                       # (o número do round fica)
                cell.pop("link", None)
                cell.pop("f", None)
                cell["v"] = ""
    before = [r for r in tab(script, DADOS_TAB) if r[7][1] == "Border"]
    undo(script, diary, tmp_path / "b")
    assert [r for r in tab(script, DADOS_TAB) if r[7][1] == "Border"] == before


def lacking(out, rounds=(2, 3)):
    """A mesma partida, sem o W/L de alguns rounds: o envio seguinte só completa esses."""
    return replace(out, rounds=tuple(replace(r, result="") if r.round in rounds else r for r in out.rounds))


def test_a_few_cells_and_the_links_swapped_in_the_same_send_come_back(tmp_path):
    """O 2º envio, do outro vídeo da partida, completou 2 rounds e trocou os links: a linha ainda é a dele."""
    def moved(x):
        return x.replace("abcdefghijk", "zyxwvutsrqp") if isinstance(x, str) else x

    script, full = world(), ours()
    send(script, lacking(full), folder=tmp_path)
    before = look(script)
    other = replace(full, video="live outra", rounds=tuple(replace(
        r, url=moved(r.url), moments=tuple(x._replace(link=moved(x.link)) for x in r.moments)) for r in full.rounds))
    diary = send(script, other, folder=tmp_path, replace_all=True)
    assert look(script) != before
    undo(script, diary, tmp_path)
    now = look(script)
    assert all(now[t] == before[t] for t in (1, 2))


def test_the_older_send_is_free_when_the_newer_one_is_all_protected(tmp_path):
    """Tudo o que o mais novo pôs está protegido: tentado até o fim, ele não prende o mais velho para sempre."""
    def only_rounds(out):
        diary = U.Diary("folha", "t", NOW)
        (tmp_path / out.video).mkdir(exist_ok=True)
        s = E.Sending(Oficial(URL, KEY, post=script), [E.Item(out, tmp_path / out.video, True)], pause=0, now=NOW, diary=diary)
        s.send()
        assert not s.error
        return diary

    script = world()
    full = ours()
    full = replace(full, rounds=tuple(replace(r, moments=()) for r in full.rounds))
    first = only_rounds(lacking(full))
    before = look(script)
    second = only_rounds(full)
    now = look(script)
    for t in (1, 2):
        for i, row in enumerate(now[t]):
            for j, cell in enumerate(row):
                if i < len(before[t]) and before[t][i][j] != cell:
                    cell_of(script, DADOS_TAB, i + 1, j + 1)["protegida"] = True
    undo(script, second, tmp_path)
    assert not undo(script, first, tmp_path).error
