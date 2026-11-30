"""Download (yt-dlp) e leitura de quadros (ffmpeg)."""

from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

import numpy as np



@dataclass
class VideoSource:
    path: Path
    title: str
    video_id: str | None = None
    page_url: str | None = None   # para gerar links com &t=

    def link_at(self, seconds: float) -> str | None:
        if not self.video_id:
            return None
        return f"https://www.youtube.com/watch?v={self.video_id}&t={max(0, int(seconds))}s"


def ffmpeg_exe() -> str:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:  # pragma: no cover - depende da máquina
        raise SystemExit(
            "ffmpeg não encontrado. Rode 'pip install imageio-ffmpeg' ou instale o ffmpeg."
        ) from exc


def is_url(value: str) -> bool:
    return bool(re.match(r"^(https?://|www\.|youtu\.?be|m\.youtube)", value.strip(), re.I))


def parse_time(value: str | None) -> float | None:
    """'1:02:03', '53:20', '3200' ou '3200.5' -> segundos."""
    if value is None or str(value).strip() == "":
        return None
    parts = str(value).strip().split(":")
    seconds = 0.0
    for part in parts:
        seconds = seconds * 60 + float(part)
    return seconds


def format_time(seconds: float) -> str:
    seconds = int(max(0, seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def _browser_spec(spec: str) -> tuple:
    # "chrome" ou "chrome:Profile 1" (mesmo formato do --cookies-from-browser)
    name, _, profile = spec.partition(":")
    return (name.strip().lower(), profile.strip() or None, None, None)


def download(
    url: str,
    folder: Path,
    *,
    cookies: str | None = None,
    browser: str | None = None,
    max_height: int = 720,
    log=print,
) -> VideoSource:
    """Baixa só a trilha de vídeo (sem áudio), na qualidade pedida (padrão 720p)."""
    import yt_dlp

    folder.mkdir(parents=True, exist_ok=True)
    opts = {
        "format": "bv*/b",
        # Maior resolução <= max_height, de preferência 30 fps e H.264 (decodifica rápido).
        "format_sort": [f"res:{max_height}", "fps:30", "vcodec:h264"],
        "outtmpl": str(folder / "%(id)s_%(height)sp.%(ext)s"),
        "ffmpeg_location": ffmpeg_exe(),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "retries": 10,
        "fragment_retries": 10,
        "continuedl": True,
    }
    if cookies:
        opts["cookiefile"] = cookies
    if browser:
        opts["cookiesfrombrowser"] = _browser_spec(browser)

    last = {"pct": -10}

    def hook(d):
        if d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            if total:
                pct = int(d.get("downloaded_bytes", 0) * 100 / total)
                if pct >= last["pct"] + 10:
                    last["pct"] = pct
                    log(f"  baixando... {pct}% de {total / 1e6:.0f} MB")
        elif d.get("status") == "finished":
            log("  download concluído.")

    opts["progress_hooks"] = [hook]

    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)
        if info.get("_type") == "playlist":
            info = info["entries"][0]
        downloads = info.get("requested_downloads") or []
        path = Path(downloads[0]["filepath"]) if downloads else Path(ydl.prepare_filename(info))
    return VideoSource(
        path=path,
        title=info.get("title") or info.get("id") or path.stem,
        video_id=info.get("id"),
        page_url=info.get("webpage_url") or url,
    )


def probe(path: Path) -> tuple[int, int, float | None]:
    """(largura, altura, duração em segundos) usando a saída do ffmpeg -i."""
    proc = subprocess.run(
        [ffmpeg_exe(), "-hide_banner", "-nostdin", "-i", str(path)],
        capture_output=True, text=True, errors="replace",
    )
    out = proc.stderr
    size = re.search(r"Video:.*?(\d{2,5})x(\d{2,5})", out)
    if not size:
        raise SystemExit(f"Não consegui ler o vídeo: {path}\n{out[-800:]}")
    dur = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", out)
    duration = None
    if dur:
        duration = int(dur.group(1)) * 3600 + int(dur.group(2)) * 60 + float(dur.group(3))
    return int(size.group(1)), int(size.group(2)), duration


def parse_area(spec: str | None, width: int, height: int) -> tuple[int, int, int, int]:
    """'x,y,l,a' em frações (0-1) ou pixels (do vídeo original) -> retângulo em pixels."""
    if not spec:
        return 0, 0, width, height
    vals = [float(v) for v in re.split(r"[,\s]+", spec.strip()) if v]
    if len(vals) != 4:
        raise SystemExit("--area precisa de 4 números: x,y,largura,altura")
    if all(v <= 1.0 for v in vals):
        vals = [vals[0] * width, vals[1] * height, vals[2] * width, vals[3] * height]
    x, y, w, h = (int(round(v)) for v in vals)
    x, y = max(0, x), max(0, y)
    w, h = min(w, width - x), min(h, height - y)
    return x, y, w - w % 2, h - h % 2


def iter_frames(
    path: Path,
    fps: float,
    *,
    start: float | None = None,
    end: float | None = None,
    max_height: int = 1080,
    hwaccel: bool = True,
) -> Iterator[tuple[float, np.ndarray]]:
    """Gera (tempo_em_segundos, quadro BGR inteiro, no máximo ``max_height`` de altura)."""
    width, height, _ = probe(path)
    if height > max_height:
        out_h = max_height
        out_w = int(round(width * out_h / height / 2) * 2)
    else:
        out_w, out_h = width - width % 2, height - height % 2
    filters = [f"fps={fps}"]
    if (out_w, out_h) != (width, height):
        filters.append(f"scale={out_w}:{out_h}:flags=area")

    start = start or 0.0
    cmd = [ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-nostdin"]
    if hwaccel:
        cmd += ["-hwaccel", "auto"]  # usa a GPU para decodificar, se houver
    if start > 0:
        cmd += ["-ss", f"{start:.3f}"]
    cmd += ["-i", str(path)]
    if end is not None:
        cmd += ["-t", f"{max(0.0, end - start):.3f}"]
    cmd += ["-an", "-sn", "-dn", "-vf", ",".join(filters), "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]

    frame_bytes = out_w * out_h * 3
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=frame_bytes * 2)
    index = 0
    try:
        while True:
            buf = proc.stdout.read(frame_bytes)
            if len(buf) < frame_bytes:
                break
            yield start + index / fps, np.frombuffer(buf, np.uint8).reshape(out_h, out_w, 3)
            index += 1
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.wait()
    if index == 0 and hwaccel:
        # Decodificação por GPU falhou nesta máquina: tenta de novo só com CPU.
        yield from iter_frames(path, fps, start=start, end=end, max_height=max_height, hwaccel=False)
