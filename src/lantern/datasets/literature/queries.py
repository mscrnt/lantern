"""Pre-registered Europe PMC query families for the literature corpus (v1).

The groundwork dossier (``docs/research/0006-literature-subsystem-groundwork.md``
§3.2) pre-registered four query families with hit counts measured 2026-08-17:
CORE 2,166 / DRUG 5,719 / TUMOR 14,112 / per-candidate novelty probes. The
dossier did **not** preserve its literal query strings, so the strings below
are LANTERN's frozen v1 reconstruction of the dossier's concepts; the
dossier's measured counts are carried as the drift baseline, and the count a
real ingest observes is recorded next to them — drift is a finding, never
silently reconciled (ADR-0015).

Three families are ingested:

* ``core`` — (MSI terms) AND (dependency terms), ingested in full.
* ``drug-baseline`` — (MSI terms) AND (drug/compound terms) AND (0003 §5.6
  baseline genes + aliases). The dossier's DRUG family (5,719 unrestricted)
  is ingested only where it intersects the frozen novelty-baseline genes.
* ``seed-supplement`` — the three dossier-verified seed sources (0003 §5.7)
  that the CORE walk did **not** return, fetched by explicit identifier so the
  M-L3 seed card set never depends on the CORE query's recall.

The TUMOR family (14,112) is pre-flagged "too loose to ingest as written" and
is deliberately absent. Novelty probes are run per candidate at scan time
(M-L4), not stored as a corpus.

Every canned query carries the dossier §3.6 trap guards: a non-zero hit-count
assertion plus a known-positive control (an unknown field name silently
returns 0 hits, so an empty corpus must fail loudly, never look like a valid
negative).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

#: Novelty-baseline genes + aliases, verbatim from the frozen study contract
#: ``studies/msi-high-discovery-001.yaml`` (novelty_baseline.entries), which
#: reproduces dossier 0003 §5.6 and the WRN axis of §5.3-§5.5.
BASELINE_GENES: Final[tuple[str, ...]] = (
    "WRN",
    "RPL22L1",
    "RPL22",
    "PELO",
    "HBS1L",
    "TTC37",
    "SKIC3",
    "DHX9",
    "SMARCAL1",
    "MRE11",
    "RAD50",
    "NBN",
    "NBS1",
    "ATM",
    "PPM1D",
    "WIP1",
    "MUS81",
    "ERCC1",
    "ERCC4",
    "XPF",
    "LIG3",
)

_MSI_BLOCK: Final = (
    '("microsatellite instability" OR "microsatellite unstable" OR "MSI-H" OR '
    '"MSI-high" OR "mismatch repair deficient" OR "mismatch repair-deficient" OR "dMMR")'
)

_DEPENDENCY_BLOCK: Final = (
    '("synthetic lethal" OR "synthetic lethality" OR "CRISPR screen" OR '
    '"CRISPR-Cas9 screen" OR "genome-wide CRISPR" OR "gene dependency" OR '
    '"genetic dependency" OR "gene essentiality" OR "essential gene" OR '
    '"dependency screen" OR "RNAi screen" OR "shRNA screen" OR '
    '"genetic vulnerability" OR "selective vulnerability")'
)

_DRUG_BLOCK: Final = (
    '("drug sensitivity" OR "drug screen" OR "drug screening" OR '
    '"drug repurposing" OR "small-molecule inhibitor" OR '
    '"small molecule inhibitor" OR "pharmacological inhibition")'
)

_GENE_BLOCK: Final = "(" + " OR ".join(f'"{gene}"' for gene in BASELINE_GENES) + ")"


@dataclass(frozen=True)
class QueryFamily:
    """One pre-registered, frozen corpus query with its trap guards.

    ``dossier_reference_hits`` is the dossier's 2026-08-17 measurement for the
    corresponding family (the drift baseline), or ``None`` when the dossier
    published no number for this exact restriction. ``known_positive`` is a
    ``(source, ext_id)`` pair that MUST appear in the fetched ID set — the
    dossier's defense against the silent-zero field-name trap.
    """

    family: str
    query: str
    synonym: bool
    description: str
    dossier_reference_hits: int | None
    dossier_reference_note: str
    known_positive_source: str
    known_positive_ext_id: str
    fetch_full_text: bool


CORE_FAMILY: Final = QueryFamily(
    family="core",
    query=f"{_MSI_BLOCK} AND {_DEPENDENCY_BLOCK}",
    synonym=False,
    description=(
        "CORE corpus: MSI/dMMR terms AND genetic-dependency terms, full-text "
        "indexed search. Ingested in full; metadata plus OA full text where "
        "retrievable (OPEN_ACCESS predicate + fullTextXML probe)."
    ),
    dossier_reference_hits=2166,
    dossier_reference_note=(
        "Dossier 0006 §3.2 measured 2,166 (MED 2,084 / PMC 57 / PPR 23 / PAT 2) "
        "on 2026-08-17 for its CORE query. The dossier did not preserve the "
        "literal query string; this is LANTERN's frozen v1 reconstruction of "
        "the same concept, so observed counts are expected to differ. Drift is "
        "recorded, not reconciled."
    ),
    known_positive_source="MED",
    known_positive_ext_id="30971823",  # Chan 2019, PMID 30971823 — WRN/MSI flagship
    fetch_full_text=True,
)

DRUG_BASELINE_FAMILY: Final = QueryFamily(
    family="drug-baseline",
    query=f"{_MSI_BLOCK} AND {_DRUG_BLOCK} AND {_GENE_BLOCK}",
    synonym=False,
    description=(
        "DRUG layer restricted to the 0003 §5.6 novelty-baseline genes and "
        "aliases: MSI/dMMR terms AND drug/compound terms AND baseline gene "
        "symbols. Linked set, never merged into CORE; metadata only (no "
        "full-text pass) in v1."
    ),
    dossier_reference_hits=None,
    dossier_reference_note=(
        "Dossier 0006 §3.2 measured 5,719 for the UNRESTRICTED drug family on "
        "2026-08-17 and directed ingestion to be restricted to records "
        "intersecting the 0003 §5.6 baseline genes; it published no count for "
        "the restricted intersection, so there is no drift baseline for this "
        "family. The unrestricted count is probed and recorded alongside."
    ),
    known_positive_source="MED",
    # Castro 2025 (PMID 39589774): "A Potent, Selective, Small-Molecule
    # Inhibitor of DHX9 Abrogates Proliferation of Microsatellite Instable
    # Cancers with Deficient Mismatch Repair" — verified in dossier 0003 §7.
    known_positive_ext_id="39589774",
    fetch_full_text=False,
)

#: Unrestricted DRUG family query (probe-only: its hitCount is recorded as
#: the drift reference against the dossier's 5,719; it is never ingested).
DRUG_UNRESTRICTED_QUERY: Final = f"{_MSI_BLOCK} AND {_DRUG_BLOCK}"

#: Seed sources named by dossier 0003 §5.7 that the 2026-08-17-1 CORE walk did
#: NOT return (measured against ``sources.parquet`` of that release: the three
#: ids below were absent). They are fetched by explicit identifier so the M-L3
#: seed card set rests on the dossier's own source list rather than on the CORE
#: query's recall. The canonical list of what each id is lives in
#: :mod:`lantern.literature.seed`; ``tests/test_literature_seed.py`` asserts the
#: two agree, so neither can drift silently.
SEED_SUPPLEMENT_IDS: Final[tuple[tuple[str, str], ...]] = (
    ("MED", "38658751"),  # Baltgalvis 2024, VVD-133214 covalent WRN inhibitor
    ("MED", "41656870"),  # Fowler 2026, on-target WRN inhibitor resistance
    ("MED", "41005533"),  # Osborne-Frazier 2026, RPL22 loss in MLH1-deficient EC
)

_SEED_ID_BLOCK: Final = (
    "(" + " OR ".join(f'EXT_ID:"{ext_id}"' for _source, ext_id in SEED_SUPPLEMENT_IDS) + ")"
)

SEED_SUPPLEMENT_FAMILY: Final = QueryFamily(
    family="seed-supplement",
    query=f'{_SEED_ID_BLOCK} AND SRC:"MED"',
    synonym=False,
    description=(
        "Seed-set supplement: the dossier 0003 §5.7 sources absent from the "
        "CORE snapshot, fetched by explicit Europe PMC identifier with the same "
        "verbatim custody as every other family. Metadata plus OA full text "
        "where retrievable; never a corpus in its own right."
    ),
    dossier_reference_hits=len(SEED_SUPPLEMENT_IDS),
    dossier_reference_note=(
        "The reference count is the length of the frozen id list itself, not a "
        "dossier measurement: this family asks for exactly these records. A hit "
        "count below it means Europe PMC no longer returns one of the dossier's "
        "own sources, which is a finding to record, never to reconcile away."
    ),
    known_positive_source="MED",
    known_positive_ext_id="38658751",  # Baltgalvis 2024 — must be in the id set
    fetch_full_text=True,
)

#: The ingestable families, keyed by dataset id suffix.
QUERY_FAMILIES: Final[dict[str, QueryFamily]] = {
    family.family: family for family in (CORE_FAMILY, DRUG_BASELINE_FAMILY, SEED_SUPPLEMENT_FAMILY)
}
