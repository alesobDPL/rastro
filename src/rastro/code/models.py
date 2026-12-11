from __future__ import annotations

import json
import re
from collections import Counter
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from rastro.models import Category, Recommendation

SCHEMA_VERSION = "1"

_Sha256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
_NonNegativeInt = Annotated[int, Field(ge=0)]
_DRIVE_PREFIX = re.compile(r"^[A-Za-z]:")


class CodeFindingKind(StrEnum):
    PII_IN_LOGS = "pii_in_logs"
    PII_TO_THIRD_PARTY = "pii_to_third_party"


class Sink(StrEnum):
    LOGGING = "logging"
    CONSOLE = "console"
    PRINT = "print"
    SEGMENT = "segment"
    MIXPANEL = "mixpanel"
    POSTHOG = "posthog"
    SENTRY = "sentry"
    AMPLITUDE = "amplitude"
    GTAG = "gtag"
    META_PIXEL = "meta_pixel"
    DATA_LAYER = "data_layer"


class Language(StrEnum):
    PYTHON = "python"
    JAVASCRIPT = "javascript"
    TYPESCRIPT = "typescript"


class MatchedAs(StrEnum):
    NAME = "name"
    INVENTORY = "inventory"
    WHOLE_OBJECT = "whole_object"


class _CodeContract(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class CodeSource(_CodeContract):
    root_name: str = Field(min_length=1, max_length=255)

    @field_validator("root_name")
    @classmethod
    def validate_root_name(cls, value: str) -> str:
        if "/" in value or "\\" in value or _DRIVE_PREFIX.match(value) or value in {".", ".."}:
            raise ValueError("root_name debe ser el nombre de la carpeta raíz.")
        return value


class InventoryRef(_CodeContract):
    sha256: _Sha256
    names: _NonNegativeInt


class CodeSettings(_CodeContract):
    semgrep_version: str
    rules_sha256: _Sha256
    languages: list[Language]
    excluded: list[str]
    inventory: InventoryRef | None


class FilesWithErrors(_CodeContract):
    parse: _NonNegativeInt
    timeout: _NonNegativeInt
    other: _NonNegativeInt


class FilesSkipped(_CodeContract):
    too_large: _NonNegativeInt


class ByCategory(_CodeContract):
    pii_in_logs: _NonNegativeInt
    pii_to_third_party: _NonNegativeInt


class CodeSummary(_CodeContract):
    files_scanned: _NonNegativeInt
    files_with_errors: FilesWithErrors
    files_skipped: FilesSkipped
    findings: _NonNegativeInt
    by_category: ByCategory
    sensitive_findings: _NonNegativeInt
    nosemgrep_ignored: _NonNegativeInt


class CodeFinding(_CodeContract):
    rule_id: str = Field(pattern=r"^rastro\.(python|js)\.[a-z0-9_]+$")
    kind: CodeFindingKind
    sink: Sink
    path: str
    line_start: int = Field(ge=1)
    line_end: int = Field(ge=1)
    language: Language
    data_categories: list[Category] = Field(min_length=1, json_schema_extra={"uniqueItems": True})
    sensitive: bool
    confidence: float = Field(ge=0, le=1)
    matched_as: MatchedAs
    names: list[Annotated[str, Field(pattern=r"^[a-z0-9_]{1,64}$")]] = Field(
        max_length=5, json_schema_extra={"uniqueItems": True}
    )
    recommendations: list[Annotated[str, Field(pattern=r"^[a-z_]{1,64}$")]]

    @field_validator("path")
    @classmethod
    def validate_path(cls, value: str) -> str:
        if "\\" in value or _DRIVE_PREFIX.match(value):
            raise ValueError("path debe ser una ruta relativa con separadores '/'.")
        if any(segment in {"", ".", ".."} for segment in value.split("/")):
            raise ValueError("path contiene un segmento vacío, '.' o '..'.")
        return value

    @field_validator("data_categories")
    @classmethod
    def validate_data_categories(cls, value: list[Category]) -> list[Category]:
        if len(set(value)) != len(value):
            raise ValueError("data_categories contiene categorías repetidas.")
        return value

    @field_validator("names")
    @classmethod
    def validate_names(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("names contiene nombres repetidos.")
        return value

    @model_validator(mode="after")
    def validate_line_range(self) -> CodeFinding:
        if self.line_end < self.line_start:
            raise ValueError("line_end debe ser mayor o igual que line_start.")
        return self


class CodeScan(_CodeContract):
    kind: Literal["code"]
    schema_version: Literal["1"]
    rastro_version: str
    started_at: datetime
    finished_at: datetime
    source: CodeSource
    settings: CodeSettings
    summary: CodeSummary
    findings: list[CodeFinding]
    recommendations: list[Recommendation]

    @model_validator(mode="after")
    def validate_summary(self) -> CodeScan:
        if self.summary.findings != len(self.findings):
            raise ValueError("summary.findings debe coincidir con el total de hallazgos.")
        counts = Counter(finding.kind for finding in self.findings)
        expected = {kind.value: counts[kind] for kind in CodeFindingKind}
        if self.summary.by_category.model_dump() != expected:
            raise ValueError("summary.by_category debe coincidir con los hallazgos de cada tipo.")
        if self.summary.sensitive_findings != sum(finding.sensitive for finding in self.findings):
            raise ValueError("summary.sensitive_findings debe contar los hallazgos sensibles.")
        return self

    @model_validator(mode="after")
    def validate_finding_order(self) -> CodeScan:
        locations = [
            (finding.path, finding.line_start, finding.rule_id) for finding in self.findings
        ]
        if locations != sorted(locations):
            raise ValueError("Los hallazgos deben estar en orden de path, line_start y rule_id.")
        return self

    @model_validator(mode="after")
    def validate_recommendations(self) -> CodeScan:
        catalog = {recommendation.id for recommendation in self.recommendations}
        if len(catalog) != len(self.recommendations):
            raise ValueError("El catálogo de recomendaciones contiene ids duplicados.")
        cited = {identifier for finding in self.findings for identifier in finding.recommendations}
        if catalog != cited:
            raise ValueError("El catálogo debe contener exactamente las recomendaciones citadas.")
        return self

    def to_json(self) -> str:
        return self.model_dump_json(by_alias=True, indent=2)

    @classmethod
    def from_json(cls, text: str) -> CodeScan:
        return cls.model_validate_json(text)


def export_json_schema(path: Path) -> None:
    schema = CodeScan.model_json_schema(by_alias=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(schema, indent=2) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    export_json_schema(Path("schemas/code-scan-v1.schema.json"))
