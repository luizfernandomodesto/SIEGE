"""Arquivos de saída: W/L por mapa, CSV e relatório HTML com as imagens dos banners."""

from __future__ import annotations

import contextlib
import csv
import html
import os
import re
from pathlib import Path
from typing import NamedTuple

import cv2

from . import avisos, conferencia
from .banner import LOSS, WIN
from .bans import SHEET_TITLES as SHEET_BAN_TITLES
from .cause import describe as describe_cause, for_decision
from .killfeed import NAMES as KILL_NAMES
from .momentos import DEATH, DOUBT, KILL, LINK_BEFORE_S, PLANT, UNREAD, Moment, fields as moment_fields, round_fields
from .rounds import UNKNOWN, MatchMap, RoundEvent
from .video import (
    VideoSource, ban_fixes, fixed_date, fixed_opponent, format_time, kill_fixes, objective_fixes, opening_fixes, round_fixes,
)


def safe_name(text: str, limit: int = 60) -> str:
    name = re.sub(r"[^\w\-]+", "_", text, flags=re.UNICODE).strip("_")
    return name[:limit] or "video"


def map_title(match: MatchMap) -> str:
    title = f"Mapa {match.number}" + (f" ({match.name})" if match.name else "")
    return title + (" - teve REMAKE" if match.remake else "")


def score_line(match: MatchMap) -> str:
    text = f"{match.wins} W / {match.losses} L"
    if match.unknown:
        text += f" / {match.unknown} ?"
    return text


def score_text(ev: RoundEvent) -> str:
    if ev.score_after is None:
        return ""
    return f"{ev.score_after[0]}-{ev.score_after[1]}"


def tiles_text(ev: RoundEvent) -> str:
    if not ev.tiles_total:
        return ""
    return f"{ev.tiles_agree}/{ev.tiles_total}"


# Round de resultado fixado pelo analista para a live (``video.ROUND_FIXES``): a observação dele
# no relatório, no rounds.csv e no resultado.txt. É informação, não dúvida: não vai para o
# "Conferir manualmente".
# (Os textos moram na ``conferencia``, que também precisa saber quais observações só informam: ``a_conferir``.)
FIXED_NOTE = conferencia.NOTA_RESULTADO_FIXADO
# Primeiro duelo dado pelo analista (``video.OPENING_FIXES``), do mesmo jeito.
OPENING_NOTE = conferencia.NOTA_DUELO_DADO
# Quem plantou ou desativou, dado pelo analista (``video.OBJECTIVE_FIXES``), do mesmo jeito.
OBJECTIVE_NOTE = conferencia.NOTA_OBJETIVO_DADO
# As kills do round dadas pelo analista (``video.KILL_FIXES``), do mesmo jeito.
KILLS_NOTE = conferencia.NOTA_KILLS_DADAS
# O ban dado pelo analista (``video.BAN_FIXES``): a observação dos bans do mapa.
BAN_NOTE = conferencia.NOTA_BAN_DADO


def fixed_note(letter: str, shown: str) -> str:
    return f"{FIXED_NOTE}: {letter} (o vídeo mostra {shown})"


def apply_round_fixes(maps: list[MatchMap], folder_or_id: str | None) -> list[tuple[MatchMap, RoundEvent]]:
    """Troca a letra dos rounds de resultado fixado pelo analista para esta live
    (``video.ROUND_FIXES``, pelo id do vídeo ou pelo nome da pasta de resultados) e devolve os
    rounds trocados, com o mapa de cada um.

    É feita com a análise pronta, e só nos mapas dela: nenhuma decisão vê a troca. Mudam a
    letra (``fixed_from`` guarda a que o vídeo mostrou) e o placar depois do round, desse round
    em diante; kills, mortes, Objetivo, causa e lado continuam os do vídeo. Round que o vídeo já
    deu com a letra da lista fica como está."""
    fixes = round_fixes(folder_or_id)
    changed = []
    for match in maps if fixes else ():
        for i, ev in enumerate(match.rounds):
            letter = fixes.get((sheet_map_name(match.name), ev.round_no))
            if not letter or ev.result == letter or ev.fixed_from is not None:
                continue
            shift = {(WIN, LOSS): (-1, 1), (LOSS, WIN): (1, -1)}.get((ev.result, letter))
            for later in match.rounds[i:] if shift else ():
                if later.score_after is not None:
                    later.score_after = (later.score_after[0] + shift[0], later.score_after[1] + shift[1])
            ev.notes.append(fixed_note(letter, ev.result))
            ev.fixed_from, ev.result = ev.result, letter
            changed.append((match, ev))
    return changed


def apply_opening_fixes(maps: list[MatchMap], folder_or_id: str | None) -> list[tuple[MatchMap, RoundEvent]]:
    """Põe o primeiro duelo que o analista deu para rounds desta live (``video.OPENING_FIXES``) e devolve os rounds
    mudados, com o mapa de cada um. Com a análise pronta, como em ``apply_round_fixes``: kills e mortes continuam os do
    vídeo. Só no round com o kill feed lido; o que já saiu com o duelo da lista fica como está."""
    fixes = opening_fixes(folder_or_id)
    changed = []
    for match in maps if fixes else ():
        for ev in match.rounds:
            duel = fixes.get((sheet_map_name(match.name), ev.round_no))
            if not duel or ev.kills is None or ev.kills.opening == duel:
                continue
            ev.notes.append(f"{OPENING_NOTE}: {duel[1]} {duel[0]}")
            ev.kills.fixed_opening = duel
            changed.append((match, ev))
    return changed


def apply_kill_fixes(maps: list[MatchMap], folder_or_id: str | None) -> list[tuple[MatchMap, RoundEvent]]:
    """Põe as kills que o analista deu para rounds desta live (``video.KILL_FIXES``) e devolve os rounds mudados, com o
    mapa de cada um. Com a análise pronta, como em ``apply_round_fixes``: as mortes e o primeiro duelo ficam como estão. Só
    no round com o kill feed lido; o que já saiu com as kills da lista fica como está."""
    fixes = kill_fixes(folder_or_id)
    changed = []
    for match in maps if fixes else ():
        for ev in match.rounds:
            kills = fixes.get((sheet_map_name(match.name), ev.round_no))
            rk = ev.kills
            if not kills or rk is None or {who: n for who, n in rk.kills.items() if n} == kills:
                continue
            ev.notes.append(f"{KILLS_NOTE}: " + ", ".join(f"{who} {kills[who]}" for who in KILL_NAMES if who in kills))
            rk.kills, rk.over, rk.last_hint = dict(kills), [], None
            changed.append((match, ev))
    return changed


def apply_objective_fixes(maps: list[MatchMap], folder_or_id: str | None) -> list[tuple[MatchMap, RoundEvent]]:
    """Põe quem plantou ou desativou, dado pelo analista para rounds desta live (``video.OBJECTIVE_FIXES``), e devolve os
    rounds mudados, com o mapa de cada um. Com a análise pronta, e só no round em que o programa viu o plant ou a
    desativação e não soube de quem ("?"): nome lido no vídeo nunca é trocado."""
    fixes = objective_fixes(folder_or_id)
    changed = []
    for match in maps if fixes else ():
        for ev in match.rounds:
            who = fixes.get((sheet_map_name(match.name), ev.round_no))
            if not who or ev.kills is None or not ev.kills.objective or ev.kills.objective[0] is not None:
                continue
            ev.notes.append(f"{OBJECTIVE_NOTE}: {who}")
            ev.kills.objective = (who, ev.kills.objective[1])
            ev.kills.objective_note = ""
            changed.append((match, ev))
    return changed


def apply_ban_fixes(maps: list[MatchMap], folder_or_id: str | None) -> list[tuple[MatchMap, str]]:
    """Põe os bans que o analista deu para esta live (``video.BAN_FIXES``) e devolve (mapa, observação) de cada um. Com a
    análise pronta, como em ``apply_round_fixes``: os outros bans ficam como estão. A dúvida que o programa tinha na vaga sai
    das observações, e com ela o alerta: a resposta já foi dada. O operador que já saiu em outra vaga do mesmo grupo (a
    ordem) fica nela. Sem os bans do mapa lidos, nada muda."""
    fixes = ban_fixes(folder_or_id)
    changed = []
    for match in maps if fixes else ():
        for (name, slot), op in fixes.items():
            if name != sheet_map_name(match.name) or match.bans is None or match.bans.we_defended_first is None:
                continue
            place, note = match.bans.give(slot, op), f"{BAN_NOTE}: "
            if any(n.startswith(note + place) for n in match.bans.notes):
                continue
            match.bans.notes = [n for n in match.bans.notes if not n.startswith(f"{place}: ")] + [f"{note}{place} {op}"]
            changed.append((match, match.bans.notes[-1]))
    return changed

# Round jogado antes de a gravação começar: o resultado vem do placar, mas o
# round não está no vídeo. Nas planilhas vai na coluna Observação; na coluna
# de um mapa só (botão "Copiar W/L", mapaN.txt), junto da letra.
NOT_IN_VOD = "NOT IN THE VOD"
# Round em que a partida recriada começou (remake).
REMAKE_NOTE = "REMAKE"


def sheet_value(ev: RoundEvent) -> str:
    """Coluna de um mapa só: a letra, e "NOT IN THE VOD" se o round não está no vídeo."""
    return f"{ev.result} {NOT_IN_VOD}" if ev.before_recording else ev.result


def sheet_note(ev: RoundEvent) -> str:
    """Coluna Observação das planilhas: NOT IN THE VOD e/ou REMAKE (a partida recriada começou neste round)."""
    notes = []
    if ev.before_recording:
        notes.append(NOT_IN_VOD)
    if any(n.startswith("REMAKE") for n in ev.notes):
        notes.append(REMAKE_NOTE)
    return "; ".join(notes)


SHEET_FILE = "planilha.xlsx"
NEW_SHEET_FILE = "planilha_nova.xlsx"        # a da última análise, enquanto a ``SHEET_FILE`` estiver aberta no Excel
# Só existe enquanto a ``SHEET_FILE`` não é a da última análise. Dentro: ``NEW_SHEET_FILE``, ou nada (nem essa deu para gravar).
STALE_FILE = "planilha_pendente.txt"

# Nome do mapa nas planilhas (a do vídeo e a geral), como o analista escreve: "Labs", e não
# "Nighthaven Labs". O resto (janela, relatório, rounds.csv, leituras, conferência com o
# gabarito, que já aceita os dois nomes) continua com o nome do jogo.
SHEET_MAP_NAMES = {"Nighthaven Labs": "Labs"}


def sheet_map_name(name: str | None) -> str:
    """O nome do mapa na coluna Mapa das planilhas ("Nighthaven Labs" -> "Labs")."""
    return SHEET_MAP_NAMES.get(name or "", name or "")


# Coluna Side das planilhas: o nosso lado no round, como na planilha do analista. A conta mora na ``conferencia``
# (``lados``), que avisa do lado não lido com a mesma: a troca de lado depois do round 6 e, sem o lado do placar, o
# da fase de bans com pelo menos ``SIDE_MIN_BANS`` bans dizendo o lado.
SIDE_NAMES = conferencia.NOME_DO_LADO
SIDE_HALF = conferencia.METADE
SIDE_MIN_BANS = conferencia.MIN_BANS_DO_LADO


def side_value(ev: RoundEvent) -> str:
    """O nosso lado no round pelos rótulos do placar (TAB): "Ataque" ou "Defesa"; a troca é
    depois do round 6. Vazio quando nenhum placar deu o lado, quando só um deu (voto fraco, que
    também não entra nas outras decisões: ``cause.for_decision``) e na prorrogação."""
    return SIDE_NAMES.get(for_decision(ev)[1] or "", "")


def side_values(match: MatchMap) -> list[str]:
    """Coluna Side de cada round do mapa: "Ataque" ou "Defesa", o nosso lado no round. Vem dos
    rótulos do placar (``side_value``); no mapa em que o placar não deu o lado (nenhum placar,
    ou um só: voto fraco), vem da fase de bans (``conferencia.lado_pelos_bans``), com a mesma troca depois do
    round 6. O placar, quando deu, é o que vale. A prorrogação fica vazia. Vale para o round que
    não está no vídeo também: o lado é o da metade do mapa. Só a coluna muda: as outras decisões
    (mortes, Objetivo) continuam só com o lado do placar."""
    return conferencia.lados(match)


