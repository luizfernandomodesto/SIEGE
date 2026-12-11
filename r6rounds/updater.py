"""Atualização automática: confere a página de Releases do GitHub e instala a versão nova.

Fluxo no programa instalado: ao abrir, ``check()`` pergunta ao GitHub qual é a
última versão publicada; se for mais nova que a instalada, a janela pergunta se
pode atualizar, ``download()`` baixa o instalador e ``install()`` o roda em modo
silencioso (ele fecha o programa, troca os arquivos e abre de novo).

Repositório privado: o GitHub só mostra os Releases com um token de leitura
(configurado uma vez na janela). Repositório público não precisa de nada.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from . import __version__
from .tools import hidden

REPO = "luizfernandomodesto/SIEGE"
API_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
ASSET_RE = re.compile(r"^R6Rounds-Setup-.*\.exe$", re.I)
USER_AGENT = f"R6Rounds/{__version__}"


class NeedsToken(Exception):
    """O GitHub não mostrou os Releases: repositório privado e sem token (ou token inválido)."""


@dataclass
class Update:
    version: str
    notes: str
    asset_name: str
    asset_size: int
    download_url: str      # link público do arquivo
    asset_api_url: str     # link da API (usado com token, em repositório privado)


def parse_version(text: str) -> tuple[int, ...]:
    """'v0.5.0' -> (0, 5, 0). Partes não numéricas são ignoradas."""
    return tuple(int(x) for x in re.findall(r"\d+", text)[:4])


def is_newer(remote: str, local: str = __version__) -> bool:
    return parse_version(remote) > parse_version(local)


def _headers(token: str | None, accept: str = "application/vnd.github+json") -> dict:
    headers = {"Accept": accept, "User-Agent": USER_AGENT, "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _get_json(url: str, token: str | None, timeout: float) -> dict:
    request = urllib.request.Request(url, headers=_headers(token))
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 401 and token:
            # token vencido ou apagado: o GitHub recusa até o que é público, então
            # tenta sem ele (repositório público responde; privado continua pedindo)
            return _get_json(url, None, timeout)
        if exc.code in (401, 403, 404):
            raise NeedsToken(str(exc)) from exc
        raise


def check(token: str | None = None, *, current: str = __version__, timeout: float = 10.0,
          api_url: str = API_URL) -> Update | None:
    """Última versão publicada, se for mais nova que ``current``; senão None."""
    release = _get_json(api_url, token, timeout)
    tag = release.get("tag_name") or release.get("name") or ""
    if not is_newer(tag, current):
        return None
    for asset in release.get("assets", []):
        if ASSET_RE.match(asset.get("name", "")):
            return Update(
                version=".".join(str(x) for x in parse_version(tag)),
                notes=(release.get("body") or "").strip(),
                asset_name=asset["name"],
                asset_size=int(asset.get("size") or 0),
                download_url=asset.get("browser_download_url", ""),
                asset_api_url=asset.get("url", ""),
            )
    return None


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _open_asset(update: Update, token: str | None, timeout: float):
    if not token:
        request = urllib.request.Request(update.download_url, headers={"User-Agent": USER_AGENT})
        return urllib.request.urlopen(request, timeout=timeout)
    # Repositório privado: a API responde com um redirecionamento para um link
    # temporário já assinado. O token NÃO pode ir junto para esse outro endereço.
    request = urllib.request.Request(update.asset_api_url, headers=_headers(token, "application/octet-stream"))
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        return opener.open(request, timeout=timeout)
    except urllib.error.HTTPError as exc:
        if exc.code in (301, 302, 303, 307, 308) and exc.headers.get("Location"):
            plain = urllib.request.Request(exc.headers["Location"], headers={"User-Agent": USER_AGENT})
            return urllib.request.urlopen(plain, timeout=timeout)
        if exc.code == 401 and update.download_url:
            return _open_asset(update, None, timeout)      # token vencido: o link público
        if exc.code in (401, 403, 404):
            raise NeedsToken(str(exc)) from exc
        raise


def update_folder() -> Path:
    """Pasta (sempre a mesma) onde o instalador da atualização é baixado."""
    return Path(tempfile.gettempdir()) / "r6rounds-update"


def cleanup_downloads(temp_dir: Path | None = None) -> int:
    """Apaga instaladores de atualizações anteriores (o instalador não pode se
    apagar enquanto roda; então quem limpa é o programa, na abertura seguinte).
    Devolve quantos bytes liberou."""
    temp_dir = temp_dir or Path(tempfile.gettempdir())
    freed = 0
    for folder in [temp_dir / "r6rounds-update", *temp_dir.glob("r6rounds-update-*")]:
        if not folder.is_dir():
            continue
        for item in folder.iterdir():
            try:
                size = item.stat().st_size
                item.unlink()
                freed += size
            except OSError:
                pass  # ainda em uso (instalador rodando): fica para a próxima vez
        try:
            folder.rmdir()
        except OSError:
            pass
    return freed


def download(update: Update, token: str | None = None, *, folder: Path | None = None,
             progress=None, timeout: float = 60.0) -> Path:
    """Baixa o instalador para a pasta temporária. ``progress(baixado, total)``."""
    folder = folder or update_folder()
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / update.asset_name
    partial = target.with_suffix(".part")
    with _open_asset(update, token, timeout) as response, open(partial, "wb") as out:
        total = int(response.headers.get("Content-Length") or update.asset_size or 0)
        done = 0
        while True:
            chunk = response.read(1 << 20)
            if not chunk:
                break
            out.write(chunk)
            done += len(chunk)
            if progress:
                progress(done, total)
    if update.asset_size and partial.stat().st_size != update.asset_size:
        partial.unlink(missing_ok=True)
        raise OSError("download incompleto do instalador")
    partial.replace(target)
    return target


def install(installer: Path) -> None:
    """Roda o instalador baixado em modo silencioso; ele fecha o programa e abre a versão nova.

    Quem chama deve encerrar o programa logo em seguida.
    """
    args = [str(installer), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS",
            "/atualizacao=1"]
    kwargs = hidden()
    kwargs.pop("creationflags", None)  # o instalador mostra a barra de progresso
    if os.name == "nt":
        kwargs["creationflags"] = 0x00000008  # DETACHED_PROCESS: continua depois que o programa fechar
    subprocess.Popen(args, close_fds=True, **kwargs)
