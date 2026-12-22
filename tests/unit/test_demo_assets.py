import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / ".github" / "assets"
DEMO = ASSETS / "demo"
FIXTURES = ROOT / "tests" / "migrations" / "fixtures" / "demo"


@pytest.fixture
def tape():
    path = ASSETS / "check-migrations.tape"
    assert path.is_file()
    return path.read_text(encoding="utf-8")


def test_tape_settings(tape):
    lines = tape.splitlines()
    assert "Output ../check-migrations.gif" in lines
    assert "Set Shell bash" in lines
    assert "PS1='$ '" in tape


def test_tape_commands(tape):
    command = "rastro check-migrations migrations/001_clinica.sql"
    outputs = "-o resultado.json --markdown informe.md"
    echo_exit = "Type 'echo \"salida: $?\"'"
    typed_lines = [line.strip() for line in tape.splitlines() if line.lstrip().startswith("Type ")]
    assert typed_lines == [
        "Type \"export PS1='$ '\"",
        'Type "clear"',
        'Type "cat migrations/001_clinica.sql"',
        f'Type "{command} --no-config {outputs}"',
        echo_exit,
        f'Type "{command} --no-config {outputs} --fail-on sensitive"',
        echo_exit,
        'Type "cat rastro.yml"',
        f'Type "{command} {outputs} --fail-on sensitive"',
        echo_exit,
        'Type "rm -f resultado.json informe.md"',
    ]


def test_tape_has_no_local_paths_or_private_variables(tape):
    forbidden = r"[a-z]:[\\/]|/home/|/Users/|/tmp|/dev/null|RASTRO_DB_URL|\\[uwh]"
    assert re.search(forbidden, tape, flags=re.IGNORECASE) is None


@pytest.mark.parametrize("relative", ["migrations/001_clinica.sql", "rastro.yml"])
def test_demo_data_matches_fixtures(relative):
    original = (FIXTURES / relative).read_bytes().replace(b"\r\n", b"\n")
    copy = (DEMO / relative).read_bytes().replace(b"\r\n", b"\n")
    assert copy == original


def test_demo_ignores_generated_reports():
    assert (DEMO / ".gitignore").read_text(encoding="utf-8").splitlines() == [
        "resultado.json",
        "informe.md",
    ]


def test_gif_limits():
    gif = ASSETS / "check-migrations.gif"
    if gif.exists():
        assert gif.stat().st_size <= 2 * 1024**2
        assert gif.read_bytes().startswith(b"GIF89a")
