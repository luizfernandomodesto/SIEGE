"""O relógio das kills das lives já rodadas: a planilha ``relogio_das_kills.xlsx`` de um conjunto (o botão "Relógio das kills").

A live analisada antes de o relógio do round ser lido (0.17.53) não tem a hora das kills, mas a caixa-preta dela
(``caixapreta``, desde a 0.17.49) tem a barra de cima de cada tela, com o relógio, em resolução cheia, a cada 1 a 10 segundos. É
o bastante: numa tela o relógio anda junto com o vídeo, e a reta dele dá a hora de cada linha do feed (``relogio``). Nada é
baixado, e nada do que está na pasta da live muda.

- As kills e as mortes mostradas são sempre as da planilha da live (com o que o analista já corrigiu): uma linha para cada
  uma. A leitura de hoje só dá a hora delas; o que não casar com uma kill da planilha sai "?" (``momentos.fields``).
- Live já com o relógio nas leituras: vale a aba "Relógio das kills" da planilha dela.
- Sem a caixa-preta inteira: na live de uma tela só, as fotos da barra de cima do kills_linhas.npz (uma por linha do feed); nas
  outras, "?" no que faltar.
- O que foi lido da caixa-preta (ou das fotos) fica em ``relogio.json``, na pasta da live: na próxima vez ela não é lida de novo,
  e ele vale também se ela já foi apagada. A hora de cada kill também fica lá: é com ela que o "Enviar para a oficial"
  preenche a aba "Relógio das kills" (``kept``).
- Os personagens de cada round saem da mesma caixa-preta e da mesma conta, para o envio à oficial (``personagens_lives``).
- O nome do adversário de cada kill e de cada morte sai dos recortes do kill feed que a live em grade já guardou (``nomefeed``, 1 a 2
  minutos por live, uma vez só) ou, na de uma tela só, do OCR das leituras. Fica no ``nomes.json`` da pasta dela (``named``).
"""

from __future__ import annotations

import json
import os
from collections import Counter
import zipfile
import zlib
from dataclasses import dataclass, field
from pathlib import Path

from . import momentos, nomefeed, oponente, personagens_lives, readings, relogio, report
from .avisos import say as _say, warn as _warn
from .caixapreta import FILE as BOX_FILE, _plain, box_path
from .inicio_round import SAME_BANNER_S, _csv_rows, _video_id, folder_links
from .momentos import Moment
from .video import VideoSource

SHEET = "relogio_das_kills.xlsx"
SPANS_FILE = "relogio.json"
NAMES_FILE = "nomes.json"
READER = 1                    # muda quando a leitura do relógio muda: o relogio.json de antes não vale mais
# Muda quando a conta das kills ou da hora delas muda (``momentos``, ``killfeed``): as lives em que o botão já passou refazem as
# kills no próximo envio, uns 10 s cada. Não é a versão do programa: seria toda pasta de novo a cada atualização.
COUNT = 5
NAMED = (momentos.KILL, momentos.DEATH)     # os momentos que têm um adversário
# quanto do tempo de uma live é a leitura do relógio na caixa-preta, e a dos personagens (o resto refaz as kills)
BOX_SHARE, PICKS_SHARE = 0.25, 0.2
NAMES_SHARE = 0.5             # ... e onde começa a dos nomes dos adversários

READY, BOX, PHOTOS, NO_BOX, NO_KILLS = "pronta", "caixa-preta", "fotos", "sem caixa-preta", "sem kills"
NO_READINGS = "sem leituras"


IN_USE = f"Não deu para gravar a {SHEET}: ela deve estar aberta no Excel. Feche e tente de novo."


class Stopped(Exception):
    """Quem pediu mandou parar."""


class _Broken(Exception):
    """Um arquivo da live que não abre: o texto é o que o analista lê; o erro de verdade (``__cause__``) vai para o registro."""


@dataclass
class Live:
    """Uma live do conjunto e de onde veio a hora das kills dela."""

    name: str
    how: str = ""             # READY, BOX...; "" se deu erro
    problem: str = ""         # o que não deixou completar a live (a hora que faltar sai "?")
    events: int = 0           # kills e mortes
    timed: int = 0            # ... com a hora
    detail: str = ""          # o erro do programa por trás do ``problem``, só para o registro
    unread: int = 0           # rounds em que as kills são "?"
    picks: tuple = (0, 0)     # personagens lidos da caixa-preta, de quantos (5 por round)
    names: int = 0            # kills e mortes com o nome do adversário


