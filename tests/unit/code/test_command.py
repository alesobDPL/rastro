import json
import os
import re
from hashlib import sha256
from pathlib import Path
from unittest.mock import Mock

import pytest
from typer.testing import CliRunner

from rastro.cli import app
from rastro.code import command, runner
from rastro.code.extract import ExtractedArg, ExtractedName, extract_message
from rastro.code.models import CodeFindingKind, CodeScan, FilesWithErrors, Language, Sink

cli = CliRunner()
CANARY = "CANARIO-7f3a"
SUMMARY = "Escaneados 3 archivos; 3 con errores de análisis; {} hallazgos."


@pytest.fixture
def semgrep(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "find_semgrep", Mock(return_value=tmp_path / "semgrep"))
    monkeypatch.setattr(runner, "semgrep_version", Mock(return_value="1.188.0"))
    run = Mock(return_value=runner.SemgrepOutput(
        3, FilesWithErrors(parse=2, timeout=1, other=0), [], files_too_large=0,
    ))
    monkeypatch.setattr(runner, "run_semgrep", run)
    return run


@pytest.fixture
def inventory_file(tmp_path):
    timestamp = "2026-12-08T00:00:00Z"
    path = tmp_path / "inventory.json"
    path.write_text(json.dumps({
        "schema_version": "4", "rastro_version": "0.1.0",
        "started_at": timestamp, "finished_at": timestamp,
        "source": {"engine": "postgresql", "host": None, "port": None,
                   "database": "sample", "user": "sample"},
        "settings": {"sample_size": 50, "schemas": [], "excluded_tables": [], "layers": []},
        "summary": {"tables": 1, "columns": 1, "personal": 1, "sensitive": 0,
                    "ambiguous": 0, "failed_tables": 0},
        "tables": [{"schema": "public", "name": "clientes", "estimated_rows": 0,
                    "sampled_rows": 0, "error": None, "columns": [{
                        "name": "ref_cliente", "data_type": "text", "nullable": False,
                        "null_ratio": 0, "status": "personal", "sensitive": False,
                        "categories": ["identifier"], "masked_samples": [], "findings": [],
                    }]}],
    }), encoding="utf-8")
    return path


def assert_error(result, code, message, tmp_path):
    assert result.exit_code == code
    assert result.stdout == ""
    assert result.stderr == message + "\n"
    assert CANARY not in result.stderr
    assert str(tmp_path) not in result.stderr


@pytest.mark.parametrize("args, message", [
    (["missing"], "La ruta a escanear no existe."),
    ([".", "--unknown"], "Argumentos inválidos. Consulta rastro scan-code --help."),
    ([], "Argumentos inválidos. Consulta rastro scan-code --help."),
    ([".", "-o", "missing/out.json"],
     "La carpeta del archivo de salida no existe. Créala antes de escanear."),
    ([".", "-o", "."], "La ruta de salida es una carpeta; indica un archivo."),
])
def test_usage(tmp_path, monkeypatch, semgrep, args, message):
    monkeypatch.chdir(tmp_path)
    assert_error(cli.invoke(app, ["scan-code", *args]), 2, message, tmp_path)
    semgrep.assert_not_called()


@pytest.mark.parametrize("contents, code, message", [
    ("{", 2, "El JSON del escaneo no es válido."),
    ('{"schema_version":"4"}', 2, "El JSON del escaneo no es válido."),
    ('{"schema_version":"2"}', 2,
     "El escaneo es de una versión anterior; vuelve a escanear con esta versión de Rastro."),
    (None, 1, "No se pudo leer el archivo de escaneo."),
])
def test_invalid_inventory(tmp_path, semgrep, contents, code, message):
    path = tmp_path / "inventory.json"
    if contents is not None:
        path.write_text(contents, encoding="utf-8")
    result = cli.invoke(app, ["scan-code", str(tmp_path), "--inventory", str(path)])
    assert_error(result, code, message, tmp_path)
    semgrep.assert_not_called()


@pytest.mark.parametrize("hard_link", [False, True], ids=["same-path", "hard-link"])
def test_rejects_inventory_as_output(tmp_path, monkeypatch, semgrep, inventory_file, hard_link):
    original = inventory_file.read_bytes()
    output = inventory_file
    if hard_link:
        output = tmp_path / "linked-inventory.json"
        os.link(inventory_file, output)
    load_scan = Mock(wraps=command._load_inventory_scan)
    monkeypatch.setattr(command, "_load_inventory_scan", load_scan)

    result = cli.invoke(app, [
        "scan-code", str(tmp_path), "--inventory", str(inventory_file), "-o", str(output),
    ])

    assert_error(result, 2, "El archivo de salida no puede ser el del escaneo.", tmp_path)
    assert inventory_file.read_bytes() == original
    load_scan.assert_not_called()
    runner.find_semgrep.assert_not_called()
    semgrep.assert_not_called()


