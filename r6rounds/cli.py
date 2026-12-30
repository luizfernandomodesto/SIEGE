"""Linha de comando: python -m r6rounds LINK_OU_ARQUIVO [...]"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .video import parse_time

DESCRIPTION = """\
Lê VODs de Rainbow Six Siege (YouTube ou arquivo local) e diz quais rounds o
time ganhou (W) ou perdeu (L). Funciona com a live da grade do Discord (até 5
telas, várias partidas no mesmo vídeo) ou com o vídeo de um POV só: acha as
telas sozinho, lê o banner "YOUR TEAM WON/LOST ROUND N" em cada uma e confere
com o placar que aparece entre os rounds.
"""

EXAMPLES = """\
exemplos:
  python -m r6rounds "https://www.youtube.com/live/-dLtCbLEPeI"
  python -m r6rounds LINK --navegador firefox          (vídeo privado)
  python -m r6rounds LINK --cookies cookies.txt        (vídeo privado)
  python -m r6rounds LINK --inicio 53:00 --fim 1:40:00
  python -m r6rounds partida.mp4
  python -m r6rounds --relogio-das-kills resultados\\junho      (lives já rodadas)
"""


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="python -m r6rounds",
        description=DESCRIPTION,
        epilog=EXAMPLES,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("videos", nargs="*",
                   help="links do YouTube, caminhos de arquivos de vídeo ou uma planilha (.xlsx, .csv, .txt, "
                        ".ods) com um link por linha; o mesmo vídeo repetido é analisado uma vez só")
    g = p.add_argument_group("acesso a vídeos privados",
                             "sem nenhum dos dois, tenta sozinho: sem login, Firefox, cookies.txt "
                             "(Documentos\\R6 Rounds\\cookies.txt), Chrome, Edge, Brave e Opera")
    g.add_argument("--navegador", metavar="NOME",
                   help="usa o login do YouTube desse navegador: firefox, chrome, edge, brave, opera... "
                        "(perfil: 'chrome:Profile 1')")
    g.add_argument("--cookies", metavar="ARQUIVO", help="arquivo cookies.txt exportado do navegador")
    g = p.add_argument_group("análise")
    g.add_argument("--inicio", metavar="TEMPO", help="começa neste ponto do vídeo (ex.: 53:20 ou 1:02:00)")
    g.add_argument("--fim", metavar="TEMPO", help="termina neste ponto do vídeo")
    g.add_argument("--area", metavar="X,Y,L,A",
                   help="analisa só este retângulo (desliga a detecção automática das telas), em frações "
                        "(ex.: 0,0,0.5,0.5 = quarto superior esquerdo) ou em pixels")
    g.add_argument("--sem-placar", action="store_true", help="não lê o placar entre os rounds (mais rápido)")
    g.add_argument("--max-rounds", type=int, default=12, metavar="N",
                   help="máximo de rounds por partida (padrão: 12)")
    g.add_argument("--decodificar-tudo", action="store_true",
                   help="decodifica todos os quadros do vídeo (mais lento; por padrão, quando o vídeo "
                        "tem quadro-chave a cada ~2 s, só esses são decodificados)")
    g.add_argument("--fps", type=float, default=2.0, help="quadros analisados por segundo (padrão: 2)")
    g.add_argument("--conjunto", metavar="NOME",
                   help="nome do conjunto: os resultados vão para <pasta de resultados>/NOME (nome repetido não "
                        "é aceito)")
    g.add_argument("--gabarito", metavar="PLANILHA", action="append",
                   help="planilha de gabarito (pode repetir, uma por vez): de W/L (Team Name | Round Number | Mapa | "
                        "W OR L | Date) ou de bans (DAY | TEAM | MAP | 12 bans: nossos DEF, deles ATK, nossos ATK, "
                        "deles DEF; com a coluna RESULT, confere também o placar final do mapa) ou de kills; o tipo "
                        "é reconhecido pelos títulos. Pode ser o link de uma "
                        "planilha do Google Sheets compartilhada por link (\"Qualquer pessoa com o link\"): é "
                        "baixada a cada vídeo. Depois de cada vídeo, confere e mostra ACERTOU/ERROU (não é usada "
                        "na análise)")
    g.add_argument("--sem-lobby", action="store_true",
                   help="não procura a tela de lobby (remake e partida nova decididos só pela numeração dos rounds)")
    g.add_argument("--sem-reanalise", action="store_true",
                   help="não reanalisa trechos onde faltou algum round na sequência")
    g.add_argument("--sem-bans", action="store_true",
                   help="não lê os operadores banidos (ícones do HUD na escolha de operador)")
    g.add_argument("--kills", action="store_true",
                   help="lê os kills e as mortes do nosso time em cada round pelo kill feed (baixa em 1080: "
                        "em 720 o texto do feed fica pequeno demais)")
    g = p.add_argument_group("arquivos")
    g.add_argument("--qualidade", type=int, default=720, metavar="ALTURA",
                   help="altura máxima do vídeo baixado (padrão: 720; use 1080 se a leitura falhar)")
    g.add_argument("--saida", default="resultados", metavar="PASTA", help="pasta dos resultados")
    g.add_argument("--pasta-videos", default="videos", metavar="PASTA", help="onde guardar os vídeos baixados")
    g.add_argument("--apagar-video", action="store_true", help="apaga o vídeo baixado depois de analisar")
    g.add_argument("--relogio-das-kills", metavar="PASTA",
                   help="não analisa vídeo nenhum: faz a relogio_das_kills.xlsx de um conjunto já rodado, com o que o "
                        "relógio do round marcava em cada kill e em cada morte nossa (nas lives antigas, lido da "
                        "caixa-preta)")
    g.add_argument("--conferir-com-ia", metavar="PASTA",
                   help="não analisa vídeo nenhum: a IA grátis do Google lê o kill feed das lives já rodadas dessa pasta, e as "
                        "diferenças viram alertas nelas (com a chave guardada pela janela, na aba Alertas)")
    return p


def _ask(prompt: str) -> str:
    try:
        return input(prompt).strip()
    except EOFError:
        return ""


def interactive(args: argparse.Namespace) -> None:
    print("R6 Rounds - resultado de cada round a partir do VOD\n")
    link = _ask("Cole o link do vídeo do YouTube (ou caminho do arquivo): ").strip('"')
    if not link:
        raise SystemExit("Nenhum vídeo informado.")
    args.videos = [link]
    # (sem a pergunta "Vídeo privado?" desde a 0.17.40: o login é tentado sozinho)
    ini = _ask("Começar em (ex. 53:00) ou Enter para o vídeo todo: ")
    args.inicio = ini or None
    if ini:
        args.fim = _ask("Terminar em (ex. 1:40:00) ou Enter para ir até o fim: ") or None


SPREADSHEETS = (".xlsx", ".xlsm", ".csv", ".tsv", ".txt", ".ods", ".xls")


def expand_inputs(items: list[str]) -> list[str]:
    """Troca cada planilha pelos links dela e tira os vídeos repetidos (mesmo ID do YouTube)."""
    from .links import read_links, remove_duplicates

    out: list[str] = []
    for item in items:
        path = Path(item.strip().strip('"'))
        if path.suffix.lower() in SPREADSHEETS and path.is_file():
            links = read_links(path)
            print(f"Planilha {path.name}: {len(links)} link(s).")
            out += links
        else:
            out.append(item)
    unique, repeated = remove_duplicates(out)
    if repeated:
        print(f"{len(repeated)} link(s) repetido(s) ignorado(s) (mesmo vídeo, outro horário).")
    return unique


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.relogio_das_kills:
        return clock_sheet(args.relogio_das_kills)
    if args.conferir_com_ia:
        return ask_ai(args.conferir_com_ia)
    interactive_mode = not args.videos
    if interactive_mode:
        interactive(args)

    # Imports pesados só depois de validar os argumentos.
    from .analyze import Options
    from .banner import BannerReader
    from .job import AUTO_LOGIN, JobSettings, set_name_problem
    from .power import stay_awake

    output_dir = Path(args.saida)
    if args.conjunto:
        problem = set_name_problem(args.conjunto, output_dir)
        if problem:
            print(f"ERRO: {problem}", file=sys.stderr)
            return 2
        output_dir = output_dir / args.conjunto.strip()
        output_dir.mkdir(parents=True, exist_ok=True)
    settings = JobSettings(
        cookies=args.cookies,
        browser=args.navegador or (None if args.cookies else AUTO_LOGIN),
        max_height=args.qualidade,
        output_dir=output_dir,
        results_root=Path(args.saida),
        videos_dir=Path(args.pasta_videos),
        delete_video=args.apagar_video,
        options=Options(
            fps=args.fps,
            start=parse_time(args.inicio),
            end=parse_time(args.fim),
            area=args.area,
            rescan=not args.sem_reanalise,
            read_scores=not args.sem_placar,
            max_rounds=args.max_rounds,
            decode="full" if args.decodificar_tudo else "auto",
            lobby=not args.sem_lobby,
            bans=not args.sem_bans,
            kills=args.kills,
        ),
    )
    videos = expand_inputs(args.videos)
    print("Carregando o OCR...")
    reader = BannerReader()
    with stay_awake(print):
        status = _run_all(videos, reader, settings, args)
    if interactive_mode:
        _ask("\nPressione Enter para fechar.")
    return status


def clock_sheet(folder: str) -> int:
    """A planilha "Relógio das kills" de um conjunto já rodado (o botão da janela)."""
    import re

    from .relogio_lives import make

    if not Path(folder).is_dir():
        print(f"ERRO: pasta não encontrada: {folder}", file=sys.stderr)
        return 2
    said = ""

    def say(text: str, done: float) -> None:
        nonlocal said
        text = re.sub(r", \d+%$", "", text)                        # (uma linha por live, e não uma por quadro)
        if text != said:
            said = text
            print(f"[{100 * done:3.0f}%] {text}", flush=True)

    try:
        result = make(folder, say)
    except KeyboardInterrupt:
        print("\nInterrompido.")
        return 130
    print("\n" + result.text())
    return 0 if result.saved else 1


def ask_ai(folder: str) -> int:
    """A IA grátis do Google nas lives já rodadas de uma pasta (o botão "Conferir uma pasta..." da janela)."""
    from .ia_feed import cliente_deste_pc, de_uma_pasta
    from .oficial_envio import folder_sheets

    client = cliente_deste_pc()
    if client is None:
        print("ERRO: não há chave do Google neste PC: cole na janela do programa, embaixo da aba Alertas.", file=sys.stderr)
        return 2
    folders = [sheet.parent for sheet in folder_sheets(folder)]
    for place in folders:
        print(f"\n{place.name}")
        de_uma_pasta(place, client)
    return 0 if folders else 2


def _run_all(videos, reader, settings, args) -> int:
    from .job import explain_error, finish_video, run_job
    from .report import summary_text

    status = 0
    for item in videos:
        try:
            result = run_job(item, reader, settings)
        except KeyboardInterrupt:
            print("\nInterrompido.")
            return 130
        except (Exception, SystemExit) as exc:  # yt-dlp, arquivo inexistente, vídeo ilegível...
            print(f"\nERRO ao processar {item}: {explain_error(exc)}", file=sys.stderr)
            status = 1
            continue
        finish_video(result, settings, args.gabarito, log=print)   # depois da análise; não interfere nela
        print("\n" + "=" * 60)
        print(summary_text(result.source, result.maps))
        print("=" * 60)
        print(f"Arquivos salvos em: {result.out_dir.resolve()}")
        print("  mapaN.txt      -> uma letra por linha, pronto para colar na planilha")
        print("  relatorio.html -> imagem de cada banner, placar e link para o momento no vídeo")
    return status


if __name__ == "__main__":
    sys.exit(main())
