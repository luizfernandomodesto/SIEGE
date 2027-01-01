"""O relógio das kills das lives já rodadas (``relogio_lives``): a planilha do conjunto, feita da caixa-preta de cada live.

As duas lives de ``tests/data`` são trechos de verdade, com as leituras, a planilha e a caixa-preta (só o ``feed.mkv``) que o
programa gravou: DZ 12/10 Kafe rounds 7 e 8 (grade) e CAG 12/4 Villa round 1 (uma tela só). Os horários conferidos são os da
tela, vistos no vídeo (na de uma tela só, no quadro em que a linha entra no feed)."""

from __future__ import annotations

import gzip
import hashlib
import json
import re
import shutil
import zipfile
from pathlib import Path

import pytest

from r6rounds import cli, nomefeed, oficial, oficial_envio, oponente, readings, relogio, relogio_lives, report, video
from r6rounds.answers import read_tables

DATA = Path(__file__).parent / "data"
GRID, ONE = "DZ 12 10 Kafe", "CAG 12 4 Villa"
FILES = {GRID: "relogio_live_grade.zip", ONE: "relogio_live_unica.zip"}
# (jogador, evento, o que a tela marcava)
SEEN = {GRID: [("Hotancold", "Kill", "2:11"), ("Atom", "Kill", "2:01"), ("Spiritz", "Kill", "1:35"), ("Hotancold", "Kill", "1:06"),
               ("Atom", "Kill", "1:05")],
        ONE: [("Kason", "Kill", "1:18"), ("Kason", "Morreu", "1:16"), ("Hotancold", "Kill", "1:15"), ("Hotancold", "Morreu", "1:01"),
              ("GMZ", "Kill", "0:28"), ("GMZ", "Kill", "0:27"), ("Spiritz", "Kill", "0:25")]}


def put(root: Path, live: str, *path: str) -> Path:
    """A live na pasta ``path`` do conjunto; numa subpasta (<conjunto>_parte_N), com a caixa-preta fora dela, como o programa grava."""
    folder = root.joinpath(*path, live)
    folder.mkdir(parents=True)
    with zipfile.ZipFile(DATA / FILES[live]) as z:
        z.extractall(folder)
    if path:
        (root / "caixa_preta").mkdir(exist_ok=True)
        shutil.move(folder / "caixa_preta.zip", root / "caixa_preta" / f"{live}.zip")
    return folder


def rewrite(folder: Path, change) -> None:
    data = readings.load(folder / readings.FILE)
    change(data["kills"])
    with gzip.open(folder / readings.FILE, "wt", encoding="utf-8") as fh:
        json.dump(data, fh)


def table(path: Path) -> list[list[str]]:
    first, *rest = read_tables(path)
    assert not rest and first[0] == [name for name, _ in report.CLOCK_COLUMNS]
    return [(row + [""] * 11)[:11] for row in first[1:]]


def clocks(path: Path, opponent: str, no: int) -> list[tuple[str, str, str]]:
    return [(r[6], r[7], r[9]) for r in table(path) if r[1] == opponent and r[3] == str(no)]


def seconds(clock: str) -> int:
    return int(clock[:-3]) * 60 + int(clock[-2:])


def near(got, seen) -> None:
    """Os mesmos eventos, na mesma ordem, cada um a até 1 s do que a tela marcava."""
    assert [x[:2] for x in got] == [x[:2] for x in seen]
    assert all(abs(seconds(a[2]) - seconds(b[2])) <= 1 for a, b in zip(got, seen)), (got, seen)


def prints(folder: Path) -> dict[str, str]:
    return {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.rglob("*") if p.is_file()}


@pytest.fixture
def no_box_read(monkeypatch):
    def boom(*_):
        raise AssertionError("a caixa-preta foi lida")
    monkeypatch.setattr(relogio, "from_box", boom)


# ------------------------------------------------------------------------------------------------ as lives de verdade

def test_a_set_already_run_gets_the_clocks_from_the_black_boxes(tmp_path):
    """Um conjunto com subpastas: as caixas-pretas ficam em <conjunto>/caixa_preta. Nada do que já existia muda."""
    root = tmp_path / "dezembro"
    put(root, GRID, "dezembro_parte_1")
    put(root, ONE, "dezembro_parte_2")
    before, said = prints(root), []
    result = relogio_lives.make(root, lambda text, done: said.append((text, done)))
    assert result.saved and result.path == root / "relogio_das_kills.xlsx" and result.named(relogio_lives.BOX) == [ONE, GRID]
    near(clocks(result.path, "DARKZERO", 8), SEEN[GRID])
    near(clocks(result.path, "CYCLOPS", 1), SEEN[ONE])
    # as mortes do round 7 são de antes do trecho: o campo existe, sem a hora
    assert clocks(result.path, "DARKZERO", 7) == [(who, "Morreu", "?") for who in ("Atom", "GMZ", "Hotancold", "Spiritz", "Kason")]
    assert [(live.events, live.timed) for live in result.lives] == [(7, 7), (10, 5)]
    assert result.text().splitlines()[0] == '2 lives: 12 de 17 kills e mortes com a hora do round (71%); as outras saem com "?".'
    after = prints(root)
    assert {k: after[k] for k in before} == before
    # (o personagens.json: ``test_personagens_lives``; a de uma tela só já tem os personagens nas leituras)
    assert sorted(k for k in after if k not in before) == [f"dezembro_parte_1/{GRID}/personagens.json", f"dezembro_parte_1/{GRID}/relogio.json",
                                                          f"dezembro_parte_2/{ONE}/nomes.json", f"dezembro_parte_2/{ONE}/relogio.json",
                                                          "relogio_das_kills.xlsx"]
    done = [d for _, d in said]
    assert done == sorted(done) and done[-1] == 1.0 and len(done) > 20
    assert any(re.fullmatch(rf"Live 2 de 2, {GRID}: lendo o relógio na caixa-preta, \d+%", text) for text, _ in said)
    # e a planilha geral do conjunto não pega a nova como se fosse a de um vídeo
    assert len(report.combined_rows(root)) == len(report.read_sheet(root / "dezembro_parte_1" / GRID / "planilha.xlsx")) + 1


