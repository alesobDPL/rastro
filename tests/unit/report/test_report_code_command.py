import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from rastro.cli import app
from rastro.report.code_csv import render_code_csv
from rastro.report.code_html import render_code_html
from rastro.report.code_markdown import render_code_markdown
from rastro.report.code_view import build_code_view
from tests.unit.report.code_scans import make_code_finding, make_code_scan
from tests.unit.report.scans import make_scan

RUNNER = CliRunner()
INVALID_CODE = "El JSON del escaneo de código no es válido."
CODE_ONLY_WITH_BASE = "--code solo se usa con un escaneo de base."
CSV_PER_DOCUMENT = "El CSV es por documento; genera uno por archivo"
UNREADABLE_CODE = "No se pudo leer el archivo de escaneo de código."
OUTPUT_IS_SCAN = "El archivo de salida no puede ser el del escaneo."
INVALID_BASE = "El JSON del escaneo no es válido."
OLD_BASE = "El escaneo es de una versión anterior; vuelve a escanear con esta versión de Rastro."
SENTINEL_PATH = "SENTINEL_PATH.json"
SENTINEL_JSON = "SENTINEL_JSON"


@pytest.fixture
def base_file(tmp_path):
    path = tmp_path / "scan.json"
    path.write_text(make_scan().to_json(), encoding="utf-8")
    return path


def assert_error(result, exit_code, message):
    assert result.exit_code == exit_code
    assert result.stdout_bytes == b""
    assert result.stderr == message + "\n"
    assert SENTINEL_PATH not in result.stderr
    assert SENTINEL_JSON not in result.stderr


def forbid_read(*args, **kwargs):
    pytest.fail("Se intentó leer un archivo de escaneo antes de validar los argumentos")


@pytest.mark.parametrize("fmt", ["html", "md", "csv"])
def test_code_report_formats(tmp_path, fmt):
    scan = make_code_scan(make_code_finding("app.py", sensitive=True))
    path = tmp_path / "code.json"
    path.write_text(scan.to_json(), encoding="utf-8")
    view = build_code_view(scan)
    if fmt == "csv":
        expected = render_code_csv(scan)
    else:
        renderer = render_code_html if fmt == "html" else render_code_markdown
        expected = (renderer(view).rstrip("\r\n") + "\n").encode("utf-8")

    format_args = [] if fmt == "html" else ["-f", fmt]
    result = RUNNER.invoke(app, ["report", str(path), *format_args])

    assert result.exit_code == 0
    assert result.stdout_bytes == expected


@pytest.mark.parametrize("version", ["1", "2", "4", 1])
def test_invalid_primary_code_uses_code_error(tmp_path, version):
    path = tmp_path / SENTINEL_PATH
    path.write_text(json.dumps({
        "kind": "code", "schema_version": version, "source": SENTINEL_JSON,
    }), encoding="utf-8")

    assert_error(RUNNER.invoke(app, ["report", str(path)]), 2, INVALID_CODE)


def test_code_primary_rejects_code_option_before_validation(tmp_path):
    path = tmp_path / SENTINEL_PATH
    path.write_text('{"kind":"code","schema_version":"4","source":"SENTINEL_JSON"}',
                    encoding="utf-8")
    unreadable = tmp_path / "missing.json"

    result = RUNNER.invoke(app, ["report", str(path), "--code", str(unreadable)])

    assert_error(result, 2, CODE_ONLY_WITH_BASE)


def test_code_option_rejects_csv_before_reading_inputs(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "read_bytes", forbid_read)
    monkeypatch.setattr(Path, "read_text", forbid_read)
    primary = tmp_path / "missing.json"
    code = tmp_path / SENTINEL_PATH

    result = RUNNER.invoke(app, ["report", str(primary), "--code", str(code), "-f", "csv"])

    assert_error(result, 2, CSV_PER_DOCUMENT)


@pytest.mark.parametrize("directory", [False, True], ids=["missing", "directory"])
def test_unreadable_code_attachment(base_file, tmp_path, directory):
    path = tmp_path / SENTINEL_PATH
    if directory:
        path.mkdir()

    result = RUNNER.invoke(app, ["report", str(base_file), "--code", str(path)])

    assert_error(result, 1, UNREADABLE_CODE)


@pytest.mark.parametrize("case", ["broken", "nested", "other_kind", "other_version", "invalid"])
def test_invalid_code_attachment(base_file, tmp_path, case):
    path = tmp_path / SENTINEL_PATH
    data = make_code_scan().model_dump(mode="json")
    data["source"]["root_name"] = SENTINEL_JSON
    if case == "broken":
        payload = '{"source":"SENTINEL_JSON"'
    elif case == "nested":
        payload = "[" * 200_000 + '"SENTINEL_JSON"' + "]" * 200_000
    else:
        if case == "other_kind":
            data["kind"] = "other"
        elif case == "other_version":
            data["schema_version"] = "4"
        else:
            data.pop("summary")
        payload = json.dumps(data)
    path.write_text(payload, encoding="utf-8")

    result = RUNNER.invoke(app, ["report", str(base_file), "--code", str(path)])

    assert_error(result, 2, INVALID_CODE)


@pytest.mark.parametrize(("payload", "message"), [
    (SENTINEL_JSON, INVALID_BASE),
    ('{"schema_version":"2","source":"SENTINEL_JSON"}', OLD_BASE),
    ('{"schema_version":"4","source":"SENTINEL_JSON"}', INVALID_BASE),
])
def test_primary_errors_precede_reading_code(base_file, tmp_path, payload, message):
    base_file.write_text(payload, encoding="utf-8")
    path = tmp_path / SENTINEL_PATH

    result = RUNNER.invoke(app, ["report", str(base_file), "--code", str(path)])

    assert_error(result, 2, message)


@pytest.mark.parametrize("fmt", ["html", "csv"])
@pytest.mark.parametrize("hardlink", [False, True], ids=["same_path", "hardlink"])
def test_output_cannot_replace_code_attachment(base_file, tmp_path, monkeypatch, fmt, hardlink):
    path = tmp_path / SENTINEL_PATH
    original = SENTINEL_JSON.encode()
    path.write_bytes(original)
    output = path
    if hardlink:
        output = tmp_path / "link.json"
        output.hardlink_to(path)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_bytes", forbid_read)
        patch.setattr(Path, "read_text", forbid_read)
        result = RUNNER.invoke(app, [
            "report", str(base_file), "--code", str(path), "-o", str(output), "-f", fmt,
        ])

    assert_error(result, 2, OUTPUT_IS_SCAN)
    assert path.read_bytes() == output.read_bytes() == original
