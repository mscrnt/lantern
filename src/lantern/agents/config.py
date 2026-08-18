"""Environment configuration for the one deliberately remote component (ADR-0016).

Generative extraction runs on an OpenAI-compatible endpoint so the local GPU
stays free for embedding batches (M-L6). Per CLAUDE.md § Configuration and
ADR-0006 the endpoint, model id, timeout and any credential are **machine
facts** read from the environment; they never appear in a study YAML, and they
never appear as a literal in tracked source. Every default here is ``None``, and
an unset endpoint raises :class:`~lantern.agents.errors.LlmNotConfiguredError`
with the variable names spelled out.

Research parameters that DO belong to the analysis — temperature, seed, the
prompt template — are fixed in code and recorded per call, not read from the
environment: a run whose temperature came from an environment variable is not
reproducible from its configuration.

**Host opacity.** LANTERN is a public repository, so no artifact it writes may
carry the address of a private endpoint. :func:`endpoint_reference` replaces the
host with an opaque, stable token derived from its sha256, keeping the scheme,
port and path. The token is comparable across runs (the same host always yields
the same token, so a changed endpoint is visible) without ever publishing the
address.
"""

from __future__ import annotations

import hashlib
import os
from typing import TYPE_CHECKING, Final
from urllib.parse import urlsplit, urlunsplit

from pydantic import BaseModel, ConfigDict, Field

from lantern.agents.errors import LlmNotConfiguredError

if TYPE_CHECKING:
    from collections.abc import Mapping

__all__ = [
    "DEFAULT_MAX_OUTPUT_TOKENS",
    "DEFAULT_SEED",
    "DEFAULT_TIMEOUT_S",
    "ENV_API_KEY",
    "ENV_BASE_URL",
    "ENV_MODEL",
    "ENV_TIMEOUT_S",
    "FIXED_TEMPERATURE",
    "LlmSettings",
    "endpoint_reference",
    "llm_is_configured",
    "load_llm_settings",
]

#: Environment variable names. ``LANTERN_LLM_BASE_URL`` is the OpenAI-compatible
#: API root (the ``/v1`` base), not a bare host.
ENV_BASE_URL: Final = "LANTERN_LLM_BASE_URL"
ENV_MODEL: Final = "LANTERN_LLM_MODEL"
ENV_TIMEOUT_S: Final = "LANTERN_LLM_TIMEOUT_S"
ENV_API_KEY: Final = "LANTERN_LLM_API_KEY"

#: Determinism policy (ADR-0016 Decision 5): temperature is FIXED at zero by the
#: wrapper and is not configurable by a caller or by the environment.
FIXED_TEMPERATURE: Final = 0.0

#: Default seed, recorded on every call. Callers may override per stage; the
#: value used is always stamped, never assumed.
DEFAULT_SEED: Final = 20260817

DEFAULT_TIMEOUT_S: Final = 120.0

#: Generous enough for a structured extraction, small enough that a runaway
#: generation fails fast. Measured: thinking-disabled extractions complete in
#: well under 300 completion tokens; with thinking ENABLED the model exhausts
#: any budget without emitting an answer (ADR-0016, journal 2026-08-17).
DEFAULT_MAX_OUTPUT_TOKENS: Final = 640

_HOST_TOKEN_LENGTH: Final = 12


def _hash_host(host: str) -> str:
    return hashlib.sha256(host.encode("utf-8")).hexdigest()


def endpoint_reference(base_url: str) -> tuple[str, str]:
    """Return ``(opaque_endpoint_ref, host_sha256)`` for ``base_url``.

    The reference keeps scheme, port and path and replaces the host with
    ``host-<sha256[:12]>``, so a stored provenance record identifies *which*
    endpoint was used and makes a change visible, while never publishing the
    address of a private machine.
    """
    parts = urlsplit(base_url)
    host = parts.hostname or ""
    digest = _hash_host(host)
    token = f"host-{digest[:_HOST_TOKEN_LENGTH]}"
    netloc = f"{token}:{parts.port}" if parts.port else token
    return urlunsplit((parts.scheme, netloc, parts.path.rstrip("/"), "", "")), digest


class LlmSettings(BaseModel):
    """Resolved machine settings for one LLM endpoint. Frozen; no secrets logged."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    base_url: str = Field(min_length=1)
    model: str = Field(min_length=1)
    timeout_s: float = Field(default=DEFAULT_TIMEOUT_S, gt=0.0)
    api_key: str | None = None
    seed: int = DEFAULT_SEED
    max_output_tokens: int = Field(default=DEFAULT_MAX_OUTPUT_TOKENS, gt=0)

    @property
    def endpoint_ref(self) -> str:
        """Opaque endpoint reference safe to write into any artifact."""
        return endpoint_reference(self.base_url)[0]

    @property
    def endpoint_host_sha256(self) -> str:
        """sha256 of the endpoint host — an opaque, stable machine identifier."""
        return endpoint_reference(self.base_url)[1]

    def __repr__(self) -> str:
        """Redacted repr: never leaks the address or the credential."""
        return (
            f"LlmSettings(endpoint_ref={self.endpoint_ref!r}, model={self.model!r}, "
            f"timeout_s={self.timeout_s!r}, api_key={'set' if self.api_key else 'unset'})"
        )

    __str__ = __repr__


def llm_is_configured(env: Mapping[str, str] | None = None) -> bool:
    """Whether an endpoint and model are configured (no network contact)."""
    source = os.environ if env is None else env
    return bool(source.get(ENV_BASE_URL)) and bool(source.get(ENV_MODEL))


def load_llm_settings(
    env: Mapping[str, str] | None = None,
    *,
    seed: int = DEFAULT_SEED,
    max_output_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS,
) -> LlmSettings:
    """Read :class:`LlmSettings` from the environment.

    Raises :class:`~lantern.agents.errors.LlmNotConfiguredError` naming the
    missing variables. There is no built-in endpoint to fall back to.
    """
    source = os.environ if env is None else env
    base_url = (source.get(ENV_BASE_URL) or "").strip()
    model = (source.get(ENV_MODEL) or "").strip()
    missing = [name for name, value in ((ENV_BASE_URL, base_url), (ENV_MODEL, model)) if not value]
    if missing:
        raise LlmNotConfiguredError(
            f"LLM endpoint not configured: set {' and '.join(missing)} in .env "
            "(see .env.example). LANTERN never hardcodes an endpoint; when none "
            "is configured the LLM stage is skipped and the skip is recorded."
        )
    raw_timeout = (source.get(ENV_TIMEOUT_S) or "").strip()
    try:
        timeout_s = float(raw_timeout) if raw_timeout else DEFAULT_TIMEOUT_S
    except ValueError as exc:
        raise LlmNotConfiguredError(
            f"{ENV_TIMEOUT_S}={raw_timeout!r} is not a number of seconds"
        ) from exc
    api_key = (source.get(ENV_API_KEY) or "").strip() or None
    return LlmSettings(
        base_url=base_url,
        model=model,
        timeout_s=timeout_s,
        api_key=api_key,
        seed=seed,
        max_output_tokens=max_output_tokens,
    )
