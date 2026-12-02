import logging
import traceback
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest
from sqlalchemy.dialects.mysql import pymysql as mysql_dialect
from sqlalchemy.exc import OperationalError

pymysql = pytest.importorskip("pymysql")

from rastro.connectors import mysql, sampling  # noqa: E402
from rastro.connectors.types import (  # noqa: E402
    ColumnInfo,
    ConnectionFailed,
    Connector,
    SchemaNotFound,
    TableInfo,
    TableReadError,
    TableSample,
)

_INIT_COMMAND = (
    "SET SESSION transaction_read_only = ON, SESSION max_execution_time = 30000, "
    "SESSION information_schema_stats_expiry = 0"
)


@pytest.fixture
def engine_double(monkeypatch):
    engine = MagicMock()
    create_engine = Mock(return_value=engine)
    monkeypatch.setattr(mysql, "create_engine", create_engine)
    return engine, create_engine


def test_connect_args_overrides_url():
    query = {"local_infile": "1", "init_command": "SET x=1", "charset": "latin1"}

    assert mysql.connect_args(query, 30000) == {
        "local_infile": False,
        "charset": "utf8mb4",
        "init_command": _INIT_COMMAND,
        "connect_timeout": 10,
    }
    args = mysql.connect_args({"connect_timeout": "5"}, 1234)
    assert "connect_timeout" not in args
    assert args["init_command"] == _INIT_COMMAND.replace("30000", "1234")


@pytest.mark.parametrize(("timeout_query", "expected"), [("", 10), ("&connect_timeout=5", 5)])
def test_driver_options_and_connection_failure(monkeypatch, caplog, timeout_query, expected):
    for name in ("sqlalchemy.engine.Engine", "sqlalchemy.pool.impl.QueuePool"):
        monkeypatch.setattr(logging.getLogger(f"{name}.{mysql.__name__}"), "disabled", False)
    caplog.set_level(logging.DEBUG, logger="sqlalchemy")
    connect = Mock(side_effect=pymysql.err.OperationalError(1045, "'u'@'h' SENTINEL secret"))
    monkeypatch.setattr(pymysql, "connect", connect)
    url = (
        "mysql://u:secret@h/db?ssl_ca=x&local_infile=1&charset=latin1"
        "&init_command=SET+x%3D1&read_timeout=7&write_timeout=8"
        f"{timeout_query}"
    )
    connector = mysql.MySQLConnector(url)

    try:
        assert connector.engine.hide_parameters is True
        assert connector.engine.logger.disabled is True
        assert connector.engine.pool.logger.disabled is True
        assert {"local_infile", "init_command", "charset"}.isdisjoint(
            connector.engine.url.query
        )
        with pytest.raises(ConnectionFailed) as caught:
            connector.list_tables()
    finally:
        connector.close()

    connect.assert_called_once()
    kwargs = connect.call_args.kwargs
    assert kwargs["local_infile"] is False
    assert kwargs["charset"] == "utf8mb4"
    assert kwargs["init_command"] == _INIT_COMMAND
    assert kwargs["connect_timeout"] == expected
    assert kwargs["read_timeout"] == 7
    assert kwargs["write_timeout"] == 8
    assert kwargs["ssl"]["ca"] == "x"
    assert str(caught.value) == "no se pudo abrir la sesión con la base de datos"
    assert caught.value.__suppress_context__
    output = "".join(traceback.format_exception(caught.value)) + caplog.text
    assert "SENTINEL" not in output
    assert "secret" not in output
    assert url not in output


@pytest.mark.parametrize(
    ("suffix", "port", "database"),
    [(":3307/db?ssl_ca=x", 3307, "db"), ("/db", None, "db"), ("", None, "")],
)
def test_source_and_close(engine_double, suffix, port, database):
    engine, create_engine = engine_double
    connector = mysql.MySQLConnector(f"mysql://u:secret@h{suffix}")
    engine.url = create_engine.call_args.args[0]

    assert isinstance(connector, Connector)
    assert engine.url.drivername == "mysql+pymysql"
    assert connector.source().model_dump() == {
        "engine": "mysql",
        "host": "h",
        "port": port,
        "database": database,
        "user": "u",
    }
    connector.close()
    engine.dispose.assert_called_once_with()


