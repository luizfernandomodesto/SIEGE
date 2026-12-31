"""O config.json do programa (0.17.67): uma leitura que falha nunca pode apagar o que ele já escolheu."""

from __future__ import annotations

import io
import json
import threading

import pytest

from r6rounds import configuracao, gui, oficial_rede

URL = "https://script.google.com/macros/s/AKfycb_endereco_de_mentira/exec"
KEY = "chave_de_mentira_0123456789_abcdefghijkl"
SHEET = "https://docs.google.com/spreadsheets/d/planilha_de_mentira_0123456789_abcdefghijklm/edit"


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    folder = tmp_path / "R6 Rounds"
    folder.mkdir()
    return folder


@pytest.fixture
def held(monkeypatch):
    """Os nomes dos arquivos que outro programa está segurando (o antivírus, no Windows): não abrem para ler."""
    names: set[str] = set()
    real = io.open

    def fake(file, mode="r", *args, **kwargs):
        if "r" in mode and str(file).replace("\\", "/").rsplit("/", 1)[-1] in names:
            raise PermissionError(13, "em uso por outro programa")
        return real(file, mode, *args, **kwargs)

    monkeypatch.setattr(io, "open", fake)
    return names


def on_disk(folder, name="config.json") -> dict:
    return json.loads((folder / name).read_text(encoding="utf-8"))


def connected(folder) -> dict:
    data = {"answers_files": ["C:/gabarito.xlsx"], "github_token": "inventado",
            "oficial": {"url": URL, "chave": KEY, "link": SHEET}}
    (folder / "config.json").write_text(json.dumps(data), encoding="utf-8")
    return data


def test_a_read_that_fails_does_not_wipe_the_connection(folder, held):
    """O defeito da 0.17.66: a leitura falhava uma vez, e a gravação seguinte deixava só {"dark_mode": True}."""
    data = connected(folder)
    held.add("config.json")
    gui._save_config({"dark_mode": True})
    held.clear()
    assert {k: on_disk(folder).get(k) for k in data} == data


def test_a_power_cut_in_the_middle_of_a_write_does_not_wipe_the_connection(folder):
    """O arquivo ficou pela metade: a cópia traz tudo de volta."""
    connected(folder)
    gui._save_config({"dark_mode": True})
    (folder / "config.json").write_text('{"answers_files": ["C:/gab', encoding="utf-8")
    assert oficial_rede.load_settings().key == KEY
    gui._save_config({"dark_mode": False})
    now = on_disk(folder)
    assert now["oficial"]["chave"] == KEY and now["github_token"] == "inventado" and now["dark_mode"] is False


def test_two_threads_do_not_erase_each_other(folder):
    connected(folder)

    def many(name):
        for n in range(25):
            gui._save_config({f"{name}{n}": n})

    threads = [threading.Thread(target=many, args=(name,)) for name in "abcd"]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    now = on_disk(folder)
    assert not [f"{name}{n}" for name in "abcd" for n in range(25) if now.get(f"{name}{n}") != n]
    assert now["oficial"]["chave"] == KEY


def test_what_the_file_has_while_it_does_not_open(folder, held):
    """Preso: a cópia mostra o que ele tem, nada é gravado, e quem gravou fica sabendo."""
    data = connected(folder)
    assert configuracao.preparar() == (data, configuracao.CERTO) and on_disk(folder, "config.json.bak") == data
    held.add("config.json")
    assert configuracao.abrir() == (data, configuracao.PRESO) and oficial_rede.configured()
    assert gui._save_config({"dark_mode": True}) is False
    with pytest.raises(OSError) as err:
        oficial_rede.save_settings(URL.replace("mentira", "outra_mentira"), KEY, SHEET)
    assert KEY not in str(err.value) and URL not in str(err.value)
    held.add("config.json.bak")                                       # os dois presos: vale o que o programa já tinha lido
    assert configuracao.abrir() == (data, configuracao.PRESO)
    held.clear()
    assert on_disk(folder) == data and gui._save_config({"dark_mode": True}) is True
    assert on_disk(folder) == on_disk(folder, "config.json.bak") == {**data, "dark_mode": True}


def test_a_damaged_file_is_kept_aside_and_the_copy_comes_back(folder, held):
    data = connected(folder)
    configuracao.preparar()
    for bad in (b"", b"\x00" * 40, b'{"oficial": {"url', b"[1, 2]", b"\xff\xfe{", b"[" * 100_000):
        (folder / "config.json").write_bytes(bad)
        assert configuracao.abrir() == (data, configuracao.DA_COPIA)
        assert configuracao.preparar() == (data, configuracao.DA_COPIA)         # ... e o arquivo fica bom de novo
        assert on_disk(folder) == data and (folder / "config_estragado.json").read_bytes() == bad
    (folder / "config.json").unlink()                                            # sumiu (o antivírus tirou)
    assert configuracao.preparar() == (data, configuracao.DA_COPIA) and on_disk(folder) == data
    (folder / "config.json").write_bytes(b"")                                    # estragado e com a cópia presa: não grava
    held.add("config.json.bak")
    assert gui._save_config({"dark_mode": True}) is False and (folder / "config.json").read_bytes() == b""
    held.clear()
    (folder / "config.json.bak").write_bytes(b"")                                # nada presta: começa de novo, e guarda o estragado
    (folder / "config.json").write_bytes(b"resto do arquivo")
    assert configuracao.abrir() == ({}, configuracao.PERDIDO)
    assert gui._save_config({"dark_mode": True}) and on_disk(folder) == {"dark_mode": True}
    assert (folder / "config_estragado.json").read_bytes() == b"resto do arquivo"


