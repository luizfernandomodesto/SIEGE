"""A IA grátis do Google lê às cegas o kill feed de cada mapa, e o programa compara as kills e as mortes do nosso time (0.17.66).

É uma segunda pessoa olhando: ela recebe só os recortes do kill feed (``kills_linhas.npz``), sem saber o que o programa leu, e devolve
as linhas. Depois da análise, com os arquivos já gravados.

- Só marca: nenhuma kill, morte ou qualquer outra célula muda, nem para "?". Diferença vira alerta, com o que cada um leu: "conferir"
  quando ela viu um lance a mais, e "só para saber" quando só falta lance na leitura dela (``_nivel``).
- Ao Google só vão os recortes, o segundo dentro do round, o número da tela e o do round. Nada de data, adversário, mapa, link ou arquivo.
- Só kills e mortes do nosso time. Bomb, plant, bans e W/L não são perguntados.
- Sem chave, sem internet, sem cota ou com a resposta quebrada, a análise fica como estava, e sai escrito quais mapas a IA não conferiu.
- A resposta de cada mapa fica na pasta do vídeo (``ARQUIVO``): a mesma folha nunca é perguntada duas vezes. A de um modelo que não é
  mais usado (``ia_google.FRACOS``) não vale: o mapa é perguntado de novo.
- (0.17.67) A cota do dia é pequena: os mapas com kills em dúvida vão primeiro. O que ficou sem resposta por um motivo que passa
  (``PASSAM``) fica anotado na pasta (``pendente``), e a janela tenta de novo com a fila parada (``gui_ia``).

Medido em 21 lives de grade, com uma folha por round e um pedido por mapa. Quando ela leu diferente num round que o programa tinha certo,
quase sempre foi porque deixou de ver uma linha apagada ou colada em outra: por isso a falta sozinha não acende. A live de uma tela só
ainda não foi medida: fica de fora.
"""

from __future__ import annotations

import base64
import csv
import difflib
import gzip
import hashlib
import io
import json
import os
import re
from collections import Counter
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np

from . import conferencia as C
from . import folha as folha_final
from . import ia_google
from .killfeed import NAMES

ARQUIVO = "ia_google_respostas.json"     # na pasta do vídeo: o que a IA respondeu
RELATO = "ia_google.txt"                 # ... e o resumo, por extenso
NOME = "IA do Google"
REGRA, REGRA_RESUMO = "ia_kills", "ia_resumo"
CELULA = "Kills (IA)"
UMA_TELA = "live de uma tela só (a IA só foi testada nas lives de grade)"
SEM_FEED = "o kill feed não foi gravado"
LIVE_S = 600.0                           # depois disto (só o tempo dos pedidos), os mapas que faltam ficam sem a IA
PASSOU = f"a conferência já tinha levado {LIVE_S / 60:.0f} minutos nesta live, e a fila não espera mais"
PARADA = "você parou a conferência"
PASSAM = (ia_google.OCUPADO, ia_google.COTA, ia_google.SEM_REDE, ia_google.QUEBRADA, PASSOU)     # adianta tentar de novo mais tarde
FALTA = "falta"                          # em ``ARQUIVO``, junto das respostas: os motivos de ``PASSAM`` que deixaram mapa sem ler
SEM_LINHA = "a IA não viu nenhuma linha, ou o kill feed quase não foi gravado"
PARCIAL = "a resposta da IA não trouxe este pedaço"
DEMAIS = "a leitura da IA não fecha (mais de 5 kills nossas, ou a mesma pessoa morrendo duas vezes)"
CEDO_S = 45.0                            # a preparação dura 45 s: kill antes disso é de antes de o round valer
POUCAS = 20                              # folha com menos linhas que isto quase não tem o round (em 228 rounds: 0, 6, e o resto de 58 em diante)

# O pedido é o que foi medido, letra por letra: mudou aqui, tem que medir de novo.
PEDIDO = """You transcribe the kill feed of a Rainbow Six Siege match from image crops. Each line reads KILLER [weapon icon] VICTIM (a round crosshair = headshot). Left of each crop: the second inside the round and the player screen (T6, T9...). The SAME kill shows up on several screens and at nearby seconds: report it once. Red lines separate moments. A crop may also show a slice of the neighbouring line.
Our team, exactly 5 players: Atom, GMZ, Hotancold, Spiritz, Kason (usually with a tag such as .100T). Every other name is an opponent (5 per match).
Ignore messages ("has found the bombs", "Friendly Fire", "left the game", "BOMB SITES", "DROPPED THE DEFUSER"). A line with only one name and a skull = that player died alone (killer ""). Copy names as written, without the tag. If a name cannot be read write "?" and never guess. Include every distinct kill line of every round, in time order, also kills between opponents or between our own players.
Each image is one round; the text before it says which."""
_TEXTO, _NUMERO, _LISTA = {"type": "string"}, {"type": "number"}, "array"
_LINHA = {"type": "object", "properties": {"second": _NUMERO, "killer": _TEXTO, "victim": _TEXTO, "sure": {"type": "boolean"}},
          "required": ["second", "killer", "victim", "sure"]}
_ROUND = {"type": "object", "properties": {"round": {"type": "integer"}, "kills": {"type": _LISTA, "items": _LINHA}},
          "required": ["round", "kills"]}
FORMATO = {"type": "object", "properties": {"rounds": {"type": _LISTA, "items": _ROUND}}, "required": ["rounds"]}


