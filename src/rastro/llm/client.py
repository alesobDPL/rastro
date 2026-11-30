from __future__ import annotations

import json
from typing import Literal, Protocol

from pydantic import Field

from rastro.models import Category, LLMReason, SensitiveSubcategory, Status, _ContractModel


class ColumnContext(_ContractModel):
    name: str
    data_type: str
    status: Status
    categories: list[Category]


class Candidate(_ContractModel):
    name: str
    data_type: str
    null_ratio: float | None
    avg_length: float | None
    samples: list[str] = Field(max_length=5)


class TableRequest(_ContractModel):
    schema_name: str
    table: str
    columns: list[ColumnContext]
    candidates: list[Candidate]

    def to_payload(self) -> str:
        fields = self.model_dump(mode="json", include={"columns", "candidates"})
        payload = {"table": {"schema": self.schema_name, "name": self.table}, **fields}
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


class ColumnVerdict(_ContractModel):
    column: str
    is_personal: bool
    category: Category | None
    subcategory: SensitiveSubcategory | None
    confidence: float = Field(ge=0, le=1)
    reason: LLMReason


class TableResponse(_ContractModel):
    columns: list[ColumnVerdict]


class Usage(_ContractModel):
    input_tokens: int
    cached_input_tokens: int
    output_tokens: int
    reasoning_tokens: int


class TableResult(_ContractModel):
    verdicts: list[ColumnVerdict]
    usage: Usage


_ErrorKind = Literal["invalid_response", "incomplete", "provider", "auth", "quota"]
_ERROR_MESSAGES = {
    "invalid_response": "La respuesta del modelo no es válida.",
    "incomplete": "La respuesta del modelo quedó incompleta.",
    "provider": "El proveedor de IA devolvió un error.",
    "auth": "El proveedor de IA rechazó la autenticación.",
    "quota": "Se agotó la cuota del proveedor de IA.",
}


class LLMCallError(Exception):
    def __init__(self, kind: _ErrorKind, *, usage: Usage | None = None) -> None:
        if not isinstance(kind, str) or kind not in _ERROR_MESSAGES:
            raise ValueError("El tipo de error de IA no es válido.")
        self.kind = kind
        self.usage = usage
        super().__init__(_ERROR_MESSAGES[kind])


class LLMClient(Protocol):
    def classify(self, request: TableRequest) -> TableResult: ...
