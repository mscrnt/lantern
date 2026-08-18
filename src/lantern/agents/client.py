"""The single LANTERN module permitted to talk to an LLM (ADR-0016 Decision 1).

Nothing else in the codebase imports an LLM library. Every call goes through
:class:`LlmClient`, which owns the three things a call site must not be trusted
to remember:

1. **The output type.** Generation is constrained server-side by a strict
   ``json_schema`` response format AND re-validated client-side against the same
   pydantic model (ADR-0016 Decision 3, defence in depth). A malformed
   generation is a typed rejection, not a plausible-looking string.
2. **Reasoning off.** ``chat_template_kwargs={"enable_thinking": false}`` is
   forced on every request. This is not a tuning preference: measured
   2026-08-17 against the pinned endpoint, the same request WITHOUT the flag
   exhausted its entire token budget on reasoning and returned no answer at all
   (``finish_reason: length``, content empty), twice, at two budgets; WITH the
   flag it completed in 25-94 completion tokens. A caller cannot switch it on.
3. **The provenance stamp.** :class:`LlmStamp` is emitted on every call and
   carries the model id, the opaque endpoint reference, the prompt template
   hash, temperature, seed, token counts, framework and version, and the
   timestamp. :func:`llm_call_provenance_record` turns it into a
   ``kind="hypothesis"`` provenance record — an LLM-derived record may never be
   ``kind="result"`` or ``kind="source_dataset"`` (ADR-0017 Decision 2 layer 4).

Degradation is loud and typed. An unset endpoint raises
:class:`~lantern.agents.errors.LlmNotConfiguredError`; an unreachable one raises
:class:`~lantern.agents.errors.LlmUnavailableError`. Callers handle both by
skipping the stage and recording the skip with
:func:`llm_skip_provenance_record` — never by proceeding as if the stage had run.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib import metadata
from typing import TYPE_CHECKING, Any, Final

import httpx
from openai import APIConnectionError, APIStatusError, APITimeoutError
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from pydantic_ai import Agent, NativeOutput
from pydantic_ai.exceptions import ModelHTTPError, UnexpectedModelBehavior, UserError
from pydantic_ai.models.openai import OpenAIChatModel, OpenAIChatModelSettings
from pydantic_ai.providers.openai import OpenAIProvider

from lantern.agents.config import (
    ENV_BASE_URL,
    FIXED_TEMPERATURE,
    LlmSettings,
    load_llm_settings,
)
from lantern.agents.errors import LlmError, LlmOutputRejectedError, LlmUnavailableError
from lantern.provenance import ProvenanceRecord, collect_software_versions

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from pydantic_ai.models import Model

    from lantern.agents.prompts import PromptTemplate

__all__ = [
    "FRAMEWORK_NAME",
    "RESPONSE_FORMAT",
    "THINKING_KWARGS",
    "LlmClient",
    "LlmResult",
    "LlmStamp",
    "framework_version",
    "llm_call_provenance_record",
    "llm_skip_provenance_record",
]

#: The framework this wrapper is implemented against. Recorded per call: a
#: changed framework is a visibly different run, not silent drift.
FRAMEWORK_NAME: Final = "pydantic-ai-slim"

#: Forced on every request. See the module docstring for the measurement.
THINKING_KWARGS: Final[dict[str, Any]] = {"enable_thinking": False}

#: Recorded on every stamp so a reader can tell which decoding contract applied.
RESPONSE_FORMAT: Final = "json_schema:strict"

#: Provider label stored on records. The server is vLLM speaking the OpenAI
#: chat-completions dialect; neither half alone identifies it.
MODEL_PROVIDER: Final = "vllm-openai-compatible"

_DUMMY_API_KEY: Final = "lantern-no-key"


def framework_version() -> str:
    """Installed ``pydantic-ai-slim`` version, or ``"unknown"`` if unavailable."""
    try:
        return metadata.version("pydantic-ai-slim")
    except metadata.PackageNotFoundError:  # pragma: no cover - always installed
        return "unknown"


def _schema_sha256(output_type: type[BaseModel]) -> str:
    schema = json.dumps(output_type.model_json_schema(), sort_keys=True)
    return hashlib.sha256(schema.encode("utf-8")).hexdigest()


class LlmStamp(BaseModel):
    """The instrument record for exactly one LLM call.

    Everything needed to say *which instrument produced this*, and nothing that
    could be mistaken for a measurement. There is deliberately no quality,
    score or confidence field of any kind.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    model_id: str = Field(min_length=1)
    model_provider: str = Field(min_length=1)
    model_revision: str | None = None
    #: Opaque endpoint reference — host replaced by a stable sha-derived token,
    #: so no artifact carries the address of a private machine.
    endpoint_ref: str = Field(min_length=1)
    endpoint_host_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    #: The environment variable the endpoint was configured from.
    endpoint_env_var: str = ENV_BASE_URL
    prompt_name: str = Field(min_length=1)
    prompt_version: str = Field(min_length=1)
    prompt_template_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    output_schema_name: str = Field(min_length=1)
    output_schema_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    response_format: str = RESPONSE_FORMAT
    enable_thinking: bool = False
    temperature: float = Field(ge=0.0)
    seed: int
    max_output_tokens: int = Field(gt=0)
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    requests: int = Field(default=1, ge=1)
    finish_reason: str | None = None
    framework: str = FRAMEWORK_NAME
    framework_version: str = Field(min_length=1)
    called_at: datetime

    @property
    def asserted_by(self) -> str:
        """Attribution string for records this call produced."""
        return f"llm:{self.model_id}@{self.prompt_name}/{self.prompt_version}"


