import csv
import html
import io
import json
import re
import sys
from pathlib import Path

import pytest

from rastro.report.code_csv import render_code_csv
from rastro.report.code_html import render_code_html
from rastro.report.code_markdown import render_code_markdown
from rastro.report.code_view import FINDING_HEADERS, _visible_text, build_code_view
from rastro.report.csv_report import _safe_cell
from rastro.report.markdown import _escape, _table
from tests.semgrep.test_scan_code_e2e import (
    CODE_SAMPLE,
    parse_code_scan,
    require_success,
    run_scan_code,
    scan_env,
)
from tests.semgrep.test_scan_code_e2e import (
    scan_repo as scan_repo,
)
from tests.semgrep.test_scan_code_e2e import (
    semgrep_ready as semgrep_ready,
)

pytestmark = pytest.mark.semgrep

STRING_LITERAL = re.compile(r"""(["'`])((?:\\.|(?!\1)[^\\])*)\1""")
SOURCE_SUFFIXES = {".py", ".js", ".ts", ".tsx"}
CANARY = "CANARIO-7f3a"
RUT_VARIANTS = ("12.345.678-5", "12345678-5", "123456785")
JSON_STRING = r'"(?:\\.|[^"\\])*"'
CSV_FIELD = r'(?:"(?:[^"]|"")*"|[^",\r\n]*)'
MARKDOWN_FINDINGS_HEADER = _table(FINDING_HEADERS, ()) + "\n"
PATH_FIELDS = {
    "json": re.compile(rf'^[ \t]*"path":\s*({JSON_STRING})', re.MULTILINE),
    "html": re.compile(r'<th scope="row" data-label="Ruta"[^>]*>([^<]*)</th>'),
    "markdown": re.compile(r"^\| ((?:\\.|[^|\\\n])*) \|", re.MULTILINE),
    "csv": re.compile(rf"^({CSV_FIELD})(?=,)", re.MULTILINE),
}
NAME_FIELDS = {
    "json": re.compile(r'^[ \t]*"names":\s*\[([^\]]*)\]', re.MULTILINE),
    "csv": re.compile(rf"^(?:{CSV_FIELD},){{10}}([^,\r\n]*)(?=,)", re.MULTILINE),
}


def extract_literals(line):
    return [body for _, body in STRING_LITERAL.findall(line) if len(body) >= 4]


def appears_in(needle, outputs):
    forms = (needle, html.escape(needle), _escape(needle))
    return any(form in output for output in outputs for form in forms)


def finding_spans(kind, output, paths, names):
    spans = []
    visible_paths = {_visible_text(path) for path in paths}
    table_start, table_end = 0, len(output)
    if kind == "markdown":
        _, header, table = output.partition(MARKDOWN_FINDINGS_HEADER)
        if not header:
            return spans
        table_start = len(output) - len(table)
        table_end = table_start + len(table.split("\n\n", 1)[0])
        markdown_paths = {_escape(path) for path in visible_paths}
    # Las comillas de los campos y el apóstrofo de protección del CSV no son parte de la ruta.
    for field in PATH_FIELDS[kind].finditer(output, table_start, table_end):
        value = field[1]
        start, end = field.span(1)
        if kind == "json":
            if json.loads(value) in paths:
                spans.append((start + 1, end - 1))
        elif kind == "html":
            if html.unescape(value) in visible_paths:
                spans.append((start, end))
        elif kind == "markdown":
            if value in markdown_paths:
                spans.append((start, end))
        else:
            if value.startswith('"'):
                value = value[1:-1].replace('""', '"')
                start += 1
                end -= 1
            path = value[1:] if value.startswith("'") else value
            if path in visible_paths and _safe_cell(path) == value:
                spans.append((start + len(value) - len(path), end))
            elif value in visible_paths and _safe_cell(value) == value:
                spans.append((start, end))

    if kind in NAME_FIELDS:
        name_token = JSON_STRING if kind == "json" else r"[^;]+"
        for field in NAME_FIELDS[kind].finditer(output):
            for token in re.finditer(name_token, field[1]):
                start, end = token.span()
                name = token[0]
                if kind == "json":
                    name = json.loads(name)
                    start += 1
                    end -= 1
                if name in names:
                    offset = field.start(1)
                    spans.append((offset + start, offset + end))
    return spans


def literal_leaks(literal, outputs, allowed_spans):
    escaped_html = html.escape(literal)
    forms = {literal, escaped_html, _escape(literal)}
    encoded = {
        "html": {escaped_html.replace("&#x27;", "&#39;").replace("&quot;", "&#34;")},
        "json": {
            json.dumps(literal, ensure_ascii=ascii_only)[1:-1] for ascii_only in (False, True)
        },
        "csv": {literal.replace('"', '""')},
    }
    for kind, output in outputs.items():
        spans = allowed_spans.get(kind, ())
        for form in forms.union(encoded.get(kind, ())):
            start = output.find(form)
            while start != -1:
                end = start + len(form)
                if not any(left <= start and end <= right for left, right in spans):
                    return True
                start = output.find(form, start + 1)
    return False


