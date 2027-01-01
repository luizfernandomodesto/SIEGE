"""A aba "Alertas" da janela (0.17.62): o que a conferência deixou em dúvida, uma linha por alerta.

Os alertas aqui são montados à mão (``conferencia.Alerta``), com nomes, vídeos e links inventados: a aba só mostra o
que recebe em ``JobResult.alerts`` ou lê do ``alertas.json`` de uma pasta.
"""

import json
import time
import types

import pytest

from r6rounds import conferencia as C

LINK = "https://www.youtube.com/watch?v=INVENTADO{:02d}&t={}s"


def _alert(level, mapa, round_no, cell, *, name="Bank", player="", read="", why="motivo inventado", t=None, link=None,
           video=1, children=(), rule="regra_inventada"):
    if t is None and mapa:
        t = 100.0 * mapa + 10.0 * round_no
    if link is None:
        link = LINK.format(video, int(t)) if t is not None else ""
    return C.Alerta(regra=rule, nivel=level, mapa=mapa, mapa_nome=name if mapa else "", round=round_no, celula=cell,
                    jogador=player, leu=read, motivo=why, t=t, link=link, filhos=tuple(children))


def _result(tmp_path, name, alerts, *, make=True):
    """Um vídeo pronto inventado (sem mapas: para o bloco dele nos resultados, veja ``_with_maps``)."""
    out = tmp_path / "resultados" / name
    if make:
        out.mkdir(parents=True, exist_ok=True)
    return types.SimpleNamespace(source=types.SimpleNamespace(title=f"vs Inventados - {name}", video_id=""), maps=[],
                                 out_dir=out, alerts=alerts, checks=None, answers_error=None, kills_note=None)


def _with_maps(tmp_path, name, alerts, results="WLWLWLWLWLWL"):
    from test_rounds import _video

    from r6rounds.job import JobResult
    from r6rounds.rounds import build_rounds
    from r6rounds.video import VideoSource

    out = tmp_path / "resultados" / name
    out.mkdir(parents=True, exist_ok=True)
    maps = build_rounds(_video(results))
    maps[0].name = "Bank"
    return JobResult(VideoSource(path=tmp_path / f"{name}.mp4", title=f"vs Inventados - {name}", date="2026-12-28"),
                     maps, out, alerts=alerts)


