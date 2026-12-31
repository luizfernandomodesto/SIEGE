"""Um Node aberto para todos os pedidos do Google de mentira, em vez de um por pedido (no Windows, abrir o Node era quase todo o
tempo dos testes de envio). O estado não passa de um pedido para outro: veja ``oficial_servidor.js``.

É um processo por fuso horário, porque o fuso do script vem do ambiente com que o Node abre."""

from __future__ import annotations

import atexit
import json
import os
import subprocess
import tempfile
import threading
from pathlib import Path

SERVER = Path(__file__).resolve().parent / "oficial_servidor.js"
TIMEOUT = 60.0                      # segundos de um pedido (o mesmo de quando o Node abria a cada um)


class NodeStopped(AssertionError):
    """O Node morreu, demorou demais ou deu erro no meio do pedido."""


class NodeServer:
    def __init__(self, node: str, zone: str, script: Path = SERVER) -> None:
        self.command, self.zone = [node, str(script)], zone
        self.lock = threading.Lock()                    # (a janela pede de outra linha de execução: um pedido de cada vez)
        self.proc: subprocess.Popen | None = None
        self.log = None

    def _open(self) -> subprocess.Popen:
        if self.proc is not None and self.proc.poll() is None:
            return self.proc
        self._close()
        self.log = tempfile.TemporaryFile()             # (num arquivo: um cano que ninguém lê encheria e travaria o Node)
        self.proc = subprocess.Popen(self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.log,
                                     env={**os.environ, "TZ": self.zone})
        return self.proc

    def _close(self, wait: float = 0.0) -> str:
        """Fecha o processo, com calma (``wait``) ou não, e devolve o que ele escreveu de erro."""
        proc, log, self.proc, self.log = self.proc, self.log, None, None
        if proc is None:
            return ""
        try:
            proc.stdin.close()
        except OSError:                                 # (já tinha morrido com o pedido pela metade)
            pass
        try:
            proc.wait(wait)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        proc.stdout.close()
        log.seek(0)
        said = log.read().decode("utf-8", "replace")
        log.close()
        return said

    def ask(self, data: dict, timeout: float = TIMEOUT) -> dict:
        line = json.dumps(data).encode() + b"\n"
        with self.lock:
            proc, late = self._open(), threading.Event()

            def give_up() -> None:
                late.set()
                proc.kill()                             # (solta quem estiver parado escrevendo ou lendo)

            alarm = threading.Timer(timeout, give_up)
            alarm.daemon = True
            alarm.start()
            answer = b""
            try:
                proc.stdin.write(line)
                proc.stdin.flush()
                answer = proc.stdout.readline()
            except OSError:
                pass
            finally:
                alarm.cancel()
                alarm.join()                            # (ou ele ainda podia matar o Node já no pedido seguinte)
                if late.is_set() or not answer.endswith(b"\n"):     # (o próximo pedido abre outro, também depois de um Ctrl+C)
                    said = self._close(wait=1.0)
        if late.is_set() and not answer.endswith(b"\n"):
            raise NodeStopped(f"o Node não respondeu em {timeout:g} s\n{said}")
        if not answer.endswith(b"\n"):
            raise NodeStopped(f"o Node parou no meio do pedido (código {proc.returncode})\n{said}")
        reply = json.loads(answer[1:])
        if answer[:1] != b"=":
            raise NodeStopped(reply)
        return reply

    def close(self) -> None:
        with self.lock:
            self._close(wait=5.0)


_servers: dict[tuple[str, str], NodeServer] = {}
_guard = threading.Lock()


def server(node: str, zone: str) -> NodeServer:
    with _guard:
        if (node, zone) not in _servers:
            _servers[node, zone] = NodeServer(node, zone)
        return _servers[node, zone]


@atexit.register
def close_all() -> None:
    with _guard:
        for one in _servers.values():
            one.close()
        _servers.clear()
