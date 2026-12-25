from __future__ import annotations

import math
import os
import re
import time
from collections.abc import Callable
from typing import Any

from pydantic import ValidationError

from rastro import DIST_NAME
from rastro.llm.client import LLMCallError, TableRequest, TableResponse, TableResult, Usage


class MissingKey(Exception):
    def __init__(self) -> None:
        super().__init__("Falta la variable de entorno OPENAI_API_KEY.")


class MissingExtra(Exception):
    def __init__(self) -> None:
        super().__init__(f'Falta el extra de la capa IA. Instala: pip install "{DIST_NAME}[llm]"')


class IncompatibleExtra(MissingExtra):
    def __init__(self) -> None:
        Exception.__init__(
            self,
            "La versión de openai instalada no sirve para la capa IA. "
            f'Actualiza: pip install --upgrade "{DIST_NAME}[llm]"',
        )


OPENAI_BASE_URL = "https://api.openai.com/v1"
MAX_REQUESTS = 3
RETRY_WAITS = (0.5, 2.0)
MAX_RETRY_AFTER = 30.0
_SECONDS = re.compile(r"[0-9]+(?:\.[0-9]+)?")
_NETWORK_ERRORS = {"APIConnectionError", "APITimeoutError"}


def _strict_schema(schema: dict) -> dict:
    def visit(node):
        if isinstance(node, list):
            for item in node:
                visit(item)
        elif isinstance(node, dict):
            if node.get("type") == "object":
                node["additionalProperties"] = False
                node["required"] = list(node.get("properties", {}))
            for value in node.values():
                visit(value)

    visit(schema)
    return schema


def _accumulate(total: Usage, raw: Any) -> Usage:
    inputs = getattr(raw, "input_tokens_details", None)
    outputs = getattr(raw, "output_tokens_details", None)
    return Usage(
        input_tokens=total.input_tokens + (getattr(raw, "input_tokens", 0) or 0),
        cached_input_tokens=total.cached_input_tokens + (getattr(inputs, "cached_tokens", 0) or 0),
        output_tokens=total.output_tokens + (getattr(raw, "output_tokens", 0) or 0),
        reasoning_tokens=total.reasoning_tokens + (getattr(outputs, "reasoning_tokens", 0) or 0),
    )


def _quota_exhausted(error: Exception) -> bool:
    if getattr(error, "code", None) == "insufficient_quota":
        return True
    body = getattr(error, "body", None)
    if not isinstance(body, dict):
        return False
    details = body.get("error", body)
    return isinstance(details, dict) and details.get("code") == "insufficient_quota"


def _is_transient(error: Exception, status: Any) -> bool:
    if status == 429 or status in range(500, 600):
        return True
    if isinstance(error, (TimeoutError, ConnectionError)):
        return True
    return any(cls.__name__ in _NETWORK_ERRORS for cls in type(error).__mro__)


def _retry_after(error: Exception) -> float | None:
    try:
        headers = error.response.headers  # type: ignore[attr-defined]
        value = headers.get("Retry-After")
        if value is None:
            value = headers.get("retry-after")
        if isinstance(value, bool):
            return None
        if isinstance(value, (int, float)):
            seconds = float(value)
        elif isinstance(value, str) and _SECONDS.fullmatch(value.strip()):
            seconds = float(value.strip())
        else:
            return None
        if math.isfinite(seconds) and seconds >= 0:
            return seconds
    except Exception:
        pass
    return None


def _wait_before(attempt: int, error: Exception) -> float:
    wait = RETRY_WAITS[attempt]
    advised = _retry_after(error)
    if advised is not None and advised > wait:
        wait = min(advised, MAX_RETRY_AFTER)
    return wait


class OpenAIClient:
    def __init__(
        self, model: str, effort: str, *, api_key: str, sdk_client=None, system_prompt: str = "",
        sleep: Callable[[float], None] = time.sleep, max_output_tokens: int = 4000,
        timeout_s: float = 60,
    ) -> None:
        if sdk_client is None:
            sdk_client = make_openai_client(model, effort, _api_key=api_key)._sdk
        self._sdk = sdk_client
        self._model = model
        self._effort = effort
        self._instructions = system_prompt
        self._sleep = sleep
        self._max_output_tokens = max_output_tokens
        self._timeout = timeout_s

    def classify(self, request: TableRequest) -> TableResult:
        payload = request.to_payload()
        schema = _strict_schema(TableResponse.model_json_schema())
        text_format = {"type": "json_schema", "name": "table_response", "schema": schema,
                       "strict": True}
        usage = Usage(input_tokens=0, cached_input_tokens=0, output_tokens=0, reasoning_tokens=0)
        invalid_seen = False
        for attempt in range(MAX_REQUESTS):
            try:
                response = self._sdk.responses.create(
                    model=self._model, instructions=self._instructions, input=payload,
                    text={"format": text_format}, reasoning={"effort": self._effort},
                    max_output_tokens=self._max_output_tokens, store=False, timeout=self._timeout,
                )
            except Exception as exc:
                usage = _accumulate(usage, getattr(exc, "usage", None))
                status = getattr(exc, "status_code", None)
                if status == 401:
                    raise LLMCallError("auth", usage=usage) from None
                if status == 429 and _quota_exhausted(exc):
                    raise LLMCallError("quota", usage=usage) from None
                if attempt < MAX_REQUESTS - 1 and _is_transient(exc, status):
                    self._sleep(_wait_before(attempt, exc))
                    continue
                raise LLMCallError("provider", usage=usage) from None

            usage = _accumulate(usage, getattr(response, "usage", None))
            if response.status == "incomplete":
                raise LLMCallError("incomplete", usage=usage)
            if response.status != "completed":
                raise LLMCallError("provider", usage=usage)
            try:
                parsed = TableResponse.model_validate_json(response.output_text)
            except ValidationError:
                if invalid_seen:
                    break
                invalid_seen = True
                continue
            return TableResult(verdicts=parsed.columns, usage=usage)
        raise LLMCallError("invalid_response", usage=usage)


def make_openai_client(
    model: str, effort: str, *, system_prompt: str = "", _api_key: str | None = None,
) -> OpenAIClient:
    api_key = os.environ.get("OPENAI_API_KEY") if _api_key is None else _api_key
    if not api_key:
        raise MissingKey()
    try:
        import openai
    except ImportError:
        raise MissingExtra() from None
    try:
        sdk = openai.OpenAI(api_key=api_key, max_retries=0, base_url=OPENAI_BASE_URL)
    except Exception:
        raise LLMCallError("provider") from None
    if not hasattr(sdk, "responses"):
        raise IncompatibleExtra()
    return OpenAIClient(model, effort, api_key=api_key, sdk_client=sdk, system_prompt=system_prompt)
