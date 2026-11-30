from datetime import date

import pytest

from rastro import config
from rastro.models import Column, Dismissal, Finding, StaleMark, Table


@pytest.mark.parametrize("column_first", [True, False])
def test_exact_marks_preserve_classification(tmp_path, column_first):
    columns = [
        Column(
            name=name, data_type="text", nullable=True, null_ratio=None,
            status=status, sensitive=status == "personal", categories=["identifier"],
            masked_samples=["x***"], findings=[
                Finding(category="identifier", sensitivity="medium", confidence=0.4,
                        detector="name", rule_id="trazo", evidence="forma"),
            ],
        )
        for name, status in zip(
            ("tinte", "surco", "trama"), ("personal", "ambiguous", "not_personal"), strict=True,
        )
    ]
    table = Table(schema="a.b", name="c", estimated_rows=None, sampled_rows=0,
                  error="Lectura fallida", columns=columns)
    untouched = table.model_copy(update={"name": "d"}, deep=True)
    before = [column.model_dump(exclude={"dismissal"}) for column in columns]
    column_mark = (
        "  - {schema: a.b, table: c, column: tinte, reason: Motivo individual, "
        "marked_by: Revisor, marked_at: 2026-11-30}\n"
    )
    table_mark = "  - {schema: a.b, table: c, reason: Motivo general}\n"
    entries = [column_mark, table_mark] if column_first else [table_mark, column_mark]
    path = tmp_path / "marcas.yml"
    path.write_text(
        "version: 1\nnot_personal:\n" + "".join(entries)
        + "  - {schema: a, table: b.c, reason: Esquema distinto}\n"
        + "  - {schema: a.b, table: c, column: ausente, reason: Columna distinta}\n"
        + "  - {schema: a.b, table: c, column: tinte, reason: Motivo repetido}\n",
        encoding="utf-8",
    )
    loaded = config.load_config(path)

    settings = config.apply_marks([table, untouched], loaded)

    assert [column.model_dump(exclude={"dismissal"}) for column in columns] == before
    assert columns[0].dismissal == Dismissal(
        scope="column", reason="Motivo individual", marked_by="Revisor",
        marked_at=date(2026, 11, 30),
    )
    assert [column.dismissal for column in columns[1:]] == [
        Dismissal(scope="table", reason="Motivo general"),
    ] * 2
    assert all(column.dismissal is None for column in untouched.columns)
    assert (settings.marks, settings.applied) == (4, 2)
    assert settings.stale == [
        StaleMark(schema="a", table="b.c"),
        StaleMark(schema="a.b", table="c", column="ausente"),
    ]
