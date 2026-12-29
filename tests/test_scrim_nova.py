"""A marca "scrim nova" de um vídeo (``scrim_nova``): um arquivo pequeno na pasta de resultados dele."""

from __future__ import annotations

from r6rounds import scrim_nova


def test_the_file_name_is_part_of_the_contract():
    assert scrim_nova.ARQUIVO == "scrim_nova.txt"


def test_a_folder_without_the_file_is_not_marked(tmp_path):
    assert scrim_nova.ler(tmp_path) is False
    assert scrim_nova.ler(tmp_path / "não existe") is False
    assert scrim_nova.ler(None) is False


def test_marking_writes_the_file_and_unmarking_deletes_it(tmp_path):
    folder = tmp_path / "Fulanos_6_22_abcDEF_123-"
    folder.mkdir()
    scrim_nova.gravar(folder, True)
    assert (folder / scrim_nova.ARQUIVO).is_file() and scrim_nova.ler(folder) is True
    scrim_nova.gravar(folder, True)                      # (marcar de novo não é erro)
    assert scrim_nova.ler(folder) is True
    scrim_nova.gravar(folder, False)
    assert not (folder / scrim_nova.ARQUIVO).exists() and scrim_nova.ler(folder) is False
    scrim_nova.gravar(folder, False)                     # (nem desmarcar o que não está marcado)
    assert scrim_nova.ler(folder) is False
    assert list(folder.iterdir()) == []


def test_the_folder_accepts_text_and_path(tmp_path):
    scrim_nova.gravar(str(tmp_path), True)
    assert scrim_nova.ler(str(tmp_path)) and scrim_nova.ler(tmp_path)


def test_marking_creates_the_folder_and_unmarking_does_not(tmp_path):
    scrim_nova.gravar(tmp_path / "a" / "b", False)
    assert not (tmp_path / "a").exists()
    scrim_nova.gravar(tmp_path / "a" / "b", True)
    assert scrim_nova.ler(tmp_path / "a" / "b")


def test_only_the_video_folder_itself_counts(tmp_path):
    """A marca é de um vídeo: a da subpasta não vale para a pasta de cima, nem o contrário."""
    (tmp_path / "parte 1" / "live").mkdir(parents=True)
    scrim_nova.gravar(tmp_path / "parte 1" / "live", True)
    assert not scrim_nova.ler(tmp_path / "parte 1") and not scrim_nova.ler(tmp_path)
    (tmp_path / "outra" / scrim_nova.ARQUIVO).mkdir(parents=True)          # (uma pasta com esse nome não é a marca)
    assert not scrim_nova.ler(tmp_path / "outra")


def test_the_item_of_the_upload_starts_unmarked():
    from r6rounds.oficial_envio import Item

    assert Item(out=None).new_scrim is False and Item(None, None, True).new_scrim is True
