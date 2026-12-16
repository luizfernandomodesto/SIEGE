"""Lives reais conferidas pelo analista: toda versão nova tem que continuar acertando.

Dois tipos de caso em ``tests/lives_reais``:

- ``*.json.gz``: as leituras gravadas pela análise (``leituras.json.gz``, a
  partir da 0.13.1) com o resultado conferido ("conferido"). A montagem dos
  rounds é refeita com as leituras reais, ruído incluído.
- ``*.csv``: o ``rounds.csv`` de lives conferidas analisadas antes disso. A
  montagem é refeita com os banners de cada round (horário, telas que leram,
  resultado), o placar depois de cada round e os rounds sem banner. É uma
  reconstrução (sem o ruído das leituras), mas pega mudança na separação dos
  mapas, na numeração e no uso do placar. Mapas com remake ficam de fora (têm
  testes próprios em test_rounds.py), e também os que a execução errou.
"""

from __future__ import annotations

import csv
import re
from pathlib import Path

import pytest

from r6rounds import readings
from r6rounds.banner import LOSS, WIN, Reading
from r6rounds.rounds import Detection, ScoreObs, build_rounds

CASES = Path(__file__).parent / "lives_reais"

# Mapas que a execução errou (o certo está em test_rounds.py).
WRONG_IN_THAT_RUN = {
    "5f_6_8": {"Lair"},        # highlight no lobby (corrigido na 0.13.1)
}


def _number(text: str) -> int | None:
    found = re.findall(r"\d+", text or "")
    return int(found[-1]) if found else None


def _from_csv(path: Path):
    rows = list(csv.DictReader(path.open(encoding="utf-8"), delimiter=";"))
    by_map: dict[str, list[dict]] = {}
    for r in rows:
        by_map.setdefault(r["mapa"], []).append(r)
    skip = WRONG_IN_THAT_RUN.get(path.stem, set())
    truth, dets, scores, spans = [], [], [], []
    for rs in by_map.values():
        name = rs[0]["nome_mapa"]
        notes = " ".join(r["observacoes"] for r in rs)
        if name in skip or "REMAKE" in notes or "remake" in notes:
            continue
        played = [r for r in rs if not r["resultado"].startswith("descartado")]
        times = [float(r["segundos"]) for r in rs if r["segundos"]]
        spans.append((min(times), max(times)))
        not_in_vod = [n for n, r in enumerate(played, start=1) if "início da partida" in r["observacoes"]]
        truth.append((name, "".join(r["resultado"] for r in played), not_in_vod))
        letters = ""
        for i, r in enumerate(rs):
            discarded = r["resultado"].startswith("descartado")
            agree, _, total = r["telas_concordam"].partition("/")
            if r["segundos"]:
                t = float(r["segundos"])
                result = r["resultado"][-2] if discarded else r["resultado"]
                result = result if result in (WIN, LOSS) else None
                by_text = r["como_decidiu"].startswith("texto")
                n = _number(r["linha_principal_lida"]) if discarded else int(r["round"])
                misread = re.search(r"número lido como (\d+)", r["observacoes"])
                if misread:
                    n = int(misread.group(1))     # a leitura errada, como veio do vídeo (o programa corrige)
                conf = float(r["confianca"].replace(",", ".") or 0)
                for k in range(int(total or 1)):
                    res = result if (by_text and k < int(agree or 0)) else None
                    if by_text and k >= int(agree or 0):
                        res = LOSS if result == WIN else WIN       # tela que leu o contrário
                    how = f"texto '{'WON' if res == WIN else 'LOST'}'" if res else ""
                    for f in range(3):
                        dets.append(Detection(t + k + 0.5 * f, Reading(n, res, conf, r["linha_principal_lida"],
                                                                       how=how), tile=k))
            if discarded:
                continue
            letters += r["resultado"]
            if r["placar_confirmou"] != "sim" or "-" not in r["placar_apos"]:
                continue
            us, them = (int(x) for x in r["placar_apos"].split("-"))
            if r["segundos"]:
                scores.append(ScoreObs(float(r["segundos"]) + 8, us, them, name, tile=1))
            else:
                # round sem banner: o placar com a linha do tempo (TAB) lido entre os vizinhos
                before = [float(x["segundos"]) for x in rs[:i] if x["segundos"]]
                after = [float(x["segundos"]) for x in rs[i + 1:] if x["segundos"]]
                t = ((before[-1] if before else after[0] - 400) + (after[0] if after else before[-1] + 400)) / 2
                scores.append(ScoreObs(t, us, them, name, tile=1, timeline=tuple(letters)))
    lobbies = [(a[1] + b[0]) / 2 for a, b in zip(spans, spans[1:])]
    return truth, dets, scores, lobbies


