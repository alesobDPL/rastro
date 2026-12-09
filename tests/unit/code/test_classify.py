import re
from hashlib import sha256

import pytest

from rastro.code.classify import (
    ArgVerdict,
    InventoryEntry,
    classify_arg,
    load_inventory,
    normalized,
)
from rastro.code.extract import ExtractedArg, ExtractedName, extract_arg
from rastro.code.models import Language, MatchedAs
from rastro.models import Category, Column, Dismissal, Scan, Status, Table


def _column(
    name: str,
    *categories: Category,
    status: Status = Status.PERSONAL,
    sensitive: bool = False,
    dismissal: Dismissal | None = None,
) -> Column:
    return Column(
        name=name,
        data_type="text",
        nullable=False,
        null_ratio=0,
        status=status,
        sensitive=sensitive,
        categories=list(categories),
        masked_samples=[],
        findings=[],
        dismissal=dismissal,
    )


def _table(name: str, *columns: Column) -> Table:
    return Table(
        schema_name="public",
        name=name,
        estimated_rows=0,
        sampled_rows=0,
        error=None,
        columns=list(columns),
    )


@pytest.fixture
def scan():
    return Scan(
        rastro_version="0.1.0",
        started_at="2026-12-07T10:00:00Z",
        finished_at="2026-12-07T10:00:01Z",
        source={"engine": "postgresql", "host": None, "port": None, "database": "db", "user": "db"},
        settings={
            "sample_size": 10,
            "schemas": ["public"],
            "excluded_tables": [],
            "layers": ["name"],
        },
        summary={
            "tables": 4,
            "columns": 9,
            "personal": 7,
            "sensitive": 2,
            "ambiguous": 1,
            "failed_tables": 0,
            "dismissed": 1,
        },
        tables=[
            _table(
                "clientes",
                _column("RefCliente", Category.IDENTIFIER),
                _column("email", Category.LOCATION),
                _column("customerId", Category.IDENTIFIER),
                _column("CódigoContacto", Category.CONTACT),
            ),
            _table(
                "archivo",
                _column("codigo_contacto", Category.IDENTIFIER, Category.CONTACT, sensitive=True),
                _column("total", status=Status.NOT_PERSONAL),
                _column("pedido", status=Status.AMBIGUOUS),
            ),
            _table(
                "productos",
                _column(
                    "nombre",
                    Category.SENSITIVE,
                    sensitive=True,
                    dismissal=Dismissal(scope="column", reason="Nombre de producto"),
                ),
            ),
            _table("req", _column("body", Category.FINANCIAL)),
        ],
    )


@pytest.fixture
def inventory(scan):
    return load_inventory(scan, scan.to_json().encode("utf-8"))


def test_load_inventory_hash_filters_and_merges(scan):
    raw = scan.to_json().encode("utf-8") + b"\n"
    inventory = load_inventory(scan, raw)

    assert inventory.sha256 == sha256(raw).hexdigest()
    assert len(inventory.names) == 5
    assert inventory.names["ref_cliente"] == InventoryEntry(
        (Category.IDENTIFIER,), False, frozenset({"clientes"})
    )
    assert inventory.names["codigo_contacto"] == InventoryEntry(
        (Category.IDENTIFIER, Category.CONTACT), True, frozenset({"clientes", "archivo"})
    )
    assert inventory.names.keys().isdisjoint({"total", "pedido", "nombre"})


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("CÓDIGO_Contacto", "codigo_contacto"),
        ("request.POST", "request_post"),
        ("teléfonos2", "telefono_2"),
        ("x" * 64, "x" * 64),
        ("x" * 65, None),
        ("email" + "Ab" * 29, None),
        ("___", None),
    ],
)
def test_normalized(source, expected):
    assert normalized(source) == expected


@pytest.mark.parametrize(
    ("source", "categories", "sensitive", "confidence", "matched_as", "names"),
    [
        ("rut", [Category.IDENTIFIER], False, 0.9, MatchedAs.NAME, ["rut"]),
        ("cliente.email", [Category.CONTACT], False, 0.8, MatchedAs.NAME, ["email"]),
        ("paciente.diagnostico", [Category.SENSITIVE], True, 0.9, MatchedAs.NAME, ["diagnostico"]),
        ("mascota.nombre", None, False, None, None, []),
        ("cliente_id", None, False, None, None, []),
        ("email_template_id", None, False, None, None, []),
        ("customerId", None, False, None, None, []),
        ("total", None, False, None, None, []),
        ("req.body", [Category.IDENTIFIER], False, 0.6, MatchedAs.WHOLE_OBJECT, ["req_body"]),
        ("cliente", [Category.IDENTIFIER], False, 0.6, MatchedAs.WHOLE_OBJECT, ["cliente"]),
        ("pedido", None, False, None, None, []),
        ("password", None, False, None, None, []),
        ("user_id", None, False, None, None, []),
        ("ref_cliente", None, False, None, None, []),
        ("cliente.ref_cliente", None, False, None, None, []),
        ("cliente.nombre", [Category.IDENTIFIER], False, 0.8, MatchedAs.NAME, ["nombre"]),
        (
            "[rut, email, diagnostico, nombre, telefono, alumno]",
            [Category.IDENTIFIER, Category.CONTACT, Category.SENSITIVE, Category.MINORS],
            True,
            0.9,
            MatchedAs.NAME,
            ["rut", "email", "diagnostico", "nombre", "telefono"],
        ),
    ],
)
def test_t8_classification_and_inventory_only_adds(
    source, categories, sensitive, confidence, matched_as, names, inventory
):
    arg = extract_arg(source, Language.PYTHON)
    base = classify_arg(arg, None)
    enriched = classify_arg(arg, inventory)
    if categories is None:
        assert base is None
    else:
        assert base == ArgVerdict(categories, sensitive, confidence, matched_as, names)
        assert enriched is not None
        assert set(base.categories) <= set(enriched.categories)
        assert not base.sensitive or enriched.sensitive
        assert enriched.confidence >= base.confidence


