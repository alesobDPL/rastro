from inspect import signature

import pytest

from rastro.llm import masking


@pytest.fixture(autouse=True)
def simulated_dictionary(monkeypatch):
    monkeypatch.setattr(masking, "name_dictionary", lambda: frozenset({"zoravia", "qvz"}))


@pytest.mark.parametrize(("value", "expected"), [
    ("Zarvex Limitada", "<NOMBRE> <NOMBRE>"),
    ("Qorin Vexa Tulm", "<NOMBRE> <NOMBRE> <NOMBRE>"),
    ("Vexar, Qorin", "<NOMBRE>, <NOMBRE>"),
    ("Qorin de la Vex", "<NOMBRE> de la <NOMBRE>"),
    ("Av. Qorin Vex 123", "Av. <NOMBRE> <NOMBRE> ###"),
    ("Zarvex SPA", "<NOMBRE> SPA"),
    ("Ok. Qorin Vex", "Ok. <NOMBRE> <NOMBRE>"),
    ("Qorin\tVex", "<NOMBRE>\t<NOMBRE>"),
])
def test_propagation(value, expected):
    assert masking.semantic_mask(value) == expected
    assert masking.semantic_mask(expected) == expected


@pytest.mark.parametrize(("value", "expected"), [
    ("Tarjeta", "Tarjeta"),
    ("Tarjeta de débito", "Tarjeta de débito"),
    ("Efectivo", "Efectivo"),
    ("Pendiente de pago", "Pendiente de pago"),
    ("Tarjeta Visa", "Tarjeta <NOMBRE>"),
    ("Calle Qorin 12", "Calle <NOMBRE> ##"),
    ("Avenida Qorin Vex", "Avenida <NOMBRE> <NOMBRE>"),
    ("Laboratorio Qorin", "Laboratorio <NOMBRE>"),
    ("Pago de Qorin Vex", "Pago de <NOMBRE> <NOMBRE>"),
    ("ONG Qorin Vex", "ONG <NOMBRE> <NOMBRE>"),
    ("Atención: Qorin Vex", "Atención: <NOMBRE> <NOMBRE>"),
    ("Qorin qorin@zarvex.test", "Qorin <EMAIL>"),
    ("Qorin\nVex Tulm", "Qorin\n<NOMBRE> <NOMBRE>"),
    ("Pedido_vip Qorin", "Pedido_vip <NOMBRE>"),
    ("Qorin", "Qorin"),
    ("Viaje zoravia", "Viaje <NOMBRE>"),
    ("Qorin\rVex", "Qorin\rVex"),
    ("Qorin\vVex", "Qorin\v<NOMBRE>"),
    ("Qorin: Vex", "Qorin: <NOMBRE>"),
    ("Qorin de Vex", "Qorin de <NOMBRE>"),
    ("Qorin y Vex", "Qorin y <NOMBRE>"),
    ("Qorin spa", "Qorin spa"),
])
def test_propagation_guards(value, expected):
    assert masking.semantic_mask(value) == expected
    assert masking.semantic_mask(expected) == expected
    assert masking.semantic_mask("Qorin, Vex") == "<NOMBRE>, <NOMBRE>"


@pytest.mark.parametrize("heading", """
avenida av avda pasaje psje camino ruta carretera paseo callejon poblacion condominio parcela
sector km
sociedad comercial comercializadora inversiones empresa empresas compania corporacion fundacion
instituto laboratorio laboratorios clinica centro colegio club grupo holding industrias industrial
constructora inmobiliaria servicios transportes distribuidora importadora exportadora consultora
consultores estudio despacho agricola proyectos asesorias ingenieria
tarjeta efectivo transferencia cheque debito credito
don dona senor senora doctor doctora
""".split())
def test_heading_stays_visible(heading):
    heading = heading.capitalize()
    assert masking.semantic_mask(f"{heading} Qorin") == f"{heading} <NOMBRE>"


@pytest.mark.parametrize("particle", (
    "del", "de la", "de las", "de los", "van", "von", "van der", "van den",
    "da", "das", "do", "dos", "di", "du", "le", "mac", "mc",
))
def test_particle_propagates(particle):
    assert masking.semantic_mask(f"Qorin {particle} Vex") == f"<NOMBRE> {particle} <NOMBRE>"


@pytest.mark.parametrize(("suffix", "masked_suffix"), [
    ("SPA", "SPA"), ("SA", "SA"), ("Ltda", "<NOMBRE>"), ("Limitada", "<NOMBRE>"),
    ("EIRL", "<NOMBRE>"), ("CIA", "CIA"), ("S.p.A.", "S.p.A."), ("Ltda.", "<NOMBRE>."),
])
def test_corporate_suffix(suffix, masked_suffix):
    assert masking.semantic_mask(f"Zarvex {suffix}") == f"<NOMBRE> {masked_suffix}"


@pytest.mark.parametrize("value", [
    "12.345.678-5", "12345678-5", "12.345.678-K", "3456789-k", "lunar.trazo@orbita.invalid",
    "+56 9 2345 6789", "(22) 345 6789", "912345678", "1111111111111111",
    "1111-1111 1111-1111", "QZ-3456", "BZ CD 34", "https://orbita.invalid/r@astro",
    "www.orbita.invalid",
])
def test_entity_idempotence(value):
    masked = masking.semantic_mask(f"con {value}, sin")
    assert masking.semantic_mask(masked) == masked


@pytest.mark.parametrize("value", [
    "(luz@orbita.invalid)", "«www.luz.invalid»…", "www.luz.invalid Nuvoria",
    "Nuvoria con (Nuvoria). Nuvoria! Nuvoria? Nuvoria\nNuvoria\tXQZ QVZ",
    "«zoravia» con zoravia", "«Zoravía» con Zoravía",
    "«zoravía-lum» con zoravía-lum", "«lum'zoravia» con lum'zoravia",
])
def test_name_and_entity_boundary_idempotence(value):
    masked = masking.semantic_mask(value)
    assert masking.semantic_mask(masked) == masked


def test_propagation_before_truncation():
    assert str(signature(masking.semantic_mask)) == "(value: str) -> str"
    prefix = "<NOMBRE> <NOMBRE> "
    value = "Qorin Vex " + "x" * 1000
    assert masking.semantic_mask(value) == prefix.ljust(300, "x")
    padding = "x" * (295 - len(prefix)) + " "
    value = "Qorin Vex " + padding + "Tulm"
    assert masking.semantic_mask(value) == prefix + padding
