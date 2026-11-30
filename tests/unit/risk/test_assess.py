import subprocess
import sys
from datetime import datetime

from rastro.models import Column, Dismissal, Finding, Scan, Table


def column(status="personal", sensitivity=None, dismissal=None):
    findings = []
    if sensitivity:
        findings.append(Finding(
            category="contact", sensitivity=sensitivity, confidence=1,
            detector="name", rule_id="prueba", evidence="prueba",
        ))
    return Column(
        name="buzon_cliente", data_type="text", nullable=True, null_ratio=None,
        status=status, sensitive=False, categories=["contact"], masked_samples=[],
        findings=findings, dismissal=dismissal,
    )


def table(name, *columns):
    return Table(
        schema="pruebas", name=name, estimated_rows=None,
        sampled_rows=0, error=None, columns=list(columns),
    )


def test_assess_and_scan_contract():
    from rastro.risk import Assessment, assess

    reviewed = column("ambiguous")
    low = column(sensitivity="low")
    medium = column(sensitivity="medium")
    high = column(sensitivity="high")
    marked = column(
        sensitivity="high", dismissal=Dismissal(scope="table", reason="Datos sintéticos")
    )
    assess([table("provisional", high)])
    marked.risk = high.risk
    marked.recommendations = ["restrict_access"]
    tables = [
        table("contactos", reviewed, low, medium),
        table("proveedores", high),
        table("archivados", marked),
    ]
    result = assess(tables)
    assert isinstance(result, Assessment)
    assert result.model_version == "1"
    assert [col.risk.score for col in (low, medium, high)] == [20, 40, 70]
    assert reviewed.risk is None
    assert marked.risk is None
    assert marked.recommendations == []
    assert reviewed.recommendations == ["manual_review"]
    assert medium.recommendations == ["restrict_access", "mask_non_prod", "define_retention"]
    assert [item.risk.score if item.risk else None for item in tables] == [40, 70, None]
    assert result.summary.model_dump() == {
        "columns": {"critical": 0, "high": 1, "medium": 1, "low": 1},
        "tables": {"critical": 0, "high": 1, "medium": 1, "low": 0},
    }
    assert [rec.id for rec in result.recommendations] == [
        "restrict_access", "encrypt_at_rest", "mask_non_prod", "define_retention",
        "manual_review",
    ]
    snapshot = [item.model_copy(deep=True) for item in tables]
    assert assess(tables) == result
    assert tables == snapshot
    scan = Scan(
        rastro_version="0.1.0", started_at=datetime(2026, 11, 30),
        finished_at=datetime(2026, 11, 30), tables=tables,
        source=dict(engine="postgresql", host=None, port=None, database="pruebas", user="prueba"),
        settings=dict(sample_size=10, schemas=["pruebas"], excluded_tables=[], layers=["name"],
                      risk_model_version=result.model_version),
        summary=dict(tables=3, columns=5, personal=4, sensitive=0, ambiguous=1, failed_tables=0,
                     dismissed=1, risk=result.summary),
        recommendations=result.recommendations,
    )
    assert Scan.model_validate(scan.model_dump(mode="json", by_alias=True)) == scan


def test_isolated_import():
    subprocess.run(
        [sys.executable, "-c", "import rastro.risk, sys; assert not "
         "{'rastro.scanner','rastro.cli','rastro.report','rastro.config',"
         "'rastro.llm','rastro.connectors'} & set(sys.modules)"],
        check=True,
    )
