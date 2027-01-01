"""As janelas da planilha oficial, com uma planilha inventada e um script do Google de mentira, na memória.
Sem tela (sem DISPLAY), estes testes são pulados."""

from __future__ import annotations

import threading
import time
from dataclasses import replace

import pytest
from test_oficial import FIVE, OPS, WLS, block, link, map_out, translated, who
from test_oficial_envio import KEY, URL, FakeScript, half_done, of_video, reserved, sent_file, shopify, video_result
from test_oficial_relogio import live, timed

from r6rounds import gui, gui_oficial, oficial_rede, scrim_nova
from r6rounds.oficial import CLOCK_NOT_YET, FRESH, ONLY_FRESH
from r6rounds.oficial_envio import Item
from r6rounds.oficial_relogio import HEADER as CLOCK_TITLES

SHEET = "https://docs.google.com/spreadsheets/d/planilha_de_mentira_0123456789_abcdefghijklm/edit#gid=1"
OTHER = "https://docs.google.com/spreadsheets/d/outra_planilha_de_mentira_9876543210_zyxwvut/edit"


@pytest.fixture
def app(monkeypatch, tmp_path):
    tk = pytest.importorskip("tkinter")
    monkeypatch.setenv("APPDATA", str(tmp_path / "config"))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(gui_oficial.webbrowser, "open", lambda url: opened.append(url))
    opened: list[str] = []
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("sem tela para abrir a janela")
    root.tk.call("tk", "scaling", 96 / 72)            # a letra do Windows a 100%, em qualquer tela
    app = gui.build(root)
    app.opened = opened
    yield app
    # nunca, em nenhum teste: o endereço, a chave ou o link no registro
    try:
        log = app.log_box.get("1.0", "end")
    except tk.TclError:                       # o teste já fechou o programa
        return
    settings = oficial_rede.load_settings()
    assert not [x for x in (URL, KEY, SHEET, "planilha_de_mentira", settings.url, settings.key) if x and x in log]
    root.destroy()


def pump(app, until=lambda: True, limit=20.0):
    """Roda a janela até a operação acabar (e as mensagens dela serem lidas)."""
    end = time.monotonic() + limit
    while True:
        app.root.update()
        if not app.oficial.running and app.queue.empty() and until():
            break
        assert time.monotonic() < end, "a janela não terminou a tempo"
        time.sleep(0.005)
    app.root.update()


def connect(monkeypatch, script):
    monkeypatch.setattr(oficial_rede, "_post", script)
    oficial_rede.save_settings(URL, KEY, SHEET)


def items(folder, *maps, new=False):
    """``new``: os vídeos estão marcados como scrim nova (a caixinha da fila)."""
    for m in maps:
        (folder / m.video).mkdir(exist_ok=True)
    return [Item(m, folder / m.video, new) for m in maps]


def open_send(app, found, key="video"):
    """O envio inteiro: a prévia e o "Gravar"."""
    app.oficial._open(key, "vs Five Fears - 3/5", lambda say: found)
    pump(app)
    window = app.oficial.windows[key]
    record(app, window)
    return window


def record(app, window=None) -> None:
    """Clica em "Gravar" na prévia (0.17.67: "Enviar" só mostra o que vai, e nada é gravado sem este clique)."""
    window = window or list(app.oficial.windows.values())[-1]
    s = window.sending
    if s is not None and s.preview and not s.error and window.record_button.instate(["!disabled"]):
        assert (s.filled, s.replaced) == (0, 0) and (gui_oficial.ONLY_HOME if window.after else gui_oficial.NOT_YET) in window.head.cget("text")
        window.record_button.invoke()
        pump(app)


def show_video(app, folder, new=False):
    result = video_result(folder)
    if new:                                   # a caixinha "Scrim nova" da fila fica na pasta do vídeo
        scrim_nova.gravar(folder, True)
    app.rows[0].result = result
    app.show_result(app.rows[0], result)
    app.root.update()
    return result


def homes(app) -> list:
    """As janelas do envio para a Homepage que estão abertas."""
    return [w for w in app.oficial.windows.values() if w.target is gui_oficial.TO_HOME]


def buttons(widget, text) -> list:
    """Os botões com este texto dentro de ``widget``, na ordem em que foram criados."""
    own = [widget] if widget.winfo_class() == "TButton" and widget.cget("text") == text else []
    return own + [found for child in widget.winfo_children() for found in buttons(child, text)]


def button(widget, text):
    """O primeiro deles."""
    return next(iter(buttons(widget, text)), None)


def off(widget) -> bool:
    return widget.instate(["disabled"])


def labels(widget) -> str:
    """Todos os textos da janela."""
    own = str(widget.cget("text")) if isinstance(widget, gui_oficial.ttk.Label) else ""
    return "\n".join([own, *(labels(child) for child in widget.winfo_children())])


def text_of(window) -> str:
    return window.text.get("1.0", "end")


def known_team():
    return block("Shopify", "2027-01-05", "Kafe", 1, WLS)


HOME = ["DAY", "TEAM", "Tier", "MAP", "ATK", "DEF", "RESULT", "VOD LINK", "OPK & OPD",
        *(f"{side} {group} {n}" for side in ("ATK", "DEF") for group in ("100T BANS", "ENEMY BANS") for n in (1, 2, 3))]
CLOCK = CLOCK_TITLES.index("Clock")     # (na aba dos horários; a "Post-plant" vem logo depois)
HIS = ["2027-01-05", "Shopify", 1, "Kafe", "3x3", "4x2", "7x5", link(1, "outrovideo1"), True, *["iq"] * 12]


def homepage(*rows) -> dict:
    """A resposta de "ler_homepage" do script."""
    return {"ok": True, "versao": 6, "cabecalho": HOME, "titulo": 6, "primeira": 7, "linhas": [list(r) for r in rows],
            "maximo": 60, "formulas": []}


def overlapping():
    kills = {"GMZ Kills": 1, "Kason Died": True}
    return block("Five Fears", "2027-03-05", "Border", 1, "L" + WLS[1:],
                 {2: {"Round URL": link(2, slip=400)}, 3: {"Atom Kills": 5, **kills}, 4: {"Atom Kills": 1, **kills},
                  5: {"Kason Objetivo": True}})


# ------------------------------------------------------------------ a ligação

def test_send_without_a_connection_opens_the_steps_and_the_test_only_reads(app, monkeypatch, tmp_path):
    show_video(app, tmp_path / "vs SR - 3-5")
    button(app.results, gui_oficial.SEND_TEXT).invoke()
    w = app.oficial.setup
    assert w is not None and not app.oficial.windows and w.win.title() == "Ligar com a planilha oficial"
    w.link.set("https://exemplo.com/planilha")
    w.copy_code()
    assert "docs.google.com/spreadsheets" in w.message.cget("text") and not app.oficial.running
    w.test()
    assert "passo 1" in w.message.cget("text")
    w.link.set(SHEET)
    w.test()
    assert "passo 2" in w.message.cget("text")                # ainda não copiou o código desta planilha
    w.copy_code()
    code = app.root.clipboard_get()
    key = gui_oficial.key_for(SHEET)
    assert key and key in code and "planilha_de_mentira" in code and "Código copiado" in w.message.cget("text")
    w.copy_code()
    assert app.root.clipboard_get() == code                   # copiar de novo não troca a chave
    button(w.win, "Abrir o Google Apps Script").invoke()
    assert app.opened == ["https://script.google.com/create"]
    w.url.set("https://script.google.com/home/projects/abc/edit")
    w.test()
    assert "/exec" in w.message.cget("text") and not oficial_rede.configured()

    script = FakeScript(shopify(), half_done(), spare=6)
    monkeypatch.setattr("test_oficial_envio.KEY", key)
    monkeypatch.setattr(oficial_rede, "_post", script)
    w.url.set(URL)
    w.test()
    assert off(w.test_button) and off(button(app.results, gui_oficial.SEND_TEXT))
    pump(app)
    assert "24 rounds preenchidos" in w.message.cget("text") and "linha 26" in w.message.cget("text")
    assert script.log == ["ler", "ler_homepage", "ler_relogio"] and oficial_rede.configured() and not off(w.test_button)
    # o código colado no Google é o de antes da Homepage: a ligação vale, e ele fica sabendo como atualizar
    said = w.message.cget("text")
    assert "\"Enviar para a Homepage\" ainda não" in said and "Nova versão" in said and "o projeto que você já criou" in said
    assert w.test_button.winfo_rooty() + w.test_button.winfo_height() <= w.win.winfo_rooty() + w.win.winfo_height()
    script.home, script.data["versao"] = homepage(HIS), 2     # o de antes dos personagens: os dois botões já funcionam
    w.test()
    pump(app)
    said = w.message.cget("text")
    assert "já funcionam, mas os personagens (Atom OP a Kas OP) e os horários das kills ainda não vão" in said
    assert "Nova versão" in said and script.log[-1] == "ler_homepage"         # (a aba dos horários ele não conhece)
    data, script.data = script.data, translated(script.data)                  # ... e com os títulos em inglês ele recusa o envio
    w.test()
    pump(app)
    said = w.message.cget("text")
    assert '"Enviar para a oficial" ainda não funciona: os títulos da planilha agora são em inglês' in said and "Nova versão" in said
    assert w.test_button.winfo_rooty() + w.test_button.winfo_height() <= w.win.winfo_rooty() + w.win.winfo_height()
    script.data = data
    assert w.test_button.winfo_rooty() + w.test_button.winfo_height() <= w.win.winfo_rooty() + w.win.winfo_height()
    script.data["versao"] = 4                                  # o de antes de a Bomb "?" acompanhar a outra aba: só avisa
    w.test()
    pump(app)
    said = w.message.cget("text")
    assert 'já funcionam, mas a Bomb com "?" da aba "Kill Timings" ainda não acompanha a que você preenche na "Dados das' in said
    assert "Nova versão" in said and str(w.message.cget("style")) == "Err.TLabel"
    assert w.test_button.winfo_rooty() + w.test_button.winfo_height() <= w.win.winfo_rooty() + w.win.winfo_height()
    script.data["versao"] = script.home["versao"] = 5          # o de antes de a Homepage ficar em ordem: só avisa
    w.test()
    pump(app)
    said = w.message.cget("text")
    assert "as linhas novas dela ainda ficam no fim da tabela" in said and "Nova versão" in said
    assert w.test_button.winfo_rooty() + w.test_button.winfo_height() <= w.win.winfo_rooty() + w.win.winfo_height()
    script.data["versao"] = script.home["versao"] = 6
    w.test()
    pump(app)
    said = w.message.cget("text")
    assert "A Homepage tem 1 mapa, e o próximo entra no lugar dele pela data" in said and "personagens" not in said and "Bomb" not in said
    assert 'A aba "Kill Timings" é criada no primeiro envio que tiver a hora das kills' in said
    script.clock = [["2027-03-05", "Five Fears", "Border", 1, "Ataque", "W", "", who, "Kill", "", clock, "", ""]
                    for who, clock in (("Atom", ""), ("GMZ", ""), ("Kason", "2:20"))]
    w.test()
    pump(app)
    assert 'A aba "Kill Timings" tem 3 linhas, 2 à espera da hora' in w.message.cget("text")
    assert w.test_button.winfo_rooty() + w.test_button.winfo_height() <= w.win.winfo_rooty() + w.win.winfo_height()
    monkeypatch.setattr(script, "_relogio", lambda ask: {"ok": False, "erro": "cabecalho", "mensagem": "a aba tem outros títulos"})
    w.test()
    pump(app)
    said = w.message.cget("text")
    assert "já funcionam, mas os horários das kills ainda não vão: a aba tem outros títulos." in said
    # quem já ligou atualiza o projeto que criou: o botão abre a lista dos projetos, e não um projeto novo
    assert "Abra o projeto que você criou da outra vez" not in labels(w.win)
    w.close()
    app.oficial.open_setup()
    w = app.oficial.setup
    button(w.win, "Abrir o Google Apps Script").invoke()
    assert app.opened[1:] == ["https://script.google.com/home"]
    assert "Abra o projeto que você criou da outra vez" in labels(w.win)
    assert oficial_rede.load_settings().key == key and not gui_oficial._pending()
    w.close()
    assert app.oficial.setup is None


