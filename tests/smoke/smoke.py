"""Comprueba la CLI de Rastro y, opcionalmente, la instalación de su wheel."""

import argparse
import json
import locale
import subprocess
import sys
from pathlib import Path

INSTALLED_PACKAGE = """\
import json
import sysconfig
from importlib.metadata import version

import rastro

print(json.dumps([
    version(rastro.DIST_NAME), rastro.__version__, rastro.__file__,
    sysconfig.get_paths()["purelib"],
]))
"""


def parse_command(value: str) -> list[str]:
    message = "El prefijo debe ser un arreglo JSON de cadenas con un ejecutable."
    try:
        command = json.loads(value)
    except json.JSONDecodeError as exc:
        raise argparse.ArgumentTypeError(message) from exc
    if not isinstance(command, list) or not command or not all(
        isinstance(arg, str) for arg in command
    ) or not command[0]:
        raise argparse.ArgumentTypeError(message)
    return command


def run(command: list[str], cwd: Path) -> str:
    result = subprocess.run(command, cwd=cwd, capture_output=True, check=False)
    if result.returncode:
        try:
            detail = result.stderr.decode("utf-8")
        except UnicodeDecodeError:
            detail = result.stderr.decode(locale.getpreferredencoding(False), errors="replace")
        raise ValueError(f"El comando terminó con código {result.returncode}. {detail.strip()}")
    return result.stdout.decode("utf-8")


def check_version(output: str, expected: str) -> None:
    if output.strip() != f"rastro {expected}":
        raise ValueError(f"Se esperaba rastro {expected} y se obtuvo {output.strip()!r}.")


def check_migrations(output: str) -> None:
    data = json.loads(output)
    if data["summary"]["outcome"] != "warn":
        raise ValueError('Se esperaba summary.outcome igual a "warn".')
    if not any(
        column["column"] == "diagnostico_mascota" and column["status"] == "personal"
        for column in data["columns"]
    ):
        raise ValueError("La columna diagnostico_mascota debe clasificarse como personal.")


def check_report(output: str) -> None:
    if not output.strip():
        raise ValueError("El reporte está vacío.")


def check_code(output: str) -> None:
    findings = json.loads(output)["findings"]
    if not isinstance(findings, list) or not findings:
        raise ValueError("Se esperaba al menos un hallazgo.")


def check_installation(output: str, expected: str, forbid_root: Path | None) -> None:
    metadata_version, package_version, package_file, purelib = json.loads(output)
    if metadata_version != expected or package_version != expected:
        raise ValueError(
            f"Se esperaba {expected} en los metadatos y en el módulo. "
            f"Versiones obtenidas: {metadata_version} y {package_version}."
        )
    origin = Path(package_file).resolve()
    if not origin.is_relative_to(Path(purelib).resolve()):
        raise ValueError("El módulo rastro está fuera de purelib.")
    if forbid_root is not None and origin.is_relative_to(forbid_root.resolve()):
        raise ValueError("El módulo rastro está dentro de --forbid-root.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", required=True, type=Path)
    parser.add_argument("--expect-version", required=True)
    parser.add_argument("--python", type=Path)
    parser.add_argument("--rastro-cmd", type=parse_command, default=["rastro"])
    parser.add_argument("--forbid-root", type=Path)
    parser.add_argument("--code", action="store_true")
    args = parser.parse_args()

    rastro = args.rastro_cmd
    checks = [
        (
            "--version", [*rastro, "--version"],
            lambda output: check_version(output, args.expect_version),
        ),
        (
            "check-migrations",
            [*rastro, "check-migrations", "migrations/001_clinica.sql", "--no-config"],
            check_migrations,
        ),
        ("report -f md", [*rastro, "report", "scan.json", "-f", "md"], check_report),
        ("report -f html", [*rastro, "report", "scan.json", "-f", "html"], check_report),
    ]
    if args.code:
        checks.append(("scan-code", [*rastro, "scan-code", "code"], check_code))
    if args.python is not None:
        checks.append((
            "Instalación del wheel",
            [str(args.python.absolute()), "-I", "-c", INSTALLED_PACKAGE],
            lambda output: check_installation(output, args.expect_version, args.forbid_root),
        ))

    for label, command, validate in checks:
        try:
            validate(run(command, args.fixtures))
        except (OSError, ValueError, KeyError, TypeError) as exc:
            detail = " ".join(str(exc).splitlines()).strip()
            print(f"FALLO {label}: {detail}")
            return 1
        print(f"OK {label}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    raise SystemExit(main())
