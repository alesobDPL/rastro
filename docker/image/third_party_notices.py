"""Genera o comprueba los avisos de licencia de la instalación."""

import argparse
import csv
import io
import re
import sys
import sysconfig
from importlib import metadata
from pathlib import Path, PureWindowsPath

MARK = "#### rastro-notices: "
LICENSE_PREFIXES = ("LICENSE", "LICENCE", "COPYING", "NOTICE")


def inventory(paths):
    if paths is None:
        installed = metadata.distributions()
        locations = sysconfig.get_paths()
        paths = [Path(locations[key]) for key in ("purelib", "platlib")]
    else:
        installed = metadata.distributions(path=paths)

    distributions = {}
    for dist in installed:
        name = re.sub(r"[-_.]+", "-", dist.metadata["Name"]).lower()
        distributions.setdefault(name, dist)

    libraries = {}
    for root in dict.fromkeys(paths):
        for path in root.glob("*.libs/*"):
            name = path.name.lower()
            is_library = ".so." in name or name.endswith((".so", ".dll", ".dylib", ".pyd"))
            if is_library and path.is_file():
                libraries.setdefault(path.relative_to(root).as_posix(), path)
    return dict(sorted(distributions.items())), dict(sorted(libraries.items()))


def library_owners(distributions, libraries):
    owners = {}
    for dist in distributions.values():
        record = dist.read_text("RECORD") or ""
        for row in csv.reader(io.StringIO(record)):
            if row and row[0] in libraries:
                name = row[0]
                if Path(dist.locate_file(name)).resolve() == libraries[name].resolve():
                    owners.setdefault(name, f"{dist.metadata['Name']} {dist.version}")
    return owners


def license_label(fields):
    if expression := fields.get("License-Expression"):
        return expression.strip()
    for line in fields.get("License", "").splitlines():
        if line.strip():
            return line.strip()
    labels = [item for item in fields.get_all("Classifier", []) if item.startswith("License ::")]
    return "; ".join(labels) or "desconocida"


def own_texts(dist, fields):
    # PathDistribution conserva el directorio real incluso si la distribución carece de RECORD.
    info = dist._path
    declared = set()
    for name in fields.get_all("License-File", []):
        relative = PureWindowsPath(name)
        if relative.anchor or ".." in relative.parts:
            continue
        for parent in (info / "licenses", info):
            path = parent.joinpath(*relative.parts)
            if path.is_file():
                declared.add(path)
                break
    paths = declared or {
        path
        for path in (*info.glob("*"), *(info / "licenses").rglob("*"))
        if path.name.upper().startswith(LICENSE_PREFIXES) and path.is_file()
    }
    sections = []
    for path in sorted(paths):
        body = path.read_text(encoding="utf-8", errors="replace")
        if body.strip():
            sections.append(f"{MARK}text {path.relative_to(info).as_posix()}\n{body}")
    return sections


def supplement(licenses, relative, label, errors):
    message = f"Falta texto de licencia: {label} (añade {relative})"
    if licenses is None or not (licenses / relative).is_file():
        errors.append(message)
        return []
    source = (licenses / relative).read_text(encoding="utf-8", errors="replace")
    origin, _, rest = source.partition("\n")
    blank, _, body = rest.partition("\n")
    valid_origin = re.fullmatch(r"Origen: https://[^/\s]+(?:/\S*)?", origin)
    if not valid_origin or blank.strip() or not body.strip():
        errors.append(f"{message} — complemento inválido: se requiere origen HTTPS y texto.")
        return []
    return [origin, f"{MARK}text {relative}\n{body}"]


def generate(distributions, libraries, licenses):
    errors = []
    blocks = []
    for name, dist in distributions.items():
        fields = dist.metadata
        version = dist.version
        label = f"distribución {fields['Name']} {version}"
        sections = own_texts(dist, fields) or supplement(
            licenses, f"dists/{name}.txt", label, errors
        )
        blocks.append(
            "\n".join(
                [
                    f"{MARK}distribution {name} {version}",
                    f"Nombre: {fields['Name']}",
                    f"Versión: {version}",
                    f"Licencia: {license_label(fields)}",
                    f"Fuente: https://pypi.org/project/{name}/{version}/#files",
                    *sections,
                ]
            )
        )

    owners = library_owners(distributions, libraries)
    for name, path in libraries.items():
        base = re.split(r"[-.]", path.name, maxsplit=1)[0]
        relative = f"{path.parent.name}/{base}.txt"
        sections = supplement(licenses, relative, f"biblioteca {name}", errors)
        blocks.append(
            "\n".join(
                [
                    f"{MARK}library {name}",
                    f"Distribución: {owners.get(name, 'desconocida')}",
                    *sections,
                ]
            )
        )
    if blocks and not errors:
        print("\n\n".join(blocks))
    return errors


def check(file, distributions, libraries):
    expected = {
        f"distribution {name} {dist.version}": f"distribución {name} {dist.version}"
        for name, dist in distributions.items()
    }
    expected.update({f"library {name}": f"biblioteca {name}" for name in libraries})
    seen = set()
    complete = set()
    block = None
    in_text = False
    for line in file.read_text(encoding="utf-8").splitlines():
        if line.startswith(MARK):
            marker = line.removeprefix(MARK)
            in_text = marker.startswith("text ") and bool(marker[5:].strip())
            if not in_text:
                block = marker
                seen.add(block)
        elif in_text and line.strip():
            complete.add(block)
    errors = []
    for key, label in expected.items():
        if key not in seen:
            errors.append(f"Falta bloque de licencia: {label}")
        elif key not in complete:
            errors.append(f"Bloque sin texto de licencia: {label}")
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--check", type=Path, metavar="FILE")
    parser.add_argument("--licenses-dir", type=Path, metavar="DIR")
    parser.add_argument("--path", type=Path, action="append", metavar="DIR")
    args = parser.parse_args()
    try:
        distributions, libraries = inventory(args.path)
        if args.check is not None:
            errors = check(args.check, distributions, libraries)
        else:
            errors = generate(distributions, libraries, args.licenses_dir)
    except (OSError, UnicodeError):
        errors = ["No se pudo leer un archivo de metadatos o de avisos de licencia."]
    for error in errors:
        print(error, file=sys.stderr)
    return int(bool(errors))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main())
