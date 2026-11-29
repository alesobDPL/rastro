from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from importlib.resources import files

import yaml

from rastro.llm.client import TableRequest, Usage


class UnknownModel(Exception):
    def __init__(self) -> None:
        super().__init__("El modelo no tiene un precio registrado.")


@dataclass(frozen=True)
class ModelPrice:
    input: float
    cached_input: float
    output: float

    def _cost(self, uncached: int, cached: int, output: int) -> Decimal:
        return (
            uncached * Decimal(str(self.input))
            + cached * Decimal(str(self.cached_input))
            + output * Decimal(str(self.output))
        ) / 1_000_000


@dataclass(frozen=True)
class Prices:
    verified_at: date
    source: str
    models: dict[str, ModelPrice]

    def for_model(self, model: str) -> ModelPrice:
        if model not in self.models:
            raise UnknownModel()
        return self.models[model]


def load_prices() -> Prices:
    catalog = yaml.safe_load(files("rastro.llm").joinpath("prices.yml").read_text(encoding="utf-8"))
    return Prices(
        verified_at=catalog["verified_at"],
        source=catalog["source"],
        models={model: ModelPrice(**rates) for model, rates in catalog["models"].items()},
    )


def estimate_call(request: TableRequest, price: ModelPrice, max_output_tokens: int = 4000) -> float:
    input_tokens = math.ceil(len(request.to_payload()) / 3)
    return float(price._cost(input_tokens, 0, max_output_tokens))


class Budget:
    def __init__(self, max_usd: float, price: ModelPrice) -> None:
        self._limit = Decimal(str(max_usd))
        self._price = price
        self._spent = Decimal(0)

    @property
    def spent(self) -> float:
        return float(self._spent)

    def can_afford(self, estimate: float) -> bool:
        return self._spent + Decimal(str(estimate)) <= self._limit

    def charge(self, usage: Usage) -> float:
        cost = self._price._cost(
            usage.input_tokens - usage.cached_input_tokens,
            usage.cached_input_tokens,
            usage.output_tokens,
        )
        self._spent += cost
        return float(cost)
