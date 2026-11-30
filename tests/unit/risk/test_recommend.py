import re
from importlib.resources import files

import pytest
import yaml

from rastro.models import Column, ColumnRisk, Dismissal, FactorPoints

IDS = [
    "restrict_access", "encrypt_at_rest", "mask_non_prod", "define_retention",
    "minimize", "pseudonymize", "minors_review", "manual_review",
]


def column(level="low", categories=(), *, identifiable=False, status="personal", dismissal=None):
    factors = [FactorPoints(code="identifiable", points=15)] if identifiable else []
    return Column(
        name="referencia_cliente", data_type="text", nullable=False, null_ratio=None,
        status=status, sensitive=False, categories=list(categories), masked_samples=[],
        findings=[], dismissal=dismissal,
        risk=ColumnRisk(score=80, level=level, factors=factors) if level else None,
    )


@pytest.mark.parametrize(
    ("col", "expected"),
    [
        (column(), ["define_retention"]),
        (column("medium", ["identifier"]),
         ["restrict_access", "mask_non_prod", "define_retention"]),
        (column("high"), ["restrict_access", "encrypt_at_rest", "define_retention"]),
        (column(categories=["financial"], identifiable=True),
         ["encrypt_at_rest", "mask_non_prod", "define_retention", "pseudonymize"]),
        (column(categories=["sensitive"]), ["encrypt_at_rest", "define_retention", "minimize"]),
        (column("critical", ["minors"], identifiable=True),
         ["restrict_access", "encrypt_at_rest", "define_retention", "minimize",
          "pseudonymize", "minors_review"]),
        (column(categories=["contact"]), ["mask_non_prod", "define_retention"]),
        (column(None, status="ambiguous"), ["manual_review"]),
        (column(None, status="not_personal"), []),
        (column(None, status="ambiguous", dismissal=Dismissal(scope="column", reason="Prueba")),
         []),
        (column(None, dismissal=Dismissal(scope="column", reason="Prueba")), []),
    ],
)
def test_recommendations(col, expected):
    from rastro.risk import recommend_column

    before = col.model_copy(deep=True)
    assert recommend_column(col) == expected
    assert col == before


def test_personal_requires_risk():
    from rastro.risk import recommend_column

    with pytest.raises(ValueError, match="riesgo"):
        recommend_column(column(None))


def test_catalog():
    import rastro.risk

    catalog = yaml.safe_load(
        files(rastro.risk).joinpath("recommendations.yml").read_text(encoding="utf-8")
    )
    assert [entry["id"] for entry in catalog] == IDS
    for entry in catalog:
        assert set(entry) == {"id", "title", "text"}
        assert entry["title"].strip()
        assert re.fullmatch(r"[^.!?]+[.!?](?: [^.!?]+[.!?])?", entry["text"])
        assert not re.search(
            r"ley|artículo|legal|ilegal|obligatorio|debe",
            entry["title"] + " " + entry["text"], re.IGNORECASE,
        )
