import csv
import io
import re
from collections import defaultdict
from html.parser import HTMLParser
from string import punctuation

import pytest
import yaml

from eval.dataset.build import DEFAULT_SEED, build_dataset
from eval.dataset.load import load_dataset
from rastro import cli
from rastro.llm.fake_client import FakeClient, FakeRule
from rastro.models import Category, LLMReason, Status
from tests.integration.test_reports_e2e import FORMATS, run_report, run_scan

pytestmark = pytest.mark.integration
MARKED = "Marcadas como no personales"
STALE = "Marcas obsoletas"


class ReportRows(HTMLParser):
    """Recoge filas de datos por sección y por encabezado de tabla."""

    def __init__(self, text):
        super().__init__()
        self.rows = defaultdict(list)
        self.section = self.table = ""
        self.capture = None
        self.in_summary = False
        self.row = None
        self.fragments = []
        self.feed(text)
        self.close()

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = []
        if tag == "summary":
            self.in_summary = True
        classes = (dict(attrs).get("class") or "").split()
        if tag in {"h2", "th", "td"} or (tag == "h4" and self.in_summary and "literal" in classes):
            self.capture = tag
            self.fragments = []

    def handle_data(self, data):
        if self.capture:
            self.fragments.append(data)

    def handle_endtag(self, tag):
        if tag == "summary":
            self.in_summary = False
        if tag == self.capture:
            value = "".join(self.fragments).strip()
            self.capture = None
            if tag == "h2":
                self.section, self.table = value, ""
            elif tag == "h4":
                if " · " in value:
                    self.table = value
            elif tag in {"th", "td"} and self.row is not None:
                self.row.append(value)
        if tag == "tr" and self.row:
            self.rows[self.section].append((self.table, tuple(self.row)))
            self.row = None


def markdown_rows(text):
    rows = defaultdict(list)
    section = table = ""

    def unescape(value):
        return re.sub(rf"\\([{re.escape(punctuation)}])", r"\1", value)

    for line in text.splitlines():
        if line.startswith("## "):
            section, table = line[3:], ""
        elif line.startswith("### "):
            table = unescape(line[4:])
        elif line.startswith("| "):
            cells = tuple(unescape(cell.strip()) for cell in line[1:-1].split(" | "))
            rows[section].append((table, cells))
    return rows


def columns(scan):
    return {
        (table.schema_name, table.name, column.name): column
        for table in scan.tables for column in table.columns
    }


def candidates(client):
    return {
        (request.schema_name, request.table, candidate.name)
        for request in client.requests for candidate in request.candidates
    }


def assert_report_marks(rows, marked_columns, marked_table, table_count, stale):
    for section in ("Inventario", "Tablas por riesgo", "Revisar"):
        assert all(table != " · ".join(marked_table) for table, _ in rows[section])
        for schema, table, column in marked_columns:
            assert all(
                (heading != f"{schema} · {table}" or cells[:1] != (column,))
                and cells[:3] != (schema, table, column)
                for heading, cells in rows[section]
            )
        assert all(cells[:2] != marked_table for _, cells in rows[section])
    dismissed = [cells[:3] for _, cells in rows[MARKED]]
    assert set(marked_columns) <= set(dismissed)
    assert [row for row in dismissed if row[:2] == marked_table] == [
        (*marked_table, f"todas ({table_count})")
    ]
    assert stale in {cells[:2] for _, cells in rows[STALE]}


def assert_summary(scan, active):
    active = list(active)
    assert scan.summary.personal == sum(column.status == Status.PERSONAL for column in active)
    assert scan.summary.ambiguous == sum(column.status == Status.AMBIGUOUS for column in active)
    assert scan.summary.sensitive == sum(column.sensitive for column in active)


