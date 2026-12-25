import subprocess
import sys
import tomllib
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

from rastro.llm.client import LLMCallError, TableRequest, TableResponse, TableResult, Usage

ROOT = Path(__file__).resolve().parents[3]
TEST_KEY = "sk-ficticia-para-pruebas"
PRIVATE_VALUE = "muestra-inventada-reservada"
OFFICIAL_URL = "https://api.openai.com/v1"
VALID_TEXT = (
    '{"columns":[{"column":"tono","is_personal":false,"category":null,'
    '"subcategory":null,"confidence":0.9,"reason":"not_personal"}]}'
)


class FakeSDK:
    def __init__(self, *outcomes):
        self.responses = self
        self.calls = []
        self.outcomes = iter(outcomes)

    def create(self, **kwargs):
        self.calls.append(kwargs)
        outcome = next(self.outcomes)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class APIConnectionError(Exception):
    pass


class APITimeoutError(APIConnectionError):
    pass


class RetryAfterError(Exception):
    def __init__(self, status, headers=None, with_response=True):
        super().__init__(f"{TEST_KEY} {PRIVATE_VALUE}")
        self.status_code = status
        self.body = {"error": {"code": "temporal"}}
        if with_response:
            self.response = SimpleNamespace(headers=headers if headers is not None else {})


class ProviderError(Exception):
    def __init__(self, status, code=None, usage=None):
        super().__init__(f"{TEST_KEY} {PRIVATE_VALUE}")
        self.status_code = status
        self.body = {"error": {"code": code}}
        self.usage = usage


def sdk_usage():
    return SimpleNamespace(
        input_tokens=40, input_tokens_details=SimpleNamespace(cached_tokens=10),
        output_tokens=20, output_tokens_details=SimpleNamespace(reasoning_tokens=5),
    )


def expected_usage(attempts=1):
    return Usage(input_tokens=40 * attempts, cached_input_tokens=10 * attempts,
                 output_tokens=20 * attempts, reasoning_tokens=5 * attempts)


def response(text=VALID_TEXT, status="completed"):
    return SimpleNamespace(output_text=text, status=status, usage=sdk_usage())


def table_request():
    return TableRequest(schema_name="esmaltes", table=PRIVATE_VALUE, columns=[], candidates=[])


def make_client(*outcomes, **options):
    from rastro.llm.openai_client import OpenAIClient

    sdk = FakeSDK(*outcomes)
    waits = []
    client = OpenAIClient("gpt-6-luna", "low", api_key=TEST_KEY, sdk_client=sdk,
                          sleep=waits.append, **options)
    return client, sdk, waits


def assert_strict(node):
    if isinstance(node, list):
        for item in node:
            assert_strict(item)
    if isinstance(node, dict):
        if node.get("type") == "object":
            assert node["additionalProperties"] is False
            assert set(node["required"]) == set(node["properties"])
        for value in node.values():
            assert_strict(value)


def test_structured_responses_call():
    client, sdk, waits = make_client(response(), system_prompt="Clasifica los tonos.",
                                     max_output_tokens=800, timeout_s=17)
    request = table_request()
    result = client.classify(request)
    assert isinstance(result, TableResult)
    assert result.verdicts == TableResponse.model_validate_json(VALID_TEXT).columns
    assert result.usage == expected_usage()
    assert waits == []
    call, = sdk.calls
    fmt = call["text"]["format"]
    schema = fmt["schema"]
    assert call == {
        "model": "gpt-6-luna", "instructions": "Clasifica los tonos.",
        "input": request.to_payload(),
        "text": {"format": {"type": "json_schema", "name": "table_response", "strict": True,
                            "schema": schema}},
        "reasoning": {"effort": "low"}, "max_output_tokens": 800, "store": False, "timeout": 17,
    }
    assert schema["properties"]["columns"] == TableResponse.model_json_schema()["properties"][
        "columns"]
    assert "ColumnVerdict" in schema["$defs"]
    assert_strict(schema)


def test_schema_adapter_requires_optional_properties_at_every_depth():
    from rastro.llm.openai_client import _strict_schema

    leaf = {"type": "object", "properties": {"label": {"type": "string"}}}
    schema = {
        "type": "object", "$defs": {"Leaf": leaf},
        "properties": {"items": {"type": "array", "items": {"anyOf": [leaf, {"type": "null"}]}}},
    }
    assert_strict(_strict_schema(schema))


