import json
import re
from pathlib import Path
from unittest.mock import Mock

import psycopg
import pytest
from typer.testing import CliRunner

from rastro import cli
from rastro.connectors.types import ColumnInfo, SchemaNotFound, TableInfo, TableSample
from rastro.llm.budget import UnknownModel
from rastro.llm.client import LLMCallError
from rastro.llm.fake_client import FakeClient
from rastro.llm.openai_client import MissingExtra, MissingKey
from rastro.llm.prompt import SYSTEM_PROMPT
from rastro.models import Scan, Source

runner = CliRunner()


def test_cli_missing_url_exit_2(monkeypatch):
    monkeypatch.delenv("RASTRO_DB_URL", raising=False)

    result = runner.invoke(cli.app, ["scan"])

    assert result.exit_code == 2
    assert result.stdout == ""
    assert "Falta la URL de PostgreSQL" in result.stderr


@pytest.mark.parametrize("url", ["sqlite:///x.db", "PostgreSQL://u:p@h/db", "postgresql:db"])
def test_cli_non_postgres_exit_2(url, monkeypatch):
    connector = Mock()
    monkeypatch.setattr(cli, "PostgresConnector", connector, raising=False)

    result = runner.invoke(cli.app, ["scan", url])

    assert result.exit_code == 2
    assert result.stdout == ""
    assert "La URL debe comenzar con" in result.stderr
    assert url not in result.stderr
    connector.assert_not_called()


def test_cli_connection_failure_hides_password(monkeypatch):
    url = "postgresql://u:Clave_Secreta_9@127.0.0.1:1/db"
    connect = Mock(side_effect=psycopg.OperationalError(f"Conexión fallida: {url}"))
    monkeypatch.setattr(psycopg, "connect", connect)

    result = runner.invoke(cli.app, ["scan", url])

    assert result.exit_code == 1
    assert result.stdout == ""
    assert "No se pudo conectar a PostgreSQL" in result.stderr
    assert "Clave_Secreta_9" not in result.stdout + result.stderr
    assert "Traceback" not in result.stderr
    connect.assert_called_once()


@pytest.mark.parametrize(("failure", "message"), [
    (SchemaNotFound("Clave_Secreta_9"), "No existe uno de los esquemas solicitados"),
    (RuntimeError("Clave_Secreta_9"), "Ocurrió un error inesperado durante el escaneo"),
])
def test_cli_scan_failure_closes_connector(monkeypatch, failure, message):
    connector = Mock()
    connector.list_tables.side_effect = failure
    factory = Mock(return_value=connector)
    monkeypatch.setattr(cli, "PostgresConnector", factory, raising=False)
    monkeypatch.setenv("RASTRO_DB_URL", "postgresql://u:p@localhost/env")
    url = "postgres://u:Clave_Secreta_9@localhost/arg"

    result = runner.invoke(cli.app, ["scan", url, "--schema", "faltante"])

    assert result.exit_code == 1
    assert result.stdout == ""
    assert message in result.stderr
    assert "Clave_Secreta_9" not in result.stdout + result.stderr
    factory.assert_called_once_with(url)
    connector.close.assert_called_once_with()


def test_cli_invalid_arguments_hide_url():
    url = "postgresql://u:Clave_Secreta_9@localhost/db"

    result = runner.invoke(cli.app, ["scan", "--sample-size", url])

    assert result.exit_code == 2
    assert result.stdout == ""
    assert "Argumentos inválidos" in result.stderr
    assert "Clave_Secreta_9" not in result.stderr


@pytest.mark.parametrize("sample_size", ["0", "-1"])
def test_cli_rejects_nonpositive_sample_size(monkeypatch, sample_size):
    factory = Mock()
    monkeypatch.setattr(cli, "PostgresConnector", factory)

    result = runner.invoke(
        cli.app, ["scan", "postgresql://u:p@localhost/db", "--sample-size", sample_size]
    )

    assert result.exit_code == 2
    assert result.stdout == ""
    assert result.stderr == "Argumentos inválidos. Consulta rastro scan --help.\n"
    factory.assert_not_called()


@pytest.fixture
def simulated_scan(monkeypatch):
    factory = Mock()
    run_scan = Mock()
    run_scan.return_value.to_json.return_value = '{"tablas": []}'
    monkeypatch.setattr(cli, "PostgresConnector", factory)
    monkeypatch.setattr(cli, "run_scan", run_scan)
    return factory, run_scan


