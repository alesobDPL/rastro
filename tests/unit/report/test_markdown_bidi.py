import pytest
import yaml

from rastro.report.markdown import render_markdown
from rastro.report.view import build_view
from tests.unit.report.scans import make_column, make_scan, make_table

BIDI_CODE_POINTS = (
    0x200E, 0x200F,
    0x202A, 0x202B, 0x202C, 0x202D, 0x202E,
    0x2066, 0x2067, 0x2068, 0x2069,
)


@pytest.mark.parametrize("code_point", BIDI_CODE_POINTS, ids=lambda value: f"U+{value:04X}")
def test_markdown_neutralizes_bidi_and_preserves_yaml_names(code_point):
    control = chr(code_point)
    schema, table, column = f"es{control}q", f"té{control}ab", f"c{control}ol````"
    scan = make_scan(make_table(table, schema, [make_column(column)]))
    output = render_markdown(build_view(scan))

    assert all(chr(value) not in output for value in BIDI_CODE_POINTS)
    prose, yaml_section = output.split("\n## Fragmentos YAML\n\n", 1)
    assert "### es\uFFFDq · té\uFFFDab" in prose.splitlines()
    escaped_column = "c\uFFFDol" + "\\`" * 4
    assert f"| {escaped_column} | text |" in prose

    opening, *fragment_lines, closing = yaml_section.splitlines()
    assert opening == "`````yaml"
    assert closing == "`````"
    fragment = "\n".join(fragment_lines)
    assert fragment.count(f"\\u{code_point:04X}") == 3
    assert yaml.safe_load(fragment) == {
        "not_personal": [{"schema": schema, "table": table, "column": column, "reason": ""}],
    }


def test_markdown_preserves_yaml_bytes_and_prose_escapes_without_bidi():
    column = "té|`*_<>\\[]()!#&\n\r\tend"
    scan = make_scan(make_table(columns=[make_column(column)]))
    view = build_view(scan)
    prose, yaml_section = render_markdown(view).split("\n## Fragmentos YAML\n\n", 1)

    escaped_column = r"té\|\`\*\_\<\>\\\[\]\(\)\!\#\&" + "   end"
    assert f"| {escaped_column} | text |" in prose

    (fragment,) = view.yaml_fragments
    assert "té" in fragment
    assert yaml_section.encode() == f"```yaml\n{fragment}```\n".encode()
