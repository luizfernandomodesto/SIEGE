"""O CI completo (.github/workflows/windows-installer.yml) roda todos os testes, e cada um uma vez só; o gate rápido
(gate-rapido.yml) roda só os leves, e nunca publica.

Os testes de vídeo de ponta a ponta são listados um por um nos grupos (cada um numa máquina);
os outros grupos listam arquivos, que o "demais testes" deixa de fora com --ignore. Ele fica com tudo o que ninguém
listou: um arquivo de teste novo roda nele sem mexer no workflow.
Um teste de vídeo novo que ninguém pôs num grupo não rodaria em lugar nenhum do CI (foi o que
aconteceu com o do modo leve, de 08/12 até a 0.17.17)."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / ".github" / "workflows" / "windows-installer.yml"
GATE = ROOT / ".github" / "workflows" / "gate-rapido.yml"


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
    # a mesma conta, arquivo por arquivo: em quantas máquinas cada um roda
    every = [p.relative_to(ROOT).as_posix() for p in (ROOT / "tests").rglob("test_*.py")]
    times = {f: files.count(f) + (f not in ignored) for f in every if f != "tests/test_end_to_end.py"}
    assert {f: n for f, n in times.items() if n != 1} == {}


def _code(path) -> str:
    """O workflow sem os comentários."""
    return "\n".join(line for line in path.read_text(encoding="utf-8").splitlines() if not line.lstrip().startswith("#"))


def _heavy() -> list[str]:
    """Lido como o GitHub lê: um recuo errado no arquivo cai aqui."""
    return yaml.safe_load(GATE.read_text(encoding="utf-8"))["jobs"]["testes"]["env"]["PESADOS"].split()


def test_the_quick_gate_leaves_out_every_heavy_group():
    heavy = _heavy()
    assert len(heavy) == len(set(heavy))
    for f in heavy:
        assert (ROOT / f).is_file(), f
    groups = _groups()
    groups.pop("demais testes")
    assert {a.split("::")[0] for args in groups.values() for a in args} <= set(heavy)


def test_the_quick_gate_collects_the_light_files_and_only_them():
    run = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", "tests",
                          *(f"--ignore={f}" for f in _heavy())], cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                         errors="replace")
    assert run.returncode == 0, run.stdout[-2000:] + run.stderr[-2000:]
    got = {line.split("::")[0] for line in run.stdout.splitlines() if "::" in line}
    every = {f"tests/{p.name}" for p in (ROOT / "tests").glob("test_*.py")}
    assert got == every - set(_heavy())


def test_only_the_full_workflow_publishes_and_nothing_cancels_it():
    full, gate = _code(WORKFLOW), _code(GATE)
    assert "cancel-in-progress: false" in full and "cancel-in-progress: true" not in full
    assert "cancel-in-progress: true" in gate
    assert re.search(r"group: windows-installer-", full) and re.search(r"group: gate-rapido-", gate)
    assert "contents: read" in gate and "write" not in gate and "gh release" not in gate
    assert "workflow_dispatch:" in full
    publish = full.split("\n  publicar:\n")[1]
    assert "needs: [testes, instalador]" in publish
    assert "if: github.ref_name == github.event.repository.default_branch" in publish
    assert publish.index('"$alvo" != "$GITHUB_SHA"') < publish.index("--draft=false")
    for job in ("testes", "instalador"):
        body = full.split(f"\n  {job}:\n")[1].split("\n    steps:")[0]
        assert "needs: versao" in body and "if: needs.versao.outputs.completo == 'true'" in body


def test_a_stuck_test_is_cut_in_both():
    assert set(yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]) == {"versao", "testes", "instalador", "publicar"}
    for path in (WORKFLOW, GATE):
        [line] = re.findall(r"python -m pytest .*", _code(path))
        assert "--timeout=" in line
