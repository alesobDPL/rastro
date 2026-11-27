import math
import subprocess
import sys

import pytest
from pydantic import ValidationError

from rastro.llm.client import (
    Candidate,
    ColumnContext,
    ColumnVerdict,
    LLMCallError,
    TableRequest,
    TableResponse,
    Usage,
)
from rastro.llm.fake_client import FakeClient, FakeRule
from rastro.models import Category, LLMReason, SensitiveSubcategory


@pytest.fixture
def request_data():
    names = ["Señal_Straße", "destello", "trazo"]
    return TableRequest(
        schema_name="cúpula", table="lienzo",
        columns=[
            ColumnContext(name=name, data_type="text", status="ambiguous", categories=["contact"])
            for name in names
        ],
        candidates=[
            Candidate(name=name, data_type="text", null_ratio=None, avg_length=2.5, samples=samples)
            for name, samples in zip(names, [[], ["LÚMINA***"], []], strict=True)
        ],
    )


def test_table_request_payload(request_data):
    request_data.columns = request_data.columns[:1]
    request_data.candidates = request_data.candidates[:1]
    assert request_data.to_payload() == (
        '{"table":{"schema":"cúpula","name":"lienzo"},'
        '"columns":[{"name":"Señal_Straße","data_type":"text","status":"ambiguous",'
        '"categories":["contact"]}],"candidates":[{"name":"Señal_Straße","data_type":"text",'
        '"null_ratio":null,"avg_length":2.5,"samples":[]}]}'
    )


def test_candidate_sample_limit(request_data):
    candidate = request_data.candidates[0].model_dump()
    assert len(Candidate(**{**candidate, "samples": ["*"] * 5}).samples) == 5
    with pytest.raises(ValidationError, match="samples"):
        Candidate(**{**candidate, "samples": ["*"] * 6})


@pytest.mark.parametrize("update", [
    {"confidence": -0.01}, {"confidence": 1.01}, {"reason": "otro"}, {"extra": True},
])
def test_verdict_rejects_invalid_fields(update):
    fields = {
        "column": "iris_lunar", "is_personal": False, "category": None, "subcategory": None,
        "confidence": 0.0, "reason": "not_personal",
    }
    with pytest.raises(ValidationError, match=next(iter(update))):
        ColumnVerdict(**{**fields, **update})


def test_output_schema_requires_all_fields():
    for model in (ColumnVerdict, TableResponse):
        schema = model.model_json_schema()
        assert set(schema["required"]) == schema["properties"].keys()
        assert schema["additionalProperties"] is False


@pytest.mark.parametrize(("kind", "message"), [
    ("invalid_response", "La respuesta del modelo no es válida."),
    ("incomplete", "La respuesta del modelo quedó incompleta."),
    ("provider", "El proveedor de IA devolvió un error."),
    ("auth", "El proveedor de IA rechazó la autenticación."),
    ("quota", "Se agotó la cuota del proveedor de IA."),
])
def test_call_error_messages(kind, message):
    usage = Usage(input_tokens=10, cached_input_tokens=1, output_tokens=5, reasoning_tokens=2)
    error = LLMCallError(kind, usage=usage)
    assert error.kind == kind
    assert error.usage is usage
    assert error.args == (message,)
    assert str(error) == message


def test_call_error_rejects_unknown_kind_and_hides_cause():
    with pytest.raises(ValueError):
        LLMCallError("inesperado")
    with pytest.raises(ValueError):
        LLMCallError([])
    with pytest.raises(LLMCallError) as caught:
        raise LLMCallError("provider") from RuntimeError("centinela-privado")
    assert caught.value.usage is None
    assert "centinela-privado" not in str(caught.value)
    assert "centinela-privado" not in repr(caught.value)


def test_fake_rules_and_usage_are_deterministic(request_data):
    fake = FakeClient([
        FakeRule("STRASSE", Category.CONTACT, None, 0.8, LLMReason.COLUMN_NAME),
        FakeRule("señal", Category.LOCATION, None, 0.7, LLMReason.TABLE_CONTEXT),
        FakeRule("lúmina", Category.SENSITIVE, SensitiveSubcategory.HEALTH, 0.9,
                 LLMReason.FREE_TEXT_CONTENT),
    ])
    result = fake.classify(request_data)
    assert fake.classify(request_data) == result
    assert fake.requests == [request_data, request_data]
    assert [
        (v.column, v.is_personal, v.category, v.subcategory, v.confidence, v.reason)
        for v in result.verdicts
    ] == [
        ("Señal_Straße", True, "contact", None, 0.8, "column_name"),
        ("destello", True, "sensitive", "health", 0.9, "free_text_content"),
        ("trazo", False, None, None, 0.0, "not_personal"),
    ]
    assert result.usage.model_dump() == {
        "input_tokens": math.ceil(len(request_data.to_payload()) / 3),
        "cached_input_tokens": 0, "output_tokens": 150, "reasoning_tokens": 0,
    }


def test_fake_drops_and_appends_in_order(request_data):
    fake = FakeClient(drop_columns=["destello"], extra_columns=["ajena_z", "ajena_a"])
    result = fake.classify(request_data)
    assert [v.column for v in result.verdicts] == ["Señal_Straße", "trazo", "ajena_z", "ajena_a"]
    for extra in result.verdicts[-2:]:
        assert (extra.is_personal, extra.category, extra.subcategory, extra.confidence,
                extra.reason) == (True, "identifier", None, 1.0, "column_name")
    assert result.usage.output_tokens == 150


def test_fake_records_failed_request(request_data):
    error = LLMCallError("quota")
    fake = FakeClient(fail={request_data.table: error})
    with pytest.raises(LLMCallError) as caught:
        fake.classify(request_data)
    assert caught.value is error
    assert fake.requests == [request_data]


def test_import_without_openai():
    subprocess.run([
        sys.executable, "-c",
        "import sys, rastro.llm.client, rastro.llm.fake_client; assert 'openai' not in sys.modules",
    ], check=True)
