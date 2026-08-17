"""Reproduction-study system: study contracts, pipeline stages, verdicts.

A reproduction study is defined by a version-controlled YAML under
``studies/`` (validated by :class:`~lantern.reproduce.config.StudyConfig`),
executed by :func:`~lantern.reproduce.pipeline.run_reproduction` into a
standard immutable LANTERN run, and judged by MECHANICAL verdicts from the
fixed vocabulary (REPRODUCED-DIRECTION, REPRODUCED-MAGNITUDE, ATTENUATED,
DISCORDANT, UNTESTABLE) using pre-declared criteria only. Internal-control
targets — LANTERN's own pre-registered controls, not published claims — use
the parallel DIRECTION-HOLDS/DIRECTION-WEAK/DIRECTION-FAILS/UNTESTABLE
vocabulary (ADR-0012) so REPRODUCED-* stays reserved for published claims.
"""

from lantern.reproduce.config import (
    StudyConfig,
    StudyConfigError,
    load_study,
    study_config_dict,
)
from lantern.reproduce.pipeline import (
    ReproductionError,
    ReproductionSummary,
    run_reproduction,
)
from lantern.reproduce.stages import ConcordanceHaltError, StageError
from lantern.reproduce.verdicts import VerdictResult, evaluate_targets

__all__ = [
    "ConcordanceHaltError",
    "ReproductionError",
    "ReproductionSummary",
    "StageError",
    "StudyConfig",
    "StudyConfigError",
    "VerdictResult",
    "evaluate_targets",
    "load_study",
    "run_reproduction",
    "study_config_dict",
]
