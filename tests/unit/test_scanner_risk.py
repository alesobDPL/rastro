import ast
from pathlib import Path

import pytest
import yaml

from rastro.config import load_config
from rastro.connectors.types import TableInfo, TableSample
from rastro.llm.fake_client import FakeClient, FakeRule
from rastro.llm.layer import LLMOptions
from rastro.models import Category, LLMReason, RiskFactor, RiskSummary, Scan, Status
from rastro.scanner import ScanRequest, run_scan
from tests.unit.test_scanner import MemoryConnector, text_column


def risk_connector(*names: str) -> MemoryConnector:
    return MemoryConnector((
        TableInfo("lucernario", "inventario_opalino", 1, [text_column(name) for name in names]),
        TableSample(0, {}),
    ))


def write_marks(tmp_path, **target):
    path = tmp_path / "rastro.yml"
    marks = [{"schema": "lucernario", "table": "inventario_opalino",
              "reason": "Registro simulado", **target}]
    path.write_text(yaml.safe_dump({"version": 1, "not_personal": marks}), encoding="utf-8")
    return load_config(path)


def test_llm_upgrade_receives_risk_and_recommendations():
    name = "notas_opalinas"
    connector = MemoryConnector((
        TableInfo("lucernario", "inventario_opalino", 1, [text_column(name)]),
        TableSample(1, {name: ["granulado violeta"]}),
    ))
    client = FakeClient([FakeRule(name, Category.MINORS, None, 0.8, LLMReason.TABLE_CONTEXT)])

    scan = run_scan(connector, ScanRequest(llm=LLMOptions()), llm_client=client)

    column, = scan.tables[0].columns
    assert scan.summary.llm.upgraded_columns == 1
    assert column.risk is not None
    assert column.recommendations


@pytest.mark.parametrize("target", [{"column": "diagnostico"}, {}], ids=["column", "table"])
def test_marks_exclude_risk_and_recommendations(tmp_path, target):
    connector = risk_connector("diagnostico")
    baseline, = run_scan(connector, ScanRequest()).tables
    assert baseline.risk is not None
    assert baseline.columns[0].risk is not None
    assert baseline.columns[0].recommendations

    scan = run_scan(connector, ScanRequest(config=write_marks(tmp_path, **target)))

    table, = scan.tables
    column, = table.columns
    assert column.dismissal is not None
    assert column.risk is None
    assert column.recommendations == []
    assert table.risk is None


def test_marking_only_contact_removes_identifiable_factor(tmp_path):
    connector = risk_connector("email", "diagnostico")
    baseline = run_scan(connector, ScanRequest())
    contact, sensitive = baseline.tables[0].columns
    assert contact.status == Status.PERSONAL
    assert Category.CONTACT in contact.categories
    assert sensitive.sensitive
    assert sensitive.risk is not None
    baseline_factors = {factor.code for factor in sensitive.risk.factors}

    marked = run_scan(connector, ScanRequest(config=write_marks(tmp_path, column="email")))
    marked_contact, marked_sensitive = marked.tables[0].columns
    assert marked_contact.dismissal is not None
    assert marked_sensitive.risk is not None
    marked_factors = {factor.code for factor in marked_sensitive.risk.factors}
    assert RiskFactor.IDENTIFIABLE in baseline_factors
    assert marked_factors == baseline_factors - {RiskFactor.IDENTIFIABLE}


def test_scan_json_round_trip_preserves_only_used_recommendations():
    scan = run_scan(risk_connector("diagnostico"), ScanRequest())

    assert Scan.from_json(scan.to_json()) == scan
    used = {item for table in scan.tables for column in table.columns
            for item in column.recommendations}
    assert used
    assert {item.id for item in scan.recommendations} == used


def test_scan_without_personal_or_sensitive_columns_has_empty_risk_summary():
    scan = run_scan(risk_connector("codigo_base_opalino"), ScanRequest())

    assert scan.summary.personal == scan.summary.sensitive == 0
    assert scan.settings.risk_model_version == "1"
    assert scan.summary.risk == RiskSummary()
    assert scan.recommendations == []


def integer_values(value):
    if isinstance(value, dict):
        for item in value.values():
            yield from integer_values(item)
    elif isinstance(value, list):
        for item in value:
            yield from integer_values(item)
    elif type(value) is int:
        yield value


def test_scanner_does_not_hardcode_risk_points_or_cutoffs():
    source = Path(__file__).resolve().parents[2] / "src" / "rastro"
    risk_config = yaml.safe_load((source / "risk" / "risk.yml").read_text(encoding="utf-8"))
    risk_numbers = {value for value in integer_values(risk_config) if value >= 5}
    assert risk_numbers
    scanner = ast.parse((source / "scanner.py").read_text(encoding="utf-8"))
    literals = set()
    for node in ast.walk(scanner):
        if isinstance(node, (ast.Assign, ast.AnnAssign, ast.keyword)):
            values = [node.value]
        elif isinstance(node, ast.Call):
            values = node.args
        else:
            continue
        literals.update(value.value for value in values
                        if isinstance(value, ast.Constant) and type(value.value) is int)
    assert risk_numbers.isdisjoint(literals)
