"""Gabarito pelo link do Google Sheets: baixado como .xlsx a cada vídeo, com a última cópia
guardada para quando não houver internet. A planilha continua só conferindo, depois da análise."""

import io
import urllib.error

import pytest
from test_answers import BANK, _maps, _sheet

from r6rounds import answers
from r6rounds.answers import (SheetError, answer_name, fetch_sheet, is_sheet_link, read_answer_file,
                              sheet_export_url)
from r6rounds.video import VideoSource

ID = "1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_-xyZ"
LINK = f"https://docs.google.com/spreadsheets/d/{ID}/edit?gid=0#gid=0"


@pytest.fixture(autouse=True)
def fresh(monkeypatch, tmp_path):
    monkeypatch.setattr(answers, "_fetched", {})
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))


def _xlsx_bytes(tmp_path) -> bytes:
    _sheet(tmp_path / "planilha_google.xlsx")
    return (tmp_path / "planilha_google.xlsx").read_bytes()


class FakeGoogle:
    """O Google de mentira: devolve ``body`` ou levanta ``error``, e conta os downloads."""

    def __init__(self, body=b"", error=None):
        self.body, self.error, self.urls = body, error, []

    def __call__(self, url, timeout):
        self.urls.append(url)
        if self.error:
            raise self.error
        return self.body


def _http(code):
    return urllib.error.HTTPError("https://docs.google.com/x", code, "erro", {}, io.BytesIO(b""))


def test_recognizes_google_sheet_links():
    assert is_sheet_link(LINK) and is_sheet_link(f"  {LINK}  ")
    assert is_sheet_link(f"docs.google.com/spreadsheets/d/{ID}/edit")                  # sem https://
    assert is_sheet_link(f"https://docs.google.com/spreadsheets/u/0/d/{ID}/edit")       # outra conta logada
    assert not is_sheet_link(r"C:\Users\analista\Documents\gabaritos.xlsx")
    assert not is_sheet_link("https://docs.google.com/document/d/1AbCdEfGhIjKlMnOp/edit")   # documento, não planilha
    assert sheet_export_url(LINK) == f"https://docs.google.com/spreadsheets/d/{ID}/export?format=xlsx"
    published = "https://docs.google.com/spreadsheets/d/e/2PACX-1vSabcdefghijklmnop/pubhtml"
    assert sheet_export_url(published) == ("https://docs.google.com/spreadsheets/d/e/2PACX-1vSabcdefghijklmnop/"
                                           "pub?output=xlsx")
    assert answer_name(LINK) == f"planilha do Google (…{ID[-6:]})"
    assert answer_name("/home/analista/gabaritos/bans.xlsx") == "bans.xlsx"


def test_downloads_once_and_reuses_the_copy_for_a_while(tmp_path):
    google = FakeGoogle(_xlsx_bytes(tmp_path))
    cache = tmp_path / "cache"
    path, note = fetch_sheet(LINK, cache_dir=cache, download=google, now=1000.0)
    assert note is None and path.parent == cache and path.read_bytes()[:2] == b"PK"
    assert google.urls == [sheet_export_url(LINK)]
    fetch_sheet(LINK, cache_dir=cache, download=google, now=1000.0 + answers.SHEET_FRESH_S - 1)
    assert len(google.urls) == 1                                  # o mesmo vídeo lê várias vezes: um download
    fetch_sheet(LINK, cache_dir=cache, download=google, now=1000.0 + answers.SHEET_FRESH_S + 1)
    assert len(google.urls) == 2                                  # vídeo seguinte: baixa de novo (atualizada)
    assert not list(cache.glob("*.baixando"))


def test_without_internet_uses_the_last_copy_and_says_so(tmp_path):
    cache = tmp_path / "cache"
    fetch_sheet(LINK, cache_dir=cache, download=FakeGoogle(_xlsx_bytes(tmp_path)), now=0.0)
    offline = FakeGoogle(error=urllib.error.URLError("sem internet"))
    path, note = fetch_sheet(LINK, cache_dir=cache, download=offline, now=10_000.0)
    assert path.exists() and "usando a cópia baixada em" in note and "desatualizada" in note
    with pytest.raises(SheetError, match="não há cópia baixada"):
        fetch_sheet(LINK, cache_dir=tmp_path / "vazia", download=offline, now=0.0)


@pytest.mark.parametrize("google", [FakeGoogle(b"<!DOCTYPE html><html>Fazer login</html>"),
                                    FakeGoogle(error=_http(401)), FakeGoogle(error=_http(403))],
                         ids=["pagina-de-login", "401", "403"])
