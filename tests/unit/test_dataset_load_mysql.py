import json
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, call
from uuid import UUID

import pytest

from eval.dataset import load
from eval.dataset.build import (
    DEFAULT_SEED,
    ColumnSpec,
    Dataset,
    Label,
    SchemaSpec,
    TableSpec,
    build_dataset,
)


class MySQLError(Exception):
    pass


def test_mysql_types_cover_dataset():
    assert load.MYSQL_TYPES == {
        "text": "TEXT",
        "integer": "INT",
        "bigint": "BIGINT",
        "boolean": "BOOLEAN",
        "date": "DATE",
        "jsonb": "JSON",
        "uuid": "BINARY(16)",
    }
    assert {
        column.sql_type
        for schema in build_dataset(DEFAULT_SEED).schemas
        for table in schema.tables
        for column in table.columns
    } <= load.MYSQL_TYPES.keys()


@pytest.mark.parametrize("scheme", ["mysql", "mysql+pymysql"])
def test_mysql_load_quotes_names_and_binds_encoded_values(scheme, monkeypatch, capsys):
    connection = MagicMock()
    connection.__enter__.return_value = connection
    cursor = connection.cursor.return_value.__enter__.return_value
    cursor.fetchone.return_value = (1,)
    driver = SimpleNamespace(connect=MagicMock(return_value=connection), MySQLError=MySQLError)
    monkeypatch.setitem(sys.modules, "pymysql", driver)
    identifier = UUID("cafe5678-1234-4321-aaaa-123456789abc")
    document = {"nombre": "Muñoz"}
    text = "O'Reilly"
    label = Label(False, False, None, "")
    table = TableSpec(
        "order",
        [
            ColumnSpec("a`b", "uuid", label),
            ColumnSpec("select", "jsonb", label),
            ColumnSpec("texto", "text", label),
            ColumnSpec("opcional", "jsonb", label),
        ],
        [(identifier, document, text, None)],
    )
    monkeypatch.setattr(
        load, "build_dataset", lambda seed: Dataset([SchemaSpec("veterinaria", "dev", [table])])
    )

    load.load_dataset(f"{scheme}://rastro:clave%40ficticia@localhost:33069/rastro")

    assert driver.connect.call_args.kwargs["charset"] == "utf8mb4"
    assert driver.connect.call_args.kwargs["local_infile"] is False
    assert driver.connect.call_args.kwargs["binary_prefix"] is True
    assert driver.connect.call_args.kwargs["password"] == "clave@ficticia"
    assert cursor.execute.call_args_list == [
        call(
            "SET SESSION sql_mode = %s",
            ("STRICT_ALL_TABLES,NO_ZERO_DATE,NO_ZERO_IN_DATE,ERROR_FOR_DIVISION_BY_ZERO",),
        ),
        call("DROP DATABASE IF EXISTS `veterinaria`"),
        call("CREATE DATABASE `veterinaria` CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci"),
        call(
            "CREATE TABLE `veterinaria`.`order` "
            "(`a``b` BINARY(16), `select` JSON, `texto` TEXT, `opcional` JSON)"
        ),
        call("ANALYZE TABLE `veterinaria`.`order`"),
        call("SELECT COUNT(*) FROM `veterinaria`.`order`"),
    ]
    insert, rows = cursor.executemany.call_args.args
    assert insert == "INSERT INTO `veterinaria`.`order` VALUES (%s, %s, %s, %s)"
    [(uuid_bytes, json_text, bound_text, bound_null)] = rows
    assert uuid_bytes == identifier.bytes
    assert isinstance(json_text, str)
    assert json.loads(json_text) == document
    assert bound_text == text
    assert bound_null is None
    assert capsys.readouterr().out == "veterinaria: 1 tablas, 1 filas\n"


@pytest.mark.parametrize(
    ("scheme", "failure", "expected"),
    [
        ("otro", "unknown_scheme", "No se pudo cargar el dataset."),
        ("mysql", "import", "Para cargar en MySQL instala rastro[mysql]."),
        ("mysql", "connect", "No se pudo cargar el dataset en MySQL."),
        ("mysql", "count", "No se pudo verificar la carga del dataset en MySQL."),
    ],
)
def test_main_reports_safe_errors(scheme, failure, expected, monkeypatch, capsys):
    url = f"{scheme}://rastro:clave-ficticia@localhost/rastro"
    connection = MagicMock()
    mysql_connect = MagicMock(return_value=connection)
    if failure == "connect":
        mysql_connect.side_effect = MySQLError(url)
    elif failure == "count":
        cursor = connection.__enter__.return_value.cursor.return_value.__enter__.return_value
        cursor.fetchone.return_value = (0,)
    driver = SimpleNamespace(connect=mysql_connect, MySQLError=MySQLError)
    monkeypatch.setitem(sys.modules, "pymysql", None if failure == "import" else driver)
    monkeypatch.setattr(sys, "argv", ["load", "--url", url])

    with pytest.raises(SystemExit) as error:
        load._main()

    assert error.value.code == 1
    assert capsys.readouterr() == ("", f"{expected}\n")