def test_the_second_time_the_box_is_not_read_again(tmp_path, monkeypatch):
    folder = put(tmp_path, ONE)
    first = relogio_lives.make(tmp_path)
    rows, real = table(first.path), relogio.from_box
    calls = []
    monkeypatch.setattr(relogio, "from_box", lambda *a: calls.append(1) or real(*a))
    assert table(relogio_lives.make(folder).path) == rows and not calls          # (a pasta de uma live também serve)
    assert (folder / "relogio_das_kills.xlsx").exists()
    # outra leitura do relógio, outra caixa-preta ou o arquivo estragado: lê de novo
    monkeypatch.setattr(relogio_lives, "READER", relogio_lives.READER + 1)
    assert table(relogio_lives.make(tmp_path).path) == rows and len(calls) == 1
    for text in ("{", "[]", '{"leitor": 1}'):
        (folder / relogio_lives.SPANS_FILE).write_text(text, encoding="utf-8")
        assert table(relogio_lives.make(tmp_path).path) == rows
    assert len(calls) == 4


def test_the_box_deleted_after_being_read(tmp_path, monkeypatch):
    """A caixa-preta é o arquivo grande da live: apagada depois de lida, vale o que ficou no relogio.json."""
    folders = [put(tmp_path, live) for live in (GRID, ONE)]
    first = relogio_lives.make(tmp_path)
    rows, said = table(first.path), first.text()
    for folder in folders:
        (folder / "caixa_preta.zip").unlink()
    monkeypatch.setattr(relogio, "from_photos", lambda *_: pytest.fail("leu as fotos"))
    again = relogio_lives.make(tmp_path)
    assert table(again.path) == rows and again.text() == said and again.named(relogio_lives.BOX) == [ONE, GRID]
    # guardado por outra leitura do relógio: não vale
    monkeypatch.undo()
    monkeypatch.setattr(relogio_lives, "READER", relogio_lives.READER + 1)
    assert relogio_lives.make(folders[0]).named(relogio_lives.NO_BOX) == [GRID]


def test_the_kills_are_the_ones_in_the_sheet(tmp_path):
    """A leitura de hoje só dá a hora: a kill que só ela tem não aparece, e a que só a planilha tem sai "?"."""
    folder = put(tmp_path, ONE)
    path = folder / "planilha.xlsx"
    row, = report.read_sheet(path)
    # Atom 1 (a leitura não tem), GMZ 1 (ela tem 2, a 1 s: vale a primeira), Kason morto, Hotancold vivo, Spiritz 0
    report._write_xlsx([row._replace(kills=(1, "FALSE", 1, "FALSE", 1, "FALSE", 0, "FALSE", 1, "TRUE"))], path)
    got = clocks(relogio_lives.make(tmp_path).path, "CYCLOPS", 1)
    assert sorted(x[:2] for x in got) == [("Atom", "Kill"), ("GMZ", "Kill"), ("Hotancold", "Kill"), ("Kason", "Kill"), ("Kason", "Morreu")]
    found = {x[:2]: x[2] for x in got}
    assert found["Atom", "Kill"] == "?" and found["Kason", "Morreu"] == "1:16" and found["Hotancold", "Kill"] == "1:15"
    # round com outro W/L na planilha não é o mesmo round
    report._write_xlsx([row._replace(result="L")], path)
    assert {x[2] for x in clocks(relogio_lives.make(tmp_path).path, "CYCLOPS", 1)} == {"?"}


def test_what_the_analyst_gave_is_in_the_sheet(tmp_path, monkeypatch):
    """As exceções dele (``video.KILL_FIXES``...) valem aqui como na planilha geral."""
    monkeypatch.setitem(video.KILL_FIXES, "abcdefghijk", {("Villa", 1): {"Kason": 1, "Atom": 2}})
    folder = put(tmp_path, ONE)
    folder.rename(tmp_path / "vs_CAG_abcdefghijk")
    path = relogio_lives.make(tmp_path).path
    kills = [x for x in clocks(path, "CYCLOPS", 1) if x[1] == "Kill"]
    assert kills == [("Kason", "Kill", "1:18"), ("Atom", "Kill", "?"), ("Atom", "Kill", "?")]
    assert not {x[0] for x in kills} & {"GMZ", "Spiritz"}


def test_live_already_with_the_clock_keeps_what_its_sheet_says(tmp_path, no_box_read):
    folder = put(tmp_path, ONE)
    rewrite(folder, lambda kills: kills.update(relogio=[]))
    path = folder / "planilha.xlsx"
    row, = report.read_sheet(path)
    from r6rounds.momentos import Moment
    report._write_xlsx([row._replace(moments=(Moment("Kason", "kill", "1:17", 4.5, "https://www.youtube.com/watch?v=x&t=1s"),))], path)
    result = relogio_lives.make(tmp_path)
    assert result.named(relogio_lives.READY) == [ONE]
    rows = table(result.path)
    assert [r[9] for r in rows].count("1:17") == 1 and [r[10] for r in rows if r[9] == "1:17"] == ["https://www.youtube.com/watch?v=x&t=1s"]
    assert not (folder / relogio_lives.SPANS_FILE).exists()


def test_the_single_screen_live_has_the_opponents_and_an_older_one_gets_them(tmp_path, monkeypatch):
    """A tela única tem o nick do adversário (OCR do feed e TAB); o que o botão guardou antes da coluna "Opponent" não tinha, e
    ele sai na vez seguinte pelas leituras, sem a caixa-preta e sem mudar a hora nem o link. A grade fica "?"."""
    root = tmp_path / "dezembro"
    put(root, GRID, "dezembro_parte_1")
    folder = put(root, ONE, "dezembro_parte_2")
    result = relogio_lives.make(root)
    rows = table(result.path)
    names = [r[8] for r in rows if r[1] == "CYCLOPS"]
    assert sum(n != "?" for n in names) >= len(names) - 3 and {r[8] for r in rows if r[1] == "DARKZERO"} == {"?"}
    file = folder / relogio_lives.SPANS_FILE
    saved = json.loads(file.read_text(encoding="utf-8"))
    for group in saved["momentos"]["partidas"]:
        for round_ in group:
            round_[3] = [m[:5] for m in round_[3]]
    file.write_text(json.dumps(saved), encoding="utf-8")
    monkeypatch.setattr(relogio, "from_box", lambda *_: 1 / 0)
    assert table(relogio_lives.make(root).path) == rows
    # a planilha da live de antes da coluna, no envio: os momentos dela ganham o nick
    kept = [row for row in result.rows if row.opponent == "CYCLOPS"]
    bare = [row._replace(moments=tuple(m._replace(opponent="") for m in row.moments)) for row in kept]
    assert relogio_lives.named(bare, folder) == kept
    # com um link que não bate com o da conta, a kill fica sem nome
    moved = [row._replace(moments=tuple(m._replace(link="x") for m in row.moments)) for row in bare]
    assert {m.opponent for row in relogio_lives.named(moved, folder) for m in row.moments} == {""}


