"""Enviar para a oficial: o que cada célula da aba "Dados das Taticas" recebe do programa.

Só a lógica, sem rede e sem janela: quem lê e grava a planilha é ``oficial_rede.py`` (pelo Apps
Script do analista) e quem pergunta é ``gui_oficial.py``. Aqui entram a planilha lida (``Sheet``) e
os mapas do programa (``MapOut``) e sai o plano de cada mapa (``plan`` -> ``MapPlan``):

- célula vazia: preenche (``fills``);
- célula com outra coisa: não mexe, vira uma sobreposição para ele decidir (``clashes``);
- as kills de um round são uma coisa só: quem não matou leva 0, e o que é diferente do que ele pôs é uma pergunta para o
  round inteiro. Round sem kill e sem morte está vazio, e o Objetivo que ele já marcou nele fica;
- os personagens do round ("Atom OP" a "Kas OP", com a sigla dos bans) também são uma pergunta só. Só vão com o código do
  Google da 0.17.53 (``PICKS_SCRIPT``): o de antes recusaria o envio inteiro;
- o lugar do mapa é sempre o da trinca mapa + dia + adversário (recado do analista, 28/12: "as linhas livres podem ser de
  outras scrims"). Os três batem: completa o bloco. Bate só em parte (o espaço reservado do dia, outro dia, o mapa em
  branco ou outro, o time escrito de outro jeito, um bloco sem as três coisas): não grava nem cria nada, ``confirm`` diz o
  que achou e a pergunta tem duas saídas, "é este bloco" (o sim) e a de ``MapPlan.fresh``, "é scrim nova, usar espaço
  novo". Nada bate: espaço novo (o primeiro bloco em branco depois de tudo o que está preenchido) se o vídeo está
  marcado como scrim nova; se não está, pergunta antes;
- qualquer outra dúvida sobre QUAL é o bloco (W/L que não batem, mais de um bloco do mapa no dia): ``confirm`` diz o
  motivo e nada daquele mapa é gravado sem ele dizer sim. "Pode ser outra partida" também tem a saída do espaço novo (o mesmo
  mapa duas vezes no dia contra o mesmo time).

A aba tem um bloco de 12 linhas seguidas por mapa (Round Number de 1 a 12, já digitado). As colunas são
achadas sempre pelo título, nunca pela letra. O programa nunca escreve o Strat (não lê) nem as colunas de fórmula (bans,
"1vX"). Os bans vão para a outra aba: ``homepage.py``. O Tier (pedido do analista, 30/12) é o que ele disse do time para o dia
do jogo na aba "Regiões e Tiers" (``regioes_tiers.Times``); sem isso, ou com uma fórmula na coluna, fica como está.
"""

from __future__ import annotations

import datetime as dt
import re
from collections import Counter
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path

from .answers import (KILL_PLAYERS, AnswerKey, _parse_date, _plain, _same_team, _squad, _unnamed, canonical_map,
                      opening_value, opponent_score, video_opponents)

TAB = "Dados das Taticas"     # (ou o nome novo: vale o da aba que o script achou, ``Sheet.tab``)
# A oficial foi traduzida em 23/12: "Nome" virou "Player", "Objetivo" virou "Objective" e o Side é "Attack" ou "Defense". Vale a
# aba dos dois jeitos. O programa continua dizendo "Ataque" e "Defesa", e escreve na língua da aba (``Sheet.side``)
SIDES = {"Ataque": "Attack", "Defesa": "Defense"}
_SIDES = {_plain(name): ours for ours, theirs in SIDES.items() for name in (ours, theirs)}
BLOCK = 12                   # linhas (rounds) por mapa
CHOOSE = "ele ainda não escolheu"       # o mapa que espera só por isso, sem nenhuma dúvida
PLAYERS = tuple(KILL_PLAYERS)          # Atom, GMZ, Hotancold, Spiritz, Kason
# Os mapas da lista da coluna Map, como a planilha escreve (o resto do programa diz "Clubhouse" e
# "Nighthaven Labs"). Mapa fora dela só com a confirmação dele.
SHEET_MAPS = ("Bank", "Border", "Chalet", "Club", "Consulate", "Fortress", "Kafe", "Labs", "Lair", "Villa")

URL_SLACK_S = 20             # Round URL do mesmo vídeo com até isso de diferença é o mesmo link
# O round 1 começa na fase de bans, e o link dele o analista põe em qualquer ponto dela: até isso depois do
# nosso é o mesmo lugar. (Um mapa dura bem mais: serve também para o link de um espaço reservado.)
BANS_S = 240
WL_SURE = 9                  # com tantos W/L comparados e no máximo 1 diferente, é a mesma partida
WL_OTHER = 3                 # com tantos W/L diferentes, o bloco é de outra partida
# Bloco do mesmo time, dia e mapa: com tantas diferenças assim, pergunta se é mesmo a partida (``_against``)
WL_ASK = 2
SIDES_ASK = OPENINGS_ASK = 3
LINKS_ASK, LINK_FAR_S = 2, 300
MAX_TEXT = 300               # o maior texto que o script grava
SHOWN_TEXT = 60              # o texto de uma célula, cortado, na tabela das sobreposições

# Títulos das colunas (só letras e números, minúsculas) -> campo. Os mesmos que o script deixa gravar.
_TITLES = {"teamname": "team", "roundurl": "url", "roundnumber": "round", "tier": "tier", "map": "map",
           "bomb": "bomb", "side": "side", "worl": "result", "date": "date", "opkoropd": "op_kind", "nome": "op_name",
           "player": "op_name"}
for _who in PLAYERS:
    _TITLES[f"{_who.lower()}kills"] = f"kills:{_who}"
    _TITLES[f"{_who.lower()}died"] = f"died:{_who}"
    for _word in ("objetivo", "objetive", "objective"):
        _TITLES[f"{_who.lower()}{_word}"] = f"obj:{_who}"
FIELDS = tuple(f for f in dict.fromkeys(_TITLES.values()) if f != "tier")      # (o Tier pode faltar: ``_Writer._tier``)
# (0.17.67) O que vem da aba "Regiões e Tiers", nas duas abas da planilha: é um extra, e nunca segura o resto do envio
TAGS = {"tier": "Tier", "region": "Region", "regiao": "Region"}
# O personagem de cada jogador (pedido do analista, 23/12). Estas podem faltar: sem elas, só os personagens não vão
PICKS = {"pick:Atom": "Atom OP", "pick:GMZ": "Gomez OP", "pick:Hotancold": "Hot OP", "pick:Spiritz": "Spi OP",
         "pick:Kason": "Kas OP"}
_PICK_TITLES = {_plain(title): name for name, title in PICKS.items()}
PICKS_SCRIPT = 3             # a versão do código do Google que grava nelas
WRITABLE = frozenset((*FIELDS, *PICKS)) - {"round"}
_NAMES = {"team": "Team Name", "url": "Round URL", "round": "Round Number", "map": "Map",
          "bomb": "Bomb", "side": "Side", "result": "W OR L", "date": "Date", "op_kind": "OPK OR OPD",
          "op_name": "Player", "kills": "Kills", "died": "Died", "obj": "Objective"}
# Colunas de fórmula ("Ban 1 Nosso", "Ban 1 100T", "Atom 1vX") e as dos personagens ("Gomez OP"): sozinhas, não contam como linha
# preenchida nem como round jogado
_FORMULA_RE = re.compile(r"ban\d.*|.*1vx|(?:atom|gmz|gomez|hot|hotancold|spi|spiritz|kas|kason)op")
# "round ganho por eliminação com 3 kills (faltam 2)", "o começo do round não está no vídeo": kills a menos. E "um
# adversário saiu do jogo em 1:53:59", com 4 kills: ele pode ter morrido antes de sair, numa kill que o programa não viu
# (e o round com as kills não lidas, ``killfeed._not_read``)
_MISSING_RE = re.compile(r"\bfaltam? \d|começo do round não está no vídeo|adversário saiu do jogo|kills não lidas")
TEAM_KILLS = 5                           # nenhum round tem mais kills nossas que isso (``killfeed.ROUND_KILLS``)
# O programa sabe que não sabe: falta kill na conta do round (nos 9 com gabarito, os kills estavam mesmo errados). "O TAB
# consertou" e "um adversário saiu do jogo" são só informação
_UNSURE_RE = re.compile(r"\bfaltam? \d|perdido por eliminação com \d|o máximo é \d|kills não lidas")
UNSURE = "?"                             # o que vai para a célula na dúvida, para ele achar e conferir (analista, 22/12)
MARKED = "Objetivo já marcado"           # a sobreposição do Objetivo que ele já marcou: o "Marcar todas" não a marca
# (0.17.62) O lugar do mapa que bate só em parte. A 2ª saída da pergunta (``MapPlan.fresh``; a 1ª é o sim, "é este bloco"):
FRESH = "Não é: é scrim nova, usar espaço novo"
# ... e a única saída da pergunta cujo sim é o espaço novo (nada bate e o vídeo não está marcado, ou mais de um bloco pode ser)
ONLY_FRESH = "É scrim nova: usar espaço novo"
ON_HOME = ("este mapa já está na Homepage (linha {}), mas não está na Dados das Taticas: é scrim nova, e ele entra num espaço novo "
           "aqui?")
NEW_SCRIM = "este mapa não está na planilha: é scrim nova?"      # a pergunta do mapa que não bate com nada, sem a caixinha
ITS_PLACE = "é o lugar deste mapa?"
# Os padrões das três perguntas feitas ao analista sobre o lugar do mapa (0.17.62). Para voltar ao que era até a 0.17.61, False:
RESERVED = f"o espaço reservado ({{}}) tem o time e o dia, mas não o mapa: {ITS_PLACE}"
ITS = "É o das {}"
ASK_NEW = True               # mapa que não está na planilha, de vídeo sem a caixinha "Scrim nova": pergunta antes do bloco novo
ASK_RESERVED = True          # espaço reservado do dia (só time e dia, sem o mapa): pergunta antes de usar
# ... e True para continuar como é: o bloco do mesmo time e mapa num dia vizinho, com ``WL_SURE`` W/L iguais, é usado sem
# perguntar (a live que vira a meia-noite). É a única exceção à trinca exata, e não alcança o bloco sem W/L
NEAR_DAY = True
# O nome, na nota, do campo que o programa leu e foi como "?" (``RoundOut.held``; os personagens têm o de ``PICKS``)
_HELD = {"bomb": "Bomb", "obj": "Objetivo"}
# Por que um vídeo não tem a hora das kills (``MapOut.no_clock``)
CLOCK_NOT_READ = "nenhuma kill do vídeo ficou com a hora do round"
CLOCK_NOT_YET = ('a live foi rodada antes de o programa ler o relógio: clique em "Relógio das kills" para a pasta dela (o botão '
                 'embaixo de "Abrir planilha geral") e envie de novo')
CLOCK_NEVER = ("a live foi rodada antes de o programa ler o relógio, e não tem a caixa-preta (só as rodadas desde a 0.17.49 têm): "
               "só rodando o vídeo de novo")
# ... e por que não tem os personagens, com a hora das kills já lida (``MapOut.no_picks``)
PICKS_NOT_YET = ('os personagens (Atom OP a Kas OP) ainda não foram lidos da caixa-preta: clique em "Relógio das kills" para a pasta '
                 "deste vídeo e envie de novo")
_KEY_FIELDS = ("team", "map", "date")                 # os que valem para o bloco todo
_ROUND_FIELDS = ("map", "date", "side", "result", "op_kind", "op_name")


class SheetProblem(ValueError):
    """A planilha não está como o programa espera (faltam colunas, não há bloco livre...): a mensagem
    vai direto para a janela."""


# --------------------------------------------------------------------------
# O que o programa leu
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class RoundOut:
    """Um round do programa, com o que vai para a planilha (o que não foi lido fica "" ou None)."""

    round: int
    result: str                              # "W", "L" ou "" (o "?" vira "")
    side: str = ""                           # "Ataque", "Defesa" ou ""
    url: str = ""                            # link do vídeo no começo do round; "" sem link
    op: tuple[str, str] | None = None        # ("OPK" ou "OPD", "Gomez"); None = não lido
    kills: dict[str, int] | None = None      # {"Atom": 2, ...} (PLAYERS); None = não lidos
    died: dict[str, bool] | None = None
    obj: dict[str, bool] | None = None       # quem plantou/desativou; None = não lido, ou visto sem saber de quem
    in_video: bool = True                    # False = NOT IN THE VOD
    doubt: str = ""                          # a coluna "Conferir kills": a conta dos kills não fecha
    bomb: str = ""                           # "(Border) Armory", como na lista da coluna Bomb; "" = não achada
    # o que o programa viu e não sabe qual é ("result", "bomb", "kills", "obj", "pick:Atom"): vai "?" para a planilha
    unsure: frozenset[str] = frozenset()
    picks: dict[str, str] = field(default_factory=dict)      # {"Atom": "mir"}: só os personagens que o programa sabe
    moments: tuple = ()                      # o relógio de cada kill, morte e plant (``momentos.Moment``): ``oficial_relogio``
    # (0.17.62) o que o programa leu e a conferência pôs em dúvida, e por isso vai "?" (("bomb", "(Border) Armory"),
    # ("obj", "Kason"), ("pick:Atom", "mir")): só para a nota dizer o que foi lido
    held: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class MapOut:
    """Um mapa do programa."""

    opponent: str                            # o adversário do título ("SHOPIFY"); "" se o título não diz
    date: str | None                         # AAAA-MM-DD
    map: str                                 # "Border", "Labs"... ou "Mapa 3" (sem nome lido)
    rounds: tuple[RoundOut, ...]
    video: str = ""                          # título do vídeo ou nome da pasta dele
    bans: tuple[str, ...] = ()               # os 12, na ordem de ``bans.SHEET_TITLES``; () = não lidos
    problem: str = ""                        # por que o mapa não pôde ser lido (planilha.xlsx corrompida...)
    no_clock: str = ""                       # por que nenhuma kill do vídeo tem a hora do round ("" = tem, ou não há kills)
    no_picks: str = ""                       # o que falta para o vídeo ter os personagens ("" = tem, ou não há de onde tirar)


def maps_from_result(result) -> list[MapOut]:
    """Os mapas de uma análise pronta na janela (``job.JobResult``: ``maps`` e ``source``), na ordem do vídeo."""
    from .report import sheet_rows

    source = result.source
    title = (getattr(source, "title", "") or "").strip()
    path = getattr(source, "path", None)
    video = title or (Path(path).stem if path else "")
    lines = sheet_rows(result.maps, source)      # (sem a conferência, na ordem dos mapas e dos rounds)
    out, at = [], 0
    for match in result.maps:
        rows = lines[at:at + len(match.rounds)]
        at += len(match.rounds)
        if rows:
            out.append(_map_out(rows, {}, video, "" if _timed(lines) or not any(r.kills for r in lines) else CLOCK_NOT_READ))
    return out


