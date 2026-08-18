"""Offline tests for the LLM access boundary (ADR-0016).

No network: every call runs against ``pydantic_ai``'s ``FunctionModel``, so the
wrapper's contracts — forced strict decoding, forced reasoning-off, the
provenance stamp, the typed degradation errors, and the rule that no artifact
carries a private address — are asserted rather than assumed.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import httpx
import pytest
from pydantic import BaseModel, ConfigDict
from pydantic_ai.messages import ModelResponse, TextPart
from pydantic_ai.models.function import FunctionModel

from lantern.agents import (
    ENV_BASE_URL,
    ENV_MODEL,
    ENV_TIMEOUT_S,
    FIXED_TEMPERATURE,
    LlmClient,
    LlmNotConfiguredError,
    LlmOutputRejectedError,
    LlmSettings,
    LlmUnavailableError,
    PromptTemplate,
    endpoint_reference,
    llm_call_provenance_record,
    llm_is_configured,
    llm_skip_provenance_record,
    load_llm_settings,
)
from lantern.agents.prompts import EXTRACTION_PROMPT, STANCE_PROMPT

if TYPE_CHECKING:
    from collections.abc import Callable

    from pydantic_ai.messages import ModelMessage
    from pydantic_ai.models.function import AgentInfo

HOST_URL = "http://10.11.12.13:8123/v1"


class Answer(BaseModel):
    """Tiny structured output used by these tests."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    verdict: str


PROMPT = PromptTemplate(name="test-prompt", version="1", text="Answer with a verdict.")


