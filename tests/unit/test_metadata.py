import ast
import hashlib
import subprocess
import sys
import tomllib
from email import policy
from email.parser import BytesParser
from pathlib import Path
from zipfile import ZipFile

import pytest
from packaging.version import Version

import rastro

ROOT = Path(__file__).resolve().parents[2]
PACKAGE_INIT = ROOT / "src/rastro/__init__.py"
SOURCE = "src/rastro/llm/names/SOURCE.txt"
LICENSE_FILES = ["LICENSE", "NOTICE", SOURCE]
LICENSE_EXPRESSION = "Apache-2.0 AND CC-BY-4.0"
DESCRIPTION = (
    "Copiloto local de cumplimiento de la Ley 21.719 (Chile): "
    "inventaría datos personales en PostgreSQL, MySQL y código."
)


@pytest.fixture
def settings():
    with (ROOT / "pyproject.toml").open("rb") as file:
        return tomllib.load(file)


def test_project_metadata(settings):
    project = settings["project"]
    repository = "https://github.com/alesobDPL/rastro"

    assert settings["build-system"]["requires"] == ["hatchling>=1.27"]
    assert project["name"] == "rastro-cl"
    assert project["dynamic"] == ["version"]
    assert "version" not in project
    assert project["description"] == DESCRIPTION
    assert project["readme"] == "README.md"
    assert project["license"] == LICENSE_EXPRESSION
    assert project["license-files"] == LICENSE_FILES
    assert project["authors"] == [{"name": "alesobDPL"}]
    assert project["keywords"] == [
        "privacidad",
        "datos-personales",
        "ley-21719",
        "chile",
        "cumplimiento",
        "postgresql",
        "mysql",
    ]
    assert project["urls"] == {
        "Homepage": repository,
        "Source": repository,
        "Issues": f"{repository}/issues",
    }
    assert sorted(project["classifiers"]) == [
        "Development Status :: 3 - Alpha",
        "Environment :: Console",
        "Operating System :: OS Independent",
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3.11",
        "Programming Language :: Python :: 3.12",
        "Programming Language :: Python :: 3.13",
        "Topic :: Security",
    ]


def test_hatch_build_settings(settings):
    hatch = settings["tool"]["hatch"]
    assert hatch["version"]["path"] == PACKAGE_INIT.relative_to(ROOT).as_posix()
    targets = hatch["build"]["targets"]
    assert targets["sdist"]["only-include"] == [
        "src/rastro", "LICENSE", "NOTICE", "README.md", "pyproject.toml",
    ]
    assert targets["wheel"]["packages"] == ["src/rastro"]


def test_package_constants(settings):
    module = ast.parse(PACKAGE_INIT.read_text(encoding="utf-8"))
    literals = {
        target.id: statement.value.value
        for statement in module.body
        if isinstance(statement, ast.Assign) and isinstance(statement.value, ast.Constant)
        for target in statement.targets
        if isinstance(target, ast.Name)
    }
    assert not any(isinstance(node, (ast.Import, ast.ImportFrom)) for node in ast.walk(module))
    assert literals["__version__"] == rastro.__version__
    assert literals["DIST_NAME"] == rastro.DIST_NAME == settings["project"]["name"]
    Version(rastro.__version__)


def test_distribution_name_has_a_single_source_literal():
    paths = {
        path
        for path in (ROOT / "src").rglob("*")
        if path.is_file() and "__pycache__" not in path.parts and b"rastro-cl" in path.read_bytes()
    }
    assert paths == {PACKAGE_INIT}


def test_apache_license_text():
    license_text = (ROOT / "LICENSE").read_bytes().replace(b"\r\n", b"\n")
    assert b"Apache License" in license_text
    assert b"Version 2.0" in license_text
    assert hashlib.sha256(license_text).hexdigest() == (
        "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30"
    )


def test_notice_contains_ine_attribution():
    notice = (ROOT / "NOTICE").read_text(encoding="utf-8")
    source = (ROOT / SOURCE).read_text(encoding="utf-8")
    assert "rastro" in notice.splitlines()
    assert "Copyright 2026 alesobDPL" in notice
    assert "El código de rastro se distribuye bajo la licencia Apache-2.0." in notice
    assert "Instituto Nacional de Estadística" in notice
    assert "CC BY 4.0" in notice
    assert "Estos CSV del INE no se distribuyen bajo la licencia Apache-2.0." in notice
    assert "\n".join(source.splitlines()[:2]) in notice


def test_built_wheel_metadata(tmp_path):
    pytest.importorskip(
        "hatchling.__about__", minversion="1.27", reason="hatchling no está disponible sin red.",
    )
    result = subprocess.run(
        [sys.executable, "-m", "pip", "wheel", ".", "--no-deps", "--no-build-isolation",
         "--no-index", "--no-cache-dir", "--disable-pip-version-check", "-w", str(tmp_path)],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=120, check=False,
    )
    assert result.returncode == 0, result.stderr
    (wheel,) = tmp_path.glob("*.whl")
    with ZipFile(wheel) as archive:
        (metadata_path,) = [
            name for name in archive.namelist() if name.endswith(".dist-info/METADATA")
        ]
        metadata = BytesParser(policy=policy.default).parsebytes(archive.read(metadata_path))

    assert metadata["Name"] == rastro.DIST_NAME
    assert metadata["Version"] == rastro.__version__
    assert metadata["Summary"] == DESCRIPTION
    assert metadata["License-Expression"] == LICENSE_EXPRESSION
    assert sorted(metadata.get_all("License-File", [])) == sorted(LICENSE_FILES)
    assert "Author-email" not in metadata
