"""Report rendering for LANTERN runs.

Renders ``runs/<run-id>/report.md`` and figures from computed run results.
Reports always separate observed data, computed results, and interpretation;
synthetic inputs carry a mandatory banner and absent evidence layers are
listed explicitly, never hidden. Reproduction reports are rendered from the
same structured payload that is written as ``reproduction.json``.
"""

from lantern.reports.demo import ABSENT_EVIDENCE_LAYERS, render_demo_report
from lantern.reports.discovery import render_discovery_report
from lantern.reports.figures import (
    plot_concordance_scatter,
    plot_effect_vs_significance,
    plot_group_comparison,
    plot_volcano,
)
from lantern.reports.literature import render_literature_check_report
from lantern.reports.markdown import (
    citation_line,
    format_number,
    format_q,
    markdown_table,
    steps_table,
)
from lantern.reports.reproduction import render_reproduction_report

__all__ = [
    "ABSENT_EVIDENCE_LAYERS",
    "citation_line",
    "format_number",
    "format_q",
    "markdown_table",
    "plot_concordance_scatter",
    "plot_effect_vs_significance",
    "plot_group_comparison",
    "plot_volcano",
    "render_demo_report",
    "render_discovery_report",
    "render_literature_check_report",
    "render_reproduction_report",
    "steps_table",
]