def find_leaks(relative_path, source, outputs, *, paths=(), names=(), control=()):
    allowed_spans = {
        kind: finding_spans(kind, output, paths, names)
        for kind, output in outputs.items()
        if kind in PATH_FIELDS
    }
    locations = []
    for number, line in enumerate(source.splitlines(), start=1):
        line = line.strip()
        line_leaked = len(line) >= 12 and appears_in(line, outputs.values())
        literal_leaked = any(
            not appears_in(literal, control) and literal_leaks(literal, outputs, allowed_spans)
            for literal in extract_literals(line)
        )
        if line_leaked or literal_leaked:
            locations.append(f"{relative_path}:{number}")
    return locations


def report_texts(scan):
    try:
        view = build_code_view(scan)
        return (
            render_code_html(view), render_code_markdown(view),
            render_code_csv(scan).decode("utf-8-sig"),
        )
    except Exception:
        pytest.fail("No se pudieron generar los reportes de código.", pytrace=False)


def control_corpus(scan):
    findings = [
        finding.model_copy(update={"path": f"f{index}{Path(finding.path).suffix}", "names": []})
        for index, finding in enumerate(scan.findings)
    ]
    control = scan.model_copy(update={"findings": findings})
    return (control.to_json(), *report_texts(control))


@pytest.fixture
def canary_repo(scan_repo):
    sources = {
        "app.py": 'logger.info("CANARIO-7f3a %s", cliente.email)  # CANARIO-7f3a\n',
        "web.ts": "analytics.track(`CANARIO-7f3a`, { email: user.email })\n",
        "=cmd.js": "console.log(user.email)\n",
        "roto.py": 'x = "CANARIO-7f3a\nlogger.info(y)\n',
    }
    if sys.platform != "win32":
        sources["<script>.py"] = "logger.info(cliente.email)\n"
    for filename, source in sources.items():
        (scan_repo / filename).write_text(source, encoding="utf-8")
    return scan_repo


def test_scan_code_canary_privacy(semgrep_ready, canary_repo):
    code, stdout, stderr = run_scan_code([str(canary_repo)], scan_env(), canary_repo.parent)
    require_success(code)
    scan = parse_code_scan(stdout)
    html_report, markdown_report, csv_report = report_texts(scan)
    # Sin -o, stdout contiene el texto original del JSON.
    outputs = (stdout, stderr, html_report, markdown_report, csv_report)
    no_canary = not appears_in(CANARY, outputs)
    assert no_canary, "El canario apareció en las salidas."
    assert scan.summary.files_with_errors.parse == 1

    paths = {finding.path for finding in scan.findings}
    missing_paths = {"app.py", "web.ts", "=cmd.js"} - paths
    assert not missing_paths, f"Faltan hallazgos en {len(missing_paths)} archivos esperados."
    escaped_cell = any(
        cell.startswith("'=cmd.js") for row in csv.reader(io.StringIO(csv_report)) for cell in row
    )
    assert escaped_cell, "El CSV no protege la celda con el nombre de archivo."
    if sys.platform != "win32":
        escaped_path = "&lt;script&gt;.py" in html_report
        no_script_tag = "<script" not in html_report.lower()
        assert escaped_path, "Falta el nombre de archivo escapado en HTML."
        assert no_script_tag, "El HTML contiene una etiqueta script."


@pytest.fixture
def rut_repo(scan_repo):
    (scan_repo / "rut.py").write_text(
        'logger.info("12.345.678-5")\n'
        'logger.info("cliente %s", "12.345.678-5")\n'
        'print(rut="12.345.678-5")\n'
        "logger.info(123456785)\n"
        'logger.info(f"rut 12.345.678-5 de {cliente.email}")\n'
        "logger.info(\n"
        '    {"rut": "12.345.678-5", "email": cliente.email}\n'
        ")\n",
        encoding="utf-8",
    )
    (scan_repo / "rut.ts").write_text(
        'console.log("12.345.678-5")\n'
        'console.log("cliente %s", "12.345.678-5")\n'
        "console.log(123456785)\n"
        'console.log({ rut: "12.345.678-5", email: user.email })\n'
        "console.log(`rut 12.345.678-5\n"
        "    de ${user.email}`)\n",
        encoding="utf-8",
    )
    return scan_repo


