import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from rastro.code.models import CodeFinding, CodeScan, CodeSource, export_json_schema
from tests.unit.report.scans import make_scan

SCHEMA = Path(__file__).resolve().parents[3] / "schemas" / "code-scan-v1.schema.json"


def scan_document():
    return {
        "kind": "code",
        "schema_version": "1",
        "rastro_version": "0.1",
        "started_at": "2026-12-06T12:00:00Z",
        "finished_at": "2026-12-06T12:00:01Z",
        "source": {"root_name": "example"},
        "settings": {
            "semgrep_version": "1.188.0",
            "rules_sha256": "a" * 64,
            "languages": [],
            "excluded": [],
            "inventory": None,
        },
        "summary": {
            "files_scanned": 0,
            "files_with_errors": {"parse": 0, "timeout": 0, "other": 0},
            "files_skipped": {"too_large": 0},
            "findings": 0,
            "by_category": {"pii_in_logs": 0, "pii_to_third_party": 0},
            "sensitive_findings": 0,
            "nosemgrep_ignored": 0,
        },
        "findings": [],
        "recommendations": [],
    }


def log_finding():
    return {
        "rule_id": "rastro.python.logging",
        "kind": "pii_in_logs",
        "sink": "logging",
        "path": "app/a.py",
        "line_start": 3,
        "line_end": 4,
        "language": "python",
        "data_categories": ["identifier"],
        "sensitive": False,
        "confidence": 0.9,
        "matched_as": "name",
        "names": ["rut"],
        "recommendations": ["redact_logs"],
    }


@pytest.fixture
def populated_document():
    document = scan_document()
    third_party = log_finding() | {
        "rule_id": "rastro.js.segment",
        "kind": "pii_to_third_party",
        "sink": "segment",
        "path": "web/b.ts",
        "line_start": 7,
        "line_end": 7,
        "language": "typescript",
        "data_categories": ["sensitive", "contact"],
        "sensitive": True,
        "matched_as": "inventory",
        "names": ["diagnostico", "email"],
        "recommendations": ["review_third_party"],
    }
    document["settings"]["languages"] = ["python", "typescript"]
    document["settings"]["inventory"] = {"sha256": "b" * 64, "names": 2}
    document["findings"] = [log_finding(), third_party]
    document["summary"].update(
        files_scanned=2,
        findings=2,
        by_category={"pii_in_logs": 1, "pii_to_third_party": 1},
        sensitive_findings=1,
    )
    document["recommendations"] = [
        {"id": "redact_logs", "title": "Redactar registros", "text": "Enmascarar el dato."},
        {
            "id": "review_third_party",
            "title": "Revisar el envío",
            "text": "Usar un identificador seudónimo.",
        },
    ]
    return document


def assert_round_trip(document):
    scan = CodeScan.model_validate(document)
    serialized = scan.to_json()
    assert serialized.startswith('{\n  "kind": "code",')
    assert json.loads(serialized) == document
    assert CodeScan.from_json(serialized) == scan


def test_empty_scan_round_trip():
    assert_round_trip(scan_document())


def test_populated_scan_round_trip(populated_document):
    assert_round_trip(populated_document)


def test_finding_rejects_extra_evidence_and_hides_its_value():
    evidence = "VALOR_FICTICIO"
    with pytest.raises(ValidationError, match="evidence") as exc_info:
        CodeFinding.model_validate(log_finding() | {"evidence": evidence})
    assert evidence not in str(exc_info.value)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("names", ["Rut"]),
        ("names", ["a" * 65]),
        ("names", list("abcdef")),
        ("names", ["rut", "rut"]),
        ("path", "/abs.py"),
        ("path", r"a\b.py"),
        ("path", "a/../b.py"),
        ("path", "C:/x.py"),
        ("path", "./a.py"),
        ("path", "a//b.py"),
        ("path", ""),
        ("line_start", 0),
        ("line_end", 2),
        ("data_categories", []),
        ("data_categories", ["identifier", "identifier"]),
        ("rule_id", "semgrep.python.logging"),
        ("confidence", -0.01),
        ("confidence", 1.01),
        ("recommendations", ["redact_logs2"]),
    ],
)
def test_finding_rejects_invalid_fields(field, value):
    with pytest.raises(ValidationError, match=field):
        CodeFinding.model_validate(log_finding() | {field: value})


