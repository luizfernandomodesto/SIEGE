"""O CI (.github/workflows/windows-installer.yml) roda todos os testes, e cada um uma vez só.

Os testes de vídeo de ponta a ponta são listados um por um nos grupos (cada um numa máquina);
o grupo "OCR de telas reais" lista arquivos que o "demais testes" deixa de fora com --ignore.
Um teste de vídeo novo que ninguém pôs num grupo não rodaria em lugar nenhum do CI (foi o que
aconteceu com o do modo leve, de 08/12 até a 0.17.17)."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / ".github" / "workflows" / "windows-installer.yml"


def _groups() -> dict[str, list[str]]:
    text = WORKFLOW.read_text(encoding="utf-8")
    found = re.findall(r"- nome: (.+)\n\s+args: (.+)", text)
    assert found, "grupos de teste não achados no workflow"
    return {name.strip(): args.split() for name, args in found}


def test_every_video_test_runs_in_some_ci_group():
    groups = _groups()
    listed = [a.split("::", 1)[1] for args in groups.values() for a in args
              if a.startswith("tests/test_end_to_end.py::")]
    tests = re.findall(r"^def (test_\w+)", (ROOT / "tests" / "test_end_to_end.py").read_text(encoding="utf-8"),
                       re.M)
    assert tests and sorted(listed) == sorted(tests)          # todos, e cada um uma vez


def test_each_test_file_runs_once_in_the_ci():
    groups = _groups()
    rest = groups.pop("demais testes")
    assert rest[0] == "tests"
    ignored = {a.split("=", 1)[1] for a in rest[1:] if a.startswith("--ignore=")}
    assert len(ignored) == len(rest) - 1                      # só "tests" e --ignore=...
    files = [a for args in groups.values() for a in args if "::" not in a]
    assert len(files) == len(set(files))
    # o que o "demais" deixa de fora roda em outro grupo, e o que outro grupo roda o "demais" deixa de fora
    assert ignored == set(files) | {"tests/test_end_to_end.py"}
    for f in files:
        assert (ROOT / f).is_file(), f
