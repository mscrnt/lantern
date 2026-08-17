"""Dependency-analysis pipelines.

Currently implements the synthetic demo differential-dependency pipeline
(SYNTHETIC TEST DATA - NOT BIOLOGICAL EVIDENCE); real DepMap-based dependency
analysis lands with Milestone 2.
"""

from lantern.analysis.dependency.demo import DemoConfig, DemoRunSummary, run_demo

__all__ = ["DemoConfig", "DemoRunSummary", "run_demo"]