class SheetRow(NamedTuple):
    """Uma linha das planilhas (um round)."""

    round: int
    map: str
    result: str           # só a letra: W, L ou ?
    opponent: str
    date: str | None      # AAAA-MM-DD
    note: str = ""        # NOT IN THE VOD / REMAKE
    mark: str = ""        # ACERTOU / ERROU (gabarito)
    score: str = ""       # placar final da partida, só na última linha dela ("7x5", visão do nosso time)
    bans: tuple = ()      # os 12 bans do mapa (bans.MapBans.sheet_values()), só na última linha dele
    ban_check: str = ""   # ACERTOU / "ERROU: Nosso DEF 2, ..." (gabarito dos bans), só na última linha
    kills: tuple = ()     # kill feed: Kills e Died de cada jogador do time (KILL_TITLES); () = não lidos
    kill_check: str = ""  # ACERTOU / "ERROU: Atom Kills, ..." (gabarito dos kills) do round
    op_name: str = ""     # primeiro duelo do round: o jogador nosso que matou ou morreu primeiro ("Gomez")
    op_kind: str = ""     # OPK (a 1ª kill do round foi dele) / OPD (ele foi a 1ª morte)
    op_check: str = ""    # ACERTOU / ERROU (gabarito do primeiro duelo) do round
    obj: tuple = ()       # Objetivo (plantou/desativou) de cada jogador: TRUE/FALSE, "?" sem dono; () = não lido
    obj_check: str = ""   # ACERTOU / "ERROU: Kason Objetivo" / "CONFERIR: Kason Objetivo" (gabarito do Objetivo) do round
    side: str = ""        # o nosso lado no round: Ataque / Defesa ("" = o placar não deu)
    score_check: str = "" # ACERTOU / "ERROU: gabarito 7x5" (gabarito do placar final), só na última linha
    kill_doubt: str = ""  # "6 kills do time no round (o máximo é 5)": a conta dos kills do round não fecha
    # a bomb do round, como na coluna Bomb da planilha do analista: "(Chalet) Bar"; "?" = não achada; "" = round fora do
    # vídeo, ou live analisada antes de a bomb existir (0.17.48)
    bomb: str = ""
    moments: tuple = ()   # o relógio do round em cada kill, morte e plant (``momentos.Moment``): a 2ª aba, não uma coluna
    link: str = ""        # o vídeo no começo do round (inicio_round); "" sem YouTube ou antes da gravação
    picks: tuple = ()     # o personagem de cada jogador ("mir"; "?" em dúvida, "" não lido); () = nenhum lido
    # o que vai como "?" para a oficial neste round, além do que o envio já marca (0.17.62, ``conferencia.marcas``):
    # "result", "bomb", "kills", "obj", "pick:<jogador>"; () = nada, e a pasta de antes da coluna "Em dúvida"
    doubts: tuple = ()


# Bans, depois do Gabarito, na ordem da planilha de gabarito dos bans: Nosso DEF
# 1-3, Deles ATK 1-3, Nosso ATK 1-3, Deles DEF 1-3 (bans.SHEET_TITLES).
BAN_TITLES = SHEET_BAN_TITLES
# Na 0.14.0 as colunas de bans iam na ordem dos tempos: 1-3 nossos e deles, 4-6 nossos e deles.
_HALF_ORDER_TITLES = tuple(f"Ban {n} {who}" for half in (0, 3) for who in ("nosso", "deles")
                           for n in range(half + 1, half + 4))

# Ordem das colunas: Adversário, Round, Side, Mapa, Resultado e Data, como o analista pediu (a
# Side entre o Round e o Mapa entrou na 0.17.11); "Gabarito" confere o Resultado com o W OR L da
# planilha de gabaritos, e "Gabarito placar" o Placar final com o RESULT da linha do mapa.
# (título, campo, largura); "ban:N" é o N-ésimo valor de ``bans``.
WL_COLUMNS = (("Adversário", "opponent", 18), ("Round", "round", 8), ("Side", "side", 9), ("Mapa", "map", 20),
              ("Resultado", "result", 11), ("Data", "date", 12), ("Placar final", "score", 13),
              ("Observação", "note", 24), ("Gabarito", "mark", 11),
              ("Gabarito placar", "score_check", 22)) + tuple(
                  (title, f"ban:{i}", 12) for i, title in enumerate(BAN_TITLES)) + (
                  ("Gabarito bans", "ban_check", 30),)
# Kills (kill feed), depois dos bans: Kills e Died de cada jogador, na ordem da
# planilha de gabarito dos kills (Atom, GMZ, Hotancold, Spiritz, Kason).
KILL_TITLES = tuple(f"{who} {what}" for who in KILL_NAMES for what in ("Kills", "Died"))
# Objetivo (plantou ou desativou o desativador no round), do lado do Died de cada jogador
OBJ_TITLES = tuple(f"{who} Objetivo" for who in KILL_NAMES)
KILL_COLUMNS = tuple(col for i, who in enumerate(KILL_NAMES)
                     for col in ((KILL_TITLES[2 * i], f"kill:{2 * i}", 11), (KILL_TITLES[2 * i + 1], f"kill:{2 * i + 1}", 11),
                                 (OBJ_TITLES[i], f"obj:{i}", 11)))
KILL_HEADER = tuple(title for title, _, _ in KILL_COLUMNS)
# Primeiro duelo do round, como nas colunas "OPK OR OPD" e Nome da planilha do analista, na ordem
# de lá (até a 0.17.10 o Nome vinha antes): o que o "Copiar OPK/OPD" copia cai certo nas duas.
OP_COLUMNS = (("OPK OR OPD", "op_kind", 11), ("Nome", "op_name", 12), ("Gabarito OP", "op_check", 12))
# Por último (as colunas de antes não mudam de lugar), o gabarito do Objetivo do round.
OBJ_CHECK_COLUMNS = (("Gabarito objetivo", "obj_check", 30),)
# ... e, depois dele (0.17.12), o aviso do round em que a conta dos kills não fecha
# (``killfeed.round_doubts``): vazio quando fecha.
KILL_DOUBT_COLUMNS = (("Conferir kills", "kill_doubt", 44),)
# ... e a bomb do round (0.17.48, ``bombsite``), "?" quando a tela não a mostrou (pedido do analista, 23/12).
BOMB_COLUMNS = (("Bomb", "bomb", 20),)
# ... o link do vídeo no começo do round (``inicio_round``)...
LINK_COLUMNS = (("Link do round", "link", 52),)
# ... e, por último, o personagem de cada jogador nosso no round (0.17.53, ``personagens``).
PICK_TITLES = tuple(f"{who} Personagem" for who in KILL_NAMES)
PICK_COLUMNS = tuple((title, f"pick:{i}", 17) for i, title in enumerate(PICK_TITLES))
# ... e, por último (0.17.62), o que vai como "?" para a oficial no round: as marcas da conferência
# (``conferencia.marcas``), cada uma com o nome da coluna dela ("Kills; Bomb"). Os valores das outras colunas continuam
# os lidos; o texto de cada alerta mora no ``alertas.json``.
DOUBT_COLUMNS = (("Em dúvida", "doubts", 26),)
DOUBT_NAMES = {conferencia.RESULT: "Resultado", conferencia.KILLS: "Kills", conferencia.OBJ: "Objetivo",
               conferencia.BOMB: "Bomb", **{conferencia.pick(who): title for who, title in zip(KILL_NAMES, PICK_TITLES)}}
SHEET_COLUMNS = (WL_COLUMNS + KILL_COLUMNS + (("Gabarito kills", "kill_check", 30),) + OP_COLUMNS
                 + OBJ_CHECK_COLUMNS + KILL_DOUBT_COLUMNS + BOMB_COLUMNS + LINK_COLUMNS + PICK_COLUMNS + DOUBT_COLUMNS)
SHEET_HEADER = tuple(title for title, _, _ in SHEET_COLUMNS)

# A 2ª aba das planilhas (0.17.53, pedido do analista): o que o relógio do round marcava em cada kill e em cada morte
# nossa, uma linha por kill e uma por morte (mais a do plant), na ordem do round. A 1ª aba não muda: ele cola por posição.
FIRST_TAB = "Rounds"
CLOCK_TAB = "Relógio das kills"
CLOCK_COLUMNS = (("Data", 12), ("Adversário", 18), ("Mapa", 20), ("Round", 8), ("Lado", 9), ("Resultado", 11),
                 ("Jogador", 13), ("Evento", 14), ("Opponent", 16), ("Relógio", 13), ("Link", 52))
# "Opponent" (0.17.55, pedido do analista): o nick do adversário da kill ou da morte (``oponente``), à direita do evento
CLOCK_EVENTS = {KILL: "Kill", DEATH: "Morreu", PLANT: "Plant", UNREAD: "Kills do round"}      # (a última: o round de kills "?")


def kill_values(ev: RoundEvent) -> tuple:
    """Kills (número) e Died (TRUE/FALSE, como a caixinha da planilha) de cada jogador; () se não lidos. No round com
    as kills não lidas (``killfeed._not_read``), elas são "?", nunca 0, e o Died só sai para quem morreu."""
    rk = ev.kills
    if rk is None:
        return ()
    if getattr(rk, "not_read", False):
        return tuple(x for who in KILL_NAMES for x in ("?", "TRUE" if who in rk.died else ""))
    out = []
    for who in KILL_NAMES:
        out += [rk.kills_of(who), "TRUE" if who in rk.died else "FALSE"]
    return tuple(out)


def objective_values(ev: RoundEvent) -> tuple:
    """Objetivo de cada jogador (TRUE para quem plantou ou desativou, FALSE para os outros); "?"
    nos 5 quando houve plant/desativação nossa sem dono achado; () se não lido."""
    rk = ev.kills
    obj = rk.objective if rk is not None else None
    if obj is None:
        return ()
    if obj and obj[0] is None:
        return ("?",) * len(KILL_NAMES)
    return tuple("TRUE" if obj and who == obj[0] else "FALSE" for who in KILL_NAMES)


def pick_values(ev: RoundEvent) -> tuple:
    """O personagem de cada jogador, com a sigla que o analista usa nos bans ("mir"); "?" = visto, mas em dúvida; "" = não
    lido; () se nenhum foi lido no round."""
    from .personagens import sigla

    return tuple(sigla(ev.picks.get(who, "")) for who in KILL_NAMES) if ev.picks else ()


def _read_pick(text: str) -> str:
    """O personagem de uma planilha do vídeo: a sigla, também quando ela tem o nome inteiro (versão de teste)."""
    from .personagens import read_sigla

    return read_sigla(text) or text


def kill_doubt(ev: RoundEvent) -> str:
    """O aviso da coluna "Conferir kills": o que não fecha na conta dos kills do round, o round
    ganho por eliminação com menos de 5 kills em que o TAB mostra as mortes deles sem kill nossa
    e o round cuja 1ª linha do feed é fogo amigo deles (``killfeed.round_notes``), e o que o TAB
    consertou nele ou mostra dele (``tabkd.note``); "" se fecha e o TAB não mexeu. A conta mora na ``conferencia``
    (``aviso_das_kills``): é com este texto que ela e o envio decidem as kills que vão como "?"."""
    return conferencia.aviso_das_kills(ev)


def doubt_marks(found) -> tuple:
    """As marcas de um round (``conferencia.marcas``) na ordem da coluna "Em dúvida": Resultado, Kills, Objetivo,
    Bomb e os personagens, na ordem dos jogadores."""
    return tuple(mark for mark in DOUBT_NAMES if mark in found)


def doubts_text(doubts) -> str:
    """A coluna "Em dúvida": "Kills; Bomb; Atom Personagem"; "" sem nenhuma marca."""
    return "; ".join(DOUBT_NAMES[mark] for mark in doubt_marks(doubts))


def read_doubts(text: str) -> tuple:
    """As marcas de uma célula da coluna "Em dúvida" (``doubts_text``). O que esta versão não conhece é ignorado."""
    from .answers import _plain

    names = {_plain(title): mark for mark, title in DOUBT_NAMES.items()}
    return doubt_marks({names.get(_plain(part)) for part in (text or "").split(";")})


def opening_values(ev: RoundEvent) -> tuple[str, str]:
    """(Nome, OPK/OPD) do primeiro duelo do round; ("", "") se o kill feed não foi lido ou não teve linha."""
    rk = ev.kills
    opening = rk.opening if rk is not None else None
    return opening if opening is not None else ("", "")


def _value(row: SheetRow, field: str):
    if field.startswith("ban:"):
        i = int(field[4:])
        return row.bans[i] if i < len(row.bans) else ""
    if field.startswith("kill:"):
        i = int(field[5:])
        return row.kills[i] if i < len(row.kills) else ""
    if field.startswith("obj:"):
        i = int(field[4:])
        return row.obj[i] if i < len(row.obj) else ""
    if field.startswith("pick:"):
        i = int(field[5:])
        return row.picks[i] if i < len(row.picks) else ""
    if field == "doubts":
        return doubts_text(row.doubts)
    return getattr(row, field)


def _column_letter(n: int) -> str:
    """0 -> A, 25 -> Z, 26 -> AA."""
    letters = ""
    n += 1
    while n:
        n, rest = divmod(n - 1, 26)
        letters = chr(65 + rest) + letters
    return letters

# Data no título: "6/22", "11-4", "11 - 4", "7/30/2025"... Não começa colada
# numa letra: o "80 - 9" de "M80 - 9/2" é o nome do time, não a data.
_TITLE_DATE_RE = re.compile(r"(?<!\w)\d{1,2}\s*[-/.]\s*\d{1,2}(?:\s*[-/.]\s*\d{2,4})?(?!\d)")
# Só com espaço ("vs HKM 9 30"): vale se for uma data possível (mês e dia, nas
# duas ordens) e se nenhuma data com barra/traço foi achada.
_SPACED_DATE_RE = re.compile(r"(?<!\w)(\d{1,2})\s+(\d{1,2})(?!\w)")


