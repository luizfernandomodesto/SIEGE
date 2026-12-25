"""Abertura do programa instalado (packaging/app.py).

Logo depois de atualizar, o programa às vezes não abria: "DLL load failed while
importing _multiarray_umath: O arquivo já está sendo usado por outro processo"
(erro.txt de 5/12). No CI o mesmo erro no autoteste abria a janela de erro, que
ninguém fechava, e o teste da atualização ficava parado até estourar o tempo.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parent.parent / "packaging" / "app.py"
DLL_IN_USE = ("DLL load failed while importing _multiarray_umath: "
              "O arquivo já está sendo usado por outro processo.")


@pytest.fixture
def app(monkeypatch, tmp_path):
    spec = importlib.util.spec_from_file_location("r6rounds_app_entry", APP)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module.time, "sleep", lambda _s: None)
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.delenv(module.RETRY_ENV, raising=False)
    return module


def _numpy_error() -> ImportError:
    """Como o numpy encadeia o erro da DLL presa (erro.txt do analista)."""
    try:
        try:
            raise ImportError(DLL_IN_USE)
        except ImportError as exc:
            raise ImportError("IMPORTANT: PLEASE READ THIS ...\n\nOriginal error was: " + DLL_IN_USE) from exc
    except ImportError as exc:
        return exc


def test_dll_in_use_is_recognised(app):
    assert app.file_in_use(_numpy_error())
    plain = OSError("preso")
    plain.winerror = 32
    assert app.file_in_use(plain)
    assert not app.file_in_use(ImportError("No module named 'foo'"))


def _break_import(monkeypatch, module_name, error):
    class Broken:
        def find_spec(self, name, path=None, target=None):
            if name == module_name:
                raise error
            return None

    monkeypatch.delitem(sys.modules, module_name, raising=False)
    monkeypatch.setattr(sys, "meta_path", [Broken(), *sys.meta_path])


def test_installed_program_opens_again_when_a_dll_is_in_use(app, monkeypatch):
    _break_import(monkeypatch, "r6rounds.selftest", _numpy_error())
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "argv", ["R6Rounds.exe", "--selftest", "x.txt"])
    calls = []
    monkeypatch.setattr(app.subprocess, "call", lambda cmd, env: calls.append((cmd, env)) or 0)
    assert app.main() == 0
    [(cmd, env)] = calls
    assert cmd == [sys.executable, "--selftest", "x.txt"]
    assert env[app.RETRY_ENV] == "1"


def test_gives_up_after_the_retries(app, monkeypatch):
    _break_import(monkeypatch, "r6rounds.selftest", _numpy_error())
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "argv", ["R6Rounds.exe", "--selftest"])
    monkeypatch.setenv(app.RETRY_ENV, str(app.RETRIES))
    monkeypatch.setattr(app.subprocess, "call", lambda *a, **k: pytest.fail("não devia abrir de novo"))
    with pytest.raises(ImportError):
        app.main()


def test_other_errors_do_not_open_again(app, monkeypatch):
    _break_import(monkeypatch, "r6rounds.selftest", ImportError("No module named 'cv2'"))
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "argv", ["R6Rounds.exe", "--selftest"])
    monkeypatch.setattr(app.subprocess, "call", lambda *a, **k: pytest.fail("não devia abrir de novo"))
    with pytest.raises(ImportError):
        app.main()


def test_selftest_crash_writes_the_report_and_never_opens_a_window(app, monkeypatch, tmp_path):
    import types

    fake_tk = types.ModuleType("tkinter")
    fake_tk.Tk = lambda *a, **k: pytest.fail("abriu janela no autoteste")
    fake_tk.messagebox = types.SimpleNamespace(showerror=lambda *a, **k: pytest.fail("abriu janela no autoteste"))
    monkeypatch.setitem(sys.modules, "tkinter", fake_tk)
    monkeypatch.setitem(sys.modules, "tkinter.messagebox", fake_tk.messagebox)
    report = tmp_path / "selftest.txt"
    try:
        raise _numpy_error()
    except ImportError:
        assert app.crash(["--selftest", str(report)]) == 1
    assert "sendo usado por outro processo" in report.read_text(encoding="utf-8")
    assert (tmp_path / "R6 Rounds" / "erro.txt").exists()


@pytest.mark.parametrize("module, file, cached", [
    ("feedletras", "LETTERS_FILE", "letters"), ("feedgrafia", "ENGLISH_FILE", "_trigrams"), ("na_acao", "MOLDS_FILE", "molds")])
def test_selftest_misses_the_files_of_the_enemy_names(monkeypatch, tmp_path, module, file, cached):
    """Sem um desenho no pacote a análise segue e tudo sai "?" calado: quem tem que barrar a versão é o autoteste do instalador."""
    from r6rounds import feedgrafia, selftest

    assert "65 letras do feed" in selftest.enemy_names()
    owner = importlib.import_module(f"r6rounds.{module}")
    monkeypatch.setattr(owner, file, tmp_path / "falta.npz")
    getattr(owner, cached).cache_clear()
    feedgrafia.english.cache_clear()
    try:
        with pytest.raises(FileNotFoundError):
            selftest.enemy_names()
    finally:
        getattr(owner, cached).cache_clear()


def test_selftest_checks_the_enemy_names():
    from r6rounds import selftest

    assert 'check("nome do adversário e personagens", enemy_names)' in Path(selftest.__file__).read_text(encoding="utf-8")
