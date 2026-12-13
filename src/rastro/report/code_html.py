"""Renderizado HTML del reporte de código."""

from jinja2 import Environment, PackageLoader, StrictUndefined

from rastro.report.code_view import EMPTY_MESSAGE, FINDING_HEADERS, CodeReportView

_ENVIRONMENT = Environment(
    loader=PackageLoader("rastro.report", "templates"),
    autoescape=True,
    undefined=StrictUndefined,
)
_ENVIRONMENT.globals.update(code_headers=FINDING_HEADERS, code_empty_message=EMPTY_MESSAGE)


def render_code_html(view: CodeReportView) -> str:
    return _ENVIRONMENT.get_template("code_report.html.j2").render(code_view=view)
