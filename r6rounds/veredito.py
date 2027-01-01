"""O veredito da live (0.17.66): "Conferida: pode enviar para a oficial" ou "Olhe N rounds antes de enviar".

Pedido do analista (30/12): rodar, olhar só o que o programa apontar e enviar, sem mandar arquivo para ninguém. O veredito junta
numa lista curta, um item por round, o que já existe: os alertas à vista ("?" e conferir) e as células que saíram "?" ou em branco.

- É só uma conta em cima do que a análise e a conferência deixaram: não muda valor nenhum.
- O que o programa não teve como conferir (live de uma tela só, kill feed sem a releitura, round fora do vídeo, conta que deu erro)
  sai por escrito, e com isso ele nunca diz "pode enviar". Na dúvida, o veredito é "olhe".
- A janela, a aba "Alertas" da planilha do vídeo, o ``resultado.txt`` e o aviso do botão de enviar usam todos esta conta. Ela fica
  gravada no ``alertas.json`` da pasta, para o envio de uma pasta e o "Abrir uma pasta..." dizerem o mesmo.
- "Já vi" (as chaves de ``conferencia.chave``) tira o round da lista quando todos os alertas dele foram vistos.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

from . import conferencia as C

A_VISTA = (C.DUVIDA, C.CONFERIR)          # os níveis que pedem para olhar
PODE = "Conferida: pode enviar para a oficial."
VAZIO = "em branco"
SEM_VEREDITO = "sem veredito (rodada antes da 0.17.66)"


@dataclass(frozen=True)
class Olhar:
    """Um round para olhar (ou um mapa inteiro, com ``round`` 0)."""

    mapa: int
    mapa_nome: str
    round: int
    o_que: tuple = ()                    # ('Bomb ("?")', "Kills do Kason"): cada coisa uma vez, a mais séria primeiro
    porque: tuple = ()                   # o motivo de cada alerta, por extenso
    t: float | None = None               # a hora do vídeo (s) do alerta mais sério
    link: str = ""
    chaves: tuple = ()                   # as do "Já vi" (``conferencia.chave``); vazia = só células, sem alerta

    @property
    def onde(self) -> str:
        return f"{self.mapa_nome} round {self.round}" if self.round else f"{self.mapa_nome} (mapa inteiro)"

    @property
    def texto(self) -> str:
        """"Border round 4: Kills do Kason, 1º duelo"."""
        return f"{self.onde}: {', '.join(self.o_que)}"

    @property
    def quando(self) -> str:
        """O link, ou a hora no vídeo de arquivo; "" sem nenhum dos dois."""
        from .video import format_time

        return self.link or (f"em {format_time(self.t)}" if self.t is not None else "")


@dataclass(frozen=True)
class Veredito:
    olhar: tuple = ()                    # os ``Olhar``, na ordem do vídeo
    falta: tuple = ()                    # o que NÃO foi conferido, uma frase por coisa: com alguma, nunca "pode enviar"
    avisos: tuple = ()                   # o que vai "?" para a oficial e não pede para olhar (o nome do adversário)

    def falta_olhar(self, vistos=()) -> tuple:
        """Os da lista que ele ainda não marcou como vistos."""
        vistos = set(vistos)
        return tuple(o for o in self.olhar if not o.chaves or not set(o.chaves) <= vistos)

    def pode(self, vistos=()) -> bool:
        return not self.falta and not self.falta_olhar(vistos)

    def do_mapa(self, mapa: int) -> Veredito:
        """Só os rounds deste mapa (o botão que envia um mapa só); o que não foi conferido continua valendo."""
        return replace(self, olhar=tuple(o for o in self.olhar if o.mapa == mapa))

    def titulo(self, vistos=()) -> str:
        """A linha que ele lê primeiro."""
        olhar = self.falta_olhar(vistos)
        if olhar:
            return f"Olhe {quantos(olhar)} antes de enviar."
        visto = f"Você já viu {quantos(self.olhar)}" if self.olhar else ""
        if self.falta:
            return f"{visto + ', mas o' if visto else 'O'} programa não conferiu esta live inteira: olhe antes de enviar."
        return f"{visto}: pode enviar para a oficial." if visto else PODE

    def nao_conferido(self) -> str:
        """"Não conferido: ..."; "" se tudo foi."""
        return f"Não conferido: {'; '.join(self.falta)}." if self.falta else ""

    def linhas(self, vistos=()) -> list[str]:
        """O veredito por extenso, uma linha por coisa (o ``resultado.txt``)."""
        return [f"Veredito: {self.titulo(vistos)}", *(f"  {o.texto}" + (f"  ({o.quando})" if o.quando else "")
                                                     for o in self.falta_olhar(vistos)),
                *([f"  {self.nao_conferido()}"] if self.falta else []), *(f"  {a}" for a in self.avisos)]


def quantos(olhar) -> str:
    """"3 rounds", "1 mapa" ou "3 rounds e 1 mapa"."""
    rounds = sum(o.round > 0 for o in olhar)
    mapas = len(olhar) - rounds
    return " e ".join(f"{n} {nome}{'s' if n != 1 else ''}" for n, nome in ((rounds, "round"), (mapas, "mapa")) if n)


# --------------------------------------------------------------------------
# A conta
# --------------------------------------------------------------------------

@dataclass
class _Lugar:
    """O que já se sabe de um round (ou de um mapa inteiro) enquanto a lista é montada."""

    alertas: list = field(default_factory=list)            # [(posição do nível, rótulo, motivo, t, link, chave)]
    celulas: list = field(default_factory=list)            # os rótulos das células "?" ou em branco sem alerta


def dar(maps, source=None, alertas=None, falhas=(), *, estrito: bool = False) -> Veredito:
    """O veredito dos mapas de um vídeo com os alertas da conferência dele. ``alertas`` None: ela não foi feita. ``falhas``: as
    regras cuja conta deu erro (``conferencia.conferir``). Um erro aqui não derruba a análise: vira "não foi conferido"
    (``estrito``, os testes: o erro aparece)."""
    try:
        return _dar(maps, source, alertas, falhas)
    except Exception as erro:            # noqa: BLE001
        if estrito:
            raise
        return Veredito(falta=(f"a conta do veredito deu erro ({type(erro).__name__})",))


def do_resultado(result) -> Veredito | None:
    """O veredito de uma análise da janela (``job.JobResult``): o que veio com ela; sem ele, a conta dos alertas dela. None sem a
    conferência, ou sem nenhum mapa."""
    pronto = getattr(result, "veredito", None)
    if pronto is not None or getattr(result, "alerts", None) is None or not getattr(result, "maps", None):
        return pronto
    return dar(result.maps, result.source, result.alerts)


def _dar(maps, source, alertas, falhas) -> Veredito:
    from .report import sheet_map_name

    v = C.Video(maps, source)
    falta: list[str] = []
    if not any(m.rounds for m in v.maps):
        return Veredito(falta=("nenhum round foi achado no vídeo",))
    if alertas is None:
        falta.append("a conferência não rodou")
    if falhas:
        falta.append(f"uma conta da conferência deu erro ({', '.join(sorted(falhas))})")
    lugares: dict[tuple[int, int], _Lugar] = {}
    a_vista = [a for a in alertas or () if a.nivel in A_VISTA]
    rounds = {(r.match.number, r.n): r for r in v.rounds()}
    for a in a_vista:
        if not a.mapa:                   # (o vídeo inteiro: a releitura que não foi feita, o vídeo abaixo de 1080p...)
            falta.append(_solta(a.motivo))
            continue
        filhos = {n: (t, link) for n, t, link in reversed(a.filhos)}
        lidos = {n for (mapa, n), r in rounds.items() if mapa == a.mapa and _com_feed(r)}
        if a.regra == "releitura_nao_feita" and lidos and lidos <= filhos.keys():
            falta.append(f"{sheet_map_name(a.mapa_nome)}: {_solta(a.motivo)}")
            continue
        for n, (t, link) in (sorted(filhos.items()) if filhos and not a.round else [(a.round, (a.t, a.link))]):
            lugares.setdefault((a.mapa, n), _Lugar()).alertas.append(
                (C.NIVEIS.index(a.nivel), _rotulo(a), a.motivo, t, link, C.chave(a)))
    _celulas(v, lugares, falta)
    falta += _sem_conferir(v, a_vista)
    ordem = {m.number: i for i, m in enumerate(v.maps)}
    nomes = {m.number: sheet_map_name(m.name) or v.nome(m) for m in v.maps}       # ("Labs", como na planilha)
    olhar = [_olhar(v, mapa, nomes.get(mapa, f"Mapa {mapa}"), n, lugares[mapa, n], rounds.get((mapa, n)))
             for mapa, n in sorted(lugares, key=lambda k: (ordem.get(k[0], len(ordem)), k[1]))]
    return Veredito(tuple(olhar), tuple(dict.fromkeys(falta)), _avisos(v))


def _olhar(v, mapa: int, nome: str, n: int, lugar: _Lugar, r) -> Olhar:
    alertas = sorted(lugar.alertas, key=lambda x: x[0])          # (estável: no mesmo nível, a ordem da conferência)
    ponto = next(((t, link) for *_, t, link, _ in alertas if link), next(((t, link) for *_, t, link, _ in alertas if t is not None),
                                                                        None))
    if ponto is None:
        ponto = v.inicio(r) if r is not None else next((v.mapa(m) for m in v.maps if m.number == mapa), C.Ponto())
    return Olhar(mapa, nome, n, tuple(dict.fromkeys([x[1] for x in alertas] + lugar.celulas)),
                 tuple(dict.fromkeys(x[2] for x in alertas)), ponto[0], ponto[1],
                 () if lugar.celulas else tuple(dict.fromkeys(x[5] for x in alertas)))


def _rotulo(a) -> str:
    """O que olhar, em poucas palavras: "Kills do Kason", 'Bomb ("?")'."""
    return a.celula + (f" do {a.jogador}" if a.jogador else "") + (' ("?")' if a.nivel == C.DUVIDA else "")


def _solta(frase: str) -> str:
    """A frase de um alerta no meio da lista do que não foi conferido: sem a maiúscula nem o ponto do fim."""
    frase = frase.strip().rstrip(".")
    return frase[:1].lower() + frase[1:]


def _com_feed(r) -> bool:
    """O round está no vídeo e as kills dele foram lidas?"""
    return r.no_video and r.rk is not None and not r.rk.not_read


def _celulas(v, lugares: dict, falta: list) -> None:
    """As células que vão "?" ou em branco para a oficial e que nenhum alerta à vista já explica, pelo mesmo caminho da planilha
    (``report.sheet_rows``). A coluna que ficou em branco no vídeo inteiro não foi lida: é uma coisa só, em ``falta``."""
    from .report import KILL_NAMES, sheet_rows

    dentro = [r for r in v.rounds() if r.no_video]
    linhas = {}
    for m in v.maps:                     # (um mapa de cada vez: a ordem das linhas é a dos rounds)
        for r, linha in zip(v.rounds(m), sheet_rows([m], v.source, alerts=[])):
            linhas[m.number, r.n] = linha
    # (rótulo, o valor, o que dizer se a coluna inteira ficou em branco). O W/L e o objetivo só ficam em branco com o round fora do
    # vídeo ou sem o kill feed, que já são ditos
    colunas = (("W/L", lambda x: x.result, "o W/L"),
               ("Lado", lambda x: x.side, "o lado (ataque ou defesa) não foi lido"),
               ("Bomb", lambda x: x.bomb, "as bombs não foram lidas"),
               ("Kills", lambda x: C.NAO_LIDO if C.NAO_LIDO in x.kills else "lidas" if x.kills else "",
                "o kill feed não foi lido (kills, mortes e 1º duelo)"),
               ("Objetivo", lambda x: C.NAO_LIDO if C.NAO_LIDO in x.obj else "lido", ""))

    def ja_tem(r, rotulo: str) -> bool:
        return any(x[1].startswith(rotulo) for n in (r.n, 0) for x in getattr(lugares.get((r.match.number, n)), "alertas", ()))

    def anota(rotulo: str, valores: list, nada: str = "") -> None:
        if nada and all(not valor for _, valor in valores):
            falta.append(nada)
            return
        for r, valor in valores:
            if (not valor or valor == C.NAO_LIDO) and not ja_tem(r, rotulo):
                lugares.setdefault((r.match.number, r.n), _Lugar()).celulas.append(
                    f'{rotulo} ("?")' if valor else f"{rotulo} ({VAZIO})")

    if not dentro:
        return
    for rotulo, ler, nada in colunas:
        # (do round 13 em diante não há lado: a prorrogação fica sem ele também na planilha do analista)
        anota(rotulo, [(r, ler(linhas[r.match.number, r.n])) for r in dentro if rotulo != "Lado" or r.n <= 2 * C.METADE], nada)
    picks = {(r.match.number, r.n): linhas[r.match.number, r.n].picks for r in dentro}
    if not any(any(dele) for dele in picks.values()):
        falta.append("os personagens não foram lidos")
    else:
        com = [r for r in dentro if any(picks[r.match.number, r.n])]
        anota("Personagens", [(r, "") for r in dentro if r not in com])
        for i, quem in enumerate(KILL_NAMES):
            anota(f"Personagem do {quem}", [(r, picks[r.match.number, r.n][i]) for r in com])
    for m in v.maps:
        if m.rounds and not m.name:
            lugares.setdefault((m.number, 0), _Lugar()).celulas.append("Nome do mapa (não lido)")


def _sem_conferir(v, a_vista) -> list[str]:
    """O que não teve como ser conferido, fora o que um alerta já diz: a live sem a releitura do kill feed (a de uma tela só, e a
    leitura de antes da 0.17.63), o relógio e os bans que não foram lidos e os rounds que não estão no vídeo."""
    out = []
    lidos = [r for r in v.rounds() if _com_feed(r)]
    sem = [r for r in lidos if r.rk.reread is None]
    avisada = any(a.regra == "releitura_nao_feita" for a in a_vista)
    if sem and not avisada:
        porque = ("live de uma tela só" if not any(e.tiles >= 2 for r in lidos for e in (*r.rk.events, *r.rk.order_only))
                  else "kill feed que não foi relido linha por linha")
        if len(sem) < len(lidos):
            porque += " em " + ", ".join(f"{v.nome(m)} {_rounds(r.n for r in sem if r.match is m)}" for m in v.maps
                                         if any(r.match is m for r in sem))
        out.append(f"{porque}: kills, mortes e 1º duelo foram lidos uma vez só, sem a segunda leitura")
    if any(r.lances for r in lidos) and not C.tem_relogio(v):        # (aí a conferência não avisa lance por lance)
        out.append('o relógio das kills não foi lido (a hora vai "?" na aba Kill Timings)')
    mapas = [m for m in v.maps if m.rounds]
    sem_bans = [m for m in mapas if m.bans is None]                   # (os procurados e não achados têm o alerta deles)
    if sem_bans:
        out.append("os bans não foram lidos" + (f" em {', '.join(v.nome(m) for m in sem_bans)}" if len(sem_bans) < len(mapas) else ""))
    for m in v.maps:
        fora = [r.n for r in v.rounds(m) if not r.no_video]
        if fora:
            out.append(f"{v.nome(m)} {_rounds(fora)} não {'está' if len(fora) == 1 else 'estão'} no vídeo")
    return out


def _rounds(ns) -> str:
    """"round 3" ou "rounds 1 a 3 e 7"."""
    ns = sorted(ns)
    return f"round{'s' if len(ns) != 1 else ''} {C._faixas(ns)}"


def _avisos(v) -> tuple:
    """O nome do adversário que ficou "?" nos lances: vai "?" para a Kill Timings e não muda kill, morte nem W/L."""
    from .momentos import DEATH, KILL

    n = sum(m.kind in (KILL, DEATH) and (m.opponent or C.NAO_LIDO) == C.NAO_LIDO
            for r in v.rounds() if _com_feed(r) for m in r.lances)
    if not n:
        return ()
    return (f'{n} nome{"s" if n != 1 else ""} de adversário {"vai" if n == 1 else "vão"} com "?" na aba Kill Timings '
            "(não muda kill, morte nem W/L).",)


# --------------------------------------------------------------------------
# A pergunta do botão "Enviar para a oficial"
# --------------------------------------------------------------------------

NA_PERGUNTA = 12                          # a pergunta mostra até tantas linhas; o resto está na aba Alertas


def pergunta(veredito: Veredito, vistos=()) -> str:
    """O aviso do botão de enviar um vídeo; "" se pode enviar."""
    if veredito.pode(vistos):
        return ""
    olhar = veredito.falta_olhar(vistos)
    return "\n".join([veredito.titulo(vistos), *_curta([f"- {o.texto}" for o in olhar]),
                      *([veredito.nao_conferido()] if veredito.falta else []), "", "Enviar mesmo assim?"])


def pergunta_da_pasta(pastas) -> str:
    """O mesmo, das pastas dos vídeos de um envio: uma linha por vídeo que ainda não pode ir; "" sem nenhum. ``pastas``: pares (pasta
    do vídeo, as chaves já vistas). A pasta de antes da 0.17.66 não tem veredito: vai como sempre foi."""
    achados = [(Path(pasta).name, v, vistos) for pasta, vistos in pastas if (v := da_pasta(pasta)) is not None and not v.pode(vistos)]
    if not achados:
        return ""
    um = len(achados) == 1
    return "\n".join([f"{len(achados)} vídeo{'' if um else 's'} ainda não {'está pronto' if um else 'estão prontos'} para enviar:",
                      *_curta([f"- {nome}: {v.titulo(vistos)}" for nome, v, vistos in achados])])


def _curta(linhas: list[str], maximo: int = NA_PERGUNTA) -> list[str]:
    resto = len(linhas) - maximo
    return linhas if resto <= 0 else [*linhas[:maximo], f"- e mais {resto} (veja a aba Alertas)"]


# --------------------------------------------------------------------------
# No alertas.json
# --------------------------------------------------------------------------

def para_json(veredito: Veredito) -> dict:
    return {"olhar": [asdict(o) for o in veredito.olhar], "falta": list(veredito.falta), "avisos": list(veredito.avisos)}


def de_json(data) -> Veredito | None:
    """O veredito gravado; None se não há (a pasta de antes da 0.17.66) ou se não dá para ler: nunca vira um "pode enviar"."""
    try:
        olhar = tuple(Olhar(int(o["mapa"]), str(o["mapa_nome"]), int(o["round"]), tuple(map(str, o["o_que"])),
                            tuple(map(str, o["porque"])), None if o["t"] is None else float(o["t"]), str(o["link"]),
                            tuple(map(str, o["chaves"]))) for o in data["olhar"])
        if not all(isinstance(data[k], list) for k in ("olhar", "falta", "avisos")):
            return None
        return Veredito(olhar, tuple(map(str, data["falta"])), tuple(map(str, data["avisos"])))
    except (KeyError, TypeError, ValueError):
        return None


def da_pasta(pasta) -> Veredito | None:
    """O veredito gravado na pasta de um vídeo; None sem ele. O que a última análise não conseguiu gravar nunca vira "pode enviar"."""
    data = C._lido(pasta)
    if (Path(pasta) / C.SEM_GRAVAR).is_file():
        return Veredito((), (f"os alertas da última análise, porque o {C.ARQUIVO} não foi gravado (veja o resultado.txt)",), ())
    return de_json(data.get("veredito")) if data else None
