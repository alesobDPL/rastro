import traceback
from datetime import date
from pathlib import Path

import pytest

SENTINEL = "contenido-centinela-privado"
INVALID_TAG_CONFIGS = {
    "invalid-bool-version": f"version: !!bool {SENTINEL}".encode(),
    "invalid-bool-key": f"!!bool {SENTINEL}: 1".encode(),
    "invalid-bool-nested": (
        "version: 1\nnot_personal:\n"
        f"  - schema: !!bool {SENTINEL}\n"
        "    table: moldes\n    reason: Nombres de piezas\n"
    ).encode(),
    "invalid-timestamp-version": f"version: !!timestamp {SENTINEL}".encode(),
    "invalid-timestamp-extra": f"version: 1\nextra: !!timestamp {SENTINEL}".encode(),
}
ALIAS_BOMB = (
    f"version: 1\na0: &a0 [{{reason: {SENTINEL}}}]\n"
    + "".join(f"a{i}: &a{i} [*a{i - 1}, *a{i - 1}]\n" for i in range(1, 30))
).encode()
VALID = """\
version: 1
not_personal:
  - schema: taller
    table: prototipos
    column: nombre
    reason: Identifica el prototipo
    marked_at: 2026-11-30
  - schema: taller
    table: moldes
    reason: Nombres de piezas
  - schema: taller
    table: prototipos
    column: nombre
    reason: Motivo repetido
"""


def test_load_config(tmp_path):
    from rastro.config import load_config

    path = tmp_path / "rastro.yml"
    path.write_bytes(VALID.encode())
    loaded = load_config(path)
    column, table, _ = loaded.config.not_personal
    assert (column.schema_name, column.column, column.marked_at) == (
        "taller", "nombre", date(2026, 11, 30),
    )
    assert table.column is None
    assert loaded.file_name == "rastro.yml"
    assert loaded.duplicates == [3]
    path.write_bytes(VALID.encode() + b" ")
    assert load_config(path).sha256 != loaded.sha256


def test_example():
    from rastro.config import load_config

    assert load_config(Path("rastro.example.yml")).config.version == 1


@pytest.mark.parametrize(("content", "message"), [
    (f"!!python/object:builtins.object {{reason: {SENTINEL}}}".encode(), "el YAML no es válido."),
    (ALIAS_BOMB, "el YAML no admite alias."),
    (b" " * (1024 * 1024), "el archivo supera 1 MiB."),
    (b"\xff", "el archivo debe estar en UTF-8."),
    (b"version: 2", "version debe ser 1."),
    (b"{}", "version debe ser 1."),
    (b"version: true", "version debe ser 1."),
    (b"version: 1\nunknown: true", "la configuración no es válida."),
    *[
        (
            b"version: 1\nnot_personal:\n- schema: taller\n  table: moldes\n  reason: '"
            + reason + b"'",
            "la entrada 1 de not_personal tiene un motivo vacío o de más de 200 caracteres.",
        )
        for reason in (b"x" * 201, b"   ", b"")
    ],
    (None, "no se pudo leer el archivo."),
    ("directory", "no se pudo leer el archivo."),
    *((content, "el YAML no es válido.") for content in INVALID_TAG_CONFIGS.values()),
], ids=[
    "python-tag", "alias-bomb", "oversized", "invalid-utf8", "unsupported-version",
    "missing-version", "boolean-version", "unknown-key", "long-reason", "blank-reason",
    "empty-reason", "missing-file", "directory",
    *INVALID_TAG_CONFIGS,
])
def test_hostile_config(tmp_path, content, message):
    from rastro.config import ConfigError, load_config

    path = tmp_path / SENTINEL
    if content == "directory":
        path.mkdir()
    elif content is not None:
        path.write_bytes(content + b"\n# " + SENTINEL.encode())
    with pytest.raises(ConfigError) as caught:
        load_config(path)
    assert str(caught.value) == f"rastro.yml: {message}"
    assert SENTINEL not in str(caught.value)
    assert SENTINEL not in repr(caught.value)


@pytest.mark.parametrize("content", INVALID_TAG_CONFIGS.values(), ids=list(INVALID_TAG_CONFIGS))
def test_invalid_tag_hides_traceback_context(tmp_path, content):
    from rastro.config import ConfigError, load_config

    path = tmp_path / "opciones.yml"
    path.write_bytes(content)

    with pytest.raises(ConfigError) as caught:
        load_config(path)

    assert caught.value.__suppress_context__
    assert caught.value.__cause__ is None
    formatted = "".join(traceback.format_exception(caught.value))
    assert SENTINEL not in formatted
    assert SENTINEL.lower() not in formatted
    assert str(path) not in formatted


def test_alias_keeps_specific_error(tmp_path):
    from rastro.config import ConfigError, load_config

    path = tmp_path / "rastro.yml"
    path.write_text("version: 1\nextra: &data [1]\nalias: *data\n", encoding="utf-8")

    with pytest.raises(ConfigError) as caught:
        load_config(path)

    assert str(caught.value) == "rastro.yml: el YAML no admite alias."
