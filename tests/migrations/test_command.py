import json
from pathlib import Path

import jsonschema
import pytest
from typer.testing import CliRunner

from rastro.cli import app

FIXTURES = Path(__file__).parent / "fixtures"
SCHEMA = Path(__file__).resolve().parents[2] / "schemas" / "migration-check-v1.schema.json"
MIGRATION = "migrations/001_clinica.sql"


def invoke(*args):
    return CliRunner().invoke(app, ["check-migrations", *args])


@pytest.fixture
def demo(monkeypatch):
    monkeypatch.chdir(FIXTURES / "demo")


@pytest.mark.parametrize(("options", "code", "outcome"), [
    ([], 0, "warn"),
    (["--fail-on", "sensitive"], 3, "fail"),
])
def test_demo_without_config(demo, options, code, outcome):
    result = invoke(MIGRATION, "--no-config", *options)
    assert result.exit_code == code
    check = json.loads(result.stdout)
    jsonschema.validate(check, json.loads(SCHEMA.read_text(encoding="utf-8")))
    assert check["settings"] == {
        "dialect": "postgres", "default_schema": "public",
        "include": ["**/*.sql"], "fail_on": "sensitive" if options else "none",
        "config": None, "base_config_sha256": None,
    }
    assert check["summary"]["outcome"] == outcome
    column, = check["columns"]
    assert column["column"] == "diagnostico_mascota"
    assert column["status"] == "personal"
    assert column["sensitive"] is True
    assert column["classification"] == "unclassified"
    assert result.stderr == "4 columnas nuevas: 1 sin clasificar, 0 por revisar.\n"


@pytest.mark.parametrize("options", [[], ["--config", "rastro.yml"]])
def test_demo_with_config(demo, options):
    result = invoke(MIGRATION, *options)
    assert result.exit_code == 0
    check = json.loads(result.stdout)
    assert check["summary"]["outcome"] == "pass"
    column, = check["columns"]
    assert column["classification"] == "declared_personal"
    assert column["classified_in_this_pr"] is False


def test_base_config_comparison(demo, tmp_path):
    base = tmp_path / "rastro.yml"
    base.write_text("version: 1\n", encoding="utf-8")
    markdown = tmp_path / "check.md"
    result = invoke(MIGRATION, "--base-config", str(base), "--markdown", str(markdown))
    assert result.exit_code == 0
    check = json.loads(result.stdout)
    assert check["summary"]["outcome"] == "pass"
    assert check["columns"][0]["classified_in_this_pr"] is True
    assert "Clasificadas en este PR" in markdown.read_text(encoding="utf-8")


@pytest.mark.parametrize("options", [[], ["--config", "rastro.yml"], ["--no-config"]])
def test_table_mark_in_markdown(monkeypatch, tmp_path, options):
    monkeypatch.chdir(tmp_path)
    Path("rastro.yml").write_text(
        "version: 1\nnot_personal:\n  - schema: public\n    table: mascotas\n    reason: Prueba\n",
        encoding="utf-8",
    )
    Path("001.sql").write_bytes(b"CREATE TABLE mascotas (diagnostico_mascota TEXT);")
    result = invoke("001.sql", "--markdown", "check.md", *options)
    assert result.exit_code == 0
    markdown = Path("check.md").read_text(encoding="utf-8")
    assert ("### Cubiertas por marca de tabla" in markdown) == ("--no-config" not in options)


def test_literals_stay_private_across_all_outputs(monkeypatch, tmp_path):
    monkeypatch.chdir(FIXTURES / "privacy")
    output = tmp_path / "check.json"
    markdown = tmp_path / "check.md"
    result = invoke("centinelas.sql", "-o", str(output), "--markdown", str(markdown),
                    "--github-annotations", "--fail-on", "sensitive")
    assert result.exit_code == 3
    payload = output.read_text(encoding="utf-8")
    report = markdown.read_text(encoding="utf-8")
    assert json.loads(payload)["summary"]["outcome"] == "fail"
    assert "diagnostico_mascota" in report
    annotation, = result.stdout.splitlines()
    assert annotation.startswith("::error file=centinelas.sql,")
    assert result.stderr == "1 columnas nuevas: 1 sin clasificar, 0 por revisar.\n"
    for channel in (payload, report, result.stdout, result.stderr):
        assert "CENTINELA" not in channel


