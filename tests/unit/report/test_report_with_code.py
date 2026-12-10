import re
from pathlib import Path

import pytest
from typer.testing import CliRunner

from rastro.cli import app
from rastro.report.code_html import render_code_html
from rastro.report.code_markdown import render_code_section_markdown
from rastro.report.code_view import EMPTY_MESSAGE, build_code_view
from rastro.report.html import render_html
from rastro.report.view import build_view
from tests.unit.report.code_scans import make_code_finding, make_code_scan
from tests.unit.report.scans import make_scan, make_table

TEMPLATES = Path(__file__).resolve().parents[3] / "src" / "rastro" / "report" / "templates"
STYLE = re.compile(r"<style>.*?</style>", re.DOTALL)


@pytest.fixture
def code_scan():
    paths = ("<script>.py", "=cmd.js", "a|b.py")
    return make_code_scan(*(make_code_finding(path) for path in paths))


def combined_report(tmp_path, code_scan, fmt):
    base = tmp_path / "scan.json"
    base.write_text(make_scan(make_table()).to_json(), encoding="utf-8")
    code = tmp_path / "code.json"
    code.write_text(code_scan.to_json(), encoding="utf-8")
    result = CliRunner().invoke(app, ["report", str(base), "--code", str(code), "-f", fmt])
    assert result.exit_code == 0
    return result.stdout


def test_html_inserts_code_between_inventory_and_review(tmp_path, code_scan):
    html = combined_report(tmp_path, code_scan, "html")

    assert re.search(
        r'<section id="inventario">.*?</section>\s*<section id="codigo">.*?</section>\s*'
        r'<details class="fold" id="revisar"', html, re.DOTALL,
    )
    assert re.search(
        r'<a class="chip literal" href="#inventario">Inventario \(1\)</a>\s*'
        r'<a class="chip literal" href="#codigo">Código \(3\)</a>\s*'
        r'<a class="chip literal" href="#revisar">', html,
    )
    assert "&lt;script&gt;.py" in html
    assert "<script" not in html
    assert ">=cmd.js</th>" in html
    assert ">a|b.py</th>" in html


def test_markdown_inserts_code_between_inventory_and_review(tmp_path, code_scan):
    markdown = combined_report(tmp_path, code_scan, "md")
    code_section = render_code_section_markdown(build_code_view(code_scan)).rstrip("\n")
    after_inventory = markdown.split("## Inventario\n", 1)[1]

    assert f"\n\n{code_section}\n\n## Revisar\n" in after_inventory
    assert r"| \<script\>.py |" in after_inventory
    assert "| =cmd.js |" in after_inventory
    assert r"| a\|b.py |" in after_inventory
    assert "<script>" not in after_inventory


@pytest.mark.parametrize("fmt", ["html", "md"])
def test_empty_code_section_is_rendered(tmp_path, fmt):
    report = combined_report(tmp_path, make_code_scan(), fmt)

    assert EMPTY_MESSAGE in report
    if fmt == "html":
        assert 'href="#codigo">Código (0)</a>' in report
    else:
        assert "## Código\n" in report


def test_base_html_without_code_only_has_shared_style():
    html = render_html(build_view(make_scan()))
    head = html.split("</head>", 1)[0]
    shared_style = (TEMPLATES / "_styles.html.j2").read_text(encoding="utf-8")

    assert STYLE.findall(html) == STYLE.findall(head) == [shared_style]
    assert 'id="codigo"' not in html


def test_code_style_only_changes_wrapping_inside_code_table():
    style = (TEMPLATES / "_code_styles.html.j2").read_text(encoding="utf-8").strip()

    assert STYLE.fullmatch(style)
    for token in ("<style", "</style>"):
        assert style.count(token) == 1
    for token in ("{%", "{{", "{#", "url(", "@import", "//"):
        assert token not in style.lower()

    css = style.removeprefix("<style>").removesuffix("</style>")
    rules = re.findall(r"([^{}]+)\{([^{}]+)\}", css)
    assert {
        selector.strip(): declarations.strip()
        for selectors, declarations in rules
        for selector in selectors.split(",")
    } == {
        '#codigo th[scope="col"]': "overflow-wrap: normal;",
        "#codigo td": "overflow-wrap: normal;",
        '#codigo th[scope="row"]': "overflow-wrap: anywhere;",
    }


@pytest.mark.parametrize("standalone", [False, True], ids=["combined", "standalone"])
def test_reports_with_code_include_both_styles_in_head(code_scan, standalone):
    code_view = build_code_view(code_scan)
    if standalone:
        html = render_code_html(code_view)
    else:
        html = render_html(build_view(make_scan()), code_view)
    head = html.split("</head>", 1)[0].split("<head>", 1)[1]
    expected = [
        (TEMPLATES / name).read_text(encoding="utf-8").strip()
        for name in ("_styles.html.j2", "_code_styles.html.j2")
    ]

    assert STYLE.findall(html) == STYLE.findall(head) == expected
