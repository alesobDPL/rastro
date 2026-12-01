import csv
import json

import pytest
from typer.testing import CliRunner

from rastro.cli import app
from tests.unit.report.scans import make_scan, make_table

RUNNER = CliRunner()
OLD = "El escaneo es de una versión anterior; vuelve a escanear con esta versión de Rastro."
INVALID = "El JSON del escaneo no es válido."


@pytest.mark.parametrize("fmt", ["html", "md", "csv"])
def test_report_supports_v3_and_v4(tmp_path, fmt):
    path = tmp_path / "scan.json"
    document = json.loads(make_scan(make_table()).to_json())
    args = ["report", str(path), "-f", fmt]

    document["schema_version"] = "3"
    path.write_text(json.dumps(document), encoding="utf-8")
    postgres_v3 = RUNNER.invoke(app, args)
    assert postgres_v3.exit_code == 0

    document["schema_version"] = "4"
    path.write_text(json.dumps(document), encoding="utf-8")
    postgres_v4 = RUNNER.invoke(app, args)
    assert postgres_v4.exit_code == 0
    assert postgres_v4.stdout_bytes == postgres_v3.stdout_bytes

    document["source"]["engine"] = "mysql"
    path.write_text(json.dumps(document), encoding="utf-8")
    mysql = RUNNER.invoke(app, args)
    assert mysql.exit_code == 0

    if fmt == "html":
        assert "<dt>Motor</dt><dd>postgresql</dd>" in postgres_v3.stdout
        assert "<dt>Motor</dt><dd>mysql</dd>" in mysql.stdout
    elif fmt == "md":
        assert "| postgresql |" in postgres_v3.stdout
        assert "| mysql |" in mysql.stdout
    else:
        rows = list(csv.DictReader(mysql.stdout_bytes.decode("utf-8-sig").splitlines()))
        assert rows and all(row["table"] == document["tables"][0]["name"] for row in rows)
        assert mysql.stdout_bytes == postgres_v3.stdout_bytes


@pytest.mark.parametrize(("version", "message"), [("1", OLD), ("2", OLD), ("5", INVALID)])
def test_report_rejects_unsupported_versions(tmp_path, version, message):
    path = tmp_path / "scan.json"
    document = json.loads(make_scan(make_table()).to_json())
    document["schema_version"] = version
    path.write_text(json.dumps(document), encoding="utf-8")
    result = RUNNER.invoke(app, ["report", str(path)])
    assert result.exit_code == 2
    assert result.stderr == message + "\n"
