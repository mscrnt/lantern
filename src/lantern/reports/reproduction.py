"""Markdown renderer for reproduction-study reports.

Renders ``report.md`` from the structured reproduction payload (the same
dict written as ``results/reproduction.json``, ``schema_version`` 1), so the
human-readable report and the machine-readable artifact can never disagree.

Section order follows the study contract exactly: title; verbatim claim with
citations; the declared-deltas table IMMEDIATELY after the claim; cohort
construction with all counts; per-arm results; falsification battery;
confounder table; comparison-to-published table with per-claim verdicts;
limitations; negative/untested evidence; reproduction command + run ID +
seed.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from lantern.reports.markdown import (
    MISSING as _MISSING,
)
from lantern.reports.markdown import (
    citation_line,
    format_number,
    format_q,
    markdown_table,
    steps_table,
)

if TYPE_CHECKING:
    from pathlib import Path


def _gene_rows(rows: list[dict[str, Any]], *, rank_key: str) -> list[list[str]]:
    out = []
    for row in rows:
        out.append(
            [
                format_number(row.get(rank_key), "g"),
                f"`{row['gene']}`",
                f"{row['n_msi']}/{row['n_mss']}",
                format_number(row.get("mean_difference")),
                f"[{format_number(row.get('ci_low'))}, {format_number(row.get('ci_high'))}]",
                format_number(row.get("cohens_d")),
                format_number(row.get("hedges_g")),
                format_q(row.get("p_value")),
                format_q(row.get("q_value")),
                "yes" if row.get("is_hit") else "no",
            ]
        )
    return out


def _gene_header(pos: str, neg: str) -> list[str]:
    return [
        "rank",
        "gene",
        f"n {pos}/{neg}",
        "mean diff",
        "95% CI",
        "Cohen's d",
        "Hedges' g",
        "p",
        "q",
        "hit",
    ]


def _render_arm(
    arm_id: str,
    arm: dict[str, Any],
    pos: str,
    neg: str,
    key_naming_note: str | None = None,
) -> list[str]:
    parts = [
        f"### {arm['display_name']}",
        "",
        f"Cohort: **{arm['n_msi']} {pos} vs {arm['n_mss']} {neg}** lines. "
        f"Genes in matrix: {arm['n_genes']}; tested under the frozen guardrails: "
        f"{arm['n_tested']}; excluded: {arm['n_genes'] - arm['n_tested']} "
        f"(per-gene exclusion reasons in `{arm['results_file']}`). "
        f"Hits (q < threshold AND |mean diff| >= floor): **{arm['n_hits']}**.",
        "",
        "Top genes by the PRIMARY ranking (mean difference ascending among hits; pre-registered):",
        "",
        markdown_table(
            _gene_header(pos, neg),
            _gene_rows(arm["top_by_primary"], rank_key="rank_by_effect"),
        ),
        "",
        # The caption must not attribute a Q-ranking to a paper that never
        # published one; the pipeline supplies an accurate label per study.
        # The default keeps payloads rendered before the key existed
        # (study 0001's committed runs) byte-identical.
        arm.get(
            "top_by_q_label",
            "Top genes by q (the paper ranked by Q value; reported for comparability):",
        ),
        "",
        markdown_table(_gene_header(pos, neg), _gene_rows(arm["top_by_q"], rank_key="rank_by_q")),
        "",
        arm.get(
            "focus_genes_label", "Focus genes (claim gene, verified second hit, negative controls)"
        )
        + ":",
        "",
        markdown_table(
            [
                "gene",
                "status",
                "rank (primary)",
                "rank (q)",
                f"n {pos}/{neg}",
                "mean diff",
                "Hedges' g",
                "q",
            ],
            [
                [
                    f"`{row['gene']}`" if row.get("present") else row["symbol"],
                    str(row["status"]),
                    format_number(row.get("rank_by_effect"), "g"),
                    format_number(row.get("rank_by_q"), "g"),
                    (
                        f"{row['n_msi']}/{row['n_mss']}"
                        if row.get("n_msi") is not None
                        else _MISSING
                    ),
                    format_number(row.get("mean_difference")),
                    format_number(row.get("hedges_g")),
                    format_q(row.get("q_value")),
                ]
                for row in arm["focus_genes"]
            ],
        ),
        "",
        f"![Volcano ({arm_id})]({arm['figures']['volcano']})",
        "",
        (
            f"![{arm['claim_gene']} by cohort ({arm_id})]({arm['figures']['strip']})"
            if arm["figures"].get("strip")
            else f"*No per-cohort figure: `{arm['claim_gene']}` is absent from this "
            f"arm's matrix (reported, not hidden).*"
        ),
        "",
        f"Full per-gene table (EVERY gene, including untested ones with their "
        f"exclusion reasons): `{arm['results_file']}`.",
        "",
    ]
    if key_naming_note is not None:
        parts += [key_naming_note, ""]
    return parts


def _render_battery(battery: dict[str, Any], pos: str, neg: str) -> list[str]:
    parts: list[str] = ["## Falsification battery", ""]
    parts.append(
        "Run and reported in full even where everything passes; all thresholds were pre-registered."
    )
    parts.append("")

    rank1_expected = battery.get("rank1_expected", True)
    if rank1_expected:
        parts.append("### Expected top gene")
    else:
        parts.append("### Claim-gene rank (REPORTED — the paper makes no rank claim)")
    parts.append("")
    rows = []
    for arm_id, check in battery["top_gene_check"].items():
        passed = check.get("passed")
        if passed is None:
            status = "reported (no published rank claim)"
        else:
            status = "PASS" if passed else "FAIL"
        rows.append(
            [
                arm_id,
                check["expected"],
                str(check.get("observed_primary_top") or _MISSING),
                str(check.get("observed_q_top") or _MISSING),
                status,
            ]
        )
    header_label = "expected" if rank1_expected else "claim gene"
    parts.append(
        markdown_table(["arm", header_label, "top by primary ranking", "top by q", "status"], rows)
    )
    parts.append("")

    if any(battery["negative_controls"].values()):
        parts.append("### Negative controls (expected NON-selective)")
        parts.append("")
        for arm_id, controls in battery["negative_controls"].items():
            parts.append(f"**{arm_id}:**")
            parts.append("")
            parts.append(
                markdown_table(
                    ["gene", "status", "detail"],
                    [
                        [row["gene"], str(row["status"]), str(row.get("detail", ""))]
                        for row in controls
                    ],
                )
            )
            parts.append("")

    context = battery.get("context_genes")
    if context:
        parts.append("### Context genes (reported factually — NO published expectation)")
        parts.append("")
        if context.get("note"):
            parts.append(f"*{context['note']}*")
            parts.append("")
        for arm_id, rows_ in context["per_arm"].items():
            parts.append(f"**{arm_id}:**")
            parts.append("")
            parts.append(
                markdown_table(
                    ["gene", "status", "detail"],
                    [
                        [row["gene"], str(row["status"]), str(row.get("detail", ""))]
                        for row in rows_
                    ],
                )
            )
            parts.append("")

    parts.append("### Label permutations (seeded)")
    parts.append("")
    for arm_id, perm in battery["permutations"].items():
        parts.append(
            f"**{arm_id}** — {perm['n_iterations']} iterations, seed {perm['seed']}, "
            f"family = {perm['n_family_genes']} tested genes. Observed hits: "
            f"**{perm['observed_n_hits']}** (significant at q: "
            f"{perm['observed_n_significant']})."
        )
        parts.append("")
        rows = []
        for label in ("naive", "lineage_preserving"):
            summary = perm.get(label)
            if summary is None:
                continue
            rows.append(
                [
                    label.replace("_", "-"),
                    format_number(summary["mean_n_hits"], ".2f"),
                    format_number(summary["p95_n_hits"], ".1f"),
                    str(summary["max_n_hits"]),
                    format_q(summary["empirical_p_observed_or_more"]),
                ]
            )
        parts.append(
            markdown_table(
                ["null", "mean hits", "p95 hits", "max hits", "empirical p (>= observed)"],
                rows,
            )
        )
        if perm.get("lineage_preserving_note"):
            parts.append("")
            parts.append(f"*{perm['lineage_preserving_note']}*")
        parts.append("")

    cross = battery.get("msi_score_cross_check")
    if cross is not None:
        parts.append("### Cross-check instrument threshold sensitivity (never cohort-defining)")
        parts.append("")
        parts.append(
            f"{cross['instrument']} ({cross['role']}); cohort lines with a score: "
            f"{cross['n_with_score']}/{cross['n_cohort_lines']}."
        )
        parts.append("")
        parts.append(
            markdown_table(
                ["cutoff", "TP", "FP", "FN", "TN", "sensitivity", "specificity", "accuracy"],
                [
                    [
                        format_number(cm["threshold"], "g"),
                        str(cm["true_positive"]),
                        str(cm["false_positive"]),
                        str(cm["false_negative"]),
                        str(cm["true_negative"]),
                        format_number(cm["sensitivity"], ".3f"),
                        format_number(cm["specificity"], ".3f"),
                        format_number(cm["accuracy"], ".3f"),
                    ]
                    for cm in cross["confusion_matrices"]
                ],
            )
        )
        parts.append("")

    parts.append("### Lineage-restricted confirmation (pre-specified family)")
    parts.append("")
    for arm_id, restricted in battery["restricted"].items():
        lineages = ", ".join(f"{k} -> {v}" for k, v in restricted["lineages"].items())
        if restricted.get("mode") == "per-lineage":
            parts.extend(_render_restricted_per_lineage(arm_id, restricted, lineages, pos, neg))
            continue
        parts.append(
            f"**{arm_id}** — lineages: {lineages}. Restricted cohort: "
            f"{restricted['n_msi']} {pos} vs {restricted['n_mss']} {neg}. "
            f"Family: {restricted['family_definition']}."
        )
        if restricted.get("family_symbols_absent_from_matrix"):
            parts.append(
                f"Family symbols absent from this matrix (reported, not dropped): "
                f"{restricted['family_symbols_absent_from_matrix']}."
            )
        parts.append("")
        if restricted.get("untestable_reason"):
            parts.append(f"UNTESTABLE: {restricted['untestable_reason']}")
        else:
            parts.append(_restricted_results_table(restricted["results"], pos, neg))
        parts.append("")

    if battery["anomaly_checks"]:
        parts.append("### Cohort-count consistency checks (published vs label instrument)")
        parts.append("")
        parts.append(
            markdown_table(
                [
                    "check",
                    "column",
                    f"published {pos}/{neg}",
                    f"observed {pos}/{neg}",
                    "match",
                ],
                [
                    [
                        check["check_id"],
                        f"`{check['chan_column']}`",
                        f"{check['published_n_msi']}/{check['published_n_mss']}",
                        f"{check['observed_n_msi']}/{check['observed_n_mss']}",
                        "yes" if check["match"] else "NO",
                    ]
                    for check in battery["anomaly_checks"]
                ],
            )
        )
        parts.append("")
        for check in battery["anomaly_checks"]:
            parts.append(f"- *{check['check_id']}*: {check['note']}")
        parts.append("")
    return parts


def _restricted_results_table(rows: list[dict[str, Any]], pos: str, neg: str) -> str:
    return markdown_table(
        ["gene", f"n {pos}/{neg}", "tested", "mean diff", "Hedges' g", "p", "q (family)"],
        [
            [
                f"`{row['gene']}`",
                f"{row['n_msi']}/{row['n_mss']}",
                "yes" if row["tested"] else "no",
                format_number(row["mean_difference"]),
                format_number(row["hedges_g"]),
                format_q(row["p_value"]),
                format_q(row["q_value_family"]),
            ]
            for row in rows
        ],
    )


def _render_restricted_per_lineage(
    arm_id: str,
    restricted: dict[str, Any],
    lineages: str,
    pos: str,
    neg: str,
) -> list[str]:
    parts = [
        f"**{arm_id}** — PER-LINEAGE confirmation within: {lineages}. "
        f"Frozen floor: min {restricted['min_models_per_arm']} models per arm per "
        f"lineage (a lineage below it is UNTESTABLE; the floor is never relaxed). "
        f"Family: {restricted['family_definition']} — Benjamini-Hochberg is applied "
        f"within this family SEPARATELY per lineage, and every configured lineage is "
        f"reported whatever its outcome (no lineage is selected post hoc).",
    ]
    if restricted.get("family_symbols_absent_from_matrix"):
        parts.append(
            f"Family symbols absent from this matrix (reported, not dropped): "
            f"{restricted['family_symbols_absent_from_matrix']}."
        )
    parts.append("")
    for concept, entry in restricted["by_lineage"].items():
        parts.append(
            f"**{concept}** (`{entry['lineage_value']}`) — "
            f"{entry['n_msi']} {pos} vs {entry['n_mss']} {neg}."
        )
        parts.append("")
        if entry.get("untestable_reason"):
            parts.append(f"UNTESTABLE: {entry['untestable_reason']}")
        else:
            parts.append(_restricted_results_table(entry["results"], pos, neg))
        parts.append("")
    return parts


def render_reproduction_report(payload: dict[str, Any], path: Path | None = None) -> str:
    """Render the reproduction report markdown from the structured payload.

    ``payload`` is the exact dict written to ``results/reproduction.json``.
    When ``path`` is given the text is also written there (UTF-8).
    """
    claim = payload["claim"]
    group = payload.get("group_labels") or {}
    pos = str(group.get("positive", "MSI"))
    neg = str(group.get("negative", "MSS"))
    if claim["published_cohorts"]:
        published_cohort_line = (
            "Published cohorts (Fig. 1c): "
            + "; ".join(
                f"{arm}: {c['n_msi']} {pos} / {c['n_mss']} {neg}"
                for arm, c in claim["published_cohorts"].items()
            )
            + "."
        )
    else:
        published_cohort_line = (
            "Published cohorts: NONE STATED — the claim is qualitative and "
            "figure-based; the paper publishes no cohort sizes, effect size, or "
            "significance value for it."
        )
    parts: list[str] = [
        f"# {payload['title']}",
        "",
        f"**Run:** `{payload['run_id']}` — study `{payload['study_id']}`, "
        f"seed `{payload['seed']}`.",
        "",
        # ADR-0008 data-track banner (e.g. UNPINNED CROSS-CHECK) near the top
        # of every report surface. Absent for payloads without the key, so
        # committed pinned-anchor reports render byte-identically.
        *(
            [f"> **{payload['data_track']['banner']}**", ""]
            if payload.get("data_track") is not None
            else []
        ),
        "## Claim under reproduction",
        "",
        f"> {claim['verbatim']}",
        "",
        f"— {claim['citation']['text']} ({claim.get('figure', '')}). "
        f"DOI {claim['citation'].get('doi', _MISSING)}, "
        f"PMID {claim['citation'].get('pmid', _MISSING)}, "
        f"PMCID {claim['citation'].get('pmcid', _MISSING)}. "
        f"Verified verbatim at: {claim['citation']['verified_at_url']}",
        "",
        published_cohort_line,
        "",
        # Declared deltas IMMEDIATELY after the claim — never a footnote.
        "## Declared deltas",
        "",
        markdown_table(
            ["delta class", "arm", "description"],
            [
                [delta["delta_class"], delta["arm"], str(delta["description"]).replace("|", "/")]
                for delta in payload["declared_deltas"]
            ],
        ),
        "",
        "## Label instrument",
        "",
    ]
    instrument = payload["label_instrument"]
    if instrument.get("type") == "hotspot-matrix":
        parts += [
            f"- Instrument: {instrument['name']}.",
            f"- Cohort rule: **LANTERN-DEFINED** ({instrument['cohort_rule']}) — "
            f"{instrument['declaration']}",
            f"- Rule (mechanical): nonzero `{instrument['gene_column']}` -> {pos}; "
            f"zero -> {neg}; missing entries and models absent from the matrix are "
            f"EXCLUDED-MISSING with counts (below), never folded into {neg}.",
            f"- Hotspot definition (pinned-release README): {instrument['hotspot_definition']}",
        ]
    else:
        parts += [
            f"- Instrument: {instrument['name']} "
            f"(substitution: **{instrument['substitution']}** — the "
            f"original instrument of the paper).",
            f"- Upstream validation: {instrument['upstream_validation']}",
            f"- Excluded label values (with counts, below): {instrument['excluded_values']}.",
        ]
    if instrument.get("cross_check_instrument"):
        parts.append(
            f"- Cross-check instrument (never cohort-defining): "
            f"{instrument['cross_check_instrument']}."
        )
    parts += [
        "",
        "## Citations",
        "",
    ]
    parts.extend(citation_line(key, cit) for key, cit in payload["citations"].items())
    parts += [
        "",
        "## Cohort construction",
        "",
        "Label instrument accounting (all counts, exclusions never hidden):",
        "",
        steps_table(payload["label_steps"]),
        "",
    ]
    for arm_id, cohort in payload["cohorts"].items():
        parts.append(f"**{cohort['display_name']}:**")
        parts.append("")
        parts.append(steps_table(cohort["steps"]))
        parts.append("")
        published = cohort.get("published")
        figure_label = (
            f"published {claim['figure']} cohort" if claim.get("figure") else ("published cohort")
        )
        if published:
            # Attribution of observed-vs-published differences is per-arm
            # (from the study config), never a blanket "data delta" claim.
            note = cohort.get("published_note")
            note_text = f" — {note}" if note else ""
            published_text = (
                f" ({figure_label}: {published['n_msi']} {pos} / "
                f"{published['n_mss']} {neg}{note_text})"
            )
        else:
            published_text = ""
        parts.append(
            f"Final {arm_id} cohort: **{cohort['n_msi']} {pos} vs {cohort['n_mss']} {neg}**"
            f"{published_text}."
        )
        parts.append("")

    # Present only when the study's cohorts are NOT literally MSI/MSS: the
    # machine artifacts keep study 0001's schema-stable msi/mss key names, so
    # the artifact pointers must say what those keys mean HERE (and that MSI
    # status plays no role). Absent for study 0001, whose reports stay
    # byte-identical.
    key_mapping = payload.get("internal_key_mapping")
    key_naming_note = (
        (
            f"Machine-key naming in this artifact: column-name tokens `msi`/`mss` "
            f"are schema-stable keys from study 0001 and mean the {pos} and {neg} "
            f"cohorts of this study — NOT microsatellite status, which plays no "
            f"role in this analysis (mapping recorded as `internal_key_mapping` "
            f"in `results/reproduction.json`)."
        )
        if key_mapping is not None
        else None
    )

    parts += ["## Per-arm results", ""]
    for arm_id, arm in payload["arms"].items():
        parts.extend(_render_arm(arm_id, arm, pos, neg, key_naming_note))

    parts += ["## Per-line concordance", ""]
    if not payload["concordance"]:
        parts.append(
            "None possible: no published per-line values exist for this study's "
            "claim, so there is no concordance stage (declared scope note, not "
            "an omission)."
        )
        parts.append("")
    for concordance in payload["concordance"]:
        halt = concordance.get("halt_below_pearson")
        halt_text = (
            f" Same-data-version validation: the run HALTS below Pearson {halt}."
            if halt is not None
            else " Quantifies the declared data-version delta; no halt threshold."
        )
        # Entering population, when the payload states it (newer runs): says
        # what n counts. Older payloads lack the key and render byte-identically.
        population = concordance.get("population")
        population_text = f" Population: {population}." if population else ""
        parts.append(
            f"- **{concordance['arm']} / {concordance['gene']}** vs "
            f"`{concordance['chan_column']}`: n={concordance['n']}, "
            f"Pearson r={format_number(concordance['pearson'], '.4f')}, "
            f"Spearman rho={format_number(concordance['spearman'], '.4f')}, "
            f"mean |diff|={format_number(concordance['mean_abs_diff'], '.4f')}, "
            f"max |diff|={format_number(concordance['max_abs_diff'], '.4f')}.{halt_text}"
            f"{population_text}"
        )
        parts.append("")
        parts.append(
            f"![Concordance {concordance['arm']}/{concordance['gene']}]({concordance['figure']})"
        )
        parts.append("")

    # Cross-release per-line concordance: present only for studies with a
    # cross_release stage; older payloads render byte-identically without it.
    cross_release = payload.get("cross_release")
    if cross_release is not None:
        parts += [
            "## Cross-release per-line concordance (internal robustness)",
            "",
            f"Reference: LANTERN's own processed import of "
            f"{cross_release['reference_release']} — "
            f"`{cross_release['reference_parquet']}` "
            f"(sha256 `{cross_release['reference_sha256']}`). "
            f"{cross_release['note']}",
            "",
        ]
        for row in cross_release["results"]:
            parts.append(
                f"- **{row['arm']} / {row['gene']}** vs {row['reference_release']}: "
                f"n={row['n']}, "
                f"Pearson r={format_number(row['pearson'], '.4f')}, "
                f"Spearman rho={format_number(row['spearman'], '.4f')}, "
                f"mean |diff|={format_number(row['mean_abs_diff'], '.4f')}, "
                f"max |diff|={format_number(row['max_abs_diff'], '.4f')}. "
                "Internal robustness metric (both sides are LANTERN imports); "
                "no halt gate."
            )
            parts.append("")
            parts.append(f"![Cross-release {row['arm']}/{row['gene']}]({row['figure']})")
            parts.append("")

    parts.extend(_render_battery(payload["battery"], pos, neg))

    confounders = payload["confounders"]
    parts += ["## Confounder table", ""]
    for arm_id, rows in confounders["lineage_composition"].items():
        parts.append(f"**Lineage composition — {arm_id}:**")
        parts.append("")
        parts.append(
            markdown_table(
                ["lineage", f"n {pos}", f"n {neg}"],
                [[row["lineage"], str(row["n_msi"]), str(row["n_mss"])] for row in rows],
            )
        )
        parts.append("")
    parts.append("**Per-gene arm sizes (tested genes):**")
    parts.append("")
    parts.append(
        markdown_table(
            ["arm", "tested genes", f"n {pos} min/median/max", f"n {neg} min/median/max"],
            [
                [
                    arm_id,
                    str(sizes["n_tested_genes"]),
                    f"{sizes['n_msi']['min']}/{sizes['n_msi']['median']}/{sizes['n_msi']['max']}",
                    f"{sizes['n_mss']['min']}/{sizes['n_mss']['median']}/{sizes['n_mss']['max']}",
                ]
                for arm_id, sizes in confounders["per_gene_arm_sizes"].items()
            ],
        )
    )
    parts += [
        "",
        "Excluded/missing counts at every join step are in the cohort-construction tables above.",
        "",
        f"> {confounders['covariate_note']}",
        "",
        "## Comparison to published (per-claim verdicts)",
        "",
        markdown_table(
            ["claim", "published", "observed", "verdict"],
            [
                [
                    str(verdict["description"]).replace("|", "/"),
                    str(verdict["published"]).replace("|", "/"),
                    "; ".join(
                        f"{k}={format_number(v, 'g') if isinstance(v, int | float) else v}"
                        for k, v in verdict["observed"].items()
                    ).replace("|", "/"),
                    # Internal-control targets carry the DIRECTION-* vocabulary
                    # (ADR-0012) and are annotated so no row can read as an
                    # additional reproduction. Payloads rendered before
                    # target_class existed (study 0001's committed runs) have
                    # no annotation and stay byte-identical.
                    f"**{verdict['verdict']}**"
                    + (
                        " (internal control)"
                        if verdict.get("target_class") == "internal-control"
                        else ""
                    ),
                ]
                for verdict in payload["verdicts"]
            ],
        ),
        "",
        "Verdict criteria (mechanical, pre-declared in the study config):",
        "",
    ]
    parts.extend(
        f"- `{verdict['target_id']}`: {verdict['criterion']}" for verdict in payload["verdicts"]
    )
    parts += ["", "## Limitations", ""]
    parts.extend(f"- {item}" for item in payload["limitations"])
    parts += ["", "## Negative and untested evidence", ""]
    parts.extend(f"- {item}" for item in payload["negative_untested"])
    reproduction = payload["reproduction"]
    software = ", ".join(
        f"{name} {version}" for name, version in sorted(reproduction["software"].items())
    )
    parts += [
        "",
        "## Reproduction",
        "",
        f"- Command: `{reproduction['command']}`",
        f"- Run ID: `{payload['run_id']}`",
        f"- Seed: `{payload['seed']}`",
        f"- Study config: `{reproduction['study_file']}` (sha256 `{reproduction['study_sha256']}`)",
        "- Frozen resolved configuration: `config.yaml` (immutable, sha256-recorded "
        "in `metadata.json`)",
        "- Provenance chain: `provenance.json` "
        "(source_dataset -> imported_artifact -> analysis -> result per arm)",
        f"- Machine-readable results: `results/reproduction.json` "
        f"(schema_version {payload['schema_version']})",
        *(
            [
                f"- Machine-key naming: JSON keys and Parquet columns with "
                f"`msi`/`mss` name tokens are schema-stable keys meaning the "
                f"{pos} / {neg} cohorts of this study (mapping: "
                f"`internal_key_mapping` in `results/reproduction.json`); "
                f"microsatellite status plays no role in this analysis."
            ]
            if key_mapping is not None
            else []
        ),
        f"- Software: {software}",
        "",
    ]
    text = "\n".join(parts)
    if path is not None:
        path.write_text(text, encoding="utf-8")
    return text