def test_the_link_opens_a_little_before_the_kill(tmp_path):
    folder = put(tmp_path, ONE)
    folder.rename(tmp_path / "vs_CAG_abcdefghijk")
    csv = tmp_path / "vs_CAG_abcdefghijk" / "rounds.csv"
    csv.write_text(csv.read_text(encoding="utf-8-sig").replace(";57;;", ";57;https://www.youtube.com/watch?v=abcdefghijk&t=57s;"),
                   encoding="utf-8-sig")
    links = [r[10] for r in table(relogio_lives.make(tmp_path).path)]
    assert links[3] == "https://www.youtube.com/watch?v=abcdefghijk&t=16s"               # Hotancold morreu, aos 21,5 s


# ------------------------------------------------------------------------------------------------ o que falta ou dá errado

def test_without_a_black_box_every_kill_is_a_doubt(tmp_path):
    """Rodada antes da 0.17.49: as kills aparecem do mesmo jeito, com "?", e o resumo diz qual é a live."""
    put(tmp_path, ONE)
    (put(tmp_path, GRID) / "caixa_preta.zip").unlink()
    result = relogio_lives.make(tmp_path)
    assert result.saved and result.named(relogio_lives.NO_BOX) == [GRID] and result.named(relogio_lives.BOX) == [ONE]
    assert {x[2] for x in clocks(result.path, "DARKZERO", 8)} == {"?"} and len(clocks(result.path, "DARKZERO", 8)) == 5
    assert f'Sem a caixa-preta (1 live, tudo com "?"): {GRID}. ' in result.text() and "0.17.49" in result.text()


def test_single_screen_without_a_box_uses_the_photos_of_the_lines(tmp_path, monkeypatch, no_box_read):
    folder = put(tmp_path, ONE)
    (folder / "caixa_preta.zip").unlink()
    monkeypatch.setattr(relogio, "from_photos", lambda crops, lines: [[0, 1.0, 55.0, 14, 81.9, 80.0]] if lines else None)
    result = relogio_lives.make(tmp_path)
    assert result.named(relogio_lives.PHOTOS) == [ONE] and "fotos do kill feed (tela única)" in result.text()
    near(clocks(result.path, "CYCLOPS", 1), SEEN[ONE])
    # também com a caixa-preta estragada
    (folder / "caixa_preta.zip").write_bytes(b"isto nao e um zip")
    result = relogio_lives.make(tmp_path)
    assert result.named(relogio_lives.PHOTOS) == [ONE] and result.lives[0].timed == 7
    (folder / "caixa_preta.zip").unlink()
    monkeypatch.setattr(relogio, "from_photos", lambda crops, lines: None)                # leitura sem as fotos
    assert relogio_lives.make(tmp_path).named(relogio_lives.NO_BOX) == [ONE]
    # (o arquivo das fotos estragado é como não ter as fotos)
    monkeypatch.setattr(readings, "load_kill_crops", lambda folder: (_ for _ in ()).throw(ValueError("estragado")))
    result = relogio_lives.make(tmp_path)
    assert result.named(relogio_lives.NO_BOX) == [ONE] and result.lives[0].detail == "fotos: ValueError: estragado"


def _cut_box(folder: Path, keep: int) -> None:
    """A caixa-preta que parou de gravar no meio da análise (``caixapreta.Recorder``): o que já tinha e o erro no índice."""
    path = folder / "caixa_preta.zip"
    with zipfile.ZipFile(path) as z:
        index, feed = json.loads(z.read("indice.json")), z.read("feed.mkv")
    index["erro"] = "OSError: disco cheio"
    if keep:
        for key in ("t", "motivo", "grade", "cards"):
            index["videos"]["feed"][key] = index["videos"]["feed"][key][:keep]
    else:
        del index["videos"]["feed"]
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("indice.json", json.dumps(index))
        if keep:
            z.writestr("feed.mkv", feed)


@pytest.mark.parametrize("keep", [0, 12])
def test_the_box_that_stopped_recording_is_said(tmp_path, monkeypatch, keep):
    """O resumo diz que ela não tem a live toda, também na próxima vez, quando vale o que ficou no relogio.json."""
    folder = put(tmp_path, ONE)
    _cut_box(folder, keep)
    real = relogio.from_box
    for _ in range(2):
        result = relogio_lives.make(tmp_path)
        live, = result.lives
        assert live.how == relogio_lives.BOX and live.events == 7 and live.timed < 7
        assert f"{ONE}: não deu para completar (a caixa-preta dela parou de gravar no meio da análise)" in result.text()
        monkeypatch.setattr(relogio, "from_box", lambda *_: pytest.fail("lida de novo"))
    # a live de uma tela só ainda tem as fotos
    monkeypatch.setattr(relogio, "from_photos", lambda crops, lines: [[0, 1.0, 55.0, 14, 81.9, 80.0]])
    result = relogio_lives.make(tmp_path)
    assert result.named(relogio_lives.PHOTOS) == [ONE] and result.lives[0].timed == 7
    # numa grade, vale o pedaço que ela tem
    monkeypatch.setattr(relogio, "from_box", real)
    shutil.rmtree(folder)
    folder = put(tmp_path, GRID)
    _cut_box(folder, keep)
    result = relogio_lives.make(tmp_path)
    assert result.lives[0].how == relogio_lives.BOX and "parou de gravar" in result.text() and result.lives[0].timed < 10


def test_without_the_readings_the_sheet_still_has_its_clocks(tmp_path):
    """Sem o leituras.json.gz não há o que refazer: a planilha que já tem a hora vale; a que não tem diz o que falta."""
    from r6rounds.momentos import Moment

    folder = put(tmp_path, ONE)
    (folder / readings.FILE).unlink()
    result = relogio_lives.make(tmp_path)
    assert result.named(relogio_lives.NO_READINGS) == [ONE] and "Sem o leituras.json.gz" in result.text()
    assert "caixa-preta" not in result.text()
    row, = report.read_sheet(folder / "planilha.xlsx")
    report._write_xlsx([row._replace(moments=(Moment("Kason", "kill", "1:17", 4.5),))], folder / "planilha.xlsx")
    for data in (None, b"estragado"):
        if data:
            (folder / readings.FILE).write_bytes(data)
        result = relogio_lives.make(tmp_path)
        assert result.named(relogio_lives.READY) == [ONE] and result.lives[0].timed == 1


