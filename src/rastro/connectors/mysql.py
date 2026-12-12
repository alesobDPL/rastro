import re
from collections.abc import Mapping, Sequence
from fnmatch import fnmatchcase

import pymysql
from sqlalchemy import (
    Connection,
    Engine,
    Select,
    bindparam,
    column,
    create_engine,
    literal_column,
    make_url,
    select,
    text,
)
from sqlalchemy import table as sql_table
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.sql import quoted_name

from rastro.connectors import sampling
from rastro.connectors.types import (
    CatalogNotice,
    CatalogReadError,
    ColumnInfo,
    ConnectionFailed,
    SchemaNotFound,
    TableInfo,
    TableReadError,
    TableSample,
)
from rastro.models import Source

CONNECT_TIMEOUT_SECONDS = 10
SYSTEM_SCHEMAS = frozenset({"mysql", "information_schema", "performance_schema", "sys"})

_OVERRIDDEN_OPTIONS = ("local_infile", "init_command", "charset")
_TEXT_TYPES = frozenset(
    {"char", "varchar", "tinytext", "text", "mediumtext", "longtext", "enum", "set"}
)
_SAMPLED_TYPES = frozenset(
    {"smallint", "mediumint", "int", "bigint", "decimal", "float", "double", "json"}
)
_SCHEMA_GRANT = re.compile(r"GRANT ([A-Z0-9_, ]+) ON (?:\*\.\*|`((?:[^`]|``)+)`\.\*) TO ")

_SCHEMAS = text("SELECT SCHEMA_NAME FROM information_schema.SCHEMATA")

_CATALOG = text("""
    SELECT t.TABLE_SCHEMA AS schema_name, t.TABLE_NAME AS table_name, t.TABLE_ROWS AS table_rows,
           c.COLUMN_NAME AS column_name, c.COLUMN_TYPE AS column_type, c.DATA_TYPE AS data_type,
           c.IS_NULLABLE = 'YES' AS nullable
    FROM information_schema.TABLES AS t
    LEFT JOIN information_schema.COLUMNS AS c
      ON c.TABLE_SCHEMA = t.TABLE_SCHEMA AND c.TABLE_NAME = t.TABLE_NAME
    WHERE t.TABLE_TYPE = 'BASE TABLE' AND t.TABLE_SCHEMA IN :schemas
    ORDER BY t.TABLE_SCHEMA, t.TABLE_NAME, c.ORDINAL_POSITION
""").bindparams(bindparam("schemas", expanding=True))


def classify(data_type: str, column_type: str) -> tuple[bool, bool]:
    data_type = data_type.lower()
    if data_type == "tinyint":
        return False, not column_type.lower().startswith("tinyint(1)")
    is_text = data_type in _TEXT_TYPES
    return is_text, is_text or data_type in _SAMPLED_TYPES


def table_read_error(exc) -> TableReadError:
    code = exc.args[0] if isinstance(exc, pymysql.err.Error) and exc.args else None
    if type(code) is not int:
        return TableReadError("error al leer la tabla")
    if code in (1142, 1143, 1044):
        return TableReadError("permiso denegado al leer la tabla")
    if code == 3024:
        return TableReadError("la consulta superó el tiempo máximo")
    return TableReadError(f"error al leer la tabla (código {code})")


def _confirmed_schemas(lines: Sequence[str], schemas: Sequence[str]) -> set[str]:
    if any(line.startswith("REVOKE ") for line in lines):
        return set()

    confirmed = set()
    for line in lines:
        match = _SCHEMA_GRANT.match(line)
        if match is None:
            continue
        privileges, name = match.groups()
        if {privilege.strip() for privilege in privileges.split(",")}.isdisjoint(
            {"SELECT", "ALL PRIVILEGES", "ALL"}
        ):
            continue
        if name is None:
            return set(schemas)
        confirmed.add(name.replace("``", "`").replace(r"\_", "_").replace(r"\%", "%"))
    return confirmed.intersection(schemas)


def _visibility_error_code(exc: Exception) -> int | None:
    original = getattr(exc, "orig", None) if isinstance(exc, SQLAlchemyError) else exc
    code = original.args[0] if isinstance(original, pymysql.err.Error) and original.args else None
    if type(code) is not int:
        return None
    if 2000 <= code <= 2999:
        raise ConnectionFailed() from None
    return code


def _read_grants(connection: Connection) -> list[str]:
    try:
        grants = [row[0] for row in connection.execute(text("SHOW GRANTS"))]
    except Exception as exc:
        _visibility_error_code(exc)
        return []
    return [
        grant.decode("utf-8", errors="replace") if isinstance(grant, bytes) else grant
        for grant in grants
    ]


def _can_select(connection: Connection, query: Select) -> bool | None:
    # None indica que la consulta falló por un motivo distinto de los permisos.
    try:
        connection.execute(query.limit(0))
    except Exception as exc:
        return False if _visibility_error_code(exc) in (1142, 1143) else None
    return True


