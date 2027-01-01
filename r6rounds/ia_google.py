"""A conversa com a IA grátis do Google (Gemini): a chave do analista, a ordem dos modelos e a cota do dia (0.17.66).

Quem monta a folha e compara é o ``ia_feed``; aqui só fica a rede.

- Não custa com a chave de um projeto sem cobrança (a janela avisa; daqui não dá para saber). O 429 quer dizer que a cota acabou:
  passa ao próximo modelo e não insiste. A cota vira à meia-noite do horário do Pacífico, e até lá o modelo que acabou nem é tentado.
- O pedido que volta com erro (o 503 do Google ocupado) também gasta a cota: na queda, só mais um modelo é pedido (``QUEDAS``). Caiu
  também, a live para, e é tentada de novo depois (``gui_ia``), começando pelos modelos que não caíram.
- A chave é do analista e fica só neste PC, em ``ia_google.json`` na pasta de configuração do programa, nunca na de resultados.
  Nenhum registro, mensagem, ``repr`` ou erro daqui a mostra: o erro da rede (que poderia trazer o cabeçalho do pedido) nunca vai junto.
- (0.17.75) A lista de modelos pode vir do ``ajustes.txt`` do analista (``ajustes``). O modelo que o Google aposentou, que não está no
  plano grátis ou que recusa o pedido não é "a cota acabou": sai escrito qual é e onde trocar (``Cliente.avisos``), também quando outro
  modelo respondeu no lugar dele.
- Uma análise de cada vez fala com o Google (``_FILA``), e quem espera é a thread da análise, nunca a janela.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import ajustes

ENDERECO = "https://generativelanguage.googleapis.com/v1beta/openai"
PEGAR_CHAVE = "https://aistudio.google.com/apikey"
# Do melhor para o pior no que foi medido.
MODELOS = ("gemini-helium", "gemini-4-hydrogen", "gemini-3.8-flash", "gemini-3.6-flash")
FRACOS = frozenset({"gemini-3.5-flash-lite"})       # erra uns 3 rounds em 10: não é mais pedido, e a resposta guardada dele não vale
DESCANSO_S = 600.0                      # o modelo ocupado, ou no limite por minuto, fica de fora por este tempo
DEMOROU_S = 1800.0                      # ... e o que não respondeu no prazo, por mais tempo: cada tentativa dessas custa ``TEMPO_S``
CAIU_S = 7200.0                         # ... e por este tempo ele vai para o fim da ordem: a próxima tentativa é com outro modelo
QUEDAS = 2                              # pedidos seguidos que caem: a live para aí, sem gastar a cota dos outros modelos
PRAZO_S = 420.0                         # o máximo que um mapa espera, somando todos os modelos
TEMPO_S = 300.0                         # ... e um pedido só, do começo ao fim (já veio resposta boa em 262 s)
RECUSAS = 2                             # vezes que um modelo recusa o pedido (400...) sem nenhuma resposta boa: fica fora desta live
QUEBRADAS = 2                           # respostas quebradas seguidas: o mapa para aí, sem gastar a cota dos outros modelos
OUTRO_USO = re.compile(r"embed|image|tts|audio|live|lite|robot|computer|research|exp|latest|preview")     # nomes que não servem de exemplo
ARQUIVO = "ia_google.json"

SEM_CHAVE = "sem a chave do Google"
RECUSADA = "o Google não aceitou a chave"
SEM_REDE = "sem internet, ou o Google não respondeu"
COTA = "a cota grátis de hoje acabou"
OCUPADO = "o Google estava ocupado"
QUEBRADA = "a resposta da IA não veio inteira"
SUMIU = "o Google não aceitou o pedido em nenhum dos modelos"
SEM_MODELO = "nenhum dos modelos da lista funciona mais no plano grátis do Google"
# Por que um modelo não serve mais (não é cota, e não passa sozinho); os dois primeiros ficam guardados até o dia seguinte.
APOSENTADO, FORA_DO_PLANO, NAO_ACEITOU = "aposentado", "fora do plano grátis", "não aceitou o pedido"
BOTAO = "Ajustar modelos..."             # (o nome do botão, citado nos avisos)

_FILA = threading.Lock()                # um pedido de cada vez
_ARQUIVO = threading.Lock()             # ... e uma gravação de cada vez


class SemResposta(RuntimeError):
    """A IA não respondeu; a mensagem é uma das frases acima, pronta para mostrar. ``geral``: não adianta tentar o próximo mapa."""

    def __init__(self, motivo: str, geral: bool = False):
        super().__init__(motivo)
        self.motivo, self.geral = motivo, geral


class _Rede(Exception):
    """O pedido não chegou ao Google (não leva o erro original junto)."""


class _Demorou(Exception):
    """O Google não respondeu a tempo."""


# --------------------------------------------------------------------------
# O que fica guardado neste PC
# --------------------------------------------------------------------------

def _caminho() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home() / ".config")
    return Path(base) / "R6 Rounds" / ARQUIVO


def _abrir() -> dict:
    """O que está guardado; {} sem o arquivo, ou com ele estragado. ``OSError`` se ele existe e não abriu agora."""
    try:
        dados = json.loads(_caminho().read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}
    return dados if isinstance(dados, dict) else {}


def _ler() -> dict:
    try:
        return _abrir()
    except OSError:
        return {}


def _gravar(**novo) -> bool:
    with _ARQUIVO:
        try:
            dados = _abrir() | novo
        except OSError:                   # (o antivírus segurou o arquivo: gravar agora apagaria a chave)
            return False
        caminho = _caminho()
        parte = caminho.with_name(caminho.name + ".tmp")
        try:
            caminho.parent.mkdir(parents=True, exist_ok=True)
            parte.touch(mode=0o600)
            parte.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(parte, caminho)
            return True
        except OSError:
            return False


def limpar(texto: str) -> str:
    """A chave como o Google a dá: sem os espaços, as aspas e as quebras de linha que vêm junto ao colar."""
    return re.sub(r"[\s\"'“”‘’]+", "", texto or "")


def parece_chave(chave: str) -> bool:
    """Só letras, números, "-", "_" e "." (nada que quebre o cabeçalho do pedido), do tamanho de uma chave."""
    return re.fullmatch(r"[A-Za-z0-9_.\-]{20,200}", chave) is not None


def chave() -> str:
    """A chave guardada neste PC; "" sem nenhuma."""
    guardada = _ler().get("chave")
    return guardada if isinstance(guardada, str) and parece_chave(guardada) else ""


def guardar_chave(nova: str) -> bool:
    """Guarda a chave (a cota de outra conta é outra: o que estava marcado como acabado volta a valer). "" apaga."""
    return _gravar(chave=nova, parados={} if nova != _ler().get("chave") else _ler().get("parados", {}))


def dia_do_pacifico(agora: float) -> str:
    """O dia no horário do Pacífico, em que a cota conta: UTC-8, e UTC-7 do 2º domingo de março ao 1º de novembro. Feito aqui
    porque o Windows não traz a lista de fusos do Python."""
    utc = dt.datetime.fromtimestamp(agora, dt.timezone.utc).replace(tzinfo=None)

    def domingo(mes: int, qual: int, hora: int) -> dt.datetime:
        primeiro = dt.datetime(utc.year, mes, 1, hora)
        return primeiro + dt.timedelta(days=(6 - primeiro.weekday()) % 7 + 7 * (qual - 1))

    verao = domingo(3, 2, 10) <= utc < domingo(11, 1, 9)
    return (utc - dt.timedelta(hours=7 if verao else 8)).date().isoformat()


# --------------------------------------------------------------------------
# A rede
# --------------------------------------------------------------------------

class _SemDesvio(urllib.request.HTTPRedirectHandler):
    """O endereço é fixo: um redirecionamento levaria a chave para outro lugar."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def enviar(caminho: str, corpo: bytes | None, chave: str, prazo: float) -> tuple[int, str]:
    """O pedido (GET sem ``corpo``) -> (código, texto da resposta). ``_Rede`` ou ``_Demorou`` sem resposta."""
    pedido = urllib.request.Request(ENDERECO + caminho, data=corpo, headers={"Content-Type": "application/json",
                                                                           "Authorization": f"Bearer {chave}"})
    try:
        fim = time.monotonic() + prazo
        with urllib.request.build_opener(_SemDesvio).open(pedido, timeout=prazo) as resposta:
            partes = []
            while parte := resposta.read1(1 << 16):          # (o ``timeout`` vale para cada pedaço; o prazo é do pedido todo)
                partes.append(parte)
                if time.monotonic() > fim:
                    raise TimeoutError
            return resposta.status, b"".join(partes).decode("utf-8", "replace")
    except urllib.error.HTTPError as erro:
        try:
            return erro.code, erro.read(20000).decode("utf-8", "replace")
        except Exception:  # noqa: BLE001 - o código já diz o que fazer
            return erro.code, ""
    except Exception as erro:  # noqa: BLE001 - sem rede, tempo esgotado, conexão cortada...
        demorou = isinstance(erro, TimeoutError) or isinstance(getattr(erro, "reason", None), TimeoutError)
    raise _Demorou if demorou else _Rede


