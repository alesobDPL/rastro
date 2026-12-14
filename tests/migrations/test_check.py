from dataclasses import replace
from datetime import UTC, datetime

import pytest

from rastro import __version__
from rastro.config import LoadedConfig, MarkEntry, PersonalEntry, RastroConfig, config_keys
from rastro.detection.detect import detect_column
from rastro.detection.thresholds import CONFIDENCE_THRESHOLD
from rastro.migrations import check
from rastro.migrations.check import build_check, classify_extracted, exit_code, summary_line
from rastro.migrations.models import (
    Classification,
    ColumnOperation,
    Dialect,
    FailOn,
    FileStatus,
    Outcome,
    UnrecognizedKind,
)
from rastro.migrations.records import (
    CheckOptions,
    CollectedFile,
    ExtractedColumn,
    ReadResult,
    UnrecognizedStatement,
)
from rastro.models import Category, SensitiveSubcategory, Status

PATH = "db/m/001.sql"
STARTED_AT = datetime(2026, 12, 14, tzinfo=UTC)
SQL = "INSERT INTO registros VALUES ('literal_sintetico');"
REASON = "motivo_sintetico"


def extracted(name="diagnostico_mascota", data_type="text"):
    return ExtractedColumn(
        line=2,
        schema="public",
        table="registros",
        column=name,
        data_type=data_type,
        is_text=data_type == "text",
        operation=ColumnOperation.ADD_COLUMN,
    )


def mark(column=None):
    return MarkEntry(schema="public", table="registros", column=column, reason=REASON)


def declaration(column="diagnostico_mascota", category=Category.SENSITIVE):
    return PersonalEntry(
        schema="public", table="registros", column=column, category=category, reason=REASON
    )


def loaded(*, personal=(), marks=(), digest="a" * 64):
    return LoadedConfig(
        "rastro.yml",
        digest,
        RastroConfig(version=1, personal=list(personal), not_personal=list(marks)),
        duplicates=[],
    )


def options(fail_on=FailOn.PERSONAL):
    return CheckOptions(Dialect.POSTGRES, "public", fail_on, ("db/m/*.sql",))


def report_for(*columns, fail_on=FailOn.PERSONAL, config=None, base_config=None, compare=False):
    def read(text):
        assert text == SQL
        return ReadResult(statements=1, columns=columns, unrecognized=())

    return build_check(
        [CollectedFile(PATH, FileStatus.ANALYZED, SQL)],
        read=read,
        options=options(fail_on),
        config=config,
        base_config=base_config,
        compare_with_base=compare,
        started_at=STARTED_AT,
    )


@pytest.mark.parametrize(
    ("fail_on", "outcome", "code"),
    [
        (FailOn.NONE, Outcome.WARN, 0),
        (FailOn.SENSITIVE, Outcome.FAIL, 3),
        (FailOn.PERSONAL, Outcome.FAIL, 3),
    ],
)
def test_sensitive_name_and_policy(fail_on, outcome, code):
    report = report_for(extracted(), fail_on=fail_on)

    (column,) = report.columns
    assert column.model_dump(by_alias=True) == {
        "path": PATH,
        "line": 2,
        "schema": "public",
        "table": "registros",
        "column": "diagnostico_mascota",
        "data_type": "text",
        "operation": ColumnOperation.ADD_COLUMN,
        "status": Status.PERSONAL,
        "sensitive": True,
        "categories": [Category.SENSITIVE],
        "subcategories": [SensitiveSubcategory.HEALTH],
        "rule_ids": ["name.health"],
        "classification": Classification.UNCLASSIFIED,
        "declared_category": None,
        "classified_in_this_pr": False,
    }
    assert report.summary.model_dump() == {
        "files": 1,
        "analyzed_files": 1,
        "columns_seen": 1,
        "personal": 1,
        "sensitive": 1,
        "ambiguous": 0,
        "unclassified": 1,
        "unclassified_sensitive": 1,
        "outcome": outcome,
    }
    assert exit_code(report.summary.outcome) == code
    assert summary_line(report) == "1 columnas nuevas: 1 sin clasificar, 0 por revisar."


def test_personal_declaration_takes_precedence_over_table_mark():
    config = loaded(personal=(declaration(category=Category.CONTACT),), marks=(mark(),))
    report = report_for(extracted(), config=config)

    (column,) = report.columns
    assert column.classification == Classification.DECLARED_PERSONAL
    assert column.declared_category == Category.CONTACT
    assert column.categories == [Category.SENSITIVE]
    assert column.classified_in_this_pr is False
    assert report.summary.personal == report.summary.sensitive == 1
    assert report.summary.unclassified == report.summary.unclassified_sensitive == 0
    assert report.summary.outcome == Outcome.PASS


