import re
from collections import Counter
from hashlib import sha256
from pathlib import Path

HOLDOUT = Path(__file__).resolve().parents[2] / "eval" / "code_sample" / "holdout"
MANIFEST = HOLDOUT / "MANIFEST.sha256"
LABEL = re.compile(
    r"(?:#|//)\s*expect:\s*(pii_in_logs|pii_to_third_party|none|out_of_scope)"
    r"(\s+sensitive)?\s*$"
)
POSITIVE = {"pii_in_logs", "pii_to_third_party"}
WEB_SUFFIXES = {".js", ".ts", ".tsx"}


def _holdout_files():
    return (
        path
        for path in HOLDOUT.rglob("*")
        if path != MANIFEST
        and path.is_file()
        and "__pycache__" not in path.relative_to(HOLDOUT).parts[:-1]
    )


def test_holdout_labels_and_canaries():
    counts = Counter()
    labeled_suffixes = set()
    sensitive = 0
    canaries = 0

    for path in _holdout_files():
        if path.suffix != ".py" and path.suffix not in WEB_SUFFIXES:
            continue

        source = path.read_text(encoding="utf-8")
        relative = path.relative_to(HOLDOUT).as_posix()
        canaries += source.count("CANARIO-7f3a")
        if path.suffix == ".py":
            compile(source, relative, "exec")

        for number, line in enumerate(source.splitlines(), start=1):
            if "expect:" not in line:
                continue

            location = f"{relative}:{number}"
            match = LABEL.search(line)
            assert match and line.count("expect:") == 1, f"{location} Etiqueta inválida"
            assert "(" in line[:match.start()], f"{location} Etiqueta fuera de una llamada"

            kind, sensitivity = match.groups()
            if sensitivity:
                assert kind in POSITIVE, f"{location} Sensibilidad en una etiqueta no positiva"
                sensitive += 1
            counts[kind] += 1
            labeled_suffixes.add(path.suffix)

    assert counts["pii_in_logs"] >= 5, counts
    assert counts["pii_to_third_party"] >= 5, counts
    assert sum(counts[kind] for kind in POSITIVE) >= 13, counts
    assert sensitive >= 3, sensitive
    assert counts["none"] >= 8, counts
    assert ".py" in labeled_suffixes, labeled_suffixes
    assert WEB_SUFFIXES & labeled_suffixes, labeled_suffixes
    assert canaries >= 2, canaries


def test_holdout_matches_manifest():
    files = sorted((path.relative_to(HOLDOUT).as_posix(), path) for path in _holdout_files())
    expected_lines = []
    for relative, path in files:
        content = path.read_bytes().replace(b"\r\n", b"\n")
        expected_lines.append(f"{sha256(content).hexdigest()}  {relative}\n")

    expected = "".join(expected_lines).encode("utf-8")
    assert MANIFEST.read_bytes().replace(b"\r\n", b"\n") == expected