def test_connection_that_fails_the_test_does_not_replace_the_one_that_works(app, monkeypatch):
    script = FakeScript(shopify())
    connect(monkeypatch, script)
    app.oficial.open_setup()
    w = app.oficial.setup
    assert (w.link.get(), w.url.get()) == (SHEET, URL)
    assert gui_oficial.key_for(SHEET) == KEY                  # a mesma planilha: o mesmo código de antes
    w.link.set(OTHER)
    w.copy_code()
    new = gui_oficial.key_for(OTHER)
    assert new not in ("", KEY) and gui_oficial.key_for(SHEET) == KEY
    w.test()                                                  # o endereço ainda é o do script antigo
    pump(app)
    assert "chave" in w.message.cget("text") and KEY not in w.message.cget("text")
    assert oficial_rede.load_settings().link == SHEET and oficial_rede.load_settings().key == KEY
    w.close()
    app.oficial.open_setup()                                  # continua de onde parou
    assert app.oficial.setup.link.get() == OTHER and gui_oficial.key_for(OTHER) == new


# ------------------------------------------------------------------ enviar um vídeo

def test_the_button_of_a_video_fills_the_sheet_by_itself(app, monkeypatch, tmp_path):
    """(0.17.62) O vídeo marcado como scrim nova: os mapas que não estão na planilha vão sozinhos para o espaço novo, e a
    Homepage vai em seguida, na janela dela. (Sem a marca, eles esperam a resposta dele: o teste seguinte.)"""
    folder = tmp_path / "vs SR - 3-5"
    show_video(app, folder, new=True)
    script = FakeScript(known_team(), spare=30)
    script.home = homepage(HIS)
    connect(monkeypatch, script)
    go, hold = threading.Event(), threading.Event()
    script.before_write.append(lambda: (hold.set(), go.wait(10)))
    send = button(app.results, gui_oficial.SEND_TEXT)
    send.invoke()
    pump(app)
    window = app.oficial.windows[app.rows[0].id]
    # a prévia: nada foi gravado, e a Homepage dos dois mapas está nela
    assert script.log == ["ler", "ler_homepage"] and script.get(14, "Map") == "" and not homes(app)
    said = window.head.cget("text").splitlines()
    assert said[0] == "Nada foi gravado ainda. Confira e clique em Gravar." and "vão ser preenchidas em 2 mapas." in said[1]
    assert "2 mapas vão para a Homepage (scrim nova)." in said
    text = text_of(window)
    assert "Vai para a Homepage (scrim nova)" in text and text.count("linha nova, que vai para o lugar dela pela data: 5 células") == 2
    assert window.record_button.winfo_ismapped() and not window.undo_button.winfo_ismapped() and not (folder / "desfazer_envio.jsonl").exists()
    assert "nada gravado ainda" in app.log_box.get("1.0", "end")
    window.record_button.invoke()
    end = time.monotonic() + 10
    while not hold.is_set() and time.monotonic() < end:
        app.root.update()
        time.sleep(0.005)
    # gravando: nenhum outro envio começa, nem por um botão criado agora
    app.root.update()
    assert app.oficial.running and off(send) and window.bar_box.winfo_ismapped()
    app.show_result(app.rows[0], app.rows[0].result)
    assert off(button(app.results, gui_oficial.SEND_TEXT)) and off(button(app.root, gui_oficial.FOLDER_TEXT))
    app.oficial.send_result("outro", app.rows[0].result)
    app.oficial.send_folder()
    assert list(app.oficial.windows) == [app.rows[0].id]
    window.close()                                            # fechar não para o envio: volta com o resultado
    assert window.win.winfo_exists() and window.win.state() == "withdrawn"
    go.set()
    pump(app)
    assert window.win.state() == "normal" and not window.bar_box.winfo_ismapped()
    assert not off(button(app.results, gui_oficial.SEND_TEXT))
    assert script.log[2:4] == ["ler", "gravar"] and script.get(14, "Map") == "Bank" and script.get(26, "Map") == "Border"
    said = window.head.cget("text")
    assert f"{window.sending.filled} células vazias preenchidas em 2 mapas" in said and "esper" not in said
    assert "scrim nova: bloco novo, linhas 14 a 25: " in text_of(window) and not window.table_box.winfo_ismapped()
    assert window.scrim.cget("text") == "scrim nova" and window.scrim.winfo_ismapped()
    assert len(sent_file(folder)) == window.sending.filled
    log = app.log_box.get("1.0", "end")
    assert f"{window.sending.filled} célula(s) preenchida(s) em 2 de 2 mapa(s)" in log
    # a "Dados das Taticas" ficou pronta: a Homepage foi em seguida, na janela dela, com os dois mapas
    [home] = homes(app)
    assert "Na Homepage (scrim nova)" in text_of(window) and "Vai para a Homepage" not in text_of(window)
    assert text_of(window).count("em ordem pela data: 5 células preenchidas") == 2
    assert script.log[4:] == ["ler", "ler_homepage", "gravar_homepage", "ordenar_homepage", "ler_homepage"] and script.fresh == [[8, 9]]
    assert "Scrim nova (vs SR - 3/5): a Dados das Taticas ficou pronta, e agora 2 mapas vão para a Homepage." in log
    assert home.win.title() == "Enviar para a Homepage" and home.scrim.cget("text") == "scrim nova"
    assert "linha nova 7, em ordem pela data: " in text_of(home) and "linha nova 8, em ordem pela data: " in text_of(home)
    assert not home.yes and len(sent_file(folder, "enviado_homepage.csv")) == home.sending.filled

    window.close()                                            # de novo: nada a fazer, nem na Homepage
    assert list(app.oficial.windows.values()) == [home] and not window.win.winfo_exists()
    button(app.results, gui_oficial.SEND_TEXT).invoke()
    pump(app)
    window = app.oficial.windows[app.rows[0].id]
    # (o que o programa não lê é dito sempre: "pronto" não quer dizer que a planilha está completa)
    assert window.head.cget("text").splitlines() == [
        "Tudo o que o programa leu já está na planilha.",
        'O Strat e o Tier ficam para você preencher. A Bomb que o programa não soube vai com "?".']
    assert text_of(window).count("já estava tudo na planilha") == 4 and script.log[9:] == [
        "ler", "ler_homepage", "ler", "ler_homepage"]
    [home] = homes(app)
    assert "Tudo o que o programa leu já está na planilha." in home.head.cget("text") and len(script.home["linhas"]) == 3


def test_a_new_map_of_a_video_that_is_not_marked_asks_if_it_is_a_new_scrim(app, monkeypatch, tmp_path):
    """Sem a caixinha "Scrim nova", o mapa que não está na planilha não ganha bloco sozinho: a janela pergunta, com a saída que
    há (o espaço novo), uma vez só para os mapas do vídeo. Respondido, a pasta do vídeo ganha a marca e a Homepage vai em seguida, no mesmo Gravar."""
    folder = tmp_path / "vs SR - 3-5"
    show_video(app, folder)
    script = FakeScript(known_team(), spare=30)
    script.home = homepage(HIS)
    connect(monkeypatch, script)
    button(app.results, gui_oficial.SEND_TEXT).invoke()
    pump(app)
    window = app.oficial.windows[app.rows[0].id]
    assert script.log == ["ler", "ler_homepage"] and "2 mapas esperam a sua confirmação." in window.head.cget("text")
    assert gui_oficial.TO_HOME_TOO in window.head.cget("text")
    text = text_of(window)
    assert "Precisam da sua confirmação (nada deles foi gravado)" in text and "Por quê" not in text
    assert text.count("não gravei nada: este mapa não está na planilha: é scrim nova?") == 1
    assert "A resposta vale também para Border." in text and "vale a resposta do Bank, em cima" in text
    assert [w.cget("text") for w in window.waiting_widgets] == [ONLY_FRESH] and not window.no
    assert not window.scrim.cget("text") and not homes(app) and not scrim_nova.ler(folder)
    window.waiting_widgets[0].invoke()
    assert not window.confirm_button.winfo_ismapped() and not off(window.record_button)
    window.record_button.invoke()
    pump(app)
    assert scrim_nova.ler(folder) and window.scrim.cget("text") == "scrim nova"
    assert not window.waiting_widgets and [script.get(n, "Map") for n in (14, 26)] == ["Bank", "Border"]
    assert text_of(window).count("scrim nova: bloco novo, linhas") == 2
    # (0.17.72, pedido do analista: ele disse que é scrim nova, e a Homepage vai com o mesmo Gravar, sem outro clique)
    [home] = homes(app)
    assert not home.sending.preview and "linha nova 7, em ordem pela data: " in text_of(home)
    assert script.fresh == [[8, 9]] and script.log.count("gravar_homepage") == 1
    said = "\n".join([text_of(window), labels(window.win), text_of(home), labels(home.win)])
    assert "http" not in said and "abcdefghijk" not in said         # nenhum texto leva link nem id


@pytest.mark.parametrize("there", ["inteira", "começada"])
def test_a_game_the_homepage_already_has_is_never_written_twice(app, monkeypatch, tmp_path, there):
    """Ele respondeu que é scrim nova, mas a Homepage já tem a partida (mapa, data e adversário): nenhuma linha repetida. Com a linha
    inteira, nada a gravar; com a linha só começada, a janela mostra o que falta nela e espera o clique."""
    script = FakeScript(known_team(), spare=30)
    script.home = homepage(HIS)
    connect(monkeypatch, script)
    found = items(tmp_path, map_out(team="SHOPIFY"))
    app.oficial._open("antes", "vs SR - 3/5", lambda say: found, gui_oficial.TO_HOME)
    pump(app)
    record(app)
    wrote = script.log.count("gravar_homepage")
    if there == "começada":
        script.home["linhas"][0][HOME.index("RESULT")] = ""
    before = [list(r) for r in script.home["linhas"]]
    app.oficial._open("video", "vs SR - 3/5", lambda say: found)
    pump(app)
    window = app.oficial.windows["video"]
    window.waiting_widgets[0].invoke()
    window.record_button.invoke()
    pump(app)
    assert script.get(14, "Map") == "Border"
    home = homes(app)[-1]
    assert script.home["linhas"] == before and script.log.count("gravar_homepage") == wrote
    assert home.sending.preview is (there == "começada")
    if there == "começada":
        assert gui_oficial.ONLY_HOME in home.head.cget("text") and gui_oficial.NOT_YET not in home.head.cget("text")
        record(app, home)
        assert script.home["linhas"][0][HOME.index("RESULT")] and len(script.home["linhas"]) == len(before)


