import json
import re
from datetime import UTC, datetime
from html.parser import HTMLParser

import pytest
import yaml

from rastro.config import RastroConfig
from rastro.migrations.markdown import MARKER, coverage_counts, render_markdown, table_mark_columns
from rastro.migrations.models import (
    Classification,
    FileStatus,
    MigrationCheck,
    MigrationColumn,
    MigrationFile,
    MigrationSettings,
    MigrationSummary,
    Unrecognized,
)
from rastro.models import Category, Status


def make_column(**overrides):
    return MigrationColumn.model_validate(
        {
            "path": "migrations/changes.sql",
            "line": 3,
            "schema": "tenant",
            "table": "accounts",
            "column": "email_address",
            "data_type": "varchar(64)",
            "operation": "create_table",
            "status": Status.PERSONAL,
            "sensitive": False,
            "categories": [Category.CONTACT],
            "subcategories": [],
            "rule_ids": [],
            "classification": Classification.UNCLASSIFIED,
            "declared_category": None,
            "classified_in_this_pr": False,
        }
        | overrides
    )


def make_check(columns=(), files=(), *, outcome="warn", fail_on="sensitive"):
    now = datetime(2026, 12, 14, tzinfo=UTC)
    unclassified = [c for c in columns if c.classification == Classification.UNCLASSIFIED]
    return MigrationCheck(
        schema_version="1",
        rastro_version="1.2.3",
        started_at=now,
        finished_at=now,
        settings=MigrationSettings(
            dialect="postgres",
            default_schema="public",
            fail_on=fail_on,
            include=[],
            config=None,
            base_config_sha256=None,
        ),
        files=list(files),
        columns=list(columns),
        summary=MigrationSummary(
            files=len(files),
            analyzed_files=sum(f.status == FileStatus.ANALYZED for f in files),
            columns_seen=len(columns) + 12,
            personal=sum(c.status == Status.PERSONAL for c in columns),
            sensitive=sum(c.sensitive for c in columns),
            ambiguous=sum(c.status == Status.AMBIGUOUS for c in columns),
            unclassified=len(unclassified),
            unclassified_sensitive=sum(
                c.sensitive and c.status == Status.PERSONAL for c in unclassified
            ),
            outcome=outcome,
        ),
    )


def split_yaml(markdown):
    match = re.search(r"^(`{3,})yaml\n(.*?)^\1$", markdown, re.MULTILINE | re.DOTALL)
    assert match is not None
    return match[1], match[2], markdown[: match.start()] + markdown[match.end() :]


class CodeParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = set()
        self.code = []
        self.outside_code = []
        self.in_code = False

    def handle_starttag(self, tag, attrs):
        self.tags.add(tag)
        if tag == "code":
            self.in_code = True

    def handle_endtag(self, tag):
        if tag == "code":
            self.in_code = False

    def handle_data(self, data):
        (self.code if self.in_code else self.outside_code).append(data)


@pytest.mark.parametrize(
    ("outcome", "fail_on", "result"),
    [
        ("pass", "sensitive", "Sin pendientes"),
        ("warn", "none", "Advertencia"),
        ("fail", "sensitive", "Falla por política `fail-on: sensitive`"),
        ("fail", "personal", "Falla por política `fail-on: personal`"),
    ],
)
def test_result_title_marker_and_footer_with_empty_sections(outcome, fail_on, result):
    markdown = render_markdown(make_check(outcome=outcome, fail_on=fail_on))

    assert MARKER == "<!-- rastro-privacy-ci -->" == markdown.splitlines()[0]
    assert "Privacy CI · rastro" in markdown
    assert f"**{result}**" in markdown.splitlines()
    assert "1.2.3" in markdown
    assert "Solo se leyeron nombres y tipos; ningún valor" in markdown
    assert "### " not in markdown


