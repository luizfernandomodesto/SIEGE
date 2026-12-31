"""O relógio das kills na planilha oficial: a aba "Kill Timings", uma linha por kill, por morte e por plant.

Pedido do analista (23/12): "Fazer a aba nova", organizada "por data e adversario", como a "Dados das Taticas". Ela já existe na
oficial, com o lugar de cada kill, morte e plant reservado: Clock e Post-plant em branco. O botão "Enviar para a oficial"
preenche, depois de terminar a "Dados das Taticas", que não muda. Aqui só a lógica, sem rede e sem janela: entram a "Dados das
Taticas" já lida (``oficial.Sheet``), os mapas do programa com a hora de cada kill (``RoundOut.moments``) e a aba lida
(``Tab``); sai o que vai nela (``plan`` -> ``Plan``). Quem conversa com o Google é o ``oficial_envio``.

- A "Dados das Taticas" manda: jogador e quantidade são os de lá, onde ele corrige as kills, e o programa só dá a hora
  (``momentos.fields``). O que ele não viu sai "?"; quando as kills de lá não são as do programa, o mapa ganha um aviso.
- Esperam (``Plan.waits``): o round com as kills "?" ou em branco lá, o "Not Played" e o mapa sem a confirmação dele. A pergunta
  sobre as kills que ele ainda não respondeu não segura a hora: o round que ele corrigiu volta com essa pergunta em todo
  envio, e nunca teria a hora. Se ele mandar trocar as kills, as linhas do programa mudam junto (``follow``).
- O round é achado na aba por Date, Team, Map e Round, em qualquer lugar e em qualquer ordem (ele pode ordenar e filtrar). O
  mesmo time e mapa duas vezes no dia: o link diz de qual partida é cada linha.
- Quem plantou é o do Objetivo de lá: sem ninguém marcado, o plant sai com "?" no jogador, e ganha o nome no envio de depois.
- Entra sem perguntar: a hora na linha reservada ou com "?", a linha que falta (o plant deles), a ordem do relógio dentro do
  round, e o Side, o W/L, a Bomb e o Link, que são cópia da "Dados das Taticas" e do vídeo.
- A Bomb que ele escreveu aqui não é trocada sem pergunta (0.17.67): se ela não é a da "Dados das Taticas" nem uma que o programa
  pôs (``sent``, do diário do envio), vira a pergunta do round.
- A Bomb com "?" (0.17.58): o código do Google põe nela uma fórmula que mostra a do mesmo round na "Dados das Taticas". Ele preenche
  lá, e a daqui aparece sozinha; o programa a lê pelo valor, como as outras. O código de antes (``LINK_SCRIPT``) a manda como texto
  e não escreve na linha dela: esse round só é mexido depois que ele trocar o código (``Plan.held``). O "?" que ficou como texto
  vira a fórmula quando a live vai de novo (``Tab.loose``, ``Swap.link``).
- Com o mesmo time e mapa duas vezes no dia, a fórmula não sabe de qual partida é o round e mostra "?" nas duas, também onde já
  mostrava o nome. O envio de uma delas põe os nomes da "Dados das Taticas", como texto, nos rounds das duas (``_with_bomb``).
- "Opponent" (0.17.55): o nick do adversário da kill ou da morte (``oponente``; "?" sem certeza, vazio no plant). Entra sem
  perguntar na célula vazia ou com "?"; um nome que já está lá fica, e outro diferente vira a pergunta do round. O mesmo
  jogador escrito pela metade é completado, também sem perguntar: "Kyno" (a 0.17.55 tirava a sigla) vira "Kyno.DZ"; nunca o
  contrário. O round com uma pergunta sobre outra coisa também ganha os nomes que faltam (``Swap.names``).
- Na mesma partida cada adversário tem um nome só, mesmo que com uma letra errada (pedido dele, 24/12: "não quero que tenha DOMan
  e DDMan na mesma partida"): vale o que a aba já tem, para as linhas novas, as de lá e as dos rounds que não estão neste envio
  (``_one_name``, ``_others``). O que ele corrige numa linha só vale na partida toda.
- A hora que já está lá (dele ou do programa) fica, se é a mesma (até ``SLACK_S`` de diferença) ou se o programa não sabe. Se é
  outra, ou se a kill dela não está mais na "Dados das Taticas", é uma pergunta por round (``ClockClash``).
- A ordem da aba é a da "Dados das Taticas" (``_Order``): o round novo entra embaixo do que vem antes dele. Se ele ordenou a aba
  de outro jeito, os novos vão no fim (``Plan.unsorted``).
- Round em que ele escreveu uma linha de outro jeito (um evento que não existe, uma observação): o programa não mexe.
"""

from __future__ import annotations

import re
from bisect import bisect_left
from collections import Counter
from dataclasses import dataclass, field
from functools import lru_cache
from typing import NamedTuple

from . import oficial as O
from . import oponente
from .answers import _plain, canonical_map
from .momentos import DEATH, DOUBT, KILL, PLANT, THEIRS, Moment, fields
from .oficial import PLAYERS, Clash, MapOut, RoundOut, Sheet, SheetProblem

TAB = "Kill Timings"                     # (o nome e os títulos em inglês foram pedido dele; a janela fala português)
WHAT = "Relógio das kills"               # o grupo da tabela das sobreposições
SCRIPT = 4                               # a versão do código do Google que conhece a aba (4: a coluna "Opponent")
LINK_SCRIPT = 5                          # ... e a que faz a Bomb com "?" dela acompanhar a da "Dados das Taticas"
HEADER = ("Date", "Team", "Map", "Round", "Side", "W/L", "Bomb", "Player", "Event", "Opponent", "Clock", "Post-plant", "Link")
EVENTS = {KILL: "Kill", DEATH: "Died", PLANT: "Plant"}
ENEMY = "Enemy"                          # quem plantou, quando foi o outro time
_SHOWN = {EVENTS[DEATH]: "Morreu", ENEMY: THEIRS}                    # na janela
SLACK_S = 1                              # até isso de diferença é a mesma hora
LINK_SLACK_S = 5                         # ... e o mesmo ponto do vídeo
MAX_TEXT = 60                            # o maior texto que o script aceita numa célula da aba
MOST = 5                                 # ninguém mata mais que isso num round
_CLOCK_RE = re.compile(r"0*([0-3]):([0-5]\d)")
# os links que o script aceita na aba (LINK_DO_YOUTUBE)
_LINK_RE = re.compile(r'https://((www\.|m\.)?youtube\.com/(watch\?|live/|shorts/|clip/)|youtu\.be/)[^\s"<>]{1,200}')
# a fórmula da Bomb, sem espaço nem aspa simples, como o código de antes do ``LINK_SCRIPT`` a manda (``nossa_``, no script)
_LINKED_RE = re.compile(
    r'=IF\(COUNTIFS\(([^(),]+),\$A(\d+),([^(),]+),\$B\2,([^(),]+),\$C\2,([^(),]+),\$D\2\)=1,INDEX\([^(),]+,MATCH\(1,'
    r'INDEX\(\(\1=\$A\2\)\*\(\3=\$B\2\)\*\(\4=\$C\2\)\*\(\5=\$D\2\),0\),0\)\)&"","\?"\)', re.I)
