import re
from pathlib import Path

from packaging.requirements import Requirement
from packaging.version import Version

LOCK = Path(__file__).resolve().parents[2] / "requirements" / "build.lock"
SHA256 = re.compile(r"(?<!\S)--hash=sha256:[0-9a-fA-F]{64}(?!\S)")


def test_build_lock_header():
    lines = LOCK.read_text(encoding="utf-8").splitlines()
    for line in lines:
        if not line.startswith("#"):
            break
        if line.removeprefix("#").strip().startswith("uv pip compile requirements/build.in "):
            flags = line.split()
            assert {"--universal", "--generate-hashes", "--exclude-newer"} <= set(flags)
            return
    raise AssertionError("Falta el comando de generación en la cabecera de build.lock")


def test_build_lock_pins_and_hashes():
    lock = re.sub(r"\\\n\s*", " ", LOCK.read_text(encoding="utf-8"))
    minimum_versions = {"hatchling": Version("1.27"), "twine": Version("6.1")}
    found = set()
    for line in lock.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        match = SHA256.search(line)
        assert match, f"Falta un hash SHA-256 en {line}"
        requirement = Requirement(line[: match.start()].rstrip())
        pins = list(requirement.specifier)
        assert len(pins) == 1 and pins[0].operator == "==", f"Falta una versión fija en {line}"
        assert "*" not in pins[0].version, f"La versión contiene un comodín en {line}"

        name = requirement.name.lower()
        found.add(name)
        if name in minimum_versions:
            minimum = minimum_versions[name]
            assert Version(pins[0].version) >= minimum, f"{name} debe ser ≥ {minimum}"

    assert minimum_versions.keys() <= found, "Faltan herramientas en build.lock"