@pytest.mark.parametrize(("outcome", "omitted", "unrecognized", "title"), [
    ("pass", 0, 0, "Sin pendientes"),
    ("pass", 1, 0, "Sin pendientes en lo analizado · 1 archivo omitido"),
    ("pass", 0, 2, "Sin pendientes en lo analizado · 2 sentencias no reconocidas"),
    ("pass", 2, 1, "Sin pendientes en lo analizado · 2 archivos omitidos"
                   " · 1 sentencia no reconocida"),
    ("warn", 1, 0, "Advertencia · 1 archivo omitido"),
    ("fail", 0, 1, "Falla por política `fail-on: sensitive` · 1 sentencia no reconocida"),
])
def test_coverage_header(outcome, omitted, unrecognized, title):
    files = [
        MigrationFile(path=f"omitted_{n}.sql", status="skipped_limit", statements=0,
                      unrecognized=[])
        for n in range(omitted)
    ] + [
        MigrationFile(path=f"analyzed_{n}.sql", status="analyzed", statements=1,
                      unrecognized=[Unrecognized(line=1, kind="unparsed")])
        for n in range(unrecognized)
    ]
    check = make_check(files=files, outcome=outcome)
    assert f"**{title}**" in render_markdown(check).splitlines()
    assert coverage_counts(check) == (omitted, unrecognized)


def test_table_mark_section_filters_and_escapes_columns():
    def marked(name, **kwargs):
        return make_column(column=name, classification=Classification.MARKED_NOT_PERSONAL, **kwargs)

    covered = marked("covered@table")
    check = make_check([
        covered, marked("explicit_mark"), marked("new_mark", classified_in_this_pr=True),
        marked("ambiguous", status=Status.AMBIGUOUS), make_column(),
    ])
    marks = {("tenant", "accounts", "explicit_mark")}
    heading = "### Cubiertas por marca de tabla"
    assert table_mark_columns(check, None) == []
    assert heading not in render_markdown(check)
    assert table_mark_columns(check, marks) == [covered]
    before, section = render_markdown(check, column_marks=marks).split(heading)
    section, _ = section.split("### Fragmento listo para pegar")
    assert section.startswith(
        "\n\nColumnas que rastro detecta como personales en tablas marcadas como `not_personal`. "
        "Revisa que la marca de tabla siga siendo correcta.\n\n<table>"
    )
    assert "<code>new_mark</code>" in before.split("### Clasificadas en este PR")[1]
    assert "<code>covered&#64;table</code>" in section and "<td>contact</td>" in section
    for name in ("explicit_mark", "new_mark", "ambiguous", "email_address"):
        assert name not in section


def test_table_mark_section_row_limit():
    columns = [
        make_column(column=f"covered_{n}", classification=Classification.MARKED_NOT_PERSONAL)
        for n in range(10)
    ]
    check = make_check(columns, outcome="pass")
    full = render_markdown(check, column_marks=set())
    assert full.count("<code>covered_") == 10
    clipped = render_markdown(check, column_marks=set(), max_chars=len(full) - 1)
    assert clipped.count("<code>covered_") == 9
    assert "… y 1 más (ver el JSON del job)" in clipped


def test_format_characters_visible_in_markdown_and_preserved_in_yaml_and_json():
    chars = "\u202e\u200b\U000e0001\u00ad"
    column = make_column(column="email" + chars, table="people" + chars, path=f"m/{chars}.sql")
    check = make_check([column])
    markdown = render_markdown(check)
    assert all(char not in markdown for char in chars)
    visible = "&#92;u202e&#92;u200b&#92;U000e0001&#92;u00ad"
    assert f"<code>email{visible}</code>" in markdown
    assert f"<code>tenant.people{visible}</code>" in markdown
    assert f"<code>m&#47;{visible}.sql</code>" in markdown
    _, fragment, _ = split_yaml(markdown)
    entry, = yaml.safe_load(fragment)["personal"]
    assert r"\u202e\u200b\U000e0001\u00ad" in fragment
    assert (entry["table"], entry["column"]) == (column.table, column.column)
    record, = json.loads(check.to_json())["columns"]
    assert (record["path"], record["table"], record["column"]) == (
        column.path, column.table, column.column,
    )