@pytest.mark.parametrize("new", [False, True])
@pytest.mark.parametrize("line", [
    {"DAY": "2027-03-05", "TEAM": "Shopify", "RESULT": "7x5"},             # com o placar, sem o mapa
    {"TEAM": "Shopify"},                                                   # só o time
    {"DAY": "2027-03-05", "TEAM": "Shopify", "MAP": "Boder"},              # o mapa digitado errado
    {"DAY": "2027-03-05", "TEAM": "Shop", "MAP": "Border"},                # o time de um jeito que o programa não conhece
], ids=["sem mapa", "so o time", "mapa errado", "outro nome"])
def test_a_line_he_began_is_asked_before_a_new_one(app, monkeypatch, tmp_path, line, new):
    """0.17.72: sem o segundo clique, a linha que ele começou de outro jeito tem que virar pergunta, e não uma linha repetida."""
    script = FakeScript(known_team(), spare=30)
    script.home = homepage([line.get(title, "") for title in HOME], HIS)
    connect(monkeypatch, script)
    before = [list(r) for r in script.home["linhas"]]
    app.oficial._open("video", "vs SR - 3/5", lambda say: items(tmp_path, map_out(team="SHOPIFY"), new=new))
    pump(app)
    window = app.oficial.windows["video"]
    for widget in window.waiting_widgets:
        widget.invoke()
    window.record_button.invoke()
    pump(app)
    [home] = homes(app)
    assert script.get(14, "Map") == "Border" and script.home["linhas"] == before and "gravar_homepage" not in script.log
    assert home.sending.waiting == [0] and "a linha 7 " in home.sending.maps[0].waiting
    home.waiting_widgets[0].invoke()                          # "é outra partida": a linha nova entra, e a dele fica
    (home.record_button if home.sending.preview else home.confirm_button).invoke()
    pump(app)
    assert len(script.home["linhas"]) == len(before) + 1


def planned(*lines, maps):
    from r6rounds import homepage as home
    return home.plan(home.Home.from_reply(homepage(*([x.get(title, "") for title in HOME] for x in lines), HIS)), list(maps))


def test_one_answer_about_a_begun_line_is_enough_for_the_video(app, monkeypatch, tmp_path):
    script = FakeScript(known_team(), spare=40)
    script.home = homepage([{"TEAM": "Shopify"}.get(title, "") for title in HOME], HIS)
    connect(monkeypatch, script)
    before = len(script.home["linhas"])
    kafe = map_out("Kafe", team="SHOPIFY", results="LLLLLLWWWWWW")
    kafe = replace(kafe, rounds=tuple(replace(r, url=link(r.round + 20)) for r in kafe.rounds))
    found = items(tmp_path, map_out(team="SHOPIFY"), kafe, new=True)
    app.oficial._open("video", "vs SR - 3/5", lambda say: found)
    pump(app)
    app.oficial.windows["video"].record_button.invoke()
    pump(app)
    [home] = homes(app)
    assert home.sending.waiting == [0, 1] and len(home.waiting_widgets) == 1 and len(script.home["linhas"]) == before
    home.waiting_widgets[0].invoke()
    (home.record_button if home.sending.preview else home.confirm_button).invoke()
    pump(app)
    assert len(script.home["linhas"]) == before + 2 and not home.sending.waiting


def test_which_lines_are_asked_about():
    """A linha começada com parte dos bans, ou com o link de outro vídeo e o mesmo placar, é perguntada; a linha completa de
    outra scrim do dia no mesmo mapa, que só não teve os bans lidos, não."""
    ours = map_out(team="SHOPIFY")
    day = {"DAY": "2027-03-05"}
    other = "https://www.youtube.com/watch?v=outrovideo2&t=300s"
    [same] = planned({**day, "TEAM": "Shopify", "RESULT": "7x5", "VOD LINK": other}, maps=[ours])
    assert same.kind == "novo" and "a linha 7 está começada" in same.confirm
    [different] = planned({**day, "TEAM": "Shopify", "RESULT": "2x7", "VOD LINK": other}, maps=[ours])
    assert different.kind == "novo" and not different.confirm
    [scrim] = planned({**day, "TEAM": "Five Fears", "MAP": "Border", "RESULT": "7x5", "VOD LINK": other}, maps=[ours])
    assert scrim.kind == "novo" and not scrim.confirm


@pytest.mark.parametrize("new", [False, True])
def test_a_place_that_matches_in_part_is_asked_with_two_ways_out(app, monkeypatch, tmp_path, new):
    """O espaço reservado do dia (time e data, sem o mapa) bate só em parte: nada é gravado, e a pergunta fica em "Precisam da
    sua confirmação" com as duas saídas, cada uma com a sua caixinha. Marcar uma desmarca a outra."""
    script = FakeScript(shopify(), reserved(), spare=6)
    script.home = homepage(HIS)
    connect(monkeypatch, script)
    window = open_send(app, items(tmp_path, map_out()))
    text = text_of(window)
    assert "1 mapa espera a sua confirmação." in window.head.cget("text") and script.log == ["ler", "ler_homepage"]
    assert "Precisam da sua confirmação (nada deles foi gravado)" in text and "Por quê" not in text
    assert ("não gravei nada: o espaço reservado (linhas 14 a 25) tem o time e o dia, mas não o mapa: é o lugar deste "
            "mapa?") in text
    yes, no = window.waiting_widgets
    assert (yes.cget("text"), no.cget("text")) == ("É este bloco (linhas 14 a 25)", FRESH)
    assert not window.scrim.cget("text") and off(window.record_button)
    no.invoke()
    assert not off(window.record_button) and window.no[0].get()
    yes.invoke()                                              # uma resposta só: marcar uma desmarca a outra
    assert window.yes[0].get() and not window.no[0].get()
    assert not off(window.record_button)
    yes.invoke()                                              # desmarcou: nada a gravar
    assert off(window.record_button) and not window.yes[0].get() and not window.no[0].get()
    (no if new else yes).invoke()
    window.record_button.invoke()
    pump(app)
    assert not window.waiting_widgets and "espera" not in window.head.cget("text") and not window.sending.error
    if new:                                                   # "Não é: é scrim nova, usar espaço novo"
        assert script.get(14, "Map") == "" and script.get(26, "Map") == "Border"
        assert "scrim nova: bloco novo, linhas 26 a 37: " in text_of(window) and window.scrim.cget("text") == "scrim nova"
        assert scrim_nova.ler(tmp_path / "live")
        [home] = homes(app)                                   # ... e a Homepage vai em seguida, no mesmo Gravar
        assert "linha nova 7, em ordem pela data: " in text_of(home) and script.home["linhas"][0][3] == "Border"
    else:                                                     # "É este bloco"
        assert script.get(14, "Map") == "Border" and script.get(26, "Map") == ""
        assert "espaço reservado, linhas 14 a 25: " in text_of(window) and not window.scrim.cget("text")
        assert not scrim_nova.ler(tmp_path / "live") and not homes(app)
        # (a live sem a marca não mexe na Homepage: só olha, e diz o que falta lá)
        assert script.log.count("ler_homepage") == 1 and "gravar_homepage" not in script.log
        assert "Na Homepage falta Border. Este envio não mexe na Homepage" in labels(window.win)


@pytest.mark.parametrize("new", [False, True])
def test_two_maps_and_one_block_he_began_never_get_the_same_question(app, monkeypatch, tmp_path, new):
    """Achado do revisor. Dois mapas do vídeo e UM bloco que ele começou (time e dia, sem o mapa, com as strats): a pergunta do
    bloco fica só no primeiro mapa. O segundo diz que as linhas também podem ser dele e onde responder, e só tem a saída do
    espaço novo (antes mostrava "bloco novo" com a pergunta do bloco, e o sim dele gravava dentro do bloco). Respondido "não é"
    no primeiro e "é scrim nova" no segundo, os dois vão para blocos novos e o que ele digitou fica como estava."""
    his = block("Five Fears", "2027-03-05", tier=1, rounds={n: {"Strat": f"Tática {n}", "Side": "Ataque"} for n in range(1, 13)})
    script = FakeScript(shopify(), his, spare=30)
    script.home = homepage(HIS)
    connect(monkeypatch, script)
    before = [list(row) for row in script.rows]
    window = open_send(app, items(tmp_path, map_out(), map_out("Kafe", results="LLLLLLWWWWWW"), new=new))
    text = text_of(window)
    assert "2 mapas esperam a sua confirmação." in window.head.cget("text") and script.log == ["ler", *([] if new else ["ler_homepage"])]
    assert text.count('as linhas 14 a 25 são de Five Fears em 03/05 e estão sem o mapa (nelas está "Tática 1", em Strat): é o '
                      "lugar deste mapa?") == 1
    assert ("não gravei nada: as linhas 14 a 25 também podem ser deste mapa, e a pergunta delas está no Border. Se forem deste "
            "mapa, responda lá que não é e envie. Se não forem, é scrim nova") in text
    yes, no, only = window.waiting_widgets
    assert [w.cget("text") for w in (yes, no, only)] == ["É este bloco (linhas 14 a 25)", FRESH, ONLY_FRESH]
    no.invoke()
    only.invoke()
    window.record_button.invoke()
    pump(app)
    assert not window.waiting_widgets and not window.sending.error and "espera" not in window.head.cget("text")
    assert script.rows[:24] == before[:24]                    # (as linhas 2 a 25: o bloco dele e o de antes, como estavam)
    assert (script.get(26, "Map"), script.get(38, "Map")) == ("Border", "Kafe")
    assert text_of(window).count("scrim nova: bloco novo, linhas") == 2 and scrim_nova.ler(tmp_path / "live")
    said = "\n".join([text, text_of(window), labels(window.win)])
    assert "http" not in said and "abcdefghijk" not in said         # nenhum texto leva link nem id


def test_the_block_found_by_team_day_and_map_is_said(app, monkeypatch, tmp_path):
    """O bloco achado pela trinca (time, dia e mapa): a janela diz que ele já estava na planilha."""
    script = FakeScript(shopify(), half_done())
    connect(monkeypatch, script)
    window = open_send(app, items(tmp_path, map_out()))
    assert ("linhas 14 a 25: já estavam na planilha (time, dia e mapa batem). "
            f"{window.sending.filled} células preenchidas") in text_of(window)
    assert window.sending.filled and not window.scrim.cget("text") and not homes(app)
    again = open_send(app, items(tmp_path, map_out()), key="de novo")
    assert "linhas 14 a 25: já estava tudo na planilha" in text_of(again)


def test_the_homepage_does_not_go_after_a_failure_in_the_tactics_tab(app, monkeypatch, tmp_path):
    """Erro na "Dados das Taticas": a Homepage do vídeo marcado não vai. Tentou de novo e deu certo: vai, uma vez só."""
    script = FakeScript(shopify(), spare=30)
    script.home = homepage(HIS)
    connect(monkeypatch, script)

    def down():
        script.offline = True
        raise ConnectionRefusedError("sem internet")

    script.before_write.append(down)
    window = open_send(app, items(tmp_path, map_out(team="SHOPIFY"), new=True))
    assert "não consegui falar com o Google" in window.trouble.cget("text") and window.sending.error
    assert not homes(app) and script.log == ["ler", "ler_homepage", "ler", "gravar"] and script.get(14, "Map") == ""
    script.offline = False
    window.again_button.invoke()
    pump(app)
    assert not window.trouble.cget("text") and script.get(14, "Map") == "Border"
    [home] = homes(app)
    assert script.log.count("gravar_homepage") == 1 and script.home["linhas"][0][3] == "Border"
    window._to_homepage()                                     # (o que já foi não vai outra vez por esta janela)
    pump(app)
    assert homes(app) == [home] and script.log.count("ler_homepage") == 3     # (na prévia, antes de gravar e em ordem)


