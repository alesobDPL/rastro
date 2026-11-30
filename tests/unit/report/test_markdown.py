import re
from hashlib import sha256

import pytest

from rastro.models import ConfigSettings
from tests.unit.report.scans import ODD_NAME, SENTINELS, make_column, make_scan, make_table
from tests.unit.report.test_view import mixed_scan as mixed_scan


def test_markdown_sections_and_escaping():
    from rastro.report.markdown import render_markdown
    from rastro.report.view import build_view

    scan = make_scan(make_table(ODD_NAME, ODD_NAME, [make_column(ODD_NAME + "`````")]))
    output = render_markdown(build_view(scan))
    headings = [line for line in output.splitlines() if line.startswith("## ")]
    assert headings == [
        "## Resumen", "## Tablas por riesgo", "## Inventario", "## Revisar",
        "## Marcadas como no personales", "## Cómo se calcula",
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


@pytest.mark.parametrize("has_stale", [False, True])
def test_markdown_config_section(has_stale):
    from rastro.report.markdown import render_markdown
    from rastro.report.view import build_view

    scan = make_scan(make_table("clientes"))
    scan.settings.config = ConfigSettings(
        file_name="rastro.yml", sha256="a" * 64, marks=3, applied=2,
        stale=[dict(schema="public", table="antigua")] if has_stale else [],
    )
    output = render_markdown(build_view(scan))
    config_heading = "## Configuración de marcas"
    stale_heading = "## Marcas obsoletas"
    heading = stale_heading if has_stale else config_heading
    assert output.count(f"\n{heading}\n") == 1
    assert (config_heading if has_stale else stale_heading) not in output
    assert output.index("## Marcadas como no personales") < output.index(heading)
    section = output.split(heading, 1)[1]
    assert "## Cómo se calcula" in section
    section = section.split("## Cómo se calcula", 1)[0]
    assert section.startswith("\n\n| Archivo | Marcas | Aplicadas |\n| --- | --- | --- |\n")
    assert "| rastro.yml | 3 | 2 |\n" in section
    if has_stale:
        assert (
            "| Esquema | Tabla | Columna |\n| --- | --- | --- |\n| public | antigua |  |" in section
        )
        # Huella del Markdown completo con los cortes de nivel compartidos.
        assert sha256(output.encode("utf-8")).hexdigest() == (
            "dcd7a6c9de739469a3e2645e089486f1fefec5999a9c819e1ef40ad9aafb8b7d"
        )
    else:
        assert "| Esquema | Tabla | Columna |" not in section


def test_mixed_marks_are_listed_in_markdown(mixed_scan):
    from rastro.report.markdown import render_markdown
    from rastro.report.view import build_view

    output = render_markdown(build_view(mixed_scan))
    inventory = output.split("## Inventario\n", 1)[1].split("\n## ", 1)[0]
    marked = output.split("## Marcadas como no personales\n", 1)[1].split("\n## ", 1)[0]
    for name in (r"rut\_x", r"diag\_x", r"otra\_x"):
        assert name in marked
        assert name not in inventory
