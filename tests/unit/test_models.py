import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from pydantic import ValidationError

from rastro import models
from rastro.models import (
    Category,
    Column,
    Detector,
    Finding,
    Scan,
    Sensitivity,
    Settings,
    Source,
    Status,
    Summary,
    Suppression,
    Table,
)


@pytest.fixture
def scan() -> Scan:
    finding = Finding(
        category=Category.CONTACT,
        sensitivity=Sensitivity.LOW,
        confidence=0.9,
        detector=Detector.NAME,
        rule_id="name.email",
        evidence="email",
    )
    column = Column(
        name="email",
        data_type="text",
        nullable=True,
        null_ratio=0.0,
        status=Status.PERSONAL,
        sensitive=False,
        categories=[Category.CONTACT],
        masked_samples=["a***@e***.example"],
        findings=[finding],
        suppressed=[Suppression(rule_id="name.contact", context="id", detector=Detector.NAME)],
    )
    return Scan(
        rastro_version="0.1.0",
        started_at=datetime(2026, 11, 27, 9, 0, tzinfo=timezone(timedelta(hours=-3))),
        finished_at=datetime(2026, 11, 27, 12, 1),
        source=Source(engine="postgresql", host=None, port=None, database="rastro", user="rastro"),
        settings=Settings(sample_size=10, schemas=["public"], excluded_tables=[], layers=["name"]),
        summary=Summary(tables=1, columns=1, personal=1, sensitive=0, ambiguous=0, failed_tables=0),
        tables=[
            Table(
                schema_name="public",
                name="contacts",
                estimated_rows=10,
                sampled_rows=10,
                error=None,
                columns=[column],
            )
        ],
    )


def test_scan_roundtrip(scan: Scan) -> None:
    text = scan.to_json()
    payload = json.loads(text)
    assert payload["started_at"] == "2026-11-27T12:00:00Z"
    assert payload["finished_at"] == "2026-11-27T12:01:00Z"
    assert Scan.from_json(text) == scan


def test_table_serializes_schema_alias(scan: Scan) -> None:
    table = json.loads(scan.to_json())["tables"][0]
    assert table["schema"] == "public"
    assert "schema_name" not in table


def test_schema_version_is_4(scan: Scan) -> None:
    payload = json.loads(scan.to_json())
    assert payload["schema_version"] == "4"
    assert Scan.from_json(json.dumps(payload)) == scan

    for version in ("1", "2", "3", "5"):
        payload["schema_version"] = version
        with pytest.raises(ValidationError, match="schema_version"):
            Scan.from_json(json.dumps(payload))


def test_llm_fields_default_null(scan: Scan) -> None:
    payload = json.loads(scan.to_json())
    assert payload["settings"]["llm"] is None
    assert payload["summary"]["llm"] is None
    assert all(c["llm_review"] is None for table in payload["tables"] for c in table["columns"])


@pytest.fixture
def llm_settings():
    return {
        "provider": "openai", "model": "modelo-ficticio", "effort": "low",
        "max_usd": 1.5, "max_columns": 3, "prompt_version": "p1",
        "prices_verified_at": date(2026, 11, 27), "dry_run": False,
    }


def test_llm_roundtrip(scan, llm_settings):
    scan.settings.layers = ["name", "pattern", "llm"]
    scan.settings.llm = models.LLMSettings(**llm_settings)
    scan.summary.llm = models.LLMSummary(
        candidate_columns=1, sent_columns=1, calls=1, failed_calls=0, invalid_items=0,
        upgraded_columns=1, skipped_budget=0, skipped_limit=0, input_tokens=79,
        cached_input_tokens=0, output_tokens=50, reasoning_tokens=0, cost_usd=0.05,
        stopped_by_budget=False, duration_s=0.2,
    )
    column = scan.tables[0].columns[0]
    column.llm_review = models.LLMReview(outcome="upgraded", reason="table_context")
    column.findings.append(Finding(
        category="contact", sensitivity="low", confidence=0.9, detector="llm",
        rule_id="llm", evidence="table_context",
    ))
    text = scan.to_json()
    assert json.loads(text)["settings"]["llm"]["prices_verified_at"] == "2026-11-27"
    assert Scan.from_json(text) == scan


def test_llm_settings_rejects_unknown_provider(llm_settings):
    with pytest.raises(ValidationError, match="provider"):
        models.LLMSettings(**{**llm_settings, "provider": "otro"})


def test_llm_review_rejects_unknown_outcome():
    with pytest.raises(ValidationError, match="outcome"):
        models.LLMReview(outcome="desconocido", reason=None)


