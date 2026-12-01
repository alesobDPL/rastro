import json

import pytest
from pydantic import ValidationError

from eval.evaluate import LabelRow, evaluate, load_scan


@pytest.fixture
def document():
    return {
        "rastro_version": "0.1.0",
        "started_at": "2026-11-30T00:00:00Z",
        "finished_at": "2026-11-30T00:00:00Z",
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


@pytest.mark.parametrize("version", ["1", "2", "3", "4"])
def test_load_scan_returns_v4(document, version):
    scan = load_scan(json.dumps(document | {"schema_version": version}))
    assert scan.schema_version == "4"


def test_load_scan_accepts_mysql_in_v4(document):
    document["source"]["engine"] = "mysql"
    scan = load_scan(json.dumps(document | {"schema_version": "4"}))
    assert scan.source.engine == "mysql"


def test_load_scan_rejects_unknown_field_in_v3(document):
    document["settings"]["unknown"] = None
    with pytest.raises(ValidationError) as error:
        load_scan(json.dumps(document | {"schema_version": "3"}))
    assert [(item["loc"], item["type"]) for item in error.value.errors()] == [
        (("settings", "unknown"), "extra_forbidden"),
    ]


def test_v3_and_v4_have_identical_metrics(document):
    labels = [LabelRow("taller", "prototipos", "firma", "dev", True, False, "", "")]
    legacy = load_scan(json.dumps(document | {"schema_version": "3"}))
    current = load_scan(json.dumps(document | {"schema_version": "4"}))
    metrics = evaluate(current, labels)
    assert evaluate(legacy, labels) == metrics
    assert metrics.splits["dev"].tp == 1


def test_load_scan_rejects_unknown_version(document):
    with pytest.raises(ValidationError) as error:
        load_scan(json.dumps(document | {"schema_version": "5"}))
    assert [(item["loc"], item["type"]) for item in error.value.errors()] == [
        (("schema_version",), "literal_error"),
    ]
