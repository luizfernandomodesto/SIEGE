"""Coloca uma live conferida pelo analista nos testes (tests/lives_reais).

    python tests/add_live.py <zip ou pasta do vídeo> <nome do caso> [--certo Mapa=WLWL...]
                             [--fora-do-vod Mapa=1,2] [--mapa-falso 3] [--sem-leitura Mapa=12:W]
                             [--video <id do YouTube>]

Zip de uma subpasta do conjunto (``junho_parte_1``, até 4 vídeos): ``--video`` diz qual vídeo.

O resultado esperado é o que a execução deu (``rounds.csv``): use quando o
analista disser que a live ficou perfeita. Se algum mapa saiu errado, passe o
certo com ``--certo Lair=WWWLWWWWLWLL`` (o teste falha até o programa acertar; o nome do mapa
pode ser o da planilha: ``Labs``, ``Club``...);
round marcado NOT IN THE VOD sem estar (ou o contrário): ``--fora-do-vod Bank=`` (lista
dos rounds certos, vazia = nenhum). Mapa que não existiu (o número dele no
``rounds.csv``): ``--mapa-falso 3``. Round que a análise não leu e que nenhuma
montagem das leituras consegue dar (o banner não está nas leituras):
``--sem-leitura Kafe=12:W`` (fica anotado no caso; o teste cobra o resto do mapa).

- Com ``leituras.json.gz`` (análises da 0.13.1 em diante): grava
  ``<nome>.json.gz`` com as leituras reais e o resultado conferido.
- Sem ele (versões antigas): grava ``<nome>.csv`` (o ``rounds.csv``, sem o link),
  que o teste remonta a partir dos banners e placares de cada round.

O que vale é o resultado (mapa e W/L de cada round): a forma de detectar pode
mudar, o resultado das lives conferidas não.

Round de resultado fixado pelo analista para a live (``video.ROUND_FIXES``, ex.: Shopify 6/4,
Bank, round 12): o caso guarda a letra que o vídeo mostra, a que a análise das leituras dá; a
troca pela letra fixada é feita depois da análise e tem os seus próprios testes.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import re
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))     # "python tests/add_live.py" acha o r6rounds
from r6rounds.answers import canonical_map  # noqa: E402
from r6rounds.report import FIXED_NOTE  # noqa: E402

CASES = Path(__file__).parent / "lives_reais"
CSV_COLUMNS = ["mapa", "nome_mapa", "round", "resultado", "placar_apos", "placar_confirmou", "segundos",
               "como_decidiu", "telas_concordam", "confianca", "linha_principal_lida", "observacoes"]


def _files(source: Path, video: str | None = None) -> dict[str, bytes]:
    """rounds.csv e leituras.json.gz da pasta do vídeo (ou do zip dela), sem extrair nada.

    Zip ou pasta com mais de um vídeo (a subpasta de um conjunto, ``junho_parte_1``, desde a
    0.17.16): ``video`` (um pedaço do nome da pasta do vídeo, ex.: o id do YouTube) diz qual."""
    wanted = ("rounds.csv", "leituras.json.gz")
    by_folder: dict[str, dict[str, object]] = {}      # pasta do vídeo -> arquivo -> como ler
    zf = None
    if source.is_dir():
        for name in wanted:
            for hit in sorted(source.rglob(name)):
                folder = hit.parent.relative_to(source).as_posix()
                by_folder.setdefault(folder, {}).setdefault(name, hit.read_bytes)
    else:
        zf = zipfile.ZipFile(source)
        for info in zf.infolist():
            folder, _, base = info.filename.rpartition("/")
            if base in wanted:
                by_folder.setdefault(folder, {}).setdefault(base, lambda info=info: zf.read(info))

    def label(folder: str) -> str:
        # o nome da pasta do vídeo, também quando a fonte é a própria pasta (".") ou o zip dela ("")
        return (source.resolve() / folder).as_posix() if zf is None else f"{source.stem}/{folder}"

    try:
        found = sorted(folder for folder, files in by_folder.items() if "rounds.csv" in files)
        if not found:
            sys.exit(f"rounds.csv não encontrado em {source}")
        videos = [folder for folder in found if not video or video.casefold() in label(folder).casefold()]
        listed = "\n  " + "\n  ".join(label(folder) for folder in (videos or found))
        if not videos:
            sys.exit(f"nenhum dos {len(found)} vídeos em {source} bate com --video {video!r}:" + listed)
        if len(videos) > 1:
            sys.exit((f"--video {video!r} bate com {len(videos)} dos {len(found)} vídeos em {source}: diga qual "
                      "com um pedaço maior (o id do YouTube):" if video else
                      f"{len(videos)} vídeos em {source}: diga qual com --video <pedaço do nome da pasta, ex.: o "
                      "id do YouTube>:") + listed)
        return {name: read() for name, read in by_folder[videos[0]].items()}
    finally:
        if zf is not None:
            zf.close()


def _maps(rows: list[dict], fake: set[str] = frozenset()) -> list[dict]:
    out: dict[str, dict] = {}
    for r in rows:
        if r["resultado"].startswith("descartado") or r["mapa"] in fake:
            continue
        m = out.setdefault(r["mapa"], {"nome": r["nome_mapa"], "resultado": "", "fora_do_vod": []})
        shown = re.search(re.escape(FIXED_NOTE) + r": . \(o vídeo mostra (.)\)", r["observacoes"])
        m["resultado"] += shown.group(1) if shown else r["resultado"]
        if "início da partida" in r["observacoes"]:
            m["fora_do_vod"].append(len(m["resultado"]))
    return list(out.values())


def main(argv: list[str] | None = None) -> Path:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("fonte", type=Path, help="zip ou pasta do vídeo (a de resultados/)")
    ap.add_argument("nome", help="nome do caso, ex.: packer_6_5")
    ap.add_argument("--certo", action="append", default=[], metavar="MAPA=WL...",
                    help="resultado certo de um mapa que a execução errou")
    ap.add_argument("--fora-do-vod", action="append", default=[], metavar="MAPA=1,2",
                    help="rounds certos com NOT IN THE VOD num mapa (vazio = nenhum)")
    ap.add_argument("--mapa-falso", action="append", default=[], metavar="N",
                    help="mapa N do rounds.csv não existiu (highlight, live aberta na tela...)")
    ap.add_argument("--sem-leitura", action="append", default=[], metavar="MAPA=12:W",
                    help="round certo cujo banner não está nas leituras (fica anotado)")
    ap.add_argument("--video", metavar="TEXTO",
                    help="zip com mais de um vídeo (subpasta do conjunto): pedaço do nome da pasta do vídeo, "
                         "ex.: o id do YouTube")
    argv = list(sys.argv[1:] if argv is None else argv)
    for i, arg in enumerate(argv[:-1]):
        if arg == "--video" and argv[i + 1].startswith("-"):     # id do YouTube que começa com "-"
            argv[i:i + 2] = [f"--video={argv[i + 1]}"]
            break
    args = ap.parse_args(argv)

    files = _files(args.fonte, args.video)
    rows = list(csv.DictReader(io.StringIO(files["rounds.csv"].decode("utf-8-sig")), delimiter=";"))
    known = {r["mapa"] for r in rows}
    for n in args.mapa_falso:
        if n.strip() not in known:
            sys.exit(f"mapa {n!r} não está no rounds.csv (mapas: {', '.join(sorted(known))})")
    maps = _maps(rows, {n.strip() for n in args.mapa_falso})
    def find(name: str) -> dict:
        # o mapa como o analista escreve ("Labs", "Club", "Covil") é o do jogo ("Nighthaven Labs"...)
        wanted = canonical_map(name).lower()
        target = [m for m in maps if canonical_map(m["nome"]).lower() == wanted]
        if len(target) != 1:
            sys.exit(f"mapa {name!r} não encontrado (mapas: {', '.join(m['nome'] for m in maps)})")
        return target[0]

    for fix in args.certo:
        name, _, letters = fix.partition("=")
        find(name)["resultado"] = letters.strip().upper()
    for fix in args.fora_do_vod:
        name, _, numbers = fix.partition("=")
        find(name)["fora_do_vod"] = [int(x) for x in numbers.split(",") if x.strip()]
    for fix in args.sem_leitura:
        name, _, missing = fix.partition("=")
        number, _, letter = missing.partition(":")
        find(name).setdefault("sem_leitura", {})[number.strip()] = letter.strip().upper()

    CASES.mkdir(exist_ok=True)
    if "leituras.json.gz" in files:
        data = json.loads(gzip.decompress(files["leituras.json.gz"]).decode("utf-8"))
        data["conferido"] = maps
        path = CASES / f"{args.nome}.json.gz"
        with gzip.open(path, "wt", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, separators=(",", ":"))
    else:
        if args.certo or args.fora_do_vod or args.mapa_falso or args.sem_leitura:
            sys.exit("sem leituras.json.gz o caso só pode ser de live perfeita (o .csv não tem as leituras)")
        path = CASES / f"{args.nome}.csv"
        with path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh, delimiter=";")
            writer.writerow(CSV_COLUMNS)
            for r in rows:
                writer.writerow([r.get(k, "") for k in CSV_COLUMNS])
    for m in maps:
        extra = f"  (NOT IN THE VOD: {', '.join(map(str, m['fora_do_vod']))})" if m["fora_do_vod"] else ""
        if m.get("sem_leitura"):
            extra += "  (sem leitura: " + ", ".join(f"round {k} = {v}" for k, v in m["sem_leitura"].items()) + ")"
        print(f"  {m['nome'] or '?'}: {m['resultado']}{extra}")
    print(f"gravado {path}")
    return path


if __name__ == "__main__":
    main()
