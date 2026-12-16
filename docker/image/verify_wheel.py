"""Verifica el único wheel antes de imprimir su ruta para pip."""

import argparse
import hashlib
import os
import re
import sys
from pathlib import Path


def verified_name(directory: Path) -> str:
    wheels = [path for path in directory.iterdir() if path.suffix == ".whl" and path.is_file()]
    if len(wheels) != 1:
        raise ValueError(f"Se esperaba un wheel y se encontraron {len(wheels)}.")
    wheel = wheels[0]
    sums = directory / "SHA256SUMS"
    if not sums.is_file():
        raise ValueError("Falta SHA256SUMS.")
    hashes = []
    for line in sums.read_text(encoding="utf-8").splitlines():
        match = re.fullmatch(r"([0-9a-fA-F]{64}) [ *](.+)", line)
        if match and Path(match[2]).name == wheel.name:
            hashes.append(match[1].lower())
    if len(hashes) != 1:
        raise ValueError("Se esperaba una línea para el wheel en SHA256SUMS.")
    with wheel.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != hashes[0]:
            raise ValueError("El SHA-256 del wheel no coincide con SHA256SUMS.")
    return wheel.name


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dist_dir", metavar="DIST_DIR")
    args = parser.parse_args()
    try:
        name = verified_name(Path(args.dist_dir))
    except (OSError, UnicodeError):
        print("No se pudieron leer los archivos de distribución.", file=sys.stderr)
        return 1
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    print(os.path.join(args.dist_dir, name))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main())
