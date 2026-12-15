import unicodedata
from collections.abc import Hashable
from dataclasses import dataclass, field
from datetime import date
from hashlib import sha256
from pathlib import Path
from typing import Literal

import yaml
from pydantic import ConfigDict, Field, ValidationError, field_validator

from rastro.models import (
    Category,
    ConfigSettings,
    Dismissal,
    DismissalScope,
    StaleMark,
    Table,
    _ContractModel,
    _MarkReason,
)

_MAX_CONFIG_BYTES = 1024 * 1024


class MarkEntry(_ContractModel):
    model_config = ConfigDict(strict=True)

    schema_name: str = Field(alias="schema", min_length=1)
    table: str = Field(min_length=1)
    column: str | None = Field(default=None, min_length=1)
    reason: _MarkReason
    marked_by: str | None = Field(default=None, max_length=100)
    marked_at: date | None = None


class PersonalEntry(_ContractModel):
    model_config = ConfigDict(strict=True)

    schema_name: str = Field(alias="schema", min_length=1)
    table: str = Field(min_length=1)
    column: str = Field(min_length=1)
    category: Category
    reason: _MarkReason
    marked_by: str | None = Field(default=None, max_length=100)
    marked_at: date | None = None

    @field_validator("category", mode="before")
    @classmethod
    def parse_category(cls, value: object) -> object:
        if isinstance(value, str):
            try:
                return Category(value)
            except ValueError:
                raise ValueError("categoría no válida.") from None
        return value


class RastroConfig(_ContractModel):
    model_config = ConfigDict(strict=True)

    version: Literal[1]
    not_personal: list[MarkEntry] = Field(default_factory=list)
    personal: list[PersonalEntry] = Field(default_factory=list)

    @field_validator("version", mode="before")
    @classmethod
    def validate_version_type(cls, value: object) -> object:
        if type(value) is not int:
            raise ValueError("version debe ser 1.")
        return value


@dataclass
class LoadedConfig:
    file_name: str
    sha256: str
    config: RastroConfig
    duplicates: list[int]
    personal_duplicates: list[int] = field(default_factory=list)


@dataclass
class ConfigKeys:
    personal: dict[tuple[str, str, str], PersonalEntry]
    column_marks: set[tuple[str, str, str]]
    table_marks: set[tuple[str, str]]


class ConfigError(Exception):
    pass


class _UniqueKeyLoader(yaml.SafeLoader):
    def compose_mapping_node(self, anchor):
        node = super().compose_mapping_node(anchor)
        # Revisa las claves propias antes de que PyYAML incorpore las de una fusión.
        seen = set()
        merge_key = object()
        for key_node, _ in node.value:
            if key_node.tag == "tag:yaml.org,2002:merge":
                key = merge_key
            elif key_node.tag == "tag:yaml.org,2002:value":
                key = key_node.value
            else:
                key = self.construct_object(key_node, deep=True)
            if isinstance(key, Hashable):
                if key in seen:
                    raise ConfigError("rastro.yml: el YAML tiene claves duplicadas.")
                seen.add(key)
        return node


def _parse_yaml(raw: bytes) -> object:
    try:
        raw.decode("utf-8")
    except UnicodeDecodeError:
        raise ConfigError("rastro.yml: el archivo debe estar en UTF-8.") from None

    try:
        # Inspecciona eventos antes de que el cargador componga el grafo YAML.
        for event in yaml.parse(raw):
            if isinstance(event, yaml.AliasEvent):
                raise ConfigError("rastro.yml: el YAML no admite alias.")
        return yaml.load(raw, Loader=_UniqueKeyLoader)
    except ConfigError:
        raise
    except Exception:
        raise ConfigError("rastro.yml: el YAML no es válido.") from None


