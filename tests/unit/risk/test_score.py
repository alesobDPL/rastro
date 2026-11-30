from importlib.resources import files

import pytest
import yaml
from pydantic import ValidationError

from rastro.detection.thresholds import CONFIDENCE_THRESHOLD
from rastro.models import Category, Column, Dismissal, Finding, Status, Table


@pytest.fixture
def risk():
    import rastro.risk

    return rastro.risk


def column(sensitivity=None, category="location", confidence=CONFIDENCE_THRESHOLD, **changes):
    fields = dict(
        name="atributo_cliente", data_type="text", nullable=True, null_ratio=None,
        status=Status.PERSONAL, sensitive=False, categories=[category], masked_samples=[],
        findings=[],
    )
    if sensitivity:
        fields["findings"] = [
            Finding(category=category, sensitivity=sensitivity, confidence=confidence,
                    detector="name", rule_id="prueba", evidence="prueba")
        ]
    return Column.model_validate(fields | changes)


def table(*columns, rows=None):
    return Table(
        schema="pruebas", name="clientes", estimated_rows=rows, sampled_rows=0,
        error=None, columns=list(columns),
    )


def test_config(risk):
    from rastro.risk.score import RiskConfig

    data = yaml.safe_load(files(risk).joinpath("risk.yml").read_text(encoding="utf-8"))
    expected = {
        "model_version": "1", "sensitivity": {"low": 20, "medium": 40, "high": 70},
        "minors": 10, "identifiable": 15,
        "volume_1k": {"min_rows": 1_000, "points": 5},
        "volume_100k": {"min_rows": 100_000, "points": 10},
        "cap": 100, "levels": {"medium": 35, "high": 60, "critical": 80},
    }
    assert RiskConfig.model_validate(data).model_dump() == expected
    with pytest.raises(ValidationError, match="extra_forbidden"):
        RiskConfig.model_validate(data | {"unknown": 0})
    with pytest.raises(ValidationError, match="missing"):
        RiskConfig.model_validate(data | {"sensitivity": {"low": 20, "medium": 40}})


@pytest.mark.parametrize(
    ("sensitivity", "points"), [("low", 20), ("medium", 40), ("high", 70)]
)
def test_sensitivity(risk, sensitivity, points):
    col = column(sensitivity)
    result = risk.score_column(col, table(col))
    assert result.score == points
    assert [(f.code, f.points) for f in result.factors] == [(f"sensitivity_{sensitivity}", points)]


@pytest.mark.parametrize(
    ("rows", "expected"),
    [(None, []), (999, []), (1000, [("volume_1k", 5)]),
     (99999, [("volume_1k", 5)]), (100000, [("volume_100k", 10)])],
)
def test_volume(risk, rows, expected):
    col = column()
    result = risk.score_column(col, table(col, rows=rows))
    assert [(f.code, f.points) for f in result.factors] == expected
    assert result.score == sum(points for _, points in expected)


@pytest.mark.parametrize(
    ("sensitivity", "category", "rows", "linked", "score", "level"),
    [
        ("low", "contact", 10, False, 20, "low"),
        ("medium", "identifier", 50000, False, 45, "medium"),
        ("high", "sensitive", None, True, 85, "critical"),
        ("high", "minors", None, False, 80, "critical"),
    ],
)
def test_examples(risk, sensitivity, category, rows, linked, score, level):
    col = column(sensitivity, category)
    other = [column("medium", "identifier")] if linked else []
    result = risk.score_column(col, table(col, *other, rows=rows))
    assert (result.score, result.level) == (score, level)


@pytest.mark.parametrize(
    ("points", "level"), [(34, "low"), (35, "medium"), (59, "medium"),
                          (60, "high"), (79, "high"), (80, "critical")]
)
def test_levels(risk, points, level):
    assert risk.level_for(points) == level


def test_cap_and_order(risk):
    col = column("high", "minors")
    col.findings.insert(0, column("low").findings[0])
    result = risk.score_column(col, table(col, column(category="contact"), rows=100000))
    assert result.score == 100
    assert [(f.code, f.points) for f in result.factors] == [
        ("sensitivity_high", 70), ("minors", 10), ("identifiable", 15), ("volume_100k", 10)
    ]


def test_confidence_and_minors(risk):
    col = column("high", "minors", CONFIDENCE_THRESHOLD - 0.01)
    assert risk.score_column(col, table(col)).score == 0
    col.findings.append(column("low", "minors").findings[0])
    result = risk.score_column(col, table(col))
    assert [(f.code, f.points) for f in result.factors] == [
        ("sensitivity_low", 20), ("minors", 10)
    ]


@pytest.mark.parametrize("category", ["identifier", "contact"])
def test_identifiable(risk, category):
    col = column(categories=[Category.FINANCIAL, category])
    other = column(category=category)
    assert risk.score_column(col, table(col)).factors == []
    result = risk.score_column(col, table(col, other))
    assert [(f.code, f.points) for f in result.factors] == [("identifiable", 15)]
    other.dismissal = Dismissal(scope="column", reason="Dato sintético")
    assert risk.score_column(col, table(col, other)).factors == []
    other.dismissal = None
    other.status = Status.AMBIGUOUS
    assert risk.score_column(col, table(col, other)).factors == []


def test_excluded_columns_and_tables(risk):
    columns = [
        column("high", status=Status.AMBIGUOUS),
        column("high", status=Status.NOT_PERSONAL),
        column("high", dismissal=Dismissal(scope="table", reason="Datos sintéticos")),
    ]
    excluded = table(*columns)
    for col in columns:
        assert risk.score_column(col, excluded) is None
    assert risk.score_table(excluded) is None
    failed = table()
    failed.error = "No disponible"
    assert risk.score_table(failed) is None
    result = risk.score_table(table(*columns, column("low"), column("medium")))
    assert (result.score, result.level) == (40, "medium")
