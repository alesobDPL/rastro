from collections import Counter
from dataclasses import dataclass

from rastro.models import Recommendation, RiskCounts, RiskLevel, RiskSummary, Table

from .recommend import CATALOG, recommend_column
from .score import MODEL_VERSION, _max_table_risk, level_for, score_column, score_table

__all__ = [
    "Assessment",
    "assess",
    "level_for",
    "recommend_column",
    "score_column",
    "score_table",
]


@dataclass
class Assessment:
    summary: RiskSummary
    recommendations: list[Recommendation]
    model_version: str


def assess(tables: list[Table]) -> Assessment:
    column_counts: Counter[RiskLevel] = Counter()
    table_counts: Counter[RiskLevel] = Counter()
    used: set[str] = set()
    for table in tables:
        for column in table.columns:
            column.risk = score_column(column, table)
            if column.risk is not None:
                column_counts[column.risk.level] += 1
        table.risk = _max_table_risk(column.risk for column in table.columns)
        if table.risk is not None:
            table_counts[table.risk.level] += 1
        for column in table.columns:
            column.recommendations = recommend_column(column)
            used.update(column.recommendations)
    return Assessment(
        summary=RiskSummary(columns=RiskCounts(**column_counts), tables=RiskCounts(**table_counts)),
        recommendations=[entry.model_copy() for entry in CATALOG if entry.id in used],
        model_version=MODEL_VERSION,
    )
