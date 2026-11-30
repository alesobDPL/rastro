"""Exportación de columnas a CSV."""

import csv
import io

from rastro.models import Scan

_COLUMNS = (
    "schema", "table", "column", "data_type", "status", "sensitive", "categories",
    "max_confidence", "detectors", "risk_score", "risk_level", "recommendations",
    "dismissed", "dismissal_reason", "llm_outcome",
)


def _safe_cell(value: str | int | float | None) -> str | int | float | None:
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + value
    return value


def render_csv(scan: Scan) -> bytes:
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, delimiter=",", quoting=csv.QUOTE_MINIMAL, lineterminator="\r\n")
    writer.writerow(_COLUMNS)
    for table in scan.tables:
        for column in table.columns:
            risk, mark, review = column.risk, column.dismissal, column.llm_review
            values = (
                table.schema_name, table.name, column.name, column.data_type, column.status,
                "true" if column.sensitive else "false",
                "|".join(dict.fromkeys(column.categories)),
                max((finding.confidence for finding in column.findings), default=None),
                "|".join(dict.fromkeys(finding.detector for finding in column.findings)),
                risk.score if risk else None, risk.level if risk else None,
                "|".join(dict.fromkeys(column.recommendations)),
                "true" if mark else "false", mark.reason if mark else None,
                review.outcome if review else None,
            )
            writer.writerow(_safe_cell(value) for value in values)
    return stream.getvalue().encode("utf-8-sig")