@dataclass
class Result:
    path: Path                # a planilha (gravada, se ``saved``)
    lives: list[Live] = field(default_factory=list)
    saved: bool = False
    problem: str = ""         # por que a planilha não foi gravada
    in_use: bool = False      # ... porque ela está aberta no Excel (fechando, dá para tentar de novo)
    rows: list = field(default_factory=list, repr=False)          # as linhas já prontas (``save``)

    def named(self, how: str) -> list[str]:
        return [live.name for live in self.lives if live.how == how and not live.problem]

    def save(self) -> "Result":
        """Grava a planilha com as linhas prontas. Com ela aberta no Excel, é só chamar de novo: nada é lido outra vez."""
        self.problem, self.in_use = "", False
        try:
            report.write_clock_sheet(self.rows, self.path)
            self.saved = True
        except PermissionError:
            self.problem, self.in_use = IN_USE, True
        except OSError as exc:
            self.problem = f"Não deu para gravar a {SHEET}: confira se há espaço no disco ({exc.strerror or type(exc).__name__})."
        return self

    def text(self, most: int | None = None) -> str:
        """O resumo, para a linha de comando e para a janela. ``most``: quantos nomes de lives mostrar em cada lista (a do
        registro vai inteira, com os erros do programa)."""
        def names(found: list[str]) -> str:
            more = len(found) - most if most is not None else 0
            return ", ".join(found[:most]) + f" e mais {more} (a lista está no registro)" if more > 0 else ", ".join(found)

        out = []
        shown = [live for live in self.lives if live.events]
        if shown:
            events, timed = sum(live.events for live in shown), sum(live.timed for live in shown)
            out.append(f"{_count(len(shown), 'live', 'lives')}: {timed} de {events} kills e mortes com a hora do round"
                       + (f" ({min(99, round(100 * timed / events))}%); as outras saem com \"?\"." if timed < events else "."))
            named = sum(live.names for live in shown)
            out.append(f"Nome do adversário: em {named} de {events}" + ("; as outras saem com \"?\"." if named < events else "."))
        picks, places = (sum(live.picks[i] for live in self.lives) for i in (0, 1))
        if picks:
            out.append(f"Personagens do nosso time: {picks} de {places} lidos. Eles não entram nesta planilha: vão para a oficial "
                       "(Atom OP a Kas OP) no \"Enviar para a oficial\".")
        unread = sum(live.unread for live in self.lives)
        if unread:
            out.append(f"{_count(unread, 'round', 'rounds')} com as kills \"?\" (quase nada do feed foi lido): na planilha só "
                       "estão as que apareceram, embaixo de um aviso.")
        no_box = self.named(NO_BOX)
        if no_box:
            out.append(f"Sem a caixa-preta ({_count(len(no_box), 'live', 'lives')}, tudo com \"?\"): {names(no_box)}. Ela "
                       "fica na pasta caixa_preta do conjunto e existe nas lives rodadas desde a 0.17.49.")
        no_readings = self.named(NO_READINGS)
        if no_readings:
            out.append(f"Sem o {readings.FILE} na pasta da live ({_count(len(no_readings), 'live', 'lives')}, tudo com \"?\"): "
                       f"{names(no_readings)}.")
        photos = self.named(PHOTOS)
        if photos:
            out.append(f"Sem a caixa-preta inteira, com a hora lida das fotos do kill feed (tela única): {names(photos)}.")
        no_kills = self.named(NO_KILLS)
        if no_kills:
            out.append(f"Sem kills lidos (não entram): {names(no_kills)}.")
        broken = [live for live in self.lives if live.problem]
        for live in broken[:most]:
            why = live.problem + (f": {live.detail}" if live.detail and most is None else "")
            out.append(f"{live.name}: não deu para completar ({why}); a hora que falta sai com \"?\"." if live.events else
                       f"{live.name}: ficou de fora ({why}).")
        if len(broken) > len(broken[:most]):
            out.append(f"E mais {_count(len(broken) - most, 'live', 'lives')} com problema (a lista está no registro).")
        if self.problem:
            out.append(self.problem)
        elif self.saved:
            out.append(f"Planilha: {self.path}")
        return "\n".join(out)


