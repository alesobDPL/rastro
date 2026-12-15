from __future__ import annotations

import re

from rastro.migrations.models import Classification, MigrationCheck, Outcome
from rastro.models import Status

_CONTROL_CHARACTERS = re.compile(r"[\x00-\x1f\x7f-\x9f]")


def sanitize_text(value: str) -> str:
    value = _CONTROL_CHARACTERS.sub("?", value)
    return f" {value}" if value.startswith("::") else value


def _escape_message(value: str) -> str:
    escaped = value.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    return _CONTROL_CHARACTERS.sub("?", escaped)


def _escape_property(value: str) -> str:
    return _escape_message(value).replace(":", "%3A").replace(",", "%2C")


def render_annotations(check: MigrationCheck, *, limit: int = 10) -> list[str]:
    if limit <= 0:
        return []

    sensitive, personal, ambiguous = [], [], []
    for column in check.columns:
        if column.classification != Classification.UNCLASSIFIED:
            continue
        if column.status == Status.AMBIGUOUS:
            ambiguous.append(column)
        elif column.sensitive:
            sensitive.append(column)
        else:
            personal.append(column)

    level = "error" if check.summary.outcome == Outcome.FAIL else "warning"
    annotations = []
    for column in (sensitive + personal + ambiguous)[:limit]:
        label = (
            "Columna por revisar"
            if column.status == Status.AMBIGUOUS
            else "Columna personal sin clasificar"
        )
        category = column.categories[0].value if column.categories else "sin categoría"
        sensitivity = ", sensible" if column.sensitive else ""
        identifier = f"{column.schema_name}.{column.table}.{column.column}"
        message = _escape_message(f"{label}: {identifier} ({category}{sensitivity}).")
        path = _escape_property(column.path)
        annotations.append(f"::{level} file={path},line={column.line}::{message}")

    return annotations