def _title_date(title: str):
    match = _TITLE_DATE_RE.search(title)
    if match:
        return match
    for match in _SPACED_DATE_RE.finditer(title):
        a, b = int(match.group(1)), int(match.group(2))
        if (1 <= a <= 12 and 1 <= b <= 31) or (1 <= b <= 12 and 1 <= a <= 31):
            return match
    return None
_SEPARATORS = " -–—|:,;/\\()[]{}"
# "vs" no meio do título: o adversário é o lado que não é o nosso time
_VS_RE = re.compile(r"\s+(?:vs\.?|versus)\s+", re.I)
_OUR_TEAM = {"100t", "100thieves", "100thieve", "thieves"}


def _against(text: str) -> str:
    """"Tryout Kason/Hotancold and Vivas vs G2" -> "G2": com "vs" no meio, o que vem depois
    do primeiro "vs" (o de antes é o nosso lado), tirando o nosso time; se depois só tem o
    nosso time, o de antes ("G2 vs 100T" -> "G2"). Dois adversários na mesma live ficam
    juntos ("100T vs G2 vs Falcons" -> "G2 vs Falcons"), e o gabarito de cada um ainda bate."""
    parts = [p.strip(_SEPARATORS + " ") for p in _VS_RE.split(text)]
    if len(parts) < 2:
        return text
    ours = lambda p: re.sub(r"[^a-z0-9]", "", p.lower()) in _OUR_TEAM
    others = [p for p in parts[1:] if p and not ours(p)]
    if others:
        return " vs ".join(others)
    return parts[0] if parts[0] and not ours(parts[0]) else text


def opponent_from_title(title: str) -> str:
    """Adversário pelo título da live: o nome que vem antes da data ou, se não
    houver nada antes, logo depois dela. "vs"/"x" na frente são tirados; com "vs"
    no meio, vale o lado depois dele (``_against``).

    "SR 6/22" -> "SR"; "vs WC - 7/30" -> "WC"; "11 - 4 - CAG" -> "CAG";
    "falcons 11-5 mdsjmnfj" -> "falcons"; "11-4 faze" -> "faze";
    "vs M80 - 9/2" -> "M80"; "vs HKM 9 30" -> "HKM";
    "Tryout Kason/Hotancold and Vivas vs G2 05/06" -> "G2";
    "Tryout Kason/Hotancold and Vivas 05/05" -> "" (o título não diz o adversário).
    """
    title = (title or "").strip()
    match = _title_date(title)
    before, after = (title[:match.start()], title[match.end():]) if match else (title, "")

    def clean(text: str) -> str:
        text = text.strip(_SEPARATORS + " ")
        text = re.sub(r"^(?:scrim\s+)?(?:vs\.?|versus|x)\s+", "", text, flags=re.I).strip(_SEPARATORS + " ")
        return text

    name = clean(_against(before))
    if not name:
        rest = clean(after)
        name = clean(_against(re.split(r"\s+[-–—|]\s+|[|(\[]", rest)[0].strip())) if rest else ""
    # "Tryout Kason/Hotancold and Vivas 05/05" (maio): sem "vs", o título só diz quem do nosso
    # time jogou, não o adversário (a live tem a G2 e a Falcons): vale só dia + mapa
    return "" if re.match(r"tryouts?\b", name, re.I) else name


def opponent_name(title: str) -> str:
    """Adversário do título com o nome completo dos times conhecidos ("SR 6/22" -> "SHOPIFY")."""
    from .answers import title_team

    return title_team(opponent_from_title(title))


def source_opponent(source: VideoSource | None) -> str:
    """Adversário do vídeo (``opponent_name`` do título), ou o da lista do analista para as lives
    com o adversário errado no título (``video.TITLE_OPPONENT_FIXES``: SSG 8/17, cujo título diz
    "5f"), pelo id do vídeo ou pela pasta (a refação e a conferência das pastas de resultados)."""
    if source is None:
        return ""
    fixed = fixed_opponent(source.video_id) or fixed_opponent(Path(source.path).name if source.path else None)
    return opponent_name(fixed or source.title)


def date_text(iso: str | None) -> str:
    """Data no padrão internacional (ISO 8601): '2025-06-22'."""
    return iso if iso and re.fullmatch(r"\d{4}-\d{2}-\d{2}", iso) else ""


def final_score(results: list[str]) -> str:
    """Placar final da partida na visão do nosso time: vitórias x derrotas ("5x7" = perdemos de 7 a 5)."""
    text = f"{results.count('W')}x{results.count('L')}"
    unknown = results.count(UNKNOWN)
    return text + (f" ({unknown} ?)" if unknown else "")


def _map_groups(rows: list[SheetRow]) -> list[list[SheetRow]]:
    """Linhas de UM vídeo separadas por partida (linhas seguidas do mesmo mapa)."""
    groups: list[list[SheetRow]] = []
    for row in rows:
        if groups and groups[-1][-1].map == row.map:
            groups[-1].append(row)
        else:
            groups.append([row])
    return groups


def with_scores(rows: list[SheetRow]) -> list[SheetRow]:
    """Placar final de cada partida na última linha dela (linhas de UM vídeo)."""
    out: list[SheetRow] = []
    for group in _map_groups(rows):
        score = final_score([r.result for r in group])
        out += [r._replace(score=score if i == len(group) - 1 else "") for i, r in enumerate(group)]
    return out


def sheet_rows(maps: list[MatchMap], source: VideoSource | None = None, checks: list | None = None,
               alerts: list | None = None) -> list[SheetRow]:
    """Uma linha por round, um mapa depois do outro.

    Resultado é só a letra (W, L ou ?). Gabarito: ACERTOU/ERROU do round, se
    houve conferência (``checks``, feita depois da análise) e o gabarito tem o round.
    Placar final: na última linha de cada partida, e na mesma linha o "Gabarito
    placar" (o placar final da planilha do analista). Com a conferência, os mapas
    vêm na ordem da planilha de gabaritos (cada um com os seus rounds).

    ``alerts`` (0.17.62): os alertas da conferência do vídeo (``conferencia.conferir``), que dizem o que vai como "?"
    para a oficial em cada round (``SheetRow.doubts``, a coluna "Em dúvida"). Sem eles, a conferência é feita aqui, só
    com as regras que marcam: a planilha, o envio com a fila aberta e a medição saem do mesmo caminho."""
    from .answers import in_answer_key_order, round_marks
    from .inicio_round import map_links

    opponent = source_opponent(source)
    date = date_text(source.date if source else None) or None
    keys = {c.map_number: c.key for c in checks or []}
    ban_checks = {c.map_number: c.ban_mark for c in checks or []}
    score_checks = {c.map_number: c.score_mark for c in checks or []}
    kill_checks = {c.map_number: (c.kill_marks, c.op_marks) for c in checks or []}
    obj_checks = {c.map_number: c.obj_marks for c in checks or []}
    links = map_links(maps, source)
    if alerts is None:
        alerts = conferencia.conferir(maps, source, regras=conferencia.que_marcam())
    doubts = conferencia.marcas(alerts)

    def moments(ev: RoundEvent) -> tuple:
        try:
            return tuple(m._replace(link=moment_link(source, m)) for m in round_fields(ev))
        except Exception:      # noqa: BLE001 - é só mais um campo: sai "?" (``clock_rows``), e a planilha é gravada
            return ()

    rows = []
    for m in in_answer_key_order(list(maps), [keys.get(m.number) for m in maps]):
        results = [ev.result for ev in m.rounds]
        marks = round_marks(keys.get(m.number), results)
        kill_marks, op_marks = kill_checks.get(m.number, ({}, {}))
        obj_marks = obj_checks.get(m.number, {})
        last = len(m.rounds) - 1
        bans = tuple(m.bans.sheet_values()) if m.bans is not None else ()
        sides = side_values(m)
        rows += [SheetRow(ev.round_no, sheet_map_name(m.name) or f"Mapa {m.number}", ev.result, opponent, date,
                          sheet_note(ev), mark,
                          final_score(results) if i == last else "", bans if i == last else (),
                          ban_checks.get(m.number, "") if i == last else "", kill_values(ev),
                          kill_marks.get(i + 1, ""), *opening_values(ev), op_marks.get(i + 1, ""),
                          objective_values(ev), obj_marks.get(i + 1, ""), side=sides[i],
                          score_check=score_checks.get(m.number, "") if i == last else "",
                          kill_doubt=kill_doubt(ev), bomb="" if ev.before_recording else ev.bomb,
                          link=links.get((m.number, i + 1), ""), picks=pick_values(ev), moments=moments(ev),
                          doubts=doubt_marks(doubts.get((m.number, i + 1), ())))
                 for i, (ev, mark) in enumerate(zip(m.rounds, marks))]
    return rows


class ClockRow(NamedTuple):
    """Uma linha da aba "Relógio das kills", na ordem de ``CLOCK_COLUMNS``."""

    date: str | None
    opponent: str
    map: str
    round: int
    side: str
    result: str
    who: str
    event: str
    opponent_nick: str
    clock: str
    link: str


def moment_link(source: VideoSource | None, moment: Moment, start: str = "") -> str:
    """O link do vídeo no momento em que a linha entrou no kill feed, uns segundos antes (``LINK_BEFORE_S``); sem a hora dela,
    ``start`` (o do começo do round); "" sem o link do vídeo."""
    return (source.link_at(moment.t - LINK_BEFORE_S) or "") if source and moment.t is not None else start


def clock_rows(rows: list[SheetRow]) -> list[ClockRow]:
    """As linhas da aba "Relógio das kills": em cada round com os kills lidos, um campo por kill da coluna Kills e um por
    TRUE da Died (``momentos.fields``), também na planilha feita antes de a aba existir (aí todos "?"). O link é o do momento,
    uns segundos antes; sem a hora dele, o do começo do round. No round em que a coluna Kills é "?", uma linha diz isso, e
    embaixo vêm as kills que apareceram."""
    out = []
    for row in rows:
        if not row.kills:
            continue
        kills = {who: row.kills[2 * i] for i, who in enumerate(KILL_NAMES) if isinstance(row.kills[2 * i], int)}
        unread = DOUBT in row.kills[::2]
        if unread:
            seen = [m.who for m in row.moments if m.kind == KILL]
            kills = {who: kills.get(who, seen.count(who)) for who in KILL_NAMES}
        died = [who for i, who in enumerate(KILL_NAMES) if str(row.kills[2 * i + 1]).upper() == "TRUE"]
        planter = next((who for who, done in zip(KILL_NAMES, row.obj) if done == "TRUE"), None)
        out += [ClockRow(row.date, row.opponent, row.map, row.round, row.side, row.result, m.who, CLOCK_EVENTS[m.kind],
                         (m.opponent or DOUBT) if m.kind in (KILL, DEATH) else "", m.clock, m.link or row.link)
                for m in moment_fields(kills, died, row.moments, planter, unread)]
    return out


def ordered(row: SheetRow, columns=SHEET_COLUMNS) -> list:
    """Os valores da linha na ordem das colunas da planilha."""
    return [_value(row, field) for _, field, _ in columns]


def _tsv(rows: list[SheetRow], columns=WL_COLUMNS) -> str:
    return "\n".join("\t".join("" if v is None else str(v) for v in ordered(row, columns)) for row in rows)


def sheet_tsv(maps: list[MatchMap], source: VideoSource | None = None, checks: list | None = None) -> str:
    """As colunas de W/L (com a Side e os gabaritos) e bans (WL_COLUMNS) separadas por
    tabulação: colando no Excel/Google Sheets cada uma vai para sua coluna."""
    return _tsv(sheet_rows(maps, source, checks, alerts=[]))      # (a coluna "Em dúvida" não é copiada)


def write_sheet(maps: list[MatchMap], path: Path, source: VideoSource | None = None, checks: list | None = None,
                alerts: list | None = None, veredito=None) -> None:
    """Planilha do Excel (.xlsx), uma linha por round (colunas em SHEET_COLUMNS), sem biblioteca extra. ``veredito`` (0.17.66,
    ``veredito.Veredito``): com ele, a planilha ganha a aba "Alertas", com o veredito no alto."""
    last = None
    if veredito is not None:
        with contextlib.suppress(Exception):     # (como na "Relógio das kills": a aba a mais não derruba a planilha)
            last = _verdict_tab(veredito)
    _write_xlsx(sheet_rows(maps, source, checks, alerts), path, last)