_KEY = ("date", "team", "map")           # o que diz de que round é a linha
_COPIED = ("side", "result", "bomb")     # cópia da "Dados das Taticas": muda junto com ela, sem perguntar
_EVENTS = {_plain(name): name for name in EVENTS.values()}
_WHO = {_plain(name): name for name in (*PLAYERS, ENEMY)}
_NAMES = dict(zip(("date", "team", "map", "round", "side", "result", "bomb"), HEADER))

# Por que os horários de um round esperam
ASKED = 'com as kills "?" ou em branco na planilha'
HELD = "que a planilha diz que não foram jogados ou não estão no vídeo"
UNSURE_MAP = "de mapa que espera a sua confirmação"
BLANK = "de mapa que ainda não está na planilha"
MOVED = "de mapa que mudou de linha na planilha agora: envie de novo"
NONE = "os horários das kills não foram: "      # o começo do aviso do vídeo sem hora nenhuma
NONE_IN_MAP = "nenhuma kill do mapa ficou com a hora do round"
LINKED = ('não mexi no round {}: a Bomb dele vem de uma fórmula, e o código que está no Google é de antes dela. Troque o código '
          'e envie de novo')
TWICE = ('a Bomb com "?" {} não acompanha a da "{}", porque este mapa foi jogado duas vezes no dia contra o mesmo time: depois de '
         'preencher lá, envie de novo')
CORRECTED = 'as kills são as da "{}", que não são as do programa: marcar acerta esta aba com ela'


class Row(NamedTuple):
    """Uma linha da aba, na ordem de ``HEADER``."""

    date: str                            # AAAA-MM-DD
    team: str
    map: str
    round: int
    side: str
    result: str
    bomb: str
    who: str
    event: str                           # "Kill", "Died" ou "Plant"
    opponent: str                        # o nick do adversário, "TK", "?" ou "" (plant, ou a linha só reservada)
    clock: str                           # "2:20", "?" ou "" (depois do plant, ou a linha só reservada)
    after: str                           # "0:12", o tempo desde o plant, ou ""
    link: str

    def text(self) -> str:
        """Como a janela mostra: "Spiritz Kill 2:20", "Spiritz Morreu 0:12 depois do plant", "Atom Kill 1:31 (Spiff)"."""
        who, event = (_SHOWN.get(x, x) for x in (self.who, self.event))
        return (f"{who} {event} " + (f"{self.after} depois do plant" if self.after else self.clock)
                + ("" if _unknown(self.opponent) else f" ({self.opponent})"))

    @property
    def time(self) -> tuple[int, int] | None:
        """A posição no round: antes do plant (o relógio desce) e depois dele (o tempo sobe); None = não se sabe."""
        for phase, value, sign in ((0, self.clock, -1), (1, self.after, 1)):
            if found := _CLOCK_RE.fullmatch(value):
                return phase, sign * (60 * int(found[1]) + int(found[2]))
        return None


def _row(values: list) -> Row | None:
    """Os valores de uma linha (os de ``HEADER``); None se ela não segue o formato (ele escreveu algo nela)."""
    number = O._whole(values[3]) if len(values) == len(HEADER) else None
    if number is None:
        return None
    row = Row(*(str(v if v is not None else "").strip() for v in values))
    times = [v if v in ("", DOUBT) else _minutes(v) for v in (row.clock, row.after)]
    row = row._replace(round=number, who=_WHO.get(_plain(row.who), row.who), event=_EVENTS.get(_plain(row.event), ""),
                       clock=times[0], after=times[1])
    good = re.fullmatch(r"\d{4}-\d{2}-\d{2}", row.date) and row.team and row.map and row.who and row.event
    return row if good and None not in times and not all(times) else None


def _linked(bomb: str) -> bool:
    """A Bomb é o texto da nossa fórmula? (só com o código de antes: o novo manda o que ela mostra)"""
    return bomb.startswith("=") and _LINKED_RE.fullmatch(re.sub(r"[\s']", "", bomb).replace(";", ",")) is not None


def _minutes(text: str) -> str | None:
    """"02:20" -> "2:20"; None se não é uma hora de round."""
    found = _CLOCK_RE.fullmatch(text)
    return f"{found[1]}:{found[2]}" if found else None


# --------------------------------------------------------------------------
# A aba lida
# --------------------------------------------------------------------------

class Tab:
    """A aba como o script a leu (``oficial_rede.Oficial.read_clock``). ``old``: ela ainda não tem a coluna "Opponent" (o
    script manda as linhas já com ela, vazia, e a cria na primeira gravação). ``loose``: as linhas em que a Bomb é um "?" de
    texto, e o script pode pôr a fórmula (o de antes do ``LINK_SCRIPT`` não diz)."""

    def __init__(self, exists: bool = False, lines=(), free: int = 2, old: bool = False, loose=()):
        self.exists, self.free, self.old, self.loose = exists, free, old, frozenset(loose)
        self.raw = {int(line[0]): line for line in lines}          # (a linha volta para o script exatamente como veio)
        self.rows: dict[int, Row] = {}
        self._at: dict[tuple, list[int]] = {}                      # (data, mapa, round) -> as linhas da aba
        self._odd: dict[tuple, list[tuple[int, str]]] = {}         # ... -> (linha, time) das que estão fora do formato
        self._links: dict[tuple, list[int]] = {}                   # (vídeo, segundo, evento, ou round na sem hora) -> as linhas
        for line, values in self.raw.items():
            row = _row(list(values[1:]))
            if row is None:
                day, number = O._day(values[1]), O._whole(values[4])
                self._odd.setdefault((day.isoformat() if day else "", _map_key(O._text(values[3])), number),
                                     []).append((line, O._text(values[2])))
                continue
            self.rows[line] = row
            self._at.setdefault(_key(row), []).append(line)
            if at := O._link(row.link):
                self._links.setdefault((*at, row.event if row.time else row.round), []).append(line)

    @classmethod
    def from_reply(cls, reply: dict) -> "Tab":
        if not reply.get("existe"):
            return cls()
        if [_plain(str(t)) for t in reply.get("cabecalho") or ()][:len(HEADER)] != [_plain(t) for t in HEADER]:
            raise SheetProblem(f'a aba "{TAB}" da planilha tem outros títulos nas {len(HEADER)} primeiras colunas: não mexi nela')
        return cls(True, reply.get("linhas") or (), int(reply.get("livre") or 2), bool(reply.get("sem_coluna")),
                   reply.get("sem_formula") or ())

    @property
    def blank(self) -> list[int]:
        """As linhas em branco no meio da aba."""
        return [n for n in range(2, self.free) if n not in self.raw]

    @property
    def reserved(self) -> int:
        """Quantas linhas ainda esperam a hora."""
        return sum(not row.clock and not row.after for row in self.rows.values())

    def of(self, row: Row) -> list[int]:
        """As linhas do round de ``row``, em qualquer lugar da aba."""
        return [n for n in self._at.get(_key(row), ()) if O._same(self.rows[n].team, row.team)]

    def odd(self, row: Row) -> list[int]:
        """As linhas do round que ele escreveu de outro jeito."""
        return [n for n, team in self._odd.get(_key(row), ()) if not team or O._same(team, row.team)]

    def linked(self, want: "Want") -> list[int]:
        """As linhas da aba que são deste round pelo link (o mesmo ponto do mesmo vídeo) e estão com outra data, time ou mapa."""
        keys = [(*at, r.event) for r in want.rows if r.time and (at := O._link(r.link))]
        hits = [n for key in (*keys, *((*at, want.round) for at in want.starts)) for n in self._links.get(key, ())]
        return self.of(self.rows[hits[0]]) if hits else []


