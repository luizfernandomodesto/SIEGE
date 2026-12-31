"""O teste numa CÓPIA da planilha e a volta para a oficial (0.17.67): nada feito numa mexe na outra."""
import pytest
from test_gui_oficial import app, pump, record  # noqa: F401
from test_oficial_desfazer import look, ours, world
from test_oficial_rede import KEY, URL, needs_node
from r6rounds import gui_oficial, oficial_rede
from r6rounds import oficial_desfazer as U
from r6rounds import oficial_envio as E
pytestmark = needs_node
COPIA_URL = URL.replace("/exec", "copia/exec")
COPIA = "https://docs.google.com/spreadsheets/d/copia_de_mentira_0123456789abcdef/edit"
OFICIAL = "https://docs.google.com/spreadsheets/d/oficial_de_mentira_0123456789abcd/edit"


@pytest.fixture
def dois(app, monkeypatch, tmp_path):                                            # noqa: F811
    oficial, copia = world(), world()
    monkeypatch.setattr(oficial_rede, "_post", lambda url, body, t: (copia if url == COPIA_URL else oficial)(url, body, t))
    monkeypatch.setattr(U, "PAUSE_S", 0)
    lives = tmp_path / "lives"
    lives.mkdir()
    monkeypatch.setattr(app, "results_folder", lambda: lives)
    monkeypatch.setattr(gui_oficial.messagebox, "askyesno", lambda *a, **kw: True)
    return app, oficial, copia, lives


def liga(qual):
    oficial_rede.save_settings(*((COPIA_URL, KEY, COPIA) if qual == "copia" else (URL, KEY, OFICIAL)))


def envia(app, lives, key="video"):  # noqa: F811
    m = ours()
    (lives / m.video).mkdir(exist_ok=True)
    app.oficial._open(key, "vs Five Fears", lambda say: [E.Item(m, lives / m.video, True)])
    pump(app)
    w = app.oficial.windows[key]
    record(app, w)
    return w


def test_janela_desfazer_aberta_apaga_a_oficial(dois):
    """Lista aberta com a cópia; liga a oficial; envia a mesma live para a oficial; 'Desfazer o escolhido' (o envio da cópia)."""
    app, oficial, copia, lives = dois  # noqa: F811
    liga("copia")
    envia(app, lives)
    app.oficial.undo()
    pump(app)
    janela = app.oficial.windows["desfazer"]
    assert len(janela.sends) == 1
    liga("oficial")
    envia(app, lives)
    of, co = look(oficial), look(copia)
    janela.undo_button.invoke()
    pump(app)
    assert look(oficial) == of and look(copia) == co, "o envio da CÓPIA foi desfeito na OFICIAL"
    assert "outra planilha" in janela.trouble.cget("text")


def test_desfazer_este_envio_da_janela_da_copia(dois):
    app, oficial, copia, lives = dois  # noqa: F811
    liga("copia")
    velha = envia(app, lives, "pasta")
    liga("oficial")
    envia(app, lives, "video")
    of = look(oficial)
    velha.undo_button.invoke()
    pump(app)
    assert look(oficial) == of, "o 'Desfazer este envio' da CÓPIA apagou a OFICIAL"


def test_tentar_de_novo(dois):
    """Só para saber: o 'Gravar' da prévia da cópia, com a oficial já ligada, grava onde?"""
    app, oficial, copia, lives = dois  # noqa: F811
    liga("copia")
    m = ours()
    (lives / m.video).mkdir(exist_ok=True)
    app.oficial._open("video", "vs Five Fears", lambda say: [E.Item(m, lives / m.video, True)])
    pump(app)
    liga("oficial")
    of = look(oficial)
    record(app, app.oficial.windows["video"])
    assert look(oficial) == of


def test_caminho_normal(dois):
    """Sem janela velha aberta: a lista da oficial não mostra o envio da cópia, e desfazer a oficial não toca na cópia."""
    app, oficial, copia, lives = dois  # noqa: F811
    vazio = look(oficial)
    liga("copia")
    envia(app, lives)
    for w in list(app.oficial.windows.values()):
        w.close()
    liga("oficial")
    app.oficial.undo()
    pump(app)
    j = app.oficial.windows["desfazer"]
    assert not j.sends
    j.close()
    envia(app, lives)
    co = look(copia)
    app.oficial.undo()
    pump(app)
    j = app.oficial.windows["desfazer"]
    assert len(j.sends) == 1
    j.undo_button.invoke()
    pump(app)
    assert look(oficial) == vazio and look(copia) == co


def test_a_previa_diz_em_qual_planilha_vai(dois):
    app, oficial, copia, lives = dois  # noqa: F811
    copia.sheet["titulo"] = "Cópia de teste"
    liga("copia")
    m = ours()
    (lives / m.video).mkdir(exist_ok=True)
    app.oficial._open("video", "vs Five Fears", lambda say: [E.Item(m, lives / m.video, True)])
    pump(app)
    assert 'Planilha: "Cópia de teste".' in app.oficial.windows["video"].head.cget("text")
