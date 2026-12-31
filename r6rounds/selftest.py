"""Autoteste do programa instalado: R6Rounds.exe --selftest resultado.txt

Confere que tudo que vem empacotado funciona nesta máquina: ffmpeg, yt-dlp,
Deno, OCR (banner e placar), uma análise completa de um vídeo curto gerado na
hora e a abertura da janela. Escreve o relatório no arquivo indicado e sai com
código 0 se tudo passou.
"""

from __future__ import annotations

import json
import subprocess
import tempfile
import traceback
from pathlib import Path

import cv2

from . import __version__
from .tools import FROZEN, deno_exe, ffmpeg_exe, hidden, ytdlp_command

ASSETS = Path(__file__).resolve().parent / "assets"


def _version(cmd: list[str]) -> str:
    out = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=120, **hidden())
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip() or out.stdout.strip() or f"código {out.returncode}")
    return (out.stdout.strip() or out.stderr.strip()).splitlines()[0]


def enemy_names() -> str:
    """Os desenhos com que o nome do adversário e os personagens são lidos têm que vir no pacote: sem um deles a análise segue, e tudo
    sairia "?" sem aviso nenhum."""
    from . import feedgrafia, feedletras, lobbynomes, na_acao, tabgrade, tabnomes
    from . import nomefeed  # noqa: F401 - só para saber que ele, e tudo que ele importa, abre

    chars = feedletras.letters()["gl"]
    assert set(chars) == set(feedletras.ALPHABET), f"letras do kill feed: {len(chars)}"
    assert feedgrafia.english("the") > feedgrafia.english("xqz"), "letras seguidas do inglês"
    in_tab, lobby = len(tabnomes.Letters.load().chars), len(lobbynomes._molds())
    assert in_tab == len(feedletras.ALPHABET) and lobby and tabgrade.template()[0].size, (in_tab, lobby)
    icons = {side: len(set(na_acao.molds()[1][side][0])) for side in na_acao.SIDES}
    assert min(icons.values()) >= 39, icons
    return f"{len(chars)} letras do feed e {in_tab} do TAB; personagens: {icons['atk']} de ataque e {icons['def']} de defesa"


def window() -> str:
    """A janela abre, cabe na tela com a fila cheia, tem as duas abas e troca de modo."""
    import tkinter as tk

    from .gui import build

    root = tk.Tk()
    app = build(root)
    root.update()
    size = f"{root.winfo_width()}x{root.winfo_height()}"
    # fila com muitos vídeos (planilha importada): o resto da janela continua visível
    while len(app.rows) < 30:
        app.add_row(f"https://www.youtube.com/live/TESTE{len(app.rows):06d}")
    root.update()
    bottom = app.run_button.winfo_rooty() + app.run_button.winfo_height()
    assert app.run_button.winfo_ismapped() and bottom <= root.winfo_rooty() + root.winfo_height(), \
        "com 30 vídeos na fila o botão 'Analisar fila' saiu da janela"
    # modo escuro e volta (sem gravar a escolha na configuração)
    from . import theme

    light = app.style.theme_use()
    app.apply_theme(True)
    root.update()
    title_bar = theme.set_title_bar(root, True)
    assert app.style.theme_use() == "clam", "modo escuro não ligou"
    _tabs(app, root, "no modo escuro")
    app.apply_theme(False)
    root.update()
    theme.set_title_bar(root, False)
    assert app.style.theme_use() == light, "modo claro não voltou"
    _tabs(app, root, "no modo claro")
    _alerts(app, root)
    root.destroy()
    return (f"janela abriu ({size}); com 30 vídeos na fila o resto continua visível; abas e alertas ok; modo escuro ok"
            + (" (barra de título escura)" if title_bar else ""))


