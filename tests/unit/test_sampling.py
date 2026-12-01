from unittest.mock import Mock

import psycopg
import pytest
from sqlalchemy.dialects import mysql, postgresql
from sqlalchemy.exc import StatementError

from rastro.connectors import postgres, sampling
from rastro.connectors.types import ColumnInfo, TableInfo, TableReadError, TableSample


class SampleConnection:
    def __init__(self, rows):
        self.rows = rows
        self.statements = []

    def execute(self, statement):
        self.statements.append(statement)
        return self.rows


def sample_columns(*names):
    return [
        ColumnInfo(name, "text", nullable=True, sampled=True, is_text=True)
        for name in names
    ]


def test_samples_only_selected_columns_and_normalizes_values():
    ignored = ColumnInfo("omitida", "bytea", nullable=True, sampled=False, is_text=False)
    columns = sample_columns("json", "dato")
    table = TableInfo("esquema", "tabla", None, [columns[0], ignored, columns[1]])
    connection = SampleConnection([
        ({"ciudad": "Bogotá"}, None),
        (["café"], "x" * 1001),
        (None, 42),
    ])
    map_error = Mock()

    sample = sampling.sample_table(connection, table, 3, map_error=map_error, driver_errors=())

    assert sample == TableSample(
        rows=3, values={"json": ['{"ciudad": "Bogotá"}', '["café"]', None],
                        "dato": [None, "x" * 1000, "42"]},
    )
    assert list(connection.statements[0].selected_columns.keys()) == ["json", "dato"]
    map_error.assert_not_called()


def test_no_sampled_columns_avoids_query():
    ignored = ColumnInfo("omitida", "bytea", nullable=True, sampled=False, is_text=False)
    table = TableInfo("esquema", "tabla", None, [ignored])
    connection = SampleConnection([])

    sample = sampling.sample_table(connection, table, 3, map_error=Mock(), driver_errors=())

    assert sample == TableSample(rows=0, values={})
    assert connection.statements == []


@pytest.mark.parametrize(
    ("dialect", "expected"),
    [
        (postgresql.dialect(), 'SELECT "schema"."tabla"."valor" FROM "schema"."tabla" LIMIT 3'),
        (mysql.dialect(), "SELECT `schema`.`tabla`.`valor` FROM `schema`.`tabla` LIMIT 3"),
    ],
)
def test_query_quotes_identifiers_and_limits_rows_without_ordering(dialect, expected):
    table = TableInfo("schema", "tabla", None, sample_columns("valor"))
    connection = SampleConnection([])

    sampling.sample_table(connection, table, 3, map_error=Mock(), driver_errors=())

    query = connection.statements[0].compile(
        dialect=dialect, compile_kwargs={"literal_binds": True},
    )
    assert " ".join(str(query).split()) == expected


@pytest.mark.parametrize("wrapped", [False, True])
def test_maps_iteration_error_to_public_error(wrapped):
    original = TypeError("valor-secreto")

    def rows():
        yield ("primera fila",)
        if wrapped:
            raise StatementError("error", None, None, original)
        raise original

    table = TableInfo("esquema", "tabla", None, sample_columns("valor"))
    error = TableReadError("error al leer la tabla")
    map_error = Mock(return_value=error)

    with pytest.raises(TableReadError) as caught:
        sampling.sample_table(
            SampleConnection(rows()), table, 3, map_error=map_error, driver_errors=(),
        )

    assert caught.value is error
    assert caught.value.__suppress_context__
    map_error.assert_called_once_with(original)


def test_postgres_delegates_sampling_and_closes_connection(monkeypatch):
    connector = postgres.PostgresConnector("postgresql://u:p@h/db")
    connection = Mock()
    session = Mock()
    session.__enter__ = Mock(return_value=connection)
    session.__exit__ = Mock(return_value=False)
    monkeypatch.setattr(connector, "_connect", Mock(return_value=session))
    sample = TableSample(rows=1, values={"valor": ["ejemplo"]})
    sampler = Mock(return_value=sample)
    monkeypatch.setattr(sampling, "sample_table", sampler)
    table = TableInfo("esquema", "tabla", None, sample_columns("valor"))

    try:
        assert connector.sample(table, 3) is sample
        sampler.assert_called_once_with(
            connection, table, 3, map_error=postgres.table_read_error,
            driver_errors=(psycopg.Error,),
        )
        session.__exit__.assert_called_once_with(None, None, None)
    finally:
        connector.close()
