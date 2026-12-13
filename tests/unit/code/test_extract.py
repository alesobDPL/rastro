import ast
import inspect
import random

import pytest

from rastro.code import extract
from rastro.code.extract import ExtractedArg, ExtractedName, extract_arg, extract_message
from rastro.code.models import Language

PY = Language.PYTHON
JS = Language.JAVASCRIPT
TS = Language.TYPESCRIPT


def result(names, whole_object=None):
    return ExtractedArg(tuple(ExtractedName(*pair) for pair in names), whole_object)


def assert_private(extracted):
    if extracted is None:
        return
    identifiers = [name for pair in extracted.names for name in (pair.name, pair.context) if name]
    if extracted.whole_object is not None:
        identifiers.extend(extracted.whole_object.split("."))
    for name in identifiers:
        assert len(name) <= 64
        assert not name[0].isdigit()
        assert not name.startswith("-")
        assert name.replace("$", "_").replace("-", "_").isidentifier()
        assert all(canary not in name for canary in ("CANARIO", "12.345.678", "123456785"))


@pytest.mark.parametrize(
    "language, text, expected",
    [
        (PY, "rut", result([("rut", None)], "rut")),
        (PY, "email_cliente", result([("email_cliente", None)], "email_cliente")),
        (PY, "cliente.rut", result([("rut", "cliente")])),
        (PY, "self.user.email", result([("email", "user")])),
        (PY, 'data["rut"]', result([("rut", "data")])),
        (
            PY,
            '{"rut": x, "email": y}',
            result([("rut", None), ("x", None), ("email", None), ("y", None)]),
        ),
        (PY, "rut=r", result([("rut", None), ("r", None)])),
        (PY, 'f"cliente {cliente.email} ok"', result([("email", "cliente")])),
        (PY, '"enviando correo a %s" % cliente.email', result([("email", "cliente")])),
        (PY, '"{}".format(paciente.diagnostico)', result([("diagnostico", "paciente")])),
        (PY, '"enviando correo"', result([])),
        (PY, "str(cliente.rut)", result([("rut", "cliente")])),
        (PY, "**datos", result([("datos", None)])),
        (PY, "request.json", result([("json", "request")], "request.json")),
        (PY, '"CANARIO-7f3a"', result([])),
        (JS, "user?.email", result([("email", "user")])),
        (JS, "req.body.email", result([("email", "body")])),
        (JS, "`hola ${user.email}`", result([("email", "user")])),
        (JS, "{ email }", result([("email", None)])),
        (JS, "{ email: u.correo }", result([("email", None), ("correo", "u")])),
        (TS, "req.body", result([("body", "req")], "req.body")),
        (JS, "'email enviado' // CANARIO-7f3a", result([])),
    ],
)
def test_extract_arg_table(language, text, expected):
    extracted = extract_arg(text, language)
    assert extracted == expected
    assert_private(extracted)


@pytest.mark.parametrize(
    "language, form, message, expected",
    [
        (JS, "arg", "cliente.email", result([("email", "cliente")])),
        (PY, "key_arg", "$K|cliente.email", result([("email", "cliente")])),
        (PY, "key_arg", "|cliente.email", result([("email", "cliente")])),
        (PY, "key_arg", "rut|r", result([("rut", None), ("r", None)])),
        (PY, "key_arg", "rut|cliente.rut", result([("rut", None), ("rut", "cliente")])),
        (PY, "key_arg", "flags|a | b", result([("flags", None), ("a", None), ("b", None)])),
        (PY, "key_arg", "$K|a | b", result([("a", None), ("b", None)])),
        (PY, "key_arg", '$K|"x|y"', None),
        (PY, "key_arg", "no valido|x", None),
        (PY, "key_arg", "sin_separador", None),
        (PY, "key_arg", "$K|cliente.teléfono", result([("teléfono", "cliente")])),
        (PY, "key_arg", "año_nacimiento|x", result([("año_nacimiento", None), ("x", None)])),
        (
            PY,
            "key_arg",
            '$K|{\r\n    "rut": r,\r\n    "email": e,\r\n}',
            result([("rut", None), ("r", None), ("email", None), ("e", None)]),
        ),
        (PY, "key_arg", '$K|"' + 600 * "a" + '" + cliente.email', result([("email", "cliente")])),
        (PY, "key_arg", '$K|"' + 2100 * "a" + '" + cliente.email', None),
        (
            JS,
            "arg",
            "{ email: u.correo, ...rest }",
            result([("email", None), ("correo", "u"), ("rest", None)]),
        ),
        (JS, "arg", "`hola\r\n${user.email}\r\nfin`", result([("email", "user")])),
        (PY, "key_arg", '$K|"12.345.678-5"', None),
        (PY, "key_arg", 'rut|"12.345.678-5"', result([("rut", None)])),
        (PY, "key_arg", "$K|123456785", None),
    ],
)
def test_extract_message_table(language, form, message, expected):
    extracted = extract_message(message, form, language)
    assert extracted == expected
    assert_private(extracted)