@pytest.mark.parametrize("partial", [None, SimpleNamespace(output_tokens=2)])
def test_missing_usage_fields_default_to_zero(partial):
    reply = response()
    reply.usage = partial
    client, _, _ = make_client(reply)
    assert client.classify(table_request()).usage == Usage(
        input_tokens=0, cached_input_tokens=0, output_tokens=getattr(partial, "output_tokens", 0),
        reasoning_tokens=0,
    )


@pytest.mark.parametrize("status", [429, 503])
def test_transient_error_waits_once_then_succeeds(status):
    client, sdk, waits = make_client(ProviderError(status, "temporal"), response())
    assert client.classify(table_request()).usage == expected_usage()
    assert len(sdk.calls) == 2
    assert len(waits) == 1
    assert 0 < waits[0] < 5


def test_invalid_response_is_not_retried_by_the_client():
    client, sdk, waits = make_client(response(PRIVATE_VALUE), response())
    with pytest.raises(LLMCallError) as caught:
        client.classify(table_request())
    assert caught.value.kind == "invalid_response"
    assert caught.value.usage == expected_usage()
    assert caught.value.__cause__ is None and caught.value.__context__ is None
    assert len(sdk.calls) == 1
    assert waits == []


@pytest.mark.parametrize(("replies", "failed_calls"), [
    ([PRIVATE_VALUE, VALID_TEXT], 0), ([PRIVATE_VALUE, PRIVATE_VALUE], 1),
])
def test_layer_repeats_invalid_response_only_once(replies, failed_calls):
    from rastro.llm.layer import LLMOptions, run_llm_layer
    from rastro.models import Column, Table

    column = Column(name="tono", status="not_personal", data_type="text", nullable=True,
                    null_ratio=None, sensitive=False, categories=[], masked_samples=[],
                    findings=[])
    table = Table(schema_name="esmaltes", name="colores", estimated_rows=None, sampled_rows=0,
                  error=None, columns=[column])
    client, sdk, _ = make_client(*map(response, replies), response())
    _, _, summary = run_llm_layer([table], {}, {}, LLMOptions(), client, None)
    assert len(sdk.calls) == 2
    assert summary.calls == summary.sent_columns == 1
    assert summary.failed_calls == failed_calls
    assert summary.input_tokens == 80 and summary.output_tokens == 40


@pytest.mark.parametrize(("outcomes", "kind", "billed_attempts", "waits_expected"), [
    ([ProviderError(502, usage=sdk_usage()), ProviderError(500), ProviderError(503)],
     "provider", 1, 2),
    ([response('{"columns":42}')], "invalid_response", 1, 0),
    ([ProviderError(503, usage=sdk_usage()), response(PRIVATE_VALUE)], "invalid_response", 2, 1),
    ([response(status="incomplete")], "incomplete", 1, 0),
    ([response(status="failed")], "provider", 1, 0),
    ([ProviderError(401)], "auth", 0, 0),
    ([ProviderError(429, "insufficient_quota")], "quota", 0, 0),
    ([RuntimeError(f"{TEST_KEY} {PRIVATE_VALUE}")], "provider", 0, 0),
])
def test_error_mapping_usage_and_privacy(outcomes, kind, billed_attempts, waits_expected):
    client, sdk, waits = make_client(*outcomes)
    with pytest.raises(LLMCallError) as caught:
        client.classify(table_request())
    error = caught.value
    assert error.kind == kind
    if billed_attempts:
        assert error.usage == expected_usage(billed_attempts)
    assert len(sdk.calls) == len(outcomes)
    assert len(waits) == waits_expected
    for rendered in (str(error), repr(error), repr(client)):
        assert TEST_KEY not in rendered
        assert PRIVATE_VALUE not in rendered
    public_values = [value for name, value in vars(client).items() if not name.startswith("_")]
    assert TEST_KEY not in public_values


TRANSIENT_FAILURES = [
    pytest.param(lambda: TimeoutError(f"{TEST_KEY} {PRIVATE_VALUE}"), id="timeout"),
    pytest.param(lambda: ConnectionError(f"{TEST_KEY} {PRIVATE_VALUE}"), id="connection"),
    pytest.param(lambda: APITimeoutError(f"{TEST_KEY} {PRIVATE_VALUE}"), id="sdk-timeout"),
    pytest.param(lambda: APIConnectionError(f"{TEST_KEY} {PRIVATE_VALUE}"), id="sdk-connection"),
]


