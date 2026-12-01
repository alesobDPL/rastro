from __future__ import annotations

import argparse
import csv
import json
import sys
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from statistics import mean

from rastro.detection.thresholds import CONFIDENCE_THRESHOLD
from rastro.models import Column, Detector, LLMOutcome, Scan, Status, Summary

_LABEL_FIELDS = ["schema", "table", "column", "split", "personal", "sensitive", "category", "note"]
_SPLITS = ("dev", "holdout", "sealed")
_LAYER_BY_DETECTORS = {
    frozenset({Detector.NAME}): "name_only",
    frozenset({Detector.PATTERN}): "pattern_only",
    frozenset({Detector.NAME, Detector.PATTERN}): "both",
}
_SCORE_LABELS = {
    "precision": "precisión", "recall": "exhaustividad", "f1": "F1",
    "sensitive_recall": "sensibles",
}
_ABLATION_LABELS = {"rules_only": "Solo reglas", "rules_llm": "Reglas + IA", "delta": "Diferencia"}
_LAYER_LABELS = {
    "candidates": "Candidatas", "sent": "Enviadas", "sent_ratio": "Porcentaje enviado",
    "upgraded": "Subidas", "upgraded_personal": "Subidas personales", "precision": "Precisión",
    "candidates_personal": "Candidatas personales", "recovered": "Recuperadas",
    "recall": "Exhaustividad",
}
_USAGE_LABELS = {
    "calls": "Llamadas", "failed_calls": "Llamadas fallidas", "invalid_items": "Ítems no válidos",
    "input_tokens": "Tokens de entrada", "cached_input_tokens": "Tokens de entrada en caché",
    "output_tokens": "Tokens de salida", "reasoning_tokens": "Tokens de razonamiento",
    "cost_usd": "Costo (USD)", "cost_per_100_columns": "Costo por 100 columnas (USD)",
    "duration_s": "Duración (s)",
}


@dataclass
class LabelRow:
    schema: str
    table: str
    column: str
    split: str
    personal: bool
    sensitive: bool
    category: str
    note: str


@dataclass
class SplitMetrics:
    split: str
    labeled: int
    tp: int
    fp: int
    fn: int
    tn: int
    precision: float | None
    recall: float | None
    f1: float | None
    sensitive_recall: float | None
    ambiguous: int
    ambiguous_personal: int
    by_layer: dict[str, int]
    suppressions: dict[str, int]
    false_positives: list[str] | None
    false_negatives: list[str] | None
    ablation: dict
    layer: dict | None


@dataclass
class Metrics:
    splits: dict[str, SplitMetrics]
    unlabeled: list[str]
    usage: dict | None


def load_scan(text: str) -> Scan:
    document = json.loads(text)
    if not isinstance(document, dict):
        return Scan.model_validate(document)

    version = document.get("schema_version")
    if version in ("1", "2", "3"):
        document["schema_version"] = "4"
    scan = Scan.model_validate(document)
    if version not in ("1", "2"):
        return scan

    if (
        "recommendations" in scan.model_fields_set
        or {"config", "risk_model_version"} & scan.settings.model_fields_set
        or {"dismissed", "risk"} & scan.summary.model_fields_set
        or any("risk" in table.model_fields_set for table in scan.tables)
        or any(
            {"dismissal", "risk", "recommendations"} & column.model_fields_set
            for table in scan.tables
            for column in table.columns
        )
    ):
        raise ValueError("El escaneo histórico contiene campos de la versión 3.")
    if version == "2":
        return scan

    # model_fields_set distingue un null explícito de un campo ausente en v1.
    if (
        "llm" in scan.settings.model_fields_set
        or "llm" in scan.summary.model_fields_set
        or "llm" in scan.settings.layers
    ):
        raise ValueError("El escaneo de versión 1 contiene datos de IA.")
    for table in scan.tables:
        for column in table.columns:
            if (
                "llm_review" in column.model_fields_set
                or any(item.detector == Detector.LLM for item in column.findings)
                or any(item.detector == Detector.LLM for item in column.suppressed)
            ):
                raise ValueError("El escaneo de versión 1 contiene datos de IA.")
    return scan


def _parse_boolean(value: str) -> bool:
    if value not in ("true", "false"):
        raise ValueError("La etiqueta contiene un valor booleano no válido.")
    return value == "true"


