"""Processa um vídeo do começo ao fim (download, análise, arquivos). Usado pela janela e pela linha de comando."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from . import avisos, conferencia, folha, ia_feed, veredito
from .analyze import Options, ScanStats, scan, timing_text
from .parts import PART_SIZE, PartReady, SetParts, part_folder_name  # noqa: F401 - subpastas do conjunto
from .report import (
    COMBINED_SHEET_FILE, SHEET_FILE, apply_ban_fixes, apply_kill_fixes, apply_objective_fixes, apply_opening_fixes,
    apply_round_fixes, map_title, safe_name, save_video_sheet, write_combined_sheet, write_outputs,
)
from .rounds import MatchMap
from .tools import FROZEN
from .video import VideoSource, download, is_url


def default_output_dir() -> Path:
    if FROZEN:
        return Path.home() / "Documents" / "R6 Rounds" / "resultados"
    return Path("resultados")


# Nome de pasta que o Windows não aceita.
_BAD_NAME_CHARS = '<>:"/\\|?*'
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def _set_name_form_problem(name: str) -> str | None:
    """Por que esse nome não serve como pasta no Windows (None = serve)."""
    if not name:
        return "Dê um nome para o conjunto."
    bad = sorted({ch for ch in name if ch in _BAD_NAME_CHARS or ord(ch) < 32})
    if bad:
        return f"O nome não pode ter estes caracteres: {' '.join(bad)}"
    if name.endswith(".") or name.split(".")[0].upper() in _RESERVED or name in (".", ".."):
        return "Esse nome não pode ser usado como pasta no Windows. Escolha outro."
    return None


def set_name_problem(name: str, results_root: Path, claimed: str | None = None) -> str | None:
    """Por que esse nome de conjunto não serve (None = serve).

    Nome repetido não é aceito (sem diferença entre maiúsculas e minúsculas, como
    no Windows), a não ser o conjunto que esta sessão do programa já está usando."""
    name = name.strip()
    problem = _set_name_form_problem(name)
    if problem:
        return problem
    if claimed and claimed.casefold() == name.casefold():
        return None
    if results_root.is_dir() and any(p.is_dir() and p.name.casefold() == name.casefold()
                                     for p in results_root.iterdir()):
        return f"Já existe um conjunto chamado \"{name}\" em {results_root}. Escolha outro nome."
    return None


def set_name_from_file(path: str | Path) -> str | None:
    """O nome do conjunto tirado do nome de um arquivo (a planilha importada na fila), sem a
    extensão; None se esse nome não serve como pasta (pedido do analista, 0.17.37).

    Não olha se já existe um conjunto com esse nome: isso é conferido ao começar a fila,
    como num nome digitado."""
    name = Path(str(path).replace("\\", "/").rsplit("/", 1)[-1]).stem.strip()   # (caminho do Windows também)
    return None if _set_name_form_problem(name) else name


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
    # Pasta de resultados de cima (a do conjunto fica dentro dela); None = a própria output_dir.
    results_root: Path | None = None
    # Subpastas do conjunto de 4 em 4 vídeos (a janela); None = o vídeo vai direto em output_dir.
    parts: SetParts | None = None
    videos_dir: Path = field(default_factory=default_videos_dir)
    delete_video: bool = False
    update_ytdlp: bool = True
    options: Options = field(default_factory=Options)


@dataclass
class JobResult:
    source: VideoSource
    maps: list[MatchMap]
    out_dir: Path
    # Conferência com a planilha de gabaritos (feita DEPOIS da análise; None = sem planilha).
    checks: list | None = None
    # Por que a conferência não foi feita (planilha sumiu, aberta...), para mostrar na tela.
    answers_error: str | None = None
    # Por que os kills não foram lidos (vídeo em 720p...), para mostrar na tela.
    kills_note: str | None = None
    # Todas as partidas das planilhas de gabarito, também as em branco (``answers.listed_rows``): para a
    # planilha geral conferir o adversário do título que não está na planilha do mesmo jeito.
    answers_listed: list | None = None
    # Os alertas da conferência (``conferencia.conferir``, 0.17.62), para a aba "Alertas"; None = não foi feita.
    alerts: list | None = None
    # O veredito da live (``veredito.dar``, 0.17.66): "pode enviar" ou os rounds para olhar antes; None = não foi feito.
    veredito: object | None = None


def answers_problem(answers_file: str, exc: BaseException) -> str:
    """A planilha de gabaritos não pôde ser lida: o motivo, em palavras do analista."""
    from .answers import SheetError, answer_name

    if isinstance(exc, SheetError):
        return str(exc)
    if isinstance(exc, FileNotFoundError):
        return (f"a planilha de gabaritos não está mais em {answers_file} (foi movida ou renomeada?). "
                "Escolha de novo em Gabaritos > Adicionar planilhas...")
    if isinstance(exc, PermissionError):
        return f"não consegui abrir {answer_name(answers_file)} (está aberta em outro programa?)"
    return f"não consegui ler {answer_name(answers_file)} ({exc})"


def answer_paths(answers) -> list[str]:
    """As planilhas de gabarito escolhidas: um caminho, uma lista deles ou nada (sem repetir: o
    mesmo link do Google com outra aba aberta é a mesma planilha)."""
    from .answers import sheet_id

    items = [answers] if isinstance(answers, (str, Path)) else list(answers or [])
    seen, paths = set(), []
    for p in items:
        text = str(p).strip()
        key = sheet_id(text) or text
        if text and key not in seen:
            seen.add(key)
            paths.append(text)
    return paths


def check_answers(result: JobResult, answers, *, log=print) -> tuple[list | None, list | None, list | None]:
    """Confere o resultado com as planilhas de gabarito escolhidas (``answers``: um
    caminho ou uma lista; cada uma é reconhecida como W/L, bans, kills ou várias) e grava gabarito.txt.

    Só compara: as planilhas nunca são passadas para a análise. Devolve os
    gabaritos lidos (W/L, bans, kills; None = nenhuma planilha daquele tipo foi lida)."""
    paths = answer_paths(answers)
    if not paths:
        return None, None, None
    from .answers import answer_name, checks_text, combine, compare, is_sheet_link, listed_rows, read_answer_file

    files, problems = [], []
    for path in paths:
        try:
            found = read_answer_file(path)
        except Exception as exc:  # noqa: BLE001 - planilha aberta/corrompida: a análise vale do mesmo jeito
            problems.append(answers_problem(path, exc))
            continue
        if not found.kind:
            problems.append(f"não achei gabarito de W/L, de bans nem de kills em {answer_name(path)}")
            continue
        if found.note:
            log(f"Gabaritos: {found.note}")
        files.append(found)
    for problem in problems:
        log(f"Gabaritos: {problem}")
    result.answers_error = "; ".join(problems) or None
    keys, ban_keys, kill_keys = combine(files)
    if not files:
        return None, None, None
    result.answers_listed = listed_rows(files)
    result.checks = compare(result.maps, result.source, keys, ban_keys, kill_keys, result.kills_note,
                            result.answers_listed)
    text = checks_text(result.checks)
    log("Gabarito:\n  " + text.replace("\n", "\n  "))
    # (o link de uma planilha do Google não vai para o arquivo: só o fim do código dela)
    listed = "".join(f"Planilha de gabarito: {answer_name(f.path) if is_sheet_link(f.path) else f.path} "
                     f"({f.kind}{'; ' + f.note if f.note else ''})\n" for f in files)
    try:
        (result.out_dir / "gabarito.txt").write_text(f"Vídeo: {result.source.title}\n{listed}\n{text}\n",
                                                     encoding="utf-8")
        with open(result.out_dir / "resultado.txt", "a", encoding="utf-8") as fh:
            fh.write(f"\nGabarito:\n{text}\n")
    except OSError:
        pass
    return keys, ban_keys, kill_keys


def finish_video(result: JobResult, settings: JobSettings, answers=None, *, log=print) -> None:
    """Depois da análise: confere com os gabaritos (se houver) e atualiza as planilhas.

    A planilha do vídeo ganha as colunas Gabarito (ACERTOU/ERROU por round),
    Gabarito placar (o placar final do mapa contra o RESULT da planilha) e
    Gabarito bans (ACERTOU/ERROU do mapa, bans errados em vermelho); as outras
    colunas ficam como a análise deixou. A planilha geral é refeita."""
    keys, ban_keys, kill_keys = check_answers(result, answers, log=log)
    if result.checks and result.maps:
        if not save_video_sheet(result.maps, result.out_dir, result.source, result.checks,
                                alerts=result.alerts, veredito=result.veredito, same_run=True):
            log(f"Planilha do vídeo sem a coluna Gabarito ({SHEET_FILE} aberta no Excel?).")
    # Planilha geral, por data: a do conjunto e a de todos os resultados.
    for folder in dict.fromkeys([settings.output_dir, settings.results_root or settings.output_dir]):
        if folder.is_dir() and write_combined_sheet(folder, keys, ban_keys, kill_keys,
                                                    result.answers_listed) is None:
            log(f"Planilha geral não atualizada ({folder / COMBINED_SHEET_FILE} aberta no Excel?).")
    # A folha final da rodada, com as perguntas de todas as lives do conjunto numa lista só.
    folha.gravar_video(result)
    try:
        pagina = folha.refazer(settings.output_dir)
        if pagina is not None:
            log(f"Folha final da rodada: {pagina}")
    except Exception as erro:  # noqa: BLE001 - a análise e as planilhas já estão gravadas
        avisos.warn(result.out_dir, f"não consegui refazer a {folha.ARQUIVO}", erro)


# Extensões de vídeo/pedaços que o yt-dlp deixa na pasta de vídeos.
_VIDEO_LEFTOVERS = ("*.mp4", "*.webm", "*.mkv", "*.part", "*.ytdl", "*.part-Frag*", "*.temp.*")


def cleanup_videos(folder: Path | None = None, *, older_than_s: float = 6 * 3600) -> int:
    """Apaga vídeos baixados que sobraram de análises anteriores (que deram erro
    ou foram fechadas no meio). Só mexe na pasta de vídeos do próprio programa.
    Devolve quantos bytes liberou."""
    import time

    folder = folder or default_videos_dir()
    if not folder.is_dir():
        return 0
    freed, now = 0, time.time()
    for pattern in _VIDEO_LEFTOVERS:
        for item in folder.glob(pattern):
            try:
                stat = item.stat()
                if item.is_file() and now - stat.st_mtime >= older_than_s:
                    item.unlink()
                    freed += stat.st_size
            except OSError:
                pass
    return freed


def firefox_has_login() -> bool:
    """Há um perfil do Firefox com cookies (de onde o yt-dlp consegue ler o login do YouTube)?"""
    candidates = [Path(os.environ.get("APPDATA") or "") / "Mozilla" / "Firefox" / "Profiles",
                  Path.home() / ".mozilla" / "firefox",
                  Path.home() / "Library" / "Application Support" / "Firefox" / "Profiles"]
    return any(base.is_dir() and any(base.glob("*/cookies.sqlite")) for base in candidates)


def browser_has_profile(name: str) -> bool:
    """Há uma pasta de perfil desse navegador (Chrome, Edge, Brave, Opera)? Sem ela o login nem é tentado."""
    local = Path(os.environ.get("LOCALAPPDATA") or "")
    roaming = Path(os.environ.get("APPDATA") or "")
    home = Path.home()
    candidates = {
        "chrome": [local / "Google" / "Chrome" / "User Data", home / ".config" / "google-chrome"],
        "edge": [local / "Microsoft" / "Edge" / "User Data", home / ".config" / "microsoft-edge"],
        "brave": [local / "BraveSoftware" / "Brave-Browser" / "User Data", home / ".config" / "BraveSoftware"],
        "opera": [roaming / "Opera Software" / "Opera Stable", home / ".config" / "opera"],
    }.get(name, [])
    return any(str(base) not in ("", ".") and base.is_dir() for base in candidates)


def default_cookies_file() -> Path:
    """Onde o cookies.txt é procurado sozinho: Documentos\\R6 Rounds\\cookies.txt (ao lado de "resultados")."""
    return default_output_dir().resolve().parent / "cookies.txt"


# Login automático (a janela, desde a 0.17.40, pedido do analista): sem a opção "Vídeo privado?", o
# download tenta um jeito depois do outro até um funcionar. O que funcionou vai primeiro no próximo vídeo
# (e a janela guarda para a próxima vez).
AUTO_LOGIN = "auto"
LOGIN_LABELS = {
    "sem login": "sem login", "firefox": "o login do Firefox", "cookies.txt": "o arquivo cookies.txt",
    "chrome": "o login do Chrome", "edge": "o login do Edge", "brave": "o login do Brave",
    "opera": "o login do Opera",
}
OTHER_BROWSERS = ("chrome", "edge", "brave", "opera")
remembered_login: str | None = None


def login_attempts(settings: JobSettings) -> list[tuple[str, str | None, str | None]]:
    """(nome, cookies, navegador) de cada jeito de baixar, na ordem: o último que funcionou, depois sem login,
    Firefox, cookies.txt, Chrome, Edge, Brave e Opera (só os que existem neste PC)."""
    out: list[tuple[str, str | None, str | None]] = [("sem login", None, None)]
    if firefox_has_login():
        out.append(("firefox", None, "firefox"))
    for path in (settings.cookies, default_cookies_file()):
        if path and Path(path).is_file():
            out.append(("cookies.txt", str(path), None))
            break
    out += [(name, None, name) for name in OTHER_BROWSERS if browser_has_profile(name)]
    out.sort(key=lambda attempt: attempt[0] != remembered_login)       # estável: o resto fica na ordem
    return out


def _cookies_unreadable(exc: BaseException) -> bool:
    """O login desse jeito não serve (o navegador não deixou ler, não tem perfil, o arquivo não vale)."""
    return _browser_login_failed(exc) or "cookie" in str(exc).lower()


def _needs_login(exc: BaseException) -> bool:
    low = str(exc).lower()
    return any(k in low for k in ("sign in to confirm", "not a bot", "private video", "this video is private",
                                  "login required", "members-only"))


def _browser_login_failed(exc: BaseException) -> bool:
    low = str(exc).lower()
    return "cookie" in low and any(k in low for k in ("decrypt", "could not copy", "dpapi", "permission",
                                                      "7271", "10927", "app-bound"))


KILLS_HEIGHT = 1080      # a leitura dos kills precisa da live em 1080p


def download_height(settings: JobSettings) -> int:
    """Qualidade do download: a escolhida, ou 1080 se os kills foram pedidos
    (em 720 o texto do kill feed fica pequeno demais para ler)."""
    options = settings.options
    if options is not None and getattr(options, "kills", False):
        return max(settings.max_height, KILLS_HEIGHT)
    return settings.max_height


def _download(item: str, settings: JobSettings, log):
    height = download_height(settings)

    def fast_then_simple(update: bool, cookies: str | None, browser: str | None):
        try:
            return download(item, settings.videos_dir, cookies=cookies, browser=browser,
                            max_height=height, log=log, update=update)
        except Exception as exc:
            if _needs_login(exc) or _cookies_unreadable(exc):
                raise
            # O download rápido (em pedaços, vários ao mesmo tempo) falhou por outro
            # motivo (ex.: um pedaço que o YouTube não entregou): tenta do jeito simples
            # antes de desistir.
            log(f"O download rápido falhou ({exc}); tentando o download simples...")
            return download(item, settings.videos_dir, cookies=cookies, browser=browser,
                            max_height=height, log=log, update=False, fast=False)

    if settings.browser == AUTO_LOGIN:
        return _download_auto(item, settings, log, fast_then_simple)
    try:
        return fast_then_simple(settings.update_ytdlp, settings.cookies, settings.browser)
    except Exception as exc:
        # O YouTube pediu login (às vezes até em vídeo não listado) ou o navegador
        # escolhido não deixou ler o login (Chrome/Edge no Windows): tenta o Firefox,
        # também primeiro o rápido e depois o simples (antes o Firefox só tentava o
        # rápido: na M80 6/15 um pedaço faltando terminava a análise aí).
        if (settings.cookies or (settings.browser or "") == "firefox"
                or not (_needs_login(exc) or _browser_login_failed(exc)) or not firefox_has_login()):
            raise
        log("O YouTube pediu login (ou não deu para ler o login do navegador escolhido): "
            "tentando com o login do Firefox...")
        return fast_then_simple(False, None, "firefox")


def _download_auto(item: str, settings: JobSettings, log, fast_then_simple):
    """Login automático: cada jeito de ``login_attempts`` até um baixar. Só passa para o próximo quando o
    YouTube pede login ou o login daquele jeito não pôde ser lido; outro erro (pedaço que faltou, vídeo
    indisponível) vai direto para a tela, como antes."""
    global remembered_login
    attempts = login_attempts(settings)
    last: Exception | None = None
    asked: Exception | None = None          # o "YouTube pediu login" diz mais que "não deu para ler o Chrome"
    for i, (name, cookies, browser) in enumerate(attempts):
        if i:
            log(f"Tentando com {LOGIN_LABELS[name]}...")
        try:
            source = fast_then_simple(settings.update_ytdlp and i == 0, cookies, browser)
        except Exception as exc:
            if not (_needs_login(exc) or _cookies_unreadable(exc)):
                raise
            last = exc
            if _needs_login(exc) and asked is None:
                asked = exc
            reason = "o YouTube pediu login" if _needs_login(exc) else "não deu para ler o login"
            log(f"Download {'sem login' if name == 'sem login' else 'com ' + LOGIN_LABELS[name]}: {reason}.")
            continue
        if i or remembered_login != name:
            log(f"Baixado {'sem login' if name == 'sem login' else 'com ' + LOGIN_LABELS[name]}.")
        remembered_login = name
        return source
    raise asked or last or RuntimeError("Nenhum jeito de baixar o vídeo funcionou.")


@dataclass
class Fetched:
    """Vídeo pronto para analisar (baixado ou arquivo local)."""

    item: str
    source: VideoSource
    download_s: float | None = None   # quanto tempo levou o download (None: arquivo local)


def fetch_video(item: str, settings: JobSettings, *, log=print) -> Fetched:
    """Primeira etapa: baixa o vídeo (ou confere o arquivo local)."""
    import time

    item = item.strip().strip('"')
    if is_url(item):
        log(f"Baixando {item} ...")
        t0 = time.time()
        source = _download(item, settings, log)
        return Fetched(item, source, time.time() - t0)
    path = Path(item)
    if not path.exists():
        raise FileNotFoundError(f"Arquivo não encontrado: {path}")
    return Fetched(item, VideoSource(path=path, title=path.stem))


def analyze_video(fetched: Fetched, reader, settings: JobSettings, *, log=print, on_progress=None) -> JobResult:
    """Segunda etapa: analisa e grava os arquivos (e apaga o vídeo baixado, se pedido)."""
    from .video import VideoReadError

    source = fetched.source
    try:
        stats = ScanStats()
        try:
            maps = scan(source, reader, settings.options, log=log, on_progress=on_progress, stats=stats)
        except VideoReadError:
            # arquivo baixado incompleto ou corrompido: apaga, para a próxima análise baixar de novo
            # (o yt-dlp reaproveitaria o mesmo arquivo)
            if is_url(fetched.item):
                try:
                    source.path.unlink()
                except OSError:
                    pass
            raise
        folder = safe_name(source.title) + (f"_{source.video_id}" if source.video_id else "")
        # round de resultado fixado pelo analista para esta live (video.ROUND_FIXES): com a
        # análise pronta, antes de gravar os arquivos e de conferir com os gabaritos. E o primeiro duelo que não
        # aparece no vídeo (video.OPENING_FIXES), as kills (video.KILL_FIXES) e quem plantou ou desativou
        # (video.OBJECTIVE_FIXES)
        for fix in (apply_round_fixes, apply_opening_fixes, apply_kill_fixes, apply_objective_fixes):
            for match, ev in fix(maps, folder):          # (um de cada vez: um round pode ter mais de um)
                log(f"{map_title(match)}, round {ev.round_no}: {ev.notes[-1]}")
        for match, note in apply_ban_fixes(maps, folder):      # (e os bans: video.BAN_FIXES)
            log(f"{map_title(match)}: {note}")
        # a conferência do que foi lido (0.17.62), depois de tudo e antes de gravar: só marca, não muda nada dos rounds
        falhas: list[str] = []
        alerts = conferencia.conferir(maps, source, kills_note=stats.kills_note, log=log, falhas=falhas)
        # ... e o veredito (0.17.66): "pode enviar" ou os rounds para olhar antes
        found = veredito.dar(maps, source, alerts, falhas)
        # a IA grátis do Google (0.17.66) só olha depois, com os arquivos já gravados: até lá fica escrito que ela não conferiu
        ia = ia_feed.cliente_deste_pc() if maps else None
        before = alerts, found
        if maps:
            alerts, found = ia_feed.juntar(alerts, found, [], ia_feed.ANDANDO if ia is not None else ia_feed.SEM_CHAVE,
                                           avisar=ia is not None)
        # no conjunto, a subpasta da vez (de 4 em 4 vídeos, na ordem em que ficam prontos)
        out_dir = settings.parts.place(folder) if settings.parts is not None else settings.output_dir / folder
        folha.esquecer(out_dir)
        try:
            out = write_outputs(source, maps, out_dir,
                                timing=timing_text(stats, fetched.download_s), readings=stats.readings, alerts=alerts,
                                veredito=found)
        except BaseException:
            if settings.parts is not None:
                settings.parts.forget(out_dir)
            raise
        # (planilha geral: em finish_video, depois da conferência com o gabarito)
    finally:
        # Apaga o vídeo baixado também se a análise der erro (não fica sobrando no PC).
        discard_video(fetched, settings)
    if ia is not None:
        # (nenhuma célula muda: os arquivos são gravados de novo com os mesmos rounds, só com os alertas e o veredito dela)
        if on_progress is not None:
            on_progress(99.0, "ia")
        alerts, found = ia_feed.da_live(out, maps, source, *before, ia, log=log)
        try:
            write_outputs(source, maps, out, timing=timing_text(stats, fetched.download_s), alerts=alerts, veredito=found,
                          same_run=True)
        except Exception:  # noqa: BLE001 - a primeira gravação está lá, inteira
            log("IA do Google: não consegui gravar os alertas dela na pasta do vídeo (arquivo aberto?).")
    return JobResult(source, maps, out, kills_note=stats.kills_note, alerts=alerts, veredito=found)


def discard_video(fetched: Fetched, settings: JobSettings) -> None:
    if settings.delete_video and is_url(fetched.item):
        try:
            fetched.source.path.unlink()
        except OSError:
            pass


def analysis_workers(cpus: int | None = None) -> int:
    """Quantos vídeos analisar ao mesmo tempo.

    Cada análise sozinha deixa boa parte do processador parada (o OCR usa 2
    núcleos e espera pelo vídeo; o ffmpeg decodifica em paralelo). Com 6 núcleos
    ou mais, duas análises juntas terminam a fila bem antes. Cada vídeo é
    analisado do mesmo jeito: o resultado não muda. No modo leve, um por vez.
    """
    from . import effort

    if effort.light():
        return 1
    cpus = cpus if cpus is not None else (os.cpu_count() or 2)
    return 2 if cpus >= 6 else 1


def run_queue(next_job, fetch, analyze, on_error, *, workers: int = 1) -> None:
    """Roda a fila: um download por vez e até ``workers`` análises ao mesmo tempo.

    ``next_job()`` dá o próximo item (None = acabou), ``fetch(job)`` baixa,
    ``analyze(job, fetched, worker)`` analisa (``worker`` = 0, 1...: cada
    análise usa o seu leitor de OCR) e ``on_error(job, exc)`` recebe o erro de
    um vídeo (a fila segue). O download do próximo começa enquanto os outros
    são analisados, mas no máximo um vídeo fica baixado esperando: no disco
    ficam no máximo ``workers + 1`` vídeos.
    """
    import queue
    import threading

    workers = max(1, workers)
    ready: queue.Queue = queue.Queue()
    slots = threading.Semaphore(workers + 1)

    def analysis(worker: int) -> None:
        while True:
            item = ready.get()
            if item is None:
                return
            job, fetched = item
            try:
                analyze(job, fetched, worker)
            except BaseException as exc:  # noqa: BLE001 - um vídeo com erro não para a fila
                on_error(job, exc)
            finally:
                slots.release()

    threads = [threading.Thread(target=analysis, args=(i,), daemon=True, name=f"r6rounds-analise-{i + 1}")
               for i in range(workers)]
    for thread in threads:
        thread.start()
    try:
        while True:
            slots.acquire()
            job = next_job()
            if job is None:
                slots.release()
                break
            try:
                fetched = fetch(job)
            except BaseException as exc:  # noqa: BLE001
                on_error(job, exc)
                slots.release()
                continue
            ready.put((job, fetched))
    finally:
        for _ in threads:
            ready.put(None)
        for thread in threads:
            thread.join()


def run_job(item: str, reader, settings: JobSettings, *, log=print, on_progress=None) -> JobResult:
    return analyze_video(fetch_video(item, settings, log=log), reader, settings, log=log, on_progress=on_progress)


def explain_error(exc: BaseException) -> str:
    """Mensagem em português, com a dica do que fazer, para os erros mais comuns."""
    text = str(exc)
    low = text.lower()
    firefox_tip = ("O programa tenta sozinho: sem login, com o login do Firefox, com o arquivo cookies.txt "
                   "(Documentos\\R6 Rounds\\cookies.txt) e com o Chrome, o Edge, o Brave e o Opera. Entre no "
                   "YouTube no Firefox (com a conta que vê o vídeo) e analise de novo; outra opção é exportar o "
                   "cookies.txt (veja o README).")
    if _browser_login_failed(exc):
        return ("Não consegui ler o login desse navegador: no Windows o Chrome e o Edge não deixam "
                "outros programas lerem o login do YouTube (nem com o navegador fechado, nas versões "
                "novas).\n\n" + firefox_tip)
    if "sign in to confirm" in low or "not a bot" in low:
        return ("O YouTube pediu login para liberar o download (isso acontece até com vídeo não listado). "
                + firefox_tip)
    if "private video" in low or "members-only" in low or "this video is private" in low:
        return "Vídeo privado: o YouTube precisa do login da conta que tem acesso. " + firefox_tip
    if ("fragment" in low and "not found" in low) or "veio incompleto" in low:
        return ("O YouTube não entregou o vídeo inteiro (faltou um pedaço mesmo tentando de novo, "
                f"no download rápido e no simples). Tente de novo em alguns minutos.\n({text})")
    if "unable to download" in low or "http error 403" in low:
        return f"O YouTube recusou o download. Tente de novo em alguns minutos.\n({text})"
    if "is not a valid url" in low or "unsupported url" in low:
        return "Esse link não parece ser de um vídeo do YouTube."
    return text
