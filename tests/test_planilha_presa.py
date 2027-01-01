"""A planilha.xlsx (ou o alertas.json) presa por outro programa na hora de gravar: o aviso sai no registro, e a pasta nunca é enviada com
a análise anterior como se fosse a de agora. No Windows o arquivo é preso de verdade, como o Excel faz."""

import os
import sys
import zipfile
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from test_answers import _maps

from r6rounds import conferencia, ia_feed, oficial, report, veredito
from r6rounds import oficial_envio as E
from r6rounds.job import JobResult, JobSettings, finish_video
from r6rounds.video import VideoSource

OLD, NEW = "WWWWWWLLLLLL", "LLLLLLWWWWWW"
VIDEO = "vs SR - 3_5"


@contextmanager
def held(*paths):
    """Os arquivos abertos em outro programa: dá para ler, e não para gravar nem trocar."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        create = ctypes.WinDLL("kernel32", use_last_error=True).CreateFileW
        create.restype, create.argtypes = wintypes.HANDLE, [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                                            wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        close = ctypes.WinDLL("kernel32").CloseHandle
        close.argtypes = [wintypes.HANDLE]
        handles = [create(str(p), 0xC0000000, 1, None, 3, 0x80, None) for p in paths]      # (ler e gravar; os outros só leem)
        assert all(h and h != wintypes.HANDLE(-1).value for h in handles)
        try:
            yield
        finally:
            for h in handles:
                close(h)
        return
    busy = {str(p) for p in paths}
    real_zip, real_replace, real_unlink = zipfile.ZipFile, os.replace, report.Path.unlink

    def refuse(path):
        if str(path) in busy:
            raise PermissionError(13, "em uso", str(path))

    def zip_file(path, mode="r", *a, **k):
        if mode != "r":
            refuse(path)
        return real_zip(path, mode, *a, **k)

    with pytest.MonkeyPatch.context() as m:
        m.setattr(zipfile, "ZipFile", zip_file)
        m.setattr(os, "replace", lambda a, b: (refuse(a), refuse(b), real_replace(a, b))[2])
        m.setattr(report.Path, "unlink", lambda self, missing_ok=False: (refuse(self), real_unlink(self, missing_ok))[1])
        yield


def run(root, results):
    """A análise da live, gravada na pasta dela."""
    maps, source = _maps((results, "Bank")), VideoSource(path=root / "v.mp4", title="vs SR - 3/5", date="2027-03-05")
    return JobResult(source, maps, report.write_outputs(source, maps, root / VIDEO))


def results(sheet):
    return "".join(row.result for row in report.read_sheet(sheet))


def sent(root):
    """O que o envio da pasta levaria: os resultados, e os problemas."""
    outs = [item.out for item in E.folder_items(root)]
    return ["".join(r.result for r in out.rounds) for out in outs if not out.problem], [out.problem for out in outs if out.problem]


@pytest.fixture
def stuck(tmp_path):
    """A live rodada de novo com a planilha da análise anterior aberta no Excel."""
    run(tmp_path, OLD)
    folder = tmp_path / VIDEO
    with held(folder / report.SHEET_FILE):
        run(tmp_path, NEW)
        yield folder


def test_the_sheet_open_in_excel_is_said_and_the_old_one_is_never_sent(stuck, caplog):
    assert results(stuck / report.SHEET_FILE) == OLD and results(stuck / report.NEW_SHEET_FILE) == NEW
    said = [r.getMessage() for r in caplog.get_records("setup")]
    assert len(said) == 1 and VIDEO in said[0] and "Feche o Excel" in said[0] and "análise anterior" in said[0]
    good, problems = sent(stuck.parent)
    assert good == [] and len(problems) == 1 and "ainda não é a da última análise" in problems[0] and "Feche o Excel" in problems[0]
    assert [m.problem for m in oficial.maps_from_folder(stuck.parent)] == problems
    # a planilha geral e a IA já usam a desta análise
    assert "".join(r.result for r in report.combined_rows(stuck.parent)) == NEW
    assert report.current_sheet(stuck).name == report.NEW_SHEET_FILE


def test_once_excel_is_closed_the_new_one_takes_its_place(tmp_path):
    run(tmp_path, OLD)
    folder = tmp_path / VIDEO
    with held(folder / report.SHEET_FILE):
        run(tmp_path, NEW)
        before = ia_feed._quando(folder)
    good, problems = sent(tmp_path)
    assert good == [NEW] and problems == [] and not (folder / report.NEW_SHEET_FILE).exists()
    assert ia_feed._quando(folder) == before                      # (a troca não parece uma análise nova para a IA)


def test_the_next_analysis_clears_the_wait(tmp_path):
    run(tmp_path, OLD)
    with held(tmp_path / VIDEO / report.SHEET_FILE):
        run(tmp_path, NEW)
    run(tmp_path, OLD)
    assert sent(tmp_path) == ([OLD], []) and not (tmp_path / VIDEO / report.NEW_SHEET_FILE).exists()


def test_what_he_saved_after_the_analysis_is_not_thrown_away(tmp_path):
    """Ele salvou no Excel a planilha antiga, depois da análise nova: o programa não escolhe por ele."""
    run(tmp_path, OLD)
    folder = tmp_path / VIDEO
    with held(folder / report.SHEET_FILE):
        run(tmp_path, NEW)
    later = (folder / report.NEW_SHEET_FILE).stat().st_mtime + 60
    os.utime(folder / report.SHEET_FILE, (later, later))
    good, problems = sent(tmp_path)
    assert good == [] and "foi salva depois da última análise" in problems[0]
    assert results(folder / report.SHEET_FILE) == OLD and results(folder / report.NEW_SHEET_FILE) == NEW
    (folder / report.SHEET_FILE).unlink()                          # (o que o aviso manda fazer, com a nova ainda aberta)
    with held(folder / report.NEW_SHEET_FILE):
        good, problems = sent(tmp_path)
        assert good == [] and len(problems) == 1                   # (a live não some do envio)
    assert sent(tmp_path) == ([NEW], [])


def test_when_not_even_the_new_one_is_written(tmp_path, monkeypatch, caplog):
    run(tmp_path, OLD)
    folder = tmp_path / VIDEO
    with monkeypatch.context() as m:
        m.setattr(report, "_save_xlsx", lambda *_: (_ for _ in ()).throw(OSError(28, "sem espaço")))
        run(tmp_path, NEW)
    assert "rode a live de novo" in caplog.text
    good, problems = sent(tmp_path)
    assert good == [] and "Rode a live de novo" in problems[0]
    assert report.combined_rows(tmp_path) == [] and report.current_sheet(folder) is None      # (nem na geral, nem na IA, nem no botão)
    with pytest.raises(OSError):
        ia_feed.da_pasta(folder)
    (folder / report.SHEET_FILE).unlink()
    assert sent(tmp_path) == (good, problems)                      # (a 1ª análise da live, com o disco cheio: também é dita)
    run(tmp_path, NEW)
    assert sent(tmp_path) == ([NEW], []) and not (folder / report.STALE_FILE).exists()


def test_the_other_lives_of_the_folder_still_go(stuck):
    source = VideoSource(path=stuck / "v.mp4", title="vs TL - 3/6", date="2027-03-06")
    report.write_outputs(source, _maps((OLD, "Bank")), stuck.parent / "outra")
    good, problems = sent(stuck.parent)
    assert good == [OLD] and len(problems) == 1


def test_the_answers_column_never_makes_a_second_sheet(tmp_path):
    """Só faltaria a coluna Gabarito: a planilha da pasta já é a desta análise, e o aviso continua o de sempre."""
    result = run(tmp_path, OLD)
    result.checks, said = [object()], []
    with pytest.MonkeyPatch.context() as m, held(tmp_path / VIDEO / report.SHEET_FILE):
        m.setattr("r6rounds.job.check_answers", lambda *_a, **_k: (None, None, None))
        m.setattr(report, "sheet_rows", lambda *a, real=report.sheet_rows, **k: real(a[0], a[1]))
        finish_video(result, JobSettings(output_dir=tmp_path), log=said.append)
    assert any("sem a coluna Gabarito" in x for x in said) and not (tmp_path / VIDEO / report.NEW_SHEET_FILE).exists()


def test_alerts_that_were_not_written_are_said_and_the_folder_asks_first(tmp_path, caplog):
    run(tmp_path, OLD)
    folder = tmp_path / VIDEO
    before = (folder / conferencia.ARQUIVO).read_bytes()
    with held(folder / conferencia.ARQUIVO):
        run(tmp_path, NEW)
        assert "não consegui gravar os alertas desta análise" in caplog.text and VIDEO in caplog.text
    assert (folder / conferencia.ARQUIVO).read_bytes() == before
    found = veredito.da_pasta(folder)
    assert conferencia.ler(folder) is None                         # (os de antes não aparecem como se fossem os de agora)
    assert not found.pode() and "não foi gravado" in found.nao_conferido()
    assert VIDEO in veredito.pergunta_da_pasta([(folder, ())])
    # a IA que tenta de novo mais tarde não faz os alertas antigos passarem pelos de agora
    ia_feed.de_uma_pasta(folder, SimpleNamespace(quedas=0, gasto=0.0), log=lambda *_: None)
    assert (folder / conferencia.ARQUIVO).read_bytes() == before and not veredito.da_pasta(folder).pode()
    run(tmp_path, NEW)
    assert "não foi gravado" not in veredito.da_pasta(folder).nao_conferido()


def test_without_any_alerts_file_the_folder_asks_too(tmp_path, monkeypatch):
    monkeypatch.setattr(conferencia, "gravar", lambda *_a, **_k: (_ for _ in ()).throw(PermissionError(13, "em uso")))
    run(tmp_path, OLD)
    assert not (tmp_path / VIDEO / conferencia.ARQUIVO).exists() and not veredito.da_pasta(tmp_path / VIDEO).pode()


def test_an_older_new_sheet_left_open_never_counts_again(tmp_path):
    """A planilha_nova.xlsx de uma análise ficou aberta no Excel, e a análise seguinte gravou a planilha.xlsx: vale esta."""
    run(tmp_path, OLD)
    folder = tmp_path / VIDEO
    with held(folder / report.SHEET_FILE):
        run(tmp_path, NEW)
    with held(folder / report.NEW_SHEET_FILE):
        run(tmp_path, OLD)
    assert (folder / report.NEW_SHEET_FILE).exists()
    assert report.current_sheet(folder).name == report.SHEET_FILE and sent(tmp_path) == ([OLD], [])
    assert "".join(r.result for r in report.combined_rows(tmp_path)) == OLD


def test_the_second_writing_of_the_same_analysis_does_not_lie(tmp_path, caplog):
    """Com a IA ligada a pasta é gravada duas vezes: a 2ª não chama de "análise anterior" a planilha que a 1ª acabou de gravar."""
    result = run(tmp_path, OLD)
    folder = tmp_path / VIDEO
    with held(folder / report.SHEET_FILE):
        report.write_outputs(result.source, result.maps, folder, same_run=True)
    assert "já é a desta análise" in caplog.text and "análise anterior" not in caplog.text and sent(tmp_path) == ([OLD], [])
    # a planilha aberta desde antes, e a nova aberta durante a IA: a da 1ª gravação continua valendo
    caplog.clear()
    with held(folder / report.SHEET_FILE):
        again = run(tmp_path, NEW)
        with held(folder / report.NEW_SHEET_FILE):
            report.write_outputs(again.source, again.maps, folder, same_run=True)
    assert caplog.text.count("análise anterior") == 1 and "rode a live de novo" not in caplog.text
    assert sent(tmp_path) == ([NEW], [])
