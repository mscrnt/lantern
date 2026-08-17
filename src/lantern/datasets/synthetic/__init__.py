"""Synthetic demo dataset adapter.

SYNTHETIC TEST DATA - NOT BIOLOGICAL EVIDENCE. Deterministic, offline, seeded
generator used to exercise runs/provenance/analysis/reports end-to-end. Its
designed effect exists by construction and supports no biological conclusion.
"""

from lantern.datasets.synthetic.adapter import SyntheticAdapter
from lantern.datasets.synthetic.generator import (
    DEFAULT_SEED,
    DESIGNED_POSITIVE_GENE,
    DESIGNED_SHIFT,
    N_CELL_LINES,
    N_GENES,
    N_MUTANT,
    NOISE_SHIFTS,
    SYNTHETIC_LABEL,
    generate_demo_dependency,
)

__all__ = [
    "DEFAULT_SEED",
    "DESIGNED_POSITIVE_GENE",
    "DESIGNED_SHIFT",
    "NOISE_SHIFTS",
    "N_CELL_LINES",
    "N_GENES",
    "N_MUTANT",
    "SYNTHETIC_LABEL",
    "SyntheticAdapter",
    "generate_demo_dependency",
]
