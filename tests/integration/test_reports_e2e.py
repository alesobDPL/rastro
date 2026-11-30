import json
import re
from html.parser import HTMLParser
from time import perf_counter
from urllib.parse import unquote, urlsplit

import pytest
from typer.testing import CliRunner

from eval.dataset.build import DEFAULT_SEED, build_dataset, write_labels
from eval.dataset.load import load_dataset
from eval.evaluate import evaluate, load_labels, load_scan, main
from rastro.cli import app
from rastro.models import Scan
from rastro.report.csv_report import render_csv
from rastro.report.html import render_html
from rastro.report.markdown import render_markdown
from rastro.report.view import build_view
from tests.integration.test_scan_e2e import _jsonb_leaves, _without_dataset_metadata

pytestmark = pytest.mark.integration
runner = CliRunner()
FORMATS = ("html", "md", "csv")


class ReportHTML(HTMLParser):
    def __init__(self, markup):
        super().__init__()
        self.elements = []
        self.texts = []
        self.head = []
        self.styles = []
        self.in_head = self.in_style = False
        self.feed(markup)
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.elements.append((tag, attrs))
        if self.in_head:
            self.head.append((tag, attrs))
        if tag == "head":
            self.in_head = True
        if tag == "style":
            self.in_style = True

    def handle_endtag(self, tag):
        if tag == "head":
            self.in_head = False
        if tag == "style":
            self.in_style = False

    def handle_data(self, data):
        self.texts.append(data)
        if self.in_style:
            self.styles.append(data)

    def assert_safe(self):
        forbidden = {"script", "iframe", "img", "link", "object", "embed", "base", "form"}
        policies = []
        for tag, attrs in self.elements:
            assert tag not in forbidden
            assert not any(key.startswith("on") for key in attrs)
            for key in ("src", "href"):
                value = (attrs.get(key) or "").strip().lower()
                assert "//" not in value
                assert not value.startswith("javascript:")
            if tag == "meta" and (attrs.get("http-equiv") or "").lower() == (
                "content-security-policy"
            ):
                policies.append((tag, attrs))
        assert len(policies) == 1
        assert self.head[0][0] == "meta" and "charset" in self.head[0][1]
        assert self.head[1] == policies[0]
        assert policies[0][1]["content"] == "default-src 'none'; style-src 'unsafe-inline'"
        assert not re.search(r"""url\(\s*['"]?\s*(?:https?|//)""",
                             "".join(self.styles), re.IGNORECASE)


def run_scan(pg_url, schemas, destination, *options):
    args = ["scan", pg_url, "-o", str(destination), *options]
    for schema in schemas:
        args.extend(("--schema", schema))
    result = runner.invoke(app, args)
    assert result.exit_code == 0, result.stderr
    return Scan.from_json(destination.read_text(encoding="utf-8"))


def run_report(scan_path, fmt, destination):
    started = perf_counter()
    result = runner.invoke(app, ["report", str(scan_path), "-f", fmt, "-o", str(destination)])
    elapsed = perf_counter() - started
    assert result.exit_code == 0, result.stderr
    return destination.read_bytes(), elapsed


@pytest.fixture(scope="module")
def scan_output(pg_url, tmp_path_factory):
    load_dataset(pg_url, DEFAULT_SEED)
    dataset = build_dataset(DEFAULT_SEED)
    path = tmp_path_factory.mktemp("reportes") / "scan.json"
    scan = run_scan(pg_url, (schema.name for schema in dataset.schemas), path, "--no-config")
    assert scan.summary.failed_tables == 0
    assert {table.schema_name for table in scan.tables} == {s.name for s in dataset.schemas}
    return dataset, path, scan


def test_metrics_match_v2(scan_output, tmp_path, capsys):
    dataset, path, _ = scan_output
    text = path.read_text(encoding="utf-8")
    v3 = load_scan(text)
    assert v3.schema_version == "3"
    assert v3.settings.config is None or v3.settings.config.applied == 0

    historical = json.loads(text)
    historical["schema_version"] = "2"
    del historical["recommendations"]
    for name in ("config", "risk_model_version"):
        del historical["settings"][name]
    for name in ("dismissed", "risk"):
        del historical["summary"][name]
    for table in historical["tables"]:
        del table["risk"]
        for column in table["columns"]:
            for name in ("risk", "dismissal", "recommendations"):
                del column[name]

    labels_path = tmp_path / "labels.csv"
    write_labels(dataset, labels_path)
    labels = load_labels(labels_path)
    assert evaluate(v3, labels) == evaluate(load_scan(json.dumps(historical)), labels)
    assert main([str(path), str(labels_path), "--results-dir", str(tmp_path)]) == 0
    captured = capsys.readouterr()
    assert "marcas de rastro.yml" not in captured.out + captured.err


@pytest.mark.parametrize("fmt", FORMATS)
def test_report_privacy(scan_output, pg_url, tmp_path, fmt, record_property):
    dataset, path, scan = scan_output
    raw, _ = run_report(path, fmt, tmp_path / f"report.{fmt}")
    text = raw.decode("utf-8-sig" if fmt == "csv" else "utf-8")
    skeleton, _ = _without_dataset_metadata(scan, dataset, "")
    if fmt == "csv":
        fixed_text = render_csv(skeleton).decode("utf-8-sig")
    else:
        renderer = render_html if fmt == "html" else render_markdown
        fixed_text = renderer(build_view(skeleton))

    names = set()
    for schema in dataset.schemas:
        names.add(schema.name)
        for table in schema.tables:
            names.add(table.name)
            names.update(column.name for column in table.columns)
    if fmt == "md":
        # En las tablas Markdown los identificadores se muestran con escapes.
        names.update(re.sub(r"([|`*_<>\\\[\]()!#&])", r"\\\1", name) for name in tuple(names))
    without_names = text
    for name in sorted(names, key=lambda value: (-len(value), value)):
        without_names = without_names.replace(name, "")

    values = set(dataset.iter_values()) | set(_jsonb_leaves(dataset))
    values = {value for value in values if len(value) >= 4}
    excluded = {value for value in values if value in fixed_text}
    record_property(f"fixed_text_exclusions_{fmt}", len(excluded))
    evidence = set()
    for table in scan.tables:
        for column in table.columns:
            evidence.update(column.masked_samples)
            evidence.update(finding.evidence for finding in column.findings)
    unexpected = (values - excluded) | {
        value for value in evidence if len(value) >= 4 and value not in fixed_text
    }
    leaks = sum(value in without_names for value in unexpected)
    if leaks:
        pytest.fail(f"{fmt}: se encontraron {leaks} valores, muestras o evidencias.", pytrace=False)
    for value in (scan.source.host, scan.source.user):
        if value and value not in fixed_text and value in without_names:
            pytest.fail(f"{fmt}: el reporte muestra datos de acceso.", pytrace=False)
    url = urlsplit(pg_url)
    if url.port is not None and str(url.port) in text:
        pytest.fail(f"{fmt}: el reporte muestra el puerto.", pytrace=False)
    if url.password and any(value in text for value in {url.password, unquote(url.password)}):
        pytest.fail(f"{fmt}: el reporte muestra la contraseña.", pytrace=False)


def test_html_security_and_performance(scan_output, tmp_path):
    _, path, _ = scan_output
    raw, elapsed = run_report(path, "html", tmp_path / "report.html")
    assert elapsed < 2
    ReportHTML(raw.decode("utf-8")).assert_safe()
