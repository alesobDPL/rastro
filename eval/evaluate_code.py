from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from rastro.code.models import CodeFindingKind, CodeScan

_EXTENSIONS = {".py", ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx"}
_LABEL = re.compile(
    r"(?:#|//)\s*expect:\s*(pii_in_logs|pii_to_third_party|none|out_of_scope)"
    r"(\s+sensitive)?\s*$"
)
_KINDS = tuple(kind.value for kind in CodeFindingKind)
_Location = tuple[str, int, str]


@dataclass(frozen=True)
class Label:
    path: str
    line: int
    kind: str
    sensitive: bool
    split: str


def _split(path: str) -> str:
    return "holdout" if path.startswith("holdout/") else "dev"


def read_labels(sample_root: Path) -> list[Label]:
    labels = []
    for file in sorted(sample_root.rglob("*")):
        if file.suffix not in _EXTENSIONS or not file.is_file():
            continue
        path = file.relative_to(sample_root).as_posix()
        with file.open(encoding="utf-8") as source:
            for line, text in enumerate(source, 1):
                match = _LABEL.search(text)
                if match:
                    labels.append(Label(path, line, match[1], match[2] is not None, _split(path)))
    return labels


def _ratio(numerator: int, denominator: int) -> float:
    return numerator / denominator if denominator else 0.0


def _metrics(
    expected: set[_Location], found: set[_Location],
    sensitive: set[_Location], found_sensitive: set[_Location],
) -> dict:
    tp = len(expected & found)
    return {
        "tp": tp,
        "fp": len(found) - tp,
        "fn": len(expected) - tp,
        "precision": _ratio(tp, len(found)),
        "recall": _ratio(tp, len(expected)),
        "f1": _ratio(2 * tp, len(expected) + len(found)),
        "sensitive_recall": _ratio(len(sensitive & found_sensitive), len(sensitive)),
    }


def evaluate(code_scan: CodeScan, labels: Iterable[Label]) -> dict:
    labels = list(labels)
    ignored = {(label.path, label.line) for label in labels if label.kind == "out_of_scope"}
    report = {}
    for split in ("dev", "holdout"):
        expected = {
            (label.path, label.line, label.kind)
            for label in labels if label.split == split and label.kind in _KINDS
        }
        sensitive = {
            (label.path, label.line, label.kind)
            for label in labels if label.split == split and label.kind in _KINDS and label.sensitive
        }
        found = set()
        found_sensitive = set()
        for finding in code_scan.findings:
            if _split(finding.path) != split or (finding.path, finding.line_start) in ignored:
                continue
            key = (finding.path, finding.line_start, finding.kind.value)
            found.add(key)
            if finding.sensitive:
                found_sensitive.add(key)

        rows = {"total": _metrics(expected, found, sensitive, found_sensitive)}
        for kind in _KINDS:
            rows[kind] = _metrics(
                {key for key in expected if key[2] == kind},
                {key for key in found if key[2] == kind},
                {key for key in sensitive if key[2] == kind},
                found_sensitive,
            )
        if split == "dev":
            rows["fp"] = [f"{path}:{line}:{kind}" for path, line, kind in sorted(found - expected)]
            rows["fn"] = [f"{path}:{line}:{kind}" for path, line, kind in sorted(expected - found)]
        report[split] = rows
    return report


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compara el escaneo de código con las etiquetas.")
    parser.add_argument("code_json", type=Path, metavar="CODE.json")
    parser.add_argument("sample_dir", type=Path, metavar="SAMPLE_DIR")
    parser.add_argument(
        "--results-dir", type=Path, default=Path("eval/results"), metavar="CARPETA",
        help="Carpeta de resultados (por defecto, eval/results)",
    )
    args = parser.parse_args(argv)

    try:
        scan = CodeScan.from_json(args.code_json.read_text(encoding="utf-8"))
    except OSError:
        print("No se pudo leer el archivo de escaneo.", file=sys.stderr)
        return 2
    except ValueError:
        print("El JSON del escaneo no es válido.", file=sys.stderr)
        return 2

    try:
        if not args.sample_dir.is_dir():
            print("La carpeta del ejemplo no existe.", file=sys.stderr)
            return 2
        labels = read_labels(args.sample_dir)
    except (OSError, ValueError):
        print("No se pudieron leer las etiquetas del ejemplo.", file=sys.stderr)
        return 2

    report = evaluate(scan, labels)
    timestamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    results_path = args.results_dir / f"code-metrics-{timestamp}.json"
    try:
        args.results_dir.mkdir(parents=True, exist_ok=True)
        results_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    except OSError:
        print("No se pudo guardar el archivo de métricas.", file=sys.stderr)
        return 1

    for split in ("dev", "holdout"):
        print(split)
        print(
            f"{'Categoría':<20} {'Precisión':>9} {'Recall':>9} {'F1':>9} {'Recall sensibles':>17}"
        )
        for kind in ("total", *_KINDS):
            row = report[split][kind]
            print(
                f"{kind:<20} {row['precision']:>9.3f} {row['recall']:>9.3f} "
                f"{row['f1']:>9.3f} {row['sensitive_recall']:>17.3f}"
            )
        if split == "dev":
            for key in ("fp", "fn"):
                print(key.upper())
                for location in report[split][key]:
                    print(location)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
