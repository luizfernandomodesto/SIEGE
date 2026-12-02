"""Download (yt-dlp) e leitura de quadros (ffmpeg)."""

from __future__ import annotations

import os
import queue
import re
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

import numpy as np

from .tools import deno_exe, ffmpeg_exe, hidden, update_ytdlp, ytdlp_command

# Quanta memória (bytes) os quadros decodificados à frente da análise podem
# ocupar. Grande o bastante para o ffmpeg seguir decodificando durante uma
# rajada de leituras de texto (720p: ~2,8 MB por quadro, ~90 quadros).
PREFETCH_BYTES = 256 * 1024 * 1024


@dataclass
class VideoSource:
    path: Path
    title: str
    video_id: str | None = None
    page_url: str | None = None   # para gerar links com &t=
    date: str | None = None       # dia do vídeo/live (AAAA-MM-DD), dos dados do YouTube

    def link_at(self, seconds: float) -> str | None:
        if not self.video_id:
            return None
        return f"https://www.youtube.com/watch?v={self.video_id}&t={max(0, int(seconds))}s"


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


def download(
    url: str,
    folder: Path,
    *,
    cookies: str | None = None,
    browser: str | None = None,
    max_height: int = 720,
    log=print,
    update: bool = True,
    fast: bool = True,
) -> VideoSource:
    """Baixa só a trilha de vídeo (sem áudio) com o yt-dlp, na qualidade pedida (padrão 720p).

    Roda o yt-dlp como programa separado: no instalador ele é um .exe que se
    atualiza sozinho (o YouTube muda com frequência e versões velhas param de baixar).

    ``fast``: baixa em pedaços, 4 ao mesmo tempo. O YouTube limita a velocidade
    de cada conexão, então várias conexões juntas baixam bem mais rápido.
    """
    folder.mkdir(parents=True, exist_ok=True)
    if update:
        update_ytdlp(log)
    cmd = ytdlp_command() + [
        "--no-playlist", "--newline", "--progress", "--encoding", "utf-8",
        "-f", "bv*/b",
        # Maior resolução <= max_height, de preferência 30 fps e H.264 (decodifica rápido).
        "-S", f"res:{max_height},fps:30,vcodec:h264",
        "-o", str(folder / "%(id)s_%(height)sp.%(ext)s"),
        "--ffmpeg-location", ffmpeg_exe(),
        "--retries", "10", "--fragment-retries", "10",
        # Vídeo em pedaços: baixa 4 de cada vez.
        "--concurrent-fragments", "4",
        # dia da live (release_date) ou do envio (upload_date); o título por último (pode ter de tudo)
        "--print", "before_dl:R6META %(id)s\t%(webpage_url)s\t%(release_timestamp|)s\t%(timestamp|)s"
                   "\t%(release_date|)s\t%(upload_date|)s\t%(title)s",
        "--print", "after_move:R6FILE %(filepath)s",
        "--no-simulate",
        "--progress-template",
        "download:R6PROG %(progress.downloaded_bytes)s %(progress.total_bytes)s %(progress.total_bytes_estimate)s",
    ]
    if fast:
        # Trata o vídeo do YouTube como uma lista de pedaços (cada um um trecho do
        # arquivo), para o --concurrent-fragments valer também para ele.
        cmd += ["--extractor-args", "youtube:formats=dashy"]
    deno = deno_exe()
    if deno:
        cmd += ["--js-runtimes", f"deno:{deno}"]
    if cookies:
        cmd += ["--cookies", cookies]
    if browser:
        cmd += ["--cookies-from-browser", browser]
    cmd.append(url)

    meta: dict = {}
    errors: list[str] = []
    last_pct = -10
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            encoding="utf-8", errors="replace", **hidden())
    for raw in proc.stdout:
        line = raw.rstrip("\r\n")
        if line.startswith("R6META "):
            vid, page, rel_ts, up_ts, released, uploaded, title = (line[7:].split("\t", 6) + [""] * 6)[:7]
            meta.update(id=vid, page=page, title=title,
                        date=video_date(title, _to_float(rel_ts) or _to_float(up_ts), released or uploaded))
        elif line.startswith("R6FILE "):
            meta["file"] = line[7:].strip()
        elif line.startswith("R6PROG "):
            nums = [_to_float(x) for x in line[7:].split()]
            done = nums[0] if nums else None
            total = next((n for n in nums[1:] if n), None)
            if done is not None and total:
                pct = int(done * 100 / total)
                if pct >= last_pct + 10:
                    last_pct = pct
                    log(f"  baixando... {pct}% de {total / 1e6:.0f} MB")
        elif line.startswith("ERROR"):
            errors.append(line)
        elif "has already been downloaded" in line:
            log("  vídeo já baixado antes, reaproveitando.")
    code = proc.wait()
    if code != 0 or "file" not in meta:
        raise RuntimeError(errors[-1] if errors else f"yt-dlp terminou com erro (código {code})")
    log("  download concluído.")
    path = Path(meta["file"])
    return VideoSource(
        path=path,
        title=meta.get("title") or meta.get("id") or path.stem,
        video_id=meta.get("id") or None,
        page_url=meta.get("page") or url,
        date=meta.get("date"),
    )


