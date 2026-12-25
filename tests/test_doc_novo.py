"""O ícone novo do Doc (o jogo o trocou nas lives de dezembro): reconhecido no HUD dos bans e na barra da fase de ação, com o antigo
valendo como antes (os vídeos anteriores continuam com ele).

``data/doc_novo.npz``, só de lives de treino, conferido a olho:
- ``barra`` e ``dono``: o Doc novo na barra de cima, recortado das fotos do DZ 1/12 (Kafe round 4 e Clubhouse round 10), do C9 2/12
  (mapa 2 round 4) e da tela única do CAG 4/12, no lugar dos outros e no do dono da tela (``de`` diz qual é qual);
- ``blocos``, ``meta`` e ``vaga``: recortes gravados do HUD dos bans (bans_icones.npz) em que o ícone de uma vaga da defesa foi trocado
  por um Doc tirado da barra do jogo, no tamanho da vaga (``qual``: "novo" ou "antigo"). O Doc nunca foi banido de maio a dezembro: não
  há vaga dele de verdade;
- ``recusada`` e ``recusada_meta``: o mesmo recorte numa tela do ZAKKILLA 15/7 que não chega à nota da escolha de operador por pouco."""
from collections import Counter
from pathlib import Path

import cv2
import numpy as np
import pytest

from r6rounds import bans
from r6rounds import na_acao as A

DATA = Path(__file__).parent / "data"
DEF = bans.DEF


