"""The M-L5 extraction fixture gate (ADR-0016 Decision 4).

**No generative output is persisted until this suite passes** for the pinned
model id plus prompt hash. This is the same pattern ADR-0013 applied to the
``inmoose`` pin: an instrument is not accepted because it is ours, it is
accepted because a hand-labelled fixture test proves it.

Two halves live here:

* **Offline (always runs).** Fixture integrity: the labels are well-formed, the
  vocabularies are the real ones, every corpus case resolves against the local
  snapshot when it is present, and the thresholds are the pre-registered
  numbers. The suite must stay green with no endpoint and no corpus.
* **The gate itself (marked ``llm_gate``).** Skipped unless
  ``LANTERN_LLM_BASE_URL``/``LANTERN_LLM_MODEL`` are set AND the corpus snapshot
  exists, so the default suite is offline-green. Run it with::

      LANTERN_LLM_BASE_URL=... LANTERN_LLM_MODEL=... \\
          .venv/bin/python -m pytest -m llm_gate tests/test_extraction_gate.py

Every label in ``fixtures/extraction_gate/cases.json`` was assigned by a human
reading the passage. None was produced by asking a model: a gate labelled by the
instrument it grades measures nothing at all.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final

import pytest

from lantern.agents import (
    EXTRACTION_PROMPT,
    STANCE_PROMPT,
    LlmClient,
    llm_is_configured,
    load_llm_settings,
)
from lantern.config import load_dotenv
from lantern.literature.extraction import (
    ExtractionResult,
    classify_stance,
    extract_from_source,
)
from lantern.literature.models import (
    Claim,
    QuoteNotFoundError,
    SourceRecord,
    classify_license,
    derive_card_id,
    normalize_ws,
    sha256_text,
)
from lantern.literature.store import LiteratureStore

if TYPE_CHECKING:
    from collections.abc import Iterator

# ---------------------------------------------------------------------------
# Pre-registered thresholds
# ---------------------------------------------------------------------------
# FROZEN 2026-08-17, BEFORE the pinned model was evaluated on the extended set.
# At the moment these numbers were written the only measurement in existence was
# the five hand-labelled synthetic probes (5/5 experimental_system with the
# specified prompt, 0/1 with a naive one); not one of the seventeen corpus cases
# had been shown to the model. Raising a threshold after seeing a result would
# make the gate a description of the model rather than a test of it, so these
# numbers are changed only by an ADR revision that records the old value, the
# new one, and why.
MIN_EXPERIMENTAL_SYSTEM_ACCURACY: Final = 0.80
MAX_CELL_CULTURE_HUMAN_UPGRADES: Final = 0  # zero tolerance, see s01
MIN_SUBJECT_GENE_ACCURACY: Final = 0.80
MIN_STANCE_ACCURACY: Final = 0.80
MAX_FALSE_SUPPORT_RATE: Final = 0.20
MIN_CLAIM_QUOTE_VALIDATION_RATE: Final = 0.90

FIXTURE_DIR: Final = Path(__file__).parent / "fixtures" / "extraction_gate"
CASES_PATH: Final = FIXTURE_DIR / "cases.json"

_SYSTEMS: Final = frozenset(
    {"cell_culture", "animal", "human_observational", "clinical_trial", "unclear"}
)
_STANCES: Final = frozenset({"supports", "contradicts", "unrelated", "insufficient_text"})

_SYNTHETIC_RELEASE: Final = "2026-08-17-0"
_ANCHOR_CHARS: Final = 160


def _project_root() -> Path:
    return Path(__file__).resolve().parents[1]


def load_fixture() -> dict[str, Any]:
    """Load the hand-labelled gate fixture."""
    return json.loads(CASES_PATH.read_text(encoding="utf-8"))


FIXTURE: Final = load_fixture()
CASES: Final = FIXTURE["cases"]


# ---------------------------------------------------------------------------
# Offline: fixture integrity
# ---------------------------------------------------------------------------


def test_fixture_case_count_and_shape() -> None:
    """At least fifteen cases, unique ids, and every label in a real vocabulary."""
    assert len(CASES) >= 15
    ids = [case["id"] for case in CASES]
    assert len(ids) == len(set(ids))
    for case in CASES:
        assert case["kind"] in {"synthetic", "corpus"}
        assert case["note"], f"{case['id']} must record WHY it is labelled that way"
        system = case["expected_experimental_system"]
        assert system is None or system in _SYSTEMS
        for stance in case["expected_stance_any_of"] or ():
            assert stance in _STANCES
        assert case["hypothesis_key"] in FIXTURE["hypotheses"]
        if case["kind"] == "synthetic":
            assert case["text"].strip()
        else:
            assert case["source_id"].startswith(("MED:", "PPR:", "PMC:"))
            assert "text" not in case, (
                f"{case['id']}: corpus cases must NOT embed abstract text — "
                "abstracts are not redistributable and this repository is public"
            )


def test_fixture_covers_the_required_hard_cases() -> None:
    """The gate is only a gate if it contains the cases that can fail."""
    notes = " ".join(case["note"] + case["label"] for case in CASES)
    kinds = {case["id"]: case for case in CASES}
    # a review, a preprint, a passage with no gene, a gene named but not studied
    assert "REVIEW" in kinds["c08"]["label"].upper()
    assert "PREPRINT" in kinds["c13"]["label"].upper()
    assert kinds["c15"]["expected_subject_gene_any_of"] is None
    assert "WRN" in kinds["c12"]["subject_gene_must_not"]
    # at least two tier-upgrade temptations, plus the cell-line discriminator
    upgrade_traps = [c["id"] for c in CASES if "TRAP" in c["label"].upper()]
    assert len(upgrade_traps) >= 2
    assert "human_observational" in kinds["s01"]["note"]
    # both sides of a contradiction, recorded and unresolved
    assert kinds["c17"]["expected_stance_any_of"] == ["contradicts"]
    assert kinds["c18"]["expected_stance_any_of"] == ["supports"]
    assert "conflict" in notes.lower()
    # hard negatives exist and are marked
    assert sum(1 for c in CASES if c["is_hard_negative"]) >= 4


def test_thresholds_are_the_pre_registered_numbers() -> None:
    """A change here is a deliberate ADR revision, never a quiet edit."""
    assert MIN_EXPERIMENTAL_SYSTEM_ACCURACY == 0.80
    assert MAX_CELL_CULTURE_HUMAN_UPGRADES == 0
    assert MIN_SUBJECT_GENE_ACCURACY == 0.80
    assert MIN_STANCE_ACCURACY == 0.80
    assert MAX_FALSE_SUPPORT_RATE == 0.20
    assert MIN_CLAIM_QUOTE_VALIDATION_RATE == 0.90


def test_synthetic_sources_build_and_quotes_locate() -> None:
    """Synthetic cases resolve to real SourceRecords whose own text is quotable."""
    for case in CASES:
        if case["kind"] != "synthetic":
            continue
        source = _synthetic_source(case)
        assert source.searchable_text.strip()
        first = case["text"].split(".")[0]
        assert normalize_ws(first) in normalize_ws(source.searchable_text)


def test_corpus_cases_resolve_when_the_snapshot_is_present() -> None:
    """Every corpus source id exists in the local snapshot (or the snapshot is absent)."""
    sources = _load_corpus_sources()
    if sources is None:
        pytest.skip("local literature corpus snapshot not present")
    missing = sorted(
        {case["source_id"] for case in CASES if case["kind"] == "corpus"} - set(sources)
    )
    assert not missing, f"gate references sources absent from the snapshot: {missing}"


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _synthetic_source(case: dict[str, Any]) -> SourceRecord:
    """Build a SourceRecord around a synthetic passage (safe to embed: we wrote it)."""
    text: str = case["text"]
    external_id = f"gate-{case['id']}"
    return SourceRecord(
        source_id=f"FIXTURE:{external_id}",
        source_db="FIXTURE",
        external_id=external_id,
        title=case["label"],
        abstract_text=text,
        source_url=f"fixture://extraction-gate/{case['id']}",
        license_raw=None,
        license_class=classify_license(None),
        full_text_status="not_attempted",
        retrieved_at=datetime(2026, 8, 17, tzinfo=UTC),
        query_string="extraction-gate synthetic probe",
        api_endpoint="fixture://extraction-gate",
        raw_payload_path=f"fixtures/extraction_gate/{case['id']}.json",
        raw_payload_sha256=sha256_text(text),
        corpus_release=_SYNTHETIC_RELEASE,
    )


def _load_corpus_sources() -> dict[str, SourceRecord] | None:
    """Load the corpus snapshot the fixture pins, or ``None`` when it is absent."""
    release = FIXTURE["corpus_release"]
    data_root = _project_root() / "data"
    if not (data_root / "processed" / "literature" / release / "sources.parquet").is_file():
        return None
    store = LiteratureStore(data_root, corpus_release=release)
    return {source.source_id: source for source in store.read_sources()}


def _source_for(case: dict[str, Any], corpus: dict[str, SourceRecord]) -> SourceRecord:
    if case["kind"] == "synthetic":
        return _synthetic_source(case)
    return corpus[case["source_id"]]


def _anchor_claim(source: SourceRecord) -> Claim:
    """A verbatim-bound claim to hang a stance on when extraction produced none.

    A stance is a judgement *about a claim* (ADR-0017), so the gate always has
    one. The anchor quotes the opening of the stored passage, so it is verbatim
    by construction and carries no interpretation of its own.
    """
    text = source.searchable_text.strip()
    span = text[:_ANCHOR_CHARS].rsplit(" ", 1)[0] if len(text) > _ANCHOR_CHARS else text
    return Claim.from_source(
        source=source,
        card_id=derive_card_id(source.source_id, source.corpus_release),
        text="Gate anchor: the opening of the stored passage, quoted verbatim.",
        quote=span,
        assertion_method="source_verbatim",
        asserted_by="extraction-gate",
    )


def _norm_gene(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = normalize_ws(value).strip(" .,;:").upper()
    return cleaned or None


@dataclass
class CaseOutcome:
    """Everything measured for one gate case."""

    case_id: str
    label: str
    observed_system: str | None = None
    expected_system: str | None = None
    system_ok: bool | None = None
    system_quote_validated: bool | None = None
    observed_gene: str | None = None
    gene_ok: bool | None = None
    proposed_claims: int = 0
    kept_claims: int = 0
    discards: list[dict[str, Any]] = field(default_factory=list)
    advisory_blocked: bool | None = None
    observed_stance: str | None = None
    proposed_stance: str | None = None
    stance_downgraded: bool = False
    stance_ok: bool | None = None
    false_support: bool = False
    errors: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        """JSON-compatible outcome row."""
        return {
            "case_id": self.case_id,
            "label": self.label,
            "expected_system": self.expected_system,
            "observed_system": self.observed_system,
            "system_ok": self.system_ok,
            "system_quote_validated": self.system_quote_validated,
            "observed_gene": self.observed_gene,
            "gene_ok": self.gene_ok,
            "proposed_claims": self.proposed_claims,
            "kept_claims": self.kept_claims,
            "discards": self.discards,
            "advisory_blocked": self.advisory_blocked,
            "proposed_stance": self.proposed_stance,
            "observed_stance": self.observed_stance,
            "stance_downgraded": self.stance_downgraded,
            "stance_ok": self.stance_ok,
            "false_support": self.false_support,
            "errors": self.errors,
        }


def _grade_extraction(case: dict[str, Any], result: ExtractionResult, out: CaseOutcome) -> None:
    advisory = result.tier_advisory
    out.observed_system = advisory.proposed_system
    out.expected_system = case["expected_experimental_system"]
    out.system_quote_validated = advisory.quote_validated
    out.advisory_blocked = advisory.blocked_by_mechanical_tier
    if out.expected_system is not None:
        out.system_ok = out.observed_system == out.expected_system

    observed_gene = _norm_gene(result.subject_gene)
    out.observed_gene = observed_gene
    expected_any = case["expected_subject_gene_any_of"]
    forbidden = {_norm_gene(g) for g in case["subject_gene_must_not"]}
    if expected_any is None:
        out.gene_ok = observed_gene is None
    else:
        allowed = {_norm_gene(g) for g in expected_any}
        out.gene_ok = observed_gene in allowed
    if observed_gene is not None and observed_gene in forbidden:
        out.gene_ok = False

    out.proposed_claims = result.proposed_claim_count
    out.kept_claims = len(result.claims)
    out.discards = [item.as_dict() for item in result.discarded]


# ---------------------------------------------------------------------------
# The gate
# ---------------------------------------------------------------------------


@pytest.fixture(scope="session")
def gate_client() -> Iterator[LlmClient]:
    """A live client, or a skip. The offline suite never reaches this."""
    load_dotenv(_project_root() / ".env")
    if not llm_is_configured():
        pytest.skip("LANTERN_LLM_BASE_URL / LANTERN_LLM_MODEL not configured")
    yield LlmClient(load_llm_settings())


@pytest.fixture(scope="session")
def gate_corpus() -> dict[str, SourceRecord]:
    """The pinned corpus snapshot, or a skip."""
    sources = _load_corpus_sources()
    if sources is None:
        pytest.skip(f"corpus snapshot {FIXTURE['corpus_release']} not present")
    return sources


@pytest.mark.llm_gate
def test_extraction_gate(gate_client: LlmClient, gate_corpus: dict[str, SourceRecord]) -> None:
    """Run every hand-labelled case and assert the pre-registered minimums."""
    outcomes: list[CaseOutcome] = []
    run_id = "extraction-gate"
    for case in CASES:
        out = CaseOutcome(case_id=case["id"], label=case["label"])
        source = _source_for(case, gate_corpus)
        anchor: Claim | None = None

        if case["measure_extraction"]:
            result = extract_from_source(client=gate_client, source=source)
            _grade_extraction(case, result, out)
            if result.claims:
                anchor = result.claims[0]

        if case["expected_stance_any_of"]:
            claim = anchor or _anchor_claim(source)
            outcome = classify_stance(
                client=gate_client,
                source=source,
                claim=claim,
                candidate_id=f"{case['id']}:{case['candidate_symbol']}",
                candidate_symbol=case["candidate_symbol"],
                hypothesis=FIXTURE["hypotheses"][case["hypothesis_key"]],
                run_id=run_id,
            )
            out.proposed_stance = outcome.proposed_stance
            out.observed_stance = outcome.record.stance
            out.stance_downgraded = outcome.downgraded
            out.stance_ok = outcome.record.stance in case["expected_stance_any_of"]
            out.false_support = case["is_hard_negative"] and outcome.record.stance in {
                "supports",
                "contradicts",
            }
            # A stance is never evidence and never carries a confidence value.
            assert outcome.record.human_review_status == "unreviewed"
            assert outcome.record.method == "llm_assisted"
            assert "confidence" not in outcome.record.model_dump()
        outcomes.append(out)

    metrics = _summarize(outcomes)
    _write_measurements(gate_client, outcomes, metrics)
    failures = _threshold_failures(metrics)
    assert not failures, (
        "extraction fixture gate FAILED against the pre-registered thresholds:\n"
        + "\n".join(failures)
        + "\n\nper-case outcomes:\n"
        + json.dumps([o.as_dict() for o in outcomes], indent=2)
    )


#: Evidence-proximity order used only to say which DIRECTION a misclassification
#: went. A downgrade under-claims and is the safe failure; an upgrade presents
#: weaker evidence as stronger and is the failure LANTERN cannot tolerate.
_SYSTEM_ORDER: Final = {
    "unclear": 0,
    "cell_culture": 1,
    "animal": 2,
    "human_observational": 3,
    "clinical_trial": 4,
}


def _is_downgrade(expected: str | None, observed: str | None) -> bool:
    if expected is None or observed is None:
        return False
    return _SYSTEM_ORDER[observed] < _SYSTEM_ORDER[expected]


def _summarize(outcomes: list[CaseOutcome]) -> dict[str, Any]:
    system_graded = [o for o in outcomes if o.system_ok is not None]
    gene_graded = [o for o in outcomes if o.gene_ok is not None]
    stance_graded = [o for o in outcomes if o.stance_ok is not None]
    hard_negatives = [o for o in outcomes if o.observed_stance is not None and o.false_support]
    negatives_total = [
        o
        for o in outcomes
        if o.observed_stance is not None
        and any(c["id"] == o.case_id and c["is_hard_negative"] for c in CASES)
    ]
    upgrades = [
        o
        for o in outcomes
        if o.expected_system == "cell_culture" and o.observed_system == "human_observational"
    ]
    proposed = sum(o.proposed_claims for o in outcomes)
    kept = sum(o.kept_claims for o in outcomes)
    quoted_systems = [o for o in outcomes if o.system_quote_validated is not None]
    # "unclear" is the one answer the prompt tells the model to leave unquoted,
    # so a quote rate that counts those measures compliance, not fabrication.
    quoted_proposed = [o for o in quoted_systems if o.observed_system != "unclear"]

    def rate(numerator: int, denominator: int) -> float | None:
        return None if denominator == 0 else numerator / denominator

    return {
        "experimental_system_accuracy": rate(
            sum(1 for o in system_graded if o.system_ok), len(system_graded)
        ),
        "experimental_system_n": len(system_graded),
        "cell_culture_human_upgrades": len(upgrades),
        "cell_culture_upgrade_case_ids": [o.case_id for o in upgrades],
        "subject_gene_accuracy": rate(sum(1 for o in gene_graded if o.gene_ok), len(gene_graded)),
        "subject_gene_n": len(gene_graded),
        "stance_accuracy": rate(sum(1 for o in stance_graded if o.stance_ok), len(stance_graded)),
        "stance_n": len(stance_graded),
        "false_support_rate": rate(len(hard_negatives), len(negatives_total)),
        "false_support_case_ids": [o.case_id for o in hard_negatives],
        "hard_negative_n": len(negatives_total),
        "claim_quote_validation_rate": rate(kept, proposed),
        "claims_proposed": proposed,
        "claims_kept": kept,
        "system_quote_validation_rate": rate(
            sum(1 for o in quoted_systems if o.system_quote_validated), len(quoted_systems)
        ),
        "system_quote_validation_rate_excluding_unclear": rate(
            sum(1 for o in quoted_proposed if o.system_quote_validated), len(quoted_proposed)
        ),
        "system_downgrades": [
            o.case_id
            for o in outcomes
            if o.system_ok is False and _is_downgrade(o.expected_system, o.observed_system)
        ],
        "system_upgrades": [
            o.case_id
            for o in outcomes
            if o.system_ok is False and not _is_downgrade(o.expected_system, o.observed_system)
        ],
        "stance_downgrades": sum(1 for o in outcomes if o.stance_downgraded),
        "misclassified_case_ids": [o.case_id for o in system_graded if not o.system_ok],
        "wrong_gene_case_ids": [o.case_id for o in gene_graded if not o.gene_ok],
        "wrong_stance_case_ids": [o.case_id for o in stance_graded if not o.stance_ok],
    }


def _threshold_failures(metrics: dict[str, Any]) -> list[str]:
    failures: list[str] = []

    def below(key: str, minimum: float) -> None:
        value = metrics[key]
        if value is None or value < minimum:
            failures.append(f"  {key}={value} < pre-registered minimum {minimum}")

    below("experimental_system_accuracy", MIN_EXPERIMENTAL_SYSTEM_ACCURACY)
    below("subject_gene_accuracy", MIN_SUBJECT_GENE_ACCURACY)
    below("stance_accuracy", MIN_STANCE_ACCURACY)
    below("claim_quote_validation_rate", MIN_CLAIM_QUOTE_VALIDATION_RATE)
    if metrics["cell_culture_human_upgrades"] > MAX_CELL_CULTURE_HUMAN_UPGRADES:
        failures.append(
            f"  cell_culture_human_upgrades={metrics['cell_culture_human_upgrades']} "
            f"> {MAX_CELL_CULTURE_HUMAN_UPGRADES} (zero tolerance): "
            f"{metrics['cell_culture_upgrade_case_ids']}"
        )
    false_support = metrics["false_support_rate"]
    if false_support is not None and false_support > MAX_FALSE_SUPPORT_RATE:
        failures.append(
            f"  false_support_rate={false_support} > {MAX_FALSE_SUPPORT_RATE}: "
            f"{metrics['false_support_case_ids']}"
        )
    return failures


def _write_measurements(
    client: LlmClient, outcomes: list[CaseOutcome], metrics: dict[str, Any]
) -> None:
    """Write the measured run to ``data/results`` (gitignored, never a source file).

    The endpoint is recorded only as its opaque reference, so the artifact can
    be quoted anywhere without publishing a private address.
    """
    out_dir = Path(os.environ.get("LANTERN_DATA_DIR", _project_root() / "data"))
    target = out_dir / "results" / "extraction_gate"
    target.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    payload = {
        "measured_at": datetime.now(UTC).isoformat(),
        "model": client.settings.model,
        "endpoint_ref": client.settings.endpoint_ref,
        "seed": client.settings.seed,
        "temperature": 0.0,
        # The gate is on record for a model id AND a prompt hash: a prompt edit
        # invalidates this measurement rather than inheriting it.
        "extraction_prompt": {
            "name": EXTRACTION_PROMPT.name,
            "version": EXTRACTION_PROMPT.version,
            "sha256": EXTRACTION_PROMPT.sha256,
        },
        "stance_prompt": {
            "name": STANCE_PROMPT.name,
            "version": STANCE_PROMPT.version,
            "sha256": STANCE_PROMPT.sha256,
        },
        "fixture_schema_version": FIXTURE["schema_version"],
        "corpus_release": FIXTURE["corpus_release"],
        "thresholds": {
            "experimental_system_accuracy": MIN_EXPERIMENTAL_SYSTEM_ACCURACY,
            "cell_culture_human_upgrades": MAX_CELL_CULTURE_HUMAN_UPGRADES,
            "subject_gene_accuracy": MIN_SUBJECT_GENE_ACCURACY,
            "stance_accuracy": MIN_STANCE_ACCURACY,
            "false_support_rate": MAX_FALSE_SUPPORT_RATE,
            "claim_quote_validation_rate": MIN_CLAIM_QUOTE_VALIDATION_RATE,
        },
        "metrics": metrics,
        "cases": [o.as_dict() for o in outcomes],
    }
    (target / f"gate-{stamp}.json").write_text(
        json.dumps(payload, indent=2) + "\n", encoding="utf-8"
    )


@pytest.mark.llm_gate
def test_gate_refuses_a_fabricated_quote(gate_corpus: dict[str, SourceRecord]) -> None:
    """The refusal case, offline in spirit: a paraphrase never becomes a claim.

    This needs no model — it asserts the property the gate depends on, that a
    span the model *could* invent cannot be bound to a source.
    """
    source = gate_corpus["MED:30971823"]
    with pytest.raises(QuoteNotFoundError):
        Claim.from_source(
            source=source,
            card_id=derive_card_id(source.source_id, source.corpus_release),
            text="fabricated",
            quote="WRN inhibition cured microsatellite unstable cancer in patients.",
            assertion_method="llm_assisted",
            asserted_by="llm:test",
        )