def connect_args(url_query: Mapping[str, str], statement_timeout_ms: int) -> dict:
    args = {
        "local_infile": False,
        "charset": "utf8mb4",
        "init_command": (
            "SET SESSION transaction_read_only = ON, "
            f"SESSION max_execution_time = {int(statement_timeout_ms)}, "
            "SESSION information_schema_stats_expiry = 0"
        ),
    }
    if "connect_timeout" not in url_query:
        args["connect_timeout"] = CONNECT_TIMEOUT_SECONDS
    return args


class MySQLConnector:
    def __init__(self, url: str, *, statement_timeout_ms: int = 30000) -> None:
        try:
            parsed_url = make_url(url).set(drivername="mysql+pymysql")
            parsed_url = parsed_url.difference_update_query(_OVERRIDDEN_OPTIONS)
            self._engine = create_engine(
                parsed_url,
                connect_args=connect_args(parsed_url.query, statement_timeout_ms),
                hide_parameters=True,
                logging_name=__name__,
                pool_logging_name=__name__,
            )
        except (SQLAlchemyError, pymysql.err.Error, TypeError, ValueError):
            raise ConnectionFailed() from None
        # El motor y el pool pueden registrar muestras y errores del driver.
        self._engine.logger.disabled = True
        self._engine.pool.logger.disabled = True
        self._selected_schemas: list[str] | None = None

    @property
    def engine(self) -> Engine:
        return self._engine

    def source(self) -> Source:
        url = self.engine.url
        return Source(
            engine="mysql",
            host=url.host,
            port=url.port,
            database=url.database or "",
            user=url.username or "",
        )

    def _connect(self) -> Connection:
        try:
            return self.engine.connect()
        except (SQLAlchemyError, pymysql.err.Error, OSError, TypeError, ValueError):
            raise ConnectionFailed() from None

    def list_tables(
        self, schemas: Sequence[str] = (), exclude: Sequence[str] = ()
    ) -> list[TableInfo]:
        tables: dict[tuple[str, str], TableInfo] = {}
        session = self._connect()
        try:
            with session as connection:
                existing = set(connection.scalars(_SCHEMAS))
                database = self.engine.url.database
                if schemas:
                    for schema in schemas:
                        if schema not in existing:
                            raise SchemaNotFound(schema)
                    selected = list(schemas)
                elif database:
                    selected = [database]
                else:
                    selected = sorted(existing - SYSTEM_SCHEMAS)

                for row in connection.execute(_CATALOG, {"schemas": selected}):
                    qualified_name = f"{row.schema_name}.{row.table_name}"
                    if any(fnmatchcase(qualified_name, pattern) for pattern in exclude):
                        continue

                    key = (row.schema_name, row.table_name)
                    if key not in tables:
                        tables[key] = TableInfo(row.schema_name, row.table_name, row.table_rows, [])
                    if row.column_name is not None:
                        is_text, sampled = classify(row.data_type, row.column_type)
                        tables[key].columns.append(
                            ColumnInfo(
                                row.column_name,
                                row.column_type,
                                bool(row.nullable),
                                sampled,
                                is_text,
                            )
                        )
        except (SQLAlchemyError, pymysql.err.Error, ValueError) as exc:
            original = getattr(exc, "orig", None) if isinstance(exc, SQLAlchemyError) else exc
            code = (
                original.args[0]
                if isinstance(original, pymysql.err.Error) and original.args
                else None
            )
            if type(code) is not int:
                raise CatalogReadError("error desconocido") from None
            if 2000 <= code <= 2999:
                raise ConnectionFailed() from None
            if code in (1142, 1143, 1044):
                raise CatalogReadError("permiso denegado") from None
            if code == 3024:
                raise CatalogReadError("la consulta superó el tiempo máximo") from None
            raise CatalogReadError(f"error del servidor (código {code})") from None
        self._selected_schemas = selected
        return list(tables.values())

    def catalog_notices(self, tables: Sequence[TableInfo]) -> list[CatalogNotice]:
        selected = self._selected_schemas
        if selected is None:
            return []

        with self._connect() as connection:
            confirmed = _confirmed_schemas(_read_grants(connection), selected)
            notices = [
                CatalogNotice("schema", schema) for schema in selected if schema not in confirmed
            ]
            for table in tables:
                if table.schema in confirmed:
                    continue
                relation = sql_table(
                    quoted_name(table.name, True),
                    *(column(quoted_name(info.name, True)) for info in table.columns),
                    schema=quoted_name(table.schema, True),
                )
                star = select(literal_column("*")).select_from(relation)
                if _can_select(connection, star) is not False:
                    continue
                readable = _can_select(connection, select(*relation.c)) if table.columns else False
                if readable is not None:
                    kind = "hidden_columns" if readable else "unreadable"
                    notices.append(CatalogNotice(kind, table.schema, table.name))
        return notices

    def sample(self, table: TableInfo, n: int) -> TableSample:
        if not any(info.sampled for info in table.columns):
            return TableSample(rows=0, values={})

        try:
            with self._connect() as connection:
                return sampling.sample_table(
                    connection,
                    table,
                    n,
                    map_error=table_read_error,
                    driver_errors=(pymysql.err.Error,),
                )
        except (SQLAlchemyError, pymysql.err.Error, TypeError, ValueError, RecursionError) as exc:
            raise table_read_error(getattr(exc, "orig", exc)) from None

    def close(self) -> None:
        self.engine.dispose()