# --------------------------------------------------------------------------
# A folha de um round (também é a que foi medida)
# --------------------------------------------------------------------------

LINHA = (19, 286)                        # o recorte de uma linha do feed na grade (``killfeed.line_crops``)
X0, ESCALA, ROTULO = 84, 2, 92           # onde o texto começa no recorte, quanto ele cresce e a coluna do segundo e da tela
COLUNA, ALTURA, VAO = (LINHA[1] - X0) * ESCALA + ROTULO, LINHA[0] * ESCALA + 3, 12
POR_COLUNA, TELAS, RECORTES = 60, 5, 3   # linhas por coluna, telas por momento e recortes diferentes por linha do feed
JUNTAS_S, ROUND_S, DEPOIS_S = 1.1, 420, 4
LONGO_S = 1200                           # o round que demora mais que ``ROUND_S`` até o próximo começar: a folha vai até lá
_ASSETS = Path(__file__).resolve().parent / "assets"


def _nitidez(recorte: np.ndarray) -> float:
    """Quanto texto o recorte tem."""
    r = recorte[4:15, 110:275].astype(float)
    return (np.abs(np.diff(r, axis=1)) > 28).mean()


def _contorno(recorte: np.ndarray) -> np.ndarray:
    r = recorte[2:17, 110:275].astype(float)
    r = np.abs(np.diff(r, axis=1))
    return (r - r.mean()) / (r.std() + 1e-6)


def _distintos(recortes: list) -> list:
    """Dos recortes de uma linha do feed, os que mostram textos diferentes (até ``RECORTES``), o mais nítido primeiro na escolha."""
    escolhidos: list = []
    contornos: list = []
    for x in sorted([x for x in recortes if _nitidez(x[1]) > .02] or recortes[:1], key=lambda x: -_nitidez(x[1])):
        a = _contorno(x[1])
        if all(max((np.roll(a, (dy, dx), (0, 1)) * b).mean() for dy in (-1, 0, 1) for dx in (-1, 0, 1)) < .55 for b in contornos):
            escolhidos.append(x)
            contornos.append(a)
        if len(escolhidos) == RECORTES:
            break
    return sorted(escolhidos, key=lambda x: x[0])