def test_cli_accepts_minimum_sample_size(simulated_scan):
    _, run_scan = simulated_scan

    result = runner.invoke(cli.app, ["scan", "postgresql://u:p@localhost/db", "--sample-size", "1"])

    assert result.exit_code == 0
    assert result.stdout == '{"tablas": []}\n'
    run_scan.assert_called_once()
    request = run_scan.call_args.args[1]
    assert isinstance(request, cli.ScanRequest)
    assert request.sample_size == 1


def test_cli_stdout_is_utf8_with_cp1252_console(simulated_scan):
    _, run_scan = simulated_scan
    payload = '{"tablas": ["datos-δ-á"]}'
    run_scan.return_value.to_json.return_value = payload

    result = CliRunner(charset="cp1252").invoke(
        cli.app, ["scan", "postgresql://u:p@localhost/db", "--no-config"],
    )

    assert result.exit_code == 0
    assert result.stdout_bytes == (payload + "\n").encode("utf-8")


@pytest.mark.parametrize("parent_is_file", [False, True])
def test_cli_rejects_invalid_output_parent(monkeypatch, tmp_path, parent_is_file):
    parent = tmp_path / "no"
    if parent_is_file:
        parent.touch()
    factory = Mock()
    monkeypatch.setattr(cli, "PostgresConnector", factory)

    result = runner.invoke(
        cli.app, ["scan", "postgresql://u:p@localhost/db", "-o", str(parent / "x.json")]
    )

    assert result.exit_code == 2
    assert result.stdout == ""
    assert result.stderr == (
        "La carpeta del archivo de salida no existe. Créala antes de escanear.\n"
    )
    factory.assert_not_called()
    assert parent.exists() == parent_is_file


def test_cli_rejects_directory_as_output(monkeypatch, tmp_path):
    factory = Mock()
    monkeypatch.setattr(cli, "PostgresConnector", factory)

    result = runner.invoke(cli.app, ["scan", "postgresql://u:p@localhost/db", "-o", str(tmp_path)])

    assert result.exit_code == 2
    assert result.stdout == ""
    assert result.stderr == "La ruta de salida es una carpeta; indica un archivo.\n"
    factory.assert_not_called()


def test_cli_reports_write_failure(monkeypatch, tmp_path, simulated_scan):
    factory, _ = simulated_scan
    monkeypatch.setattr(Path, "write_text", Mock(side_effect=PermissionError("Clave_Secreta_9")))

    result = runner.invoke(
        cli.app, ["scan", "postgresql://u:p@localhost/db", "-o", str(tmp_path / "x.json")]
    )

    assert result.exit_code == 1
    assert result.stdout == ""
    assert result.stderr == "No se pudo escribir el archivo de salida.\n"
    factory.return_value.close.assert_called_once_with()


def test_cli_reports_scan_oserror_as_unexpected(tmp_path, simulated_scan):
    _, run_scan = simulated_scan
    run_scan.side_effect = OSError("Clave_Secreta_9")
    output = tmp_path / "x.json"

    result = runner.invoke(cli.app, ["scan", "postgresql://u:p@localhost/db", "-o", str(output)])

    assert result.exit_code == 1
    assert result.stdout == ""
    assert result.stderr == "Ocurrió un error inesperado durante el escaneo.\n"
    assert not output.exists()


def test_cli_writes_report_to_output(tmp_path, simulated_scan):
    output = tmp_path / "x.json"

    result = runner.invoke(cli.app, ["scan", "postgresql://u:p@localhost/db", "-o", str(output)])

    assert result.exit_code == 0
    assert result.stdout == ""
    assert output.read_text(encoding="utf-8") == '{"tablas": []}\n'


@pytest.fixture
def memory_db(monkeypatch):
    db = Mock()
    db.source.return_value = Source(engine="postgresql", host=None, port=None,
                                    database="prueba", user="lector")
    db.list_tables.return_value = [
        TableInfo("taller", name, 1, [ColumnInfo("pieza", "text", True, True, True)])
        for name in ("inicio", "final")
    ]
    db.sample.return_value = TableSample(1, {"pieza": ["dato privado de prueba"]})
    monkeypatch.setattr(cli, "PostgresConnector", Mock(return_value=db))
    return db


def invoke_scan(*args):
    return runner.invoke(cli.app, ["scan", "postgresql://localhost/prueba", *map(str, args)])


