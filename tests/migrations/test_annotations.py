from datetime import UTC, datetime

import pytest

from rastro.config import _sanitize
from rastro.migrations.annotations import render_annotations, sanitize_text
from rastro.migrations.models import (
    Classification,
    MigrationCheck,
    MigrationColumn,
    MigrationSettings,
    MigrationSummary,
)
from rastro.models import Category, Status


def make_column(name, **overrides):
    return MigrationColumn.model_validate(
        {
            "path": "migration.sql",
            "line": 4,
            "schema": "tenant",
            "table": "people",
            "column": name,
            "data_type": "text",
            "operation": "add_column",
            "status": Status.PERSONAL,
            "sensitive": False,
            "categories": [Category.CONTACT],
            "subcategories": [],
            "rule_ids": [],
            "classification": Classification.UNCLASSIFIED,
            "declared_category": None,
            "classified_in_this_pr": False,
        }
        | overrides
    )


def make_check(columns, *, outcome="warn"):
    now = datetime(2026, 12, 14, tzinfo=UTC)
    unclassified = [c for c in columns if c.classification == Classification.UNCLASSIFIED]
    return MigrationCheck(
        schema_version="1",
        rastro_version="1.2.3",
        started_at=now,
        finished_at=now,
        settings=MigrationSettings(
            dialect="postgres",
            default_schema="public",
            fail_on="sensitive",
            include=[],
            config=None,
            base_config_sha256=None,
        ),
        files=[],
        columns=columns,
        summary=MigrationSummary(
            files=0,
            analyzed_files=0,
            columns_seen=len(columns),
            personal=sum(c.status == Status.PERSONAL for c in columns),
            ambiguous=sum(c.status == Status.AMBIGUOUS for c in columns),
            sensitive=sum(c.sensitive for c in columns),
            unclassified=len(unclassified),
            unclassified_sensitive=sum(
                c.sensitive and c.status == Status.PERSONAL for c in unclassified
            ),
            outcome=outcome,
        ),
    )


@pytest.mark.parametrize(
    ("outcome", "level"), [("fail", "error"), ("warn", "warning"), ("pass", "warning")]
)
def test_order_level_and_format(outcome, level):
    check = make_check(
        [
            make_column(
                "uncertain",
                status=Status.AMBIGUOUS,
                sensitive=True,
                categories=[Category.SENSITIVE],
            ),
            make_column("email", path="z.sql", line=20),
            make_column("marked", classification=Classification.MARKED_NOT_PERSONAL),
            make_column("health_b", sensitive=True, categories=[Category.SENSITIVE]),
            make_column(
                "declared", sensitive=True, classification=Classification.DECLARED_PERSONAL
            ),
            make_column("health_a", sensitive=True, categories=[Category.SENSITIVE]),
            make_column("phone", path="a.sql", line=2),
        ],
        outcome=outcome,
    )

    assert render_annotations(check) == [
        f"::{level} file=migration.sql,line=4::"
        "Columna personal sin clasificar: tenant.people.health_b (sensitive, sensible).",
        f"::{level} file=migration.sql,line=4::"
        "Columna personal sin clasificar: tenant.people.health_a (sensitive, sensible).",
        f"::{level} file=z.sql,line=20::"
        "Columna personal sin clasificar: tenant.people.email (contact).",
        f"::{level} file=a.sql,line=2::"
        "Columna personal sin clasificar: tenant.people.phone (contact).",
        f"::{level} file=migration.sql,line=4::"
        "Columna por revisar: tenant.people.uncertain (sensitive, sensible).",
    ]


def test_annotation_limit_applies_after_priority_order():
    check = make_check(
        [
            *(make_column(f"personal_{n}") for n in range(13)),
            make_column("sensitive_last", sensitive=True),
        ]
    )

    annotations = render_annotations(check)
    assert len(annotations) == 10
    assert "sensitive_last" in annotations[0]
    assert "personal_8" in annotations[-1]
    assert render_annotations(check, limit=2) == annotations[:2]
    assert render_annotations(check, limit=0) == []
    assert render_annotations(check, limit=-1) == []
    assert render_annotations(make_check([], outcome="pass")) == []


def test_workflow_command_escapes_properties_and_message_separately():
    hostile = "a`b|c<script>x</script>@usuario::error::%0A\n"
    check = make_check([make_column(hostile, path="migrations/p:a,t%0A\r\nh.sql", table="t,a:b")])

    (annotation,) = render_annotations(check)
    assert annotation == (
        "::warning file=migrations/p%3Aa%2Ct%250A%0D%0Ah.sql,line=4::"
        "Columna personal sin clasificar: tenant.t,a:b."
        "a`b|c<script>x</script>@usuario::error::%250A%0A (contact)."
    )
    assert "\n" not in annotation and "\r" not in annotation


def test_annotation_replaces_other_controls_in_path_and_identifier():
    controls = "\x1b\x00\x7f\x85\t"
    column = make_column(f"email{controls}\r\n%", path=f"migrations/a{controls}:b,\r\n%.sql")

    assert render_annotations(make_check([column])) == [
        "::warning file=migrations/a?????%3Ab%2C%0D%0A%25.sql,line=4::"
        "Columna personal sin clasificar: tenant.people.email?????%0D%0A%25 (contact)."
    ]


def test_annotation_with_no_detected_category():
    check = make_check([make_column("label", status=Status.AMBIGUOUS, categories=[])])

    (annotation,) = render_annotations(check)
    assert annotation.endswith("Columna por revisar: tenant.people.label (sin categoría).")


def test_annotation_replaces_format_characters_in_properties_and_message():
    chars = "\u202e\u200b"
    column = make_column("email" + chars, table="people" + chars, path=f"m/{chars}.sql")
    assert render_annotations(make_check([column])) == [
        "::warning file=m/??.sql,line=4::Columna personal sin clasificar: "
        "tenant.people??.email?? (contact)."
    ]


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("", ""),
        ("::error::%0A\nvalue", "> ::error::%0A?value"),
        ("::error::x", "> ::error::x"),
        ("  ::warning::x", ">   ::warning::x"),
        ("\t::warning::x", "?::warning::x"),
        ("\u202e\u200b\u2066\ufeff\U000e0001", "?????"),
        ("x::warning::@usuario", "x::warning::@usuario"),
        (" ::", ">  ::"),
        ("á 😀", "á 😀"),
        ("".join(map(chr, [*range(32), *range(127, 160)])), "?" * 65),
    ],
)
def test_sanitize_text_matches_config_sanitize(value, expected):
    assert sanitize_text(value) == _sanitize(value) == expected
