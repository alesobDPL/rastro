import io
import subprocess
import sys
import tarfile
from pathlib import Path
from zipfile import ZipFile

import pytest

ROOT = Path(__file__).resolve().parents[2]
CHECKER = Path(__file__).with_name("check_dist.py")
VERSION = "0.1.0rc1"
DIST_INFO = f"rastro_cl-{VERSION}.dist-info"
LICENSES = ("LICENSE", "NOTICE", "src/rastro/llm/names/SOURCE.txt")


def _check(dist_dir, *args):
    return subprocess.run(
        [sys.executable, "-I", str(CHECKER), str(dist_dir), *args],
        cwd=dist_dir,
        capture_output=True,
        text=True,
        check=False,
    )


def _make_distributions(
    dist_dir,
    *,
    omit_wheel="",
    omit_sdist="",
    extra_sdist="",
    sdist_version=VERSION,
    second_wheel=False,
):
    source = ROOT / "src" / "rastro"
    package_files = {
        path.relative_to(ROOT).as_posix()
        for path in source.rglob("*")
        if path.is_file() and path.suffix in {".py", ".yml", ".txt", ".csv", ".j2"}
    }
    wheel_files = {name.removeprefix("src/") for name in package_files}
    wheel_files.update(f"{DIST_INFO}/licenses/{name}" for name in LICENSES)
    wheel_files.update(f"{DIST_INFO}/{name}" for name in ("WHEEL", "METADATA", "RECORD"))
    wheel = dist_dir / f"rastro_cl-{VERSION}-py3-none-any.whl"
    with ZipFile(wheel, "w") as archive:
        for name in sorted(wheel_files - {omit_wheel}):
            archive.writestr(name, b"contenido sintetico\n")
    if second_wheel:
        (dist_dir / "rastro_cl-0.2.0-py3-none-any.whl").write_bytes(wheel.read_bytes())

    sdist_files = package_files | {
        "LICENSE",
        "NOTICE",
        "README.md",
        "pyproject.toml",
        "PKG-INFO",
        ".gitignore",
    }
    if extra_sdist:
        sdist_files.add(extra_sdist)
    prefix = f"rastro_cl-{sdist_version}"
    with tarfile.open(dist_dir / f"{prefix}.tar.gz", "w:gz") as archive:
        for name in sorted(sdist_files - {omit_sdist}):
            content = b"contenido sintetico\n"
            member = tarfile.TarInfo(f"{prefix}/{name}")
            member.size = len(content)
            archive.addfile(member, io.BytesIO(content))


def test_accepts_synthetic_distributions(tmp_path):
    _make_distributions(tmp_path)

    result = _check(tmp_path)

    assert result.returncode == 0, result.stderr
    assert not result.stderr


@pytest.mark.parametrize(
    ("changes", "diagnostic"),
    [
        ({"omit_wheel": f"{DIST_INFO}/licenses/NOTICE"}, f"{DIST_INFO}/licenses/NOTICE"),
        (
            {"omit_wheel": f"{DIST_INFO}/licenses/src/rastro/llm/names/SOURCE.txt"},
            f"{DIST_INFO}/licenses/src/rastro/llm/names/SOURCE.txt",
        ),
        ({"omit_wheel": "rastro/detection/rules/categories.yml"}, "categories.yml"),
        ({"omit_wheel": "rastro/__init__.py"}, "rastro/__init__.py"),
        ({"omit_sdist": "src/rastro/llm/names/SOURCE.txt"}, "src/rastro/llm/names/SOURCE.txt"),
        ({"extra_sdist": "tests/x.py"}, "tests/x.py"),
        ({"extra_sdist": ".env"}, ".env"),
        ({"sdist_version": "0.2.0"}, VERSION),
        ({"second_wheel": True}, "wheel"),
    ],
)
def test_rejects_discrepancies(tmp_path, changes, diagnostic):
    _make_distributions(tmp_path, **changes)

    result = _check(tmp_path)

    assert result.returncode == 1, result.stderr
    assert len(result.stderr.splitlines()) == 1, result.stderr
    assert diagnostic in result.stderr
    assert str(tmp_path) not in result.stderr
    assert str(ROOT) not in result.stderr


def test_reports_each_discrepancy(tmp_path):
    _make_distributions(tmp_path, omit_sdist="NOTICE", extra_sdist="tests/x.py")

    result = _check(tmp_path)

    assert result.returncode == 1, result.stderr
    lines = result.stderr.splitlines()
    assert len(lines) == 2, result.stderr
    assert sum("NOTICE" in line for line in lines) == 1
    assert sum("tests/x.py" in line for line in lines) == 1


def test_rebuilds_real_distribution(tmp_path):
    pytest.importorskip("build")
    pytest.importorskip("hatchling.__about__", minversion="1.27")
    build = subprocess.run(
        [sys.executable, "-m", "build", "--no-isolation", "--outdir", str(tmp_path)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert build.returncode == 0, build.stdout + build.stderr

    result = _check(tmp_path, "--rebuild-from-sdist")
    assert result.returncode == 0, result.stderr

    (wheel,) = tmp_path.glob("*.whl")
    with ZipFile(wheel) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
    metadata = next(name for name in files if name.endswith(".dist-info/entry_points.txt"))
    record = next(name for name in files if name.endswith(".dist-info/RECORD"))
    del files[metadata]
    files[record] = b"registro sintetico\n"
    files["rastro/__init__.py"] += b"\n# cambio sintetico\n"
    files["rastro/extra.txt"] = b"contenido sintetico\n"
    with ZipFile(wheel, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)

    result = _check(tmp_path, "--rebuild-from-sdist")
    assert result.returncode == 1, result.stderr
    lines = result.stderr.splitlines()
    assert len(lines) == 3, result.stderr
    for name in (metadata, "rastro/__init__.py", "rastro/extra.txt"):
        assert sum(name in line for line in lines) == 1, result.stderr
    assert record not in result.stderr
