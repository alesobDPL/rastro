from rastro.code.models import CodeFinding, CodeScan


def make_code_finding(path, *, sensitive=False):
    return CodeFinding(
        rule_id="rastro.python.logging", kind="pii_in_logs", sink="logging",
        path=path, line_start=2, line_end=3, language="python",
        data_categories=["sensitive", "contact"] if sensitive else ["contact"],
        sensitive=sensitive, confidence=0.8, matched_as="name",
        names=["email", "phone"], recommendations=["redact"],
    )


def make_code_scan(*findings, too_large=0):
    return CodeScan(
        kind="code", schema_version="1", rastro_version="0.1.0",
        started_at="2026-12-06T12:00:00Z", finished_at="2026-12-06T12:00:01Z",
        source={"root_name": "proyecto"},
        settings={
            "semgrep_version": "1.188.0", "rules_sha256": "0" * 64,
            "languages": ["python"], "excluded": [], "inventory": None,
        },
        summary={
            "files_scanned": 5, "files_with_errors": {"parse": 1, "timeout": 0, "other": 0},
            "files_skipped": {"too_large": too_large},
            "findings": len(findings),
            "by_category": {"pii_in_logs": len(findings), "pii_to_third_party": 0},
            "sensitive_findings": sum(item.sensitive for item in findings),
            "nosemgrep_ignored": 2,
        },
        findings=sorted(findings, key=lambda item: (item.path, item.line_start, item.rule_id)),
        recommendations=[
            {"id": "redact", "title": "Ocultar datos", "text": "Retirar datos del registro."},
        ] if findings else [],
    )
