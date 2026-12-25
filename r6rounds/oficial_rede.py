"""A ligação com a planilha oficial: o código do script do Google e a conversa com ele.

A planilha é privada, e continua: quem lê e grava nela é um Google Apps Script que o analista cria uma vez
na conta dele (``assets/oficial.gs``, que sai pronto daqui com a planilha e uma chave sorteada). O programa
manda o pedido com a chave para o endereço do script; sem a chave, o script não faz nada.

O endereço e a chave valem como senha: nenhuma mensagem de erro, registro ou ``repr`` daqui os mostra. Por
isso os erros da rede (que trazem o endereço) nunca vão junto, nem como causa, no erro que sai daqui.
"""

from __future__ import annotations

import datetime as dt
import errno
import http.client
import json
import re
import secrets
import socket
import ssl
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from .oficial import PLAYERS, TEAM_KILLS

SCRIPT_FILE = Path(__file__).resolve().parent / "assets" / "oficial.gs"
CREATE_URL = "https://script.google.com/create"       # abre um projeto novo do Apps Script
PROJECTS_URL = "https://script.google.com/home"       # a lista dos projetos: quem já ligou atualiza o que criou
TIMEOUT_S = 90
CONFIG_KEY = "oficial"

_SHEET_RE = re.compile(r"docs\.google\.com/spreadsheets/(?:u/\d+/)?d/([A-Za-z0-9_-]{20,})(?:[/?#]|$)")
_KEY_RE = re.compile(r"[A-Za-z0-9_-]{32,}")
# O endereço que o Google mostra ao implantar; em conta de empresa ele leva o domínio dela.
_SCRIPT_RE = re.compile(r"https://script\.google\.com/(?:macros|a/macros/[A-Za-z0-9.-]+|a/[A-Za-z0-9.-]+/macros)"
                        r"/s/[A-Za-z0-9_-]{10,}/exec")
# O que identifica a linha: o script confere que continua igual antes de gravar qualquer coisa nela.
_ROW_KEYS = ("teamname", "roundnumber", "map", "date")
_HOME_KEYS = ("day", "team", "map")                    # na tabela da Homepage
_KILL_KEYS = tuple(f"{who.lower()}kills" for who in PLAYERS)
_PEOPLE_KEYS = _KILL_KEYS + tuple(f"{who.lower()}{word}" for who in PLAYERS
                                 for word in ("died", "objetivo", "objetive", "objective"))
_OLD_SCRIPT = "este script é de uma versão antiga"     # como a resposta do script começa quando ele não conhece o pedido
CLOCK_VALUES = 14                                       # uma linha da aba dos horários: o número dela e os 13 valores
UPDATE_STEPS = ("clique em Copiar o código e em Abrir o Google Apps Script; abra o projeto que você já criou (e não um "
                "novo), apague tudo, cole e salve; depois, em Implantar > Gerenciar implantações, clique no lápis, escolha "
                "\"Nova versão\" e Implantar. O endereço continua o mesmo")
UPDATE_SCRIPT = ("o código que está no Google é de uma versão antiga, que não conhece a Homepage. Em \"Ligação com a "
                 f"planilha...\", {UPDATE_STEPS}")
# (o código da 0.17.51 e da 0.17.52 não grava nas colunas dos personagens, e recusaria o envio inteiro. O aviso é curto, para
# não tomar o lugar das perguntas numa tela baixa: os passos estão na janela que ele manda abrir)
UPDATE_PICKS = ("os personagens (Atom OP a Kas OP) não foram: o código que está no Google é de antes deles. Troque o código "
                "em \"Ligação com a planilha...\" (os passos estão lá) e envie de novo")
# (o mesmo para a aba dos horários, que o código antigo não conhece; e um aviso só quando faltam os dois)
UPDATE_CLOCK = ("os horários das kills não foram: o código que está no Google é antigo, de antes deles ou da coluna "
                "\"Opponent\". Troque o código em \"Ligação com a planilha...\" (os passos estão lá) e envie de novo")
