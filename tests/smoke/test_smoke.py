import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from rastro import __version__

SMOKE = Path(__file__).with_name("smoke.py").resolve()
FIXTURES = SMOKE.with_name("fixtures")
ROOT = SMOKE.parents[2]


def run_smoke(
    command: list[str], *, env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable, "-I", str(SMOKE), "--fixtures", str(FIXTURES),
            "--expect-version", __version__, "--rastro-cmd", json.dumps(command),
        ],
        capture_output=True,
        encoding="utf-8",
        env=env,
        check=False,
    )


@pytest.mark.parametrize(("fault", "failed_check", "line_count"), [
    ("version", "--version", 1),
    ("outcome", "check-migrations", 2),
])
def test_smoke_stops_at_first_failure(tmp_path, fault, failed_check, line_count):
    fake = tmp_path / "fake_rastro.py"
    fake.write_text(
        """\
import json
import sys

version, fault, *args = sys.argv[1:]
if args == ["--version"]:
    print(f"rastro {version}" if fault != "version" else "rastro 999.0")
elif args == ["check-migrations", "migrations/001_clinica.sql", "--no-config"]:
    print(json.dumps({
        "summary": {"outcome": "warn" if fault != "outcome" else "pass"},
        "columns": [{"column": "diagnostico_mascota", "status": "personal"}],
    }))
else:
    raise SystemExit("Orden inesperada en el humo")
""",
        encoding="utf-8",
    )

    result = run_smoke([sys.executable, str(fake), __version__, fault])

    assert result.returncode == 1, (result.stdout, result.stderr)
    lines = result.stdout.splitlines()
    assert len(lines) == line_count
    assert failed_check in lines[-1]


def test_smoke_reports_accented_stderr(tmp_path):
    fake = tmp_path / "fake_rastro.py"
    message = "No se encontró la migración"
    fake.write_text(
        f"import sys\nprint({message!r}, file=sys.stderr)\nraise SystemExit(2)\n",
        encoding="utf-8",
    )

    result = run_smoke([sys.executable, "-I", str(fake)])

    assert result.returncode == 1
    assert result.stderr == ""
    lines = result.stdout.splitlines()
    assert len(lines) == 1
    assert lines[0].startswith("FALLO --version:")
    assert message in lines[0]


def test_smoke_real_cli():
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
    result = run_smoke([sys.executable, "-c", "from rastro.cli import app; app()"], env=env)
    assert result.returncode == 0, (result.stdout, result.stderr)
    assert len(result.stdout.splitlines()) == 4


def test_scan_fixture_matches_schema():
    jsonschema = pytest.importorskip(
        "jsonschema", reason="Se requiere el extra code para jsonschema",
    )
    schema = json.loads((ROOT / "schemas/scan-v4.schema.json").read_text(encoding="utf-8"))
    scan = json.loads((FIXTURES / "scan.json").read_text(encoding="utf-8"))
    jsonschema.validate(scan, schema, format_checker=jsonschema.Draft202012Validator.FORMAT_CHECKER)


def test_migration_fixture_matches_demo():
    demo = ROOT / "tests/migrations/fixtures/demo/migrations/001_clinica.sql"
    assert (FIXTURES / "migrations/001_clinica.sql").read_bytes() == demo.read_bytes()
