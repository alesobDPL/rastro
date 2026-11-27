from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from rastro.llm.client import (
    Candidate,
    ColumnVerdict,
    LLMCallError,
    TableRequest,
    TableResult,
    Usage,
)
from rastro.models import Category, LLMReason, SensitiveSubcategory


@dataclass(frozen=True)
class FakeRule:
    contains: str
    category: Category
    subcategory: SensitiveSubcategory | None
    confidence: float
    reason: LLMReason


class FakeClient:
    def __init__(
        self, rules: Sequence[FakeRule] = (), *, fail: Mapping[str, LLMCallError] | None = None,
        extra_columns: Sequence[str] = (), drop_columns: Sequence[str] = (),
    ) -> None:
        self.requests: list[TableRequest] = []
        self._rules = tuple(rules)
        self._fail = dict(fail) if fail is not None else {}
        self._extra_columns = tuple(extra_columns)
        self._drop_columns = frozenset(drop_columns)

    def _classify_candidate(self, candidate: Candidate) -> ColumnVerdict:
        texts = [text.casefold() for text in (candidate.name, *candidate.samples)]
        for rule in self._rules:
            fragment = rule.contains.casefold()
            if any(fragment in text for text in texts):
                return ColumnVerdict(
                    column=candidate.name, is_personal=True, category=rule.category,
                    subcategory=rule.subcategory, confidence=rule.confidence, reason=rule.reason,
                )
        return ColumnVerdict(
            column=candidate.name, is_personal=False, category=None, subcategory=None,
            confidence=0.0, reason=LLMReason.NOT_PERSONAL,
        )

    def classify(self, request: TableRequest) -> TableResult:
        self.requests.append(request)
        if request.table in self._fail:
            raise self._fail[request.table]

        verdicts = [
            self._classify_candidate(candidate) for candidate in request.candidates
            if candidate.name not in self._drop_columns
        ]
        for name in self._extra_columns:
            verdicts.append(ColumnVerdict(
                column=name, is_personal=True, category=Category.IDENTIFIER, subcategory=None,
                confidence=1.0, reason=LLMReason.COLUMN_NAME,
            ))
        usage = Usage(
            input_tokens=math.ceil(len(request.to_payload()) / 3),
            cached_input_tokens=0, output_tokens=50 * len(request.candidates), reasoning_tokens=0,
        )
        return TableResult(verdicts=verdicts, usage=usage)
