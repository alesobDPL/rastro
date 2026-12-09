"""Exportación de hallazgos de código a CSV."""

import csv
import io

from rastro.code.models import CodeScan
from rastro.report.code_view import _visible_text
from rastro.report.csv_report import _safe_cell

_COLUMNS = (
    "path", "line_start", "line_end", "kind", "sink", "language", "data_categories",
    "sensitive", "confidence", "matched_as", "names", "recommendations",
)


def render_code_csv(scan: CodeScan) -> bytes:
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\r\n")
    writer.writerow(_COLUMNS)
    for item in scan.findings:
        values = (
            _visible_text(item.path), item.line_start, item.line_end, item.kind, item.sink,
            item.language, ";".join(item.data_categories), "true" if item.sensitive else "false",
            item.confidence, item.matched_as, ";".join(item.names), ";".join(item.recommendations),
        )
        writer.writerow(_safe_cell(value) for value in values)
    return stream.getvalue().encode("utf-8-sig")
