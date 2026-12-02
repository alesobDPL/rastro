import argparse
import json
import os

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb
from sqlalchemy import make_url
from sqlalchemy.exc import ArgumentError

from eval.dataset.build import DEFAULT_SEED, TableSpec, build_dataset

_LOAD_ERROR = "No se pudo cargar el dataset en PostgreSQL."
_MYSQL_LOAD_ERROR = "No se pudo cargar el dataset en MySQL."
_MYSQL_COUNT_ERROR = "No se pudo verificar la carga del dataset en MySQL."
_MYSQL_SQL_MODE = "STRICT_ALL_TABLES,NO_ZERO_DATE,NO_ZERO_IN_DATE,ERROR_FOR_DIVISION_BY_ZERO"
_MYSQL_BATCH_SIZE = 1000

MYSQL_TYPES: dict[str, str] = {
    "text": "TEXT",
    "integer": "INT",
    "bigint": "BIGINT",
    "boolean": "BOOLEAN",
    "date": "DATE",
    "jsonb": "JSON",
    "uuid": "BINARY(16)",
}


class _LoadError(RuntimeError):
    pass


def _load_table(cursor: psycopg.Cursor, name: sql.Identifier, table: TableSpec) -> None:
    definitions = sql.SQL(", ").join(
        sql.SQL("{} {}").format(sql.Identifier(column.name), sql.SQL(column.sql_type))
        for column in table.columns
    )
    cursor.execute(sql.SQL("CREATE TABLE {} ({})").format(name, definitions))

    rows = (
        tuple(
            Jsonb(value) if column.sql_type == "jsonb" and value is not None else value
            for column, value in zip(table.columns, row, strict=True)
        )
        for row in table.rows
    )
    placeholders = sql.SQL(", ").join(sql.Placeholder() for _ in table.columns)
    cursor.executemany(sql.SQL("INSERT INTO {} VALUES ({})").format(name, placeholders), rows)


def _load_postgresql_dataset(url: str, seed: int) -> None:
    dataset = build_dataset(seed)
    try:
        with psycopg.connect(url) as connection, connection.cursor() as cursor:
            tables = []
            for schema in dataset.schemas:
                name = sql.Identifier(schema.name)
                cursor.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(name))
                cursor.execute(sql.SQL("CREATE SCHEMA {}").format(name))
                for table in schema.tables:
                    qualified_name = sql.Identifier(schema.name, table.name)
                    _load_table(cursor, qualified_name, table)
                    tables.append(qualified_name)
            cursor.execute(sql.SQL("ANALYZE {}").format(sql.SQL(", ").join(tables)))
    except psycopg.Error:
        raise RuntimeError(_LOAD_ERROR) from None


def _mysql_identifier(name: str) -> str:
    return "`" + name.replace("`", "``") + "`"


def _mysql_value(sql_type: str, value):
    if value is not None:
        if sql_type == "uuid":
            return value.bytes
        if sql_type == "jsonb":
            return json.dumps(value)
    return value


def _load_mysql_table(cursor, name: str, table: TableSpec) -> None:
    definitions = ", ".join(
        f"{_mysql_identifier(column.name)} {MYSQL_TYPES[column.sql_type]}"
        for column in table.columns
    )
    cursor.execute(f"CREATE TABLE {name} ({definitions})")

    placeholders = ", ".join("%s" for _ in table.columns)
    insert = f"INSERT INTO {name} VALUES ({placeholders})"
    for start in range(0, len(table.rows), _MYSQL_BATCH_SIZE):
        rows = [
            tuple(
                _mysql_value(column.sql_type, value)
                for column, value in zip(table.columns, row, strict=True)
            )
            for row in table.rows[start : start + _MYSQL_BATCH_SIZE]
        ]
        cursor.executemany(insert, rows)

    cursor.execute(f"ANALYZE TABLE {name}")
    if any(kind == "error" for _, _, kind, _ in cursor.fetchall()):
        raise _LoadError(_MYSQL_LOAD_ERROR)
    cursor.execute(f"SELECT COUNT(*) FROM {name}")
    if cursor.fetchone() != (len(table.rows),):
        raise _LoadError(_MYSQL_COUNT_ERROR)


def _load_mysql_dataset(url: str, seed: int) -> None:
    try:
        import pymysql
    except ImportError:
        raise _LoadError("Para cargar en MySQL instala rastro[mysql].") from None

    dataset = build_dataset(seed)
    try:
        connect_args = make_url(url).translate_connect_args(username="user")
        with (
            pymysql.connect(
                **connect_args, charset="utf8mb4", local_infile=False, binary_prefix=True
            ) as connection,
            connection.cursor() as cursor,
        ):
            cursor.execute("SET SESSION sql_mode = %s", (_MYSQL_SQL_MODE,))
            for schema in dataset.schemas:
                name = _mysql_identifier(schema.name)
                cursor.execute(f"DROP DATABASE IF EXISTS {name}")
                cursor.execute(
                    f"CREATE DATABASE {name} CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci"
                )
                for table in schema.tables:
                    _load_mysql_table(cursor, f"{name}.{_mysql_identifier(table.name)}", table)
            connection.commit()
    except (ArgumentError, ValueError, OverflowError, pymysql.MySQLError):
        raise _LoadError(_MYSQL_LOAD_ERROR) from None

    for schema in dataset.schemas:
        row_count = sum(len(table.rows) for table in schema.tables)
        print(f"{schema.name}: {len(schema.tables)} tablas, {row_count} filas")


def load_dataset(url: str, seed: int = DEFAULT_SEED) -> None:
    scheme, separator, _ = url.partition("://")
    if separator and scheme in {"postgresql", "postgres"}:
        _load_postgresql_dataset(url, seed)
    elif separator and scheme in {"mysql", "mysql+pymysql"}:
        _load_mysql_dataset(url, seed)
    else:
        raise _LoadError("No se pudo cargar el dataset.")


class _ArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        self.exit(2, "Argumentos inválidos. Usa --help para consultar las opciones.\n")


def _main() -> None:
    parser = _ArgumentParser(
        prog="python -m eval.dataset.load",
        description="Recrea el dataset sintético en PostgreSQL o MySQL.",
        add_help=False,
    )
    parser.add_argument("-h", "--help", action="help", help="Muestra esta ayuda.")
    parser.add_argument("--url", metavar="URL", help="URL de conexión. Por defecto, RASTRO_DB_URL.")
    parser.add_argument(
        "--seed", type=int, default=DEFAULT_SEED, metavar="N", help="Semilla del dataset."
    )
    args = parser.parse_args()
    url = args.url if args.url is not None else os.environ.get("RASTRO_DB_URL")
    if not url:
        parser.exit(2, "Indica --url o define RASTRO_DB_URL.\n")

    try:
        load_dataset(url, args.seed)
    except _LoadError as error:
        parser.exit(1, f"{error}\n")
    except RuntimeError:
        parser.exit(1, f"{_LOAD_ERROR}\n")


if __name__ == "__main__":
    _main()
