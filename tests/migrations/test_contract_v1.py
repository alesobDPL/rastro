import json
from importlib.util import find_spec
from pathlib import Path

import pytest
from pydantic import ValidationError

from rastro.migrations.models import MigrationCheck, MigrationColumn, export_json_schema

SCHEMA = Path(__file__).resolve().parents[2] / "schemas" / "migration-check-v1.schema.json"


@pytest.fixture
def document():
    path = "migrations/001_profiles.sql"
    personal = {
        "path": path,
        "line": 1,
        "schema": "public",
        "table": "profiles",
        "column": "diagnosis",
        "data_type": "text",
        "operation": "create_table",
        "status": "personal",
        "sensitive": True,
        "categories": ["sensitive"],
        "subcategories": ["health"],
        "rule_ids": ["diagnosis"],
        "classification": "declared_personal",
        "declared_category": "sensitive",
        "classified_in_this_pr": True,
    }
    ambiguous = personal | {
        "line": 4,
        "column": "notes",
        "data_type": None,
        "operation": "rename_column",
        "status": "ambiguous",
        "sensitive": False,
        "categories": [],
        "subcategories": [],
        "rule_ids": [],
        "classification": "unclassified",
        "declared_category": None,
        "classified_in_this_pr": False,
    }
    return {
        "schema_version": "1",
        "rastro_version": "0.1",
        "started_at": "2026-12-14T12:00:00Z",
        "finished_at": "2026-12-14T12:00:01Z",
        "settings": {
            "dialect": "postgres",
            "default_schema": "public",
            "fail_on": "sensitive",
            "include": ["migrations/*.sql"],
            "config": {
                "file_name": "rastro.yml",
                "sha256": "a" * 64,
                "personal_entries": 1,
                "not_personal_marks": 0,
            },
            "base_config_sha256": "b" * 64,
        },
        "files": [
            {
                "path": path,
                "status": "analyzed",
                "statements": 3,
                "unrecognized": [{"line": 5, "kind": "create_as"}],
            },
            {
                "path": "migrations/002_link.sql",
                "status": "skipped_symlink",
                "statements": 0,
                "unrecognized": [],
            },
        ],
        "columns": [personal, ambiguous],
        "summary": {
            "files": 2,
            "analyzed_files": 1,
            "columns_seen": 2,
            "personal": 1,
            "sensitive": 1,
            "ambiguous": 1,
            "unclassified": 1,
            "unclassified_sensitive": 0,
            "outcome": "warn",
        },
    }


@pytest.mark.parametrize("with_config", [True, False])
def test_migration_check_round_trip(document, with_config):
    if not with_config:
        document["settings"].update(config=None, base_config_sha256=None)

    check = MigrationCheck.model_validate(document)
    serialized = check.to_json()
    assert serialized.startswith('{\n  "schema_version": "1",')
    assert json.loads(serialized) == document
    assert MigrationCheck.model_validate_json(serialized) == check

    if find_spec("jsonschema") is not None:
        import jsonschema

        jsonschema.validate(json.loads(serialized), json.loads(SCHEMA.read_bytes()))


def test_column_rejects_not_personal(document):
    column = document["columns"][0] | {"status": "not_personal"}
    with pytest.raises(ValidationError, match="status") as exc_info:
        MigrationColumn.model_validate(column)
    assert "not_personal" not in str(exc_info.value)


@pytest.mark.parametrize(
    "location",
    [
        (),
        ("settings",),
        ("settings", "config"),
        ("files", 0),
        ("files", 0, "unrecognized", 0),
        ("columns", 0),
        ("summary",),
    ],
)
def test_models_reject_extra_evidence_and_hide_its_value(document, location):
    target = document
    for key in location:
        target = target[key]
    target["evidence"] = "VALOR_FICTICIO"

    with pytest.raises(ValidationError, match="evidence") as exc_info:
        MigrationCheck.model_validate(document)

    error, = exc_info.value.errors(include_input=False)
    assert error["type"] == "extra_forbidden"
    assert error["loc"] == (*location, "evidence")
    assert "VALOR_FICTICIO" not in str(exc_info.value)


@pytest.mark.parametrize(
    ("location", "field", "value"),
    [
        (("settings", "config"), "personal_entries", -1),
        (("settings", "config"), "not_personal_marks", -1),
        (("files", 0), "statements", -1),
        (("files", 0), "path", "/001_profiles.sql"),
        (("files", 0, "unrecognized", 0), "line", 0),
        (("columns", 0), "line", 0),
        (("columns", 0), "path", r"migrations\001_profiles.sql"),
        (("columns", 0), "data_type", "x" * 65),
        (("summary",), "unclassified_sensitive", -1),
    ],
)
def test_models_reject_out_of_range_values(document, location, field, value):
    target = document
    for key in location:
        target = target[key]
    target[field] = value

    with pytest.raises(ValidationError, match=field):
        MigrationCheck.model_validate(document)


def test_schema_matches_export(tmp_path):
    exported = tmp_path / SCHEMA.name
    export_json_schema(exported)
    assert exported.read_bytes().replace(b"\r\n", b"\n") == SCHEMA.read_bytes().replace(
        b"\r\n", b"\n"
    )