def _tabs(app, root, when: str) -> None:
    """As três abas: a dos alertas (0.17.62) e a "Regiões e Tiers" (0.17.67) abrem inteiras dentro da janela, e a da fila volta
    como estava."""
    tabs, panel = app.tabs, app.alerts
    assert tabs.index("end") == 3, f"a janela tem {tabs.index('end')} aba(s), não 3"
    height = root.winfo_height()
    tabs.select(panel.page)
    root.update()
    last = panel.seen_button
    bottom = last.winfo_rooty() + last.winfo_height()
    assert panel.tree.winfo_ismapped() and last.winfo_ismapped() and bottom <= root.winfo_rooty() + root.winfo_height(), \
        f"a aba Alertas não coube na janela {when}"
    app.regions.looked = True                    # (no autoteste ela não lê a planilha)
    tabs.select(app.regions.page)
    root.update()
    last = app.regions.new_button
    bottom = last.winfo_rooty() + last.winfo_height()
    assert app.regions.canvas.winfo_ismapped() and last.winfo_ismapped() and bottom <= root.winfo_rooty() + root.winfo_height(), \
        f"a aba Regiões e Tiers não coube na janela {when}"
    tabs.select(app.main)
    root.update()
    assert app.run_button.winfo_ismapped() and root.winfo_height() == height, \
        f"a aba da fila não voltou como estava {when}"


def _alerts(app, root) -> None:
    """A aba Alertas com alertas gravados em disco (0.17.62): a pasta de um vídeo com um alerta de cada nível, aberta
    como ele abre pelo "Abrir uma pasta...". As três linhas aparecem, cada uma com a marca do nível; o contador da aba
    conta as duas que pedem conferência; e o "Já vi" fica gravado na pasta do vídeo."""
    from . import conferencia
    from .gui_alertas import read_seen
    from .report import SHEET_FILE

    panel = app.alerts
    alerts = [conferencia.Alerta("teste", level, mapa=1, mapa_nome="Bank", round=n, celula="Kills", leu="?",
                                 motivo="alerta de teste") for n, level in enumerate(conferencia.NIVEIS, start=1)]
    with tempfile.TemporaryDirectory() as tmp:
        place = Path(tmp) / "vs_TESTE"
        conferencia.gravar(place, alerts)
        (place / SHEET_FILE).write_bytes(b"")
        for shown in panel.levels.values():
            shown.set(True)
        assert panel.open_folder(Path(tmp)) == 1, "a aba Alertas não achou o vídeo da pasta"
        root.update()
        rows = {node.alert.nivel: item for item, node in panel.nodes.items() if node.alert is not None}
        assert list(rows) == list(conferencia.NIVEIS), f"a aba Alertas mostrou {list(rows)}"
        assert all(panel.tree.item(item, "image") for item in rows.values()), "alerta sem a marca do nível"
        assert panel.pending() == 2 and app.tabs.tab(panel.page, "text").endswith("(2)"), "o contador da aba não bateu"
        panel.tree.selection_set(rows[conferencia.DUVIDA])
        root.update()
        panel.toggle_seen()
        root.update()
        assert panel.pending() == 1 and read_seen(place) == {conferencia.chave(alerts[0])}, 'o "Já vi" não ficou gravado'
        panel.videos.clear()
        panel.refresh()


