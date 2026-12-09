"""Renderizado Markdown del reporte de código."""

from rastro.report.code_view import EMPTY_MESSAGE, FINDING_HEADERS, CodeReportView
from rastro.report.markdown import _escape, _table


def render_code_section_markdown(view: CodeReportView) -> str:
    blocks = ["## Código", "### Resumen", _table(("Indicador", "Total"), view.summary)]
    if view.empty:
        blocks.append(EMPTY_MESSAGE)
    else:
        blocks.append(_table(FINDING_HEADERS, (
            (
                row.path, row.line, row.kind, row.sink,
                f"{row.categories} · sensible" if row.sensitive else row.categories,
                row.confidence, row.matched_as, row.recommendations,
            )
            for row in view.rows
        )))
    if view.recommendations:
        blocks.append("### Recomendaciones")
        blocks.append("\n".join(
            f"- **{_escape(item.title)}** — {_escape(item.text)}"
            for item in view.recommendations
        ))
    blocks.extend(("### Límites", "\n".join(f"- {line}" for line in view.limits)))
    return "\n\n".join(blocks) + "\n"


def render_code_markdown(view: CodeReportView) -> str:
    metadata = "\n".join(f"- {name}: {_escape(value)}" for name, value in view.metadata)
    return (
        f"# Reporte de código de {_escape(view.root_name)}\n\n"
        f"{metadata}\n\n{render_code_section_markdown(view)}"
    )
