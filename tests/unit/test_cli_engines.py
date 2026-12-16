import sys
from unittest.mock import Mock

import pytest
from typer.testing import CliRunner

from rastro import cli
from rastro.connectors.types import ConnectionFailed

PASSWORD = "p4ss-SENTINEL"
runner = CliRunner()


def assert_scan_error(result, code, message, url=None):
    assert result.exit_code == code
    assert result.stdout == ""
    assert result.stderr == message + "\n"
    assert PASSWORD not in result.output
    if url is not None:
        assert url not in result.output


def test_scan_requires_a_database_url(monkeypatch):
    monkeypatch.delenv("RASTRO_DB_URL", raising=False)

    result = runner.invoke(cli.app, ["scan"])

    assert_scan_error(
        result, 2, "Falta la URL de PostgreSQL o MySQL. Usa el argumento URL o RASTRO_DB_URL.",
    )


@pytest.mark.parametrize(
    ("url", "message"),
    [
        (
            f"mariadb://u:{PASSWORD}@h/db",
            "Motor no soportado. Usa postgresql://, postgres://, mysql:// o mysql+pymysql://.",
        ),
        ("sqlite:///x.db", "La URL debe comenzar con postgresql://, postgres:// o mysql://."),
    ],
)
def test_scan_rejects_urls_before_opening_connector(monkeypatch, url, message):
    open_connector = Mock()
    monkeypatch.setattr(cli, "open_connector", open_connector, raising=False)

    result = runner.invoke(cli.app, ["scan", url])

    assert_scan_error(result, 2, message, url)
    open_connector.assert_not_called()


def test_scan_mysql_explains_how_to_install_the_driver(monkeypatch):
    monkeypatch.setitem(sys.modules, "pymysql", None)
    url = f"mysql://u:{PASSWORD}@h/db"

    result = runner.invoke(cli.app, ["scan", url, "--no-config"])

    assert_scan_error(
        result, 2, 'Para MySQL instala rastro-cl[mysql]: pip install "rastro-cl[mysql]".', url,
    )


def test_scan_reports_mysql_connection_error(monkeypatch):
    open_connector = Mock(side_effect=ConnectionFailed())
    monkeypatch.setattr(cli, "open_connector", open_connector, raising=False)
    url = f"mysql://u:{PASSWORD}@h/db"

    result = runner.invoke(cli.app, ["scan", url, "--no-config"])

    assert_scan_error(result, 1, "No se pudo conectar a MySQL.", url)
    open_connector.assert_called_once_with(url, postgres=cli.PostgresConnector)


def test_scan_reports_postgres_connection_error_without_mysql_driver(monkeypatch):
    monkeypatch.setitem(sys.modules, "pymysql", None)
    postgres = Mock(side_effect=ConnectionFailed())
    monkeypatch.setattr(cli, "PostgresConnector", postgres)
    url = f"postgresql://u:{PASSWORD}@h/db"

    result = runner.invoke(cli.app, ["scan", url, "--no-config"])

    assert_scan_error(result, 1, "No se pudo conectar a PostgreSQL.", url)
    postgres.assert_called_once_with(url)


def test_scan_help_names_both_engines():
    result = runner.invoke(cli.app, ["scan", "--help"])

    assert result.exit_code == 0
    assert "PostgreSQL o MySQL" in result.output


def test_scan_reports_mysql_tls_file_error(tmp_path):
    from urllib.parse import urlencode

    pytest.importorskip("pymysql")
    tls_dir = tmp_path / "TLS-PATH-SENTINEL"
    tls_dir.mkdir()
    query = urlencode({"ssl_ca": tls_dir / "ca.pem"})
    url = f"mysql://u:{PASSWORD}@127.0.0.1:1/db?{query}"

    result = runner.invoke(cli.app, ["scan", url, "--no-config"])

    assert_scan_error(result, 1, "No se pudo conectar a MySQL.", url)
    assert tls_dir.name not in result.output


@pytest.mark.parametrize("reason", ["permiso denegado", "la consulta superó el tiempo máximo"])
def test_scan_reports_mysql_catalog_error_and_closes_connector(monkeypatch, reason):
    from rastro.connectors.types import CatalogReadError

    connector = Mock()
    connector.list_tables.side_effect = CatalogReadError(reason)
    monkeypatch.setattr(cli, "open_connector", Mock(return_value=connector))
    url = f"mysql://u:{PASSWORD}@h/db"

    result = runner.invoke(cli.app, ["scan", url, "--no-config"])

    assert_scan_error(result, 1, f"No se pudo leer el catálogo de MySQL: {reason}.", url)
    connector.close.assert_called_once_with()


@pytest.mark.parametrize("reason", ["permiso denegado", "la consulta superó el tiempo máximo"])
def test_scan_reports_postgres_catalog_error_and_closes_connector(monkeypatch, reason):
    from rastro.connectors.types import CatalogReadError

    connector = Mock()
    connector.list_tables.side_effect = CatalogReadError(reason)
    monkeypatch.setattr(cli, "open_connector", Mock(return_value=connector))
    url = f"postgresql://u:{PASSWORD}@h/db"

    result = runner.invoke(cli.app, ["scan", url, "--no-config"])

    assert_scan_error(result, 1, f"No se pudo leer el catálogo de PostgreSQL: {reason}.", url)
    connector.close.assert_called_once_with()