def _not_in_vod(match) -> list[int]:
    return [n for n, ev in enumerate(match.rounds, start=1) if ev.before_recording]


CSV_CASES = sorted(CASES.glob("*.csv"))
JSON_CASES = sorted(CASES.glob("*.json.gz"))


@pytest.mark.parametrize("path", CSV_CASES, ids=[p.stem for p in CSV_CASES])
def test_confirmed_live_from_its_rounds_csv(path):
    truth, dets, scores, lobbies = _from_csv(path)
    maps = build_rounds(dets, scores, max_rounds=12, lobbies=lobbies)
    assert [(m.name, m.letters, _not_in_vod(m)) for m in maps] == truth


@pytest.mark.parametrize("path", JSON_CASES, ids=[p.name.split(".")[0] for p in JSON_CASES])
def test_confirmed_live_from_its_readings(path):
    data = readings.load(path)
    maps = readings.replay(data)
    # "fora_do_vod": rounds marcados NOT IN THE VOD (só confere se o caso disser).
    # "sem_leitura": rounds certos cujo banner não está nas leituras (só anotação).
    checked = ("nome", "resultado", "fora_do_vod")
    expected = [{k: v for k, v in e.items() if k in checked} for e in data["conferido"]]
    got = [{"nome": m.name or "", "resultado": m.letters, "fora_do_vod": _not_in_vod(m)} for m in maps]
    got = [{k: v for k, v in g.items() if k in e} for g, e in zip(got, expected)] + got[len(expected):]
    assert got == expected


def test_readings_saved_replay_the_same_decisions(tmp_path):
    """leituras.json.gz gravado e lido de volta: a montagem sai idêntica."""
    import golden
    from test_rounds import _five_fears_6_8

    _, _, dets, highlight, scores = _five_fears_6_8()
    data = readings.dump(dets + highlight, scores, max_rounds=12, lobbies=[3068.0], in_lobby=[3122.0])
    readings.save(tmp_path, data)
    again = readings.replay(readings.load(tmp_path / readings.FILE))
    _, _, dets, highlight, scores = _five_fears_6_8()
    direct = build_rounds(dets + highlight, scores, max_rounds=12, lobbies=[3068.0], in_lobby=[3122.0])
    assert golden.fingerprint(again) == golden.fingerprint(direct)


def test_add_live_from_the_zip_the_analyst_sends(tmp_path, monkeypatch):
    """tests/add_live.py: o zip da pasta do vídeo vira caso de teste com as leituras reais."""
    import zipfile

    import add_live
    from test_rounds import _five_fears_6_8

    from r6rounds.report import write_outputs
    from r6rounds.video import VideoSource

    truth, names, dets, highlight, scores = _five_fears_6_8()
    data = readings.dump(dets + highlight, scores, max_rounds=12, lobbies=[3068.0], in_lobby=[3122.0])
    maps = readings.replay(data)
    folder = write_outputs(VideoSource(path=tmp_path / "v.mp4", title="5F 6/8"), maps, tmp_path / "5F_6_8",
                           readings=data)
    with zipfile.ZipFile(tmp_path / "5F_6_8.zip", "w") as zf:
        for f in folder.rglob("*"):
            zf.write(f, f.relative_to(tmp_path))
    monkeypatch.setattr(add_live, "CASES", tmp_path / "casos")
    case = add_live.main([str(tmp_path / "5F_6_8.zip"), "5f_6_8"])
    assert case.name == "5f_6_8.json.gz"
    saved = readings.load(case)
    assert saved["conferido"] == [{"nome": n, "resultado": t, "fora_do_vod": []} for n, t in zip(names, truth)]
    test_confirmed_live_from_its_readings(case)
    # mapa que a execução errou: o certo vem do analista, e o teste cobra o certo
    wrong = add_live.main([str(tmp_path / "5F_6_8.zip"), "errado", "--certo", "Lair=LLLLLLLLLLLL"])
    with pytest.raises(AssertionError):
        test_confirmed_live_from_its_readings(wrong)
    # o mapa pode vir como o analista escreve na planilha ("Labs" é o "Nighthaven Labs" do jogo,
    # "Covil" o Lair): o caso gravado é o mesmo
    alias = add_live.main([str(tmp_path / "5F_6_8.zip"), "apelido", "--certo", "covil=LLLLLLLLLLLL",
                           "--fora-do-vod", "Café=1"])
    assert readings.load(alias)["conferido"] == [
        {"nome": "Kafe", "resultado": truth[0], "fora_do_vod": [1]},
        {"nome": "Lair", "resultado": "LLLLLLLLLLLL", "fora_do_vod": []}]
    with pytest.raises(SystemExit, match="mapa 'Labs' não encontrado"):
        add_live.main([str(tmp_path / "5F_6_8.zip"), "nao_tem", "--certo", "Labs=LLLLLLLLLLLL"])
    # mapa que não existiu sai do conferido (e o teste cobra que ele não apareça);
    # round sem leitura fica só anotado
    fake = add_live.main([str(tmp_path / "5F_6_8.zip"), "falso", "--mapa-falso", "1",
                          "--sem-leitura", f"{names[1]}=12:W"])
    saved = readings.load(fake)["conferido"]
    assert [m["nome"] for m in saved] == names[1:] and saved[0]["sem_leitura"] == {"12": "W"}
    with pytest.raises(AssertionError):
        test_confirmed_live_from_its_readings(fake)



