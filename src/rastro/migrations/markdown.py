from __future__ import annotations

import json
import re
import string
import unicodedata
from collections.abc import Collection

from rastro.migrations.models import (
    Classification,
    FailOn,
    FileStatus,
    MigrationCheck,
    MigrationColumn,
    Outcome,
)
from rastro.models import Category, Status

MARKER = "<!-- rastro-privacy-ci -->"

_CODE_ESCAPE = {ord(char): f"&#{ord(char)};" for char in string.punctuation if char not in "._-,"}
_CODE_ESCAPE.update(dict.fromkeys([*range(32), *range(127, 160)]))
_YAML_ESCAPE = re.compile(r"[\x7f-\x9f\u2028\u2029\ud800-\udfff\ufffe\uffff]")
_BACKTICKS = re.compile(r"`+")
_COLUMN_HEADERS = ("Archivo:línea", "Tabla", "Columna", "Tipo", "Categoría", "Sensible")
_CLASSIFICATION_LABELS = {
    Classification.DECLARED_PERSONAL: "Declarada personal",
    Classification.MARKED_NOT_PERSONAL: "Marcada como no personal",
}


def _unicode_escape(char: str) -> str:
    point = ord(char)
    return f"\\u{point:04x}" if point <= 0xffff else f"\\U{point:08x}"


def _escape_format_characters(value: str) -> str:
    if value.isascii():
        return value
    return "".join(
        _unicode_escape(char) if unicodedata.category(char) == "Cf" else char for char in value
    )


def _code(value: str) -> str:
    return f"<code>{_escape_format_characters(value).translate(_CODE_ESCAPE)}</code>"


def _location(path: str, line: int) -> str:
    return f"{_code(path)}:{line}"


def _table_row(*cells: str) -> str:
    return "<tr>" + "".join(f"<td>{cell}</td>" for cell in cells) + "</tr>\n"


def _column_row(column: MigrationColumn, *, show_classification: bool = False) -> str:
    categories = [column.declared_category] if column.declared_category else column.categories
    cells = [
        _location(column.path, column.line),
        _code(f"{column.schema_name}.{column.table}"),
        _code(column.column),
        _code(column.data_type) if column.data_type is not None else "—",
        ", ".join(category.value for category in categories) or "—",
        "Sí" if column.sensitive else "No",
    ]
    if show_classification:
        cells.append(_CLASSIFICATION_LABELS.get(column.classification, "—"))
    return _table_row(*cells)


def _yaml_string(value: str) -> str:
    quoted = _escape_format_characters(json.dumps(value, ensure_ascii=False))
    # YAML puede normalizar algunos saltos Unicode incluso entre comillas.
    return _YAML_ESCAPE.sub(lambda match: _unicode_escape(match[0]), quoted)


def _yaml_row(column: MigrationColumn, category: Category) -> str:
    return (
        f"  - schema: {_yaml_string(column.schema_name)}\n"
        f"    table: {_yaml_string(column.table)}\n"
        f"    column: {_yaml_string(column.column)}\n"
        f"    category: {_yaml_string(category.value)}\n"
        '    reason: "COMPLETAR"\n'
    )


def _section(title: str, count: int, limit: int, body: str) -> str:
    if count == 0:
        return ""
    parts = [f"### {title}"]
    if body:
        parts.append(body)
    if count > limit:
        parts.append(f"… y {count - limit} más (ver el JSON del job)")
    return "\n\n".join(parts)


def _table_section(
    title: str, headers: tuple[str, ...], rows: list[str], limit: int, *, description: str = ""
) -> str:
    body = description
    if rows and limit:
        header = "".join(f"<th>{cell}</th>" for cell in headers)
        table = "<table>\n<tr>" + header + "</tr>\n" + "".join(rows[:limit]) + "</table>"
        body = f"{description}\n\n{table}" if description else table
    return _section(title, len(rows), limit, body)


def _yaml_section(rows: list[str], limit: int) -> str:
    body = ""
    if rows and limit:
        content = "personal:\n" + "".join(rows[:limit])
        longest_run = max((len(run[0]) for run in _BACKTICKS.finditer(content)), default=0)
        fence = "`" * max(3, longest_run + 1)
        body = f"{fence}yaml\n{content}{fence}"
    return _section("Fragmento listo para pegar en `rastro.yml`", len(rows), limit, body)


def coverage_counts(check: MigrationCheck) -> tuple[int, int]:
    return (
        sum(file.status != FileStatus.ANALYZED for file in check.files),
        sum(len(file.unrecognized) for file in check.files),
    )


