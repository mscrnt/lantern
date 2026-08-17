"""Markdown renderer for literature novelty-check reports.

Renders ``report.md`` from the structured payload written as
``results/novelty.json`` (``schema_version`` 1), so the human-readable report
and the machine-readable artifact cannot disagree.

Section order follows the integrity rules: what an outcome means comes BEFORE
the outcomes; the executed search scope is shown as data, not as a footnote;
the seed card set's tiers and licences travel with the citations; and negative
evidence plus the trial-registry custody caveat get their own sections. There
is no novelty claim in this renderer — an outcome is a recorded scope.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from lantern.reports.markdown import markdown_table

if TYPE_CHECKING:
    from pathlib import Path

_OUTCOME_MEANING: dict[str, str] = {
    "KNOWN-BASELINE": (
        "matched the frozen dossier baseline. The baseline is evaluated first and is "
        "dispositive: literature can add citations to it, never override it."
    ),
    "KNOWN-LITERATURE": (
        "at least one retrieved record was quoted verbatim in the frozen MSI/dependency "
        "context. A bibliographic fact about what has been published — not a judgement "
        "that the record supports the candidate."
    ),
    "NOVELTY-CHECKED-NEGATIVE": (
        "every recorded query completed and returned nothing. This is the ABSENCE OF "
        "RETRIEVED EVIDENCE within the recorded scope, not evidence of novelty."
    ),
    "NOVELTY-AMBIGUOUS-SYMBOL": (
        "the symbol-ambiguity ceiling was exceeded, so a lexical check cannot be precise. "
        "Queued for human query refinement; the search was NOT truncated to a readable "
        "top-N, because a truncated search reporting 'nothing found' is how a false "
        "novelty claim is manufactured."
    ),
    "NOVELTY-CHECK-FAILED": (
        "the check did not conclude — a query failed, or records were retrieved that the "
        "lexical instrument cannot read. Never downgraded to a negative."
    ),
    "UNCHECKED-NOVEL": (
        "the subsystem was disabled for this candidate: not checked, and never a novelty claim."
    ),
}

_WHAT_THIS_IS = (
    "**What this report is.** A record of what was searched for each candidate of a "
    "Discovery Mode run, in what scope, with which instrument, and what came back. "
    "Every outcome below is a statement about the search, not about the biology.\n\n"
    "**What this report is not.** It is not a novelty claim, not evidence that any "
    "candidate is new, not a finding, and not a treatment claim. No language model was "
    "used at any point in producing it, and no retrieved record has been judged to "
    "support or contradict any candidate — that judgement is a later, separately "
    "recorded stage."
)


def _flag_rows(payload: dict[str, Any]) -> list[list[str]]:
    rows: list[list[str]] = []
    for result in payload["results"]:
        citations = result.get("literature_support") or []
        first = citations[0]["source_id"] if citations else "-"
        more = f" (+{len(citations) - 1} more)" if len(citations) > 1 else ""
        rows.append(
            [
                f"`{result['candidate_gene']}`",
                str(result.get("previous_novelty_flag") or "-"),
                f"**{result['novelty_flag']}**",
                str(result.get("local_arm_hits", 0)),
                str(result.get("live_arm_hits", 0)),
                str(result.get("ambiguity_max_hits", 0)),
                f"{first}{more}" if citations else "none attached",
            ]
        )
    return rows


def _query_rows(result: dict[str, Any]) -> list[list[str]]:
    rows: list[list[str]] = []
    for query in result["novelty_search_record"]["queries"]:
        outcome = f"ERROR: {query['error']}" if query.get("error") else f"{query['hit_count']} hits"
        rows.append(
            [
                str(query["api_endpoint"]).replace("|", "/"),
                ", ".join(query["databases"]).replace("|", "/"),
                f"`{str(query['query_string']).replace('|', '/')}`",
                outcome,
            ]
        )
    return rows


def _citation_rows(result: dict[str, Any]) -> list[list[str]]:
    rows: list[list[str]] = []
    for citation in result.get("literature_support") or []:
        identifier = citation.get("doi") or citation.get("pmid") or citation["source_id"]
        rows.append(
            [
                f"`{citation['source_id']}`",
                str(citation.get("title") or "").replace("|", "/"),
                str(citation.get("first_publication_date") or "-"),
                f"`{citation['evidence_tier']}`",
                "yes" if citation["may_satisfy_evidence_layer"] else "no",
                str(identifier),
            ]
        )
    return rows


def render_literature_check_report(payload: dict[str, Any], path: Path) -> str:
    """Render the novelty-check report to ``path`` and return the Markdown."""
    lines: list[str] = []
    lines.append(f"# Literature novelty check — run `{payload['run_id']}`\n")
    lines.append(f"> **{payload['banner']}**\n")
    lines.append(_WHAT_THIS_IS + "\n")

    lines.append("## Scope of this check\n")
    lines.append(
        markdown_table(
            ["Property", "Value"],
            [
                ["Checked run", f"`{payload['checked_run_id']}` (read-only, unmodified)"],
                ["Study", str(payload.get("checked_run_study_id") or "-")],
                ["Check contract", f"`{payload['check_id']}`"],
                ["Scope version", f"`{payload['scope_version']}`"],
                ["Corpus release", f"`{payload['corpus_release']}`"],
                ["Corpus size", f"{payload['corpus_sources']} stored source records"],
                ["Live Europe PMC arm", str(payload["live_arm"])],
                ["Semantic channel", str(payload["semantic_channel"])],
                ["LLM used", "no" if not payload["llm_used"] else "yes"],
                ["Ambiguity ceiling", str(payload["ambiguity_ceiling"])],
            ],
        )
        + "\n"
    )
    lines.append(f"**Local arm.** {payload['local_arm_note']}\n")
    if payload.get("live_arm_note"):
        lines.append(f"**Live arm.** {payload['live_arm_note']}\n")

    lines.append("## What each outcome means\n")
    lines.append(
        markdown_table(
            ["Outcome", "Meaning"],
            [
                [f"`{outcome}`", meaning]
                for outcome, meaning in _OUTCOME_MEANING.items()
                if outcome in payload["outcomes"] or outcome == "NOVELTY-CHECKED-NEGATIVE"
            ],
        )
        + "\n"
    )

    lines.append("## Upgraded flags\n")
    lines.append(
        markdown_table(
            [
                "Candidate",
                "Flag before (scan)",
                "Flag after (this check)",
                "Local hits",
                "Live hits",
                "Ambiguity probe",
                "Citations attached",
            ],
            _flag_rows(payload),
        )
        + "\n"
    )
    tally = ", ".join(
        f"{outcome} x{count}" for outcome, count in sorted(payload["outcomes"].items())
    )
    lines.append(f"Outcome tally: {tally}.\n")

    lines.append("## Per-candidate scope and citations\n")
    for result in payload["results"]:
        lines.append(f"### `{result['candidate_gene']}` — {result['novelty_flag']}\n")
        lines.append(result["novelty_note"] + "\n")
        aliases = result["novelty_search_record"]["aliases_searched"]
        lines.append(f"Symbols searched: {', '.join(f'`{alias}`' for alias in aliases)}\n")
        citation_rows = _citation_rows(result)
        if citation_rows:
            lines.append(
                markdown_table(
                    [
                        "Source",
                        "Title",
                        "Date",
                        "Evidence tier",
                        "Could satisfy an evidence layer",
                        "Identifier",
                    ],
                    citation_rows,
                )
                + "\n"
            )
        else:
            lines.append("No citation attached.\n")
        lines.append("<details><summary>Executed queries (the recorded scope)</summary>\n")
        lines.append(
            markdown_table(["Endpoint", "Databases", "Query", "Result"], _query_rows(result)) + "\n"
        )
        lines.append("</details>\n")

    seed = payload.get("seed_card_set") or {}
    if seed:
        lines.append("## Seed evidence card set (M-L3)\n")
        lines.append(
            f"{seed['n_cards']} card(s) at corpus release `{seed['corpus_release']}`; "
            f"seeded by: {seed['seeded_by']}.\n"
        )
        lines.append(f"{seed['tier_note']}\n")
        if seed.get("missing_source_ids"):
            lines.append(
                "Sources named by the seed spec but ABSENT from the corpus (no card was "
                f"invented for them): {', '.join(seed['missing_source_ids'])}\n"
            )
        lines.append(
            markdown_table(
                ["Seed key", "Source", "Tier", "Method", "Claims"],
                [
                    [
                        f"`{card['seed_key']}`",
                        f"`{card['source']['source_id']}`",
                        f"`{card['tier_display']}`",
                        str(card.get("tier_method") or "-"),
                        str(len(card["claims"])),
                    ]
                    for card in seed.get("cards", [])
                ],
            )
            + "\n"
        )
        registry = seed.get("trial_registry_records") or {}
        if registry:
            lines.append("### Trial registry records — registrations, never results\n")
            lines.append(f"{registry['custody']}\n")
            lines.append(
                markdown_table(
                    ["Registry id", "Compound", "Sponsor", "Phase", "Status", "Has results"],
                    [
                        [
                            f"`{record['registry_id']}`",
                            str(record["compound"]),
                            str(record["sponsor"]),
                            str(record["phase"]),
                            str(record["status"]),
                            "yes" if record["has_results"] else "**no**",
                        ]
                        for record in (
                            *registry.get("wrn_programs", []),
                            *registry.get("cautionary_precedents", []),
                        )
                    ],
                )
                + "\n"
            )
        negatives = seed.get("negative_evidence") or []
        if negatives:
            lines.append("### Negative evidence (displayed, never hidden, never resolved)\n")
            for record in negatives:
                label = "OPEN CONFLICT" if record["is_conflict"] else "NEGATIVE EVIDENCE"
                lines.append(
                    f"- **{record['key']}** ({label}, tier `{record['evidence_tier']}`; "
                    f"genes: {', '.join(record['genes'])}): {record['description']} "
                    f"Source: {record['source']}."
                )
            lines.append("")

    lines.append("## Limitations\n")
    for limitation in payload["limitations"]:
        lines.append(f"- {limitation}")
    lines.append("")
    lines.append(f"> **{payload['banner']}**\n")

    report = "\n".join(lines)
    path.write_text(report, encoding="utf-8")
    return report