@pytest.mark.parametrize(
    ("source", "name"),
    [
        ("req.body", "req_body"),
        ("request.json", "request_json"),
        ("request.data", "request_data"),
        ("request.POST", "request_post"),
        ("request.form", "request_form"),
        ("user", "user"),
        ("usuario", "usuario"),
        ("customer", "customer"),
        ("CLIENTE", "cliente"),
        ("paciente", "paciente"),
        ("empleado", "empleado"),
        ("patient", "patient"),
    ],
)
def test_whole_objects(source, name):
    assert classify_arg(extract_arg(source, Language.PYTHON), None) == ArgVerdict(
        [Category.IDENTIFIER], False, 0.6, MatchedAs.WHOLE_OBJECT, [name]
    )


@pytest.mark.parametrize("name", ["alumno", "apoderado"])
def test_whole_person_also_detected_by_name(name):
    assert classify_arg(extract_arg(name, Language.PYTHON), None) == ArgVerdict(
        [Category.IDENTIFIER, Category.MINORS], True, 0.9, MatchedAs.NAME, [name]
    )


def test_request_combines_attribute_and_whole_object(inventory):
    assert classify_arg(extract_arg("req.body", Language.PYTHON), inventory) == ArgVerdict(
        [Category.IDENTIFIER, Category.FINANCIAL],
        False,
        0.8,
        MatchedAs.INVENTORY,
        ["body", "req_body"],
    )


@pytest.mark.parametrize(
    ("source", "confidence"),
    [
        ("ref_cliente", 0.7),
        ("cliente.refCliente", 0.8),
        ("CLIENTES.ref_cliente", 0.8),
        ("ficha_cliente.ref_cliente", 0.8),
        ("cliente_activo.ref_cliente", 0.7),
        ("productos.ref_cliente", 0.7),
    ],
)
def test_inventory_context(source, confidence, inventory):
    assert classify_arg(extract_arg(source, Language.PYTHON), inventory) == ArgVerdict(
        [Category.IDENTIFIER], False, confidence, MatchedAs.INVENTORY, ["ref_cliente"]
    )


@pytest.mark.parametrize("source", ["mascota.nombre", "customerId", "cliente.ref_cliente_viejo"])
def test_dismissals_foreign_keys_and_partial_inventory_matches(source, inventory):
    assert classify_arg(extract_arg(source, Language.PYTHON), inventory) is None


def test_dismissal_preserves_name_match(inventory):
    arg = extract_arg("cliente.nombre", Language.PYTHON)
    assert classify_arg(arg, inventory) == classify_arg(arg, None)


def test_inventory_can_mark_sensitive_without_sensitive_category(inventory):
    arg = extract_arg("archivo.codigo_contacto", Language.PYTHON)
    assert classify_arg(arg, None) == ArgVerdict(
        [Category.CONTACT], False, 0.8, MatchedAs.NAME, ["codigo_contacto"]
    )
    assert classify_arg(arg, inventory) == ArgVerdict(
        [Category.IDENTIFIER, Category.CONTACT], True, 0.8, MatchedAs.NAME, ["codigo_contacto"]
    )


@pytest.mark.parametrize(
    ("source", "categories", "confidence", "names"),
    [
        (
            "[ref_cliente, monto]",
            [Category.IDENTIFIER, Category.FINANCIAL],
            0.7,
            ["ref_cliente", "monto"],
        ),
        ("cliente.email", [Category.CONTACT, Category.LOCATION], 0.8, ["email"]),
    ],
)
def test_name_wins_inventory_ties(source, categories, confidence, names, inventory):
    assert classify_arg(extract_arg(source, Language.PYTHON), inventory) == ArgVerdict(
        categories, False, confidence, MatchedAs.NAME, names
    )


def test_verdict_filters_deduplicates_and_caps_names():
    arg = ExtractedArg(
        names=tuple(
            ExtractedName(name, None)
            for name in (
                "email" + "Ab" * 29,
                "___",
                "email",
                "EMAIL",
                "rut",
                "nombre",
                "telefono",
                "diagnóstico",
                "alumno",
            )
        ),
        whole_object=None,
    )
    verdict = classify_arg(arg, None)
    assert verdict is not None
    assert verdict.names == ["email", "rut", "nombre", "telefono", "diagnostico"]
    assert all(re.fullmatch(r"[a-z0-9_]{1,64}", name) for name in verdict.names)
    assert verdict.categories == [
        Category.IDENTIFIER,
        Category.CONTACT,
        Category.SENSITIVE,
        Category.MINORS,
    ]
