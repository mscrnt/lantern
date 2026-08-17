"""Discovery Mode: systematic biomarker-selective candidate generation.

A discovery study is defined by a version-controlled YAML under ``studies/``
(validated by :class:`~lantern.discover.config.DiscoveryConfig`) and executed
by :func:`~lantern.discover.pipeline.run_discovery` into a standard immutable
LANTERN run. Its output is a set of hypothesis cards
(:class:`~lantern.discover.cards.HypothesisCard`) following the CLAUDE.md
research-result model, each showing which evidence layers are PRESENT and
which are ABSENT, ranked by a COUNT of the present INDEPENDENT layers (the
robustness annotation is displayed and never counted).

Discovery Mode has no verdicts. It never asserts novelty (v1 checks only the
frozen dossier baseline, so a non-matching candidate is ``UNCHECKED-NOVEL``,
which means unchecked), and it never asserts a treatment. The proper reading of
any output here is: *a computationally supported candidate that may warrant
experimental investigation.*
"""

from lantern.discover.cards import (
    COUNTED_LAYERS,
    EVIDENCE_LAYERS,
    EvidenceLayerResult,
    HypothesisCard,
    build_card,
    rank_cards,
)
from lantern.discover.config import (
    NOVELTY_SCOPE,
    DiscoveryConfig,
    DiscoveryConfigError,
    discovery_config_dict,
    load_discovery_study,
)
from lantern.discover.pipeline import (
    DISCOVERY_BANNER,
    DiscoveryError,
    DiscoverySummary,
    run_discovery,
)
from lantern.discover.stages import DiscoveryStageError

__all__ = [
    "COUNTED_LAYERS",
    "DISCOVERY_BANNER",
    "EVIDENCE_LAYERS",
    "NOVELTY_SCOPE",
    "DiscoveryConfig",
    "DiscoveryConfigError",
    "DiscoveryError",
    "DiscoveryStageError",
    "DiscoverySummary",
    "EvidenceLayerResult",
    "HypothesisCard",
    "build_card",
    "discovery_config_dict",
    "load_discovery_study",
    "rank_cards",
    "run_discovery",
]