def test_in_a_folder_only_the_marked_videos_go_on_to_the_homepage(app, monkeypatch, tmp_path):
    """Numa pasta com um vídeo marcado e outro não: ao lado do nome, em quantos; o marcado vai e a Homepage dele vai em
    seguida, sem a lista de escolher; o outro espera a resposta. Respondido "é scrim nova", a Homepage dele vai também."""
    root = tmp_path / "conjunto"
    marked = video_result(root / "vs SR - 3-10", date="2027-03-10", maps=((WLS, "Bank"),), video_id="videodia_10")
    other = video_result(root / "vs SR - 3-12", date="2027-03-12", maps=((WLS, "Bank"),), video_id="videodia_12")
    scrim_nova.gravar(marked.out_dir, True)
    script = FakeScript(known_team(), spare=40)
    script.home = homepage(HIS)
    connect(monkeypatch, script)
    monkeypatch.setattr(gui_oficial.filedialog, "askdirectory", lambda **kw: str(root))
    button(app.root, gui_oficial.FOLDER_TEXT).invoke()
    pump(app)
    window = app.oficial.windows[root]
    record(app, window)
    assert window.scrim.cget("text") == "scrim nova em 1 de 2 vídeos" and window.sending.waiting == [1]
    assert script.get(14, "Date") == "2027-03-10" and script.get(26, "Date") == ""
    [home] = homes(app)
    assert [r[0] for r in script.home["linhas"][:-1]] == ["2027-03-10"] and len(home.sending.maps) == 1 and not home.yes
    assert "1 mapa vai para a Homepage" in app.log_box.get("1.0", "end")
    window.waiting_widgets[0].invoke()
    window.confirm_button.invoke()
    pump(app)
    record(app, homes(app)[-1])
    assert window.scrim.cget("text") == "scrim nova em 2 de 2 vídeos" and scrim_nova.ler(other.out_dir)
    assert len(homes(app)) == 2 and home.win.winfo_exists()   # (a janela da primeira continua aberta)
    assert [r[0] for r in script.home["linhas"][:-1]] == ["2027-03-12", "2027-03-10"]


def test_the_homepage_window_says_where_the_line_went_and_if_the_bans_showed_up(app, monkeypatch, tmp_path):
    """Depois de gravar, a janela da Homepage diz onde a linha nova ficou (em ordem pela data) e se os bans da
    "Dados das Taticas", que puxam os da linha, apareceram. Não apareceram: é um aviso no mapa, e o envio não tem erro."""
    bans = ("grim", "iq", "bb", "ash", "-", "zof", "mira", "jag", "azm", "kai", "ban", "smo")
    script = FakeScript(shopify(), half_done())
    script.home = homepage(HIS)
    connect(monkeypatch, script)
    found = items(tmp_path, replace(map_out(), bans=bans))
    app.oficial._open("video", "vs Five Fears - 3/5", lambda say: found, gui_oficial.TO_HOME)
    pump(app)
    window = app.oficial.windows["homepage", "video"]
    record(app, window)
    text = text_of(window)
    # (o time vai escrito como o bloco da "Dados das Taticas" desse dia e mapa: é por ele que os bans de lá puxam os daqui)
    assert "linha nova 7, em ordem pela data: " in text and script.home["linhas"][0][1] == "Five Fears"
    assert ("Os bans da Dados ainda não apareceram para Border 03/05: confira se time, dia e mapa estão escritos igual nas "
            'duas abas (na Homepage: "Five Fears", 03/05, "Border"; na Dados das Taticas: "Five Fears", 03/05, "Border")'
            ) in text
    assert not window.trouble.cget("text") and not window.again_button.winfo_ismapped() and not window.sending.error
    assert script.log[2:] == ["ler", "ler_homepage", "gravar_homepage", "ordenar_homepage", "ler_homepage", "ler"]
    for line in range(14, 26):                                # a planilha refez as contas
        script.put(line, "Ban 1 Nosso", "grim")
    app.oficial._open("video", "vs Five Fears - 3/5", lambda say: found, gui_oficial.TO_HOME)
    pump(app)
    window = app.oficial.windows["homepage", "video"]
    text = text_of(window)
    assert "Bans da Dados: apareceram" in text and "ainda não apareceram" not in text and "linha 7: " in text
    assert script.log[8:] == ["ler", "ler_homepage"]
    assert "http" not in text + labels(window.win)


def test_the_window_says_how_many_rounds_have_a_question_mark(app, monkeypatch, tmp_path):
    """O que o programa não soube vai "?", e a janela diz quantos rounds conferir, também quando já não há nada a gravar."""
    # (0.17.62: com o bloco do mapa já começado na planilha; o mapa que não está nela espera a resposta dele)
    script = FakeScript(shopify(), block("Shopify", "2027-03-05", "Border", 1, WLS))
    connect(monkeypatch, script)
    nobody = {"obj": None, "unsure": frozenset({"obj"})}
    found = items(tmp_path, map_out(team="SHOPIFY", changes={2: nobody, 5: nobody}))
    window = open_send(app, found)
    asks = '2 rounds com "?" para você conferir no vídeo.'
    assert script.get(15, "Atom Objetive") == "?" and asks in window.head.cget("text")
    assert "2 rounds para conferir" in text_of(window)
    again = open_send(app, found, key="de novo")
    assert "Nada a preencher." in again.head.cget("text") and asks in again.head.cget("text")


def test_the_picks_are_a_group_of_their_own_and_the_old_script_is_said(app, monkeypatch, tmp_path):
    """Os personagens diferentes aparecem num grupo, um por round, e o "Marcar todas" os marca. Com o código do Google de
    antes, a janela diz que eles não foram e como atualizar; o resto vai."""
    his = {4: {"Atom OP": "ela", "Gomez OP": "jag"}, 5: {"Kas OP": "ela"}}
    found = items(tmp_path, map_out(picks=FIVE, changes={9: {"picks": {}}}))
    script = FakeScript(shopify(), block("Five Fears", "2027-03-05", "Border", 1, WLS, his))
    connect(monkeypatch, script)
    window = open_send(app, found)
    tree = window.tree
    [group] = tree.get_children()
    assert tree.item(group, "text") == "Personagens (2)" and not window.trouble.cget("text")
    assert [[str(v) for v in tree.item(line, "values")] for line in tree.get_children(group)] == [
        ["4", "Personagens", "Atom ela, GMZ jag", "Atom mir, GMZ aza", ""], ["5", "Personagens", "Kason ela", "Kason sent", ""]]
    assert '1 round com "?" para você conferir no vídeo.' in window.head.cget("text")
    assert 'A Bomb e o personagem que o programa não soube vão com "?".' in window.head.cget("text")
    window.mark_all.invoke()
    window.replace_button.invoke()
    pump(app)
    assert [script.get(17, title) for title in OPS] == list(FIVE.values()) and "2 trocas feitas" in window.head.cget("text")
    window.close()

    script = FakeScript(shopify(), block("Five Fears", "2027-03-05", "Border", 1, WLS, his))
    script.data["versao"] = 2
    connect(monkeypatch, script)
    window = open_send(app, found)
    said = window.trouble.cget("text")
    assert said.startswith("Os personagens (Atom OP a Kas OP) não foram")
    assert said.endswith('em "Ligação com a planilha..." (os passos estão lá) e envie de novo.')
    assert 'A Bomb que o programa não soube vai com "?".' in window.head.cget("text")       # (nenhum "?" de personagem foi)
    assert "Não enviei" not in said and "Parou" not in said and not window.again_button.winfo_ismapped()
    assert "células vazias preenchidas em 1 mapa" in window.head.cget("text") and not window.tree.get_children()
    assert "Os personagens (Atom OP a Kas OP) não foram" in app.log_box.get("1.0", "end")
    script.offline = True                                     # o envio que falha depois diz o que falhou, e não "no meio"
    window.again()
    pump(app)
    window = open_send(app, found, key="outro")
    assert window.trouble.cget("text").startswith("Não enviei: não consegui falar com o Google")


def test_the_times_of_the_kills_are_said_and_asked_round_by_round(app, monkeypatch, tmp_path):
    """Os horários vão junto: quantos foram, quantos rounds esperam e por quê; o que ele pôs diferente é um grupo da tabela."""
    doubt = {"doubt": "round ganho por eliminação com 3 kills (faltam 2)", "unsure": frozenset({"kills"})}
    script = FakeScript(shopify(), half_done())
    connect(monkeypatch, script)
    old = replace(map_out("Kafe", team="SHOPIFY", video="velha"), no_clock=CLOCK_NOT_YET)
    window = open_send(app, items(tmp_path, live(changes={2: doubt}), old))
    said = window.head.cget("text").splitlines()
    assert '55 horários gravados na aba "Kill Timings", em 1 mapa.' in said
    assert 'Os horários das kills de 1 round esperam (com as kills "?" ou em branco na planilha).' in said
    assert "1 vídeo ficou sem os horários das kills: veja por que no aviso dele, embaixo." in said
    assert 'Esperam os horários das kills: round 2 (com as kills "?" ou em branco na planilha)' in text_of(window)
    assert "preenchidas, 55 horários gravados, " in text_of(window) and 'clique em "Relógio das kills" para a pasta dela' in text_of(window)
    assert not window.trouble.cget("text") and not window.again_button.winfo_ismapped()
    assert "55 horário(s) de kill" in app.log_box.get("1.0", "end")
    window.close()

    script.clock[0][CLOCK] = "2:55"
    window = open_send(app, items(tmp_path, live(changes={2: doubt})), key="de novo")
    [group] = window.tree.get_children()
    [line] = window.tree.get_children(group)
    assert window.tree.item(group, "text") == "Relógio das kills (1)"
    assert [str(v) for v in window.tree.item(line, "values")] == ["1", "Relógio das kills", "GMZ Kill 2:55", "GMZ Kill 2:20", ""]
    window.mark_all.invoke()
    window.replace_button.invoke()
    pump(app)
    assert script.clock[0][CLOCK] == "2:20" and '1 round acertado na aba "Kill Timings".' in window.head.cget("text")
    assert not window.tree.get_children()
    window.close()
    # a versão nova leu as kills que estavam "?": com a troca, os horários do round vão atrás
    window = open_send(app, items(tmp_path, live()), key="versão nova")
    window.mark_all.invoke()
    window.replace_button.invoke()
    pump(app)
    assert '1 troca feita.\n5 horários gravados na aba "Kill Timings", em 1 mapa.' in window.head.cget("text")
    window.close()
    script.clock = None
    window = open_send(app, items(tmp_path, live()), key="sem a aba")
    assert window.head.cget("text").startswith(
        'Tudo o que o programa leu já está na aba "Dados das Taticas".\n60 horários gravados na aba "Kill Timings", em 1 mapa.\n')
    assert "nenhuma célula vazia para preencher, 60 horários gravados" in text_of(window)

    # o que dá errado neles é um aviso, com o "Tentar de novo"; o resto foi
    script = FakeScript(shopify(), half_done())
    script.clock_plays = [{"erro": "coluna", "mensagem": "a planilha não deixou"}] * 3
    connect(monkeypatch, script)
    window = open_send(app, items(tmp_path, live()), key="recusa")
    assert window.trouble.cget("text") == "Os horários das kills não foram: a planilha não deixou."
    assert "células vazias preenchidas em 1 mapa" in window.head.cget("text") and window.again_button.winfo_ismapped()
    script.clock_plays = []
    window.again()
    pump(app)
    assert len(script.clock) == 60 and not window.trouble.cget("text") and not window.again_button.winfo_ismapped()
    window.close()

    # o vídeo que a planilha não aceita aparece no alto, em vermelho: o aviso dele se perde numa pasta grande
    script = FakeScript(shopify(), half_done())
    script.clock_plays = [{"erro": "valor", "mensagem": "a linha 3 não serve"}] * 2
    connect(monkeypatch, script)
    lost = live("Kafe", team="SHOPIFY", video="b", changes={n: {"moments": tuple(m._replace(clock="?") for m in timed(n))}
                                                            for n in range(1, 13)})
    window = open_send(app, items(tmp_path, live(video="a"), lost), key="um vídeo")
    assert window.trouble.cget("text") == ("1 vídeo ficou sem os horários das kills, porque a planilha não os aceitou: o motivo "
                                           "está embaixo dele.")
    assert "Os horários das kills não foram: a linha 3 não serve" in text_of(window) and window.again_button.winfo_ismapped()
    assert "1 mapa ficou sem os horários das kills: veja por que no aviso dele, embaixo." in window.head.cget("text")


