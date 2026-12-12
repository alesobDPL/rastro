import traceback
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from sqlalchemy.dialects.mysql import pymysql as mysql_dialect
from sqlalchemy.exc import ProgrammingError, SQLAlchemyError

pymysql = pytest.importorskip("pymysql")

from rastro.connectors import mysql, types  # noqa: E402


@pytest.mark.parametrize(
    ("grants", "schemas", "expected"),
    [
        (["ALL PRIVILEGES ON `veterinaria`.*", "SELECT (`id`) ON `permisos`.`restringida`"],
         ["veterinaria", "permisos"], {"veterinaria"}),
        (["SELECT, INSERT ON *.*"], ["db", "other"], {"db", "other"}),
        (["ALL ON *.*"], ["db", "other"], {"db", "other"}),
        (["INSERT, UPDATE ON *.*", "INSERT ON `db`.*"], ["db"], set()),
        (["USAGE ON *.*"], ["db"], set()),
        (["SELECT ON `db`.`t`"], ["db"], set()),
        ([r"SELECT ON `rastro\_probe44\_w%`.*"], ["rastro_probe44_w1"], set()),
        ([r"SELECT ON `db\_x\%`.*", r"SELECT ON `db\_x`.*"],
         ["db_x", "db_x%", "db_X"], {"db_x", "db_x%"}),
        (["SELECT ON `a``b`.*", "SELECT ON `a ON b TO c`.*"],
         ["a`b", "a ON b TO c"], {"a`b", "a ON b TO c"}),
        (["`rol`@`%`", "BACKUP_ADMIN,XA_RECOVER_ADMIN ON *.*", "PROXY ON `u`@`%`"],
         ["db"], set()),
    ],
)
def test_confirmed_schemas(grants, schemas, expected):
    lines = [f"GRANT {grant} TO `rastro`@`%`" for grant in grants]
    assert mysql._confirmed_schemas(lines, schemas) == expected


def test_confirmed_schemas_accepts_grant_option():
    lines = ["GRANT SELECT ON `db`.* TO `u`@`%` WITH GRANT OPTION"]
    assert mysql._confirmed_schemas(lines, ["db", "other"]) == {"db"}


def test_confirmed_schemas_treats_partial_revokes_conservatively():
    lines = ["GRANT SELECT ON *.* TO `u`@`%`", "REVOKE SELECT ON `db`.* FROM `u`@`%`"]
    assert mysql._confirmed_schemas(lines, ["db", "other"]) == set()


@pytest.fixture
def engine_double(monkeypatch):
    engine = MagicMock()
    monkeypatch.setattr(mysql, "create_engine", MagicMock(return_value=engine))
    return engine


@pytest.fixture
def connector(engine_double):
    return mysql.MySQLConnector("mysql://u:p@h/s")


def catalog_row(table, *, schema="s", column="id"):
    return SimpleNamespace(
        schema_name=schema, table_name=table, table_rows=0, column_name=column,
        column_type="int", data_type="int", nullable=False,
    )


def list_catalog(connector, engine, *rows, schemas=("s",)):
    connection = engine.connect.return_value.__enter__.return_value
    connection.scalars.return_value = list(schemas)
    connection.execute.return_value = rows
    tables = connector.list_tables(schemas)
    engine.connect.return_value = MagicMock()
    return tables


def probe_session(engine, *outcomes):
    session = engine.connect.return_value
    connection = session.__enter__.return_value
    connection.execute.side_effect = outcomes
    return session, connection


def driver_error(code, *, wrapped=False):
    error = pymysql.err.OperationalError(code, "SENTINEL 'u'@'h'")
    return ProgrammingError(None, None, error) if wrapped else error


def compiled_probes(connection):
    return [
        " ".join(str(call.args[0].compile(
            dialect=mysql_dialect.dialect(), compile_kwargs={"literal_binds": True},
        )).split())
        for call in connection.execute.call_args_list[1:]
    ]


def test_notices_without_listing_do_not_connect(connector, engine_double):
    assert connector.catalog_notices([]) == []
    engine_double.connect.assert_not_called()


def test_notices_skip_confirmed_schemas_and_decode_byte_grants(connector, engine_double):
    tables = list_catalog(connector, engine_double, catalog_row("t"))
    session, connection = probe_session(
        engine_double, [(b"GRANT SELECT ON `s`.* TO `u\xff`@`%`",)],
    )

    assert connector.catalog_notices(tables) == []
    connection.execute.assert_called_once()
    assert str(connection.execute.call_args.args[0]) == "SHOW GRANTS"
    session.__exit__.assert_called_once_with(None, None, None)


