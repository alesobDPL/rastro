from __future__ import annotations

import json
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory

from eval.dataset.build import DEFAULT_SEED, SchemaSpec, build_dataset
from eval.evaluate import LabelRow, _ArgumentParser, _Confusion, _HelpFormatter, load_labels
from rastro.migrations.check import build_check
from rastro.migrations.files import collect_files
from rastro.migrations.models import Dialect, FailOn, FileStatus, MigrationCheck, MigrationColumn
from rastro.migrations.records import CheckOptions
from rastro.migrations.sql_reader import read_sql
from rastro.models import Status

_SPLITS = ("dev", "holdout")
_OPTIONS = CheckOptions(Dialect.POSTGRES, "public", FailOn.NONE, ("*.sql",))


class _IncompleteCheck(Exception):
    pass


def _schema_ddl(schema: SchemaSpec) -> str:
    statements = []
    for table in schema.tables:
        columns = ", ".join(f"{column.name} {column.sql_type}" for column in table.columns)
        statements.append(f"CREATE TABLE {schema.name}.{table.name} ({columns});\n")
    return "".join(statements)


def _check_schemas(schemas: Sequence[SchemaSpec]) -> MigrationCheck:
    started_at = datetime.now(UTC)
    columns_expected = sum(len(table.columns) for schema in schemas for table in schema.tables)
    with TemporaryDirectory() as directory:
        root = Path(directory)
        paths = []
        for index, schema in enumerate(schemas):
            path = f"migration-{index}.sql"
            (root / path).write_text(_schema_ddl(schema), encoding="utf-8", newline="\n")
            paths.append(path)

        report = build_check(
            collect_files(paths, root=root, include=_OPTIONS.include),
            read=partial(
                read_sql, dialect=_OPTIONS.dialect, default_schema=_OPTIONS.default_schema,
            ),
            options=_OPTIONS,
            config=None,
            base_config=None,
            compare_with_base=False,
            started_at=started_at,
        )

    analyzed_paths = {file.path for file in report.files if file.status == FileStatus.ANALYZED}
    if (
        report.summary.columns_seen != columns_expected
        or len(report.files) != len(paths)
        or analyzed_paths != set(paths)
    ):
        raise _IncompleteCheck
    return report


def _evaluate_split(
    split: str,
    labels: Sequence[LabelRow],
    columns: dict[tuple[str, str, str], MigrationColumn],
) -> dict:
    confusion = _Confusion()
    ambiguous = ambiguous_personal = sensitive_labeled = 0
    private = split != "dev"
    false_positives = []
    false_negatives = []

    for label in labels:
        key = (label.schema, label.table, label.column)
        column = columns.get(key)
        predicted_personal = column is not None and column.status == Status.PERSONAL
        sensitive_labeled += label.sensitive
        sensitive_hit = label.sensitive and column is not None and column.sensitive
        confusion.record(label.personal, predicted_personal, sensitive_hit)

        if column is not None and column.status == Status.AMBIGUOUS:
            ambiguous += 1
            ambiguous_personal += label.personal
        if not private and predicted_personal != label.personal:
            errors = false_positives if predicted_personal else false_negatives
            errors.append(".".join(key))

    metrics = confusion.scores(sensitive_labeled)
    metrics.pop("f1")
    metrics.update(ambiguous=ambiguous, ambiguous_personal=ambiguous_personal)
    if not private:
        metrics.update(
            false_positives=sorted(false_positives),
            false_negatives=sorted(false_negatives),
        )
    return metrics


def main(argv: Sequence[str] | None = None) -> int:
    parser = _ArgumentParser(
        description="Mide la detección de datos personales en las migraciones sintéticas.",
        add_help=False,
        formatter_class=_HelpFormatter,
    )
    required = parser.add_argument_group("Argumentos posicionales")
    required.add_argument(
        "labels", type=Path, metavar="LABELS.csv", help="Archivo CSV de etiquetas",
    )
    options = parser.add_argument_group("Opciones")
    options.add_argument("-h", "--help", action="help", help="Muestra esta ayuda y sale")
    options.add_argument("--seed", type=int, default=DEFAULT_SEED, metavar="N", help="Semilla")
    options.add_argument(
        "-o", dest="output", type=Path, metavar="SALIDA.json", help="Archivo JSON de métricas",
    )
    args = parser.parse_args(argv)

    try:
        labels = [label for label in load_labels(args.labels) if label.split in _SPLITS]
    except OSError:
        print("No se pudo leer el archivo de etiquetas.", file=sys.stderr)
        return 1
    except ValueError:
        print("El archivo de etiquetas no es válido.", file=sys.stderr)
        return 1

    schemas = [schema for schema in build_dataset(args.seed).schemas if schema.split in _SPLITS]
    try:
        report = _check_schemas(schemas)
    except OSError:
        print("No se pudieron preparar los archivos temporales de migraciones.", file=sys.stderr)
        return 1
    except _IncompleteCheck:
        print("El análisis de las migraciones quedó incompleto.", file=sys.stderr)
        return 1

    columns = {
        (column.schema_name, column.table, column.column): column for column in report.columns
    }
    schema_splits = {schema.name: schema.split for schema in schemas}
    labels_by_split: dict[str, list[LabelRow]] = {split: [] for split in _SPLITS}
    for label in labels:
        if schema_splits.get(label.schema) == label.split:
            labels_by_split[label.split].append(label)
    splits = {
        split: _evaluate_split(split, split_labels, columns)
        for split, split_labels in labels_by_split.items()
    }
    output = json.dumps({"splits": splits}, ensure_ascii=False, indent=2) + "\n"
    try:
        if args.output is None:
            sys.stdout.write(output)
        else:
            args.output.write_text(output, encoding="utf-8", newline="\n")
    except OSError:
        print("No se pudo guardar el archivo de métricas.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