@lru_cache(maxsize=None)
def _map_key(name: str) -> str:
    return canonical_map(name)


def _key(row: Row) -> tuple[str, str, int]:
    return row.date, _map_key(row.map), row.round


# --------------------------------------------------------------------------
# O que cada round leva
# --------------------------------------------------------------------------

@dataclass
class MapIn:
    """Um mapa do envio, com o lugar dele na "Dados das Taticas"."""

    at: int                              # a posição dele no envio
    out: MapOut
    label: str
    start: int | None                    # a primeira linha do bloco; None = não está na planilha
    waiting: bool = False                # espera a confirmação dele
    moved: bool = False                  # o bloco já não está onde o plano o viu


@dataclass
class Want:
    """Os horários de um round, como têm que ficar na aba."""

    at: int
    label: str
    start: int                           # a primeira linha do bloco na "Dados das Taticas"
    round: int
    rows: list[Row]
    url: str = ""
    differs: str = ""                    # o que as kills e as mortes da planilha têm de diferente das do programa
    starts: frozenset = frozenset()      # o começo do round, pelos links: (vídeo, segundo)
    twin: bool = False                   # é da outra partida igual do dia, que não está neste envio

    @property
    def key(self) -> tuple[int, ...]:
        return (self.at, self.round, self.start) if self.twin else (self.at, self.round)


def _text(value) -> str:
    """O texto da "Dados das Taticas", sem nada que o Google leria como fórmula."""
    return DOUBT if O._asked(value) else re.sub(r"^[=+\-@'\s]+", "", O._text(value))[:MAX_TEXT].strip()


def _url(link: str) -> str:
    found = O._link(link)
    return f"https://www.youtube.com/watch?v={found[0]}&t={found[1]}s" if found else ""


def _enemy(k: Moment) -> str:
    """O campo "Opponent" do momento: o nick (sem nada que o Google leria como fórmula), "?" sem certeza; vazio no plant."""
    if k.kind == PLANT:
        return ""
    return re.sub(r"^[=+\-@'\s]+", "", k.opponent or "")[:MAX_TEXT].strip() or DOUBT


def _times(clock: str) -> tuple[str, str]:
    """O campo do momento ("2:20", "plant +0:12" ou "?") -> (Clock, Post-plant)."""
    value = _minutes(clock.removeprefix("plant +"))
    return (DOUBT, "") if not value else ("", value) if clock.startswith("plant +") else (value, "")


def _people(sheet: Sheet, line: int) -> tuple[dict[str, int], list[str]] | None:
    """As kills e as mortes da linha; None se ainda não estão lá (alguma "?", ou tudo em branco)."""
    kills, died, filled = {}, [], False
    for who in PLAYERS:
        value, dead = sheet.get(line, f"kills:{who}"), sheet.get(line, f"died:{who}")
        n = O._whole(value) if O._has(value) else 0
        if n is None or not 0 <= n <= MOST or O._asked(dead):
            return None
        kills[who], filled = n, filled or O._has(value) or O._ticked(dead)
        died += [who] if O._ticked(dead) else []
    return (kills, died) if filled else None


def _kills_open(sheet: Sheet, line: int, kills: dict[str, int], r: RoundOut) -> bool:
    """A planilha está em branco para alguém que o programa viu matar, e o round não está completo? A pergunta das kills ainda
    espera a resposta dele, e a aba não ganha um "não matou" que ele não disse."""
    return (sum(kills.values()) < O.TEAM_KILLS and O._kills_read(r)
            and any(r.kills.get(who, 0) > 0 and not O._has(sheet.get(line, f"kills:{who}")) for who in PLAYERS))


def _planter(sheet: Sheet, line: int) -> str:
    """Quem plantou, pela planilha: eles na defesa e, no ataque, o do Objetivo ("?" = ninguém marcado, ou dois: a aba não dá um
    nome que a planilha não dá). Sem o lado, ""."""
    side = O.side_of(sheet.get(line, "side"))
    done = [who for who in PLAYERS if O._ticked(sheet.get(line, f"obj:{who}"))]
    return THEIRS if side == "Defesa" else "" if side != "Ataque" else done[0] if len(done) == 1 else DOUBT


def _want(sheet: Sheet, m: MapIn, r: RoundOut) -> Want | str:
    """As linhas do round, ou por que elas esperam."""
    line = m.start + r.round - 1
    day, team, name = O._day(sheet.get(line, "date")), _text(sheet.get(line, "team")), _text(sheet.get(line, "map"))
    if any(O._placeholder(sheet.get(line, f)) for f in O._ROUND_FIELDS):
        return HELD
    if not day or _unknown(team) or _unknown(name):
        return BLANK
    people = _people(sheet, line)
    if people is None:
        return ASKED
    kills, died = people
    if _kills_open(sheet, line, kills, r):
        return ASKED
    planter = _planter(sheet, line)
    moments = [k._replace(who=planter) if planter and k.kind == PLANT else k for k in r.moments]
    if planter in PLAYERS and not any(k.kind == PLANT for k in moments):
        moments.append(Moment(planter, PLANT))                 # (o plant que o programa não viu)
    value = sheet.get(line, "result")
    common = (day.isoformat(), team, name, r.round, _text(sheet.get(line, "side")),
              O._letter(value) or (DOUBT if O._asked(value) else ""), _text(sheet.get(line, "bomb")))
    start = _url(r.url) or _url(sheet.get(line, "url"))
    rows = [Row(*common, ENEMY if k.who == THEIRS else k.who, EVENTS[k.kind], _enemy(k), *_times(k.clock),
                _url(k.link) or start)
            for k in fields(kills, died, moments)]
    links = frozenset(at for at in (O._link(r.url), O._link(sheet.get(line, "url"))) if at)
    return Want(m.at, m.label, m.start, r.round, rows, r.url, _differs(r, kills, died), links)