def test_plain_scan_leaves_all_reviews_null(memory_db, monkeypatch):
    factory = Mock(side_effect=AssertionError)
    monkeypatch.setattr(cli, "_make_llm_client", factory)
    result = invoke_scan()
    assert result.exit_code == 0
    scan = json.loads(result.stdout)
    assert scan["settings"]["layers"] == ["name", "pattern"]
    assert scan["settings"]["llm"] is scan["summary"]["llm"] is None
    assert all(c["llm_review"] is None for t in scan["tables"] for c in t["columns"])
    factory.assert_not_called()


@pytest.mark.parametrize(("args", "failure", "message"), [
    (["--llm"], None, str(MissingKey())),
    (["--llm"], MissingExtra(), str(MissingExtra())),
    (["--llm"], LLMCallError("auth"), str(LLMCallError("auth"))),
    (["--llm", "--llm-model", "desconocido"], None, str(UnknownModel())),
    (["--llm-model", "x"], None, "Las opciones de la capa IA requieren --llm."),
    (["--llm-effort", "low"], None, "Las opciones de la capa IA requieren --llm."),
    (["--llm-max-usd", "0.15"], None, "Las opciones de la capa IA requieren --llm."),
    (["--llm-max-columns", "300"], None, "Las opciones de la capa IA requieren --llm."),
    (["--llm", "--llm-max-usd", "0"], None, "Argumentos inválidos. Consulta rastro scan --help."),
    (["--llm", "--llm-max-columns", "0"], None,
     "Argumentos inválidos. Consulta rastro scan --help."),
])
def test_llm_usage_errors_before_connect(args, failure, message, monkeypatch):
    db = Mock()
    monkeypatch.setattr(cli, "PostgresConnector", db)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    if failure is not None:
        monkeypatch.setattr(cli, "_make_llm_client", Mock(side_effect=failure), raising=False)
    result = invoke_scan(*args)
    assert result.exit_code == 2
    assert result.stdout == "" and result.stderr == message + "\n"
    db.assert_not_called()


@pytest.mark.parametrize("directory", [True, False])
def test_dry_run_bad_path(directory, monkeypatch, tmp_path):
    db = Mock()
    monkeypatch.setattr(cli, "PostgresConnector", db)
    path = tmp_path if directory else tmp_path / "ausente" / "informe.jsonl"
    result = invoke_scan("--llm-dry-run", path)
    message = ("La ruta del archivo JSONL es una carpeta; indica un archivo." if directory else
               "La carpeta del archivo JSONL no existe. Créala antes de escanear.")
    assert result.exit_code == 2 and result.stderr == message + "\n"
    db.assert_not_called()


def test_budget_too_small_writes_partial_report(memory_db, monkeypatch, tmp_path):
    client = FakeClient()
    monkeypatch.setattr(cli, "_make_llm_client", Mock(return_value=client), raising=False)
    path = tmp_path / "informe.json"
    result = invoke_scan("--llm", "--llm-max-usd", "0.0001", "-o", path)
    assert result.exit_code == 0 and result.stdout == ""
    scan = Scan.from_json(path.read_text(encoding="utf-8"))
    assert scan.summary.llm.stopped_by_budget and scan.summary.llm.skipped_budget == 2
    assert all(t.columns[0].llm_review.outcome == "skipped_budget" for t in scan.tables)
    assert "Supera el tope: parte de las candidatas puede quedar sin revisar." in result.stderr
    assert ("Capa IA: se alcanzó el tope; 2 candidatas quedaron sin revisar. "
            "Baja --llm-max-columns o sube --llm-max-usd.") in result.stderr
    assert client.requests == []
    memory_db.close.assert_called_once_with()


def test_failing_provider_keeps_cli_report(memory_db, monkeypatch):
    names = [f"t{i}" for i in range(5)]
    memory_db.list_tables.return_value = [
        TableInfo("taller", name, 1, [ColumnInfo("pieza", "text", True, True, True)])
        for name in names
    ]
    client = FakeClient(fail={name: LLMCallError("provider") for name in names})
    monkeypatch.setattr(cli, "_make_llm_client", Mock(return_value=client), raising=False)
    result = invoke_scan("--llm")
    assert result.exit_code == 0
    scan = Scan.from_json(result.stdout)
    assert len(client.requests) == scan.summary.llm.calls == 3
    assert scan.summary.llm.failed_calls == 3
    assert [t.columns[0].llm_review.outcome for t in scan.tables] == ["error"] * 5
    assert result.stderr.endswith(
        "Capa IA: 3 de 3 llamadas fallaron; 5 candidatas quedaron sin revisar por errores.\n"
    )


