import csv
import json
import re
from collections.abc import Iterator
from html import unescape
from io import StringIO
from time import perf_counter
from urllib.parse import unquote, urlsplit

import pytest
from typer.testing import CliRunner

from eval.dataset.build import DEFAULT_SEED, Dataset, build_dataset
from eval.dataset.load import load_dataset
from rastro.cli import app
from rastro.detection.detect import detect_column
from rastro.masking import mask
from rastro.models import Detector, Scan, ValueKind
from rastro.report.csv_report import render_csv
from rastro.report.html import render_html
from rastro.report.markdown import render_markdown
from rastro.report.view import build_view

pytestmark = [pytest.mark.integration, pytest.mark.mysql]
runner = CliRunner()


@pytest.fixture(scope="module")
def dataset(mysql_url):
    load_dataset(mysql_url, DEFAULT_SEED)
    return build_dataset(DEFAULT_SEED)


@pytest.fixture(scope="module")
def scan_output(mysql_url, dataset, tmp_path_factory):
    destination = tmp_path_factory.mktemp("mysql") / "scan.json"
    args = ["scan", mysql_url, "--no-config", "-o", str(destination)]
    for schema in dataset.schemas:
        args.extend(["--schema", schema.name])

    started = perf_counter()
    result = runner.invoke(app, args)
    return result, destination, perf_counter() - started


def _parse_scan(text: str) -> Scan:
    try:
        return Scan.from_json(text)
    except ValueError:
        pytest.fail("El JSON no cumple el contrato del escaneo.", pytrace=False)


@pytest.fixture(scope="module")
def full_scan(scan_output):
    result, destination, _ = scan_output
    exit_code = result.exit_code
    assert exit_code == 0
    return _parse_scan(destination.read_text(encoding="utf-8"))


def test_scan_mysql_dataset_e2e(scan_output, full_scan, dataset):
    result, _, elapsed = scan_output
    if result.stdout:
        pytest.fail("El escaneo escribió en stdout pese a indicar un archivo.", pytrace=False)

    if full_scan.schema_version != "4" or "schema_version" not in full_scan.model_fields_set:
        pytest.fail("El JSON debe declarar la versión 4.", pytrace=False)
    engine = full_scan.source.engine
    failed_tables = full_scan.summary.failed_tables
    assert engine == "mysql"
    assert failed_tables == 0
    assert {table.schema_name for table in full_scan.tables} == {
        schema.name for schema in dataset.schemas
    }
    assert elapsed < 120


def test_scan_mysql_hides_columns_without_select(mysql_url, dataset, tmp_path):
    destination = tmp_path / "scan.json"
    result = runner.invoke(app, [
        "scan", mysql_url, "--no-config", "-o", str(destination),
        "--schema", "veterinaria", "--schema", "permisos",
    ])

    exit_code = result.exit_code
    assert exit_code == 0
    scan = _parse_scan(destination.read_text(encoding="utf-8"))
    table_keys = {(table.schema_name, table.name) for table in scan.tables}
    veterinary = next(schema for schema in dataset.schemas if schema.name == "veterinaria")
    restricted_key = ("permisos", "restringida")
    assert table_keys == {("veterinaria", table.name) for table in veterinary.tables} | {
        restricted_key
    }

    # MySQL oculta en information_schema las columnas sin SELECT y el inventario queda
    # parcial sin error. test_sample_rejects_restricted_column cubre el error del conector.
    restricted = next(
        table for table in scan.tables if (table.schema_name, table.name) == restricted_key
    )
    column_names = [column.name for column in restricted.columns]
    assert column_names == ["id"]

    failed_keys = {
        (table.schema_name, table.name) for table in scan.tables if table.error is not None
    }
    failed_tables = scan.summary.failed_tables
    assert not failed_keys
    assert failed_tables == 0


def test_scan_mysql_rejects_unknown_schema(mysql_url, tmp_path):
    result = runner.invoke(app, [
        "scan", mysql_url, "--no-config", "-o", str(tmp_path / "scan.json"),
        "--schema", "no_existe",
    ])

    exit_code = result.exit_code
    assert exit_code == 1
    if "No existe uno de los esquemas solicitados." not in result.stderr:
        pytest.fail("El escaneo no comunicó el error de esquema esperado.", pytrace=False)


