import hashlib
import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "docker/image/verify_wheel.py"
WHEEL = "demo-1-py3-none-any.whl"
SDIST = "demo-1.tar.gz"
DATA = b"contenido sintetico"
DIGEST = hashlib.sha256(DATA).hexdigest()


def verify(root):
    return subprocess.run(
        [sys.executable, "-I", SCRIPT, "./dist"], cwd=root, capture_output=True, encoding="utf-8"
    )


@pytest.mark.parametrize("entry", ["  ", "  ./", "  dist/", " *", " *dist/"])
def test_checksum_by_basename(tmp_path, entry):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / WHEEL).write_bytes(DATA)
    (dist / SDIST).write_bytes(DATA)
    sums = f"{DIGEST}  {SDIST}\n{DIGEST.upper()}{entry}{WHEEL}\n"
    (dist / "SHA256SUMS").write_text(sums, encoding="utf-8")
    result = verify(tmp_path)
    assert result.returncode == 0, result.stderr
    assert result.stdout == os.path.join("./dist", WHEEL) + "\n"
    assert result.stderr == ""


@pytest.mark.parametrize("problem", ["mismatch", "no_sums", "zero", "two", "missing_line"])
def test_invalid_dist(tmp_path, problem):
    dist = tmp_path / "dist"
    dist.mkdir()
    if problem != "zero":
        (dist / WHEEL).write_bytes(b"alterado" if problem == "mismatch" else DATA)
    if problem == "two":
        (dist / "otro.whl").write_bytes(DATA)
    if problem != "no_sums":
        name = SDIST if problem == "missing_line" else WHEEL
        (dist / "SHA256SUMS").write_text(f"{DIGEST}  {name}", encoding="utf-8")
    result = verify(tmp_path)
    assert result.returncode == 1
    assert result.stdout == ""
    assert len(result.stderr.splitlines()) == 1
    assert str(tmp_path) not in result.stderr
    if problem == "mismatch":
        assert result.stderr == "El SHA-256 del wheel no coincide con SHA256SUMS.\n"