def test_marks_end_to_end(pg_url, tmp_path, monkeypatch):
    load_dataset(pg_url, DEFAULT_SEED)
    schemas = [schema.name for schema in build_dataset(DEFAULT_SEED).schemas]
    baseline = run_scan(pg_url, schemas, tmp_path / "rules.json", "--no-config")
    original = columns(baseline)
    a = next((key for key, col in original.items() if col.status == Status.PERSONAL), None)
    b = next((key for key, col in original.items() if col.status == Status.AMBIGUOUS), None)
    assert a is not None, "El dataset no tiene columnas personales."
    assert b is not None, "El dataset no tiene columnas ambiguas."
    table = next((
        (t.schema_name, t.name) for t in baseline.tables
        if (t.schema_name, t.name) not in {a[:2], b[:2]}
        and sum(col.status == Status.PERSONAL for col in t.columns) >= 2
    ), None)
    assert table is not None, "Falta una tercera tabla con al menos dos columnas personales."
    table_columns = {key for key in original if key[:2] == table}
    marked = {a, b, *table_columns}

    stale = ("esquema_inexistente", "tabla_inexistente")
    entries = [
        {"schema": s, "table": t, "column": c, "reason": "Marca de prueba"}
        for s, t, c in (a, b)
    ]
    entries.extend(
        {"schema": s, "table": t, "reason": "Marca de tabla de prueba"}
        for s, t in (table, stale)
    )
    config_path = tmp_path / "rastro.yml"
    config_path.write_text(
        yaml.safe_dump({"version": 1, "not_personal": entries}), encoding="utf-8",
    )

    client = FakeClient([FakeRule("", Category.CONTACT, None, 0.8, LLMReason.TABLE_CONTEXT)])
    monkeypatch.setattr(cli, "_make_llm_client", lambda *args, **kwargs: client)
    path = tmp_path / "marked.json"
    configured = run_scan(pg_url, schemas, path, "--config", str(config_path), "--llm")
    configured_columns = columns(configured)
    config = configured.settings.config
    assert config is not None and (config.marks, config.applied) == (4, 3)
    assert [(item.schema_name, item.table, item.column) for item in config.stale] == [
        (*stale, None)
    ]
    assert configured.summary.failed_tables == baseline.summary.failed_tables == 0
    assert configured.summary.tables == baseline.summary.tables
    assert configured.summary.columns == baseline.summary.columns
    assert configured.summary.dismissed == len(marked)
    assert {key for key, col in configured_columns.items() if col.dismissal} == marked
    for key in marked:
        column = configured_columns[key]
        assert column.risk is None and column.llm_review is None
        assert column.status == original[key].status
    sent = candidates(client)
    assert sent.isdisjoint(marked)
    requests = {(request.schema_name, request.table): request for request in client.requests}
    assert table not in requests

    for fmt in FORMATS:
        raw, _ = run_report(path, fmt, tmp_path / f"marked.{fmt}")
        if fmt == "csv":
            rows = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""))
            assert {
                (row["schema"], row["table"], row["column"])
                for row in rows if row["dismissed"] == "true"
            } == marked
        else:
            text = raw.decode("utf-8")
            rows = ReportRows(text).rows if fmt == "html" else markdown_rows(text)
            assert_report_marks(rows, (a, b), table, len(table_columns), stale)

    client.requests.clear()
    restored = run_scan(pg_url, schemas, tmp_path / "restored.json", "--no-config", "--llm")
    restored_columns = columns(restored)
    assert restored.settings.config is None
    assert restored.summary.dismissed == 0
    assert restored_columns.keys() == configured_columns.keys() == original.keys()
    assert all(col.dismissal is None for col in restored_columns.values())
    assert restored.summary.columns == baseline.summary.columns
    assert restored.summary.tables == baseline.summary.tables
    assert restored.summary.failed_tables == baseline.summary.failed_tables
    for key, old in original.items():
        new = restored_columns[key]
        if new.status != old.status:
            assert new.status == Status.PERSONAL
            assert new.llm_review is not None
        if new.sensitive != old.sensitive:
            assert new.sensitive and new.llm_review is not None
    assert_summary(baseline, original.values())
    assert_summary(restored, restored_columns.values())
    assert_summary(configured, (col for key, col in restored_columns.items() if key not in marked))
    restored_sent = candidates(client)
    assert b in restored_sent
    assert sent == restored_sent - marked
    for request in client.requests:
        key = (request.schema_name, request.table)
        if key in {a[:2], b[:2]} and key in requests:
            assert requests[key].columns == request.columns