class Folhas:
    """As folhas de um vídeo, dos recortes do kill feed que a análise guardou na pasta dele."""

    def __init__(self, pasta):
        from .readings import FILE, load_kill_crops

        self.porque = ""
        try:
            with gzip.open(Path(pasta) / FILE, "rt", encoding="utf-8") as fh:
                self.linhas = (json.load(fh).get("kills") or {}).get("linhas") or []
            z = load_kill_crops(pasta)
        except (OSError, ValueError, KeyError):
            z = None
        if not z or not self.linhas or not len(z["recortes"]):
            self.porque = SEM_FEED
            return
        if z["recortes"].shape[1:] != LINHA:
            self.porque = UMA_TELA
            return
        self.recortes: dict[int, list] = {}
        for quais, linha, hora in (("recortes", "linha", "t"), ("emendas", "emenda_linha", "emenda_t")):
            for j, i in enumerate(z.get(linha, ())):
                self.recortes.setdefault(int(i), []).append((float(z[hora][j]), z[quais][j]))
        with np.load(_ASSETS / "ia_rotulo.npz") as letras:
            self.letras = {c: (d, a) for c, d, a in zip(letras["letras"].tolist(), letras["desenho"], letras["avanco"])}

    def _fileiras(self, t0: int, t1: float) -> list[tuple]:
        """(rótulo, recorte, começa um momento novo?) de cada linha da folha."""
        achadas = []
        for i, linha in enumerate(self.linhas):
            if t0 <= linha["t"] < t1 and linha["n"] >= 2 and i in self.recortes:
                recortes = sorted(self.recortes[i], key=lambda x: x[0])
                nitidez = max(_nitidez(x[1]) for x in recortes)
                if nitidez > .07 or (linha["n"] >= 7 and nitidez > .02):
                    achadas.append((linha["t"], linha["tela"], recortes, nitidez))
        achadas.sort(key=lambda x: x[0])
        momentos: list[list] = []
        for g in achadas:
            if momentos and g[0] - momentos[-1][-1][0] <= JUNTAS_S:
                momentos[-1].append(g)
            else:
                momentos.append([g])
        out = []
        for momento in momentos:
            telas: dict[int, list] = {}
            for g in momento:
                telas.setdefault(g[1], []).append(g)
            novo = True
            for dela in sorted(telas.values(), key=lambda v: (-len(v), -np.mean([g[3] for g in v])))[:TELAS]:
                for g in dela:
                    for t, recorte in _distintos(g[2]):
                        out.append((f"{t - t0:.1f}s T{g[1]}", recorte, novo))
                        novo = False
        return out

    def _escrever(self, folha: np.ndarray, x: int, y: int, texto: str) -> None:
        """O rótulo, com as letras guardadas em ``ia_rotulo.npz`` (o Windows não tem a fonte com que a folha foi medida)."""
        caneta = float(x)
        for letra in texto:
            desenho, avanco = self.letras[letra]
            onde = int(caneta + .5) - 2
            alvo = folha[y:y + desenho.shape[0], max(0, onde):onde + desenho.shape[1]]
            alvo[:] = np.minimum(alvo, 255 - desenho[:alvo.shape[0], max(0, -onde):, None])
            caneta += avanco

    def folha(self, t0: int, t1: float, minimo: int = 1) -> np.ndarray | None:
        """A imagem RGB do round que vai de ``t0`` a ``t1`` (segundos do vídeo); None com menos de ``minimo`` linhas com texto."""
        from PIL import Image

        fileiras = self._fileiras(t0, t1)
        if len(fileiras) < max(1, minimo):
            return None
        colunas = (len(fileiras) - 1) // POR_COLUNA + 1
        por = -(-len(fileiras) // colunas)
        folha = np.full((por * ALTURA, colunas * (COLUNA + VAO) - VAO, 3), 255, np.uint8)
        for j, (rotulo, recorte, novo) in enumerate(fileiras):
            x, y = (j // por) * (COLUNA + VAO), (j % por) * ALTURA
            linha = Image.fromarray(recorte[:, X0:]).convert("RGB").resize((COLUNA - ROTULO, LINHA[0] * ESCALA), Image.LANCZOS)
            folha[y + 2:y + 2 + LINHA[0] * ESCALA, x + ROTULO:x + COLUNA] = np.asarray(linha)
            self._escrever(folha, x + 2, y + 11, rotulo)
            if novo:
                folha[y:y + 2, x:x + COLUNA + 1] = (255, 0, 0)
        return folha


def imagens(folha: np.ndarray) -> list[bytes]:
    """As colunas da folha, cada uma um JPEG no tamanho em que foi medida."""
    from PIL import Image

    out = []
    for x in range(0, folha.shape[1], COLUNA + VAO):
        coluna = Image.fromarray(folha[:, x:x + COLUNA])
        coluna = coluna.resize((COLUNA * 3 // 2, int(coluna.height * 1.5)), Image.LANCZOS)
        dados = io.BytesIO()
        coluna.save(dados, "JPEG", quality=88)
        out.append(dados.getvalue())
    return out


def pedido(folhas: dict[int, np.ndarray]) -> dict:
    """O pedido de um mapa (round -> folha), sem o modelo."""
    partes: list[dict] = [{"type": "text", "text": PEDIDO}]
    for n, folha in sorted(folhas.items()):
        partes.append({"type": "text", "text": f"Round {n}:"})
        partes += [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(i).decode()}}
                   for i in imagens(folha)]
    return {"reasoning_effort": "low", "messages": [{"role": "user", "content": partes}],
            "response_format": {"type": "json_schema", "json_schema": {"name": "feed", "schema": FORMATO}}}


# --------------------------------------------------------------------------
# A resposta
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class Leitura:
    """O que a IA leu num round: as kills de cada um dos nossos, quem morreu e as linhas, como ela as escreveu."""

    kills: dict
    morreu: frozenset
    linhas: tuple = ()                    # (segundo do round, quem matou, quem morreu)


def nosso(nome: str) -> str | None:
    """Qual dos nossos é este nome ("Kasonn.100T" é o Kason); None se é de um adversário. Nos rounds medidos os
    nossos vieram sempre escritos certo: a folga é pequena, e com a sigla de outro time ("Karson.XYZ") não há folga."""
    escrito, _, sigla = (x.strip().lower() for x in nome.partition("."))
    achado = difflib.get_close_matches(escrito, [n.lower() for n in NAMES], 1, .88)
    if not achado or (escrito != achado[0] and sigla and "100" not in sigla):
        return None
    return next(n for n in NAMES if n.lower() == achado[0])


def resposta(dados, pedidos) -> dict[int, list] | None:
    """{round: [[segundo, quem matou, quem morreu]]} da resposta da IA, só dos rounds pedidos; None se ela não presta. O round em
    que ela disse não ver nenhuma linha vem com []; o que ela pulou não vem."""
    out: dict[int, list] = {}
    for r in dados["rounds"]:
        linhas = [[round(float(k["second"]), 1), str(k["killer"] or ""), str(k["victim"] or "")] for k in r["kills"]]
        if int(r["round"]) in pedidos:
            out.setdefault(int(r["round"]), []).extend(linhas)
    return out if any(out.values()) else None


def leitura(linhas: list) -> Leitura:
    """A conta de um round: a mesma linha uma vez só, e a kill em um dos nossos não conta como kill."""
    kills, morreu, vistas, limpas = Counter(), set(), set(), []
    for segundo, matou, caiu in linhas:
        a, b = nosso(matou), nosso(caiu)
        linha = (a or matou.lower(), b or caiu.lower())
        if linha in vistas:
            continue
        vistas.add(linha)
        limpas.append((segundo, a or matou, b or caiu))
        if a and not b:
            kills[a] += 1
        if b:
            morreu.add(b)
    return Leitura({n: kills[n] for n in NAMES}, frozenset(morreu), tuple(limpas))


def _nao_fecha(ia: Leitura) -> bool:
    """A leitura é impossível: são 5 adversários, e ninguém morre duas vezes no round (acontece se a folha do round traz junto uma
    tentativa que foi refeita)."""
    caiu = Counter(b.split(".")[0].strip().lower() for _, _, b in ia.linhas if b.strip(" ?"))
    return sum(ia.kills.values()) > C.TIME or any(n > 1 for n in caiu.values())


# --------------------------------------------------------------------------
# Os rounds do programa
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class Rodada:
    """Um round como o programa o deu: ``kills`` e ``morreu`` são os da planilha do vídeo."""

    mapa: int
    mapa_nome: str
    n: int
    t0: int | None                        # o segundo do vídeo em que o round começa; None = não está no vídeo, ou sem o link
    link: str = ""
    kills: dict | None = None             # None = não lidas (ou "?")
    morreu: frozenset = frozenset()
    sem_linha: frozenset = frozenset()    # quem morreu sem linha no feed (saiu da partida, ou a conta do round): a IA não tem como ver
    relidos: frozenset | None = None      # (jogador, "kill"/"morte") que a releitura do programa também viu; None = não se sabe


def _provas(m, n: int, ev) -> dict:
    """``sem_linha`` e ``relidos`` de um round da análise."""
    from .conferencia_contas import _confirmada, _saidas
    from .momentos import DEATH, KILL

    rk = getattr(ev, "kills", None)
    if rk is None:
        return {}
    r = C.Round(m, n, ev)
    lances: dict[tuple, bool] = {}        # (jogador com 2 kills: as duas têm que estar na releitura)
    for x in r.lances:
        if x.kind in (KILL, DEATH):
            qual = (x.who, "kill" if x.kind == KILL else "morte")
            lances[qual] = lances.get(qual, True) and _confirmada(r, x.who, x.kind, x.t) is not None
    return {"sem_linha": frozenset({*_saidas(rk), *rk.wiped, *rk.tab_died}), "relidos": frozenset(q for q, viu in lances.items() if viu)}


def _rodada(mapa: int, nome: str, linha, t0: int | None, link: str) -> Rodada:
    from .oficial import _ticked, _whole

    kills = {n: _whole(linha.kills[2 * i]) for i, n in enumerate(NAMES)} if linha.kills else {}
    morreu = frozenset(n for i, n in enumerate(NAMES) if linha.kills and _ticked(linha.kills[2 * i + 1]))
    return Rodada(mapa, nome, linha.round, t0, link, kills if kills and None not in kills.values() else None, morreu)


def da_analise(maps, source) -> list[Rodada]:
    """Os rounds de uma análise que acabou de terminar."""
    from .inicio_round import _all_starts
    from .report import sheet_rows

    comecos = {(m.number, n): t for m, starts in _all_starts(maps) for n, t in starts.items()}
    out = []
    for m in maps:
        for n, (ev, linha) in enumerate(zip(m.rounds, sheet_rows([m], source, alerts=[])), start=1):
            t = None if ev.before_recording else comecos.get((m.number, n))
            out.append(replace(_rodada(m.number, m.name or f"Mapa {m.number}", linha, None if t is None else max(0, int(t)),
                                       C.link(source, t)), n=n, **_provas(m, n, ev)))
    return out


def da_pasta(pasta) -> list[Rodada]:
    """Os rounds de um vídeo já pronto: as kills da planilha dele, o número de cada mapa do ``rounds.csv``. O mapa que não bate nos dois
    fica de fora."""
    from .report import current_sheet, read_sheet, sheet_map_name

    grupos: list[list] = []
    planilha = current_sheet(Path(pasta))
    if planilha is None:
        raise FileNotFoundError("a planilha da última análise não foi gravada")
    for linha in read_sheet(planilha):
        if grupos and grupos[-1][-1].map == linha.map and linha.round > grupos[-1][-1].round:
            grupos[-1].append(linha)
        else:
            grupos.append([linha])
    mapas: dict[int, tuple[str, int]] = {}
    with open(Path(pasta) / "rounds.csv", newline="", encoding="utf-8-sig") as fh:
        for x in csv.DictReader(fh, delimiter=";"):
            if x["round"].isdigit():                       # (o descartado não tem número)
                nome, n = mapas.get(int(x["mapa"]), (x["nome_mapa"], 0))
                mapas[int(x["mapa"])] = (nome, n + 1)
    out = []
    for numero, (nome, quantos) in sorted(mapas.items()):
        escrito = sheet_map_name(nome) or f"Mapa {numero}"
        grupo = next((g for g in grupos if g[0].map == escrito and len(g) == quantos), None)
        if grupo is None:
            continue
        grupos.remove(grupo)
        for n, linha in enumerate(grupo, start=1):
            t = re.search(r"[?&]t=(\d+)s?", linha.link or "")
            link = re.sub(r"([?&]t=)0s?$", r"\g<1>1s", linha.link or "")       # (``conferencia.PISO_S``)
            out.append(replace(_rodada(numero, nome or f"Mapa {numero}", linha, int(t.group(1)) if t else None, link), n=n))
    return out


# --------------------------------------------------------------------------
# A conferência
# --------------------------------------------------------------------------

@dataclass
class Conferido:
    """O que a IA fez num vídeo."""

    alertas: list = field(default_factory=list)            # os ``conferencia.Alerta`` novos
    leram: dict = field(default_factory=dict)              # número do mapa -> (nome, quantos rounds, modelo)
    faltou: dict = field(default_factory=dict)             # número do mapa -> (nome, por quê): o mapa inteiro
    pedacos: list = field(default_factory=list)            # (mapa e rounds, por quê): o que ficou de fora num mapa lido
    avisos: tuple = ()                                     # o que arrumar nos modelos do Google (``Cliente.avisos``)
    linhas: dict = field(default_factory=dict)             # mapa -> {round: [(segundo do vídeo, quem matou, quem morreu)]}, para a folha

    @property
    def diferentes(self) -> int:
        """Os rounds para olhar."""
        return sum(a.regra == REGRA and a.nivel == C.CONFERIR for a in self.alertas)

    def resumo(self) -> str:
        """"IA do Google: conferiu Bank (12 rounds) e Border (11 rounds), com 1 round diferente. Não conferiu Labs: ..."."""
        frases = []
        if self.leram:
            n, saber = self.diferentes, sum(a.regra == REGRA for a in self.alertas) - self.diferentes
            frases.append("conferiu " + C._e([f"{nome} ({k} round{'s' if k != 1 else ''})" for nome, k, _ in self.leram.values()])
                          + (f", com {n} round{'s' if n != 1 else ''} para olhar" if n else "")
                          + (f"{' e' if n else ', com'} {saber} só para saber" if saber else "" if n else ", e bateu com o programa"))
        por: dict[str, list] = {}
        for nome, porque in [*self.faltou.values(), *self.pedacos]:
            por.setdefault(porque, []).append(nome)
        frases += [f"não conferiu {C._e(nomes)}: {porque}" for porque, nomes in por.items()]
        frases += self.avisos
        return f"{NOME}: " + ". ".join(f if i == 0 else f[:1].upper() + f[1:] for i, f in enumerate(frases or ["nada para conferir"])) + "."


def ate_quando(r: Rodada, rounds: list[Rodada], comecos: list[int]) -> float:
    """Até que segundo do vídeo vai a folha de um round: o começo do próximo round do mesmo mapa, mesmo que ele demore (pausa, ou o
    começo do round marcado cedo); ``ROUND_S`` quando o próximo não se sabe (o último round do mapa, ou o seguinte sem o começo)."""
    proximo = min((t for t in comecos if t > r.t0), default=None)
    limite = r.t0 + (LONGO_S if proximo is not None and any(x.t0 == proximo and x.n == r.n + 1 for x in rounds) else ROUND_S)
    return limite if proximo is None else min(proximo + DEPOIS_S, limite)


def _guardadas(pasta) -> dict:
    try:
        dados = json.loads((Path(pasta) / ARQUIVO).read_text(encoding="utf-8"))
        return dados if isinstance(dados, dict) else {}
    except (OSError, ValueError):
        return {}


def _guardar(pasta, dados: dict) -> None:
    caminho = Path(pasta) / ARQUIVO
    parte = caminho.with_name(caminho.name + ".tmp")
    try:
        parte.write_text(json.dumps(dados, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(parte, caminho)
    except OSError:
        pass                              # (só faz perguntar de novo da próxima vez)


def pendente(pasta) -> tuple:
    """Os motivos, dos que passam, que deixaram mapa deste vídeo sem a IA; vazio se não ficou nenhum."""
    falta = _guardadas(pasta).get(FALTA)
    return tuple(m for m in falta if m in PASSAM) if isinstance(falta, list) else ()


def _anotar(pasta, feito: Conferido) -> None:
    if any(porque == PARADA for _, porque in feito.faltou.values()):     # (parou no meio: continua valendo o que estava anotado)
        return
    falta = [m for m in PASSAM if any(porque == m for _, porque in feito.faltou.values())]
    guardadas = _guardadas(pasta)
    if falta != (guardadas.get(FALTA) or []):
        _guardar(pasta, {k: v for k, v in guardadas.items() if k != FALTA} | ({FALTA: falta} if falta else {}))


def _ler_mapa(pasta, folhas: dict, cliente, fim: str = "") -> tuple[str, dict[int, list]]:
    """(modelo, {round: linhas}) de um mapa: a resposta guardada desta mesma folha, ou a do Google. Com ``fim`` (por que o Google não
    é mais perguntado neste vídeo), só a guardada."""
    marca = hashlib.sha256(json.dumps(pedido(folhas)).encode()).hexdigest()
    guardadas = _guardadas(pasta)
    try:
        achada = guardadas[marca]
        antes = str(achada["modelo"]), {int(n): [[float(s), str(a), str(b)] for s, a, b in ls] for n, ls in achada["rounds"].items()}
        if antes[0] in ia_google.FRACOS:
            antes = "", {}
    except (KeyError, TypeError, ValueError, AttributeError):
        antes = "", {}
    faltam = {n: folha for n, folha in folhas.items() if n not in antes[1]}
    if not faltam:
        return antes
    try:                                  # (da resposta que veio pela metade, só se pergunta o que faltou)
        if fim:
            raise ia_google.SemResposta(fim, True)
        modelo, lidos = cliente.perguntar(pedido(faltam), lambda dados: resposta(dados, faltam))
    except ia_google.SemResposta:
        if antes[1]:
            return antes
        raise
    lidos = antes[1] | lidos
    _guardar(pasta, guardadas | {marca: {"modelo": modelo, "rounds": lidos}})
    return modelo, lidos


def _vezes(n: int) -> str:
    return "nenhuma kill" if not n else f"{n} kill{'s' if n != 1 else ''}"


def _leu(kills: dict, morreu) -> str:
    """"Atom 2 kills, Kason 1 kill; morreram GMZ e Kason"."""
    fez = ", ".join(f"{n} {_vezes(kills[n])}" for n in NAMES if kills[n]) or "nenhuma kill nossa"
    caiu = [n for n in NAMES if n in morreu]
    return f"{fez}; " + (f"morre{'ram' if len(caiu) > 1 else 'u'} {C._e(caiu)}" if caiu else "ninguém nosso morreu")


def _diferentes(r: Rodada, ia: Leitura) -> list[str]:
    """Os nossos que a IA e o programa contam diferente. A morte sem linha no feed (``Rodada.sem_linha``) ela não tinha como ver."""
    return [n for n in NAMES if ia.kills[n] != r.kills[n] or n in ia.morreu - r.morreu or n in r.morreu - ia.morreu - r.sem_linha]


def _nivel(r: Rodada, ia: Leitura) -> str:
    """"conferir" quando a IA viu um lance a mais que o programa: nas medidas, foi quase sempre erro do programa. Quando só falta
    lance na leitura dela, quase sempre foi ela que não viu a linha: "só para saber", menos se a releitura do programa também não
    achou esse lance (aí são duas leituras contra uma)."""
    if any(ia.kills[n] > r.kills[n] for n in NAMES) or ia.morreu - r.morreu:
        return C.CONFERIR
    faltam = {(n, "kill") for n in NAMES if ia.kills[n] < r.kills[n]} | {(n, "morte") for n in r.morreu - ia.morreu - r.sem_linha}
    return C.SABER if r.relidos is None or faltam <= r.relidos else C.CONFERIR


def comparar(r: Rodada, ia: Leitura, em_duvida: bool = False) -> C.Alerta | None:
    """O alerta do round em que a IA leu outra coisa (ou em que o programa ficou no "?"); None se bateu, ou se a leitura dela não
    fecha (``_nao_fecha``)."""
    if _nao_fecha(ia):
        return None
    sem = r.kills is None
    difere = [] if sem else _diferentes(r, ia)
    if any(x[0] < CEDO_S for x in ia.linhas):
        valem = leitura([list(x) for x in ia.linhas if x[0] >= CEDO_S])
        if sem or len(_diferentes(r, valem)) < len(difere):
            ia, difere = valem, [] if sem else _diferentes(r, valem)
    if not sem and not difere and not em_duvida:
        return None
    dela = _leu(ia.kills, ia.morreu)
    if sem or em_duvida:
        motivo = f'As kills deste round ficaram com "?". A {NOME} leu: {dela}.'
        if not sem:
            motivo += " É igual ao que o programa tinha contado." if not difere else f" O programa tinha contado: {_leu(r.kills, r.morreu)}."
    else:
        partes = []
        for n in difere:
            if ia.kills[n] != r.kills[n]:
                partes.append(f"{n} com {_vezes(ia.kills[n])} para a IA e {_vezes(r.kills[n])} para o programa")
            if n in ia.morreu ^ r.morreu and (n in ia.morreu or n not in r.sem_linha):
                partes.append(f"{n} {'morreu' if n in ia.morreu else 'ficou vivo'} para a IA e {'morreu' if n in r.morreu else 'ficou vivo'} "
                              "para o programa")
        motivo = f"A {NOME} leu o kill feed deste round de outro jeito: {'; '.join(partes)}."
        if all(ia.kills[n] <= r.kills[n] for n in NAMES) and ia.morreu <= r.morreu:
            motivo += " Ela não viu nada a mais, só a menos: quase sempre é uma linha que ela deixou de ver."
            if r.relidos is None and r.morreu - ia.morreu:
                motivo += " Quem sai da partida também conta como morto, e isso não tem linha no kill feed."
            elif _nivel(r, ia) == C.CONFERIR:
                motivo += " Mas a segunda leitura do programa também não achou esse lance."
    lances = [f"{int(s) // 60}:{int(s) % 60:02d} {a or 'sozinho'} > {b}" for s, a, b in ia.linhas
              if sem or em_duvida or {nosso(a), nosso(b)} & set(difere)]
    if lances:
        motivo += f" Linhas que ela viu (tempo desde o começo do round): {', '.join(lances)}."
    nivel = C.CONFERIR if sem or em_duvida else _nivel(r, ia)
    return C.Alerta(REGRA, nivel, r.mapa, r.mapa_nome, r.n, CELULA, (), "",
                    C.NAO_LIDO if sem or em_duvida else _leu(r.kills, r.morreu), motivo,
                    None if r.t0 is None else float(r.t0), r.link)


def ler(pasta, rodadas: list[Rodada], cliente, *, duvidas=frozenset(), log=print, parar=lambda: False) -> Conferido:
    """A IA lê os mapas de um vídeo e o programa compara. ``duvidas``: os (mapa, round) que vão com "?" nas kills, e os mapas deles são
    lidos primeiro, os com mais dúvida antes. ``parar()``: verdadeiro depois do botão "Parar" (o pedido que está no ar termina). Nunca
    levanta."""
    feito = Conferido()
    cliente.log, cliente.pedidos = log, []
    mapas: dict[int, list[Rodada]] = {}
    for r in rodadas:
        mapas.setdefault(r.mapa, []).append(r)
    try:
        folhas = Folhas(pasta) if mapas else None
    except Exception as erro:  # noqa: BLE001 - é uma conferência a mais: a análise não depende dela
        feito.faltou = {m: (rs[0].mapa_nome, f"erro do programa ({type(erro).__name__})") for m, rs in mapas.items()}
        return feito
    comecos = sorted(r.t0 for r in rodadas if r.t0 is not None)
    tem = bool(folhas is not None and not folhas.porque and _guardadas(pasta).keys() - {FALTA})
    pedacos: dict[int, list] = {}
    cliente.quedas, cliente.recusas = 0, {}
    fim, quebradas = "", 0                # o motivo que vale para o resto do vídeo; os mapas seguidos com resposta quebrada
    for mapa, rounds in sorted(mapas.items(), key=lambda x: -sum(m == x[0] for m, _ in duvidas)):
        nome = rounds[0].mapa_nome
        if parar():
            fim = PARADA
        elif cliente.quedas >= ia_google.QUEDAS:      # (também quando o que caiu era só do pedaço que faltava de um mapa)
            fim = fim or ia_google.OCUPADO
        elif cliente.gasto > LIVE_S:
            fim = fim or PASSOU
        # (o mapa já lido de outra vez entra mesmo assim: sem ele, o alerta dele sumiria e o veredito viraria "pode enviar")
        if folhas.porque or (fim and not tem):
            feito.faltou[mapa] = (nome, folhas.porque or fim)
            continue
        try:
            dele = {}
            for r in rounds:
                if r.t0 is not None:
                    folha = folhas.folha(r.t0, ate_quando(r, rounds, comecos), POUCAS)
                    if folha is not None:
                        dele[r.n] = folha
            if not dele:
                feito.faltou[mapa] = (nome, "nenhum round com o kill feed legível" if any(r.t0 is not None for r in rounds)
                                      else "sem o link do começo dos rounds")
                continue
            if not fim:
                log(f"{NOME}: lendo o kill feed de {nome} ({len(dele)} rounds)...")
            modelo, lidos = _ler_mapa(pasta, dele, cliente, fim)
            quebradas = 0
            lidas = {n: leitura(linhas) for n, linhas in lidos.items() if linhas}
            boas = {n for n, ia in lidas.items() if not _nao_fecha(ia)}
            novos = [a for r in rounds if r.n in boas and (a := comparar(r, lidas[r.n], (r.mapa, r.n) in duvidas)) is not None]
        except ia_google.SemResposta as erro:
            feito.faltou[mapa] = (nome, erro.motivo)
            quebradas = quebradas + 1 if erro.motivo == ia_google.QUEBRADA else 0
            fim = erro.motivo if erro.geral or quebradas == 2 else ""
            continue
        except Exception as erro:  # noqa: BLE001
            feito.faltou[mapa] = (nome, f"erro do programa ({type(erro).__name__})")
            continue
        feito.alertas += novos
        if boas:
            feito.leram[mapa] = (nome, len(boas), modelo)
            feito.linhas[mapa] = {r.n: [(r.t0 + s, a, b) for s, a, b in lidas[r.n].linhas] for r in rounds if r.n in boas}
        for porque, quais in ((PARCIAL, set(dele) - set(lidos)), (DEMAIS, set(lidas) - boas),
                              (SEM_LINHA, {r.n for r in rounds} - set(dele) | set(lidos) - set(lidas))):
            if quais:
                pedacos.setdefault(mapa, []).append((f"{nome} {C._nos_rounds(sorted(quais)).split(' ', 1)[-1]}", porque))
    # (na ordem do vídeo, e não na de leitura)
    feito.leram, feito.faltou = ({m: de[m] for m in mapas if m in de} for de in (feito.leram, feito.faltou))
    feito.pedacos = [p for m in mapas for p in pedacos.get(m, ())]
    feito.alertas.sort(key=lambda a: list(mapas).index(a.mapa))
    feito.avisos = cliente.avisos()
    _anotar(pasta, feito)
    return feito


# --------------------------------------------------------------------------
# Os alertas e o veredito do vídeo com o que a IA achou
# --------------------------------------------------------------------------

def _da_ia(alerta) -> bool:
    return alerta.regra in (REGRA, REGRA_RESUMO)


def aviso(texto: str) -> C.Alerta:
    """O alerta "só para saber" do vídeo inteiro, com o que a IA conferiu e o que não."""
    return C.Alerta(REGRA_RESUMO, C.SABER, celula=NOME, motivo=texto)


def juntar(alertas, veredito, novos: list, resumo: str, avisar: bool = True) -> tuple[list, object]:
    """Os alertas e o veredito de antes com os da IA no lugar (os dela, de uma vez anterior, saem). Os outros não mudam. ``avisar``:
    o resumo também sai junto do veredito (sem a chave, ele fica só na aba Alertas)."""
    from .veredito import Olhar

    antes = [a for a in alertas or () if not _da_ia(a)]
    ordem = {m: i for i, m in enumerate(dict.fromkeys(a.mapa for a in antes if a.mapa))}
    ordem |= {m: len(ordem) + i for i, m in enumerate(dict.fromkeys(a.mapa for a in novos if a.mapa not in ordem))}
    # (como a conferência: vídeo inteiro, mapas na ordem do vídeo, rounds, e no round o "?" antes; o da IA no fim do nível dele)
    todos = sorted([*antes, aviso(resumo), *novos], key=lambda a: (ordem.get(a.mapa, -1), a.round, C.NIVEIS.index(a.nivel)))
    if veredito is None:
        return todos, None
    lugares = {}
    for o in veredito.olhar:
        chaves = tuple(c for c in o.chaves if not c.startswith(REGRA + "|"))
        o_que = tuple(x for x in o.o_que if x != CELULA)
        if o_que:
            lugares[o.mapa, o.round] = replace(o, o_que=o_que, chaves=chaves,
                                               porque=tuple(p for p in o.porque if NOME not in p))
    for a in novos:
        if a.nivel != C.CONFERIR:
            continue
        o = lugares.get((a.mapa, a.round))
        if o is None:
            from .report import sheet_map_name

            lugares[a.mapa, a.round] = Olhar(a.mapa, sheet_map_name(a.mapa_nome) or a.mapa_nome, a.round, (CELULA,), (a.motivo,),
                                             a.t, a.link, (C.chave(a),))
        else:                             # (sem chave nenhuma, o round tem célula "?": "Já vi" não o tira da lista)
            lugares[a.mapa, a.round] = replace(o, o_que=(*o.o_que, CELULA), porque=(*o.porque, a.motivo),
                                               chaves=(*o.chaves, C.chave(a)) if o.chaves else ())
    # (a ordem dos mapas é a do vídeo: a da lista de antes, e o mapa novo pelo número)
    seguidos = list(dict.fromkeys(o.mapa for o in veredito.olhar))
    if seguidos == sorted(seguidos):
        seguidos = sorted({m for m, _ in lugares})
    seguidos += [m for m, _ in lugares if m not in seguidos]
    olhar = tuple(lugares[k] for k in sorted(lugares, key=lambda k: (seguidos.index(k[0]), k[1])))
    avisos = tuple(a for a in veredito.avisos if not a.startswith(NOME))
    return todos, replace(veredito, olhar=olhar, avisos=(*avisos, resumo) if avisar else avisos)


def duvidas(alertas) -> frozenset:
    """Os (mapa, round) que a conferência manda com "?" nas kills."""
    return frozenset(onde for onde, campos in C.marcas(alertas).items() if C.KILLS in campos)


def _relato(pasta, feito: Conferido) -> None:
    linhas = [feito.resumo(), ""]
    linhas += [f"{nome}: lido pelo modelo {modelo}{'' if modelo in ia_google.MODELOS else ' (o programa nunca foi medido com ele)'}, {n} rounds" for nome, n, modelo in feito.leram.values()]
    linhas += [f"\n{a.mapa_nome} round {a.round}{f'  ({a.link})' if a.link else ''}\n  {a.motivo}" for a in feito.alertas]
    try:
        (Path(pasta) / RELATO).write_text("\n".join(linhas).rstrip() + "\n", encoding="utf-8")
    except OSError:
        pass


def cliente_deste_pc():
    """O cliente com a chave guardada; None sem ela."""
    guardada = ia_google.chave()
    return ia_google.Cliente(guardada) if guardada else None


SEM_CHAVE = f'{NOME}: não conferiu esta live, porque não há chave neste PC (a caixinha fica embaixo, na aba "Alertas").'
ANDANDO = f"{NOME}: ainda não terminou de conferir esta live (o programa foi fechado antes?)."


def da_live(pasta, maps, source, alertas, veredito, cliente, *, log=print) -> tuple[list, object]:
    """O fim da análise (``job.analyze_video``), com os arquivos já gravados -> (alertas, veredito) com os da IA."""
    try:
        feito = ler(pasta, da_analise(maps, source), cliente, duvidas=duvidas(alertas), log=log)
        resumo = feito.resumo()
        juntos = juntar(alertas, veredito, feito.alertas, resumo)
        _relato(pasta, feito)
        folha_final.guardar_ia(pasta, cliente.pedidos, feito.linhas, nova=True)
    except Exception as erro:  # noqa: BLE001 - a análise já está pronta: fica como estava
        resumo = f"{NOME}: não conferiu esta live: erro do programa ({type(erro).__name__})."
        juntos = juntar(alertas, veredito, [], resumo)
    log(resumo)
    return juntos


def _quando(pasta) -> int:
    from .report import current_sheet

    try:
        return current_sheet(Path(pasta)).stat().st_mtime_ns
    except (OSError, AttributeError):       # (None: a da última análise não foi gravada)
        return 0


def de_uma_pasta(pasta, cliente, *, log=print, parar=lambda: False) -> Conferido:
    """O mesmo num vídeo já pronto: muda o ``alertas.json`` da pasta e sai o relato, sem tocar na planilha. A de antes da 0.17.62 não
    tem alertas: só sai o relato."""
    from types import SimpleNamespace

    from .veredito import da_pasta as veredito_da_pasta

    alertas, era = C.ler(pasta), _quando(pasta)
    cliente.pedidos, cliente.gasto = [], 0.0                   # (o limite de tempo é de cada live)
    try:
        feito = ler(pasta, da_pasta(pasta), cliente, duvidas=duvidas(alertas), log=log, parar=parar)
    except Exception as erro:  # noqa: BLE001 - planilha aberta no Excel, arquivo de outra versão
        feito = Conferido(faltou={0: ("esta live", f"não consegui abrir a planilha dela ({type(erro).__name__})")})
    if _quando(pasta) != era:             # (os alertas de agora são os da análise nova)
        log(f"{NOME}: esta live foi analisada de novo durante a conferência: não gravei nada nela.")
        return Conferido(faltou={0: ("esta live", "ela foi analisada de novo durante a conferência")})
    # (a pasta não guarda a segunda leitura do programa, que fez este "conferir" na análise: ele não cai para "só para saber")
    firmes = {C.chave(a): a for a in alertas or () if a.regra == REGRA and a.nivel == C.CONFERIR}
    feito.alertas = [firmes.get(C.chave(a), a) if a.nivel == C.SABER else a for a in feito.alertas]
    if feito.leram and alertas is not None:
        video = C.video_gravado(pasta)
        novos, veredito = juntar(alertas, veredito_da_pasta(pasta), feito.alertas, feito.resumo())
        try:
            C.gravar(pasta, novos, SimpleNamespace(video_id=video.get("id"), title=video.get("titulo")), veredito)
        except OSError:
            log(f"{NOME}: não consegui gravar os alertas nesta pasta.")
    if feito.leram:
        _relato(pasta, feito)
    folha_final.guardar_ia(pasta, cliente.pedidos, feito.linhas, nova=False)
    folha_final.atualizar(pasta)
    log(feito.resumo())
    return feito