def _differs(r: RoundOut, kills: dict[str, int], died: list[str]) -> str:
    """O que as kills e as mortes da planilha têm de diferente das do programa ("" se nada, ou se ele não as leu)."""
    if not O._kills_read(r) or "kills" in r.unsure:
        return ""
    words = [f"{who} {n} (programa: {ours})" for who, n in kills.items() if n != (ours := r.kills.get(who, 0))]
    words += [f"{who} {'morreu (programa: não)' if who in died else 'não morreu (programa: morreu)'}" for who in PLAYERS
              if (who in died) != bool((r.died or {}).get(who))]
    return ", ".join(words)


# --------------------------------------------------------------------------
# O que está na aba e o que devia estar
# --------------------------------------------------------------------------

SAME, FILL, ASK = "igual", "preenche", "pergunta"


def _near(a: Row, b: Row) -> bool:
    """A mesma hora?"""
    return None not in (a.time, b.time) and a.time[0] == b.time[0] and abs(a.time[1] - b.time[1]) <= SLACK_S


def _unknown(value: str) -> bool:
    return value in ("", DOUBT)


def _same_enemy(a: str, b: str) -> bool:
    """O mesmo adversário, escrito de outro jeito?"""
    return oponente.same_nick(a, b)


def _enemy_of(was: str, now: str, sure: bool) -> tuple[str, bool]:
    """(o "Opponent" que fica, o programa diz outro nome que o da aba?). O que está lá fica, a não ser que o do programa seja o
    mesmo nome mais completo (``oponente.better``); a célula vazia ou com "?" recebe o do programa. ``sure``: as duas linhas são
    mesmo da mesma kill (``_sure``); sem isso, o nome do programa não entra."""
    if not _unknown(was):
        if not sure or _unknown(now):
            return was, False
        same = _same_enemy(was, now)
        return oponente.better(was, now) if same else was, not same
    if sure and now:
        return now, False
    return was or (DOUBT if now else ""), False


def _sure(a: Row, b: Row, there: list[Row], now: list[Row]) -> bool:
    """A linha ``a`` da aba (``there``) e a ``b`` do programa (``now``) são da mesma kill? Porque o jogador só tem uma dessas no
    round; porque a linha da aba só estava reservada, sem hora e sem nome, e recebe tudo de ``b``; ou pela hora. Com duas dele
    quase na mesma hora e nomes diferentes, a hora só diz qual é qual se as da aba são exatamente as do programa."""
    def mine(rows):
        return [x for x in rows if (x.who, x.event) == (b.who, b.event)]

    if a.time is None and _unknown(a.opponent) or len(mine(now)) == 1:
        return True
    if not _near(a, b):
        return False
    rivals = any(x is not b and _near(a, x) and not _same_enemy(x.opponent, b.opponent) for x in mine(now))
    return not rivals or sorted(x.time for x in mine(there) if x.time) == sorted(x.time for x in mine(now) if x.time)


def _alike(name: str, a: str, b: str) -> bool:
    if name == "team":
        return O._same(a, b)
    return _map_key(a) == _map_key(b) if name == "map" else _plain(a) == _plain(b)


def _known_first(was: Row, now: Row, names) -> tuple[dict[str, str], list[str]]:
    """O que fica em cada campo de ``names``, e os em que os dois dizem coisas diferentes (neles, o do programa). O "?" do
    programa não apaga nada."""
    out, other = {}, []
    for name in names:
        a, b = getattr(was, name), getattr(now, name)
        keep = _unknown(b) or not _unknown(a) and _alike(name, a, b)
        out[name] = a if keep else b
        other += [name] if not keep and not _unknown(a) else []
    return out, other


def _joined(was: Row, now: Row, starts=frozenset(), sure: bool = True) -> tuple[Row, list[str]]:
    """A linha da aba com o que o programa sabe a mais, e os campos dela que ele tem que deixar trocar (os horários, só se ela
    tem hora; "Opponent", só se ela tem um nome). ``sure``: ``_sure``."""
    out, other = _known_first(was, now, (*_KEY, "who"))
    out |= _known_first(was, now, _COPIED)[0]
    kept = _kept(was.link, now.link)
    if O._link(now.link) not in {None, *starts} and _loose(was.link, now.link, starts):      # (o programa tem o da kill)
        kept = kept if now.time is None and was.time is not None else now.link
    out["opponent"], enemy = _enemy_of(was.opponent, now.opponent, sure)
    if enemy:
        out["opponent"] = now.opponent
    if was.time is None:
        out |= {"clock": now.clock, "after": now.after, "link": now.link or was.link} if now.time else {
            "clock": DOUBT, "after": "", "link": kept}
        return was._replace(**out), ["opponent"] if enemy else []
    other += ["opponent"] if enemy else []
    if now.time is None or _near(was, now):
        out |= {"link": kept}
    else:
        out |= {"clock": now.clock, "after": now.after, "link": now.link or was.link}
        other.append("time")
    return was._replace(**out), other


def _kept(link: str, start: str) -> str:
    """O link que está lá, ou o do programa, se o script não o aceita (um clipe de outro site travaria o vídeo inteiro)."""
    return link if _LINK_RE.fullmatch(link) or not start else start


def _loose(link: str, moment: str, starts) -> bool:
    """O link não é o do momento? (o do começo do round, ou outro ponto do mesmo vídeo; o de outro vídeo da partida serve)"""
    a, b = O._link(link), O._link(moment)
    return a is None or a in starts or a[0] == b[0] and abs(a[1] - b[1]) > LINK_SLACK_S


# Que linha é qual, entre as do mesmo jogador e do mesmo evento: a da mesma hora; a sem hora que agora se sabe; a hora que ele
# pôs onde o programa não sabe (nas duas, só se o adversário não é outro); as duas sem; e, por fim, a que tem outra hora
_RULES = (lambda a, b: a.time is not None and a.time == b.time, _near,
          lambda a, b: a.time is None and b.time is not None and not _other_enemy(a, b),
          lambda a, b: a.time is not None and b.time is None and not _other_enemy(a, b),
          lambda a, b: a.time is None, lambda a, b: True)


def _other_enemy(a: Row, b: Row) -> bool:
    return not (_unknown(a.opponent) or _unknown(b.opponent) or _same_enemy(a.opponent, b.opponent))


