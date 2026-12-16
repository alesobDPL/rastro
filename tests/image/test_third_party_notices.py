import re
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "docker/image/third_party_notices.py"
MARK = "#### rastro-notices: "
SOURCE = "https://example.org/licencia"
BODY = "Texto sintético © ł"
LIBRARY = "demo.libs/libdemo-abc.so.1"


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


@pytest.fixture
def site(tmp_path):
    root = tmp_path / "site"
    info = distribution(
        root, "Demo.Core", "2.0", "License-Expression: MIT\nLicense-File: archive/terms.txt"
    )
    write(info / "licenses/archive/terms.txt", BODY)
    write(info / "NOTICE", "Aviso fuera de License-File")
    write(info / "RECORD", f"{LIBRARY},,\n")
    write(root / LIBRARY, "")
    distribution(root, "Addon", "1.0")
    return root


def test_missing_and_supplemented(tmp_path, site):
    licenses = tmp_path / "textos"
    missing = run("--path", site, "--licenses-dir", licenses)
    assert missing.returncode == 1
    assert missing.stdout == ""
    assert missing.stderr.splitlines() == [
        "Falta texto de licencia: distribución Addon 1.0 (añade dists/addon.txt)",
        f"Falta texto de licencia: biblioteca {LIBRARY} (añade demo.libs/libdemo.txt)",
    ]

    supplement(licenses, "dists/addon.txt")
    supplement(licenses, "dists/demo-core.txt")
    supplement(licenses, "demo.libs/libdemo.txt")
    result = run("--path", site, "--licenses-dir", licenses)
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert str(tmp_path) not in result.stdout
    addon, demo = result.stdout.split(MARK + "distribution demo-core 2.0\n")
    demo, library = demo.split(MARK + f"library {LIBRARY}\n")
    assert MARK + "distribution addon 1.0\n" in addon
    assert f"Origen: {SOURCE}\n" in addon
    assert MARK + f"text dists/addon.txt\n{BODY}" in addon
    assert "Nombre: Demo.Core\nVersión: 2.0\nLicencia: MIT\n" in demo
    assert "Fuente: https://pypi.org/project/demo-core/2.0/#files" in demo
    assert MARK + f"text licenses/archive/terms.txt\n{BODY}" in demo
    assert "dists/demo-core.txt" not in demo and "Aviso fuera" not in demo
    assert "Distribución: Demo.Core 2.0\n" in library
    assert f"Origen: {SOURCE}\n" in library
    assert MARK + f"text demo.libs/libdemo.txt\n{BODY}" in library
    notices = tmp_path / "avisos.txt"
    write(notices, result.stdout)
    checked = run("--path", site, "--check", notices)
    assert (checked.returncode, checked.stdout, checked.stderr) == (0, "", "")


def test_library_with_alphanumeric_so_version(tmp_path):
    site = tmp_path / "site-packages"
    library = "demo.libs/libdemo.so.1.0.2k"
    relative = "demo.libs/libdemo.txt"
    write(site / library, "")
    write(site / "demo.libs/.load-order-demo", "")
    missing = run("--path", site)
    assert missing.returncode == 1
    assert missing.stdout == ""
    assert missing.stderr.splitlines() == [
        f"Falta texto de licencia: biblioteca {library} (añade {relative})"
    ]

    licenses = tmp_path / "textos"
    supplement(licenses, relative)
    result = run("--path", site, "--licenses-dir", licenses)
    assert result.returncode == 0, result.stderr
    marker = f"{MARK}library {library}\n"
    assert marker in result.stdout
    notices = tmp_path / "avisos.txt"
    write(notices, result.stdout.split(marker)[0])
    checked = run("--path", site, "--check", notices)
    assert checked.returncode == 1
    assert checked.stderr.splitlines() == [f"Falta bloque de licencia: biblioteca {library}"]


@pytest.mark.parametrize(
    "content",
    [
        BODY,
        f"Origen: http://example.org\n\n{BODY}",
        f"Origen: {SOURCE}\n\n \n",
        f"Origen: {SOURCE}\n{BODY}",
    ],
)
def test_invalid_supplement(tmp_path, site, content):
    licenses = tmp_path / "textos"
    supplement(licenses, "dists/addon.txt")
    write(licenses / "demo.libs/libdemo.txt", content)
    result = run("--path", site, "--licenses-dir", licenses)
    assert result.returncode == 1
    assert result.stdout == ""
    assert len(result.stderr.splitlines()) == 1
    assert result.stderr.startswith(f"Falta texto de licencia: biblioteca {LIBRARY}")
    assert "(añade demo.libs/libdemo.txt)" in result.stderr
    assert "inválido" in result.stderr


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


@pytest.mark.parametrize("problem", ["distribution", "version", "blank", "library"])
def test_check_incomplete(tmp_path, site, problem):
    addon = f"{MARK}distribution addon 1.0\n"
    section = f"{MARK}text LICENSE\n{BODY}\n"
    library = f"{MARK}library {LIBRARY}\n{section}"
    parts = [
        addon + section,
        f"{MARK}distribution demo-core 2.0\n{section}",
        library,
        f"{MARK}distribution sobrante 1.0\n{section}",
    ]
    if problem == "distribution":
        parts.pop(0)
    elif problem == "version":
        parts[0] = parts[0].replace("1.0", "1.1")
    elif problem == "blank":
        parts[0] = addon + f"Nombre: Addon\n{MARK}text LICENSE\n \n"
    else:
        parts.remove(library)
    notices = tmp_path / "avisos.txt"
    write(notices, "".join(parts))
    result = run("--check", notices, "--path", site)
    assert result.returncode == 1
    assert result.stdout == ""
    assert len(result.stderr.splitlines()) == 1
    assert (LIBRARY if problem == "library" else "1.0") in result.stderr
    assert str(tmp_path) not in result.stderr


def test_installed_environment(tmp_path):
    licenses = tmp_path / "textos"
    initial = run()
    if initial.returncode:
        assert initial.returncode == 1 and initial.stdout == ""
        assert initial.stderr.splitlines()
        for line in initial.stderr.splitlines():
            match = re.fullmatch(r"Falta texto de licencia: .+ \(añade ([^()]+)\)", line)
            assert match, line
            path = Path(match[1])
            assert not path.is_absolute() and ".." not in path.parts
            supplement(licenses, path)
    else:
        assert initial.stderr == ""

    result = run("--licenses-dir", licenses)
    assert result.returncode == 0, result.stderr
    blocks = re.split(r"(?m)^#### rastro-notices: (?:distribution|library) ", result.stdout)
    for name in ("pydantic", "pyyaml"):
        (block,) = [item for item in blocks if item.startswith(name + " ")]
        assert re.search(r"(?m)^#### rastro-notices: text (?!dists/).+\n\s*\S", block)
    notices = tmp_path / "avisos.txt"
    write(notices, result.stdout)
    for stdin in (False, True):
        checked = run("--check", notices, stdin=stdin)
        assert (checked.returncode, checked.stdout, checked.stderr) == (0, "", "")