def test_the_live_that_did_not_finish_is_said(tmp_path):
    """A pasta da live que parou no meio (as leituras gravadas e nenhuma planilha) não some sem aviso."""
    put(tmp_path, ONE)
    (put(tmp_path, GRID) / "planilha.xlsx").unlink()
    result = relogio_lives.make(tmp_path)
    assert result.saved and f"{GRID}: ficou de fora (a análise dela não terminou: não tem a planilha.xlsx)." in result.text()


def test_the_kill_without_a_clock_links_to_the_round(tmp_path):
    """A planilha de antes da coluna "Link do round": a kill que nenhuma linha do feed mostra (aqui, uma a mais do Atom) fica com o
    link do começo do round (``folder_links``)."""
    folder = put(tmp_path, ONE)
    (folder / "caixa_preta.zip").unlink()
    folder = folder.rename(tmp_path / "vs_CAG_abcdefghijk")
    csv = folder / "rounds.csv"
    csv.write_text(csv.read_text(encoding="utf-8-sig").replace(";57;;", ";57;https://www.youtube.com/watch?v=abcdefghijk&t=57s;"),
                   encoding="utf-8-sig")
    row, = report.read_sheet(folder / "planilha.xlsx")
    report._write_xlsx([row._replace(link="", kills=(row.kills[0] + 1, *row.kills[1:]))], folder / "planilha.xlsx")
    rows = table(relogio_lives.make(tmp_path).path)
    assert {r[9] for r in rows} == {"?"} and len(rows) == 8 and [r[6] for r in rows].count("Atom") == 1
    assert {re.sub(r"\d+s$", "", r[10]) for r in rows} == {"https://www.youtube.com/watch?v=abcdefghijk&t="}


def test_many_lives_with_a_problem_do_not_fill_the_window(tmp_path):
    lives = [relogio_lives.Live(f"live {n:02d}", "", "a caixa-preta dela está estragada", 10, 0, "BadZipFile: x") for n in range(30)]
    result = relogio_lives.Result(tmp_path / "x.xlsx", lives, True)
    assert "live 11: não" in result.text(12) and "live 12" not in result.text(12)
    assert "E mais 18 lives com problema (a lista está no registro)." in result.text(12)
    assert "live 29: não deu para completar (a caixa-preta dela está estragada: BadZipFile: x)" in result.text()


@pytest.mark.parametrize("broken", ["zip", "quadros", "leituras", "planilha"])
def test_a_broken_live_does_not_stop_the_others(tmp_path, broken):
    bad = put(tmp_path, GRID)
    put(tmp_path, ONE)
    if broken == "zip":
        (bad / "caixa_preta.zip").write_bytes(b"isto nao e um zip")
    elif broken == "quadros":
        with zipfile.ZipFile(bad / "caixa_preta.zip") as z:
            index = z.read("indice.json")
        with zipfile.ZipFile(bad / "caixa_preta.zip", "w") as z:
            z.writestr("indice.json", index)
    else:
        (bad / {"leituras": readings.FILE, "planilha": "planilha.xlsx"}[broken]).write_bytes(b"estragado")
    result = relogio_lives.make(tmp_path)
    assert result.saved
    near(clocks(result.path, "CYCLOPS", 1), SEEN[ONE])
    text = next(line for line in result.text().splitlines() if line.startswith(GRID))
    assert ("ficou de fora" if broken == "planilha" else "não deu para completar") in text
    # (o analista lê o que está estragado; o erro do programa só vai para o registro)
    said = {"zip": "a caixa-preta dela está estragada", "quadros": "a caixa-preta dela está estragada",
            "leituras": "o leituras.json.gz dela está estragado", "planilha": "a planilha.xlsx dela está vazia ou não abriu"}[broken]
    assert said in text and said in result.text(12)
    error = {"zip": "BadZipFile", "quadros": "KeyError", "leituras": "BadGzipFile", "planilha": ""}[broken]
    assert error in text and (not error or error not in result.text(12))
    # (sem a planilha não há o que mostrar; nas outras, as kills dela saem com "?")
    assert {x[2] for x in clocks(result.path, "DARKZERO", 8)} == (set() if broken == "planilha" else {"?"})


def test_a_box_read_only_in_part_is_read_again_the_next_time(tmp_path, monkeypatch):
    """O ffmpeg que para no meio ou nem abre (sem memória, antivírus): o que saiu não fica guardado como se fosse a live toda."""
    from r6rounds.caixapreta import Box

    folder = put(tmp_path, ONE)
    real, some = Box.frames, [0]
    monkeypatch.setattr(Box, "frames", lambda self, *a: (x for n, x in enumerate(real(self, *a)) if n < some[0]))
    result = relogio_lives.make(tmp_path)
    assert "não deu para completar (os quadros da caixa-preta dela não abriram)" in result.text()
    some[0] = 12
    result = relogio_lives.make(tmp_path)
    assert "a caixa-preta dela só foi lida até um pedaço; tente de novo" in result.text()
    assert result.lives[0].how == relogio_lives.BOX and not (folder / relogio_lives.SPANS_FILE).exists()
    monkeypatch.setattr(Box, "frames", real)
    near(clocks(relogio_lives.make(tmp_path).path, "CYCLOPS", 1), SEEN[ONE])
    assert (folder / relogio_lives.SPANS_FILE).exists()


def test_stopping_writes_nothing_and_keeps_what_was_read(tmp_path):
    put(tmp_path, ONE)
    put(tmp_path, GRID)
    said = []
    with pytest.raises(relogio_lives.Stopped):
        relogio_lives.make(tmp_path, lambda text, done: said.append(text),
                           lambda: any("Live 2 de 2" in text and "%" in text for text in said))
    assert not (tmp_path / relogio_lives.SHEET).exists()
    assert (tmp_path / ONE / relogio_lives.SPANS_FILE).exists() and not (tmp_path / GRID / relogio_lives.SPANS_FILE).exists()
    # também enquanto a última live acaba: cancelado é cancelado
    said.clear()
    with pytest.raises(relogio_lives.Stopped):
        relogio_lives.make(tmp_path, lambda text, done: said.append(text),
                           lambda: any("Live 2 de 2" in text and "vendo a hora" in text for text in said))
    assert not (tmp_path / relogio_lives.SHEET).exists()