def _replying(payload: str) -> Callable[[list[ModelMessage], AgentInfo], ModelResponse]:
    def reply(_messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        return ModelResponse(parts=[TextPart(content=payload)])

    return reply


def _client(fn: Callable[[list[ModelMessage], AgentInfo], ModelResponse]) -> LlmClient:
    settings = LlmSettings(base_url=HOST_URL, model="test/model", seed=7)
    return LlmClient(settings, model=FunctionModel(fn))


# --- configuration ---------------------------------------------------------


def test_unset_endpoint_raises_a_typed_error_naming_the_variables() -> None:
    with pytest.raises(LlmNotConfiguredError) as excinfo:
        load_llm_settings({})
    message = str(excinfo.value)
    assert ENV_BASE_URL in message
    assert ENV_MODEL in message
    assert "skipped" in message


def test_missing_model_alone_still_raises() -> None:
    with pytest.raises(LlmNotConfiguredError):
        load_llm_settings({ENV_BASE_URL: HOST_URL})
    assert not llm_is_configured({ENV_BASE_URL: HOST_URL})
    assert llm_is_configured({ENV_BASE_URL: HOST_URL, ENV_MODEL: "m"})


def test_timeout_is_read_and_validated() -> None:
    settings = load_llm_settings({ENV_BASE_URL: HOST_URL, ENV_MODEL: "m", ENV_TIMEOUT_S: "45"})
    assert settings.timeout_s == 45.0
    with pytest.raises(LlmNotConfiguredError):
        load_llm_settings({ENV_BASE_URL: HOST_URL, ENV_MODEL: "m", ENV_TIMEOUT_S: "soon"})


def test_endpoint_reference_hides_the_host_but_stays_stable() -> None:
    ref, digest = endpoint_reference(HOST_URL)
    assert "10.11.12.13" not in ref
    assert ref.startswith("http://host-")
    assert ref.endswith(":8123/v1")
    assert len(digest) == 64
    assert endpoint_reference(HOST_URL) == (ref, digest)
    other, other_digest = endpoint_reference("http://10.11.12.99:8123/v1")
    assert other != ref and other_digest != digest


def test_settings_repr_never_leaks_the_address_or_the_key() -> None:
    settings = LlmSettings(base_url=HOST_URL, model="m", api_key="s3cret")
    text = f"{settings!r} {settings}"
    assert "10.11.12.13" not in text
    assert "s3cret" not in text


# --- enforcement -----------------------------------------------------------


def test_wrapper_forces_thinking_off_and_temperature_zero() -> None:
    client = _client(_replying('{"verdict": "ok"}'))
    settings = client.model_settings()
    assert settings["temperature"] == FIXED_TEMPERATURE == 0.0
    assert settings["seed"] == 7
    extra = settings["extra_body"]
    assert extra == {"chat_template_kwargs": {"enable_thinking": False}}


def test_a_caller_cannot_mutate_the_enforced_settings() -> None:
    client = _client(_replying('{"verdict": "ok"}'))
    first = client.model_settings()
    first["extra_body"]["chat_template_kwargs"]["enable_thinking"] = True
    assert client.model_settings()["extra_body"] == {
        "chat_template_kwargs": {"enable_thinking": False}
    }


def test_generate_stamps_the_instrument_on_every_call() -> None:
    client = _client(_replying('{"verdict": "ok"}'))
    result = client.generate(
        prompt=PROMPT, user_content="hello", output_type=Answer, schema_name="answer"
    )
    stamp = result.stamp
    assert result.output.verdict == "ok"
    assert stamp.prompt_template_sha256 == PROMPT.sha256
    assert stamp.prompt_name == "test-prompt"
    assert stamp.temperature == 0.0
    assert stamp.seed == 7
    assert stamp.enable_thinking is False
    assert stamp.response_format == "json_schema:strict"
    assert stamp.framework == "pydantic-ai-slim"
    assert stamp.framework_version != "unknown"
    assert stamp.input_tokens is not None
    assert stamp.output_tokens is not None
    assert stamp.output_schema_name == "answer"
    assert stamp.called_at.tzinfo is not None
    assert "llm:" in stamp.asserted_by


def test_no_stamp_field_carries_the_private_address() -> None:
    client = _client(_replying('{"verdict": "ok"}'))
    result = client.generate(
        prompt=PROMPT, user_content="hello", output_type=Answer, schema_name="answer"
    )
    serialized = json.dumps(result.stamp.model_dump(mode="json"))
    assert "10.11.12.13" not in serialized
    assert result.stamp.endpoint_host_sha256 == endpoint_reference(HOST_URL)[1]


def test_the_stamp_has_no_confidence_or_quality_field() -> None:
    client = _client(_replying('{"verdict": "ok"}'))
    stamp = client.generate(
        prompt=PROMPT, user_content="x", output_type=Answer, schema_name="answer"
    ).stamp
    fields = set(stamp.model_dump())
    assert not (fields & {"confidence", "score", "quality", "certainty"})


def test_prompt_hash_changes_when_the_prompt_changes() -> None:
    edited = PromptTemplate(name=PROMPT.name, version="2", text=PROMPT.text + " Be brief.")
    assert edited.sha256 != PROMPT.sha256


def test_shipped_prompts_state_the_cell_line_rule() -> None:
    """The measured failure mode is a prompt property, so it is tested as one."""
    assert "NEVER human_observational" in EXTRACTION_PROMPT.text
    assert "PATIENT-DERIVED XENOGRAFT IS animal" in EXTRACTION_PROMPT.text
    assert "co-mention is not support" in STANCE_PROMPT.text
    assert "never a support" in STANCE_PROMPT.text


# --- degradation -----------------------------------------------------------


def test_unreachable_endpoint_raises_llm_unavailable() -> None:
    def boom(_messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        raise httpx.ConnectError("connection refused")

    with pytest.raises(LlmUnavailableError) as excinfo:
        _client(boom).generate(
            prompt=PROMPT, user_content="x", output_type=Answer, schema_name="answer"
        )
    assert "skipped" in str(excinfo.value) or "unreachable" in str(excinfo.value)


def test_timeout_raises_llm_unavailable() -> None:
    def slow(_messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        raise httpx.ReadTimeout("too slow")

    with pytest.raises(LlmUnavailableError):
        _client(slow).generate(
            prompt=PROMPT, user_content="x", output_type=Answer, schema_name="answer"
        )


def test_malformed_output_is_rejected_not_repaired() -> None:
    with pytest.raises(LlmOutputRejectedError) as excinfo:
        _client(_replying("not json at all")).generate(
            prompt=PROMPT, user_content="x", output_type=Answer, schema_name="answer"
        )
    assert "DISCARDED" in str(excinfo.value)


def test_output_with_an_extra_field_is_rejected() -> None:
    payload = json.dumps({"verdict": "ok", "confidence": 0.97})
    with pytest.raises(LlmOutputRejectedError):
        _client(_replying(payload)).generate(
            prompt=PROMPT, user_content="x", output_type=Answer, schema_name="answer"
        )


# --- provenance ------------------------------------------------------------


def test_llm_call_provenance_is_always_a_hypothesis() -> None:
    client = _client(_replying('{"verdict": "ok"}'))
    stamp = client.generate(
        prompt=PROMPT, user_content="x", output_type=Answer, schema_name="answer"
    ).stamp
    record = llm_call_provenance_record(stamp, name="call", description="d")
    assert record.kind == "hypothesis"
    assert record.parameters["model_id"] == stamp.model_id
    assert record.parameters["prompt_template_sha256"] == PROMPT.sha256
    assert record.source_url == stamp.endpoint_ref
    assert "10.11.12.13" not in json.dumps(record.model_dump(mode="json"))


def test_a_skipped_stage_leaves_a_record_saying_so() -> None:
    record = llm_skip_provenance_record(
        stage="literature-extraction", reason="endpoint unreachable", run_id="r1"
    )
    assert record.kind == "analysis"
    assert record.parameters["skipped"] is True
    assert record.parameters["stage"] == "literature-extraction"
    assert "not a judgement" in record.description
