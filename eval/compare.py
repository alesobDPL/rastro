from __future__ import annotations

import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from eval.evaluate import (
    LabelRow,
    SplitMetrics,
    _ArgumentParser,
    _HelpFormatter,
    evaluate,
    load_labels,
    load_scan,
)
from rastro.models import Column, Scan

_DEFAULT_LABELS = Path("eval/dataset/labels.csv")
_IGNORED_FIELDS = (
    "source", "started_at", "finished_at", "data_type", "estimated_rows",
    "masked_samples", "evidence",
)
_SUMMARY_FIELDS = (
    "tables", "columns", "personal", "sensitive", "ambiguous", "failed_tables", "risk",
)
_METRIC_FIELDS = ("precision", "recall")


@dataclass(frozen=True)
class Difference:
    where: str
    field: str


def _column_fields(column: Column) -> dict[str, object]:
    return {
        "status": column.status,
        "sensitive": column.sensitive,
        "categories": set(column.categories),
        "findings": {(item.detector, item.rule_id) for item in column.findings},
        "suppressed": {(item.detector, item.rule_id) for item in column.suppressed},
        "nullable": column.nullable,
        "recommendations": column.recommendations,
    }


def _compare_columns(a: Scan, b: Scan) -> list[Difference]:
    left, right = (
        {
            (table.schema_name, table.name, column.name): column
            for table in scan.tables
            for column in table.columns
        }
        for scan in (a, b)
    )
    differences = [Difference(".".join(key), "column") for key in left.keys() ^ right.keys()]
    for key in left.keys() & right.keys():
        left_fields = _column_fields(left[key])
        right_fields = _column_fields(right[key])
        differences.extend(
            Difference(".".join(key), field)
            for field, value in left_fields.items()
            if value != right_fields[field]
        )
    return differences


def _compare_tables(a: Scan, b: Scan) -> list[Difference]:
    left, right = (
        {(table.schema_name, table.name): table for table in scan.tables}
        for scan in (a, b)
    )
    differences = [
        Difference(".".join(key), "sampled_rows")
        for key in left.keys() & right.keys()
        if left[key].sampled_rows != right[key].sampled_rows
    ]
    failed_tables = {
        key for tables in (left, right) for key, table in tables.items() if table.error is not None
    }
    differences.extend(Difference(".".join(key), "error") for key in failed_tables)
    return differences


def _compare_metrics(
    a: dict[str, SplitMetrics], b: dict[str, SplitMetrics],
) -> list[Difference]:
    return [
        Difference(f"metrics.{split}", field)
        for split in a.keys() | b.keys()
        for field in _METRIC_FIELDS
        if split not in a or split not in b or getattr(a[split], field) != getattr(b[split], field)
    ]


def compare(a: Scan, b: Scan, labels: Sequence[LabelRow] | None) -> list[Difference]:
    differences = _compare_columns(a, b)
    differences.extend(_compare_tables(a, b))
    differences.extend(
        Difference("summary", field)
        for field in _SUMMARY_FIELDS
        if getattr(a.summary, field) != getattr(b.summary, field)
    )
    if [item.id for item in a.recommendations] != [item.id for item in b.recommendations]:
        differences.append(Difference("scan", "recommendations"))
    if labels is not None:
        differences.extend(_compare_metrics(evaluate(a, labels).splits, evaluate(b, labels).splits))
    return sorted(differences, key=lambda item: (item.where, item.field))


def main(argv: Sequence[str] | None = None) -> int:
    parser = _ArgumentParser(
        prog="python -m eval.compare",
        description="Comprueba la equivalencia entre dos escaneos.",
        add_help=False,
        formatter_class=_HelpFormatter,
    )
    required = parser.add_argument_group("Argumentos posicionales")
    required.add_argument("a", type=Path, metavar="A.json", help="Primer archivo de escaneo")
    required.add_argument("b", type=Path, metavar="B.json", help="Segundo archivo de escaneo")
    options = parser.add_argument_group("Opciones")
    options.add_argument("-h", "--help", action="help", help="Muestra esta ayuda y sale")
    labels_options = options.add_mutually_exclusive_group()
    labels_options.add_argument(
        "--labels", type=Path, default=_DEFAULT_LABELS, metavar="RUTA",
        help=f"Archivo CSV de etiquetas (por defecto, {_DEFAULT_LABELS.as_posix()})",
    )
    labels_options.add_argument(
        "--no-labels", action="store_true", help="Omite la comparación de métricas por partición",
    )
    args = parser.parse_args(argv)

    try:
        a, b = (load_scan(path.read_text(encoding="utf-8")) for path in (args.a, args.b))
    except OSError:
        print("No se pudo leer el archivo de escaneo.", file=sys.stderr)
        return 2
    except (ValueError, RecursionError):
        print("El JSON del escaneo no es válido.", file=sys.stderr)
        return 2

    try:
        labels = None if args.no_labels else load_labels(args.labels)
    except OSError:
        print("No se pudo leer el archivo de etiquetas.", file=sys.stderr)
        return 2
    except ValueError:
        print("El archivo de etiquetas no es válido.", file=sys.stderr)
        return 2

    differences = compare(a, b, labels)
    print("Campos ignorados " + ", ".join(_IGNORED_FIELDS) + ".")
    if not differences:
        print("Escaneos equivalentes.")
        return 0
    print("Diferencias entre los escaneos.")
    for difference in differences:
        print(f"{difference.where} {difference.field}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