def test_the_sheet_open_in_excel(tmp_path, monkeypatch):
    put(tmp_path, ONE)

    def locked(*_):
        raise PermissionError(13, "em uso")
    monkeypatch.setattr(report, "write_clock_sheet", locked)
    result = relogio_lives.make(tmp_path)
    assert not result.saved and "ela deve estar aberta no Excel" in result.text() and "Planilha:" not in result.text()
    # aberta desde antes: diz na hora, sem ler nada (o que não deixa gravar, aqui, é uma pasta com o nome dela)
    monkeypatch.undo()
    (tmp_path / relogio_lives.SHEET).mkdir()
    monkeypatch.setattr(report, "read_sheet", lambda *_: pytest.fail("leu as lives"))
    again = relogio_lives.make(tmp_path)
    assert not again.saved and again.in_use and not again.lives and "aberta no Excel" in again.text()
    # gravar de novo não lê nada, e a que não deu não deixa um pedaço na pasta
    assert not result.save().saved and not list(tmp_path.glob("*.tmp"))
    (tmp_path / relogio_lives.SHEET).rmdir()
    assert result.save().saved and result.text().endswith(f"Planilha: {result.path}")
    near(clocks(result.path, "CYCLOPS", 1), SEEN[ONE])


def test_the_same_map_twice_in_a_video(tmp_path):
    """Cada partida da planilha fica com os momentos da sua."""
    from r6rounds.momentos import Moment
    from r6rounds.report import SheetRow
    from r6rounds.rounds import MatchMap, RoundEvent
    from r6rounds.killfeed import RoundKills
    from r6rounds.video import VideoSource

    def match(number, t, results, clock):
        rounds = [RoundEvent(t + 100 * i, t + 100 * i + 4, i + 1, r, "", 0.9,
                             kills=RoundKills({"Atom": 1}, set(), [], moments=[Moment("Atom", "kill", clock, t + 100 * i - 10)]))
                  for i, r in enumerate(results)]
        return MatchMap(number, rounds, name="Kafe")

    row = SheetRow(date=None, opponent="", map="Kafe", round=1, result="W", kills=(1, "FALSE") + (0, "FALSE") * 4)
    rows = [row._replace(round=i + 1, result=r) for i, r in enumerate("WLW")] + [row._replace(round=i + 1, result=r) for i, r in enumerate("LLW")]
    maps = [match(1, 200.0, "LLW", "0:20"), match(2, 5000.0, "WLW", "1:50")]
    got = relogio_lives._joined(rows, maps, VideoSource(tmp_path, "x"), [])
    assert [c.clock for c in report.clock_rows(got)] == ["1:50"] * 3 + ["0:20"] * 3
    # e o rounds.csv não deixa pegar o round de outro ponto do vídeo
    where = [{"nome_mapa": "Kafe", "round": "1", "segundos": "5000", "mapa": "1"}]
    got = relogio_lives._joined(rows, maps, VideoSource(tmp_path, "x"), where)
    assert [c.clock for c in report.clock_rows(got)] == ["1:50"] * 3 + ["?", "0:20", "0:20"]


def test_folders_with_nothing_to_show(tmp_path):
    result = relogio_lives.make(tmp_path)
    assert not result.saved and not result.lives and "Não achei nenhuma live analisada" in result.text()
    folder = put(tmp_path, ONE)
    row, = report.read_sheet(folder / "planilha.xlsx")
    report._write_xlsx([row._replace(kills=())], folder / "planilha.xlsx")
    result = relogio_lives.make(tmp_path)
    assert not result.saved and result.named(relogio_lives.NO_KILLS) == [ONE] and "tem as kills lidas" in result.text()


# ------------------------------------------------------------------------------------------------ a linha de comando