def load_labels(path: Path) -> list[LabelRow]:
    labels = []
    try:
        with path.open(encoding="utf-8", newline="") as stream:
            reader = csv.DictReader(stream, strict=True)
            if reader.fieldnames != _LABEL_FIELDS:
                raise ValueError("El encabezado de las etiquetas no es válido.")
            for row in reader:
                if None in row or None in row.values():
                    raise ValueError("Una fila de etiquetas tiene un número de campos incorrecto.")
                if row["split"] not in _SPLITS:
                    raise ValueError("La etiqueta contiene una partición no válida.")
                labels.append(LabelRow(
                    schema=row["schema"],
                    table=row["table"],
                    column=row["column"],
                    split=row["split"],
                    personal=_parse_boolean(row["personal"]),
                    sensitive=_parse_boolean(row["sensitive"]),
                    category=row["category"],
                    note=row["note"],
                ))
    except (csv.Error, UnicodeDecodeError):
        raise ValueError("El archivo de etiquetas debe ser un CSV válido en UTF-8.") from None
    return labels


def _ratio(numerator: float, denominator: float) -> float | None:
    return numerator / denominator if denominator else None


@dataclass
class _Confusion:
    tp: int = 0
    fp: int = 0
    fn: int = 0
    tn: int = 0
    sensitive_detected: int = 0

    def record(self, personal: bool, predicted: bool, sensitive_hit: bool) -> None:
        if predicted:
            self.tp += personal
            self.fp += not personal
        else:
            self.fn += personal
            self.tn += not personal
        self.sensitive_detected += sensitive_hit

    def scores(self, sensitive_labeled: int) -> dict:
        precision = _ratio(self.tp, self.tp + self.fp)
        recall = _ratio(self.tp, self.tp + self.fn)
        f1 = None
        if precision is not None and recall is not None:
            f1 = _ratio(2 * precision * recall, precision + recall)
        return {
            "tp": self.tp, "fp": self.fp, "fn": self.fn, "tn": self.tn,
            "precision": precision, "recall": recall, "f1": f1,
            "sensitive_recall": _ratio(self.sensitive_detected, sensitive_labeled),
        }


def _layer_metrics(reviews: list[tuple[LabelRow, LLMOutcome]], labeled: int, private: bool) -> dict:
    sent = upgraded_count = upgraded_personal = candidates_personal = 0
    false_positives = []
    false_negatives = []
    for label, outcome in reviews:
        sent += outcome in (LLMOutcome.UPGRADED, LLMOutcome.UNCHANGED, LLMOutcome.ERROR)
        upgraded = outcome == LLMOutcome.UPGRADED
        upgraded_count += upgraded
        upgraded_personal += upgraded and label.personal
        candidates_personal += label.personal
        if not private and upgraded != label.personal:
            errors = false_positives if upgraded else false_negatives
            errors.append(f"{label.schema}.{label.table}.{label.column}")
    return {
        "candidates": len(reviews), "sent": sent, "sent_ratio": _ratio(sent, labeled),
        "upgraded": upgraded_count, "upgraded_personal": upgraded_personal,
        "precision": _ratio(upgraded_personal, upgraded_count),
        "candidates_personal": candidates_personal,
        "recovered": upgraded_personal, "recall": _ratio(upgraded_personal, candidates_personal),
        "false_positives": None if private else sorted(false_positives),
        "false_negatives": None if private else sorted(false_negatives),
    }


