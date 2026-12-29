"""Download (yt-dlp) e leitura de quadros (ffmpeg)."""

from __future__ import annotations

import os
import queue
import re
import subprocess
import tempfile
import threading
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

import numpy as np

from .tools import deno_exe, ffmpeg_exe, hidden, update_ytdlp, ytdlp_command

# Quanta memória (bytes) os quadros decodificados à frente da análise podem
# ocupar. Grande o bastante para o ffmpeg seguir decodificando durante uma
# rajada de leituras de texto (720p: ~2,8 MB por quadro, ~90 quadros).
PREFETCH_BYTES = 256 * 1024 * 1024

# Download parado: nenhum byte novo por este tempo (rede caiu, YouTube recusando
# os pedaços...). O yt-dlp é encerrado e o download é tentado de novo do jeito
# simples; se parar de novo, o vídeo dá erro e a fila segue.
STALL_S = 300.0
_POLL_S = 5.0          # de quanto em quanto tempo confere se parou (sem linhas novas do yt-dlp)

# Vídeo que acaba antes da hora. No M80 6/15 (0.17.2), a análise leu só uns minutos de uma live de
# quase 3 horas (varredura de 9 s, contra 5-6 min nas outras) e saiu "Nenhum round encontrado", sem
# erro nenhum. Baixado com menos que a duração do YouTube (com essa folga), o arquivo é apagado e o
# download é tentado de novo do jeito simples; a leitura que para antes do fim do arquivo é tentada de
# novo sem a GPU, do ponto onde parou, e se parar de novo o vídeo dá erro (em vez de sair sem rounds).
SHORT_MIN_S, SHORT_FRAC = 30.0, 0.01

# Lives jogadas no Japão (pela lista do analista): vale esta data, a mesma do
# gabarito, e não a do horário daqui. Nenhum outro vídeo é do Japão.
JAPAN_LIVES = {
    "c0CVOf1RSGs": "2026-10-31",   # Weibo
    "WEV3xWHRMk4": "2026-11-01",   # LOS
    "2JwEiAVEjBI": "2026-11-01",   # Team Liquid
    "lAAsUft1bos": "2026-11-02",   # LOS
    "TYbZEVulyh8": "2026-11-02",   # Virtus Pro
    "m9hdltEhrSc": "2026-11-03",   # FearX
    "rGBGqzgLtwk": "2026-11-03",   # Team Liquid
    "-dLtCbLEPeI": "2026-11-04",   # Cyclops
    "edLh24A8LeU": "2026-11-04",   # FaZe
    "DqrYlVf1RzE": "2026-11-05",   # Falcons
}


# Lives com a data errada no título (pelo analista): vale esta, a do gabarito.
TITLE_DATE_FIXES = {
    "3HC88bMKgP4": "2026-07-12",   # Arial: o título diz 07/10
}


# Lives com o adversário errado no título (pelo analista): vale este, o do gabarito. Sem a lista,
# o gabarito da partida (de outro time no título) nunca era usado e o vídeo ficava sem conferência.
TITLE_OPPONENT_FIXES = {
    "Cq3jGjl18Yk": "SSG",     # SSG 8/17: o título diz "8/17 5f ghkymkh"
    "c0CVOf1RSGs": "Weibo",   # Weibo 10/31 (Japão): o título é "adakjdnajkndjanjdnajnd"
    "Aip7hWleBzQ": "Tucano",  # Tucano 5/28: o título é "ELI - EU 05/28"
}


# Rounds com o resultado fixado pelo analista: nesta live, o que vale neste round é esta letra,
# e não a que o vídeo mostra (e que o programa lê certo). Shopify 6/4, Bank: o vídeo mostra
# "WON ROUND 12" (8x4) e o resultado que vale, o da planilha do time, é derrota (7x5). Caso
# isolado: só estas lives e só estes rounds; o mapa é o nome das planilhas ("Labs"). A troca é
# feita com a análise pronta (``report.apply_round_fixes``): nenhuma decisão dela muda.
ROUND_FIXES = {
    "Isws61l1emk": {("Bank", 12): "L"},   # Shopify 6/4
}


