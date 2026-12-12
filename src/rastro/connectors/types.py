from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal, Protocol, runtime_checkable

from rastro.models import Source


@dataclass
class ColumnInfo:
    name: str
    data_type: str
    nullable: bool
    sampled: bool
    is_text: bool


@dataclass
class TableInfo:
    schema: str
    name: str
    estimated_rows: int | None
    columns: list[ColumnInfo]


@dataclass(frozen=True)
class CatalogNotice:
    kind: Literal["schema", "hidden_columns", "unreadable"]
    schema: str
    table: str | None = None


@dataclass
class TableSample:
    rows: int
    values: dict[str, list[str | None]] = field(repr=False)


class ConnectionFailed(Exception):
    def __init__(self) -> None:
        super().__init__("no se pudo abrir la sesión con la base de datos")


class UnsupportedEngine(Exception):
    pass


class InvalidUrl(Exception):
    pass


class MissingDriver(Exception):
    pass


class SchemaNotFound(Exception):
    def __init__(self, schema: str) -> None:
        super().__init__(f"no existe el esquema {schema!r}")


class CatalogReadError(Exception):
    pass


class TableReadError(Exception):
    pass


@runtime_checkable
class Connector(Protocol):
    def source(self) -> Source: ...

    def list_tables(
        self, schemas: Sequence[str] = (), exclude: Sequence[str] = ()
    ) -> list[TableInfo]: ...

    def sample(self, table: TableInfo, n: int) -> TableSample: ...

    def close(self) -> None: ...
