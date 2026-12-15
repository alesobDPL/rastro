import json
import re
from datetime import date
from pathlib import Path
from unittest.mock import Mock

import pytest
import yaml
from typer.testing import CliRunner

from rastro import cli, config
from rastro.connectors.types import ColumnInfo, TableInfo
from rastro.models import Category, Source

ENTRY = {
    "schema": "clinica",
    "table": "mascotas",
    "column": "diagnostico_mascota",
    "category": "sensitive",
    "reason": "Diagnóstico veterinario",
}
TABLE_MARK = {"schema": "clinica", "table": "mascotas", "reason": "Catálogo de mascotas"}
COLUMN_MARK = dict(TABLE_MARK, column="nombre_mascota")
SCAN_ARGS = ["scan", "postgresql://localhost/prueba"]


@pytest.fixture
def write_config(tmp_path):
    def write(**sections):
        path = tmp_path / "rastro.yml"
        path.write_text(yaml.safe_dump({"version": 1, **sections}), encoding="utf-8")
        return path

    return write


def test_load_personal_entries(write_config):
    path = write_config(personal=[
        dict(ENTRY, marked_by="equipo-datos", marked_at=date(2026, 12, 14)),
        dict(ENTRY, column="telefono_tutor", category="contact"),
    ])

    loaded = config.load_config(path)

    first, second = loaded.config.personal
    assert isinstance(first, config.PersonalEntry)
    assert (first.schema_name, first.table, first.column) == (
        "clinica", "mascotas", "diagnostico_mascota",
    )
    assert first.category is Category.SENSITIVE
    assert first.reason == ENTRY["reason"]
    assert (first.marked_by, first.marked_at) == ("equipo-datos", date(2026, 12, 14))
    assert second.column == "telefono_tutor"
    assert second.category is Category.CONTACT
    assert (second.marked_by, second.marked_at) == (None, None)
    assert loaded.personal_duplicates == []


@pytest.mark.parametrize("field", ["schema", "table", "column", "category", "reason"])
def test_personal_requires_fields(write_config, field):
    entry = ENTRY.copy()
    del entry[field]
    path = write_config(personal=[ENTRY, entry])

    with pytest.raises(config.ConfigError) as caught:
        config.load_config(path)

    message = "la entrada 2 de personal no es válida."
    if field == "reason":
        message = "la entrada 2 de personal tiene un motivo vacío o de más de 200 caracteres."
    assert str(caught.value) == f"rastro.yml: {message}"


@pytest.mark.parametrize("changes", [
    {"schema": ""}, {"table": 7}, {"column": False}, {"column": None},
    {"category": "medical"}, {"category": 1}, {"category": b"sensitive"},
    {"extra": "dato reservado"},
    {"marked_by": "x" * 101}, {"marked_by": 1}, {"marked_at": "2026-12-14"},
])
def test_personal_rejects_invalid_entry(write_config, changes):
    path = write_config(personal=[ENTRY, ENTRY | changes])

    with pytest.raises(config.ConfigError) as caught:
        config.load_config(path)

    assert str(caught.value) == "rastro.yml: la entrada 2 de personal no es válida."


@pytest.mark.parametrize("reason", ["", "  ", "x" * 201])
def test_personal_invalid_reason_message(write_config, reason):
    path = write_config(personal=[ENTRY, dict(ENTRY, reason=reason)])

    with pytest.raises(config.ConfigError) as caught:
        config.load_config(path)

    assert str(caught.value) == (
        "rastro.yml: la entrada 2 de personal tiene un motivo vacío o de más de 200 caracteres."
    )


@pytest.mark.parametrize("personal", [ENTRY, None, "dato reservado"])
def test_personal_must_be_a_list(write_config, personal):
    with pytest.raises(config.ConfigError) as caught:
        config.load_config(write_config(personal=personal))

    assert str(caught.value) == "rastro.yml: la configuración no es válida."


def test_defaults_without_personal(write_config):
    loaded = config.load_config(write_config())
    legacy = config.LoadedConfig(loaded.file_name, loaded.sha256, loaded.config, [])

    assert loaded.config.personal == []
    assert legacy.personal_duplicates == []


