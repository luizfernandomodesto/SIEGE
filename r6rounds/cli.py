"""Linha de comando: python -m r6rounds LINK_OU_ARQUIVO [...]"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .video import VideoSource, download, is_url, parse_time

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
"""


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="python -m r6rounds",
        description=DESCRIPTION,
        epilog=EXAMPLES,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("videos", nargs="*", help="links do YouTube ou caminhos de arquivos de vídeo")
    g = p.add_argument_group("acesso a vídeos privados")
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
    g.add_argument("--fps", type=float, default=2.0, help="quadros analisados por segundo (padrão: 2)")
    g.add_argument("--sem-reanalise", action="store_true",
                   help="não reanalisa trechos onde faltou algum round na sequência")
    g = p.add_argument_group("arquivos")
    g.add_argument("--qualidade", type=int, default=720, metavar="ALTURA",
                   help="altura máxima do vídeo baixado (padrão: 720; use 1080 se a leitura falhar)")
    g.add_argument("--saida", default="resultados", metavar="PASTA", help="pasta dos resultados")
    g.add_argument("--pasta-videos", default="videos", metavar="PASTA", help="onde guardar os vídeos baixados")
    g.add_argument("--apagar-video", action="store_true", help="apaga o vídeo baixado depois de analisar")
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
    if is_url(link) and not (args.navegador or args.cookies):
        nav = _ask("Vídeo privado? Digite o navegador onde você está logado no YouTube "
                   "(firefox/chrome/edge) ou só Enter se for público/não listado: ")
        args.navegador = nav or None
    ini = _ask("Começar em (ex. 53:00) ou Enter para o vídeo todo: ")
    args.inicio = ini or None
    if ini:
        args.fim = _ask("Terminar em (ex. 1:40:00) ou Enter para ir até o fim: ") or None


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    interactive_mode = not args.videos
    if interactive_mode:
        interactive(args)

    # Imports pesados só depois de validar os argumentos.
    from .analyze import Options, scan
    from .banner import BannerReader
    from .report import safe_name, summary_text, write_outputs

    opts = Options(
        fps=args.fps,
        start=parse_time(args.inicio),
        end=parse_time(args.fim),
        area=args.area,
        rescan=not args.sem_reanalise,
        read_scores=not args.sem_placar,
    )
    print("Carregando o OCR...")
    reader = BannerReader()
    status = 0
    for item in args.videos:
        item = item.strip().strip('"')
        try:
            if is_url(item):
                print(f"\nBaixando {item} ...")
                source = download(
                    item, Path(args.pasta_videos),
                    cookies=args.cookies, browser=args.navegador, max_height=args.qualidade,
                )
            else:
                path = Path(item)
                if not path.exists():
                    raise SystemExit(f"Arquivo não encontrado: {path}")
                source = VideoSource(path=path, title=path.stem)
            maps = scan(source, reader, opts)
            folder = safe_name(source.title) + (f"_{source.video_id}" if source.video_id else "")
            out = write_outputs(source, maps, Path(args.saida) / folder)
            print("\n" + "=" * 60)
            print(summary_text(source, maps))
            print("=" * 60)
            print(f"Arquivos salvos em: {out.resolve()}")
            print("  mapaN.txt     -> uma letra por linha, pronto para colar na planilha")
            print("  relatorio.html -> imagem de cada banner + link para o momento no vídeo")
            if args.apagar_video and is_url(item):
                source.path.unlink(missing_ok=True)
        except KeyboardInterrupt:
            print("\nInterrompido.")
            return 130
        except SystemExit as exc:
            print(f"\nERRO: {exc}", file=sys.stderr)
            status = 1
        except Exception as exc:  # yt-dlp e afins
            print(f"\nERRO ao processar {item}: {exc}", file=sys.stderr)
            if "Sign in" in str(exc) or "Private video" in str(exc) or "private" in str(exc).lower():
                print("Dica: para vídeo privado use --navegador firefox (ou chrome/edge) "
                      "ou --cookies cookies.txt. Veja o README.", file=sys.stderr)
            status = 1
    if interactive_mode:
        _ask("\nPressione Enter para fechar.")
    return status


if __name__ == "__main__":
    sys.exit(main())