@pytest.mark.parametrize("classified_in_this_pr", [False, True])
def test_classified_ambiguous_column_is_not_pending(classified_in_this_pr):
    column = make_column(
        column="possible_data",
        status=Status.AMBIGUOUS,
        classification=Classification.MARKED_NOT_PERSONAL,
        classified_in_this_pr=classified_in_this_pr,
    )

    markdown = render_markdown(make_check([column], outcome="pass"))

    assert "Sin pendientes" in markdown
    assert "### Por revisar" not in markdown
    assert ("### Clasificadas en este PR" in markdown) == classified_in_this_pr
    assert markdown.count("<code>possible_data</code>") == int(classified_in_this_pr)


def test_sections_counts_and_paste_ready_config():
    columns = [
        make_column(categories=[Category.FINANCIAL, Category.CONTACT]),
        make_column(column="health_flag", sensitive=True, categories=[Category.CONTACT]),
        make_column(column="possible_data", status=Status.AMBIGUOUS, sensitive=True),
        make_column(
            column="declared_here",
            classification=Classification.DECLARED_PERSONAL,
            declared_category=Category.IDENTIFIER,
            classified_in_this_pr=True,
        ),
        make_column(
            column="marked_here",
            classification=Classification.MARKED_NOT_PERSONAL,
            classified_in_this_pr=True,
        ),
        make_column(
            column="declared_before",
            classification=Classification.DECLARED_PERSONAL,
            declared_category=Category.CONTACT,
        ),
    ]
    files = [
        MigrationFile(
            path="history/analyzed.sql",
            status="analyzed",
            statements=1,
            unrecognized=[Unrecognized(line=17, kind="create_as")],
        ),
        MigrationFile(
            path="history/omitted.sql", status="skipped_limit", statements=0, unrecognized=[]
        ),
    ]
    markdown = render_markdown(make_check(columns, files))

    headings = (
        "### Sin clasificar",
        "### Por revisar",
        "### Clasificadas en este PR",
        "### Fragmento listo para pegar",
        "### Archivos omitidos",
        "### Sentencias no reconocidas",
    )
    positions = [markdown.index(heading) for heading in headings]
    assert positions == sorted(positions)
    summary = markdown[: positions[0]].lower()
    for label, count in [
        ("archivos", 2),
        ("analizados", 1),
        ("columnas", 18),
        ("personales", 5),
        ("sensibles", 2),
        ("ambiguas", 1),
        ("sin clasificar", 3),
        ("sensibles sin clasificar", 1),
    ]:
        assert f"{label}: {count}" in summary
    assert "<code>migrations&#47;changes.sql</code>:3" in markdown
    assert "<code>tenant.accounts</code>" in markdown
    assert "<code>varchar&#40;64&#41;</code>" in markdown
    assert "<code>possible_data</code>" in markdown[positions[1] : positions[2]]
    classified = markdown[positions[2] : positions[3]]
    assert "<code>declared_here</code>" in classified
    assert "<code>marked_here</code>" in classified
    assert "declared_before" not in markdown
    assert "<code>history&#47;omitted.sql</code>" in markdown[positions[4] : positions[5]]
    assert "<code>history&#47;analyzed.sql</code>:17" in markdown[positions[5] :]

    _, fragment, _ = split_yaml(markdown)
    config = RastroConfig.model_validate({"version": 1, **yaml.safe_load(fragment)})
    assert [(p.schema_name, p.table, p.column, p.category, p.reason) for p in config.personal] == [
        ("tenant", "accounts", "email_address", Category.CONTACT, "COMPLETAR"),
        ("tenant", "accounts", "health_flag", Category.SENSITIVE, "COMPLETAR"),
    ]


