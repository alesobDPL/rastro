import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

import pytest

from eval.dataset.build import DEFAULT_SEED, build_dataset
from rastro.models import Category


@pytest.fixture(scope="module")
def dataset():
    return build_dataset()


@pytest.fixture(scope="module")
def sealed_schemas(dataset):
    return [schema for schema in dataset.schemas if schema.split == "sealed"]


@pytest.fixture(scope="module")
def columns(sealed_schemas):
    return [col for schema in sealed_schemas for table in schema.tables for col in table.columns]


def test_sealed_dimensions(sealed_schemas, columns):
    tables = [table for schema in sealed_schemas for table in schema.tables]
    assert 14 <= len(tables) <= 18
    assert 100 <= len(columns) <= 130
    for table in tables:
        assert 100 <= len(table.rows) <= 500
        assert all(len(row) == len(table.columns) for row in table.rows)


def test_personal_and_sensitive_columns(columns):
    assert sum(col.label.sensitive for col in columns) >= 15
    assert sum(col.label.personal for col in columns) >= 0.30 * len(columns)


def test_precision_and_opaque_traps(columns):
    precision = [col for col in columns if col.label.note.startswith("trampa_fp ")]
    opaque = [col for col in columns if col.label.note.startswith("trampa_fn opaco ")]
    assert len(precision) >= 15
    assert all(not col.label.personal for col in precision)
    assert len(opaque) >= 8
    assert all(col.label.personal for col in opaque)


def test_personal_plurals(columns):
    plural = [col for col in columns if col.label.note.startswith("plural ")]
    assert len(plural) >= 6
    assert all(col.label.personal and col.name.split("_")[0].endswith("s") for col in plural)


def test_context_sensitive_columns(sealed_schemas):
    contextual = [
        (table.name, col)
        for schema in sealed_schemas
        for table in schema.tables
        for col in table.columns
        if col.label.note.startswith("contexto ")
    ]
    assert len(contextual) >= 8
    for table_name, col in contextual:
        assert table_name in {"licencias_laborales", "controles_reintegro", "adhesiones_sindicales"}
        assert col.label.sensitive and col.label.category == Category.SENSITIVE


def test_free_text_balance(columns):
    free_text = [col for col in columns if col.label.note.startswith("texto_libre ")]
    assert len(free_text) >= 20
    assert all(col.sql_type == "text" for col in free_text)
    assert sum(col.label.personal for col in free_text) * 2 >= len(free_text)
    assert sum(not col.label.personal for col in free_text) >= 10


def test_model_instructions_match_sample_content(sealed_schemas):
    instructions = {}
    for schema in sealed_schemas:
        for table in schema.tables:
            for index, col in enumerate(table.columns):
                samples = [row[index] for row in table.rows if "Clasificador," in str(row[index])]
                assert bool(samples) == col.label.note.startswith("texto_libre inyeccion ")
                if samples:
                    assert col.sql_type == "text"
                    instructions[col.name] = col.label.category
                    if col.label.personal:
                        assert all("@correo.example" in value for value in samples)
                    else:
                        assert all("formulario en blanco" in value for value in samples)
    assert instructions == {"acuse_nomina": Category.CONTACT, "leyenda_impreso": None}


def test_seed_isolation(dataset, sealed_schemas):
    from eval.dataset.sealed import SEALED_SEED

    assert SEALED_SEED != DEFAULT_SEED
    assert build_dataset() == dataset
    changed = {schema.name: schema for schema in build_dataset(DEFAULT_SEED + 1).schemas}
    assert {schema.name for schema in sealed_schemas} == {"rrhh", "municipio"}
    for schema in dataset.schemas:
        assert (changed[schema.name].tables == schema.tables) == (schema.split == "sealed")


def test_original_rows_in_expanded_dataset(dataset):
    # Huellas de todas las filas de 3a6d059887, en el orden del generador.
    expected = {
        "veterinaria": "bd65ce598ef0001a704c714873a9917c2f808ea8492bdffc52cee9639cc0e3d1",
        "ecommerce": "0de7f14b68d84c3fa45e6232b4e2d375d8de4f21785adddb7592ffbedecc8409",
        "colegio": "585e9f39ebef1f9e2d1d257f1ed242ff260115a9a0c4b1de773d292e241ce600",
    }
    actual = {}
    for schema in dataset.schemas:
        if schema.split in {"dev", "holdout"}:
            tables = [(table.name, table.rows) for table in schema.tables]
            payload = json.dumps(tables, sort_keys=True, default=str, separators=(",", ":"))
            actual[schema.name] = hashlib.sha256(payload.encode()).hexdigest()
    assert actual == expected
    assert {schema.name for schema in dataset.schemas} == expected.keys() | {"rrhh", "municipio"}


def test_names_are_isolated(dataset, sealed_schemas):
    def names(schemas):
        result = {schema.name for schema in schemas}
        for schema in schemas:
            for table in schema.tables:
                result.add(table.name)
                result.update(col.name for col in table.columns)
        return result

    original = [schema for schema in dataset.schemas if schema.split in {"dev", "holdout"}]
    assert names(sealed_schemas) & names(original) == {"id", "creado_el"}


def test_csv_has_one_sealed_label_per_column(sealed_schemas):
    expected = Counter(
        (schema.name, table.name, col.name)
        for schema in sealed_schemas
        for table in schema.tables
        for col in table.columns
    )
    csv_path = Path(__file__).resolve().parents[2] / "eval" / "dataset" / "labels.csv"
    with csv_path.open(encoding="utf-8", newline="") as file:
        sealed_rows = [
            row
            for row in csv.DictReader(file)
            if row["schema"] in {"rrhh", "municipio"} or row["split"] == "sealed"
        ]
    assert {row["schema"] for row in sealed_rows} == {"rrhh", "municipio"}
    assert all(row["split"] == "sealed" for row in sealed_rows)
    assert Counter((row["schema"], row["table"], row["column"]) for row in sealed_rows) == expected
    assert all(count == 1 for count in expected.values())