# Rounds com o primeiro duelo dado pelo analista, porque ele não aparece no vídeo: (Nome, OPK ou OPD), como na planilha.
# M80 6/21, Kafe: a gravação começa com o round 1 andando, e as linhas do feed que ainda estão na tela são a 2ª em
# diante (22/12). Caso isolado, como em ``ROUND_FIXES``: só estas lives e só estes rounds.
OPENING_FIXES = {
    "CtfI9QzdeJs": {("Kafe", 1): ("Gomez", "OPK")},   # M80 6/21
}


# As kills de cada jogador num round, dadas pelo analista (quem não está na lista tem 0). M80 6/21, Kafe: a gravação começa
# com a 1ª kill já feita e corta para outras coisas durante o round 1, e o placar aberto no fim do round mostra as kills de
# cada um (23/12). Caso isolado, como em ``ROUND_FIXES``.
KILL_FIXES = {
    "CtfI9QzdeJs": {("Kafe", 1): {"GMZ": 2, "Hotancold": 1, "Kason": 2}},   # M80 6/21
}


# Rounds com quem plantou ou desativou dado pelo analista, porque o vídeo não mostra: o jogador, como em
# ``killfeed.KILL_NAMES``. CAG 11/4, Bank: no fim do round 7 a gravação sai da grade, só o Atom e o Hotancold estavam vivos,
# e o programa sabe que desativamos, mas não quem (23/12). Caso isolado, como em ``ROUND_FIXES``.
OBJECTIVE_FIXES = {
    "-dLtCbLEPeI": {("Bank", 7): "Hotancold"},   # CAG 11/4
}


# Bans dados pelo analista: a vaga, como em ``bans.SHEET_TITLES``, e a sigla. Outlast 9/7, Lair: a sala foi recriada depois do
# round 4, com a Mira no lugar do Kaid nos bans de defesa deles, e o que vale no mapa inteiro é o Kaid (29/12: "Deixe kaid
# mesmo"). Caso isolado, como em ``ROUND_FIXES``.
BAN_FIXES = {
    "VC4GysYKoHU": {("Lair", "Deles DEF 1"): "KAI"},   # Outlast 9/7
}


def _listed(table: dict, folder_or_id: str | None):
    name = folder_or_id or ""
    for video_id, value in table.items():
        if name == video_id or name.endswith("_" + video_id):
            return value
    return None


def _listed_date(table: dict[str, str], folder_or_id: str | None) -> str | None:
    return _listed(table, folder_or_id)


def japan_date(folder_or_id: str | None) -> str | None:
    """Data de uma live do Japão, pelo id do vídeo ou pelo nome da pasta de
    resultados (que termina em ``_<id>``); None para qualquer outro vídeo."""
    return _listed_date(JAPAN_LIVES, folder_or_id)


def fixed_date(folder_or_id: str | None) -> str | None:
    """Data certa de uma live das listas (Japão, ou título com a data errada), pelo id do vídeo
    ou pelo nome da pasta de resultados; None para qualquer outro vídeo."""
    return japan_date(folder_or_id) or _listed_date(TITLE_DATE_FIXES, folder_or_id)


def fixed_opponent(folder_or_id: str | None) -> str | None:
    """Adversário certo de uma live com o adversário errado no título (``TITLE_OPPONENT_FIXES``),
    pelo id do vídeo ou pelo nome da pasta de resultados; None para qualquer outro vídeo."""
    return _listed(TITLE_OPPONENT_FIXES, folder_or_id)


def round_fixes(folder_or_id: str | None) -> dict[tuple[str, int], str]:
    """Os rounds de resultado fixado pelo analista numa live (``ROUND_FIXES``), pelo id do vídeo
    ou pelo nome da pasta de resultados: {(mapa, round): letra}; vazio para qualquer outro vídeo."""
    return _listed(ROUND_FIXES, folder_or_id) or {}


