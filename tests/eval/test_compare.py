from datetime import UTC, datetime
from pathlib import Path

import pytest

from eval.compare import Difference, compare, main
from eval.evaluate import load_labels
from rastro.models import Category, Detector, RiskCounts, RiskSummary, Scan, Status


@pytest.fixture
def scans():
    scan = Scan.model_validate({
        "rastro_version": "1.0",
        "started_at": "2026-12-01T12:00:00Z",
        "finished_at": "2026-12-01T12:01:00Z",
        "source": {
            "engine": "postgresql", "host": None, "port": None,
            "database": "dataset", "user": "reader",
        },
        "settings": {
            "sample_size": 200, "schemas": ["dataset"], "excluded_tables": [],
            "layers": ["name", "pattern"],
        },
        "summary": {
            "tables": 1, "columns": 1, "personal": 1, "sensitive": 0,
            "ambiguous": 0, "failed_tables": 0,
        },
        "tables": [{
            "schema": "dataset", "name": "people", "estimated_rows": 120,
            "sampled_rows": 120, "error": None,
            "columns": [{
                "name": "email", "data_type": "text", "nullable": True, "null_ratio": 0,
                "status": "personal", "sensitive": False,
                "categories": ["contact", "identifier"], "masked_samples": ["SENTINEL_A_SAMPLE"],
                "findings": [{
                    "category": "contact", "sensitivity": "low", "confidence": 0.9,
                    "detector": "name", "rule_id": "email_name", "evidence": "SENTINEL_A_EVIDENCE",
                }],
                "suppressed": [{
                    "rule_id": "other_rule", "context": "column_name", "detector": "pattern",
                }],
                "recommendations": ["review"],
            }],
        }],
        "recommendations": [
            {"id": "review", "title": "Revisar", "text": "Revisar el acceso."},
            {"id": "restrict", "title": "Restringir", "text": "Restringir el acceso."},
        ],
    })
    return scan, scan.model_copy(deep=True)


def _write_scans(directory: Path, a: Scan, b: Scan) -> list[str]:
    paths = [directory / "a.json", directory / "b.json"]
    for path, scan in zip(paths, (a, b), strict=True):
        path.write_text(scan.to_json(), encoding="utf-8")
    return [str(path) for path in paths]


def _assert_reports(output: str, difference: Difference) -> None:
    assert any(
        difference.where in line and difference.field in line for line in output.splitlines()
    )


def _assert_difference(scans, difference, tmp_path, capsys):
    assert compare(*scans, None) == [difference]
    assert main([*_write_scans(tmp_path, *scans), "--no-labels"]) == 1
    captured = capsys.readouterr()
    _assert_reports(captured.out, difference)
    assert "SENTINEL" not in captured.out + captured.err


def test_ignores_engine_metadata_and_private_values(scans, tmp_path, monkeypatch, capsys):
    a, b = scans
    b.source.engine = "mysql"
    b.source.host = "another-host"
    b.started_at = datetime(2026, 12, 2, tzinfo=UTC)
    b.finished_at = datetime(2026, 12, 2, 1, tzinfo=UTC)
    table = b.tables[0]
    table.estimated_rows = None
    column = table.columns[0]
    column.data_type = "varchar"
    column.masked_samples = ["SENTINEL_B_SAMPLE"]
    column.findings[0].evidence = "SENTINEL_B_EVIDENCE"
    monkeypatch.chdir(tmp_path)

    assert compare(a, b, None) == []
    assert main([*_write_scans(tmp_path, a, b), "--no-labels"]) == 0
    captured = capsys.readouterr()
    assert "equivalentes" in captured.out
    ignored = next(line for line in captured.out.splitlines() if "ignorados" in line)
    for field in (
        "source", "started_at", "finished_at", "data_type", "estimated_rows",
        "masked_samples", "evidence",
    ):
        assert field in ignored
    assert "SENTINEL" not in captured.out + captured.err
    assert not Path("eval/results").exists()


@pytest.mark.parametrize("missing_side", [0, 1])
def test_column_presence(scans, missing_side, tmp_path, capsys):
    scans[missing_side].tables[0].columns.clear()
    _assert_difference(scans, Difference("dataset.people.email", "column"), tmp_path, capsys)


