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
        dismissal=dict(scope="column", reason=text),
    )
    recommended = make_column(findings=[], recommendations=["-cmd", "-cmd"])
    scan = make_scan(
        make_table(text, text, [marked, recommended]),
        recommendations=[dict(id="-cmd", title=text, text=text)],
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
        "identifier", "0.9", "name", "", "", "", "true", "'" + text, "",
    ]
    assert second[7] == "" and second[11:13] == ["'-cmd", "false"]
    assert all(item not in decoded for item in SENTINELS)