def _evaluate_split(
    split: str, labels: Sequence[LabelRow], columns: dict[tuple[str, str, str], Column],
    llm_enabled: bool,
) -> SplitMetrics:
    combined = _Confusion()
    rules = _Confusion()
    reviews = []
    ambiguous = ambiguous_personal = sensitive_labeled = 0
    private = split != "dev"
    by_layer = dict.fromkeys(_LAYER_BY_DETECTORS.values(), 0)
    suppressions = {"total": 0} if private else {}
    false_positives: list[str] | None = None if private else []
    false_negatives: list[str] | None = None if private else []

    for label in labels:
        key = (label.schema, label.table, label.column)
        column = columns.get(key)
        predicted_personal = column is not None and column.status == Status.PERSONAL
        sensitive_labeled += label.sensitive
        sensitive_hit = label.sensitive and column is not None and column.sensitive
        combined.record(label.personal, predicted_personal, sensitive_hit)
        if llm_enabled:
            review = column.llm_review if column is not None else None
            upgraded = review is not None and review.outcome == LLMOutcome.UPGRADED
            rules_personal = predicted_personal and not upgraded
            rules.record(label.personal, rules_personal, sensitive_hit and rules_personal)
            if review is not None:
                reviews.append((label, review.outcome))

        if predicted_personal and not label.personal and false_positives is not None:
            false_positives.append(".".join(key))
        if label.personal and not predicted_personal and false_negatives is not None:
            false_negatives.append(".".join(key))

        if column is None:
            continue

        if column.status == Status.AMBIGUOUS:
            ambiguous += 1
            ambiguous_personal += label.personal
        if label.personal and predicted_personal:
            detectors = frozenset(
                finding.detector for finding in column.findings
                if finding.confidence >= CONFIDENCE_THRESHOLD
            )
            layer = _LAYER_BY_DETECTORS.get(detectors)
            if layer is not None:
                by_layer[layer] += 1

        if private:
            suppressions["total"] += len(column.suppressed)
        else:
            for suppression in column.suppressed:
                suppression_key = f"{suppression.rule_id}|{suppression.context}"
                suppressions[suppression_key] = suppressions.get(suppression_key, 0) + 1

    rules_llm = combined.scores(sensitive_labeled)
    rules_only = rules.scores(sensitive_labeled) if llm_enabled else rules_llm.copy()
    delta = {
        key: rules_llm[key] - rules_only[key]
        if rules_llm[key] is not None and rules_only[key] is not None else None
        for key in _SCORE_LABELS
    }

    return SplitMetrics(
        split=split,
        labeled=len(labels),
        **rules_llm,
        ambiguous=ambiguous,
        ambiguous_personal=ambiguous_personal,
        by_layer=by_layer,
        suppressions=suppressions,
        false_positives=sorted(false_positives) if false_positives is not None else None,
        false_negatives=sorted(false_negatives) if false_negatives is not None else None,
        ablation={"rules_only": rules_only, "rules_llm": rules_llm, "delta": delta},
        layer=_layer_metrics(reviews, len(labels), private) if llm_enabled else None,
    )


def _usage(summary: Summary) -> dict | None:
    if summary.llm is None:
        return None
    usage = summary.llm.model_dump(include=set(_USAGE_LABELS))
    cost_per_column = _ratio(summary.llm.cost_usd, summary.columns)
    usage["cost_per_100_columns"] = None if cost_per_column is None else cost_per_column * 100
    return usage


def _evaluate(scan: Scan, labels: Sequence[LabelRow]) -> tuple[Metrics, set[tuple[str, str, str]]]:
    columns = {
        (table.schema_name, table.name, column.name): column
        for table in scan.tables for column in table.columns
    }
    labels_by_split: dict[str, list[LabelRow]] = {split: [] for split in _SPLITS}
    for label in labels:
        labels_by_split[label.split].append(label)

    labeled_keys = {(label.schema, label.table, label.column) for label in labels}
    unlabeled_keys = columns.keys() - labeled_keys
    dev_tables = {(label.schema, label.table) for label in labels_by_split["dev"]}
    private_tables = {(label.schema, label.table) for label in labels if label.split != "dev"}
    private_tables -= dev_tables
    private_schemas = (
        {schema for schema, _ in private_tables} - {schema for schema, _ in dev_tables}
    )
    unlabeled = sorted(
        ".".join((schema, table, column))
        for schema, table, column in unlabeled_keys
        if schema not in private_schemas and (schema, table) not in private_tables
    )

    splits = {
        split: _evaluate_split(split, split_labels, columns, scan.settings.llm is not None)
        for split, split_labels in labels_by_split.items()
        if split != "sealed" or split_labels
    }
    return Metrics(splits, unlabeled, _usage(scan.summary)), unlabeled_keys


def evaluate(scan: Scan, labels: Sequence[LabelRow]) -> Metrics:
    metrics, _ = _evaluate(scan, labels)
    return metrics


