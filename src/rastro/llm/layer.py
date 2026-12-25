import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from rastro.detection.name_rules import category_sensitivity
from rastro.detection.thresholds import CONFIDENCE_THRESHOLD
from rastro.llm.budget import Budget, estimate_call, estimate_input_tokens, load_prices
from rastro.llm.candidates import select_candidates
from rastro.llm.client import ColumnVerdict, LLMCallError, LLMClient, TableRequest, Usage
from rastro.llm.payload import build_requests
from rastro.llm.prompt import PROMPT_VERSION
from rastro.models import (
    Category,
    Column,
    Detector,
    Finding,
    LLMOutcome,
    LLMReview,
    LLMSettings,
    LLMSummary,
    Status,
    Table,
)

MAX_CONSECUTIVE_FAILURES = 3


@dataclass(frozen=True)
class LLMOptions:
    model: str = "gpt-6-luna"
    effort: str = "low"
    max_usd: float = 0.15
    max_columns: int = 300
    dry_run: Path | None = None
    max_output_tokens: int = 4000


@dataclass
class _Call:
    request: TableRequest
    columns: dict[str, Column]
    estimate: float


def _mark(columns: Iterable[Column], outcome: LLMOutcome) -> None:
    for column in columns:
        column.llm_review = LLMReview(outcome=outcome, reason=None)


def _merge(column: Column, verdict: ColumnVerdict) -> bool:
    category = verdict.category
    upgraded = (
        verdict.is_personal and category is not None and verdict.confidence >= CONFIDENCE_THRESHOLD
    )
    if upgraded:
        column.findings.append(Finding(
            category=category,
            subcategory=verdict.subcategory if category == Category.SENSITIVE else None,
            sensitivity=category_sensitivity(category), confidence=verdict.confidence,
            detector=Detector.LLM, rule_id="llm", evidence=verdict.reason.value,
        ))
        column.categories = [c for c in Category if c == category or c in column.categories]
        column.status = Status.PERSONAL
        column.sensitive = column.sensitive or category in (Category.SENSITIVE, Category.MINORS)
    column.llm_review = LLMReview(
        outcome=LLMOutcome.UPGRADED if upgraded else LLMOutcome.UNCHANGED, reason=verdict.reason,
    )
    return upgraded


def _apply_verdicts(call: _Call, verdicts: list[ColumnVerdict], summary: LLMSummary) -> None:
    pending = call.columns.copy()
    for verdict in verdicts:
        column = pending.pop(verdict.column, None)
        if column is None:
            summary.invalid_items += 1
        elif _merge(column, verdict):
            summary.upgraded_columns += 1
    _mark(pending.values(), LLMOutcome.ERROR)


def _charge(usage: Usage, budget: Budget, summary: LLMSummary) -> None:
    budget.charge(usage)
    summary.input_tokens += usage.input_tokens
    summary.cached_input_tokens += usage.cached_input_tokens
    summary.output_tokens += usage.output_tokens
    summary.reasoning_tokens += usage.reasoning_tokens
    summary.cost_usd = budget.spent


def _request(call: _Call, client: LLMClient, budget: Budget,
             summary: LLMSummary) -> LLMCallError | None:
    """Pide el veredicto y repite una vez una respuesta inválida, si cabe en el tope."""
    for repeated in (False, True):
        try:
            result = client.classify(call.request)
        except LLMCallError as error:
            if error.usage is not None:
                _charge(error.usage, budget, summary)
            if repeated or error.kind != "invalid_response" or not budget.can_afford(call.estimate):
                return error
        else:
            _charge(result.usage, budget, summary)
            _apply_verdicts(call, result.verdicts, summary)
            return None


def _classify(calls: list[_Call], client: LLMClient, budget: Budget, summary: LLMSummary,
              progress: Callable[[str], None] | None) -> None:
    consecutive_failures = 0
    for index, call in enumerate(calls):
        if not budget.can_afford(call.estimate):
            summary.stopped_by_budget = True
            for remaining in calls[index:]:
                _mark(remaining.columns.values(), LLMOutcome.SKIPPED_BUDGET)
                summary.skipped_budget += len(remaining.columns)
            if progress:
                progress(f"Capa IA: se alcanzó el tope; {summary.skipped_budget} candidatas "
                         "quedaron sin revisar. Baja --llm-max-columns o sube --llm-max-usd.")
            break

        if progress:
            progress(f"Capa IA: llamada {index + 1}/{len(calls)}")
        summary.calls += 1
        summary.sent_columns += len(call.columns)
        error = _request(call, client, budget, summary)
        if error is None:
            consecutive_failures = 0
            continue
        summary.failed_calls += 1
        consecutive_failures += 1
        _mark(call.columns.values(), LLMOutcome.ERROR)
        if error.kind in ("auth", "quota"):
            stopped = f"Capa IA detenida: {error}"
        elif consecutive_failures == MAX_CONSECUTIVE_FAILURES:
            stopped = (f"Capa IA detenida: {MAX_CONSECUTIVE_FAILURES} llamadas seguidas "
                       f"fallaron. {error}")
        else:
            continue
        for remaining in calls[index + 1:]:
            _mark(remaining.columns.values(), LLMOutcome.ERROR)
        if progress:
            progress(stopped)
        break


