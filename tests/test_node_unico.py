"""O Node que fica aberto entre os pedidos (``node_unico.py``): nada passa de um pedido para outro, e ele nunca trava os testes."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

import node_unico
from test_oficial_rede import KEY, NODE, Google, needs_node, sheet

pytestmark = needs_node
HERE = Path(__file__).resolve().parent


@pytest.fixture
def server():
    one = node_unico.NodeServer(NODE, "Asia/Tokyo")
    yield one
    one.close()


def asks(code: str, requests=("GET",), faults=None) -> dict:
    return {"codigo": code, "planilha": sheet(), "pedidos": list(requests), "falhas": faults or {}}


def says(body: str) -> str:
    return "function doGet() { return ContentService.createTextOutput(String((() => {" + body + "})())); }"


def text(reply: dict) -> str:
    return reply["respostas"][0]["texto"]


def alive(pid: int) -> bool:
    """O processo ainda existe? (no Linux, o que acabou e ninguém recolheu não conta)"""
    if os.name == "nt":
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True, errors="replace")
        return str(pid) in out.stdout
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        return False


def gone(pid: int) -> bool:
    end = time.monotonic() + 10
    while alive(pid) and time.monotonic() < end:
        time.sleep(0.05)
    return not alive(pid)


def test_the_same_node_answers_and_nothing_is_left_from_one_request_to_the_next(server):
    dirty = ("sujeira = 1; globalThis.outra = 2; Array.prototype.map = () => ['estragado']; JSON.stringify = () => '{}';"
             "Date.now = () => 0; Object.prototype.vazou = 3; SpreadsheetApp.flush = null; return 'sujou';")
    # (sobe do que o script recebe até as classes do Google de mentira e aos nativos com que ele foi feito)
    deeper = ("const F = SpreadsheetApp.openById.constructor; const g = F('return globalThis')(); g.vazou = 4;"
              "g.Array.prototype.push = () => 0; g.Object.prototype.vazou = 5; return 'sujou';")
    top = ("const g = SpreadsheetApp.openById.constructor('return globalThis')(); g.constructor.prototype.vazou = 6; return 'sujou';")
    look = ("return [typeof sujeira, typeof outra, [1, 2].map((x) => x * 2), JSON.stringify([1]), Date.now() > 0, ({}).vazou,"
            "typeof SpreadsheetApp.flush, SpreadsheetApp.openById.constructor('return typeof globalThis.vazou')()].join('|');")
    clean = text(server.ask(asks(says(look))))
    pid = server.proc.pid
    assert clean == "undefined|undefined|2,4|[1]|true||function|undefined"
    for mess in (dirty, deeper, top):
        try:
            server.ask(asks(says(mess)))
        except node_unico.NodeStopped:                      # (estragou o próprio pedido: problema só dele)
            pass
        assert text(server.ask(asks(says(look)))) == clean
    assert server.proc.pid == pid


def test_the_counts_and_the_faults_belong_to_one_request(server):
    read = json.dumps({"chave": KEY, "acao": "ler"})
    code = Google(sheet()).code
    first = server.ask(asks(code, [read]))
    assert server.ask(asks(code, [read], {"abrir": "fora do ar {id}"})) != first
    cut = server.ask(asks(code, [read], {"morre": 3}))      # (o Google corta o script: fica o que já foi, sem resposta)
    assert cut["respostas"] == [] and len(cut["ordem"]) == 3
    assert server.ask(asks(code, [read])) == first


def test_the_answer_is_the_same_as_of_a_node_opened_just_for_it(server):
    code, read = Google(sheet()).code, json.dumps({"chave": KEY, "acao": "ler"})
    for data in (asks(code, [read, "GET", None]), asks(code, [read], {"morre": 4})):
        out = subprocess.run([NODE, str(HERE / "oficial_falso.js")], input=json.dumps(data).encode(), capture_output=True,
                             timeout=60, env={**os.environ, "TZ": "Asia/Tokyo"})
        assert server.ask(data) == json.loads(out.stdout)


def test_each_time_zone_has_its_own_node():
    hour = says("return new Date(0).getHours();")
    seen = [text(node_unico.server(NODE, zone).ask(asks(hour))) for zone in ("Asia/Tokyo", "Etc/GMT", "Asia/Tokyo")]
    assert seen == ["9", "0", "9"]


def test_an_error_says_what_it_was_and_the_node_goes_on(server):
    with pytest.raises(node_unico.NodeStopped, match="deu ruim"):
        server.ask(asks("function doGet() { throw new Error('deu ruim'); }"))
    pid = server.proc.pid
    assert text(server.ask(asks(says("return 'ok';")))) == "ok" and server.proc.pid == pid


def test_a_promise_nobody_handled_is_the_error_of_its_own_request(server):
    with pytest.raises(node_unico.NodeStopped, match="ninguém tratou"):
        server.ask(asks(says("(async () => { throw new Error('ninguém tratou'); })(); return 'a';")))
    assert text(server.ask(asks(says("return 'b';")))) == "b"


def test_a_stuck_request_is_cut_in_time_and_the_next_one_works(server):
    server.ask(asks(says("return 1;")))
    pid, start = server.proc.pid, time.monotonic()
    with pytest.raises(node_unico.NodeStopped, match="não respondeu em 1 s"):
        server.ask(asks(says("for (;;) {}")), timeout=1)
    assert time.monotonic() - start < 10 and gone(pid)
    assert text(server.ask(asks(says("return 'ok';")))) == "ok"


@pytest.mark.parametrize("size", [0, 3_000_000])
def test_a_node_that_dies_is_an_error_and_not_a_wait(tmp_path, size):
    """Morre com o pedido pela metade (maior que o cano) e com o cano dos erros cheio."""
    script = tmp_path / "morre.js"
    script.write_text("process.stdin.once('data', () => { require('fs').writeSync(2, 'x'.repeat(300000) + ' acabou aqui');"
                      " process.exit(7); });", encoding="utf-8")
    one = node_unico.NodeServer(NODE, "Etc/GMT", script)
    with pytest.raises(node_unico.NodeStopped, match=r"código 7\)[\s\S]*acabou aqui"):
        one.ask({"pedido": "y" * size}, timeout=30)
    assert one.proc is None


def test_killed_between_two_requests_it_opens_again(server):
    server.ask(asks(says("return 1;")))
    old = server.proc
    old.kill()
    old.wait()
    assert text(server.ask(asks(says("return 'ok';")))) == "ok" and server.proc.pid != old.pid


def test_requests_at_the_same_time_do_not_mix(server):
    got: dict[int, str] = {}
    def go(n: int) -> None:
        got[n] = text(server.ask(asks(says(f"return '{n}'.repeat({n * 5000});"))))
    threads = [threading.Thread(target=go, args=(n,)) for n in range(1, 9)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    assert got == {n: str(n) * (n * 5000) for n in range(1, 9)}


@pytest.mark.parametrize("ending", ["", "raise SystemExit(3)", "raise RuntimeError('x')", "os._exit(4)"])
def test_no_node_is_left_after_the_tests_end(ending):
    """No fim normal, com erro e quando o Python é cortado sem despedida."""
    code = ("import os, sys; sys.path.insert(0, sys.argv[1]); import node_unico; s = node_unico.server(sys.argv[2], 'Etc/GMT');"
            " s.ask({'codigo': '', 'planilha': {'fuso': 'Etc/GMT', 'abas': []}, 'pedidos': []});"
            f" print(s.proc.pid, flush=True)\n{ending}")
    out = subprocess.run([sys.executable, "-B", "-c", code, str(HERE), NODE], capture_output=True, text=True, timeout=60)
    assert gone(int(out.stdout)), out.stderr
