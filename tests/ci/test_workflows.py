import re
import shlex
from collections.abc import Iterator
from io import StringIO
from itertools import pairwise
from pathlib import Path

import pytest
import yaml

WORKFLOWS = Path(__file__).resolve().parents[2] / ".github/workflows"
SHELL_SEPARATORS = frozenset("\n;&|()")
PIP = re.compile(r"pip(?:3(?:\.\d+)?)?(?:\.exe)?")


class ShellSource(StringIO):
    def readline(self, size: int = -1) -> str:
        # shlex lee el resto de un comentario con readline. El salto todavía separa órdenes.
        line = super().readline(size)
        if line.endswith("\n"):
            self.seek(self.tell() - 1)
        return line


def shell_commands(run: str) -> Iterator[list[str]]:
    source = ShellSource(run.replace("\\\n", ""))
    lexer = shlex.shlex(source, posix=True, punctuation_chars="\n;&|()")
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    words = []
    for token in lexer:
        if token and SHELL_SEPARATORS.issuperset(token):
            if words:
                yield words
                words = []
        else:
            words.append(token)
    if words:
        yield words


def installs_from_requirements(words: list[str]) -> bool:
    for option, following in pairwise([*words, ""]):
        if option in ("-r", "--requirement"):
            path = following
        elif option.startswith(("-r", "--requirement=")):
            path = option.removeprefix("-r").removeprefix("--requirement=")
        else:
            continue
        if "requirements" in path.replace("\\", "/").split("/")[:-1]:
            return True
    return False


def run_violations(run: str) -> list[str]:
    violations = []
    for forbidden in ("--extra-index-url", "${{"):
        if forbidden in run:
            violations.append(f"run contiene {forbidden}.")

    for words in shell_commands(run):
        executable = words[0].rsplit("/", 1)[-1]
        if executable in ("build", "pyproject-build") or ("-m", "build") in pairwise(words):
            if "--no-isolation" not in words:
                violations.append("build requiere --no-isolation.")

        for index, (executable, subcommand) in enumerate(pairwise(words)):
            executable = executable.replace("\\", "/").rsplit("/", 1)[-1]
            if subcommand == "install" and PIP.fullmatch(executable):
                options = words[index + 2:]
                if "--require-hashes" not in options and installs_from_requirements(options):
                    violations.append("pip install desde requirements/ requiere --require-hashes.")
    return violations


def test_workflows_use_safe_run_steps():
    violations = []
    for path in sorted(WORKFLOWS.glob("*.yml")):
        workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
        for job_name, job in workflow["jobs"].items():
            for number, step in enumerate(job.get("steps", []), 1):
                if "run" in step:
                    violations.extend(
                        f"{path.name} / {job_name} / paso {number}: {error}"
                        for error in run_violations(step["run"])
                    )
    assert not violations, "\n".join(violations)


@pytest.mark.parametrize(("run", "missing_or_forbidden"), [
    ('"$PYTHON" -I -m build && echo --no-isolation', "--no-isolation"),
    ('python -m build # comentario\necho --no-isolation', "--no-isolation"),
    ("pip install -r requirements/build.lock\npip install --require-hashes otra-cosa",
     "--require-hashes"),
    ("pip install --extra-index-url=https://example.invalid/simple paquete", "--extra-index-url"),
    ('echo "${{ matrix.python }}"', "${{"),
])
def test_detects_workflow_violations(run, missing_or_forbidden):
    (violation,) = run_violations(run)
    assert missing_or_forbidden in violation


def test_accepts_build_and_locked_installs():
    run = (
        '"$PYTHON" -I -m build \\\n'
        '  --no-isolation --outdir "$RUNNER_TEMP/dist"\n'
        '"$PYTHON" -I -m pip install --require-hashes --no-deps -r "requirements/build.lock"\n'
        'pip install --require-hashes --requirement="./requirements/build.lock"\n'
        'pip install "paquete[code]"'
    )
    assert run_violations(run) == []
