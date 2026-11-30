import csv
import io

import pytest

from tests.unit.report.scans import SENTINELS, make_column, make_scan, make_table


@pytest.mark.parametrize("prefix", ["=", "+", "-", "@", "\t", "\r"])
def test_csv_quotes_text_and_preserves_values(prefix):
    from rastro.report.csv_report import render_csv

    text = prefix + "1+1"
    marked = make_column(
        text + "\ncliente", data_type=text, categories=["identifier", "identifier"],
        recommendations=[text, text], dismissal=dict(scope="column", reason=text),
    )
    scan = make_scan(
        make_table(text, text, [marked, make_column(findings=[])]),
        recommendations=[dict(id=text, title="demo", text="demo")],
    )
    output = render_csv(scan)
    assert output.startswith(b"\xef\xbb\xbf") and output.endswith(b"\r\n")
    decoded = output.decode("utf-8-sig")
    header, first, second = csv.reader(io.StringIO(decoded, newline=""))
    assert header == (
        "schema table column data_type status sensitive categories max_confidence detectors "
        "risk_score risk_level recommendations dismissed dismissal_reason llm_outcome"
    ).split()
    assert first == [
        "'" + text, "'" + text, "'" + text + "\ncliente", "'" + text, "personal", "false",
        "identifier", "0.9", "name", "", "", "'" + text, "true", "'" + text, "",
    ]
    assert second[7] == "" and second[12] == "false"
    assert all(item not in decoded for item in SENTINELS)