@pytest.mark.parametrize(
    ("database", "schemas", "selected"),
    [("db", (), ["db"]), (None, (), ["db", "other"]), ("db", ("other", "sys"), ["other", "sys"])],
)
def test_list_tables(engine_double, database, schemas, selected):
    engine, _ = engine_double
    engine.url.database = database
    connection = engine.connect.return_value.__enter__.return_value
    schema = selected[0]
    connection.scalars.return_value = [
        "db", "other", "mysql", "information_schema", "performance_schema", "sys",
    ]
    connection.execute.return_value = [
        SimpleNamespace(
            schema_name=schema, table_name="Items", table_rows=42, column_name="name",
            column_type="varchar(255)", data_type="varchar", nullable=1,
        ),
        SimpleNamespace(
            schema_name=schema, table_name="Items", table_rows=42, column_name="flag",
            column_type="tinyint(1) unsigned", data_type="tinyint", nullable=0,
        ),
        SimpleNamespace(
            schema_name=schema, table_name="items", table_rows=0, column_name=None,
        ),
        SimpleNamespace(
            schema_name=schema, table_name="unavailable", table_rows=None, column_name=None,
        ),
    ]
    connector = mysql.MySQLConnector("mysql://u:p@h")

    assert connector.list_tables(schemas, exclude=[f"{schema}.it*"]) == [
        TableInfo(schema, "Items", 42, [
            ColumnInfo("name", "varchar(255)", True, True, True),
            ColumnInfo("flag", "tinyint(1) unsigned", False, False, False),
        ]),
        TableInfo(schema, "unavailable", None, []),
    ]
    assert str(connection.scalars.call_args.args[0]) == (
        "SELECT SCHEMA_NAME FROM information_schema.SCHEMATA"
    )
    catalog, parameters = connection.execute.call_args.args
    assert sorted(parameters["schemas"]) == sorted(selected)
    compiled = catalog.compile(dialect=mysql_dialect.dialect())
    expanded = compiled.construct_expanded_state(parameters)
    assert list(expanded.parameters.values()) == parameters["schemas"]
    assert "LEFT JOIN information_schema.COLUMNS AS c" in str(catalog)
    assert "t.TABLE_TYPE = 'BASE TABLE'" in str(catalog)
    assert "ORDER BY t.TABLE_SCHEMA, t.TABLE_NAME, c.ORDINAL_POSITION" in str(catalog)


def test_list_tables_rejects_missing_schema(engine_double):
    engine, _ = engine_double
    connection = engine.connect.return_value.__enter__.return_value
    connection.scalars.return_value = ["db"]
    connector = mysql.MySQLConnector("mysql://u:p@h/db")

    with pytest.raises(SchemaNotFound, match="no existe el esquema 'missing'"):
        connector.list_tables(["db", "missing"])

    connection.execute.assert_not_called()


def test_sample_delegates_and_closes_connection(monkeypatch, engine_double):
    engine, _ = engine_double
    session = engine.connect.return_value
    table = TableInfo("db", "items", None, [ColumnInfo("name", "text", True, True, True)])
    sample = TableSample(rows=1, values={"name": ["ejemplo"]})
    sampler = Mock(return_value=sample)
    monkeypatch.setattr(sampling, "sample_table", sampler)
    connector = mysql.MySQLConnector("mysql://u:p@h/db")

    assert connector.sample(TableInfo("db", "empty", None, []), 3) == TableSample(0, {})
    engine.connect.assert_not_called()
    assert connector.sample(table, 3) is sample
    sampler.assert_called_once_with(
        session.__enter__.return_value, table, 3, map_error=mysql.table_read_error,
        driver_errors=(pymysql.err.Error,),
    )
    session.__exit__.assert_called_once_with(None, None, None)


def test_sample_sanitizes_sqlalchemy_error(engine_double):
    engine, _ = engine_double
    connection = engine.connect.return_value.__enter__.return_value
    connection.execute.side_effect = OperationalError(
        None, None, pymysql.err.OperationalError(3024, "SENTINEL")
    )
    connector = mysql.MySQLConnector("mysql://u:p@h/db")
    table = TableInfo("db", "items", None, [ColumnInfo("name", "text", True, True, True)])

    with pytest.raises(TableReadError, match="^la consulta superó el tiempo máximo$") as caught:
        connector.sample(table, 3)

    assert caught.value.__suppress_context__
    assert "SENTINEL" not in "".join(traceback.format_exception(caught.value))