def test_llm_review_requires_nullable_reason_and_forbids_extras():
    assert models.LLMReview(outcome="error", reason=None).reason is None
    with pytest.raises(ValidationError, match="reason"):
        models.LLMReview(outcome="error")
    with pytest.raises(ValidationError, match="unexpected"):
        models.LLMReview(outcome="error", reason=None, unexpected=True)


def test_extra_field_rejected(scan: Scan) -> None:
    column = scan.tables[0].columns[0].model_dump()
    with pytest.raises(ValidationError, match="unexpected_field"):
        Column.model_validate({**column, "unexpected_field": True})


def test_masked_samples_max_3(scan: Scan) -> None:
    column = scan.tables[0].columns[0].model_dump()
    with pytest.raises(ValidationError, match="masked_samples"):
        Column.model_validate({**column, "masked_samples": ["a*", "b*", "c*", "d*"]})


def test_confidence_range(scan: Scan) -> None:
    finding = scan.tables[0].columns[0].findings[0].model_dump()
    for confidence in (-0.1, 1.2):
        with pytest.raises(ValidationError, match="confidence"):
            Finding.model_validate({**finding, "confidence": confidence})


def test_password_not_a_field() -> None:
    assert "password" not in Source.model_fields


def test_json_schema_file_up_to_date() -> None:
    schema_path = Path(__file__).resolve().parents[2] / "schemas" / "scan-v4.schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    assert schema == Scan.model_json_schema(by_alias=True)
    definitions = schema["$defs"]
    assert definitions["Dismissal"]["properties"]["marked_by"]["anyOf"] == [
        {"type": "string", "maxLength": 100},
        {"type": "null"},
    ]
    counters = definitions["ConfigSettings"]["properties"]
    assert counters["marks"]["minimum"] == counters["applied"]["minimum"] == 0


def test_v2_schema_file_frozen():
    path = Path(__file__).resolve().parents[2] / "schemas" / "scan-v2.schema.json"
    schema = json.loads(path.read_text(encoding="utf-8"))
    assert schema["properties"]["schema_version"]["const"] == "2"
    assert schema["$defs"]["Detector"]["enum"] == ["name", "pattern", "llm"]
    assert {"LLMSettings", "LLMSummary", "LLMReview"} <= schema["$defs"].keys()


def test_v1_schema_file_frozen():
    path = Path(__file__).resolve().parents[2] / "schemas" / "scan-v1.schema.json"
    schema = json.loads(path.read_text(encoding="utf-8"))
    assert schema["properties"]["schema_version"]["const"] == "1"
    assert schema["$defs"]["Detector"]["enum"] == ["name", "pattern"]


def test_v3_defaults(scan):
    payload = json.loads(scan.to_json())
    table = payload["tables"][0]
    column = table["columns"][0]
    assert table["risk"] is column["risk"] is column["dismissal"] is None
    assert payload["recommendations"] == column["recommendations"] == []
    assert payload["settings"]["config"] is payload["settings"]["risk_model_version"] is None
    assert payload["summary"]["dismissed"] == 0
    assert payload["summary"]["risk"] == dict.fromkeys(
        ("columns", "tables"), dict.fromkeys(("critical", "high", "medium", "low"), 0),
    )


@pytest.fixture
def v3_payload(scan):
    payload = json.loads(scan.to_json())
    table = payload["tables"][0]
    column = table["columns"][0]
    table["risk"] = {"score": 60, "level": "high"}
    column.update(
        risk={"score": 60, "level": "high", "factors": [
            {"code": "sensitivity_high", "points": 60},
        ]},
        recommendations=["review"],
    )
    table["columns"].append(column | {
        "name": "pieza",
        "risk": None,
        "recommendations": [],
        "dismissal": {
            "scope": "column", "reason": "Nombre de pieza", "marked_by": "operador",
            "marked_at": "2026-11-30",
        },
    })
    payload["summary"]["columns"] = len(table["columns"])
    payload["recommendations"] = [{"id": "review", "title": "Revisa", "text": "Revisa el acceso."}]
    payload["summary"].update(dismissed=1, risk={"columns": {"high": 1}, "tables": {"high": 1}})
    payload["settings"].update(
        risk_model_version="1",
        config={"file_name": "rastro.yml", "sha256": "f" * 64, "marks": 2, "applied": 1,
                "stale": [{"schema": "taller", "table": "piezas", "column": None}]},
    )
    return payload


def test_v3_populated_roundtrip(v3_payload):
    scan = Scan.from_json(json.dumps(v3_payload))
    assert Scan.from_json(scan.to_json()) == scan
    assert scan.tables[0].columns[0].risk.factors[0].points == 60
    assert scan.tables[0].columns[1].dismissal.reason == "Nombre de pieza"
    assert scan.settings.config.stale[0].schema_name == "taller"
    assert scan.summary.risk.columns.high == 1


