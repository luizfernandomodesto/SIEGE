"""O quadro "IA do Google (grátis)", embaixo da aba "Alertas": a chave, o teste dela e a conferência de uma pasta já pronta.

A chave é digitada uma vez por PC e fica só nele (``ia_google``): a caixinha a mostra em bolinhas e fica vazia depois de guardada.
Tudo o que usa a internet roda numa thread, e a resposta chega pela fila de mensagens da janela (``App.poll``)."""

from __future__ import annotations

import threading
import webbrowser
from pathlib import Path

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import conferencia, ia_feed, ia_google, veredito

TITULO = "IA do Google (grátis)"
PASTA = "Conferir uma pasta..."
PARANDO = "Parando: falta só terminar o mapa que já foi pedido ao Google."
SEM_CHAVE = "Sem chave neste PC: a análise roda igual, só sem a conferência da IA."
COM_CHAVE = "Chave guardada neste PC. No fim de cada análise, a IA confere as kills e as mortes de cada mapa."
ERRADA = "Isso não parece uma chave do Google: copie de novo, inteira, sem espaço no meio."
NAO_GUARDOU = "A chave funciona, mas não consegui guardar neste PC (pasta de configuração sem permissão?)."
AJUDA = """Uma vez só em cada PC:

1. Clique em OK: abre a página de chaves do Google no navegador.
2. Entre com a sua conta do Google e aceite os termos, se pedir.
3. Clique em "Create API key" ("Criar chave de API").
4. Se pedir um projeto, escolha o que aparecer ou crie um novo com qualquer nome. Não use um projeto que já tenha cobrança.
5. Clique em "Copy" ("Copiar") ao lado da chave.
6. Volte aqui, cole na caixinha (Ctrl+V) e clique em "Testar chave".

Nunca clique em "Set up billing" ("Configurar faturamento"), nem ponha cartão. Sem isso o Google não tem como cobrar: quando a cota \
grátis do dia acaba, a IA só para até o dia seguinte.

Não mande a chave para ninguém. Ela vale como uma senha.

O que vai para o Google: só os recortes do kill feed, com os nicks dos dois times. No plano grátis, o Google pode usar o que recebe para \
melhorar os produtos dele, e gente de lá pode ver. Se você não quer isso, não ponha a chave: o resto do programa funciona igual."""


