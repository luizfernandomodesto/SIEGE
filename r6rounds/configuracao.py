"""O ``config.json`` do programa: as escolhas dele, os gabaritos e a ligação com a planilha oficial (0.17.67).

Até a 0.17.66 uma leitura que falhasse (o antivírus segurando o arquivo, por exemplo) virava "não há nada guardado", e a
gravação seguinte apagava a ligação com a planilha, os gabaritos e o resto. Aqui:

- grava num arquivo à parte e só troca no fim: o arquivo nunca fica pela metade;
- depois de cada gravação, põe uma cópia igual em ``config.json.bak``; a leitura que falha usa a cópia;
- o arquivo que existe e não abre agora nunca é regravado: ``guardar`` devolve False e nada muda;
- o arquivo estragado fica guardado como ``config_estragado.json`` antes de ser trocado;
- uma leitura-e-gravação de cada vez, entre as threads do programa.

O arquivo tem a chave da planilha: nenhum erro ou aviso daqui mostra o que há dentro dele.
"""

from __future__ import annotations

import io
import json
import os
import threading
import time
from pathlib import Path

ARQUIVO = "config.json"
COPIA = "config.json.bak"
ESTRAGADO = "config_estragado.json"
TENTATIVAS, ESPERA_S = 5, 0.05          # quem segura o arquivo (antivírus, cópia de segurança) costuma soltar logo

CERTO, DA_COPIA, PRESO, PERDIDO = "certo", "da cópia", "preso", "perdido"

_TRAVA = threading.RLock()
_copia_vista: dict[str, int] = {}       # {caminho: a hora da cópia quando ``_ultima`` foi lido ou gravado}
_ultima: dict[str, str] = {}            # {caminho: o último texto certo, lido ou gravado por este programa}


class _Estragado(ValueError):
    """O arquivo abriu, mas o que há nele não é uma configuração."""


def caminho() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home() / ".config")
    return Path(base) / "R6 Rounds" / ARQUIVO


def insistir(fazer):
    """Faz de novo, por um instante, o que outro programa não deixou fazer. O arquivo que não existe não espera."""
    for vez in range(TENTATIVAS):
        try:
            return fazer()
        except FileNotFoundError:
            raise
        except OSError:
            if vez == TENTATIVAS - 1:
                raise
            time.sleep(ESPERA_S)


def _hora_da_copia(arquivo: Path) -> int:
    try:
        return arquivo.with_name(COPIA).stat().st_mtime_ns
    except OSError:
        return 0


def _bytes(arquivo: Path) -> bytes:
    with io.open(arquivo, "rb") as aberto:
        return aberto.read()


def _abrir(arquivo: Path) -> dict:
    """``OSError`` se não existe ou não abriu; ``_Estragado`` se abriu e não presta."""
    dados = insistir(lambda: _bytes(arquivo))
    try:
        lido = json.loads(dados.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        lido = None                     # (fora do except: o texto do arquivo não vai junto no erro)
    if not isinstance(lido, dict):
        raise _Estragado
    return lido


def _da_copia(arquivo: Path) -> dict | None:
    """A cópia, ou None sem ela (ou com ela estragada). ``OSError`` se ela existe e não abriu."""
    try:
        return _abrir(arquivo.with_name(COPIA))
    except (FileNotFoundError, _Estragado):
        return None


def abrir() -> tuple[dict, str]:
    """O que está guardado e como foi achado: ``CERTO`` (também quando ainda não há nada), ``DA_COPIA`` (o arquivo sumiu ou
    estragou), ``PRESO`` (não abriu agora: pode estar velho ou faltando, e nada é gravado por cima) ou ``PERDIDO`` (estragou
    e não há cópia)."""
    with _TRAVA:
        arquivo = caminho()
        try:
            dados = _abrir(arquivo)
            _ultima[str(arquivo)], _copia_vista[str(arquivo)] = json.dumps(dados), _hora_da_copia(arquivo)
            return dados, CERTO
        except FileNotFoundError:
            sem_copia = CERTO
        except _Estragado:
            sem_copia = PERDIDO
        except OSError:
            sem_copia = PRESO
        if sem_copia == PRESO and str(arquivo) in _ultima and _hora_da_copia(arquivo) <= _copia_vista.get(str(arquivo), 0):
            # (o último lido por este programa vale mais que a cópia, que pode não ter sido trocada: a ligação seria a de antes)
            return json.loads(_ultima[str(arquivo)]), PRESO
        try:
            dados = _da_copia(arquivo)
        except OSError:
            dados, sem_copia = None, PRESO
        if dados is not None:
            return dados, PRESO if sem_copia == PRESO else DA_COPIA
        return {}, sem_copia


def ler() -> dict:
    return abrir()[0]


def _trocar(arquivo: Path, dados: bytes) -> None:
    """Escreve à parte e troca no fim."""
    parte = arquivo.with_name(f"{arquivo.name}.{os.getpid()}.tmp")
    try:
        with os.fdopen(os.open(parte, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_BINARY", 0), 0o600), "wb") as aberto:
            aberto.write(dados)
            aberto.flush()
            os.fsync(aberto.fileno())       # (sem isto, uma queda de luz pode deixar o arquivo novo vazio)
        insistir(lambda: os.replace(parte, arquivo))
    finally:
        parte.unlink(missing_ok=True)


def _gravar(arquivo: Path, dados: dict) -> None:
    texto = json.dumps(dados, ensure_ascii=False, indent=2)
    _trocar(arquivo, texto.encode("utf-8"))
    _ultima[str(arquivo)] = texto
    try:
        _trocar(arquivo.with_name(COPIA), texto.encode("utf-8"))
    except OSError:                         # (o arquivo já está certo; a cópia velha, com a ligação de antes, não pode ficar)
        try:
            insistir(lambda: arquivo.with_name(COPIA).unlink(missing_ok=True))
        except OSError:
            pass
    _copia_vista[str(arquivo)] = _hora_da_copia(arquivo)


def guardar(novo: dict) -> bool:
    """Atualiza as chaves de ``novo`` e deixa as outras. False: não deu, e o que estava guardado continua lá."""
    with _TRAVA:
        try:
            dados, como = abrir()
            if como == PRESO:
                return False
            arquivo = caminho()
            arquivo.parent.mkdir(parents=True, exist_ok=True)
            _guardar_estragado(arquivo)
            _gravar(arquivo, dados | novo)
            return True
        except (OSError, TypeError, ValueError):
            return False


def _guardar_estragado(arquivo: Path) -> None:
    """O arquivo que não presta sai de lado inteiro, para dar para olhar depois. ``OSError`` se não deu: aí nada é gravado."""
    try:
        _abrir(arquivo)
    except FileNotFoundError:
        return
    except _Estragado:
        _trocar(arquivo.with_name(ESTRAGADO), insistir(lambda: _bytes(arquivo)))


def preparar() -> tuple[dict, str]:
    """Na abertura do programa: lê e, se ainda não há cópia (até a 0.17.66 não havia) ou se foi ela que valeu, deixa o arquivo
    e a cópia certos."""
    with _TRAVA:
        dados, como = abrir()
        falta = como == CERTO and dados and not caminho().with_name(COPIA).exists()
        if falta or como == DA_COPIA:
            guardar({})
        return dados, como