def test_config_keys_keep_first_personal_entry_and_allow_table_mark(write_config):
    path = write_config(
        personal=[ENTRY, dict(ENTRY, reason="Motivo repetido")],
        not_personal=[TABLE_MARK, COLUMN_MARK, COLUMN_MARK.copy()],
    )

    loaded = config.load_config(path)
    keys = config.config_keys(loaded)

    assert isinstance(keys, config.ConfigKeys)
    assert loaded.personal_duplicates == [2]
    assert loaded.duplicates == [3]
    key = ("clinica", "mascotas", "diagnostico_mascota")
    assert list(keys.personal) == [key]
    assert keys.personal[key] is loaded.config.personal[0]
    assert keys.column_marks == {("clinica", "mascotas", "nombre_mascota")}
    assert keys.table_marks == {("clinica", "mascotas")}


def test_personal_conflicts_with_column_mark(write_config, monkeypatch):
    mark = dict(TABLE_MARK, column=ENTRY["column"])
    path = write_config(personal=[ENTRY], not_personal=[mark])
    message = (
        "rastro.yml: la columna clinica.mascotas.diagnostico_mascota "
        "está en personal y en not_personal."
    )

    with pytest.raises(config.ConfigError) as caught:
        config.load_config(path)
    assert str(caught.value) == message

    factory = Mock(side_effect=AssertionError)
    monkeypatch.setattr(cli, "PostgresConnector", factory)
    result = CliRunner().invoke(cli.app, [*SCAN_ARGS, "--config", str(path)])

    factory.assert_not_called()
    assert result.exit_code == 2
    assert result.stderr.strip() == message
    assert not result.stdout


def test_conflict_sanitizes_each_identifier(write_config):
    identifiers = {"schema": "::clínica\n::error::", "table": "mas\x00cotas\x1f",
                   "column": "diag\x7f\x80\x9f"}
    path = write_config(personal=[ENTRY | identifiers], not_personal=[TABLE_MARK | identifiers])

    with pytest.raises(config.ConfigError) as caught:
        config.load_config(path)

    assert str(caught.value) == (
        "rastro.yml: la columna > ::clínica?::error::.mas?cotas?.diag??? "
        "está en personal y en not_personal."
    )


def test_example_includes_personal():
    assert config.load_config(Path("rastro.example.yml")).config.personal


def test_scan_json_ignores_personal(write_config, monkeypatch, tmp_path):
    db = Mock()
    db.source.return_value = Source(engine="postgresql", host=None, port=None,
                                    database="prueba", user="lector")
    db.list_tables.return_value = [TableInfo("clinica", "mascotas", 0, [
        ColumnInfo("diagnostico_mascota", "text", nullable=True, sampled=False, is_text=True),
        ColumnInfo("nombre_mascota", "text", nullable=True, sampled=False, is_text=True),
    ])]
    monkeypatch.setattr(cli, "PostgresConnector", Mock(return_value=db))
    runner = CliRunner()
    output = tmp_path / "scan.json"
    path = write_config(not_personal=[COLUMN_MARK])
    args = [*SCAN_ARGS, "--config", str(path), "-o", str(output)]

    result = runner.invoke(cli.app, args)
    assert result.exit_code == 0, result.stderr
    before = output.read_bytes()

    write_config(not_personal=[COLUMN_MARK], personal=[ENTRY, ENTRY.copy()])
    result = runner.invoke(cli.app, args)
    assert result.exit_code == 0, result.stderr
    after = output.read_bytes()

    before_scan, after_scan = json.loads(before), json.loads(after)
    assert before_scan["schema_version"] == after_scan["schema_version"] == "4"
    before_settings = before_scan["settings"]["config"]
    after_settings = after_scan["settings"]["config"]
    assert before_settings["sha256"] != after_settings["sha256"]
    assert after_settings["marks"] == after_settings["applied"] == 1
    volatile = rb'(?m)^(  "(?:started_at|finished_at)"|      "sha256"): "[^"\r\n]+",?\r?\n'
    assert re.sub(volatile, b"", before) == re.sub(volatile, b"", after)