def save_video_sheet(maps: list[MatchMap], folder: Path, source: VideoSource | None = None, checks: list | None = None,
                     alerts: list | None = None, veredito=None, same_run: bool = False) -> bool:
    """Grava a planilha de um vídeo na pasta dele. Se ela está aberta no Excel, a nova fica ao lado (``NEW_SHEET_FILE``), com o aviso
    no registro, e entra no lugar quando der (``settle_sheet``). ``same_run``: os rounds desta análise já foram gravados, e só falta
    a coluna Gabarito ou a aba Alertas. False se nada foi gravado."""
    new, stale = folder / NEW_SHEET_FILE, folder / STALE_FILE
    try:
        write_sheet(maps, folder / SHEET_FILE, source, checks, alerts, veredito)
    except OSError as exc:
        waits = _waiting(folder)
        if same_run and waits is None:
            return False
        try:
            write_sheet(maps, new, source, checks, alerts, veredito)
            stale.write_text(NEW_SHEET_FILE, encoding="utf-8")
        except OSError:
            if not same_run:
                with contextlib.suppress(OSError):
                    stale.write_text("", encoding="utf-8")
                avisos.warn(folder, f"não consegui gravar a planilha desta análise, e a {SHEET_FILE} que estiver na pasta é de outra. Feche o "
                            "Excel, veja se o disco tem espaço e rode a live de novo", exc)
            return False
        if not same_run:
            avisos.say(folder, f"não consegui trocar a {SHEET_FILE}, que deve estar aberta no Excel: ela ainda é a da análise anterior. A desta "
                       f"análise está ao lado ({NEW_SHEET_FILE}). Feche o Excel: a nova entra no lugar sozinha no próximo envio da pasta")
        return True
    for old in (stale, new):                 # (sem a ``STALE_FILE``, a nova que ficar, aberta no Excel, não vale mais nada)
        with contextlib.suppress(OSError):
            old.unlink(missing_ok=True)
    return True


def _waiting(folder: Path) -> str | None:
    """A planilha da última análise que ainda espera (``NEW_SHEET_FILE``), "" se ela não foi gravada, ou None: a ``SHEET_FILE`` vale."""
    try:
        waits = (folder / STALE_FILE).read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return None
    except OSError:
        return ""
    return None if waits and not (folder / NEW_SHEET_FILE).exists() else waits        # (ele apagou a nova: vale a outra)


def settle_sheet(folder: Path) -> str:
    """Põe a ``NEW_SHEET_FILE`` no lugar da planilha do vídeo -> "", ou por que a planilha da pasta não é a da última análise."""
    sheet, new = folder / SHEET_FILE, folder / NEW_SHEET_FILE
    waits = _waiting(folder)
    if waits is None:
        return ""
    if not waits:
        return f"a última análise da pasta {folder.name} não conseguiu gravar a {SHEET_FILE}. Rode a live de novo"
    try:
        if sheet.exists() and sheet.stat().st_mtime_ns > new.stat().st_mtime_ns:
            return (f"a {SHEET_FILE} da pasta {folder.name} foi salva depois da última análise, que está na {NEW_SHEET_FILE}. Passe para "
                    f"a nova o que você mudou e apague a {SHEET_FILE}; ou apague a {NEW_SHEET_FILE}, se a que vale é a outra")
        os.replace(new, sheet)
        (folder / STALE_FILE).unlink(missing_ok=True)
    except OSError:
        return (f"a {SHEET_FILE} da pasta {folder.name} ainda não é a da última análise, porque ela ou a {NEW_SHEET_FILE} está aberta no "
                "Excel. Feche o Excel e envie de novo: a nova entra no lugar sozinha")
    return ""


def sheet_paths(folder: Path) -> list[Path]:
    """As ``SHEET_FILE`` da pasta e das subpastas, com as novas que esperavam já no lugar; também a que falta, se a última análise não a
    gravou (``settle_sheet`` diz por quê). Vídeos do mesmo dia na ordem do caminho sem as subpastas do conjunto (<conjunto>_parte_N,
    0.17.16): pelo nome do vídeo, e não pela ordem em que ficaram prontos."""
    from .parts import without_part_folders

    late = [p.with_name(SHEET_FILE) for p in folder.glob(f"**/{STALE_FILE}") if settle_sheet(p.parent)]
    return sorted({*folder.glob(f"**/{SHEET_FILE}"), *late}, key=lambda p: (without_part_folders(p), p))


def current_sheet(folder: Path) -> Path | None:
    """A planilha da última análise do vídeo: a de sempre, ou a nova que ainda espera; None se ela não foi gravada."""
    waits = _waiting(folder)
    return folder / SHEET_FILE if waits is None else folder / waits if waits else None


COMBINED_SHEET_FILE = "planilha_geral.xlsx"


# Títulos de coluna (sem acento, minúsculos) -> campo. As planilhas de vídeo das
# versões antigas tinham outra ordem (Round | Mapa | Resultado | Adversário | Data
# | Observação | Gabarito): a leitura vai pelo título, não pela posição.
_FIELD_BY_TITLE = {"adversario": "opponent", "round": "round", "side": "side", "mapa": "map",
                   "resultado": "result", "data": "date", "placarfinal": "score", "observacao": "note",
                   "gabarito": "mark", "gabaritoplacar": "score_check",
                   "gabaritobans": "ban_check", "gabaritokills": "kill_check", "nome": "op_name",
                   "opkoropd": "op_kind", "gabaritoop": "op_check", "gabaritoobjetivo": "obj_check",
                   "conferirkills": "kill_doubt", "bomb": "bomb", "linkdoround": "link", "emduvida": "doubts"}
_OLD_ORDER = ("round", "map", "result", "opponent", "date", "note", "mark")


def _from_half_order(values: list[str]) -> list[str]:
    """Bans de uma planilha da 0.14.0 (ordem dos tempos) na ordem das colunas de agora.

    O lado em que começamos sai das próprias siglas: no tempo em que defendemos,
    os nossos bans são atacantes e os deles, defensores."""
    from .bans import MapBans

    defended, attacked = conferencia.votos_dos_bans(values)
    return MapBans(list(values), None if defended == attacked else defended > attacked).sheet_values()


def read_sheet(sheet: Path) -> list[SheetRow]:
    """Linhas de uma planilha de vídeo (planilha.xlsx), de qualquer versão do programa.

    As antigas: outra ordem de colunas, sem placar final (é calculado), sem a Side nem o link do
    round (ficam vazios) e, nas de 5 colunas, "NOT IN THE VOD" junto da letra no Resultado (vai para a
    Observação). A de antes da coluna "Em dúvida" (0.17.62) fica sem marca nenhuma (``doubts`` vazio)."""
    import datetime

    from .answers import _plain, read_tables, title_team

    tables = read_tables(sheet)
    table = tables[0]
    if not table:
        return []
    ban_titles = {_plain(t): f"ban:{i}" for i, t in enumerate(BAN_TITLES)}
    ban_titles.update({_plain(t): f"kill:{i}" for i, t in enumerate(KILL_TITLES)})
    ban_titles.update({_plain(t): f"obj:{i}" for i, t in enumerate(OBJ_TITLES)})
    ban_titles.update({_plain(t): f"pick:{i}" for i, t in enumerate(PICK_TITLES)})
    half_order = {_plain(t): f"ban:{i}" for i, t in enumerate(_HALF_ORDER_TITLES)}
    old_bans = any(_plain(c) in half_order for c in table[0])
    titles = [_FIELD_BY_TITLE.get(_plain(c)) or (half_order if old_bans else ban_titles).get(_plain(c))
              for c in table[0]]
    if not {"round", "map", "result"} <= set(titles):
        titles = list(_OLD_ORDER)
    out = []
    for raw in table[1:]:
        values = {f: "" for f in SheetRow._fields}
        bans = [""] * len(BAN_TITLES)
        kills: list = [""] * len(KILL_TITLES)
        obj: list = [""] * len(OBJ_TITLES)
        picks: list = [""] * len(PICK_TITLES)
        for field, cell in zip(titles, raw):
            if field and field.startswith("ban:"):
                bans[int(field[4:])] = cell.strip()
            elif field and field.startswith("obj:"):
                obj[int(field[4:])] = cell.strip()
            elif field and field.startswith("pick:"):
                picks[int(field[5:])] = _read_pick(cell.strip()) if cell.strip() else ""
            elif field and field.startswith("kill:"):
                value = cell.strip()
                kills[int(field[5:])] = int(float(value)) if re.fullmatch(r"\d+(\.0+)?", value) else value
            elif field:
                values[field] = cell.strip()
        if old_bans and any(bans):
            bans = _from_half_order(bans)
        if not values["round"].isdigit():
            continue
        iso, date = None, values["date"]
        if re.fullmatch(r"\d+(\.\d+)?", date):
            iso = (datetime.date(1899, 12, 30) + datetime.timedelta(days=int(float(date)))).isoformat()
        elif re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
            iso = date
        result, note = values["result"], values["note"]
        old = re.fullmatch(r"([WL?])\s+(.+)", result)
        if old:                                   # versão antiga: "L NOT IN THE VOD"
            result, note = old.group(1), "; ".join(x for x in (old.group(2), note) if x)
        # vídeos antigos também saem com o nome completo do time ("SR" -> "SHOPIFY")
        out.append(SheetRow(int(values["round"]), values["map"], result, title_team(values["opponent"]), iso, note,
                            values["mark"], bans=tuple(bans) if any(bans) else (), ban_check=values["ban_check"],
                            kills=tuple(kills) if any(v != "" for v in kills) else (),
                            kill_check=values["kill_check"], op_name=values["op_name"], op_kind=values["op_kind"],
                            op_check=values["op_check"], obj=tuple(obj) if any(obj) else (),
                            obj_check=values["obj_check"], side=values["side"],
                            score_check=values["score_check"], kill_doubt=values["kill_doubt"],
                            bomb=values["bomb"], link=values["link"],
                            picks=tuple(picks) if any(picks) else (), doubts=read_doubts(values["doubts"])))
    return with_scores(_with_moments(out, tables[1:]))


def _typed_clock(text: str) -> str:
    """O relógio de uma célula da aba. A hora que o analista digita no lugar de um "?" ("1:05") vira hora do Excel, uma fração do
    dia (1 hora e 5 minutos = 0,0451): volta a ser minutos e segundos."""
    if not re.fullmatch(r"0?\.\d+(?:[eE]-?\d+)?|\d(?:\.\d+)?[eE]-\d+", text):
        return text
    minutes, seconds = divmod(round(float(text) * 24 * 60), 60)
    return f"{minutes}:{seconds:02d}"


def _link_second(link: str) -> int | None:
    """O segundo do vídeo em que o link abre."""
    at = re.search(r"[?&]t=(\d+)s", link or "")
    return int(at.group(1)) if at else None


def _with_moments(rows: list[SheetRow], tables: list) -> list[SheetRow]:
    """As linhas de uma planilha de vídeo com os momentos da aba "Relógio das kills" dela (sem a aba, ficam como estão)."""
    from .answers import _plain, is_clock_tab

    table = next((t for t in tables if is_clock_tab(t)), None)
    if table is None:
        return rows
    kinds = {name: kind for kind, name in CLOCK_EVENTS.items()}
    # (pelo título: a planilha de antes da coluna "Opponent" tem uma coluna a menos)
    titles = {_plain(title): field for (title, _), field in zip(CLOCK_COLUMNS, ClockRow._fields)}
    fields_of = [titles.get(_plain(c)) for c in table[0]]
    found: dict[tuple[str, str], list[tuple[Moment, tuple]]] = {}
    for raw in table[1:]:
        values = dict.fromkeys(ClockRow._fields, "")
        values |= {name: c.strip() for name, c in zip(fields_of, raw) if name}
        row = ClockRow(**values)
        if row.event in kinds:
            at = _link_second(row.link)
            moment = Moment(row.who, kinds[row.event], _typed_clock(row.clock), at + LINK_BEFORE_S if at is not None else None,
                            row.link, row.opponent_nick)
            found.setdefault((row.map, row.round), []).append((moment, (row.side, row.result)))
    out = []
    for i, row in enumerate(rows):
        key = (row.map, str(row.round))
        mine = found.get(key, []) if row.kills else []
        after = next((r for r in rows[i + 1:] if (r.map, str(r.round)) == key and r.kills), None)
        if after is not None:
            # o mapa jogado duas vezes no vídeo: cada round fica com os seus, na ordem (um por kill e por morte, e o plant; o
            # plant que vem depois da última kill pode já ser o que abre o round do outro jogo)
            starts = _link_second(after.link)
            sides = (row.side, row.result), (after.side, after.result)
            blind = DOUBT in row.kills[::2]          # (kills "?": não se sabe quantas linhas são deste jogo)

            def next_game(moment: Moment, side: tuple) -> bool:
                if starts is not None and moment.t is not None:
                    return moment.t - LINK_BEFORE_S >= starts
                return side == sides[1] != sides[0]

            n = sum(k for k in row.kills[::2] if isinstance(k, int)) + sum(d == "TRUE" for d in row.kills[1::2])
            end = 0
            while end < len(mine):
                kind = mine[end][0].kind
                if kind == UNREAD:                   # (o aviso é a primeira linha do round dele)
                    if end or not blind:
                        break
                elif (blind or n <= 0) and (not blind and kind != PLANT or next_game(*mine[end])):
                    break
                n -= kind in (KILL, DEATH)
                end += 1
            mine, found[key] = mine[:end], mine[end:]
        out.append(row._replace(moments=tuple(m for m, _ in mine)) if mine else row)
    return out


def _settled(doubts, mark: str) -> tuple:
    """As marcas do round (``SheetRow.doubts``) sem a do que o analista deu para a live: deixou de ser dúvida."""
    return tuple(m for m in doubts if m != mark)


