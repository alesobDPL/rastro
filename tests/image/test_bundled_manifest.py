import csv
import io
import re
from pathlib import Path, PureWindowsPath
from runpy import run_path

IMAGE = Path(__file__).resolve().parents[2] / "docker/image"
LICENSES = IMAGE / "licenses"
DIST = r"[a-z0-9]+(?:-[a-z0-9]+)*"
URL = r"https://[^/\s]+(?:/\S*)?"


def test_bundled_manifest():
    valid_expression = run_path(str(IMAGE / "third_party_notices.py"))["valid_expression"]
    raw = (LICENSES / "bundled.csv").read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf") and b"\r" not in raw
    content = raw.decode("utf-8")
    header, *rows = csv.reader(io.StringIO(content), strict=True)
    assert header == "distribution,path,sha256,project,version,license,source".split(",")
    canonical = io.StringIO()
    csv.writer(canonical, lineterminator="\n").writerows([header, *rows])
    assert canonical.getvalue() == content
    paths = [row[1] for row in rows]
    assert len(paths) == 41
    assert paths == sorted(set(paths))
    projects = set()
    for owner, path, digest, project, version, license_id, source in rows:
        assert re.fullmatch(DIST, owner)
        assert not PureWindowsPath(path).anchor and "\\" not in path
        assert not {"", ".", ".."}.intersection(path.split("/"))
        assert re.fullmatch(r"[a-f0-9]{64}", digest)
        assert re.fullmatch(r"[a-z0-9][a-z0-9._+-]*", project)
        assert re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+~-]*", version)
        assert valid_expression(license_id), path
        assert all(re.fullmatch(URL, url) for url in source.split(" "))
        assert owner == ("semgrep" if path.startswith("semgrep/bin/") else "psycopg-binary")
        projects.add(f"{project}-{version}.txt")
    assert sum(p.startswith("semgrep/bin/libs/") for p in paths) == 26
    assert "semgrep/bin/semgrep-core" in paths
    assert sum(p.startswith("psycopg_binary.libs/") for p in paths) == 14
    assert {p.name for p in (LICENSES / "projects").iterdir()} == projects


def test_license_texts_and_layout():
    assert {p.name for p in LICENSES.iterdir()} == {"bundled.csv", "projects", "dists", "extra"}
    for directory in ("projects", "dists", "extra"):
        for path in (LICENSES / directory).iterdir():
            assert path.is_file() and not path.is_symlink(), path.name
            if directory != "projects":
                assert re.fullmatch(DIST + r"\.txt", path.name)
            origins, separator, body = path.read_text(encoding="utf-8").partition("\n\n")
            assert separator and body.split("\n", 1)[0].strip(), path.name
            assert all(re.fullmatch("Origen: " + URL, line) for line in origins.split("\n")), (
                path.name
            )
