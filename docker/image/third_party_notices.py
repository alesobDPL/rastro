"""Genera o comprueba los avisos de licencia de la instalación."""

import argparse
import csv
import hashlib
import io
import mmap
import os
import re
import struct
import sys
import sysconfig
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path, PureWindowsPath

MARK = "#### rastro-notices: "
LICENSE_PREFIXES = ("LICENSE", "LICENCE", "COPYING", "NOTICE")
EXTENSION = re.compile(r"[A-Za-z0-9_]+\.(?:cpython-[0-9]+[A-Za-z0-9_-]*|abi3)\.so")
DIST = r"[a-z0-9]+(?:-[a-z0-9]+)*"
PROJECT = r"[a-z0-9][a-z0-9._+-]*"
VERSION = r"[A-Za-z0-9][A-Za-z0-9._+~-]*"
URL = r"https://[^/\s]+(?:/\S*)?"
HEADER = ["distribution", "path", "sha256", "project", "version", "license", "source"]


def normalized(name):
    return re.sub(r"[-_.]+", "-", name).lower()


@dataclass
class Component:
    relative: str
    path: Path
    distribution: metadata.Distribution | None = None

    @property
    def owner(self):
        return normalized(self.distribution.metadata["Name"]) if self.distribution else ""

    def digest(self):
        with self.path.open("rb") as file:
            return hashlib.file_digest(file, "sha256").hexdigest()


def find_components(root, directory):
    with os.scandir(directory) as entries:
        for entry in entries:
            if entry.is_dir(follow_symlinks=False):
                yield from find_components(root, entry.path)
            elif entry.is_file() and not EXTENSION.fullmatch(entry.name):
                with open(entry.path, "rb", buffering=0) as file:
                    magic = file.read(4)
                if magic == b"\x7fELF":
                    path = Path(entry.path)
                    yield Component(path.relative_to(root).as_posix(), path)


def inventory(paths):
    if paths is None:
        installed = metadata.distributions()
        locations = sysconfig.get_paths()
        paths = [Path(locations[key]) for key in ("purelib", "platlib")]
    else:
        installed = metadata.distributions(path=paths)

    distributions = {}
    components = []
    for root in dict.fromkeys(path.resolve() for path in paths):
        components.extend(find_components(root, root))
    by_relative = {}
    for component in components:
        by_relative.setdefault(component.relative, []).append(component)

    for dist in installed:
        name = normalized(dist.metadata["Name"])
        distributions.setdefault(name, dist)
        if components:
            record = dist.read_text("RECORD") or ""
            for row in csv.reader(io.StringIO(record)):
                if not row:
                    continue
                relative = row[0].replace("\\", "/")
                if relative in by_relative:
                    located = Path(dist.locate_file(relative)).resolve()
                    for component in by_relative[relative]:
                        if located == component.path.resolve():
                            component.distribution = dist
    return dict(sorted(distributions.items())), sorted(components, key=lambda item: item.relative)


def debuglink(path):
    with path.open("rb") as file, mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as data:
        if len(data) < 64 or data[:6] != b"\x7fELF\x02\x01":
            return ""
        table = struct.unpack_from("<Q", data, 40)[0]
        stride, count, strings_index = struct.unpack_from("<HHH", data, 58)
        if not table or stride < 64 or table + stride > len(data):
            return ""
        if count == 0:
            count = struct.unpack_from("<Q", data, table + 32)[0]
        if strings_index == 0xFFFF:
            strings_index = struct.unpack_from("<I", data, table + 40)[0]
        if table + count * stride > len(data) or strings_index >= count:
            return ""

        # sh_offset y sh_size delimitan cada sección, incluida la tabla de nombres.
        strings, size = struct.unpack_from("<QQ", data, table + strings_index * stride + 24)
        if strings + size > len(data):
            return ""
        for section in range(table, table + count * stride, stride):
            name = struct.unpack_from("<I", data, section)[0]
            target = b".gnu_debuglink\0"
            name_offset = strings + name
            if name + len(target) > size or data[name_offset : name_offset + len(target)] != target:
                continue
            start, length = struct.unpack_from("<QQ", data, section + 24)
            if start + length <= len(data):
                end = data.find(b"\0", start, start + length)
                if end >= start:
                    return data[start:end].decode("utf-8", errors="replace")
    return ""


