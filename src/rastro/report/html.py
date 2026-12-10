"""Renderizado HTML a partir de la vista del reporte."""

from jinja2 import Environment, PackageLoader, StrictUndefined

from rastro.report.code_view import EMPTY_MESSAGE, FINDING_HEADERS, CodeReportView
from rastro.report.view import ReportView, label

_ENVIRONMENT = Environment(
    loader=PackageLoader("rastro.report", "templates"),
    autoescape=True,
    undefined=StrictUndefined,
)
_ENVIRONMENT.filters["label"] = label
_ENVIRONMENT.globals.update(code_headers=FINDING_HEADERS, code_empty_message=EMPTY_MESSAGE)


def render_html(view: ReportView, code: CodeReportView | None = None) -> str:
    return _ENVIRONMENT.get_template("report.html.j2").render(view=view, code_view=code)