def _count(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def make(folder, say=lambda text, done: None, stop=lambda: False) -> Result:
    """Faz a ``SHEET`` da pasta (a do conjunto, uma subpasta dele ou a de uma live). ``say(texto, de 0 a 1)``: o andamento;
    ``stop()``: verdadeiro para parar (``Stopped``; nada é gravado, e o que já foi lido das caixas-pretas fica guardado)."""
    folder = Path(folder).resolve()
    sheets = report.video_sheets(folder)
    result = Result(folder / SHEET)
    if not sheets:
        result.problem = "Não achei nenhuma live analisada (planilha.xlsx) nessa pasta."
        return result
    if _in_use(result.path):              # (melhor dizer já do que depois de ler tudo)
        result.problem, result.in_use = IN_USE, True
        return result
    videos = []
    for n, sheet in enumerate(sheets):
        live = Live(sheet.parent.name)

        def tell(text: str, done: float) -> None:
            if stop():
                raise Stopped
            say(f"Live {n + 1} de {len(sheets)}, {live.name}: {text}", (n + done) / len(sheets))

        tell("lendo a planilha", 0.0)
        try:
            rows = report.read_sheet(sheet)
        except Exception as exc:  # noqa: BLE001 - planilha estragada
            rows, live.detail = [], _plain(exc)
        if not rows:
            live.problem = "a planilha.xlsx dela está vazia ou não abriu"
            result.lives.append(live)
            continue
        rows = _linked(report.up_to_date(rows, live.name), sheet.parent)
        try:
            rows = _timed(rows, sheet.parent, live, tell)
        except Stopped:
            raise
        except Exception as exc:  # noqa: BLE001 - uma live com problema não para as outras
            cause = exc.__cause__ if isinstance(exc, _Broken) else exc
            live.problem = str(exc) if isinstance(exc, _Broken) else "erro do programa"
            live.detail = _plain(cause) if cause is not None else ""
        fields = report.clock_rows(rows)
        live.unread = sum(r.event == report.CLOCK_EVENTS[momentos.UNREAD] for r in fields)
        fields = [r for r in fields if r.event in (report.CLOCK_EVENTS[momentos.KILL], report.CLOCK_EVENTS[momentos.DEATH])]
        live.events, live.timed = len(fields), sum(r.clock != momentos.DOUBT for r in fields)
        live.names = sum(r.opponent_nick not in ("", momentos.DOUBT) for r in fields)
        result.lives.append(live)
        videos.append(rows)
    done = {sheet.parent for sheet in sheets}
    result.lives += [Live(path.parent.name, problem=f"a análise dela não terminou: não tem a {report.SHEET_FILE}")
                     for path in sorted(folder.glob(f"**/{readings.FILE}")) if path.parent not in done]
    if stop():                            # (cancelado enquanto a última live acabava)
        raise Stopped
    say("Gravando a planilha", 1.0)
    rows = report.by_date(videos)
    if not report.clock_rows(rows):
        result.problem = "Nenhuma live dessa pasta tem as kills lidas."
        return result
    result.rows = rows
    return result.save()


def _in_use(path: Path) -> bool:
    """A planilha de antes está aberta no Excel (ele não deixa gravar por cima)."""
    try:
        with open(path, "r+b"):
            return False
    except FileNotFoundError:
        return False
    except OSError:
        return True


def _linked(rows: list, folder: Path) -> list:
    """As linhas com o link do começo do round, também na planilha de antes de a coluna "Link do round" existir: é o que a kill sem
    hora mostra."""
    if all(row.link or not row.kills for row in rows):
        return rows
    try:
        links = folder_links(folder)
    except Exception as exc:  # noqa: BLE001 - leituras estragadas: fica sem o link
        _warn(folder, "não consegui o link do começo dos rounds, e a kill sem hora fica sem link", exc)
        return rows
    return [row if row.link else row._replace(link=links.get((row.map, row.round), "")) for row in rows]


def _timed(rows: list, folder: Path, live: Live, tell) -> list:
    """As linhas da planilha da live com a hora de cada kill e de cada morte. ``live`` fica com de onde ela veio e o que faltou."""
    if not any(row.kills for row in rows):
        live.how = NO_KILLS
        return rows
    path = folder / readings.FILE
    timed = any(m.clock != momentos.DOUBT for row in rows for m in row.moments)
    if not path.exists():
        live.how = READY if timed else NO_READINGS
        return rows
    try:
        data = readings.load(path)
        kills = data.get("kills") or {}
    except Exception as exc:  # noqa: BLE001 - qualquer erro aqui é o arquivo
        if timed:
            live.how = READY
            return rows
        raise _Broken(f"o {readings.FILE} dela está estragado") from exc

    def names(done: float) -> None:
        tell(f"lendo os nomes dos adversários no kill feed, {100 * done:.0f}%", NAMES_SHARE + (1 - NAMES_SHARE) * done)

    if "relogio" in kills and any(row.moments for row in rows):
        live.how = READY
        return named(rows, folder, data, names)
    if not kills.get("linhas"):
        live.how = NO_BOX
        return rows
    if "relogio" in kills:
        spans, live.how = kills["relogio"], READY
    else:
        spans = _spans(folder, kills, live, tell)
        data = personagens_lives.with_icons(folder, data, spans, lambda text, done: tell(text, BOX_SHARE + PICKS_SHARE * done))
    tell("vendo a hora de cada kill", BOX_SHARE + PICKS_SHARE)
    rows = _replayed(rows, folder, data, spans)
    if live.how in (BOX, PHOTOS):
        _keep(folder, rows, spans, live.how)
    personagens_lives.keep(folder, _matches(rows))
    live.picks = personagens_lives.count(rows, folder)
    return named(rows, folder, data, names)


def _replayed(rows: list, folder: Path, data: dict, spans: list) -> list:
    """As kills refeitas pelas leituras (``data``) com os trechos do relógio: as linhas da planilha, com os momentos."""
    return _with_maps(rows, folder, readings.replay({**data, "kills": {**data["kills"], "relogio": spans}}))


def _with_maps(rows: list, folder: Path, maps: list) -> list:
    """As linhas da planilha com os momentos dos rounds refeitos."""
    report.apply_round_fixes(maps, folder.name)
    csv_rows = _csv_rows(folder)
    source = VideoSource(folder, folder.name, _video_id(folder, csv_rows))
    return _joined(rows, maps, source, csv_rows)


# ------------------------------------------------------------------------------------------------ o que fica guardado

def _saved(folder: Path) -> dict:
    """``_load``, com o que não abre valendo {}: a caixa-preta é lida de novo."""
    try:
        return _load(folder)
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def _load(folder: Path) -> dict:
    """O ``SPANS_FILE`` da live, se é da leitura de hoje e da caixa-preta (ou das fotos) que está lá; {} se não, ou sem ele. O arquivo
    estragado é erro."""
    try:
        text = (folder / SPANS_FILE).read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    saved = json.loads(text)
    if saved["leitor"] != READER or not isinstance(saved["trechos"], list):
        return {}
    box = next((p for p in (folder / BOX_FILE, box_path(folder)) if p.exists()), None)
    # (sem a caixa-preta, que ele pode ter apagado, vale o que foi lido dela)
    return {} if box is not None and saved.get("caixa_preta", box.stat().st_size) != box.stat().st_size else saved


def _broken_file(folder: Path) -> str:
    """Por que o ``SPANS_FILE`` que está na pasta não serve, e o que fazer; "" se ele abre, ou se não há."""
    try:
        _load(folder)
    except (ValueError, KeyError, TypeError):
        return (f"o arquivo {SPANS_FILE}, com a hora das kills já lida, está corrompido. "
                + ('Clique de novo no botão "Relógio das kills", que ele refaz o arquivo' if can_read(folder) else
                   "A caixa-preta desta live não existe mais: só rodando o vídeo de novo"))
    except OSError:
        return f"não deu para abrir o {SPANS_FILE}, com a hora das kills já lida. Feche o programa que está com ele aberto e tente de novo"
    return ""


def _write(path: Path, saved: dict) -> None:
    try:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(saved, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:           # (sem espaço ou pasta só de leitura: na próxima vez é lido de novo)
        pass


def _keep(folder: Path, rows: list, spans: list, how: str) -> None:
    """Guarda no ``SPANS_FILE`` a hora de cada kill já vista. (A caixa-preta lida pela metade não guarda nada: é lida de novo.)"""
    saved = _saved(folder) if how == BOX else {"leitor": READER, "trechos": spans}
    if saved:
        groups = [[(row.map, row.round, row.result, [list(m) for m in row.moments]) for row in group] for group in _matches(rows)]
        _write(folder / SPANS_FILE, {**saved, "momentos": {**_moments_stamp(folder), "partidas": groups}})


def _moments_stamp(folder: Path) -> dict:
    """O que faz as kills guardadas valerem: a mesma conta (``COUNT``) sobre as mesmas leituras."""
    return {"conta": COUNT, "leituras": (folder / readings.FILE).stat().st_size}


def kept(rows: list, folder: Path, tell=None) -> list | None:
    """As linhas da planilha de uma live antiga com a hora de cada kill que o botão "Relógio das kills" já leu (ou a análise dela,
    se o relógio está nas leituras); None se ele ainda não passou por ela. A caixa-preta nunca é aberta aqui; se a
    conta mudou (``COUNT``), só as kills são refeitas. ``tell``: o andamento dos nomes (``named``)."""
    saved = _saved(folder)
    try:
        if not saved:
            data = readings.load(folder / readings.FILE)
            if "relogio" not in (data.get("kills") or {}):
                if (broken := _broken_file(folder)):
                    _say(folder, f"a hora das kills não vai: {broken}")
                return None
            if not any(row.moments for row in rows):
                rows = _replayed(rows, folder, data, data["kills"]["relogio"])
            return named(rows, folder, data, tell)
        stamp = _moments_stamp(folder)
        done = saved.get("momentos") or {}
        groups = _matches(rows)
        same = {key: done.get(key) for key in stamp} == stamp
        if same and [was[0][0] for was in done.get("partidas") or ()] == [group[0].map for group in groups]:
            out = []
            for group, was in zip(groups, done["partidas"]):
                found = {(no, wl): tuple(Moment(*m) for m in moments) for _, no, wl, moments in was}
                out += [row._replace(moments=found.get((row.round, row.result), ()) if row.kills else ()) for row in group]
            return named(out, folder, tell=tell)
        data = readings.load(folder / readings.FILE)
        rows = _replayed(rows, folder, data, saved["trechos"])
        _keep(folder, rows, saved["trechos"], BOX if "caixa_preta" in saved else PHOTOS)
        return named(rows, folder, data, tell)
    except Stopped:
        raise
    except Exception as exc:  # noqa: BLE001 - arquivo mexido ou leituras estragadas: fica como se o botão não tivesse passado
        if saved or not isinstance(exc, FileNotFoundError):      # (a pasta sem as leituras não é erro: nunca houve hora)
            _warn(folder, 'não consegui pegar a hora das kills, e ela não vai', exc)
        return None


def with_picks(rows: list, folder: Path) -> list:
    """As linhas da planilha de uma live antiga com os personagens que o botão "Relógio das kills" já leu (``personagens_lives``). Com
    erro, eles saem "?" nos rounds com kills: em branco, ninguém saberia que faltam."""
    def again() -> list:
        spans = _saved(folder).get("trechos", [])
        found = _replayed(rows, folder, personagens_lives.with_icons(folder, readings.load(folder / readings.FILE), spans), spans)
        personagens_lives.keep(folder, _matches(found))
        return found

    try:
        return personagens_lives.kept(_matches(rows), folder, again)
    except Exception as exc:  # noqa: BLE001 - arquivo mexido ou leituras estragadas: o resto da live vai do mesmo jeito
        _warn(folder, 'não consegui usar os personagens (Atom OP a Kas OP) já lidos, e eles saem "?"'
              + ('. Para ler de novo, clique em "Relógio das kills" para a pasta dela' if personagens_lives.waiting(folder) else ""), exc)
        return [row._replace(picks=(momentos.DOUBT,) * len(personagens_lives.PLAYERS)) if row.kills and not row.picks else row for row in rows]


def named(rows: list, folder: Path, data: dict | None = None, tell=None) -> list:
    """O nome do adversário nas kills e mortes de uma live rodada antes de o programa o ler (ou de o escrever com a sigla): só o
    nome muda; hora, link e kills ficam como estão, e o nome que ele corrigiu também. Cada adversário sai com um nome só na live
    inteira (``oponente.one_name``). ``tell(de 0 a 1)``: o andamento, que pode levantar ``Stopped``."""
    if not any(m.kind in NAMED and _unfinished(m.opponent) for row in rows for m in row.moments):
        return rows
    try:
        found, spelled = _names(rows, folder, data, tell)
        if not found:
            return rows
        out, now = [], Counter()
        for group, was in zip(_matches(rows), found, strict=True):
            rounds = {(no, wl): [Moment(who, kind, "", None, link, name) for who, kind, link, name in moments]
                      for no, wl, moments in was}
            now.update(m.opponent for moments in rounds.values() for m in moments)
            out += [(row, rounds.get((row.round, row.result), ())) for row in group]
        joined = [_with_names(row.moments, new, spelled) for row, new in out]
        pairs = Counter(pair for (row, new), moments in zip(out, joined) for pair in _same_plays(moments, new))
        there = Counter(spelled.get(m.opponent, m.opponent) for row, _ in out for m in row.moments if m.kind in NAMED)
        dead = [{spelled.get(m.opponent, m.opponent) for m in row.moments if m.kind == "Kill"} for row, _ in out]
        names = oponente.one_name(there, now, pairs, oponente.died_together(dead))
        return [row._replace(moments=tuple(m._replace(opponent=names.get(m.opponent, m.opponent)) if m.kind in NAMED else m
                                           for m in moments)) for (row, _), moments in zip(out, joined)]
    except Stopped:
        raise
    except Exception as exc:  # noqa: BLE001 - é só mais um campo: sem ele o resto vai como estava
        _warn(folder, 'não consegui ler os nomes dos adversários; os que faltam saem "?"', exc)
        return rows


def _unfinished(name: str) -> bool:
    """Falta o nome, uma letra dele ou a sigla?"""
    return oponente.DOUBT in name or oponente.shown(name) == oponente.whole(name) != oponente.TK


def _names(rows: list, folder: Path, data: dict | None, tell) -> tuple[list, dict]:
    """Os nomes dos lances de uma live: [[round, resultado, [[quem, evento, link, nome]...]]...] de cada partida da planilha; [] se
    os da planilha já são os de hoje. E, na de uma tela só, {o nome do TAB: como ele sai}. Fica no ``NAMES_FILE``: a leitura de 1 a 2
    minutos é uma vez só."""
    path = folder / readings.FILE
    stamp = {"leitor": nomefeed.READER, "conta": COUNT, "leituras": path.stat().st_size}
    try:
        saved = json.loads((folder / NAMES_FILE).read_text(encoding="utf-8"))
        saved = saved if isinstance(saved, dict) else {}
    except (OSError, ValueError):
        saved = {}
    if {k: saved.get(k) for k in stamp} == stamp and len(saved.get("partidas") or ()) in (0, len(_matches(rows))):
        return saved["partidas"], (saved.get("feed") or {}).get("grafias") or {}
    data = readings.load(path) if data is None else data
    kills = data.get("kills") or {}
    feed, out = None, []
    if not _names_of_today(data):
        spans = kills.get("relogio") or _saved(folder).get("trechos") or []
        kills = {k: v for k, v in kills.items() if k != oponente.KEY} | {"relogio": spans}
        maps = readings.replay({**data, "kills": kills})
        feed = saved.get("feed") if (saved.get("leitor"), saved.get("leituras")) == (stamp["leitor"], stamp["leituras"]) else None
        if feed is None:
            crops = readings.load_kill_crops(folder)
            if crops is None and "ocr" not in kills:     # (a live de antes de os recortes serem guardados)
                return [], {}
            feed = nomefeed.read(maps, kills, crops, data.get("lobby_nomes"), readings.load_tab_grid(folder), tell)
        oponente.fill(maps, {**kills, oponente.KEY: feed})
        again = _with_maps([row._replace(moments=()) for row in rows], folder, maps)
        out = [[[row.round, row.result, [[m.who, m.kind, m.link, m.opponent] for m in row.moments if m.kind in NAMED]]
                for row in group] for group in _matches(again)]
    _write(folder / NAMES_FILE, {**stamp, **({"feed": feed} if feed else {}), "partidas": out})
    return out, (feed or {}).get("grafias") or {}


def _names_of_today(data: dict) -> bool:
    """A análise da live já leu os nomes como o programa de hoje?"""
    kills = data.get("kills") or {}
    if "ocr" in kills and not kills.get("tab"):
        return True
    return not kills.get("linhas") or (kills.get(oponente.KEY) or {}).get("leitor", 0) >= nomefeed.READER


def _with_names(was: tuple, new, spelled=()) -> tuple:
    """Os momentos ``was`` de um round com o nome que a conta de agora (``new``) dá: o que falta, o mesmo jogador escrito mais
    completo (``oponente.better``), ou o que o OCR do TAB escreveu com a letra errada (``spelled``: o que ele leu -> o que sai). A
    kill é a mesma (``_plays``) ou fica como está."""
    def join(old: str, name: str) -> str:
        if old in ("", oponente.DOUBT):
            return name or old
        if old in spelled:
            return oponente.whole(spelled[old])
        return oponente.better(old, name) if name not in ("", oponente.DOUBT) and oponente.same_nick(old, name) else old

    return tuple(m._replace(opponent=join(m.opponent, name or "")) if m.kind in NAMED and (name is not None or m.opponent in spelled) else m
                 for m, name in _plays(was, new))


def _plays(was: tuple, new) -> list[tuple]:
    """[(o momento de ``was``, o nome que a conta de agora dá a ele; None se não se sabe qual é)]. A kill é a mesma se o jogador, o
    evento e o link (o segundo do vídeo) são os mesmos, e tantas vezes numa conta como na outra."""
    def key(m):
        return m.who, m.kind, m.link

    found: dict = {}
    for m in new:
        found.setdefault(key(m), []).append(m.opponent)
    count = Counter(key(m) for m in was)
    take = {k: iter(names) for k, names in found.items() if len(names) == count[k]}
    return [(m, next(take[key(m)]) if key(m) in take else None) for m in was]


def _same_plays(was: tuple, new) -> list[tuple[str, str]]:
    """[(o nome que ficou, o da conta de agora)] dos lances em que os dois são um nome."""
    return [(m.opponent, name) for m, name in _plays(was, new) if m.kind in NAMED and name and oponente.known(name) and oponente.known(m.opponent)]


def can_read(folder: Path) -> bool:
    """O botão "Relógio das kills" tem de onde tirar a hora desta live (a caixa-preta ou, na de uma tela só, as fotos)?"""
    folder = Path(folder)
    if any(p.exists() for p in (folder / BOX_FILE, box_path(folder))):
        return True
    try:
        if "ocr" not in (readings.load(folder / readings.FILE).get("kills") or {}):
            return False
    except Exception:  # noqa: BLE001 - sem as leituras, ou estragadas (``kept``, que vem antes no envio, já disse)
        return False
    try:
        return "barras" in (readings.load_kill_crops(folder) or {})
    except Exception as exc:  # noqa: BLE001 - as fotos estragadas
        _warn(folder, "as fotos do kill feed dela não abriram, e a hora das kills não sai delas", exc)
        return False


def _spans(folder: Path, kills: dict, live: Live, tell) -> list:
    """Os trechos do relógio (``relogio``) de uma live que não os tem nas leituras: da caixa-preta; sem ela, ou com ela pela
    metade, das fotos da live de uma tela só."""
    path = next((p for p in (folder / BOX_FILE, box_path(folder)) if p.exists()), None)
    spans = []
    if path is None:
        saved = _saved(folder)                     # (apagada depois de lida: vale o que ficou guardado dela)
        live.how, live.problem = NO_BOX, _broken_file(folder)
        if "caixa_preta" in saved:
            live.how, spans, live.problem = BOX, saved["trechos"], saved.get("falta", "")
    else:
        live.how = BOX
        try:
            spans, live.problem = _box_spans(path, folder / SPANS_FILE, tell)
        except _Broken as exc:
            live.problem, live.detail = str(exc), _plain(exc.__cause__) if exc.__cause__ else ""
    if (live.how == NO_BOX or live.problem) and "ocr" in kills:      # live de uma tela só
        try:
            photos = relogio.from_photos(readings.load_kill_crops(folder), kills["linhas"])
        except Exception as exc:  # noqa: BLE001 - o arquivo das fotos estragado: fica como sem elas
            photos, live.detail = None, "; ".join(x for x in (live.detail, f"fotos: {_plain(exc)}") if x)
            _warn(folder, "as fotos do kill feed dela não abriram, e a hora que falta sai \"?\"", exc)
        if photos:
            live.how, live.problem = PHOTOS, ""
            return photos
    return spans


def _box_spans(path: Path, file: Path, tell) -> tuple[list, str]:
    """Os trechos do relógio lidos da caixa-preta (ou do ``SPANS_FILE``, se ela já foi lida) e, se ela não tem a live toda, o que
    dizer dela."""
    stamp = {"leitor": READER, "caixa_preta": path.stat().st_size}
    saved = _saved(file.parent)
    if saved.get("caixa_preta") == stamp["caixa_preta"]:
        return saved["trechos"], saved.get("falta", "")
    left = total = 0

    def watch(i: int, n: int) -> None:
        nonlocal left
        tell(f"lendo o relógio na caixa-preta, {100 * i // n}%", BOX_SHARE * i / n)
        left = n - i - 1

    try:
        box = readings.load_black_box(path)
        left = total = len(box.videos.get("feed", {}).get("t", ()))
        # (a gravação que para no meio, sem espaço no disco, deixa o que já tinha gravado e o erro no índice)
        missing = "a caixa-preta dela parou de gravar no meio da análise" if box.index.get("erro") or not total else ""
        spans = relogio.from_box(box, watch)
    except (zipfile.BadZipFile, zlib.error, EOFError, ValueError, LookupError, AttributeError, TypeError) as exc:
        raise _Broken("a caixa-preta dela está estragada") from exc
    except OSError as exc:
        raise _Broken("não deu para abrir a caixa-preta dela") from exc
    if total and left == total:
        raise _Broken("os quadros da caixa-preta dela não abriram")
    if left:                  # (o ffmpeg parou no meio: vale o que deu para ler, e na próxima vez ela é lida de novo)
        return spans, "a caixa-preta dela só foi lida até um pedaço; tente de novo"
    _write(file, {**stamp, **({"falta": missing} if missing else {}), "trechos": spans})
    return spans, missing


def _matches(rows: list) -> list[list]:
    """As linhas da planilha de uma live separadas por partida: muda o mapa ou a contagem dos rounds recomeça (o mesmo mapa jogado
    duas vezes seguidas)."""
    groups: list[list] = []
    for row in rows:
        if groups and groups[-1][-1].map == row.map and groups[-1][-1].round < row.round:
            groups[-1].append(row)
        else:
            groups.append([row])
    return groups


def _joined(rows: list, maps: list, source: VideoSource, csv_rows: list[dict]) -> list:
    """As linhas da planilha com os momentos dos rounds refeitos pelas leituras (``maps``). O round da planilha e o refeito têm
    que ser o mesmo: mesmo mapa e número, mesmo W/L e, com o rounds.csv, o banner no mesmo ponto do vídeo."""
    banners: dict[tuple[str, int], list[float]] = {}
    for row in csv_rows:
        if (row.get("round") or "").isdigit() and (row.get("segundos") or "").isdigit():
            banners.setdefault((report.sheet_map_name(row.get("nome_mapa")) or f"Mapa {row.get('mapa')}", int(row["round"])),
                               []).append(float(row["segundos"]))
    free = list(maps)
    out = []
    for group in _matches(rows):
        same = [m for m in free if (report.sheet_map_name(m.name) or f"Mapa {m.number}") == group[0].map]
        # (o mapa jogado duas vezes no vídeo: a partida com mais rounds de mesmo resultado)
        match = max(same, key=lambda m: sum(r.result == ev.result for r, ev in zip(group, m.rounds)), default=None)
        if match is not None:
            free.remove(match)
        rounds = {ev.round_no: ev for ev in match.rounds} if match is not None else {}
        for row in group:
            ev = rounds.get(row.round)
            at = banners.get((row.map, row.round))
            if (ev is not None and ev.kills is not None and row.kills and ev.result == row.result
                    and (not at or ev.placeholder or min(abs(t - ev.t_start) for t in at) <= SAME_BANNER_S)):
                row = row._replace(picks=row.picks or report.pick_values(ev), moments=tuple(
                    m._replace(link=(source.link_at(m.t - momentos.LINK_BEFORE_S) or "") if m.t is not None else "")
                    for m in ev.kills.moments or ()))
            out.append(row)
    return out
