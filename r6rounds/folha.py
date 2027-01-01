"""A folha final da rodada: uma página só, com todas as lives do conjunto, para ele fechar a rodada sem abrir mais nada.

Tem o que bateu e o veredito de cada live, as explicações do que costuma gerar dúvida (pausa longa, round cortado, "só 4 kills
nossas") e uma lista única de perguntas, cada "?" uma vez só e com o link no segundo, separada em "Só você sabe" e "Olhe a imagem".

- É só leitura do que a análise, a conferência e o veredito já deram: não muda célula nenhuma, nem decide nada.
- Cada vídeo guarda na pasta dele o que só a análise sabe (``DADOS``); os alertas e o veredito vêm sempre do ``alertas.json``. Assim
  a página (``ARQUIVO``, na pasta do conjunto) é refeita a cada vídeo que acaba, e também quando a IA responde depois.
- O nome de adversário que o Gemini leu aparece aqui como sugestão, para ele confirmar. Não vai para planilha nenhuma.
"""

from __future__ import annotations

import html
import json
import os
import re
import threading
from collections import Counter
from itertools import count
from pathlib import Path

from . import avisos
from . import conferencia as C

ARQUIVO = "folha_final.html"            # na pasta do conjunto
DADOS = "folha.json"                    # na pasta do vídeo: o que só a análise sabe
IA = "folha_ia.json"                    # ... e os pedidos à IA, com as linhas que ela leu (segundo do vídeo, quem matou, quem morreu)
FORMATO = 1
PAUSA_S = 60.0                          # o que passa disso do round mais longo (``inicio_round``) foi pausa, espera ou partida refeita
PERTO_S = 2.0                           # a linha (da IA ou da releitura) é a do lance até esta distância: 238 de 238 certos na live medida
SO_VOCE, IMAGEM = "Só você sabe", "Olhe a imagem"
FORA = "Fora do vídeo"
WL, KILLS, MORTE, OBJETIVO, BOMB, LADO, BANS, RELOGIO, PERSONAGEM, DUELO = (
    "W/L", "Kills", "Morte", "Objetivo", "Bomb", "Lado", "Bans", "Relógio", "Personagem", "1º duelo")
_GRUPO = {MORTE: KILLS, "Kills (IA)": KILLS}        # o que é a mesma pergunta
_TRAVA = threading.Lock()


# --------------------------------------------------------------------------
# O que o vídeo guarda
# --------------------------------------------------------------------------

def gravar_video(result) -> bool:
    """Guarda na pasta do vídeo o que a folha precisa da análise (``DADOS``). Um erro aqui não atrapalha a análise: fica o aviso, e o de
    uma análise anterior não vale mais."""
    destino = Path(result.out_dir) / DADOS
    try:
        _gravar(destino, dados(result.maps, result.source, _gabarito(result)))
        return True
    except Exception as erro:  # noqa: BLE001
        avisos.warn(result.out_dir, f"ela não entra na {ARQUIVO}", erro)
        try:
            destino.unlink(missing_ok=True)
        except OSError:
            avisos.say(result.out_dir, f"o que a {ARQUIVO} mostra dela é da análise anterior")
        return False


def esquecer(pasta) -> None:
    """A live vai ser analisada de novo nesta pasta: o que a folha sabia dela não vale mais."""
    for nome in (DADOS, IA):
        try:
            (Path(pasta) / nome).unlink(missing_ok=True)
        except OSError as erro:
            avisos.warn(pasta, f"não consegui apagar o {nome} da análise anterior", erro)


def mais_recente(raiz) -> Path | None:
    """O conjunto da folha gravada por último (o programa foi aberto de novo, e ele ainda não escolheu nenhum)."""
    folhas = sorted((f.stat().st_mtime, f.parent) for f in Path(raiz).glob(f"*/{ARQUIVO}"))
    return folhas[-1][1] if folhas else None


