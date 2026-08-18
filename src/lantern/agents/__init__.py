"""LLM access boundary: the ONLY package in LANTERN that talks to a model.

Nothing outside :mod:`lantern.agents` imports an LLM library. Every call goes
through :class:`~lantern.agents.client.LlmClient`, which forces strict
``json_schema`` decoding, forces reasoning off, and stamps every output with the
instrument that produced it (ADR-0016). An LLM output is a **proposal**: it
enters LANTERN only through validators that already exist — a quote it proposes
must be verbatim in the stored source or it is discarded, and its provenance
record is always ``kind="hypothesis"``, never a result.

When no endpoint is configured or the endpoint is unreachable, the typed errors
here tell the caller to SKIP the stage and record the skip
(:func:`~lantern.agents.client.llm_skip_provenance_record`). Silence is never an
answer, and a skipped stage never becomes a negative result.
"""

from lantern.agents.client import (
    FRAMEWORK_NAME,
    RESPONSE_FORMAT,
    THINKING_KWARGS,
    LlmClient,
    LlmResult,
    LlmStamp,
    framework_version,
    llm_call_provenance_record,
    llm_skip_provenance_record,
)
from lantern.agents.config import (
    DEFAULT_MAX_OUTPUT_TOKENS,
    DEFAULT_SEED,
    DEFAULT_TIMEOUT_S,
    ENV_API_KEY,
    ENV_BASE_URL,
    ENV_MODEL,
    ENV_TIMEOUT_S,
    FIXED_TEMPERATURE,
    LlmSettings,
    endpoint_reference,
    llm_is_configured,
    load_llm_settings,
)
from lantern.agents.errors import (
    LlmError,
    LlmNotConfiguredError,
    LlmOutputRejectedError,
    LlmUnavailableError,
)
from lantern.agents.prompts import (
    EXTRACTION_PROMPT,
    STANCE_PROMPT,
    PromptTemplate,
    stance_user_message,
)

__all__ = [
    "DEFAULT_MAX_OUTPUT_TOKENS",
    "DEFAULT_SEED",
    "DEFAULT_TIMEOUT_S",
    "ENV_API_KEY",
    "ENV_BASE_URL",
    "ENV_MODEL",
    "ENV_TIMEOUT_S",
    "EXTRACTION_PROMPT",
    "FIXED_TEMPERATURE",
    "FRAMEWORK_NAME",
    "RESPONSE_FORMAT",
    "STANCE_PROMPT",
    "THINKING_KWARGS",
    "LlmClient",
    "LlmError",
    "LlmNotConfiguredError",
    "LlmOutputRejectedError",
    "LlmResult",
    "LlmSettings",
    "LlmStamp",
    "LlmUnavailableError",
    "PromptTemplate",
    "endpoint_reference",
    "framework_version",
    "llm_call_provenance_record",
    "llm_is_configured",
    "llm_skip_provenance_record",
    "load_llm_settings",
    "stance_user_message",
]
