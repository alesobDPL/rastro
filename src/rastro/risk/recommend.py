from importlib.resources import files

import yaml
from pydantic import TypeAdapter

from rastro.models import Category, Column, Recommendation, RiskFactor, RiskLevel, Status

CATALOG = TypeAdapter(list[Recommendation]).validate_python(
    yaml.safe_load(
        files("rastro.risk").joinpath("recommendations.yml").read_text(encoding="utf-8")
    )
)


def recommend_column(column: Column) -> list[str]:
    if column.dismissal is not None or column.status == Status.NOT_PERSONAL:
        return []
    if column.status == Status.AMBIGUOUS:
        return ["manual_review"]
    if column.risk is None:
        raise ValueError("Calcula el riesgo de la columna personal antes de recomendar.")

    level = column.risk.level
    categories = set(column.categories)
    conditions = {
        "restrict_access": level != RiskLevel.LOW,
        "encrypt_at_rest": (
            bool(categories & {Category.SENSITIVE, Category.MINORS, Category.FINANCIAL})
            or level in {RiskLevel.HIGH, RiskLevel.CRITICAL}
        ),
        "mask_non_prod": bool(
            categories & {Category.IDENTIFIER, Category.CONTACT, Category.FINANCIAL}
        ),
        "define_retention": True,
        "minimize": bool(categories & {Category.SENSITIVE, Category.MINORS}),
        "pseudonymize": any(f.code == RiskFactor.IDENTIFIABLE for f in column.risk.factors),
        "minors_review": Category.MINORS in categories,
    }
    return [entry.id for entry in CATALOG if conditions.get(entry.id, False)]