def opening_fixes(folder_or_id: str | None) -> dict[tuple[str, int], tuple[str, str]]:
    """Os rounds de uma live com o primeiro duelo dado pelo analista (``OPENING_FIXES``), pelo id do vídeo ou pelo nome da
    pasta de resultados: {(mapa, round): (Nome, OPK/OPD)}; vazio para qualquer outro vídeo."""
    return _listed(OPENING_FIXES, folder_or_id) or {}


def kill_fixes(folder_or_id: str | None) -> dict[tuple[str, int], dict[str, int]]:
    """Os rounds de uma live com as kills dadas pelo analista (``KILL_FIXES``), pelo id do vídeo ou pelo nome da pasta de
    resultados: {(mapa, round): {jogador: kills}}; vazio para qualquer outro vídeo."""
    return _listed(KILL_FIXES, folder_or_id) or {}


def objective_fixes(folder_or_id: str | None) -> dict[tuple[str, int], str]:
    """Os rounds de uma live com quem plantou ou desativou dado pelo analista (``OBJECTIVE_FIXES``), pelo id do vídeo ou
    pelo nome da pasta de resultados: {(mapa, round): jogador}; vazio para qualquer outro vídeo."""
    return _listed(OBJECTIVE_FIXES, folder_or_id) or {}


def ban_fixes(folder_or_id: str | None) -> dict[tuple[str, str], str]:
    """Os bans de uma live dados pelo analista (``BAN_FIXES``), pelo id do vídeo ou pelo nome da pasta de resultados:
    {(mapa, vaga): sigla}; vazio para qualquer outro vídeo."""
    return _listed(BAN_FIXES, folder_or_id) or {}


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

    Live do Japão (JAPAN_LIVES) ou com a data do título errada (TITLE_DATE_FIXES): a data é a da lista.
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
        "--print", "before_dl:R6DUR %(duration|)s",
        "--print", "after_move:R6FILE %(filepath)s",
        "--no-simulate",
        "--progress-template",
        "download:R6PROG %(progress.downloaded_bytes)s %(progress.total_bytes)s %(progress.total_bytes_estimate)s"
        " %(progress.speed)s %(progress.fragment_index)s %(progress.fragment_count)s %(progress.status)s",
    ]
    if fast:
        # Trata o vídeo do YouTube como uma lista de pedaços (cada um um trecho do
        # arquivo), para o --concurrent-fragments valer também para ele.
        cmd += ["--extractor-args", "youtube:formats=dashy"]
        # pedaço que não veio nem tentando de novo: erro, e aí vai o download simples (sem isso o arquivo
        # saía com um buraco). No simples, um buraco de poucos segundos ainda deixa a live analisável.
        cmd += ["--abort-on-unavailable-fragments"]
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
    progress = DownloadProgress(log)
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            encoding="utf-8", errors="replace", **hidden())
    # As linhas do yt-dlp chegam por uma thread: assim dá para perceber download parado.
    lines: queue.Queue = queue.Queue()

    def pump() -> None:
        for raw in proc.stdout:
            lines.put(raw)
        lines.put(None)

    threading.Thread(target=pump, daemon=True, name="r6rounds-ytdlp").start()
    last_bytes, last_change, watching = 0.0, time.monotonic(), True
    while True:
        try:
            raw = lines.get(timeout=_POLL_S)
        except queue.Empty:
            raw = ""
        if raw is None:
            break
        line = raw.rstrip("\r\n")
        now = time.monotonic()
        if line.startswith("R6META "):
            vid, page, rel_ts, up_ts, released, uploaded, title = (line[7:].split("\t", 6) + [""] * 6)[:7]
            meta.update(id=vid, page=page, title=title,
                        date=fixed_date(vid) or video_date(title, _to_float(rel_ts) or _to_float(up_ts),
                                                           released or uploaded))
        elif line.startswith("R6DUR "):
            meta["duration"] = _to_float(line[6:].strip())
        elif line.startswith("R6FILE "):
            meta["file"] = line[7:].strip()
        elif line.startswith("R6PROG "):
            done, finished = progress.update(line[7:], now)
            if done > last_bytes:
                last_bytes, last_change = done, now
            if finished:
                watching = False          # depois disso o yt-dlp só junta/ajusta o arquivo
        elif line.startswith("ERROR"):
            errors.append(line)
        elif "has already been downloaded" in line:
            log("  vídeo já baixado antes, reaproveitando.")
        elif line.startswith(("[Fixup", "[Merger", "[ffmpeg]", "[VideoConvertor]", "[MoveFiles]")):
            watching = False
        elif line:
            progress.warning(line, now)
        if watching and now - last_change > STALL_S:
            proc.kill()
            proc.wait()
            raise RuntimeError(f"o download ficou parado por {STALL_S / 60:.0f} min "
                               f"(nenhum dado novo do YouTube; {last_bytes / 1e6:.0f} MB baixados)")
    code = proc.wait()
    if code != 0 or "file" not in meta:
        raise RuntimeError(errors[-1] if errors else f"yt-dlp terminou com erro (código {code})")
    path = Path(meta["file"])
    _check_complete(path, meta.get("duration"))
    log("  download concluído.")
    return VideoSource(
        path=path,
        title=meta.get("title") or meta.get("id") or path.stem,
        video_id=meta.get("id") or None,
        page_url=meta.get("page") or url,
        date=meta.get("date"),
    )


