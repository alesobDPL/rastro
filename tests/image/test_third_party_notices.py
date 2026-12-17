import csv
import hashlib
import re
import struct
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "docker/image/third_party_notices.py"
MARK = "#### rastro-notices: "
SOURCE = "https://example.org/licencia"
BODY = "Texto sintético © ł"
COMPONENT = "pkg/bin/libs/libx.so.1"
ELF = b"\x7fELF"
DIGEST = hashlib.sha256(ELF).hexdigest()
HEADER = ["distribution", "path", "sha256", "project", "version", "license", "source"]
ROW = ["demo-core", COMPONENT, DIGEST, "libx", "1", "MIT", SOURCE]
PROJECT = "projects/libx-1.txt"


def run(*args, stdin=False):
    return subprocess.run(
        [sys.executable, "-I", "-" if stdin else SCRIPT, *args],
        input=SCRIPT.read_text(encoding="utf-8") if stdin else None,
        encoding="utf-8",
        capture_output=True,
    )


def write(path, text):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(text, encoding="utf-8")


def supplement(root, relative):
    write(root / relative, f"Origen: {SOURCE}\n\n{BODY}\n")


def distribution(site, name, version, fields=""):
    directory = site / f"{name.replace('.', '_')}-{version}.dist-info"
    write(directory / "METADATA", f"Name: {name}\nVersion: {version}\n{fields}\n")
    return directory


