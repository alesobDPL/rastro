import pytest

from rastro.detection import name_rules, normalize
from rastro.detection.normalize import normalize_name


@pytest.mark.parametrize(
    ("name", "tokens"),
    [
        ("fechaNac2", ["fecha", "nac", "2"]),
        ("Dirección_Envío", ["direccion", "envio"]),
        ("RUTCliente", ["rut", "cliente"]),
        ("Proveedores/Observaciones", ["proveedor", "observaciones"]),
        ("direcciones_regiones_comunas", ["direccion", "region", "comuna"]),
        ("nombres_apellidos", ["nombre", "apellido"]),
    ],
)
def test_normalize(name: str, tokens: list[str]) -> None:
    assert normalize_name(name) == tokens


@pytest.mark.parametrize(
    ("token", "expected"),
    [
        ("faroles", ["faroles", "farol", "farole"]),
        ("brumas", ["brumas", "bruma"]),
        ("tapices", ["tapices", "tapic", "tapiz", "tapice"]),
        ("canopies", ["canopies", "canopie", "canopy"]),
        ("lenses", ["lenses", "lens", "lense"]),
        ("foxes", ["foxes", "fox", "foxe"]),
        ("arches", ["arches", "arch", "arche"]),
        ("brushes", ["brushes", "brush", "brushe"]),
        ("lanterns", ["lanterns", "lantern"]),
        ("bueyes", ["bueyes", "buey", "bueye"]),
    ],
)
def test_singular_candidates(token: str, expected: list[str]) -> None:
    assert normalize.singular_candidates(token) == expected


@pytest.mark.parametrize(
    "token",
    [
        "alias", "atlas", "diabetes", "estatus", "lunes", "martes", "status", "tesis", "virus",
        "", "s", "es", "dos", "2048",
    ],
)
def test_singular_candidates_keeps_token(token: str) -> None:
    assert normalize.singular_candidates(token) == [token]


@pytest.mark.parametrize(
    ("plural", "singular"),
    [
        ("edades", "edad"), ("tarjetas", "tarjeta"), ("municipalities", "municipality"),
        ("addresses", "address"), ("sexes", "sex"), ("branches", "branch"),
        ("passports", "passport"),
    ],
)
def test_normalize_vocabulary_plural(plural: str, singular: str) -> None:
    assert normalize_name(plural) == normalize_name(singular) == [singular]


def test_normalize_regular_endings_with_custom_vocabulary(monkeypatch: pytest.MonkeyPatch) -> None:
    dictionaries = {
        "names.yml": {"rules": [], "table_rules": [{"tokens": ["tapiz"], "unless": ["brush"]}]},
        "context.yml": {},
    }
    monkeypatch.setattr(name_rules, "_load_yaml", dictionaries.__getitem__)
    monkeypatch.setattr(name_rules, "canonical_forms", name_rules.canonical_forms.__wrapped__)
    assert normalize_name("tapices_brushes") == normalize_name("tapiz_brush") == ["tapiz", "brush"]


def test_normalize_preserves_known_and_unknown_tokens() -> None:
    assert normalize_name(name="observaciones_faroles") == ["observaciones", "faroles"]