def short_by(duration: float | None, expected: float | None) -> bool:
    """``duration`` (o que o arquivo tem, ou até onde foi lido) bem menos que ``expected``?"""
    if not expected:
        return False
    return duration is None or duration < expected - max(SHORT_MIN_S, SHORT_FRAC * expected)


def _check_complete(path: Path, expected: float | None) -> None:
    """O arquivo baixado tem a duração do vídeo no YouTube? Senão apaga (para não ser
    reaproveitado) e dá erro. Arquivo sem duração no cabeçalho passa (a leitura confere)."""
    try:
        got = probe(path)[2]
    except SystemExit:
        got = None
        if expected:
            got = 0.0
    if got is not None and short_by(got, expected):
        try:
            path.unlink()
        except OSError:
            pass
        raise RuntimeError(f"o vídeo baixado veio incompleto ({format_time(got)} de {format_time(expected)})")


class VideoReadError(RuntimeError):
    """A leitura do vídeo parou bem antes do fim do arquivo (arquivo incompleto ou corrompido)."""

    def __init__(self, reached: float, expected: float):
        self.reached, self.expected = reached, expected
        super().__init__(f"a leitura do vídeo parou em {format_time(reached)} de {format_time(expected)}: o arquivo "
                         "baixado deve estar incompleto ou corrompido. Analise de novo (o vídeo é baixado de novo)")