@pytest.mark.parametrize("failure", TRANSIENT_FAILURES)
@pytest.mark.parametrize("failures", [1, 2])
def test_network_failures_are_retried_until_success(failure, failures):
    client, sdk, waits = make_client(*[failure() for _ in range(failures)], response())
    assert client.classify(table_request()).usage == expected_usage()
    assert len(sdk.calls) == failures + 1
    assert waits == [0.5, 2][:failures]


@pytest.mark.parametrize("failure", TRANSIENT_FAILURES)
def test_three_network_failures_give_provider_error(failure):
    client, sdk, waits = make_client(failure(), failure(), failure())
    with pytest.raises(LLMCallError) as caught:
        client.classify(table_request())
    assert caught.value.kind == "provider"
    assert len(sdk.calls) == 3
    assert waits == [0.5, 2]
    for rendered in (str(caught.value), repr(caught.value)):
        assert TEST_KEY not in rendered
        assert PRIVATE_VALUE not in rendered


@pytest.mark.parametrize(("header", "expected"), [
    ("7", 7), ("120", 30), ("1", 1), ("0.2", 0.5), ("0", 0.5),
    ("-1", 0.5), ("nan", 0.5), ("inf", 0.5),
    ("Wed, 21 Oct 2026 07:28:00 GMT", 0.5), ("", 0.5), (None, 0.5),
])
def test_retry_after_is_bounded_and_validated(header, expected):
    headers = {} if header is None else {"Retry-After": header}
    client, _, waits = make_client(RetryAfterError(429, headers), response())
    client.classify(table_request())
    assert waits == [expected]


def test_retry_after_applies_to_the_second_wait_with_a_floor_of_two_seconds():
    client, _, waits = make_client(
        RetryAfterError(503, {"Retry-After": "7"}), RetryAfterError(503, {"Retry-After": "1"}),
        response(),
    )
    client.classify(table_request())
    assert waits == [7, 2]


def test_retry_after_without_response_uses_normal_wait():
    client, _, waits = make_client(RetryAfterError(503, with_response=False), response())
    client.classify(table_request())
    assert waits == [0.5]


def test_unreadable_retry_after_never_raises():
    class BrokenHeaders:
        def get(self, *_):
            raise RuntimeError(TEST_KEY)

    client, _, waits = make_client(RetryAfterError(503, BrokenHeaders()), response())
    client.classify(table_request())
    assert waits == [0.5]


def test_mixed_failures_never_exceed_three_requests():
    client, sdk, waits = make_client(ProviderError(503), ProviderError(503),
                                     response(PRIVATE_VALUE), response())
    with pytest.raises(LLMCallError) as caught:
        client.classify(table_request())
    assert caught.value.kind == "invalid_response"
    assert caught.value.usage == expected_usage()
    assert len(sdk.calls) == 3
    assert waits == [0.5, 2]


def test_factory_rejects_sdk_without_responses(monkeypatch):
    from rastro.llm.openai_client import IncompatibleExtra, MissingExtra, make_openai_client

    module = ModuleType("openai")
    module.OpenAI = lambda **kwargs: SimpleNamespace()
    monkeypatch.setitem(sys.modules, "openai", module)
    monkeypatch.setenv("OPENAI_API_KEY", TEST_KEY)
    with pytest.raises(IncompatibleExtra) as caught:
        make_openai_client("gpt-6-luna", "low")
    assert issubclass(IncompatibleExtra, MissingExtra)
    assert str(caught.value) == (
        'La versión de openai instalada no sirve para la capa IA. '
        'Actualiza: pip install --upgrade "rastro-cl[llm]"'
    )


def test_factory_ignores_base_url_from_environment(monkeypatch):
    from rastro.llm.openai_client import make_openai_client

    module = ModuleType("openai")
    options = {}

    def build_sdk(**kwargs):
        options.update(kwargs)
        return FakeSDK()

    module.OpenAI = build_sdk
    monkeypatch.setitem(sys.modules, "openai", module)
    monkeypatch.setenv("OPENAI_API_KEY", TEST_KEY)
    monkeypatch.setenv("OPENAI_BASE_URL", "http://127.0.0.1:9/v1")
    make_openai_client("gpt-6-luna", "low")
    assert options["base_url"] == OFFICIAL_URL


