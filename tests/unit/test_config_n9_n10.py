import traceback

import pytest

from rastro.config import ConfigError, apply_marks, load_config
from rastro.models import Column, Dismissal, StaleMark, Table

SENTINEL = "contenido-centinela-privado"


@pytest.mark.parametrize("column_field", ["", "    column: null\n"], ids=["omitted", "null"])
def test_table_marks_apply_only_when_columns_are_present(tmp_path, column_field):
    path = tmp_path / "rastro.yml"
    path.write_text(
        "version: 1\nnot_personal:\n"
        "  - schema: taller\n    table: moldes\n    reason: Marca general\n"
        + column_field
        + "  - schema: taller\n    table: piezas\n    reason: Marca general\n"
        + column_field,
        encoding="utf-8",
    )
    column = Column(
        name="nombre", data_type="text", nullable=True, null_ratio=None, status="personal",
        sensitive=False, categories=[], masked_samples=[], findings=[],
    )
    empty_table = Table(
        schema="taller", name="moldes", estimated_rows=None, sampled_rows=0,
        error="Lectura fallida", columns=[],
    )
    populated_table = Table(
        schema="taller", name="piezas", estimated_rows=None, sampled_rows=0,
        error=None, columns=[column],
    )

    settings = apply_marks([empty_table, populated_table], load_config(path))

    assert (settings.marks, settings.applied) == (2, 1)
    assert settings.stale == [StaleMark(schema="taller", table="moldes")]
    assert column.dismissal == Dismissal(scope="table", reason="Marca general")


@pytest.mark.parametrize("entry", [
    'schema: "", table: moldes',
    'schema: taller, table: moldes, column: ""',
], ids=["schema", "column"])
def test_empty_mark_identifier_is_invalid(tmp_path, entry):
    path = tmp_path / "rastro.yml"
    path.write_text(
        "version: 1\nnot_personal:\n"
        "  - {schema: taller, table: piezas, reason: Marca general}\n"
        f"  - {{{entry}, reason: {SENTINEL}}}\n",
        encoding="utf-8",
    )

    with pytest.raises(ConfigError) as caught:
        load_config(path)

    assert str(caught.value) == "rastro.yml: la entrada 2 de not_personal no es válida."
    assert SENTINEL not in repr(caught.value)


@pytest.mark.parametrize("content", [
    f"not_personal: [{{schema: taller, table: moldes, reason: {SENTINEL}}}]\nnot_personal: []",
    f"not_personal: [{{schema: taller, table: moldes, reason: {SENTINEL}, reason: Otro}}]",
    f"extra: {{nested: {{{SENTINEL}: primero, {SENTINEL}: segundo}}}}",
    f"extra: {{<<: {{{SENTINEL}: primero, {SENTINEL}: segundo}}}}",
    f"extra: !!pairs [{{{SENTINEL}: primero, {SENTINEL}: segundo}}]",
], ids=["root", "entry", "nested", "merge-source", "pairs"])
def test_duplicate_yaml_keys_are_rejected_without_content(tmp_path, content):
    path = tmp_path / "rastro.yml"
    path.write_text(f"version: 1\n{content}\n", encoding="utf-8")

    with pytest.raises(ConfigError) as caught:
        load_config(path)

    error = caught.value
    assert str(error) == "rastro.yml: el YAML tiene claves duplicadas."
    assert SENTINEL not in repr(error)
    assert error.__cause__ is None
    assert error.__context__ is None
    assert SENTINEL not in "".join(traceback.format_exception(error))


def test_explicit_yaml_key_can_override_a_merged_default(tmp_path):
    path = tmp_path / "rastro.yml"
    path.write_text(
        "version: 1\nnot_personal:\n"
        "  - <<: {schema: taller, table: moldes, reason: Motivo general}\n"
        "    reason: Motivo específico\n",
        encoding="utf-8",
    )

    loaded = load_config(path)

    assert loaded.config.not_personal[0].reason == "Motivo específico"