class DownloadProgress:
    """Andamento do download no log: porcentagem (pelos pedaços do vídeo, quando o
    tamanho total ainda não é conhecido), MB baixados e velocidade.

    Escreve a cada 10 pontos de porcentagem ou a cada 30 s, o que vier antes, e
    nunca fica parado num "100%" falso: quando o yt-dlp ainda não sabe o tamanho
    total, mostra só os MB baixados."""

    EVERY_S = 30.0
    WARN_EVERY_S = 60.0
    _WARN_WORDS = ("Got error", "Retrying", "HTTP Error", "Unable to download fragment", "skipping fragment",
                   "fragment not found")

    def __init__(self, log):
        self.log = log
        self.last_pct: int | None = None
        self.last_t = float("-inf")
        self.last_warn_t = float("-inf")

    @staticmethod
    def parse(fields: str) -> dict:
        names = ("done", "total", "estimate", "speed", "frag_index", "frag_count", "status")
        values = (fields.split() + ["NA"] * len(names))[:len(names)]
        out = {name: _to_float(v) for name, v in zip(names[:-1], values[:-1])}
        out["status"] = values[-1]
        return out

    @staticmethod
    def describe(p: dict) -> tuple[int | None, str]:
        """(porcentagem ou None, texto para o log)."""
        done = p["done"] or 0.0
        size = p["total"] or (p["estimate"] if p["estimate"] and p["estimate"] > done * 1.02 else None)
        pct = None
        if p["frag_count"] and p["frag_count"] > 1 and p["frag_index"] is not None:
            pct = int(100 * min(p["frag_index"], p["frag_count"]) / p["frag_count"])
        elif size:
            pct = int(100 * min(done, size) / size)
        if p["status"] == "finished":
            pct = 100
            if not p["done"] and size:
                done = size     # vídeo que já estava baixado: o yt-dlp não informa os bytes baixados
        amount = f"{done / 1e6:.0f} de {size / 1e6:.0f} MB" if size else f"{done / 1e6:.0f} MB"
        speed = f", {p['speed'] / 1e6:.1f} MB/s" if p["speed"] else ""
        if pct is None:
            return None, f"  baixando... {amount}{speed}"
        return pct, f"  baixando... {pct}% ({amount}{speed})"

    def update(self, fields: str, now: float) -> tuple[float, bool]:
        """Uma linha de andamento do yt-dlp. Devolve (bytes baixados, terminou)."""
        p = self.parse(fields)
        pct, text = self.describe(p)
        moved = pct is not None and (self.last_pct is None or abs(pct - self.last_pct) >= 10)
        if moved or now - self.last_t >= self.EVERY_S:
            self.log(text)
            self.last_t = now
            if pct is not None:
                self.last_pct = pct
        return p["done"] or 0.0, p["status"] == "finished"

    def warning(self, line: str, now: float) -> None:
        """Avisos de pedaço que falhou/nova tentativa: no log (no máximo 1 por minuto), para não parecer travado."""
        if any(w in line for w in self._WARN_WORDS) and now - self.last_warn_t >= self.WARN_EVERY_S:
            self.last_warn_t = now
            self.log(f"  aviso do download: {line.strip()[:160]}")