@pytest.mark.parametrize("stage, failure, code, message", [
    ("find_semgrep", None, 2,
     'Para escanear código instala rastro-cl[code]: pip install "rastro-cl[code]".'),
    ("semgrep_version", runner.SemgrepTooOld("1.0.0"), 2,
     "La versión de Semgrep instalada es anterior a la mínima (1.188.0); "
     "reinstala rastro-cl[code]."),
    ("run_semgrep", runner.SemgrepFailed(7), 1,
     "Semgrep no pudo completar el análisis (código 7)."),
    ("run_semgrep", runner.SemgrepTimeout(), 1,
     "Semgrep superó el tiempo máximo de 300 s."),
    ("run_semgrep", runner.SemgrepTempPathTooLong(), 1,
     "Semgrep no pudo arrancar: la ruta de la carpeta temporal (TMP/TEMP) es demasiado larga. "
     r"Define TMP y TEMP con una ruta corta (por ejemplo C:\Temp) y vuelve a intentarlo."),
    ("run_semgrep", RuntimeError(CANARY), 1,
     "Ocurrió un error inesperado durante el escaneo de código."),
])
def test_semgrep_errors(tmp_path, monkeypatch, semgrep, stage, failure, code, message):
    monkeypatch.setattr(runner, stage, Mock(side_effect=failure, return_value=None))
    output = tmp_path / "output.json"
    result = cli.invoke(app, ["scan-code", str(tmp_path), "-o", str(output)])
    assert_error(result, code, message, tmp_path)
    assert not output.exists()


def test_output_write_failure(tmp_path, monkeypatch, semgrep):
    monkeypatch.setattr(Path, "write_text", Mock(side_effect=OSError(f"{tmp_path}/{CANARY}")))
    result = cli.invoke(app, ["scan-code", str(tmp_path), "-o", str(tmp_path / "output.json")])
    assert_error(result, 1, "No se pudo escribir el archivo de salida.", tmp_path)


def test_stdout_and_exclusions(tmp_path, monkeypatch, semgrep):
    monkeypatch.chdir(tmp_path)
    result = cli.invoke(app, ["scan-code", ".", "--exclude", "vendor/**", "--exclude", "dist/**"])
    assert result.exit_code == 0
    assert result.stderr == SUMMARY.format(0) + "\n"
    assert re.fullmatch(
        r"Escaneados \d+ archivos; \d+ con errores de análisis; \d+ hallazgos\.\n", result.stderr,
    )
    scan = CodeScan.from_json(result.stdout)
    assert scan.source.root_name == tmp_path.name
    assert scan.settings.excluded == ["vendor/**", "dist/**"]
    semgrep.assert_called_once_with(
        tmp_path.resolve(), tmp_path.resolve(),
        excludes=["vendor/**", "dist/**"], extract=extract_message,
    )


def test_stderr_reports_files_skipped_by_size(tmp_path, semgrep):
    semgrep.return_value.files_too_large = 2

    result = cli.invoke(app, ["scan-code", str(tmp_path)])

    assert result.exit_code == 0
    assert result.stderr.splitlines() == [
        SUMMARY.format(0),
        "Omitidos 2 archivos por superar 1 MB: no se analizaron.",
    ]
    assert CodeScan.from_json(result.stdout).summary.files_skipped.too_large == 2


def test_scanning_filesystem_root_uses_fallback_name(semgrep):
    root = Path(Path.cwd().anchor)

    result = cli.invoke(app, ["scan-code", str(root)])

    assert result.exit_code == 0
    assert CodeScan.from_json(result.stdout).source.root_name == "raiz"
    semgrep.assert_called_once_with(root, root, excludes=[], extract=extract_message)


def test_stdout_is_utf8_with_cp1252_console(tmp_path, semgrep):
    root = tmp_path / "datos-δ-á"
    root.mkdir()

    result = CliRunner(charset="cp1252").invoke(app, ["scan-code", str(root)])

    assert result.exit_code == 0
    scan = CodeScan.from_json(result.stdout_bytes.decode("utf-8"))
    assert scan.source.root_name == root.name
    assert result.stderr == SUMMARY.format(0) + "\n"


def test_file_output_with_inventory(tmp_path, monkeypatch, semgrep, inventory_file):
    source = tmp_path / "source.py"
    source.touch()
    output = tmp_path / "output.json"
    inventory_hash = sha256(inventory_file.read_bytes()).hexdigest()
    original_open = Path.open
    reads = []

    def track_open(path, *args, **kwargs):
        if path == inventory_file:
            reads.append(path)
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", track_open)
    semgrep.return_value.matches.append(runner.RawMatch(
        "rastro.python.logging", CodeFindingKind.PII_IN_LOGS, Sink.LOGGING, Language.PYTHON,
        source.name, 1, 1, 0, 1, ExtractedArg((ExtractedName("ref_cliente", None),), None), False,
    ))
    result = cli.invoke(app, [
        "scan-code", str(source), "--inventory", str(inventory_file), "-o", str(output),
    ])
    assert result.exit_code == 0
    assert result.stdout == ""
    assert result.stderr == SUMMARY.format(1) + "\n"
    scan = CodeScan.from_json(output.read_text(encoding="utf-8"))
    assert scan.source.root_name == scan.findings[0].path == source.name
    assert scan.findings[0].matched_as == "inventory"
    assert scan.settings.inventory.model_dump() == {
        "sha256": inventory_hash, "names": 1,
    }
    assert reads == [inventory_file]
    semgrep.assert_called_once_with(
        tmp_path.resolve(), source.resolve(), excludes=[], extract=extract_message,
    )


def test_other_commands_without_semgrep(monkeypatch, inventory_file):
    find = Mock(return_value=None)
    monkeypatch.setattr(runner, "find_semgrep", find)
    assert cli.invoke(app, ["scan", "--help"]).exit_code == 0
    assert cli.invoke(app, ["report", str(inventory_file)]).exit_code == 0
    find.assert_not_called()