@pytest.mark.parametrize(("field", "value"), [
    ("status", Status.AMBIGUOUS),
    ("sensitive", True),
    ("categories", [Category.IDENTIFIER]),
    ("nullable", False),
    ("recommendations", ["restrict"]),
])
def test_column_fields(scans, field, value, tmp_path, capsys):
    setattr(scans[1].tables[0].columns[0], field, value)
    _assert_difference(scans, Difference("dataset.people.email", field), tmp_path, capsys)


@pytest.mark.parametrize("field", ["findings", "suppressed"])
@pytest.mark.parametrize(("key", "value"), [("detector", Detector.LLM), ("rule_id", "new_rule")])
def test_detector_rule_identity(scans, field, key, value, tmp_path, capsys):
    setattr(getattr(scans[1].tables[0].columns[0], field)[0], key, value)
    _assert_difference(scans, Difference("dataset.people.email", field), tmp_path, capsys)


def test_categories_and_detector_rules_compare_as_sets(scans, tmp_path, capsys):
    left, right = (scan.tables[0].columns[0] for scan in scans)
    left.findings.append(left.findings[0].model_copy(update={"rule_id": "alternate"}))
    left.suppressed.append(left.suppressed[0].model_copy(update={"rule_id": "alternate"}))
    right.categories = [*reversed(left.categories), left.categories[0]]
    right.findings = [*reversed(left.findings), left.findings[0].model_copy(
        update={"confidence": 0.1, "evidence": "SENTINEL_DIFFERENT_EVIDENCE"},
    )]
    right.suppressed = [*reversed(left.suppressed), left.suppressed[0].model_copy(
        update={"context": "SENTINEL_CONTEXT"},
    )]

    assert compare(*scans, None) == []
    assert main([*_write_scans(tmp_path, *scans), "--no-labels"]) == 0
    captured = capsys.readouterr()
    assert "SENTINEL" not in captured.out + captured.err


def test_recommendation_text_is_ignored(scans):
    a, b = scans
    b.recommendations[0].text = "SENTINEL_TEXT"
    b.recommendations[0].title = "SENTINEL_TITLE"
    assert compare(a, b, None) == []


def test_recommendation_catalog_ids(scans, tmp_path, capsys):
    scans[1].recommendations[1].id = "replace"
    _assert_difference(scans, Difference("scan", "recommendations"), tmp_path, capsys)


def test_sampled_rows(scans, tmp_path, capsys):
    scans[1].tables[0].sampled_rows -= 1
    _assert_difference(scans, Difference("dataset.people", "sampled_rows"), tmp_path, capsys)


@pytest.mark.parametrize("failed_sides", [(0,), (1,), (0, 1)])
def test_table_error_must_be_null_in_both_scans(scans, failed_sides, tmp_path, capsys):
    for side in failed_sides:
        scans[side].tables[0].error = "SENTINEL_ERROR"
    _assert_difference(scans, Difference("dataset.people", "error"), tmp_path, capsys)


@pytest.mark.parametrize("field", [
    "tables", "columns", "personal", "sensitive", "ambiguous", "failed_tables", "risk",
])
def test_summary_fields(scans, field, tmp_path, capsys):
    value = RiskSummary(columns=RiskCounts(high=1)) if field == "risk" else 2
    setattr(scans[1].summary, field, value)
    _assert_difference(scans, Difference("summary", field), tmp_path, capsys)


def _write_labels(path: Path, split: str, *, personal: bool) -> None:
    flag = "true" if personal else "false"
    content = (
        "schema,table,column,split,personal,sensitive,category,note\n"
        f"dataset,people,email,{split},{flag},false,contact,\n"
    )
    if personal:
        content += f"dataset,people,backup,{split},true,false,contact,\n"
    path.write_text(content, encoding="utf-8")


