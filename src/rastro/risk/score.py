from collections.abc import Iterable
from importlib.resources import files

import yaml
from pydantic import BaseModel, ConfigDict, NonNegativeInt

from rastro.detection.thresholds import CONFIDENCE_THRESHOLD
from rastro.models import (
    Category,
    Column,
    ColumnRisk,
    FactorPoints,
    RiskFactor,
    RiskLevel,
    Sensitivity,
    Status,
    Table,
    TableRisk,
)


class _RiskSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class _SensitivityPoints(_RiskSettings):
    low: NonNegativeInt
    medium: NonNegativeInt
    high: NonNegativeInt


class _VolumePoints(_RiskSettings):
    min_rows: NonNegativeInt
    points: NonNegativeInt


class _LevelCuts(_RiskSettings):
    medium: NonNegativeInt
    high: NonNegativeInt
    critical: NonNegativeInt


class RiskConfig(_RiskSettings):
    model_version: str
    sensitivity: _SensitivityPoints
    minors: NonNegativeInt
    identifiable: NonNegativeInt
    volume_1k: _VolumePoints
    volume_100k: _VolumePoints
    cap: NonNegativeInt
    levels: _LevelCuts


_CONFIG = RiskConfig.model_validate(
    yaml.safe_load(files("rastro.risk").joinpath("risk.yml").read_text(encoding="utf-8"))
)
MODEL_VERSION = _CONFIG.model_version

_SENSITIVITY_FACTORS = {
    Sensitivity.LOW: RiskFactor.SENSITIVITY_LOW,
    Sensitivity.MEDIUM: RiskFactor.SENSITIVITY_MEDIUM,
    Sensitivity.HIGH: RiskFactor.SENSITIVITY_HIGH,
}
_LINKABLE_CATEGORIES = {Category.SENSITIVE, Category.MINORS, Category.FINANCIAL}
_IDENTIFYING_CATEGORIES = {Category.IDENTIFIER, Category.CONTACT}


def level_for(score: int) -> RiskLevel:
    for level in (RiskLevel.CRITICAL, RiskLevel.HIGH, RiskLevel.MEDIUM):
        if score >= getattr(_CONFIG.levels, level.value):
            return level
    return RiskLevel.LOW


def score_column(column: Column, table: Table) -> ColumnRisk | None:
    if column.status != Status.PERSONAL or column.dismissal is not None:
        return None

    findings = [
        finding for finding in column.findings if finding.confidence >= CONFIDENCE_THRESHOLD
    ]
    sensitivities = {finding.sensitivity for finding in findings}
    points: dict[RiskFactor, int] = {}
    for sensitivity in reversed(_SENSITIVITY_FACTORS):
        if sensitivity in sensitivities:
            points[_SENSITIVITY_FACTORS[sensitivity]] = getattr(
                _CONFIG.sensitivity, sensitivity.value
            )
            break
    if any(finding.category == Category.MINORS for finding in findings):
        points[RiskFactor.MINORS] = _CONFIG.minors
    if _LINKABLE_CATEGORIES.intersection(column.categories) and any(
        other is not column
        and other.status == Status.PERSONAL
        and other.dismissal is None
        and _IDENTIFYING_CATEGORIES.intersection(other.categories)
        for other in table.columns
    ):
        points[RiskFactor.IDENTIFIABLE] = _CONFIG.identifiable

    rows = table.estimated_rows
    if rows is not None:
        for code in (RiskFactor.VOLUME_100K, RiskFactor.VOLUME_1K):
            volume = getattr(_CONFIG, code.value)
            if rows >= volume.min_rows:
                points[code] = volume.points
                break

    score = min(_CONFIG.cap, sum(points.values()))
    return ColumnRisk(
        score=score,
        level=level_for(score),
        factors=[
            FactorPoints(code=code, points=points[code]) for code in RiskFactor if code in points
        ],
    )


def _max_table_risk(risks: Iterable[ColumnRisk | None]) -> TableRisk | None:
    score = max((risk.score for risk in risks if risk is not None), default=None)
    if score is None:
        return None
    return TableRisk(score=score, level=level_for(score))


def score_table(table: Table) -> TableRisk | None:
    return _max_table_risk(score_column(column, table) for column in table.columns)
