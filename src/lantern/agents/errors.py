"""Typed failures for the LLM wrapper (ADR-0016 Decision 5, degradation).

Every failure mode a caller must handle differently gets its own type, because
the one thing a caller may never do is *silently proceed*. An unconfigured or
unreachable endpoint means the LLM stage is SKIPPED and the skip is recorded
(:func:`lantern.agents.client.llm_skip_provenance_record`); it never means a
result was produced by other means, and it never downgrades a novelty check to
a negative.
"""

from __future__ import annotations

__all__ = [
    "LlmError",
    "LlmNotConfiguredError",
    "LlmOutputRejectedError",
    "LlmUnavailableError",
]


class LlmError(RuntimeError):
    """Base class for every failure raised by :mod:`lantern.agents`."""


class LlmNotConfiguredError(LlmError):
    """No LLM endpoint is configured in the environment.

    Raised when ``LANTERN_LLM_BASE_URL`` or ``LANTERN_LLM_MODEL`` is unset. The
    default is deliberately ``None`` and there is no fallback endpoint in
    source: an endpoint is a machine fact and lives in ``.env`` only
    (CLAUDE.md § Configuration, ADR-0006).
    """


class LlmUnavailableError(LlmError):
    """The configured endpoint could not be reached, or timed out.

    The degraded-mode contract: the caller skips the stage and records the skip.
    An unreachable instrument produces no records at all — never guessed ones.
    """


class LlmOutputRejectedError(LlmError):
    """The model's output did not validate, and is discarded rather than repaired.

    Client-side validation is the second half of the defence-in-depth contract
    (ADR-0016 Decision 3). A rejected output is recorded as a rejection; it is
    never re-prompted until it passes, because "try again until it validates" is
    how a fabricated quote eventually gets stored.
    """
