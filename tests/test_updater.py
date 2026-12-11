"""Atualização automática, contra um servidor local que imita a API de Releases do GitHub."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from r6rounds import updater

PAYLOAD = b"MZ-instalador-de-mentira" * 1000
TOKEN = "github_pat_teste"


class FakeGitHub(BaseHTTPRequestHandler):
    private = False
    seen_auth_on_signed = []

    def log_message(self, *args):
        pass

    def _send(self, code, body=b"", headers=None):
        self.send_response(code)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        base = f"http://127.0.0.1:{self.server.server_port}"
        authorized = self.headers.get("Authorization") == f"Bearer {TOKEN}"
        if self.headers.get("Authorization") and not authorized and not self.path.startswith("/signed/"):
            # como o GitHub: token vencido/inválido é recusado até no que é público
            return self._send(401, b'{"message": "Bad credentials"}')
        if self.path == "/repos/x/releases/latest":
            if self.private and not authorized:
                return self._send(404, b'{"message": "Not Found"}')
            release = {
                "tag_name": "v9.9.9",
                "body": "## Novidades\n- tudo mais rápido",
                "assets": [
                    {"name": "outra-coisa.zip", "size": 1, "browser_download_url": base + "/nada", "url": base + "/nada"},
                    {"name": "R6Rounds-Setup-9.9.9.exe", "size": len(PAYLOAD),
                     "browser_download_url": base + "/public/R6Rounds-Setup-9.9.9.exe",
                     "url": base + "/api/assets/7"},
                ],
            }
            return self._send(200, json.dumps(release).encode())
        if self.path == "/public/R6Rounds-Setup-9.9.9.exe":
            if self.private:
                return self._send(404)
            return self._send(200, PAYLOAD)
        if self.path == "/api/assets/7":
            if not authorized or self.headers.get("Accept") != "application/octet-stream":
                return self._send(404)
            return self._send(302, headers={"Location": base + "/signed/file?sig=abc"})
        if self.path.startswith("/signed/"):
            # link temporário assinado: não pode receber o token
            FakeGitHub.seen_auth_on_signed.append(self.headers.get("Authorization"))
            if self.headers.get("Authorization"):
                return self._send(400, b"Only one auth mechanism allowed")
            return self._send(200, PAYLOAD)
        return self._send(404)


@pytest.fixture
def server():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeGitHub)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield srv
    srv.shutdown()


def _api(server):
    return f"http://127.0.0.1:{server.server_port}/repos/x/releases/latest"


@pytest.mark.parametrize("remote, local, newer", [
    ("v0.6.0", "0.5.0", True), ("v0.5.0", "0.5.0", False), ("0.10.0", "0.9.3", True),
    ("v1.0", "0.9.9", True), ("v0.4.9", "0.5.0", False),
])
def test_version_compare(remote, local, newer):
    assert updater.is_newer(remote, local) == newer


def test_public_release_check_and_download(server, tmp_path):
    FakeGitHub.private = False
    update = updater.check(current="0.5.0", api_url=_api(server))
    assert update.version == "9.9.9" and update.asset_name == "R6Rounds-Setup-9.9.9.exe"
    assert "mais rápido" in update.notes
    seen = []
    path = updater.download(update, folder=tmp_path, progress=lambda d, t: seen.append((d, t)))
    assert path.read_bytes() == PAYLOAD and seen[-1] == (len(PAYLOAD), len(PAYLOAD))


def test_no_update_when_already_latest(server):
    FakeGitHub.private = False
    assert updater.check(current="9.9.9", api_url=_api(server)) is None


def test_private_repo_needs_token(server):
    FakeGitHub.private = True
    with pytest.raises(updater.NeedsToken):
        updater.check(current="0.5.0", api_url=_api(server))


def test_public_repo_still_updates_with_an_expired_token(server, tmp_path):
    """O token colado quando o repositório era privado vence; com o repositório
    público, a atualização continua (sem o token)."""
    FakeGitHub.private = False
    update = updater.check("github_pat_vencido", current="0.5.0", api_url=_api(server))
    assert update.version == "9.9.9"
    path = updater.download(update, "github_pat_vencido", folder=tmp_path)
    assert path.read_bytes() == PAYLOAD


def test_private_repo_with_an_expired_token_asks_for_a_new_one(server):
    FakeGitHub.private = True
    with pytest.raises(updater.NeedsToken):
        updater.check("github_pat_vencido", current="0.5.0", api_url=_api(server))


def test_private_repo_with_token_does_not_leak_it_on_redirect(server, tmp_path):
    FakeGitHub.private = True
    FakeGitHub.seen_auth_on_signed = []
    update = updater.check(TOKEN, current="0.5.0", api_url=_api(server))
    path = updater.download(update, TOKEN, folder=tmp_path)
    assert path.read_bytes() == PAYLOAD
    assert FakeGitHub.seen_auth_on_signed == [None]


def test_install_runs_installer_silently_and_relaunches(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(updater.subprocess, "Popen", lambda args, **kw: calls.append(args))
    updater.install(tmp_path / "R6Rounds-Setup-9.9.9.exe")
    args = calls[0]
    assert "/SILENT" in args and "/atualizacao=1" in args and "/CLOSEAPPLICATIONS" in args


def test_download_goes_to_one_fixed_folder_and_is_cleaned_next_time(server, tmp_path, monkeypatch):
    FakeGitHub.private = False
    monkeypatch.setattr(updater.tempfile, "gettempdir", lambda: str(tmp_path))
    update = updater.check(current="0.5.0", api_url=_api(server))
    path = updater.download(update)
    assert path.parent == tmp_path / "r6rounds-update"
    # pasta antiga (versões até a 0.7.0 criavam uma por atualização)
    legacy = tmp_path / "r6rounds-update-abc123"
    legacy.mkdir()
    (legacy / "R6Rounds-Setup-0.7.0.exe").write_bytes(b"x" * 1000)
    freed = updater.cleanup_downloads()
    assert freed == len(PAYLOAD) + 1000
    assert not (tmp_path / "r6rounds-update").exists() and not legacy.exists()