def with_round_fixes(rows: list[SheetRow], folder_or_id: str | None) -> list[SheetRow]:
    """As linhas de UM vídeo com os rounds de resultado fixado pelo analista para a live
    (``video.ROUND_FIXES``): para a planilha geral ficar certa também com a análise feita antes
    de a live entrar na lista. A letra é trocada e o placar final do mapa, refeito; o Gabarito
    desse round e o Gabarito placar desse mapa, que conferiam a letra antiga, ficam em branco
    (a conferência com a planilha de gabaritos, quando há, preenche de novo). A marca de W/L em dúvida
    (``SheetRow.doubts``) sai com a letra antiga."""
    fixes = round_fixes(folder_or_id)
    if not any(fixes.get((r.map, r.round), r.result) != r.result for r in rows):
        return rows
    out: list[SheetRow] = []
    for group in _map_groups(rows):
        hits = [fixes.get((r.map, r.round), r.result) != r.result for r in group]
        group = [r._replace(result=fixes[(r.map, r.round)], mark="", doubts=_settled(r.doubts, conferencia.RESULT))
                 if hit else r for r, hit in zip(group, hits)]
        if any(hits):
            group[-1] = group[-1]._replace(score_check="")
        out += group
    return with_scores(out)


def with_opening_fixes(rows: list[SheetRow], folder_or_id: str | None) -> list[SheetRow]:
    """As linhas de UM vídeo com o primeiro duelo dado pelo analista (``video.OPENING_FIXES``), como em
    ``with_round_fixes``. Só na linha com os kills lidos."""
    fixes = opening_fixes(folder_or_id)
    out = []
    for r in rows:
        duel = fixes.get((r.map, r.round))
        if duel and r.kills and (r.op_name, r.op_kind) != duel:
            r = r._replace(op_name=duel[0], op_kind=duel[1], op_check="")
        out.append(r)
    return out


def with_kill_fixes(rows: list[SheetRow], folder_or_id: str | None) -> list[SheetRow]:
    """As linhas de UM vídeo com as kills dadas pelo analista (``video.KILL_FIXES``), como em ``with_round_fixes``: as mortes
    ficam, e saem a dúvida da conta (o aviso e a marca de ``SheetRow.doubts``) e a marca que conferia as kills de antes. Só
    na linha com os kills lidos."""
    fixes = kill_fixes(folder_or_id)
    out = []
    for r in rows:
        given = fixes.get((r.map, r.round))
        if given and r.kills:
            # (Kills e Died de cada jogador, alternados: ``KILL_TITLES``)
            kills = tuple(given.get(who, 0) if what == 0 else r.kills[2 * i + what]
                          for i, who in enumerate(KILL_NAMES) for what in (0, 1))
            if kills != tuple(r.kills):
                r = r._replace(kills=kills, kill_check="", kill_doubt="", doubts=_settled(r.doubts, conferencia.KILLS))
        out.append(r)
    return out


def with_objective_fixes(rows: list[SheetRow], folder_or_id: str | None) -> list[SheetRow]:
    """As linhas de UM vídeo com quem plantou ou desativou dado pelo analista (``video.OBJECTIVE_FIXES``), como em
    ``with_round_fixes``. Só na linha em que o Objetivo saiu "?"."""
    fixes = objective_fixes(folder_or_id)
    out = []
    for r in rows:
        who = fixes.get((r.map, r.round))
        if who and "?" in r.obj:
            r = r._replace(obj=tuple("TRUE" if name == who else "FALSE" for name in KILL_NAMES), obj_check="",
                           doubts=_settled(r.doubts, conferencia.OBJ))
        out.append(r)
    return out


def video_lookup(rows: list[SheetRow], *sheets) -> dict:
    """O adversário de cada mapa das linhas de UM vídeo quando o do título não está na planilha
    (``answers.video_opponents``, como na conferência depois da análise); vazio, procura pelo do título.
    ``sheets``: as listas do W/L, dos bans e placar, dos kills e as partidas listadas."""
    from .answers import video_opponents

    if not rows:
        return {}
    first = rows[0]
    return video_opponents([r.map for r in rows], first.date, first.opponent, *sheets)[0]


def _looked_up(row: SheetRow, lookup: dict | None) -> tuple[str, bool]:
    """O adversário com que a partida da linha procura o gabarito e se a procura fica só no dia do vídeo:
    o do ``lookup`` (só no dia) ou o da linha (como sempre)."""
    from .answers import canonical_map

    key = canonical_map(row.map) if row.map else ""
    if key and key in (lookup or {}):
        return lookup[key], True
    return row.opponent, False


def with_marks(rows: list[SheetRow], keys: list, lookup: dict | None = None) -> list[SheetRow]:
    """Refaz a coluna Gabarito das linhas de UM vídeo com a planilha de gabaritos.

    Cada partida (linhas seguidas com o mesmo mapa) procura o gabarito do mesmo
    jeito que a conferência depois da análise: mapa + adversário + data. As
    partidas ficam na ordem da planilha de gabaritos. ``lookup``: o adversário de cada mapa quando o
    do título não está na planilha (``video_opponents``)."""
    from .answers import find_key, in_answer_key_order, round_marks

    groups, found = [], []
    for group in _map_groups(rows):
        key, _ = find_key(keys, group[0].map, group[0].date, *_looked_up(group[0], lookup))
        marks = round_marks(key, [r.result for r in group])
        groups.append([r._replace(mark=mark) for r, mark in zip(group, marks)])
        found.append(key)
    return [r for group in in_answer_key_order(groups, found) for r in group]


def with_ban_marks(rows: list[SheetRow], ban_keys: list, lookup: dict | None = None) -> list[SheetRow]:
    """Refaz as colunas "Gabarito bans" e "Gabarito placar" das linhas de UM vídeo com a planilha
    de gabarito dos bans e do placar final (cada partida procura o gabarito pelo mapa +
    adversário + data, como na conferência)."""
    from .answers import ban_marks, find_map_keys, score_mark

    out: list[SheetRow] = []
    for group in _map_groups(rows):
        key, _, score_key, _ = find_map_keys(ban_keys, group[0].map, group[0].date, *_looked_up(group[0], lookup))
        text = ban_marks(key, group[-1].bans)[0]
        score = score_mark(score_key, [r.result for r in group])
        last = len(group) - 1
        out += [r._replace(ban_check=text if i == last else "", score_check=score if i == last else "")
                for i, r in enumerate(group)]
    return out


def with_kill_marks(rows: list[SheetRow], kill_keys: list, keys: list | None = None,
                    ban_keys: list | None = None, lookup: dict | None = None) -> list[SheetRow]:
    """Refaz as colunas "Gabarito kills", "Gabarito OP" e "Gabarito objetivo" das linhas de UM
    vídeo com a planilha de gabarito dos kills (cada partida procura o gabarito pelo mapa +
    adversário + data). ``keys``/``ban_keys``: as outras partes da planilha, para saber se o mapa
    está nela (sem ele em parte nenhuma, o Objetivo fica em branco, como na conferência)."""
    from .answers import find_key, in_answer_key, kill_marks, objective_marks

    out: list[SheetRow] = []
    for group in _map_groups(rows):
        opponent, exact = _looked_up(group[0], lookup)
        key, _ = find_key(kill_keys, group[0].map, group[0].date, opponent, exact)
        ours = {}
        for n, r in enumerate(group, start=1):
            if not r.kills or "?" in r.kills:          # (o "?": o feed não foi lido no round)
                ours[n] = None
                continue
            kills = {who: int(r.kills[2 * i] or 0) for i, who in enumerate(KILL_NAMES)}
            died = {who for i, who in enumerate(KILL_NAMES) if str(r.kills[2 * i + 1]).upper() == "TRUE"}
            ours[n] = (kills, died, (r.op_name, r.op_kind) if r.op_kind else None)
        # (como na conferência depois da análise: os rounds fora do vídeo ficam de fora, e o
        # Objetivo é conferido sempre que o mapa está na planilha, sem a partida nos kills = ninguém)
        skip = {n for n, r in enumerate(group, start=1) if NOT_IN_VOD in (r.note or "")}
        kill_col, op_col, _ = kill_marks(key, ours, skip)
        obj_col = {}
        if in_answer_key(group[0].map, group[0].date, opponent, keys, ban_keys, kill_keys, same_day=exact):
            obj_col = objective_marks(key, {n: row_objective(r) for n, r in enumerate(group, start=1)}, skip)[0]
        out += [r._replace(kill_check=kill_col.get(n, ""), op_check=op_col.get(n, ""), obj_check=obj_col.get(n, ""))
                for n, r in enumerate(group, start=1)]
    return out


def row_objective(row: SheetRow) -> tuple | None:
    """O Objetivo de uma linha da planilha, como em ``killfeed.RoundKills.objective``: () ninguém,
    (jogador, "") o da coluna com TRUE, (None, "") o "?" (sem dono), None se não foi lido. A
    planilha não guarda se foi plant ou desativação."""
    if not row.obj:
        return None
    if "?" in row.obj:
        return (None, "")
    who = [name for name, value in zip(KILL_NAMES, row.obj) if str(value).upper() == "TRUE"]
    return (who[0], "") if who else ()


def video_sheets(results_dir: Path) -> list[Path]:
    """As planilhas de vídeo da pasta (e dos conjuntos dentro dela), a da última análise de cada um."""
    return [now for p in sheet_paths(results_dir) if (now := current_sheet(p.parent)) is not None]


def up_to_date(rows: list[SheetRow], folder_or_id: str | None) -> list[SheetRow]:
    """As linhas da planilha de UM vídeo (``read_sheet``) com o que mudou depois da análise dele: os nomes de hoje e o que o
    analista deu para a live (data, adversário, rounds, primeiro duelo, kills e objetivo)."""
    # planilha de vídeo feita antes da 0.17.11: "Nighthaven Labs" vira "Labs" também
    rows = [r._replace(map=sheet_map_name(r.map)) for r in rows]
    fixed = fixed_date(folder_or_id)
    if fixed:
        # live do Japão (ou com a data do título errada) analisada antes da lista: vale a da lista
        rows = [r._replace(date=fixed) for r in rows]
    opponent = fixed_opponent(folder_or_id)
    if opponent:
        # live com o adversário errado no título analisada antes da lista: vale o da lista
        rows = [r._replace(opponent=opponent_name(opponent)) for r in rows]
    if any(_VS_RE.search(r.opponent or "") or re.match(r"tryouts?\b", r.opponent or "", re.I) for r in rows):
        # analisada antes da 0.17.29 com "vs" no meio do título ("Tryout ... vs G2") ou com o
        # título sem adversário ("Tryout Kason/Hotancold and Vivas 05/05"): o adversário de agora
        rows = [r._replace(opponent=opponent_name(r.opponent)) for r in rows]
    # round de resultado (ou de primeiro duelo, de kills, ou de quem fez o objetivo) fixado pelo analista, na análise
    # feita antes da lista
    for fix in (with_round_fixes, with_opening_fixes, with_kill_fixes, with_objective_fixes):
        rows = fix(rows, folder_or_id)
    return rows


def by_date(videos: list[list[SheetRow]]) -> list[SheetRow]:
    """As linhas de todos os vídeos, do dia mais antigo para o mais novo; o vídeo sem data fica no fim."""
    found = [((row.date is None, row.date or "", n_video, n_row), row)
             for n_video, rows in enumerate(videos) for n_row, row in enumerate(rows)]
    return [r for _, r in sorted(found, key=lambda x: x[0])]


def combined_rows(results_dir: Path, keys: list | None = None, ban_keys: list | None = None,
                  kill_keys: list | None = None, listed: list | None = None) -> list[SheetRow]:
    """Todas as planilhas de vídeo da pasta (e dos conjuntos dentro dela), da data mais antiga para a mais nova.

    Mesmo dia: um vídeo depois do outro (cada vídeo com seus mapas e rounds na ordem).
    Vídeo sem data (arquivo do computador) fica no fim. Com ``keys`` (planilha de
    gabaritos), a coluna Gabarito é refeita para todos os vídeos, até os antigos;
    com ``ban_keys`` (planilha de gabarito dos bans e do placar final), as colunas
    Gabarito bans e Gabarito placar."""
    videos = []
    for sheet in video_sheets(results_dir):
        try:
            rows = read_sheet(sheet)
        except Exception:  # noqa: BLE001 - planilha corrompida/aberta: fica de fora desta vez
            continue
        rows = up_to_date(rows, sheet.parent.name)
        lookup = video_lookup(rows, keys, ban_keys, kill_keys, listed)
        if ban_keys is not None:
            rows = with_ban_marks(rows, ban_keys, lookup)
        if kill_keys is not None:
            rows = with_kill_marks(rows, kill_keys, keys, ban_keys, lookup)
        if keys is not None:
            rows = with_marks(rows, keys, lookup)
        videos.append(rows)
    return by_date(videos)


def combined_tsv(results_dir: Path, keys: list | None = None, ban_keys: list | None = None,
                 kill_keys: list | None = None, listed: list | None = None) -> str:
    return _tsv(combined_rows(results_dir, keys, ban_keys, kill_keys, listed))


def write_combined_sheet(results_dir: Path, keys: list | None = None, ban_keys: list | None = None,
                         kill_keys: list | None = None, listed: list | None = None) -> Path | None:
    """Refaz a planilha geral (todos os vídeos, por data). None se não deu (ex.: aberta no Excel).
    ``listed``: todas as partidas das planilhas de gabarito (``answers.listed_rows``)."""
    rows = combined_rows(results_dir, keys, ban_keys, kill_keys, listed)
    if not rows:
        return None
    path = results_dir / COMBINED_SHEET_FILE
    try:
        _write_xlsx(rows, path)
    except OSError:
        return None
    return path


