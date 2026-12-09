import re
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
TEMPLATES = ROOT / "src/rastro/report/templates"


def test_shared_styles_are_literal():
    original = (TEMPLATES / "report.html.j2").read_bytes().replace(b"\r\n", b"\n")
    styles = (TEMPLATES / "_styles.html.j2").read_bytes().replace(b"\r\n", b"\n")
    assert styles == re.search(rb"<style>.*?</style>", original, re.DOTALL)[0]


@pytest.mark.parametrize(
    "name", ["_styles.html.j2", "_code_section.html.j2", "code_report.html.j2"],
)
def test_code_templates_in_wheel_sources(name):
    git = shutil.which("git")
    if git is None:
        pytest.skip("Git no está disponible para verificar los archivos ignorados.")
    template = TEMPLATES / name
    relative = template.relative_to(ROOT).as_posix()
    settings = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    wheel = settings["tool"]["hatch"]["build"]["targets"]["wheel"]
    assert template.is_file()
    assert any(template.is_relative_to(ROOT / package) for package in wheel["packages"])
    result = subprocess.run(
        [git, "check-ignore", "-q", "--", relative],
        cwd=ROOT,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 1, f"Git no pudo confirmar la inclusión de {relative}."


def test_templates_do_not_disable_escaping():
    for name in ("_code_section.html.j2", "code_report.html.j2"):
        source = (TEMPLATES / name).read_text(encoding="utf-8")
        assert not re.search(r"\|\s*safe\b|{%\s*autoescape\b", source)
