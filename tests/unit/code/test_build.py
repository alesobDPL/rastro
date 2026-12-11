import json
from dataclasses import replace
from datetime import UTC, datetime

import pytest

from rastro.code.build import build_code_scan, load_recommendations
from rastro.code.extract import ExtractedArg, ExtractedName, extract_message
from rastro.code.models import CodeFindingKind, CodeScan, FilesWithErrors, Language, Sink
from rastro.code.runner import RawMatch, SemgrepOutput, parse_output


def match(*names, **changes):
    return replace(
        RawMatch(
            "rastro.python.logging", CodeFindingKind.PII_IN_LOGS, Sink.LOGGING,
            Language.PYTHON, "app/clientes.py", 10, 10, 100, 130,
            ExtractedArg(tuple(ExtractedName(name, "cliente") for name in names), None),
            False,
        ),
        **changes,
    )


def build(*matches, output=None):
    now = datetime.now(UTC)
    return build_code_scan(
        root_name="app", inventory=None, excluded=[], semgrep_version="1.188.0",
        rules_sha256="a" * 64, started_at=now, finished_at=now,
        output=output or SemgrepOutput(
            2, FilesWithErrors(parse=1, timeout=0, other=0), list(matches), files_too_large=0,
        ),
    )


def test_build_includes_files_skipped_by_size():
    output = SemgrepOutput(2, FilesWithErrors(parse=0, timeout=0, other=0), [], files_too_large=3)

    assert build(output=output).summary.files_skipped.too_large == 3


def test_log_finding():
    scan = build(match("email"))
    finding, = scan.findings
    assert (finding.path, finding.line_start, finding.rule_id) == (
        "app/clientes.py", 10, "rastro.python.logging",
    )
    assert (finding.kind, finding.sink) == ("pii_in_logs", "logging")
    assert (finding.data_categories, finding.matched_as, finding.names) == (
        ["contact"], "name", ["email"],
    )
    assert finding.recommendations == ["redact_logs", "log_allowlist"]


def test_grouping_and_catalog_order():
    third_party = match(
        path="web/checkout.ts", rule_id="rastro.js.segment", sink=Sink.SEGMENT,
        kind=CodeFindingKind.PII_TO_THIRD_PARTY, language=Language.TYPESCRIPT,
        arg=extract_message("{ email: u.email }", "arg", Language.TYPESCRIPT),
    )
    scan = build(
        third_party, match("rut", rule_id="rastro.python.print"), match("email"),
        match("email"),
        match(call_start=200, line_start=20, line_end=20,
              arg=ExtractedArg((ExtractedName("diagnostico", "paciente"),), None)),
    )
    combined, sensitive, provider = scan.findings
    assert combined.rule_id == "rastro.python.logging"
    assert combined.data_categories == ["identifier", "contact"]
    assert combined.names == ["rut", "email"]
    assert sensitive.recommendations == ["redact_logs", "log_allowlist", "sensitive_out_of_logs"]
    assert provider.recommendations == ["review_third_party"]
    assert scan.summary.sensitive_findings == 1
    assert scan.summary.by_category.model_dump() == {"pii_in_logs": 2, "pii_to_third_party": 1}
    assert scan.settings.languages == ["python", "javascript", "typescript"]
    assert [item.id for item in scan.recommendations] == [
        "redact_logs", "log_allowlist", "review_third_party", "sensitive_out_of_logs",
    ]
    assert scan.recommendations == load_recommendations()


@pytest.mark.parametrize("hit, ignored", [
    (match("rut", ignored=True), 1),
    (match("cliente_id"), 0),
    (match(arg=extract_message('"literal"', "arg", Language.PYTHON)), 0),
    (match(arg=object()), 0),
])
def test_skipped_matches(hit, ignored):
    scan = build(hit)
    assert scan.findings == scan.recommendations == []
    assert scan.summary.nosemgrep_ignored == ignored


def test_ignored_arguments_in_visible_call_count_once():
    scan = build(match("rut", ignored=True), match("rut", ignored=True), match("email"))
    finding, = scan.findings
    assert finding.names == ["email"]
    assert scan.summary.nosemgrep_ignored == 0


def test_first_rule_is_selected_for_the_call():
    scan = build(match("email"), match("cliente_id", rule_id="rastro.python.audit"))
    finding, = scan.findings
    assert finding.rule_id == "rastro.python.audit"
    assert finding.names == ["email"]


def test_parse_extract_build_chain(tmp_path):
    messages = [
        (10, '$K|"CANARIO-7f3a " + cliente.email'),
        (20, '$K|"%s %s"'), (20, "$K|rut"), (20, "$K|email"),
        (30, 'rut|"12.345.678-5"'),
    ]
    results = [
        {
            "check_id": "rastro.python.logging", "path": "app/clientes.py",
            "start": {"offset": offset, "line": offset},
            "end": {"offset": offset + 8, "line": offset},
            "extra": {"message": message, "metadata": {
                "rastro_category": "pii_in_logs", "sink": "logging",
                "rastro_message": "key_arg",
            }},
        }
        for offset, message in messages
    ]
    raw = json.dumps({"results": results}).encode()
    scan = build(output=parse_output(raw, tmp_path, extract=extract_message))
    assert [item.names for item in scan.findings] == [["email"], ["rut", "email"], ["rut"]]
    payload = scan.to_json()
    assert CodeScan.from_json(payload) == scan
    assert all(value not in payload for value in ("CANARIO-7f3a", "12.345.678-5", "123456785"))