def _pairs(there: list[Row], now: list[Row]) -> tuple[dict[int, int], list[int]]:
    """(a linha de ``now`` -> a de ``there`` que é a mesma, as de ``there`` que sobram). Em cada regra, primeiro as de mesmo
    adversário (duas kills do mesmo jogador na mesma hora não trocam de nome)."""
    left, pairs = list(range(len(there))), {}
    for fits in _RULES:
        for named in (True, False):
            for i, b in enumerate(now):
                found = next((n for n in left if i not in pairs and there[n].event == b.event
                              and (there[n].who == b.who or b.event == EVENTS[PLANT]) and fits(there[n], b)
                              and (not named or not _unknown(b.opponent) and not _unknown(there[n].opponent)
                                   and _same_enemy(there[n].opponent, b.opponent))), None)
                if found is not None:
                    left.remove(found)
                    pairs[i] = found
    return pairs, left


def _place(rows: list[Row], late: list[Row]) -> list[Row]:
    """As linhas do round com as de ``late`` (a hora que ele pôs, o plant que só a aba tem) no lugar certo dele."""
    rows = list(rows)
    for x in late:
        later = (i for i, r in enumerate(rows) if x.time and (r.time is None or r.time > x.time))
        rows.insert(next(later, len(rows)), x)
    return rows


def compare(there: list[Row], now: list[Row], starts=frozenset()) -> tuple[str, list[Row], list[str], list[str]]:
    """O round da aba (``there``) e o que devia estar nela: (SAME, FILL ou ASK; as linhas como ficam, na ordem do round; o que
    está lá e muda; o que entra no lugar). Só a linha com hora é pergunta: a reservada e a com "?" são do programa."""
    pairs, left = _pairs(there, now)
    rows, late, theirs, ours, extra = [], [], [], [], []
    changed, moved = False, {}
    for i, b in enumerate(now):
        if i not in pairs:
            rows.append(b)
            extra.append(b.text())
            changed = True
            continue
        a = there[pairs[i]]
        row, other = _joined(a, b, starts, _sure(a, b, there, now))
        changed |= row != a
        (late if b.time is None and row.time is not None else rows).append(row)
        if {"who", "time", "opponent"} & set(other):
            theirs.append(a.text())
            ours.append(row.text())
        moved |= {name: (a, b) for name in other if name in _KEY}
    for x in (there[n] for n in left):
        if x.event == EVENTS[PLANT] and (x.time or x.clock or x.who not in PLAYERS):
            # (o plant que o programa não viu não prova que não houve: fica)
            row = x._replace(clock=x.clock or ("" if x.after else DOUBT), link=_kept(x.link, now[0].link),
                             **_known_first(x, now[0], (*_KEY, *_COPIED))[0])
            changed |= row != x
            late.append(row)
        elif x.time:                             # (a kill e a morte a mais, não: a "Dados das Taticas" diz quantas são)
            theirs.append(x.text())
        else:
            changed = True
    for name, (a, b) in moved.items():
        theirs.append(f"{_NAMES[name]} {getattr(a, name)}")
        ours.append(f"{_NAMES[name]} {getattr(b, name)}")
    level = ASK if theirs else FILL if changed else SAME
    return level, _place(rows, late), theirs, ours + (extra if theirs else [])


def _one_name(rounds) -> dict[str, str]:
    """{cada jeito de escrever um adversário: o que fica na partida} (``oponente.one_name``). ``rounds``: [(as linhas que já estão
    escritas, as do programa)] de cada round dela."""
    there, now, pairs = Counter(), Counter(), Counter()
    for old, new in rounds:
        there.update(x.opponent for x in old)
        now.update(x.opponent for x in new)
        for i, n in _pairs(old, new)[0].items():
            if all(map(oponente.known, (old[n].opponent, new[i].opponent))) and _sure(old[n], new[i], old, new):
                pairs[old[n].opponent, new[i].opponent] += 1
    apart = oponente.died_together({x.opponent for x in rows if x.event == "Kill"} for both in rounds for rows in both)
    return oponente.one_name(there, now, pairs, apart)


def _fits(rows: list[Row]) -> bool:
    """O script aceita estas linhas como estão? (as que ele escreveu voltam inteiras, e uma recusada travaria o vídeo)"""
    return all((r.link == "" or _LINK_RE.fullmatch(r.link)) and r.result in ("W", "L", DOUBT, "")
               and all(re.fullmatch(r"[^\s=+\-@'][^\n]{0,59}", x) for x in (r.team, r.map, r.who, *filter(None, (r.side, r.bomb, r.opponent))))
               for r in rows)


def _renamed(rows: list[Row], names: dict[str, str]) -> list[Row]:
    return [x._replace(opponent=names.get(x.opponent, x.opponent)) for x in rows]


def _with_bomb(rows: list[Row], bomb: str) -> list[Row]:
    """As linhas da aba com a Bomb da "Dados das Taticas" (``bomb``) onde ela é "?"."""
    return rows if _unknown(bomb) else [r._replace(bomb=bomb) if r.bomb == DOUBT else r for r in rows]


def _filled(there: list[Row], now: list[Row]) -> list[Row]:
    """As linhas da aba com o nome e a Bomb que faltam nelas e o programa sabe: entram também no round com uma pergunta, que é só
    do resto."""
    out = _with_bomb(list(there), now[0].bomb)
    for i, n in _pairs(there, now)[0].items():
        if _unknown(there[n].opponent) and oponente.known(now[i].opponent) and there[n].time and _sure(there[n], now[i], there, now):
            out[n] = out[n]._replace(opponent=now[i].opponent)
    return out


def _completed(rows: list[Row], other: list[Row]) -> list[Row]:
    """As linhas de um vídeo com a hora que só o outro vídeo da mesma partida sabe (e o plant que só ele viu)."""
    pairs, _ = _pairs(rows, other)
    out, late = dict(enumerate(rows)), []
    for i, b in enumerate(other):
        a = rows[pairs[i]] if i in pairs else None
        if a is None:
            late += [b] if b.event == EVENTS[PLANT] else []
            continue
        if not _unknown(b.opponent) and _sure(a, b, rows, other):
            if _unknown(a.opponent):
                a = out[pairs[i]] = a._replace(opponent=b.opponent)
            elif not _same_enemy(a.opponent, b.opponent):       # (os dois vídeos dizem nomes diferentes: nenhum)
                a = out[pairs[i]] = a._replace(opponent=DOUBT)
                b = b._replace(opponent=DOUBT)
        if a.time is None and b.time is not None:
            late.append(_joined(out.pop(pairs[i]), b, sure=_sure(a, b, rows, other))[0])
        elif a.who == DOUBT:
            out[pairs[i]] = a._replace(who=b.who)
    return _place([out[i] for i in sorted(out)], late)


# --------------------------------------------------------------------------
# O plano
# --------------------------------------------------------------------------

def _no_bomb(rows) -> list[Row]:
    """As linhas em ordem, sem a Bomb: ela é cópia da "Dados das Taticas", e muda sozinha quando ele a preenche lá."""
    return sorted(r._replace(bomb="") for r in rows)