@dataclass(frozen=True)
class LlmResult[OutputT: BaseModel]:
    """A validated model output plus the stamp of the call that produced it."""

    output: OutputT
    stamp: LlmStamp


def llm_call_provenance_record(
    stamp: LlmStamp,
    *,
    name: str,
    description: str,
    input_ids: Sequence[str] = (),
    parameters: Mapping[str, Any] | None = None,
) -> ProvenanceRecord:
    """Provenance for one LLM call — always ``kind="hypothesis"``.

    An LLM output is a proposal about text. It is never a measurement, never a
    result, and never a source dataset, whatever it was asked to produce.
    """
    payload: dict[str, Any] = dict(stamp.model_dump(mode="json"))
    if parameters:
        payload.update(parameters)
    return ProvenanceRecord(
        kind="hypothesis",
        name=name,
        description=description,
        source_name=f"{stamp.model_provider}:{stamp.model_id}",
        source_url=stamp.endpoint_ref,
        retrieved_at=stamp.called_at,
        input_ids=list(input_ids),
        parameters=payload,
        software=collect_software_versions("pydantic-ai-slim", "openai", "pydantic"),
    )


def llm_skip_provenance_record(
    *,
    stage: str,
    reason: str,
    run_id: str | None = None,
    input_ids: Sequence[str] = (),
) -> ProvenanceRecord:
    """Provenance for an LLM stage that did NOT run.

    The degraded-mode contract made auditable: a skipped stage leaves a record
    saying it was skipped and why, so a downstream reader can never mistake
    "the model was not asked" for "the model found nothing". ``kind="analysis"``
    because no model output exists to be a hypothesis about.
    """
    return ProvenanceRecord(
        kind="analysis",
        name=f"llm-stage-skipped-{stage}",
        description=(
            f"LLM stage {stage!r} was SKIPPED: {reason}. No model output exists "
            "for this stage; absence of an LLM judgement is not a judgement."
        ),
        input_ids=list(input_ids),
        parameters={
            "stage": stage,
            "reason": reason,
            "run_id": run_id,
            "skipped": True,
            "endpoint_env_var": ENV_BASE_URL,
        },
        software=collect_software_versions(),
    )