def test_sheet_not_shared_by_link_is_an_error_even_with_an_old_copy(tmp_path, google):
    """Fechada para quem tem o link: avisa o que fazer, e não segue com a cópia antiga para sempre."""
    cache = tmp_path / "cache"
    fetch_sheet(LINK, cache_dir=cache, download=FakeGoogle(_xlsx_bytes(tmp_path)), now=0.0)
    with pytest.raises(SheetError, match="Qualquer pessoa com o link"):
        fetch_sheet(LINK, cache_dir=cache, download=google, now=10_000.0)


def test_deleted_sheet(tmp_path):
    with pytest.raises(SheetError, match="foi apagada, ou não está compartilhada"):
        fetch_sheet(LINK, cache_dir=tmp_path, download=FakeGoogle(error=_http(404)), now=0.0)


def test_cached_copy_shows_the_kind_without_waiting_for_the_internet(tmp_path, monkeypatch):
    monkeypatch.setattr(answers, "_download", FakeGoogle(_xlsx_bytes(tmp_path)))
    assert read_answer_file(LINK).kind
    monkeypatch.setattr(answers, "_download", FakeGoogle(error=AssertionError("não era para baixar")))
    monkeypatch.setattr(answers, "_fetched", {})                  # janela aberta de novo, outro dia
    assert read_answer_file(LINK, cached=True).kind


def test_link_is_checked_like_a_file_and_stays_out_of_gabarito_txt(tmp_path, monkeypatch):
    from r6rounds.answers import HIT
    from r6rounds.job import JobResult, answers_problem, check_answers
    from r6rounds.report import write_outputs

    monkeypatch.setattr(answers, "_download", FakeGoogle(_xlsx_bytes(tmp_path)))
    found = read_answer_file(f" {LINK} ")
    assert found.path == LINK and found.keys and found.note is None
    maps = _maps((BANK.upper(), "Bank"))
    source = VideoSource(path=tmp_path / "v.mp4", title="faze 5/3", date="2026-05-03")
    out = write_outputs(source, maps, tmp_path / "out")
    result = JobResult(source, maps, out)
    logs = []
    check_answers(result, [LINK], log=logs.append)
    assert result.checks[0].status == HIT and result.answers_error is None
    text = (out / "gabarito.txt").read_text(encoding="utf-8")
    assert answer_name(LINK) in text and ID not in text
    # sem internet no vídeo seguinte: confere com a cópia e avisa no registro
    monkeypatch.setattr(answers, "_download", FakeGoogle(error=urllib.error.URLError("sem internet")))
    monkeypatch.setattr(answers, "_fetched", {})
    check_answers(result, [LINK], log=logs.append)
    assert result.checks[0].status == HIT
    assert any("usando a cópia baixada" in line for line in logs)
    assert "desatualizada" in (out / "gabarito.txt").read_text(encoding="utf-8")
    # fechada para quem tem o link: o motivo aparece na tela, a análise vale do mesmo jeito
    monkeypatch.setattr(answers, "_download", FakeGoogle(b"<html>login</html>"))
    monkeypatch.setattr(answers, "_fetched", {})
    check_answers(result, [LINK], log=logs.append)
    assert "Qualquer pessoa com o link" in result.answers_error
    assert answers_problem(LINK, SheetError("x")) == "x"


def test_window_keeps_google_links_in_the_list(tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    from r6rounds import gui

    monkeypatch.setattr(answers, "_download", FakeGoogle(_xlsx_bytes(tmp_path)))
    shown = []
    monkeypatch.setattr(gui.messagebox, "showerror", lambda *a, **k: shown.append(a))
    monkeypatch.setattr(gui.messagebox, "showwarning", lambda *a, **k: shown.append(a))
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("sem tela")
    try:
        app = gui.build(root)
        monkeypatch.setattr(gui.simpledialog, "askstring", lambda *a, **k: f"  {LINK}  ")
        assert app.pick_sheet_link()
        assert app.answers_files == [LINK] and gui._load_config()["answers_files"] == [LINK]
        _sheet(tmp_path / "bans_local.xlsx")
        assert app.add_answers([str(tmp_path / "bans_local.xlsx")])
        assert app.answers_files == [LINK, str(tmp_path / "bans_local.xlsx")]     # o link não some da lista
        texts = [w.cget("text") for w in app.answers_box.winfo_children() if isinstance(w, gui.ttk.Label)]
        assert texts[0].startswith(answer_name(LINK)) and texts[1].startswith("bans_local.xlsx")
        monkeypatch.setattr(gui.simpledialog, "askstring", lambda *a, **k: "https://example.com/planilha")
        assert not app.pick_sheet_link() and shown and "não é um link" in shown[-1][1]
        assert app.answers_files == [LINK, str(tmp_path / "bans_local.xlsx")]
    finally:
        root.destroy()