@pytest.mark.parametrize("marked_column", [None, "diagnostico_mascota"])
def test_not_personal_mark_preserves_detection_and_prevents_failure(marked_column):
    report = report_for(extracted(), config=loaded(marks=(mark(marked_column),)))

    (column,) = report.columns
    assert column.classification == Classification.MARKED_NOT_PERSONAL
    assert column.declared_category is None
    assert column.status == Status.PERSONAL
    assert column.sensitive is True
    assert report.summary.unclassified == 0
    assert report.summary.outcome == Outcome.PASS


@pytest.mark.parametrize(
    ("base", "compare", "expected"),
    [
        (loaded(), True, True),
        (loaded(personal=(declaration(category=Category.CONTACT),)), True, False),
        (loaded(marks=(mark("diagnostico_mascota"),)), True, True),
        (None, True, True),
        (None, False, False),
    ],
)
def test_personal_declaration_compares_its_key_with_base(base, compare, expected):
    report = report_for(
        extracted(),
        config=loaded(personal=(declaration(),)),
        base_config=base,
        compare=compare,
    )

    assert report.columns[0].classified_in_this_pr is expected


@pytest.mark.parametrize(
    ("current_marks", "base_marks", "expected"),
    [
        ((mark(),), (), True),
        ((mark(),), (mark(),), False),
        ((mark(),), (mark("diagnostico_mascota"),), True),
        ((mark("diagnostico_mascota"),), (mark("diagnostico_mascota"),), False),
        ((mark(), mark("diagnostico_mascota")), (mark(),), True),
    ],
)
def test_mark_compares_its_own_scope_with_base(current_marks, base_marks, expected):
    report = report_for(
        extracted(),
        config=loaded(marks=current_marks),
        base_config=loaded(marks=base_marks),
        compare=True,
    )

    assert report.columns[0].classified_in_this_pr is expected


def test_ambiguous_column_warns_even_with_fail_on_personal():
    report = report_for(extracted("notas"), fail_on=FailOn.PERSONAL)

    (column,) = report.columns
    assert column.status == Status.AMBIGUOUS
    assert column.sensitive is False
    assert column.classification == Classification.UNCLASSIFIED
    assert report.summary.ambiguous == report.summary.unclassified == 1
    assert report.summary.personal == report.summary.unclassified_sensitive == 0
    assert report.summary.outcome == Outcome.WARN
    assert exit_code(report.summary.outcome) == 0
    assert summary_line(report) == "1 columnas nuevas: 0 sin clasificar, 1 por revisar."


def test_fail_on_sensitive_only_warns_for_other_personal_columns():
    report = report_for(extracted("email"), fail_on=FailOn.SENSITIVE)

    assert report.summary.personal == report.summary.unclassified == 1
    assert report.summary.sensitive == report.summary.unclassified_sensitive == 0
    assert report.summary.outcome == Outcome.WARN


def test_summary_counts_all_extracted_and_only_unclassified_in_summary_line():
    report = report_for(
        extracted(),
        extracted("notas"),
        extracted("email"),
        extracted("id", "uuid"),
        config=loaded(marks=(mark("notas"), mark("id"))),
    )

    assert [column.column for column in report.columns] == [
        "diagnostico_mascota", "notas", "email"
    ]
    assert report.columns[1].status == Status.AMBIGUOUS
    assert report.columns[1].classification == Classification.MARKED_NOT_PERSONAL
    assert report.summary.columns_seen == 4
    assert report.summary.personal == report.summary.unclassified == 2
    assert report.summary.ambiguous == report.summary.sensitive == 1
    assert report.summary.unclassified_sensitive == 1
    assert summary_line(report) == "4 columnas nuevas: 2 sin clasificar, 0 por revisar."