def _contract_terms(schema: dict) -> set[str]:
    terms = set(schema.get("properties", {}))
    terms.update(value for value in schema.get("enum", []) if isinstance(value, str))
    constant = schema.get("const")
    if isinstance(constant, str):
        terms.add(constant)
    for child in schema.values():
        if isinstance(child, dict):
            terms.update(_contract_terms(child))
        elif isinstance(child, list):
            for item in child:
                if isinstance(item, dict):
                    terms.update(_contract_terms(item))
    return terms


def _scalar_leaves(value: object) -> Iterator[str]:
    if isinstance(value, dict):
        for child in value.values():
            yield from _scalar_leaves(child)
    elif isinstance(value, list):
        for child in value:
            yield from _scalar_leaves(child)
    else:
        yield str(value)


def _payload_haystacks(payload_json: str) -> list[str]:
    def text_leaves(value: object) -> Iterator[str]:
        if isinstance(value, dict):
            for child in value.values():
                yield from text_leaves(child)
        elif isinstance(value, list):
            for child in value:
                yield from text_leaves(child)
        elif value is not None and not isinstance(value, bool):
            yield str(value)

    return list(text_leaves(json.loads(payload_json)))


def _json_leaves(dataset: Dataset) -> Iterator[str]:
    for schema in dataset.schemas:
        for table in schema.tables:
            for row in table.rows:
                for value in row:
                    if isinstance(value, (dict, list)):
                        yield from _scalar_leaves(value)


def _without_dataset_metadata(scan: Scan, dataset: Dataset, stderr: str) -> tuple[Scan, str]:
    columns_by_table = {
        (schema.name, table.name): {column.name for column in table.columns}
        for schema in dataset.schemas
        for table in schema.tables
    }
    scan = scan.model_copy(deep=True)
    progress_lines = {}
    for index, table in enumerate(scan.tables, start=1):
        table_key = (table.schema_name, table.name)
        if table_key not in columns_by_table:
            continue

        count = f"({index}/{len(scan.tables)})"
        progress_lines[f"Escaneando {table.schema_name}.{table.name} {count}"] = (
            f"Escaneando {count}"
        )
        for column in table.columns:
            if column.name not in columns_by_table[table_key]:
                continue
            # La evidencia de nombre forma parte de los metadatos del contrato.
            name_detection = detect_column(table=table.name, column=column.name, samples=[])
            name_evidence = {
                (item.rule_id, item.raw_evidence) for item in name_detection.detections
            }
            for finding in column.findings:
                if (
                    finding.detector == Detector.NAME
                    and (finding.rule_id, finding.evidence) in name_evidence
                ):
                    finding.evidence = ""
            column.name = ""
        table.schema_name = table.name = ""

    stderr = "\n".join(progress_lines.get(line, line) for line in stderr.splitlines())
    return scan, stderr


@pytest.fixture(scope="module")
def dataset_values(dataset):
    return set(dataset.iter_values()) | set(_json_leaves(dataset))


def test_privacy_no_raw_values(scan_output, full_scan, dataset, dataset_values, record_property):
    result, _, _ = scan_output
    excluded = _contract_terms(Scan.model_json_schema(by_alias=True))
    for schema in dataset.schemas:
        excluded.add(schema.name)
        for table in schema.tables:
            excluded.add(table.name)
            excluded.update(column.name for column in table.columns)

    payload, stderr = _without_dataset_metadata(full_scan, dataset, result.stderr)
    masked_samples = []
    finding_evidence = []
    for table in payload.tables:
        for column in table.columns:
            masked_samples.extend(column.masked_samples)
            finding_evidence.extend(finding.evidence for finding in column.findings)

    evidence = masked_samples + finding_evidence
    output = (*_payload_haystacks(payload.to_json()), result.stdout)
    leaks = 0
    unchanged_values = 0
    unchanged_leaks = 0
    for value in dataset_values:
        if len(value) < 4 or value in excluded:
            continue
        unchanged = mask(value, ValueKind.GENERIC) == value
        if unchanged:
            unchanged_values += 1
            haystacks = masked_samples
        else:
            haystacks = evidence if value.isdigit() and len(value) < 6 else output
        if value in stderr or any(value in haystack for haystack in haystacks):
            leaks += 1
            unchanged_leaks += unchanged
    record_property("unchanged_generic_values", unchanged_values)
    if leaks:
        pytest.fail(
            f"Se encontraron {leaks} valores sin enmascarar "
            f"({unchanged_leaks} sin cambios con el genérico).",
            pytrace=False,
        )