def write_inventory(components):
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["distribution", "path", "sha256", "debuglink"])
    for component in components:
        writer.writerow(
            [component.owner, component.relative, component.digest(), debuglink(component.path)]
        )
    sys.stdout.write(output.getvalue())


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


def valid_expression(value):
    # Comprueba la sintaxis SPDX sin depender de un catálogo de identificadores.
    identifier = r"(?!AND\b|OR\b|WITH\b)[A-Za-z0-9][A-Za-z0-9.-]*"
    reference = r"DocumentRef-[A-Za-z0-9.-]+:LicenseRef-[A-Za-z0-9.-]+"
    term = rf"(?:{reference}|{identifier}\+?)(?:[ \t]+WITH[ \t]+{identifier})?"
    atom = rf"(?:{term}|@)"
    expression = rf"[ \t]*{atom}(?:[ \t]+(?:AND|OR)[ \t]+{atom})*[ \t]*"
    if "@" in value:
        return False
    # Un grupo válido cuenta como un operando en la expresión que lo contiene.
    while group := re.search(r"\(([^()]*)\)", value):
        if not re.fullmatch(expression, group[1]):
            return False
        value = value[: group.start()] + " @ " + value[group.end() :]
    return re.fullmatch(expression, value) is not None


def manifest_rows(file, errors):
    def invalid(reason):
        errors.append(f"bundled.csv inválido: {reason}")

    raw = file.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        invalid("contiene BOM")
    if b"\r" in raw:
        invalid("se requiere fin de línea LF")
    try:
        content = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        invalid("codificación distinta de UTF-8")
        return {}
    reader = csv.reader(io.StringIO(content, newline=""), strict=True)
    rows = {}
    previous = None
    canonical = io.StringIO()
    writer = csv.writer(canonical, lineterminator="\n")
    try:
        header = next(reader, [])
        if header != HEADER:
            invalid("cabecera incorrecta")
        writer.writerow(header)
        for fields in reader:
            writer.writerow(fields)
            number = reader.line_num
            if len(fields) != len(HEADER):
                invalid(f"número de columnas en línea {number}")
                continue
            row = dict(zip(HEADER, fields, strict=True))
            path = row["path"]
            if previous is not None and path < previous:
                invalid(f"orden por path en línea {number}")
            if path in rows:
                invalid(f"path repetido en línea {number}")
            previous = path
            rows[path] = row
            for field, pattern in (
                ("distribution", DIST),
                ("sha256", r"[0-9a-f]{64}"),
                ("project", PROJECT),
                ("version", VERSION),
            ):
                if not re.fullmatch(pattern, row[field]):
                    invalid(f"{field} en línea {number}")
            if (
                PureWindowsPath(path).anchor
                or "\\" in path
                or "\n" in path
                or "\0" in path
                or {"", ".", ".."}.intersection(path.split("/"))
            ):
                invalid(f"path en línea {number}")
            if not valid_expression(row["license"]):
                invalid(f"license en línea {number}")
            if not all(re.fullmatch(URL, url) for url in row["source"].split(" ")):
                invalid(f"source en línea {number}")
    except csv.Error:
        invalid(f"sintaxis CSV en línea {reader.line_num}")
    else:
        if canonical.getvalue().splitlines() != content.splitlines():
            invalid("comillas o separadores incorrectos")
    return rows


def license_files(licenses, errors):
    texts = {}
    rows = {}
    if licenses is None or not licenses.exists():
        return rows, texts
    patterns = {"dists": DIST, "extra": DIST, "projects": f"{PROJECT}-{VERSION}"}

    def unexpected(path):
        relative = path.relative_to(licenses).as_posix()
        errors.append(f"Archivo no admitido en el directorio de licencias: {relative}")

    for entry in sorted(licenses.iterdir()):
        if entry.is_symlink():
            unexpected(entry)
        elif entry.name == "bundled.csv" and entry.is_file():
            rows = manifest_rows(entry, errors)
        elif entry.name in patterns and entry.is_dir():
            for path in sorted(entry.iterdir()):
                if (
                    path.is_symlink()
                    or not path.is_file()
                    or not re.fullmatch(patterns[entry.name] + r"\.txt", path.name)
                ):
                    unexpected(path)
                else:
                    texts[path.relative_to(licenses).as_posix()] = path
        else:
            unexpected(entry)
    return rows, texts


