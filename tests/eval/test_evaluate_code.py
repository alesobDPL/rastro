import json

import pytest

from eval.evaluate_code import Label, evaluate, main, read_labels
from rastro.code.models import CodeScan

LOG = "pii_in_logs"
THIRD = "pii_to_third_party"
CANARY = "CANARIO_PRIVADO"


def make_scan(*locations):
    findings = [
        dict(
            path=path, line_start=line, line_end=line, kind=kind, sensitive=sensitive,
            rule_id="rastro.python.test", sink="print", language="python",
            data_categories=["sensitive" if sensitive else "contact"],
            confidence=1, matched_as="name", names=[],
            recommendations=[],
        )
        for path, line, kind, sensitive in sorted(locations)
    ]
    return CodeScan.model_validate(dict(
        kind="code", schema_version="1", rastro_version="0.1.0",
        started_at="2026-12-07T00:00:00Z", finished_at="2026-12-07T00:00:01Z",
        source=dict(root_name="sample"),
        settings=dict(
            semgrep_version="1.188.0", rules_sha256="0" * 64,
            languages=["python"], excluded=[], inventory=None,
        ),
        summary=dict(
            files_scanned=2, files_with_errors=dict(parse=0, timeout=0, other=0),
            files_skipped=dict(too_large=0),
            findings=len(findings), nosemgrep_ignored=0,
            by_category={kind: sum(item["kind"] == kind for item in findings)
                         for kind in (LOG, THIRD)},
            sensitive_findings=sum(item["sensitive"] for item in findings),
        ),
        findings=findings, recommendations=[],
    ))


@pytest.fixture
def sample(tmp_path):
    (tmp_path / "holdout").mkdir()
    (tmp_path / "holdout" / "reserved.ts").write_text(
        f'console.log("{CANARY}") // expect: {LOG} sensitive\n', encoding="utf-8",
    )
    (tmp_path / "example.py").write_text(
        f'print("{CANARY}") # expect: {LOG} sensitive\n'
        f'print("b") # expect: {LOG} sensitive\n'
        f'print("c") # expect: {LOG}\n'
        'print("d") # expect: none\n'
        'print("e") # expect: out_of_scope\n'
        f'print("f") # expect: {LOG} invalid\n',
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text(f"# expect: {LOG}\n", encoding="utf-8")
    return tmp_path


@pytest.fixture
def scan():
    return make_scan(*[("example.py", line, LOG, line == 1) for line in (1, 2, 4, 5)])


def test_metrics(sample, scan):
    labels = read_labels(sample)
    assert len(labels) == 6
    assert Label("holdout/reserved.ts", 1, LOG, True, "holdout") in labels
    metrics = evaluate(scan, labels)
    dev = metrics["dev"][LOG]
    assert dev["precision"] == dev["recall"] == dev["f1"] == 2 / 3
    assert metrics["dev"]["total"] == dev
    assert dev["sensitive_recall"] == 0.5
    assert metrics["dev"]["fp"] == [f"example.py:4:{LOG}"]
    assert metrics["dev"]["fn"] == [f"example.py:3:{LOG}"]
    assert metrics["holdout"][LOG]["recall"] == 0
    assert metrics["holdout"][LOG]["fn"] == 1


def test_wrong_kind_and_unlabeled_findings(sample):
    scan = make_scan(("example.py", 1, THIRD, True), ("example.py", 6, THIRD, False))
    metrics = evaluate(scan, read_labels(sample))["dev"]
    assert metrics["fp"] == [f"example.py:1:{THIRD}", f"example.py:6:{THIRD}"]
    assert f"example.py:1:{LOG}" in metrics["fn"]
    assert metrics[LOG]["sensitive_recall"] == 0


def test_main_writes_private_metrics(sample, scan, capsys):
    scan_path = sample / "scan.json"
    scan_path.write_text(scan.to_json(), encoding="utf-8")
    results = sample / "results"
    assert main([str(scan_path), str(sample), "--results-dir", str(results)]) == 0
    (report,) = results.glob("code-metrics-*.json")
    payload = report.read_text(encoding="utf-8")
    assert json.loads(payload) == evaluate(scan, read_labels(sample))
    captured = capsys.readouterr()
    assert f"example.py:4:{LOG}" in captured.out
    assert f"example.py:3:{LOG}" in captured.out
    for private in (CANARY, "reserved.ts"):
        assert private not in captured.out + captured.err + payload


@pytest.mark.parametrize("invalid_json", [True, False])
def test_main_reports_invalid_inputs(sample, scan, capsys, invalid_json):
    scan_path = sample / "scan.json"
    scan_path.write_text(CANARY if invalid_json else scan.to_json(), encoding="utf-8")
    root = sample if invalid_json else sample / CANARY
    assert main([str(scan_path), str(root)]) == 2
    captured = capsys.readouterr()
    assert captured.err
    assert CANARY not in captured.err
    assert "Traceback" not in captured.err