def test_read_only_analyzed_files_and_keep_each_occurrence():
    second_path = "db/m/003.sql"
    second_sql = "ALTER TABLE registros RENAME COLUMN anterior TO diagnostico_mascota"
    first_column = extracted()
    renamed = replace(
        first_column, line=1, data_type=None, is_text=False, operation=ColumnOperation.RENAME_COLUMN
    )
    results = {
        SQL: ReadResult(2, (first_column,), (UnrecognizedStatement(3, UnrecognizedKind.UNPARSED),)),
        second_sql: ReadResult(1, (renamed,), ()),
    }
    read_texts = []

    def read(text):
        read_texts.append(text)
        return results[text]

    report = build_check(
        [
            CollectedFile(PATH, FileStatus.ANALYZED, SQL),
            CollectedFile("db/m/002.sql", FileStatus.SKIPPED_ENCODING, None),
            CollectedFile(second_path, FileStatus.ANALYZED, second_sql),
        ],
        read=read,
        options=options(FailOn.NONE),
        config=None,
        base_config=None,
        compare_with_base=True,
        started_at=STARTED_AT,
    )

    assert read_texts == [SQL, second_sql]
    first, skipped, second = report.files
    assert (first.path, first.status, first.statements) == (PATH, FileStatus.ANALYZED, 2)
    assert [item.model_dump() for item in first.unrecognized] == [
        {"line": 3, "kind": UnrecognizedKind.UNPARSED}
    ]
    assert skipped.model_dump() == {
        "path": "db/m/002.sql",
        "status": FileStatus.SKIPPED_ENCODING,
        "statements": 0,
        "unrecognized": [],
    }
    assert (second.path, second.status, second.statements) == (second_path, FileStatus.ANALYZED, 1)
    assert [(column.path, column.line, column.operation) for column in report.columns] == [
        (PATH, 2, ColumnOperation.ADD_COLUMN),
        (second_path, 1, ColumnOperation.RENAME_COLUMN),
    ]
    assert report.columns[1].data_type is None
    assert not any(column.classified_in_this_pr for column in report.columns)
    assert report.summary.files == 3
    assert report.summary.analyzed_files == report.summary.columns_seen == 2
    assert report.summary.outcome == Outcome.WARN
    assert exit_code(report.summary.outcome) == 0
    assert "literal_sintetico" not in report.to_json()


def test_empty_file_list_passes():
    def read(_text):
        pytest.fail("No hay archivos para leer.")

    report = build_check(
        [],
        read=read,
        options=options(),
        config=None,
        base_config=None,
        compare_with_base=False,
        started_at=STARTED_AT,
    )

    assert report.files == report.columns == []
    assert report.settings.config is report.settings.base_config_sha256 is None
    assert report.summary.model_dump() == {
        "files": 0,
        "analyzed_files": 0,
        "columns_seen": 0,
        "personal": 0,
        "sensitive": 0,
        "ambiguous": 0,
        "unclassified": 0,
        "unclassified_sensitive": 0,
        "outcome": Outcome.PASS,
    }
    assert exit_code(report.summary.outcome) == 0


def test_report_metadata_uses_loaded_config_counts_without_exposing_reasons():
    config = loaded(personal=(declaration(), declaration()), marks=(mark(), mark()))
    base = loaded(marks=(mark(),), digest="b" * 64)

    report = report_for(extracted(), config=config, base_config=base, compare=True)

    assert report.schema_version == "1"
    assert report.rastro_version == __version__
    assert report.started_at == STARTED_AT
    assert report.finished_at >= report.started_at
    assert report.settings.model_dump() == {
        "dialect": Dialect.POSTGRES,
        "default_schema": "public",
        "fail_on": FailOn.PERSONAL,
        "include": ["db/m/*.sql"],
        "config": {
            "file_name": "rastro.yml",
            "sha256": config.sha256,
            "personal_entries": 2,
            "not_personal_marks": 2,
        },
        "base_config_sha256": base.sha256,
    }
    assert REASON not in report.to_json()


def test_classify_extracted_uses_exact_config_key():
    column = classify_extracted(
        replace(extracted(), schema="privado"),
        PATH,
        keys=config_keys(loaded(personal=(declaration(),), marks=(mark(),))),
        base_keys=None,
        compare_with_base=True,
    )

    assert column is not None
    assert column.classification == Classification.UNCLASSIFIED
    assert column.classified_in_this_pr is False


def test_report_uses_qualifying_name_rules_without_evidence(monkeypatch):
    def detect(*, table, column, samples):
        assert samples == []
        result = detect_column(table=table, column=column, samples=samples)
        (finding,) = result.detections
        qualifying = replace(
            finding, confidence=CONFIDENCE_THRESHOLD, raw_evidence="evidencia_sintetica"
        )
        below_threshold = replace(qualifying, confidence=0.1, rule_id="name.below_threshold")
        result.detections[:] = [qualifying, below_threshold]
        return result

    monkeypatch.setattr(check, "detect_column", detect)
    report = report_for(extracted())

    assert report.columns[0].rule_ids == ["name.health"]
    assert "evidencia_sintetica" not in report.to_json()
