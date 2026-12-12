from contextlib import ExitStack, closing

import pytest
from sqlalchemy import make_url
from sqlalchemy.exc import DBAPIError

from eval.dataset.build import DEFAULT_SEED
from eval.dataset.load import load_dataset
from rastro.connectors.types import ColumnInfo, SchemaNotFound, TableInfo, TableReadError

pytestmark = [pytest.mark.integration, pytest.mark.mysql]


@pytest.fixture(scope="module")
def loaded_dataset(mysql_url):
    load_dataset(mysql_url, DEFAULT_SEED)


@pytest.fixture
def open_connector(mysql_url):
    from rastro.connectors.mysql import MySQLConnector

    with ExitStack() as stack:
        def connect(url=mysql_url, **options):
            return stack.enter_context(closing(MySQLConnector(url, **options)))

        yield connect


def test_session_overrides_url_options(mysql_url, open_connector):
    from pymysql.constants import CLIENT

    url = make_url(mysql_url).update_query_string(
        "local_infile=1&init_command=SET%20SESSION%20transaction_read_only%3DOFF"
    )
    statement_timeout_ms = 12345
    connector = open_connector(
        url.render_as_string(hide_password=False), statement_timeout_ms=statement_timeout_ms
    )

    with connector.engine.connect() as connection:
        read_only = connection.exec_driver_sql("SELECT @@transaction_read_only").scalar_one()
        timeout = connection.exec_driver_sql("SELECT @@max_execution_time").scalar_one()
        # LOCAL_FILES es una capacidad del cliente PyMySQL.
        client_flags = connection.connection.driver_connection.client_flag

    assert read_only == 1
    assert timeout == statement_timeout_ms
    assert not (client_flags & CLIENT.LOCAL_FILES)


def test_session_rejects_insert(mysql_url, loaded_dataset, open_connector):
    url = make_url(mysql_url).set(database="veterinaria")
    connector = open_connector(url.render_as_string(hide_password=False))

    # El cierre de la conexión revierte la transacción aunque el INSERT prospere.
    with connector.engine.connect() as connection:
        connection.exec_driver_sql("START TRANSACTION")
        with pytest.raises(DBAPIError) as caught:
            connection.exec_driver_sql("INSERT INTO tutores (documento_tutor) VALUES (NULL)")

    error_code = caught.value.orig.args[0]
    assert error_code == 1792, "MySQL debe rechazar la escritura por ser de solo lectura."


def test_list_tables_rejects_unknown_schema(open_connector):
    with pytest.raises(SchemaNotFound):
        open_connector().list_tables(["no_existe"], [])


def test_list_tables_excludes_schema(loaded_dataset, open_connector):
    connector = open_connector()
    schemas = ["veterinaria", "ecommerce"]
    all_tables = connector.list_tables(schemas, [])
    assert {table.schema for table in all_tables} == set(schemas)

    filtered = connector.list_tables(schemas, ["veterinaria.*"])
    assert {(table.schema, table.name) for table in filtered} == {
        (table.schema, table.name) for table in all_tables if table.schema == "ecommerce"
    }


def test_sample_rejects_restricted_column(mysql_url, open_connector):
    url = make_url(mysql_url).set(database="permisos")
    connector = open_connector(url.render_as_string(hide_password=False))
    table = TableInfo(
        schema="permisos",
        name="restringida",
        estimated_rows=None,
        columns=[ColumnInfo("correo", "varchar(100)", nullable=True, sampled=True, is_text=True)],
    )

    with pytest.raises(TableReadError) as caught:
        connector.sample(table, 10)

    if str(caught.value) != "permiso denegado al leer la tabla":
        pytest.fail("El muestreo no comunicó el error de permisos esperado.", pytrace=False)


def test_list_tables_defaults_to_url_database(mysql_url, loaded_dataset, open_connector):
    url = make_url(mysql_url).set(database="veterinaria")
    connector = open_connector(url.render_as_string(hide_password=False))

    assert {table.schema for table in connector.list_tables()} == {"veterinaria"}


def test_catalog_notices_report_restricted_schema_and_table(loaded_dataset, open_connector):
    from rastro.connectors.types import CatalogNotice

    connector = open_connector()
    tables = connector.list_tables(["veterinaria", "permisos"])

    assert connector.catalog_notices(tables) == [
        CatalogNotice("schema", "permisos"),
        CatalogNotice("hidden_columns", "permisos", "restringida"),
    ]