def run(report_path: str | None = None, *, gui: bool = True) -> int:
    lines = [f"R6 Rounds {__version__} (empacotado: {FROZEN})"]
    ok = True

    def check(name, fn):
        nonlocal ok
        try:
            lines.append(f"OK    {name}: {fn()}")
        except BaseException:  # noqa: BLE001
            ok = False
            lines.append(f"FALHA {name}:\n{traceback.format_exc()}")

    check("ffmpeg", lambda: _version([ffmpeg_exe(), "-version"]))
    check("yt-dlp", lambda: _version(ytdlp_command() + ["--version"]))
    if FROZEN:
        check("deno", lambda: _version([deno_exe() or "deno", "--version"]))

    from .banner import BannerReader, normalize_frame
    from .scoreboard import read_scoreboard

    reader = BannerReader()

    def banner():
        r = reader.read(normalize_frame(cv2.imread(str(ASSETS / "selftest_banner.jpg"))))
        assert r is not None and (r.round_no, r.result) == (1, "W"), r
        return f"round {r.round_no} = {r.result}"

    def scoreboard():
        from .scoreboard import cause_templates

        s = read_scoreboard(reader, cv2.imread(str(ASSETS / "selftest_scoreboard.jpg")))
        assert s is not None and (s.us, s.them) == (6, 5), s
        # moldes dos ícones da linha do tempo (a causa de cada round): têm que vir no pacote
        assert set(cause_templates()) >= {"K", "O", "T", "ATK", "DEF"}, sorted(cause_templates())
        return f"{s.us}-{s.them} {s.map_name}; causas {s.causes or 'não lidas'}, lado {s.side or '?'}"

    def lobby():
        from .lobby import read_lobby

        img = cv2.imread(str(ASSETS / "selftest_lobby.png"))
        assert read_lobby(reader, img), "lobby não reconhecido"
        assert not read_lobby(reader, cv2.imread(str(ASSETS / "selftest_banner.jpg"))), "banner lido como lobby"
        return "reconhecido"

    def end_to_end():
        from .analyze import Options, scan
        from .report import write_outputs
        from .video import VideoSource

        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            video = tmp / "teste.mp4"
            black = tmp / "black.png"
            cv2.imwrite(str(black), cv2.imread(str(ASSETS / "selftest_banner.jpg")) * 0 + 20)
            # 6 s de "gameplay", 4 s de banner, 3 s de "gameplay"
            subprocess.run([
                ffmpeg_exe(), "-y", "-loglevel", "error",
                "-loop", "1", "-t", "6", "-i", str(black),
                "-loop", "1", "-t", "4", "-i", str(ASSETS / "selftest_banner.jpg"),
                "-loop", "1", "-t", "3", "-i", str(black),
                "-filter_complex",
                "[0]scale=640:360,setsar=1[a];[1]scale=640:360,setsar=1[b];[2]scale=640:360,setsar=1[c];"
                "[a][b][c]concat=n=3:v=1:a=0,fps=10,format=yuv420p",
                str(video),
            ], check=True, capture_output=True, **hidden())
            source = VideoSource(path=video, title="autoteste")
            maps = scan(source, reader, Options(rescan=False), log=lambda *_: None)
            letters = [m.letters for m in maps]
            assert letters == ["W"], letters
            out = write_outputs(source, maps, tmp / "out")
            assert (out / "relatorio.html").exists()
            return f"análise de vídeo ok ({letters})"

    def bans():
        import numpy as np

        from . import bans as b

        n = len(b.icons())
        assert n >= 80, f"só {n} ícones de operador"
        gray = cv2.cvtColor(cv2.imread(str(ASSETS / "selftest_bans.png")), cv2.COLOR_BGR2GRAY).astype(np.float32)
        hud = b.find_hud(gray)
        assert hud is not None and hud.legible(), hud
        obs = b.read_tile(0.0, 0, gray, hud)
        assert obs is not None, "escolha de operador não reconhecida"
        got = [obs.best(i, obs.side_of(row, True))[0] for i, (row, _) in enumerate(b.CELLS)]
        assert got == ["SNA", "YIN", "GLA", "AZA", "SMO", "MIR"], got
        return f"{n} ícones; nosso {' '.join(got[:3])} | deles {' '.join(got[3:])}"

    def kill_feed():
        import numpy as np

        from . import killfeed as kf

        profiles = kf.profiles()
        assert len(profiles) == 5, f"{len(profiles)} perfis de HUD"
        # linha do feed de mentira: Atom (quem matou) à esquerda, Kason (vítima) encostado na direita
        prof = profiles[0]
        row = np.full((kf.ROW_H, kf.ROW_LEFT + kf.ROW_RIGHT), 40, np.float32)
        atom, kason = prof.names["Atom"], prof.names["Kason"]
        row[1:12, 20:20 + atom.shape[1]] = atom
        x = kf.ROW_LEFT - 2 - kason.shape[1]
        row[1:12, x:x + kason.shape[1]] = kason
        scores, _ = kf.obs_scores(row, prof)
        killer = kf.NAMES[int(np.argmax([s[2] for s in scores]))]
        victim = kf.NAMES[int(np.argmax([s[0] for s in scores]))]
        assert (killer, victim) == ("Atom", "Kason"), (killer, victim)
        return "5 perfis de HUD; Atom -> Kason reconhecido"

    def full_screen_feed():
        # linha do feed de uma live de uma tela só (M80 10/12), lida pelo OCR: "Kason.100T [arma] Gaveni.M80"
        from . import feedocr

        crop = cv2.imread(str(ASSETS / "selftest_feed.png"), cv2.IMREAD_GRAYSCALE)
        [[_, _, text, _]] = feedocr.read(reader, {"recortes": [crop], "linha": [0], "obs": [1]})
        got = feedocr.parse(text)
        assert got is not None and (got.killer, got.victim) == ("Kason", None), (text, got)
        return f"\"{text}\": Kason matou"

    def ai_sheet():
        # a folha do kill feed para a IA do Google (sem rede): os recortes, as letras do rótulo e o JPEG
        import gzip

        import numpy as np

        from . import ia_feed

        rng = np.random.default_rng(5)
        with tempfile.TemporaryDirectory() as tmp:
            with gzip.open(Path(tmp) / "leituras.json.gz", "wt", encoding="utf-8") as fh:
                json.dump({"kills": {"linhas": [{"t": 110.0, "tela": 6, "n": 9}]}}, fh)
            crops = np.where(rng.random((1, *ia_feed.LINHA)) < .5, 30, 220).astype(np.uint8)
            np.savez_compressed(Path(tmp) / "kills_linhas.npz", recortes=crops, linha=[0], obs=[0], t=[110.0], tela=[6], pos=[0])
            sheets = ia_feed.Folhas(tmp)
            assert not sheets.porque, sheets.porque
            images = ia_feed.imagens(sheets.folha(100, 200))
        assert len(images) == 1 and images[0][:2] == b"\xff\xd8", "imagem errada"
        return f"folha de {len(images[0]) // 1024} KB"

    def black_box():
        # a caixa-preta (caixa_preta.zip): grava com o ffmpeg do pacote, guarda na pasta e abre de volta
        import numpy as np

        from .caixapreta import Recorder, load

        frame = np.full((1080, 1920, 3), 40, np.uint8)
        frame[90:120, 1300:1800] = 220
        said = []
        rec = Recorder(said.append)
        for i in range(60):
            rec.look(80.0 + i / 2, frame, [(0, (0, 0, 1920, 1080), frame)], [])
        with tempfile.TemporaryDirectory() as tmp:
            assert rec.finish() is not None and rec.store(Path(tmp)) is not None, said or rec.error
            box = load(Path(tmp))
            frames = list(box.frames("feed"))
            assert frames and rec.error is None and len(frames) == len(box.videos["feed"]["t"]), rec.error
            part = box.cut(frames[0][0], frames[0][2])[0]
            assert part.max() > 180 and part.min() < 80, "imagem gravada errada"
        return f"{len(frames)} quadros gravados e lidos"

    def sheet_script():
        # o script do Google da "Enviar para a oficial" (assets/oficial.gs) tem que vir no pacote
        from . import oficial_rede

        key = oficial_rede.new_key()
        text = oficial_rede.script_text("https://docs.google.com/spreadsheets/d/" + "x" * 44 + "/edit", key)
        assert text.count(key) == 1 and "function doPost(" in text, "código do script incompleto"
        return f"{len(text.splitlines())} linhas"

    check("OCR banner", banner)
    check("OCR placar", scoreboard)
    check("OCR lobby", lobby)
    check("bans", bans)
    check("kill feed", kill_feed)
    check("kill feed de uma tela só (OCR)", full_screen_feed)
    check("nome do adversário e personagens", enemy_names)
    check("folha do kill feed para a IA", ai_sheet)
    check("caixa-preta do vídeo", black_box)
    check("script da planilha oficial", sheet_script)
    check("vídeo de ponta a ponta", end_to_end)

    if gui:
        check("janela", window)

    lines.append("RESULTADO: " + ("tudo ok" if ok else "FALHOU"))
    text = "\n".join(lines) + "\n"
    if report_path:
        Path(report_path).write_text(text, encoding="utf-8")
    else:
        print(text)
    return 0 if ok else 1