def video_date(title: str, timestamp: float | None = None, yyyymmdd: str | None = None) -> str | None:
    """Dia da partida (AAAA-MM-DD).

    Referência: o início da live no fuso deste PC (o yt-dlp dá a data em UTC:
    live às 22h de Brasília cairia no dia seguinte). Se o título tem a data
    ("SR 6/22", "11 - 4 - CAG"), vale ela, com o ano da live, desde que fique a
    até 3 dias da referência (mês/dia ou dia/mês, o que chegar mais perto).
    """
    import datetime as dt

    ref = None
    if timestamp:
        try:
            ref = dt.datetime.fromtimestamp(timestamp).date()
        except (OverflowError, OSError, ValueError):
            ref = None
    if ref is None and _iso_date(yyyymmdd or ""):
        ref = dt.date.fromisoformat(_iso_date(yyyymmdd))
    if ref is None:
        return None
    match = re.search(r"(?<!\d)(\d{1,2})\s*[-/.]\s*(\d{1,2})(?!\s*[-/.]\s*\d)(?!\d)", title or "")
    if match:
        a, b = int(match.group(1)), int(match.group(2))
        best = None
        for month, day in ((a, b), (b, a)):          # mês/dia primeiro (como nos títulos)
            for year in (ref.year, ref.year - 1, ref.year + 1):
                try:
                    candidate = dt.date(year, month, day)
                except ValueError:
                    continue
                gap = abs((candidate - ref).days)
                if gap <= 3 and (best is None or gap < best[0]):
                    best = (gap, candidate)
        if best:
            return best[1].isoformat()
    return ref.isoformat()


def _iso_date(value: str) -> str | None:
    """'20250622' (como o yt-dlp dá) -> '2025-06-22'; vazio/NA -> None."""
    value = (value or "").strip()
    if re.fullmatch(r"\d{8}", value):
        return f"{value[:4]}-{value[4:6]}-{value[6:]}"
    return None


def _to_float(value: str) -> float | None:
    try:
        return float(value)
    except ValueError:
        return None


