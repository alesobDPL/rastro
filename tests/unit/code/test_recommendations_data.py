import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
import yaml

from tests import conftest

ROOT = Path(__file__).resolve().parents[3]
RELATIVE = "src/rastro/code/recommendations.yml"
RECOMMENDATIONS = ROOT / RELATIVE
EXPECTED_IDS = {"redact_logs", "log_allowlist", "review_third_party", "sensitive_out_of_logs"}


def test_code_recommendations_have_expected_ids_and_text():
    recommendations = yaml.safe_load(RECOMMENDATIONS.read_text(encoding="utf-8"))

    assert len(recommendations) == len(EXPECTED_IDS)
    assert {entry["id"] for entry in recommendations} == EXPECTED_IDS
    for entry in recommendations:
        for key in ("title", "text"):
            assert isinstance(entry[key], str) and entry[key].strip()


def test_code_recommendations_in_wheel_sources():
    git = shutil.which("git")
    if not git:
        pytest.skip("Git no está disponible para verificar los archivos ignorados.")
    settings = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    wheel = settings["tool"]["hatch"]["build"]["targets"]["wheel"]
    packages = [ROOT / name for name in wheel["packages"]]

    assert RECOMMENDATIONS.is_file()
    assert any(RECOMMENDATIONS.is_relative_to(package) for package in packages)
    result = subprocess.run(
        [git, "check-ignore", "-q", RELATIVE], cwd=ROOT, capture_output=True, check=False,
    )
    assert result.returncode == 1, f"Git no pudo confirmar la inclusión de {RELATIVE}."


@pytest.mark.parametrize("relative", ["Scripts/semgrep.exe", "bin/semgrep"])
def test_semgrep_bin_prefers_environment(relative, tmp_path, monkeypatch):
    binary = tmp_path / relative
    binary.parent.mkdir()
    binary.touch()
    monkeypatch.setattr(sys, "prefix", str(tmp_path))
    monkeypatch.setattr(shutil, "which", lambda command: str(tmp_path / "other-semgrep"))

    assert conftest.semgrep_bin.__wrapped__() == binary


def test_semgrep_bin_falls_back_to_path(tmp_path, monkeypatch):
    binary = tmp_path / "semgrep"
    monkeypatch.setattr(sys, "prefix", str(tmp_path))
    monkeypatch.setattr(shutil, "which", {"semgrep": str(binary)}.get)

    assert conftest.semgrep_bin.__wrapped__() == binary


def test_semgrep_bin_skips_without_prefix_or_path(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "prefix", "")
    monkeypatch.setenv("PATH", "")

    with pytest.raises(pytest.skip.Exception, match="^Semgrep no está instalado$"):
        conftest.semgrep_bin.__wrapped__()