def _format_score(score: float | None) -> str:
    return "n/a" if score is None else f"{score:.3f}"


def _format_number(number: int | float | None, *, percentage: bool = False) -> str:
    if number is None:
        return "n/a"
    return f"{number:.1%}" if percentage else f"{number:g}"


def _print_summary(metrics: Metrics) -> None:
    for split in metrics.splits.values():
        print(f"Partición {split.split}")
        print(f"  Columnas etiquetadas {split.labeled}")
        print(f"  Verdaderos positivos {split.tp} | Verdaderos negativos {split.tn}")
        print(f"  Falsos positivos {split.fp} | Falsos negativos {split.fn}")
        print(
            f"  Precisión {_format_score(split.precision)} | "
            f"Exhaustividad {_format_score(split.recall)} | F1 {_format_score(split.f1)}"
        )
        print(f"  Exhaustividad de datos sensibles {_format_score(split.sensitive_recall)}")
        print(
            f"  Columnas ambiguas {split.ambiguous} | "
            f"Ambiguas personales {split.ambiguous_personal}"
        )
        print(
            f"  Solo nombre {split.by_layer['name_only']} | "
            f"Solo patrón {split.by_layer['pattern_only']} | Ambas capas {split.by_layer['both']}"
        )
        print(f"  Anulaciones de contexto {sum(split.suppressions.values())}")
        if split.split == "dev":
            for key, count in sorted(split.suppressions.items()):
                print(f"    {key} = {count}")
            if split.false_positives:
                print("  Detalle de falsos positivos")
                for key in split.false_positives:
                    print(f"    {key}")
            if split.false_negatives:
                print("  Detalle de falsos negativos")
                for key in split.false_negatives:
                    print(f"    {key}")

        for variant, title in _ABLATION_LABELS.items():
            scores = split.ablation[variant]
            line = " | ".join(
                f"{label} {_format_score(scores[key])}" for key, label in _SCORE_LABELS.items()
            )
            print(f"  {title}: {line}")
        layer = split.layer
        if layer is not None:
            percentage = _format_number(layer["sent_ratio"], percentage=True)
            print(
                f"  Capa IA: candidatas {layer['candidates']} | enviadas {layer['sent']} "
                f"({percentage}) | subidas {layer['upgraded']} | "
                f"precisión {_format_score(layer['precision'])} | "
                f"exhaustividad {_format_score(layer['recall'])}"
            )
            for key, title in (("false_positives", "Falsos positivos"),
                               ("false_negatives", "Falsos negativos")):
                if layer[key]:
                    print(f"  {title} de la capa IA")
                    for name in layer[key]:
                        print(f"    {name}")
    if metrics.usage is not None:
        print("Uso de la IA")
        for key, label in _USAGE_LABELS.items():
            print(f"  {label}: {_format_number(metrics.usage[key])}")


def _aggregate(records: list[dict]) -> dict:
    aggregate = {}
    keys = dict.fromkeys(key for record in records for key in record)
    for key in keys:
        # Las listas de errores privadas son null incluso cuando todas las corridas las ocultan.
        if key in ("false_positives", "false_negatives", "unlabeled"):
            continue
        values = [record[key] for record in records if record.get(key) is not None]
        if not values:
            empty_stats = dict.fromkeys(("mean", "min", "max"))
            aggregate[key] = None if key in ("layer", "usage") else empty_stats
        elif isinstance(values[0], dict):
            aggregate[key] = _aggregate(values)
        elif type(values[0]) in (int, float):
            aggregate[key] = {"mean": mean(values), "min": min(values), "max": max(values)}
    return aggregate


def _print_statistics(values: dict, labels: dict[str, str]) -> None:
    for key, label in labels.items():
        stats = values[key]
        parts = (
            f"{title} {_format_number(stats[field], percentage=key == 'sent_ratio')}"
            for field, title in (("mean", "media"), ("min", "mín."), ("max", "máx."))
        )
        print(f"    {label}: " + " | ".join(parts))


