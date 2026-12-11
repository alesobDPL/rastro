import json

import pytest
from typer.testing import CliRunner

from rastro.cli import app


def write_comments(path, size, prefix):
    path.parent.mkdir(parents=True, exist_ok=True)
    line = prefix.ljust(99, b" ") + b"\n"
    lines, remainder = divmod(size, len(line))
    tail = line[:remainder - 1] + b"\n" if remainder else b""
    path.write_bytes(line * lines + tail)


@pytest.mark.semgrep
def test_cli_counts_only_large_supported_files(tmp_path, semgrep_bin):
    root = tmp_path / "proyecto"
    root.mkdir()
    (root / "small.js").write_bytes(b"console.log(user.email);\n")
    for name, size, prefix in (
        ("limit.js", 1_000_000, b"//"),
        ("big.js", 1_000_001, b"//"),
        ("big.ts", 1_200_000, b"//"),
        ("big.txt", 1_200_000, b"#"),
        ("dist/big.js", 1_200_000, b"//"),
        ("excl/big.py", 1_200_000, b"#"),
    ):
        write_comments(root / name, size, prefix)

    result = CliRunner().invoke(app, ["scan-code", str(root), "--exclude", "excl"])
    if result.exit_code != 0:
        pytest.fail(f"Código de salida {result.exit_code}, se esperaba 0.", pytrace=False)
    try:
        summary = json.loads(result.stdout)["summary"]
        scanned = summary["files_scanned"]
        skipped = summary["files_skipped"]["too_large"]
    except (ValueError, TypeError, KeyError):
        pytest.fail("El JSON no contiene los conteos esperados.", pytrace=False)
    if type(scanned) is not int or type(skipped) is not int:
        pytest.fail("El JSON no contiene conteos enteros.", pytrace=False)
    if (scanned, skipped) != (2, 2):
        pytest.fail(
            f"Escaneados {scanned} y omitidos {skipped}, se esperaban 2 y 2.", pytrace=False,
        )
    lines = result.stderr.splitlines()
    if len(lines) != 2:
        pytest.fail(f"El resumen tiene {len(lines)} líneas, se esperaban 2.", pytrace=False)
    if lines[1] != "Omitidos 2 archivos por superar 1 MB: no se analizaron.":
        pytest.fail("La segunda línea no informa los 2 archivos omitidos.", pytrace=False)