@pytest.fixture
def app(tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")
    monkeypatch.setenv("APPDATA", str(tmp_path / "config"))
    monkeypatch.chdir(tmp_path)
    from r6rounds import gui, gui_alertas

    opened = []
    monkeypatch.setattr(gui_alertas.webbrowser, "open", lambda url, *a, **kw: opened.append(url) or True)
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("sem tela")
    try:
        window = gui.build(root)
        window.opened = opened
        window.errors = []
        root.report_callback_exception = lambda *exc: window.errors.append(exc)
        root.update()
        yield window
        assert not window.errors, window.errors
    finally:
        root.destroy()


def _rows(panel, parent=""):
    """As linhas da tabela, de cima para baixo: (nível na árvore, texto, valores)."""
    out = []

    def walk(item, depth):
        for child in panel.tree.get_children(item):
            out.append((depth, panel.tree.item(child, "text"), tuple(str(v) for v in panel.tree.item(child, "values"))))
            walk(child, depth + 1)
    walk(parent, 0)
    return out


def _item(panel, **want):
    """A linha da tabela do alerta com esses campos (round=..., celula=...); ``child`` escolhe o round de um agrupado."""
    child = want.pop("child", None)
    for item, node in panel.nodes.items():
        alert = node.alert
        if alert is None or any(getattr(alert, key) != value for key, value in want.items()):
            continue
        if (node.child[0] if node.child is not None else None) == child:
            return item
    raise AssertionError(want)


def _video_item(panel, row_id):
    return next(item for item, node in panel.nodes.items() if node.alert is None and len(node.key) == 1
                and node.video.row_id == row_id)


def _double_click(app, item, column="why"):
    panel = app.alerts
    app.tabs.select(panel.page)
    panel.tree.see(item)
    app.root.update()
    x, y, width, height = panel.tree.bbox(item, column)
    # (o Tk não deixa gerar "<Double-1>": dois cliques seguidos no mesmo ponto, e ele mesmo reconhece o duplo)
    app.clicks = getattr(app, "clicks", 0) + 1
    for n in range(2):
        when = 10_000 * app.clicks + 60 * n
        panel.tree.event_generate("<ButtonPress-1>", x=x + width // 2, y=y + height // 2, time=when)
        panel.tree.event_generate("<ButtonRelease-1>", x=x + width // 2, y=y + height // 2, time=when + 20)
    app.root.update()


def _detail(panel):
    return panel.detail.get("1.0", "end").strip()


def test_the_window_has_the_two_tabs(app):
    """Pedido do analista (28/12): as dúvidas numa ABA nova. A 1ª aba é a janela de sempre, com os mesmos nomes."""
    from r6rounds import gui, gui_alertas

    tabs = app.tabs
    assert [tabs.tab(i, "text") for i in range(tabs.index("end"))] == ["Fila e resultados", "Alertas",
                                                                         "Regiões e Tiers"]       # (0.17.67)
    assert tabs.select() == str(app.main) and tabs.tabs()[1] == str(app.alerts.page)
    for name in ("table", "table_canvas", "results", "results_canvas", "summary", "run_button", "log_box"):
        assert str(getattr(app, name)).startswith(str(app.main)), name
    # o cabeçalho (título, modo escuro, atualização) fica fora das abas: vale para as duas
    assert not str(app.theme_button).startswith(str(tabs)) and not str(app.update_button).startswith(str(tabs))
    panel = app.alerts
    assert isinstance(panel, gui_alertas.AlertsPanel) and gui.QUEUE_TAB == "Fila e resultados"
    assert panel.summary.cget("text") == gui_alertas.EMPTY and not panel.tree.get_children()
    assert panel.tree.cget("columns") == ("round", "what", "level", "read", "why", "time")
    assert [panel.tree.heading(c, "text") for c in ("#0",) + panel.tree.cget("columns")] == [
        "Vídeo / Mapa", "Round", "O quê", "Nível", "O programa leu", "Por quê", "Hora"]
    # os três filtros ("só para saber" desmarcado), "Esconder os já vistos" e os botões
    assert {level: var.get() for level, var in panel.levels.items()} == {C.DUVIDA: True, C.CONFERIR: True, C.SABER: False}
    assert panel.hide_seen.get() is False
    assert [b.cget("text") for b in (panel.folder_button, panel.open_button, panel.copy_button, panel.seen_button)] == [
        "Abrir uma pasta...", "Abrir no YouTube", "Copiar o link", "Já vi"]
    for button in (panel.open_button, panel.copy_button, panel.seen_button):
        assert "disabled" in button.state()                   # nada escolhido: nada para abrir nem marcar
    assert _detail(panel) == gui_alertas.HINT


def test_one_line_per_alert_in_the_order_he_fills_the_sheet(app, tmp_path):
    """Uma linha por alerta: os vídeos na ordem da fila, os mapas na ordem do vídeo, os rounds de 1 a 12 e, no round,
    "?" antes de conferir antes de só para saber. O título da aba conta os "?" e os de conferir que faltam ver."""
    panel = app.alerts
    first, second = app.rows[0], app.add_row("https://www.youtube.com/watch?v=INVENTADO02")
    alerts_2 = [_alert(C.CONFERIR, 1, 3, "Kills", name="Villa", player="Fulano", read="2", video=2)]
    alerts_1 = [
        _alert(C.SABER, 2, 5, "Obj", name="Kafe", read="sem nome", why="só o aviso de plant"),
        _alert(C.CONFERIR, 2, 2, "OPK", name="Kafe", read="Beltrano", why="duas linhas juntas no feed"),
        _alert(C.DUVIDA, 2, 2, "Bomb", name="Kafe", read="?", why="a bomb não apareceu na live"),
        _alert(C.CONFERIR, 1, 12, "W/L", read="W", why="banner lido numa tela só"),
        _alert(C.DUVIDA, 1, 4, "Kills", player="Sicrano", read="6", why="mais de 5 kills no round", t=3725.0),
        _alert(C.CONFERIR, 0, 0, "Adversário", read="Inventados", why="nome lido só do título", t=None, link=""),
    ]
    panel.show(second, _result(tmp_path, "video2", alerts_2))      # (o 2º da fila fica pronto primeiro)
    panel.show(first, _result(tmp_path, "video1", alerts_1))
    assert _rows(panel) == [
        (0, "Vídeo 1: vs Inventados - video1", ("", "5 de 6 alertas", "", "", "", "")),
        (1, "vídeo inteiro", ("", "Adversário", "conferir", "Inventados", "nome lido só do título", "")),
        (1, "Bank (2)", ()),
        (2, "Bank", ("4", "Kills (Sicrano)", '"?"', "6", "mais de 5 kills no round", "1:02:05")),
        (2, "Bank", ("12", "W/L", "conferir", "W", "banner lido numa tela só", "3:40")),
        (1, "Kafe (2)", ()),
        (2, "Kafe", ("2", "Bomb", '"?"', "?", "a bomb não apareceu na live", "3:40")),
        (2, "Kafe", ("2", "OPK", "conferir", "Beltrano", "duas linhas juntas no feed", "3:40")),
        (0, "Vídeo 2: vs Inventados - video2", ("", "1 alerta", "", "", "", "")),
        (1, "Villa (1)", ()),
        (2, "Villa", ("3", "Kills (Fulano)", "conferir", "2", "motivo inventado", "2:10")),
    ]
    assert app.tabs.tab(panel.page, "text") == "Alertas (6)"       # 2 "?" + 4 de conferir; o "só para saber" não conta
    assert panel.summary.cget("text") == '7 alertas em 2 vídeos: 2 com "?", 4 para conferir, 1 só para saber.'
    assert panel.pending() == 6 and panel.pending(first.id) == 5 and panel.pending(second.id) == 1
    # com o "só para saber" marcado ele entra, no lugar dele (depois dos outros do round, no mapa dele)
    panel.levels[C.SABER].set(True)
    panel.refresh()
    kafe = [row for row in _rows(panel) if row[1] == "Kafe"]
    assert [row[2][:3] for row in kafe] == [("2", "Bomb", '"?"'), ("2", "OPK", "conferir"), ("5", "Obj", "só para saber")]
    assert _rows(panel)[0][1:] == ("Vídeo 1: vs Inventados - video1", ("", "6 alertas", "", "", "", ""))
    assert app.tabs.tab(panel.page, "text") == "Alertas (6)"
    # só os "?": os mapas sem "?" somem, a conta do vídeo diz quantos ficaram de fora
    panel.levels[C.CONFERIR].set(False)
    panel.levels[C.SABER].set(False)
    panel.refresh()
    assert [row[1] for row in _rows(panel)] == ["Vídeo 1: vs Inventados - video1", "Bank (1)", "Bank", "Kafe (1)", "Kafe",
                                                "Vídeo 2: vs Inventados - video2"]
    assert [row[2][1] for row in _rows(panel) if row[0] == 0] == ["2 de 6 alertas", "0 de 1 alerta"]


def test_the_chosen_alert_is_shown_in_full(app, tmp_path):
    """Na tabela o texto comprido sai cortado: embaixo, o alerta escolhido por extenso, com o que vai para a planilha."""
    panel = app.alerts
    long_why = "o relógio do plant e o do fim do round não fecham: " + "a conta não bate; " * 12
    panel.show(app.rows[0], _result(tmp_path, "video1", [
        _alert(C.DUVIDA, 1, 4, "Bomb", read="?", why=long_why, t=3725.0),
        _alert(C.CONFERIR, 1, 5, "Kills", player="Fulano", read="3", why="linha do feed lida pela metade"),
        _alert(C.SABER, 1, 6, "Obj", read="sem nome", why="só o aviso de plant", link=""),
        _alert(C.CONFERIR, 0, 0, "Adversário", read="Inventados", why="nome lido só do título"),
    ]))
    # o agrupado de um vídeo de arquivo (os rounds dele sem link): a setinha mostra a hora de cada um
    panel.show(app.add_row("C:/videos/inventado.mp4"), _result(tmp_path, "video2", [
        _alert(C.CONFERIR, 1, 0, "Lado", why="lado não lido em 2 rounds", t=0.0, link="",
               children=[(1, 0.0, ""), (2, 200.0, "")]),
    ]))
    panel.levels[C.SABER].set(True)
    panel.refresh()
    panel.tree.selection_set(_item(panel, celula="Lado"))
    app.root.update()
    assert ("No vídeo: 0:00 (vídeo de arquivo: sem link). Vale para 2 rounds: abra a setinha da linha para ver a hora "
            "de cada um.") in _detail(panel)
    panel.remove(app.rows[1].id)
    panel.tree.selection_set(_item(panel, round=4))
    app.root.update()
    text = _detail(panel)
    assert text.startswith("Vídeo 1: vs Inventados - video1: Bank, round 4, Bomb")
    assert "O programa leu: ?" in text and f"Por quê: {long_why}" in text
    assert 'Vai como "?" para a planilha' in text and "No vídeo: 1:02:05." in text
    panel.tree.selection_set(_item(panel, round=5))
    app.root.update()
    assert "Kills (Fulano)" in _detail(panel) and "O valor lido foi mantido: confira no vídeo." in _detail(panel)
    panel.tree.selection_set(_item(panel, round=6))
    app.root.update()
    # (hora sem link: o vídeo é um arquivo, não dá para abrir no ponto)
    assert "O valor lido foi mantido (é só para saber). No vídeo: 2:40 (vídeo de arquivo: sem link)." in _detail(panel)
    assert "disabled" in panel.open_button.state() and "disabled" in panel.copy_button.state()
    assert "disabled" not in panel.seen_button.state()
    panel.tree.selection_set(_item(panel, celula="Adversário"))
    app.root.update()
    assert _detail(panel).startswith("Vídeo 1: vs Inventados - video1: vídeo inteiro, Adversário")
    assert "O valor lido foi mantido: confira no vídeo. Sem link para este alerta." in _detail(panel)
    panel.tree.selection_set(_video_item(panel, app.rows[0].id))
    app.root.update()
    assert '4 alertas: 1 com "?", 2 para conferir, 1 só para saber.' in _detail(panel)
    assert "disabled" in panel.open_button.state()                 # a linha do vídeo não tem um ponto para abrir


def test_double_click_opens_the_video_at_the_alert_https_only(app, tmp_path):
    """Dois cliques na linha abrem o vídeo no ponto do alerta; o agrupado por mapa abre em cada round dele. Só link
    ``https://``: o que vier diferente (um arquivo, um endereço malformado) não é aberto nem copiado."""
    panel = app.alerts
    children = [(2, 320.0, LINK.format(1, 320)), (7, 870.0, LINK.format(1, 870))]
    panel.show(app.rows[0], _result(tmp_path, "video1", [
        _alert(C.DUVIDA, 1, 4, "Bomb", read="?", t=450.0),
        _alert(C.CONFERIR, 1, 5, "Kills", link="http://exemplo.invalid/video"),
        _alert(C.CONFERIR, 1, 6, "OPK", link="file:///C:/video.mp4"),
        _alert(C.CONFERIR, 1, 8, "W/L", link="javascript:alert(1)"),
        _alert(C.CONFERIR, 1, 0, "Lado", read="DEF", why="os bans votam o outro lado", t=None, link="", children=children),
    ]))
    good = _item(panel, round=4)
    _double_click(app, good)
    assert app.opened == [LINK.format(1, 450)]
    _double_click(app, good, column="#0")                          # (em qualquer coluna da linha)
    assert app.opened == [LINK.format(1, 450)] * 2
    for round_no in (5, 6, 8):
        item = _item(panel, round=round_no)
        _double_click(app, item)
        panel.tree.selection_set(item)
        app.root.update()
        assert "disabled" in panel.open_button.state() and "disabled" in panel.copy_button.state()
        assert panel.open_link() is False
    assert app.opened == [LINK.format(1, 450)] * 2
    # o agrupado: os rounds dele embaixo, cada um com a hora e o link dele
    group = _item(panel, celula="Lado")
    assert [(panel.tree.item(c, "text"), panel.tree.set(c, "time")) for c in panel.tree.get_children(group)] == [
        ("round 2", "5:20"), ("round 7", "14:30")]
    panel.tree.item(group, open=True)
    _double_click(app, _item(panel, celula="Lado", child=7))
    assert app.opened[-1] == LINK.format(1, 870) and len(app.opened) == 3
    assert panel.tree.item(group, "open")
    _double_click(app, group)                 # (a linha do grupo não tem link: nada abre, e ela fecha como sempre)
    assert len(app.opened) == 3 and not panel.tree.item(group, "open")
    panel.tree.selection_set(group)
    app.root.update()
    assert "Vale para 2 rounds: abra a setinha da linha para ir a cada um." in _detail(panel)
    assert "Sem link" not in _detail(panel) and "disabled" in panel.open_button.state()
    _double_click(app, _video_item(panel, app.rows[0].id))
    assert len(app.opened) == 3
    panel.tree.item(group, open=True)
    # os botões: "Abrir no YouTube" e "Copiar o link" valem para a linha escolhida
    panel.tree.selection_set(_item(panel, celula="Lado", child=2))
    app.root.update()
    panel.open_button.invoke()
    panel.copy_button.invoke()
    assert app.opened[-1] == LINK.format(1, 320)
    assert app.root.clipboard_get() == LINK.format(1, 320) and app.status.get() == "Link copiado."


def test_seen_is_saved_in_the_video_folder_and_read_again(app, tmp_path):
    """"Já vi" deixa o alerta cinza, tira do contador e grava as chaves em ``alertas_vistos.json``, na pasta do vídeo:
    analisado de novo (ou a pasta aberta outro dia), o que ele já viu continua visto."""
    from r6rounds import gui_alertas

    panel = app.alerts
    row = app.rows[0]
    alerts = [_alert(C.DUVIDA, 1, 4, "Bomb", read="?"), _alert(C.CONFERIR, 1, 5, "Kills", player="Fulano"),
              _alert(C.CONFERIR, 1, 9, "OPK"), _alert(C.SABER, 1, 9, "Obj")]
    result = _result(tmp_path, "video1", alerts)
    saved = result.out_dir / C.VISTOS
    panel.show(row, result)
    assert app.tabs.tab(panel.page, "text") == "Alertas (3)" and not saved.exists()
    panel.tree.selection_set(_item(panel, round=4))
    app.root.update()
    assert panel.seen_button.cget("text") == "Já vi"
    panel.seen_button.invoke()
    assert json.loads(saved.read_text(encoding="utf-8")) == {"formato": 1, "vistos": [C.chave(alerts[0])]}
    assert app.tabs.tab(panel.page, "text") == "Alertas (2)"
    item = _item(panel, round=4)
    assert panel.tree.item(item, "tags") == (gui_alertas.SEEN,) and panel.tree.selection() == (item,)
    assert panel.seen_button.cget("text") == "Desfazer o já vi" and "Você já viu." in _detail(panel)
    assert "(1 já visto)" in panel.summary.cget("text")
    # a linha do vídeo vale por todos os que estão à vista embaixo dela (o "só para saber", escondido, fica de fora)
    panel.tree.selection_set(_video_item(panel, row.id))
    app.root.update()
    assert panel.seen_button.cget("text") == "Já vi"
    panel.seen_button.invoke()
    assert set(json.loads(saved.read_text(encoding="utf-8"))["vistos"]) == {C.chave(a) for a in alerts[:3]}
    assert app.tabs.tab(panel.page, "text") == "Alertas" and panel.pending() == 0
    # o vídeo analisado de novo (os mesmos alertas, objetos novos): continuam vistos, lidos do arquivo
    panel.show(row, _result(tmp_path, "video1", [_alert(C.DUVIDA, 1, 4, "Bomb", read="?"),
                                                 _alert(C.CONFERIR, 1, 7, "Kills", player="Beltrano")]))
    assert app.tabs.tab(panel.page, "text") == "Alertas (1)"
    assert panel.tree.item(_item(panel, round=4), "tags") == (gui_alertas.SEEN,)
    assert panel.tree.item(_item(panel, round=7), "tags") in ("", ())
    # "Esconder os já vistos": a linha some; marcando mais um, a escolha passa para o seguinte
    panel.hide_seen.set(True)
    panel.refresh()
    assert [r[2][0] for r in _rows(panel) if r[0] == 2] == ["7"]
    panel.hide_seen.set(False)
    panel.refresh()
    # desfazer: sai do arquivo; sem nenhum visto, o arquivo some
    panel.tree.selection_set(_item(panel, round=4))
    app.root.update()
    panel.seen_button.invoke()
    assert app.tabs.tab(panel.page, "text") == "Alertas (2)"
    assert set(json.loads(saved.read_text(encoding="utf-8"))["vistos"]) == {C.chave(a) for a in alerts[1:3]}
    assert gui_alertas.write_seen(result.out_dir, set()) is True and not saved.exists()
    # arquivo estragado ou de outro formato não derruba a aba: lê como "nada visto"
    saved.write_text("{isto não é json", encoding="utf-8")
    assert gui_alertas.read_seen(result.out_dir) == set()
    saved.write_text('{"vistos": "tudo"}', encoding="utf-8")
    assert gui_alertas.read_seen(result.out_dir) == set()
    # vídeo cuja pasta não existe mais: o "já vi" vale na janela, e a pasta não é criada só para isso
    other = app.add_row("https://www.youtube.com/watch?v=INVENTADO02")
    gone = _result(tmp_path, "sumiu", [_alert(C.DUVIDA, 1, 1, "Bomb", video=2)], make=False)
    panel.show(other, gone)
    panel.tree.selection_set(_item(panel, round=1))
    app.root.update()
    panel.seen_button.invoke()
    assert panel.pending(other.id) == 0 and not gone.out_dir.exists()


def test_hiding_the_seen_ones_moves_to_the_next_alert(app, tmp_path):
    """Com "Esconder os já vistos", cada "Já vi" some com a linha e deixa a seguinte escolhida: ele vai descendo a lista
    sem procurar onde estava."""
    panel = app.alerts
    panel.show(app.rows[0], _result(tmp_path, "video1", [_alert(C.DUVIDA, 1, n, "Bomb") for n in (1, 2, 3)]))
    panel.hide_seen.set(True)
    panel.refresh()
    panel.tree.selection_set(_item(panel, round=1))
    for left, following in ((2, 2), (1, 3)):
        app.root.update()
        panel.seen_button.invoke()
        assert panel.pending() == left
        assert panel.tree.selection() == (_item(panel, round=following),)
    app.root.update()
    panel.seen_button.invoke()
    assert panel.pending() == 0 and panel.tree.selection() == ()
    assert _rows(panel) == [(0, "Vídeo 1: vs Inventados - video1", ("", "0 de 3 alertas", "", "", "", ""))]


def test_open_a_folder_reads_the_saved_alerts_and_tells_the_old_runs(app, tmp_path, monkeypatch):
    """"Abrir uma pasta...": os alertas gravados em cada pasta de vídeo (``alertas.json``), com o que ele já viu. Pasta
    rodada antes da 0.17.62 não tem o arquivo: aparece com o aviso, e não como "nenhum alerta"."""
    from r6rounds import gui_alertas
    from r6rounds.report import SHEET_FILE

    panel = app.alerts
    batch = tmp_path / "conjunto_inventado"
    folders = {name: batch / part / name for name, part in (("video_a", "conjunto_inventado_parte_1"),
                                                           ("video_b", "conjunto_inventado_parte_1"),
                                                           ("video_c", "conjunto_inventado_parte_2"))}
    for folder in folders.values():
        folder.mkdir(parents=True)
        (folder / SHEET_FILE).write_bytes(b"")
    alerts = [_alert(C.DUVIDA, 1, 4, "Bomb", read="?", children=[(4, 440.0, LINK.format(1, 440))]),
              _alert(C.CONFERIR, 2, 1, "Kills", name="Kafe", player="Fulano", read="3")]
    C.gravar(folders["video_a"], alerts, types.SimpleNamespace(video_id="INVENTADO01", title="vs Inventados - 28/12"))
    C.gravar(folders["video_c"], [], types.SimpleNamespace(video_id="INVENTADO03", title="vs Outros - 27/12"))
    assert gui_alertas.write_seen(folders["video_a"], {C.chave(alerts[1])})
    monkeypatch.setattr(gui_alertas.filedialog, "askdirectory", lambda **kw: str(batch))
    panel.folder_button.invoke()
    assert [(text, values[1], values[4]) for depth, text, values in _rows(panel) if depth == 0] == [
        ("vs Inventados - 28/12", "2 alertas", ""),
        ("video_b", "", "rodada antes da 0.17.62: sem alertas gravados"),
        ("vs Outros - 27/12", "nenhum alerta", ""),
    ]
    assert app.tabs.tab(panel.page, "text") == "Alertas (1)"       # o de conferir já estava visto
    assert panel.summary.cget("text") == ('2 alertas em 2 vídeos: 1 com "?", 1 para conferir (1 já visto); '
                                          '1 vídeo de rodada antes da 0.17.62: sem alertas gravados.')
    assert "3 vídeos" in app.status.get() and "rodada antes da 0.17.62" in app.status.get()
    assert panel.tree.item(_item(panel, round=1), "tags") == (gui_alertas.SEEN,)
    old = next(item for item, node in panel.nodes.items() if node.video.alerts is None)
    panel.tree.selection_set(old)
    app.root.update()
    assert "Rodada antes da 0.17.62: sem alertas gravados." in _detail(panel) and "analise o vídeo de novo" in _detail(panel)
    assert "disabled" in panel.seen_button.state()
    # o alerta lido do arquivo abre o link como o da fila, e o "Já vi" grava na pasta daquele vídeo
    _double_click(app, _item(panel, round=4, child=4))
    assert app.opened == [LINK.format(1, 440)]
    panel.tree.selection_set(_item(panel, round=4, child=None))
    app.root.update()
    panel.seen_button.invoke()
    assert gui_alertas.read_seen(folders["video_a"]) == {C.chave(a) for a in alerts}
    assert app.tabs.tab(panel.page, "text") == "Alertas"
    # um vídeo da fila com a mesma pasta não aparece duas vezes; outra pasta aberta entra no lugar da de antes
    row = app.rows[0]
    panel.show(row, types.SimpleNamespace(source=types.SimpleNamespace(title="vs Inventados - 28/12"), maps=[],
                                          out_dir=folders["video_a"], alerts=alerts))
    assert [text for depth, text, _ in _rows(panel) if depth == 0] == [
        "Vídeo 1: vs Inventados - 28/12", "video_b", "vs Outros - 27/12"]
    assert panel.open_folder(batch) == 3
    assert [text for depth, text, _ in _rows(panel) if depth == 0] == [
        "Vídeo 1: vs Inventados - 28/12", "video_b", "vs Outros - 27/12"]
    assert panel.open_folder(batch / "conjunto_inventado_parte_2") == 1
    assert [text for depth, text, _ in _rows(panel) if depth == 0] == ["Vídeo 1: vs Inventados - 28/12",
                                                                      "vs Outros - 27/12"]
    empty = tmp_path / "vazia"
    empty.mkdir()
    assert panel.open_folder(empty) == 0 and "não achei vídeo analisado" in app.status.get()
    assert [text for depth, text, _ in _rows(panel) if depth == 0] == ["Vídeo 1: vs Inventados - 28/12"]
    monkeypatch.setattr(gui_alertas.filedialog, "askdirectory", lambda **kw: "")     # (ele desistiu: nada muda)
    panel.folder_button.invoke()
    assert len(panel.videos) == 1


def test_a_video_analyzed_again_replaces_its_alerts(app, tmp_path):
    """Analisado de novo, o vídeo fica com os alertas novos no lugar dos antigos; tirado da fila (ou com erro na
    análise nova), sai da aba."""
    panel = app.alerts
    first, second = app.rows[0], app.add_row("https://www.youtube.com/watch?v=INVENTADO02")
    first.link.set("https://www.youtube.com/watch?v=INVENTADO01")
    panel.show(first, _result(tmp_path, "video1", [_alert(C.DUVIDA, 1, n, "Bomb") for n in (1, 2, 3)]))
    panel.show(second, _result(tmp_path, "video2", [_alert(C.CONFERIR, 1, 6, "Kills", video=2)]))
    assert app.tabs.tab(panel.page, "text") == "Alertas (4)"
    panel.show(first, _result(tmp_path, "video1", [_alert(C.CONFERIR, 1, 9, "OPK")]))
    assert [r[2][:2] for r in _rows(panel) if r[0] == 2] == [("9", "OPK"), ("6", "Kills")]
    assert app.tabs.tab(panel.page, "text") == "Alertas (2)"
    # um vídeo sem alerta nenhum aparece, dizendo isso (a conferência rodou e não achou nada)
    panel.show(first, _result(tmp_path, "video1", []))
    assert _rows(panel)[0] == (0, "Vídeo 1: vs Inventados - video1", ("", "nenhum alerta", "", "", "", ""))
    assert app.tabs.tab(panel.page, "text") == "Alertas (1)"
    # erro na análise nova: os alertas antigos dele não ficam na aba
    app.queue.put(("row_error", (second.id, "erro inventado", None)))
    app.poll()
    assert [text for depth, text, _ in _rows(panel) if depth == 0] == ["Vídeo 1: vs Inventados - video1"]
    assert app.tabs.tab(panel.page, "text") == "Alertas"
    # tirado da fila: sai da aba
    app.remove_row(first)
    assert _rows(panel) == [] and not panel.videos
    # um resultado que a aba não sabe mostrar não para a janela: vai para o log
    logged = []
    app.log = logged.append
    panel.show(app.rows[0], types.SimpleNamespace(alerts=[_alert(C.DUVIDA, 1, 1, "Bomb")], out_dir=None))
    assert len(logged) == 1 and logged[0].startswith("Alertas: a aba falhou (AttributeError)")
    assert not panel.videos


def _texts(widget):
    out = []
    for w in widget.winfo_children():
        if "text" in w.keys():
            out.append(str(w.cget("text")))
        out += _texts(w)
    return out


def _label(widget, start):
    """A etiqueta cujo texto começa assim."""
    found = [w for w in widget.winfo_children() if "text" in w.keys() and str(w.cget("text")).startswith(start)]
    return found[0] if found else next((x for w in widget.winfo_children() if (x := _label(w, start)) is not None), None)


def _verdict(alerts, falta=()):
    """O veredito com os alertas que pedem para olhar, um por round."""
    from r6rounds.veredito import Olhar, Veredito

    return Veredito(tuple(Olhar(a.mapa, a.mapa_nome, a.round, (a.celula,), (a.motivo,), a.t, a.link, (C.chave(a),))
                          for a in alerts if a.nivel != C.SABER), falta)


def test_the_video_block_shows_the_verdict_of_the_live(app, tmp_path):
    """No bloco do vídeo, nos resultados (0.17.66): "pode enviar" ou "Olhe N rounds", com a lista curta (o clique abre o vídeo no
    ponto) e o que não foi conferido. O clique na frase leva para a aba, no vídeo, e a lista acompanha o "Já vi". Vídeo sem a
    conferência (``alerts`` None) continua com o aviso de antes."""
    panel = app.alerts
    first, second, third = app.rows[0], app.add_row("https://www.youtube.com/watch?v=INVENTADO02"), app.add_row(
        "https://www.youtube.com/watch?v=INVENTADO03")
    alerts = [_alert(C.DUVIDA, 1, 4, "Bomb", read="?"), _alert(C.CONFERIR, 1, 5, "Kills"), _alert(C.SABER, 1, 6, "Obj")]
    with_alerts, clean, old = (_with_maps(tmp_path, "video1", alerts), _with_maps(tmp_path, "video2", []),
                               _with_maps(tmp_path, "video3", None))
    with_alerts.veredito, clean.veredito = _verdict(alerts), _verdict([])
    old.maps[0].rounds[3].result = "?"
    for row, result in ((first, with_alerts), (second, clean), (third, old)):
        app.queue.put(("row_done", (row.id, result)))
    app.poll()
    app.root.update()
    texts = _texts(first.result_frame)
    assert "Olhe 2 rounds antes de enviar." in texts
    listed = [t for t in texts if t.startswith("• ")]
    assert len(listed) == 2 and "round 4: Bomb" in listed[0] and "round 5: Kills" in listed[1]
    assert "Conferida: pode enviar para a oficial." in _texts(second.result_frame)
    assert not [t for t in _texts(second.result_frame) if t.startswith("• ") or "Não conferido" in t]
    assert "1 round(s) com '?': confira no relatório" in _texts(third.result_frame)
    assert not [t for t in _texts(third.result_frame) if "enviar para a oficial." in t or "Olhe" in t]
    assert app.tabs.tab(panel.page, "text") == "Alertas (2)" and not panel.has(third.id)
    # o clique no round: o vídeo, no ponto do alerta
    _label(first.result_frame, "• ").event_generate("<Button-1>", x=2, y=2)
    app.root.update()
    assert app.opened == [alerts[0].link]
    # o clique na frase: a aba, com o vídeo escolhido, e o veredito na linha dele
    _label(first.result_frame, "Olhe 2").event_generate("<Button-1>", x=2, y=2)
    app.root.update()
    assert app.tabs.select() == str(panel.page)
    top = _video_item(panel, first.id)
    assert panel.tree.selection() == (top,) and "Olhe 2 rounds antes de enviar." in panel.tree.item(top, "values")
    # o "Já vi": um visto, falta 1; os dois, pode enviar
    panel.tree.selection_set(_item(panel, round=4))
    app.root.update()
    panel.seen_button.invoke()
    assert "Olhe 1 round antes de enviar." in _texts(first.result_frame)
    panel.tree.selection_set(_item(panel, round=5))
    app.root.update()
    panel.seen_button.invoke()
    assert "Você já viu 2 rounds: pode enviar para a oficial." in _texts(first.result_frame)
    assert not [t for t in _texts(first.result_frame) if t.startswith("• ")]


def test_a_long_list_is_cut_and_what_was_not_checked_is_said(app, tmp_path):
    """Muitos rounds: o bloco mostra só os primeiros e diz quantos faltam. O que não foi conferido fica por escrito, e nem com tudo
    visto a live sai como "pode enviar"."""
    from r6rounds import gui

    alerts = [_alert(C.CONFERIR, 1, n, "Kills") for n in range(1, 10)]
    result = _with_maps(tmp_path, "video1", alerts)
    result.veredito = _verdict(alerts, ("live de uma tela só",))
    app.queue.put(("row_done", (app.rows[0].id, result)))
    app.poll()
    app.root.update()
    texts = _texts(app.rows[0].result_frame)
    assert "Olhe 9 rounds antes de enviar." in texts and "Não conferido: live de uma tela só." in texts
    assert len([t for t in texts if t.startswith("• ")]) == gui.VERDICT_LINES
    assert f"e mais {9 - gui.VERDICT_LINES}: veja a aba Alertas" in texts
    app.alerts.videos["fila", app.rows[0].id].seen = {C.chave(a) for a in alerts}
    app._alerts_changed()
    texts = _texts(app.rows[0].result_frame)
    assert "Você já viu 9 rounds, mas o programa não conferiu esta live inteira: olhe antes de enviar." in texts
    assert "Não conferido: live de uma tela só." in texts and not [t for t in texts if "pode enviar" in t]


def test_two_thousand_alerts_fill_the_table_in_under_a_second(app, tmp_path):
    """Uma rodada grande (2.000 alertas em 40 vídeos) não trava a janela: a tabela monta em menos de 1 s."""
    from r6rounds.gui_alertas import Video

    panel = app.alerts
    for level in panel.levels.values():
        level.set(True)
    rows = [app.rows[0]] + [app.add_row(f"https://www.youtube.com/watch?v=INVENTADO{n:02d}") for n in range(2, 41)]
    levels = (C.DUVIDA, C.CONFERIR, C.SABER)
    for n, row in enumerate(rows, start=1):
        alerts = [_alert(levels[k % 3], 1 + k % 3, 1 + k % 12, ("Bomb", "Kills", "OPK", "Obj")[k % 4],
                         name=("Bank", "Kafe", "Villa")[k % 3], player=f"Jogador{k % 5}", read=str(k % 6),
                         why=f"motivo inventado número {k}", video=n) for k in range(50)]
        panel.videos[("fila", row.id)] = Video(("fila", row.id), f"vs Inventados - video{n}", None, alerts, set(), row.id)
    best = 9.0
    for _ in range(3):
        start = time.perf_counter()
        panel.refresh()
        app.root.update_idletasks()
        best = min(best, time.perf_counter() - start)
    shown = sum(1 for node in panel.nodes.values() if node.alert is not None)
    assert shown == 2000 and len(panel.tree.get_children()) == 40
    assert best < 1.0, f"{best:.2f} s para montar 2.000 alertas"
    assert app.tabs.tab(panel.page, "text").startswith("Alertas (")
    # e um "Já vi" no meio deles (regrava a tabela inteira) também
    panel.tree.selection_set(next(item for item, node in panel.nodes.items() if node.alert is not None))
    start = time.perf_counter()
    panel.toggle_seen()
    app.root.update_idletasks()
    assert time.perf_counter() - start < 1.5


@pytest.mark.parametrize("dark", [False, True])
def test_the_tab_in_light_and_dark(app, tmp_path, dark):
    """A aba nos dois modos: as cores que não são do ttk acompanham, as marcas das linhas são refeitas, e trocar de modo
    não perde os alertas, a escolha nem o que estava aberto."""
    from r6rounds import gui_alertas, theme

    panel, style = app.alerts, app.style
    panel.show(app.rows[0], _result(tmp_path, "video1", [
        _alert(C.DUVIDA, 1, 4, "Bomb", read="?"), _alert(C.CONFERIR, 1, 5, "Kills"), _alert(C.SABER, 1, 6, "Obj")]))
    panel.levels[C.SABER].set(True)
    panel.refresh()
    chosen = _item(panel, round=5)
    panel.tree.selection_set(chosen)
    app.root.update()
    panel.seen_button.invoke()
    app.tabs.select(panel.page)
    app.apply_theme(dark)
    app.root.update()
    pal = app.palette
    assert pal.dark is dark and set(panel.marks) == {C.DUVIDA, C.CONFERIR, C.SABER, gui_alertas.SEEN}
    assert len({str(image) for image in panel.marks.values()}) == 4
    # a escolha e os alertas continuam; cada linha com a marca do nível dela (o visto, com o ✓)
    assert [panel.nodes[item].alert.round for item in panel.tree.selection()] == [5]
    marks = {panel.nodes[item].alert.round: str(panel.tree.item(item, "image")[0]) for item in panel.nodes
             if panel.nodes[item].alert is not None}
    assert marks == {4: str(panel.marks[C.DUVIDA]), 5: str(panel.marks[gui_alertas.SEEN]), 6: str(panel.marks[C.SABER])}
    # o texto de baixo com o fundo da janela e a letra do modo (não um quadro branco no escuro)
    frame = style.lookup("TFrame", "background") or app.root.cget("background")
    assert str(panel.detail.cget("background")) == str(frame)
    if dark:
        assert style.theme_use() == "clam"
        assert str(panel.detail.cget("foreground")) == pal.fg
        # a aba escolhida da cor da janela com a letra clara; as outras apagadas
        assert style.lookup("TNotebook.Tab", "background", ["selected"]) == pal.bg
        assert style.lookup("TNotebook.Tab", "foreground", ["selected"]) == pal.fg
        assert style.lookup("TNotebook.Tab", "foreground", ["!selected"]) == pal.muted
        assert style.lookup("TNotebook", "background") == pal.bg
        assert style.lookup("Treeview", "fieldbackground") not in ("", "white", "#ffffff")
    assert str(panel.tree.tag_configure(gui_alertas.SEEN, "foreground")) == pal.muted
    # a marca é um PNG feito na hora (sem Pillow): bola para o que falta ver, ✓ para o visto
    size = app._px(12)
    for kind in ("dot", "tick"):
        data = theme.mark_png(kind, size, "#c42b1c")
        assert data[:8] == b"\x89PNG\r\n\x1a\n"
        image = theme.mark_image(kind, size, "#c42b1c", master=app.root)
        assert image.height() == size and image.width() > size        # (com a folga até o texto)
    with pytest.raises(ValueError):
        theme.mark_png("estrela", size, "#c42b1c")
    # a aba inteira dentro da janela, com a tabela e os botões de baixo à vista
    app.root.update()
    last, end = panel.seen_button, app.root.winfo_rooty() + app.root.winfo_height()
    assert panel.tree.winfo_ismapped() and last.winfo_ismapped() and last.winfo_rooty() + last.winfo_height() <= end
    # de volta ao outro modo e a este, com a aba à vista: nem a aba nem a janela mudam de tamanho (a tabela estica
    # até a largura da janela, mas não passa a pedir essa largura)
    def sizes():
        for _ in range(5):
            app.root.update()
        return (panel.page.winfo_reqwidth(), panel.page.winfo_reqheight(), app.root.winfo_width(),
                app.root.winfo_height(), app.root.winfo_reqheight())

    asked = sizes()
    app.apply_theme(not dark)
    sizes()
    app.apply_theme(dark)
    assert sizes() == asked
    assert asked[0] < app.main.winfo_reqwidth() + 40 and asked[1] < app.main.winfo_reqheight()   # a aba não aumenta a janela
    assert panel.tree.winfo_width() > asked[0] - 80                   # ... e a tabela usa a largura toda
    app.tabs.select(app.main)
    assert sizes()[2:] == asked[2:]


def _press(app, key, times=1):
    """Uma tecla no componente que está com o foco do teclado, como ele apertaria."""
    for _ in range(times):
        app.root.focus_get().event_generate(key)
        app.root.update()


@pytest.mark.parametrize("height", [728, 700, 745])
def test_going_down_with_the_arrow_keeps_the_chosen_line_whole(app, tmp_path, height):
    """A tabela estica com a janela e ficava com meia linha no fim; o Tk conta a meia linha como à vista, e descendo com
    a seta (ou depois de um "Já vi" com os vistos escondidos) o alerta escolhido ficava com uns 5 px aparecendo. A
    tabela tem sempre um número inteiro de linhas, em qualquer altura de janela."""
    panel = app.alerts
    app.root.geometry(f"900x{height}")
    panel.show(app.rows[0], _result(tmp_path, "video1", [_alert(C.DUVIDA, 1 + n // 12, 1 + n % 12, "Bomb",
                                                                 name=f"Mapa inventado {1 + n // 12}") for n in range(60)]))
    app.tabs.select(panel.page)
    for _ in range(5):
        app.root.update()
    tree = panel.tree
    line = int(app.style.lookup("Treeview", "rowheight"))
    first = tree.get_children()[0]
    tree.focus_force()
    panel._choose(first)
    app.root.update()
    top = tree.bbox(first)[1]
    head = tree.winfo_reqheight() - int(tree.cget("height")) * line        # os títulos e a borda
    assert (tree.winfo_height() - head) % line == 0, (tree.winfo_height(), head, line)
    assert panel.holder.winfo_height() - tree.winfo_height() < line        # ... e a sobra é menos de uma linha
    seen = set()
    for _ in range(70):
        _press(app, "<Down>")
        item = tree.focus()
        seen.add(item)
        x, y, width, tall = tree.bbox(item)
        assert y >= top and y + tall <= tree.winfo_height(), (panel.nodes[item].alert, y, tall, tree.winfo_height())
    assert len(seen) > 60                                  # desceu a tabela inteira (o vídeo, os 5 mapas, os 60 alertas)
    # o "Já vi" com os vistos escondidos passa a escolha para o seguinte: inteiro à vista também
    panel.hide_seen.set(True)
    panel.refresh()
    item = _item(panel, mapa=3, round=1)
    panel._choose(item)
    for following in range(2, 9):
        panel.toggle_seen()
        app.root.update()
        [item] = tree.selection()
        assert panel.nodes[item].alert.round == following
        x, y, width, tall = tree.bbox(item)
        assert y >= top and y + tall <= tree.winfo_height()


def test_the_keyboard_reaches_the_tab_and_the_table(app, tmp_path):
    """Sem o mouse: Ctrl+Tab troca de aba (e o Tab para na faixa das abas, onde as setas trocam); na aba Alertas o Tab
    chega na tabela e já escolhe a primeira linha (sem uma linha em foco as setas do ttk não andam); as setas descem,
    Enter abre o vídeo no ponto do alerta, e depois de um "Já vi" as setas continuam de onde estavam."""
    panel = app.alerts
    panel.show(app.rows[0], _result(tmp_path, "video1", [_alert(C.DUVIDA, 1, n, "Bomb") for n in (1, 2, 3)]))
    link = app.rows[0].widgets[2]
    link.focus_force()
    app.root.update()
    assert app.tabs.select() == str(app.main)
    _press(app, "<Control-Tab>")
    assert app.tabs.select() == str(panel.page)
    _press(app, "<Control-Tab>")
    assert app.tabs.select() == str(app.regions.page)
    _press(app, "<Control-Tab>")
    assert app.tabs.select() == str(app.main)
    # a faixa das abas está no caminho do Tab (entre o cabeçalho e o conteúdo), e nela as setas trocam de aba
    app.update_button.focus_force()
    app.root.update()
    _press(app, "<Tab>")
    assert app.root.focus_get() is app.tabs
    _press(app, "<Right>")
    assert app.tabs.select() == str(panel.page)
    # daí o Tab segue pelos filtros e pelo "Abrir uma pasta..." até a tabela
    order = []
    for _ in range(8):
        _press(app, "<Tab>")
        order.append(app.root.focus_get())
        if order[-1] is panel.tree:
            break
    assert order[-1] is panel.tree and order[-2] is panel.folder_button and len(order) == 6
    video = _video_item(panel, app.rows[0].id)
    assert panel.tree.selection() == (video,) and panel.tree.focus() == video
    assert "3 alertas" in _detail(panel)
    _press(app, "<Down>", 2)                               # o mapa, e o 1º alerta
    assert panel.tree.selection() == (_item(panel, round=1),)
    assert "round 1, Bomb" in _detail(panel) and "disabled" not in panel.open_button.state()
    _press(app, "<Return>")
    assert app.opened == [LINK.format(1, 110)]
    # com um alerta escolhido, os três botões de baixo entram no caminho do Tab, na ordem
    for button in (panel.open_button, panel.copy_button, panel.seen_button):
        _press(app, "<Tab>")
        assert app.root.focus_get() is button
    _press(app, "<space>")                                  # "Já vi" pelo teclado
    assert panel.pending() == 2 and panel.tree.item(_item(panel, round=1), "tags") == ("visto",)
    # a tabela foi refeita: a linha escolhida continua em foco, e a seta desce a partir dela
    assert panel.tree.focus() == _item(panel, round=1)
    panel.tree.focus_force()
    app.root.update()
    _press(app, "<Down>")
    assert panel.tree.selection() == (_item(panel, round=2),)
    # chegar na tabela com uma linha já escolhida não muda a escolha
    panel.folder_button.focus_force()
    app.root.update()
    _press(app, "<Tab>")
    assert app.root.focus_get() is panel.tree and panel.tree.selection() == (_item(panel, round=2),)
    # tabela vazia: o Tab chega e nada quebra
    panel.remove(app.rows[0].id)
    panel.folder_button.focus_force()
    app.root.update()
    _press(app, "<Tab>")
    assert app.root.focus_get() is panel.tree and panel.tree.selection() == ()


def test_a_level_this_version_does_not_know_does_not_break_the_tab(app, tmp_path):
    """Um alerta com um nível que esta versão não conhece (um resultado de outra versão) aparece no fim do round dele,
    sem marca, e a aba continua de pé: os outros alertas do vídeo não somem por causa dele."""
    panel = app.alerts
    panel.show(app.rows[0], _result(tmp_path, "video1", [
        _alert("nivel_do_futuro", 1, 4, "Kills", why="regra que ainda não existe"),
        _alert(C.SABER, 1, 4, "Obj"), _alert(C.DUVIDA, 1, 4, "Bomb", read="?")]))
    panel.levels[C.SABER].set(True)
    panel.refresh()
    app.root.update()
    assert [row[2][1:3] for row in _rows(panel) if row[0] == 2] == [
        ("Bomb", '"?"'), ("Obj", "só para saber"), ("Kills", "nivel_do_futuro")]
    item = _item(panel, celula="Kills")
    assert not panel.tree.item(item, "image")
    panel.tree.selection_set(item)
    app.root.update()
    assert "Por quê: regra que ainda não existe" in _detail(panel)
    assert app.tabs.tab(panel.page, "text") == "Alertas (1)"       # só o "?" conta; o desconhecido não entra na conta
    panel.seen_button.invoke()                                     # ... mas dá para marcar como visto
    assert panel.tree.item(_item(panel, celula="Kills"), "tags") == ("visto",)


def test_grouped_alert_of_one_round_speaks_of_one_round(app, tmp_path):
    """O agrupado que vale para um round só (visto numa live de verdade) dizia "Vale para 1 round: ... para ir a cada
    um"."""
    panel = app.alerts
    panel.show(app.rows[0], _result(tmp_path, "video1", [
        _alert(C.CONFERIR, 1, 0, "Lado", children=[(5, 500.0, LINK.format(1, 500))]),
        _alert(C.CONFERIR, 2, 0, "Lado", name="Villa", link="", children=[(3, 900.0, "")]),
        # (mais de um lance no mesmo round: contava os lances como se fossem rounds)
        _alert(C.CONFERIR, 3, 0, "Adversário", name="Kafe",
               children=[(4, 1500.0, LINK.format(1, 1500)), (4, 1520.0, LINK.format(1, 1520)), (6, 1700.0, LINK.format(1, 1700))])]))
    panel.tree.selection_set(_item(panel, mapa=3, celula="Adversário"))
    app.root.update()
    assert "Vale para 3 lances em 2 rounds: abra a setinha da linha para ir a cada um." in _detail(panel)
    panel.tree.selection_set(_item(panel, mapa=1, celula="Lado"))
    app.root.update()
    assert "Vale para 1 round: abra a setinha da linha para ir a ele." in _detail(panel)
    panel.tree.selection_set(_item(panel, mapa=2, celula="Lado"))
    app.root.update()
    assert "Vale para 1 round: abra a setinha da linha para ver a hora dele." in _detail(panel)


def test_a_folder_whose_alerts_failed_to_save_is_not_called_an_old_run(app, tmp_path, monkeypatch):
    """O alertas.json que não deu para gravar (``C.SEM_GRAVAR``) tem o texto dele; a rodada antiga continua com o dela."""
    from r6rounds import gui_alertas
    from r6rounds.report import SHEET_FILE

    panel = app.alerts
    for name in ("video_antigo", "video_sem_gravar"):
        (tmp_path / "lote" / name).mkdir(parents=True)
        (tmp_path / "lote" / name / SHEET_FILE).write_bytes(b"")
    (tmp_path / "lote" / "video_sem_gravar" / C.SEM_GRAVAR).write_text("x", encoding="utf-8")
    monkeypatch.setattr(gui_alertas.filedialog, "askdirectory", lambda **kw: str(tmp_path / "lote"))
    panel.folder_button.invoke()
    assert {text: values[4] for depth, text, values in _rows(panel) if depth == 0} == {
        "video_antigo": gui_alertas.OLD_RUN, "video_sem_gravar": gui_alertas.NOT_SAVED}
    assert panel.summary.cget("text") == ("1 vídeo de rodada antes da 0.17.62: sem alertas gravados; "
                                          "1 vídeo sem a lista: os alertas não foram gravados na análise.")
    lost = next(item for item, node in panel.nodes.items() if str(node.video.folder).endswith("video_sem_gravar"))
    panel.tree.selection_set(lost)
    app.root.update()
    assert "Os alertas não foram gravados" in _detail(panel) and "0.17.62" not in _detail(panel)