def _crops(name: str, file: str = "doc_novo.npz") -> list[np.ndarray]:
    with np.load(DATA / file) as z:
        strip = cv2.imdecode(z[name], cv2.IMREAD_COLOR)
    return np.split(strip, len(strip) // (A.ICON[1] + 2 * A.SHIFT[1]))


def _tops(crops: list[np.ndarray], owner: bool) -> list[list[list]]:
    side = DEF + A.OWNER * owner
    return [A._top_ops(side, A.notes(crop, owner)[DEF][None]) for crop in crops]


@pytest.mark.parametrize("name, owner, count", [("barra", False, 5), ("dono", True, 4)])
def test_the_new_icon_in_the_bar(name, owner, count):
    """Só com o ícone antigo, os nove saíam CAV ou ELA."""
    tops = _tops(_crops(name), owner)
    assert len(tops) == count
    for first, second, *_ in tops:
        assert first[0] == "DOC" and first[1] >= 80 and first[1] - second[1] >= 7


def test_the_old_icon_in_the_bar():
    """Five Fears 21/8, Kafe round 11: o vídeo de antes de dezembro segue com o ícone antigo, e com a mesma nota."""
    side_names = A.molds()[1][DEF][0]
    doc = [i for i, code in enumerate(side_names) if code == "DOC"]
    assert len(doc) == 4 and list(A.molds()[1][DEF + A.OWNER][0]).count("DOC") == 6
    for crop in _crops("DOC", "barra_icones.npz"):
        notes = A.notes(crop)[DEF]
        assert notes.argmax() in doc[:2] and notes[doc[:2]].max() > notes[doc[2:]].max() + 0.05


def _votes(kind: str, bank=None) -> Counter:
    with np.load(DATA / "doc_novo.npz") as z:
        idx = [i for i, q in enumerate(z["qual"]) if q == kind]
        got = [bans.reread(z["blocos"][i], z["meta"][i], bank=bank).best(int(z["vaga"][i]), DEF)[0] for i in idx]
    return Counter(got)


def _without_the_new(folder: Path) -> bans.Icons:
    """O banco como era: sem o arquivo do ícone novo."""
    for path in bans.ICONS_DIR.glob("*.png"):
        if path.stem != "hud_def_DOC_novembro":
            (folder / path.name).write_bytes(path.read_bytes())
    return bans.Icons(folder)


def test_the_new_icon_in_the_ban_hud(tmp_path):
    """O Doc novo banido, sem a tela de revelação: só com o ícone antigo sairia ELA (ou LES, ECH...)."""
    before = _without_the_new(tmp_path)
    assert _votes("novo") == Counter(DOC=20)
    was = _votes("novo", before)
    assert was["DOC"] == 0 and was.most_common(1)[0][0] == "ELA"
    # o antigo: a maioria DOC, e as mesmas respostas com e sem o ícone novo
    assert _votes("antigo") == _votes("antigo", before) and _votes("antigo").most_common(1)[0][0] == "DOC"


def test_the_new_icon_only_takes_a_slot_when_it_is_the_best_match():
    """Só no tamanho de bloco das lives em que ele existe, e sem a vantagem do operador sem molde real (``NO_REAL_BONUS``): com ela,
    tirava votos de vagas de outros. Quando ele não ganha, a resposta é a de antes, até na vantagem dos outros."""
    bank = bans.icons()
    old, new = bank.groups[DEF]["DOC"]
    assert bank.layouts[old] is None and bank.layouts[new] == "novembro"
    real = {name: next(i for i in bank.groups[DEF][name] if bank.real[i]) for name in ("MAE", "ELA")}
    roo, = bank.groups[DEF]["ROO"]

    def best(notes):
        scores = np.full(len(bank), -1.0, np.float32)
        scores[list(notes)] = list(notes.values())
        return bank.ranked(scores, DEF)[0]

    assert best({new: 0.80, real["MAE"]: 0.79}) == ("DOC", 0.8)
    assert best({new: 0.80, real["MAE"]: 0.81}) == ("MAE", 0.81)
    assert best({old: 0.80, real["MAE"]: 0.86}) == ("DOC", 0.8)                     # o antigo, como antes
    assert best({new: 0.80, roo: 0.78, real["ELA"]: 0.82}) == ("ROO", 0.78)          # sem o Doc novo: ROO, pela vantagem
    assert best({new: 0.83, roo: 0.78, real["ELA"]: 0.82}) == ("DOC", 0.83)
    # a vantagem do Doc antigo não passa para a nota do novo, que não é a maior: MAE, como sem ele
    assert best({old: 0.70, new: 0.78, real["MAE"]: 0.80}) == ("MAE", 0.8)
    assert best({old: 0.70, new: 0.78, real["MAE"]: 0.76}) == ("DOC", 0.78)
    # a vaga é de um atacante (os moldes do ataque batem mais): lida como defesa, ela também sai como antes
    assert best({new: 0.78, real["MAE"]: 0.76, bank.groups[bans.ATK]["MON"][0]: 0.79}) == ("MAE", 0.76)


def test_without_winning_the_new_icon_changes_no_slot(tmp_path):
    """Notas sorteadas: onde o ícone novo não é a maior nota de todas, a lista da vaga é a mesma do banco sem ele."""
    before, bank = _without_the_new(tmp_path), bans.icons()
    new, = (i for i in bank.groups[DEF]["DOC"] if bank.layouts[i])
    rng = np.random.default_rng(12)
    won = 0
    for _ in range(3000):
        scores = np.clip(rng.normal(0.45, 0.12, len(bank)), -1, 1).astype(np.float32)
        scores[bank.groups[DEF]["DOC"]] = rng.uniform(0.5, 0.95, 2)
        got = bank.ranked(scores, DEF)
        if scores.argmax() == new:
            won += 1
            assert got[0] == ("DOC", round(float(scores[new]), 3))
        else:
            assert got == before.ranked(np.delete(scores, new), DEF)
        assert bank.ranked(scores, bans.ATK) == before.ranked(np.delete(scores, new), bans.ATK)
    assert 500 < won < 2500


def _note(block, meta, bank, settled=True) -> float:
    """A nota do bloco de uma tela (a que ``read_tile`` compara com ``QUALITY_MIN``), no tamanho "novembro"; sem ``settled``, com o
    ícone novo contando em toda vaga."""
    k, x, y, ref, x0, y0, h, w = meta
    gray = np.zeros((int(h), int(w)), np.float32)
    x0, y0 = int(x0), int(y0)
    part = block[:int(h) - y0, :int(w) - x0]
    gray[y0:y0 + part.shape[0], x0:x0 + part.shape[1]] = part
    cells = bans.read_cells(gray, bans.Hud(1.0, float(k), int(x), int(y), int(ref)), bank)
    cells = np.where(bank.real, -1.0, bank.settle(cells) if settled else cells)
    best = {side: cells[:, bank.sides == side].max(1) for side in (bans.ATK, DEF)}
    return max(np.mean([best[bans.ATK if (row == 0) == top else DEF][i] for i, (row, col) in enumerate(bans.CELLS) if col < 2])
               for top in (True, False))


def test_a_rejected_screen_of_an_old_video_stays_rejected(tmp_path):
    """ZAKKILLA 15/7: a tela fica a 0,002 da nota da escolha de operador. Com o ícone novo contando em toda vaga, a nota subia
    sem ele ganhar nenhuma, e a tela passava a ser lida."""
    before, bank = _without_the_new(tmp_path), bans.icons()
    with np.load(DATA / "doc_novo.npz") as z:
        block, meta = z["recusada"], z["recusada_meta"]
    assert bans.reread(block, meta, bank=before) is None and bans.reread(block, meta) is None
    note = _note(block, meta, bank)
    assert note == _note(block, meta, before) and bans.QUALITY_MIN - 0.005 < note < bans.QUALITY_MIN
    assert _note(block, meta, bank, settled=False) > bans.QUALITY_MIN + 0.005


def test_the_new_icon_counts_in_the_note_of_the_screen_where_it_was_banned(tmp_path, monkeypatch):
    """Na vaga que ele ganha, a nota é a dele: sem isso, o Doc novo banido derrubava a nota das telas mais fracas."""
    before, bank = _without_the_new(tmp_path), bans.icons()
    with np.load(DATA / "doc_novo.npz") as z:
        block, meta, cell = next((z["blocos"][i], z["meta"][i], int(z["vaga"][i])) for i, q in enumerate(z["qual"]) if q == "novo")
    old, now = _note(block, meta, before), _note(block, meta, bank)
    assert now > old + 0.02
    monkeypatch.setattr(bans, "QUALITY_MIN", (old + now) / 2)
    assert bans.reread(block, meta, bank=before) is None
    assert bans.reread(block, meta).best(cell, DEF)[0] == "DOC"


def test_the_two_icons_are_the_same_operator():
    """O arquivo a mais não vira um operador que não existe."""
    bank = bans.icons()
    assert len(bank.groups[DEF]["DOC"]) == 2 and "DOC" not in bank.groups[bans.ATK]
    assert [name for name in bank.groups[DEF] if name.startswith("DOC")] == ["DOC"]
    assert [name for name in bans.operator_sides() if name.startswith("DOC")] == ["DOC"]
