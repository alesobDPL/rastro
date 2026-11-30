import json
import re
from pathlib import Path

import pytest
from typer.testing import CliRunner

from eval.dataset.build import DEFAULT_SEED, build_dataset
from eval.dataset.load import load_dataset
from eval.evaluate import load_labels
from rastro import cli
from rastro.detection.normalize import normalize_name

pytestmark = pytest.mark.integration
_PAYMENT_METHOD = (
    "Medio de pago de veterinaria.cobros.medio_pago, catálogo cerrado sin datos personales."
)
PRIVACY_EXCEPTIONS: dict[str, str] = {
    "tarjeta": _PAYMENT_METHOD,
    "transferencia": _PAYMENT_METHOD,
    "efectivo": _PAYMENT_METHOD,
}


def test_payload_privacy(pg_url, tmp_path, record_property):
    dataset = build_dataset(DEFAULT_SEED)
    load_dataset(pg_url, DEFAULT_SEED)
    labels = load_labels(Path(__file__).resolve().parents[2] / "eval/dataset/labels.csv")
    protected = {(row.schema, row.table, row.column) for row in labels if row.personal
                 and row.category in {"identifier", "contact", "financial"}}
    name_columns = {(s, t, c) for s, t, c in protected
                    if {"nombre", "apellido", "name", "surname"} & set(normalize_name(c))}
    assert name_columns
    args = ["scan", pg_url]
    for schema in dataset.schemas:
        args.extend(["--schema", schema.name])
    path = tmp_path / "peticiones.jsonl"
    result = CliRunner().invoke(cli.app, [*args, "--llm-dry-run", str(path)])
    assert result.exit_code == 0
    payload = path.read_text(encoding="utf-8")
    candidates = (c for line in payload.splitlines() for c in json.loads(line)["candidates"])
    assert any(c["samples"] for c in candidates)
    payload_words = set(re.findall(r"\w+", payload.casefold()))
    values = set()
    words = set()
    for schema in dataset.schemas:
        for table in schema.tables:
            for index, column in enumerate(table.columns):
                key = (schema.name, table.name, column.name)
                if key not in protected:
                    continue
                for row in table.rows:
                    if row[index] is not None:
                        value = str(row[index])
                        if len(value) >= 4:
                            values.add(value)
                        if key in name_columns:
                            words.update(re.findall(r"\b\w{4,}\b", value.casefold()))
    assert values and words
    record_property("name_columns", len(name_columns))
    record_property("checked_values", len(values))
    record_property("checked_name_words", len(words))
    record_property("exceptions", len(PRIVACY_EXCEPTIONS))
    exposed_values = sum(value in payload for value in values - PRIVACY_EXCEPTIONS.keys())
    exposed_words = len((words & payload_words) - PRIVACY_EXCEPTIONS.keys())
    if exposed_values or exposed_words:
        pytest.fail(
            f"El JSONL contiene {exposed_values} valores protegidos y "
            f"{exposed_words} palabras de nombres sin enmascarar.", pytrace=False,
        )
