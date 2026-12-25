import random
import re
import unicodedata

import pytest

from rastro.llm import masking

_SEPARATORS = (",", ";", ".", "_", "/", "|", ":", "=", "+", "&", "(", '"')
_LETTERS = re.compile(r"[^\W\d_]+")
_MARKER = re.compile(r"<(?:URL|EMAIL|TARJETA|RUT|TELEFONO|PATENTE|NOMBRE|CODIGO)>")


def _escapes(output: str) -> list[str]:
    words = masking.name_dictionary()
    without_markers = _MARKER.sub(" ", output)
    return [seq for seq in _LETTERS.findall(without_markers) if masking._fold(seq) in words]


@pytest.mark.parametrize(("value", "expected"), [
    ("Quezada,Xiomara", "<NOMBRE>,<NOMBRE>"),
    ("soto,pedro", "<NOMBRE>,<NOMBRE>"),
    ("pedro_soto", "<NOMBRE>_<NOMBRE>"),
    ("pedro.soto", "<NOMBRE>.<NOMBRE>"),
    ("PedroSoto", "<NOMBRE><NOMBRE>"),
    ("Pedro/Maria", "<NOMBRE>/<NOMBRE>"),
    ("Soto;Pedro;Santiago", "<NOMBRE>;<NOMBRE>;<NOMBRE>"),
    ("<b>Pedro</b>", "<b><NOMBRE></b>"),
    ("nombre=Pedro", "<NOMBRE>=<NOMBRE>"),
    ("IDPedro", "ID<NOMBRE>"),
    ("sk-abcdEFGHijkl", "<CODIGO>"),
])
def test_separators_and_opaque_examples(value, expected):
    assert masking.semantic_mask(value) == expected


@pytest.mark.parametrize("value", [
    "ACTIVO/INACTIVO", "fecha_ingreso", "pago_pendiente", "otorrinolaringologia",
    "electroencefalografista", "WhatsApp", "JavaScript", "estadoPago", "x" * 300,
])
def test_ordinary_tokens_are_not_marked(value):
    assert masking.semantic_mask(value) == value


def test_long_run_of_x_is_cut_and_not_marked():
    assert masking.semantic_mask("x" * 1000) == "x" * 300


def test_compact_json_hides_names():
    output = masking.semantic_mask('{"nombre":"Xiomara","apellido":"Quezada"}')
    assert "Xiomara" not in output and "Quezada" not in output
    assert output.startswith('{"<NOMBRE>":"<NOMBRE>"')


def test_existing_markers_are_not_wrapped_again():
    for value in ("<NOMBRE>", "<NOMBRE>,<NOMBRE>", "<b><NOMBRE></b>", "<CODIGO> <URL>"):
        assert masking.semantic_mask(value) == value


def test_names_x_separators_x_forms_have_no_escapes():
    words = sorted(w for w in masking.name_dictionary() if w.isalpha() and 3 <= len(w) <= 12)
    chosen = random.Random(2026).sample(words, 1000)
    pairs = list(zip(chosen[::2], chosen[1::2], strict=True))
    assert len({word for pair in pairs for word in pair}) >= 500
    forms = (str.lower, str.upper, str.capitalize)
    leaks = []
    for first, second in pairs:
        for separator in _SEPARATORS:
            for form in forms:
                value = f"{form(first)}{separator}{form(second)}"
                found = _escapes(masking.semantic_mask(value))
                if found:
                    leaks.append((value, found))
    assert not leaks, leaks[:5]


def test_whole_dictionary_with_one_separator():
    words = sorted(masking.name_dictionary())
    leaks = []
    for word in words:
        value = f"{word},{word}"
        found = _escapes(masking.semantic_mask(value))
        if found:
            leaks.append((value, found))
    assert not leaks, leaks[:5]


def test_decomposed_name_next_to_separator():
    nfd = unicodedata.normalize("NFD", "José")
    assert nfd != "José"
    assert masking.semantic_mask(f"{nfd};Pedro") == "<NOMBRE>;<NOMBRE>"
    assert masking.semantic_mask(f"pedro_{nfd}") == "<NOMBRE>_<NOMBRE>"