def test_mark_all_does_not_answer_two_opposite_questions(app, monkeypatch, tmp_path):
    """Ele corrigiu o autor de uma kill depois do envio: trocar as kills pelas do programa e acertar o relógio com a planilha são
    respostas contrárias. "Marcar todas" fica com a das kills, e a do relógio some com ela."""
    script = FakeScript(shopify(), half_done())
    connect(monkeypatch, script)
    open_send(app, items(tmp_path, live())).close()
    script.put(14, "GMZ Kills", 0)
    script.put(14, "Spiritz Kills", 1)
    script.clock[-1][CLOCK + 1] = "0:55"
    window = open_send(app, items(tmp_path, live()), key="de novo")
    assert [(name, len(lines)) for name, lines in window.groups.values()] == [("Kills", 1), ("Relógio das kills", 2)]
    assert "resolva as kills primeiro" in window.detail.cget("text")
    window.mark_all.invoke()
    assert sorted(key[1:3] for key in window.marked) == [(1, "Kills"), (12, "Relógio das kills")]
    window.replace_button.invoke()
    pump(app)
    assert not window.items and script.get(14, "GMZ Kills") == 1 and [script.clock[0][i] for i in (7, 8, CLOCK)] == ["GMZ", "Kill", "2:20"]
    assert "primeiro" not in window.detail.cget("text")