def _check_password(mysql_url: str, outputs: tuple[str, ...]) -> None:
    password = urlsplit(mysql_url).password
    if password and any(
        raw in output for raw in {password, unquote(password)} for output in outputs
    ):
        pytest.fail("La contraseña aparece en la salida.", pytrace=False)


def test_password_not_in_output(mysql_url, scan_output, full_scan):
    result, destination, _ = scan_output
    text = destination.read_text(encoding="utf-8")
    _check_password(mysql_url, (text, *_payload_haystacks(text), result.stdout, result.stderr))


def _report_text(report: str, fmt: str) -> str:
    if fmt == "html":
        return unescape(report)
    if fmt == "md":
        return re.sub(r"\\([|\x60*_<>\\\[\]()!#&])", r"\1", report)
    return "\n".join(cell for row in csv.reader(StringIO(report, newline="")) for cell in row)


def _report_without_samples(scan: Scan, fmt: str) -> str:
    baseline = scan.model_copy(deep=True)
    for table in baseline.tables:
        for column in table.columns:
            column.masked_samples.clear()
            for finding in column.findings:
                finding.evidence = ""

    if fmt == "csv":
        return render_csv(baseline).decode("utf-8-sig")
    renderer = render_html if fmt == "html" else render_markdown
    return renderer(build_view(baseline))


@pytest.mark.parametrize("fmt", ["html", "md", "csv"])
def test_report_privacy(mysql_url, scan_output, full_scan, dataset_values, tmp_path, fmt):
    _, scan_path, _ = scan_output
    destination = tmp_path / f"report.{fmt}"
    result = runner.invoke(app, ["report", str(scan_path), "-f", fmt, "-o", str(destination)])
    exit_code = result.exit_code
    assert exit_code == 0

    report = destination.read_text(encoding="utf-8-sig")
    output = _report_text(report, fmt)
    _check_password(mysql_url, (report, output, result.stdout, result.stderr))

    # La comparación conserva las coincidencias legítimas del formato y los metadatos.
    baseline = _report_text(_report_without_samples(full_scan, fmt), fmt)
    report_changed = output != baseline
    leaks = sum(
        (report_changed and output.count(value) > baseline.count(value))
        or value in result.stdout
        or value in result.stderr
        for value in dataset_values
        if len(value) >= 4
    )
    if leaks:
        pytest.fail(f"El reporte {fmt} expuso {leaks} valores del dataset.", pytrace=False)


def test_scan_mysql_warns_about_partial_catalog(mysql_url, dataset, tmp_path):
    destination = tmp_path / "scan.json"
    result = runner.invoke(app, [
        "scan", mysql_url, "--no-config", "-o", str(destination),
        "--schema", "veterinaria", "--schema", "permisos",
    ])

    exit_code = result.exit_code
    assert exit_code == 0
    _check_password(mysql_url, (result.stderr,))
    notices = [line for line in result.stderr.splitlines() if line.startswith("Aviso.")]
    assert (
        "Aviso. No se pudo confirmar que la cuenta tenga SELECT sobre todo el esquema permisos: "
        "MySQL oculta las tablas y columnas sin permiso, "
        "así que el inventario puede estar incompleto."
    ) in notices
    assert (
        "Aviso. La cuenta no ve todas las columnas de permisos.restringida: "
        "el inventario de esa tabla está incompleto."
    ) in notices
    assert all("veterinaria" not in line for line in notices)
    if "correo" in result.stderr:
        pytest.fail("El aviso expuso el nombre de la columna oculta.", pytrace=False)

    scan = _parse_scan(destination.read_text(encoding="utf-8"))
    restricted = next(
        table for table in scan.tables
        if (table.schema_name, table.name) == ("permisos", "restringida")
    )
    assert [column.name for column in restricted.columns] == ["id"]
    assert scan.summary.failed_tables == 0
