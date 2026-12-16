import re
from pathlib import Path

import pytest

from rastro.code.runner import SemgrepNotFound

SOURCE_DIR = Path(__file__).resolve().parents[2] / "src" / "rastro"
LEGACY_INSTALL = re.compile(r'\bpip\s+install\s+(?:"?rastro\b(?!-)|-e\s+")')


@pytest.mark.parametrize("package", ['rastro[code]', '"rastro[mysql]"', 'rastro', '-e ".[llm]"'])
def test_detects_legacy_install_messages(package):
    assert LEGACY_INSTALL.search(f"Instala: pip install {package}")


@pytest.mark.parametrize("package", ['rastro-cl[code]', '"rastro-cl[mysql]"', 'rastro-cl'])
def test_accepts_distribution_install_messages(package):
    assert LEGACY_INSTALL.search(f"Instala: pip install {package}") is None


def test_cli_source_has_no_legacy_install_messages():
    matches = [
        f"{path.relative_to(SOURCE_DIR)}:{line_number}"
        for path in sorted(SOURCE_DIR.rglob("*.py"))
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1)
        if LEGACY_INSTALL.search(line)
    ]
    assert not matches, "Mensajes de instalación obsoletos en " + ", ".join(matches)


def test_semgrep_not_found_install_message():
    assert str(SemgrepNotFound()) == (
        'Para escanear código instala rastro-cl[code]: pip install "rastro-cl[code]".'
    )
