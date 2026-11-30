"""Renderizado HTML a partir de la vista del reporte."""

from jinja2 import Environment, PackageLoader, StrictUndefined

from rastro.report.view import ReportView, label

_ENVIRONMENT = Environment(
    loader=PackageLoader("rastro.report", "templates"),
    autoescape=True,
    undefined=StrictUndefined,
)
_ENVIRONMENT.filters["label"] = label


def render_html(view: ReportView) -> str:
    return _ENVIRONMENT.get_template("report.html.j2").render(view=view)