@pytest.mark.parametrize("prefix", [
    "sk-", "sk_", "pk_", "rk_", "ghp_", "gho_", "ghs_", "ghu_", "github_pat_", "glpat-",
    "xoxa-", "xoxb-", "xoxp-", "xoxr-", "xoxs-", "hf_", "npm_", "AKIA", "ASIA", "AIza",
    "eyJ", "SG.",
])
def test_credential_prefix_with_enough_length(prefix):
    tail = "q" * (12 - len(prefix))
    assert masking.semantic_mask(prefix + tail) == "<CODIGO>"
    assert masking.semantic_mask(f"id={prefix}{tail}") == "<CODIGO>"
    if prefix not in ("AKIA", "ASIA"):  # estos dos ya caen por la mezcla anómala de mayúsculas
        assert masking.semantic_mask(prefix + tail[:-1]) != "<CODIGO>"


def test_credential_prefix_needs_boundary_and_case():
    assert masking.semantic_mask("task-management-system") == "task-management-system"
    assert masking.semantic_mask("SK-abcdefghijkl") != "<CODIGO>"
    assert masking.semantic_mask("xsk-abcdefghijkl") != "<CODIGO>"
    assert masking.semantic_mask("tarea:sk-abcdefghijkl") == "<CODIGO>"


@pytest.mark.parametrize("value", ["abcdEFGHijkl", "kJhGfDsa", "xYzWvUtS_data"])
def test_anomalous_case_mix_is_marked(value):
    assert masking.semantic_mask(value) == "<CODIGO>"


@pytest.mark.parametrize("value", [
    "WhatsApp", "JavaScript", "estadoPago", "ESTADOPAGO", "Estadopago", "estadopago",
    "kJhGfDs", "IDEmpleado",
])
def test_normal_case_forms_are_not_marked(value):
    assert masking.semantic_mask(value) != "<CODIGO>"


def test_long_consonant_sequence_is_marked():
    assert masking.semantic_mask("xkqjzwvbnmtrplkdsg") == "<CODIGO>"
    assert masking.semantic_mask("ref:xkqjzwvbnmtrplkdsg") == "<CODIGO>"
    assert masking.semantic_mask("xkqjzwvbnmtrplk") != "<CODIGO>"
    assert masking.semantic_mask("xxxxxxxxxxxxxxxxxxxx") == "xxxxxxxxxxxxxxxxxxxx"
    assert masking.semantic_mask("otorrinolaringologia") == "otorrinolaringologia"
    assert masking.semantic_mask("electroencefalografista") == "electroencefalografista"


def test_remaining_digits_still_become_hashes():
    assert masking.semantic_mask("pedro_2") == "<NOMBRE>_#"
    assert masking.semantic_mask("fecha_2") == "fecha_#"
    # Lo que ya daba <CODIGO> (8 caracteres o más con dígitos) no cambia.
    assert masking.semantic_mask("pedro_soto_2") == "<CODIGO>"


def test_truncation_does_not_split_consecutive_markers():
    value = ",".join(["pedro", "soto"] * 200)
    output = masking.semantic_mask(value)
    assert len(output) <= 300
    assert output.count("<") == output.count(">")
    assert not re.search(r"<[A-Z]*$", output)
    for length in range(280, 301):
        output = masking.semantic_mask("x" * (length - 8) + ",pedro" * 20)
        assert len(output) <= 300
        assert output.count("<") == output.count(">")
        assert not re.search(r"<[A-Z]*$", output)


def test_output_never_exceeds_limit():
    for value in ("pedro_soto" * 200, "Pedro,Soto;" * 100, "sk-" + "a" * 2000, "X" * 5000):
        assert len(masking.semantic_mask(value)) <= 300


def test_idempotent_on_separators():
    for value in ("Quezada,Xiomara", "pedro_soto", "PedroSoto", "<b>Pedro</b>", "sk-abcdEFGHijkl",
                  "nombre=Pedro"):
        masked = masking.semantic_mask(value)
        assert masking.semantic_mask(masked) == masked
