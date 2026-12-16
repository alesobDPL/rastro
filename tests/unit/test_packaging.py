import shutil
import subprocess
import sys
import tomllib
from pathlib import Path
from zipfile import ZipFile

import pytest

ROOT = Path(__file__).resolve().parents[2]
DATA = (
    "rastro/risk/risk.yml",
    "rastro/risk/recommendations.yml",
    "rastro/report/templates/report.html.j2",
)


def test_report_data_in_wheel_sources():
    git = shutil.which("git")
    if not git:
        pytest.skip("Git no está disponible para verificar los archivos ignorados.")
    settings = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    packages = [ROOT / name for name in settings["tool"]["hatch"]["build"]["targets"]["wheel"]
                ["packages"]]
    for name in DATA:
        relative = f"src/{name}"
        source = ROOT / relative
        assert source.is_file()
        assert any(source.is_relative_to(package) for package in packages)
        result = subprocess.run(
            [git, "check-ignore", "-q", relative], cwd=ROOT, capture_output=True, check=False,
        )
        assert result.returncode == 1, f"Git no pudo confirmar la inclusión de {relative}."


def test_built_wheel_contains_report_data(tmp_path):
    pytest.importorskip(
        "hatchling.__about__", minversion="1.27", reason="hatchling no está disponible sin red.",
    )
    result = subprocess.run(
        [sys.executable, "-m", "pip", "wheel", ".", "--no-deps", "--no-build-isolation",
         "-w", str(tmp_path)],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=120, check=False,
    )
    assert result.returncode == 0, result.stderr
    (wheel,) = tmp_path.glob("*.whl")
    with ZipFile(wheel) as archive:
        assert set(DATA) <= set(archive.namelist())
