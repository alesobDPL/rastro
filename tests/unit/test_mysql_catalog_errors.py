import traceback
from unittest.mock import MagicMock
from urllib.parse import urlencode

import pytest
from sqlalchemy.exc import OperationalError, SQLAlchemyError

pymysql = pytest.importorskip("pymysql")

from rastro.connectors import mysql  # noqa: E402
from rastro.connectors.types import (  # noqa: E402
    CatalogReadError,
    ConnectionFailed,
    SchemaNotFound,
)

CONNECTION_MESSAGE = "no se pudo abrir la sesión con la base de datos"


@pytest.fixture
def engine_double(monkeypatch):
    engine = MagicMock()
    monkeypatch.setattr(mysql, "create_engine", MagicMock(return_value=engine))
    return engine


@pytest.mark.parametrize("case", ["missing_ca", "invalid_ca", "ca_directory", "missing_cert_key"])
def test_list_tables_reports_tls_file_errors_as_connection_failures(tmp_path, case):
    password = "PASSWORD-SENTINEL"
    tls_dir = tmp_path / "TLS-PATH-SENTINEL"
    tls_dir.mkdir()
    ca = tls_dir / "ca.pem"
    if case == "invalid_ca":
        ca.write_text("esto no es un certificado", encoding="utf-8")
    elif case == "ca_directory":
        ca.mkdir()
    options = {"ssl_ca": ca}
    if case == "missing_cert_key":
        options = {"ssl_cert": tls_dir / "cert.pem", "ssl_key": tls_dir / "key.pem"}
    url = f"mysql://u:{password}@127.0.0.1:1/db?{urlencode(options)}"
    connector = mysql.MySQLConnector(url)

    try:
        with pytest.raises(ConnectionFailed) as caught:
            connector.list_tables()
    finally:
        connector.close()

    assert str(caught.value) == CONNECTION_MESSAGE
    assert isinstance(caught.value.__context__, OSError)
    assert caught.value.__suppress_context__
    output = "".join(traceback.format_exception(caught.value))
    assert password not in output
    assert url not in output
    assert tls_dir.name not in output


@pytest.mark.parametrize(("method", "wrapped"), [("scalars", True), ("execute", False)])
@pytest.mark.parametrize(
    ("code", "error_type", "message"),
    [
        (1142, CatalogReadError, "permiso denegado"),
        (1143, CatalogReadError, "permiso denegado"),
        (1044, CatalogReadError, "permiso denegado"),
        (3024, CatalogReadError, "la consulta superó el tiempo máximo"),
        (1234, CatalogReadError, "error del servidor (código 1234)"),
        ("1142", CatalogReadError, "error desconocido"),
        (2000, ConnectionFailed, CONNECTION_MESSAGE),
        (2006, ConnectionFailed, CONNECTION_MESSAGE),
        (2013, ConnectionFailed, CONNECTION_MESSAGE),
        (2999, ConnectionFailed, CONNECTION_MESSAGE),
    ],
)
def test_list_tables_classifies_mysql_errors(
    engine_double, method, wrapped, code, error_type, message
):
    connection = engine_double.connect.return_value.__enter__.return_value
    connection.scalars.return_value = ["db"]
    original = pymysql.err.OperationalError(code, "SENTINEL 'u'@'h'")
    if wrapped:
        original = OperationalError(None, None, original)
    getattr(connection, method).side_effect = original
    connector = mysql.MySQLConnector("mysql://u:p@h/db")

    with pytest.raises(error_type) as caught:
        connector.list_tables()

    assert_sanitized_error(caught.value, message)


@pytest.mark.parametrize("error_type", [ValueError, SQLAlchemyError])
def test_list_tables_reports_unknown_catalog_errors(engine_double, error_type):
    connection = engine_double.connect.return_value.__enter__.return_value
    connection.scalars.side_effect = error_type("SENTINEL")
    connector = mysql.MySQLConnector("mysql://u:p@h/db")

    with pytest.raises(CatalogReadError) as caught:
        connector.list_tables()

    assert_sanitized_error(caught.value, "error desconocido")


def test_list_tables_preserves_connection_failure_when_connect_raises(engine_double):
    original = pymysql.err.OperationalError(1045, "SENTINEL 'u'@'h'")
    engine_double.connect.side_effect = OperationalError(None, None, original)
    connector = mysql.MySQLConnector("mysql://u:p@h/db")

    with pytest.raises(ConnectionFailed) as caught:
        connector.list_tables()

    assert_sanitized_error(caught.value, CONNECTION_MESSAGE)


def test_list_tables_preserves_schema_not_found(engine_double):
    connection = engine_double.connect.return_value.__enter__.return_value
    connection.scalars.return_value = ["db"]
    connector = mysql.MySQLConnector("mysql://u:p@h/db")

    with pytest.raises(SchemaNotFound, match="^no existe el esquema 'missing'$"):
        connector.list_tables(["missing"])

    connection.execute.assert_not_called()


def assert_sanitized_error(error, message):
    assert str(error) == message
    assert error.__suppress_context__
    assert "SENTINEL" not in "".join(traceback.format_exception(error))
