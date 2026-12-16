"""Comprueba los archivos de la distribución de rastro-cl."""

import argparse
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zlib
from pathlib import Path
from zipfile import BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parents[2]
EXPECTED_DATA = {
    "src/rastro/code/recommendations.yml",
    "src/rastro/code/rules/javascript.yml",
    "src/rastro/code/rules/python.yml",
    "src/rastro/detection/rules/categories.yml",
    "src/rastro/detection/rules/context.yml",
    "src/rastro/detection/rules/names.yml",
    "src/rastro/llm/names/SOURCE.txt",
    "src/rastro/llm/names/ine_apellidos.csv",
    "src/rastro/llm/names/ine_nombres.csv",
    "src/rastro/llm/prices.yml",
    "src/rastro/report/templates/_code_section.html.j2",
    "src/rastro/report/templates/_code_styles.html.j2",
    "src/rastro/report/templates/_styles.html.j2",
    "src/rastro/report/templates/code_report.html.j2",
    "src/rastro/report/templates/report.html.j2",
    "src/rastro/risk/recommendations.yml",
    "src/rastro/risk/risk.yml",
}
SDIST_ROOT_FILES = {"LICENSE", "NOTICE", "README.md", "pyproject.toml", "PKG-INFO", ".gitignore"}
SDIST_EXCLUDED = {
    "tests",
    "eval",
    "docs",
    ".github",
    "CLAUDE.md",
    "AGENTS.md",
    "requirements",
    "docker",
}
LICENSE_FILES = {"LICENSE", "NOTICE", "src/rastro/llm/names/SOURCE.txt"}
VERSION = (
    r"(?:[0-9]+!)?[0-9]+(?:\.[0-9]+)*(?:(?:a|b|rc)[0-9]+)?"
    r"(?:\.post[0-9]+)?(?:\.dev[0-9]+)?(?:\+[a-z0-9]+(?:\.[a-z0-9]+)*)?"
)
WHEEL_NAME = re.compile(rf"rastro_cl-({VERSION})-py3-none-any\.whl")
SDIST_NAME = re.compile(rf"rastro_cl-({VERSION})\.tar\.gz")
WINDOWS_DEVICE = re.compile(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³]", re.I)


def _valid_archive_name(name: str) -> bool:
    # Validar también en Linux las rutas que se podrían extraer en Windows.
    return (
        name.isprintable()
        and not any(char in name for char in '\\:<>"|?*')
        and all(
            part
            and not part.endswith((".", " "))
            and not WINDOWS_DEVICE.fullmatch(part.split(".", 1)[0].rstrip())
            for part in name.split("/")
        )
    )


def _wheel_names(archive: ZipFile, label: str, errors: list[str]) -> set[str]:
    seen = set()
    names = set()
    for index, member in enumerate(archive.infolist(), 1):
        name = member.orig_filename
        path = name.removesuffix("/")
        if not _valid_archive_name(path):
            errors.append(f"{label}: ruta inválida en la entrada {index}.")
            continue
        if path in seen:
            errors.append(f"{label}: entrada duplicada {path}.")
        seen.add(path)
        names.add(name)
    return names


def _check_wheel(wheel: Path, version: str, package_files: set[str], errors: list[str]) -> None:
    expected = {name.removeprefix("src/") for name in package_files}
    expected.update(f"rastro_cl-{version}.dist-info/licenses/{name}" for name in LICENSE_FILES)
    try:
        with ZipFile(wheel) as archive:
            names = _wheel_names(archive, "Wheel", errors)
    except (BadZipFile, OSError, ValueError):
        errors.append("Wheel: no se pudo leer el archivo ZIP.")
        return
    errors.extend(f"Wheel: falta {name}." for name in sorted(expected - names))


def _check_sdist(
    archive: tarfile.TarFile, prefix: str, package_files: set[str], errors: list[str]
) -> None:
    files = set()
    seen = set()
    for index, member in enumerate(archive.getmembers(), 1):
        name = member.name
        if not _valid_archive_name(name):
            errors.append(f"Sdist: ruta inválida en la entrada {index}.")
            continue
        if name in seen:
            errors.append(f"Sdist: entrada duplicada {name}.")
            continue
        seen.add(name)
        if member.isdir() and name == prefix:
            continue
        root, _, relative = name.partition("/")
        if root != prefix or not relative:
            errors.append(f"Sdist: entrada fuera del directorio {prefix}: {name}.")
            continue
        in_package = relative.startswith("src/rastro/") and not any(
            part in SDIST_EXCLUDED or part.startswith(".env") for part in relative.split("/")[2:]
        )
        if member.isdir() and (in_package or relative in {"src", "src/rastro"}):
            continue
        if member.isfile() and (in_package or relative in SDIST_ROOT_FILES):
            files.add(relative)
        else:
            errors.append(f"Sdist: entrada no permitida {relative}.")

    expected = SDIST_ROOT_FILES | package_files
    errors.extend(f"Sdist: falta {name}." for name in sorted(expected - files))