def _validate_config(document: object) -> RastroConfig:
    try:
        return RastroConfig.model_validate(document)
    except ValidationError as error:
        location = error.errors(include_input=False, include_context=False)[0]["loc"]
        if location == ("version",):
            message = "version debe ser 1."
        elif (
            len(location) >= 2
            and location[0] in {"not_personal", "personal"}
            and isinstance(location[1], int)
        ):
            entry = f"la entrada {location[1] + 1} de {location[0]}"
            message = f"{entry} no es válida."
            if location[2:] == ("reason",):
                message = f"{entry} tiene un motivo vacío o de más de 200 caracteres."
        else:
            message = "la configuración no es válida."
        raise ConfigError(f"rastro.yml: {message}") from None


def _sanitize(value: str) -> str:
    value = "".join("?" if unicodedata.category(char) in {"Cc", "Cf"} else char for char in value)
    return f"> {value}" if value.lstrip().startswith("::") else value


def load_config(path: Path) -> LoadedConfig:
    try:
        with path.open("rb") as stream:
            raw = stream.read(_MAX_CONFIG_BYTES + 1)
    except OSError:
        raise ConfigError("rastro.yml: no se pudo leer el archivo.") from None
    if len(raw) > _MAX_CONFIG_BYTES:
        raise ConfigError("rastro.yml: el archivo supera 1 MiB.")

    config = _validate_config(_parse_yaml(raw))
    seen = set()
    duplicates = []
    for index, entry in enumerate(config.not_personal, start=1):
        key = (entry.schema_name, entry.table, entry.column)
        if key in seen:
            duplicates.append(index)
        seen.add(key)

    seen_personal = set()
    personal_duplicates = []
    for index, entry in enumerate(config.personal, start=1):
        key = (entry.schema_name, entry.table, entry.column)
        if key in seen:
            column = ".".join(_sanitize(part) for part in key)
            raise ConfigError(
                f"rastro.yml: la columna {column} está en personal y en not_personal."
            )
        if key in seen_personal:
            personal_duplicates.append(index)
        seen_personal.add(key)

    return LoadedConfig(path.name, sha256(raw).hexdigest(), config, duplicates, personal_duplicates)


def config_keys(loaded: LoadedConfig) -> ConfigKeys:
    keys = ConfigKeys(personal={}, column_marks=set(), table_marks=set())
    for entry in loaded.config.personal:
        keys.personal.setdefault((entry.schema_name, entry.table, entry.column), entry)
    for mark in loaded.config.not_personal:
        if mark.column is None:
            keys.table_marks.add((mark.schema_name, mark.table))
        else:
            keys.column_marks.add((mark.schema_name, mark.table, mark.column))
    return keys


def apply_marks(tables: list[Table], loaded: LoadedConfig) -> ConfigSettings:
    duplicates = set(loaded.duplicates)
    marks = {
        (entry.schema_name, entry.table, entry.column): entry
        for index, entry in enumerate(loaded.config.not_personal, start=1)
        if index not in duplicates
    }
    applied = set()
    for table in tables:
        table_key = (table.schema_name, table.name, None)
        table_mark = marks.get(table_key)
        if table_mark is not None and table.columns:
            applied.add(table_key)
        for column in table.columns:
            column_key = (table.schema_name, table.name, column.name)
            column_mark = marks.get(column_key)
            if column_mark is not None:
                applied.add(column_key)
            mark = column_mark or table_mark
            if mark is not None:
                scope = DismissalScope.COLUMN if column_mark is not None else DismissalScope.TABLE
                column.dismissal = Dismissal(
                    scope=scope,
                    reason=mark.reason,
                    marked_by=mark.marked_by,
                    marked_at=mark.marked_at,
                )

    return ConfigSettings(
        file_name=loaded.file_name,
        sha256=loaded.sha256,
        marks=len(marks),
        applied=len(applied),
        stale=[
            StaleMark(schema=schema, table=table, column=column)
            for schema, table, column in marks
            if (schema, table, column) not in applied
        ],
    )