def test_the_command_line(tmp_path, capsys, monkeypatch):
    put(tmp_path, ONE)
    assert cli.main(["--relogio-das-kills", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "7 de 7 kills e mortes" in out and str(tmp_path / relogio_lives.SHEET) in out
    assert out.count("lendo o relógio na caixa-preta") == 1 and f"Live 1 de 1, {ONE}: vendo a hora de cada kill" in out
    empty = tmp_path / "vazia"
    empty.mkdir()
    assert cli.main(["--relogio-das-kills", str(empty)]) == 1
    assert cli.main(["--relogio-das-kills", str(tmp_path / "nao_existe")]) == 2
    monkeypatch.setattr(relogio_lives, "make", lambda *_: (_ for _ in ()).throw(KeyboardInterrupt))
    assert cli.main(["--relogio-das-kills", str(tmp_path)]) == 130


# ------------------------------------------------------------------------------------------------ para o "Enviar para a oficial"

def _moments(folder: Path) -> tuple[list, str]:
    """(os momentos dos rounds, por que o vídeo não tem a hora) da pasta, como o "Enviar para a oficial" a lê."""
    out = oficial.maps_from_folder(folder)
    assert len({m.no_clock for m in out}) == 1
    return [(r.moments, r.url) for m in out for r in m.rounds], out[0].no_clock


def test_the_sending_uses_the_clocks_the_button_already_read(tmp_path, monkeypatch, no_box_read):
    """A live de antes do relógio, no envio para a oficial: vale o que o botão "Relógio das kills" já leu; a caixa-preta nunca é
    aberta, e o que já foi visto não é refeito."""
    folder = put(tmp_path, ONE)
    before = prints(tmp_path)
    moments, why = _moments(folder)
    assert {m.clock for found, _ in moments for m in found} <= {"?"} and why == oficial.CLOCK_NOT_YET and prints(tmp_path) == before
    monkeypatch.undo()
    result = relogio_lives.make(tmp_path)
    monkeypatch.setattr(relogio, "from_box", lambda *_: 1 / 0)
    monkeypatch.setattr(readings, "replay", lambda *_: 1 / 0)
    after = prints(tmp_path)
    moments, why = _moments(folder)
    assert why == "" and moments == [(row.moments, row.link) for row in result.rows] and any(m for m, _ in moments)
    got = [(m.who, report.CLOCK_EVENTS[m.kind], m.clock) for m in moments[0][0] if m.kind != "plant"]
    near(got[:7], SEEN[ONE])                                   # (a 8ª é a linha do feed que o TAB não confirma, sem a hora)
    (folder / "caixa_preta.zip").unlink()                      # ele apagou a caixa-preta: o que foi lido dela vale
    assert _moments(folder) == (moments, "")
    assert {k: v for k, v in after.items() if "caixa_preta" not in k} == prints(tmp_path)


def test_the_clocks_of_another_count_are_made_again_from_what_was_read(tmp_path, monkeypatch):
    """A conta da hora das kills mudou: elas são refeitas uma vez, sem abrir a caixa-preta. Outra versão do programa não basta: são
    uns 10 segundos por live, em cada envio de uma pasta."""
    folder = put(tmp_path, GRID)
    relogio_lives.make(tmp_path)
    monkeypatch.setattr(relogio, "from_box", lambda *_: 1 / 0)
    file = folder / relogio_lives.SPANS_FILE
    now, moments = json.loads(file.read_text(encoding="utf-8")), _moments(folder)
    assert now["momentos"]["conta"] == relogio_lives.COUNT and "versao" not in now["momentos"]
    for old in ({k: v for k, v in now.items() if k != "momentos"}, {**now, "momentos": {**now["momentos"], "conta": 0}},
                {**now, "momentos": {"conta": relogio_lives.COUNT, "leituras": now["momentos"]["leituras"]}}):
        file.write_text(json.dumps(old), encoding="utf-8")
        assert _moments(folder) == moments and json.loads(file.read_text(encoding="utf-8")) == now
    for broken in ("", "[]", '{"leitor": 1}', json.dumps({**now, "caixa_preta": 1}), json.dumps({**now, "leitor": -1}),
                   json.dumps({**now, "momentos": {}, "trechos": [["x"]]})):
        file.write_text(broken, encoding="utf-8")
        assert _moments(folder)[1] == oficial.CLOCK_NOT_YET    # (o botão lê de novo)


def test_the_homepage_does_not_look_for_the_clocks(tmp_path, monkeypatch):
    """O envio para a Homepage não usa os horários: abrir a pasta não pode demorar por causa deles. Nos dois, ele vê o andamento."""
    put(tmp_path, ONE)
    said = []
    monkeypatch.setattr(relogio_lives, "kept", lambda *_: said.append("kept"))
    monkeypatch.setattr(relogio_lives, "can_read", lambda *_: said.append("can_read"))
    found = oficial_envio.folder_items(tmp_path, said.append, clock=False)
    assert said == ["Lendo os resultados do programa: live 1 de 1..."] and found and all(i.out.no_clock == "" for i in found)
    oficial_envio.folder_items(tmp_path, said.append)
    assert said[1:] == [*said[:1], "kept", "can_read"]


def test_the_photos_of_the_single_screen_serve_too(tmp_path, monkeypatch, no_box_read):
    folder = put(tmp_path, ONE)
    (folder / "caixa_preta.zip").unlink()
    assert not relogio_lives.can_read(folder) and _moments(folder)[1] == oficial.CLOCK_NEVER      # (o trecho não tem as fotos)
    monkeypatch.setattr(readings, "load_kill_crops", lambda _: {"barras": []})
    assert relogio_lives.can_read(folder) and _moments(folder)[1] == oficial.CLOCK_NOT_YET
    monkeypatch.setattr(relogio, "from_photos", lambda crops, lines: [[0, 1.0, 55.0, 14, 81.9, 80.0]])
    result = relogio_lives.make(tmp_path)
    monkeypatch.setattr(relogio, "from_photos", lambda *_: 1 / 0)
    assert result.named(relogio_lives.PHOTOS) == [ONE] and _moments(folder) == ([(r.moments, r.link) for r in result.rows], "")


def test_the_clock_in_the_readings_is_the_one_of_the_analysis(tmp_path, no_box_read):
    """A live já rodada com o relógio: a aba "Relógio das kills" da planilha dela, ou as leituras, se a planilha não a tem."""
    folder = put(tmp_path, GRID)
    rewrite(folder, lambda kills: kills.update(relogio=[]))
    assert _moments(folder)[1] == oficial.CLOCK_NOT_READ       # (o relógio não ficou legível: o botão não tem o que fazer)


def test_a_live_with_nothing_to_read_the_clock_from_is_said(tmp_path, no_box_read):
    folder = put(tmp_path, GRID)
    (folder / "caixa_preta.zip").unlink()
    assert not relogio_lives.can_read(folder) and _moments(folder)[1] == oficial.CLOCK_NEVER
    (folder / readings.FILE).unlink()
    assert not relogio_lives.can_read(folder) and _moments(folder)[1] == oficial.CLOCK_NEVER


# ------------------------------------------------------------------ o nome do adversário das lives já rodadas

def _feed(monkeypatch, name="Kyno.DZ", **kw) -> list:
    """O leitor do kill feed (``nomefeed.read``) trocado por um que dá o mesmo nome a tudo; devolve as vezes que ele rodou."""
    calls = []

    def read(maps, kills, crops, lobby=None, tabs=None, tell=None):
        calls.append(1)
        if tell is not None:
            tell(.5)
        lines, plays = oponente.Lines(kills), []
        for game, ev, i in oponente.asked(maps):
            m = ev.kills.moments[i]
            plays.append([game, ev.round_no, oponente.KINDS[m.kind], m.who, [n for _, n in lines.of(m.opponent)], name])
        return {"leitor": nomefeed.READER, "lances": plays}

    monkeypatch.setattr(nomefeed, "read", read)
    monkeypatch.setattr(readings, "load_kill_crops", lambda folder: {"recortes": []})
    return calls


def _opponents(path: Path) -> list[str]:
    return [r[8] for r in table(path) if r[7] in ("Kill", "Morreu")]


def test_a_live_already_run_gets_the_opponents_once(tmp_path, monkeypatch):
    folder, calls, said = put(tmp_path, GRID), _feed(monkeypatch), []
    before = prints(folder)
    result = relogio_lives.make(tmp_path, lambda text, done: said.append((text, done)))
    assert _opponents(result.path) == ["Kyno.DZ"] * 10 and calls == [1]
    near(clocks(result.path, "DARKZERO", 8), SEEN[GRID])                 # (a hora é a de sempre)
    assert f"Live 1 de 1, {GRID}: lendo os nomes dos adversários no kill feed, 50%" in [text for text, _ in said]
    assert [d for _, d in said] == sorted(d for _, d in said)
    assert _opponents(relogio_lives.make(tmp_path).path) == ["Kyno.DZ"] * 10 and calls == [1]       # (fica no nomes.json)
    assert {k: v for k, v in prints(folder).items() if k in before} == before
    # e o envio para a oficial usa o que ficou guardado
    rows = oficial.maps_from_folder(folder)
    assert {m.opponent for found in rows for r in found.rounds for m in r.moments if m.kind in ("kill", "morreu")} == {"Kyno.DZ"}
    assert calls == [1]
    # outra versão do leitor: lê de novo
    monkeypatch.setattr(nomefeed, "READER", nomefeed.READER + 1)
    assert _opponents(relogio_lives.make(tmp_path).path) == ["Kyno.DZ"] * 10 and calls == [1, 1]


def test_the_send_of_an_old_folder_reads_the_names_by_itself(tmp_path, monkeypatch):
    """Sem passar pelo botão "Relógio das kills" depois da 0.17.56: a hora já estava lida, falta o nome."""
    folder = put(tmp_path, GRID)
    monkeypatch.setattr(readings, "load_kill_crops", lambda folder: None)
    relogio_lives.make(tmp_path)
    calls, said = _feed(monkeypatch), []
    rows = oficial.maps_from_folder(folder, tell=said.append)
    assert {m.opponent for found in rows for r in found.rounds for m in r.moments if m.kind in ("kill", "morreu")} == {"Kyno.DZ"}
    assert calls == [1] and said == [.5]
    # cancelado no meio da leitura dos nomes: para, e nada fica guardado pela metade
    (folder / relogio_lives.NAMES_FILE).unlink()

    def stop(done):
        raise relogio_lives.Stopped

    with pytest.raises(relogio_lives.Stopped):
        oficial.maps_from_folder(folder, tell=stop)
    assert not (folder / relogio_lives.NAMES_FILE).exists()


def test_what_he_wrote_as_opponent_stays(tmp_path, monkeypatch):
    from r6rounds.momentos import Moment

    def join(was, now):
        got = relogio_lives._with_names((Moment("Kason", "kill", "1:17", None, "x", was),), [Moment("Kason", "kill", "", None, "x", now)])
        return got[0].opponent

    assert [join(*x) for x in (("?", "Kyno.DZ"), ("", "Kyno.DZ"), ("Kyno", "Kyno.DZ"), ("Outro", "Kyno.DZ"), ("Kyno.DZ", "?"),
                               ("Sha?iko.G2", "Shaiiko.G2"), ("Shaiiko.G2", "Sha?iko.G2"), ("TK", "Kyno.DZ"))] == [
        "Kyno.DZ", "Kyno.DZ", "Kyno.DZ", "Outro", "Kyno.DZ", "Shaiiko.G2", "Shaiiko.G2", "TK"]
    # o que o próprio programa escreveu com a letra errada do TAB sai pelo nome certo; o que ele corrigiu fica
    old = tuple(Moment("Kason", "kill", "1:17", None, n, n) for n in ("DOMan", "NIna", "DDMan", "Domar"))
    new = [Moment("Kason", "kill", "", None, m.link, n) for m, n in zip(old, ("DDMan.CAG", "Nina.SCARZ", "DDMan.CAG", "DDMan.CAG"))]
    spelled = {"DOMan": "DDMan.CAG", "NIna": "Nina.SCARZ"}
    got = relogio_lives._with_names(old, new, spelled)
    assert [m.opponent for m in got] == ["DDMan.CAG", "Nina.SCARZ", "DDMan.CAG", "Domar"]
    # a kill que a conta de agora não acha também: um nome só na partida
    assert [m.opponent for m in relogio_lives._with_names(old, new[1:], spelled)][0] == "DDMan.CAG"


def test_an_old_folder_gets_one_name_per_opponent(tmp_path, monkeypatch):
    """"Não quero que tenha DOMan e DDMan na mesma partida" (24/12): na live inteira, com o que falta, o que a conta de agora não acha e o
    que ele escreveu."""
    from r6rounds.momentos import Moment

    def out(was, now, spelled=()):
        """O que sai de cada kill: ``was`` = o que está na planilha; ``now`` = o que o programa lê hoje (None: a kill não casa)."""
        rows = [report.SheetRow(i + 1, "Villa", "W", "CAG", None, moments=(Moment("Kason", "kill", "1:17", None, f"l{i}", n),))
                for i, n in enumerate(was)]
        found = [[(i + 1, "W", [("Kason", "kill", f"l{i}" if n else "outra", n or "?")]) for i, n in enumerate(now)]]
        monkeypatch.setattr(relogio_lives, "_names", lambda *a: (found, dict(spelled)))
        return [m.opponent for row in relogio_lives.named(rows, tmp_path) for m in row.moments]

    assert out(["DOMan", "DOMan", "?", "DOMan"], ["DDMan.CAG"] * 3 + [None], {"DOMan": "DDMan.CAG"}) == ["DDMan.CAG"] * 4
    assert out(["OMan", "OMan", "?", ""], ["DDMan.CAG"] * 4) == ["OMan.CAG"] * 4
    assert out(["DDMan.CAG", "DOMan", "?"], ["DDMan.CAG"] * 3) == ["DOMan.CAG"] * 3                 # (ele corrigiu uma)
    assert out(["JJ.5F"] * 4 + ["NJ.5F", "?"], ["NJ.5F"] * 6) == ["JJ.5F"] * 4 + ["NJ.5F"] * 2     # (são dois)
    assert out(["Eddy.C9", "Ewzy.C9", "?", "TK"], ["Eddy.C9", "Ewzy.C9", "Eddy.C9", "Eddy.C9"]) == ["Eddy.C9", "Ewzy.C9", "Eddy.C9", "TK"]


def test_an_error_in_the_names_leaves_the_clocks(tmp_path, monkeypatch):
    put(tmp_path, GRID)
    _feed(monkeypatch)
    monkeypatch.setattr(nomefeed, "read", lambda *a, **kw: 1 / 0)
    result = relogio_lives.make(tmp_path)
    assert result.saved and _opponents(result.path) == ["?"] * 10
    near(clocks(result.path, "DARKZERO", 8), SEEN[GRID])


# ------------------------------------------------------------------ o erro que não para o trabalho é dito no registro

def _said(caplog) -> str:
    """Os avisos desde a última vez, sem nada do computador neles."""
    text = "\n".join(r.getMessage() for r in caplog.records)
    caplog.clear()
    assert "Fulano" not in text
    return text


def _boom(*_, **__):
    raise RuntimeError(r"não abriu: C:\Users\Fulano\lives\x.json")


def test_an_error_in_the_names_is_said(tmp_path, monkeypatch, caplog):
    put(tmp_path, GRID)
    _feed(monkeypatch)
    monkeypatch.setattr(nomefeed, "read", _boom)
    result = relogio_lives.make(tmp_path)
    said = _said(caplog)
    assert result.saved and _opponents(result.path) == ["?"] * 10
    assert GRID in said and "nomes dos adversários" in said and "RuntimeError: não abriu: x.json; relogio_lives.py, linha" in said


def test_an_error_in_the_picks_leaves_a_question_mark_and_is_said(tmp_path, monkeypatch, caplog):
    """Antes a célula do personagem ia em branco, sem aviso nenhum."""
    folder = put(tmp_path, GRID)
    fine = [r for m in oficial.maps_from_folder(folder) for r in m.rounds]
    assert not any(x.startswith("pick:") for r in fine for x in r.unsure) and not _said(caplog)
    monkeypatch.setattr(relogio_lives.personagens_lives, "kept", _boom)
    now = [r for m in oficial.maps_from_folder(folder) for r in m.rounds]
    said = _said(caplog)
    assert GRID in said and "personagens" in said and "RuntimeError" in said
    for was, r in zip(fine, now, strict=True):
        assert {x for x in r.unsure if x.startswith("pick:")} == (set(oficial.PICKS) if r.kills is not None else set()) and not r.picks
        assert r.unsure - set(oficial.PICKS) == was.unsure and (r.kills, r.died, r.result, r.bomb) == (was.kills, was.died, was.result, was.bomb)
    # o round sem kills fica como está, e o que ele escreveu também
    rows = [report.SheetRow(1, "Villa", "W", "CAG", None, kills=("1", "") * 5), report.SheetRow(2, "Villa", "W", "CAG", None),
            report.SheetRow(3, "Villa", "W", "CAG", None, kills=("1", "") * 5, picks=("ASH", "", "", "", ""))]
    assert [row.picks for row in relogio_lives.with_picks(rows, folder)] == [("?",) * 5, (), ("ASH", "", "", "", "")]


def test_an_error_in_the_clocks_already_read_is_said(tmp_path, monkeypatch, caplog, no_box_read):
    folder = put(tmp_path, GRID)
    assert _moments(folder)[1] == oficial.CLOCK_NOT_YET and not _said(caplog)        # (o botão não passou: não é erro)
    (folder / readings.FILE).write_bytes(b"estragado")
    assert _moments(folder)[1] == oficial.CLOCK_NOT_YET
    said = _said(caplog)
    assert GRID in said and "hora das kills" in said and "BadGzipFile" in said and said.count("Atenção") == 1


def test_a_missing_file_is_called_missing(tmp_path, caplog):
    """A pasta sem as leituras, depois de o botão passar: não é "erro do programa", e o registro diz que arquivo falta."""
    folder = put(tmp_path, GRID)
    relogio_lives.make(tmp_path)
    caplog.clear()
    (folder / readings.FILE).unlink()
    assert _moments(folder)[1] == oficial.CLOCK_NOT_YET
    said = _said(caplog)
    assert f"Falta um arquivo na pasta dela ({readings.FILE})" in said and "erro do programa" not in said


def test_who_asked_to_stop_is_not_an_error(tmp_path, monkeypatch, caplog):
    folder = put(tmp_path, GRID)

    def stop(*_, **__):
        raise relogio_lives.Stopped

    monkeypatch.setattr(relogio_lives, "_names", stop)
    rows = report.read_sheet(folder / "planilha.xlsx")
    rows = [r._replace(moments=(relogio_lives.Moment("Kason", "kill", "1:17", None, "x", "?"),)) for r in rows]
    with pytest.raises(relogio_lives.Stopped):
        relogio_lives.named(rows, folder)
    assert not _said(caplog)


def test_broken_photos_are_said(tmp_path, monkeypatch, caplog):
    folder = put(tmp_path, ONE)
    (folder / "caixa_preta.zip").unlink()
    monkeypatch.setattr(readings, "load_kill_crops", _boom)
    assert not relogio_lives.can_read(folder) and "RuntimeError" in _said(caplog)
    assert relogio_lives.make(tmp_path).saved
    said = _said(caplog)
    assert ONE in said and "as fotos do kill feed dela não abriram" in said and "RuntimeError" in said
    (folder / readings.FILE).unlink()
    caplog.clear()
    assert not relogio_lives.can_read(folder) and not _said(caplog)                  # (sem as leituras: não é erro)


def test_a_broken_clock_file_is_said_and_not_only_asked_to_click_again(tmp_path, monkeypatch, caplog):
    """O relogio.json que se estragou: o registro diz que foi ele, e o que fazer com e sem a caixa-preta."""
    folder = put(tmp_path, GRID)
    file = folder / relogio_lives.SPANS_FILE
    rows = report.read_sheet(folder / report.SHEET_FILE)
    assert relogio_lives.kept(rows, folder) is None and "corrompido" not in caplog.text      # (ele nunca existiu)
    for text in ('{"leitor": 1, "trech', "[]", '{"leitor": 1}'):
        caplog.clear()
        file.write_text(text, encoding="utf-8")
        assert relogio_lives.kept(rows, folder) is None
        assert "relogio.json" in caplog.text and "está corrompido" in caplog.text and "Clique de novo no botão" in caplog.text, text
    caplog.clear()
    file.write_text('{"leitor": 0, "trechos": []}', encoding="utf-8")                         # (o de uma leitura antiga não é erro)
    assert relogio_lives.kept(rows, folder) is None and "corrompido" not in caplog.text
    file.write_text("{", encoding="utf-8")
    (folder / "caixa_preta.zip").unlink()
    assert relogio_lives.kept(rows, folder) is None and "só rodando o vídeo de novo" in caplog.text
    assert "está corrompido" in relogio_lives.make(tmp_path).text()
    # só preso por outro programa: ele está inteiro, e rodar o vídeo de novo seria à toa
    caplog.clear()
    monkeypatch.setattr(relogio_lives, "_load", lambda _: (_ for _ in ()).throw(PermissionError("preso")))
    assert relogio_lives.kept(rows, folder) is None
    assert "Feche o programa" in caplog.text and "corrompido" not in caplog.text and "rodando o vídeo" not in caplog.text
