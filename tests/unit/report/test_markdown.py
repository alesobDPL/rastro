import re

from tests.unit.report.scans import ODD_NAME, SENTINELS, make_column, make_scan, make_table


def test_markdown_sections_and_escaping():
    from rastro.report.markdown import render_markdown
    from rastro.report.view import build_view

    scan = make_scan(make_table(ODD_NAME, ODD_NAME, [make_column(ODD_NAME + "`````")]))
    output = render_markdown(build_view(scan))
    headings = [line for line in output.splitlines() if line.startswith("## ")]
    assert headings == [
        "## Resumen", "## Tablas por riesgo", "## Inventario", "## Revisar",
        "## Marcadas como no personales", "## Marcas obsoletas", "## Cómo se calcula",
        "## Límites", "## Fragmentos YAML",
    ]
    prose, yaml_block = output.split("## Fragmentos YAML", 1)
    assert r"a\|b" in prose and r"\[x\]\(http://e.com\)" in prose
    assert r"\!\[i\]\(u\)" in prose and r"\<script\>" in prose
    assert r"{{ 7\*7 }}" in prose and "{{ 7*7 }}" in yaml_block
    assert not re.search(r"(?<!\\)\[(?:x|i)\]\(", prose)
    assert all("a|b" not in line for line in prose.splitlines())
    assert "``````yaml\n" in yaml_block and output.endswith("``````\n")
    assert all(item not in output for item in SENTINELS)