def probe(path: Path) -> tuple[int, int, float | None]:
    """(largura, altura, duração em segundos) usando a saída do ffmpeg -i."""
    proc = subprocess.run(
        [ffmpeg_exe(), "-hide_banner", "-nostdin", "-i", str(path)],
        capture_output=True, text=True, errors="replace", **hidden(),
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


def decode_threads() -> int:
    """Núcleos para o ffmpeg decodificar: metade dos disponíveis, entre 2 e 6.

    Quando os quadros-chave são espaçados (ex.: a cada 5 s), o vídeo inteiro
    precisa ser decodificado, e isso é boa parte do tempo da análise. Os
    quadros saem idênticos com qualquer número de núcleos."""
    return max(2, min(6, (os.cpu_count() or 4) // 2))


def keyframe_interval(path: Path, start: float = 0.0, seconds: float = 240.0) -> float | None:
    """Intervalo típico (s) entre quadros-chave, medido num trecho do vídeo.

    Decodificar só os quadros-chave é ~7x mais rápido; vale a pena quando eles
    vêm a cada ~2 s (o banner fica ~3-4 s na tela).
    """
    cmd = [ffmpeg_exe(), "-hide_banner", "-nostdin", "-skip_frame", "nokey"]
    if start > 0:
        cmd += ["-ss", f"{start:.3f}"]
    cmd += ["-i", str(path), "-t", f"{seconds:.0f}", "-an", "-vf", "showinfo", "-f", "null", "-"]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=300, **hidden())
    except (OSError, subprocess.TimeoutExpired):
        return None
    times = [float(x) for x in re.findall(r"pts_time:\s*([0-9.]+)", proc.stderr)]
    gaps = sorted(b - a for a, b in zip(times, times[1:]) if b > a)
    if len(gaps) < 5:
        return None
    # usa um percentil alto: um intervalo longo de vez em quando já pode esconder um banner
    return gaps[int(0.9 * (len(gaps) - 1))]


def iter_frames(
    path: Path,
    fps: float,
    *,
    start: float | None = None,
    end: float | None = None,
    max_height: int = 1080,
    hwaccel: bool = True,
    keyframes_only: bool = False,
) -> Iterator[tuple[float, np.ndarray]]:
    """Gera (tempo_em_segundos, quadro BGR inteiro, no máximo ``max_height`` de altura).

    ``keyframes_only``: decodifica só os quadros-chave (muito mais leve); use
    ``fps`` igual a 1 / intervalo entre eles.
    """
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
    cmd = [ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-nostdin", "-threads", str(decode_threads())]
    if hwaccel:
        cmd += ["-hwaccel", "auto"]  # usa a GPU para decodificar, se houver
    if keyframes_only:
        cmd += ["-skip_frame", "nokey"]
    if start > 0:
        cmd += ["-ss", f"{start:.3f}"]
    cmd += ["-i", str(path)]
    if end is not None:
        cmd += ["-t", f"{max(0.0, end - start):.3f}"]
    cmd += ["-an", "-sn", "-dn", "-vf", ",".join(filters), "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]

    frame_bytes = out_w * out_h * 3
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=frame_bytes * 2,
                            **hidden())
    # Uma thread lê os quadros do ffmpeg para uma fila: assim ele decodifica os
    # próximos enquanto a análise trabalha no atual (antes um esperava o outro).
    frames: queue.Queue = queue.Queue(maxsize=max(8, min(512, PREFETCH_BYTES // frame_bytes)))
    stop = threading.Event()

    def reader() -> None:
        try:
            while not stop.is_set():
                buf = proc.stdout.read(frame_bytes)
                if len(buf) < frame_bytes:
                    break
                while not stop.is_set():
                    try:
                        frames.put(buf, timeout=0.2)
                        break
                    except queue.Full:
                        continue
        except (OSError, ValueError):
            pass
        finally:
            while not stop.is_set():
                try:
                    frames.put(None, timeout=0.2)
                    break
                except queue.Full:
                    continue

    thread = threading.Thread(target=reader, name="r6rounds-frames", daemon=True)
    thread.start()
    index = 0
    try:
        while True:
            buf = frames.get()
            if buf is None:
                break
            yield start + index / fps, np.frombuffer(buf, np.uint8).reshape(out_h, out_w, 3)
            index += 1
    finally:
        stop.set()
        if proc.poll() is None:
            proc.kill()
        proc.wait()
        thread.join(timeout=5)
    if index == 0 and hwaccel:
        # Decodificação por GPU falhou nesta máquina: tenta de novo só com CPU.
        yield from iter_frames(path, fps, start=start, end=end, max_height=max_height, hwaccel=False,
                               keyframes_only=keyframes_only)
