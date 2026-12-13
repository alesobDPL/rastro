import codecs
import csv
import io
from html.parser import HTMLParser

import pytest

from rastro.report.code_csv import render_code_csv
from rastro.report.code_html import render_code_html
from rastro.report.code_markdown import render_code_markdown, render_code_section_markdown
from rastro.report.code_view import build_code_view
from tests.unit.report.code_scans import make_code_finding, make_code_scan


class ReportParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.section_ids = []
        self.in_body = False
        self.rows = 0
        self.scripts = 0

    def handle_starttag(self, tag, attrs):
        if tag == "section":
            self.section_ids.append(dict(attrs).get("id"))
        if tag == "tbody":
            self.in_body = True
        if tag == "tr" and self.in_body:
            self.rows += 1
        if tag == "script":
            self.scripts += 1

    def handle_endtag(self, tag):
        if tag == "tbody":
            self.in_body = False


def test_code_report_with_findings():
    scan = make_code_scan(
        make_code_finding("app.py"),
        make_code_finding("auth.py", sensitive=True),
        make_code_finding("main.py"),
    )
    view = build_code_view(scan)
    html = render_code_html(view)
    parser = ReportParser()
    parser.feed(html)
    assert "codigo" in parser.section_ids
    assert parser.rows == 3
    assert 'class="badge high">sensible</span>' in html

    section = render_code_section_markdown(view)
    markdown = render_code_markdown(view)
    assert section.startswith("## Código\n")
    assert section in markdown
    for report in (html, markdown):
        assert "Datos personales en logs" in report
        assert "Envío a terceros" in report
        assert "Ocultar datos" in report
        assert "posible fuga" in report
    assert "| Ruta | Línea | Tipo |" in section
    assert "| auth.py | 2–3 |" in section

    data = render_code_csv(scan)
    assert data.startswith(codecs.BOM_UTF8)
    assert data.count(b"\r\n") == data.count(b"\n") == 4
    rows = list(csv.reader(io.StringIO(data.decode("utf-8-sig"), newline="")))
    assert rows[0] == (
        "path line_start line_end kind sink language data_categories sensitive confidence "
        "matched_as names recommendations"
    ).split()
    assert rows[2] == [
        "auth.py", "2", "3", "pii_in_logs", "logging", "python", "sensitive;contact",
        "true", "0.8", "name", "email;phone", "redact",
    ]


@pytest.mark.parametrize("too_large", [0, 4])
def test_code_report_includes_files_skipped_by_size(too_large):
    view = build_code_view(make_code_scan(too_large=too_large))
    scanned = view.summary.index(("Archivos escaneados", 5))
    label = "Omitidos por superar 1 MB"

    assert view.summary[scanned + 1] == (label, too_large)
    assert f"<dt>{label}</dt><dd>{too_large}</dd>" in render_code_html(view)
    assert f"| {label} | {too_large} |" in render_code_markdown(view)


def test_empty_code_report():
    view = build_code_view(make_code_scan())
    message = (
        "No se encontraron datos personales en logs ni en SDKs de terceros "
        "con las reglas de rastro"
    )
    assert view.empty
    assert message in render_code_html(view)
    assert message in render_code_markdown(view)


def test_untrusted_paths():
    paths = ("<script>.py", "=cmd.js", "a|b.py", "a\u202eb.py")
    scan = make_code_scan(*(make_code_finding(path) for path in paths))
    view = build_code_view(scan)
    html = render_code_html(view)
    markdown = render_code_markdown(view)
    rows = csv.DictReader(io.StringIO(render_code_csv(scan).decode("utf-8-sig"), newline=""))
    parser = ReportParser()
    parser.feed(html)
    assert parser.scripts == 0
    assert "&lt;script&gt;.py" in html
    assert r"\<script\>.py" in markdown
    assert r"a\|b.py" in markdown
    assert {row["path"] for row in rows} == {"<script>.py", "'=cmd.js", "a|b.py", "a�b.py"}
    for report in (html, markdown):
        assert "\u202e" not in report
        assert "a�b.py" in report