def manifest(licenses, rows, header=HEADER):
    licenses.mkdir(exist_ok=True, parents=True)
    with (licenses / "bundled.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)


def binary(root, path, data=ELF):
    target = root / path
    target.parent.mkdir(exist_ok=True, parents=True)
    target.write_bytes(data)


@pytest.fixture
def site(tmp_path):
    root = tmp_path / "site"
    info = distribution(
        root, "Demo.Core", "2.0", "License-Expression: MIT\nLicense-File: archive/terms.txt"
    )
    write(info / "licenses/archive/terms.txt", BODY)
    write(info / "NOTICE", "Aviso fuera de License-File")
    write(info / "RECORD", COMPONENT.replace("/", "\\") + ",,\n")
    binary(root, COMPONENT)
    distribution(root, "Addon", "1.0")
    return root


@pytest.fixture
def licenses(tmp_path):
    root = tmp_path / "textos"
    manifest(root, [ROW])
    supplement(root, "dists/addon.txt")
    supplement(root, PROJECT)
    return root


def assert_errors(result, *lines):
    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr.splitlines() == list(lines)


def test_component_detection(site):
    paths = ["elsewhere/libfoo.so", "pkg/bin/demo", COMPONENT]
    for path in paths:
        binary(site, path)
    info = next(site.glob("Demo*.dist-info"))
    write(info / "RECORD", "".join(f"{path},,\n" for path in paths))
    for name in (
        "m.cpython-312-x86_64-linux-gnu.so",
        "m.abi3.so",
        "0abc__mypyc.cpython-312-x86_64-linux-gnu.so",
    ):
        binary(site, name)
    binary(site, "other.libs/old.so", b"")
    assert_errors(
        run("--path", site),
        "Falta texto de licencia: distribución Addon 1.0 (añade dists/addon.txt)",
        *(
            f"Falta fila en bundled.csv: {path} (distribución demo-core, sha256 {DIGEST})"
            for path in sorted(paths)
        ),
    )


def test_missing_license_directory(tmp_path, site):
    assert_errors(
        run("--path", site, "--licenses-dir", tmp_path / "pendiente"),
        "Falta texto de licencia: distribución Addon 1.0 (añade dists/addon.txt)",
        f"Falta fila en bundled.csv: {COMPONENT} (distribución demo-core, sha256 {DIGEST})",
    )


def test_invalid_license_expression(site, licenses):
    manifest(licenses, [[*ROW[:5], "MIT AND", SOURCE]])
    assert_errors(
        run("--path", site, "--licenses-dir", licenses), "bundled.csv inválido: license en línea 2"
    )


def test_supplemented(tmp_path, site, licenses):
    executable = "pkg/bin/run"
    binary(site, executable)
    write(next(site.glob("Demo*.dist-info")) / "RECORD", f"{COMPONENT},,\n{executable},,\n")
    manifest(licenses, [ROW, [ROW[0], executable, *ROW[2:]]])
    origins = f"Origen: {SOURCE}\nOrigen: {SOURCE}/otro"
    for path in (PROJECT, "dists/addon.txt", "extra/demo-core.txt", "extra/addon.txt"):
        write(licenses / path, f"{origins}\n\n{BODY}\n")
    supplement(licenses, "dists/demo-core.txt")
    result = run("--path", site, "--licenses-dir", licenses)
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert str(tmp_path) not in result.stdout
    assert MARK + "library " not in result.stdout
    addon, demo = result.stdout.split(MARK + "distribution demo-core 2.0\n")
    demo, component = demo.split(MARK + f"component {COMPONENT}\n")
    component, last = component.split(MARK + f"component {executable}\n")
    assert MARK + "distribution addon 1.0\n" in addon
    for block, name in ((addon, "addon"), (demo, "demo-core")):
        assert block.rstrip().endswith(f"{origins}\n{MARK}text extra/{name}.txt\n{BODY}")
    assert f"{origins}\n{MARK}text dists/addon.txt\n{BODY}" in addon
    assert "Nombre: Demo.Core\nVersión: 2.0\nLicencia: MIT\n" in demo
    assert "Fuente: https://pypi.org/project/demo-core/2.0/#files" in demo
    assert MARK + f"text licenses/archive/terms.txt\n{BODY}" in demo
    assert "dists/demo-core.txt" not in demo and "Aviso fuera" not in demo
    expected = (
        f"Distribución: Demo.Core 2.0\nSHA-256: {DIGEST}\nProyecto: libx 1\n"
        f"Licencia: MIT\nFuente: {SOURCE}\n{origins}\n{MARK}text {PROJECT}\n{BODY}"
    )
    assert component.rstrip() == last.rstrip() == expected
    notices = tmp_path / "avisos.txt"
    write(notices, result.stdout)
    checked = run("--path", site, "--check", notices, "--licenses-dir", tmp_path)
    assert (checked.returncode, checked.stdout, checked.stderr) == (0, "", "")


@pytest.mark.parametrize(
    "content",
    [
        BODY,
        f"Origen: http://example.org\n\n{BODY}",
        f"Origen: {SOURCE}\n\n \n",
        f"Origen: {SOURCE}\n{BODY}",
        f"Origen: {SOURCE}\n\n\n{BODY}",
    ],
)
def test_invalid_supplement(site, licenses, content):
    write(licenses / PROJECT, content)
    result = run("--path", site, "--licenses-dir", licenses)
    assert result.returncode == 1 and result.stdout == ""
    assert len(result.stderr.splitlines()) == 1
    assert result.stderr.startswith(f"Falta texto de licencia: componente {COMPONENT}")
    assert f"(añade {PROJECT})" in result.stderr and "inválido" in result.stderr


def test_mismatches(site, licenses):
    manifest(licenses, [["addon", COMPONENT, "0" * 64, *ROW[3:]], [ROW[0], "z", *ROW[2:]]])
    result = run("--path", site, "--licenses-dir", licenses)
    assert result.returncode == 1 and result.stdout == ""
    assert sorted(result.stderr.splitlines()) == sorted(
        [
            f"SHA-256 distinto en bundled.csv: {COMPONENT}",
            f"Distribución distinta en bundled.csv: {COMPONENT}",
            "Fila de bundled.csv sin componente instalado: z",
        ]
    )


def test_missing_text_and_owner(site, licenses):
    (licenses / PROJECT).unlink()
    assert_errors(
        run("--path", site, "--licenses-dir", licenses),
        f"Falta texto de licencia: componente {COMPONENT} (añade {PROJECT})",
    )
    supplement(licenses, PROJECT)
    next(site.glob("Demo*.dist-info/RECORD")).unlink()
    assert_errors(
        run("--path", site, "--licenses-dir", licenses),
        f"Componente sin distribución en RECORD: {COMPONENT}",
    )


def test_unused_texts(site, licenses):
    supplement(licenses, "extra/absent.txt")
    supplement(licenses, "projects/unused-1.txt")
    result = run("--path", site, "--licenses-dir", licenses)
    assert result.returncode == 1 and result.stdout == ""
    assert sorted(result.stderr.splitlines()) == sorted(
        [
            "Aviso adicional de una distribución no instalada: extra/absent.txt",
            "Texto sin uso en projects/: unused-1.txt",
        ]
    )


@pytest.mark.parametrize(
    "problem",
    [
        "cabecera",
        "BOM",
        "CR",
        "orden",
        "repetido",
        "columnas",
        "../escape",
        r"dir\esc",
        "/absolute",
        "./name",
        "digest",
        "project",
        "version",
        "license",
        "source",
        "distribution",
    ],
)
def test_invalid_manifest(site, licenses, problem):
    row = ROW.copy()
    rows = [row]
    header = HEADER.copy()
    if problem == "cabecera":
        header.reverse()
    elif problem == "BOM":
        header[0] = "\ufeff" + header[0]
    elif problem in ("orden", "repetido"):
        rows.append([ROW[0], "a" if problem == "orden" else COMPONENT, *ROW[2:]])
    elif problem == "columnas":
        row.pop()
    elif problem in ("../escape", r"dir\esc", "/absolute", "./name"):
        row[1] = problem
    elif problem == "digest":
        row[2] = DIGEST.upper()
    elif problem in HEADER:
        row[HEADER.index(problem)] = {
            "project": "LIB",
            "version": "../1",
            "license": " ",
            "source": "http://example.org",
            "distribution": "Demo.Core",
        }[problem]
    manifest(licenses, rows, header)
    if problem == "CR":
        path = licenses / "bundled.csv"
        path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    result = run("--path", site, "--licenses-dir", licenses)
    assert result.returncode == 1 and result.stdout == ""
    assert result.stderr and all(
        line.startswith("bundled.csv inválido: ") for line in result.stderr.splitlines()
    )
    assert str(site.parent) not in result.stderr and "/absolute" not in result.stderr


def test_layout_and_manifest_errors_first(site, licenses):
    (licenses / "psycopg_binary.libs").mkdir()
    write(licenses / "extra/nested/oops.txt", BODY)
    manifest(licenses, [[ROW[0], COMPONENT, "ABC", "../bad", *ROW[4:]]])
    result = run("--path", site, "--licenses-dir", licenses)
    assert result.returncode == 1 and result.stdout == ""
    lines = result.stderr.splitlines()
    assert "Archivo no admitido en el directorio de licencias: psycopg_binary.libs" in lines
    assert "Archivo no admitido en el directorio de licencias: extra/nested" in lines
    assert sum(line.startswith("bundled.csv inválido:") for line in lines) >= 2
    assert len(lines) == 2 + sum(line.startswith("bundled.csv inválido:") for line in lines)


def debug_elf():
    names = b"\0.shstrtab\0.gnu_debuglink\0"
    link = b"demo.debug\0\0" + bytes(4)
    ident = ELF + bytes([2, 1, 1]) + bytes(9)
    header = struct.pack("<16sHHIQQQIHHHHHH", ident, 3, 62, 1, 0, 0, 64, 0, 64, 0, 0, 64, 3, 1)
    start = 64 + 3 * 64
    strings = struct.pack("<IIQQQQIIQQ", 1, 3, 0, 0, start, len(names), 0, 0, 1, 0)
    debug = struct.pack("<IIQQQQIIQQ", 11, 1, 0, 0, start + len(names), len(link), 0, 0, 1, 0)
    return header + bytes(64) + strings + debug + names + link


def test_inventory(site):
    elf = debug_elf()
    binary(site, COMPONENT, elf)
    binary(site, "unowned")
    result = run("--inventory", "--path", site, "--path", site, stdin=True)
    assert (result.returncode, result.stderr) == (0, "")
    assert result.stdout.splitlines() == [
        "distribution,path,sha256,debuglink",
        f"demo-core,{COMPONENT},{hashlib.sha256(elf).hexdigest()},demo.debug",
        f",unowned,{DIGEST},",
    ]
    assert run("--inventory", "--check", "avisos.txt", "--path", site).returncode == 2


@pytest.mark.parametrize(
    ("fields", "label"),
    [
        ("License: \n Texto corto\n Segunda línea", "Texto corto"),
        (
            "Classifier: License :: A\nClassifier: Otro\nClassifier: License :: B",
            "License :: A; License :: B",
        ),
        ("", "desconocida"),
    ],
)
def test_multiple_paths_and_own_license_fallback(tmp_path, fields, label):
    first, second = tmp_path / "primero", tmp_path / "segundo"
    info = distribution(first, "Demo_Name", "1", fields)
    write(info / "LICENCE.md", BODY)
    write(info / "licenses/nested/COPYING", "Otro texto")
    distribution(second, "Demo.Name", "99")
    extra = distribution(second, "Extra", "3", "License-File: custom.txt")
    write(extra / "custom.txt", BODY)
    result = run("--path", first, "--path", second, "--path", first)
    assert result.returncode == 0, result.stderr
    assert result.stdout.count(MARK + "distribution demo-name ") == 1
    assert MARK + "distribution demo-name 1\n" in result.stdout
    assert f"Licencia: {label}\n" in result.stdout
    assert MARK + f"text LICENCE.md\n{BODY}" in result.stdout
    assert MARK + "text licenses/nested/COPYING\nOtro texto" in result.stdout
    assert MARK + f"text custom.txt\n{BODY}" in result.stdout


@pytest.mark.parametrize("problem", ["distribution", "version", "blank", "component", "empty"])
def test_check_incomplete(tmp_path, site, problem):
    addon = f"{MARK}distribution addon 1.0\n"
    section = f"{MARK}text LICENSE\n{BODY}\n"
    component = f"{MARK}component {COMPONENT}\n"
    parts = [addon + section, f"{MARK}distribution demo-core 2.0\n{section}", component + section]
    if problem == "distribution":
        parts.pop(0)
    elif problem == "version":
        parts[0] = parts[0].replace("1.0", "1.1")
    elif problem == "blank":
        parts[0] = addon + f"Nombre: Addon\n{MARK}text LICENSE\n \n"
    elif problem == "empty":
        parts[2] = component + f"{MARK}text {PROJECT}\n \n"
    else:
        parts.pop()
    notices = tmp_path / "avisos.txt"
    write(notices, "".join(parts) + f"{MARK}distribution sobrante 1.0\n{section}")
    label = (
        f"componente {COMPONENT}" if problem in ("component", "empty") else "distribución addon 1.0"
    )
    prefix = (
        "Bloque sin texto de licencia"
        if problem in ("empty", "blank")
        else "Falta bloque de licencia"
    )
    assert_errors(run("--check", notices, "--path", site), f"{prefix}: {label}")


def test_installed_environment(tmp_path):
    licenses = tmp_path / "textos"
    rows = []
    initial = run()
    if initial.returncode:
        assert initial.returncode == 1 and initial.stdout == "" and initial.stderr
        for line in initial.stderr.splitlines():
            row = re.fullmatch(
                r"Falta fila en bundled\.csv: (.+) \(distribución (.+), sha256 ([a-f0-9]{64})\)",
                line,
            )
            if row:
                path, owner, digest = row.groups()
                rows.append([owner, path, digest, *ROW[3:]])
            else:
                add_missing_text(licenses, line)
    else:
        assert initial.stderr == ""

    manifest(licenses, sorted(rows, key=lambda row: row[1]))
    result = run("--licenses-dir", licenses)
    if rows:
        assert result.returncode == 1 and result.stdout == "" and result.stderr
        for line in result.stderr.splitlines():
            add_missing_text(licenses, line)
        result = run("--licenses-dir", licenses)
    assert result.returncode == 0, result.stderr
    blocks = re.split(r"(?m)^#### rastro-notices: (?:distribution|component) ", result.stdout)
    for name in ("pydantic", "pyyaml"):
        (block,) = [item for item in blocks if item.startswith(name + " ")]
        assert re.search(r"(?m)^#### rastro-notices: text (?!dists/).+\n\s*\S", block)
    notices = tmp_path / "avisos.txt"
    write(notices, result.stdout)
    for stdin in (False, True):
        checked = run("--check", notices, stdin=stdin)
        assert (checked.returncode, checked.stdout, checked.stderr) == (0, "", "")


def add_missing_text(licenses, line):
    match = re.fullmatch(r"Falta texto de licencia: .+ \(añade ([^()]+)\)", line)
    assert match, line
    path = Path(match[1])
    assert not path.anchor and ".." not in path.parts
    supplement(licenses, path)
