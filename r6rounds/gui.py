"""Janela do programa: cola o link, clica em Analisar, copia o W/L de cada partida."""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
import traceback
import webbrowser
from pathlib import Path

import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk
from tkinter.scrolledtext import ScrolledText

from . import __version__
from .tools import FROZEN, IS_WINDOWS

COOKIES_FILE = "__cookies_file__"
BROWSERS = [
    ("Não (vídeo público ou não listado)", None),
    ("Sim, logado no Firefox (recomendado)", "firefox"),
    ("Sim, usar arquivo cookies.txt", COOKIES_FILE),
    ("Sim, logado no Chrome (costuma falhar no Windows)", "chrome"),
    ("Sim, logado no Edge (costuma falhar no Windows)", "edge"),
    ("Sim, logado no Brave", "brave"),
    ("Sim, logado no Opera", "opera"),
]
QUALITIES = ["720", "1080", "480"]

ASSETS = Path(__file__).resolve().parent / "assets"


def _config_path() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home() / ".config")
    return Path(base) / "R6 Rounds" / "config.json"


def _load_config() -> dict:
    try:
        return json.loads(_config_path().read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_config(data: dict) -> None:
    """Atualiza as chaves informadas, mantendo as outras (ex.: token do GitHub)."""
    try:
        merged = _load_config()
        merged.update(data)
        path = _config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def open_path(path: Path) -> None:
    if IS_WINDOWS:
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        webbrowser.open(path.resolve().as_uri())


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.queue: queue.Queue = queue.Queue()
        self.worker: threading.Thread | None = None
        self.result = None
        self.reader = None
        cfg = _load_config()

        root.title(f"R6 Rounds {__version__}")
        root.minsize(640, 560)
        try:
            if IS_WINDOWS and (ASSETS / "r6rounds.ico").exists():
                root.iconbitmap(default=str(ASSETS / "r6rounds.ico"))
            elif (ASSETS / "r6rounds.png").exists():
                root.iconphoto(True, tk.PhotoImage(file=str(ASSETS / "r6rounds.png")))
        except tk.TclError:
            pass
        style = ttk.Style(root)
        if "vista" in style.theme_names():
            style.theme_use("vista")
        style.configure("Title.TLabel", font=("Segoe UI", 15, "bold"))
        style.configure("Muted.TLabel", foreground="#6e6e73")
        style.configure("Map.TLabel", font=("Segoe UI", 10, "bold"))
        style.configure("Run.TButton", font=("Segoe UI", 10, "bold"), padding=(18, 6))

        main = ttk.Frame(root, padding=16)
        main.pack(fill="both", expand=True)
        main.columnconfigure(0, weight=1)

        header = ttk.Frame(main)
        header.grid(row=0, column=0, sticky="ew")
        header.columnconfigure(0, weight=1)
        ttk.Label(header, text="R6 Rounds", style="Title.TLabel").grid(row=0, column=0, sticky="w")
        self.update_button = ttk.Button(header, text="Verificar atualização",
                                        command=lambda: self.check_updates(manual=True))
        self.update_button.grid(row=0, column=1, sticky="e")
        ttk.Label(main, text="Cole o link da live (grade do Discord ou POV) e clique em Analisar.",
                  style="Muted.TLabel").grid(row=1, column=0, sticky="w", pady=(0, 12))

        form = ttk.Frame(main)
        form.grid(row=2, column=0, sticky="ew")
        form.columnconfigure(1, weight=1)

        ttk.Label(form, text="Link do YouTube ou arquivo:").grid(row=0, column=0, sticky="w", padx=(0, 8))
        self.link = tk.StringVar(value=cfg.get("last_link", ""))
        entry = ttk.Entry(form, textvariable=self.link)
        entry.grid(row=0, column=1, sticky="ew")
        ttk.Button(form, text="Arquivo...", command=self.pick_file).grid(row=0, column=2, padx=(6, 0))
        entry.focus_set()

        ttk.Label(form, text="Vídeo privado?").grid(row=1, column=0, sticky="w", padx=(0, 8), pady=(8, 0))
        saved = cfg.get("browser", BROWSERS[0][0])
        self.browser = tk.StringVar(value=saved if saved in dict(BROWSERS) else BROWSERS[0][0])
        ttk.Combobox(form, textvariable=self.browser, values=[b[0] for b in BROWSERS], state="readonly",
                     width=46).grid(row=1, column=1, sticky="w", pady=(8, 0))

        extra = ttk.Frame(form)
        extra.grid(row=2, column=0, columnspan=3, sticky="w", pady=(8, 0))
        ttk.Label(extra, text="Trecho (opcional):  início").pack(side="left")
        self.start = tk.StringVar()
        ttk.Entry(extra, textvariable=self.start, width=9).pack(side="left", padx=(4, 8))
        ttk.Label(extra, text="fim").pack(side="left")
        self.end = tk.StringVar()
        ttk.Entry(extra, textvariable=self.end, width=9).pack(side="left", padx=(4, 16))
        ttk.Label(extra, text="Qualidade").pack(side="left")
        self.quality = tk.StringVar(value=cfg.get("quality", "720"))
        ttk.Combobox(extra, textvariable=self.quality, values=QUALITIES, state="readonly",
                     width=6).pack(side="left", padx=(4, 16))
        ttk.Label(extra, text="Máx. rounds por partida").pack(side="left")
        self.max_rounds = tk.StringVar(value=str(cfg.get("max_rounds", 12)))
        ttk.Spinbox(extra, textvariable=self.max_rounds, from_=1, to=30, width=4).pack(side="left", padx=(4, 0))

        self.delete_video = tk.BooleanVar(value=cfg.get("delete_video", True))
        ttk.Checkbutton(form, text="Apagar o vídeo baixado no final (economiza espaço)",
                        variable=self.delete_video).grid(row=3, column=0, columnspan=3, sticky="w", pady=(8, 0))

        actions = ttk.Frame(main)
        actions.grid(row=3, column=0, sticky="ew", pady=(14, 6))
        actions.columnconfigure(1, weight=1)
        self.run_button = ttk.Button(actions, text="Analisar", style="Run.TButton", command=self.start_job)
        self.run_button.grid(row=0, column=0)
        self.progress = ttk.Progressbar(actions, mode="determinate", maximum=100)
        self.progress.grid(row=0, column=1, sticky="ew", padx=(12, 0))
        self.status = tk.StringVar(value="Pronto.")
        ttk.Label(main, textvariable=self.status, style="Muted.TLabel").grid(row=4, column=0, sticky="w")

        self.log_box = ScrolledText(main, height=9, font=("Consolas", 9), state="disabled", wrap="word")
        self.log_box.grid(row=5, column=0, sticky="nsew", pady=(6, 10))
        main.rowconfigure(5, weight=1)

        self.results = ttk.LabelFrame(main, text="Resultado", padding=10)
        self.results.grid(row=6, column=0, sticky="ew")
        self.results.columnconfigure(1, weight=1)
        ttk.Label(self.results, text="As partidas aparecem aqui no final da análise.",
                  style="Muted.TLabel").grid(row=0, column=0, sticky="w")

        root.after(100, self.poll)
        if FROZEN and cfg.get("auto_update", True):
            root.after(1500, lambda: self.check_updates(manual=False))

    # ------------------------------------------------------------- ações

    def pick_file(self) -> None:
        path = filedialog.askopenfilename(
            title="Escolha o vídeo",
            filetypes=[("Vídeos", "*.mp4 *.mkv *.webm *.mov *.avi *.flv"), ("Todos os arquivos", "*.*")],
        )
        if path:
            self.link.set(path)

    def log(self, text: str) -> None:
        self.queue.put(("log", text))

    def start_job(self) -> None:
        link = self.link.get().strip().strip('"')
        if not link:
            messagebox.showinfo("R6 Rounds", "Cole o link do vídeo do YouTube (ou escolha um arquivo).")
            return
        from .video import parse_time

        try:
            start, end = parse_time(self.start.get()), parse_time(self.end.get())
        except ValueError:
            messagebox.showerror("R6 Rounds", "Trecho inválido. Use por exemplo 53:00 ou 1:40:00.")
            return
        browser = dict(BROWSERS).get(self.browser.get())
        cookies = None
        if browser == COOKIES_FILE:
            browser = None
            cookies = filedialog.askopenfilename(
                title="Arquivo cookies.txt exportado do navegador (logado no YouTube)",
                initialfile=_load_config().get("cookies_file", ""),
                filetypes=[("cookies.txt", "*.txt"), ("Todos os arquivos", "*.*")],
            )
            if not cookies:
                return
            _save_config({"cookies_file": cookies})
        try:
            max_rounds = int(self.max_rounds.get())
            assert 1 <= max_rounds <= 30
        except (ValueError, AssertionError):
            messagebox.showerror("R6 Rounds", "Máx. rounds por partida deve ser um número entre 1 e 30.")
            return
        _save_config({"last_link": link, "browser": self.browser.get(), "quality": self.quality.get(),
                      "delete_video": self.delete_video.get(), "max_rounds": max_rounds})
        self.run_button.configure(state="disabled")
        self.progress.configure(value=0)
        self.clear_results()
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.configure(state="disabled")
        self.worker = threading.Thread(
            target=self.work,
            args=(link, browser, start, end, int(self.quality.get()), self.delete_video.get(), max_rounds, cookies),
            daemon=True,
        )
        self.worker.start()

    def work(self, link, browser, start, end, quality, delete_video, max_rounds=12, cookies=None) -> None:
        from .analyze import Options
        from .job import JobSettings, explain_error, run_job

        try:
            if self.reader is None:
                self.queue.put(("status", "Carregando o leitor de texto (OCR)..."))
                from .banner import BannerReader

                self.reader = BannerReader()
            settings = JobSettings(browser=browser, cookies=cookies, max_height=quality, delete_video=delete_video,
                                   options=Options(start=start, end=end, max_rounds=max_rounds))
            self.queue.put(("status", "Baixando o vídeo..." if not os.path.exists(link) else "Analisando..."))

            def on_progress(pct: float, label: str) -> None:
                self.queue.put(("progress", (pct, label)))

            result = run_job(link, self.reader, settings, log=self.log, on_progress=on_progress)
            self.queue.put(("done", result))
        except BaseException as exc:  # noqa: BLE001 - mostra qualquer erro na janela
            self.log(traceback.format_exc())
            self.queue.put(("error", explain_error(exc)))

    def poll(self) -> None:
        try:
            while True:
                kind, data = self.queue.get_nowait()
                if kind == "log":
                    self.log_box.configure(state="normal")
                    self.log_box.insert("end", data.rstrip() + "\n")
                    self.log_box.see("end")
                    self.log_box.configure(state="disabled")
                    if data.strip().startswith("baixando"):
                        self.status.set(data.strip().capitalize())
                elif kind == "status":
                    self.status.set(data)
                elif kind == "progress":
                    pct, label = data
                    self.progress.configure(value=pct)
                    self.status.set(f"{'Analisando' if label == 'varredura' else 'Reanalisando trechos'}... {pct:.0f}%")
                elif kind == "done":
                    self.show_result(data)
                elif kind == "error":
                    self.run_button.configure(state="normal")
                    self.status.set("Erro.")
                    messagebox.showerror("R6 Rounds", data)
                elif kind.startswith("update"):
                    self.on_update_event(kind, data)
        except queue.Empty:
            pass
        self.root.after(100, self.poll)

    # ------------------------------------------------------------- atualização

    def busy(self) -> bool:
        return self.worker is not None and self.worker.is_alive()

    def check_updates(self, manual: bool) -> None:
        if not FROZEN:
            if manual:
                messagebox.showinfo("R6 Rounds", "Rodando pelo código-fonte: atualize com 'git pull' "
                                                 "(ou baixe o instalador da página de Releases).")
            return
        self.update_button.configure(state="disabled")
        token = _load_config().get("github_token")

        def worker():
            from . import updater

            try:
                self.queue.put(("update_found", (updater.check(token), manual)))
            except updater.NeedsToken:
                self.queue.put(("update_token", manual))
            except Exception as exc:  # sem internet, GitHub fora do ar...
                self.queue.put(("update_failed", (str(exc), manual)))

        threading.Thread(target=worker, daemon=True).start()

    def on_update_event(self, kind: str, data) -> None:
        from . import updater

        if kind == "update_found":
            self.update_button.configure(state="normal")
            update, manual = data
            if update is None:
                if manual:
                    messagebox.showinfo("R6 Rounds", f"Você já está com a versão mais nova ({__version__}).")
                return
            if self.busy():
                if manual:
                    messagebox.showinfo("R6 Rounds", f"Há uma versão nova ({update.version}). Termine a análise "
                                                     "e clique em 'Verificar atualização' de novo.")
                return
            notes = update.notes.splitlines()
            notes = "\n".join(notes[:12])
            if not messagebox.askyesno(
                "Atualização disponível",
                f"Há uma versão nova do R6 Rounds: {update.version} (você tem {__version__}).\n\n"
                f"{notes}\n\nAtualizar agora? O programa vai fechar, instalar e abrir de novo.",
            ):
                return
            self.run_button.configure(state="disabled")
            self.update_button.configure(state="disabled")
            token = _load_config().get("github_token")

            def worker():
                try:
                    path = updater.download(update, token, progress=lambda d, t: self.queue.put(
                        ("update_progress", (d, t))))
                    self.queue.put(("update_ready", path))
                except Exception as exc:
                    self.queue.put(("update_failed", (str(exc), True)))

            threading.Thread(target=worker, daemon=True).start()
            self.status.set("Baixando a atualização...")
        elif kind == "update_progress":
            done, total = data
            if total:
                self.progress.configure(value=100 * done / total)
                self.status.set(f"Baixando a atualização... {100 * done / total:.0f}% de {total / 1e6:.0f} MB")
        elif kind == "update_ready":
            self.status.set("Instalando a atualização...")
            try:
                updater.install(data)
            except Exception as exc:
                messagebox.showerror("R6 Rounds", f"Não consegui abrir o instalador: {exc}")
                self.run_button.configure(state="normal")
                self.update_button.configure(state="normal")
                return
            self.root.after(800, self.root.destroy)
        elif kind == "update_token":
            self.update_button.configure(state="normal")
            manual = data
            cfg = _load_config()
            if not manual and cfg.get("token_asked"):
                return  # já perguntou uma vez; não insiste a cada abertura
            _save_config({"token_asked": True})
            token = simpledialog.askstring(
                "Atualização automática",
                "O repositório do R6 Rounds é privado, então para procurar versões novas o programa\n"
                "precisa de um token de leitura do GitHub (passo a passo no README, seção\n"
                "'Atualização automática'). Cole o token aqui, ou cancele para pular:",
                parent=self.root, show="*",
            )
            if token:
                _save_config({"github_token": token.strip()})
                self.check_updates(manual=True)
        elif kind == "update_failed":
            self.update_button.configure(state="normal")
            self.run_button.configure(state="normal")
            message, manual = data
            if manual:
                messagebox.showerror("R6 Rounds", f"Não consegui verificar/baixar a atualização:\n{message}")

    # ------------------------------------------------------------- resultado

    def clear_results(self) -> None:
        for child in self.results.winfo_children():
            child.destroy()

    def copy(self, text: str) -> None:
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.root.update()
        self.status.set("Copiado! Cole na coluna da planilha (Ctrl+V).")

    def show_result(self, result) -> None:
        from .report import score_line

        self.result = result
        self.run_button.configure(state="normal")
        self.progress.configure(value=100)
        self.clear_results()
        if not result.maps:
            self.status.set("Terminado: nenhum banner de fim de round encontrado.")
            ttk.Label(self.results, text="Nenhum round encontrado. Confira o link/trecho do vídeo.").grid(
                row=0, column=0, sticky="w")
        else:
            total_review = 0
            for row, match in enumerate(result.maps):
                title = f"Mapa {match.number}" + (f" ({match.name})" if match.name else "")
                if match.remake:
                    title += " - remake"
                ttk.Label(self.results, text=title, style="Map.TLabel").grid(row=row, column=0, sticky="w",
                                                                              padx=(0, 10), pady=2)
                letters = " ".join(ev.result for ev in match.rounds)
                ttk.Label(self.results, text=f"{score_line(match)}    {letters}", font=("Consolas", 10)).grid(
                    row=row, column=1, sticky="w")
                ttk.Button(self.results, text="Copiar",
                           command=lambda m=match: self.copy("\n".join(ev.result for ev in m.rounds))).grid(
                    row=row, column=2, padx=(8, 0), pady=2)
                total_review += sum(ev.result == "?" for ev in match.rounds)
            buttons = ttk.Frame(self.results)
            buttons.grid(row=len(result.maps), column=0, columnspan=3, sticky="w", pady=(10, 0))
            ttk.Button(buttons, text="Abrir relatório (imagens e placar)",
                       command=lambda: open_path(result.out_dir / "relatorio.html")).pack(side="left")
            ttk.Button(buttons, text="Abrir pasta", command=lambda: open_path(result.out_dir)).pack(
                side="left", padx=(8, 0))
            done = f"Terminado: {len(result.maps)} partida(s)."
            if total_review:
                done += f" {total_review} round(s) com '?': confira no relatório."
            self.status.set(done)
        self.log(f"Arquivos salvos em: {result.out_dir}")


def build(root: tk.Tk) -> App:
    return App(root)


def main() -> None:
    root = tk.Tk()
    build(root)
    root.mainloop()


if __name__ == "__main__":
    main()