def test_duplicate_personal_warning(demo, tmp_path):
    config = Path("rastro.yml").read_text(encoding="utf-8")
    duplicate = tmp_path / "duplicate.yml"
    duplicate.write_text(config + config.split("personal:\n")[1], encoding="utf-8")
    result = invoke(MIGRATION, "--config", str(duplicate))
    assert result.exit_code == 0
    assert sorted(result.stderr.splitlines()) == [
        "4 columnas nuevas: 0 sin clasificar, 0 por revisar.",
        "Aviso. Entrada personal repetida: entrada 2",
    ]


@pytest.mark.parametrize(("args", "message"), [
    (["--config", "rastro.yml", "--no-config"], "Usa --config o --no-config, no ambos."),
    (["--github-annotations"], "Usa -o con --github-annotations."),
    (["--files-from", "secreto"], "No se pudo leer el archivo de --files-from."),
    (["/abs.sql"], "Ruta no válida: usa rutas relativas dentro del directorio actual."),
    (["../x.sql"], "Ruta no válida: usa rutas relativas dentro del directorio actual."),
    (["--dialect", "secreto"], "Argumentos inválidos. Consulta rastro check-migrations --help."),
    (["--fail-on", "secreto"], "Argumentos inválidos. Consulta rastro check-migrations --help."),
    (["--secreto"], "Argumentos inválidos. Consulta rastro check-migrations --help."),
])
def test_safe_usage_errors(demo, args, message):
    result = invoke(*args)
    assert result.exit_code == 2
    assert result.stderr == message + "\n"
    assert result.stdout == ""


@pytest.mark.parametrize(("option", "value"), [
    ("--default-schema", "a\udcff"),
    ("--include", "db/\udcff*.sql"),
])
def test_surrogate_in_option_is_usage_error(demo, tmp_path, option, value):
    output = tmp_path / "check.json"
    markdown = tmp_path / "check.md"
    result = invoke(MIGRATION, "--no-config", option, value, "-o", str(output),
                    "--markdown", str(markdown))
    assert result.exit_code == 2
    assert result.stderr == f"Error: {option} contiene texto que no es UTF-8 válido.\n"
    assert result.stdout == ""
    assert not output.exists()
    assert not markdown.exists()


@pytest.mark.parametrize("options", [[], ["--base-config", "rastro.yml", "--no-config"]])
def test_invalid_config(monkeypatch, tmp_path, options):
    monkeypatch.chdir(tmp_path)
    Path("rastro.yml").write_text("version: 2\n", encoding="utf-8")
    result = invoke(*options)
    assert result.exit_code == 2
    assert result.stderr == "rastro.yml: version debe ser 1.\n"
    assert result.stdout == ""


@pytest.mark.parametrize("option", ["-o", "--markdown"])
def test_output_write_failure(demo, tmp_path, option):
    args = ["-o", str(tmp_path / "check.json")] if option == "--markdown" else []
    result = invoke(MIGRATION, "--no-config", "--fail-on", "sensitive",
                    *args, option, str(tmp_path / "missing" / "report"))
    assert result.exit_code == 1
    assert result.stderr == "No se pudo escribir el archivo de salida.\n"
    assert result.stdout == ""


@pytest.mark.parametrize("args", [[], ["README.md"]])
def test_empty_selection(demo, args):
    result = invoke(*args)
    assert result.exit_code == 0
    check = json.loads(result.stdout)
    assert check["files"] == []
    assert check["summary"]["outcome"] == "pass"


def test_files_from_filters_non_sql_files(demo, tmp_path):
    listing = tmp_path / "files"
    listing.write_bytes(MIGRATION.encode() + b"\0README.md\0")
    result = invoke("--files-from", str(listing))
    assert result.exit_code == 0
    file, = json.loads(result.stdout)["files"]
    assert file["path"] == MIGRATION
    assert file["status"] == "analyzed"


def test_custom_reader_and_filters(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    Path("a.ddl").write_text("CREATE TABLE `mascotas` (`diagnostico_mascota` TEXT);")
    Path("files").write_bytes(b"b.ddl\0otra.sql\0")
    result = invoke("a.ddl", "omitida.sql", "--files-from", "files",
                    "--include", "a.ddl", "--include", "b.ddl",
                    "--dialect", "mysql", "--default-schema", "clinica", "--fail-on", "personal")
    assert result.exit_code == 3
    check = json.loads(result.stdout)
    assert [file["path"] for file in check["files"]] == ["a.ddl", "b.ddl"]
    column, = check["columns"]
    assert column["schema"] == "clinica"