def video_date(title: str, timestamp: float | None = None, yyyymmdd: str | None = None) -> str | None:
    """Dia da partida (AAAA-MM-DD): o dia em que a live começou, no fuso deste PC.

    É a data de publicação do vídeo. A data escrita no título NÃO é usada (às
    vezes vem errada). O yt-dlp dá release_date em UTC (live às 22h de Brasília
    cairia no dia seguinte), por isso a conta é feita com o horário de início.
    (As lives do Japão e as de TITLE_DATE_FIXES têm a data da lista.)
    """
    import datetime as dt

    if timestamp:
        try:
            return dt.datetime.fromtimestamp(timestamp).date().isoformat()
        except (OverflowError, OSError, ValueError):
            pass
    return _iso_date(yyyymmdd or "")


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
    quadros saem idênticos com qualquer número de núcleos. No modo leve, 2."""
    from . import effort

    if effort.light():
        return effort.LIGHT_THREADS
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
    width, height, duration = probe(path)
    if height > max_height:
        out_h = max_height
        out_w = int(round(width * out_h / height / 2) * 2)
    else:
        out_w, out_h = width - width % 2, height - height % 2
    filters = [f"fps={fps}"]
    if (out_w, out_h) != (width, height):
        filters.append(f"scale={out_w}:{out_h}:flags=area")

    start = start or 0.0
    # o que o ffmpeg diz (nível info, sem a linha de progresso) vai para um arquivo temporário, só
    # para o registro saber qual decodificador ele usou (GPU ou CPU); sem o arquivo, nada muda
    errlog = _stderr_file()
    level = ["-loglevel", "info", "-nostats"] if errlog is not None else ["-loglevel", "error"]
    cmd = [ffmpeg_exe(), "-hide_banner", *level, "-nostdin", "-threads", str(decode_threads())]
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
    meter = decode_meter()
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL if errlog is None else errlog,
                                bufsize=frame_bytes * 2, **hidden())
    except BaseException:
        if errlog is not None:
            errlog.close()
        raise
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
    delivered = 0       # quadros entregues (para o registro: conta também o último, se a leitura para no meio)
    try:
        while True:
            t_wait = time.perf_counter()
            buf = frames.get()
            meter.wait_s += time.perf_counter() - t_wait
            if buf is None:
                break
            delivered += 1
            yield start + index / fps, np.frombuffer(buf, np.uint8).reshape(out_h, out_w, 3)
            index += 1
    finally:
        stop.set()
        cpu_before = _children_cpu_s()
        if proc.poll() is None:
            proc.kill()
        proc.wait()
        thread.join(timeout=5)
        meter.count_pass(delivered, _process_cpu_s(proc, cpu_before), _decoder_used(errlog, hwaccel))
    if index == 0 and hwaccel:
        # Decodificação por GPU falhou nesta máquina: tenta de novo só com CPU.
        yield from iter_frames(path, fps, start=start, end=end, max_height=max_height, hwaccel=False,
                               keyframes_only=keyframes_only)
        return
    # o ffmpeg parou antes do fim (do trecho pedido ou do arquivo): sem a GPU, do ponto onde parou
    stop_at = duration if end is None or duration is None else min(end, duration)
    reached = start + index / fps
    if stop_at is not None and stop_at > start and short_by(reached, stop_at) and stop_at - reached > 3.0 / fps:
        if not hwaccel:
            raise VideoReadError(reached, stop_at)
        yield from iter_frames(path, fps, start=reached, end=end, max_height=max_height, hwaccel=False,
                               keyframes_only=keyframes_only)


# ------------------------------------------------------ custo da leitura do vídeo (só para o registro)

class DecodeMeter:
    """O que a leitura do vídeo custou nesta thread: passadas do ffmpeg, quadros, tempo esperando
    o próximo quadro, CPU dos ffmpeg e qual decodificador cada passada usou. Só vai para o
    registro (``stage_mark``/``add_stage``/``stages_text``): nenhuma decisão usa isso."""

    def __init__(self) -> None:
        self.passes = 0
        self.frames = 0
        self.wait_s = 0.0
        self.ffmpeg_cpu_s = 0.0
        self.ffmpeg_cpu_n = 0        # passadas com a CPU do ffmpeg medida
        self.decoders: Counter = Counter()

    def count_pass(self, frames: int, cpu_s: float | None, decoder: str) -> None:
        self.passes += 1
        self.frames += frames
        if cpu_s is not None:
            self.ffmpeg_cpu_s += cpu_s
            self.ffmpeg_cpu_n += 1
        self.decoders[decoder] += 1


_meters = threading.local()


def decode_meter() -> DecodeMeter:
    """O medidor desta thread (cada análise roda na sua)."""
    meter = getattr(_meters, "meter", None)
    if meter is None:
        meter = _meters.meter = DecodeMeter()
    return meter


def _stderr_file():
    try:
        return tempfile.TemporaryFile()
    except OSError:
        return None


def _decoder_used(errlog, hwaccel: bool) -> str:
    """Qual decodificador a passada usou, pelo que o ffmpeg escreveu (e fecha o arquivo)."""
    if errlog is None:
        return "?"
    try:
        errlog.seek(0)
        text = errlog.read(256 * 1024).decode("utf-8", "replace")
    except (OSError, ValueError):
        text = ""
    finally:
        try:
            errlog.close()
        except OSError:
            pass
    if not hwaccel:
        return "CPU (de novo, sem GPU)"
    used = re.search(r"Using auto hwaccel type (\w+)", text)
    if used is None:
        return "CPU (sem GPU)" if "Auto hwaccel disabled" in text else "?"
    if re.search(r"hwaccel initiali[sz]ation returned error|Failed setup for format", text):
        return f"CPU (GPU {used.group(1)} recusou)"
    return f"GPU {used.group(1)}"


def _children_cpu_s() -> float | None:
    """CPU (s) dos processos filhos já encerrados (fora do Windows), para a conta do ffmpeg."""
    if os.name == "nt":
        return None
    try:
        import resource

        ru = resource.getrusage(resource.RUSAGE_CHILDREN)
        return ru.ru_utime + ru.ru_stime
    except (ImportError, OSError, ValueError):
        return None


def _process_cpu_s(proc: subprocess.Popen, children_before: float | None) -> float | None:
    """CPU (s) que o ffmpeg ``proc`` gastou: no Windows pelo próprio processo (GetProcessTimes);
    nos outros, pelos filhos encerrados desde ``children_before``."""
    try:
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes

            times = [wintypes.FILETIME() for _ in range(4)]   # criação, fim, núcleo, usuário
            ok = ctypes.windll.kernel32.GetProcessTimes(wintypes.HANDLE(int(proc._handle)),
                                                        *(ctypes.byref(t) for t in times))
            if not ok:
                return None
            return sum((t.dwHighDateTime << 32) | t.dwLowDateTime for t in times[2:]) / 1e7
        after = _children_cpu_s()
        return None if after is None or children_before is None else max(0.0, after - children_before)
    except Exception:          # medir nunca pode atrapalhar a leitura
        return None


def stage_mark() -> tuple:
    """Marca o começo de uma etapa nesta thread (ver ``add_stage``)."""
    m = decode_meter()
    return (time.perf_counter(), time.thread_time(), m.passes, m.frames, m.wait_s, m.ffmpeg_cpu_s,
            m.ffmpeg_cpu_n, Counter(m.decoders))


def add_stage(into: dict, name: str, mark: tuple) -> None:
    """Soma em ``into[name]`` o custo desta thread desde ``mark``: tempo, CPU do Python (desta
    thread; o OCR auxiliar e os núcleos do ONNX ficam de fora), passadas, quadros, espera por
    quadro, CPU dos ffmpeg e os decodificadores usados."""
    m = decode_meter()
    wall0, cpu0, passes0, frames0, wait0, ff0, ffn0, dec0 = mark
    acc = into.setdefault(name, {"wall": 0.0, "py": 0.0, "passes": 0, "frames": 0, "wait": 0.0, "ff": 0.0,
                                 "ffn": 0, "dec": Counter()})
    acc["wall"] += time.perf_counter() - wall0
    acc["py"] += time.thread_time() - cpu0
    acc["passes"] += m.passes - passes0
    acc["frames"] += m.frames - frames0
    acc["wait"] += m.wait_s - wait0
    acc["ff"] += m.ffmpeg_cpu_s - ff0
    acc["ffn"] += m.ffmpeg_cpu_n - ffn0
    acc["dec"].update(Counter(m.decoders) - dec0)


def _mmss(seconds: float) -> str:
    seconds = int(round(seconds))
    return f"{seconds // 60}:{seconds % 60:02d}"


def stages_text(stages: dict) -> str:
    """Uma linha por etapa: onde o tempo foi (para o analista mandar o registro e a gente medir)."""
    out = []
    for name, a in stages.items():
        parts = [f"{name} {_mmss(a['wall'])}"]
        if a["passes"]:
            dec = ", ".join(f"{k} x{v}" if v > 1 else k for k, v in sorted(a["dec"].items(), key=lambda kv: -kv[1]))
            parts.append(f"{a['passes']} passada(s) do ffmpeg ({dec}), {a['frames']} quadros")
            parts.append(f"esperando quadro {_mmss(a['wait'])} ({100 * a['wait'] / max(a['wall'], 1e-6):.0f}%)")
            if a["ffn"]:
                parts.append(f"CPU do ffmpeg {_mmss(a['ff'])}")
        parts.append(f"CPU do Python {_mmss(a['py'])}")
        out.append(", ".join(parts))
    return "; ".join(out)