@dataclass(frozen=True)
class ClockClash(Clash):
    """Um round da aba diferente do que o programa tem: ele decide. ``before``: as linhas de lá, como vieram do script."""

    before: tuple = ()
    after: tuple[Row, ...] = ()
    there: tuple[Row, ...] = ()          # as de lá, já com os nomes que entram sem pergunta

    @property
    def seen(self) -> tuple:
        """As linhas de lá sem o número, que muda quando ele ordena a aba, e sem a Bomb, que muda quando ele preenche a outra."""
        return tuple(_no_bomb(self.there))


@dataclass
class Swap:
    """As linhas de um round que mudam: ``before`` como vieram do script, ``after`` como ficam. ``asked``: ele mandou trocar;
    ``names``: só os nomes (e a Bomb) que faltavam, num round em que ainda há uma pergunta ou que não está neste envio; ``link``:
    nem isso, só a Bomb com "?" de texto que passa a ser a fórmula."""

    want: Want
    before: tuple
    after: list[Row]
    asked: bool = False
    names: bool = False
    link: bool = False


@dataclass
class Plan:
    new: list[tuple[int, Want]] = field(default_factory=list)     # (a linha da aba em que ele entra embaixo, o round), em ordem
    swaps: list[Swap] = field(default_factory=list)
    clashes: list[tuple[int, ClockClash]] = field(default_factory=list)
    waits: dict[int, dict[int, str]] = field(default_factory=dict)           # mapa -> {round: por que espera}
    notes: dict[int, list[str]] = field(default_factory=dict)                # mapa -> os avisos dele
    same: dict[tuple[int, int], list[Row]] = field(default_factory=dict)     # (mapa, round) -> as linhas que já estão certas
    wants: list[Want] = field(default_factory=list)
    held: bool = False                   # algum round esperou o código novo do Google, por causa da fórmula da Bomb
    unsorted: bool = False               # há round novo, e a aba não está na ordem da "Dados das Taticas": ele vai no fim


def wanted(sheet: Sheet, maps: list[MapIn]) -> Plan:
    """O que cada round leva, ainda sem a aba: ``wants``, ``waits`` e os avisos dos vídeos sem a hora."""
    plan, placed, videos = Plan(), {}, {}
    for m in maps:
        if m.out.no_clock or not _timed(m.out) or m.start is None and not m.waiting:
            continue
        for r in m.out.rounds:
            if not r.in_video:
                continue
            found = UNSURE_MAP if m.waiting else MOVED if m.moved else _want(sheet, m, r)
            if isinstance(found, str):
                plan.waits.setdefault(m.at, {})[r.round] = found
                continue
            videos.setdefault(m.start, {}).setdefault(m.at, {})[r.round] = found
            if (m.start, r.round) not in placed:
                placed[m.start, r.round] = found
                plan.wants.append(found)
    for start, seen in videos.items():
        _join(placed, start, list(seen.values()))
    known, said = {start for start, _ in placed}, set()
    for m in maps:
        why = m.out.no_clock or ("" if _timed(m.out) or not any(r.moments for r in m.out.rounds) else
                                 NONE_IN_MAP)
        if why and m.start not in known and (m.start or m.waiting) and (m.out.video, why) not in said:
            said.add((m.out.video, why))
            plan.notes.setdefault(m.at, []).append(NONE + why)
    return plan


def _join(placed: dict[tuple[int, int], Want], start: int, videos: list[dict[int, Want]]) -> None:
    """Os vídeos da mesma partida ({round: o que ele leva} de cada um): o nome que um dá a um adversário vale nos outros, e cada um
    completa o "?" do primeiro que tem o round (o que está em ``placed``)."""
    for i, rounds in enumerate(videos[1:], 1):
        before = [(no, w) for was in videos[:i] for no, w in was.items()]
        names = _one_name([(w.rows, rounds[no].rows if no in rounds else []) for no, w in before] + [([], w.rows) for w in rounds.values()])
        for w in (*(w for _, w in before), *rounds.values()):
            w.rows = _renamed(w.rows, names)
    for no, w in ((no, w) for rounds in videos for no, w in rounds.items()):
        first = placed[start, no]
        if w is not first:
            first.rows = _completed(first.rows, w.rows)
            first.differs = first.differs if w.differs else ""


def _timed(out: MapOut) -> bool:
    return any(k.clock != DOUBT for r in out.rounds for k in r.moments)


def _his_bombs(now: list[Row], bomb: str, known) -> list[str]:
    """As Bombs das linhas da aba que não são a da "Dados das Taticas" (``bomb``) nem uma que o programa pôs (``known``)."""
    ok = {_plain(x) for x in (bomb, *known)}
    # (a linha só reservada, sem hora, não é ele que escreve; a fórmula de outra pessoa é o script que recusa, e diz)
    return [] if _unknown(bomb) else list(dict.fromkeys(
        r.bomb for r in now if (r.clock or r.after) and not _unknown(r.bomb) and r.bomb[0] != "=" and _plain(r.bomb) not in ok))