def run_llm_layer(
    tables: list[Table], samples: Mapping[tuple[str, str], dict[str, list[str | None]]],
    primary_keys: Mapping[tuple[str, str], set[str]], options: LLMOptions, client: LLMClient | None,
    progress: Callable[[str], None] | None,
) -> tuple[list[Table], LLMSettings, LLMSummary]:
    started = time.monotonic()
    prices = load_prices()
    price = prices.for_model(options.model)
    if options.dry_run is None and client is None:
        raise ValueError("La capa IA requiere un cliente.")
    settings = LLMSettings(
        provider="openai", model=options.model, effort=options.effort,
        max_usd=options.max_usd, max_columns=options.max_columns, prompt_version=PROMPT_VERSION,
        prices_verified_at=prices.verified_at, dry_run=options.dry_run is not None,
    )
    summary = LLMSummary(
        candidate_columns=0, sent_columns=0, calls=0, failed_calls=0, invalid_items=0,
        upgraded_columns=0, skipped_budget=0, skipped_limit=0, input_tokens=0,
        cached_input_tokens=0, output_tokens=0, reasoning_tokens=0, cost_usd=0,
        stopped_by_budget=False, duration_s=0,
    )
    calls = []
    reviewed = [table.model_copy(deep=True) for table in tables]
    slots = options.max_columns
    for table in reviewed:
        key = (table.schema_name, table.name)
        candidates = select_candidates(table, primary_keys.get(key, set()))
        selected = candidates[:slots]
        _mark(candidates[slots:], LLMOutcome.SKIPPED_LIMIT)
        summary.candidate_columns += len(candidates)
        summary.skipped_limit += len(candidates) - len(selected)
        slots -= len(selected)
        by_name = {c.name: c for c in selected}
        for request in build_requests(table, samples.get(key, {}), selected):
            calls.append(_Call(
                request, {c.name: by_name[c.name] for c in request.candidates},
                estimate_call(request, price, options.max_output_tokens),
            ))

    # Orden estable: primero las llamadas con alguna candidata ambigua.
    calls.sort(key=lambda call: all(c.status != Status.AMBIGUOUS for c in call.columns.values()))
    total = float(sum(Decimal(str(call.estimate)) for call in calls))
    budget = Budget(options.max_usd, price)
    over_budget = not budget.can_afford(total)
    if progress:
        prefix = "Capa IA (dry-run)" if settings.dry_run else "Capa IA"
        suffix = ""
        if over_budget:
            suffix = (" Supera el tope." if settings.dry_run else
                      " Supera el tope: parte de las candidatas puede quedar sin revisar.")
        tokens = sum(estimate_input_tokens(call.request) for call in calls)
        output_tokens = len(calls) * options.max_output_tokens
        progress(f"{prefix}: {summary.candidate_columns} candidatas, {len(calls)} llamadas, "
                 f"{tokens} tokens de entrada estimados y hasta {output_tokens} "
                 f"de salida, cota USD {total:.4f} (tope USD {options.max_usd:.2f}).{suffix}")
    if options.dry_run is not None:
        with options.dry_run.open("w", encoding="utf-8") as stream:
            for call in calls:
                stream.write(call.request.to_payload() + "\n")
    else:
        _classify(calls, client, budget, summary, progress)
    if progress:
        progress(f"Capa IA: {summary.upgraded_columns} columnas subieron a personal; "
                 f"costo USD {summary.cost_usd:.4f}.")
        errors = sum(
            column.llm_review is not None and column.llm_review.outcome == LLMOutcome.ERROR
            for table in reviewed for column in table.columns
        )
        if summary.failed_calls or errors:
            progress(f"Capa IA: {summary.failed_calls} de {summary.calls} llamadas fallaron; "
                     f"{errors} candidatas quedaron sin revisar por errores.")
    summary.duration_s = time.monotonic() - started
    return reviewed, settings, summary
