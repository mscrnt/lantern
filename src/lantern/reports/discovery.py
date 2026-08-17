"""Markdown renderer for Discovery Mode reports.

Renders ``report.md`` from the structured discovery payload (the same dict
written as ``results/discovery.json``, ``schema_version`` 1), so the
human-readable report and the machine-readable artifact can never disagree.

Section order is fixed by the integrity rules, not by taste: the banner and
the what-this-is-not statement come FIRST, before any result; the biomarker's
instrument declaration and its nominal-vs-mechanistic split come before the
methods; the moderated-vs-naive comparison is reported as a result of its own;
candidate cards show every evidence layer present AND absent; and negative
evidence gets its own section rather than a footnote.

There is no verdict vocabulary in this renderer. Discovery Mode produces
candidates, never verdicts, findings, or treatment claims.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from lantern.reports.markdown import (
    MISSING,
    citation_line,
    format_number,
    format_q,
    markdown_table,
    steps_table,
)

if TYPE_CHECKING:
    from pathlib import Path

_LAYER_MARK = {"PRESENT": "PRESENT", "ABSENT": "ABSENT", "NOT-MEASURED": "NOT-MEASURED"}

_NOT_A_FINDING = (
    "**What this report is.** A ranked list of computationally supported "
    "candidates that may warrant experimental investigation, generated from "
    "public cancer cell-line data under thresholds frozen before execution.\n\n"
    "**What this report is not.** It is not a finding, not a validated result, "
    "not a novelty claim, and not a treatment. No candidate here has been "
    "tested experimentally by LANTERN or anyone else on LANTERN's behalf, no "
    "human tumour or clinical cohort was analysed, and nothing in it supports "
    "any statement about treatment for any person. A drug-sensitivity LINK "
    "means a compound annotated against the gene changed cell-line viability "
    "in vitro — it is not evidence of clinical activity."
)


def _layer_rows(card: dict[str, Any]) -> list[list[str]]:
    counted = set(card["evidence_layers_counted"])
    sensitivity = card.get("fdr_sensitivity") or {}
    rows = []
    for layer in card["evidence_layers"]:
        detail = str(layer["detail"]).replace("|", "/")
        if layer["layer"] not in counted:
            detail = f"ANNOTATION, not counted — {detail}"
        rows.append(
            [
                f"`{layer['layer']}`",
                "counted" if layer["layer"] in counted else "annotation",
                _LAYER_MARK.get(str(layer["status"]), str(layer["status"])),
                detail,
            ]
        )
    if sensitivity:
        rows.append(
            [
                "`fdr_sensitivity` (BY)",
                "annotation",
                "PASSES" if sensitivity["passes"] else "FAILS",
                (
                    f"Benjamini-Yekutieli q_by {format_q(sensitivity['q_by'])} vs the "
                    f"pre-registered sensitivity threshold {sensitivity['threshold']} "
                    f"(BH primary q_bh {format_q(sensitivity['q_bh'])}). "
                    + str(sensitivity["note"])
                ),
            ]
        )
    return rows


def _render_card(index: int, card: dict[str, Any], primary_arm: str) -> list[str]:
    effect = card["dependency_effect"]
    primary = effect.get("arms", {}).get(primary_arm, {})
    annotations = ", ".join(
        f"`{entry['layer']}`: {entry['status']}" for entry in card["evidence_layer_annotations"]
    )
    parts = [
        f"### {index}. `{card['candidate_gene']}` — "
        f"{card['evidence_layer_count']} of {len(card['evidence_layers_counted'])} independent "
        f"evidence layers present — novelty: **{card['novelty_flag']}**",
        "",
        f"- **Layer composition (counted):** "
        f"{', '.join(f'`{name}`' for name in card['evidence_layers_present_counted']) or 'none'}"
        + (f" — annotations (never counted): {annotations}" if annotations else ""),
        f"- **Cancer type:** {card['cancer_type']}",
        f"- **Nominal biomarker:** {card['nominal_biomarker']}",
        f"- **Mechanistic determinant (NOT measured here):** {card['mechanistic_determinant']}",
        f"- **Status:** `{card['status']}` — a candidate for investigation, never a finding.",
        f"- **Confidence:** `{card['confidence']}` — {card['confidence_basis']}",
        f"- **Selectivity score:** `null` — {card['selectivity_score_note']}",
        f"- **Novelty check scope:** `{card['novelty_check_scope']}`",
        f"- **Novelty:** {card['novelty_note']}",
        "",
        "**Evidence layers (present AND absent, always both):**",
        "",
        markdown_table(["layer", "role", "status", "detail"], _layer_rows(card)),
        "",
        f"**Primary-arm effect ({primary_arm}, lineage-adjusted, unshrunk, "
        f"{primary.get('score_units', MISSING)}):** "
        f"coefficient {format_number(primary.get('coefficient'))} "
        f"[{format_number(primary.get('ci_low'))}, {format_number(primary.get('ci_high'))}], "
        f"moderated p {format_q(primary.get('p_value'))}, "
        f"q_bh {format_q(primary.get('q_bh'))} (primary FDR), "
        f"q_by {format_q(primary.get('q_by'))} (dependence-robust sensitivity), "
        f"n {primary.get('n_positive', MISSING)}/{primary.get('n_negative', MISSING)}.",
        "",
    ]
    drug = card.get("drug_sensitivity_score")
    if drug:
        parts += [
            f"**Drug-sensitivity link ({drug['n_compounds_selective']} selective of "
            f"{drug['n_compounds_annotated']} annotated):** {drug['endpoint_note']}",
            "",
            markdown_table(
                ["compound", "id", "MOA", "phase", "status", "AUC coefficient", "q_bh"],
                [
                    [
                        str(entry["name"]),
                        f"`{entry['compound_id']}`",
                        str(entry["moa"]).replace("|", "/") or MISSING,
                        str(entry["phase"]) or MISSING,
                        str(entry["status"]),
                        format_number((entry.get("sensitivity") or {}).get("auc_coefficient")),
                        format_q((entry.get("sensitivity") or {}).get("q_bh")),
                    ]
                    for entry in drug["compounds"]
                ],
            ),
            "",
        ]
    if card["literature_support"]:
        parts.append("**Literature support (verbatim from the frozen baseline, tiered):**")
        parts.append("")
        parts.extend(
            citation_line(str(record["key"]), record) for record in card["literature_support"]
        )
        parts.append("")
    if card["literature_conflicts"]:
        parts.append("**Literature conflicts (recorded, never resolved):**")
        parts.append("")
        parts.extend(
            f"- `{record['key']}`: {record['description']}"
            for record in card["literature_conflicts"]
        )
        parts.append("")
    if card["negative_evidence"]:
        parts.append("**Negative evidence attached to this candidate:**")
        parts.append("")
        for record in card["negative_evidence"]:
            registry = (
                f" Registry ids: {', '.join(record['registry_ids'])}."
                if record.get("registry_ids")
                else ""
            )
            parts.append(
                f"- `{record['key']}` (tier `{record['evidence_tier']}`): "
                f"{record['description']}{registry} Source: {record['source']}"
            )
        parts.append("")
    parts.append(
        "**Human tumour evidence:** none — `tumor_evidence` is empty by construction "
        "(no tumour cohort is analysed in this study), not by having looked and found nothing."
    )
    parts.append("")
    provenance = ", ".join(f"`{pid}`" for pid in card["provenance"]) or MISSING
    parts.append(f"**Provenance:** {provenance}")
    parts.append("")
    return parts


def _delta_entries(entries: list[dict[str, Any]]) -> str:
    """Render a delta gene list with each gene's signed effect.

    A naive-only entry whose ADJUSTED effect did not shrink is marked: it lost
    significance on precision once lineage was absorbed, not because lineage
    explained it, and the two must not read alike.
    """
    if not entries:
        return "none"
    rendered = []
    for entry in entries:
        mark = "" if entry.get("effect_attenuated") is not False else " [effect NOT attenuated]"
        rendered.append(f"`{entry['symbol']}` ({format_number(entry['effect'])}){mark}")
    return ", ".join(rendered)


def _render_delta(deltas: dict[str, Any]) -> list[str]:
    parts = [
        "## Moderated vs naive scan (a reported result, not a diagnostic)",
        "",
        "Both scans are run on the SAME pre-registered family per arm — the "
        "columns passing that arm's frozen coverage guardrails — so where both "
        "statistics exist the difference between them is the MODEL alone: the "
        "lineage-adjusted moderated t of ADR-0013 versus the naive unadjusted "
        "Welch statistic of study 0001. The exception is stated rather than "
        "assumed: a family column whose observed rows cannot support the "
        "adjusted model at all is counted in the `untested` column below, is "
        "NOT part of the moderated FDR family, and is never reported as "
        "removed by adjustment, because no adjusted estimate for it exists. "
        "Only moderated hits can become candidates.",
        "",
        markdown_table(
            [
                "arm",
                "family",
                "moderated tested (BH/BY denominator)",
                "untested by the moderated model",
                "re-levelled",
                "moderated hits",
                "naive hits",
                "both",
                "moderated only",
                "naive only",
            ],
            [
                [
                    arm_id,
                    str(delta["family_size"]),
                    str(delta["n_moderated_tested"]),
                    str(delta["n_untested_by_moderated_model"]),
                    str(delta["n_relevelled"]),
                    str(delta["n_moderated_hits"]),
                    str(delta["n_naive_hits"]),
                    str(delta["n_hits_both"]),
                    str(delta["n_hits_moderated_only"]),
                    str(delta["n_hits_naive_only"]),
                ]
                for arm_id, delta in deltas.items()
            ],
        ),
        "",
        "`re-levelled` counts columns whose observed rows never see some lineage "
        "level: the unobservable covariate columns are dropped and the SAME model "
        "is fitted on the estimable remainder, rather than abandoning the column.",
        "",
    ]
    for arm_id, delta in deltas.items():
        parts.append(f"**{arm_id}** — {delta['interpretation']}")
        parts.append("")
        parts.append(
            f"- Revealed by adjustment (moderated only, {delta['n_hits_moderated_only']} "
            f"total, top {delta['examples_capped_at']} by absolute effect, signed "
            f"moderated coefficient in brackets — a negative sign is the direction "
            f"this study calls a dependency): {_delta_entries(delta['moderated_only'])}"
        )
        parts.append(
            f"- Reported by the naive statistic only (naive only — TESTED under both "
            f"models, {delta['n_hits_naive_only']} total, of which "
            f"{delta['n_naive_only_effect_attenuated']} also had the adjusted effect "
            f"SHRINK — the lineage-confounding signature — and "
            f"{delta['n_naive_only_effect_not_attenuated']} did not, losing "
            f"significance on precision rather than on effect; top "
            f"{delta['examples_capped_at']} by absolute effect): "
            f"{_delta_entries(delta['naive_only'])}"
        )
        exclusions = delta["moderated_exclusion_counts"]
        parts.append(
            f"- Never estimable under the moderated model "
            f"({delta['n_untested_by_moderated_model']} columns"
            + (f", by reason: {exclusions}" if exclusions else "")
            + f"), of which {delta['n_naive_hits_untested']} were naive hits — NOT "
            "removed by adjustment, never fit: "
            f"{_delta_entries(delta['untested_naive_hits'])}"
        )
        parts.append("")
    return parts


def _null_row(label: str, summary: dict[str, Any]) -> list[str]:
    return [
        label,
        format_number(summary["mean_n_hits"], ".4f"),
        format_number(summary["mean_n_significant"], ".4f"),
        format_number(summary["p95_n_hits"], ".1f"),
        str(summary["max_n_hits"]),
        format_q(summary["empirical_p_observed_or_more"]),
    ]


def _compare_nulls(naive: dict[str, Any], moderated: dict[str, Any]) -> str:
    """State, per metric, whether the moderated null is cooler — including inversions."""
    sentences = []
    for metric, label in (
        ("mean_n_hits", "mean hits (q threshold AND effect floor)"),
        ("mean_n_significant", "mean significant (q threshold alone)"),
    ):
        naive_value, moderated_value = float(naive[metric]), float(moderated[metric])
        if moderated_value < naive_value:
            verdict = "COOLER under the moderated statistic"
        elif moderated_value > naive_value:
            verdict = "HOTTER under the moderated statistic — an inversion, stated as measured"
        else:
            verdict = "identical under both statistics"
        sentences.append(
            f"{label}: {format_number(moderated_value, '.4f')} moderated vs "
            f"{format_number(naive_value, '.4f')} naive — {verdict}."
        )
    return " ".join(sentences)


def _render_calibration(calibrations: dict[str, Any], arm_ids: list[str]) -> list[str]:
    uncalibrated = [arm_id for arm_id in arm_ids if arm_id not in calibrations]
    parts = [
        "## Permutation calibration (seeded)",
        "",
        f"Calibrated arms: {', '.join(f'`{arm}`' for arm in calibrations) or 'none'}."
        + (
            f" Scanned but NOT calibrated: {', '.join(f'`{arm}`' for arm in uncalibrated)} "
            "— declared here, not silently omitted."
            if uncalibrated
            else " Every scanned arm is calibrated."
        ),
        "",
    ]
    header = [
        "null",
        "mean hits",
        "mean significant",
        "p95 hits",
        "max hits",
        "empirical p (>= observed)",
    ]
    for arm_id, calibration in calibrations.items():
        full = calibration["full_family"]
        parts.append(
            f"**{arm_id}** — {calibration['n_iterations']} iterations, seed "
            f"{calibration['seed']}. Full family: {full['n_family_genes']} genes, "
            f"observed hits {full['observed_n_hits']} ({full['statistic']})."
        )
        parts.append("")
        rows = [_null_row("uniform shuffle", full["naive_shuffle"])]
        if "lineage_preserving_shuffle" in full:
            rows.append(_null_row("within-lineage shuffle", full["lineage_preserving_shuffle"]))
        parts.append(markdown_table(header, rows))
        parts.append("")
        subsample = calibration.get("calibration_subsample")
        if subsample is None:
            continue
        parts.append(
            f"Calibration subsample: {subsample['n_family_genes']} genes — "
            f"{subsample['selection']}. Shuffle: {subsample['shuffle']}. Observed hits "
            f"on this subsample: naive {subsample['observed_n_hits_naive']}, moderated "
            f"{subsample['observed_n_hits_moderated']}."
        )
        parts.append("")
        parts.append(
            markdown_table(
                header,
                [
                    _null_row("naive statistic", subsample["naive_statistic"]),
                    _null_row("moderated statistic", subsample["moderated_statistic"]),
                ],
            )
        )
        parts.append("")
        parts.append(f"*{subsample['interpretation']}*")
        parts.append("")
        parts.append(
            "Measured comparison for this arm — "
            + _compare_nulls(subsample["naive_statistic"], subsample["moderated_statistic"])
        )
        parts.append("")
    return parts


def _render_prism(prism: dict[str, Any]) -> list[str]:
    ledger = prism["matrix_ledger"]
    parts = [
        "## PRISM drug-sensitivity stage",
        "",
        f"Screens (frozen): {', '.join(prism['screen_ids'])}. {prism['screen_rationale']}",
        "",
        f"Endpoint: `{prism['endpoint']}`. {ledger['endpoint_note']}",
        "",
        f"Matrix: {ledger['n_lines']} lines x {ledger['n_compounds']} compounds "
        f"({format_number(ledger['missing_fraction'], '.4f')} missing); "
        f"{ledger['n_compounds_with_target_annotation']} compounds carry a target "
        f"annotation. Cohort: {prism['n_positive']} vs {prism['n_negative']}; "
        f"{prism['n_compounds_tested']} compounds passed the frozen coverage "
        f"guardrails, of which {prism['n_selective_compounds']} meet the frozen q "
        f"threshold and AUC effect floor (selective).",
        "",
        f"**Compound identity.** {prism['compound_identity_note']}",
        "",
        f"**Target-mapping rule (frozen).** {prism['target_mapping_rule']}",
        "",
        f"**MOA.** {prism['moa_note']}",
        "",
        f"**Statistic (declared substitution).** {prism['statistic_declaration']}",
        "",
        f"Top selective compounds by |AUC effect| (capped at {prism['top_rows_capped_at']}):",
        "",
        markdown_table(
            ["compound", "id", "MOA", "targets", "phase", "AUC coefficient", "q_bh", "n +/-"],
            [
                [
                    str(row["name"]) or MISSING,
                    f"`{row['compound_id']}`",
                    str(row["moa"]).replace("|", "/") or MISSING,
                    ", ".join(row["targets"]) or MISSING,
                    str(row["phase"]) or MISSING,
                    format_number(row["auc_coefficient"]),
                    format_q(row["q_bh"]),
                    f"{row['n_positive']}/{row['n_negative']}",
                ]
                for row in prism["top_selective_compounds"]
            ]
            or [
                [
                    "NONE — 0 of "
                    f"{prism['n_compounds_tested']} tested compounds met the frozen "
                    "q threshold and AUC effect floor. This is a deliberate null "
                    "result under criteria frozen before execution, not a missing table.",
                    MISSING,
                    MISSING,
                    MISSING,
                    MISSING,
                    MISSING,
                    MISSING,
                    MISSING,
                ]
            ],
        ),
        "",
        "A negative AUC coefficient means lower area under the dose-response curve in "
        "the biomarker-positive cohort, i.e. greater in vitro sensitivity. This is a "
        "pooled cell-line viability measurement and is not evidence of clinical activity.",
        "",
    ]
    return parts


def _render_regression_gate(gate: dict[str, Any]) -> list[str]:
    """The pre-candidate anchor check, rendered BEFORE any candidate."""
    return [
        "## Regression gate (checked before any candidate is reported)",
        "",
        f"**{'PASSED' if gate['passed'] else 'FAILED'}** — `{gate['gene']}` must rank "
        f"at or above {gate['max_rank']} among direction-`{gate['direction']}` "
        f"moderated hits in every one of {gate['arms_required']} under the "
        f"lineage-adjusted model. {gate['rationale']}",
        "",
        markdown_table(
            [
                "arm",
                "result",
                "rank by q_bh",
                "rank by abs(effect)",
                "coefficient",
                "q_bh",
                "detail",
            ],
            [
                [
                    arm_id,
                    "PASSED" if entry["passed"] else "FAILED",
                    str(entry.get("rank_by_q_bh", MISSING) or MISSING),
                    str(entry.get("rank_by_abs_effect", MISSING) or MISSING),
                    format_number(entry.get("coefficient")),
                    format_q(entry.get("q_bh")),
                    str(entry["detail"]),
                ]
                for arm_id, entry in gate["per_arm"].items()
            ],
        ),
        "",
        f"Halt on failure: `{gate['halt_on_failure']}`. The gate is evaluated and "
        "recorded on every run — a gate that leaves no artifact cannot fail a "
        "future one.",
        "",
    ]


def _render_pre_registration(pre_registration: dict[str, Any]) -> list[str]:
    """How the frozen study contract was stored when the run consumed it."""
    return [
        "## Pre-registration status",
        "",
        f"> **{pre_registration['declaration']}**",
        "",
        f"- Study contract: `{pre_registration['study_file']}` "
        f"(sha256 `{pre_registration['study_sha256']}`)",
        f"- Version-control status: `{pre_registration['status']}` — tracked: "
        f"`{pre_registration['tracked_in_git']}`, study commit: "
        f"`{pre_registration['study_commit'] or MISSING}`, uncommitted local "
        f"modifications: `{pre_registration['uncommitted_changes']}`",
        f"- Repository HEAD at execution: `{pre_registration['repo_head'] or MISSING}`",
        f"- {pre_registration['run_id_sequence_note']}",
        "",
    ]


def render_discovery_report(payload: dict[str, Any], path: Path | None = None) -> str:
    """Render the Discovery Mode report markdown from the structured payload.

    ``payload`` is the exact dict written to ``results/discovery.json``. When
    ``path`` is given the text is also written there (UTF-8).
    """
    biomarker = payload["biomarker"]
    group = payload["group_labels"]
    criteria = payload["candidate_criteria"]
    scan = payload["scan"]
    guardrails = payload["guardrails"]
    permutation = payload["permutation_config"]
    baseline = payload["novelty_baseline"]

    parts: list[str] = [
        f"# {payload['title']}",
        "",
        f"> **{payload['banner']}**",
        "",
        f"**Run:** `{payload['run_id']}` — study `{payload['study_id']}`, "
        f"seed `{payload['seed']}`, mode `{payload['mode']}`.",
        "",
        _NOT_A_FINDING,
        "",
        "## Question",
        "",
        f"> {payload['question']}",
        "",
        "## Biomarker and label instrument",
        "",
        f"- **Biomarker:** {biomarker['name']} "
        f"(cohorts: {group['positive']} vs {group['negative']}).",
        f"- **Nominal biomarker:** {biomarker['nominal_biomarker']}",
        f"- **Mechanistic determinant (NOT measured in this study):** "
        f"{biomarker['mechanistic_determinant']}",
        f"- **Instrument:** {biomarker['instrument_name']} "
        f"(`{biomarker['label_column']}`; excluded values "
        f"{biomarker['excluded_values']}, excluded with counts below).",
        "",
        f"> **{biomarker['substitution_declaration']}**",
        "",
        "## Methods",
        "",
        f"- **Model (ADR-0013):** `score ~ intercept + C({scan['lineage_column']}) + "
        f"biomarker`, biomarker term LAST, fitted by OLS with empirical-Bayes "
        f"moderated t (pinned inmoose port of limma). Effects are the UNSHRUNK "
        f"coefficients in native units with moderated confidence intervals at "
        f"{scan['confidence_level']}.",
        f"- **Lineage source:** {scan['lineage_source']}",
        "- **Multiple testing:** Benjamini-Hochberg is primary (`q_bh`) within each "
        "(arm x biomarker) family; Benjamini-Yekutieli (`q_by`) is reported alongside "
        "as the dependence-robust sensitivity. Families are never pooled across arms.",
        f"- **Family:** {scan['family_definition']}",
        "- **Hit rule (frozen):** BH q below the threshold AND absolute effect at or "
        "above the floor. Significance alone ranks nothing.",
        "",
        "**Frozen guardrails (fixed before execution, never tuned afterwards):**",
        "",
        markdown_table(
            ["stage", "min per cohort arm", "max missing fraction", "q threshold", "effect floor"],
            [
                [
                    "dependency arms",
                    str(guardrails["dependency"]["min_models_per_arm"]),
                    str(guardrails["dependency"]["max_missing_fraction_per_arm"]),
                    str(guardrails["dependency"]["q_threshold"]),
                    str(guardrails["dependency"]["min_abs_effect"]),
                ],
                [
                    "PRISM sensitivity",
                    str(guardrails["prism"]["min_lines_per_arm"]),
                    str(guardrails["prism"]["max_missing_fraction_per_arm"]),
                    str(guardrails["prism"]["q_threshold"]),
                    str(guardrails["prism"]["min_abs_auc_difference"]),
                ],
            ],
        ),
        "",
        f"- **Dependency effect floor rationale:** "
        f"{guardrails['dependency']['effect_floor_rationale']}",
        f"- **PRISM effect floor rationale:** {guardrails['prism']['effect_floor_rationale']}",
        f"- **Permutation calibration:** {permutation['n_iterations']} iterations, "
        f"lineage-preserving {permutation['lineage_preserving']}, moderated calibration "
        f"family {permutation['moderated_calibration_family_size']}. "
        f"{permutation['moderated_calibration_note']}",
        "",
        "**Frozen candidate rule:**",
        "",
        f"- Primary arm: `{criteria['primary_arm']}`; direction: "
        f"`{criteria['direction']}`; support arms: {criteria['support_arms']}.",
        f"- {criteria['support_rule']}",
        f"- Ranking: {payload['ranking']['keys']} {payload['ranking']['note']}",
        "",
        "## Cohort construction",
        "",
        "Label instrument accounting (all counts; exclusions are never hidden):",
        "",
        steps_table(payload["label_steps"]),
        "",
    ]
    for arm_id, cohort in payload["cohorts"].items():
        parts.append(f"**{cohort['display_name']}:**")
        parts.append("")
        parts.append(steps_table(cohort["steps"]))
        parts.append("")
        parts.append(
            f"Final {arm_id} cohort: **{cohort['n_positive']} {group['positive']} vs "
            f"{cohort['n_negative']} {group['negative']}**. Lineage composition "
            f"(the confounder this study adjusts for):"
        )
        parts.append("")
        parts.append(
            markdown_table(
                ["lineage", f"n {group['positive']}", f"n {group['negative']}"],
                [
                    [row["lineage"], str(row["n_positive"]), str(row["n_negative"])]
                    for row in cohort["lineage_composition"]
                ],
            )
        )
        parts.append("")

    parts += ["## Per-arm scans", ""]
    parts.append(
        markdown_table(
            [
                "arm",
                "role",
                "evidence layer",
                "cohort",
                "matrix genes",
                "family",
                "moderated tested (BH/BY denominator)",
                "moderated excluded",
                "moderated hits",
                "naive hits",
                "family results",
                "full naive results",
            ],
            [
                [
                    arm_id,
                    str(arm["role"]),
                    f"`{arm['evidence_layer']}`",
                    f"{arm['n_positive']}/{arm['n_negative']}",
                    str(arm["n_matrix_genes"]),
                    str(arm["n_family"]),
                    str(arm["n_moderated_tested"]),
                    (
                        f"{arm['n_moderated_excluded']} "
                        f"({arm['n_moderated_excluded_by_reason'] or 'none'})"
                    ),
                    str(arm["n_moderated_hits"]),
                    str(arm["n_naive_hits"]),
                    f"`{arm['results_file']}`",
                    f"`{arm['naive_full_results_file']}`",
                ]
                for arm_id, arm in payload["arms"].items()
            ],
        )
    )
    parts.append("")
    parts.append(
        "Read the two result files as a pair, because they answer different "
        "questions. The **family results** file has one row per column of the "
        "pre-registered family, carrying the moderated and naive statistics side "
        "by side plus the moderated model's own exclusion reason where it could "
        "not fit a family column. The **full naive results** file has one row per "
        "column of the score MATRIX, including the columns the coverage guardrails "
        "removed before either statistic ran, each with its exclusion reason. "
        "Together they account for every matrix column; neither does so alone, and "
        "nothing is dropped silently."
    )
    parts.append("")
    parts.append(
        "The `moderated tested` column is the ACTUAL Benjamini-Hochberg and "
        "Benjamini-Yekutieli denominator of that arm — q-values are computed over "
        "the columns the adjusted model fit, never over the whole family. "
        "`moderated excluded` lists the remainder by recorded reason."
    )
    parts.append("")

    parts.extend(_render_delta(payload["moderated_vs_naive"]))
    parts.extend(_render_calibration(payload["permutation_calibration"], list(payload["arms"])))
    if payload.get("prism") is not None:
        parts.extend(_render_prism(payload["prism"]))
    parts.extend(_render_regression_gate(payload["regression_gate"]))

    funnel = payload["candidate_funnel"]
    sensitivity = payload["fdr_sensitivity_summary"]
    failing = sensitivity["candidates_failing_by"]
    parts += [
        "## Candidate hypothesis cards",
        "",
        f"{payload['n_candidates']} candidate(s): {payload['n_candidates_known']} flagged "
        f"KNOWN against the frozen baseline, {payload['n_candidates_unchecked_novel']} "
        f"flagged UNCHECKED-NOVEL.",
        "",
        "**Funnel from primary-arm hits to cards (every hit accounted for):** "
        f"{funnel['n_moderated_hits']} moderated hits in `{funnel['primary_arm']}` -> "
        f"{funnel['n_direction_discordant']} dropped as direction-discordant "
        f"(coefficient positive where the frozen direction is `{funnel['direction']}`) -> "
        f"{funnel['n_direction_concordant']} direction-concordant -> "
        f"{funnel['n_disqualified_by_support_rule']} disqualified by the frozen support "
        f"rule -> {funnel['n_candidates']} candidate(s). "
        + (
            "Direction-discordant genes: "
            + ", ".join(f"`{gene}`" for gene in funnel["direction_discordant_genes"])
            + " (listed in full with their statistics in the negative-evidence section)."
            if funnel["direction_discordant_genes"]
            else "No hit was direction-discordant."
        ),
        "",
        f"**Pre-registered BY sensitivity result:** {sensitivity['n_candidates_failing_by']} "
        f"of {payload['n_candidates']} candidate(s) meet the primary BH FDR but NOT the "
        f"dependence-robust Benjamini-Yekutieli sensitivity at q_by < "
        f"{sensitivity['threshold']}"
        + (
            ": "
            + ", ".join(f"`{row['gene']}` (q_by {format_q(row['q_by'])})" for row in failing)
            + ". They remain candidates under the frozen rule; each card's layer table "
            "flags the result inline."
            if failing
            else " — every candidate also meets BY."
        ),
        "",
        f"**Novelty scope (binding): `{baseline['scope']}`.** {baseline['scope_declaration']}",
        "",
    ]
    if not payload["candidates"]:
        parts.append(
            "No candidate met the frozen criteria. That is a result, reported as such: "
            "the criteria were fixed before execution and are not relaxed to produce a "
            "list."
        )
        parts.append("")
    for index, card in enumerate(payload["candidates"], start=1):
        parts.extend(_render_card(index, card, str(criteria["primary_arm"])))

    negative = payload["negative_evidence"]
    parts += ["## Negative and absent evidence", ""]
    parts.append(
        "Negative evidence is first-class here. Nothing in this section is a "
        "footnote, and an absent evidence layer is never reported as a null result."
    )
    parts.append("")
    parts.append("**Pre-declared absent evidence (declared before execution):**")
    parts.append("")
    parts.extend(f"- {item}" for item in negative["pre_declared_absent"])
    parts.append("")
    disqualified = negative["disqualified_candidates"]
    parts.append(
        f"**Primary-arm hits disqualified by the frozen support rule "
        f"({len(disqualified)}):** measured in a support arm and failing it — reported, "
        f"never dropped."
    )
    parts.append("")
    if disqualified:
        parts.append(
            markdown_table(
                [
                    "gene",
                    "primary coefficient",
                    "primary q_bh",
                    "failed arms",
                    "reason",
                    "drug layer (evaluated anyway)",
                ],
                [
                    [
                        f"`{row['gene']}`",
                        format_number(row["primary"]["coefficient"]),
                        format_q(row["primary"]["q_bh"]),
                        ", ".join(row["failed_arms"]),
                        "; ".join(
                            str(row["support"][arm]["detail"]) for arm in row["failed_arms"]
                        ).replace("|", "/"),
                        (
                            f"{row['drug_layer']['status']} — "
                            f"{str(row['drug_layer']['detail']).replace('|', '/')}"
                            if row.get("drug_layer")
                            else MISSING
                        ),
                    ]
                    for row in disqualified
                ],
            )
        )
        parts.append("")
        parts.append(
            "The drug layer is evaluated for disqualified genes too: a gene the drug "
            "screen DID measure and found non-selective is a measured negative result, "
            "and dropping it with the candidate would hide it."
        )
        parts.append("")
    else:
        parts.append("None.")
        parts.append("")
    discordant = negative["direction_discordant_hits"]
    parts.append(
        f"**Primary-arm hits in the opposite direction ({len(discordant)}):** genes meeting "
        "the frozen q threshold and effect floor with the SIGN opposite to the "
        "pre-registered candidate direction. They are not candidates, and they are "
        "counted and listed rather than filtered away in silence."
    )
    parts.append("")
    if discordant:
        parts.append(
            markdown_table(
                ["gene", "coefficient", "direction", "q_bh", "q_by"],
                [
                    [
                        f"`{row['gene']}`",
                        format_number(row["coefficient"]),
                        str(row["direction"]),
                        format_q(row["q_bh"]),
                        format_q(row["q_by"]),
                    ]
                    for row in discordant
                ],
            )
        )
        parts.append("")
    else:
        parts.append("None.")
        parts.append("")
    if negative["records"]:
        parts.append(
            "**Recorded negative-evidence records (carried onto the cards that cite them):**"
        )
        parts.append("")
        for key, record in negative["records"].items():
            registry = (
                f" Registry ids: {', '.join(record['registry_ids'])}."
                if record.get("registry_ids")
                else ""
            )
            parts.append(
                f"- `{key}` (tier `{record['evidence_tier']}`): {record['description']}"
                f"{registry} Source: {record['source']}"
            )
        parts.append("")
    if negative["literature_conflicts"]:
        parts.append(
            "**Recorded literature conflicts (LANTERN records both sides and picks neither):**"
        )
        parts.append("")
        for key, conflict in negative["literature_conflicts"].items():
            parts.append(f"- `{key}`: {conflict['description']}")
        parts.append("")

    parts += ["## Novelty baseline (the list this scan must not 'discover')", ""]
    parts.append(
        markdown_table(
            ["gene", "aliases", "class", "citations", "note"],
            [
                [
                    f"`{entry['gene']}`",
                    ", ".join(entry["aliases"]) or MISSING,
                    entry["entry_class"],
                    ", ".join(entry["citation_keys"]),
                    str(entry["note"]).replace("|", "/"),
                ]
                for entry in baseline["entries"]
            ],
        )
    )
    parts.append("")

    parts += ["## Limitations", ""]
    parts.extend(f"- {item}" for item in payload["limitations"])
    parts.append("")
    parts.extend(_render_pre_registration(payload["pre_registration"]))

    parts += ["", "## Citations", ""]
    parts.extend(citation_line(key, citation) for key, citation in payload["citations"].items())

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
        "(source_dataset -> imported_artifact -> analysis -> result -> hypothesis)",
        f"- Machine-readable results: `results/discovery.json` "
        f"(schema_version {payload['schema_version']})",
        f"- Software: {software}",
        "",
    ]
    text = "\n".join(parts)
    if path is not None:
        path.write_text(text, encoding="utf-8")
    return text
