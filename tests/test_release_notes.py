"""As notas da versão (packaging/release_notes.md) viram o texto da release no GitHub, que aceita no
máximo 125.000 caracteres: acima disso o CI não consegue guardar o instalador (aconteceu na 0.17.15,
com as notas de todas as versões no arquivo). O app mostra as 12 primeiras linhas."""
from pathlib import Path

NOTES = Path(__file__).resolve().parent.parent / "packaging" / "release_notes.md"


def test_release_notes_fit_in_a_github_release():
    text = NOTES.read_text(encoding="utf-8")
    assert len(text) < 100_000, "notas grandes demais: tire as versões mais antigas do arquivo"


def test_release_notes_start_with_the_news_of_this_version():
    lines = NOTES.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "## Novidades nesta versão"
    assert all(len(line) < 400 for line in lines[:12])