UPDATE_PICKS_AND_CLOCK = ("os personagens (Atom OP a Kas OP) e os horários das kills não foram: o código que está no Google é "
                          "antigo. Troque o código em \"Ligação com a planilha...\" (os passos estão lá) e envie de novo")
# (com o código de antes, os horários vão inteiros: só a Bomb com "?" é que não acompanha a outra aba)
UPDATE_LINK = ("a Bomb com \"?\" da aba \"Kill Timings\" ainda não acompanha a da \"Dados das Taticas\": o código que está no Google é "
               "de antes disso. Troque o código em \"Ligação com a planilha...\" (os passos estão lá) e envie de novo")
# (o código de antes não grava nas colunas que mudaram de nome quando a aba foi traduzida, em 23/12)
UPDATE_TITLES = ("o código que está no Google é de antes dos títulos em inglês (Player, Objective). Troque o código em \"Ligação com "
                 "a planilha...\" (os passos estão lá) e envie de novo")

_WHO = ("no Apps Script, em Implantar > Gerenciar implantações, \"Quem pode acessar\" tem que estar como "
        "\"Qualquer pessoa\" (e não \"Qualquer pessoa com Conta do Google\") e \"Executar como\" como \"Eu\"")


class OficialError(RuntimeError):
    """O que deu errado, com a mensagem pronta para mostrar (sem a chave e sem o endereço).

    ``code``: os do script ("chave", "aba", "cabecalho", "coluna", "linha", "formula", "valor", "mudou", "ocupado", "interno", e
    "mexeram": alguém trocou as linhas da aba dos horários de lugar no meio da gravação) e os daqui: "versao" (o script colado é
    de antes da Homepage, ou da aba dos horários), "login" (o script não está aberto para o programa), "endereco" (não há script
    nele), "rede", "tempo", "resposta" (não veio a resposta do script).
    ``changed``: as células citadas pelo script, com o valor de agora.
    ``unsure``: era uma gravação e não dá para saber se foi feita: leia a planilha de novo.
    ``undone``: a planilha recusou alguma célula no meio da gravação, e tudo voltou como estava."""

    def __init__(self, code: str, message: str, *, changed: list[tuple[int, int, object]] | None = None,
                 unsure: bool = False, undone: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.changed = changed or []
        self.unsure = unsure
        self.undone = undone


class _ReplyLost(Exception):
    """O pedido foi entregue ao Google, mas a resposta não chegou (não leva o erro original junto)."""


class _LoginPage(Exception):
    """O Google mandou para a página de entrar na conta em vez da resposta do script."""


# ------------------------------------------------------------------ rede

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _post(url: str, body: bytes, timeout: float) -> bytes:
    """Manda o pedido e busca a resposta. O Google responde ao POST com um redirecionamento (302) para um
    endereço de uso único, onde a resposta do script é lida com GET. A chave vai só no primeiro pedido."""
    opener = urllib.request.build_opener(_NoRedirect)
    request = urllib.request.Request(url, data=body, method="POST", headers={
        "Content-Type": "application/json; charset=utf-8", "User-Agent": "R6Rounds"})
    target = url
    for hop in range(6):
        location = None
        lost = False
        try:
            with opener.open(request, timeout=timeout) as response:
                return response.read()
        except urllib.error.HTTPError as exc:
            if exc.code in (301, 302, 303) and exc.headers.get("Location"):
                location = exc.headers["Location"]
                exc.close()
            elif not hop:
                raise
            else:
                lost = True
        except Exception:  # noqa: BLE001 - sem rede, tempo esgotado, conexão cortada...
            if not hop:
                raise
            lost = True
        if lost:
            raise _ReplyLost
        target = urllib.parse.urljoin(target, location)
        parts = urllib.parse.urlsplit(target)
        if parts.hostname == "accounts.google.com" or "servicelogin" in parts.path.lower():
            raise _LoginPage
        if parts.scheme != urllib.parse.urlsplit(url).scheme:
            raise _ReplyLost
        request = urllib.request.Request(target, headers={"User-Agent": "R6Rounds"})
    raise _ReplyLost


def _not_sent(exc: Exception) -> bool:
    """O pedido com certeza não saiu daqui (sem internet, nome não achado, conexão recusada)?"""
    reason = getattr(exc, "reason", exc)
    if isinstance(reason, (socket.gaierror, ConnectionRefusedError, ssl.SSLCertVerificationError)):
        return True
    return isinstance(reason, OSError) and reason.errno in (errno.ENETUNREACH, errno.EHOSTUNREACH, errno.ENETDOWN)


def _problem(exc: Exception, writing: bool) -> OficialError:
    """O erro da rede em uma frase, sem levar junto o original (ele traz o endereço).

    Na leitura, o 404 e a página de entrar na conta são da ligação (endereço errado, script fechado). Na
    gravação, não: a leitura acabou de funcionar no mesmo endereço, foi o Google que falhou agora, e o script
    pode ter rodado."""
    maybe = ": não sei se a gravação foi feita, leia a planilha de novo" if writing else ""
    if isinstance(exc, _LoginPage):
        if writing:
            return OficialError("resposta", f"o Google falhou agora e mandou uma página de entrar na conta{maybe}",
                                unsure=True)
        return OficialError("login", f"o Google pediu para entrar na conta em vez de rodar o script: {_WHO}")
    if isinstance(exc, _ReplyLost):
        return OficialError("resposta", f"a resposta do script do Google não chegou{maybe}", unsure=writing)
    if isinstance(exc, urllib.error.HTTPError):
        if exc.code in (401, 403) and not writing:
            return OficialError("login", f"o Google não deixou o programa usar o script: {_WHO}")
        if exc.code == 404 and not writing:
            return OficialError("endereco", "não há script no endereço salvo: copie de novo a URL do app da Web "
                                            "(termina em /exec) em Implantar > Gerenciar implantações")
        return OficialError("resposta", f"o Google respondeu com o erro {exc.code}{maybe or ': tente de novo daqui a pouco'}",
                            unsure=writing)
    if _not_sent(exc):
        return OficialError("rede", "não consegui falar com o Google: confira a internet")
    if isinstance(exc, TimeoutError) or isinstance(getattr(exc, "reason", None), TimeoutError):
        return OficialError("tempo", f"o Google demorou demais para responder{maybe or ': tente de novo daqui a pouco'}",
                            unsure=writing)
    if isinstance(exc, (OSError, http.client.HTTPException)):
        return OficialError("rede", f"a conexão com o Google caiu{maybe or ': tente de novo'}", unsure=writing)
    return OficialError("rede", f"a conversa com o Google falhou ({type(exc).__name__}){maybe}", unsure=writing)


def _page_problem(raw: bytes, writing: bool) -> OficialError:
    """Veio outra coisa (quase sempre uma página) em vez da resposta do script."""
    text = raw[:200_000].decode("utf-8", errors="replace").lower()
    if "accounts.google.com" in text or "servicelogin" in text:
        return _problem(_LoginPage(), writing)
    if "dopost" in text:
        return OficialError("resposta", "o app da Web está sem o código do programa: cole o código no projeto, salve "
                                        "e, em Implantar > Gerenciar implantações, edite e escolha \"Nova versão\"")
    if writing:
        return OficialError("resposta", "o Google falhou agora e mandou uma página em vez da resposta do script: não "
                                        "sei se a gravação foi feita, leia a planilha de novo", unsure=True)
    return OficialError("resposta", f"o Google mandou uma página em vez da resposta do script: {_WHO}")


# ------------------------------------------------------------------ cliente

class Oficial:
    """Conversa com o script. Use o mesmo objeto para ler e gravar: ele lembra o time, o dia, o mapa e o
    número do round de cada linha lida, e o script só grava se a linha continuar sendo a mesma. Onde grava uma kill, as
    outras do round também têm que ser as lidas, e o time nunca passa de 5 no round.

    ``homepage``: a conversa é sobre a tabela da Homepage, e não sobre a "Dados das Taticas". São pedidos próprios: o
    script antigo os recusa, em vez de escrever na aba errada. ``unverified``: as células da última gravação que o
    script leu de volta com outro valor. ``notice``: o que o script avisou sobre ela ("" se nada)."""

    def __init__(self, url: str, key: str, *, homepage: bool = False, post=None) -> None:
        self._url, self._key = clean_script_url(url), (key or "").strip()
        self._homepage = homepage
        self._post = post or _post
        self._titles: dict[int, str] = {}
        # as colunas das kills e as de kills, mortes e Objetivo ({coluna: título}): quem grava uma num round confere as outras
        self._kills: dict[int, str] = {}
        self._people: dict[int, str] = {}
        self._seen: dict[tuple[int, int], object] = {}
        self._script = 0                     # a versão do código colado no Google
        self._last = 0                       # a última linha da tabela da Homepage: as de baixo são novas
        self._clock_free = 0                 # a primeira linha livre da aba dos horários, na última leitura dela
        self._clock_rows: dict[int, list] = {}          # e as linhas dela: {número: os 13 valores}
        self._clock_old = False                         # ela ainda não tem a coluna "Opponent"
        self.clock_first: list[int] = []     # onde começou cada bloco de linhas novas da última gravação dela
        self.unverified: list[tuple[int, int, object]] = []
        self.notice = ""

    def __repr__(self) -> str:
        return "Oficial(endereço e chave escondidos)"

    def read(self) -> dict:
        """A resposta de "ler": cabeçalho, linhas (da 2 em diante), "maximo" e "formulas"."""
        reply = self._call({"acao": "ler_homepage" if self._homepage else "ler"}, writing=False)
        if not isinstance(reply.get("cabecalho"), list) or not isinstance(reply.get("linhas"), list):
            raise OficialError("resposta", "o script do Google respondeu sem as linhas da planilha")
        self._titles = {i: str(t) for i, t in enumerate(reply["cabecalho"], 1) if _norm(t) in (_HOME_KEYS if self._homepage else _ROW_KEYS)}
        self._kills, self._people = ({} if self._homepage else {i: str(t) for i, t in enumerate(reply["cabecalho"], 1)
                                                                if _norm(t) in keys} for keys in (_KILL_KEYS, _PEOPLE_KEYS))
        self._script = int(reply.get("versao") or 0)
        first = int(reply.get("primeira") or 2)
        self._last = first + len(reply["linhas"]) - 1
        self._seen = {(first + r, col): row[col - 1] for r, row in enumerate(reply["linhas"])
                      for col in (*self._titles, *self._people) if col <= len(row)}
        return reply

    def write(self, titles: dict[int, str], cells: list[tuple[int, int, object, object]], same=()) -> int:
        """Grava as células (linha, coluna, antes, depois) e devolve quantas. É tudo ou nada: se alguma não
        está como o programa viu (``code`` "mudou"), nada é gravado. ``same``: células (linha, coluna, valor) em que não
        se escreve e que também têm que estar assim. O round em que se grava uma kill, uma morte ou um Objetivo tem que
        estar inteiro como na última leitura: o que alguém digitou nele no meio do caminho muda a conta do round."""
        self.unverified, self.notice = [], ""
        if not cells:
            return 0
        sent = [[int(row), int(col), _plain(before), _plain(after)] for row, col, before, after in cells]
        written = {(row, col) for row, col, _, _ in sent}
        columns = {**self._titles, **self._people}
        rounds = {row for row, col in written if col in self._people}
        expected = {(row, col): _plain(self._seen[row, col]) for row in sorted({c[0] for c in sent}) for col in columns
                    if (col in self._titles or row in rounds) and (row, col) in self._seen}
        expected.update({(int(row), int(col)): _plain(value) for row, col, value in same})
        guard = [[row, col, value] for (row, col), value in expected.items() if (row, col) not in written]
        if any(at in self._seen and _plain(self._seen[at]) != value for at, value in (
                *(((row, col), before) for row, col, before, _ in sent), *expected.items())):
            raise OficialError("mudou", "a planilha mudou depois que o programa mostrou o que ia trocar")
        self._check_kills(sent, rounds)
        if 0 < self._script < 3 and any(re.search("^player$|objective$", _norm(titles.get(col, ""))) for _, col in written):
            raise OficialError("versao", UPDATE_TITLES)
        names = {**{col: columns[col] for _, col, _ in guard if col in columns}, **titles}
        used = written | {(row, col) for row, col, _ in guard}
        request = {"acao": "gravar", "titulos": {str(col): str(names.get(col, "")) for col in
                                                 sorted({col for _, col in used})},
                   "celulas": sent, "conferir": guard}
        if self._homepage:
            request.update(acao="gravar_homepage", novas=sorted({row for row, _ in written if row > self._last}))
        reply = self._call(request, writing=True)
        self._last = max(self._last, *(row for row, _ in written))
        self.notice = str(reply.get("aviso") or "")
        self.unverified = _cells(reply.get("nao_conferidas"))
        now = {(row, col): after for row, col, _, after in sent} | {(row, col): v for row, col, v in self.unverified}
        self._seen.update({cell: value for cell, value in now.items() if cell[1] in columns})
        done = reply.get("gravadas")
        return done if isinstance(done, int) else len(sent)

    def read_clock(self) -> dict:
        """A aba "Kill Timings": {"existe": False}, ou "existe", "cabecalho", "linhas" ([o número da linha, os 13
        valores]), "livre" (a primeira linha embaixo delas), "sem_coluna" (a aba ainda não tem a coluna "Opponent": as
        linhas já vêm com ela, vazia) e "sem_formula" (as linhas em que a Bomb é um "?" de texto e pode ser a fórmula).
        ``code`` "versao": o script colado é de antes dela."""
        reply = self._call({"acao": "ler_relogio"}, writing=False, old=UPDATE_CLOCK)
        rows, free = reply.get("linhas"), reply.get("livre")
        if reply.get("existe") is False:
            self._clock_free, self._clock_rows, self._clock_old = 2, {}, False
            return reply
        if not (isinstance(reply.get("cabecalho"), list) and isinstance(rows, list) and isinstance(free, int)
                and all(isinstance(row, list) and len(row) == CLOCK_VALUES for row in rows) and None not in sum(rows[:1], [])):
            raise OficialError("resposta", "o script do Google respondeu sem as linhas da aba dos horários")
        above: list = []
        for i, row in enumerate(rows):       # (são milhares: o valor igual ao da linha de cima vem como null)
            above = rows[i] = [above[j] if value is None else value for j, value in enumerate(row)]
        self._clock_free, self._clock_rows = free, {row[0]: row[1:] for row in rows}
        self._clock_old = bool(reply.get("sem_coluna"))
        return reply

    def write_clock(self, new_rows, swaps=(), create: bool = False) -> int:
        """Grava na aba "Kill Timings" e devolve quantas linhas. ``new_rows``: pares (linha, as que entram embaixo dela,
        cada uma com os 13 valores), com os números da última leitura (1: logo embaixo do título). ``swaps``: um par (antes,
        depois) por round, com as linhas dele como vieram em ``read_clock`` e as que ficam no lugar delas. ``create``: a aba
        ainda não existe. É tudo ou nada, e só vale para a última leitura: se a aba mudou depois dela (até por este mesmo
        pedido, mandado duas vezes), ``code`` "mudou" e nada é gravado."""
        self.unverified, self.notice, self.clock_first = [], "", []
        blocks = [(int(after), [[_plain(value) for value in row] for row in rows]) for after, rows in new_rows]
        pairs = [{"antes": [[_plain(value) for value in row] for row in before],
                  "depois": [[_plain(value) for value in row] for row in after]} for before, after in swaps]
        if not pairs and not any(rows for _, rows in blocks):
            return 0
        if not self._clock_free:
            raise OficialError("mudou", "a aba dos horários ainda não foi lida")
        near = [[self._clock_rows.get(row, [""] * (CLOCK_VALUES - 1)) for row in (after, after + 1)] for after, _ in blocks]
        tab = "nova" if create else "sem_coluna" if self._clock_old else "existe"
        reply = self._call({"acao": "gravar_relogio", "versao_da_aba": tab,
                            "livre": self._clock_free, "trocas": pairs, "novas": [
                                {"depois_de": after, "acima": above, "abaixo": below, "linhas": rows}
                                for (after, rows), (above, below) in zip(blocks, near, strict=True) if rows]},
                           writing=True, old=UPDATE_CLOCK)
        self.notice = str(reply.get("aviso") or "")
        first = iter(reply.get("primeiras") or ())
        self.clock_first = [next(first, 0) if rows else 0 for _, rows in blocks]
        done = reply.get("gravadas")
        return done if isinstance(done, int) else sum(len(rows) for _, rows in blocks) + sum(len(p["depois"]) for p in pairs)

    def _check_kills(self, sent: list, rows: set[int]) -> None:
        """A última trava (regra do analista, 22/12): nenhuma gravação deixa um round com mais de 5 kills do time."""
        new = {(row, col): after for row, col, _, after in sent}
        for row in sorted(rows):
            now = [_number(self._seen.get((row, col))) for col in self._kills]
            then = [_number(new.get((row, col), self._seen.get((row, col)))) for col in self._kills]
            if sum(then) > TEAM_KILLS and sum(then) > sum(now):
                raise OficialError("valor", f"o time ficaria com {sum(then):g} kills no round da linha {row}, e o máximo é "
                                            f"{TEAM_KILLS}: nada deste vídeo foi gravado")

    def _call(self, payload: dict, *, writing: bool, old: str = UPDATE_SCRIPT) -> dict:
        """``old``: o que dizer se o script colado no Google é de antes deste pedido."""
        body = json.dumps({"chave": self._key, **payload}, separators=(",", ":")).encode("ascii")   # (acento vai como \u00e3)
        raw, problem = b"", None
        try:
            raw = self._post(self._url, body, TIMEOUT_S)
        except Exception as exc:  # noqa: BLE001 - qualquer erro da rede vira uma frase
            problem = _problem(exc, writing)
        if problem is not None:
            raise problem                       # fora do except: o erro original (com o endereço) não vai junto
        try:
            reply = json.loads(raw.decode("utf-8"))
        except ValueError:
            reply = None
        if not isinstance(reply, dict):
            raise _page_problem(raw, writing)
        if reply.get("ok") is not True:
            raise self._refusal(reply, old)
        return reply

    def _refusal(self, reply: dict, old: str = UPDATE_SCRIPT) -> OficialError:
        code = str(reply.get("erro") or "interno")
        if code == "chave":
            return OficialError("chave", "a chave do programa não é a do script do Google: copie o código de novo na "
                                         "janela, cole no projeto do Apps Script, salve e, em Implantar > Gerenciar "
                                         "implantações, edite e escolha \"Nova versão\"")
        if code == "interno" and str(reply.get("mensagem") or "").startswith(_OLD_SCRIPT):
            return OficialError("versao", old)
        message = str(reply.get("mensagem") or f"o script do Google recusou o pedido ({code})")
        for secret in (self._key, self._url):
            message = message.replace(secret, "...") if secret else message
        message = re.sub(r"https?://\S+", "...", message)
        return OficialError(code, message, changed=_cells(reply.get("diferentes")),
                            unsure=reply.get("desfeito") is False, undone=reply.get("desfeito") is True)


def _norm(title: object) -> str:
    text = unicodedata.normalize("NFKD", str(title))
    return re.sub(r"[^a-z0-9]", "", "".join(c for c in text if not unicodedata.combining(c)).lower())


def _plain(value: object) -> object:
    """O valor como vai no pedido: None vira "", data vira "AAAA-MM-DD"."""
    if value is None:
        return ""
    if isinstance(value, dt.datetime):
        return value.date().isoformat()
    return value.isoformat() if isinstance(value, dt.date) else value


def _number(value: object) -> float:
    try:
        return 0 if isinstance(value, bool) else float(value or 0)
    except (TypeError, ValueError):
        return 0


def _cells(value: object) -> list[tuple[int, int, object]]:
    return [(c[0], c[1], c[2]) for c in value if isinstance(c, list) and len(c) == 3] if isinstance(value, list) else []


# ------------------------------------------------------------------ o código do script e a chave

def new_key() -> str:
    """Chave sorteada (43 letras e números, com - e _)."""
    return secrets.token_urlsafe(32)


def sheet_id(sheet_link: str) -> str | None:
    """O código da planilha no link (o de abrir a planilha; o de "publicar na Web" não serve)."""
    m = _SHEET_RE.search(sheet_link or "")
    return m.group(1) if m else None


def script_text(sheet_link: str, key: str) -> str:
    """O código do script pronto para colar no Apps Script, com a planilha do link e a chave."""
    ident = sheet_id(sheet_link)
    if not ident:
        raise ValueError("esse não é o link de uma planilha do Google: abra a planilha no navegador e copie o "
                         "endereço da barra (https://docs.google.com/spreadsheets/d/...)")
    if not _KEY_RE.fullmatch(key or ""):
        raise ValueError("a chave do script tem que ter 32 ou mais letras e números")
    text = SCRIPT_FILE.read_text(encoding="utf-8")
    for mark, value in (("'__PLANILHA__'", f"'{ident}'"), ("'__CHAVE__'", f"'{key}'")):
        if text.count(mark) != 1:
            raise RuntimeError("o arquivo do script do Google veio errado no programa: instale de novo")
        text = text.replace(mark, value)
    return text


def clean_script_url(text: str) -> str:
    """O endereço do app da Web sem espaços e sem o "/u/1" que o navegador põe com duas contas abertas
    (com ele o Google pede para entrar na conta)."""
    return re.sub(r"/macros/u/\d+/", "/macros/", (text or "").strip())


def script_url_ok(text: str) -> bool:
    """É o endereço de um app da Web do Apps Script (o que termina em /exec)?"""
    return _SCRIPT_RE.fullmatch(clean_script_url(text)) is not None


# ------------------------------------------------------------------ o que fica guardado

@dataclass(frozen=True)
class Settings:
    """A ligação salva no ``config.json`` do programa (só neste computador)."""

    url: str = field(default="", repr=False)
    key: str = field(default="", repr=False)
    link: str = field(default="", repr=False)      # o link da planilha, para copiar o código de novo

    @property
    def ready(self) -> bool:
        return script_url_ok(self.url) and _KEY_RE.fullmatch(self.key) is not None


def load_settings() -> Settings:
    from . import gui           # o mesmo config.json (e a mesma pasta) do resto do programa

    saved = gui._load_config().get(CONFIG_KEY)
    saved = saved if isinstance(saved, dict) else {}
    return Settings(*(str(saved.get(name) or "") for name in ("url", "chave", "link")))


def save_settings(url: str, key: str, link: str) -> None:
    """Guarda a ligação (as partes ainda não prontas podem ir vazias). ``OSError`` se não deu para gravar."""
    from . import gui

    new = Settings(clean_script_url(url), (key or "").strip(), (link or "").strip())
    gui._save_config({CONFIG_KEY: {"url": new.url, "chave": new.key, "link": new.link}})
    if load_settings() != new:
        raise OSError("não consegui guardar a ligação com a planilha nas configurações do programa")


def configured() -> bool:
    return load_settings().ready
