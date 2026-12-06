import traceback
from unittest.mock import MagicMock

import psycopg
import pytest
from psycopg import errors
from sqlalchemy.exc import OperationalError, ProgrammingError, SQLAlchemyError

from rastro.connectors import postgres
from rastro.connectors.types import CatalogReadError, ConnectionFailed, SchemaNotFound

CONNECTION_MESSAGE = "no se pudo abrir la sesión con la base de datos"
SERVER_MESSAGE = "SENTINEL 'usuario'@'host'"


class MalformedSqlstate(psycopg.DatabaseError):
    sqlstate = "SENTINEL-X"


@pytest.fixture
def engine_double(monkeypatch):
    engine = MagicMock()
    monkeypatch.setattr(postgres, "create_engine", MagicMock(return_value=engine))
    return engine


@pytest.mark.parametrize(
    "error",
    [
        pytest.param(
            OperationalError(None, None, errors.InvalidPassword(SERVER_MESSAGE)),
            id="invalid-password",
        ),
        pytest.param(errors.InsufficientPrivilege(SERVER_MESSAGE), id="insufficient-privilege"),
    ],
)
def test_list_tables_preserves_connection_failure_when_connect_raises(engine_double, error):
    engine_double.connect.side_effect = error
    connector = postgres.PostgresConnector("postgresql://u:p@h/db")

    with pytest.raises(ConnectionFailed) as caught:
        connector.list_tables()

    assert_sanitized_error(caught.value, CONNECTION_MESSAGE)


@pytest.mark.parametrize(
    ("method", "wrapper"),
    [("scalars", OperationalError), ("execute", ProgrammingError), ("execute", None)],
)
@pytest.mark.parametrize(
    ("original_type", "error_type", "message"),
    [
        (errors.InsufficientPrivilege, CatalogReadError, "permiso denegado"),
        (errors.QueryCanceled, CatalogReadError, "la consulta superó el tiempo máximo"),
        (errors.InvalidTextRepresentation, CatalogReadError, "error del servidor (código 22P02)"),
        (errors.UndefinedTable, CatalogReadError, "error del servidor (código 42P01)"),
        (errors.ConnectionFailure, ConnectionFailed, CONNECTION_MESSAGE),
        (errors.AdminShutdown, ConnectionFailed, CONNECTION_MESSAGE),
        (psycopg.OperationalError, ConnectionFailed, CONNECTION_MESSAGE),
        (ValueError, CatalogReadError, "error desconocido"),
        (SQLAlchemyError, CatalogReadError, "error desconocido"),
        (psycopg.InterfaceError, CatalogReadError, "error desconocido"),
        (MalformedSqlstate, CatalogReadError, "error desconocido"),
    ],
)
def test_list_tables_classifies_postgres_errors(
    engine_double, method, wrapper, original_type, error_type, message
):
    connection = engine_double.connect.return_value.__enter__.return_value
    connection.scalars.return_value = ["public"]
    original = original_type(SERVER_MESSAGE)
    getattr(connection, method).side_effect = (
        original if wrapper is None else wrapper(None, None, original)
    )
    connector = postgres.PostgresConnector("postgresql://u:p@h/db")

    with pytest.raises(error_type) as caught:
        connector.list_tables()

    assert_sanitized_error(caught.value, message)


def test_list_tables_classifies_error_while_iterating_rows(engine_double):
    connection = engine_double.connect.return_value.__enter__.return_value
    connection.scalars.return_value = ["public"]
    connection.execute.return_value.__iter__.side_effect = errors.UndefinedTable(SERVER_MESSAGE)
    connector = postgres.PostgresConnector("postgresql://u:p@h/db")

    with pytest.raises(CatalogReadError) as caught:
        connector.list_tables()

    assert_sanitized_error(caught.value, "error del servidor (código 42P01)")


def test_list_tables_classifies_error_while_closing_connection(engine_double):
    session = engine_double.connect.return_value
    connection = session.__enter__.return_value
    connection.scalars.return_value = ["public"]
    connection.execute.return_value = []
    session.__exit__.side_effect = errors.QueryCanceled(SERVER_MESSAGE)
    connector = postgres.PostgresConnector("postgresql://u:p@h/db")

    with pytest.raises(CatalogReadError) as caught:
        connector.list_tables()

    assert_sanitized_error(caught.value, "la consulta superó el tiempo máximo")


def test_list_tables_preserves_schema_not_found(engine_double):
    connection = engine_double.connect.return_value.__enter__.return_value
    connection.scalars.return_value = ["public"]
    connector = postgres.PostgresConnector("postgresql://u:p@h/db")

    with pytest.raises(SchemaNotFound, match="^no existe el esquema 'missing'$"):
        connector.list_tables(["missing"])

    connection.execute.assert_not_called()


def assert_sanitized_error(error, message):
    assert str(error) == message
    assert error.__suppress_context__
    assert "SENTINEL" not in "".join(traceback.format_exception(error))