def _compare_wheels(wheel: Path, rebuilt: Path, version: str, errors: list[str]) -> None:
    record = f"rastro_cl-{version}.dist-info/RECORD"
    try:
        with ZipFile(wheel) as original, ZipFile(rebuilt) as rebuilt_archive:
            original_names = _wheel_names(original, "Wheel", errors) - {record}
            rebuilt_names = _wheel_names(rebuilt_archive, "Wheel reconstruido", errors) - {record}
            for name in sorted(original_names - rebuilt_names):
                errors.append(f"Wheel reconstruido: falta {name}.")
            for name in sorted(rebuilt_names - original_names):
                errors.append(f"Wheel reconstruido: entrada adicional {name}.")
            for name in sorted(original_names & rebuilt_names):
                if original.read(name) != rebuilt_archive.read(name):
                    errors.append(f"Wheel reconstruido: difiere el contenido de {name}.")
    except (BadZipFile, OSError, RuntimeError, ValueError, zlib.error):
        errors.append("No se pudo comparar el contenido de los wheels.")


def _rebuild_wheel(archive: tarfile.TarFile, wheel: Path, version: str, errors: list[str]) -> None:
    with tempfile.TemporaryDirectory(prefix="rastro-check-dist-") as temp:
        work = Path(temp)
        # El sdist ya se validó. Copiar solo archivos regulares evita aplicar metadatos del tar.
        for member in archive.getmembers():
            if member.isfile():
                target = work / member.name
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.extractfile(member) as source, target.open("xb") as destination:
                    shutil.copyfileobj(source, destination)

        out = work / "wheel"
        command = [sys.executable, "-I", "-m", "build", "--wheel", "--no-isolation"]
        result = subprocess.run(
            [*command, "--outdir", str(out)],
            cwd=work / f"rastro_cl-{version}",
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        if result.returncode:
            errors.append(f"La reconstrucción del wheel falló con código {result.returncode}.")
            return
        rebuilt = out / wheel.name
        if list(out.glob("*.whl")) != [rebuilt]:
            errors.append(f"La reconstrucción debe generar un único wheel llamado {wheel.name}.")
            return
        _compare_wheels(wheel, rebuilt, version, errors)


def _check_dist(dist_dir: Path, rebuild: bool) -> list[str]:
    errors: list[str] = []
    try:
        files = [path for path in dist_dir.iterdir() if path.is_file()]
    except OSError:
        return ["No se pudo leer el directorio de distribución."]

    wheels = [path for path in files if path.name.endswith(".whl")]
    sdists = [path for path in files if path.name.endswith(".tar.gz")]
    if len(wheels) != 1:
        errors.append(f"Se esperaba un wheel y se encontraron {len(wheels)}.")
    if len(sdists) != 1:
        errors.append(f"Se esperaba un sdist y se encontraron {len(sdists)}.")
    if errors:
        return errors

    (wheel,) = wheels
    (sdist,) = sdists
    wheel_name = WHEEL_NAME.fullmatch(wheel.name)
    sdist_name = SDIST_NAME.fullmatch(sdist.name)
    if wheel_name is None:
        errors.append("Nombre de wheel inválido: se esperaba rastro_cl-<v>-py3-none-any.whl.")
    if sdist_name is None:
        errors.append("Nombre de sdist inválido: se esperaba rastro_cl-<v>.tar.gz.")
    if wheel_name is None or sdist_name is None:
        return errors

    version = wheel_name[1]
    if version != sdist_name[1]:
        errors.append(f"Versiones distintas: wheel {version}, sdist {sdist_name[1]}.")

    package_files = EXPECTED_DATA | {
        path.relative_to(ROOT).as_posix()
        for path in (ROOT / "src" / "rastro").rglob("*.py")
        if path.is_file()
    }
    _check_wheel(wheel, version, package_files, errors)
    try:
        with tarfile.open(sdist, "r:gz") as archive:
            _check_sdist(archive, f"rastro_cl-{sdist_name[1]}", package_files, errors)
            if rebuild and not errors:
                try:
                    _rebuild_wheel(archive, wheel, version, errors)
                except OSError:
                    errors.append("No se pudo extraer el sdist o ejecutar la reconstrucción.")
    except (tarfile.TarError, EOFError, OSError, ValueError, zlib.error):
        errors.append("Sdist: no se pudo leer el archivo TAR comprimido.")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "dist_dir", metavar="DIST_DIR", type=Path, help="directorio de distribución"
    )
    parser.add_argument(
        "--rebuild-from-sdist", action="store_true", help="reconstruye y compara el wheel"
    )
    args = parser.parse_args()
    errors = _check_dist(args.dist_dir, args.rebuild_from_sdist)
    for error in errors:
        print(error, file=sys.stderr)
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
