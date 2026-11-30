from dataclasses import FrozenInstanceError, fields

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
