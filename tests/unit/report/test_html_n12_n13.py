import re

from rastro.report.html import render_html
from rastro.report.view import build_view
from tests.unit.report.scans import make_column, make_scan, make_table
from tests.unit.report.test_html import Document, render


def css_blocks(css):
    stack = []
    for match in re.finditer(r"([^{}]+)\{|}", css):
        if match.group(1) is not None:
            stack.append((match.group(1).strip(), match.end()))
        else:
            path = tuple(selector for selector, _ in stack)
            _, start = stack.pop()
            yield path, css[start:match.start()].strip()
    assert not stack


def test_table_wrap_scrolls_horizontally_in_base_css():
    css, = render(make_scan()).texts("style")
    declarations, = [body for path, body in css_blocks(css) if path == (".table-wrap",)]
    assert re.search(r"(?:^|;)\s*overflow-x:\s*auto\s*(?:;|$)", declarations)


def test_responsive_queries_are_siblings_with_distinct_breakpoints():
    css, = render(make_scan()).texts("style")
    blocks = list(css_blocks(css))
    below_desktop = "@media (width < 1024px)"
    through_desktop = "@media (max-width: 1024px)"
    assert [path for path, _ in blocks if path[-1].startswith("@media")] == [
        (below_desktop,),
        (through_desktop,),
        ("@media (max-width: 640px)",),
        ("@media print",),
    ]
    assert [(path[1:], body) for path, body in blocks if path[0] == below_desktop
            and len(path) > 1] == [
        ((".layout",), "grid-template-columns: minmax(0, 1fr);"),
        ((".toc",), "position: static; display: flex; flex-wrap: wrap;"),
        ((".toc .chip",), "min-height: 44px;"),
    ]
    assert [(path[1:], body) for path, body in blocks if path[0] == through_desktop
            and len(path) > 1] == [
        ((".card-heading",), "grid-template-columns: minmax(0, 1fr) auto;"),
        ((".facts",), "grid-column: 1 / -1;"),
    ]


def test_header_metrics_use_scan_summary_and_sections_count_rows():
    scan = make_scan(make_table(columns=[
        make_column("dudosa", status="ambiguous"),
        make_column("marcada", status="ambiguous",
                    dismissal=dict(scope="column", reason="demo")),
    ]))
    html = render_html(build_view(scan))
    doc = Document(html)
    assert "Revisar (1)" in doc.texts("summary")
    assert "Marcadas como no personales (1)" in doc.texts("summary")
    assert "Revisar (1)" in doc.texts("a")
    assert "Marcadas (1)" in doc.texts("a")
    metrics_html = re.search(r'<dl class="metrics">.*?</dl>', html, re.DOTALL)
    assert metrics_html is not None
    metrics = Document(metrics_html[0])
    assert list(zip(metrics.texts("dt"), metrics.texts("dd"), strict=True)) == [
        ("Personales", "97"),
        ("Sensibles", "96"),
        ("Ambiguas", "95"),
        ("Marcadas", "94"),
    ]