def map_ends(rows: list[SheetRow]) -> set[int]:
    """Índices das linhas que fecham uma partida (o round seguinte é de outro mapa,
    outro vídeo, ou recomeça a contagem)."""
    ends = set()
    for i, row in enumerate(rows):
        nxt = rows[i + 1] if i + 1 < len(rows) else None
        if (nxt is None or nxt.round <= row.round
                or (nxt.map, nxt.opponent, nxt.date) != (row.map, row.opponent, row.date)):
            ends.add(i)
    return ends


# Formatos de célula (cellXfs): 0 normal, 1 título, 2 data, 3 ACERTOU, 4 ERROU,
# 5 placar final e bans (centralizado), 6 ban ou placar final errado (vermelho, centralizado);
# os mesmos com a borda grossa embaixo: + BORDERED.
_FORMATS = (('0', '0', ''), ('0', '1', ' applyFont="1"'), ('164', '0', ' applyNumberFormat="1"'),
            ('0', '2', ' applyFont="1"'), ('0', '3', ' applyFont="1"'), ('0', '1', ' applyFont="1"'),
            ('0', '3', ' applyFont="1"'),
            # 7 e 8 (0.17.12): o "CONFERIR" do Objetivo em amarelo (``answers.WARN``), e a célula dele
            ('0', '4', ' applyFont="1"'), ('0', '4', ' applyFont="1"'),
            # 9: o link de clicar (azul, sublinhado)
            ('0', '5', ' applyFont="1"'))
BORDERED = len(_FORMATS)
_CENTERED = (5, 6, 8)


def _cell_formats(border: int) -> str:
    out = []
    for n, (num, font, extra) in enumerate(_FORMATS):
        attrs = f'numFmtId="{num}" fontId="{font}" fillId="0" borderId="{border}" xfId="0"{extra}'
        attrs += ' applyBorder="1"' if border else ""
        if n in _CENTERED:
            out.append(f'<xf {attrs} applyAlignment="1"><alignment horizontal="center"/></xf>')
        else:
            out.append(f'<xf {attrs}/>')
    return "".join(out)


def _cell(ref: str, value, style: int = 0) -> str:
    from xml.sax.saxutils import escape

    if value is None or value == "":
        return ""
    s = f' s="{style}"' if style else ""
    if isinstance(value, int):
        return f'<c r="{ref}"{s}><v>{value}</v></c>'
    return f'<c r="{ref}" t="inlineStr"{s}><is><t xml:space="preserve">{escape(str(value))}</t></is></c>'


def _date_cell(ref: str, iso: str | None, edge: int = 0) -> str:
    import datetime

    if not iso:
        return ""
    # data de verdade no Excel (dá para ordenar/filtrar): dias desde 30/12/1899
    serial = (datetime.date.fromisoformat(iso) - datetime.date(1899, 12, 30)).days
    return _cell(ref, serial, 2 + edge)


_XML_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_XML_RELS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
MAX_LINKS = 65_000        # (o Excel aceita 65.530 links por aba)


def _sheet_xml(rows: list[str], widths: list[int], after: str = "") -> str:
    """Uma aba: as linhas (já em XML) com a de cima fixa e a largura de cada coluna; ``after``: o que vem depois das linhas."""
    cols = "".join(f'<col min="{n}" max="{n}" width="{w}" customWidth="1"/>' for n, w in enumerate(widths, start=1))
    return (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<worksheet xmlns="{_XML_MAIN}">'
            '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" '
            'state="frozen"/></sheetView></sheetViews>'
            f'<cols>{cols}</cols><sheetData>{"".join(rows)}</sheetData>{after}</worksheet>')


def _links_xml(cells: list[tuple[str, str]]) -> str:
    """O pedaço da aba que faz de cada célula (referência, link) um link de clicar: no Excel, o texto sozinho não é."""
    from xml.sax.saxutils import quoteattr

    cells = [(ref, url) for ref, url in cells if url.startswith("https://")][:MAX_LINKS]
    if not cells:
        return ""
    return (f'<hyperlinks xmlns:r="{_XML_RELS}">' + "".join(
        f'<hyperlink ref="{ref}" r:id="rId{n}" display={quoteattr(url)}/>' for n, (ref, url) in enumerate(cells, start=1))
        + "</hyperlinks>")


def _write_xlsx(data: list[SheetRow], path: Path, last: tuple | None = None) -> None:
    """A planilha de resultados: a aba dos rounds e, com algum round de kills lidos, a "Relógio das kills". ``last``: mais uma
    aba, no fim (a "Alertas", só na planilha de um vídeo)."""
    tabs = [(FIRST_TAB, _rounds_tab(data), None)]
    try:
        clock = clock_rows(data)
        if clock:
            tabs.append(_clock_tab(clock))
    except Exception:      # noqa: BLE001 - um erro na 2ª aba não pode deixar o analista sem a planilha
        pass
    _save_xlsx(tabs + ([last] if last is not None else []), path)


ALERTS_TAB = "Alertas"
ALERTS_COLUMNS = (("Mapa", 20), ("Round", 8), ("O que olhar", 44), ("Por quê", 110), ("Link", 52))


def _verdict_tab(veredito) -> tuple[str, str, None]:
    """(nome, conteúdo, sem filtro) da aba "Alertas" (0.17.66): no alto, o veredito da live e o que não foi conferido; embaixo,
    um round por linha, com o link no ponto do vídeo. É a lista da janela, como a análise a deixou (o "Já vi" não mexe nela)."""
    letters = [_column_letter(n) for n in range(len(ALERTS_COLUMNS))]
    # verde com nada para olhar, vermelho com algo (a de cima fica fixa, como nas outras abas)
    top = [(veredito.titulo(), 3 if veredito.pode() else 4)]
    top += [(text, 0) for text in (veredito.nao_conferido(), *veredito.avisos) if text]
    out = [f'<row r="{n}">{_cell(f"A{n}", text, style)}</row>' for n, (text, style) in enumerate(top, start=1)]
    links, n = [], len(top) + 1
    if veredito.olhar:
        n += 1                               # (uma linha em branco entre o veredito e a lista)
        out.append(f'<row r="{n}">{"".join(_cell(f"{c}{n}", title, 1) for c, (title, _) in zip(letters, ALERTS_COLUMNS))}</row>')
        for o in veredito.olhar:
            n += 1
            values = (o.mapa_nome, o.round or "todos", ", ".join(o.o_que), " ".join(o.porque), o.quando)
            styles = (0, 5, 0, 0, 9 if o.link else 0)
            out.append(f'<row r="{n}">{"".join(_cell(f"{c}{n}", x, s) for c, x, s in zip(letters, values, styles))}</row>')
            links.append((f"{letters[-1]}{n}", o.link))
    return ALERTS_TAB, _sheet_xml(out, [w for _, w in ALERTS_COLUMNS], _links_xml(links)), None


def write_clock_sheet(rows: list[SheetRow], path: Path) -> None:
    """Uma planilha só com a aba "Relógio das kills" das linhas (as de um vídeo ou as de um conjunto, ``combined_rows``)."""
    _save_xlsx([_clock_tab(clock_rows(rows))], path)


def _clock_tab(rows: list[ClockRow]) -> tuple[str, str, str]:
    """(nome, conteúdo, a área do filtro) da aba "Relógio das kills": o "?" em laranja, borda grossa entre os mapas."""
    letters = [_column_letter(n) for n in range(len(CLOCK_COLUMNS))]
    out = [f'<row r="1">{"".join(_cell(c + "1", title, 1) for c, (title, _) in zip(letters, CLOCK_COLUMNS))}</row>']
    for i, row in enumerate(rows, start=2):
        after = rows[i - 1] if i - 1 < len(rows) else None
        last = after is None or after.round < row.round or after[:3] != row[:3]
        edge = BORDERED if last else 0
        cells = []
        for c, field, value in zip(letters, ClockRow._fields, row):
            ref = f"{c}{i}"
            if field == "date":
                text = _date_cell(ref, value, edge)
            elif field in ("clock", "who", "opponent_nick") and value == DOUBT:
                text = _cell(ref, value, 8 + edge)
            else:
                text = _cell(ref, value, (5 if field == "clock" else 9 if field == "link" and value else 0) + edge)
            cells.append(text or (f'<c r="{ref}" s="{edge}"/>' if edge else ""))
        out.append(f'<row r="{i}">{"".join(cells)}</row>')
    area = f"A1:{letters[-1]}{len(rows) + 1}"
    links = _links_xml([(f"{letters[-1]}{i}", row.link) for i, row in enumerate(rows, start=2)])
    return CLOCK_TAB, _sheet_xml(out, [w for _, w in CLOCK_COLUMNS], f'<autoFilter ref="{area}"/>' + links), area


def _rounds_tab(data: list[SheetRow]) -> str:
    """A aba dos rounds: uma linha por round, colunas em SHEET_COLUMNS (data como data do Excel; ACERTOU verde, ERROU vermelho)."""
    from .answers import WARN, ban_wrong_columns, kill_wrong_columns, objective_wrong_columns

    mark_style = {"ACERTOU": 3, "ERROU": 4, WARN: 7}
    letters = [_column_letter(n) for n in range(len(SHEET_COLUMNS))]
    ends = map_ends(data)
    rows = [f'<row r="1">{"".join(_cell(c + "1", title, 1) for c, (title, _, _) in zip(letters, SHEET_COLUMNS))}</row>']
    for i, row in enumerate(data, start=2):
        # última linha da partida: borda grossa embaixo, na linha inteira (estilos + BORDERED)
        edge = BORDERED if i - 2 in ends else 0
        wrong = ban_wrong_columns(row.ban_check)
        kills_wrong = kill_wrong_columns(row.kill_check)
        objs_wrong = objective_wrong_columns(row.obj_check)
        objs_warn = objective_wrong_columns(row.obj_check, WARN)
        cells = []
        for c, (_, field, _) in zip(letters, SHEET_COLUMNS):
            value = _value(row, field)
            ref = f"{c}{i}"
            if field == "date":
                text = _date_cell(ref, value, edge)
            elif field in ("mark", "score_check", "ban_check", "kill_check", "op_check", "obj_check"):
                text = _cell(ref, value, mark_style.get(str(value).split(":")[0], 0) + edge)
            elif field.startswith("ban:"):
                text = _cell(ref, value, (6 if int(field[4:]) in wrong else 5) + edge)
            elif field.startswith("kill:"):
                text = _cell(ref, value, (6 if KILL_TITLES[int(field[5:])] in kills_wrong else 5) + edge)
            elif field.startswith("obj:"):
                # errado: a coluna de quem o gabarito diz outra coisa; ou o "?" que o gabarito não tem
                bad = OBJ_TITLES[int(field[4:])] in objs_wrong or (value == "?" and "?" in objs_wrong)
                # para conferir (amarelo): o plant ou a desativação que o gabarito não tem no round
                warn = OBJ_TITLES[int(field[4:])] in objs_warn or (value == "?" and "?" in objs_warn)
                text = _cell(ref, value, (6 if bad else 8 if warn else 5) + edge)
            elif field in ("op_name", "op_kind"):
                text = _cell(ref, value, (6 if row.op_check == "ERROU" else 5) + edge)
            elif field == "kill_doubt":
                text = _cell(ref, value, 4 + edge)       # o aviso em vermelho, como o ERROU
            elif field == "score":
                # (placar que não bate com o do gabarito: vermelho, como o ban errado)
                text = _cell(ref, value, (6 if row.score_check.split(":")[0] == "ERROU" else 5) + edge)
            else:
                text = _cell(ref, value, edge)
            cells.append(text or (f'<c r="{ref}" s="{edge}"/>' if edge else ""))
        rows.append(f'<row r="{i}">{"".join(cells)}</row>')
    return _sheet_xml(rows, [w for _, _, w in SHEET_COLUMNS])


def _link_rels(content: str) -> str | None:
    """O arquivo que diz para onde vai cada link de uma aba (``_links_xml``); None na aba sem nenhum."""
    found = re.findall(r'<hyperlink ref="[A-Z]+\d+" r:id="(rId\d+)" display="([^"]*)"/>', content)
    if not found:
        return None
    kind = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink"
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + "".join(f'<Relationship Id="{id_}" Type="{kind}" Target="{url}" TargetMode="External"/>' for id_, url in found)
            + "</Relationships>")