def _recusou_a_chave(codigo: int, texto: str) -> bool:
    return codigo in (401, 403) or (codigo == 400 and re.search(r"api[ _]?key", texto, re.I) is not None)


def _sem_plano(texto: str) -> bool:
    """O 429 é de um modelo que não está no plano grátis ("limit: 0"; o Google também escreve "por dia" neste)?"""
    return re.search(r"limit:0(?!\.?\d)", re.sub(r"[\s_]+", "", texto.lower())) is not None


def _do_dia(texto: str) -> bool:
    """O 429 é da cota do dia (ou o modelo não está no plano grátis), e não do limite por minuto?"""
    return "perday" in re.sub(r"[\s_]+", "", texto.lower()) or _sem_plano(texto)


def _por_que(codigo: int, texto: str) -> str:
    """O motivo de um pedido não ter dado certo, para o registro: não decide nada (o que fazer é do ``_um_modelo``)."""
    if codigo == 429:
        junto = re.sub(r"[\s_]+", "", texto.lower())
        if _do_dia(texto):
            return "sem cota (o modelo não está no plano grátis)" if _sem_plano(texto) else "sem cota (acabou o dia)"
        return "limite por minuto" if "perminute" in junto else "limite do Google, sem dizer qual (429)"
    if _recusou_a_chave(codigo, texto):
        return RECUSADA
    if codigo == 504:
        return "demorou (504, o Google desistiu)"
    return "503/ocupado" if codigo == 503 else f"erro {codigo} do Google" + (" (o modelo não existe mais)" if codigo == 404 else "")