class IaPanel:
    def __init__(self, app):
        self.app = app
        self.trabalhando = False
        self.conferindo = False          # uma pasta, e não o teste da chave: o botão dela vira "Parar"
        self._parar = threading.Event()
        self.quadro = None

    def build(self, page, row: int) -> None:
        """Monta o quadro na página da aba "Alertas"."""
        quadro = self.quadro = ttk.LabelFrame(page, text=TITULO, padding=(8, 4))
        quadro.grid(row=row, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        quadro.columnconfigure(1, weight=1)
        ttk.Label(quadro, text="Chave").grid(row=0, column=0, sticky="w")
        self.texto = tk.StringVar(master=page)
        self.caixa = ttk.Entry(quadro, textvariable=self.texto, show="•", width=16)
        self.caixa.grid(row=0, column=1, sticky="ew", padx=(6, 8))
        self.caixa.bind("<Return>", lambda _e: self.testar())
        self.botoes = {}
        for coluna, (nome, texto, clique) in enumerate((("testar", "Testar chave", self.testar), ("apagar", "Apagar", self.apagar),
                                                        ("pegar", "Como pegar a chave", self.ajudar),
                                                        ("pasta", PASTA, self.escolher_pasta)), start=2):
            self.botoes[nome] = ttk.Button(quadro, text=texto, command=clique)
            self.botoes[nome].grid(row=0, column=coluna, padx=(0 if coluna == 2 else 6, 0))
        self.botoes["pasta"].grid(row=1, column=4, sticky="e", pady=(4, 0))     # (na linha de baixo: a aba não alarga a janela)
        self.estado = ttk.Label(quadro, style="Muted.TLabel", justify="left", wraplength=300)
        self.estado.grid(row=1, column=0, columnspan=4, sticky="w", pady=(4, 0))
        self._lado = 0                    # a largura do botão mais largo da ponta (com "Parar" ele encolhe, e a coluna não)
        quadro.bind("<Configure>", lambda e: self._quebrar(e.width), add="+")
        self._mostrar()

    def _quebrar(self, largura: int) -> None:
        """A frase de estado quebra a linha antes dos botões da ponta."""
        self._lado = max(self._lado, *(self.botoes[b].winfo_reqwidth() for b in ("pegar", "pasta")))
        self.estado.configure(wraplength=max(200, largura - self._lado - 36))

    def _mostrar(self, texto: str | None = None) -> None:
        """A linha de estado e os botões que valem agora."""
        tem = bool(ia_google.chave())
        self.estado.configure(text=texto or (COM_CHAVE if tem else SEM_CHAVE))
        for nome, vale in (("testar", True), ("apagar", tem), ("pasta", tem)):
            self.botoes[nome].state(["!disabled"] if vale and not self.trabalhando else ["disabled"])
        self.botoes["pasta"].configure(text="Parar" if self.conferindo else PASTA)
        if self.conferindo and not self._parar.is_set():
            self.botoes["pasta"].state(["!disabled"])

    def _rodar(self, texto: str, trabalho) -> None:
        """``trabalho()`` numa thread; o que ele devolver chega em ``on_event``."""
        self.trabalhando = True
        self._mostrar(texto)
        fila = self.app.queue

        def rodar() -> None:
            try:
                fila.put(trabalho())
            except Exception as erro:  # noqa: BLE001 - nunca deixa os botões presos (só o tipo do erro: a chave não aparece)
                fila.put(("ia_fim", f"Não deu certo: erro do programa ({type(erro).__name__})."))

        threading.Thread(target=rodar, daemon=True, name="r6rounds-ia").start()

    # ---------------------------------------------------------------- a chave

    def testar(self) -> None:
        """Testa a chave da caixinha (vazia: a guardada). A que o Google aceita é guardada."""
        if self.trabalhando:
            return
        nova = ia_google.limpar(self.texto.get())
        chave = nova or ia_google.chave()
        if not chave:
            self._mostrar("Cole a chave na caixinha primeiro. Se ainda não tem, clique em \"Como pegar a chave\".")
            return
        if not ia_google.parece_chave(chave):
            self._mostrar(ERRADA)
            return

        def trabalho():
            certa, texto = ia_google.Cliente(chave).testar()
            if certa and nova and not ia_google.guardar_chave(nova):
                certa, texto = False, NAO_GUARDOU
            return ("ia_chave", (certa and bool(nova), texto))

        self._rodar("Testando a chave...", trabalho)

    def apagar(self) -> None:
        if messagebox.askyesno("R6 Rounds", "Apagar a chave do Google deste PC? As análises passam a sair sem a conferência da IA.",
                               parent=self.app.root):
            ia_google.guardar_chave("")
            self.texto.set("")
            self._mostrar()

    def ajudar(self) -> None:
        if messagebox.askokcancel("Como pegar a chave do Google", AJUDA, parent=self.app.root):
            webbrowser.open(ia_google.PEGAR_CHAVE)
            self.caixa.focus_set()

    # ---------------------------------------------------------------- uma pasta já pronta

    def escolher_pasta(self) -> None:
        if self.conferindo:
            self._parar.set()
            self._mostrar(PARANDO)
            return
        if self.app.busy():
            self._mostrar("Espere a fila terminar para conferir uma pasta.")
            return
        inicio = self.app.results_folder()
        escolhida = filedialog.askdirectory(parent=self.app.root, mustexist=True, title="Pasta de resultados para a IA conferir",
                                            initialdir=str(inicio) if inicio.is_dir() else None)
        if escolhida:
            self.conferir_pasta(Path(escolhida))

    def conferir_pasta(self, pasta: Path) -> None:
        from .oficial_envio import folder_sheets

        cliente = ia_feed.cliente_deste_pc()
        if self.trabalhando or cliente is None:
            return
        self._parar.clear()
        self.conferindo, parar = True, self._parar.is_set

        def trabalho():
            videos = [p.parent for p in folder_sheets(pasta)]        # (na thread: uma pasta enorme não trava a janela)
            if not videos:
                return ("ia_fim", f"Não achei vídeo analisado na pasta {pasta.name}.")
            feitos = []
            for n, video in enumerate(videos, start=1):
                if parar():
                    break
                self.app.queue.put(("ia_andando", f"Conferindo a pasta {pasta.name}: vídeo {n} de {len(videos)}. Leva de 1 a 4 minutos "
                                                  "por mapa; dá para usar a janela."))
                feitos.append(ia_feed.de_uma_pasta(video, cliente, log=self.app.log, parar=parar))
            return ("ia_pasta", (pasta, feitos))

        self._rodar(f"Conferindo a pasta {pasta.name}...", trabalho)

    # ---------------------------------------------------------------- as respostas

    def on_event(self, tipo: str, dados) -> None:
        """Mensagem da thread, já na janela. Um erro aqui não pode parar a janela principal."""
        try:
            if tipo == "ia_andando":
                self._mostrar(PARANDO if self._parar.is_set() else dados)
                return
            self.trabalhando = self.conferindo = False
            if tipo == "ia_chave":
                guardada, texto = dados
                if guardada:
                    self.texto.set("")
                self._mostrar(texto)
            elif tipo == "ia_pasta":
                self._pasta_pronta(*dados)
            else:
                self._mostrar(dados)
        except Exception as erro:  # noqa: BLE001
            self.app.log(f"{ia_feed.NOME}: a janela falhou ({type(erro).__name__}).")

    def _pasta_pronta(self, pasta: Path, feitos: list) -> None:
        mapas, olhar = sum(len(f.leram) for f in feitos), sum(f.diferentes for f in feitos)
        texto = (f"{'Parei. ' if self._parar.is_set() else ''}Pasta {pasta.name}: a IA conferiu {mapas} mapa{'s' if mapas != 1 else ''}, com {olhar} "
                 f"round{'s' if olhar != 1 else ''} para olhar.")
        faltou = [x for f in feitos for x in (*f.faltou.values(), *f.pedacos)]
        if faltou:
            motivos = list(dict.fromkeys(porque for _, porque in faltou))
            texto += f" Ficou sem conferir: {len(faltou)} ({'; '.join(motivos)}). O nome de cada um está no registro."
        # (os vídeos dessa pasta que estão na fila mostram os alertas de agora, e não os do fim da análise)
        for linha in self.app.rows:
            resultado = getattr(linha, "result", None)
            fora = getattr(resultado, "out_dir", None)
            if fora is None or not Path(fora).resolve().is_relative_to(pasta.resolve()):
                continue
            achados = conferencia.ler(fora)
            if achados is not None:
                resultado.alerts, resultado.veredito = achados, veredito.da_pasta(fora) or resultado.veredito
                self.app.alerts.show(linha, resultado)
        self.app.alerts.open_folder(pasta)
        self._mostrar(texto)