def test_only_what_he_marks_is_replaced(app, monkeypatch, tmp_path):
    script = FakeScript(shopify(), overlapping())
    connect(monkeypatch, script)
    window = open_send(app, items(tmp_path, map_out(changes={5: {"obj": who("Atom")}})))
    tree = window.tree
    assert [tree.item(g, "text") for g in tree.get_children()] == [
        "W/L (1)", "Kills (2)", "Objetivo já marcado (1)", "Link do round (1)"]
    assert not window.marked and off(window.replace_button) and "5 coisas já estavam" in window.head.cget("text")
    assert not window.close_button.winfo_ismapped() and window.leave_button.winfo_ismapped()
    log = list(script.log)

    kills = tree.get_children()[1]
    first, second = tree.get_children(kills)
    assert [str(v) for v in tree.item(first, "values")] == ["3", "Kills", "Atom 5, GMZ 1", "Atom 2, GMZ 1", ""]
    window.win.update()
    x, y, width, height = tree.bbox(first, "#0")
    box = next(i for i in range(x, x + width) if "image" in tree.identify_element(i, y + height // 2)) + 3
    tree.event_generate("<Button-1>", x=box, y=y + height // 2)
    assert len(window.marked) == 1 and (tree.item(kills, "text"), tree.set(kills, "what")) == ("Kills (2)", "1 marcada")
    assert window.replace_button.cget("text") == "Substituir as marcadas (1)" and not off(window.replace_button)
    window._toggle(kills)                                     # a caixinha do grupo marca as que faltam, e desmarca
    assert len(window.marked) == 2
    window._toggle(kills)
    assert not window.marked
    window.mark_all.invoke()                                  # menos os links: esses, só pela caixinha
    marked = [t for t in window.items.values() if gui_oficial._mark_key(*t) in window.marked]
    assert sorted(x.what for _, x in marked) == ["Kills", "Kills", "W/L"]
    assert "não marca rounds inteiros, links nem o Objetivo que você já marcou" in window.detail.cget("text")
    window._toggle(tree.get_children()[3])
    assert len(window.marked) == 4
    window.unmark_all.invoke()
    assert not window.marked and script.log == log            # marcar não grava nada

    # dois cliques na linha: o vídeo no começo do round
    for event in ("<Button-1>", "<ButtonRelease-1>") * 2:
        tree.event_generate(event, x=x + width - 5, y=y + height // 2)
    assert app.opened == [link(3)]
    tree.selection_set(second)
    app.root.update()
    assert "round 4, Kills: na planilha Atom 1, GMZ 1; no programa Atom 2, GMZ 1" in window.detail.cget("text")

    window._mark([first], True)
    window.replace_button.invoke()
    pump(app)
    assert script.get(16, "Atom Kills") == 2 and script.get(17, "Atom Kills") == 1 and script.get(14, "W OR L") == "L"
    assert "1 troca feita" in window.head.cget("text") and len(window.items) == 4 and not window.marked
    assert "1 troca" in text_of(window)
    window.leave_button.invoke()
    assert not app.oficial.windows


def test_marks_survive_a_failure_but_not_a_change_in_the_sheet(app, monkeypatch, tmp_path):
    script = FakeScript(shopify(), overlapping())
    connect(monkeypatch, script)
    window = open_send(app, items(tmp_path, map_out()))
    window._mark(list(window.items), True)
    script.offline = True
    window.replace_button.invoke()
    pump(app)
    assert "não consegui falar com o Google" in window.trouble.cget("text") and len(window.marked) == 4
    assert window.again_button.winfo_ismapped()
    script.offline = False
    script.before_write.append(lambda: script.put(16, "Atom Kills", 3))
    window.replace_button.invoke()
    pump(app)
    assert script.get(16, "Atom Kills") == 3 and window.sending.replaced == 3 and not window.marked
    assert "1 marcada não foi trocada" in window.head.cget("text") and len(window.items) == 1


def test_doubtful_maps_wait_for_the_checkbox(app, monkeypatch, tmp_path):
    script = FakeScript(shopify(), half_done(), spare=30)
    connect(monkeypatch, script)
    window = open_send(app, items(tmp_path, map_out(), map_out("Kafe", team="TIME NOVO"), map_out("Mapa 3")))
    assert "1 mapa espera a sua confirmação" in window.head.cget("text")
    assert "1 mapa não foi para a planilha" in window.head.cget("text")
    assert "nunca apareceu na planilha" in text_of(window) and "nome do mapa não foi lido" in text_of(window).lower()
    assert script.get(26, "Map") == "" and off(window.confirm_button) and window.confirm_button.winfo_ismapped()
    window.waiting_widgets[0].invoke()
    assert window.confirm_button.cget("text") == "Enviar os mapas marcados (1)"
    window.confirm_button.invoke()
    pump(app)
    assert script.get(26, "Map") == "Kafe" and not window.waiting_widgets
    assert "espera" not in window.head.cget("text") and not window.confirm_button.winfo_ismapped()
    assert "bloco novo, linhas 26 a 37" in text_of(window)


@pytest.mark.parametrize("letter", [1, 1.25, 1.5])
def test_the_checkbox_of_a_doubtful_map_is_in_sight_on_a_low_screen(app, monkeypatch, tmp_path, letter):
    """Notebook com a letra a 125%: a tabela embaixo não pode esconder a caixinha do mapa que espera por ele."""
    app.root.tk.call("tk", "scaling", letter * 96 / 72)
    script = FakeScript(shopify(), overlapping(), spare=30)
    connect(monkeypatch, script)
    window = open_send(app, items(tmp_path, map_out(), map_out("Kafe", team="TIME NOVO", video="outra")))
    window.win.geometry("1040x480")
    for _ in range(5):
        app.root.update()
    check, text = window.waiting_widgets[0], window.text
    assert window.tree.winfo_ismapped() and check.winfo_ismapped()
    assert check.winfo_rooty() + check.winfo_height() <= text.winfo_rooty() + text.winfo_height()


def bottom(widget) -> int:
    return widget.winfo_rooty() + widget.winfo_height()


@pytest.mark.parametrize("letter, size", [(1, 8), (1, 9), (1, 11), (1.25, 8), (1.25, 9), (1.25, 11), (1.5, 8), (1.5, 9),
                                          (1.5, 11), (1.75, 9)])
@pytest.mark.parametrize("marks", [False, True, "código de antes"])
def test_the_doubtful_map_is_in_sight_with_any_font(app, monkeypatch, tmp_path, letter, size, marks):
    """A altura da letra muda de um computador para outro (no Windows, a caixinha saía cortada em 3 a 7 px): numa janela
    baixa, a caixinha, os botões de baixo e um pedaço da tabela aparecem inteiros com qualquer uma. ``marks``: com um
    round para conferir ("?"), que é mais uma linha em cima; ou, além dele, com o aviso do código do Google de antes dos
    personagens. A tela é a de um notebook, de 768 de altura."""
    from tkinter import font as tkfont
    real = app.root.winfo_screenheight()
    monkeypatch.setattr("tkinter.Misc.winfo_screenheight", lambda _: min(real, 768))
    app.root.tk.call("tk", "scaling", letter * 96 / 72)
    for name in ("TkDefaultFont", "TkTextFont"):
        tkfont.nametofont(name, root=app.root).configure(size=size)
    script = FakeScript(shopify(), overlapping(), spare=30)
    connect(monkeypatch, script)
    old = {"picks": FIVE} if marks not in (False, True) else {}
    script.data["versao"] = 2 if old else 5
    changes = {7: {"obj": None, "unsure": frozenset({"obj"})}} if marks else {}
    window = open_send(app, items(tmp_path, map_out(changes=changes, **old), map_out("Kafe", team="TIME NOVO", video="outra")))
    check, text, tree = window.waiting_widgets[0], window.text, window.tree
    assert ("para você conferir" in window.head.cget("text")) == bool(marks) and bool(window.trouble.cget("text")) == bool(old)

    def shrink(height):
        window.win.geometry(f"1040x{height}")
        for _ in range(8):
            app.root.update()
        assert check.winfo_ismapped() and check.winfo_rooty() >= text.winfo_rooty() and bottom(check) <= bottom(text)
        assert bottom(window.leave_button) <= bottom(window.win) and tree.winfo_ismapped()

    whole = window.win.winfo_height()
    shrink(whole)
    # a menor altura em que ainda cabem a linha da caixinha, um pedaço da tabela e tudo o que não encolhe
    least = whole - (text.winfo_height() - check.winfo_reqheight() - 20) - (tree.winfo_height() - 20)
    for part in (0.6, 0.3, 0.1, 0):
        shrink(round(least + part * (whole - least)))
    assert text.yview()[0] > 0                              # aqui não cabia o texto todo: ele rolou até a caixinha
    assert not window.detail.winfo_ismapped()               # (e a dica embaixo da tabela deu o lugar dela)
    for chosen in (next(iter(window.items)), ()):           # mas a linha que ele escolhe aparece por extenso
        tree.selection_set(chosen)
        for _ in range(8):
            app.root.update()
        assert bool(window.detail.winfo_ismapped()) == bool(chosen)
    assert bottom(check) <= bottom(text)
    shrink(whole)                                           # com mais altura, a pergunta em cima dela volta junto
    room = text.winfo_height() - (check.winfo_y() + check.winfo_height())
    assert text.yview()[0] == 0 or room <= app._px(12)
    window.win.geometry("1040x900")                         # e volta ao começo quando cabe de novo
    for _ in range(8):
        app.root.update()
    whole = gui_oficial._pixels(text, str(check)) + check.winfo_reqheight() + app._px(8)      # (do começo do texto, sem rolar)
    assert text.yview()[0] == 0 or text.winfo_height() < whole and bottom(check) <= bottom(text)
    if letter == 1:
        assert window.detail.winfo_ismapped() and bottom(window.detail) <= window.mark_all.winfo_rooty()


@pytest.mark.parametrize("letter, size", [(1, 9), (1.5, 11), (1.75, 9)])
def test_a_window_opened_low_on_the_screen_goes_up_until_everything_fits(app, monkeypatch, tmp_path, letter, size):
    """O Windows abre cada janela um pouco mais para baixo que a anterior, e a do envio abre embaixo da principal: numa
    tela de 768 com a letra grande, a caixinha do mapa em dúvida saía cortada. Ela sobe até caber (ou até o alto da
    tela). A que ele arrastou fica onde ele a pôs."""
    from tkinter import font as tkfont
    monkeypatch.setattr("tkinter.Misc.winfo_screenheight", lambda _: 768)
    app.root.geometry("+0+120")
    app.root.tk.call("tk", "scaling", letter * 96 / 72)
    for name in ("TkDefaultFont", "TkTextFont"):
        tkfont.nametofont(name, root=app.root).configure(size=size)
    app.root.update()
    script = FakeScript(shopify(), overlapping(), spare=30)
    connect(monkeypatch, script)
    script.data["versao"] = 2                               # (com o aviso do código do Google antigo, o texto mais alto)
    changes = {7: {"obj": None, "unsure": frozenset({"obj"})}}
    window = open_send(app, items(tmp_path, map_out(changes=changes, picks=FIVE), map_out("Kafe", team="TIME NOVO", video="outra")))

    def settle():
        for _ in range(8):
            app.root.update()

    settle()
    win, check, text, low = window.win, window.waiting_widgets[0], window.text, 768 - app._px(70)
    assert win.winfo_y() + win.winfo_height() <= low + 1 and win.winfo_y() < 120
    assert check.winfo_ismapped() and check.winfo_rooty() >= text.winfo_rooty() and bottom(check) <= bottom(text)
    assert bottom(window.leave_button) <= bottom(win)
    win.geometry("+60+210")
    settle()
    there = win.winfo_y()
    window.refresh()
    settle()
    assert there > 150 and win.winfo_y() == there


def test_failures_are_said_without_secrets_and_can_be_tried_again(app, monkeypatch, tmp_path):
    script = FakeScript(shopify(), half_done())
    connect(monkeypatch, script)
    script.offline = True
    window = open_send(app, items(tmp_path, map_out()))
    assert window.trouble.cget("text").startswith("Não enviei: não consegui falar com o Google")
    assert not window.head.cget("text") and not window.maps_box.winfo_ismapped()
    script.offline = False
    window.again_button.invoke()                              # (nada tinha sido gravado: a prévia de novo)
    pump(app)
    record(app, window)
    assert "120 células vazias preenchidas em 1 mapa" in window.head.cget("text")
    assert not window.trouble.cget("text") and not window.again_button.winfo_ismapped()

    def broken(_say):
        raise RuntimeError(f"segredo {KEY}")

    app.oficial._open("outro", "vs X", broken)
    pump(app)
    window = app.oficial.windows["outro"]
    assert "erro do programa (RuntimeError)" in window.trouble.cget("text") and KEY not in window.trouble.cget("text")
    log = app.log_box.get("1.0", "end")
    assert "RuntimeError" in log and "broken" in log          # o lugar do erro, sem o texto dele
    assert not app.oficial.running and not off(button(app.root, gui_oficial.FOLDER_TEXT))


def test_a_video_the_sheet_refuses_is_said_apart(app, monkeypatch, tmp_path):
    script = FakeScript(known_team(), spare=30)
    script.home = homepage(HIS)
    script.refuse = [("valor", 'a lista da célula H14 não tem "Border"')]
    connect(monkeypatch, script)
    # (0.17.62: os dois vídeos são scrim nova; sem a marca, o mapa que não está na planilha espera a resposta dele)
    window = open_send(app, items(tmp_path, map_out("Border", team="SHOPIFY", video="Border"),
                                  of_video(map_out("Labs", team="SHOPIFY", video="Labs"), "outrovideo2"), new=True))
    head, text = window.head.cget("text"), text_of(window)
    assert "1 mapa ficou de fora, porque a planilha não aceitou" in head and "ficaram sem preencher" not in head
    assert "em 1 mapa." in head and not window.trouble.cget("text") and window.again_button.winfo_ismapped()
    assert text.index("A planilha não aceitou") < text.index('A lista da célula H14 não tem "Border"') < text.index("Labs")
    log = app.log_box.get("1.0", "end")
    assert "1 mapa(s) que a planilha não aceitou" in log and "H14" not in log
    # só o vídeo que ficou pronto vai em seguida para a Homepage (não é tudo o que a prévia mostrava: ela aparece de novo)
    [home] = homes(app)
    record(app, home)
    assert [r[3] for r in script.home["linhas"][:-1]] == ["Labs"] and "1 mapa vai para a Homepage" in log
    window.again_button.invoke()
    pump(app)
    assert "não aceitou" not in window.head.cget("text") + text_of(window) and script.get(26, "Map") == "Border"
    # ... e agora o outro, na janela dele (a primeira continua aberta)
    record(app, homes(app)[-1])
    assert len(homes(app)) == 2 and home.win.winfo_exists()
    assert [r[3] for r in script.home["linhas"][:-1]] == ["Border", "Labs"] and script.log.count("gravar_homepage") == 2


# ------------------------------------------------------------------ uma pasta

def test_a_folder_is_sent_and_many_videos_are_confirmed_first(app, monkeypatch, tmp_path):
    results = tmp_path / "resultados"
    days = [f"2027-03-0{d}" for d in range(3, 8)]
    for n, day in enumerate(days):
        video_result(results / f"conjunto_parte_{n // 4 + 1}" / f"live {n}", date=day, maps=((WLS, "Bank"),))
    # (0.17.62) o vídeo que vai é uma scrim nova: sem a marca, o mapa que não está na planilha esperaria a resposta dele
    scrim_nova.gravar(results / "conjunto_parte_2" / "live 4", True)
    script = FakeScript(known_team(), spare=70)
    script.home = homepage(HIS)
    connect(monkeypatch, script)
    monkeypatch.setattr(app, "results_folder", lambda: results)
    chosen, asked = [], []
    monkeypatch.setattr(gui_oficial.filedialog, "askdirectory", lambda **kw: chosen.append(kw["initialdir"]) or folder)
    monkeypatch.setattr(gui_oficial.messagebox, "askyesno", lambda title, text, **kw: asked.append(text) or answer)

    folder, answer = "", True                                 # desistiu na escolha da pasta
    app.oficial.send_folder()
    assert chosen == [str(results)] and not app.oficial.windows

    folder = str(results / "conjunto_parte_2")                # um vídeo: vai direto
    app.oficial.send_folder()
    pump(app)
    window = app.oficial.windows[results / "conjunto_parte_2"]
    record(app, window)
    assert not asked and window.sending.filled and len(window.sending.maps) == 1 and not window.sending.error
    assert (results / "conjunto_parte_2" / "live 4" / "enviado_oficial.csv").exists()
    [home] = homes(app)                                       # (a marca foi lida da pasta: a Homepage dele foi em seguida)
    assert window.scrim.cget("text") == "scrim nova" and len(script.home["linhas"]) == 2 and not home.yes
    home.close()
    window.close()

    folder, answer = str(results), False                      # a pasta toda, por engano
    log = list(script.log)
    app.oficial.send_folder()
    pump(app)
    assert "5 vídeos" in asked[0] and not app.oficial.windows and script.log == log

    folder, answer = str(tmp_path / "config"), True           # sem resultado nenhum dentro
    app.oficial.send_folder()
    pump(app)
    window, = app.oficial.windows.values()
    assert "não achei nenhum vídeo analisado" in window.trouble.cget("text") and script.log == log


def test_the_queue_keeps_going_while_the_question_is_open(app, monkeypatch, tmp_path):
    """A pergunta de uma pasta grande aberta (ele saiu do computador): a fila de vídeos continua, e nenhum outro envio
    começa por baixo dela."""
    results = tmp_path / "resultados"
    for n in range(5):                                        # (0.17.62: scrims novas, senão nenhum mapa iria sem a resposta)
        video_result(results / f"live {n}", date=f"2027-03-0{n + 3}", maps=((WLS, "Bank"),), video_id=f"videodia_0{n}")
        scrim_nova.gravar(results / f"live {n}", True)
    show_video(app, tmp_path / "vs SR - 3-9")
    script = FakeScript(known_team(), spare=70)
    script.home = homepage(HIS)
    connect(monkeypatch, script)
    monkeypatch.setattr(gui_oficial.filedialog, "askdirectory", lambda **kw: str(results))
    seen = []

    def ask(title, text, parent=None):
        app.queue.put(("log", "a fila andou"))
        end = time.monotonic() + 3
        while time.monotonic() < end and "a fila andou" not in app.log_box.get("1.0", "end"):
            app.root.update()
            time.sleep(0.005)
        app.oficial.send_result("outro", app.rows[0].result)
        seen.append(("a fila andou" in app.log_box.get("1.0", "end"), app.oficial.running, len(app.oficial.windows),
                     off(button(app.results, gui_oficial.SEND_TEXT))))
        return True

    monkeypatch.setattr(gui_oficial.messagebox, "askyesno", ask)
    app.oficial.send_folder()
    pump(app)
    window = app.oficial.windows[results]
    record(app, window)
    assert seen == [(True, True, 1, True)] and len(window.sending.maps) == 5 and window.sending.filled
    assert not off(button(app.results, gui_oficial.SEND_TEXT))
    # os 5 vídeos estão marcados, e nem todos foram (têm os mesmos W/L, e os de mais de um dia de diferença esperam a resposta,
    # como antes): a Homepage vai em seguida só com os vídeos que ficaram prontos, sem a lista de escolher
    [home] = homes(app)
    done = 5 - len(window.sending.waiting)
    assert window.scrim.cget("text") == "scrim nova em 5 de 5 vídeos" and 0 < done < 5
    assert len(home.sending.maps) == done and not any(m.choice for m in home.sending.maps)
    assert len(script.home["linhas"]) > 1


def test_the_buttons_do_not_push_the_summary_out_of_the_smallest_window(app):
    """Na menor janela (900 px), as 6 colunas do resumo da fila continuam à vista."""
    from types import SimpleNamespace

    check = SimpleNamespace(map_number=1, text=lambda: "", **{a: "ACERTOU" for _, a in gui.CHECK_COLUMNS})
    app.rows[0].link.set("https://youtu.be/abcdefghijk")
    app.rows[0].state, app.rows[0].result = gui.DONE, SimpleNamespace(maps=[SimpleNamespace(number=1)], checks=[check])
    app._show_summary()
    app.root.geometry("900x700")
    for _ in range(5):
        app.root.update()
    shown = [w for w in app.summary.winfo_children() if str(w.cget("text") if "text" in w.keys() else "") == "Obj"]
    assert len(shown) == 1 and shown[0].winfo_rootx() + shown[0].winfo_width() <= app.root.winfo_rootx() + 884


# ------------------------------------------------------------------ cores e fechar

def test_open_windows_follow_the_theme(app, monkeypatch, tmp_path):
    script = FakeScript(shopify(), overlapping())
    connect(monkeypatch, script)
    window = open_send(app, items(tmp_path, map_out()))
    app.oficial.open_setup()
    dark = gui.theme.DARK
    for wanted in (True, False, True):
        if app.dark != wanted:
            app.theme_button.invoke()
        pump(app)
        for w in (window.win, app.oficial.setup.win):
            assert (w.cget("background") == dark.bg) == wanted
        assert (str(window.text.cget("background")) == dark.bg) == wanted
        assert (app.style.lookup("Treeview", "fieldbackground") == dark.surface) == wanted
    assert window.head.cget("text") and len(window.items) == 4


def test_update_waits_for_the_sending(app, monkeypatch):
    from types import SimpleNamespace

    from r6rounds import updater

    said, installed, later = [], [], []
    monkeypatch.setattr(gui.messagebox, "showinfo", lambda title, text, **kw: said.append(text))
    monkeypatch.setattr(updater, "install", installed.append)
    monkeypatch.setattr(app.root, "after", lambda ms, call=None: later.append(call))
    app.oficial.set_running(True)
    app.on_update_event("update_found", (SimpleNamespace(version="9.9.9"), True))
    assert "o envio para a planilha oficial" in said[0]
    app.on_update_event("update_ready", "instalador.exe")
    assert not installed and len(later) == 1
    app.oficial.set_running(False)
    later.pop()()
    assert installed == ["instalador.exe"]


def test_closing_the_program_finishes_the_write_and_stops(app, monkeypatch, tmp_path):
    script = FakeScript(shopify(), half_done(), spare=30)
    connect(monkeypatch, script)
    closed = threading.Event()
    script.before_write.append(lambda: closed.wait(10))
    app.oficial._open("video", "vs Five Fears - 3/5", lambda say: items(
        tmp_path, map_out(video="live 1"), map_out("Kafe", team="SHOPIFY", video="live 2")))
    pump(app)
    app.oficial.windows["video"].record_button.invoke()
    end = time.monotonic() + 10
    while script.log != ["ler", "ler_homepage", "ler", "gravar"] and time.monotonic() < end:
        app.root.update()
        time.sleep(0.005)
    thread, = [t for t in threading.enumerate() if t.name == "oficial"]
    assert not thread.daemon                                  # o programa espera a gravação em andamento
    app.root.destroy()
    closed.set()
    thread.join(10)
    assert not thread.is_alive() and script.log == ["ler", "ler_homepage", "ler", "gravar"]
    assert len(sent_file(tmp_path / "live 1")) == 120 and script.get(26, "Map") == ""


# ------------------------------------------------------------------ o outro botão: a Homepage

def test_the_homepage_button_only_touches_the_homepage(app, monkeypatch, tmp_path):
    folder = tmp_path / "vs SR - 3-5"
    show_video(app, folder)
    script = FakeScript(known_team(), spare=30)
    script.home = homepage(HIS)
    connect(monkeypatch, script)
    button(app.results, gui_oficial.HOME_ALL_TEXT).invoke()
    pump(app)
    [window] = app.oficial.windows.values()
    assert window.win.title() == "Enviar para a Homepage" and script.log == ["ler", "ler_homepage"]
    record(app, window)
    # (0.17.62) a "Dados das Taticas" é só lida, antes de planejar: a linha nova leva o time como o bloco de lá o escreve
    assert script.log[2:] == ["ler", "ler_homepage", "gravar_homepage", "ordenar_homepage", "ler_homepage"] and script.fresh == [[8, 9]]
    rows = script.home["linhas"]
    assert sorted(r[:4] for r in rows[:-1]) == [["2027-03-05", "Shopify", "", "Bank"], ["2027-03-05", "Shopify", "", "Border"]]
    assert all(r[HOME.index("RESULT")] and r[HOME.index("VOD LINK")] and r[HOME.index("OPK & OPD")] == "" for r in rows[:-1])
    assert "linha nova 7, em ordem pela data: " in text_of(window) and "linha nova 8, em ordem pela data: " in text_of(window)
    assert window.head.cget("text").splitlines()[-1] == "O Tier e as caixinhas (OPK & OPD, Bomb Stats...) ficam para você."
    assert len(sent_file(folder, "enviado_homepage.csv")) == window.sending.filled
    assert not (folder / "enviado_oficial.csv").exists()
    assert "Homepage (" in app.log_box.get("1.0", "end")
    # os dois envios do mesmo vídeo têm cada um a sua janela
    button(app.results, gui_oficial.SEND_TEXT).invoke()
    pump(app)
    # (0.17.62) o vídeo não está marcado como scrim nova: os mapas que não estão na "Dados das Taticas" esperam a resposta
    assert len(app.oficial.windows) == 2 and script.log[7:] == ["ler", "ler_homepage"]
    assert app.oficial.windows[app.rows[0].id].sending.waiting == [0, 1] and len(homes(app)) == 1


def test_each_map_has_its_own_homepage_button(app, monkeypatch, tmp_path):
    """Nem sempre ele quer todos os mapas do vídeo na Homepage."""
    show_video(app, tmp_path / "vs SR - 3-5")
    script = FakeScript(known_team())
    script.home = homepage(HIS)
    connect(monkeypatch, script)
    ours = buttons(app.results, gui_oficial.HOME_TEXT)
    assert len(ours) == 2 and not any(off(b) for b in ours)
    ours[1].invoke()                                          # só o 2º mapa
    assert all(off(b) for b in ours)
    pump(app)
    [window] = app.oficial.windows.values()
    record(app, window)
    assert ": Mapa 2 (Border)" in labels(window.win) and "Bank" not in text_of(window)
    rows = script.home["linhas"]
    assert [r[3] for r in rows] == ["Border", "Kafe"] and script.fresh == [[8]]
    ours[0].invoke()                                          # depois, o outro: embaixo dele, porque veio antes no vídeo
    pump(app)
    record(app)
    assert [r[3] for r in rows] == ["Border", "Bank", "Kafe"] and len(app.oficial.windows) == 2
    # com um mapa só, o botão dele basta
    result = video_result(tmp_path / "vs 5F - 3-6", maps=((WLS, "Bank"),))
    app.rows[0].result = result
    app.show_result(app.rows[0], result)
    app.root.update()
    assert not buttons(app.results, gui_oficial.HOME_ALL_TEXT) and len(buttons(app.results, gui_oficial.HOME_TEXT)) == 1


def test_homepage_differences_are_marked_like_the_others(app, monkeypatch, tmp_path):
    from dataclasses import replace

    script = FakeScript(known_team())
    bans = ("grim", "iq", "bb", "ash", "-", "zof", "mira", "jag", "azm", "kai", "ban", "smo")
    his = ["2027-03-05", "Five Fears", 1, "Border", "3x3", "4x2", "6x6", link(1, slip=9000), False, "dok", *bans[1:]]
    script.home = homepage(HIS, his)
    connect(monkeypatch, script)
    out = replace(map_out(), bans=bans)
    app.oficial._open("video", "vs Five Fears - 3/5", lambda say: items(tmp_path, out), gui_oficial.TO_HOME)
    pump(app)
    window = app.oficial.windows["homepage", "video"]
    assert [name for name, _ in window.groups.values()] == ["Placar", "Bans", "Link do mapa"]
    assert "round" not in window.tree.cget("displaycolumns") and "linha 8: " in text_of(window)
    line = window.groups[window.tree.get_children()[1]][1][0]
    window.tree.selection_set(line)
    app.root.update()
    assert window.detail.cget("text") == "Five Fears 03/05 Border, Ban 1 nosso (ATK): na planilha dok; no programa grim."
    window.mark_all.invoke()                                  # o link ele marca à mão
    window.replace_button.invoke()
    pump(app)
    row = script.home["linhas"][1]
    assert (row[HOME.index("RESULT")], row[9], row[7]) == ("7x5", "grim", link(1, slip=9000))
    assert [x.what for _, x in window.sending.clashes] == ["VOD LINK"]


def test_a_folder_to_the_homepage_and_an_old_script(app, monkeypatch, tmp_path):
    show_video(app, tmp_path / "conjunto" / "vs SR - 3-5")
    script = FakeScript(known_team())
    connect(monkeypatch, script)
    monkeypatch.setattr(gui_oficial.filedialog, "askdirectory", lambda **kw: str(tmp_path / "conjunto"))
    button(app.root, gui_oficial.HOME_FOLDER_TEXT).invoke()
    pump(app)
    [window] = app.oficial.windows.values()
    said = window.trouble.cget("text")
    assert "Não enviei: o código que está no Google é de uma versão antiga" in said and "Ligação com a planilha" in said
    script.home = homepage(HIS)                               # atualizou o código e tentou de novo
    window.again_button.invoke()
    pump(app)
    assert not window.trouble.cget("text") and script.log[-1] == "ler_homepage" and len(script.home["linhas"]) == 1


def test_a_folder_to_the_homepage_waits_for_his_choice(app, monkeypatch, tmp_path):
    """Numa pasta, nada vai para a Homepage sem ele marcar o mapa."""
    root = tmp_path / "conjunto"
    for n in range(10, 22, 2):                                # (com 5 vídeos ou mais, também sem a pergunta de antes)
        video_result(root / f"vs SR - 3-{n}", date=f"2027-03-{n}", video_id=f"videodia_{n}")
    video_result(root / "vs ACME - 3-25", "vs ACME - 3/25", "2027-03-25", ((WLS, "Labs"),), "videodaacme")
    script = FakeScript(known_team())
    script.home = homepage(HIS)
    connect(monkeypatch, script)
    monkeypatch.setattr(gui_oficial.filedialog, "askdirectory", lambda **kw: str(root))
    monkeypatch.setattr(gui_oficial.messagebox, "askyesno", lambda *a, **kw: pytest.fail("não é para perguntar"))
    button(app.root, gui_oficial.HOME_FOLDER_TEXT).invoke()
    pump(app)
    [window] = app.oficial.windows.values()
    assert script.log == ["ler", "ler_homepage"] and len(window.yes) == 13 and off(window.confirm_button)
    said = window.head.cget("text")
    assert "12 mapas para você escolher: só vão para a Homepage os que você marcar." in said
    assert "1 mapa espera a sua confirmação." in said and "Marque os que vão para a Homepage" in text_of(window)
    assert window.choose_button.cget("text") == "Marcar os sem dúvida"
    window.choose_button.invoke()                             # o do time novo ele marca à mão
    assert window.confirm_button.cget("text") == "Enviar os mapas marcados (12)"
    assert window.choose_button.cget("text") == "Desmarcar todos"
    window.choose_button.invoke()
    assert off(window.confirm_button)
    for i in (1, 4):
        window.yes[i].set(True)
    window._show_yes()
    window.confirm_button.invoke()
    pump(app)
    rows = script.home["linhas"]
    assert [(r[0], r[3]) for r in rows[:-1]] == [("2027-03-14", "Bank"), ("2027-03-10", "Border")]
    assert len(window.yes) == 11 and "10 mapas para você escolher" in window.head.cget("text")
    window.yes[0].set(True)                                   # mudou de ideia: mais um, depois
    window._show_yes()
    window.confirm_button.invoke()
    pump(app)
    assert (rows[-2][0], rows[-2][3], len(rows)) == ("2027-03-10", "Bank", 4)


def test_trying_again_on_the_list_sends_what_is_marked_now(app, monkeypatch, tmp_path):
    root = tmp_path / "conjunto"
    for n in (10, 12, 14):
        video_result(root / f"vs SR - 3-{n}", date=f"2027-03-{n}", maps=((WLS, "Bank"),), video_id=f"videodia_{n}")
    script = FakeScript(known_team())
    script.home = homepage(HIS)
    down = []

    def post(*args):
        if down:
            raise OSError("sem internet")
        return script(*args)

    connect(monkeypatch, post)
    monkeypatch.setattr(gui_oficial.filedialog, "askdirectory", lambda **kw: str(root))
    button(app.root, gui_oficial.HOME_FOLDER_TEXT).invoke()
    pump(app)
    [window] = app.oficial.windows.values()
    window.yes[0].set(True)
    window._show_yes()
    down.append(1)
    window.confirm_button.invoke()
    pump(app)
    assert "Não enviei" in window.trouble.cget("text") and window.yes[0].get() and window.again_button.winfo_ismapped()
    down.clear()
    window.yes[0].set(False)                                  # mudou de ideia: não é este, é o do dia 12
    window.yes[1].set(True)
    window._show_yes()
    window.again_button.invoke()
    pump(app)
    assert [r[0] for r in script.home["linhas"][:-1]] == ["2027-03-12"] and list(window.yes) == [0, 2]


def test_a_question_that_changed_comes_back_unmarked(app, monkeypatch, tmp_path):
    root = tmp_path / "conjunto"
    video_result(root / "vs SR - 3-10", date="2027-03-10", maps=((WLS, "Bank"),), video_id="videodia_10")
    video_result(root / "vs SR - 3-12", date="2027-03-12", maps=((WLS, "Bank"),), video_id="videodia_12")
    video_result(root / "vs ACME - 3-25", "vs ACME - 3/25", "2027-03-25", ((WLS, "Labs"),), "videodaacme")
    script = FakeScript(known_team())
    script.home = homepage(HIS)
    connect(monkeypatch, script)
    monkeypatch.setattr(gui_oficial.filedialog, "askdirectory", lambda **kw: str(root))
    button(app.root, gui_oficial.HOME_FOLDER_TEXT).invoke()
    pump(app)
    [window] = app.oficial.windows.values()
    window.choose_button.invoke()                             # os dois sem dúvida; o do time novo, à mão
    window.yes[2].set(True)
    window._show_yes()
    assert window.confirm_button.cget("text") == "Enviar os mapas marcados (3)"
    window.choose_button.invoke()                             # "Desmarcar todos" desmarca todos
    assert off(window.confirm_button) and not any(var.get() for var in window.yes.values())
    window.yes[0].set(True)
    window._show_yes()
    # alguém escreve o Bank do dia anterior antes do clique
    script.home["linhas"].append([*homepage(["2027-03-09", *HIS[1:3], "Bank", *HIS[4:]])["linhas"][-1]])
    window.confirm_button.invoke()
    pump(app)
    assert len(script.home["linhas"]) == 2 and not window.yes[0].get() and off(window.confirm_button)
    assert "A pergunta de 1 mapa marcado mudou" in window.trouble.cget("text")
    assert "a linha 8 tem Bank contra Shopify em 03/09, e o vídeo é de 03/10: é a deste mapa?" in text_of(window)


# ------------------------------------------------------------------ o veredito da live antes de enviar (0.17.66)

def _doubtful(falta=()):
    from r6rounds.veredito import Olhar, Veredito

    return Veredito((Olhar(1, "Bank", 4, ("Kills do Kason",), ("motivo",), 100.0, "", ("chave1",)),
                     Olhar(2, "Border", 7, ('Bomb ("?")',), ("motivo",), 200.0, "", ("chave2",))), falta)


def test_the_send_button_asks_when_the_live_has_rounds_to_look_at(app, monkeypatch, tmp_path):
    """O botão usa a mesma conta da janela: com round para olhar, ou com algo que não foi conferido, pergunta antes; o "não"
    não manda nada. O que ele já marcou como visto não é perguntado, e a live conferida vai direto."""
    from r6rounds.veredito import Veredito

    asked, sent, answer = [], [], [False]
    monkeypatch.setattr(gui_oficial.messagebox, "askyesno", lambda title, text, **kw: asked.append(text) or answer[0])
    connect(monkeypatch, FakeScript(known_team()))
    result = show_video(app, tmp_path / "live 1")
    monkeypatch.setattr(app.oficial, "_open", lambda *a, **kw: sent.append(kw.get("only")))
    result.veredito = _doubtful()
    app.oficial.send_result("video", result)
    assert not sent and asked == ['Olhe 2 rounds antes de enviar.\n- Bank round 4: Kills do Kason\n- Border round 7: Bomb ("?")\n\n'
                                  "Enviar mesmo assim?"]
    answer[0] = True                                          # ele sabe o que está mandando
    app.oficial.send_result("video", result)
    assert sent == [None] and len(asked) == 2
    app.oficial.send_result("video", result, match=result.maps[1])          # um mapa só: só os rounds dele
    assert "Olhe 1 round antes" in asked[2] and "Bank" not in asked[2]
    app.oficial.send_result("video", result, gui_oficial.TO_HOME)           # a Homepage não leva célula de round
    assert len(asked) == 3 and len(sent) == 3
    seen = {"chave1", "chave2"}
    monkeypatch.setattr(app.alerts, "seen", lambda key: seen)
    app.oficial.send_result("video", result)
    assert len(asked) == 3 and len(sent) == 4                 # tudo visto: vai direto
    result.veredito = _doubtful(("live de uma tela só",))     # ... menos o que o programa não conferiu
    app.oficial.send_result("video", result)
    assert "Não conferido: live de uma tela só." in asked[3]
    result.veredito = Veredito()
    app.oficial.send_result("video", result)
    result.veredito = None                                    # (sem a conferência: como sempre foi)
    app.oficial.send_result("video", result)
    assert len(asked) == 4 and len(sent) == 7


def test_a_folder_says_which_videos_are_not_ready(app, monkeypatch, tmp_path):
    """A pasta: a conta gravada em cada vídeo, com o "Já vi" dele. Vídeo sem veredito gravado vai como sempre foi."""
    from r6rounds import conferencia
    from r6rounds.veredito import Veredito

    results = tmp_path / "resultados"
    for n in range(3):
        video_result(results / f"live {n}", date=f"2027-03-0{n + 3}", maps=((WLS, "Bank"),))
        scrim_nova.gravar(results / f"live {n}", True)
    conferencia.gravar(results / "live 0", [], None, _doubtful())
    conferencia.gravar(results / "live 1", [], None, Veredito())
    script = FakeScript(known_team(), spare=70)
    script.home = homepage(HIS)
    connect(monkeypatch, script)
    monkeypatch.setattr(gui_oficial.filedialog, "askdirectory", lambda **kw: str(results))
    asked = []
    options = []
    monkeypatch.setattr(gui_oficial.messagebox, "askyesno",
                        lambda title, text, **kw: options.append(kw) or asked.append(text) and False)
    app.oficial.send_folder()
    pump(app)
    assert len(asked) == 1 and "1 vídeo ainda não está pronto para enviar:\n- live 0: Olhe 2 rounds antes de enviar." in asked[0]
    assert "live 1" not in asked[0] and "live 2" not in asked[0] and not app.oficial.windows
    assert options[0]["default"] == "no" and options[0]["icon"] == "warning"          # (um Enter não envia: como no de um vídeo só)


# ------------------------------------------------------------------ qual dos blocos, e uma pergunta por live (0.17.67)

@pytest.mark.parametrize("pick, first", [("É o das linhas 14 a 25", 14), ("É o das linhas 26 a 37", 26), (None, 38)])
def test_he_marks_which_block_it_is(app, monkeypatch, tmp_path, pick, first):
    """Dois blocos podem ser o do mapa: uma caixinha para cada um e a da scrim nova, e só uma fica marcada."""
    mine = [block("Five Fears", "2027-03-05", tier=1, rounds={1: {"Strat": f"Plano {n}"}}) for n in (1, 2)]
    script = FakeScript(known_team(), *mine, spare=30)
    connect(monkeypatch, script)
    app.oficial._open("video", "vs Five Fears - 3/5", lambda say: items(tmp_path, map_out(video="live 1")))
    pump(app)
    window = app.oficial.windows["video"]
    boxes = {**window.places[0], None: window.no[0]}
    assert list(boxes) == ["É o das linhas 14 a 25", "É o das linhas 26 a 37", None] and off(window.confirm_button)
    for var in (*boxes.values(), boxes[pick]):
        var.set(True)
        window._picked(0, var)
        assert [v.get() for v in boxes.values()].count(True) == 1 and var.get()
    window.confirm_button.invoke()
    pump(app)
    assert not window.sending.waiting and script.get(first, "Map") == "Border"
    assert [script.get(row, "Map") for row in (14, 26, 38) if row != first] == ["", ""]


def test_the_question_of_the_whole_live_has_one_box(app, monkeypatch, tmp_path):
    """O time que nunca apareceu: a pergunta sai no primeiro mapa, os outros dizem que vale a de cima, e um sim leva todos."""
    script = FakeScript(known_team(), spare=30)
    connect(monkeypatch, script)
    maps = [map_out(name, team="LOBOS", video="live 1") for name in ("Border", "Bank")]
    app.oficial._open("video", "vs Lobos - 3/5", lambda say: items(tmp_path, *maps))
    pump(app)
    window = app.oficial.windows["video"]
    assert list(window.yes) == [0] and "A resposta vale também para Bank." in text_of(window)
    assert "vale a resposta do Border, em cima" in text_of(window)
    window.yes[0].set(True)
    window._show_yes()
    assert "(2)" in window.confirm_button.cget("text")
    window.confirm_button.invoke()
    pump(app)
    assert not window.sending.waiting and [script.get(row, "Map") for row in (14, 26)] == ["Border", "Bank"]
