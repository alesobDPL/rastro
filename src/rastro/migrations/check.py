from collections.abc import Callable, Sequence
from datetime import UTC, datetime

from rastro import __version__
from rastro.config import ConfigKeys, LoadedConfig, config_keys
from rastro.detection.classify import classify_column
from rastro.detection.detect import detect_column
from rastro.detection.thresholds import CONFIDENCE_THRESHOLD
from rastro.migrations.models import (
    Classification,
    ConfigRef,
    FailOn,
    FileStatus,
    MigrationCheck,
    MigrationColumn,
    MigrationFile,
    MigrationSettings,
    MigrationSummary,
    Outcome,
    Unrecognized,
)
from rastro.migrations.records import CheckOptions, CollectedFile, ExtractedColumn, ReadResult
from rastro.models import Category, Status


def _config_classification(
    column: ExtractedColumn, keys: ConfigKeys | None, base_keys: ConfigKeys | None
) -> tuple[Classification, Category | None, bool]:
    if keys is None:
        return Classification.UNCLASSIFIED, None, False

    table_key = (column.schema, column.table)
    column_key = (*table_key, column.column)
    personal = keys.personal.get(column_key)
    if personal is not None:
        is_new = base_keys is None or column_key not in base_keys.personal
        return Classification.DECLARED_PERSONAL, personal.category, is_new
    if column_key in keys.column_marks:
        is_new = base_keys is None or column_key not in base_keys.column_marks
        return Classification.MARKED_NOT_PERSONAL, None, is_new
    if table_key in keys.table_marks:
        is_new = base_keys is None or table_key not in base_keys.table_marks
        return Classification.MARKED_NOT_PERSONAL, None, is_new
    return Classification.UNCLASSIFIED, None, False


def classify_extracted(
    column: ExtractedColumn,
    path: str,
    *,
    keys: ConfigKeys | None,
    base_keys: ConfigKeys | None,
    compare_with_base: bool,
) -> MigrationColumn | None:
    detections = detect_column(table=column.table, column=column.column, samples=[]).detections
    verdict = classify_column(detections, column=column.column, is_text=column.is_text, samples=[])
    if verdict.status == Status.NOT_PERSONAL:
        return None

    qualifying = [item for item in detections if item.confidence >= CONFIDENCE_THRESHOLD]
    classification, declared_category, is_new = _config_classification(column, keys, base_keys)
    return MigrationColumn(
        path=path,
        line=column.line,
        schema=column.schema,
        table=column.table,
        column=column.column,
        data_type=column.data_type,
        operation=column.operation,
        status=verdict.status,
        sensitive=verdict.sensitive,
        categories=verdict.categories,
        subcategories=list(dict.fromkeys(
            item.subcategory for item in qualifying if item.subcategory is not None
        )),
        rule_ids=list(dict.fromkeys(item.rule_id for item in qualifying)),
        classification=classification,
        declared_category=declared_category,
        classified_in_this_pr=compare_with_base and is_new,
    )


def _summarize(
    files: list[MigrationFile],
    columns: list[MigrationColumn],
    columns_seen: int,
    fail_on: FailOn,
) -> MigrationSummary:
    unclassified = [
        column for column in columns if column.classification == Classification.UNCLASSIFIED
    ]
    unclassified_personal = [column for column in unclassified if column.status == Status.PERSONAL]
    unclassified_sensitive = sum(column.sensitive for column in unclassified_personal)

    if (fail_on == FailOn.SENSITIVE and unclassified_sensitive) or (
        fail_on == FailOn.PERSONAL and unclassified_personal
    ):
        outcome = Outcome.FAIL
    elif unclassified:
        outcome = Outcome.WARN
    else:
        outcome = Outcome.PASS

    return MigrationSummary(
        files=len(files),
        analyzed_files=sum(file.status == FileStatus.ANALYZED for file in files),
        columns_seen=columns_seen,
        personal=sum(column.status == Status.PERSONAL for column in columns),
        sensitive=sum(column.sensitive for column in columns),
        ambiguous=sum(column.status == Status.AMBIGUOUS for column in columns),
        unclassified=len(unclassified),
        unclassified_sensitive=unclassified_sensitive,
        outcome=outcome,
    )


def build_check(
    files: Sequence[CollectedFile],
    *,
    read: Callable[[str], ReadResult],
    options: CheckOptions,
    config: LoadedConfig | None,
    base_config: LoadedConfig | None,
    compare_with_base: bool,
    started_at: datetime,
) -> MigrationCheck:
    keys = config_keys(config) if config is not None else None
    base_keys = config_keys(base_config) if base_config is not None and compare_with_base else None
    config_ref = None
    if config is not None:
        config_ref = ConfigRef(
            file_name=config.file_name,
            sha256=config.sha256,
            personal_entries=len(config.config.personal),
            not_personal_marks=len(config.config.not_personal),
        )

    migration_files = []
    columns = []
    columns_seen = 0
    for file in files:
        if file.status != FileStatus.ANALYZED:
            migration_files.append(
                MigrationFile(path=file.path, status=file.status, statements=0, unrecognized=[])
            )
            continue

        assert file.text is not None, "Falta el texto del archivo analizado."
        result = read(file.text)
        migration_files.append(
            MigrationFile(
                path=file.path,
                status=file.status,
                statements=result.statements,
                unrecognized=[
                    Unrecognized(line=item.line, kind=item.kind) for item in result.unrecognized
                ],
            )
        )
        columns_seen += len(result.columns)
        for extracted in result.columns:
            column = classify_extracted(
                extracted,
                file.path,
                keys=keys,
                base_keys=base_keys,
                compare_with_base=compare_with_base,
            )
            if column is not None:
                columns.append(column)

    settings = MigrationSettings(
        dialect=options.dialect,
        default_schema=options.default_schema,
        fail_on=options.fail_on,
        include=list(options.include),
        config=config_ref,
        base_config_sha256=base_config.sha256 if base_config is not None else None,
    )
    summary = _summarize(migration_files, columns, columns_seen, options.fail_on)
    return MigrationCheck(
        schema_version="1",
        rastro_version=__version__,
        started_at=started_at,
        finished_at=datetime.now(UTC),
        settings=settings,
        files=migration_files,
        columns=columns,
        summary=summary,
    )


def exit_code(outcome: Outcome) -> int:
    return 3 if outcome == Outcome.FAIL else 0


def summary_line(check: MigrationCheck) -> str:
    to_review = sum(
        column.status == Status.AMBIGUOUS and column.classification == Classification.UNCLASSIFIED
        for column in check.columns
    )
    unclassified_personal = check.summary.unclassified - to_review
    return (
        f"{check.summary.columns_seen} columnas nuevas: "
        f"{unclassified_personal} sin clasificar, {to_review} por revisar."
    )