class Cliente:
    """Quem pergunta ao Google. ``enviar``, ``dormir`` e ``agora`` são trocados nos testes, que nunca usam a rede."""

    def __init__(self, chave: str, *, enviar=enviar, dormir=time.sleep, agora=time.time):
        self._chave, self._enviar, self._dormir, self._agora = chave, enviar, dormir, agora
        self.ajustes = ajustes.ler(MODELOS, FRACOS)
        self.modelos = self.ajustes.modelos      # a lista desta análise, na ordem
        self.recusas: dict[str, int] = {}        # modelo -> quantos pedidos seguidos ele recusou (400...), sem ser por causa da chave
        self.quedas = 0                  # os pedidos seguidos dele que caíram nesta live (503, ou passou do prazo)
        self.certos = 0                  # quantos pedidos dele voltaram com resposta boa
        self.log = lambda _texto: None   # recebe uma linha por pedido: o modelo, os segundos e o que o Google respondeu
        self.pedidos: list[tuple[str, str]] = []     # (modelo, o que o Google respondeu) de cada pedido desta live
        self.gasto = 0.0                 # os segundos que os pedidos dele levaram, sem a espera na fila de outra análise

    def __repr__(self) -> str:
        return "Cliente(chave guardada)" if self._chave else "Cliente(sem chave)"

    _descanso: dict[str, float] = {}     # modelo -> até quando fica de fora (de todas as análises desta sessão)
    _caiu: dict[str, float] = {}         # modelo -> quando ele não respondeu (503, ou passou do prazo)
    _falha = 0.0                         # quando saiu o último pedido, de qualquer modelo, se ele não deu certo; 0 se deu

    # --- os modelos de fora -----------------------------------------------------------------------

    def _parados(self) -> dict:
        """{modelo: motivo} dos que acabaram hoje, no dia do Pacífico."""
        hoje, guardado = dia_do_pacifico(self._agora()), _ler().get("parados")
        # (até a 0.17.74 o modelo aposentado ficava guardado com a frase ``SUMIU``)
        return {m: APOSENTADO if v[1] == SUMIU else v[1] for m, v in guardado.items() if isinstance(v, list) and len(v) == 2 and v[0] == hoje
                } if isinstance(guardado, dict) else {}

    def _parar(self, modelo: str, motivo: str) -> None:
        hoje = dia_do_pacifico(self._agora())
        _gravar(parados={m: [hoje, por] for m, por in (self._parados() | {modelo: motivo}).items()})

    def _ordem(self) -> list[str]:
        """Os modelos na ordem de sempre, com os que caíram há pouco no fim (o que caiu há mais tempo antes)."""
        recente = {m: t for m, t in self._caiu.items() if t + CAIU_S > self._agora()}
        return sorted(self.modelos, key=lambda m: recente.get(m, 0.0))

    def livre(self, espera: float = 0.0) -> bool:
        """Sobrou algum modelo para pedir agora, e já passou ``espera`` desde o último pedido que não deu certo?"""
        if self._falha + espera > self._agora():
            return False
        parados = self._parados()
        return any(m not in parados and self._descanso.get(m, 0.0) <= self._agora() for m in self.modelos)

    def _fora(self) -> dict:
        """{modelo da lista: motivo} dos que não adianta pedir agora: sem cota hoje, aposentado, fora do plano ou recusando o pedido."""
        fora = self._parados() | {m: NAO_ACEITOU for m, n in self.recusas.items() if n >= RECUSAS}
        return {m: fora[m] for m in self.modelos if m in fora}

    def avisos(self) -> tuple[str, ...]:
        """Frases para o resumo da live: o que o analista precisa arrumar nos modelos. () se está tudo certo (ou é só cota)."""
        fora = self._parados() | {m: NAO_ACEITOU for m in self.recusas}
        frases = [self.ajustes.problema.rstrip(".")] if self.ajustes.problema else []
        for motivo, um, varios in (
                (APOSENTADO, "o Google não oferece mais o modelo {} (saiu do ar, ou o nome está errado)",
                 "o Google não oferece mais os modelos {} (saíram do ar, ou o nome está errado)"),
                (FORA_DO_PLANO, "o modelo {} não está no plano grátis do Google", "os modelos {} não estão no plano grátis do Google"),
                (NAO_ACEITOU, "o modelo {} não aceitou o pedido do programa", "os modelos {} não aceitaram o pedido do programa")):
            quais = [m for m in self.modelos if fora.get(m) == motivo]
            if quais:
                frases.append((um if len(quais) == 1 else varios).format(_e(quais)))
        if not frases:
            return ()
        if all(fora.get(m) == NAO_ACEITOU for m in self.modelos):     # (todos recusaram: trocar de modelo pode não resolver)
            frases.append("como todos recusaram, o problema pode ser da conta ou do Google, e não dos modelos")
        frases.append(f'para trocar, clique em "{BOTAO}" na aba Alertas')
        if all(fora.get(m, COTA) != COTA for m in self.modelos):      # (ela não é tentada de novo sozinha)
            frases.append('depois de trocar, use "Conferir uma pasta..." nesta live')
        return tuple(frases)

    # --- o pedido ---------------------------------------------------------------------------------

    def perguntar(self, pedido: dict, ler):
        """Manda o pedido (sem o modelo) ao primeiro modelo que responder direito -> (modelo, o que ``ler`` tirou da resposta).
        ``ler(texto)`` devolve None se a resposta não presta. ``SemResposta`` se nenhum serviu."""
        if not self._chave:
            raise SemResposta(SEM_CHAVE, True)
        with _FILA:
            comeco = self._agora()
            try:
                return self._perguntar(pedido, ler)
            finally:
                self.gasto += max(0.0, self._agora() - comeco)

    def _perguntar(self, pedido: dict, ler):
        fim = self._agora() + PRAZO_S
        fora = self._fora()
        motivos = []
        for modelo in self._ordem():
            if modelo in fora:
                motivos.append(fora[modelo])
                continue
            if self._descanso.get(modelo, 0.0) > self._agora():
                motivos.append(OCUPADO)
                continue
            Cliente._falha = self._agora()
            resposta = self._um_modelo(modelo, pedido, ler, fim)
            if not isinstance(resposta, str):
                Cliente._falha = 0.0
                self.certos, self.quedas = self.certos + 1, 0
                self.recusas.pop(modelo, None)
                return modelo, resposta[0]
            motivos.append(resposta)
            if motivos.count(QUEBRADA) == QUEBRADAS:
                break
        # (o que passa sozinho vem primeiro: é por ele que a live é tentada de novo. O resto sai em ``avisos``)
        motivo = next((m for m in (QUEBRADA, OCUPADO, COTA) if m in motivos), SUMIU if NAO_ACEITOU in motivos else SEM_MODELO)
        # (com todos da lista fora, o próximo mapa nem é tentado)
        raise SemResposta(motivo, len(self._fora()) == len(self.modelos))

    def _um_modelo(self, modelo: str, pedido: dict, ler, fim: float):
        """(o que foi lido,), ou o motivo (uma frase) de este modelo não ter servido. ``SemResposta`` se a live para aqui."""
        corpo = json.dumps({"model": modelo, **pedido}).encode()
        descanso = DESCANSO_S
        for ultima in (False, True):                         # (só o pedido que nem chegou ao Google vai de novo)
            sobra = fim - self._agora()
            if sobra < 20:
                return OCUPADO
            saiu = self._agora()

            def diz(o_que: str) -> None:
                self.pedidos.append((modelo, o_que))
                self.log(f"IA do Google: pedido ao {modelo}, {self._agora() - saiu:.0f} s: {o_que}")

            try:
                codigo, texto = self._enviar("/chat/completions", corpo, self._chave, min(TEMPO_S, sobra))
            except _Demorou:
                codigo, texto, descanso = 504, "", DEMOROU_S
                diz("demorou (sem resposta no prazo)")
            except _Rede:
                diz("sem internet, ou a conexão caiu")
                if ultima:
                    raise SemResposta(SEM_REDE, True) from None
                self._dormir(5.0)
                continue
            if codigo == 200:
                self._caiu.pop(modelo, None)
                lido = _conteudo(texto, ler)
                diz("respondeu" if lido is not None else "a resposta não veio inteira")
                return QUEBRADA if lido is None else (lido,)
            if descanso != DEMOROU_S:
                diz(_por_que(codigo, texto))
            if codigo == 429:
                if _do_dia(texto):
                    motivo = FORA_DO_PLANO if _sem_plano(texto) else COTA
                    self._parar(modelo, motivo)
                    return motivo
                self._descanso[modelo] = self._agora() + DESCANSO_S
                return OCUPADO
            # (403 num modelo que ele pôs na lista, sem falar da chave: é o modelo que é fechado para a conta dele)
            fechado = codigo == 403 and modelo not in MODELOS and not re.search(r"api[ _]?key", texto, re.I)
            if _recusou_a_chave(codigo, texto) and not fechado:
                raise SemResposta(RECUSADA, True)
            if codigo < 500:
                if codigo == 404:                            # (o modelo sumiu: hoje não é mais tentado)
                    self._parar(modelo, APOSENTADO)
                    return APOSENTADO
                self.recusas[modelo] = self.recusas.get(modelo, 0) + 1
                return NAO_ACEITOU
            break
        self.quedas, self._caiu[modelo] = self.quedas + 1, self._agora()
        self._descanso[modelo] = self._agora() + descanso
        if self.quedas >= QUEDAS:
            raise SemResposta(OCUPADO, True)
        return OCUPADO

    def testar(self) -> tuple[bool, str]:
        """A chave funciona? (sim ou não, a frase para a janela). Só pede a lista de modelos, que não gasta a cota."""
        if not self._chave:
            return False, "Cole a chave primeiro."
        try:
            codigo, texto = self._enviar("/models", None, self._chave, 30.0)
        except (_Rede, _Demorou):
            return False, "Não consegui falar com o Google: veja a internet e tente de novo."
        if codigo == 200:
            return True, self._dos_modelos(texto)
        if _recusou_a_chave(codigo, texto):
            return False, "O Google não aceitou esta chave. Copie de novo, inteira, e cole aqui."
        if codigo == 429:
            return True, " ".join(["A chave funciona, mas a cota grátis de hoje acabou. Ela volta amanhã, e só aí dá para conferir os modelos.",
                                   *([self.ajustes.problema] if self.ajustes.problema else [])])
        return False, f"O Google está com problema agora (erro {codigo}). Tente de novo daqui a pouco."

    def _dos_modelos(self, texto: str) -> str:
        """A frase da chave que funciona, com o que há de errado na lista de modelos. ``texto``: a lista que o Google mostrou."""
        frases = ["A chave funciona."]
        if self.ajustes.problema:
            frases.append(self.ajustes.problema)
        mostrados = set(re.findall(r"[\"/]([a-z][a-z0-9.\-]+)\"", texto))
        faltam = [m for m in self.modelos if m not in mostrados]
        tem = [m for m in self.modelos if m in mostrados]
        hoje = [] if faltam else [a for a in self.avisos() if not a.startswith(self.ajustes.problema.rstrip(".") or "\n")]
        if hoje:                                 # (o nome está na lista do Google, mas o pedido de hoje voltou com erro)
            frases.append("Mas hoje " + ". ".join(a if i == 0 else a[:1].upper() + a[1:] for i, a in enumerate(hoje)) + ".")
        elif not faltam and not self.ajustes.problema:
            frases.append(f"O Google tem {_e(tem)}, nesta ordem." if self.modelos != MODELOS else
                          "No fim de cada análise, a IA confere as kills e as mortes de cada mapa.")
        elif faltam:
            frases.append(f"Mas o Google não mostra mais {_e(faltam)}; continua com {_e(tem)}." if tem else
                          "Mas o Google não mostra mais nenhum dos modelos da lista, e sem eles a IA não confere nada.")
            # (só para mostrar: o programa nunca escolhe um modelo sozinho)
            outros = sorted((m for m in mostrados - set(self.modelos) - FRACOS if m.startswith("gemini-") and not OUTRO_USO.search(m)), key=lambda m: [int(n) for n in re.findall(r"\d+", m)], reverse=True)[:5]
            frases.append(f'Para trocar, clique em "{BOTAO}".' + (f" O Google mostra, por exemplo: {', '.join(outros)}." if outros else ""))
        novos = [m for m in tem if m not in MODELOS]
        if novos:
            frases.append(f"O programa nunca foi medido com {_e(novos)}: confira os alertas da primeira live com calma.")
        return " ".join(frases)


def _e(nomes) -> str:
    """"a", "a e b", "a, b e c"."""
    *antes, ultimo = nomes
    return f"{', '.join(antes)} e {ultimo}" if antes else ultimo


def _conteudo(texto: str, ler):
    try:
        conteudo = json.loads(texto)["choices"][0]["message"]["content"]
        conteudo = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", conteudo)
        return ler(json.loads(conteudo))
    except Exception:  # noqa: BLE001 - qualquer resposta fora do combinado é resposta quebrada
        return None