def supplement(texts, relative, label, errors):
    message = f"Falta texto de licencia: {label} (añade {relative})"
    if relative not in texts:
        errors.append(message)
        return []
    try:
        source = texts[relative].read_text(encoding="utf-8")
    except UnicodeDecodeError:
        errors.append(f"{message} — complemento inválido: se requiere UTF-8.")
        return []
    header, separator, body = source.partition("\n\n")
    origins = header.split("\n")
    if (
        not separator
        or not body.split("\n", 1)[0].strip()
        or not all(re.fullmatch("Origen: " + URL, line) for line in origins)
    ):
        errors.append(f"{message} — complemento inválido: se requiere origen HTTPS y texto.")
        return []
    return [*origins, f"{MARK}text {relative}\n{body}"]


def project_text(row):
    return f"projects/{row['project']}-{row['version']}.txt"


def generate(distributions, components, rows, texts):
    errors = []
    blocks = []
    used_texts = set()
    for name, dist in distributions.items():
        fields = dist.metadata
        version = dist.version
        label = f"distribución {fields['Name']} {version}"
        sections = own_texts(dist, fields)
        fallback = f"dists/{name}.txt"
        if not sections:
            sections = supplement(texts, fallback, label, errors)
            used_texts.add(fallback)
        extra = f"extra/{name}.txt"
        if extra in texts:
            sections.extend(supplement(texts, extra, label, errors))
            used_texts.add(extra)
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

    installed = set()
    for component in components:
        path = component.relative
        installed.add(path)
        owner = component.owner
        if not owner:
            errors.append(f"Componente sin distribución en RECORD: {path}")
        digest = component.digest()
        if path not in rows:
            errors.append(
                f"Falta fila en bundled.csv: {path} (distribución {owner}, sha256 {digest})"
            )
            continue
        row = rows[path]
        if digest != row["sha256"]:
            errors.append(f"SHA-256 distinto en bundled.csv: {path}")
        if owner and owner != row["distribution"]:
            errors.append(f"Distribución distinta en bundled.csv: {path}")
        relative = project_text(row)
        sections = supplement(texts, relative, f"componente {path}", errors)
        used_texts.add(relative)
        if owner:
            dist = component.distribution
            blocks.append(
                "\n".join(
                    [
                        f"{MARK}component {path}",
                        f"Distribución: {dist.metadata['Name']} {dist.version}",
                        f"SHA-256: {digest}",
                        f"Proyecto: {row['project']} {row['version']}",
                        f"Licencia: {row['license']}",
                        f"Fuente: {row['source']}",
                        *sections,
                    ]
                )
            )

    for path in sorted(rows.keys() - installed):
        errors.append(f"Fila de bundled.csv sin componente instalado: {path}")
        relative = project_text(rows[path])
        if relative not in used_texts:
            supplement(texts, relative, f"componente {path}", errors)
            used_texts.add(relative)

    for relative in sorted(texts.keys() - used_texts):
        directory, filename = relative.split("/")
        if directory == "projects":
            errors.append(f"Texto sin uso en projects/: {filename}")
        elif directory == "extra":
            errors.append(f"Aviso adicional de una distribución no instalada: {relative}")
        else:
            supplement(texts, relative, f"distribución {Path(filename).stem}", errors)
    if blocks and not errors:
        print("\n\n".join(blocks))
    return errors


def check(file, distributions, components):
    expected = {
        f"distribution {name} {dist.version}": f"distribución {name} {dist.version}"
        for name, dist in distributions.items()
    }
    for component in components:
        expected[f"component {component.relative}"] = f"componente {component.relative}"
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
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--inventory", action="store_true")
    modes.add_argument("--check", type=Path, metavar="FILE")
    parser.add_argument("--licenses-dir", type=Path, metavar="DIR")
    parser.add_argument("--path", type=Path, action="append", metavar="DIR")
    args = parser.parse_args()
    try:
        if args.inventory or args.check is not None:
            distributions, components = inventory(args.path)
            if args.inventory:
                write_inventory(components)
                return 0
            errors = check(args.check, distributions, components)
        else:
            errors = []
            rows, texts = license_files(args.licenses_dir, errors)
            if not errors:
                distributions, components = inventory(args.path)
                errors = generate(distributions, components, rows, texts)
    except (OSError, UnicodeError, csv.Error):
        errors = ["No se pudo leer un archivo de metadatos o de avisos de licencia."]
    for error in errors:
        print(error, file=sys.stderr)
    return int(bool(errors))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main())