@pytest.mark.parametrize("marked_by", [None, "x" * 100])
def test_dismissal_accepts_valid_marked_by(marked_by):
    dismissal = models.Dismissal(scope="column", reason="Nombre de pieza", marked_by=marked_by)
    assert dismissal.marked_by == marked_by


def test_config_settings_accepts_zero_counters(v3_payload):
    config = models.ConfigSettings(**{**v3_payload["settings"]["config"], "marks": 0, "applied": 0})
    assert config.marks == config.applied == 0


@pytest.mark.parametrize(("path", "value", "error"), [
    (("tables", 0, "columns", 1, "dismissal", "marked_by"), "x" * 101, "marked_by"),
    (("settings", "config", "marks"), -1, "marks"),
    (("settings", "config", "applied"), -1, "applied"),
    (("tables", 0, "risk", "score"), -1, "score"),
    (("tables", 0, "columns", 0, "risk", "score"), 101, "score"),
    (("tables", 0, "columns", 0, "risk", "level"), "unknown", "level"),
    (("tables", 0, "columns", 0, "risk", "factors", 0, "points"), -1, "points"),
    *((("tables", 0, "columns", 1, "dismissal", "reason"), reason, "reason")
      for reason in ("", " ", "x" * 201)),
    (("settings", "config", "file_name"), "folder/rastro.yml", "file_name"),
    (("settings", "config", "file_name"), r"folder\rastro.yml", "file_name"),
    (("settings", "config", "sha256"), "F" * 64, "sha256"),
    (("tables", 0, "columns", 0, "recommendations"), ["unknown"], "catálogo"),
    (("recommendations",), [{"id": "review", "title": "", "text": ""}] * 2, "duplicados"),
])
def test_v3_rejects_invalid_fields(v3_payload, path, value, error):
    target = v3_payload
    for part in path[:-1]:
        target = target[part]
    target[path[-1]] = value
    with pytest.raises(ValidationError, match=error):
        Scan.from_json(json.dumps(v3_payload))


@pytest.mark.parametrize("key", ["a b", "<x>", "", "a" * 65])
def test_recommendation_rejects_invalid_id(key):
    with pytest.raises(ValidationError, match="id"):
        models.Recommendation(id=key, title="Medida", text="Texto")


@pytest.mark.parametrize("key", ["safe-id", "-cmd", "a" * 64])
def test_recommendation_accepts_valid_id(key):
    assert models.Recommendation(id=key, title="Medida", text="Texto").id == key


@pytest.mark.parametrize("field", ["critical", "high", "medium", "low"])
def test_risk_counts_are_nonnegative(field):
    assert getattr(models.RiskCounts(**{field: 0}), field) == 0
    with pytest.raises(ValidationError, match=field):
        models.RiskCounts(**{field: -1})


def test_summary_dismissed_is_nonnegative(scan):
    data = scan.summary.model_dump()
    assert Summary.model_validate(data | {"dismissed": 0}).dismissed == 0
    with pytest.raises(ValidationError, match="dismissed"):
        Summary.model_validate(data | {"dismissed": -1})


@pytest.mark.parametrize("extra", [
    {"risk": {"level": "high", "score": 65, "factors": []}},
    {"recommendations": ["safe-id"]},
])
def test_dismissed_column_rejects_risk_and_recommendations(scan, extra):
    data = scan.tables[0].columns[0].model_dump()
    dismissal = {"scope": "column", "reason": "demo"}
    assert Column.model_validate(data | {"dismissal": dismissal}).dismissal is not None
    with pytest.raises(ValidationError, match="Una columna marcada no puede tener riesgo"):
        Column.model_validate(data | {"dismissal": dismissal} | extra)


def test_unmarked_column_accepts_risk_and_recommendations(scan):
    data = scan.tables[0].columns[0].model_dump()
    column = Column.model_validate(data | {
        "risk": {"level": "high", "score": 65, "factors": []},
        "recommendations": ["safe-id"],
    })
    assert column.risk.score == 65 and column.recommendations == ["safe-id"]


def test_readme_documents_report_thresholds():
    readme = Path(__file__).resolve().parents[2] / "README.md"
    section = readme.read_text(encoding="utf-8").split("## Reportes y rastro.yml", 1)[1]
    section = section.split("\n## ", 1)[0]
    assert "bajo < 35 · medio 35–59 · alto 60–79 · crítico ≥ 80" in section
    assert "\x60risk_model_version\x60 1" in section
    assert "El reporte los lleva escritos y no los lee del escaneo" in section