def test_add_live_from_the_zip_of_a_set_part(tmp_path, monkeypatch):
    """Zip de uma subpasta do conjunto (0.17.16, até 4 vídeos): sem --video, add_live não escolhe
    sozinho (lista os vídeos); com --video (pedaço do nome da pasta), usa os arquivos daquele."""
    import zipfile

    import add_live
    from test_rounds import _five_fears_6_8

    from r6rounds.report import write_outputs
    from r6rounds.video import VideoSource

    truth, names, dets, highlight, scores = _five_fears_6_8()
    data = readings.dump(dets + highlight, scores, max_rounds=12, lobbies=[3068.0], in_lobby=[3122.0])
    part = tmp_path / "junho_parte_1"
    for video in ("5F_6_8_aaaaaaaaaaa", "SR_6_9_bbbbbbbbbbb"):
        write_outputs(VideoSource(path=tmp_path / "v.mp4", title=video), readings.replay(data), part / video,
                      readings=dict(data, marca=video))
    with zipfile.ZipFile(tmp_path / "parte.zip", "w") as zf:
        for f in part.rglob("*"):
            zf.write(f, f.relative_to(tmp_path))
    monkeypatch.setattr(add_live, "CASES", tmp_path / "casos")
    for source in (tmp_path / "parte.zip", part):
        with pytest.raises(SystemExit, match="2 vídeos"):
            add_live.main([str(source), "qual"])
        case = add_live.main([str(source), "sr_6_9", "--video", "bbbbbbbbbbb"])
        assert readings.load(case)["marca"] == "SR_6_9_bbbbbbbbbbb"
        with pytest.raises(SystemExit, match="nenhum dos 2 vídeos"):
            add_live.main([str(source), "nenhum", "--video", "ccccccccccc"])
        with pytest.raises(SystemExit, match="'_6_' bate com 2 dos 2 vídeos"):
            add_live.main([str(source), "os_dois", "--video", "_6_"])
    # a própria pasta do vídeo (ou o zip dela) com --video, e o id do YouTube que começa com "-"
    one = tmp_path / "SR_6_22_-cccccccccc"
    write_outputs(VideoSource(path=tmp_path / "v.mp4", title=one.name), readings.replay(data), one,
                  readings=dict(data, marca=one.name))
    with zipfile.ZipFile(tmp_path / "SR_6_22_-cccccccccc.zip", "w") as zf:
        for f in one.iterdir():
            zf.write(f, f.name)
    for source in (one, tmp_path / "SR_6_22_-cccccccccc.zip"):
        case = add_live.main([str(source), "sr_6_22", "--video", "-cccccccccc"])
        assert readings.load(case)["marca"] == "SR_6_22_-cccccccccc"
        with pytest.raises(SystemExit, match="nenhum dos 1 vídeos"):
            add_live.main([str(source), "outro", "--video", "bbbbbbbbbbb"])
    with pytest.raises(SystemExit, match="rounds.csv não encontrado"):
        add_live.main([str(tmp_path / "casos"), "vazio"])
