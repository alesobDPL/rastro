import json
import random
import re

import pytest

from rastro.llm import masking

_MARKER = re.compile(r"<(?:URL|EMAIL|TARJETA|RUT|TELEFONO|PATENTE|NOMBRE|CODIGO)>")
_ESCAPE = re.compile(r"\\[nrtbf]")
_LETTERS = re.compile(r"[^\W\d_]+")
_FORMS = (str.lower, str.upper, str.capitalize)
_CONTROLS = {"n": "\n", "r": "\r", "t": "\t", "b": "\b", "f": "\f"}


def _leaks(words: list[str], control: str) -> list[tuple[str, str]]:
    dictionary = masking.name_dictionary()
    leaks = []
    for word in words:
        for form in _FORMS:
            value = json.dumps(f"ok{control}{form(word)}", ensure_ascii=False)
            output = masking.semantic_mask(value)
            visible = _ESCAPE.sub(" ", _MARKER.sub(" ", output))
            if any(masking._fold(seq) in dictionary for seq in _LETTERS.findall(visible)):
                leaks.append((value, output))
    return leaks


def test_names_next_to_json_escapes_are_masked():
    value = json.dumps({"obs": "visita ok\nperez llamo\tsoto no estaba"})
    output = masking.semantic_mask(value)
    assert "perez" not in output and "soto" not in output
    assert r"ok\n<NOMBRE>" in output and r"llamo\t<NOMBRE>" in output
    assert masking.semantic_mask(output) == output


def test_whole_dictionary_after_newline_escape():
    leaks = _leaks(sorted(masking.name_dictionary()), "\n")
    assert not leaks, (len(leaks), leaks[:10])


@pytest.mark.parametrize("letter", ["t", "r", "b", "f"])
def test_dictionary_sample_after_other_escapes(letter):
    words = random.Random(105).sample(sorted(masking.name_dictionary()), 600)
    leaks = _leaks(words, _CONTROLS[letter])
    assert not leaks, (len(leaks), leaks[:10])


@pytest.fixture
def simulated_dictionary(monkeypatch):
    words = frozenset({"zoravia", "qvz", "nqorin", "qorin"})
    monkeypatch.setattr(masking, "name_dictionary", lambda: words)


@pytest.mark.usefixtures("simulated_dictionary")
@pytest.mark.parametrize("letter", list(_CONTROLS))
def test_escape_letter_is_kept_and_rest_is_masked(letter):
    value = rf"ok\{letter}zoravia"
    assert masking.semantic_mask(value) == rf"ok\{letter}<NOMBRE>"


@pytest.mark.usefixtures("simulated_dictionary")
@pytest.mark.parametrize(("value", "expected"), [
    # Tramos camelCase sin la letra del escape.
    (r"ok\nzoraviaQvz", r"ok\n<NOMBRE><NOMBRE>"),
    (r"ok\nzoraviaTulm", r"ok\n<NOMBRE>Tulm"),
    # La secuencia entera ya es un nombre: se enmascara entera.
    (r"ok\nqorin", "ok\\<NOMBRE>"),
    # Barra que no viene de JSON.
    (r"C:\datos\tzoravia", r"C:\datos\t<NOMBRE>"),
    # Solo tras la barra y solo con letra de escape.
    ("nzoravia", "nzoravia"),
    (r"ok\xzoravia", r"ok\xzoravia"),
])
def test_escape_rule_bounds(value, expected):
    assert masking.semantic_mask(value) == expected


@pytest.mark.parametrize("value", [
    json.dumps("linea uno\nlinea dos"), r"linea uno\nlinea dos", json.dumps("a\tb"), r"a\tb",
])
def test_escapes_without_names_are_unchanged(value):
    assert masking.semantic_mask(value) == value


@pytest.mark.parametrize(("value", "expected"), [
    ("ZoraiditaSoto Perez", "<NOMBRE> <NOMBRE>"),
    ("ZarvexSoto Limitada", "<NOMBRE> <NOMBRE>"),
    ("ZarvexSoto SPA", "<NOMBRE> SPA"),
    ("QorinPerez, Zarvex Perez", "<NOMBRE>, <NOMBRE> <NOMBRE>"),
    ("ZoraiditaSoto de la Zarvex Perez", "<NOMBRE> de la <NOMBRE> <NOMBRE>"),
    ("Ok. ZoraiditaSoto Perez", "Ok. <NOMBRE> <NOMBRE>"),
])
def test_propagation_over_partly_masked_token(value, expected):
    assert masking.semantic_mask(value) == expected
    assert masking.semantic_mask(expected) == expected


def test_opaque_token_stays_as_code_before_a_name():
    assert masking.semantic_mask("AbcdEFGHijkl Perez") == "<CODIGO> <NOMBRE>"
