import re
import subprocess
import sys
from html.parser import HTMLParser

import pytest
from typer.testing import CliRunner

from rastro.cli import app
from rastro.models import ConfigSettings, LLMSettings, LLMSummary
from rastro.report.html import render_html
from rastro.report.view import build_view
from tests.unit.report.scans import SENTINELS, make_column, make_scan, make_table
from tests.unit.report.test_view import mixed_scan as mixed_scan


class Document(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.tags = []
        self.elements = []
        self.stack = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.tags.append((tag, attrs))
        if tag not in {"meta", "link", "img", "base", "br", "hr", "input"}:
            element = (tag, attrs, [])
            self.elements.append(element)
            self.stack.append(element)

    def handle_data(self, data):
        for _, _, chunks in self.stack:
            chunks.append(data)

    def handle_endtag(self, tag):
        assert self.stack.pop()[0] == tag

    def texts(self, tag):
        return ["".join(chunks).strip() for name, _, chunks in self.elements if name == tag]

    @property
    def visible(self):
        return self.texts("body")[0]


def render(scan):
    return Document(render_html(build_view(scan)))


def add_config(scan, *, stale=()):
    scan.settings.config = ConfigSettings(
        file_name="rastro.yml", sha256="a" * 64, marks=3, applied=2, stale=list(stale),
    )
    return scan


@pytest.fixture
def typical_scan():
    column = make_column(
        risk=dict(level="high", score=65, factors=[dict(code="identifiable", points=15)]),
        recommendations=["limit"],
    )
    return make_scan(
        make_table("clientes", columns=[column, make_column("dudosa", status="ambiguous")],
                   risk=dict(level="high", score=65)),
        make_table("pedidos_historicos", risk=dict(level="medium", score=40)),
        make_table("registros", risk=dict(level="critical", score=84)),
        make_table("pedidos_recientes", risk=dict(level="low", score=20)),
        recommendations=[dict(id="limit", title="Limita el acceso", text="Revisa los permisos.")],
    )


def test_structure(typical_scan):
    scan = add_config(typical_scan, stale=[dict(schema="public", table="antigua")])
    html = render_html(build_view(scan))
    assert html.startswith("<!DOCTYPE html>")
    assert re.search(
        r'<head>\s*<meta charset="utf-8">\s*'
        r'<meta http-equiv="Content-Security-Policy" '
        r"""content="default-src 'none'; style-src 'unsafe-inline'">\s*"""
        r'<meta name="viewport" content="width=device-width, initial-scale=1">\s*'
        r"<title>[^<]+</title>\s*<style>",
        html,
    )
    doc = Document(html)
    headings = [
        "".join(chunks).strip() for tag, _, chunks in doc.elements if tag in {"h1", "h2"}
    ]
    assert headings == [
        "Reporte de pedidos", "Resumen", "Tablas por riesgo", "Recomendaciones", "Inventario",
        "Revisar", "Marcadas como no personales", "Marcas obsoletas", "Cómo se calcula", "Límites",
    ]
    assert doc.visible.count("Herramienta técnica de apoyo; no es asesoría legal") >= 1


def test_typical_inventory_and_risk(typical_scan):
    doc = render(typical_scan)
    details = [(attrs, "".join(text)) for tag, attrs, text in doc.elements if tag == "details"]
    assert {attrs["id"] for attrs, _ in details if "open" in attrs} == {
        "nivel-critical", "nivel-high", "revisar",
    }
    assert sum(attrs.get("id", "").startswith("t-") for attrs, _ in details) == 4
    assert [value for value in doc.texts("summary") if value.startswith("Fragmentos")] == [
        "Fragmentos para rastro.yml (1)", "Fragmentos para rastro.yml (2)",
        "Fragmentos para rastro.yml (1)", "Fragmentos para rastro.yml (1)",
    ]
    assert len(doc.texts("pre")) == 5
    assert doc.texts("h4") == [
        "public · registros", "public · clientes", "public · pedidos_historicos",
        "public · pedidos_recientes",
    ]
    assert doc.visible.count("Revisa los permisos.") == 1
    assert doc.visible.count("Limita el acceso") == 1
    assert "rut_cliente" in doc.texts("td")
    assert "Medidas para esta tabla" in doc.visible
    assert "Hallazgos (2)" in doc.texts("summary")
    for value in ("Limita el acceso", "Revisa los permisos.", "dudosa", "name.rut",
                  "identificable", "Columnas no personales: 0"):
        assert value in doc.visible


def test_no_personal_columns():
    doc = render(make_scan(make_table(columns=[make_column(status="not_personal")])))
    assert "No se encontraron datos personales en la muestra" in doc.texts("p")
    assert "Qué hacer primero" not in doc.visible
    assert not any(attrs.get("aria-hidden") == "true" for _, attrs in doc.tags)
    assert "Columnas no personales: 1" in doc.visible


@pytest.mark.parametrize("all_failed", [False, True])
def test_failed_tables(all_failed):
    failed = make_table("fallida", schema="ventas", error="SENTINEL_ERROR", columns=[])
    doc = render(make_scan(failed) if all_failed else make_scan(failed, make_table()))
    assert "ventas · fallida" in doc.visible
    assert "SENTINEL_ERROR" not in doc.visible
    assert ("Todas las tablas fallaron." in doc.visible) is all_failed


def test_applied_and_stale_marks():
    mark = dict(scope="table", reason="Campo de prueba", marked_by="Ada", marked_at="2026-11-30")
    table = make_table("marcada", columns=[
        make_column("primera", sensitive=True, dismissal=mark),
        make_column("segunda", dismissal=mark),
    ])
    doc = render(add_config(make_scan(table), stale=[
        dict(schema="archivo", table="antigua", column="desconocida"),
    ]))
    for value in ("Campo de prueba", "Ada", "2026-11-30", "las reglas la consideraban sensible",
                  "todas (2)", "rastro.yml", "Aplicadas", "antigua", "desconocida"):
        assert value in doc.visible
    assert sum("Campo de prueba" in row for row in doc.texts("tr")) == 1


def test_config_without_stale_marks():
    doc = render(add_config(make_scan(make_table())))
    assert "Marcas obsoletas" not in doc.texts("h2")
    assert "Configuración de marcas" in doc.texts("h2")
    assert "Aplicadas" in doc.visible


def test_without_ai():
    doc = render(make_scan(make_table()))
    assert "Costo en USD" not in doc.visible
    assert "Modelo de IA" not in doc.visible
    assert "No hay marcas aplicadas." in doc.visible
    assert "Configuración de marcas" not in doc.texts("h2")
    assert "Marcas obsoletas" not in doc.visible


def test_with_ai():
    scan = make_scan(make_table())
    scan.settings.layers.append("llm")
    scan.settings.llm = LLMSettings(
        provider="openai", model="modelo-ficticio", effort="low", max_usd=1,
        max_columns=1, prompt_version="v1", prices_verified_at="2026-11-30", dry_run=False,
    )
    scan.summary.llm = LLMSummary(
        candidate_columns=1, sent_columns=1, calls=1, failed_calls=0, invalid_items=0,
        upgraded_columns=0, skipped_budget=0, skipped_limit=0, input_tokens=1,
        cached_input_tokens=0, output_tokens=1, reasoning_tokens=0, cost_usd=0,
        stopped_by_budget=False, duration_s=1,
    )
    doc = render(scan)
    assert "modelo-ficticio" in doc.visible
    assert dict(zip(doc.texts("dt"), doc.texts("dd"), strict=True))["Costo en USD"] == "0.0"


def test_scan_text_is_inert_and_private_values_are_omitted():
    payload = (
        '<script>alert(1)</script> "><img src=x onerror=alert(1)> </style><style>*{} '
        '{{ 7*7 }} {% raw %} ![x](https://ejemplo.invalid/p.png) '
        '[a](javascript:alert(1)) | ` \\ \n\t\u202e'
    )
    schema, table, column, reason, rule = (
        f"{kind}: {payload}" for kind in ("schema", "table", "column", "reason", "rule")
    )
    marked_by = 'by: <script>alert(1)</script> "><img src=x onerror=alert(1)> {{ 7*7 }}\n\t\u202e'
    active = make_column(column, recommendations=["safe-id"])
    active.findings[0].rule_id = rule
    marked = make_column(dismissal=dict(scope="column", reason=reason, marked_by=marked_by))
    scan = make_scan(
        make_table(table, schema=schema, columns=[active, marked],
                   risk=dict(score=65, level="high")),
        recommendations=[
            dict(id="safe-id", title="Título " + payload, text="Texto " + payload),
        ],
    )
    scan.source.database = "base: " + payload
    html = render_html(build_view(scan))
    doc = Document(html)
    assert scan.source.database in doc.texts("title")[0]
    for value in (schema, table, column, reason, marked_by, rule):
        assert value in doc.visible
    assert "Título " + payload in doc.visible and "Texto " + payload in doc.visible
    assert "{{ 7*7 }}" in doc.visible and not re.search(r"\b49\b", doc.visible)
    forbidden = re.compile(r"url\(|@import|https?://|//", re.IGNORECASE)
    assert len(doc.texts("style")) == 1
    assert not forbidden.search(doc.texts("style")[0])
    for tag, attrs in doc.tags:
        assert tag not in {"script", "img", "iframe", "link", "object", "base"}
        for key, value in attrs.items():
            assert not key.startswith("on") and key != "src"
            if key in {"href", "id"}:
                prefix = "#" if key == "href" else ""
                assert re.fullmatch(prefix + (
                    r"(?:t-\d+|nivel-(?:critical|high|medium|low)|resumen|riesgo|"
                    r"rec-safe-id|recomendaciones|inventario|revisar|marcadas|calculo|limites)"
                ), value)
            if key == "style":
                assert re.fullmatch(r"flex:\d+|width:\d+%", value)
            assert not forbidden.search(value or "")
            assert not any(part in (value or "") for part in (
                "{{", "{%", "alert(1)", "`", "\\", "\n", "\t", "\u202e",
            ))
    assert ("article", {"class": "recommendation", "id": "rec-safe-id"}) in doc.tags
    assert any(attrs.get("href") == "#rec-safe-id" for _, attrs in doc.tags)
    assert any(attrs.get("style") == "width:65%" for _, attrs in doc.tags)
    assert any(attrs.get("style") == "flex:1" for _, attrs in doc.tags)
    assert all(sentinel not in html for sentinel in SENTINELS)


def test_design_tokens_and_badges(typical_scan):
    doc = render(typical_scan)
    css, = doc.texts("style")
    for color in ("1f2328", "ffffff", "f6f8fa", "d0d7de", "b42318", "c4320a",
                  "9a6700", "1a7f37", "6e7781", "57606a", "0b4f8a", "fef3f2",
                  "fff4ed", "fff8c5", "8a5a00", "dafbe1", "116329"):
        assert re.search(rf"--[a-z-]+:\s*#{color}\b", css)
    _, print_css = css.split("@media print")
    assert "details::details-content" in print_css and "content-visibility: visible" in print_css
    assert ":not(summary)" in print_css and "display: block" in print_css
    assert re.search(r"\.toc, \.distribution, \.yaml\s*\{\s*display: none", print_css)
    assert "@media (max-width: 640px)" in css
    assert "@media (max-width: 1024px)" in css
    assert "position: sticky" in css and "overflow-wrap: anywhere" in css
    badges = ["".join(text).strip() for _, attrs, text in doc.elements
              if "badge" in attrs.get("class", "").split()]
    assert badges and all(badges)
    assert {"crítico", "alto", "medio", "bajo", "ambiguo"} <= set(badges)


@pytest.fixture
def scan_file(tmp_path, typical_scan):
    path = tmp_path / "escaneo.json"
    path.write_text(typical_scan.model_dump_json(by_alias=True), encoding="utf-8")
    return path


@pytest.mark.parametrize("fmt", ["md", "csv"])
def test_cli_loads_neither_html_renderer_nor_jinja_for_other_formats(scan_file, fmt):
    code = """
import sys
from typer.testing import CliRunner
from rastro.cli import app

result = CliRunner().invoke(app, ["report", sys.argv[1], "-f", sys.argv[2]])
assert result.exit_code == 0, (result.output, result.exception)
assert "jinja2" not in sys.modules
assert "rastro.report.html" not in sys.modules
"""
    result = subprocess.run([sys.executable, "-c", code, str(scan_file), fmt],
                            capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr


def test_cli_html(scan_file):
    result = CliRunner().invoke(app, ["report", str(scan_file), "-f", "html"])
    assert result.exit_code == 0, result.output
    assert result.stdout_bytes.startswith(b"<!DOCTYPE html>")


def test_summary_priorities_and_navigation():
    risk = dict(level="high", score=65)
    tables = [
        make_table(f"tabla_{i}", columns=[make_column(risk=risk | {"factors": []})], risk=risk)
        for i in range(8)
    ]
    tables.append(make_table("incierta", columns=[make_column(status="ambiguous")]))
    doc = render(make_scan(*tables))
    assert "8 tablas y 8 columnas en nivel alto" in doc.visible
    assert [name for name in ("Personales", "Sensibles", "Ambiguas", "Marcadas")
            if name in doc.texts("dt")] == ["Personales", "Sensibles", "Ambiguas", "Marcadas"]
    assert "NivelTablasColumnas" in doc.texts("tr")
    assert sum(attrs.get("aria-hidden") == "true" for _, attrs in doc.tags) == 2
    assert "Qué hacer primero" in doc.texts("h3")
    priority, = doc.texts("ol")
    assert "y 2 más" in priority
    assert all(f"tabla_{i}" in priority for i in range(6))
    assert "tabla_6" not in priority and "tabla_7" not in priority
    assert "Sin puntaje" in doc.texts("h3")
    assert "Esquema public" in doc.texts("h3")
    assert ("nav", {"class": "toc", "aria-label": "Índice"}) in doc.tags
    assert [attrs["href"] for tag, attrs in doc.tags if tag == "a"][:8] == [
        "#resumen", "#riesgo", "#recomendaciones", "#inventario",
        "#revisar", "#marcadas", "#calculo", "#limites",
    ]


def test_thresholds_and_start_time():
    from dataclasses import replace

    from rastro.report.markdown import render_markdown

    view = build_view(make_scan())
    view = replace(view, calculation=replace(view.calculation, thresholds_text="OTROS_CORTES"))
    doc = Document(render_html(view))
    assert re.search(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2} UTC", doc.visible)
    assert "Cortes de nivel: OTROS_CORTES" in doc.visible
    assert r"OTROS\_CORTES" in render_markdown(view)



def test_review_folds_above_ten_rows():
    scan = make_scan(make_table(columns=[
        make_column(f"ambigua_{i}", status="ambiguous") for i in range(11)
    ]))
    doc = render(scan)
    details = {attrs.get("id"): attrs for tag, attrs in doc.tags if tag == "details"}
    assert "open" not in details["revisar"]
    assert "open" not in details["marcadas"]
    assert "Revisar (11)" in doc.texts("summary")


def test_mixed_marks_are_listed_in_html(mixed_scan):
    doc = render(add_config(mixed_scan))
    sections = {
        attrs.get("id"): "".join(chunks) for tag, attrs, chunks in doc.elements
        if tag in {"section", "details"} and attrs.get("id")
    }
    for name in ("rut_x", "diag_x", "otra_x"):
        assert name in sections["marcadas"]
        assert name not in sections["inventario"]