def _save_xlsx(tabs: list[tuple[str, str, str | None]], path: Path) -> None:
    """Grava o .xlsx com as abas (nome, conteúdo da aba, área do filtro ou None), sem biblioteca extra."""
    import zipfile
    from xml.sax.saxutils import escape

    main = _XML_MAIN
    rel = _XML_RELS
    pkg = "http://schemas.openxmlformats.org/package/2006/relationships"
    sheets = "".join(f'<sheet name="{escape(name)}" sheetId="{n}" r:id="rId{n}"/>'
                     for n, (name, _, _) in enumerate(tabs, start=1))
    # (o filtro da linha de cima precisa também do nome escondido dele, como o Excel grava)
    area = lambda name, ref: "'" + name + "'!" + re.sub(r"([A-Z]+)(\d+)", r"$\1$\2", ref)
    filters = "".join(f'<definedName name="_xlnm._FilterDatabase" localSheetId="{n}" hidden="1">{escape(area(name, ref))}'
                      '</definedName>' for n, (name, _, ref) in enumerate(tabs) if ref)
    last = len(tabs)
    files = {
        "[Content_Types].xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            + "".join(f'<Override PartName="/xl/worksheets/sheet{n}.xml" '
                      'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                      for n in range(1, last + 1)) +
            '<Override PartName="/xl/styles.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            '</Types>'),
        "_rels/.rels": (
            f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="{pkg}">'
            f'<Relationship Id="rId1" Type="{rel}/officeDocument" Target="xl/workbook.xml"/></Relationships>'),
        "xl/workbook.xml": (
            f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<workbook xmlns="{main}" xmlns:r="{rel}">'
            f'<sheets>{sheets}</sheets>{f"<definedNames>{filters}</definedNames>" if filters else ""}</workbook>'),
        "xl/_rels/workbook.xml.rels": (
            f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="{pkg}">'
            + "".join(f'<Relationship Id="rId{n}" Type="{rel}/worksheet" Target="worksheets/sheet{n}.xml"/>'
                      for n in range(1, last + 1)) +
            f'<Relationship Id="rId{last + 1}" Type="{rel}/styles" Target="styles.xml"/></Relationships>'),
        "xl/styles.xml": (
            f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<styleSheet xmlns="{main}">'
            '<numFmts count="1"><numFmt numFmtId="164" formatCode="yyyy\\-mm\\-dd"/></numFmts>'
            '<fonts count="6"><font><sz val="11"/><name val="Calibri"/></font>'
            '<font><b/><sz val="11"/><name val="Calibri"/></font>'
            '<font><b/><sz val="11"/><color rgb="FF1F9D55"/><name val="Calibri"/></font>'
            '<font><b/><sz val="11"/><color rgb="FFD64545"/><name val="Calibri"/></font>'
            '<font><b/><sz val="11"/><color rgb="FFE07000"/><name val="Calibri"/></font>'
            '<font><u/><sz val="11"/><color rgb="FF0563C1"/><name val="Calibri"/></font></fonts>'
            '<fills count="2"><fill><patternFill patternType="none"/></fill>'
            '<fill><patternFill patternType="gray125"/></fill></fills>'
            '<borders count="2"><border><left/><right/><top/><bottom/><diagonal/></border>'
            '<border><left/><right/><top/><bottom style="thick"><color rgb="FF000000"/></bottom><diagonal/></border>'
            '</borders>'
            '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
            f'<cellXfs count="{2 * BORDERED}">{_cell_formats(0)}{_cell_formats(1)}</cellXfs>'
            '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
            '</styleSheet>'),
        **{f"xl/worksheets/sheet{n}.xml": content for n, (_, content, _) in enumerate(tabs, start=1)},
        **{f"xl/worksheets/_rels/sheet{n}.xml.rels": rels for n, (_, content, _) in enumerate(tabs, start=1)
           if (rels := _link_rels(content)) is not None},
    }
    tmp = path.with_suffix(".tmp")
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
            for name, content in files.items():
                zf.writestr(name, content)
        tmp.replace(path)
    except OSError:              # a planilha aberta no Excel, ou o disco cheio: não sobra um pedaço na pasta
        with contextlib.suppress(OSError):
            tmp.unlink(missing_ok=True)
        raise


def sheet_text(match: MatchMap) -> str:
    """Coluna do mapa para colar na planilha (uma linha por round): o botão "Copiar W/L"."""
    return "\n".join(sheet_value(ev) for ev in match.rounds)


# Botões de copiar de cada mapa, na janela: as colunas da planilha.xlsx desse mapa, uma linha
# por round (como na planilha), para colar a partir da linha do round 1.
def date_tsv(match: MatchMap, source: VideoSource | None) -> str:
    """"Copiar data": a coluna Data (AAAA-MM-DD) em cada round do mapa; vazio sem data."""
    date = date_text(source.date if source else None)
    return "\n".join(date for _ in match.rounds) if date else ""


def opening_tsv(match: MatchMap) -> str:
    """"Copiar OPK/OPD": as colunas OPK OR OPD e Nome (o primeiro duelo) de cada round do mapa,
    nessa ordem, como na planilha (e na do analista); vazias onde o kill feed não foi lido."""
    return "\n".join("\t".join("" if v is None else str(v) for v in ordered(row, OP_COLUMNS[:2]))
                     for row in sheet_rows([match], alerts=[]))


def killfeed_tsv(match: MatchMap) -> str:
    """"Copiar Killfeed / objetivos": as colunas de kills da planilha (``KILL_COLUMNS``: Kills, Died
    e Objetivo de cada jogador, de X a AL) de cada round do mapa, com os mesmos valores (vazias
    onde não lido)."""
    return "\n".join("\t".join("" if v is None else str(v) for v in ordered(row, KILL_COLUMNS))
                     for row in sheet_rows([match], alerts=[]))


def needs_review(ev: RoundEvent) -> bool:
    """'?', conflito explícito, remake, ou observação que o placar não confirmou. A conta mora na ``conferencia``
    (``a_conferir``): é o mesmo round que ela avisa para conferir."""
    return conferencia.a_conferir(ev)


def cause_text(ev: RoundEvent) -> str:
    """Como o round acabou e o nosso lado nele, pelo placar (TAB): "ATK  objetivo: plantamos e
    eles desativaram  (9 de 9 placares)"."""
    votes = f"  ({ev.cause_votes[0]} de {ev.cause_votes[1]} placares)" if ev.cause else ""
    # o voto fraco (``cause.for_decision``) aparece, mas não entra nas mortes nem no Objetivo
    weak = [what for what, flag in (("ícone", ev.cause and ev.cause_weak), ("lado", ev.side and ev.side_weak)) if flag]
    if weak:
        votes += f"  [{' e '.join(weak)} com voto fraco: {'não decidem' if len(weak) > 1 else 'não decide'}]"
    # (no round de resultado fixado pelo analista, a causa é a do que o vídeo mostrou)
    return f"{ev.side or '?':<3}  {describe_cause(ev.fixed_from or ev.result, ev.cause, ev.side)}{votes}"


def cause_lines(match: MatchMap) -> list[str]:
    """Bloco do resultado.txt com a causa e o lado de cada round; vazio se o placar não deu nenhum dos dois."""
    if not any(ev.cause or ev.side for ev in match.rounds):
        return []
    return (["Como cada round acabou (ícone da linha do tempo do placar/TAB; ATK/DEF = nosso lado no round):"]
            + [f"  round {ev.round_no}: {ev.fixed_from or ev.result}  {cause_text(ev)}"
               + (f"  [{fixed_note(ev.result, ev.fixed_from)}]" if ev.fixed_from else "") for ev in match.rounds])


def clock_lines(match: MatchMap, source: VideoSource | None = None, starts: dict | None = None) -> list[str]:
    """O bloco "Relógio das kills" do mapa no resultado.txt: em cada round, uma linha por kill, por morte e pelo plant, no
    formato do analista ("Spiritz matou Kyno.DZ 2:20"), com o link do vídeo nessa hora; ``starts``: os do começo de cada round
    (``inicio_round.map_links``), para a linha sem hora."""
    lines = ["Relógio das kills (o que o relógio do round marcava; \"plant +0:12\" = 12 s depois do plant; ? = não deu para saber):"]
    try:
        wide = max([26, *(len(m.text()) for ev in match.rounds for m in round_fields(ev) if m.kind != UNREAD)])
    except Exception:                # noqa: BLE001 - o round com erro diz isso na linha dele, aqui embaixo
        wide = 26
    for i, ev in enumerate(match.rounds):
        start = (starts or {}).get((match.number, i + 1)) or ""
        try:
            found = [f"    {m.text():<{wide}}  {moment_link(source, m, start)}".rstrip() for m in round_fields(ev)]
        except Exception as exc:      # noqa: BLE001 - é só mais um campo: o resto do arquivo é gravado, e o erro fica dito nele
            found = [f"    erro do programa ({type(exc).__name__}: {exc})"]
        if found:
            lines += [f"  round {ev.round_no}:", *found]
    return lines if len(lines) > 1 else []


def _clock_html(source: VideoSource, ev: RoundEvent, start: str = "") -> str:
    """A célula "Relógio das kills" do round no relatório: uma linha por momento, com o link do vídeo uns segundos antes (na
    que não tem hora, ``start``, o do começo do round)."""
    out = []
    try:
        for m in round_fields(ev):
            link = moment_link(source, m, start)
            text = html.escape(m.text())
            out.append(f"<a href='{html.escape(link)}'>{text}</a>" if link else text)
    except Exception as exc:      # noqa: BLE001 - é só mais um campo: o relatório é gravado, e o erro fica dito nele
        return html.escape(f"erro do programa ({type(exc).__name__}: {exc})")
    return "<br>".join(out)


def summary_text(source: VideoSource, maps: list[MatchMap]) -> str:
    from .inicio_round import map_links

    lines = [f"Vídeo: {source.title}"]
    starts = map_links(maps, source)
    if not maps:
        lines.append("Nenhum banner de fim de round encontrado.")
        return "\n".join(lines)
    for match in maps:
        lines.append("")
        lines.append(f"{map_title(match)}: {len(match.rounds)} rounds  ({score_line(match)})")
        lines.extend(sheet_value(ev) for ev in match.rounds)
        lines.extend(f"Round {ev.round_no}: {fixed_note(ev.result, ev.fixed_from)}"
                     for ev in match.rounds if ev.fixed_from)
        if match.bans is not None:
            lines.append(match.bans.text())
        lines.extend(cause_lines(match))
        if any(ev.kills is not None for ev in match.rounds):
            lines.append("Kills e mortes (kill feed; X = morreu; plant/desativação pela barra de cima e pelo ícone "
                         "do placar):")
            lines.extend(f"  round {ev.round_no}: " + (ev.kills.text() if ev.kills is not None else "não lido")
                         + (f"  [CONFERIR: {kill_doubt(ev)}]" if kill_doubt(ev) else "")
                         for ev in match.rounds)
            from .tabkd import map_lines

            lines.extend(map_lines(match))
            lines.extend(clock_lines(match, source, starts))
    doubtful = [(m, ev) for m in maps for ev in m.rounds if needs_review(ev)]
    doubtful += [(m, ev) for m in maps for ev in m.discarded]
    if doubtful:
        lines.append("")
        lines.append("Conferir manualmente:")
        for m, ev in doubtful:
            when = "" if ev.placeholder else f" em {format_time(ev.t_start)}"
            label = f"round {ev.round_no}" if ev not in m.discarded else "round DESCARTADO"
            lines.append(f"  Mapa {m.number} {label}{when}: {ev.result}  "
                         f"({'; '.join(ev.notes) or 'resultado não lido'})")
    counts = [(m, ev) for m in maps for ev in m.rounds if kill_doubt(ev)]
    if counts:
        lines.append("")
        tab = any(getattr(getattr(ev, "kills", None), "feed_kills", None) is not None for _, ev in counts)
        start = any(getattr(getattr(ev, "kills", None), "start_missing", False) for _, ev in counts)
        from .killfeed import abandoned_notes, redone_notes, their_teamkill_notes, unkilled_notes

        # (na grade não há TAB: quem mostra é o próprio feed, ``RoundKills.theirs``)
        unkilled = {bool(ev.kills.theirs) for _, ev in counts if unkilled_notes(ev)}
        redone = any(redone_notes(ev) for _, ev in counts)
        abandoned = any(abandoned_notes(ev) for _, ev in counts)
        theirs = any(their_teamkill_notes(ev) for _, ev in counts)
        unread = any(getattr(getattr(ev, "kills", None), "not_read", False) for _, ev in counts)
        why = (["o TAB consertou os kills do round"] * tab + ["o começo do round não está no vídeo"] * start
               + ["o TAB mostra morte deles sem kill nossa"] * (False in unkilled)
               + ["o feed mostra morte ou saída deles sem kill nossa"] * (True in unkilled)
               + ["os kills são os da tentativa abandonada antes do remake"] * abandoned
               + ["os kills são os do round refeito no remake"] * redone
               + ["a 1ª linha do feed é fogo amigo deles"] * theirs + ["o feed não foi lido, ou quase nada dele"] * unread)
        lines.append("Conferir os kills (a conta do round não fecha" + "".join(f", ou {w}" for w in why) + "):")
        for m, ev in counts:
            when = "" if ev.placeholder else f" (o round acaba em {format_time(ev.t_start)})"
            lines.append(f"  Mapa {m.number} round {ev.round_no}{when}: {kill_doubt(ev)}")
    return "\n".join(lines)


