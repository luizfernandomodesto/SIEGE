"""Coloca uma live conferida pelo analista nos testes (tests/lives_reais).

    python tests/add_live.py <zip ou pasta do vídeo> <nome do caso> [--certo Mapa=WLWL...]

O resultado esperado é o que a execução deu (``rounds.csv``): use quando o
analista disser que a live ficou perfeita. Se algum mapa saiu errado, passe o
certo com ``--certo Lair=WWWLWWWWLWLL`` (o teste falha até o programa acertar).

- Com ``leituras.json.gz`` (análises da 0.13.1 em diante): grava
  ``<nome>.json.gz`` com as leituras reais e o resultado conferido.
- Sem ele (versões antigas): grava ``<nome>.csv`` (o ``rounds.csv``, sem o link),
  que o teste remonta a partir dos banners e placares de cada round.

O que vale é o resultado (mapa e W/L de cada round): a forma de detectar pode
mudar, o resultado das lives conferidas não.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import sys
import zipfile
from pathlib import Path

CASES = Path(__file__).parent / "lives_reais"
CSV_COLUMNS = ["mapa", "nome_mapa", "round", "resultado", "placar_apos", "placar_confirmou", "segundos",
               "como_decidiu", "telas_concordam", "confianca", "linha_principal_lida", "observacoes"]


def _files(source: Path) -> dict[str, bytes]:
    """rounds.csv e leituras.json.gz da pasta do vídeo (ou do zip dela), sem extrair nada."""
    wanted = ("rounds.csv", "leituras.json.gz")
    found: dict[str, bytes] = {}
    if source.is_dir():
        for name in wanted:
            hits = sorted(source.rglob(name))
            if hits:
                found[name] = hits[0].read_bytes()
    else:
        with zipfile.ZipFile(source) as zf:
            for info in zf.infolist():
                base = info.filename.rsplit("/", 1)[-1]
                if base in wanted and base not in found:
                    found[base] = zf.read(info)
    if "rounds.csv" not in found:
        sys.exit(f"rounds.csv não encontrado em {source}")
    return found


def _maps(rows: list[dict]) -> list[dict]:
    out: dict[str, dict] = {}
    for r in rows:
        if r["resultado"].startswith("descartado"):
            continue
        m = out.setdefault(r["mapa"], {"nome": r["nome_mapa"], "resultado": ""})
        m["resultado"] += r["resultado"]
    return list(out.values())


def main(argv: list[str] | None = None) -> Path:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("fonte", type=Path, help="zip ou pasta do vídeo (a de resultados/)")
    ap.add_argument("nome", help="nome do caso, ex.: packer_6_5")
    ap.add_argument("--certo", action="append", default=[], metavar="MAPA=WL...",
                    help="resultado certo de um mapa que a execução errou")
    args = ap.parse_args(argv)

    files = _files(args.fonte)
    rows = list(csv.DictReader(io.StringIO(files["rounds.csv"].decode("utf-8-sig")), delimiter=";"))
    maps = _maps(rows)
    for fix in args.certo:
        name, _, letters = fix.partition("=")
        target = [m for m in maps if m["nome"].lower() == name.strip().lower()]
        if len(target) != 1:
            sys.exit(f"mapa {name!r} não encontrado (mapas: {', '.join(m['nome'] for m in maps)})")
        target[0]["resultado"] = letters.strip().upper()

    CASES.mkdir(exist_ok=True)
    if "leituras.json.gz" in files:
        data = json.loads(gzip.decompress(files["leituras.json.gz"]).decode("utf-8"))
        data["conferido"] = maps
        path = CASES / f"{args.nome}.json.gz"
        with gzip.open(path, "wt", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, separators=(",", ":"))
    else:
        if args.certo:
            sys.exit("sem leituras.json.gz o caso só pode ser de live perfeita (o .csv não tem as leituras)")
        path = CASES / f"{args.nome}.csv"
        with path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh, delimiter=";")
            writer.writerow(CSV_COLUMNS)
            for r in rows:
                writer.writerow([r.get(k, "") for k in CSV_COLUMNS])
    for m in maps:
        print(f"  {m['nome'] or '?'}: {m['resultado']}")
    print(f"gravado {path}")
    return path


if __name__ == "__main__":
    main()