def maps_from_folder(folder, clock: bool = True, tell=None) -> list[MapOut]:
    """Os mapas das planilhas de vídeo da pasta e das subpastas, do dia mais antigo para o mais novo
    (o mesmo dia: um vídeo depois do outro), com as correções da planilha geral (``report.combined_rows``:
    data e adversário das listas do analista, round de resultado fixado).

    A planilha que não abre não some calada: vira um mapa com ``problem``, que o plano mostra. ``clock``: numa live antiga,
    procura os horários das kills que o botão "Relógio das kills" já leu (``_with_clock``)."""
    from .report import SHEET_FILE, combined_rows, read_sheet, settle_sheet, sheet_paths

    out: list[tuple[tuple, MapOut]] = []
    for n_video, sheet in enumerate(sheet_paths(Path(folder))):
        video = sheet.parent.name
        old = settle_sheet(sheet.parent)         # (a planilha de uma análise anterior nunca vai como se fosse a de agora)
        if old:
            out.append((("", n_video), MapOut("", None, "", (), video, problem=old)))
            continue
        try:
            read_sheet(sheet)                    # (combined_rows pula sem avisar a que não abre)
            rows = combined_rows(_OneSheet(sheet))
        except Exception as exc:  # noqa: BLE001 - planilha corrompida ou aberta: as outras seguem
            why = f"a {SHEET_FILE} da pasta {video} não abriu ({type(exc).__name__})"
            out.append((("", n_video), MapOut("", None, "", (), video, problem=why)))
            continue
        rows, no_clock = _with_clock(rows, sheet.parent, tell) if clock else (rows, "")
        no_picks = _picks_waiting(rows, sheet.parent) if clock and no_clock != CLOCK_NOT_YET else ""
        groups: list[list] = []
        for row in rows:
            if groups and groups[-1][-1].map == row.map and row.round > groups[-1][-1].round:
                groups[-1].append(row)
            else:
                groups.append([row])
        links = {} if any(getattr(row, "link", "") for row in rows) else _folder_links(sheet.parent)
        for group in groups:
            out.append(((group[0].date or "9999", n_video), _map_out(group, links, video, no_clock, no_picks)))
    return [m for _, m in sorted(out, key=lambda x: x[0])]


class _OneSheet:
    """Uma planilha de vídeo só para o ``combined_rows``, que procura as planilhas numa pasta: assim as
    linhas dela saem com as mesmas correções, sem as de outro vídeo que esteja numa subpasta."""

    def __init__(self, sheet: Path):
        self.sheet = sheet

    def glob(self, _pattern: str) -> list[Path]:
        return [self.sheet]


def _folder_links(folder: Path) -> dict[tuple[str, int], str]:
    """O link de cada round numa pasta antiga, sem a coluna "Link do round" (``inicio_round.folder_links``):
    (mapa, com o nome do jogo, round) -> link. Pasta que não dá para ler fica sem os links."""
    try:
        from .inicio_round import folder_links

        return {(canonical_map(name), int(n)): link or "" for (name, n), link in folder_links(folder).items()}
    except Exception:  # noqa: BLE001 - leituras de outra versão, arquivo corrompido: o resto do mapa vai assim mesmo
        return {}


def _timed(rows) -> bool:
    """Alguma kill, morte ou plant destas linhas tem a hora do round?"""
    return any(m.clock != UNSURE for row in rows for m in row.moments)


def _with_clock(rows: list, folder: Path, tell=None) -> tuple[list, str]:
    """As linhas de um vídeo com a hora de cada kill, e por que não há nenhuma. A live rodada antes de o programa ler o relógio
    (0.17.53) tem a que o botão "Relógio das kills" já leu; a caixa-preta não é aberta aqui. A de antes da coluna "Opponent"
    ganha o nome dos adversários (``relogio_lives.named``: na grade, 1 a 2 minutos na primeira vez; ``tell``: o andamento), e a de
    antes de os personagens serem lidos ganha os que o mesmo botão leu (``relogio_lives.with_picks``)."""
    if not any(row.kills for row in rows):
        return rows, ""
    from . import relogio_lives

    rows = relogio_lives.with_picks(rows, folder)
    if _timed(rows):
        return relogio_lives.named(rows, folder, tell=tell), ""
    found = relogio_lives.kept(rows, folder, tell)
    if found is not None:
        return found, "" if _timed(found) else CLOCK_NOT_READ
    return rows, CLOCK_NOT_YET if relogio_lives.can_read(folder) else CLOCK_NEVER


def _picks_waiting(rows: list, folder: Path) -> str:
    from .personagens_lives import waiting

    return PICKS_NOT_YET if any(row.kills for row in rows) and not any(row.picks for row in rows) and waiting(folder) else ""


def _map_out(rows, links: dict, video: str, no_clock: str = "", no_picks: str = "") -> MapOut:
    """As linhas da planilha do programa (``report.SheetRow``) de um mapa -> ``MapOut``. ``links``: os de uma
    pasta antiga, que não tem a coluna."""
    first = rows[0]
    rounds = tuple(_round_out(row, getattr(row, "link", "") or links.get((canonical_map(row.map), row.round), ""), i)
                   for i, row in enumerate(rows, start=1))
    bans = next((tuple(row.bans) for row in reversed(rows) if any(getattr(row, "bans", ()) or ())), ())
    return MapOut((first.opponent or "").strip(), first.date, (first.map or "").strip(), rounds, video, bans, no_clock=no_clock,
                  no_picks=no_picks)


def _round_out(row, url: str, position: int) -> RoundOut:
    from .report import NOT_IN_VOD, row_objective

    if not _link(url):
        url = ""                             # (pasta sem o id do vídeo inteiro no nome: o link não abriria)
    kills = died = None
    if row.kills:
        kills = {who: _whole(row.kills[2 * i]) or 0 for i, who in enumerate(PLAYERS)}
        died = {who: _ticked(row.kills[2 * i + 1]) for i, who in enumerate(PLAYERS)}
    doubt = getattr(row, "kill_doubt", "") or ""
    if kills is not None and sum(kills.values()) > TEAM_KILLS:
        # impossível (são 5 adversários): uma pasta de versão antiga. Nada dos kills dela vai para a planilha
        doubt = f"{sum(kills.values())} kills do time no round (o máximo é {TEAM_KILLS}): kills e mortes não enviados"
        kills = died = None
    opening = opening_value(row.op_name, row.op_kind)          # (Nome, OPK/OPD), só o que é um duelo
    objective = row_objective(row)
    obj = None
    nobody = bool(objective) and objective[0] is None          # (plantaram ou desativaram, sem saber quem)
    if objective is not None and not nobody:
        obj = {who: bool(objective) and who == objective[0] for who in PLAYERS}
    bomb = getattr(row, "bomb", "") or ""
    read = dict(zip(PLAYERS, getattr(row, "picks", ()) or ()))
    unsure = frozenset(what for what, doubtful in (
        ("result", row.result == UNSURE), ("bomb", bomb == UNSURE), ("kills", _UNSURE_RE.search(doubt)), ("obj", nobody),
        *((f"pick:{who}", pick == UNSURE) for who, pick in read.items())) if doubtful)
    # (0.17.62) ... mais as marcas da conferência (a coluna "Em dúvida"). O campo marcado que tem valor lido é entregue como
    # não lido, e é o plano que escreve o "?" (só na célula que ele ainda não preencheu). O W/L lido nunca vira "?"
    marks = _doubts(row) - ({"result"} if row.result in ("W", "L") else set())
    site = _bomb(bomb, row.map)
    if bomb and bomb != UNSURE and not site:
        marks |= {"bomb"}                    # a bomb de outro mapa (o nome do mapa mudou depois da leitura): antes sumia calada
    picks = {who: sigla for who, pick in read.items() if (sigla := _pick(pick))}
    named = next((who for who, did in (obj or {}).items() if did), "ninguém")
    held = [("bomb", site or bomb)] if "bomb" in marks and bomb and bomb != UNSURE else []
    held += [("obj", named)] if "obj" in marks and obj is not None else []
    held += [(name, picks[who]) for name in PICKS if name in marks and (who := name.partition(":")[2]) in picks]
    if "bomb" in marks:
        site = ""
    if "obj" in marks:
        obj = None
    return RoundOut(row.round if row.round is not None else position,
                    row.result if row.result in ("W", "L") else "",
                    row.side if row.side in ("Ataque", "Defesa") else "", url,
                    (opening[1], opening[0]) if opening else None, kills, died, obj,
                    NOT_IN_VOD not in (row.note or ""), doubt, bomb=site, unsure=unsure | marks,
                    picks={who: sigla for who, sigla in picks.items() if f"pick:{who}" not in marks},
                    moments=tuple(getattr(row, "moments", ()) or ()), held=tuple(held))


def _doubts(row) -> frozenset[str]:
    """As marcas da conferência na linha (``report.SheetRow.doubts``; a pasta de antes da 0.17.62 não tem nenhuma): só as
    que o envio conhece ("result", "bomb", "kills", "obj" e "pick:<jogador>")."""
    return frozenset(str(mark).strip() for mark in getattr(row, "doubts", ()) or ()) & {"result", "bomb", "kills", "obj", *PICKS}


def _bomb(value: str, name: str) -> str:
    """A bomb como a lista da planilha a escreve; "" para a que não é deste mapa."""
    from .bombsite import SITES, labels_of

    ours = [label for game in SITES if canonical_map(game) == canonical_map(name) for label in labels_of(game)]
    return value if value in ours else ""


def _pick(value: str) -> str:
    """A sigla do personagem; "" para o que não é um (o "?", ou o que alguém escreveu na planilha do vídeo)."""
    if not value or value == UNSURE:
        return ""
    from .personagens import read_sigla

    return read_sigla(value)


# --------------------------------------------------------------------------
# O plano
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class Cell:
    """Uma célula a gravar: ``before`` é o valor lido (o script só grava se ainda for ele)."""

    row: int
    col: int                 # 1 = A
    title: str               # o título da coluna, como está na planilha (com as quebras de linha dele)
    before: object
    after: object

    @property
    def column(self) -> str:
        """O título numa linha só ("Atom Kills"), para mostrar."""
        return " ".join(self.title.split())

    @property
    def pick(self) -> str:
        """O campo, se é o personagem de um jogador ("Atom OP" -> "pick:Atom"); "" se não é."""
        return _PICK_TITLES.get(_plain(self.title), "")

    @property
    def tag(self) -> str:
        """"Tier" ou "Region", se é a coluna de um deles; "" se não é."""
        return TAGS.get(_plain(self.title), "")


@dataclass(frozen=True)
class Clash:
    """Algo que a planilha já tem e que é diferente do que o programa leu. Só é trocado se ele mandar."""

    map_label: str
    round: int | str         # (texto, "1 a 12", quando é uma só para vários rounds: o link de outro vídeo)
    what: str                # "W/L", "Lado", "Bomb", "Round URL", "Primeiro duelo", "Kills", "Atom Died", "Objetivo"...
    sheet: str               # o que está na planilha
    program: str             # o que o programa leu
    cells: tuple[Cell, ...]  # o que gravar para trocar
    url: str = ""            # o vídeo no começo do round
    note: str = ""
    # as outras kills do round, que já estão como o programa quer (não são gravadas): o round troca inteiro ou não troca
    same: tuple[Cell, ...] = ()


@dataclass
class MapPlan:
    """O plano de um mapa."""

    out: MapOut
    label: str                               # "Five Fears 07/01 Border"
    rows: tuple[int, int] | None             # primeira e última linha do bloco
    kind: str                                # "existente", "reservado", "novo" ou "fora"
    fills: list[Cell] = field(default_factory=list)
    clashes: list[Clash] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    confirm: str = ""                        # o motivo da dúvida: só grava se ele disser sim
    agreed: str = ""                         # a dúvida a que ele já disse sim
    check: set[int] = field(default_factory=set)       # as linhas em que o programa não mexeu nem perguntou, para ele conferir
    # (0.17.62) o texto da 2ª saída da pergunta ("Não é: é scrim nova, usar espaço novo"); "" = a pergunta só tem o sim.
    # No plano "novo" é o texto da única saída (``ONLY_FRESH``): o sim dele quer dizer "é scrim nova"
    fresh: str = ""
    # (0.17.67) mais de um bloco pode ser o do mapa: um botão para cada um ("É o das linhas 26 a 37"), além da saída de ``fresh``
    options: tuple[str, ...] = ()
    same: str = ""                           # a pergunta que vale para os outros mapas do vídeo com o mesmo texto aqui ("" = só dele)


def titles(cells) -> dict[int, str]:
    """O título de cada coluna usada pelas células: o que o script confere antes de gravar."""
    return {c.col: c.title for c in cells}


# --------------------------------------------------------------------------
# Valores das células
# --------------------------------------------------------------------------

def _text(value) -> str:
    """O valor numa linha só, para mostrar e comparar."""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return "" if value is None else " ".join(str(value).split())


def _has(value) -> bool:
    """A célula tem alguma coisa? Vazia, só espaços e caixinha desmarcada não têm."""
    if value is None or value is False:
        return False
    return not isinstance(value, str) or value.strip().upper() not in ("", "FALSE", "FALSO")


def _asked(value) -> bool:
    """O "?" que o programa (ou ele) pôs: ninguém sabe ainda."""
    return isinstance(value, str) and value.strip() == UNSURE


def _ticked(value) -> bool:
    return value is True or (isinstance(value, str) and value.strip().upper() in ("TRUE", "VERDADEIRO"))