def table_mark_columns(
    check: MigrationCheck, column_marks: Collection[tuple[str, str, str]] | None,
) -> list[MigrationColumn]:
    if column_marks is None:
        return []
    return [
        column for column in check.columns
        if column.status == Status.PERSONAL
        and column.classification == Classification.MARKED_NOT_PERSONAL
        and not column.classified_in_this_pr
        and (column.schema_name, column.table, column.column) not in column_marks
    ]


def _header(check: MigrationCheck) -> str:
    summary = check.summary
    omitted, unrecognized = coverage_counts(check)
    if summary.outcome == Outcome.FAIL:
        policy = "personal" if check.settings.fail_on == FailOn.PERSONAL else "sensitive"
        result = f"Falla por política `fail-on: {policy}`"
    elif summary.outcome == Outcome.WARN:
        result = "Advertencia"
    else:
        result = "Sin pendientes en lo analizado" if omitted or unrecognized else "Sin pendientes"

    if omitted:
        result += " · 1 archivo omitido" if omitted == 1 else f" · {omitted} archivos omitidos"
    if unrecognized:
        result += (
            " · 1 sentencia no reconocida" if unrecognized == 1
            else f" · {unrecognized} sentencias no reconocidas"
        )

    return (
        f"{MARKER}\n\n## Privacy CI · rastro\n\n**{result}**\n\n"
        f"Archivos: {summary.files} · Analizados: {summary.analyzed_files} · "
        f"Columnas: {summary.columns_seen} · Personales: {summary.personal} · "
        f"Sensibles: {summary.sensitive} · Ambiguas: {summary.ambiguous} · "
        f"Sin clasificar: {summary.unclassified} · "
        f"Sensibles sin clasificar: {summary.unclassified_sensitive}"
    )


def render_markdown(
    check: MigrationCheck, *, column_marks: Collection[tuple[str, str, str]] | None = None,
    max_chars: int = 60_000,
) -> str:
    if max_chars < len(MARKER):
        return ""

    header = _header(check)
    footer = (
        f"<sub>rastro {_code(check.rastro_version)} · "
        "Solo se leyeron nombres y tipos; ningún valor</sub>"
    )
    frame = f"{header}\n\n{footer}"
    if len(frame) > max_chars:
        return header if len(header) <= max_chars else MARKER

    unclassified, ambiguous, classified, yaml_rows = [], [], [], []
    for column in check.columns:
        if column.classified_in_this_pr:
            classified.append(_column_row(column, show_classification=True))
        if column.classification != Classification.UNCLASSIFIED:
            continue
        if column.status == Status.AMBIGUOUS:
            ambiguous.append(_column_row(column))
            continue

        unclassified.append(_column_row(column))
        category = (
            Category.SENSITIVE
            if column.sensitive
            else next(
                (category for category in Category if category in column.categories),
                None,
            )
        )
        if category is not None:
            yaml_rows.append(_yaml_row(column, category))

    covered = [_column_row(column) for column in table_mark_columns(check, column_marks)]
    omitted = [
        _table_row(_code(file.path)) for file in check.files if file.status != FileStatus.ANALYZED
    ]
    unrecognized = [
        _table_row(_location(file.path, statement.line))
        for file in check.files
        for statement in file.unrecognized
    ]

    def render(row_limit: int) -> str:
        sections = (
            header,
            _table_section("Sin clasificar", _COLUMN_HEADERS, unclassified, row_limit),
            _table_section("Por revisar", _COLUMN_HEADERS, ambiguous, row_limit),
            _table_section(
                "Clasificadas en este PR",
                (*_COLUMN_HEADERS, "Clasificación"),
                classified,
                row_limit,
            ),
            _table_section(
                "Cubiertas por marca de tabla", _COLUMN_HEADERS, covered, row_limit,
                description=(
                    "Columnas que rastro detecta como personales en tablas marcadas como "
                    "`not_personal`. Revisa que la marca de tabla siga siendo correcta."
                ),
            ),
            _yaml_section(yaml_rows, row_limit),
            _table_section(f"Archivos omitidos ({len(omitted)})", ("Archivo",), omitted, row_limit),
            _table_section(
                f"Sentencias no reconocidas ({len(unrecognized)})",
                ("Archivo:línea",),
                unrecognized,
                row_limit,
            ),
            footer,
        )
        return "\n\n".join(section for section in sections if section)

    lists = (unclassified, ambiguous, classified, covered, yaml_rows, omitted, unrecognized)
    limit = max(map(len, lists))
    full = render(limit)
    if len(full) <= max_chars:
        return full

    best = frame
    low, high = 0, limit - 1
    while low <= high:
        middle = (low + high) // 2
        clipped = render(middle)
        if len(clipped) <= max_chars:
            best = clipped
            low = middle + 1
        else:
            high = middle - 1
    return best