@pytest.mark.parametrize("split", ["dev", "holdout", "sealed"])
@pytest.mark.parametrize("personal", [False, True], ids=["precision", "recall"])
def test_metrics_by_split(scans, split, personal, tmp_path, capsys):
    if personal:
        # Ambos conservan un verdadero positivo. Solo B omite un segundo positivo.
        for scan in scans:
            columns = scan.tables[0].columns
            columns.append(columns[0].model_copy(deep=True, update={"name": "backup"}))
        scans[1].tables[0].columns[1].status = Status.NOT_PERSONAL
        column_name = "backup"
    else:
        scans[1].tables[0].columns[0].status = Status.NOT_PERSONAL
        column_name = "email"
    labels_path = tmp_path / "labels.csv"
    _write_labels(labels_path, split, personal=personal)

    expected = Difference(f"metrics.{split}", "recall" if personal else "precision")
    assert compare(*scans, load_labels(labels_path)) == [
        Difference(f"dataset.people.{column_name}", "status"), expected,
    ]
    assert main([*_write_scans(tmp_path, *scans), "--labels", str(labels_path)]) == 1
    _assert_reports(capsys.readouterr().out, expected)


def test_default_labels_and_no_labels(scans, tmp_path, monkeypatch, capsys):
    scans[1].tables[0].columns[0].status = Status.AMBIGUOUS
    monkeypatch.chdir(tmp_path)
    labels_path = Path("eval/dataset/labels.csv")
    labels_path.parent.mkdir(parents=True)
    _write_labels(labels_path, "sealed", personal=True)
    paths = _write_scans(tmp_path, *scans)

    assert main(paths) == 1
    _assert_reports(capsys.readouterr().out, Difference("metrics.sealed", "recall"))
    labels_path.unlink()
    assert main([*paths, "--no-labels"]) == 1
    unlabeled = capsys.readouterr()
    _assert_reports(unlabeled.out, Difference("dataset.people.email", "status"))
    assert "metrics." not in unlabeled.out
    assert not unlabeled.err


def test_differences_are_sorted_by_location_and_field(scans, tmp_path, capsys):
    a, b = scans
    for scan in scans:
        columns = scan.tables[0].columns
        columns.insert(0, columns[0].model_copy(deep=True, update={"name": "zebra"}))
    b.tables[0].columns[0].nullable = False
    b.tables[0].columns[1].status = Status.AMBIGUOUS
    b.tables[0].columns[1].sensitive = True

    expected = [
        Difference("dataset.people.email", "sensitive"),
        Difference("dataset.people.email", "status"),
        Difference("dataset.people.zebra", "nullable"),
    ]
    assert compare(a, b, None) == compare(b, a, None) == expected
    assert main([*_write_scans(tmp_path, *scans), "--no-labels"]) == 1
    lines = [line for line in capsys.readouterr().out.splitlines() if "dataset.people" in line]
    for line, difference in zip(lines, expected, strict=True):
        _assert_reports(line, difference)


@pytest.mark.parametrize("contents", [None, b'{"SENTINEL_SYNTAX"', b'"SENTINEL_SHAPE"', b"\xff"])
def test_unreadable_or_invalid_scan_has_generic_error(
    scans, contents, tmp_path, monkeypatch, capsys,
):
    monkeypatch.chdir(tmp_path)
    first, _ = _write_scans(tmp_path, *scans)
    path = tmp_path / "SENTINEL_FILENAME.json"
    if contents is not None:
        path.write_bytes(contents)

    assert main([first, str(path), "--no-labels"]) == 2
    captured = capsys.readouterr()
    assert not captured.out
    assert "escaneo" in captured.err
    assert "SENTINEL" not in captured.err
    assert not Path("eval/results").exists()


@pytest.mark.parametrize("contents", [None, "SENTINEL_INVALID_LABELS\n"])
def test_unreadable_or_invalid_labels_has_generic_error(scans, contents, tmp_path, capsys):
    path = tmp_path / "SENTINEL_LABELS.csv"
    if contents is not None:
        path.write_text(contents, encoding="utf-8")

    assert main([*_write_scans(tmp_path, *scans), "--labels", str(path)]) == 2
    captured = capsys.readouterr()
    assert not captured.out
    assert "etiquetas" in captured.err
    assert "SENTINEL" not in captured.err
