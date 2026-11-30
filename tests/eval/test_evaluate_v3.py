import json
import tomllib
from pathlib import Path

import pytest
from typer.testing import CliRunner

from eval.evaluate import LabelRow, evaluate, load_scan, main
from rastro.cli import app


@pytest.fixture
def v2():
    return {
        "schema_version": "2", "rastro_version": "0.1.0",
        "started_at": "2026-11-30T00:00:00Z", "finished_at": "2026-11-30T00:00:00Z",
        "source": {
            "engine": "postgresql", "host": None, "port": None,
            "database": "taller", "user": "lector",
        },
        "settings": {
            "sample_size": 1, "schemas": ["taller"], "excluded_tables": [], "layers": ["name"],
        },
        "summary": {
            "tables": 1, "columns": 1, "personal": 1, "sensitive": 0,
            "ambiguous": 0, "failed_tables": 0,
        },
        "tables": [{
            "schema": "taller", "name": "prototipos", "estimated_rows": 1,
            "sampled_rows": 1, "error": None,
            "columns": [{
                "name": "firma", "data_type": "text", "nullable": False, "null_ratio": 0,
                "status": "personal", "sensitive": False, "categories": [],
                "masked_samples": [], "findings": [],
            }],
        }],
    }


def test_v2_and_v3_metrics(v2):
    labels = [LabelRow("taller", "prototipos", "firma", "dev", True, False, "", "")]
    legacy = load_scan(json.dumps(v2))
    current = load_scan(json.dumps({**v2, "schema_version": "3"}))
    assert legacy == current
    assert evaluate(legacy, labels) == evaluate(current, labels)
    assert evaluate(current, labels).splits["dev"].tp == 1


def evaluate_file(document, tmp_path):
    scan = tmp_path / "scan.json"
    scan.write_text(json.dumps(document), encoding="utf-8")
    labels = tmp_path / "labels.csv"
    labels.write_text(
        "schema,table,column,split,personal,sensitive,category,note\n"
        "taller,prototipos,firma,dev,true,false,,\n",
        encoding="utf-8",
    )
    return main([str(scan), str(labels), "--results-dir", str(tmp_path / "results")])


@pytest.mark.parametrize(("path", "value"), [
    (("recommendations",), []),
    (("settings", "config"), None),
    (("settings", "risk_model_version"), None),
    (("summary", "dismissed"), 0),
    (("summary", "risk"), {}),
    (("tables", 0, "risk"), None),
    (("tables", 0, "columns", 0, "dismissal"), None),
    (("tables", 0, "columns", 0, "risk"), None),
    (("tables", 0, "columns", 0, "recommendations"), []),
])
def test_rejects_v3_fields_in_v2(v2, tmp_path, capsys, path, value):
    assert load_scan(json.dumps(v2)).schema_version == "3"
    target = v2
    for part in path[:-1]:
        target = target[part]
    target[path[-1]] = value
    assert evaluate_file(v2, tmp_path) == 1
    assert capsys.readouterr().err == "El JSON del escaneo no es válido.\n"


@pytest.mark.parametrize("applied", [0, 1])
def test_v3_marks_keep_metrics(v2, tmp_path, capsys, applied):
    v2["schema_version"] = "3"
    v2["settings"]["config"] = {
        "file_name": "rastro.yml", "sha256": "a" * 64, "marks": 1,
        "applied": applied, "stale": [],
    }
    if applied:
        v2["tables"][0]["columns"][0]["dismissal"] = {
            "scope": "column", "reason": "Firma del prototipo", "marked_by": None,
            "marked_at": None,
        }
    assert evaluate_file(v2, tmp_path) == 0
    report, = (tmp_path / "results").glob("*.json")
    assert json.loads(report.read_text(encoding="utf-8"))["splits"]["dev"]["tp"] == 1
    expected = "Aviso. Este escaneo aplicó 1 marcas de rastro.yml; no es una medición limpia.\n"
    assert capsys.readouterr().err == (expected if applied else "")


def test_report_command_registered():
    runner = CliRunner()
    help_result = runner.invoke(app, ["report", "--help"], color=False)
    assert help_result.exit_code == 0
    assert "-f" in help_result.stdout and "-o" in help_result.stdout
    result = runner.invoke(app, ["report", "x.json"])
    assert result.exit_code == 1
    assert result.stderr == "No se pudo leer el archivo de escaneo.\n"


def test_jinja_is_a_base_dependency():
    project = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert "jinja2>=3.1" in project["dependencies"]