def test_scan_code_rut_privacy(semgrep_ready, rut_repo):
    code, stdout, stderr = run_scan_code([str(rut_repo)], scan_env(), rut_repo.parent)
    require_success(code)
    scan = parse_code_scan(stdout)
    outputs = (stdout, stderr, *report_texts(scan))
    leaks = sum(appears_in(rut, outputs) for rut in RUT_VARIANTS)
    assert leaks == 0, "Aparecieron variantes del RUT en las salidas."
    names = {name for finding in scan.findings for name in finding.names}
    has_expected_names = {"rut", "email"} <= names
    assert has_expected_names, "Faltan nombres de campos esperados en los hallazgos."


@pytest.fixture(scope="module")
def sample_privacy_scan(semgrep_ready, tmp_path_factory):
    work = tmp_path_factory.mktemp("sample_privacy")
    return run_scan_code([str(CODE_SAMPLE)], scan_env(), work)


def test_scan_code_sample_privacy(sample_privacy_scan):
    code, stdout, stderr = sample_privacy_scan
    require_success(code)
    scan = parse_code_scan(stdout)
    html_report, markdown_report, csv_report = report_texts(scan)
    outputs = {
        "json": stdout, "stderr": stderr, "html": html_report,
        "markdown": markdown_report, "csv": csv_report,
    }
    control = control_corpus(scan)

    files = sorted(
        path.relative_to(CODE_SAMPLE) for path in CODE_SAMPLE.rglob("*") if path.is_file()
    )
    paths = {finding.path for finding in scan.findings}
    names = {name for finding in scan.findings for name in finding.names}

    locations = []
    for relative_path in files:
        if relative_path.suffix not in SOURCE_SUFFIXES:
            continue
        try:
            source = (CODE_SAMPLE / relative_path).read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            pytest.fail(f"No se pudo leer {relative_path.as_posix()}.", pytrace=False)
        try:
            locations.extend(find_leaks(
                relative_path.as_posix(), source, outputs,
                paths=paths, names=names, control=control,
            ))
        except (ValueError, RecursionError):
            pytest.fail(f"No se pudieron revisar las salidas de {relative_path.as_posix()}.",
                        pytrace=False)
    if locations:
        pytest.fail(
            f"Total de líneas con fugas: {len(locations)}. {', '.join(locations)}",
            pytrace=False,
        )


def test_extract_literals():
    line = r'''"doble" 'simple' `plantilla` "con \"comillas\"" 'abc' ""'''
    assert extract_literals(line) == ["doble", "simple", "plantilla", r'con \"comillas\"']


def test_find_leaks_reports_only_location():
    leaked_line = "texto sintético visible"
    source = f"primera\nsegunda\n  {leaked_line}  \n"

    locations = find_leaks("f.py", source, {"stderr": f"Salida: {leaked_line}"})

    assert locations == ["f.py:3"]
    assert leaked_line not in repr(locations)


def test_find_leaks_detects_html_escape():
    needle = "<etiqueta 'ejemplo'>"
    assert find_leaks("f.py", needle, {"html": html.escape(needle)}) == ["f.py:1"]


@pytest.mark.parametrize("outside_path", [False, True])
def test_find_leaks_checks_each_path_occurrence(outside_path):
    literal = "ficha"
    path = 'app/ficha_"cliente".py'
    output = MARKDOWN_FINDINGS_HEADER + f"| {_escape(path)} | 1 |\n"
    if outside_path:
        output += f"\n{literal}"
    outputs = {
        "markdown": output,
        "json": json.dumps({"findings": [{"path": path}]}, indent=2),
        "csv": (
            '"app/ficha_""cliente"".py",'
            '1,1,pii_in_logs,logging,python,contact,false,0.9,name,,logs\n'
        ),
    }
    locations = find_leaks("f.py", f'"{literal}"', outputs, paths=(path,))

    assert locations == (["f.py:1"] if outside_path else [])
    assert literal not in repr(locations)


def test_find_leaks_allows_escaped_html_path():
    literal = "ficha&cliente"
    path = f"app/{literal}.py"
    output = (
        '<th scope="row" data-label="Ruta" class="column literal">'
        f"{html.escape(path)}</th>"
    )
    locations = find_leaks("f.py", f'"{literal}"', {"html": output}, paths=(path,))

    assert locations == []
    assert literal not in repr(locations)


def test_find_leaks_detects_literal_extending_beyond_name():
    literal = "clave;email"
    output = "app.py,1,1,pii_in_logs,logging,python,contact,false,0.9,name,clave;email,logs\r\n"
    locations = find_leaks("f.py", f'"{literal}"', {"csv": output}, names=("clave", "email"))

    assert locations == ["f.py:1"]
    assert literal not in repr(locations)