@pytest.mark.parametrize(
    "language, text, expected",
    [
        (PY, " \trequest.POST\r\n", result([("POST", "request")], "request.POST")),
        (PY, "request . form", result([("form", "request")])),
        (PY, "a.b(x, **datos)", result([("x", None), ("datos", None)])),
        (JS, "user.method?.(u.email)", result([("email", "u")])),
        (TS, 'user?.["email"]', result([("email", "user")])),
        (PY, 'self.data["home-email"]', result([("home-email", "data")])),
        (PY, f"{65 * 'x'}.rut", result([("rut", None)])),
        (PY, f"cliente.{65 * 'x'}", result([])),
        (PY, 64 * "x", result([(64 * "x", None)], 64 * "x")),
        (JS, "$teléfono", result([("$teléfono", None)], "$teléfono")),
        (PY, "teléfono_an\u0303o", result([("teléfono_an\u0303o", None)], "teléfono_an\u0303o")),
        (PY, 'data["12.345.678-5"] + data["-email"] + data["private email"]', result([])),
        (
            PY,
            '{"-email": 123456785, "email": True, "n": None}',
            result([("email", None), ("n", None)]),
        ),
        (JS, "null | 0xabc | 1e-10 | 123_456n | 1.2e+10 | .7 | false", result([])),
        (PY, 'r"CANARIO-7f3a" b"CANARIO-7f3a" """CANARIO-7f3a\r\n""" # CANARIO', result([])),
        (PY, 'x + "CANARIO-7f3a', result([("x", None)])),
        (JS, "/* CANARIO-7f3a\r\n*/ x // CANARIO-7f3a", result([("x", None)])),
        (JS, "x + /* CANARIO-7f3a", result([("x", None)])),
        (JS, r"/CANARIO-7f3a[\/]/gi", result([])),
        (JS, r"x + /CANARIO-7f3a/gi", result([("x", None)])),
        (PY, "x // y", result([("x", None), ("y", None)])),
        (PY, "{True: x, 'None': y}", result([("x", None), ("None", None), ("y", None)])),
        (PY, r'f"\N{LATIN SMALL LETTER A} {cliente.email}"', result([("email", "cliente")])),
        (PY, r'rf"\{cliente.email}"', result([("email", "cliente")])),
        (
            PY,
            'f"{{CANARIO}} {cliente.email!r:CANARIO{width}}"',
            result([("email", "cliente"), ("width", None)]),
        ),
        (PY, 'f"{cliente.email', result([("email", "cliente")])),
        (JS, r"`\${CANARIO} ${`CANARIO ${u.email}`} CANARIO`", result([("email", "u")])),
        (
            JS,
            "`CANARIO ${{email: u.correo}.email} CANARIO`",
            result([("email", None), ("correo", "u")]),
        ),
        (PY, 'x + "CANARIO-7f3a" : y', result([("x", None), ("y", None)])),
    ],
)
def test_extract_arg_boundaries(language, text, expected):
    extracted = extract_arg(text, language)
    assert extracted == expected
    assert_private(extracted)


@pytest.mark.parametrize("name, valid", [
    ("rut-12345678-5", False),
    ("id_123456", False),
    ("user_id", True),
    ("rut", True),
    ("phone2", True),
    ("a1234", True),
])
def test_valid_name_limits_consecutive_digits(name, valid):
    assert extract._valid_name(name) is valid


def test_extract_message_drops_key_with_long_digit_run():
    assert extract_message('data["rut-12345678-5"] + user_id', "arg", PY) == result([
        ("user_id", None),
    ])


@pytest.mark.parametrize("key", ["x" * 65, "-rut", "12rut", "rut ", " rut"])
def test_extract_message_rejects_invalid_key(key):
    assert extract_message(f"{key}|x", "key_arg", PY) is None


@pytest.mark.parametrize("key", ["x" * 64, "rut-cliente", "$rut"])
def test_extract_message_accepts_identifier_keys(key):
    assert extract_message(f"{key}|x", "key_arg", PY) == result([(key, None), ("x", None)])


def test_extract_message_caps_raw_text_before_normalizing_crlf():
    message = "\r\n" * 1023 + "id|x"
    assert extract_message(message, "arg", PY) == result([("id", None)], "id")


def test_extractors_handle_deep_interpolation_without_recursion():
    assert extract_arg("`${" * 600 + "user.email" + "}`" * 600, JS) == result([("email", "user")])


def test_extractors_handle_500_malformed_strings():
    rng = random.Random(50)
    alphabet = "azúñ漢0-_$ 9\r\n\t\x00\ud800\"'`\\{}[]().,:=*%?!/#|&+<>;"
    for index in range(500):
        language = (PY, JS, TS)[index % 3]
        text = "".join(rng.choices(alphabet, k=rng.randrange(2049)))
        extract_arg(text, language)
        extract_message(text, "arg", language)
        extract_message(text, "key_arg", language)
        extract_message(f"$K|{text}", "key_arg", language)


def test_extractor_does_not_use_caches_side_effects_or_code_evaluation():
    tree = ast.parse(inspect.getsource(extract))
    forbidden = {
        "lru_cache",
        "cache",
        "logging",
        "print",
        "eval",
        "exec",
        "literal_eval",
        "__import__",
        "import_module",
    }
    for node in ast.walk(tree):
        assert not isinstance(node, ast.Global)
        if isinstance(node, ast.Name):
            assert node.id not in forbidden
        if isinstance(node, ast.Attribute):
            assert node.attr not in forbidden
        if isinstance(node, ast.alias):
            assert node.name not in forbidden
