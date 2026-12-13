"""Construye un CodeScan a partir de los argumentos extraídos por el runner."""

from collections import Counter, defaultdict
from datetime import datetime
from importlib.resources import files

import yaml

from rastro import __version__
from rastro.code.classify import ArgVerdict, Inventory, classify_arg
from rastro.code.extract import ExtractedArg
from rastro.code.models import (
    SCHEMA_VERSION,
    ByCategory,
    CodeFinding,
    CodeFindingKind,
    CodeScan,
    CodeSettings,
    CodeSource,
    CodeSummary,
    FilesSkipped,
    InventoryRef,
    Language,
    MatchedAs,
)
from rastro.code.runner import RawMatch, SemgrepOutput
from rastro.models import Category, Recommendation

_MATCH_PRIORITY = {MatchedAs.NAME: 2, MatchedAs.INVENTORY: 1, MatchedAs.WHOLE_OBJECT: 0}


def load_recommendations() -> list[Recommendation]:
    catalog = files("rastro.code").joinpath("recommendations.yml").read_text(encoding="utf-8")
    return [Recommendation.model_validate(item) for item in yaml.safe_load(catalog)]


def _build_finding(match: RawMatch, verdicts: list[ArgVerdict]) -> CodeFinding:
    winner = max(
        verdicts, key=lambda verdict: (verdict.confidence, _MATCH_PRIORITY[verdict.matched_as]),
    )
    categories = {category for verdict in verdicts for category in verdict.categories}
    sensitive = any(verdict.sensitive for verdict in verdicts)
    names = list(dict.fromkeys(name for verdict in verdicts for name in verdict.names))

    if match.kind == CodeFindingKind.PII_IN_LOGS:
        recommendations = ["redact_logs", "log_allowlist"]
        if sensitive:
            recommendations.append("sensitive_out_of_logs")
    else:
        recommendations = ["review_third_party"]

    return CodeFinding(
        rule_id=match.rule_id, kind=match.kind, sink=match.sink, path=match.path,
        line_start=match.line_start, line_end=match.line_end, language=match.language,
        data_categories=[category for category in Category if category in categories],
        sensitive=sensitive, confidence=winner.confidence, matched_as=winner.matched_as,
        names=names[:5], recommendations=recommendations,
    )


def build_code_scan(
    *,
    root_name: str,
    output: SemgrepOutput,
    inventory: Inventory | None,
    excluded: list[str],
    semgrep_version: str,
    rules_sha256: str,
    started_at: datetime,
    finished_at: datetime,
) -> CodeScan:
    calls: dict[tuple[str, int, CodeFindingKind], list[tuple[RawMatch, ArgVerdict | None]]]
    calls = defaultdict(list)
    for match in output.matches:
        if isinstance(match.arg, ExtractedArg):
            verdict = classify_arg(match.arg, inventory)
            calls[match.path, match.call_start, match.kind].append((match, verdict))

    findings = []
    ignored = 0
    for call in calls.values():
        verdicts = [verdict for match, verdict in call if not match.ignored and verdict is not None]
        if verdicts:
            first_rule = min(
                (match for match, _ in call if not match.ignored), key=lambda match: match.rule_id,
            )
            findings.append(_build_finding(first_rule, verdicts))
        elif any(match.ignored and verdict is not None for match, verdict in call):
            ignored += 1

    findings.sort(key=lambda finding: (finding.path, finding.line_start, finding.rule_id))
    counts = Counter(finding.kind for finding in findings)
    cited = {identifier for finding in findings for identifier in finding.recommendations}
    return CodeScan(
        kind="code", schema_version=SCHEMA_VERSION, rastro_version=__version__,
        started_at=started_at, finished_at=finished_at, source=CodeSource(root_name=root_name),
        settings=CodeSettings(
            semgrep_version=semgrep_version, rules_sha256=rules_sha256, languages=list(Language),
            excluded=excluded, inventory=(
                InventoryRef(sha256=inventory.sha256, names=len(inventory.names))
                if inventory is not None else None
            ),
        ),
        summary=CodeSummary(
            files_scanned=output.files_scanned, files_with_errors=output.errors,
            files_skipped=FilesSkipped(too_large=output.files_too_large),
            findings=len(findings),
            by_category=ByCategory(
                pii_in_logs=counts[CodeFindingKind.PII_IN_LOGS],
                pii_to_third_party=counts[CodeFindingKind.PII_TO_THIRD_PARTY],
            ),
            sensitive_findings=sum(finding.sensitive for finding in findings),
            nosemgrep_ignored=ignored,
        ),
        findings=findings,
        recommendations=[item for item in load_recommendations() if item.id in cited],
    )
