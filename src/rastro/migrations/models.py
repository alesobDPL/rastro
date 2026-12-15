from __future__ import annotations

import json
import re
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Literal

from pydantic import AfterValidator, ConfigDict, Field

from rastro.models import Category, SensitiveSubcategory, Status, _ContractModel

_Line = Annotated[int, Field(ge=1)]
_Count = Annotated[int, Field(ge=0)]
_DataType = Annotated[str, Field(max_length=64)]


def _validate_relative_path(path: str) -> str:
    if "\\" in path or re.match(r"^[A-Za-z]:", path):
        raise ValueError("La ruta debe ser relativa y usar separadores '/'.")
    if any(segment in {"", ".", ".."} for segment in path.split("/")):
        raise ValueError("La ruta contiene un segmento vacío, '.' o '..'.")
    return path


_RelativePath = Annotated[str, AfterValidator(_validate_relative_path)]


class Dialect(StrEnum):
    POSTGRES = "postgres"
    MYSQL = "mysql"


class FailOn(StrEnum):
    NONE = "none"
    SENSITIVE = "sensitive"
    PERSONAL = "personal"


class Outcome(StrEnum):
    PASS = "pass"
    WARN = "warn"
    FAIL = "fail"


class FileStatus(StrEnum):
    ANALYZED = "analyzed"
    SKIPPED_SYMLINK = "skipped_symlink"
    SKIPPED_TOO_LARGE = "skipped_too_large"
    SKIPPED_ENCODING = "skipped_encoding"
    UNREADABLE = "unreadable"
    SKIPPED_LIMIT = "skipped_limit"


class UnrecognizedKind(StrEnum):
    CREATE_AS = "create_as"
    CREATE_LIKE = "create_like"
    PARTITION_OF = "partition_of"
    DELIMITER = "delimiter"
    UNPARSED = "unparsed"


class ColumnOperation(StrEnum):
    CREATE_TABLE = "create_table"
    ADD_COLUMN = "add_column"
    RENAME_COLUMN = "rename_column"


class Classification(StrEnum):
    UNCLASSIFIED = "unclassified"
    DECLARED_PERSONAL = "declared_personal"
    MARKED_NOT_PERSONAL = "marked_not_personal"


class ConfigRef(_ContractModel):
    file_name: str
    sha256: str
    personal_entries: _Count
    not_personal_marks: _Count


class MigrationSettings(_ContractModel):
    dialect: Dialect
    default_schema: str
    fail_on: FailOn
    include: list[str]
    config: ConfigRef | None
    base_config_sha256: str | None


class Unrecognized(_ContractModel):
    line: _Line
    kind: UnrecognizedKind


class MigrationFile(_ContractModel):
    path: _RelativePath
    status: FileStatus
    statements: _Count
    unrecognized: list[Unrecognized]


class MigrationColumn(_ContractModel):
    model_config = ConfigDict(populate_by_name=True)

    path: _RelativePath
    line: _Line
    schema_name: str = Field(alias="schema")
    table: str
    column: str
    data_type: _DataType | None
    operation: ColumnOperation
    status: Literal[Status.PERSONAL, Status.AMBIGUOUS]
    sensitive: bool
    categories: list[Category]
    subcategories: list[SensitiveSubcategory]
    rule_ids: list[str]
    classification: Classification
    declared_category: Category | None
    classified_in_this_pr: bool


class MigrationSummary(_ContractModel):
    files: _Count
    analyzed_files: _Count
    columns_seen: _Count
    personal: _Count
    sensitive: _Count
    ambiguous: _Count
    unclassified: _Count
    unclassified_sensitive: _Count
    outcome: Outcome


class MigrationCheck(_ContractModel):
    schema_version: Literal["1"]
    rastro_version: str
    started_at: datetime
    finished_at: datetime
    settings: MigrationSettings
    files: list[MigrationFile]
    columns: list[MigrationColumn]
    summary: MigrationSummary

    def to_json(self) -> str:
        return self.model_dump_json(by_alias=True, indent=2)


def export_json_schema(path: Path) -> None:
    schema = MigrationCheck.model_json_schema(by_alias=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(schema, indent=2) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    export_json_schema(Path("schemas/migration-check-v1.schema.json"))