@pytest.mark.parametrize("root_name", ["", "a" * 256, "/tmp/example", r"C:\example"])
def test_source_rejects_invalid_root_name(root_name):
    with pytest.raises(ValidationError, match="root_name"):
        CodeSource(root_name=root_name)


@pytest.mark.parametrize(("field", "value"), [("kind", "code2"), ("schema_version", "2")])
def test_scan_rejects_invalid_discriminator(field, value):
    with pytest.raises(ValidationError, match=field):
        CodeScan.model_validate(scan_document() | {field: value})


@pytest.mark.parametrize(
    "location_overrides",
    [
        {},
        {"path": "app/a.py", "rule_id": "rastro.js.a"},
        {"path": "app/a.py", "line_start": 3, "rule_id": "rastro.python.z"},
    ],
)
def test_scan_rejects_unsorted_findings(populated_document, location_overrides):
    first, second = populated_document["findings"]
    populated_document["findings"] = [second | location_overrides, first]
    with pytest.raises(ValidationError, match="orden"):
        CodeScan.model_validate(populated_document)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("findings", 1),
        ("by_category", {"pii_in_logs": 1, "pii_to_third_party": 0}),
        ("by_category", {"pii_in_logs": 2, "pii_to_third_party": 0}),
        ("sensitive_findings", 0),
    ],
)
def test_scan_rejects_inconsistent_summary(populated_document, field, value):
    populated_document["summary"][field] = value
    with pytest.raises(ValidationError, match=field):
        CodeScan.model_validate(populated_document)


def test_scan_requires_files_skipped():
    document = scan_document()
    del document["summary"]["files_skipped"]

    with pytest.raises(ValidationError) as exc_info:
        CodeScan.model_validate(document)
    error, = exc_info.value.errors()
    assert error["loc"] == ("summary", "files_skipped")
    assert error["type"] == "missing"


@pytest.mark.parametrize("files_skipped, field, error_type", [
    ({"too_large": -1}, "too_large", "greater_than_equal"),
    ({"too_large": 0, "extra": 0}, "extra", "extra_forbidden"),
])
def test_scan_rejects_invalid_files_skipped(files_skipped, field, error_type):
    document = scan_document()
    document["summary"]["files_skipped"] = files_skipped

    with pytest.raises(ValidationError) as exc_info:
        CodeScan.model_validate(document)
    error, = exc_info.value.errors()
    assert error["loc"] == ("summary", "files_skipped", field)
    assert error["type"] == error_type


def test_scan_rejects_missing_recommendation(populated_document):
    populated_document["recommendations"].pop()
    with pytest.raises(ValidationError, match="recomendaciones"):
        CodeScan.model_validate(populated_document)


def test_scan_rejects_duplicate_recommendation(populated_document):
    catalog = populated_document["recommendations"]
    catalog.append(catalog[0].copy())
    with pytest.raises(ValidationError, match="duplicados"):
        CodeScan.model_validate(populated_document)


def test_scan_rejects_unused_recommendation(populated_document):
    populated_document["findings"][0]["recommendations"] = []
    with pytest.raises(ValidationError, match="recomendaciones"):
        CodeScan.model_validate(populated_document)


def test_schema_matches_export(tmp_path):
    exported = tmp_path / SCHEMA.name
    export_json_schema(exported)
    assert exported.read_bytes().replace(b"\r\n", b"\n") == SCHEMA.read_bytes().replace(
        b"\r\n", b"\n"
    )


def schema_property_names(node):
    if isinstance(node, dict):
        yield from node.get("properties", {})
        for value in node.values():
            yield from schema_property_names(value)
    elif isinstance(node, list):
        for item in node:
            yield from schema_property_names(item)


def test_schema_has_no_source_content_fields():
    schema = json.loads(SCHEMA.read_bytes())
    forbidden = {"evidence", "lines", "snippet", "code", "message"}
    assert forbidden.isdisjoint(schema_property_names(schema))


def test_code_scan_rejects_database_scan():
    with pytest.raises(ValidationError, match="schema_version"):
        CodeScan.from_json(make_scan().to_json())