class LlmClient:
    """Typed, provenance-stamping wrapper around one OpenAI-compatible endpoint.

    Construct with :meth:`from_env` in production. ``model`` may be injected in
    tests (``pydantic_ai`` offers ``FunctionModel``/``TestModel``) so the offline
    suite exercises this class without a network.
    """

    def __init__(self, settings: LlmSettings, *, model: Model | None = None) -> None:
        """Bind the client to *settings*; ``model`` overrides the HTTP model."""
        self._settings = settings
        self._model = model if model is not None else self._build_model(settings)

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None, **kwargs: int) -> LlmClient:
        """Build a client from the environment; raises if no endpoint is configured."""
        return cls(load_llm_settings(env, **kwargs))

    @staticmethod
    def _build_model(settings: LlmSettings) -> Model:
        provider = OpenAIProvider(
            base_url=settings.base_url,
            api_key=settings.api_key or _DUMMY_API_KEY,
        )
        return OpenAIChatModel(settings.model, provider=provider)

    @property
    def settings(self) -> LlmSettings:
        """The resolved settings this client was built with."""
        return self._settings

    def model_settings(self) -> OpenAIChatModelSettings:
        """The exact per-request settings this client enforces.

        Exposed so a test can assert the enforcement rather than trust it:
        temperature is pinned at zero, the seed is explicit, and
        ``chat_template_kwargs.enable_thinking`` is false.
        """
        return OpenAIChatModelSettings(
            temperature=FIXED_TEMPERATURE,
            seed=self._settings.seed,
            max_tokens=self._settings.max_output_tokens,
            timeout=self._settings.timeout_s,
            extra_body={"chat_template_kwargs": dict(THINKING_KWARGS)},
        )

    def generate[OutputT: BaseModel](
        self,
        *,
        prompt: PromptTemplate,
        user_content: str,
        output_type: type[OutputT],
        schema_name: str,
    ) -> LlmResult[OutputT]:
        """Run one constrained call and return the validated output plus its stamp.

        Raises :class:`~lantern.agents.errors.LlmUnavailableError` when the
        endpoint cannot be reached and
        :class:`~lantern.agents.errors.LlmOutputRejectedError` when the response
        does not validate. A rejection is never retried into acceptance.
        """
        agent: Agent[None, OutputT] = Agent(
            self._model,
            output_type=NativeOutput(output_type, name=schema_name, strict=True),
            instructions=prompt.text,
        )
        called_at = datetime.now(UTC)
        try:
            run = agent.run_sync(user_content, model_settings=self.model_settings())
        except (APIConnectionError, APITimeoutError, httpx.TransportError) as exc:
            raise LlmUnavailableError(
                f"LLM endpoint {self._settings.endpoint_ref} is unreachable: {exc}. "
                "The stage must be skipped and the skip recorded."
            ) from exc
        except httpx.HTTPError as exc:
            raise LlmUnavailableError(
                f"transport failure talking to {self._settings.endpoint_ref}: {exc}"
            ) from exc
        except ModelHTTPError as exc:
            if exc.status_code >= 500:
                raise LlmUnavailableError(
                    f"LLM endpoint {self._settings.endpoint_ref} returned "
                    f"HTTP {exc.status_code}: {exc}"
                ) from exc
            raise LlmError(
                f"LLM request rejected by {self._settings.endpoint_ref} with "
                f"HTTP {exc.status_code}: {exc}"
            ) from exc
        except APIStatusError as exc:  # pragma: no cover - provider-specific path
            raise LlmError(f"LLM request failed: {exc}") from exc
        except (UnexpectedModelBehavior, ValidationError, UserError) as exc:
            raise LlmOutputRejectedError(
                f"model output did not validate against {output_type.__name__}: {exc}. "
                "The output is DISCARDED, not repaired."
            ) from exc

        usage = run.usage
        last = run.all_messages()[-1]
        details = getattr(last, "provider_details", None) or {}
        stamp = LlmStamp(
            model_id=getattr(last, "model_name", None) or self._settings.model,
            model_provider=MODEL_PROVIDER,
            model_revision=None,
            endpoint_ref=self._settings.endpoint_ref,
            endpoint_host_sha256=self._settings.endpoint_host_sha256,
            prompt_name=prompt.name,
            prompt_version=prompt.version,
            prompt_template_sha256=prompt.sha256,
            output_schema_name=schema_name,
            output_schema_sha256=_schema_sha256(output_type),
            temperature=FIXED_TEMPERATURE,
            seed=self._settings.seed,
            max_output_tokens=self._settings.max_output_tokens,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            requests=max(usage.requests, 1),
            finish_reason=details.get("finish_reason"),
            framework_version=framework_version(),
            called_at=called_at,
        )
        return LlmResult(output=run.output, stamp=stamp)