def test_hostile_values_in_code_and_quoted_yaml_with_dynamic_fence():
    hostile = "a`b|c<script>x</script>@usuario::error::%0A\n\r\t\x7f\x85"
    column = make_column(
        schema='*schema_[link]#123 &" \\ 😀\u2028',
        table="table````four",
        column=hostile,
        path="migrations/" + hostile + ".sql",
        data_type="https://example.invalid/(. _ - ,)+?=",
    )
    text = render_markdown(make_check([column]))
    fence, fragment, outside_fence = split_yaml(text)

    assert fence == "`````"
    parsed = CodeParser()
    parsed.feed(outside_fence)
    assert parsed.tags <= {"code", "br", "table", "tr", "td", "th", "details", "summary", "sub"}
    outside_code = "".join(parsed.outside_code)
    for value in ("@usuario", "<script", "|", "table````four", "example.invalid", "schema_"):
        assert value not in outside_code
    assert "&#96;b&#124;c&#60;script&#62;" in outside_fence
    assert "&#64;usuario&#58;&#58;error&#58;&#58;&#37;0A" in outside_fence
    assert "&#42;schema_&#91;link&#93;&#35;123 &#38;&#34; &#92;" in outside_fence
    escaped_type = "https&#58;&#47;&#47;example.invalid&#47;&#40;. _ - ,&#41;&#43;&#63;&#61;"
    assert escaped_type in outside_fence
    assert hostile.splitlines()[0] in parsed.code
    assert not any(character in outside_fence for character in "\r\t\x7f\x85")

    assert re.search(r'^  - schema: ".*"$', fragment, re.MULTILINE)
    for key in ("table", "column", "category", "reason"):
        assert re.search(rf'^    {key}: ".*"$', fragment, re.MULTILINE)
    (entry,) = yaml.safe_load(fragment)["personal"]
    assert entry == {
        "schema": column.schema_name,
        "table": column.table,
        "column": hostile,
        "category": "contact",
        "reason": "COMPLETAR",
    }


@pytest.mark.parametrize("max_chars", [60_000, 4_000])
def test_truncation_uses_same_row_limit_in_all_sections(max_chars):
    columns = [make_column(column=f"test_column_{n}") for n in range(2000)]
    columns += [
        make_column(column=f"review_column_{n}", status=Status.AMBIGUOUS) for n in range(2000)
    ]
    columns += [
        make_column(
            column=f"marked_column_{n}",
            classified_in_this_pr=True,
            classification=Classification.MARKED_NOT_PERSONAL,
        )
        for n in range(2000)
    ]
    files = [
        MigrationFile(
            path=f"omitted/{n}.sql", status="skipped_limit", statements=0, unrecognized=[]
        )
        for n in range(2000)
    ]
    files.append(
        MigrationFile(
            path="many.sql",
            status="analyzed",
            statements=2000,
            unrecognized=[Unrecognized(line=n + 1, kind="unparsed") for n in range(2000)],
        )
    )
    check = make_check(columns, files)
    markdown = (
        render_markdown(check)
        if max_chars == 60_000
        else render_markdown(
            check,
            max_chars=max_chars,
        )
    )

    assert len(markdown) <= max_chars
    _, fragment, _ = split_yaml(markdown)
    rendered_count = len(yaml.safe_load(fragment)["personal"])
    assert 0 < rendered_count < 2000
    assert markdown.count(f"… y {2000 - rendered_count} más (ver el JSON del job)") == 6
    for prefix in ("test_column_", "review_column_", "marked_column_", "omitted&#47;"):
        assert len(re.findall(rf"<code>{prefix}", markdown)) == rendered_count
    assert markdown.count("<code>many.sql</code>:") == rendered_count


def test_small_budgets_handle_oversized_rows_without_cutting_markup():
    check = make_check([make_column(column="`" * 5000)])
    for budget in (0, 1, len(MARKER) - 1, len(MARKER), 100, 600, 1000):
        text = render_markdown(check, max_chars=budget)
        assert len(text) <= budget
        if budget >= len(MARKER):
            assert text.splitlines()[0] == MARKER
        assert "````" not in text
    assert "… y 1 más (ver el JSON del job)" in render_markdown(check, max_chars=1000)


def test_column_without_detected_category_is_reported_without_yaml_suggestion():
    markdown = render_markdown(make_check([make_column(categories=[])]))

    assert "<code>email_address</code>" in markdown
    assert "### Fragmento listo para pegar" not in markdown