def _print_aggregate(aggregate: dict, count: int) -> None:
    print(f"Corridas {count}")
    counts = {"tp": "Verdaderos positivos", "fp": "Falsos positivos",
              "fn": "Falsos negativos", "tn": "Verdaderos negativos"}
    for name, split in aggregate["splits"].items():
        print(f"Partición {name}")
        for variant, title in _ABLATION_LABELS.items():
            print(f"  {title}")
            labels = _SCORE_LABELS if variant == "delta" else counts | _SCORE_LABELS
            _print_statistics(split["ablation"][variant], labels)
        if split["layer"] is not None:
            print("  Capa IA")
            _print_statistics(split["layer"], _LAYER_LABELS)
    if aggregate["usage"] is not None:
        print("Uso de la IA")
        _print_statistics(aggregate["usage"], _USAGE_LABELS)


def _warn_unlabeled(unlabeled: list[str], unlabeled_count: int) -> None:
    if unlabeled_count:
        warning = (
            "Se omitió 1 columna sin etiqueta." if unlabeled_count == 1
            else f"Se omitieron {unlabeled_count} columnas sin etiqueta."
        )
        print(f"Aviso. {warning}", file=sys.stderr)
        for key in unlabeled:
            print(f"  {key}", file=sys.stderr)


class _ArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        self.exit(2, "Los argumentos no son válidos. Consulte --help.\n")


class _HelpFormatter(argparse.HelpFormatter):
    def add_usage(self, usage, actions, groups, prefix=None):
        super().add_usage(usage, actions, groups, prefix="Uso: " if prefix is None else prefix)


def main(argv: Sequence[str] | None = None) -> int:
    parser = _ArgumentParser(
        description="Compara los escaneos con las etiquetas y guarda las métricas por partición.",
        add_help=False,
        formatter_class=_HelpFormatter,
    )
    required = parser.add_argument_group("Argumentos posicionales")
    required.add_argument("scan_json", type=Path, nargs="+", help="Archivos JSON de escaneo")
    required.add_argument("labels_csv", type=Path, help="Archivo CSV de etiquetas")
    options = parser.add_argument_group("Opciones")
    options.add_argument("-h", "--help", action="help", help="Muestra esta ayuda y sale")
    options.add_argument(
        "--results-dir", type=Path, default=Path("eval/results"), metavar="CARPETA",
        help="Carpeta de resultados (por defecto, eval/results)",
    )
    args = parser.parse_args(argv)

    try:
        scans = [load_scan(path.read_text(encoding="utf-8")) for path in args.scan_json]
    except OSError:
        print("No se pudo leer el archivo de escaneo.", file=sys.stderr)
        return 1
    except ValueError:
        print("El JSON del escaneo no es válido.", file=sys.stderr)
        return 1

    configurations = {
        (scan.settings.llm.model, scan.settings.llm.effort) if scan.settings.llm else None
        for scan in scans
    }
    if len(configurations) > 1:
        print(
            "Los escaneos no son comparables: deben usar el mismo modelo y esfuerzo de IA.",
            file=sys.stderr,
        )
        return 2

    try:
        labels = load_labels(args.labels_csv)
    except OSError:
        print("No se pudo leer el archivo de etiquetas.", file=sys.stderr)
        return 1
    except ValueError:
        print("El archivo de etiquetas no es válido.", file=sys.stderr)
        return 1

    runs = []
    unlabeled_keys = set()
    for scan in scans:
        config = scan.settings.config
        if config is not None and config.applied > 0:
            print(
                f"Aviso. Este escaneo aplicó {config.applied} marcas de rastro.yml; "
                "no es una medición limpia.",
                file=sys.stderr,
            )
        metrics, keys = _evaluate(scan, labels)
        runs.append(asdict(metrics))
        unlabeled_keys.update(keys)
    if len(runs) == 1:
        report = runs[0]
    else:
        report = {
            "runs": runs, "aggregate": _aggregate(runs),
            "unlabeled": sorted({key for run in runs for key in run["unlabeled"]}),
        }
    timestamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    results_path = args.results_dir / f"metrics-{timestamp}.json"
    try:
        args.results_dir.mkdir(parents=True, exist_ok=True)
        results_path.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    except OSError:
        print("No se pudo guardar el archivo de métricas.", file=sys.stderr)
        return 1

    if len(runs) == 1:
        _print_summary(metrics)
    else:
        _print_aggregate(report["aggregate"], len(runs))
    _warn_unlabeled(report["unlabeled"], len(unlabeled_keys))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
