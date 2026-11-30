import csv
import io
import re
from codecs import BOM_UTF8
from itertools import groupby
from uuid import uuid4

import psycopg
import pytest
import yaml
from psycopg import sql

from rastro.models import Status
from tests.integration.test_marks_e2e import MARKED, ReportRows, markdown_rows
from tests.integration.test_reports_e2e import FORMATS, ReportHTML, run_report, run_scan

pytestmark = pytest.mark.integration
TABLE = "<script>alert(1)</script>"
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
HOSTILE_NAMES = (
    '"><img src=x onerror=alert(1)>',
    "</style><style>*{}",
    "{{ 7*7 }}",
    "{% raw %}",
    "![x](https://ejemplo.invalid/p.png)",
    "[a](javascript:alert(1))",
    "a|b",
    "a`b",
    "a\\b",
    "a\nb",
    "a\tb",
    "a\u202eb",
    "=1+1",
    "+1",
    "-1",
    "@SUM(A1)",
    "\t=1",
    "\r=1",
)


@pytest.fixture
def hostile_schema(pg_url):
    schema = f"report_test_{uuid4().hex[:8]}"
    names = (*HOSTILE_NAMES, "correo")
    assert all(len(name.encode("utf-8")) <= 63 for name in (*names, TABLE))
    table = sql.Identifier(schema, TABLE)
    definitions = sql.SQL(", ").join(
        sql.SQL("{} text").format(sql.Identifier(name)) for name in names
    )
    placeholders = sql.SQL(", ").join(sql.Placeholder() for _ in names)
    with psycopg.connect(pg_url, autocommit=True) as connection:
        with connection.transaction():
            connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
            connection.execute(sql.SQL("CREATE TABLE {} ({})").format(table, definitions))
            with connection.cursor() as cursor:
                cursor.executemany(
                    sql.SQL("INSERT INTO {} VALUES ({})").format(table, placeholders),
                    [(f"persona{index}@ejemplo.invalid",) * len(names) for index in range(1, 6)],
                )
        try:
            yield schema
        finally:
            connection.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


def read_csv(raw):
    assert raw.startswith(BOM_UTF8)
    header, *rows = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""))
    assert rows and all(len(row) == len(header) for row in rows)
    return [dict(zip(header, row, strict=True)) for row in rows]


def assert_markdown_safe(text):
    text = re.sub(r"^(`{3,})yaml\n.*?^\1$", "", text, flags=re.MULTILINE | re.DOTALL)
    assert not re.search(r"`{3,}", text), "Quedó una valla de código sin retirar."
    for marker in ("<script", "<img", "<style", "](http", "](javascript", "!["):
        match = re.search(r"(?<!\\)" + re.escape(marker), text, re.IGNORECASE | re.ASCII)
        assert match is None, f"Secuencia sin escapar: {match.group()!r}"
    for in_table, lines in groupby(text.splitlines(), key=lambda line: line.startswith("|")):
        if in_table:
            widths = [len(re.findall(r"(?<!\\)(?:\\\\)*\|", line)) for line in lines]
            assert len(set(widths)) == 1


def test_reports_escape_database_identifiers(pg_url, hostile_schema, tmp_path):
    path = tmp_path / "scan.json"
    scan = run_scan(pg_url, (hostile_schema,), path, "--no-config")
    assert scan.summary.failed_tables == 0
    (table,) = scan.tables
    assert table.name == TABLE
    personal = {col.name for col in table.columns if col.status == Status.PERSONAL}
    assert set(HOSTILE_NAMES) <= personal

    reports = {fmt: run_report(path, fmt, tmp_path / f"report.{fmt}")[0] for fmt in FORMATS}
    parsed = ReportHTML(reports["html"].decode("utf-8"))
    parsed.assert_safe()
    assert sum(tag == "style" for tag, _ in parsed.elements) == 1
    assert any(f"{hostile_schema} · {TABLE}" == text.strip() for text in parsed.texts)
    assert {"{{ 7*7 }}", "{% raw %}", HOSTILE_NAMES[4]} <= set(parsed.texts)
    assert "49" not in parsed.texts

    rows = read_csv(reports["csv"])
    checked_fields = ("schema", "table", "column", "data_type", "recommendations",
                      "dismissal_reason")
    for row in rows:
        assert all(not row[field].startswith(FORMULA_PREFIXES) for field in checked_fields)
    assert {row["column"] for row in rows} == {
        "'" + name if name.startswith(FORMULA_PREFIXES) else name
        for name in (*HOSTILE_NAMES, "correo")
    }
    assert_markdown_safe(reports["md"].decode("utf-8"))


def test_reports_escape_mark_text(pg_url, hostile_schema, tmp_path):
    reason, marked_by = "=1+1", "@SUM(A1)"
    config = tmp_path / "rastro.yml"
    config.write_text(yaml.safe_dump({"version": 1, "not_personal": [{
        "schema": hostile_schema, "table": TABLE, "column": reason,
        "reason": reason, "marked_by": marked_by,
    }]}), encoding="utf-8")
    path = tmp_path / "scan.json"
    scan = run_scan(pg_url, (hostile_schema,), path, "--config", str(config))
    assert scan.settings.config is not None and scan.settings.config.applied == 1
    reports = {fmt: run_report(path, fmt, tmp_path / f"report.{fmt}")[0] for fmt in FORMATS}
    html = reports["html"].decode("utf-8")
    ReportHTML(html).assert_safe()
    expected = (hostile_schema, TABLE, reason, reason, marked_by)
    assert expected in {cells[:5] for _, cells in ReportRows(html).rows[MARKED]}
    markdown = reports["md"].decode("utf-8")
    assert expected in {cells[:5] for _, cells in markdown_rows(markdown)[MARKED]}
    marked_section = markdown.split(f"## {MARKED}\n", 1)[1].split("\n## ", 1)[0]
    assert r"@SUM\(A1\)" in marked_section
    assert r"\<script\>alert\(1\)\</script\>" in marked_section

    (row,) = [row for row in read_csv(reports["csv"]) if row["dismissed"] == "true"]
    assert row["column"] == row["dismissal_reason"] == "'" + reason
