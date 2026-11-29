import unicodedata
from importlib.resources import files

import pytest


@pytest.fixture
def masking():
    from rastro.llm import masking

    return masking


@pytest.mark.parametrize(("value", "marker"), [
    ("12.345.678-5", "<RUT>"), ("12345678-5", "<RUT>"),
    ("12.345.678-K", "<RUT>"), ("3456789-k", "<RUT>"),
    ("lunar.trazo@orbita.invalid", "<EMAIL>"), ("+56 9 2345 6789", "<TELEFONO>"),
    ("(22) 345 6789", "<TELEFONO>"), ("912345678", "<TELEFONO>"),
    ("1111111111111111", "<TARJETA>"), ("1111-1111 1111-1111", "<TARJETA>"),
    ("QZ-3456", "<PATENTE>"), ("BZ CD 34", "<PATENTE>"),
    ("https://orbita.invalid/r@astro", "<URL>"), ("www.orbita.invalid", "<URL>"),
])
def test_entities_in_text(masking, value, marker):
    assert masking.semantic_mask(f"con {value}, sin") == f"con {marker}, sin"


def test_boundaries_case_and_short_numbers(masking):
    assert masking.semantic_mask("3-4 veces") == "#-# veces"
    assert masking.semantic_mask("qz3456") == "qz####"
    assert masking.semantic_mask("xQZ3456 QZ3456x") == "xQZ#### QZ####x"


def test_punctuation_around_entities(masking):
    assert masking.semantic_mask("(luz@orbita.invalid)") == "(<EMAIL>)"
    assert masking.semantic_mask("«www.luz.invalid»…") == "«<URL>»…"


def test_names_and_sentence_boundaries(masking, monkeypatch):
    monkeypatch.setattr(masking, "name_dictionary", lambda: frozenset({"zoravia", "qvz"}))
    value = "Nuvoria con (Nuvoria). Nuvoria! Nuvoria? Nuvoria\nNuvoria\tXQZ QVZ"
    assert masking.semantic_mask(value) == (
        "Nuvoria con (<NOMBRE>). Nuvoria! Nuvoria? Nuvoria\nNuvoria\tXQZ <NOMBRE>"
    )
    for word in ("zoravia", "Zoravía", "zoravía-lum", "lum'zoravia"):
        assert masking.semantic_mask(f"«{word}» con {word}") == "«<NOMBRE>» con <NOMBRE>"
    assert masking.semantic_mask("www.luz.invalid Nuvoria") == "<URL> <NOMBRE>"


def test_remaining_digits_codes_and_text(masking):
    assert masking.semantic_mask("paciente con diabetes tipo 2") == "paciente con diabetes tipo #"
    value = "(xztr9831), xztr981 «zn@trama»"
    assert masking.semantic_mask(value) == "(<CODIGO>), xztr### «<CODIGO>»"


def test_limit_and_determinism(masking):
    assert masking.semantic_mask("") == ""
    assert masking.semantic_mask("x" * 1000) == "x" * 300
    for offset, marker in [(294, "<RUT>"), (295, "<RUT>"), (296, "")]:
        prefix = "x" * (offset - 1) + " "
        value = prefix + "12.345.678-K"
        assert masking.semantic_mask(value) == masking.semantic_mask(value) == prefix + marker


def test_real_dictionary(masking):
    words = masking.name_dictionary()
    assert isinstance(words, frozenset) and words
    assert words is masking.name_dictionary()
    excluded = """a al con da das de del den der di do dos du e el en la las le lo los mac mas mc
    mi o para por que san santa santo se sin su u van villa von y calle plaza""".split()
    assert words.isdisjoint(excluded)
    for word in words:
        assert len(word) >= 2 and word == word.casefold()
        assert not any(unicodedata.combining(c) for c in unicodedata.normalize("NFKD", word))
    chosen = next(word for word in sorted(words) if len(word) >= 4 and word.isalpha())
    assert masking.semantic_mask(f"con {chosen} en") == "con <NOMBRE> en"


def test_dictionary_frequency_and_compounds(masking, tmp_path, monkeypatch):
    folder = tmp_path / "names"
    folder.mkdir()
    (folder / "ine_nombres.csv").write_text(
        "nombre,sexo,frecuencia,edad_media\nZóravia-Nuvix D'Orbil,X,100,30\nEztrix,X,99,31\n",
        encoding="utf-8",
    )
    (folder / "ine_apellidos.csv").write_text(
        "apellido,primer_apellido,segundo_apellido,ambos\n"
        "De Xevrix,320,190,10\nBralix,320,190,11\nPlumix,,500,\n", encoding="utf-8",
    )
    monkeypatch.setattr(masking, "files", lambda package: tmp_path)
    masking.name_dictionary.cache_clear()
    try:
        assert masking.name_dictionary() == {"zoravia", "nuvix", "orbil", "xevrix", "plumix"}
    finally:
        masking.name_dictionary.cache_clear()


def test_dictionary_source_and_independence():
    package = files("rastro.llm")
    source = package.joinpath("names", "SOURCE.txt").read_text(encoding="utf-8")
    assert "https://www.ine.es/" in source and "CC BY 4.0" in source
    for path in package.iterdir():
        if path.name.endswith(".py"):
            assert "faker" not in path.read_text(encoding="utf-8")