def test_real_sdk_ignores_base_url_from_environment(monkeypatch):
    pytest.importorskip("openai")
    from rastro.llm.openai_client import make_openai_client

    monkeypatch.setenv("OPENAI_API_KEY", TEST_KEY)
    monkeypatch.setenv("OPENAI_BASE_URL", "http://127.0.0.1:9/v1")
    client = make_openai_client("gpt-6-luna", "low")
    assert str(client._sdk.base_url) == "https://api.openai.com/v1/"


def test_factory_needs_environment_key(monkeypatch):
    from rastro.llm.openai_client import MissingKey, make_openai_client

    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setitem(sys.modules, "openai", None)
    with pytest.raises(MissingKey) as caught:
        make_openai_client("gpt-6-luna", "low")
    assert str(caught.value) == "Falta la variable de entorno OPENAI_API_KEY."


def test_factory_needs_optional_extra(monkeypatch):
    from rastro.llm.openai_client import MissingExtra, make_openai_client

    monkeypatch.setenv("OPENAI_API_KEY", TEST_KEY)
    monkeypatch.setitem(sys.modules, "openai", None)
    with pytest.raises(MissingExtra) as caught:
        make_openai_client("gpt-6-luna", "low")
    assert str(caught.value) == (
        'Falta el extra de la capa IA. Instala: pip install "rastro-cl[llm]"'
    )


def test_factory_constructs_sdk_without_automatic_retries(monkeypatch):
    from rastro.llm.openai_client import OpenAIClient, make_openai_client

    module = ModuleType("openai")
    sdk = FakeSDK(response())
    options = {}

    def build_sdk(**kwargs):
        options.update(kwargs)
        return sdk

    module.OpenAI = build_sdk
    monkeypatch.setitem(sys.modules, "openai", module)
    monkeypatch.setenv("OPENAI_API_KEY", TEST_KEY)
    client = make_openai_client("gpt-6-luna", "low", system_prompt="Clasifica.")
    assert isinstance(client, OpenAIClient)
    assert options == {"api_key": TEST_KEY, "max_retries": 0, "base_url": OFFICIAL_URL}
    client.classify(table_request())
    assert sdk.calls[0]["instructions"] == "Clasifica."
    assert sdk.calls[0]["timeout"] == 60
    assert sdk.calls[0]["max_output_tokens"] == 4000


def test_direct_constructor_builds_sdk_with_supplied_key(monkeypatch):
    from rastro.llm.openai_client import OpenAIClient

    sdk = FakeSDK(response())
    module = ModuleType("openai")

    def build_sdk(*, api_key, max_retries, base_url):
        assert api_key == TEST_KEY
        assert max_retries == 0
        assert base_url == OFFICIAL_URL
        return sdk

    module.OpenAI = build_sdk
    monkeypatch.setitem(sys.modules, "openai", module)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    client = OpenAIClient("gpt-6-luna", "low", api_key=TEST_KEY)
    assert client.classify(table_request()).usage == expected_usage()


def test_sdk_initialization_error_is_sanitized(monkeypatch):
    from rastro.llm.openai_client import make_openai_client

    module = ModuleType("openai")

    def build_sdk(**kwargs):
        raise RuntimeError(kwargs["api_key"])

    module.OpenAI = build_sdk
    monkeypatch.setitem(sys.modules, "openai", module)
    monkeypatch.setenv("OPENAI_API_KEY", TEST_KEY)
    with pytest.raises(LLMCallError) as caught:
        make_openai_client("gpt-6-luna", "low")
    assert caught.value.kind == "provider"
    assert TEST_KEY not in repr(caught.value)


def test_imports_do_not_load_openai():
    subprocess.run(
        [sys.executable, "-I", "-c",
         "import sys; sys.path.insert(0, sys.argv[1]); import rastro.llm.openai_client; "
         "import rastro.llm.budget; assert 'openai' not in sys.modules", str(ROOT / "src")],
        check=True,
    )


def test_openai_is_only_an_optional_dependency():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    extras = project["optional-dependencies"]
    assert extras["llm"] == ["openai>=3.60.0,<4"]
    usual_dependencies = project["dependencies"] + extras["dev"]
    assert not any(dep.lower().startswith("openai") for dep in usual_dependencies)


def test_env_example_has_only_commented_fictitious_key():
    lines = (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    assert [line for line in lines if "OPENAI_API_KEY=" in line] == [
        "# OPENAI_API_KEY=sk-ejemplo-ficticio-no-es-una-clave"
    ]
