import json
from unittest.mock import Mock

import pytest
from typer.testing import CliRunner

from rastro import cli
from rastro.models import Source

runner = CliRunner()


@pytest.fixture(autouse=True)
def isolated_workdir(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)


def invoke_scan(*args):
    return runner.invoke(cli.app, ["scan", "postgresql://localhost/prueba", *map(str, args)])


@pytest.mark.parametrize("mode", ["automatic", "disabled", "explicit", "absent"])
def test_scan_config_discovery(monkeypatch, tmp_path, mode):
    db = Mock()
    db.source.return_value = Source(engine="postgresql", host=None, port=None,
                                    database="prueba", user="lector")
    db.list_tables.return_value = []
    monkeypatch.setattr(cli, "PostgresConnector", Mock(return_value=db))
    auto_file = tmp_path / "rastro.yml"
    if mode != "absent":
        auto_file.write_text("version: 1\n" if mode == "automatic" else "[",
                             encoding="utf-8")
    args = []
    if mode == "disabled":
        args = ["--no-config"]
    elif mode == "explicit":
        custom_file = tmp_path / "preferencias.yml"
        custom_file.write_text("version: 1\n", encoding="utf-8")
        args = ["--config", custom_file]

    result = invoke_scan(*args)

    assert result.exit_code == 0
    settings = json.loads(result.stdout)["settings"]["config"]
    if mode in ("automatic", "explicit"):
        assert settings["file_name"] == ("rastro.yml" if mode == "automatic" else custom_file.name)
    else:
        assert settings is None
    assert str(tmp_path) not in result.stdout
    assert str(tmp_path).replace("\\", "\\\\") not in result.stdout


@pytest.mark.parametrize(("mode", "message"), [
    ("missing", "rastro.yml: no se pudo leer el archivo."),
    ("directory", "rastro.yml: no se pudo leer el archivo."),
    ("invalid", "rastro.yml: el YAML no es válido."),
    ("both", "Usa --config o --no-config, no ambos."),
])
def test_invalid_config_fails_before_connecting(monkeypatch, tmp_path, mode, message):
    factory = Mock(side_effect=AssertionError)
    monkeypatch.setattr(cli, "PostgresConnector", factory)
    path = tmp_path / "opciones.yml"
    if mode == "directory":
        path.mkdir()
    elif mode == "invalid":
        path.write_text("[ fragmento reservado", encoding="utf-8")
    args = ["--config", path]
    if mode == "both":
        args.append("--no-config")

    result = invoke_scan(*args)

    factory.assert_not_called()
    assert result.exit_code == 2
    assert result.stderr.strip() == message
    assert not result.stdout


def test_scan_help_describes_config_options():
    result = runner.invoke(cli.app, ["scan", "--help"], env={"COLUMNS": "120", "TERM": "dumb"})

    assert result.exit_code == 0
    assert "--config" in result.stdout and "RUTA" in result.stdout
    assert "--no-config" in result.stdout
    assert "Lee las marcas" in result.stdout
    assert "Desactiva la lectura" in result.stdout


@pytest.mark.parametrize("tag", ["bool", "timestamp"])
def test_invalid_yaml_tag_fails_before_connecting(monkeypatch, tmp_path, tag):
    factory = Mock(side_effect=AssertionError)
    monkeypatch.setattr(cli, "PostgresConnector", factory)
    secret = "centinela-privado"
    path = tmp_path / "opciones.yml"
    path.write_text(f"version: !!{tag} {secret}\n", encoding="utf-8")

    result = invoke_scan("--config", path)

    factory.assert_not_called()
    assert result.exit_code == 2
    assert result.stderr.strip() == "rastro.yml: el YAML no es válido."
    assert not result.stdout
    assert secret not in result.stderr
    assert "Traceback" not in result.stderr
