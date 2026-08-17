"""Shared Markdown primitives for LANTERN report renderers.

One implementation of the table, number and citation formatting used by both
the reproduction and the discovery renderers, so the two report families can
never drift in how they render a missing value or a pipe character.

Missing values render as ``n/a``. A NaN is never printed as a number and never
silently replaced by zero.
"""

from __future__ import annotations

from typing import Any

MISSING = "n/a"


def format_number(value: Any, spec: str = "+.3f") -> str:
    """Format a number, rendering ``None``/NaN honestly as ``n/a``."""
    if value is None:
        return MISSING
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if number != number:  # NaN
        return MISSING
    return format(number, spec)


def format_q(value: Any) -> str:
    """Format a p/q value in scientific notation (``n/a`` when missing)."""
    return format_number(value, ".2e")


def markdown_table(header: list[str], rows: list[list[str]]) -> str:
    """Render a GitHub-flavoured Markdown table from a header and string rows."""
    lines = [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join("---" for _ in header) + " |",
    ]
    lines.extend("| " + " | ".join(row) + " |" for row in rows)
    return "\n".join(lines)


def citation_line(key: str, citation: dict[str, Any]) -> str:
    """Render one verified citation as a bullet, with its evidence tier when present.

    ``evidence_tier`` is a Discovery Mode field (dossier 0003 §5.7); citations
    without it render exactly as they always have.
    """
    parts = [str(citation["text"])]
    for field, label in (("doi", "DOI"), ("pmid", "PMID"), ("pmcid", "PMCID")):
        if citation.get(field):
            parts.append(f"{label} {citation[field]}")
    line = f"- **{key}**: " + ". ".join(parts) + f". Verified at: {citation['verified_at_url']}"
    if citation.get("evidence_tier"):
        line += f" — evidence tier: `{citation['evidence_tier']}`"
    if citation.get("note"):
        line += f" — *{citation['note']}*"
    return line


def steps_table(steps: list[dict[str, Any]]) -> str:
    """Render a cohort/label construction ledger (step, detail, counts)."""
    rows = []
    for step in steps:
        counts = ", ".join(f"{k}={v}" for k, v in step["counts"].items())
        rows.append([str(step["step"]), str(step["detail"]).replace("|", "/"), counts])
    return markdown_table(["step", "detail", "counts"], rows)
