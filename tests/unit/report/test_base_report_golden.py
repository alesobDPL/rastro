from pathlib import Path

import pytest
from typer.testing import CliRunner

from rastro.cli import app
from tests.unit.report.scans import ODD_NAME, make_column, make_scan, make_table

GOLDEN_DIR = Path(__file__).with_name("golden")
TWO_TABLES = make_scan(make_table(), make_table("pedidos", columns=[make_column(ODD_NAME)]))
CASES = {
    "base_report.html": TWO_TABLES,
    "base_report.md": TWO_TABLES,
    "base_report.csv": TWO_TABLES,
    "single_table.html": make_scan(make_table()),
    "no_tables.html": make_scan(),
}


@pytest.mark.parametrize("filename", CASES)
def test_base_report_matches_golden(filename, tmp_path):
    scan_file = tmp_path / "scan.json"
    scan_file.write_text(CASES[filename].to_json(), encoding="utf-8")
    fmt = Path(filename).suffix[1:]

    result = CliRunner().invoke(app, ["report", str(scan_file), "-f", fmt])

    assert result.exit_code == 0, result.output
    actual = result.stdout_bytes
    expected = (GOLDEN_DIR / filename).read_bytes()
    assert actual.replace(b"\r\n", b"\n") == expected.replace(b"\r\n", b"\n")
    if fmt == "csv":
        # ODD_NAME ocupa dos líneas físicas dentro de su registro CSV.
        header, first_row, _, second_row = actual.splitlines(keepends=True)
        for line in (header, first_row, second_row):
            assert line.endswith(b"\r\n")
