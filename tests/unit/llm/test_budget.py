import json
import math
from dataclasses import FrozenInstanceError

import pytest

from rastro.llm.client import TableRequest, TableResponse, Usage


def test_catalog_from_package(monkeypatch, tmp_path):
    from rastro.llm.budget import load_prices

    monkeypatch.chdir(tmp_path)
    prices = load_prices()
    assert str(prices.verified_at) == "2026-11-27"
    assert prices.source == "https://openai.com/api/pricing/"
    for model, expected in {
        "gpt-6-luna": (0.10, 0.01, 0.50),
        "gpt-5-nano": (0.05, 0.005, 0.40),
        "gpt-4o-mini": (0.15, 0.075, 0.60),
        "gpt-5.4-nano": (0.20, 0.02, 1.25),
        "gpt-6.1-terra": (1.00, 0.05, 5.00),
    }.items():
        price = prices.for_model(model)
        assert (price.input, price.cached_input, price.output) == expected
    with pytest.raises(FrozenInstanceError):
        price.input = 9.0


def test_unknown_model_has_fixed_message():
    from rastro.llm.budget import UnknownModel, load_prices

    prices = load_prices()
    messages = []
    for model in ("modelo-privado", "otro-modelo"):
        with pytest.raises(UnknownModel) as caught:
            prices.for_model(model)
        assert model not in repr(caught.value)
        messages.append(str(caught.value))
    assert messages[0] == messages[1]


def test_estimate_counts_payload_prompt_schema_and_output_limit():
    from rastro.llm.budget import estimate_call, load_prices
    from rastro.llm.openai_client import _strict_schema
    from rastro.llm.prompt import SYSTEM_PROMPT

    request = TableRequest(schema_name="s", table="á", columns=[], candidates=[])
    assert len(request.to_payload()) == 64
    price = load_prices().for_model("gpt-6-luna")
    schema = json.dumps(_strict_schema(TableResponse.model_json_schema()))
    tokens = math.ceil((64 + len(SYSTEM_PROMPT) + len(schema)) / 3)
    assert estimate_call(request, price) == pytest.approx((tokens * 0.1 + 4000 * 0.5) / 1e6)
    assert estimate_call(request, price, 17) == pytest.approx((tokens * 0.1 + 17 * 0.5) / 1e6)


def test_budget_includes_exact_boundary_after_charging():
    from rastro.llm.budget import Budget, load_prices

    budget = Budget(max_usd=0.30, price=load_prices().for_model("gpt-6-luna"))
    assert budget.spent == 0.0
    assert budget.can_afford(0.30)
    assert not budget.can_afford(0.30000001)
    budget.charge(Usage(input_tokens=1_000_000, cached_input_tokens=0,
                        output_tokens=0, reasoning_tokens=0))
    assert budget.spent == 0.10
    assert budget.can_afford(0.20)
    assert not budget.can_afford(0.20000001)


def test_charge_prices_cached_input_and_counts_output_once():
    from rastro.llm.budget import Budget, load_prices

    budget = Budget(max_usd=1.0, price=load_prices().for_model("gpt-6-luna"))
    usage = Usage(input_tokens=110, cached_input_tokens=40, output_tokens=50, reasoning_tokens=20)
    cost = (70 * 0.10 + 40 * 0.01 + 50 * 0.50) / 1e6
    assert budget.charge(usage) == pytest.approx(cost)
    assert budget.charge(usage) == pytest.approx(cost)
    assert budget.spent == pytest.approx(2 * cost)