def plan(sheet: Sheet, maps: list[MapIn], tab: Tab, mine: dict | None = None, follow=(), sent: dict | None = None) -> Plan:
    """O que falta na aba. ``mine``: as linhas que este envio já viu certas em cada (mapa, round): o que ele apagou depois não
    volta. ``follow``: onde ele acabou de mandar trocar algo na "Dados das Taticas" (primeira linha do bloco, round): se as linhas
    da aba ainda são as de ``mine``, elas vão atrás sem outra pergunta. ``sent``: as Bombs que o programa já pôs em cada (mapa,
    round), neste envio ou nos de antes."""
    out, mine = wanted(sheet, maps), mine or {}
    blocks = _Blocks(sheet, maps)
    taken: set[int] = set()
    new: list[Want] = []
    found, matches, others = [], {}, {}
    once: set[tuple[int, int]] = set()
    for want in (w for w in out.wants if w.rows):
        if (match := (blocks.one(want.start), want.round)) in once:
            continue                                           # (o bloco repetido na planilha: a partida entra uma vez só)
        once.add(match)
        lines, doubtful = _lines_of(tab, want, blocks)
        lines = [n for n in lines if n not in taken]
        taken.update(lines)
        found.append((want, lines, doubtful))
        if not doubtful:
            matches.setdefault(want.start, []).append(([tab.rows[n] for n in lines], want.rows))
    for start in matches:
        here = [w for w in out.wants if w.start == start and w.rows]
        others[start] = _others(tab, here[0].rows[0], start, {w.round for w in here}, blocks, taken)
        matches[start] += [([tab.rows[n] for n in lines], []) for lines in others[start].values()]
    names = {start: _one_name(rounds) for start, rounds in matches.items()}
    for want, lines, doubtful in found:
        want.rows = _renamed(want.rows, names.get(want.start, {}))
        now = [tab.rows[n] for n in lines]
        linked = any(_linked(r.bomb) for r in now)
        # (a fórmula mostra a Bomb da "Dados das Taticas", que é a do programa; com duas partidas iguais no dia, "?")
        shows = DOUBT if len(blocks.of(*want.rows[0][:3])) > 1 else want.rows[0].bomb
        now = [r._replace(bomb=shows) if _linked(r.bomb) else r for r in now]
        there = _filled(_renamed(now, names.get(want.start, {})), want.rows)
        if odd := tab.odd(want.rows[0]):
            _note(out, want, f"{{}} tem na aba uma linha escrita de outro jeito (a {odd[0]}): não mexi")
            continue
        level, rows, theirs, ours = compare(there, want.rows, want.starts)
        level = FILL if level == SAME and there != now else level
        his = _his_bombs(now, want.rows[0].bomb, (*(sent or {}).get(want.key, ()), *(r.bomb for r in mine.get(want.key, ()))))
        if his:
            level, theirs, ours = ASK, [f"Bomb {' e '.join(his)}", *theirs], [f"Bomb {want.rows[0].bomb}", *ours]
        if doubtful and level != SAME:
            _note(out, want, "{} já está na aba, e não sei de qual das duas partidas do dia: não mexi")
            continue
        if linked and level != SAME:
            out.held = True
            out.notes.setdefault(want.at, []).append("horários das kills: " + LINKED.format(want.round))
            continue
        before = tuple(tuple(tab.raw[n]) for n in lines)
        # (o "?" de texto que pode ser a fórmula: só se ainda não se sabe a bomb)
        loose = not doubtful and _unknown(want.rows[0].bomb) and not tab.loose.isdisjoint(lines) and _fits(now)
        if not lines:
            if want.key not in mine:
                new.append(want)
        elif level == SAME:
            out.same[want.key] = now
            if loose:
                out.swaps.append(Swap(want, before, now, names=True, link=True))
        else:
            follows = not his and (want.start, want.round) in follow and _no_bomb(mine.get(want.key, ())) == _no_bomb(now)
            if level == FILL or follows:
                out.swaps.append(Swap(want, before, rows, follows))
            else:
                there = [r._replace(link=_kept(r.link, want.rows[0].link)) for r in there]
                size = f"o round passa de {len(lines)} para {len(rows)} linhas" if len(lines) != len(rows) else ""
                if want.differs and sorted(r[7:9] for r in now) != sorted(r[7:9] for r in rows):
                    # (quem pede a troca é a correção dele na "Dados das Taticas", e não o programa)
                    size = "; ".join(filter(None, (CORRECTED.format(sheet.tab), size)))
                out.clashes.append((want.at, ClockClash(want.label, want.round, WHAT, "; ".join(theirs),
                                                        "; ".join(ours) or "não tem", (), want.url, size, before=before,
                                                        after=tuple(rows), there=tuple(there))))
                if [(r.opponent, r.bomb) for r in there] != [(r.opponent, r.bomb) for r in now] and _fits(there):
                    out.swaps.append(Swap(want, before, there, names=True))      # (o nome que faltava não espera a resposta dele)
                elif loose:
                    out.swaps.append(Swap(want, before, now, names=True, link=True))
    for start, first in {start: next(w for w in out.wants if w.start == start and w.rows) for start in others}.items():
        twins = blocks.of(*first.rows[0][:3])
        apart = [b for b in blocks.matches(*first.rows[0][:3]) if b not in {blocks.one(s) for s in others}]
        for whose in (start, *apart):                          # (e a outra partida igual do dia, fora deste envio)
            if whose not in others:
                others[whose] = _others(tab, first.rows[0], whose, (), blocks, taken)
            for no, lines in others[whose].items():
                now = [tab.rows[n] for n in lines]
                bomb = blocks.bomb(whose, no, twins, [r.link for r in now])
                rows = _with_bomb(_renamed(now, names.get(whose, {})), bomb)
                out.held |= bool(bomb) and len(twins) > 1 and any(_linked(r.bomb) for r in now)
                if rows != now and _fits(rows):
                    out.swaps.append(Swap(Want(first.at, first.label, whose, no, rows, twin=whose != start),
                                          tuple(tuple(tab.raw[n]) for n in lines), rows, names=True))
    if new:
        order = _Order(tab, blocks)
        out.new = sorted(((order.below(w), w) for w in new), key=lambda x: (x[0], blocks.place(x[1].start, x[1].round)))
        out.unsorted = not order.sorted
    asked: dict[int, list[int]] = {}
    for want, *_ in found:
        if want.rows[0].bomb == DOUBT and len(blocks.of(*want.rows[0][:3])) > 1:
            asked.setdefault(want.at, []).append(want.round)
    for at, rounds in asked.items():
        which = ("do round " if len(rounds) == 1 else "dos rounds ") + O._rounds_text(rounds)
        out.notes.setdefault(at, []).append("horários das kills: " + TWICE.format(which, sheet.tab))
    touched = {w.key for w in (*new, *(s.want for s in out.swaps))} | {(i, x.round) for i, x in out.clashes}
    _say_differences(out, [w for w in out.wants if w.differs and w.key in touched])
    return out


def _others(tab: Tab, row: Row, start: int, here, blocks: _Blocks, taken: set[int]) -> dict[int, list[int]]:
    """{round: as linhas da aba} dos rounds da partida ``start`` que não estão neste envio (de outro vídeo dela, ou que esperam; os
    que estão: ``here``): neles só entram o nome do adversário e a Bomb que falta. ``row``: uma linha com a data, o time e o mapa."""
    out, twins, start = {}, blocks.matches(*row[:3]), blocks.one(start)
    for no in range(1, O.BLOCK + 1):
        lines = [n for n in tab.of(row._replace(round=no)) if n not in taken] if no not in here else []
        whose = {n: blocks.owner(tab.rows[n].link, no, twins) if len(twins) > 1 else start for n in lines}
        if start in whose.values() and None not in whose.values() and not tab.odd(row._replace(round=no)):
            out[no] = [n for n in lines if whose[n] == start]
    return out


def _note(out: Plan, want: Want, text: str) -> None:
    out.notes.setdefault(want.at, []).append("horários das kills: " + text.format(f"o round {want.round}"))


def _say_differences(out: Plan, wants: list[Want]) -> None:
    """Um aviso por mapa: as kills da planilha que não são as do programa."""
    for at in dict.fromkeys(w.at for w in wants):
        here = [w for w in wants if w.at == at]
        which = "; ".join(f"round {w.round}: {w.differs}" for w in here)
        out.notes.setdefault(at, []).append(
            f"horários das kills: {'no round' if len(here) == 1 else 'nos rounds'} {O._rounds_text(w.round for w in here)} "
            f'valem as kills e mortes da planilha, que não são as do programa, com "?" no que ele não viu ({which})')