def _whole(value) -> int | None:
    """Número inteiro da célula (3, 3.0 ou "3"); None se não é um."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value) if float(value).is_integer() else None
    return int(float(value)) if re.fullmatch(r"\s*\d+(\.0+)?\s*", str(value)) else None


def _same_value(a, b) -> bool:
    """O mesmo valor, sem o ``True == 1`` do Python."""
    return isinstance(a, bool) == isinstance(b, bool) and a == b


def _placeholder(value) -> bool:
    """"Not Played" / "Not in the VOD" no lugar do valor: o round não tem o dado (não é "outro dia" nem
    "outro mapa")."""
    return isinstance(value, str) and re.match(r"not\s*(?:in\b|inthe|played|recorded)", value.strip(), re.I) is not None


def _letter(value) -> str:
    """W/L da célula ("w", "W", "Win") -> "W"/"L"; "" para o resto."""
    key = _plain(value) if isinstance(value, str) else ""
    return {"w": "W", "win": "W", "won": "W", "l": "L", "loss": "L", "lost": "L"}.get(key, "")


def side_of(value) -> str:
    """O lado da célula, numa língua ou na outra, como o programa diz: "Ataque", "Defesa" ou "" para o resto."""
    return _SIDES.get(_plain(_text(value)), "")


def _day(value) -> dt.date | None:
    if isinstance(value, bool) or value is None:
        return None
    return _parse_date(str(value), False)


def _day_text(value) -> str:
    """'2026-07-01' -> '07/01' (mês/dia, como ele escreve)."""
    day = value if isinstance(value, dt.date) else _day(value)
    return day.strftime("%m/%d") if day else "?"


def _safe_text(text: str) -> str:
    """Texto do título do vídeo que o script aceita: não começa como fórmula e não passa do tamanho."""
    return " ".join(str(text or "").split()).lstrip("=+-@ ")[:MAX_TEXT].strip()


_VIDEO_RE = re.compile(r"(?:youtu\.be/|[?&]v=|/(?:live|shorts|embed|v)/)([A-Za-z0-9_-]{11})(?![A-Za-z0-9_-])")
_TIME_RE = re.compile(r"[?&#](?:t|start|time_continue)=(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s?)?(?![\w])")


def _link(value) -> tuple[str, int] | None:
    """(id do vídeo, segundo) de um link do YouTube em qualquer formato; None se não é um."""
    text = str(value or "").strip()
    video = _VIDEO_RE.search(text) if re.search(r"youtu\.?be", text, re.I) else None
    if not video:
        return None
    time = _TIME_RE.search(text)
    h, m, s = (int(x or 0) for x in time.groups()) if time else (0, 0, 0)
    return video.group(1), 3600 * h + 60 * m + s


def _clock(seconds: int) -> str:
    return f"{seconds // 3600}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


@lru_cache(maxsize=20000)
def _same(a: str, b: str) -> bool:
    """O mesmo time? (dois nomes em branco não são)"""
    return bool(_plain(a)) and _same_team(a, b)


def _rounds_text(numbers) -> str:
    """[1, 2, 3, 7] -> "1 a 3 e 7"; [1, 2, 5] -> "1, 2 e 5"."""
    runs: list[list[int]] = []
    for n in sorted(set(numbers)):
        if runs and n == runs[-1][1] + 1:
            runs[-1][1] = n
        else:
            runs.append([n, n])
    parts = [text for a, b in runs for text in ([f"{a} a {b}"] if b > a + 1 else map(str, range(a, b + 1)))]
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " e " + parts[-1] if parts else ""


def _of_rounds(numbers) -> str:
    return f"do round {_rounds_text(numbers)}" if len(set(numbers)) == 1 else f"dos rounds {_rounds_text(numbers)}"


# --------------------------------------------------------------------------
# A planilha lida
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class Block:
    """As 12 linhas de um mapa: o time, o dia e o mapa das linhas que os têm (as "Not Played" e "Not in the
    VOD" não contam)."""

    start: int                               # número da primeira linha
    team: str = ""                           # como está escrito (sem espaços nem tab nas pontas)
    date: dt.date | None = None
    map: str = ""
    key: str = ""                            # o mapa com o nome do programa ("Club" -> "Clubhouse")
    results: tuple[tuple[int, str], ...] = ()   # (round, W/L) dos preenchidos
    mixed: str = ""                          # linhas do bloco com mais de um time, dia ou mapa
    bare: bool = False                       # só time/data/tier (e talvez o link): espaço reservado

    @property
    def end(self) -> int:
        return self.start + BLOCK - 1

    @property
    def lines(self) -> str:
        return f"linhas {self.start} a {self.end}"


def _field_title(name: str) -> str:
    """O título da coluna de um campo ("kills:Atom" -> "Atom Kills")."""
    kind, _, who = name.partition(":")
    return f"{who} {_NAMES[kind]}".strip()


def _common(values: list[str], key) -> tuple[str, bool]:
    """O valor que mais aparece (o primeiro, no empate) e se há outro diferente, comparando por ``key``."""
    values = [v for v in values if v]
    if not values:
        return "", False
    count = Counter(key(v) for v in values)
    best = max(count, key=lambda k: count[k])
    forms = Counter(v for v in values if key(v) == best)
    return max(forms, key=lambda f: forms[f]), len(count) > 1


class Sheet:
    """A leitura da aba (a resposta "ler" do script), com os valores com tipo: data "AAAA-MM-DD",
    caixinha True/False, número, texto e "" no vazio. Não muda: ``apply`` devolve outra.

    ``ours``: as células (linha, coluna) que este envio gravou numa gravação cortada no meio: não são dele."""

    ours: frozenset = frozenset()
    book = ""                                # o nome da planilha no Google (só para mostrar)

    def __init__(self, header: list, rows: list[list], first: int = 2, max_row: int | None = None, formulas=(),
                 script: int = PICKS_SCRIPT, tab: str = TAB):
        self.tab = tab
        self.header = ["" if h is None else str(h) for h in header]
        self.script = script                     # a versão do código colado no Google: o de antes recusa os personagens
        self.first = first
        self.rows = rows
        self.max_row = max_row if max_row is not None else first + len(rows) - 1
        self.columns = self._find_columns()
        self._ignored = {i for i, h in enumerate(self.header) if _FORMULA_RE.fullmatch(_plain(h))}
        self._ignored.add(self.columns["round"] - 1)
        self._known = {c - 1 for name, c in self.columns.items() if not name.startswith("kills:")}
        # (com as duas línguas na coluna, ou nenhuma, é a nova: a lista da oficial só aceita ela)
        side = self.columns["side"] - 1
        seen = {_plain(_text(row[side])) for row in rows if side < len(row)}
        old, new = ({_plain(name) for name in names} & seen for names in (SIDES, SIDES.values()))
        self._sides = {} if old and not new else SIDES
        self._filled = [self._row_filled(row) for row in rows]
        self._starts = self._find_starts()
        self._blocks: dict[int, Block] = {}
        # células com fórmula: o script recusa o envio inteiro se uma delas vier. Uma fórmula na linha 2
        # pode encher a coluna toda (ARRAYFORMULA); a planilha com uma na linha 1 nem é aceita (``from_reply``)
        self._formulas = {(int(r), int(c)) for r, c in formulas}
        self._formula_columns = {c for r, c in self._formulas if r <= first}

    @classmethod
    def from_reply(cls, reply: dict) -> "Sheet":
        """A resposta do script para "ler" -> ``Sheet``. ``SheetProblem`` se ela não tem a aba."""
        header, rows = (reply or {}).get("cabecalho"), (reply or {}).get("linhas")
        if not isinstance(header, list) or not isinstance(rows, list) or not all(isinstance(r, list) for r in rows):
            raise SheetProblem((reply or {}).get("mensagem") or "a resposta da planilha veio incompleta; tente de novo")
        formulas = reply.get("formulas") or ()
        if any(int(r) == 1 for r, _ in formulas):
            # =IMPORTRANGE(...) na A1: escrever no meio do que ela enche apagaria a aba inteira
            raise SheetProblem("essa planilha é uma cópia que se atualiza sozinha (a linha 1 vem de uma fórmula): "
                               "use o link da planilha oficial")
        return cls(header, rows, int(reply.get("primeira") or 2), int(reply.get("maximo") or 0) or None, formulas,
                   int(reply.get("versao") or 0), _text(reply.get("aba")) or TAB)

    @property
    def needs_new_script(self) -> bool:
        """Os títulos são os em inglês, e o código colado no Google é de antes deles: recusa o pedido com uma dessas colunas."""
        return self.script < PICKS_SCRIPT and any(re.fullmatch("player|.*objective", _plain(t)) for t in self.header)

    def side(self, ours: str) -> str:
        """O lado ("Ataque", "Defesa" ou "") na língua dos que já estão na aba."""
        return self._sides.get(ours, ours)

    def _find_columns(self) -> dict[str, int]:
        found: dict[str, int] = {}
        twice = []
        for i, title in enumerate(self.header, start=1):
            name = _TITLES.get(_plain(title))
            if name in found:
                twice.append(_text(title))
            elif name:
                found[name] = i
        if twice:
            raise SheetProblem(f'a aba "{self.tab}" tem duas colunas com o título {", ".join(twice)}: '
                               f"não sei em qual gravar")
        missing = [_field_title(f) for f in FIELDS if f not in found]
        if missing:
            raise SheetProblem(f'não achei na aba "{self.tab}" {"a coluna" if len(missing) == 1 else "as colunas"} '
                               f'{", ".join(missing)}: o título mudou?')
        if self.script >= PICKS_SCRIPT:
            picks = [_PICK_TITLES.get(_plain(title)) for title in self.header]
            found |= {name: picks.index(name) + 1 for name in PICKS if picks.count(name) == 1}
        return found

    @property
    def missing_picks(self) -> list[str]:
        """As colunas dos personagens que não dá para usar (não há nenhuma com o título, ou há duas)."""
        return [title for name, title in PICKS.items() if name not in self.columns]

    def without_picks(self) -> "Sheet":
        """A mesma planilha, para o plano que não mexe nos personagens."""
        out = object.__new__(Sheet)
        out.__dict__.update(self.__dict__, columns={name: c for name, c in self.columns.items() if name not in PICKS})
        return out

    def _row_filled(self, row: list) -> bool:
        """A linha tem alguma coisa além do Round Number e das colunas de fórmula? (o 0 numa coluna que o
        programa não conhece não conta: pode ser uma fórmula; nem o das kills: ninguém matou)"""
        return any(self._counts(i, v) for i, v in enumerate(row) if v is not False and v != "")

    def _counts(self, i: int, value) -> bool:
        """O valor da coluna (0 = A) conta como coisa preenchida?"""
        return i not in self._ignored and _has(value) and (
            i in self._known or isinstance(value, (str, bool)) or value != 0)

    def _find_starts(self) -> list[int]:
        """As linhas em que começa um bloco: 12 seguidas com Round Number de 1 a 12."""
        col = self.columns["round"] - 1
        numbers = [_whole(row[col]) if col < len(row) else None for row in self.rows]
        starts, i, wanted = [], 0, list(range(1, BLOCK + 1))
        while i + BLOCK <= len(numbers):
            if numbers[i] == 1 and numbers[i:i + BLOCK] == wanted:
                starts.append(self.first + i)
                i += BLOCK
            else:
                i += 1
        return starts

    # ---------------------------------------------------------------- leitura

    def cell(self, row: int, col: int):
        """O valor da célula (coluna 1 = A); "" fora do que foi lido."""
        if not (self.first <= row < self.first + len(self.rows)) or col < 1:
            return ""
        line = self.rows[row - self.first]
        value = line[col - 1] if col <= len(line) else ""
        return "" if value is None else value

    def get(self, row: int, name: str):
        """O valor do campo (``FIELDS``) na linha."""
        return self.cell(row, self.columns[name])

    def locked(self, row: int, col: int) -> bool:
        """A célula vem de uma fórmula? Nela o programa não escreve."""
        return col in self._formula_columns or (row, col) in self._formulas

    @property
    def last_row(self) -> int:
        return self.first + len(self.rows) - 1

    @property
    def last_filled(self) -> int:
        """A última linha com alguma coisa preenchida (``first`` - 1 se nenhuma)."""
        return next((self.first + i for i in range(len(self._filled) - 1, -1, -1) if self._filled[i]), self.first - 1)

    @property
    def filled_rounds(self) -> int:
        """Quantos rounds já têm W/L (para o "Testar e salvar")."""
        return sum(1 for b in self.blocks for _ in b.results)

    @property
    def next_row(self) -> int:
        """Daqui para baixo não há nada preenchido."""
        return self.last_filled + 1

    def next_free(self) -> int | None:
        """A primeira linha do bloco livre onde entra o próximo mapa novo; None se não há nenhum."""
        last = self.last_filled
        return next((s for s in self._starts if s > last), None)

    def written(self, start: int) -> bool:
        """O bloco tem alguma coisa preenchida? (o Round Number e as colunas de fórmula não contam)"""
        first = start - self.first
        return any(self._filled[first:first + BLOCK])

    @property
    def blocks(self) -> list[Block]:
        for start in self._starts:
            if start not in self._blocks:
                self._blocks[start] = self._read_block(start)
        return [self._blocks[start] for start in self._starts]

    def block(self, start: int) -> Block:
        if start not in self._blocks:
            self._blocks[start] = self._read_block(start)
        return self._blocks[start]

    def _read_block(self, start: int) -> Block:
        first = start - self.first
        if not any(self._filled[first:first + BLOCK]):
            return Block(start)
        rows = range(start, start + BLOCK)

        def values(name: str) -> list:
            return [v for v in (self.get(r, name) for r in rows) if _has(v) and not _placeholder(v)]

        team, teams = _common([_text(v) for v in values("team")], lambda v: _plain(v) or v)
        name, names = _common([_text(v) for v in values("map")], canonical_map)
        days = [d for d in map(_day, values("date")) if d]
        day = Counter(days).most_common(1)[0][0] if days else None
        mixed = [what for what, bad in (("time", teams), ("dia", len(set(days)) > 1), ("mapa", names)) if bad]
        results = tuple((n, letter) for n, r in enumerate(rows, start=1) if (letter := _letter(self.get(r, "result"))))
        allowed = {self.columns[f] - 1 for f in ("team", "date", "tier", "url") if f in self.columns}
        bare = bool(team) and not name and not any(
            self._counts(i, v) for r in rows for i, v in enumerate(self.rows[r - self.first]) if i not in allowed)
        return Block(start, team, day, name, canonical_map(name) if name else "", results, " e ".join(mixed), bare)

    # ---------------------------------------------------------------- mudança virtual

    def apply(self, cells) -> "Sheet":
        """Outra ``Sheet`` com as células gravadas (nada vai para a planilha). ``SheetProblem`` se o
        ``before`` de alguma não é o valor de agora, como o script faria."""
        cells = list(cells)
        out = object.__new__(Sheet)
        out.__dict__.update(self.__dict__)
        out.rows = list(self.rows)
        out._filled = list(self._filled)
        copied: set[int] = set()
        for c in cells:
            if not _same_value(self.cell(c.row, c.col), c.before):
                raise SheetProblem(f"a célula da linha {c.row}, coluna {c.column}, mudou depois da leitura")
            i = c.row - self.first
            if not 0 <= i < len(self.rows):
                raise SheetProblem(f"a linha {c.row} está fora do que foi lido")
            if i not in copied:
                copied.add(i)
                out.rows[i] = list(self.rows[i]) + [""] * (len(self.header) - len(self.rows[i]))
            out.rows[i][c.col - 1] = c.after
        for i in copied:
            out._filled[i] = out._row_filled(out.rows[i])
        touched = {i + self.first for i in copied}
        out._blocks = {s: b for s, b in self._blocks.items() if touched.isdisjoint(range(s, s + BLOCK))}
        return out


# --------------------------------------------------------------------------
# Qual bloco é o do mapa
# --------------------------------------------------------------------------

def plan(sheet: Sheet, maps: list[MapOut], yes=(), hold=None, around=(), marked=(), fresh=(), times=None, places=None,
         at_home=None) -> list[MapPlan]:
    """O plano de cada mapa, na ordem de ``maps``.

    Os mapas são planejados do dia mais antigo para o mais novo, cada um sobre a planilha já com os
    anteriores (dois vídeos da mesma partida vão para o mesmo bloco, dois mapas novos para dois
    blocos). Primeiro os sem dúvida, que são gravados sozinhos; depois os com ``confirm``, que assim
    não deixam um buraco se ele não confirmar.

    ``yes``: as posições (em ``maps``) dos mapas que ele confirmou. Depois do sim, leia a planilha de novo e
    chame ``plan`` com os MESMOS mapas e com ``yes``: o mapa confirmado sai sem ``confirm``, no lugar certo
    (o que já foi gravado não aparece mais em ``fills``). ``hold``: os que esperavam e ele não marcou (posição -> a
    dúvida que ele leu). Continuam esperando mesmo que a dúvida tenha sumido (o time novo que outro sim já gravou).
    Com ``CHOOSE`` no lugar da dúvida, o mapa só espera ele escolher.

    ``around``: as posições dos mapas do mesmo vídeo que ele não mandou enviar. Só ajudam a achar o lugar dos
    outros (o mesmo mapa duas vezes no vídeo), e não saem na lista.

    ``marked`` (0.17.62): as posições dos mapas de vídeo marcado como scrim nova. O mapa que não bate com nada na
    planilha vai para o espaço novo sem a pergunta "é scrim nova?". A marca nunca força o espaço novo: a procura pelo time,
    dia e mapa vem antes, e o que bate em parte é perguntado do mesmo jeito.

    ``fresh``: as posições dos que ele respondeu "é scrim nova, usar espaço novo" (a 2ª saída, ``MapPlan.fresh``). O mapa vai
    para o espaço novo sem a pergunta do bloco; as outras dúvidas (o time que nunca apareceu) continuam com o sim. Mande-as
    em todas as chamadas seguintes do envio: gravado o bloco novo, é ele que a procura acha.

    A pergunta de um mapa (``MapPlan.confirm``) tem uma ou duas saídas:
    - ``kind`` "existente" ou "reservado" e ``fresh`` com texto: o programa achou UM bloco que bate em parte (``rows``). O sim
      (``yes``) é "é este bloco": time, mapa e data só entram em célula vazia. A 2ª saída é o espaço novo (``fresh``). Também o
      bloco da trinca certa em que os W/L ou os links dizem que pode ser outra partida;
    - ``kind`` "novo" e ``fresh`` com texto (``ONLY_FRESH``): só há a saída do espaço novo, e o sim quer dizer "é scrim nova"
      (nada bate e o vídeo não está marcado, ou mais de um bloco pode ser o do mapa: a pergunta mostra todos);
    - ``fresh`` vazio: a pergunta de sempre, só com o sim.

    ``places`` (0.17.67): {posição: (a opção que ele marcou, a pergunta que ele leu)}, quando mais de um bloco pode ser o do mapa
    (``MapPlan.options``). Só vale enquanto o bloco continua como a pergunta dizia. ``at_home``: {posição: a linha da Homepage que
    já é a do mapa}, para a pergunta dizer.

    ``times``: o Tier e a região de cada time em cada dia (``regioes_tiers.Times``); None = ele não disse nada.

    Gravar primeiro os ``fills`` e depois as sobreposições marcadas: o ``before`` delas já conta com os
    ``fills``. ``SheetProblem`` se nenhum mapa coube na planilha; se só alguns não couberam, eles saem
    como "fora"."""
    return _Planner(sheet, _with_other_video(list(maps)), set(yes), hold, around, marked, fresh, times, places, at_home).run()


def _with_other_video(maps: list[MapOut]) -> list[MapOut]:
    """O Objetivo que nenhum dos vídeos da mesma partida sabe de quem é. "Ninguém plantou" não deixa nada na planilha: sem
    isto, um vídeo limparia o "?" do outro a cada envio. O nome que um sabe serve para o que não sabe. Sem nome, o que viu o
    plant vale mais que o "ninguém" do outro ("?"), e o "ninguém" vale mais que o que não leu. Com os personagens também: o
    que um sabe serve para o outro (menos para a pasta de uma versão que não os lia: ela não põe nada)."""
    out = list(maps)
    for i, m in enumerate(maps):
        others = [o for o in maps if o is not m and _other_video_of(m, o)]
        rounds = []
        for r in m.rounds if others else ():
            told = [x for o in others for x in o.rounds if x.round == r.round and x.in_video and r.in_video]
            named = [x.obj for x in (r, *told) if any((x.obj or {}).values())]
            if named:
                r = replace(r, obj=named[0], unsure=r.unsure - {"obj"}) if r.obj is None else r
            elif any("obj" in x.unsure for x in (r, *told)):
                r = replace(r, obj=None, unsure=r.unsure | {"obj"})
            elif r.obj is None:
                r = replace(r, obj=next((x.obj for x in told if x.obj is not None), None))
            if told and reads_picks(m.rounds):
                known = {who: pick for x in reversed(told) for who, pick in x.picks.items()} | r.picks
                r = replace(r, picks=known, unsure=r.unsure - {f"pick:{who}" for who in known})
            rounds.append(r)
        if others:
            out[i] = replace(m, rounds=tuple(rounds))
    return out


def _other_video_of(m: MapOut, o: MapOut) -> bool:
    """Os dois mapas são a mesma partida, em dois vídeos? O mesmo nome, o mesmo dia (ou o vizinho) e os mesmos W/L."""
    if m.map != o.map or m.video == o.video or not m.date or not o.date:
        return False
    theirs = {r.round: r.result for r in o.rounds}
    pairs = [(r.result, theirs.get(r.round)) for r in m.rounds if r.result and theirs.get(r.round)]
    return (abs((dt.date.fromisoformat(m.date) - dt.date.fromisoformat(o.date)).days) <= 1 and len(pairs) >= 3
            and sum(a != b for a, b in pairs) <= 1)


class _Planner:
    SAME_PLACE = "no mesmo bloco"

    def __init__(self, sheet: Sheet, maps: list[MapOut], yes: set[int], hold: dict[int, str] | None = None, around=(),
                 marked=(), fresh=(), times=None, places=None, at_home=None):
        self.original = sheet
        self.answered = places or {}, at_home or {}      # (como vieram, para a cópia de ``_as_shown``)
        self.places, self.at_home = ({id(maps[i]): x for i, x in at.items() if 0 <= i < len(maps)} for at in self.answered)
        self.times = times or None                       # (vazio é o mesmo que nada)
        self.sheet = sheet                               # com o que já foi planejado
        self.maps = maps
        self.yes = yes
        self.hold = hold or {}
        self.around = set(around)
        self.asked_for = tuple(marked), tuple(fresh)     # (como vieram, para a cópia de ``_as_shown``)
        # os mapas (o ``id``) de vídeo marcado como scrim nova, e os que ele mandou para o espaço novo
        self.marked, self.fresh = ({id(maps[i]) for i in at if 0 <= i < len(maps)} for at in self.asked_for)
        self.teams = self._sheet_teams()                 # como estava antes deste envio
        self.origin: dict[tuple[int, int], str] = {}     # célula preenchida agora -> o vídeo dela
        self.pending: dict[int, str] = {}                # bloco usado por um mapa ainda sem confirmação -> vídeo
        self.used: dict[int, list[MapOut]] = {}          # bloco -> os mapas que já foram para ele
        self.later: set[int] = set()                     # os confirmados que pegam lugar depois dos mapas sem dúvida
        self.shown: dict[int, int | None] = {}           # confirmado (o ``id``) -> a linha que a janela mostrava (None: nova)
        self.asked: dict[int, str] = {}                  # confirmado -> a pergunta que a janela fazia
        self.his = {b.start for b in sheet.blocks if b.start < sheet.next_row}      # o que já está na planilha
        self.no_room = ""
        self._opponents: dict[tuple, dict[str, str]] = {}     # vídeo -> o time de cada mapa pelo dia

    def run(self) -> list[MapPlan]:
        if self.yes:
            self._as_shown()
        order = sorted(range(len(self.maps)), key=lambda i: (self.maps[i].date is None, self.maps[i].date or ""))
        plans: dict[int, MapPlan] = {}
        waiting: dict[int, tuple[str, MapPlan]] = {}     # o mapa que espera -> (a dúvida, o plano sem os outros que esperam)
        for i in sorted(order, key=lambda i: i in self.later):
            p = self._one(self.maps[i])
            if i in self.around:
                if p.kind == "existente" and not p.confirm:
                    self.used.setdefault(p.rows[0], []).append(p.out)
                continue
            if i in self.yes and self._moved(p):         # (o sim era para outro lugar: pergunta de novo)
                del self.shown[id(p.out)]
                p = self._one(self.maps[i])
                p.confirm = p.confirm or self.asked.get(i) or CHOOSE
            elif i in self.yes and p.kind != "fora" and (asked := self.asked.get(i, p.confirm)):
                p.agreed, p.confirm = asked, ""
                p.notes.insert(0, f"confirmado por você: {p.agreed}")
            held = self.hold.get(i, "")
            why = p.confirm or (held if p.fills or p.clashes and held != CHOOSE else "")
            if why and p.kind != "fora":
                waiting[i] = why, p
            else:
                plans[i] = p
                self._commit(p)
        for i, (why, alone) in waiting.items():
            p = self._one(self.maps[i])
            if why == CHOOSE and not (p.confirm or p.fills) and p.rows and p.rows[0] not in self.pending:
                plans[i] = p                     # (o outro vídeo da partida, que ele escolheu, já preenche tudo)
                self._commit(p)
                continue
            if p.kind != "fora":
                if p.confirm in ("", NEW_SCRIM):     # (sem outra dúvida: a de antes, ou a do lugar que ficou para outro)
                    asked, p.confirm = p.confirm, self._still(p.confirm or why, alone, p)
                    p.same = p.same if p.confirm == asked else ""
                if p.confirm == CHOOSE and p.rows[0] in self.pending:
                    p.notes.append(f'vai {self.SAME_PLACE} do vídeo "{self.pending[p.rows[0]]}": é a mesma partida')
                elif p.rows and p.rows[0] in self.pending:
                    p.same = ""
                    p.confirm += (f'; vai {self.SAME_PLACE} do vídeo "{self.pending[p.rows[0]]}", que também espera a '
                                  f"confirmação: confirme os dois")
            plans[i] = p
            self._commit(p, pending=True)
        if self.no_room and not any(p.rows for p in plans.values()):
            raise SheetProblem(self.no_room)
        return [plans[i] for i in range(len(self.maps)) if i not in self.around]

    def _as_shown(self) -> None:
        """O plano como ele o viu, antes do sim: o mapa confirmado vai para o lugar que a janela mostrava (ou para um
        novo, se era o que ela dizia), e não passa na frente dos que não têm dúvida."""
        hold = {**dict.fromkeys(self.yes, CHOOSE), **self.hold}
        shown = type(self)(self.original, self.maps, set(), hold, self.around, *self.asked_for, self.times, *self.answered).run()
        plans = dict(zip((i for i in range(len(self.maps)) if i not in self.around), shown))
        for i in self.yes & plans.keys():
            if rows := plans[i].rows:
                self.shown[id(self.maps[i])] = rows[0] if rows[0] in self.his else None
            if plans[i].confirm not in ("", CHOOSE):
                self.later.add(i)
                self.asked[i] = plans[i].confirm

    def _lines(self, out: MapOut) -> list:
        """Os lugares em que o mapa pode entrar (o do confirmado é o que ele viu, ou um dos que este envio cria)."""
        if id(out) not in self.shown:
            return self.sheet.blocks
        row = self.shown[id(out)]
        return [x for x in self.sheet.blocks if x.start == row or row is None and x.start not in self.his]

    def _moved(self, p: MapPlan) -> bool:
        """O plano do mapa confirmado põe ele num lugar que a janela não mostrava?"""
        if id(p.out) not in self.shown or p.rows is None:
            return False
        row = self.shown[id(p.out)]
        return p.rows[0] in self.his if row is None else p.rows[0] != row

    def _still(self, why: str, alone: MapPlan, p: MapPlan) -> str:
        """A dúvida do mapa (a de ``alone``, ou a que ele leu), agora que os outros já têm lugar.

        Se o bloco da dúvida ficou para outro mapa deste envio (os dois batem em parte com ele, e a pergunta do bloco está no
        outro), a pergunta deixa de ser a do bloco: o sim dela responderia por linhas que não são as do plano. Ela diz que as
        linhas também podem ser deste mapa e onde responder, e a saída que sobra é a do espaço novo."""
        if why == CHOOSE or not alone.rows or alone.kind == "novo" or p.rows == alone.rows:
            return why
        there = [m for m in self.used.get(alone.rows[0], ()) if m is not p.out]
        if not there:
            return why
        same = canonical_map(there[0].map) == canonical_map(p.out.map)
        text = (f"as linhas {alone.rows[0]} a {alone.rows[1]} também podem ser deste mapa, e a pergunta delas está no "
                f"{'outro ' if same else ''}{self._map_name(there[0].map)[0]}. Se forem deste mapa, responda lá que não é e "
                f"envie. ")
        if p.kind == "novo":
            p.fresh = ONLY_FRESH
            return text + "Se não forem, é scrim nova"
        return text + f"Se não forem, este mapa vai para as linhas {p.rows[0]} a {p.rows[1]}"

    def _commit(self, p: MapPlan, pending: bool = False) -> None:
        if p.rows is None:
            return
        _check_cells(self.sheet, p, self._writable())
        self.sheet = self.sheet.apply(p.fills)
        for c in p.fills:
            if _same_value(c.after, 0):          # (o 0 ao lado das kills que ele pôs: o round continua sendo dele)
                continue
            for col in self._group(c.col):
                self.origin.setdefault((c.row, col), p.out.video)
        self.used.setdefault(p.rows[0], []).append(p.out)
        if pending:
            self.pending.setdefault(p.rows[0], p.out.video)

    def _writable(self) -> set[int]:
        return {self.sheet.columns[f] for f in (*WRITABLE, *(["tier"] if self.times else [])) if f in self.sheet.columns}

    def _group(self, col: int) -> list[int]:
        """As colunas preenchidas junto com esta: um kill (ou uma morte) preenchido agora diz que os 0 e as
        caixinhas desmarcadas do round também são deste envio; o mesmo no Objetivo."""
        name = next(f for f, c in self.sheet.columns.items() if c == col)
        for kinds in (("kills", "died"), ("obj",)):
            if name.split(":")[0] in kinds:
                return [self.sheet.columns[f"{kind}:{who}"] for kind in kinds for who in PLAYERS]
        return [col]

    # ---------------------------------------------------------------- time

    def _sheet_teams(self) -> list[Block]:
        """Um bloco por time da planilha, o mais recente dele: a grafia de um bloco novo."""
        latest: list[Block] = []
        blocks = [b for b in self.original.blocks if b.team]
        for b in sorted(blocks, key=lambda b: (b.date or dt.date.min, b.start), reverse=True):
            if not any(_same(b.team, x.team) for x in latest):
                latest.append(b)
        return latest

    def _latest(self, team: str) -> Block | None:
        return next((b for b in self.teams if _same(team, b.team)), None)

    def _day_opponents(self, out: MapOut) -> dict[str, str]:
        """``answers.video_opponents``: o time do dia, quando o do título não está na planilha e todos os
        mapas do vídeo batem com o dia e o mapa, sem dúvida nenhuma."""
        group = _video_key(out)
        if group not in self._opponents:
            keys = [AnswerKey(b.team, b.date, b.key, position=i)
                    for i, b in enumerate(self.original.blocks) if b.team and b.date]
            names = [m.map for m in self.maps if _video_key(m) == group]
            self._opponents[group] = video_opponents(names, out.date, out.opponent, keys)[0]
        return self._opponents[group]

    def _alike(self, out: MapOut) -> str:
        """O único time de nome parecido com o do título ("VP" -> "Virtus Pro"), entre os que a planilha tem no
        dia ou, sem nenhum, em qualquer dia; "" se há mais de um."""
        found = [b.team for b in self.teams
                 if opponent_score(out.opponent, b.team) >= 1.5 and _squad(out.opponent) == _squad(b.team)]
        day = dt.date.fromisoformat(out.date)
        today = [t for t in found if any(b.date == day and _same(t, b.team) for b in self.original.blocks)]
        found = today or found
        return found[0] if len(found) == 1 else ""

    # ---------------------------------------------------------------- um mapa

    def _one(self, out: MapOut) -> MapPlan:
        latest = self._latest(out.opponent) if out.opponent else None
        label = _label(latest.team if latest else out.opponent, out.date, self._map_name(out.map)[0])
        why = _outside(out)
        if why:
            return MapPlan(out, out.video if out.problem else label, None, "fora", notes=[why])
        doubts: list[str] = []
        notes: list[str] = []
        soft = ""                                # dúvida só do nome: some quando os W/L batem
        team = latest.team if latest else out.opponent
        known = latest is not None
        new = id(out) in self.fresh              # ele respondeu "é scrim nova, usar espaço novo"
        guessed = False                          # o time não é o do título: o bloco bate só em parte
        self.options, unknown = (), None
        if not out.opponent:
            team, why = self._team_by_day(out)
            if not team:
                return MapPlan(out, label, None, "fora", notes=[why])
            soft, known = why, True
        elif not known:
            by_day = "" if new else self._day_opponents(out).get(canonical_map(out.map))
            alike = "" if by_day else self._alike(out)
            if by_day:
                team, known, guessed = by_day, True, True
                doubts.append(f'o adversário do título ("{out.opponent}") não é o da planilha ("{by_day}"): casou pelo '
                              f"dia e pelo mapa")
            elif alike:
                team, known, guessed = alike, True, True
                soft = f'o adversário do título ("{out.opponent}") não está na planilha: parece ser "{alike}"'
        other_match = False                      # o bloco é do mesmo time, dia e mapa, e pode ser de outra partida
        block, kind, why, partly = self._find(out, team, notes, proof=new and guessed)
        doubts += why
        if kind == "fora":
            return MapPlan(out, label, None, "fora", notes=[*notes, *why])
        name, listed = self._map_name(out.map)
        if kind == "existente":
            agree, wrong = _compare(block, out)
            if soft and not _sure(agree, wrong):
                doubts.append(soft)
            against, same_link = self._against(block, out)
            if against:
                other_match = True
                doubts.append(f"a planilha é diferente do programa em {', '.join(against)}: pode ser outra partida")
            elif not doubts and not agree and not wrong and not same_link:
                notes.append(f"as {block.lines} não tinham nenhum W/L para conferir se é mesmo esta partida")
            if block.mixed:
                doubts.append(f"as {block.lines} têm mais de um {block.mixed}")
            team = block.team or team
            name = block.map or name
        else:
            if soft:
                doubts.append(soft)
            if not known:
                unknown = f'o time "{_safe_text(team)}" nunca apareceu na planilha, e é com esse nome que ele entra'
                doubts.append(unknown)
            if not listed:
                doubts.append(f'o mapa "{name}" não está na lista de mapas da planilha')
            if kind == "reservado":
                team = block.team
        p = MapPlan(out, _label(team, block.date or out.date, name), (block.start, block.end), kind, notes=notes)
        # o bloco novo de um vídeo sem a marca: o sim dele quer dizer "é scrim nova" (e, sem outra dúvida, é essa a pergunta)
        asks = ASK_NEW and kind == "novo" and not new and id(out) not in self.marked
        if asks and not doubts:
            doubts.append(ON_HOME.format(self.at_home[id(out)]) if id(out) in self.at_home else NEW_SCRIM)
        if id(out) in self.places and kind == "existente":       # (o que ele leu antes de marcar o bloco já está respondido)
            doubts = [d for d in doubts if d not in self.places[id(out)][1]]
        p.confirm = "; ".join(dict.fromkeys(doubts))
        p.options = self.options if kind == "novo" and partly else ()
        p.same = self._shared(p, team, unknown)
        day = block.date or dt.date.fromisoformat(out.date)
        _Writer(self.sheet, p, self.origin, {"team": _safe_text(team), "map": _safe_text(name),
                                             "date": day.isoformat()}, self.times).write()
        if p.confirm and not p.fills and not p.clashes:
            p.notes.insert(0, p.confirm)         # não há o que gravar: nada a perguntar
            p.confirm = ""
        if p.confirm and kind == "novo":
            p.fresh = ONLY_FRESH if asks or partly else ""
        elif p.confirm:
            p.fresh = FRESH if partly or guessed or other_match else ""
        return p

    def _shared(self, p: MapPlan, team: str, unknown: str | None) -> str:
        """A pergunta é a mesma para os outros mapas do vídeo (o time novo, a scrim nova, os espaços reservados do dia)?"""
        doubts = set(p.confirm.split("; ")) if p.confirm else set()
        if p.kind == "novo" and doubts and doubts <= {unknown, NEW_SCRIM}:
            return "; ".join([p.kind, _plain(team), *sorted(doubts)])
        return f"{p.kind}; {_plain(team)}" if p.kind == "reservado" and p.confirm == RESERVED.format(_lines(p.rows)) else ""

    def _against(self, block: Block, out: MapOut) -> tuple[list[str], bool]:
        """O que diz que o bloco é de OUTRA partida (dia ou nome de mapa trocado), do mesmo time: W/L, lados,
        primeiros duelos e links que não batem com os do programa. E se algum link é do mesmo vídeo, no mesmo lugar.

        Com menos de ``WL_SURE`` W/L comparados, 1 diferente em 3 já conta. Nos duelos e nos links (que o programa
        e o analista também erram) tem que ser a maioria; e os duelos só contam quando os W/L não bastam: num vídeo
        de imagem ruim, o programa erra quase todos os do mapa certo."""
        agree, wrong = _compare(block, out)
        sides, openings, links, far = [], [], [], []
        duels = 0
        for r in out.rounds:
            row = block.start + r.round - 1
            side = side_of(self.sheet.get(row, "side"))
            if r.side and side and side != r.side:
                sides.append(r.round)
            duel = opening_value(_text(self.sheet.get(row, "op_name")), _text(self.sheet.get(row, "op_kind")))
            if r.op and duel:
                duels += 1
                if duel != (r.op[1], r.op[0]):
                    openings.append(r.round)
            theirs, ours = _link(self.sheet.get(row, "url")), _link(r.url)
            if theirs and ours and theirs[0] == ours[0]:
                links.append(r.round)
                if abs(theirs[1] - ours[1]) > LINK_FAR_S:
                    far.append(r.round)
        few = agree + len(wrong) < WL_SURE and 3 * len(wrong) >= agree + len(wrong)
        found = [(wrong, "W/L", len(wrong) >= WL_ASK or few), (sides, "lados", len(sides) >= SIDES_ASK),
                 (openings, "primeiros duelos",
                  len(openings) >= OPENINGS_ASK and 2 * len(openings) > duels and not _sure(agree, wrong)),
                 (far, "links", len(far) >= LINKS_ASK and 2 * len(far) > len(links))]
        return ([f"{len(rounds)} {what} ({'round' if len(rounds) == 1 else 'rounds'} {_rounds_text(rounds)})"
                 for rounds, what, enough in found if rounds and enough], len(links) > len(far))

    def _map_name(self, name: str) -> tuple[str, bool]:
        """O mapa como a planilha escreve, e se ele está na lista dela."""
        key = canonical_map(name)
        for listed in SHEET_MAPS:
            if canonical_map(listed) == key:
                return listed, True
        used = [b.map for b in self.original.blocks if b.map and b.key == key]
        from .report import sheet_map_name

        return (used[-1], True) if used else (sheet_map_name(name), False)

    def _team_by_day(self, out: MapOut) -> tuple[str, str]:
        """O time do bloco do mesmo dia e mapa, para o vídeo cujo título não diz o adversário: (time, dúvida),
        ou ("", por que não dá)."""
        day = dt.date.fromisoformat(out.date)
        key = canonical_map(out.map)
        blocks = [b for b in self.sheet.blocks if b.date == day and b.key == key and b.team]
        sure = [b for b in blocks if _sure(*_compare(b, out))]
        blocks = sure if len(sure) == 1 else blocks
        where = "o título do vídeo não diz o adversário, e a planilha"
        if not blocks:
            return "", f"{where} não tem {self._map_name(out.map)[0]} em {_day_text(day)}"
        teams = list(dict.fromkeys(b.team for b in blocks))
        if any(not _same(teams[0], t) for t in teams[1:]):
            return "", f"{where} tem esse mapa no dia contra mais de um time ({', '.join(teams)})"
        return teams[0], f'o título do vídeo não diz o adversário: casou pelo dia e pelo mapa com "{teams[0]}"'

    # ---------------------------------------------------------------- o bloco

    def _find(self, out: MapOut, team: str, notes: list[str],
              proof: bool = False) -> tuple[Block | None, str, list[str], bool]:
        """(bloco, "existente"/"reservado"/"novo"/"fora", dúvidas, bate só em parte?). Só acha: não preenche nada.

        O lugar é o do time, dia e mapa. Fora dessa trinca, só dois blocos são usados sem perguntar: o do dia vizinho com os
        W/L iguais (``NEAR_DAY``) e o que já tem os links deste mapa neste vídeo. O que bate em parte volta com a dúvida e com
        True: a pergunta ganha a 2ª saída (``FRESH``), e quem a escolheu (``self.fresh``) vem direto para o espaço novo, o
        primeiro bloco em branco depois de tudo o que está preenchido. Com mais de um bloco candidato, o plano é o do espaço
        novo e a dúvida mostra todos.

        ``proof``: o time é um palpite pelo nome parecido, e ele já respondeu que o bloco achado assim não é o do mapa. O
        bloco do dia só vale com a prova dos W/L ou dos links (é o bloco novo, depois de gravado)."""
        day = dt.date.fromisoformat(out.date)
        key = canonical_map(out.map)
        blocks = self._lines(out)
        same_map = [b for b in blocks if b.key == key and b.date]
        ours = [b for b in same_map if _same(team, b.team)]
        repeated = [b for b in ours if b.date == day and self._other_map_here(b, out)]
        on_day = [b for b in ours if b.date == day and b not in repeated
                  and (not proof or _sure(*_compare(b, out)) or self._linked(b, out, team))
                  and not (id(out) in self.fresh and self._against(b, out)[0])]      # (ele disse que é outra partida)
        if on_day:
            block, doubts = _choose(on_day, out)
            return block, "existente", doubts, False
        nearby = [b for b in ours if abs((b.date - day).days) == 1 and not self._other_map_here(b, out)]
        sure = [b for b in nearby if _sure(*_compare(b, out))] if NEAR_DAY else []
        if len(sure) == 1:
            notes.append(f"o dia da planilha é {_day_text(sure[0].date)} e o do vídeo {_day_text(day)}: os W/L batem")
            return sure[0], "existente", [], False
        # o bloco que já tem os links deste mapa (o reservado em que ele pôs o link; o que ele confirmou num envio anterior e
        # continua com outro dia, outro mapa ou o time escrito de outro jeito)
        linked = [b for b in blocks if b not in repeated and self._linked(b, out, team)]
        if len(linked) == 1:
            other = self._differs(linked[0], out, team)
            if other:
                notes.append(f"as {linked[0].lines} têm {other}, e os links delas são os deste mapa neste vídeo: é o lugar "
                             f"dele")
            return linked[0], "reservado" if linked[0].bare else "existente", [], False
        new = id(out) in self.fresh
        doubts: list[str] = []
        many = False
        if repeated:                             # (também para quem escolheu o espaço novo: é outra partida do mesmo mapa)
            doubts.append(f"o vídeo tem mais de um {self._map_name(out.map)[0]}, e o outro já ficou nas "
                          f"{repeated[0].lines}")
        if not new:
            # o time do título não jogou no dia, e o mapa está lá com os mesmos W/L contra outro: título errado
            if not any(b.date and abs((b.date - day).days) <= 1 and _same(team, b.team) for b in blocks):
                others = [b for b in same_map if b.date == day and b.team and _sure(*_compare(b, out))]
                if len(others) == 1:
                    return others[0], "existente", [
                        f'o adversário do título ("{out.opponent}") não é o da planilha ("{others[0].team}"): casou pelo '
                        f"dia, pelo mapa e pelos W/L"], True
            # os mesmos W/L no dia, em outro mapa (que não é nenhum dos deste envio): o nome do mapa pode estar errado
            sent = {canonical_map(m.map) for m in self.maps if m.date == out.date}
            doubts += [f"a planilha tem {b.map} contra {b.team} nesse dia ({b.lines}) com os mesmos W/L: o nome do mapa "
                       f"está certo?" for b in blocks if b.date == day and b.key and b.key not in sent
                       and _same(team, b.team) and _sure(*_compare(b, out))]

            def other_day(found: list[Block]) -> list[str]:
                return [f"a planilha já tem {b.map} contra {b.team} em {_day_text(b.date)} ({b.lines}), e o vídeo é de "
                        f"{_day_text(day)}" for b in found]

            # (o do dia vizinho com 3 ou mais W/L diferentes é outra partida)
            open_nearby = [b for b in nearby if len(_compare(b, out)[1]) < WL_OTHER]
            reserved = [b for b in blocks if b.bare and not b.mixed and _same(team, b.team)
                        and b.date and abs((b.date - day).days) <= 1 and self._links_fit(b, out)]
            today = [b for b in reserved if b.date == day]
            if today:
                # (22/12: usar sozinho; 28/12: "as linhas livres podem ser de outras scrims": vale o mais novo, pergunta)
                ask = [RESERVED.format(today[0].lines)]
                return today[0], "reservado", doubts + other_day(open_nearby) + (ask if ASK_RESERVED else []), ASK_RESERVED
            doubts += other_day(nearby)
            if open_nearby:
                return open_nearby[0], "existente", doubts, True
            if reserved:
                b = reserved[0]
                return b, "reservado", doubts + [f"o espaço reservado ({b.lines}) é do dia {_day_text(b.date)}, e o "
                                                 f"vídeo é de {_day_text(day)}"], True
        # começado e não terminado (por ele, ou por uma gravação que o Google cortou no meio). Quem escolheu o espaço novo só
        # volta para o que este envio começou a gravar: sem isso, a gravação cortada do bloco novo faria um segundo bloco
        cut = {row for row, _ in getattr(self.sheet, "ours", ())}
        half = [b for b in blocks if ((b.key == key and not b.team and b.date == day)
                                      or (b.key in (key, "") and b.date is None and _same(team, b.team)))
                and (not new or not cut.isdisjoint(range(b.start, b.start + BLOCK)))]
        if half:
            b = half[0]
            has, missing = ("o mapa", "o time") if not b.team else ("o mapa", "a data") if b.key else (
                "o time", "o mapa e a data")
            return b, "existente", doubts + [f"as {b.lines} têm {has} mas estão sem {missing}"], not new
        loose = self._loose(day, key, team)
        if loose:
            return None, "fora", [f"este mapa parece estar nas linhas {loose[0]} a {loose[-1]}, mas elas não têm o "
                                  f"Round Number de 1 a 12: confira essas linhas"], False
        if not new:
            # o que hoje abria um bloco novo sem perguntar: um candidato só é a pergunta do bloco; mais de um, a do espaço novo
            partly = self._partly(out, team, blocks, sent)
            option, read = self.places.get(id(out), ("", ""))
            for b, why in partly:                # (o que ele marcou, se o bloco ainda está como a pergunta dizia)
                if option == ITS.format(b.lines) and why in read:
                    return b, "existente", doubts, True
            if len(partly) == 1:
                return partly[0][0], "existente", doubts + [f"{partly[0][1]}: {ITS_PLACE}"], True
            if partly:
                many = True
                self.options = tuple(ITS.format(b.lines) for b, _ in partly)
                doubts.append(f"mais de um bloco da planilha pode ser o deste mapa ({' / '.join(why for _, why in partly)}). "
                              f"Marque qual é o dele, ou que é scrim nova")
            # nenhum lugar: um bloco novo, a não ser que a planilha pareça já ter a partida em outro dia
            for b in ours:
                agree, wrong = _compare(b, out)
                if b not in nearby and b not in repeated and agree >= WL_SURE and not wrong:
                    doubts.append(f"a planilha tem {b.map} contra {b.team} em {b.date.strftime('%m/%d/%y')} ({b.lines}) "
                                  f"com os mesmos W/L: pode ser a mesma partida")
            for b in same_map:
                # (o bloco que outro mapa deste envio criou ou ocupou: o de antes da planilha já foi perguntado acima)
                if (b.date == day and b not in ours and b.team and len(_compare(b, out)[1]) < WL_OTHER
                        and all(b is not x for x, _ in partly)):
                    other = (f"a planilha tem {b.map} em {_day_text(day)} contra {b.team} ({b.lines}), e os W/L não dizem que é "
                             f"outra partida")
                    if id(out) in self.marked:   # (o bloco de outro time nunca é o lugar, e a scrim nova ele já disse que é)
                        notes.append(f"{other}: se o jogo é esse, o adversário do título está errado")
                    else:
                        doubts.append(f"{other}: o adversário do título está certo?")
        start = self.sheet.next_free()
        if start is None:
            self.no_room = self._room_text()
            return None, "fora", [self.no_room], False
        teams = [b.end for b in blocks if b.team]
        if teams and start > max(teams) + BLOCK:
            notes.append(f"a linha {self.sheet.last_filled} tem alguma coisa preenchida, abaixo do último mapa: o "
                         f"bloco novo ficou depois dela")
        return self.sheet.block(start), "novo", doubts, many

    def _partly(self, out: MapOut, team: str, blocks: list[Block], sent: set[str]) -> list[tuple[Block, str]]:
        """Os blocos que batem em parte com o mapa e que, até a 0.17.61, não impediam o bloco novo: (bloco, o que ele tem).

        1. o mesmo time e mapa em outro dia (2 ou mais de diferença), sem nenhum W/L: linhas que ele adiantou. Com W/L é
           outra partida;
        2. o mesmo time e dia (ou o dia vizinho, como no "reservado"), com o mapa em branco e alguma coisa escrita (lado,
           bomb, strat): não é o "reservado", que é o bloco limpo;
        3. o mesmo time e dia com outro mapa, sem W/L (e que não é de nenhum mapa deste envio);
        4. alguma coisa escrita, sem time, dia nem mapa, abaixo do último mapa da planilha;
        5. sem o time, com o mesmo dia, ou com o mesmo mapa (sem dia, no dia ou no dia vizinho), e nada que contradiga o vídeo.

        O bloco de outro time nunca é um deles. Só o que já estava na planilha, e em que nenhum mapa deste envio entrou."""
        day = dt.date.fromisoformat(out.date)
        key = canonical_map(out.map)
        last = max((b.end for b in self.original.blocks if b.team), default=0)
        found = []
        for b in blocks:
            if b.start not in self.his or b.start in self.used or b.mixed or len(_compare(b, out)[1]) >= WL_OTHER:
                continue
            mine = _same(team, b.team)
            if mine and b.key == key and b.date and abs((b.date - day).days) > 1 and not b.results:
                found.append((b, f"as {b.lines} têm {b.map} contra {b.team} em {_day_text(b.date)}, sem nenhum W/L, e o vídeo "
                                 f"é de {_day_text(day)}"))
            elif mine and b.date and abs((b.date - day).days) <= 1 and not b.key and not b.bare:
                other = "" if b.date == day else f", e o vídeo é de {_day_text(day)}"
                found.append((b, f"as {b.lines} são de {b.team} em {_day_text(b.date)} e estão sem o mapa{other}"))
            elif mine and b.date == day and b.key not in ("", key) and b.key not in sent and not b.results:
                found.append((b, f"as {b.lines} são de {b.team} em {_day_text(day)}, com outro mapa ({b.map}) e sem nenhum "
                                 f"W/L"))
            elif not b.team and b.date is None and not b.key and b.start > last and self.sheet.written(b.start):
                found.append((b, f"as {b.lines} têm alguma coisa escrita, sem time, dia nem mapa"))
            elif not b.team and b.date == day and not b.key:
                found.append((b, f"as {b.lines} têm o dia {_day_text(day)}, sem o time e sem o mapa"))
            elif not b.team and b.key == key and b.date is None:
                found.append((b, f"as {b.lines} têm {b.map}, sem o time e sem o dia"))
            elif not b.team and b.key == key and abs((b.date - day).days) == 1:
                found.append((b, f"as {b.lines} têm {b.map} em {_day_text(b.date)}, sem o time, e o vídeo é de {_day_text(day)}"))
        return [(b, why + self._sample(b)) for b, why in found]

    def _sample(self, b: Block) -> str:
        """Alguma coisa que ele escreveu no bloco (o Strat, o que houver), para ele saber qual é: ' (nelas está "Plano A", em Strat)'."""
        known = {self.sheet.columns.get(name) for name in ("team", "date", "map", "round", "side", "tier", "url")}
        for row in range(b.start, b.start + BLOCK):
            for col, title in enumerate(self.sheet.header, 1):
                value = self.sheet.cell(row, col)
                if title and col not in known and isinstance(value, str) and _has(value) and not _asked(value):
                    return f' (nelas está "{_text(value)[:40].replace("; ", ", ")}", em {_text(title)})'
        return ""

    def _linked(self, block: Block, out: MapOut, team: str) -> bool:
        """O bloco já tinha, antes deste envio, o Round URL deste mapa neste vídeo (e nenhum outro)? É a prova de que o lugar é
        esse, a não ser que os W/L digam que é outra partida. Os links sozinhos não bastam: do time, dia e mapa que o bloco
        tem, só um pode ser diferente dos do vídeo (o que ele confirmou antes: outro dia, outro mapa ou o time com outro nome), e
        o bloco não pode ser o lugar (dia e mapa) de outro mapa deste envio."""
        if block.start not in self.his or block.start in self.used or len(_compare(block, out)[1]) >= WL_OTHER:
            return False
        day, key = dt.date.fromisoformat(out.date), canonical_map(out.map)
        other = [block.team and not _same(team, block.team), block.date and block.date != day, block.key and block.key != key]
        if sum(map(bool, other)) > 1:
            return False
        if block.key and block.date and any(m is not out and canonical_map(m.map) == block.key
                                            and m.date == block.date.isoformat() for m in self.maps):
            return False
        links = [self.sheet.get(row, "url") for row in range(block.start, block.start + BLOCK)]
        return any(_has(v) and not _placeholder(v) for v in links) and self._links_fit(block, out)

    def _differs(self, block: Block, out: MapOut, team: str) -> str:
        """O que o bloco tem de diferente do mapa do vídeo: "o dia 03/01", "o mapa Bank e o time Acme" ("" se nada)."""
        found = [(f"o time {block.team}", block.team and not _same(team, block.team)),
                 (f"o dia {_day_text(block.date)}", block.date and block.date != dt.date.fromisoformat(out.date)),
                 (f"o mapa {block.map}", block.key and block.key != canonical_map(out.map))]
        return " e ".join(text for text, other in found if other)

    def _other_map_here(self, block: Block, out: MapOut) -> bool:
        """Outro mapa DESTE vídeo já foi para o bloco? (dois Bank no mesmo vídeo são duas partidas)"""
        return any(_video_key(m) == _video_key(out) and _other_match(m, out) for m in self.used.get(block.start, ()))

    def _links_fit(self, block: Block, out: MapOut) -> bool:
        """O espaço reservado que já tem Round URL só serve se os links são deste mapa."""
        ours = {r.round: _link(r.url) for r in out.rounds}
        for n in range(1, BLOCK + 1):
            value = self.sheet.get(block.start + n - 1, "url")
            if not _has(value) or _placeholder(value):
                continue
            theirs, mine = _link(value), ours.get(n)
            if (theirs is None or mine is None or theirs[0] != mine[0]
                    or abs(theirs[1] - mine[1]) > BANS_S):
                return False
        return True

    def _loose(self, day: dt.date, key: str, team: str) -> list[int]:
        """Linhas do mapa fora de um bloco de 12 (o Round Number dele não vai de 1 a 12)."""
        inside = {r for b in self.sheet.blocks for r in range(b.start, b.start + BLOCK)}
        return [r for r in range(self.sheet.first, self.sheet.last_row + 1) if r not in inside
                and _day(self.sheet.get(r, "date")) == day and canonical_map(_text(self.sheet.get(r, "map"))) == key
                and _same(team, _text(self.sheet.get(r, "team")))]

    def _room_text(self) -> str:
        if self.sheet.last_row < self.sheet.max_row:
            return ("não achei um bloco livre nas linhas lidas da planilha: envie de novo depois de gravar os outros "
                    "mapas")
        return (f'não há mais linhas livres na aba "{self.sheet.tab}": crie mais linhas no fim dela, com o Round Number de 1 a '
                f"12, e envie de novo")


def _lines(rows: tuple[int, int]) -> str:
    return f"linhas {rows[0]} a {rows[1]}"


def _video_key(out: MapOut) -> tuple:
    return out.video, out.date, _plain(out.opponent)


def _other_match(a: MapOut, b: MapOut) -> bool:
    """Dois mapas de mesmo nome do mesmo vídeo são partidas diferentes? O mesmo vídeo enviado duas vezes
    (analisado em dois conjuntos) não é: os rounds começam no mesmo lugar, ou os W/L são os mesmos."""
    ours = {r.round: r for r in a.rounds}
    pairs = [(ours[r.round], r) for r in b.rounds if r.round in ours]
    links = [(x, y) for p, q in pairs if (x := _link(p.url)) and (y := _link(q.url))]
    if links:
        return not any(x[0] == y[0] and abs(x[1] - y[1]) <= 300 for x, y in links)
    return any(p.result != q.result for p, q in pairs)


def _outside(out: MapOut) -> str:
    """Por que o mapa não vai para a planilha ("" se vai)."""
    if out.problem:
        return out.problem
    if not out.rounds:
        return "o mapa não tem nenhum round"
    if not out.date or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", out.date) or _day(out.date) is None:
        return "o vídeo não tem data: não dá para saber de que dia é a partida"
    if _unnamed(out.map):
        return "o nome do mapa não foi lido"
    numbers = [r.round for r in out.rounds]
    if max(numbers) > BLOCK:
        return f"o mapa tem o round {max(numbers)}, e a planilha só tem lugar para {BLOCK}"
    if min(numbers) < 1 or len(set(numbers)) < len(numbers):
        return "os rounds do mapa estão com a numeração repetida ou errada"
    return ""


def _label(team: str, date, name: str) -> str:
    return " ".join(x for x in (team or "(sem adversário)", _day_text(date) if date else "(sem data)", name) if x)


def _compare(block: Block, out: MapOut) -> tuple[int, list[int]]:
    """(W/L iguais, rounds com W/L diferentes) entre a planilha e o programa, nos rounds que os dois têm."""
    ours = {r.round: r.result for r in out.rounds if r.result}
    both = [(n, letter == ours[n]) for n, letter in block.results if n in ours]
    return sum(same for _, same in both), [n for n, same in both if not same]


def _sure(agree: int, wrong: list[int]) -> bool:
    """É a mesma partida só pelos W/L?"""
    return agree + len(wrong) >= WL_SURE and len(wrong) <= 1


def _choose(blocks: list[Block], out: MapOut) -> tuple[Block, list[str]]:
    """O bloco certo entre os do mesmo time, dia e mapa: o de W/L que bate; sem um só, o mais parecido, com
    a dúvida."""
    if len(blocks) == 1:
        return blocks[0], []
    compared = [(b, *_compare(b, out)) for b in blocks]
    sure = [b for b, agree, wrong in compared if _sure(agree, wrong)]
    if len(sure) == 1:
        return sure[0], []
    possible = [b for b, _, wrong in compared if len(wrong) < WL_OTHER]
    if len(possible) == 1:
        return possible[0], []
    best = min(compared, key=lambda x: (len(x[2]) >= WL_OTHER, len(x[2]), -x[1], x[0].start))[0]
    places = " e ".join(f"{b.start} a {b.end}" for b in blocks)
    return best, [f"a planilha tem mais de um bloco deste mapa no dia (linhas {places}): escolhi as {best.lines}"]


# --------------------------------------------------------------------------
# As células de um mapa
# --------------------------------------------------------------------------

class _Writer:
    """Preenche ``fills``, ``clashes`` e ``notes`` de um plano, round a round."""

    def __init__(self, sheet: Sheet, p: MapPlan, origin: dict[tuple[int, int], str], keys: dict[str, object],
                 times=None):
        self.sheet = sheet
        self.p = p
        self.origin = origin
        self.keys = keys                         # time, mapa e data do bloco, como a planilha escreve
        self.times = times
        self.unread: dict[str, list[int]] = {}
        self.read: dict[int, list[str]] = {}     # round -> o que o programa leu e foi "?" (a conferência pôs em dúvida)
        self.locked: dict[str, None] = {}        # colunas com fórmula em que o programa teria o que escrever
        self.elsewhere: list[RoundOut] = []      # rounds com o link de outro vídeo na planilha

    def write(self) -> None:
        start = self.p.rows[0]
        rounds = {r.round: _with_unread(r, self.p.out.rounds) for r in self.p.out.rounds}
        for n in range(1, BLOCK + 1):
            row, r = start + n - 1, rounds.get(n)
            held = next((_text(v) for f in _ROUND_FIELDS if _placeholder(v := self.sheet.get(row, f))), "")
            if held:
                if r is not None:
                    self._whole_round(row, r, held)
                continue
            for name in _KEY_FIELDS:
                if not _has(self.sheet.get(row, name)) and _has(self.keys[name]):
                    self._fill(row, name, self.keys[name])
            if r is not None:
                self._round(row, r)
        self._other_video()
        self._tier()
        self._note_unread()
        for n, read in self.read.items():
            self.p.notes.append(f'round {n}: pus "?" no lugar do que o programa leu e ficou em dúvida ({", ".join(read)}): '
                                f"confira no vídeo")
        if self.p.out.no_picks:
            self.p.notes.append(self.p.out.no_picks)
        missing = [n for n in range(1, BLOCK + 1) if n not in rounds]
        if missing:
            self.p.notes.append(f"o programa não tem {'o round' if len(missing) == 1 else 'os rounds'} "
                                f"{_rounds_text(missing)}")
        if self.locked:
            self.p.notes.append(f"não escrevi em {', '.join(self.locked)}: a célula tem uma fórmula")

    def _tier(self) -> None:
        """O Tier do time no dia do jogo, nas linhas do mapa. O diferente que ele escreveu é uma pergunta só para o mapa. Na
        coluna de fórmula (a que puxa o da Homepage) não há o que escrever."""
        if not self.times or "tier" not in self.sheet.columns:
            return
        col, start = self.sheet.columns["tier"], self.p.rows[0]
        rows = [row for row in range(start, self.p.rows[1] + 1) if not self.sheet.locked(row, col)
                and not any(_placeholder(self.sheet.get(row, f)) for f in (*_ROUND_FIELDS, "tier"))]
        ours = self.times.tier(str(self.keys["team"]), dt.date.fromisoformat(str(self.keys["date"])))
        blank = [row for row in rows if not _has(self.sheet.cell(row, col))]
        if ours is None:
            if blank:
                self.p.notes.append(tag_unknown("Tier", str(self.keys["team"])))
            return
        for row in blank:
            self._fill(row, "tier", ours)
        other = [row for row in rows if row not in blank and not _same_tier(self.sheet.cell(row, col), ours)]
        if other:
            theirs = " e ".join(dict.fromkeys(_text(self.sheet.cell(row, col)) for row in other))
            numbers = [row - start + 1 for row in other]
            self._clash(min(self.p.out.rounds, key=lambda r: r.round), "Tier", theirs, str(ours),
                        [self._cell(row, "tier", ours) for row in other], TAG_NOTE, _rounds_text(numbers))

    # ---------------------------------------------------------------- ajudas

    def _cell(self, row: int, name: str, after) -> Cell:
        col = self.sheet.columns[name]
        return Cell(row, col, self.sheet.header[col - 1], self.sheet.cell(row, col), after)

    def _free(self, cells: list[Cell]) -> list[Cell]:
        """As células que mudam, sem as que vêm de uma fórmula."""
        changed = [c for c in cells if not _same_value(c.before, c.after)]
        self.locked.update({c.column: None for c in changed if self.sheet.locked(c.row, c.col)})
        return [c for c in changed if not self.sheet.locked(c.row, c.col)]

    def _fill(self, row: int, name: str, after) -> None:
        self.p.fills += self._free([self._cell(row, name, after)])

    def _held(self, r: RoundOut, name: str) -> bool:
        """O "?" deste campo entra no lugar de um valor que o programa leu (``RoundOut.held``)? A nota do round diz qual."""
        value = dict(r.held).get(name)
        if value:
            self.read.setdefault(r.round, []).append(f"{_HELD.get(name) or PICKS[name]} {value}")
        return bool(value)

    def _clash(self, r: RoundOut, what: str, theirs: str, ours: str, cells: list[Cell], note: str = "",
               rounds: str = "", same: tuple[Cell, ...] = ()) -> None:
        cells = self._free(cells)
        if not cells:
            return
        videos = list(dict.fromkeys(self.origin[c.row, c.col] for c in cells if (c.row, c.col) in self.origin))
        notes = [note] + [f'preenchido agora pelo vídeo "{v}"' for v in videos]
        theirs = theirs if what == "Round inteiro" else theirs[:SHOWN_TEXT]       # (esse já vem cortado, coisa por coisa)
        self.p.clashes.append(Clash(self.p.label, rounds or r.round, what, theirs, ours, tuple(cells), r.url,
                                    "; ".join(x for x in notes if x), same))

    # ---------------------------------------------------------------- um round

    def _round(self, row: int, r: RoundOut) -> None:
        with_kills = self._with_kills(row, r)    # (antes de o programa preencher)
        self._simple(row, r, "side", "Lado", self.sheet.side(r.side))
        self._simple(row, r, "result", "W/L", r.result, mark=not with_kills)
        if not r.in_video:
            return                               # jogado antes da gravação: só o W/L e o lado, que vêm do placar
        # ("Bombs vazias tem que aparecer como "?" pra eu dar ctrl F", 23/12: também no round em que ele já pôs kills)
        self._simple(row, r, "bomb", "Bomb", r.bomb, mark=True)
        self._picks(row, r)
        self._url(row, r)
        before, clashes = len(self.p.fills) + len(self.p.clashes), len(self.p.clashes)
        self._opening(row, r)
        kept = self._kills(row, r, with_kills)
        self._objective(row, r, with_kills)
        marked = "kills" in r.unsure and not with_kills and _kills_read(r)
        # (a marca das kills que veio só da conferência não tem o texto da coluna "Conferir kills")
        if (r.doubt or marked) and (kept or len(self.p.fills) + len(self.p.clashes) > before):
            read = f" (o programa leu {_kills_text(r.kills)})" if marked and any(r.kills.values()) else ""
            said = (r.doubt, "o que a planilha tem a mais ficou como está" if kept else "",
                    f'pus "?" nas kills{read}: confira no vídeo' if marked else "")
            self.p.notes.append(f"round {r.round}: " + "; ".join(text for text in said if text))
        elif ("kills" in r.unsure and with_kills and _kills_read(r)
              and any(x.what == "Kills" and x.round == r.round for x in self.p.clashes[clashes:])):
            # (as kills são dele, e as do programa, que a conferência marcou, só aparecem como diferença: ele sabe antes de trocar)
            self.p.notes.append(f"round {r.round}: as kills que o programa leu ({_kills_text(r.kills)}) ficaram em dúvida na "
                                f"conferência: confira no vídeo antes de trocar")

    def _simple(self, row: int, r: RoundOut, name: str, what: str, ours: str, mark: bool = False) -> None:
        """W/L, lado e bomb: vazio (ou "?") preenche; diferente, sem contar maiúsculas nem a língua do lado, é sobreposição.
        ``mark``: na dúvida, põe "?" na célula vazia."""
        value = self.sheet.get(row, name)
        meaning = {"result": _letter, "side": side_of}.get(name)

        def same(x) -> str:
            return meaning and meaning(x) or _plain(_text(x))

        if not ours:
            if not _has(value):
                unsure = mark and name in r.unsure
                if not (unsure and self._held(r, name)):
                    self.unread.setdefault(what + UNSURE if unsure else what, []).append(r.round)
                if unsure:
                    self._fill(row, name, UNSURE)
            return
        if not _has(value) or _asked(value):
            self._fill(row, name, ours)
        elif same(value) != same(ours):
            self._clash(r, what, _text(value), ours, [self._cell(row, name, ours)])

    def _picks(self, row: int, r: RoundOut) -> None:
        """Os personagens dos cinco: vazio (ou "?") preenche; o que o programa procurou e não sabe fica com "?", também no
        round que ele já preencheu, como a bomb. Os diferentes são uma pergunta só para o round, como as kills: dois
        jogadores não têm o mesmo personagem, e trocar o de um sem o do outro deixaria a dupla errada."""
        other, same = [], []
        for name in PICKS:
            if name not in self.sheet.columns:
                continue
            who, value = name.partition(":")[2], self.sheet.get(row, name)
            ours, blank = r.picks.get(who, ""), not _has(value)
            if not ours:
                if blank and name in r.unsure and (mark := self._free([self._cell(row, name, UNSURE)])):
                    if not self._held(r, name):
                        self.unread.setdefault("Personagem?", []).append(r.round)
                    self.p.fills += mark
            elif blank or _asked(value):
                fill = self._free([self._cell(row, name, ours)])
                self.p.fills += fill
                same += [replace(c, before=ours) for c in fill]
            elif _plain(_text(value)) != ours:
                other += [(who, _text(value), c) for c in self._free([self._cell(row, name, ours)])]
            else:
                same.append(self._cell(row, name, value))
        swaps = [c for *_, c in other]
        now, then = self._twins(row, r, same), self._twins(row, r, [*same, *swaps])
        if now and then:                         # (se a pergunta já resolve, ela basta)
            self.p.check.add(row)
            self.p.notes.append(f"round {r.round}: {now}: confira no vídeo")
        self._clash(r, "Personagens", ", ".join(f"{who} {value}" for who, value, _ in other),
                    ", ".join(f"{who} {c.after}" for who, _, c in other), swaps,
                    f"com a troca, {then}: confira no vídeo" if then and not now else "", same=tuple(same))

    def _twins(self, row: int, r: RoundOut, cells) -> str:
        """Os jogadores que ficam com o mesmo personagem no round com estas células gravadas ("" se nenhum). Não existe:
        um dos dois está errado, e pode ser o que ele escreveu, o do outro vídeo ou o daqui."""
        after = {c.col: c.after for c in cells}
        who_has: dict[str, list[str]] = {}
        for name in PICKS:
            col = self.sheet.columns.get(name)
            value = after.get(col, self.sheet.cell(row, col)) if col else ""
            if _has(value) and not _asked(value) and not _placeholder(value):
                who_has.setdefault(_plain(_text(value)), []).append(name.partition(":")[2])
        return "; ".join(f"{' e '.join(players)} ficam com o mesmo personagem ({pick})" for pick, players in who_has.items()
                         if len(players) > 1 and any(r.picks.get(who) == pick for who in players))

    def _url(self, row: int, r: RoundOut) -> None:
        value = self.sheet.get(row, "url")
        if not r.url:
            if not _has(value):
                self.unread.setdefault("Round URL", []).append(r.round)
            return
        if not _has(value):
            self._fill(row, "url", r.url)
            return
        theirs, ours = _link(value), _link(r.url)
        if theirs and ours and theirs[0] != ours[0]:
            self.elsewhere.append(r)
        elif theirs and ours:
            later = theirs[1] - ours[1]
            if abs(later) > URL_SLACK_S and not (r.round == 1 and 0 < later <= BANS_S):
                self._clash(r, "Round URL", _clock(theirs[1]), _clock(ours[1]), [self._cell(row, "url", r.url)])
        elif _text(value) != r.url:
            self._clash(r, "Round URL", _text(value), f"{ours[0]}, {_clock(ours[1])}" if ours else r.url,
                        [self._cell(row, "url", r.url)])

    def _other_video(self) -> None:
        """Os links de outro vídeo (a mesma partida costuma ter dois, a grade e a tela única): uma sobreposição só
        para o mapa todo."""
        if not self.elsewhere:
            return
        start, first = self.p.rows[0], self.elsewhere[0]
        cells = [self._cell(start + r.round - 1, "url", r.url) for r in self.elsewhere]
        videos = list(dict.fromkeys(_link(c.before)[0] for c in cells))
        theirs = f"{'outro vídeo' if len(videos) == 1 else 'outros vídeos'} ({', '.join(videos)})"
        ours, rounds = f"vídeo {_link(first.url)[0]}", [r.round for r in self.elsewhere]
        if len(cells) == 1:
            self._clash(first, "Round URL", theirs, ours, cells)
        else:
            self._clash(first, "Round URL", theirs, ours, cells, f"troca os {len(cells)} links", _rounds_text(rounds))

    def _opening(self, row: int, r: RoundOut) -> None:
        """OPK/OPD e Nome são um par: uma sobreposição só, com as duas células."""
        kind, name = self.sheet.get(row, "op_kind"), self.sheet.get(row, "op_name")
        if r.op is None:
            if not _has(kind) and not _has(name):
                self.unread.setdefault("primeiro duelo", []).append(r.round)
            return
        same_kind = _plain(_text(kind)).upper() == r.op[0]
        # (o Nome aceita os dois jeitos: "GMZ" é o "Gomez" do primeiro duelo)
        same_name = (opening_value(_text(name), "OPK") or ("",))[0] == r.op[1]
        if (not _has(kind) or same_kind) and (not _has(name) or same_name):
            if not _has(kind):
                self._fill(row, "op_kind", r.op[0])
            if not _has(name):
                self._fill(row, "op_name", r.op[1])
            return
        theirs = f"{_text(kind) or '(sem OPK/OPD)'} {_text(name) or '(sem nome)'}"
        pair = [(self._cell(row, "op_kind", kind if same_kind else r.op[0]), same_kind),
                (self._cell(row, "op_name", name if same_name else r.op[1]), same_name)]
        self._clash(r, "Primeiro duelo", theirs, " ".join(r.op), [c for c, same in pair if not same],
                    same=tuple(c for c, same in pair if same))

    def _with_kills(self, row: int, r: RoundOut) -> bool:
        """Os kills do round já foram preenchidos? Só com 0 (ou "?") e sem nenhuma morte, o round está vazio: é o programa
        que o preenche (analista, 22/12). O que uma gravação cortada no meio deixou dele não conta."""
        wanted = {f"kills:{who}": (r.kills or {}).get(who, 0) for who in PLAYERS} | {
            f"died:{who}": bool((r.died or {}).get(who)) for who in PLAYERS}
        return any(_has(v) and not _same_value(v, 0) and not _asked(v) and not _placeholder(v)
                   and not ((row, self.sheet.columns[name]) in self.sheet.ours and _same_value(v, ours))
                   for name, ours in wanted.items() for v in [self.sheet.get(row, name)])

    def _kills_locked(self, row: int, r: RoundOut) -> bool:
        """Uma das kills do round é uma fórmula? Então nenhuma kill nem morte dele é gravada: pela metade, o round ficaria
        com 0 para quem matou."""
        locked = [who for who in PLAYERS if self.sheet.locked(row, self.sheet.columns[f"kills:{who}"])]
        if locked:
            self.locked.update({self._cell(row, f"kills:{who}", 0).column: None for who in locked})
            self.unread.setdefault("kills=", []).append(r.round)
        return bool(locked)

    def _kills(self, row: int, r: RoundOut, with_kills: bool) -> bool:
        """Kills e mortes. Quem não matou leva 0 (pedido do analista, 22/12), também no round que ele preencheu e deixou em
        branco; o branco de quem o programa viu matar não é 0: vai na pergunta das kills. As kills de um round são uma pergunta
        só: trocar a de um jogador sem a do outro deixaria o round com kills demais. No round em que o programa sabe que não viu
        todos os kills, ter menos do que a planilha não quer dizer nada: isso não vira sobreposição (e o resultado é True).
        Nesse round, se ele ainda não o preencheu, as 5 kills ficam com "?", para ele conferir."""
        if self._kills_locked(row, r):
            return False
        zeros, unsure = self._zeros(row) if with_kills else [], "kills" in r.unsure
        if unsure and len(zeros) == len(PLAYERS):
            zeros = []       # (só há mortes, e o programa tem dúvida nas kills: a planilha não aceitou o "?", e 0 diria que ninguém matou)
        zeros = self._not_seen(row, zeros, r)
        self.p.fills += zeros
        blank = {c.col: 0 for c in zeros}
        marks = self._free([self._cell(row, f"kills:{who}", UNSURE) for who in PLAYERS]) if unsure and not with_kills else []
        self.p.fills += marks
        if not _kills_read(r):
            if not with_kills and (marks or not unsure):
                self.unread.setdefault("kills?" if marks else "kills", []).append(r.round)
            return False
        missing, kept = with_kills and _MISSING_RE.search(r.doubt) is not None, False
        ours = {who: r.kills.get(who, 0) for who in PLAYERS}
        theirs = {who: _whole(v) if _has(v := self.sheet.get(row, f"kills:{who}")) else 0 for who in PLAYERS}
        if missing:                              # (o "?" não diz que alguém matou)
            his = {who: 0 if _asked(self.sheet.get(row, f"kills:{who}")) else n for who, n in theirs.items()}
            more = {who for who in PLAYERS if not ours[who] or (his[who] or 0) > ours[who]}
            kept = any(his[who] != ours[who] for who in more)
            ours |= {who: his[who] for who in more}
        cells = [replace(c, before=blank.get(c.col, c.before)) for c in self._kill_cells(row, ours)]
        changed = [c for c in cells if not _same_value(c.before, c.after)]
        if unsure and (not with_kills or any(_asked(c.before) for c in cells)):
            pass                                               # (o "?" já está lá: ele é que vai conferir)
        elif not with_kills:
            self.p.fills += changed
        elif theirs != ours and sum(n or 0 for n in ours.values()) > TEAM_KILLS:
            self.p.check.add(row)
            self.p.notes.append(f"round {r.round}: o programa tem kills que a planilha não tem, mas com elas o time "
                                f"passaria de {TEAM_KILLS} no round ({_kills_text(ours)}): não mexi, confira no vídeo")
        elif theirs != ours:
            shown = {who: _text(self.sheet.get(row, f"kills:{who}")) if n is None else n for who, n in theirs.items()}
            self._clash(r, "Kills", UNSURE if {*shown.values()} == {UNSURE} else _kills_text(shown), _kills_text(ours),
                        changed, r.doubt,
                        same=tuple(c for c in cells if c not in changed))
        for who in PLAYERS:
            for cell, was, now in self._died_cell(row, bool((r.died or {}).get(who)), who):
                if not with_kills:
                    self.p.fills += self._free([cell])
                elif missing and not cell.after:
                    kept = True
                else:
                    self._clash(r, f"{who} Died", was, now, [cell], r.doubt)
        return kept

    def _zeros(self, row: int) -> list[Cell]:
        """O round em que ele já pôs alguma kill ou alguma morte: quem ficou em branco não matou ninguém, e ganha o 0."""
        if not any((_whole(self.sheet.get(row, f"kills:{who}")) or 0) > 0 or _ticked(self.sheet.get(row, f"died:{who}"))
                   for who in PLAYERS):
            return []
        return self._free([self._cell(row, f"kills:{who}", 0) for who in PLAYERS
                           if not _has(self.sheet.get(row, f"kills:{who}"))])

    def _not_seen(self, row: int, zeros: list[Cell], r: RoundOut) -> list[Cell]:
        """Os zeros sem os de quem o programa viu matar. Com 5 kills já postas por ele, o round está completo: o branco é 0."""
        if sum(_whole(self.sheet.get(row, f"kills:{who}")) or 0 for who in PLAYERS) >= TEAM_KILLS:
            return zeros
        killed = {self.sheet.columns[f"kills:{who}"] for who in PLAYERS if _kills_read(r) and r.kills.get(who, 0) > 0}
        return [c for c in zeros if c.col not in killed]

    def _kill_cells(self, row: int, kills: dict[str, int | None]) -> list[Cell]:
        """As células das kills dos cinco, com o 0 de quem não matou (None: fica como está)."""
        cells = [self._cell(row, f"kills:{who}", kills[who]) for who in PLAYERS]
        return [replace(c, after=c.before) if c.after is None or _whole(c.before) == c.after else c for c in cells]

    def _died_cell(self, row: int, died: bool, who: str) -> list[tuple[Cell, str, str]]:
        """A célula Died do jogador, se é diferente: [(célula, na planilha, no programa)]. Caixinha desmarcada (ou célula
        vazia) vale "não"."""
        words = {True: "morreu", False: "não morreu"}
        value = self.sheet.get(row, f"died:{who}")
        odd = _has(value) and not _ticked(value)               # um texto no lugar da caixinha
        if not odd and _ticked(value) == died:
            return []
        return [(self._cell(row, f"died:{who}", died), _text(value) if odd else words[_ticked(value)], words[died])]

    def _objective(self, row: int, r: RoundOut, with_kills: bool) -> None:
        """O Objetivo de um round é um só: a sobreposição leva em ``same`` as caixinhas dos outros, para dois vídeos da
        mesma partida não marcarem dois jogadores."""
        values = {who: self.sheet.get(row, f"obj:{who}") for who in PLAYERS}
        asked = {who for who in PLAYERS if _asked(values[who]) or _placeholder(values[who])}
        theirs = [who for who in PLAYERS if _has(values[who]) and who not in asked]
        if r.obj is None:
            unsure = "obj" in r.unsure and not with_kills
            if not theirs and not asked:
                if not (unsure and self._held(r, "obj")):
                    self.unread.setdefault("Objetivo?" if unsure else "Objetivo", []).append(r.round)
                if unsure:
                    self.p.fills += self._free([self._cell(row, f"obj:{who}", UNSURE) for who in PLAYERS])
            return
        ours = [who for who in PLAYERS if r.obj.get(who)]
        if theirs and not ours:                  # (as bolas laranjas, que ele conferiu no vídeo: não há o que trocar)
            self.unread.setdefault("Objetivo dele", []).append(r.round)
            return
        cells = [self._cell(row, f"obj:{who}", who in ours) for who in PLAYERS
                 if (who in ours) != (who in theirs) or who in asked]
        if not cells:
            return
        if not theirs and not with_kills or theirs == ours:    # (o mesmo nome: só limpa o "?" dos outros)
            self.p.fills += self._free(cells)
            return
        self._clash(r, MARKED if theirs else "Objetivo", ", ".join(theirs) or (UNSURE if asked else "ninguém"),
                    ", ".join(ours) or "ninguém", cells, same=self._other_boxes(row, cells))

    def _other_boxes(self, row: int, cells: list[Cell]) -> tuple[Cell, ...]:
        """As caixinhas do Objetivo do round que não estão em ``cells``, como estão na planilha."""
        mine = {c.col for c in cells}
        return tuple(c for who in PLAYERS for c in [self._cell(row, f"obj:{who}", self.sheet.get(row, f"obj:{who}"))]
                     if c.col not in mine)

    def _whole_round(self, row: int, r: RoundOut, held: str) -> None:
        """Linha "Not Played" ou "Not in the VOD" de um round que o programa tem: uma sobreposição só, com as
        células do round todo (o Strat e o Tier ficam como estão). As kills e as mortes que ele pôs só mudam se o
        programa as leu, e o Objetivo que ele marcou é outra pergunta. A pergunta mostra o que ele já escreveu na linha e
        que a troca apaga: o personagem, a Bomb..."""
        if not r.in_video and _plain(held).startswith("notin"):
            return                               # os dois dizem que o round não está no vídeo
        side = "" if side_of(self.sheet.get(row, "side")) == r.side else self.sheet.side(r.side)
        wanted = dict(self.keys, side=side, result=r.result)
        op = r.op if r.in_video and r.op else ("", "")
        wanted.update(op_kind=op[0], op_name=op[1], url=r.url if r.in_video else "", bomb=r.bomb if r.in_video else "")
        wanted.update({name: r.picks.get(name.partition(":")[2], "") if r.in_video else "" for name in PICKS
                       if name in self.sheet.columns})
        if r.in_video:
            wanted.update({name: UNSURE for name in wanted if name in r.unsure})
            for name in wanted.keys() & {"bomb", *PICKS}:
                value = self.sheet.get(row, name)
                if _has(value) and not _placeholder(value) and (
                        wanted[name] == UNSURE or name in PICKS and _plain(_text(value)) == wanted[name]):
                    wanted[name] = ""            # (o "?" nunca troca o que ele escreveu)
        cells = []
        for name, after in wanted.items():
            value = self.sheet.get(row, name)
            blank = not _has(value) or _placeholder(value)
            if _has(after) if blank else name not in _KEY_FIELDS and _has(after):
                cells.append(self._cell(row, name, after))
            elif _placeholder(value):
                cells.append(self._cell(row, name, ""))
        words = [r.result or "W/L não lido", self.sheet.side(r.side), " ".join(op).strip()]
        same, read, unsure = [], _kills_read(r), "kills" in r.unsure
        if not r.in_video or self._kills_locked(row, r):
            pass
        elif self._with_kills(row, r) and (unsure or not read):
            cells += self._not_seen(row, self._zeros(row), r)
        else:
            died = r.died or {} if read else {}
            kills = self._kill_cells(row, {who: UNSURE if unsure else r.kills.get(who, 0) if read else "" for who in PLAYERS})
            same = [c for c in kills if _same_value(c.before, c.after)]
            cells += [c for c in kills if c not in same]
            cells += [c for who in PLAYERS for c, *_ in self._died_cell(row, bool(died.get(who)), who)]
            words.append('kills "?"' if "kills" in r.unsure else _kills_text(r.kills) if read else "kills não lidos")
        boxes = {who: self.sheet.get(row, f"obj:{who}") for who in PLAYERS}
        if r.in_video and any(map(_ticked, boxes.values())):
            self._objective(row, r, True)
        elif r.in_video:
            for who, value in boxes.items():
                after = UNSURE if "obj" in r.unsure else bool((r.obj or {}).get(who))
                if _has(value) or _has(after):
                    cells.append(self._cell(row, f"obj:{who}", after))
        his = [c for c in self._free(cells) if _has(c.before) and not _placeholder(c.before) and not _asked(c.before)
               and not _same_value(c.before, 0)]
        words += [f"{c.column} {_text(c.after)}" for c in his if c.pick or c.col == self.sheet.columns["bomb"]]
        note = "troca o round todo; o Strat e o Tier ficam como estão"
        if r.in_video and (twins := self._twins(row, r, cells)):
            note += f"; {twins}: confira no vídeo"
        self._clash(r, "Round inteiro", "; ".join([held[:SHOWN_TEXT], *map(_named, his)]), "; ".join(w for w in words if w),
                    cells, note, same=tuple(same))

    def _note_unread(self) -> None:
        """O que o programa não leu e a planilha também não tem: nunca é preenchido, só avisado."""
        texts = {"W/L?": 'pus "?" no W/L {}: confira no vídeo', "Bomb?": 'pus "?" na Bomb {}: confira no vídeo',
                 "Personagem?": 'pus "?" em algum personagem {}: confira no vídeo',
                 "kills?": 'pus "?" nas kills {}, que não foram lidas: confira no vídeo',
                 "kills=": "kills e mortes {} ficaram como estão: uma das kills é uma fórmula",
                 "Objetivo?": 'pus "?" no Objetivo {} (não lido, ou visto sem saber de quem): confira no vídeo',
                 "W/L": "W/L {} não lido", "Lado": "lado {} não lido", "Bomb": "Bomb {} não lida",
                 "Round URL": "sem o link do começo {}",
                 "primeiro duelo": "primeiro duelo {} não lido", "kills": "kills {} não lidos",
                 "Objetivo": "Objetivo {} não lido, ou visto sem saber de quem",
                 "Objetivo dele": "o programa não achou o Objetivo {} que a planilha tem: ficou como está"}
        for what, text in texts.items():
            if self.unread.get(what):
                self.p.notes.append(text.format(_of_rounds(self.unread[what])))


TAG_NOTE = 'o da aba "Regiões e Tiers" para o dia do jogo'


def tag_unknown(what: str, team: str) -> str:
    return f'{what} em branco: a aba "Regiões e Tiers" não diz o de {_safe_text(team)} nesse dia'


def _same_tier(value, ours: int) -> bool:
    """"2", 2.0 e "Tier 2" são o mesmo Tier."""
    return re.sub(r"^t(?:ier)?(?=\d)", "", _plain(_text(value))) == str(ours)


def _kills_read(r: RoundOut) -> bool:
    """Os kills do round foram lidos? Ninguém matou e ninguém morreu é o feed que não apareceu: o round fica como está."""
    return r.kills is not None and any((*r.kills.values(), *(r.died or {}).values()))


def _named(c: Cell) -> str:
    """A célula com o que está nela, para mostrar ("Atom OP jag", "Kason Died")."""
    return c.column if _ticked(c.before) else f"{c.column} {_text(c.before)[:SHOWN_TEXT // 2]}"


def reads_picks(rounds: tuple[RoundOut, ...]) -> bool:
    """O programa procurou os personagens neste mapa? A pasta de uma versão que não os lia não tem nem dúvida."""
    return any(r.picks or r.unsure & PICKS.keys() for r in rounds)


def _with_unread(r: RoundOut, rounds: tuple[RoundOut, ...]) -> RoundOut:
    """O round do vídeo com o que o programa devia ter lido e não leu entre as dúvidas dele: os kills, o Objetivo, a bomb
    ou o personagem de um jogador, quando outro round do mapa os tem (sem nenhum, a pasta é de uma versão que não os
    lia)."""
    if not r.in_video:
        return replace(r, unsure=frozenset())
    unread = {"kills": not _kills_read(r) and any(map(_kills_read, rounds)),
              "obj": r.obj is None and any(o.obj is not None for o in rounds),
              "bomb": not r.bomb and any(o.bomb for o in rounds)}
    if reads_picks(rounds):
        unread |= {name: name.partition(":")[2] not in r.picks for name in PICKS}
    return replace(r, unsure=r.unsure | {what for what, missing in unread.items() if missing})


def _kills_text(kills: dict) -> str:
    """"Atom 1, GMZ 2": quem matou, na ordem das colunas."""
    return ", ".join(f"{who} {n}" for who, n in kills.items() if n) or "nenhuma"


def _check_cells(sheet, p: MapPlan, allowed: set[int]) -> None:
    """A última conferência do plano: só colunas permitidas, só linhas do bloco, nenhuma célula duas vezes (a não ser a
    que é preenchida e depois perguntada) e o preenchimento automático só em célula vazia (o 0 do round sem kill e sem
    morte e o "?" também são vazio). Um erro aqui é do programa: nada é gravado."""
    asked = [c for clash in p.clashes for c in clash.cells]
    filled = {(c.row, c.col): c.after for c in p.fills}
    cells = [(c, sheet.cell(c.row, c.col)) for c in p.fills] + [
        (c, filled.get((c.row, c.col), sheet.cell(c.row, c.col))) for c in asked]
    bad = [c for c, now in cells if c.col not in allowed or not p.rows[0] <= c.row <= p.rows[1]
           or sheet.locked(c.row, c.col)
           or not _same_value(c.before, now) or _same_value(c.before, c.after)
           or (isinstance(c.after, str) and (len(c.after) > MAX_TEXT or c.after[:1] in tuple("=+-@")
                                            and c.after != "-"))]
    twice = len(filled) < len(p.fills) or len({(c.row, c.col) for c in asked}) < len(asked)
    if bad or twice or any(_has(c.before) and not _same_value(c.before, 0) and not _asked(c.before) for c in p.fills):
        raise SheetProblem(f"erro do programa no plano de {p.label}: nada foi gravado")
