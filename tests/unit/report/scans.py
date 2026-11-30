from datetime import UTC, datetime

from rastro.models import Column, Scan, Table

SENTINELS = ("SENTINEL_SAMPLE", "SENTINEL_EVIDENCE", "SENTINEL_HOST", "54387", "SENTINEL_USER")
ODD_NAME = "\" a|b `x` ![i](u) [x](http://e.com) <script> *negrita* # título: \\ \n\t{{ 7*7 }}"


def make_column(name="rut_cliente", **overrides):
    data = dict(
        name=name, data_type="text", nullable=True, null_ratio=None, status="personal",
        sensitive=False, categories=["identifier"], masked_samples=[SENTINELS[0]],
        findings=[dict(category="identifier", sensitivity="low", confidence=0.9,
                       detector="name", rule_id="name.rut", evidence=SENTINELS[1])],
    )
    return Column.model_validate(data | overrides)


def make_table(name="clientes", schema="public", columns=None, **overrides):
    data = dict(schema=schema, name=name, estimated_rows=None, sampled_rows=0, error=None,
                columns=[make_column()] if columns is None else columns)
    return Table.model_validate(data | overrides)


def make_scan(*tables, recommendations=()):
    now = datetime(2026, 11, 30, tzinfo=UTC)
    return Scan(
        rastro_version="0.1", started_at=now, finished_at=now,
        source=dict(engine="postgresql", database="pedidos", host=SENTINELS[2],
                    port=int(SENTINELS[3]), user=SENTINELS[4]),
        settings=dict(sample_size=1, schemas=[], excluded_tables=[], layers=["name"]),
        summary=dict(tables=99, columns=98, personal=97, sensitive=96, ambiguous=95,
                     dismissed=94, failed_tables=0),
        tables=list(tables), recommendations=list(recommendations),
    )