class _Blocks:
    """Os blocos da "Dados das Taticas", para achar de qual é cada linha da aba."""

    def __init__(self, sheet: Sheet, maps: list[MapIn]):
        self.sheet = sheet
        self._block = {b.start: b for b in sheet.blocks if b.date}
        self._at: dict[tuple[str, str], list] = {}
        for b in sheet.blocks:
            if b.date:
                self._at.setdefault((b.date.isoformat(), b.key), []).append(b)
        self._known: dict[tuple[str, str, str], list[int]] = {}
        self._copy: dict[int, int] = {}
        # onde começa cada round (vídeo, segundo), pelos links do programa: (primeira linha do bloco, round) -> os links
        self._starts: dict[tuple[int, int], set] = {}
        for m in maps:
            for r in m.out.rounds if m.start is not None else ():
                self._starts.setdefault((m.start, r.round), set()).add(O._link(r.url))

    def of(self, day: str, team: str, name: str) -> list[int]:
        """Os blocos com esta data, este time e este mapa (dois, se eles jogaram o mapa duas vezes no dia)."""
        key = (day, team, _map_key(name))
        if key not in self._known:
            self._known[key] = [b.start for b in self._at.get((day, key[2]), ()) if O._same(b.team, team)]
        return self._known[key]

    def matches(self, day: str, team: str, name: str) -> list[int]:
        """As partidas desta data, time e mapa: como ``of``, com o bloco repetido (a mesma partida duas vezes na planilha) uma vez
        só, na primeira cópia."""
        return list(dict.fromkeys(self.one(b) for b in self.of(day, team, name)))

    def one(self, start: int) -> int:
        """A primeira cópia do bloco na planilha; ele mesmo, se não está repetido."""
        if start not in self._copy:
            mine = self._block.get(start)
            twins = [b.start for b in self._at.get((mine.date.isoformat(), mine.key), ()) if O._same(b.team, mine.team)] if mine else []
            self._copy[start] = next((b for b in twins if b < start and self._repeats(b, start)), start)
        return self._copy[start]

    def _repeats(self, a: int, b: int) -> bool:
        """Os dois blocos são da mesma partida? Todo round com link nos dois começa no mesmo ponto do mesmo vídeo."""
        both = [(x, y) for n in range(1, O.BLOCK + 1) if (x := self._began(a, n)) and (y := self._began(b, n))]
        return bool(both) and all(any(p[0] == q[0] and abs(p[1] - q[1]) <= O.URL_SLACK_S for p in x for q in y) for x, y in both)

    def owner(self, link: str, no: int, twins: list[int]) -> int | None:
        """De qual dos blocos é a linha com este link: o do último round que começou antes dele, no mesmo vídeo; None = não se
        sabe (nenhum, ou dois ao mesmo tempo)."""
        at = O._link(link)
        found = [(s[1], b) for b in twins for s in self._began(b, no) if at and s[0] == at[0] and s[1] - O.URL_SLACK_S <= at[1]]
        last = {b for at_s, b in found if at_s == max(found)[0]}
        return last.pop() if len(last) == 1 else None

    def _began(self, start: int, no: int) -> set[tuple[str, int]]:
        return {*self._starts.get((start, no), ()), O._link(self.sheet.get(start + no - 1, "url"))} - {None}

    def bomb(self, start: int, no: int, twins: list[int], links: list[str]) -> str:
        """A Bomb da "Dados das Taticas" de um round fora deste envio; "" se lá ela não tem um nome. ``links``: os das linhas dele na
        aba. Com duas partidas iguais no dia, "" também se a linha podia ser de outra que não tem o começo deste round: uma que não
        tem nenhum, ou que começou, no mesmo vídeo, entre ele e a linha."""
        line = start + no - 1
        bomb = _text(self.sheet.get(line, "bomb"))
        if _unknown(bomb) or any(O._placeholder(self.sheet.get(line, f)) for f in (*O._ROUND_FIELDS, "bomb")):
            return ""
        for other in (b for b in twins if self.one(b) != self.one(start) and not self._began(b, no)):
            began = [s for n in range(1, O.BLOCK + 1) for s in self._began(other, n)]
            if not began or any(o[0] == s[0] == at[0] and o[1] <= s[1] <= at[1] for s in began for o in self._began(start, no)
                                for at in map(O._link, links)):
                return ""
        return bomb

    def place(self, start: int, no: int) -> tuple[str, int, int]:
        """A ordem da "Dados das Taticas": o dia e, nele, a ordem dos blocos."""
        start = self.one(start)
        return self._block[start].date.isoformat() if start in self._block else "", start, no


class _Order:
    """Onde entra na aba um round que ainda não está nela: embaixo do último dos que vêm antes dele na "Dados das Taticas"."""

    def __init__(self, tab: Tab, blocks: _Blocks):
        self._blocks, self._last = blocks, tab.free - 1
        places = []
        for line, values in sorted(tab.raw.items()):
            row, day, no = tab.rows.get(line), O._day(values[1]), O._whole(values[4])
            twins = blocks.matches(row.date if row else day.isoformat() if day else "", O._text(values[2]), O._text(values[3]))
            start = (twins[0] if len(twins) == 1 else
                     blocks.owner(O._text(values[len(HEADER)]), no, twins) if twins and no else None)     # (a última é o link)
            if start is not None and no:         # (a linha que não se sabe de onde é não conta)
                places.append((blocks.place(start, no), line))
        self._places, self._lines = [p for p, _ in places], [n for _, n in places]
        self.sorted = all(a <= b for a, b in zip(self._places, self._places[1:]))

    def below(self, want: Want) -> int:
        """A linha da aba em que o round entra embaixo (1 = os títulos); com a aba em outra ordem, a última."""
        if not self.sorted or not self._lines:
            return self._last
        at = bisect_left(self._places, self._blocks.place(want.start, want.round))
        return self._lines[at - 1] if at else 1


def _lines_of(tab: Tab, want: Want, blocks: _Blocks) -> tuple[list[int], bool]:
    """As linhas do round na aba, e se há dúvida de que são desta partida (o mesmo time e mapa duas vezes no dia)."""
    lines = tab.of(want.rows[0])
    if not lines:
        # (o mesmo ponto do mesmo vídeo com outra data, time ou mapa: ele corrigiu a "Dados das Taticas" depois)
        moved = tab.linked(want)
        return ([] if moved and blocks.of(*tab.rows[moved[0]][:3]) else moved), False
    twins = blocks.matches(*want.rows[0][:3])
    if len(twins) < 2:
        return lines, False
    owner = {n: blocks.owner(tab.rows[n].link, want.round, twins) for n in lines}
    own, lost = ([n for n in lines if owner[n] == whose] for whose in (blocks.one(want.start), None))
    return (own, False) if own or not lost else (lost, True)
