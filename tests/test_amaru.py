"""A Amaru (AMA) na barra de cima. Até a 0.17.65 ela só tinha o desenho do ícone oficial, que dava 25 a 50 no ícone dela: saía "?".
Os moldes que chegaram depois (``na_acao.NEWER``) são de 4 lives de treino; os recortes daqui (``data/amaru.npz``, a barra e o lugar do
dono da tela, conferidos a olho) são de outras 3."""
import cv2
import numpy as np
import pytest

from r6rounds import na_acao as A
from test_doc_novo import DATA, _crops

ATK = A.SIDES[0]


def _tops(name: str, owner: bool) -> list[list[list]]:
    return [A._top_ops(ATK + A.OWNER * owner, A.notes(crop, owner)[ATK][None]) for crop in _crops(name, "amaru.npz")]


@pytest.fixture
def before(monkeypatch, tmp_path):
    """Os moldes como eram, sem os que chegaram depois."""
    with np.load(A.MOLDS_FILE) as z:
        np.savez(tmp_path / "barra.npz", **{name: z[name] for name in z.files if A.NEWER not in name})
    caches = A.molds, A._stacked, A._leads
    monkeypatch.setattr(A, "MOLDS_FILE", tmp_path / "barra.npz")
    for cache in caches:
        cache.cache_clear()
    yield
    monkeypatch.undo()
    for cache in caches:
        cache.cache_clear()


@pytest.mark.parametrize("name, owner, count, gap", [("barra", False, 5, 15), ("dono", True, 3, 4)])
def test_the_icon_in_the_bar(name, owner, count, gap):
    tops = _tops(name, owner)
    assert len(tops) == count
    for first, second, *_ in tops:
        assert first[0] == "AMA" and first[1] - second[1] >= gap


def test_only_the_drawing_was_not_enough(before):
    notes = [dict(map(tuple, tops)).get("AMA", 0) for tops in _tops("barra", False)]
    assert np.mean(notes) < 50 and max(notes) < 70


def _others(part: str) -> list[tuple[str, np.ndarray]]:
    """Os moldes dos outros atacantes, como se fossem o ícone de alguém."""
    with np.load(A.MOLDS_FILE) as z:
        return [(str(code), cv2.copyMakeBorder(mold, *[A.SHIFT[1]] * 2, *[A.SHIFT[0]] * 2, cv2.BORDER_REPLICATE))
                for code, mold in zip(z[f"{part}_de"], z[part]) if code != "AMA"]


@pytest.mark.parametrize("owner", [False, True])
def test_the_new_molds_take_no_one_elses_icon(owner):
    """O ícone de qualquer outro fica com ele mesmo, longe da Amaru (o Capitão, CAP, era o que se parecia com ela)."""
    part, others = ATK + A.OWNER * owner, _others(ATK + A.OWNER * owner)
    names = np.array(A.molds()[1][part][0])
    new = [len(A.molds()[1][ATK][0]) - 1, len(names) - 1]          # o da barra e, no lugar do dono, também o de lá
    assert set(names[new]) == {"AMA"}
    assert {"CAP", "SENS", "BUC", "DOK"} <= {code for code, _ in others}
    for code, crop in others:
        notes = A.notes(crop, owner)[ATK]
        assert notes[names == code].max() > notes[new].max() + 0.1, code


def test_the_readings_already_saved_are_decided_as_before(before):
    """As leituras gravadas têm as notas dos moldes de antes: a conta de quem só tem o desenho (``_leads``) não muda com os novos."""
    drawn, lead = A._leads()
    for cache in (A.molds, A._stacked, A._leads):
        cache.cache_clear()
    A.MOLDS_FILE = DATA.parent.parent / "r6rounds" / "assets" / "barra.npz"          # (o ``before`` desfaz)
    assert "AMA" in drawn and A._newer(ATK) == 1 and A._newer(A.SIDES[1]) == 0
    assert A._leads()[0] == drawn and A._leads()[1] == pytest.approx(lead)