def test_budget_interrupts_after_actual_usage(memory_db, monkeypatch):
    class ExpensiveClient:
        def __init__(self):
            self.fake = FakeClient()

        def classify(self, request):
            result = self.fake.classify(request)
            result.usage.output_tokens = 19_000
            return result

    client = ExpensiveClient()
    monkeypatch.setattr(cli, "_make_llm_client", Mock(return_value=client), raising=False)
    result = invoke_scan("--llm", "--llm-max-usd", "0.01")
    assert result.exit_code == 0
    scan = Scan.from_json(result.stdout)
    assert len(client.fake.requests) == 1
    assert scan.summary.llm.stopped_by_budget and scan.summary.llm.skipped_budget == 1
    assert scan.tables[1].columns[0].llm_review.outcome == "skipped_budget"
    assert ("Capa IA: se alcanzó el tope; 1 candidatas quedaron sin revisar. "
            "Baja --llm-max-columns o sube --llm-max-usd.") in result.stderr


@pytest.mark.parametrize("kind", ["auth", "quota"])
def test_fatal_call_keeps_cli_report(memory_db, monkeypatch, kind):
    client = FakeClient(fail={"inicio": LLMCallError(kind)})
    monkeypatch.setattr(cli, "_make_llm_client", Mock(return_value=client), raising=False)
    result = invoke_scan("--llm")
    assert result.exit_code == 0
    scan = Scan.from_json(result.stdout)
    assert all(t.columns[0].llm_review.outcome == "error" for t in scan.tables)
    assert len(client.requests) == 1


@pytest.mark.parametrize("over_budget", [False, True])
def test_dry_run_matches_payloads_without_client(memory_db, tmp_path, monkeypatch, over_budget):
    path = tmp_path / "auditoria.jsonl"
    factory = Mock(side_effect=AssertionError)
    monkeypatch.setattr(cli, "_make_llm_client", factory, raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    result = invoke_scan("--llm-dry-run", path, "--llm-max-usd", "0.001" if over_budget else "0.15")
    assert result.exit_code == 0
    scan = Scan.from_json(result.stdout)
    assert scan.settings.llm.dry_run
    assert scan.summary.llm.calls == scan.summary.llm.sent_columns == 0
    assert all(f.detector != "llm" for t in scan.tables for c in t.columns for f in c.findings)
    assert re.search(r"Capa IA \(dry-run\): 2 candidatas, 2 llamadas, \d+ tokens de entrada "
                     r"estimados y hasta 8000 de salida, cota USD \d+\.\d{4}", result.stderr)
    assert (" Supera el tope." in result.stderr) == over_budget
    factory.assert_not_called()
    client = FakeClient()
    live_factory = Mock(return_value=client)
    monkeypatch.setattr(cli, "_make_llm_client", live_factory)
    assert invoke_scan("--llm", "--llm-effort", "medio").exit_code == 0
    live_factory.assert_called_once_with("gpt-6-luna", "medio", system_prompt=SYSTEM_PROMPT)
    assert [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] == [
        json.loads(r.to_payload()) for r in client.requests
    ]


@pytest.mark.parametrize("unexpected", [False, True])
def test_sentinel_hidden_on_failure(unexpected, memory_db, tmp_path, monkeypatch):
    secret = "sk-centinela-e16-no-es-una-clave"
    fragment = '{"candidates":'
    path = tmp_path / "informe.json"
    monkeypatch.setenv("OPENAI_API_KEY", secret)
    client = (Mock(classify=Mock(side_effect=RuntimeError(secret + fragment))) if unexpected else
              FakeClient(fail={"inicio": LLMCallError("provider")}))
    monkeypatch.setattr(cli, "_make_llm_client", Mock(return_value=client), raising=False)
    result = invoke_scan("--llm", "-o", path)
    assert result.exit_code == (1 if unexpected else 0)
    if unexpected:
        assert "Ocurrió un error inesperado durante el escaneo." in result.stderr
    else:
        assert Scan.from_json(path.read_text(encoding="utf-8")).summary.llm.failed_calls == 1
    report = path.read_text(encoding="utf-8") if path.exists() else ""
    outputs = result.stdout + result.stderr + report
    assert secret not in outputs and fragment not in outputs


def test_help_describes_llm_options():
    result = runner.invoke(cli.app, ["scan", "--help"], terminal_width=140)
    assert result.exit_code == 0
    help_text = re.sub(r"\x1b\[[\d;]*m", "", result.stdout)
    for option in ("--llm", "--llm-model", "--llm-effort", "--llm-max-usd",
                   "--llm-max-columns", "--llm-dry-run"):
        assert option in help_text
    assert "gpt-6-luna" in help_text
