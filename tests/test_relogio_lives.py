"""O relógio das kills das lives já rodadas (``relogio_lives``): a planilha do conjunto, feita da caixa-preta de cada live.

As duas lives de ``tests/data`` são trechos de verdade, com as leituras, a planilha e a caixa-preta (só o ``feed.mkv``) que o
programa gravou: DZ 12/10 Kafe rounds 7 e 8 (grade) e CAG 12/4 Villa round 1 (uma tela só). Os horários conferidos são os da
tela, vistos no vídeo."""

from __future__ import annotations

import gzip
import hashlib
import json
import re
import shutil
import zipfile
from pathlib import Path

import pytest

from r6rounds import cli, readings, relogio, relogio_lives, report, video
from r6rounds.answers import read_tables

DATA = Path(__file__).parent / "data"
GRID, ONE = "DZ 12 10 Kafe", "CAG 12 4 Villa"
FILES = {GRID: "relogio_live_grade.zip", ONE: "relogio_live_unica.zip"}
# (jogador, evento, o que a tela marcava)
SEEN = {GRID: [("Hotancold", "Kill", "2:11"), ("Atom", "Kill", "2:01"), ("Spiritz", "Kill", "1:35"), ("Hotancold", "Kill", "1:06"),
               ("Atom", "Kill", "1:05")],
        ONE: [("Kason", "Kill", "1:17"), ("Kason", "Morreu", "1:16"), ("Hotancold", "Kill", "1:15"), ("Hotancold", "Morreu", "1:00"),
              ("GMZ", "Kill", "0:27"), ("GMZ", "Kill", "0:26"), ("Spiritz", "Kill", "0:24")]}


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
    return [(row + [""] * 10)[:10] for row in first[1:]]


def clocks(path: Path, opponent: str, no: int) -> list[tuple[str, str, str]]:
    return [(r[6], r[7], r[8]) for r in table(path) if r[1] == opponent and r[3] == str(no)]


def seconds(clock: str) -> int:
    return int(clock[:-3]) * 60 + int(clock[-2:])


def near(got, seen) -> None:
    """Os mesmos eventos, na mesma ordem, cada um a até 1 s do que a tela marcava."""
    assert [x[:2] for x in got] == [x[:2] for x in seen]
    assert all(abs(seconds(a[2]) - seconds(b[2])) <= 1 for a, b in zip(got, seen)), (got, seen)


def prints(folder: Path) -> dict[str, str]:
    return {str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.rglob("*") if p.is_file()}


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
    assert sorted(k for k in after if k not in before) == [f"dezembro_parte_1/{GRID}/relogio.json", f"dezembro_parte_2/{ONE}/relogio.json",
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
    assert kills == [("Kason", "Kill", "1:17"), ("Atom", "Kill", "?"), ("Atom", "Kill", "?")]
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
    assert [r[8] for r in rows].count("1:17") == 1 and [r[9] for r in rows if r[8] == "1:17"] == ["https://www.youtube.com/watch?v=x&t=1s"]
    assert not (folder / relogio_lives.SPANS_FILE).exists()


def test_the_link_opens_a_little_before_the_kill(tmp_path):
    folder = put(tmp_path, ONE)
    folder.rename(tmp_path / "vs_CAG_abcdefghijk")
    csv = tmp_path / "vs_CAG_abcdefghijk" / "rounds.csv"
    csv.write_text(csv.read_text(encoding="utf-8-sig").replace(";57;;", ";57;https://www.youtube.com/watch?v=abcdefghijk&t=57s;"),
                   encoding="utf-8-sig")
    links = [r[9] for r in table(relogio_lives.make(tmp_path).path)]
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
    monkeypatch.setattr(relogio, "from_photos", lambda crops, lines: None)                # leitura sem as fotos
    assert relogio_lives.make(tmp_path).named(relogio_lives.NO_BOX) == [ONE]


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
    # (sem a planilha não há o que mostrar; nas outras, as kills dela saem com "?")
    assert {x[2] for x in clocks(result.path, "DARKZERO", 8)} == (set() if broken == "planilha" else {"?"})


def test_a_box_read_only_in_part_is_read_again_the_next_time(tmp_path, monkeypatch):
    """O ffmpeg que para no meio ou nem abre (sem memória, antivírus): o que saiu não fica guardado como se fosse a live toda."""
    from r6rounds.caixapreta import Box

    folder = put(tmp_path, ONE)
    real, some = Box.frames, [0]
    monkeypatch.setattr(Box, "frames", lambda self, *a: (x for n, x in enumerate(real(self, *a)) if n < some[0]))
    result = relogio_lives.make(tmp_path)
    assert "não deu para completar (OSError: os quadros da caixa-preta não abriram)" in result.text()
    some[0] = 12
    assert relogio_lives.make(tmp_path).named(relogio_lives.BOX) == [ONE] and not (folder / relogio_lives.SPANS_FILE).exists()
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


def test_the_sheet_open_in_excel(tmp_path, monkeypatch):
    put(tmp_path, ONE)

    def locked(*_):
        raise PermissionError(13, "em uso")
    monkeypatch.setattr(report, "write_clock_sheet", locked)
    result = relogio_lives.make(tmp_path)
    assert not result.saved and "ela deve estar aberta no Excel" in result.text() and "Planilha:" not in result.text()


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
