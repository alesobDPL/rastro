import re
from collections import Counter
from os import walk
from pathlib import Path

SAMPLE_DIR = Path(__file__).resolve().parents[2] / "eval" / "code_sample"
SOURCE_SUFFIXES = {".py", ".js", ".jsx", ".ts", ".tsx"}
POSITIVE_KINDS = {"pii_in_logs", "pii_to_third_party"}
EXPECTATION = re.compile(
    r"(?:#|//)\s*expect:\s*(pii_in_logs|pii_to_third_party|none|out_of_scope)"
    r"(\s+sensitive)?\s*$"
)


def test_code_sample_dev():
    counts = Counter()
    sensitive_count = 0
    canary_count = 0

    for directory, subdirectories, filenames in walk(SAMPLE_DIR):
        folder = Path(directory)
        if folder == SAMPLE_DIR and "holdout" in subdirectories:
            subdirectories.remove("holdout")

        for filename in filenames:
            path = folder / filename
            if path.suffix not in SOURCE_SUFFIXES:
                continue

            relative_path = path.relative_to(SAMPLE_DIR)
            source = path.read_text(encoding="utf-8")
            if path.suffix == ".py":
                compile(source, str(relative_path), "exec")

            canary_count += source.count("CANARIO-7f3a")
            for line_number, line in enumerate(source.splitlines(), start=1):
                if "expect:" not in line:
                    continue

                location = f"{relative_path}:{line_number}"
                match = EXPECTATION.search(line)
                assert match and line.count("expect:") == 1, f"{location}: etiqueta inválida"
                comment = "#" if path.suffix == ".py" else "//"
                assert match[0].startswith(comment), f"{location}: comentario inválido"
                assert "(" in line[: match.start()], f"{location}: falta la llamada en la línea"

                kind, sensitive = match.groups()
                counts[kind] += 1
                if sensitive:
                    assert kind in POSITIVE_KINDS, f"{location}: sensibilidad en etiqueta negativa"
                    sensitive_count += 1

    assert sum(counts[kind] for kind in POSITIVE_KINDS) >= 30, f"Positivos insuficientes: {counts}"
    assert counts["pii_in_logs"] >= 11, f"Positivos en logs insuficientes: {counts['pii_in_logs']}"
    assert counts["pii_to_third_party"] >= 11, (
        f"Positivos hacia terceros insuficientes: {counts['pii_to_third_party']}"
    )
    assert sensitive_count >= 6, f"Positivos sensibles insuficientes: {sensitive_count}"
    assert counts["none"] >= 18, f"Trampas insuficientes: {counts['none']}"
    assert counts["out_of_scope"] >= 3, (
        f"Casos fuera de alcance insuficientes: {counts['out_of_scope']}"
    )
    assert canary_count >= 6, f"Canarios insuficientes: {canary_count}"
