import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from rastro.cli import app
from tests.unit.report.scans import make_scan, make_table

RUNNER = CliRunner()
INVALID = "El JSON del escaneo no es válido."
OLD = "El escaneo es de una versión anterior; vuelve a escanear con esta versión de Rastro."
UNEXPECTED = "Ocurrió un error inesperado al generar el reporte."
READ_ERROR = "No se pudo leer el archivo de escaneo."
WRITE_ERROR = "No se pudo escribir el archivo de salida."


@pytest.fixture
def scan_file(tmp_path):
    path = tmp_path / "SENTINEL_PATH.json"
    path.write_text(make_scan(make_table()).to_json(), encoding="utf-8")
    return path


@pytest.mark.parametrize(("fmt", "prefix"), [("md", b"# "), ("csv", b"\xef\xbb\xbf")])
def test_file_and_stdout(scan_file, tmp_path, fmt, prefix):
    args = ["report", str(scan_file), "-f", fmt]
    result = RUNNER.invoke(app, args)
    assert result.exit_code == 0
    assert result.stdout_bytes.startswith(prefix)
    target = tmp_path / "reporte"
    saved = RUNNER.invoke(app, [*args, "-o", str(target)])
    assert saved.exit_code == 0 and saved.stdout_bytes == b""
    assert target.read_bytes() == result.stdout_bytes


def test_default_html(scan_file, monkeypatch):
    def render(view):
        assert view.header.database == "pedidos"
        return "<p>Reporte</p>\n\n"

    monkeypatch.setattr("rastro.report.html.render_html", render)
    result = RUNNER.invoke(app, ["report", str(scan_file)])
    assert result.exit_code == 0 and result.stdout_bytes == b"<p>Reporte</p>\n"


@pytest.mark.parametrize(("payload", "message"), [
    ('{"schema_version":"1","other":"SENTINEL_JSON"}', OLD),
    ('{"schema_version":"2"}', OLD), ('{"schema_version":"4"}', INVALID),
    ('{"schema_version":"3","other":"SENTINEL_JSON"}', INVALID),
    ('{"schema_version": []}', INVALID), ('SENTINEL_JSON', INVALID),
])
def test_invalid_scan(scan_file, payload, message):
    scan_file.write_text(payload, encoding="utf-8")
    result = RUNNER.invoke(app, ["report", str(scan_file)])
    assert result.exit_code == 2 and result.stderr == message + "\n"


@pytest.mark.parametrize(("subpath", "message"), [
    ("no-existe/out", "La carpeta del archivo de salida no existe. Créala antes de escanear."),
    (".", "La ruta de salida es una carpeta; indica un archivo."),
])
def test_output_checked_first(tmp_path, monkeypatch, subpath, message):
    def unread(*args, **kwargs):
        pytest.fail("Se intentó leer antes de comprobar la salida")

    monkeypatch.setattr(Path, "read_bytes", unread)
    monkeypatch.setattr(Path, "read_text", unread)
    result = RUNNER.invoke(app, ["report", "SENTINEL_PATH", "-o", str(tmp_path / subpath)])
    assert result.exit_code == 2 and result.stderr == message + "\n"


def test_read_error(tmp_path):
    for path in (tmp_path / "SENTINEL_PATH", tmp_path):
        result = RUNNER.invoke(app, ["report", str(path)])
        assert result.exit_code == 1 and result.stderr == READ_ERROR + "\n"


def test_write_error(scan_file, monkeypatch):
    def denied(*args):
        raise PermissionError("SENTINEL_PATH")

    monkeypatch.setattr(Path, "write_bytes", denied)
    result = RUNNER.invoke(app, ["report", str(scan_file), "-f", "md", "-o", str(scan_file)])
    assert result.exit_code == 1 and result.stderr == WRITE_ERROR + "\n"


def test_unexpected_error(scan_file, monkeypatch):
    def broken_renderer(view):
        raise RuntimeError("SENTINEL_BOOM")

    monkeypatch.setattr("rastro.report.html.render_html", broken_renderer)
    result = RUNNER.invoke(app, ["report", str(scan_file)])
    assert result.exit_code == 1
    assert "SENTINEL_BOOM" not in result.stdout
    assert "SENTINEL_BOOM" not in result.stderr
    assert result.stderr == UNEXPECTED + "\n"


def test_help():
    result = RUNNER.invoke(app, ["report", "--help"])
    assert result.exit_code == 0 and "ESCANEO.json" in result.stdout


def test_report_imports_are_isolated():
    subprocess.run(
        [sys.executable, "-c",
         "import rastro.report.view, rastro.report.markdown, rastro.report.csv_report, "
         "rastro.report.command, sys; assert not "
         "{'rastro.risk','rastro.detection','rastro.llm','rastro.connectors','jinja2'} "
         "& set(sys.modules)"],
        check=True,
    )
