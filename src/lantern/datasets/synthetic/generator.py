"""Deterministic synthetic demo dependency data.

SYNTHETIC TEST DATA - NOT BIOLOGICAL EVIDENCE. Everything produced here is
generated from a seed to exercise LANTERN's run/provenance/analysis/report
infrastructure end-to-end. The planted SYNGENE07 effect exists BY CONSTRUCTION
and supports no biological conclusion whatsoever.

Sign convention (a property of this synthetic set only): a more negative
``dependency_score`` means "more dependent".

The RNG draw order below is normative — do not reorder, or determinism claims
break across implementations:

1. ``mutant_idx = rng.permutation(60)[:24]``
2. ``scores = rng.normal(loc=0.0, scale=0.15, size=(60, 25))``

followed by constant (non-drawn) shifts on mutant rows only.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

SYNTHETIC_LABEL = "SYNTHETIC TEST DATA - NOT BIOLOGICAL EVIDENCE"
DEFAULT_SEED = 20260816

N_CELL_LINES = 60
N_MUTANT = 24
N_GENES = 25

#: Gene carrying the designed (by-construction) effect: mutant lines score ~0.5 lower.
DESIGNED_POSITIVE_GENE = "SYNGENE07"
DESIGNED_SHIFT = -0.5
#: Small constant shifts applied to mutant rows to give the demo non-trivial noise.
NOISE_SHIFTS: dict[str, float] = {"SYNGENE03": 0.08, "SYNGENE12": -0.08, "SYNGENE21": 0.08}

_DESIGNED_COLUMN = 6  # 0-based column of SYNGENE07
_NOISE_COLUMNS: dict[int, float] = {2: 0.08, 11: -0.08, 20: 0.08}


def cell_line_ids() -> list[str]:
    """Return the fixed synthetic cell-line ids ``SYNLINE-001`` … ``SYNLINE-060``."""
    return [f"SYNLINE-{i:03d}" for i in range(1, N_CELL_LINES + 1)]


def gene_names() -> list[str]:
    """Return the fixed synthetic gene names ``SYNGENE01`` … ``SYNGENE25``."""
    return [f"SYNGENE{i:02d}" for i in range(1, N_GENES + 1)]


def generate_demo_dependency(seed: int = DEFAULT_SEED) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Generate the synthetic demo tables, deterministic in ``seed``.

    Returns ``(cell_lines, dependency_scores)``:

    * ``cell_lines`` — columns ``cell_line_id``, ``synmut_a`` (bool, exactly 24
      of 60 True), ``label``.
    * ``dependency_scores`` — long format, columns ``cell_line_id``, ``gene``,
      ``dependency_score`` (float64), ``label``; one row per line x gene pair
      in line-major order.

    Every row's ``label`` and each frame's ``attrs["label"]`` carry the literal
    :data:`SYNTHETIC_LABEL`. The SYNGENE07 shift is planted by construction and
    is not evidence of anything.
    """
    rng = np.random.default_rng(seed)
    mutant_idx = rng.permutation(N_CELL_LINES)[:N_MUTANT]  # draw #1
    scores = rng.normal(loc=0.0, scale=0.15, size=(N_CELL_LINES, N_GENES))  # draw #2
    scores[mutant_idx, _DESIGNED_COLUMN] += DESIGNED_SHIFT
    for column, shift in _NOISE_COLUMNS.items():
        scores[mutant_idx, column] += shift
    # No further RNG use.

    mutant_mask = np.zeros(N_CELL_LINES, dtype=bool)
    mutant_mask[mutant_idx] = True

    lines = cell_line_ids()
    genes = gene_names()

    cell_lines = pd.DataFrame(
        {
            "cell_line_id": lines,
            "synmut_a": mutant_mask,
            "label": SYNTHETIC_LABEL,
        }
    )
    cell_lines.attrs["label"] = SYNTHETIC_LABEL

    dependency = pd.DataFrame(
        {
            "cell_line_id": [line for line in lines for _ in range(N_GENES)],
            "gene": genes * N_CELL_LINES,
            "dependency_score": scores.ravel().astype(np.float64),
            "label": SYNTHETIC_LABEL,
        }
    )
    dependency.attrs["label"] = SYNTHETIC_LABEL

    return cell_lines, dependency