def test_notices_keep_selected_order_and_quote_table(connector, engine_double):
    tables = list_catalog(
        connector, engine_double, catalog_row("a`b"), catalog_row("t", schema="confirmed"),
        schemas=("empty", "s", "confirmed"),
    )
    session, connection = probe_session(
        engine_double, [("GRANT SELECT ON `confirmed`.* TO `u`@`%`",)], [],
    )

    assert connector.catalog_notices(tables) == [
        types.CatalogNotice("schema", "empty"), types.CatalogNotice("schema", "s"),
    ]
    assert compiled_probes(connection) == ["SELECT * FROM `s`.`a``b` LIMIT 0"]
    session.__exit__.assert_called_once_with(None, None, None)


def test_notices_use_last_successful_listing(connector, engine_double):
    list_catalog(connector, engine_double, schemas=("old",))
    tables = list_catalog(connector, engine_double, schemas=("new",))
    with pytest.raises(types.SchemaNotFound):
        connector.list_tables(["missing"])
    probe_session(engine_double, [])

    assert connector.catalog_notices(tables) == [types.CatalogNotice("schema", "new")]


@pytest.mark.parametrize("code", [1142, 1143])
@pytest.mark.parametrize("wrapped", [False, True])
def test_notices_find_hidden_columns(connector, engine_double, code, wrapped):
    tables = list_catalog(
        connector, engine_double, catalog_row("t"), catalog_row("t", column="a`b"),
    )
    _, connection = probe_session(engine_double, [], driver_error(code, wrapped=wrapped), [])

    assert connector.catalog_notices(tables) == [
        types.CatalogNotice("schema", "s"), types.CatalogNotice("hidden_columns", "s", "t"),
    ]
    star, visible = compiled_probes(connection)
    assert star.startswith("SELECT *")
    assert visible.startswith("SELECT `s`.`t`.`id`, `s`.`t`.`a``b`")
    assert all(sql.endswith("LIMIT 0") for sql in (star, visible))


@pytest.mark.parametrize("column", ["id", None])
def test_notices_find_unreadable_tables(connector, engine_double, column):
    tables = list_catalog(connector, engine_double, catalog_row("t", column=column))
    outcomes = [driver_error(1142)] if column else []
    _, connection = probe_session(engine_double, [], driver_error(1142), *outcomes)

    assert connector.catalog_notices(tables) == [
        types.CatalogNotice("schema", "s"), types.CatalogNotice("unreadable", "s", "t"),
    ]
    assert connection.execute.call_count == 2 + len(outcomes)


@pytest.mark.parametrize("grant_error", [driver_error(1142), ValueError("SENTINEL")])
def test_notices_continue_after_grants_error(connector, engine_double, grant_error):
    tables = list_catalog(connector, engine_double, catalog_row("t"), schemas=("s", "empty"))
    probe_session(engine_double, grant_error, driver_error(1142), [])

    assert connector.catalog_notices(tables) == [
        types.CatalogNotice("schema", "s"), types.CatalogNotice("schema", "empty"),
        types.CatalogNotice("hidden_columns", "s", "t"),
    ]


@pytest.mark.parametrize(
    "table_error", [driver_error(1146), driver_error("1142"), ValueError(), SQLAlchemyError()],
)
@pytest.mark.parametrize("probe_visible", [False, True])
def test_notices_continue_after_other_table_errors(
    connector, engine_double, table_error, probe_visible,
):
    tables = list_catalog(connector, engine_double, catalog_row("a"), catalog_row("b", column=None))
    prefix = [driver_error(1142)] if probe_visible else []
    _, connection = probe_session(engine_double, [], *prefix, table_error, driver_error(1143))

    assert connector.catalog_notices(tables) == [
        types.CatalogNotice("schema", "s"), types.CatalogNotice("unreadable", "s", "b"),
    ]
    assert "FROM `s`.`b`" in compiled_probes(connection)[-1]


@pytest.mark.parametrize("stage", ["grants", "star", "visible", "connect"])
def test_notices_only_expose_sanitized_connection_error(connector, engine_double, stage):
    tables = list_catalog(connector, engine_double, catalog_row("t"))
    error = driver_error(2013, wrapped=stage != "grants")
    if stage == "connect":
        engine_double.connect.side_effect = error
    else:
        prefix = {"grants": [], "star": [[]], "visible": [[], driver_error(1142)]}
        probe_session(engine_double, *prefix[stage], error)

    with pytest.raises(types.ConnectionFailed) as caught:
        connector.catalog_notices(tables)

    assert caught.value.__suppress_context__
    assert "SENTINEL" not in "".join(traceback.format_exception(caught.value))
