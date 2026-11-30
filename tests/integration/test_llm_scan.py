import pytest
from typer.testing import CliRunner

from eval.dataset.build import DEFAULT_SEED, build_dataset
from eval.dataset.load import load_dataset
from rastro import cli
from rastro.llm.fake_client import FakeClient, FakeRule
from rastro.models import Category, LLMReason, Scan

pytestmark = pytest.mark.integration


def test_full_scan_with_fake_client(pg_url, monkeypatch):
    load_dataset(pg_url, DEFAULT_SEED)
    args = ["scan", pg_url]
    for schema in build_dataset(DEFAULT_SEED).schemas:
        args.extend(["--schema", schema.name])
    client = FakeClient([FakeRule("", Category.CONTACT, None, 0.8, LLMReason.TABLE_CONTEXT)])
    monkeypatch.setattr(cli, "_make_llm_client", lambda *args, **kwargs: client, raising=False)
    runner = CliRunner()
    plain = runner.invoke(cli.app, args)
    result = runner.invoke(cli.app, [*args, "--llm"])
    assert plain.exit_code == result.exit_code == 0
    baseline = Scan.from_json(plain.stdout)
    scan = Scan.from_json(result.stdout)
    assert scan.schema_version == "3" and scan.summary.failed_tables == 0
    findings = [f for t in scan.tables for c in t.columns for f in c.findings
                if f.detector == "llm"]
    assert findings and all(f.evidence in {r.value for r in LLMReason} for f in findings)

    def masked(report):
        return {(t.schema_name, t.name, c.name): c.masked_samples for t in report.tables
                for c in t.columns}

    assert masked(scan) == masked(baseline)
