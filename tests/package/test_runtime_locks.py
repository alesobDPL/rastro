import re
import tomllib
from collections import defaultdict
from itertools import takewhile
from pathlib import Path

import pytest
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name
from packaging.version import Version

ROOT = Path(__file__).resolve().parents[2]
REQUIREMENTS = ROOT / "requirements"
LOCK_NAMES = ("image.lock", "action.lock")
SHA256 = re.compile(r"(?<!\S)--hash=sha256:[0-9a-fA-F]{64}(?!\S)")
PYTHON_ENV = {
    "os_name": "posix",
    "python_version": "3.12",
    "python_full_version": "3.12.0",
    "implementation_name": "cpython",
    "implementation_version": "3.12.0",
    "platform_python_implementation": "CPython",
    "extra": "",
}
ENVIRONMENTS = (
    {
        **PYTHON_ENV,
        "sys_platform": "linux",
        "platform_system": "Linux",
        "platform_machine": "x86_64",
        "platform_release": "6.1.0",
        "platform_version": "6.1.0",
    },
    {
        **PYTHON_ENV,
        "sys_platform": "darwin",
        "platform_system": "Darwin",
        "platform_machine": "arm64",
        "platform_release": "23.0.0",
        "platform_version": "23.0.0",
    },
)


@pytest.fixture
def pyproject():
    with (ROOT / "pyproject.toml").open("rb") as source:
        return tomllib.load(source)


def pinned_version(requirement):
    pins = list(requirement.specifier)
    assert len(pins) == 1 and pins[0].operator == "==", f"Falta una versión fija en {requirement}"
    assert "*" not in pins[0].version, f"La versión contiene un comodín en {requirement}"
    return Version(pins[0].version)


def read_lock(lock_name):
    text = (REQUIREMENTS / lock_name).read_text(encoding="utf-8")
    entries = defaultdict(list)
    for line in re.sub(r"\\\n\s*", " ", text).splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        hash_match = SHA256.search(line)
        assert hash_match, f"Falta un hash SHA-256 en {lock_name} para {line.split()[0]}"
        requirement = Requirement(line[:hash_match.start()].rstrip())
        entries[canonicalize_name(requirement.name)].append(
            (requirement.marker, pinned_version(requirement))
        )
    return entries


def check_dependency(requirement, entries, environment, lock_name):
    if requirement.marker and not requirement.marker.evaluate(environment):
        return
    name = canonicalize_name(requirement.name)
    versions = [
        version
        for marker, version in entries.get(name, ())
        if marker is None or marker.evaluate(environment)
    ]
    location = f"en {lock_name} para {environment['sys_platform']}"
    assert versions, f"Falta {name} {location}"
    for version in versions:
        assert version in requirement.specifier, (
            f"{name}=={version} no cumple {requirement.specifier} {location}"
        )


def check_runtime_lock(pyproject, lock_name):
    entries = read_lock(lock_name)
    project = pyproject["project"]
    groups = {"": list(project["dependencies"])}
    forbidden = {"rastro-cl", "rastro"}
    if lock_name == "image.lock":
        for extra in ("code", "mysql", "llm"):
            groups[extra] = project["optional-dependencies"][extra]
    else:
        forbidden.update({"semgrep", "openai", "pymysql"})
        hatchling = Requirement((REQUIREMENTS / "action.in").read_text(encoding="utf-8").strip())
        assert canonicalize_name(hatchling.name) == "hatchling", "Falta hatchling en action.in"
        expected = pinned_version(hatchling)
        for source, pins in ((lock_name, entries), ("build.lock", read_lock("build.lock"))):
            versions = {version for _, version in pins.get("hatchling", ())}
            assert versions == {expected}, f"El pin de hatchling en {source} difiere de action.in"
        groups[""].append(str(hatchling))

    unexpected = entries.keys() & forbidden
    assert not unexpected, f"Dependencias prohibidas en {lock_name}: {sorted(unexpected)}"
    for environment in ENVIRONMENTS:
        for extra, dependencies in groups.items():
            marker_environment = environment | {"extra": extra}
            for dependency in dependencies:
                check_dependency(Requirement(dependency), entries, marker_environment, lock_name)


@pytest.mark.parametrize("lock_name", LOCK_NAMES)
def test_runtime_lock_header(lock_name):
    lines = (REQUIREMENTS / lock_name).read_text(encoding="utf-8").splitlines()
    for line in takewhile(lambda line: line.startswith("#"), lines):
        tokens = line[1:].split()
        if tokens[:3] == ["uv", "pip", "compile"]:
            assert {"--universal", "--generate-hashes"} <= set(tokens)
            output = f"requirements/{lock_name}"
            assert any(
                tokens[i:i + 2] in (["-o", output], ["--output-file", output])
                or token == f"--output-file={output}"
                for i, token in enumerate(tokens)
            ), f"Falta el archivo de salida {output} en la cabecera"
            return
    pytest.fail(f"Falta el comando uv pip compile en la cabecera de {lock_name}")


@pytest.mark.parametrize("lock_name", LOCK_NAMES)
def test_runtime_lock(pyproject, lock_name):
    check_runtime_lock(pyproject, lock_name)


@pytest.mark.parametrize("lock_name", LOCK_NAMES)
def test_new_dependency_requires_lock_update(pyproject, lock_name):
    pyproject["project"]["dependencies"].append("synthetic-lock-probe>=1")
    with pytest.raises(AssertionError, match=r"Falta synthetic-lock-probe en .* para linux"):
        check_runtime_lock(pyproject, lock_name)


@pytest.mark.parametrize("lock_name", LOCK_NAMES)
def test_raised_minimum_requires_lock_update(pyproject, lock_name):
    pyproject["project"]["dependencies"].append("typer>=9999")
    with pytest.raises(AssertionError, match=r"typer==\S+ no cumple >=9999 en .* para linux"):
        check_runtime_lock(pyproject, lock_name)
