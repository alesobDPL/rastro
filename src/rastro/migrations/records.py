from __future__ import annotations

from dataclasses import dataclass

from rastro.migrations.models import ColumnOperation, Dialect, FailOn, FileStatus, UnrecognizedKind


@dataclass(frozen=True)
class ExtractedColumn:
    line: int
    schema: str
    table: str
    column: str
    data_type: str | None
    is_text: bool
    operation: ColumnOperation


@dataclass(frozen=True)
class UnrecognizedStatement:
    line: int
    kind: UnrecognizedKind


@dataclass(frozen=True)
class ReadResult:
    statements: int
    columns: tuple[ExtractedColumn, ...]
    unrecognized: tuple[UnrecognizedStatement, ...]


@dataclass(frozen=True)
class CollectedFile:
    path: str
    status: FileStatus
    text: str | None


@dataclass(frozen=True)
class CheckOptions:
    dialect: Dialect
    default_schema: str
    fail_on: FailOn
    include: tuple[str, ...]