def test_a_write_that_fails_leaves_everything_as_it_was(folder, monkeypatch):
    data = connected(folder)
    monkeypatch.setattr(configuracao, "ESPERA_S", 0)
    real, refused = configuracao.os.replace, []

    def replace(source, target):
        if str(target).endswith("config.json") and len(refused) < limit:
            refused.append(target)
            raise PermissionError(13, "em uso")
        return real(source, target)

    monkeypatch.setattr(configuracao.os, "replace", replace)
    limit = 99
    assert gui._save_config({"dark_mode": True}) is False and on_disk(folder) == data
    assert sorted(p.name for p in folder.iterdir()) == ["config.json"]           # nem o arquivo à parte fica (ele tem a chave)
    refused.clear()
    limit = 2                                                                    # segurado só por um instante: insiste
    assert gui._save_config({"dark_mode": True}) is True and on_disk(folder)["dark_mode"] is True
    assert not list(folder.glob("*.tmp"))


def test_an_ordinary_config_still_opens(folder):
    assert configuracao.abrir() == ({}, configuracao.CERTO)                      # a primeira vez: nada guardado
    configuracao.preparar()
    assert not list(folder.iterdir())
    (folder / "config.json").write_bytes('\ufeff{"answers_file": "C:/a.xlsx"}'.encode("utf-8"))      # salvo pelo Bloco de Notas
    assert configuracao.abrir() == ({"answers_file": "C:/a.xlsx"}, configuracao.CERTO)


@pytest.fixture
def root(tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")
    monkeypatch.chdir(tmp_path)
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("sem tela")
    yield root
    root.destroy()


def test_a_config_held_only_at_the_start_does_not_wipe_the_answer_sheets(folder, held, root, tmp_path):
    """O programa abriu com o arquivo preso (e sem cópia, como em quem vem da 0.17.66): a lista de gabaritos aparecia vazia, e
    pôr uma planilha gravava só ela por cima das outras."""
    data = {**connected(folder), "dark_mode": True, "kills": False}
    (folder / "config.json").write_text(json.dumps(data), encoding="utf-8")
    held.add("config.json")
    app = gui.build(root)
    app.poll()
    assert app.answers_files == [] and "config.json" in app.log_box.get("1.0", "end")
    app.set_answers(["C:/nova.xlsx"])                                  # ainda preso: fica na janela, sem gravar
    held.clear()
    assert on_disk(folder) == data and app.answers_files == ["C:/nova.xlsx"]
    app.set_answers([*app.answers_files, "C:/outra.xlsx"])
    wanted = ["C:/gabarito.xlsx", "C:/nova.xlsx", "C:/outra.xlsx"]
    assert app.answers_files == wanted and on_disk(folder)["answers_files"] == wanted
    assert app.dark and app.kills.get() is False and on_disk(folder)["oficial"]["chave"] == KEY
    app.set_answers([])                                                # daqui em diante, tirar todas tira todas
    assert app.answers_files == [] and on_disk(folder)["answers_files"] == []


def test_a_config_held_at_the_start_comes_back_by_itself(folder, held, root):
    data = connected(folder)
    held.add("config.json")
    app = gui.build(root)
    app._config_later()
    assert app.config_held and app.answers_files == []
    held.clear()
    app._config_later()
    assert not app.config_held and app.answers_files == data["answers_files"] and on_disk(folder)["oficial"] == data["oficial"]
    app.poll()
    assert KEY not in app.log_box.get("1.0", "end")


def test_the_old_copy_never_brings_back_the_sheet_of_before(folder, held, monkeypatch):
    """Trocou de planilha e a cópia não pôde ser gravada; depois o arquivo ficou preso: vale a planilha nova, não a da cópia."""
    new = SHEET.replace("planilha", "outra")
    oficial_rede.save_settings(URL, KEY, SHEET)
    change = configuracao._trocar

    def refused(path, data):
        if path.name == configuracao.COPIA:
            raise PermissionError
        change(path, data)
    monkeypatch.setattr(configuracao, "_trocar", refused)
    oficial_rede.save_settings(URL, KEY, new)
    assert not (folder / configuracao.COPIA).exists()
    held.add(configuracao.ARQUIVO)
    assert oficial_rede.load_settings().link == new


def test_the_copy_written_by_another_program_is_worth_more_than_the_last_read(folder, held):
    """Dois programas abertos: o outro trocou de planilha, e aqui o arquivo ficou preso. A cópia nova é a certa."""
    path = str(folder / configuracao.ARQUIVO)
    new = SHEET.replace("planilha", "outra")
    oficial_rede.save_settings(URL, KEY, SHEET)
    mine = configuracao._ultima[path], configuracao._copia_vista[path] - 1
    oficial_rede.save_settings(URL, KEY, new)
    configuracao._ultima[path], configuracao._copia_vista[path] = mine
    held.add(configuracao.ARQUIVO)
    assert oficial_rede.load_settings().link == new