def write_outputs(source: VideoSource, maps: list[MatchMap], out_dir: Path, timing: str | None = None,
                  readings: dict | None = None, alerts: list | None = None, veredito=None, same_run: bool = False) -> Path:
    """Grava os arquivos da pasta do vídeo. ``alerts`` (0.17.62): os alertas da conferência (``conferencia.conferir``),
    que vão para o ``alertas.json``, para o bloco "Alertas" do fim do ``resultado.txt`` e para a coluna "Em dúvida" da
    planilha; sem eles (quem refaz uma pasta), a conferência é feita aqui. ``veredito`` (0.17.66): o da live
    (``veredito.dar``), que vai para o alto do ``resultado.txt``, para a aba "Alertas" da planilha e para o ``alertas.json``.
    ``same_run``: a 2ª gravação da mesma análise, só com os alertas da IA a mais."""
    from .veredito import dar

    out_dir.mkdir(parents=True, exist_ok=True)
    falhas: list[str] = []
    if alerts is None:
        alerts, veredito = conferencia.conferir(maps, source, falhas=falhas), None
    if veredito is None:
        veredito = dar(maps, source, alerts, falhas)
    if readings is not None:
        # leituras da análise: com elas, uma live conferida vira teste para as próximas versões
        from .readings import save

        save(out_dir, readings)
    banners = out_dir / "banners"
    banners.mkdir(exist_ok=True)
    for old in banners.glob("*.jpg"):
        old.unlink()
    for old in out_dir.glob("mapa*.txt"):
        old.unlink()

    for match in maps:
        (out_dir / f"mapa{match.number}.txt").write_text(sheet_text(match) + "\n", encoding="utf-8")
        for ev in match.rounds:
            if ev.thumb is not None:
                cv2.imwrite(str(banners / f"mapa{match.number}_round{ev.round_no:02d}.jpg"), ev.thumb,
                            [cv2.IMWRITE_JPEG_QUALITY, 85])
        for t, img in match.lobby_shots:
            cv2.imwrite(str(banners / _lobby_file(match, t)), img, [cv2.IMWRITE_JPEG_QUALITY, 85])
    _write_ban_shots(maps, out_dir / BAN_SHOTS_DIR)

    title, _, rest = summary_text(source, maps).partition("\n")
    summary = "\n".join([title, "", *veredito.linhas(), rest])
    if timing:
        summary += f"\n\nTempo: {timing}"
    summary += f"\n\n{conferencia.texto(alerts)}"
    (out_dir / "resultado.txt").write_text(summary + "\n", encoding="utf-8")
    try:
        conferencia.gravar(out_dir, alerts, source, veredito)
    except OSError as exc:                      # (é saída a mais: os outros arquivos ficam, e o envio da pasta pergunta antes)
        with contextlib.suppress(OSError):
            (out_dir / conferencia.SEM_GRAVAR).write_text("Os alertas da última análise não foram gravados.\n", encoding="utf-8")
        avisos.warn(out_dir, f"não consegui gravar os alertas desta análise ({conferencia.ARQUIVO}). Eles estão no fim do resultado.txt", exc)

    # (antes do rounds.csv, que também pode estar aberto no Excel e aí para a gravação com erro)
    if not save_video_sheet(maps, out_dir, source, alerts=alerts, veredito=veredito, same_run=same_run) and same_run:
        avisos.say(out_dir, "a planilha já é a desta análise, mas a aba Alertas dela ficou sem o que a IA achou (aberta no Excel?)")

    # ';' + BOM: abre direto no Excel em português.
    with open(out_dir / "rounds.csv", "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh, delimiter=";")
        writer.writerow([
            "mapa", "nome_mapa", "round", "resultado", "placar_apos", "placar_confirmou", "momento",
            "segundos", "link", "como_decidiu", "telas_concordam", "confianca", "linha_principal_lida",
            "motivo_lido", "observacoes", "causa", "lado",
        ])
        for match in maps:
            for ev in match.rounds + match.discarded:
                discarded = ev in match.discarded
                writer.writerow([
                    match.number, match.name or "", "" if discarded else ev.round_no,
                    f"descartado ({ev.result})" if discarded else ev.result, "" if discarded else score_text(ev),
                    "sim" if ev.score_checked and not ev.fixed_from else "",
                    "" if ev.placeholder else format_time(ev.t_start),
                    "" if ev.placeholder else int(ev.t_start),
                    "" if ev.placeholder else (source.link_at(ev.t_start - 3) or ""),
                    ev.how, tiles_text(ev), f"{ev.confidence:.2f}".replace(".", ","),
                    ev.main_text, ev.reason_text, "; ".join(ev.notes),
                    "" if discarded else (ev.cause or ""), "" if discarded else (ev.side or ""),
                ])

    _write_html(source, maps, out_dir / "relatorio.html")
    return out_dir


def lobby_label(match: MatchMap, t: float) -> str:
    """Lobby antes do primeiro round do mapa = a partida foi criada; depois de
    algum round do mapa = a partida foi recriada (remake)."""
    if any(not ev.placeholder and ev.t_start < t for ev in match.rounds):
        return "Lobby do REMAKE (partida recriada no meio do mapa)"
    return "Lobby antes do primeiro round (partida criada, começo do mapa)"


def _lobby_file(match: MatchMap, t: float) -> str:
    return f"lobby_mapa{match.number}_{int(t):05d}s.jpg"


BAN_SHOTS_DIR = "bans"
BAN_LOG_FILE = "leitura.txt"


def _write_ban_shots(maps: list[MatchMap], folder: Path) -> None:
    """Pasta bans: o que foi visto em cada escolha de operador examinada (leitura.txt)
    e as fotos de algumas delas. Só para conferir; a planilha não depende disso."""
    if folder.exists():
        for old in list(folder.glob("*.jpg")) + [folder / BAN_LOG_FILE]:
            old.unlink(missing_ok=True)
    lines = [line for m in maps for line in m.ban_log]
    if not lines:
        return
    folder.mkdir(exist_ok=True)
    head = ("Escolhas de operador examinadas atrás dos bans (uma por linha). \"Telas\": quantas telas "
            "de cada tamanho por quadro; \"melhor HUD\": o quanto o placar com os bans mais pareceu com o "
            "de referência (de 0 a 1). \"Tela de revelação\": o nome do operador banido em letras grandes, "
            "lido depois da fase de ban (cada leitura vale 10 dos ícones).")
    (folder / BAN_LOG_FILE).write_text(head + "\n\n" + "\n".join(lines) + "\n", encoding="utf-8")
    for m in maps:
        for name, img in m.ban_shots:
            cv2.imwrite(str(folder / name), img, [cv2.IMWRITE_JPEG_QUALITY, 90])


_CSS = """
:root { --bg:#fff; --fg:#1d1d1f; --muted:#6e6e73; --line:#e5e5ea; --w:#1f9d55; --l:#d64545; --u:#b7791f; }
@media (prefers-color-scheme: dark) {
  :root { --bg:#151517; --fg:#f2f2f7; --muted:#a1a1a6; --line:#2c2c2e; --w:#38c172; --l:#ef5753; --u:#f6ad55; }
}
body { margin:0; padding:24px 16px; background:var(--bg); color:var(--fg);
       font:14px/1.45 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }
main { max-width:1100px; margin:0 auto; }
h1 { font-size:20px; margin:0 0 4px; } h2 { font-size:16px; margin:28px 0 8px; }
.muted { color:var(--muted); }
.strip { display:flex; flex-wrap:wrap; gap:4px; margin:8px 0 12px; }
.chip { width:28px; height:28px; border-radius:6px; display:grid; place-items:center;
        font-weight:700; color:#fff; font-size:13px; }
.W { background:var(--w); } .L { background:var(--l); } .\\? { background:var(--u); }
table { border-collapse:collapse; width:100%; }
th, td { text-align:left; padding:6px 8px; border-bottom:1px solid var(--line); vertical-align:middle; }
th { font-size:12px; color:var(--muted); font-weight:600; }
td img { height:64px; border-radius:4px; display:block; }
img.lobby { height:120px; border-radius:4px; display:block; margin-bottom:8px; }
.ok { color:var(--w); font-weight:600; }
.review td { background:color-mix(in srgb, var(--u) 12%, transparent); }
a { color:inherit; }
td.clock { white-space:nowrap; font-size:12px; font-variant-numeric:tabular-nums; }
.wrap { overflow-x:auto; }
"""


def _bans_html(bans) -> str:
    esc = html.escape
    if not bans.found:
        return ("<p class='muted'>Bans: não foram lidos (nenhuma escolha de operador com o HUD legível; "
                "as telas examinadas estão na pasta bans).</p>")
    side = {True: "começamos defendendo", False: "começamos atacando"}.get(bans.we_defended_first, "")
    cells = "".join(f"<td title='{n} leitura(s)'>{esc(v)}</td>"
                    for v, n in zip(bans.sheet_values(), bans.sheet_votes()))
    head = "".join(f"<th>{esc(t)}</th>" for t in BAN_TITLES)
    notes = "".join(f"<li>{esc(n)}</li>" for n in bans.notes)
    return ("<div class='wrap'><table><tr><th>Bans</th>" + head + "</tr>"
            f"<tr><td>{esc(side)}</td>{cells}</tr></table></div>"
            + (f"<ul class='muted'>{notes}</ul>" if notes else ""))


def _write_html(source: VideoSource, maps: list[MatchMap], path: Path) -> None:
    from .inicio_round import map_links

    esc = html.escape
    starts = map_links(maps, source)
    parts = [
        "<!doctype html><html lang='pt-BR'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width, initial-scale=1'>",
        f"<title>Rounds - {esc(source.title)}</title><style>{_CSS}</style></head><body><main>",
        f"<h1>{esc(source.title)}</h1>",
    ]
    if source.page_url:
        parts.append(f"<div class='muted'><a href='{esc(source.page_url)}'>{esc(source.page_url)}</a></div>")
    if not maps:
        parts.append("<p>Nenhum banner de fim de round encontrado.</p>")
    for match in maps:
        parts.append(f"<h2>{esc(map_title(match))} <span class='muted'>&middot; {len(match.rounds)} rounds "
                     f"&middot; {esc(score_line(match))}</span></h2>")
        parts.append("<div class='strip'>" + "".join(
            f"<div class='chip {esc(ev.result)}' title='Round {ev.round_no}"
            f"{' (' + NOT_IN_VOD + ')' if ev.before_recording else ''}'>{esc(ev.result)}</div>" for ev in match.rounds
        ) + "</div>")
        if match.bans is not None:
            parts.append(_bans_html(match.bans))
        clock = any(_clock_html(source, ev) for ev in match.rounds)
        parts.append("<div class='wrap'><table><tr><th>Round</th><th>Resultado</th><th>Placar depois</th>"
                     "<th>Momento</th><th>Banner</th><th>Telas</th><th>Como</th>"
                     "<th title='Como o round acabou e o nosso lado, pelo ícone da linha do tempo do placar (TAB)'>"
                     "Causa</th>"
                     + ("<th title='O que o relógio do round marcava em cada kill e em cada morte nossa'>Relógio das kills"
                        "</th>" if clock else "") + "<th>Observações</th></tr>")
        for i, ev in enumerate(match.rounds):
            if ev.placeholder:
                when = "&mdash;"
            else:
                link = source.link_at(ev.t_start - 3)
                when = f"<a href='{esc(link)}'>{format_time(ev.t_start)}</a>" if link else format_time(ev.t_start)
            img = f"banners/mapa{match.number}_round{ev.round_no:02d}.jpg"
            img_tag = (f"<a href='{img}'><img src='{img}' alt='Banner do round {ev.round_no}'></a>"
                       if ev.thumb is not None else "")
            score = esc(score_text(ev))
            if score and ev.score_checked and not ev.fixed_from:
                score += " <span class='ok' title='placar confirma o resultado'>&#10003;</span>"
            row_class = " class='review'" if needs_review(ev) else ""
            moments = _clock_html(source, ev, starts.get((match.number, i + 1)) or "")
            parts.append(
                f"<tr{row_class}><td>{ev.round_no}</td>"
                f"<td><span class='chip {esc(ev.result)}'>{esc(ev.result)}</span>"
                f"{' <span class=muted>' + NOT_IN_VOD + '</span>' if ev.before_recording else ''}</td>"
                f"<td>{score}</td><td>{when}</td><td>{img_tag}</td><td>{esc(tiles_text(ev))}</td>"
                f"<td>{esc(ev.how)}</td><td>{esc(cause_text(ev)) if ev.cause or ev.side else ''}</td>"
                f"{f'<td class=clock>{moments}</td>' if clock else ''}"
                f"<td>{esc('; '.join(ev.notes))}</td></tr>"
            )
        parts.append("</table></div>")
        for t, _ in match.lobby_shots:
            img = f"banners/{_lobby_file(match, t)}"
            link = source.link_at(t)
            when = f"<a href='{esc(link)}'>{format_time(t)}</a>" if link else format_time(t)
            parts.append(f"<p class='muted'>{esc(lobby_label(match, t))}, visto em {when}:</p>"
                         f"<a href='{img}'><img class='lobby' src='{img}' alt='Lobby em {format_time(t)}'></a>")
        if match.discarded:
            parts.append("<p class='muted'>Descartados (remake / replay na tela): " + "; ".join(
                f"{esc(ev.result)} em {format_time(ev.t_start)} &mdash; {esc('; '.join(ev.notes))}"
                for ev in match.discarded) + "</p>")
    parts.append("</main></body></html>")
    path.write_text("\n".join(parts), encoding="utf-8")
