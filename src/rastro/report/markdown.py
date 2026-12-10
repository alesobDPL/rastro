"""Renderizado Markdown a partir de la vista del reporte."""

import re
from collections.abc import Iterable, Sequence
from dataclasses import fields

import yaml

from rastro.report.code_view import CodeReportView
from rastro.report.view import ReportView, Risk, label

_BIDI_CONTROLS = (
    "\u200E\u200F"
    "\u202A\u202B\u202C\u202D\u202E"
    "\u2066\u2067\u2068\u2069"
)
_ESCAPES = {ord(char): "\\" + char for char in "|\x60*_<>\\[]()!#&"}
_ESCAPES.update({ord(char): " " for char in "\n\r\t"})
_ESCAPES.update(dict.fromkeys(map(ord, _BIDI_CONTROLS), "\uFFFD"))


def _escape(value: object) -> str:
    return "" if value is None else str(value).translate(_ESCAPES)


def _table(headers: Sequence[str], rows: Iterable[Sequence[object]]) -> str:
    def row(values: Sequence[object]) -> str:
        return "| " + " | ".join(map(_escape, values)) + " |"

    return "\n".join([row(headers), row(["---"] * len(headers)), *(row(values) for values in rows)])


def _risk(risk: Risk | None) -> str:
    if risk is None:
        return ""
    factors = ", ".join(f"{label(f.code)}: {f.points}" for f in risk.factors)
    score = f"{label(risk.level)} ({risk.score})"
    return f"{score} · {factors}" if factors else score


def _yaml_block(fragment: str) -> str:
    if any(char in fragment for char in _BIDI_CONTROLS):
        fragment = yaml.safe_dump(yaml.safe_load(fragment), sort_keys=False, allow_unicode=False)
    longest = max(map(len, re.findall(r"`+", fragment)), default=0)
    fence = "`" * max(3, longest + 1)
    return f"{fence}yaml\n{fragment.rstrip(chr(10))}\n{fence}"


def render_markdown(view: ReportView, code: CodeReportView | None = None) -> str:
    header = view.header
    sections = [
        f"# Reporte de {_escape(header.database)}",
        _table(("Motor", "Inicio", "Versión de Rastro", "Capas"), [(
            header.engine, header.started_at.isoformat(), header.rastro_version,
            ", ".join(map(label, header.layers)),
        )]),
    ]
    if header.llm_cost_usd is not None:
        sections.append(_table(("Modelo de IA", "Costo en USD"), [
            (header.llm_model, header.llm_cost_usd),
        ]))

    summary = view.summary
    sections.extend([
        "## Resumen",
        _table(("Tablas", "Columnas", "Personales", "Sensibles", "Ambiguas", "Marcadas"), [(
            summary.tables, summary.columns, summary.personal, summary.sensitive,
            summary.ambiguous, summary.dismissed,
        )]),
        _table(("Nivel de riesgo", "Columnas", "Tablas"), (
            (label(field.name), getattr(summary.column_risk, field.name),
             getattr(summary.table_risk, field.name))
            for field in fields(summary.column_risk)
        )),
    ])
    if view.all_tables_failed:
        sections.append("Todas las tablas fallaron.")
    if summary.failed_tables:
        sections.append(_table(("Esquema", "Tabla con error"), summary.failed_tables))

    sections.append("## Tablas por riesgo")
    for table in view.risk_tables:
        sections.extend([
            f"### {_escape(table.schema)} · {_escape(table.name)}",
            _table(("Riesgo de la tabla",), [(_risk(table.risk),)]),
            _table(("Columna personal", "Riesgo"), (
                (c.name, _risk(c.risk)) for c in table.columns
            )),
        ])
        if table.recommendations:
            sections.append(_table(("Recomendación", "Acción"), (
                (r.title, r.text) for r in table.recommendations
            )))

    sections.append("## Inventario")
    if view.no_personal_columns:
        sections.append("No se detectaron columnas personales ni ambiguas sin marca.")
    sections.append(f"Columnas no personales: {_escape(view.inventory.not_personal)}.")
    for item in view.inventory.tables:
        sections.extend([
            f"### {_escape(item.schema)} · {_escape(item.name)}",
            _table((
                "Columna", "Tipo", "Estado", "Sensible", "Categorías", "Confianza máxima",
                "Detectores", "Riesgo", "Recomendaciones",
            ), (
                (c.name, c.data_type, label(c.status), "sí" if c.sensitive else "no",
                 ", ".join(map(label, c.categories)), c.max_confidence,
                 ", ".join(map(label, c.detectors)), _risk(c.risk),
                 ", ".join(r.title for r in c.recommendations))
                for c in item.columns
            )),
        ])
        findings = [
            (c.name, label(f.category), label(f.subcategory) if f.subcategory else None,
             f.confidence, label(f.detector), f.rule_id)
            for c in item.columns for f in c.findings
        ]
        if findings:
            sections.append(_table(
                ("Columna", "Categoría", "Subcategoría", "Confianza", "Detector", "Regla"),
                findings,
            ))

    if code is not None:
        from rastro.report.code_markdown import render_code_section_markdown

        sections.append(render_code_section_markdown(code).rstrip("\n"))

    sections.extend([
        "## Revisar",
        _table(("Esquema", "Tabla", "Columna"), (
            (row.schema, row.table, row.column) for row in view.review
        )),
        "## Marcadas como no personales",
        _table(("Esquema", "Tabla", "Columna", "Motivo", "Marcada por", "Fecha", "Advertencia"), (
            (row.schema, row.table, row.column, row.reason, row.marked_by, row.marked_at,
             row.warning)
            for row in view.dismissed
        )),
    ])
    if view.config:
        sections.extend([
            "## Marcas obsoletas" if view.config.stale else "## Configuración de marcas",
            _table(("Archivo", "Marcas", "Aplicadas"), [
                (view.config.file_name, view.config.marks, view.config.applied),
            ]),
        ])
        if view.config.stale:
            sections.append(_table(("Esquema", "Tabla", "Columna"), (
                (mark.schema, mark.table, mark.column) for mark in view.config.stale
            )))

    calculation = view.calculation
    sections.append("## Cómo se calcula")
    if calculation.model_version is not None:
        sections.append(f"Versión del modelo de riesgo: {_escape(calculation.model_version)}.")
    sections.extend([
        _table(("Factor", "Puntos"), ((label(f.code), f.points) for f in calculation.factors)),
        _escape(calculation.thresholds_text),
        "## Límites",
        *map(_escape, view.limits),
        "## Fragmentos YAML",
        *map(_yaml_block, view.yaml_fragments),
    ])
    return "\n\n".join(sections) + "\n"
