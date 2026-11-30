"""Processa um vídeo do começo ao fim (download, análise, arquivos). Usado pela janela e pela linha de comando."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from .analyze import Options, scan
from .report import safe_name, write_outputs
from .rounds import MatchMap
from .tools import FROZEN
from .video import VideoSource, download, is_url


def default_output_dir() -> Path:
    if FROZEN:
        return Path.home() / "Documents" / "R6 Rounds" / "resultados"
    return Path("resultados")


def default_videos_dir() -> Path:
    if FROZEN:
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".cache")
        return base / "R6 Rounds" / "videos"
    return Path("videos")


@dataclass
class JobSettings:
    cookies: str | None = None
    browser: str | None = None
    max_height: int = 720
    output_dir: Path = field(default_factory=default_output_dir)
    videos_dir: Path = field(default_factory=default_videos_dir)
    delete_video: bool = False
    update_ytdlp: bool = True
    options: Options = field(default_factory=Options)


@dataclass
class JobResult:
    source: VideoSource
    maps: list[MatchMap]
    out_dir: Path


def run_job(item: str, reader, settings: JobSettings, *, log=print, on_progress=None) -> JobResult:
    item = item.strip().strip('"')
    if is_url(item):
        log(f"Baixando {item} ...")
        source = download(item, settings.videos_dir, cookies=settings.cookies, browser=settings.browser,
                          max_height=settings.max_height, log=log, update=settings.update_ytdlp)
    else:
        path = Path(item)
        if not path.exists():
            raise FileNotFoundError(f"Arquivo não encontrado: {path}")
        source = VideoSource(path=path, title=path.stem)
    maps = scan(source, reader, settings.options, log=log, on_progress=on_progress)
    folder = safe_name(source.title) + (f"_{source.video_id}" if source.video_id else "")
    out = write_outputs(source, maps, settings.output_dir / folder)
    if settings.delete_video and is_url(item):
        try:
            source.path.unlink()
        except OSError:
            pass
    return JobResult(source, maps, out)


def explain_error(exc: BaseException) -> str:
    """Mensagem em português, com a dica do que fazer, para os erros mais comuns."""
    text = str(exc)
    low = text.lower()
    if "sign in to confirm" in low or "not a bot" in low:
        return ("O YouTube pediu login para liberar o vídeo. Escolha o navegador onde você está logado "
                "no YouTube (de preferência Firefox) e tente de novo.")
    if "private video" in low or "members-only" in low or "this video is private" in low:
        return ("Vídeo privado: escolha o navegador onde você está logado no YouTube com a conta que tem "
                "acesso (de preferência Firefox) e tente de novo.")
    if "cookie" in low and ("decrypt" in low or "could not copy" in low or "permission" in low or "dpapi" in low):
        return ("Não consegui ler o login desse navegador. No Windows o Chrome/Edge protegem os cookies: "
                "use o Firefox (logado no YouTube), ou feche o Chrome/Edge totalmente e tente de novo.")
    if "unable to download" in low or "http error 403" in low:
        return f"O YouTube recusou o download. Tente de novo em alguns minutos.\n({text})"
    if "is not a valid url" in low or "unsupported url" in low:
        return "Esse link não parece ser de um vídeo do YouTube."
    return text
