import subprocess
import sys
from unittest.mock import Mock

import pytest

from rastro.connectors.factory import engine_for_url, open_connector
from rastro.connectors.types import ConnectionFailed, InvalidUrl, MissingDriver, UnsupportedEngine


@pytest.mark.parametrize(
    ("url", "engine"),
    [
        ("postgresql://u:p@h/db", "postgresql"),
        ("postgres://u:p@h/db", "postgresql"),
        ("mysql://u:p@h/db", "mysql"),
        ("mysql+pymysql://u:p@h/db", "mysql"),
    ],
)
def test_engine_for_supported_url(url, engine):
    assert engine_for_url(url) == engine


@pytest.mark.parametrize(
    ("url", "error"),
    [
        ("mysql+mysqldb://u:p@h/db", UnsupportedEngine),
        ("mariadb://u:p@h/db", UnsupportedEngine),
        ("mariadb+pymysql://u:p@h/db", UnsupportedEngine),
        ("sqlite:///x.db", InvalidUrl),
        ("PostgreSQL://u:p@h/db", InvalidUrl),
        ("postgresql:db", InvalidUrl),
    ],
)
def test_engine_for_rejected_url(url, error):
    with pytest.raises(error):
        engine_for_url(url)


def test_opens_postgres_with_only_the_url(monkeypatch):
    monkeypatch.setitem(sys.modules, "pymysql", None)
    postgres = Mock()
    url = "postgres://u:p@h/db"

    assert open_connector(url, postgres=postgres) is postgres.return_value
    postgres.assert_called_once_with(url)


def test_opens_mysql_with_injected_constructor_even_without_driver(monkeypatch):
    monkeypatch.setitem(sys.modules, "pymysql", None)
    mysql = Mock()
    url = "mysql+pymysql://u:p@h/db"

    assert open_connector(url, mysql=mysql) is mysql.return_value
    mysql.assert_called_once_with(url)


def test_mysql_requires_pymysql_by_default(monkeypatch):
    monkeypatch.setitem(sys.modules, "pymysql", None)

    with pytest.raises(MissingDriver):
        open_connector("mysql://u:p@h/db")


def test_mysql_instantiates_connector_with_url_when_driver_is_available(monkeypatch):
    monkeypatch.setitem(sys.modules, "pymysql", Mock())
    mysql = Mock()
    monkeypatch.setitem(sys.modules, "rastro.connectors.mysql", Mock(MySQLConnector=mysql))
    url = "mysql://u:p@h/db"

    assert open_connector(url) is mysql.return_value
    mysql.assert_called_once_with(url)


def test_connection_error_message_is_neutral():
    assert str(ConnectionFailed()) == "no se pudo abrir la sesión con la base de datos"


def test_importing_factory_and_cli_does_not_import_pymysql():
    subprocess.run(
        [
            sys.executable, "-c",
            "import rastro.connectors.factory, rastro.cli, sys; "
            "assert 'pymysql' not in sys.modules",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