def _gravar(caminho: Path, data: dict | str) -> None:
    parte = caminho.with_name(caminho.name + ".tmp")
    parte.write_text(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    os.replace(parte, caminho)


def _ler(caminho: Path) -> dict | None:
    """None sem o arquivo, ou se ele não abre."""
    try:
        data = json.loads(caminho.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _vistos(pasta) -> set:
    """As chaves do "Já vi" da aba Alertas (``gui_alertas.read_seen``, sem carregar a janela)."""
    vistos = (_ler(Path(pasta) / C.VISTOS) or {}).get("vistos")
    return {x for x in vistos if isinstance(x, str)} if isinstance(vistos, list) else set()


def _gabarito(result) -> list[str]:
    """O que o gabarito dele não confirmou, uma linha por coisa; "" só se tudo bateu; [] sem gabarito."""
    checks = getattr(result, "checks", None)
    if not checks:
        return []
    from .answers import checks_text

    return [linha for linha in checks_text(checks).splitlines() if ": ACERTOU" not in linha or "gabarito parcial" in linha] or [""]


def dados(maps, source=None, gabarito=()) -> dict:
    """O que a folha mostra de um vídeo, fora os alertas e o veredito."""
    from .report import date_text, final_score, sheet_map_name

    v = C.Video(maps, source)
    return {"formato": FORMATO, "titulo": getattr(source, "title", None) or "", "dia": str(getattr(source, "date", None) or ""),
            "data": date_text(getattr(source, "date", None) or None) or "",
            "link": C.link(source, 0.0), "gabarito": list(gabarito),
            "mapas": [{"numero": m.number, "nome": sheet_map_name(m.name) or v.nome(m), "placar": final_score([ev.result for ev in m.rounds]),
                       "rounds": len(m.rounds), "no_placar": sum(bool(ev.score_checked) for ev in m.rounds)} for m in v.maps if m.rounds],
            **interrogacoes(v), "explica": explicacoes(v)}


# --------------------------------------------------------------------------
# Os "?" do vídeo
# --------------------------------------------------------------------------

def interrogacoes(v) -> dict:
    """Tudo o que sai "?" (ou em branco, com o resto da coluna lido) nas planilhas deste vídeo, cada um uma vez só: {"celulas": [um por
    round e assunto], "nomes": [um por lance sem o nome do adversário]}. É do que as planilhas mostram (``report.sheet_rows`` e a aba
    do relógio), e não dos alertas: o "?" sem alerta também entra."""
    from .momentos import DEATH, DOUBT, KILL, PLANT, UNREAD
    from .report import BAN_TITLES, KILL_NAMES, sheet_rows

    linhas = [(r, x) for m in v.maps for r, x in zip(v.rounds(m), sheet_rows([m], v.source))]
    dentro = [(r, x) for r, x in linhas if r.no_video]
    tem = {"lado": any(x.side for _, x in dentro), "bomb": any(x.bomb for _, x in dentro), "kills": any(x.kills for _, x in dentro),
           "picks": any(any(x.picks) for _, x in dentro)}
    celulas: dict[tuple, dict] = {}
    nomes: list[dict] = []

    def anota(mapa: int, n: int, grupo: str, ponto, *detalhe: str) -> None:
        achada = celulas.setdefault((mapa, n, grupo), {"mapa": mapa, "round": n, "grupo": grupo, "detalhe": [], "t": ponto.t, "link": ponto.link})
        achada["detalhe"] += [d for d in detalhe if d not in achada["detalhe"]]

    for m in v.maps:
        if m.rounds and not m.name:
            anota(m.number, 0, "Nome do mapa", v.mapa(m))
        fora = [r.n for r in v.rounds(m) if not r.no_video]
        if fora:
            anota(m.number, 0, FORA, v.mapa(m), *map(str, fora))
        titulos = [t for t, ban in zip(BAN_TITLES, m.bans.sheet_values() if m.bans is not None else ()) if ban == DOUBT]
        if titulos:
            anota(m.number, 0, BANS, v.mapa(m), *titulos)
    for r, x in linhas:
        onde, comeco = (r.match.number, r.n), v.inicio(r)
        if x.result == DOUBT or C.RESULT in x.doubts:
            anota(*onde, WL, v.fim(r) if r.no_video else v.mapa(r.match), *(() if r.no_video else (FORA,)))
        if not r.no_video:
            continue
        if not x.side and tem["lado"] and r.n <= 2 * C.METADE:
            anota(*onde, LADO, comeco)
        if x.bomb == DOUBT or C.BOMB in x.doubts or not x.bomb and tem["bomb"]:
            anota(*onde, BOMB, comeco)
        if DOUBT in x.kills or C.KILLS in x.doubts or not x.kills and tem["kills"]:
            anota(*onde, KILLS, comeco)
        if DOUBT in x.obj or C.OBJ in x.doubts:
            anota(*onde, OBJETIVO, comeco)
        quem = [nome for i, nome in enumerate(KILL_NAMES) if tem["picks"] and (not x.picks or x.picks[i] in ("", DOUBT))
                or C.pick(nome) in x.doubts]
        if quem:
            anota(*onde, PERSONAGEM, comeco, *quem)
        if not x.kills:                                       # (sem o kill feed, a aba do relógio não tem linha deste round)
            continue
        for lance in r.lances:
            if lance.kind == UNREAD:                          # (é o "?" das kills, já anotado)
                continue
            ponto = v.lance(lance.t) if lance.t is not None else comeco
            if lance.kind == PLANT and lance.who == DOUBT:
                anota(*onde, OBJETIVO, ponto)
            if DOUBT in lance.clock:
                anota(*onde, RELOGIO, ponto, f"{lance.who} {lance.kind}" if lance.who != DOUBT else lance.kind)
            if lance.kind in (KILL, DEATH) and (lance.opponent or DOUBT) == DOUBT:
                nomes.append({"mapa": onde[0], "round": onde[1], "quem": lance.who, "matou": lance.kind == KILL, "relogio": lance.clock,
                              "t": lance.t, "link": ponto.link, "releu": _releu(r, lance), "juntas": any(
                                  o is not lance and (o.who, o.kind) == (lance.who, lance.kind)
                                  and (None in (o.t, lance.t) or abs(o.t - lance.t) <= 2 * PERTO_S) for o in r.lances)})
    return {"celulas": list(celulas.values()), "nomes": nomes}


# --------------------------------------------------------------------------
# As explicações
# --------------------------------------------------------------------------

def explicacoes(v) -> list[dict]:
    """O que costuma gerar dúvida e não é "?": [{"mapa", "round", "texto", "link"}], na ordem do vídeo."""
    from .conferencia_contas import _saidas
    from .inicio_round import LONGEST_FIRST_S, LONGEST_ROUND_S
    from .killfeed import unkilled_notes
    from .video import format_time

    out = []
    for r in v.rounds():
        if not r.no_video:
            continue
        ev, rk, comeco = r.ev, r.rk, v.inicio(r)

        def diz(texto: str, ponto=comeco, onde=r) -> None:
            out.append({"mapa": onde.match.number, "round": onde.n, "texto": texto, "t": ponto.t, "link": ponto.link})

        normal = LONGEST_FIRST_S if r.n == 1 else LONGEST_ROUND_S
        if ev.placeholder:
            diz("O programa não achou no vídeo o aviso do fim deste round"
                + (f": o W/L ({ev.result}) veio do placar." if ev.result != C.NAO_LIDO else "."))
        elif comeco.t is not None and ev.t_start - comeco.t > normal + PAUSA_S:
            diz(f"Pausa longa: do começo ao fim do round passaram {format_time(ev.t_start - comeco.t)} (o normal é até {format_time(normal)}). "
                "Foi pausa, espera ou partida refeita. O link abre antes dela.")
        if rk is None:
            continue
        if rk.start_missing:
            diz("Round cortado: a gravação começou com ele já andando, e o que veio antes não está no vídeo.")
        if rk.redone is not None:
            diz("Round jogado de novo na partida refeita: valem as kills do segundo.")
        notas = [] if rk.not_read else unkilled_notes(ev)
        if notas:
            total = sum(rk.kills.values())
            porque = [_sem_kill_nossa(rk, t, tipo) for t, tipo in rk.theirs]
            diz(f"Só {total} kill{'s' if total != 1 else ''} noss{'as' if total != 1 else 'a'} porque " + C._e(porque) + "." if porque
                else C._frase(notas[0]), v.lance(rk.theirs[0][0]) if porque else comeco)
        for quem, t in _saidas(rk).items():
            diz(f"{quem} conta como morto porque saiu da partida.", v.lance(t))
    return out


def _sem_kill_nossa(rk, t: float, tipo: str) -> str:
    """Como morreu o adversário que não foi kill nossa: a linha relida do feed diz se foi TK deles ou se ele morreu sozinho."""
    from .killfeed import NAMES
    from .releitura import NONE, UNKNOWN, YOU
    from .video import format_time

    em = f"em {format_time(t)} do vídeo"
    if tipo == "saiu":
        return f"um adversário caiu da partida {em}"
    nossos = {*NAMES, YOU}
    perto = [x for x in rk.reread or () if x.dead and x.victim not in nossos and x.killer not in nossos and abs(x.t - t) <= PERTO_S]
    x = min(perto, key=lambda x: abs(x.t - t), default=None)
    # (explicação errada esconderia uma kill nossa não lida: só com o nome certo, e visto em duas telas)
    certa = x is not None and UNKNOWN not in (x.killer, x.victim) and not x.either and (
        x.seen >= 2 if x.killer in (NONE, x.victim) else x.sure and x.tiles >= 2)
    if not certa:
        return f"um adversário morreu sem kill nossa {em} (TK deles ou morte sozinho)"
    if x.killer in (NONE, x.victim):
        return f"{x.victim} morreu sozinho {em} (queda ou o próprio explosivo)"
    return f"{x.killer} matou o próprio companheiro {x.victim} {em} (TK deles)"


# --------------------------------------------------------------------------
# O que a IA deixou
# --------------------------------------------------------------------------

def guardar_ia(pasta, pedidos, linhas: dict, nova: bool) -> None:
    """Guarda o que aconteceu com cada pedido ([(modelo, o que o Google respondeu)]) e as linhas lidas ({mapa: {round: [(segundo do
    vídeo, quem matou, quem morreu)]}}). ``nova``: é de uma análise nova, e o de antes não vale mais."""
    antes = {} if nova else _ler(Path(pasta) / IA) or {}
    conta = Counter({tuple(k): int(n) for *k, n in antes.get("pedidos") or ()})
    conta.update(tuple(p) for p in pedidos)
    try:
        _gravar(Path(pasta) / IA, {"pedidos": [[*k, n] for k, n in conta.items()],
                                   "linhas": {**(antes.get("linhas") or {}), **{str(m): {str(n): x for n, x in rs.items()} for m, rs in linhas.items()}}})
    except OSError as erro:
        avisos.warn(pasta, f"a {ARQUIVO} vai sem os pedidos à IA e sem as sugestões de nome dela", erro)


def pedidos_texto(ia: dict | None) -> str:
    """"Pedidos à IA: gemini-x respondeu (2); gemini-y 503/ocupado (1)."; "" sem nenhum pedido."""
    por: dict[str, list[str]] = {}
    for modelo, o_que, n in (ia or {}).get("pedidos") or ():
        por.setdefault(modelo, []).append(f"{o_que} ({n})")
    return "Pedidos à IA: " + "; ".join(f"{m}: {', '.join(x)}" for m, x in por.items()) + "." if por else ""


def _releu(r, lance) -> list[str]:
    """Os adversários que a releitura do feed (``releitura``) viu nas linhas deste jogador junto do lance, na ordem do vídeo. A conta dela
    não fechou para preencher sozinha: é só para ele confirmar na imagem."""
    from .momentos import KILL
    from .oponente import known, whole
    from .report import KILL_NAMES

    if lance.t is None or r.rk is None:
        return []
    matou = lance.kind == KILL
    fora = {*KILL_NAMES, "YOU"} | ({o.opponent for o in r.lances if o.kind == KILL} if matou else set())        # (cada um morre uma vez)
    linhas = [x for x in r.rk.reread or () if (x.killer if matou else x.victim) == lance.who and abs(x.t - lance.t) <= PERTO_S]
    return [n for n in dict.fromkeys(whole(x.victim if matou else x.killer) for x in sorted(linhas, key=lambda x: x.t))
            if known(n) and n not in fora]


def sugestao(nome: dict, ia: dict | None) -> str:
    """O nome que a IA leu na linha deste lance; "" se ela não leu, ou se pode ser o de outra kill (``duvidosos``)."""
    achados = _lidos(nome, ia)
    return achados[0] if len(achados) == 1 and not nome["juntas"] and achados[0].strip(" ?") else ""


def duvidosos(nome: dict, ia: dict | None) -> list[str]:
    """Os nomes que a IA leu por perto sem dar para dizer qual é o deste lance: o mesmo jogador matou outro quase junto, e a IA pode ter
    lido só a linha do outro."""
    achados = _lidos(nome, ia)
    return [a for a in achados if a.strip(" ?")] if nome["juntas"] or len(achados) > 1 else []


def _lidos(nome: dict, ia: dict | None) -> list[str]:
    from .ia_feed import nosso

    if nome["t"] is None:
        return []
    achados = {}
    folga = 2 * PERTO_S if nome["juntas"] else PERTO_S
    for t, matou, morreu in ((ia or {}).get("linhas") or {}).get(str(nome["mapa"]), {}).get(str(nome["round"]), ()):
        dele, outro = (matou, morreu) if nome["matou"] else (morreu, matou)
        if dele == nome["quem"] and abs(t - nome["t"]) <= folga and not nosso(outro):
            achados[outro.strip()] = True
    return list(achados)


# --------------------------------------------------------------------------
# As perguntas
# --------------------------------------------------------------------------

def perguntas(video: dict, alertas, vistos=()) -> list[dict]:
    """A lista de um vídeo, uma por round e assunto: [{"secao", "mapa", "round", "grupo", "pergunta", "porque", "t", "link", "duvida"}],
    na ordem do vídeo. Os vários alertas da mesma coisa viram uma pergunta só. O "conferir" que ele já viu sai; o "?" fica."""
    juntas = {(c["mapa"], c["round"], c["grupo"]): {**c, "alertas": [], "duvida": True} for c in video["celulas"]}
    for a in alertas or ():
        if a.nivel not in (C.DUVIDA, C.CONFERIR) or not a.mapa:       # (o do vídeo inteiro é dito no veredito)
            continue
        grupo = KILLS if C.KILLS in a.campos else _GRUPO.get(a.celula, a.celula)
        for n, t, link in a.filhos if a.filhos and not a.round else [(a.round, a.t, a.link)]:
            onde = (a.mapa, n, grupo)
            if onde not in juntas and (a.mapa, 0, grupo) in juntas:
                onde = (a.mapa, 0, grupo)
            juntas.setdefault(onde, {"mapa": a.mapa, "round": n, "grupo": grupo, "detalhe": [], "t": t, "link": link, "alertas": [],
                                     "duvida": a.nivel == C.DUVIDA})["alertas"].append((a, t, link))
    ordem = {m["numero"]: i for i, m in enumerate(video["mapas"])}
    out = []
    for c in sorted(juntas.values(), key=lambda c: (ordem.get(c["mapa"], len(ordem)), c["round"])):
        do = sorted(c["alertas"], key=lambda x: C.NIVEIS.index(x[0].nivel))
        if not c["duvida"] and do and {C.chave(a) for a, *_ in do} <= set(vistos):
            continue
        t, link = next(((t, link) for _, t, link in do if link or t is not None), (c["t"], c["link"]))
        if t is None and not link:
            t, link = c["t"], c["link"]
        secao = _secao(c, do)
        # (a bomb que nenhuma tela mostrou: o título da lista já diz isso, e a mesma frase em todas só atrapalha)
        motivos = list(dict.fromkeys(a.motivo for a, *_ in do if (secao, a.regra) != (SO_VOCE, "bomb_nao_vista")))
        out.append({"secao": secao, "mapa": c["mapa"], "round": c["round"], "grupo": c["grupo"], "duvida": c["duvida"],
                    "pergunta": _pergunta(c, do, motivos), "porque": motivos, "t": t, "link": link})
    return out


def _secao(c: dict, do: list) -> str:
    """A bomb que nenhuma tela mostrou e o que não está no vídeo, só ele sabe; o resto, a imagem responde."""
    if FORA in (c["grupo"], *c["detalhe"]):
        return SO_VOCE
    if do and all(a.regra == "comeco_nao_visto" or a.regra == "ban_nao_lido" and "não estão no vídeo" in a.motivo for a, *_ in do):
        return SO_VOCE
    if c["grupo"] == BOMB and c["duvida"] and not any(a.regra != "bomb_nao_vista" or "em dúvida" in a.motivo for a, *_ in do):
        return SO_VOCE
    return IMAGEM


def _pergunta(c: dict, do: list, motivos: list) -> str:
    grupo, regras, tudo = c["grupo"], {a.regra for a, *_ in do}, " ".join(motivos)
    if grupo == FORA:
        ns = [int(n) for n in c["detalhe"]]
        return f"O que aconteceu {C._nos_rounds(ns)}? {'Não está' if len(ns) == 1 else 'Não estão'} no vídeo."
    if grupo == BANS and c["detalhe"]:
        return f"Quais foram os bans que faltam ({', '.join(c['detalhe'])})?"
    if grupo == PERSONAGEM and c["detalhe"]:
        return f"Com que personagem {'estava' if len(c['detalhe']) == 1 else 'estavam'} {C._e(c['detalhe'])}?"
    if grupo == RELOGIO and c["detalhe"]:
        return f"Quanto marcava o relógio do round ({', '.join(c['detalhe'])})?"
    if c["duvida"]:
        if grupo == KILLS and "kills_faltam" in regras:
            return "Quem fez a kill que falta, ou o adversário morreu sem kill nossa?"
        if grupo == KILLS and "kills_cortadas" in regras:
            return "Qual destas kills não conta?"
        if grupo == OBJETIVO and tudo.startswith("Desativação nossa"):
            return "Quem desativou?"
        if grupo == OBJETIVO and tudo.startswith("Plant nosso"):
            return "Quem plantou?"
        return {WL: "Ganhamos ou perdemos?", BOMB: "Qual foi a bomb?", KILLS: "Quem matou e quem morreu?", LADO: "Ataque ou defesa?",
                OBJETIVO: "Alguém nosso plantou ou desativou? Quem?", "Nome do mapa": "Qual é o mapa?"}.get(grupo, f"{grupo}: o que foi?")
    quem = C._e(dict.fromkeys(a.jogador for a, *_ in do if a.jogador))
    return {WL: "O W/L está certo?", BOMB: "A bomb está certa?", OBJETIVO: "O objetivo está certo?", DUELO: "De quem foi o 1º duelo?",
            KILLS: "As kills e as mortes estão certas" + (f" ({quem})?" if quem else "?"), LADO: "Ataque ou defesa?",
            PERSONAGEM: "O personagem está certo" + (f" ({quem})?" if quem else "?"), BANS: "Os bans estão certos?"
            }.get(grupo, f"{grupo}: está certo?")


# --------------------------------------------------------------------------
# A página do conjunto
# --------------------------------------------------------------------------

def refazer(conjunto) -> Path | None:
    """Refaz a folha do conjunto com o que há nas pastas dos vídeos; None se não há nenhum vídeo desta versão ou se não deu para
    gravar (``OSError`` vira aviso)."""
    from .parts import without_part_folders
    from .report import settle_sheet, video_sheets
    from .veredito import da_pasta

    conjunto = Path(conjunto)
    with _TRAVA:
        videos = []
        for arquivo in conjunto.glob(f"**/{DADOS}"):
            if any((d / ARQUIVO).is_file() for d in arquivo.parents if conjunto in d.parents):      # (é de outro conjunto, com a folha dele)
                continue
            video = _ler(arquivo)
            if video is None or video.get("formato") != FORMATO:
                continue
            pasta = arquivo.parent
            videos.append({**video, "pasta": pasta, "alertas": C.ler(pasta), "veredito": da_pasta(pasta), "vistos": _vistos(pasta),
                           "presa": settle_sheet(pasta),
                           "ia": _ler(pasta / IA)})
        if not videos:
            return None
        videos.sort(key=lambda x: (x["dia"], str(without_part_folders(x["pasta"]))))
        dentro = {x["pasta"] for x in videos}
        sem = sorted(p.parent.name for p in video_sheets(conjunto) if p.parent not in dentro)
        try:
            _gravar(conjunto / ARQUIVO, pagina(conjunto.name, videos, sem))
        except OSError as erro:
            avisos.warn(conjunto, f"não consegui gravar a {ARQUIVO}", erro)
            return None
    return conjunto / ARQUIVO


def atualizar(pasta_do_video) -> None:
    """Refaz a folha em que este vídeo já está (a IA respondeu depois da análise). Sem folha por perto, nada."""
    for acima in Path(pasta_do_video).parents[:2]:             # (o conjunto, ou a subpasta dele)
        if (acima / ARQUIVO).is_file():
            try:
                refazer(acima)
            except Exception as erro:  # noqa: BLE001 - a conferência da IA já está gravada
                avisos.warn(pasta_do_video, f"não consegui refazer a {ARQUIVO}", erro)


_CSS = """
.num { color:var(--muted); min-width:32px; display:inline-block; }
.q { margin:10px 0; } .q p { margin:2px 0 0 32px; color:var(--muted); font-size:13px; }
.tag { font-weight:700; color:var(--u); } .no { color:var(--l); font-weight:600; }
h3 { font-size:14px; margin:18px 0 4px; } td { vertical-align:top; } a { color:#2f6fde; }
table.nomes { width:auto; } .nomes td { padding-right:28px; }
.sug { color:var(--w); font-weight:600; }
"""


def _a(ponto: dict) -> str:
    """O link, ou a hora no vídeo de arquivo."""
    from .video import format_time

    em = format_time(ponto["t"]) if ponto["t"] is not None else ""
    if ponto["link"]:
        return f'<a href="{html.escape(ponto["link"])}" target="_blank" rel="noopener">{em or "abrir o vídeo"}</a>'
    return f"em {em} do vídeo" if em else "sem a hora no vídeo"


def pagina(nome: str, videos: list[dict], sem=()) -> str:
    from .report import _CSS as BASE

    esc = html.escape
    resumo, explica = [], []
    listas: dict[str, list[str]] = {SO_VOCE: [], IMAGEM: []}
    nomes: list[str] = []
    podem = 0
    for x in videos:
        titulo = x["titulo"] or x["pasta"].name
        mapas = {m["numero"]: m["nome"] for m in x["mapas"]}
        feitas = perguntas(x, x["alertas"], x["vistos"])
        veredito = x["veredito"]
        pode = veredito is not None and veredito.pode(x["vistos"]) and not x["presa"]
        podem += pode
        resumo.append(_linha(x, titulo, feitas, veredito, pode))

        def onde(p: dict, mapas=mapas) -> str:
            return esc(mapas.get(p["mapa"], f"Mapa {p['mapa']}") + (f" round {p['round']}" if p["round"] else ""))

        for secao, itens in listas.items():
            daqui = [p for p in feitas if p["secao"] == secao]
            strats = secao == SO_VOCE and x["mapas"]
            if daqui or strats:
                itens.append(f"<h3>{esc(titulo)}</h3>")
            for p in daqui:
                marca = '<span class="tag">?</span>' if p["duvida"] else '<span class="muted">conferir</span>'
                itens.append(f'<div class="q"><span class="num"></span><b>{onde(p)}</b> · {esc(p["grupo"])} {marca} · {esc(p["pergunta"])} '
                             f'{_a(p)}' + "".join(f"<p>{esc(m)}</p>" for m in p["porque"]) + "</div>")
            if strats:
                rounds = sum(m["rounds"] for m in x["mapas"])
                itens.append(f'<div class="q"><span class="num"></span><b>Strats</b> · Quais foram as strats dos {rounds} rounds '
                             f'({esc(C._e(mapas.values()))})? O programa não lê strat. {_a({"t": None, "link": x["link"]})}</div>')
        if x["nomes"]:
            nomes.append(f"<h3>{esc(titulo)}</h3><div class='wrap'><table class='nomes'>" + "".join(_nome(p, onde(p), x["ia"]) for p in x["nomes"]) + "</table></div>")
        if x["explica"]:
            explica.append(f"<h3>{esc(titulo)}</h3><ul>" + "".join(f"<li><b>{onde(e)}</b>: {esc(e['texto'])} {_a(e)}</li>"
                                                                  for e in x["explica"]) + "</ul>")
    total = len(videos)
    # (os números seguem a página, e vão no texto: assim ele copia a lista e responde por eles)
    numero = count(1)
    for secao, itens in listas.items():
        listas[secao] = [re.sub('class="num">', lambda m: f"{m[0]}{next(numero)}.", x) for x in itens]
    fora = f"<p class='muted'>Fora desta folha (rodadas antes dela existir, ou com erro): {esc(', '.join(sem[:12]))}" + (
        f" e mais {len(sem) - 12}" if len(sem) > 12 else "") + ".</p>" if sem else ""
    nada = "<p class='ok'>Nada para responder aqui.</p>"
    return (f"<!doctype html><html lang='pt-BR'><meta charset='utf-8'><meta name='viewport' content='width=device-width'>"
            f"<title>Folha final: {esc(nome)}</title><style>{BASE}{_CSS}</style><main><h1>Folha final: {esc(nome)}</h1>"
            f"<p>Prontas para enviar: {podem} de {total}.</p>{fora}<h2>Resumo</h2><div class='wrap'><table><tr><th>Live</th><th>O que bateu</th><th>Veredito</th></tr>{''.join(resumo)}"
            f"</table></div><h2>Perguntas: {SO_VOCE[:1].lower()}{SO_VOCE[1:]}</h2><p class='muted'>Bombs que nenhuma tela mostrou, rounds fora do "
            f"vídeo e strats. O link abre no começo do round.</p>{''.join(listas[SO_VOCE]) or nada}"
            f"<h2>Perguntas: {IMAGEM[:1].lower()}{IMAGEM[1:]}</h2>{''.join(listas[IMAGEM]) or nada}"
            + (f"<h2>Nomes de adversário com \"?\"</h2><p class='muted'>Só vão para a aba Kill Timings e não travam o envio. A sugestão é o "
               f"que o programa releu no kill feed ou o que a IA do Google leu: confirme na imagem. Ela não foi gravada em lugar nenhum.</p>{''.join(nomes)}" if nomes else "")
            + (f"<h2>Explicações</h2><p class='muted'>Não precisam de resposta.</p>{''.join(explica)}" if explica else "") + "</main></html>")


def _nome(p: dict, onde: str, ia: dict | None) -> str:
    esc = html.escape
    lance = f"{p['quem']} matou <span class='tag'>?</span>" if p["matou"] else f"<span class='tag'>?</span> matou {p['quem']}"
    achado, outros, releu = sugestao(p, ia), duvidosos(p, ia), p.get("releu") or []        # (a folha de antes da 0.17.73 não tem "releu")
    certo = len(releu) == 1 and not p["juntas"]
    return (f"<tr><td>{onde}</td><td>{lance}</td><td>{esc(p['relogio'])}</td><td>{_a(p)}</td><td>"
            + (f"o programa releu: <span class='sug'>{esc(releu[0])}</span><br>" if certo else
               f"<span class='muted'>o programa releu {esc(C._e(releu))} perto daqui: veja na imagem qual é</span><br>" if releu else "")
            + (f"sugestão da IA: <span class='sug'>{esc(achado)}</span>" if achado else "")
            + (f"<span class='muted'>sem sugestão: há outra kill quase junto (a IA leu {esc(C._e(outros))})</span>" if outros else "") + "</td></tr>")


def _linha(x: dict, titulo: str, feitas: list[dict], veredito, pode: bool) -> str:
    """A linha de uma live no resumo: o que bateu, e o veredito com o que travou."""
    from .ia_feed import REGRA_RESUMO

    esc = html.escape
    rounds = sum(m["rounds"] for m in x["mapas"])
    com = {(p["mapa"], p["round"]) for p in feitas if p["round"]}
    com |= {(c["mapa"], int(n)) for c in x["celulas"] if c["grupo"] == FORA for n in c["detalhe"]}
    tudo_lido = veredito is not None and not veredito.falta
    bateu = [C._e(f"{m['nome']} {m['placar']}" for m in x["mapas"]) or "Nenhum mapa achado no vídeo"]
    if rounds:
        bateu += [f"{rounds - len(com)} de {rounds} rounds sem {'nada para olhar' if tudo_lido else 'dúvida no que foi lido'}",
                  f"W/L confirmado pelo placar em {sum(m['no_placar'] for m in x['mapas'])} de {rounds} rounds"]
    if x["gabarito"]:
        bateu += ["Bateu tudo com o gabarito" if x["gabarito"] == [""] else "Gabarito: " + "; ".join(x["gabarito"])]
    bateu += [a.motivo.rstrip(".") for a in x["alertas"] or () if a.regra == REGRA_RESUMO]
    if (pedidos := pedidos_texto(x["ia"])):
        bateu.append(pedidos.rstrip("."))
    if veredito is None:
        diz = "<span class='no'>Sem veredito: os alertas dela não abriram. Rode a live de novo.</span>"
    else:
        conta = Counter(p["grupo"] for p in feitas if p["grupo"] != FORA)
        travou = [f"{g} ({n})" for g, n in conta.most_common()] if not pode else []
        # (curto: "Pode enviar", ou o que travou)
        diz = f"<span class='{'ok' if pode else 'no'}'>{esc('Pode enviar' if pode else veredito.titulo(x['vistos']))}</span>"
        diz += "".join(f"<br>{esc(t)}" for t in ([f"Travou em: {', '.join(travou)}."] if travou else []) + (
            [veredito.nao_conferido()] if veredito.falta else []))
    if x["presa"]:
        diz = f"<span class='no'>Não envie ainda: {esc(x['presa'])}.</span>" + (
            "" if veredito is not None and veredito.pode(x["vistos"]) else f"<br>{diz}")
    return f"<tr><td><b>{esc(titulo)}</b><br><span class='muted'>{esc(x['data'])}</span></td><td>{'<br>'.join(esc(b) + '.' for b in bateu)}</td><td>{diz}</td></tr>"
