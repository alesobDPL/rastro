import json

import pytest

from rastro.models import Column, Table


def make_table(names):
    columns = [
        Column(name=name, data_type="text", nullable=True, null_ratio=0.3, status="ambiguous",
               sensitive=False, categories=["contact"], masked_samples=[], findings=[])
        for name in names
    ]
    return Table(schema_name="atlas", name="lamina", estimated_rows=987654, sampled_rows=4321,
                 error=None, columns=columns)


def test_masked_samples_and_raw_lengths():
    from rastro.llm.payload import build_requests

    table = make_table(["trazos", "tonos", "pliegues"])
    values = [None, " ", "", *map(str, range(6)), "12.345.678-K", "trazo@luz.invalid",
              "con Xunelia", "77", "888", "9999"]
    samples = {"trazos": values, "pliegues": [None]}
    request, = build_requests(table, samples, table.columns)
    first, absent, empty = request.candidates
    assert (first.name, first.data_type, first.null_ratio) == ("trazos", "text", 0.3)
    lengths = [len(v) for v in values if v is not None]
    assert first.avg_length == round(sum(lengths) / len(lengths), 1)
    assert first.samples == ["#", "<RUT>", "<EMAIL>", "con <NOMBRE>", "##"]
    for raw in ("12.345.678-K", "trazo@luz.invalid", "Xunelia"):
        assert raw not in request.to_payload()
    for candidate in (absent, empty):
        assert candidate.samples == [] and candidate.avg_length is None


def test_parts_keep_all_context():
    from rastro.llm.payload import build_requests

    table = make_table([f"cinta_{i}" for i in range(61)])
    candidates = table.columns[1:]
    requests = build_requests(table, {}, candidates)
    assert [len(part.candidates) for part in requests] == [25, 25, 10]
    assert [c.name for part in requests for c in part.candidates] == [c.name for c in candidates]
    context = [c.model_dump(include={"name", "data_type", "status", "categories"})
               for c in table.columns]
    assert all([c.model_dump() for c in part.columns] == context for part in requests)
    assert [len(p.candidates) for p in build_requests(table, {}, candidates, 20)] == [20, 20, 20]
    assert build_requests(table, {}, []) == []
    with pytest.raises(ValueError):
        build_requests(table, {}, [], max_per_call=0)


def test_payload_excludes_connection_and_row_counts():
    from rastro.llm.payload import build_requests

    table = make_table(["trazo"])
    request, = build_requests(table, {}, table.columns)
    text = request.to_payload()
    payload = json.loads(text)
    assert set(payload) == {"table", "columns", "candidates"}
    assert payload["table"] == {"schema": "atlas", "name": "lamina"}
    for forbidden in ('"host"', '"database"', '"user"', '"rows"', "987654", "4321"):
        assert forbidden not in text
