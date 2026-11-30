from dataclasses import FrozenInstanceError, fields
from datetime import date

import pytest
import yaml

from tests.unit.report.scans import ODD_NAME, SENTINELS, make_column, make_scan, make_table


def test_order_and_catalog():
    from rastro.report.view import build_view

    column = make_column(recommendations=["b", "a", "b"])
    scan = make_scan(
        make_table("z", columns=[column], risk=dict(score=70, level="high")),
        make_table("a", columns=[column], risk=dict(score=70, level="high")),
        make_table("primera", columns=[column], risk=dict(score=90, level="critical")),
        make_table("final"),
        recommendations=[dict(id=key, title=key, text=key) for key in ("a", "b")],
    )
    view = build_view(scan)
    assert [field.name for field in fields(view)][:10] == [
        "header", "summary", "risk_tables", "inventory", "review", "dismissed", "config",
        "calculation", "limits", "yaml_fragments",
    ]
    assert [row.name for row in view.risk_tables] == ["primera", "a", "z"]
    assert [row.name for row in view.inventory.tables] == ["primera", "a", "z", "final"]
    assert view.inventory.tables[0].open
    assert [item.id for item in view.risk_tables[0].recommendations] == ["a", "b"]
    assert view.summary.personal == 97
    with pytest.raises(FrozenInstanceError):
        view.summary.personal = 2


def test_dismissals_and_stale_marks():
    from rastro.models import ConfigSettings
    from rastro.report.view import build_view

    whole = make_column("entera_1", sensitive=True, dismissal=dict(scope="table", reason="demo"))
    individual = make_column(
        "marcada", status="ambiguous", dismissal=dict(scope="column", reason="otro"),
    )
    scan = make_scan(
        make_table("entera", columns=[whole, whole.model_copy(update={"name": "entera_2"})]),
        make_table(columns=[individual, make_column("activa", status="ambiguous")],
                   risk=dict(score=60, level="high")),
    )
    scan.settings.config = ConfigSettings(
        file_name="rastro.yml", sha256="0" * 64, marks=3, applied=2,
        stale=[dict(schema="public", table="obsoleta")],
    )
    view = build_view(scan)
    assert sorted(row.column for row in view.dismissed) == ["marcada", "todas (2)"]
    whole_row = next(row for row in view.dismissed if row.table == "entera")
    assert whole_row.warning == "las reglas la consideraban sensible"
    assert whole_row.column_count == 2
    assert "entera_1" not in repr(view)
    assert "marcada" not in repr((view.inventory, view.review, view.risk_tables, view.summary))
    assert view.review[0].column == "activa"
    assert view.config.stale[0].table == "obsoleta"


def test_failed_tables_and_empty_state():
    from rastro.report.view import build_view

    view = build_view(make_scan(make_table(columns=[], error="ERROR_PRIVADO")))
    assert view.no_personal_columns and view.all_tables_failed
    assert view.summary.failed_tables == (("public", "clientes"),)
    assert "ERROR_PRIVADO" not in repr(view)
    assert not build_view(make_scan()).all_tables_failed


def test_safe_yaml_and_minimization():
    from rastro.report.view import build_view

    view = build_view(make_scan(make_table(ODD_NAME, ODD_NAME, [make_column(ODD_NAME)])))
    assert yaml.safe_load(view.yaml_fragments[0]) == {
        "not_personal": [{"schema": ODD_NAME, "table": ODD_NAME, "column": ODD_NAME, "reason": ""}]
    }
    assert all(item not in repr(view) for item in SENTINELS)



def test_html_projection():
    from datetime import datetime, timedelta, timezone

    from rastro.report.view import build_view

    risk = dict(score=82, level="critical")
    column = make_column(
        risk=risk | {"factors": []}, recommendations=["frecuente", "frecuente", "segunda"],
    )
    tables = [
        make_table(f"tabla_{i}", columns=[column, make_column(status="not_personal")], risk=risk)
        for i in range(7)
    ]
    tables.append(make_table("otra", schema="archivo", columns=[
        make_column(status="ambiguous"),
        make_column(recommendations=["frecuente"]),
    ]))
    scan = make_scan(*tables, recommendations=[
        dict(id=key, title=key, text=key) for key in ("segunda", "frecuente")
    ])
    scan.started_at = datetime(2026, 11, 30, 21, 15, tzinfo=timezone(timedelta(hours=-3)))
    view = build_view(scan)
    assert view.header.started_at_text == "2026-12-01 00:15 UTC"
    assert view.calculation.thresholds_text == "bajo < 35 · medio 35–59 · alto 60–79 · crítico ≥ 80"
    assert not hasattr(view.calculation, "thresholds")
    assert view.verdict.level == "critical"
    assert (view.verdict.table_count, view.verdict.column_count) == (7, 7)
    assert (view.verdict.personal_table_count, view.verdict.schema_count) == (8, 2)
    assert view.verdict.text == "7 tablas y 7 columnas en nivel crítico"
    assert [item.id for item in view.recommendations] == ["frecuente", "segunda"]
    counts = [(item.table_count, item.column_count) for item in view.recommendations]
    assert counts == [(8, 8), (7, 7)]
    assert len(view.priorities.tables) == 6
    assert view.priorities.remaining_count == 1
    assert view.priorities.more_text == "y 1 más"
    assert [group.level for group in view.risk_groups] == ["critical"]
    assert [schema.name for schema in view.schemas] == ["archivo", "public"]
    assert view.schemas[1].cards[0].yaml_fragments == view.yaml_fragments[:1]
    assert view.review_count == 1 and view.marked_count == 0 and view.not_personal_total == 7


def test_html_verdict_without_personal_columns():
    from rastro.report.view import build_view

    assert build_view(make_scan(make_table(columns=[
        make_column(status="ambiguous"),
    ]))).verdict is None


@pytest.fixture
def mixed_scan():
    return make_scan(make_table("t", schema="s", columns=[
        make_column("rut_x", dismissal=dict(scope="column", reason="columna")),
        make_column("diag_x", sensitive=True, dismissal=dict(
            scope="table", reason="diagnóstico", marked_by="Ada", marked_at="2026-11-30",
        )),
        make_column("otra_x", dismissal=dict(scope="table", reason="otra")),
    ]))


def test_mixed_dismissals(mixed_scan):
    from rastro.report.view import build_view

    view = build_view(mixed_scan)
    assert view.marked_count == 3
    assert {row.column: row.warning for row in view.dismissed} == {
        "rut_x": None, "diag_x": "las reglas la consideraban sensible", "otra_x": None,
    }
    diag = next(row for row in view.dismissed if row.column == "diag_x")
    assert (diag.reason, diag.marked_by, diag.marked_at) == (
        "diagnóstico", "Ada", date(2026, 11, 30),
    )
    for name in ("rut_x", "diag_x", "otra_x"):
        assert name not in repr((view.inventory, view.review, view.risk_tables))


@pytest.mark.parametrize("scopes", [
    ("column", "column"), ("table", "table"), ("column", "table"), ("table", None),
])
def test_dismissed_counts_cover_scan(scopes):
    from rastro.report.view import build_view

    columns = [
        make_column(str(index), dismissal=dict(scope=scope, reason="demo") if scope else None)
        for index, scope in enumerate(scopes)
    ]
    view = build_view(make_scan(make_table(columns=columns)))
    assert sum(row.column_count for row in view.dismissed) == sum(
        column.dismissal is not None for column in columns
    )
    if scopes == ("table", "table"):
        assert [row.column for row in view.dismissed] == ["todas (2)"]
