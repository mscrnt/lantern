"""GDC/TCGA adapter — documented stub (planned: Milestone 6)."""

from __future__ import annotations

from lantern.datasets.base import AdapterMetadata, StubDatasetAdapter
from lantern.datasets.registry import register_adapter


@register_adapter
class GdcAdapter(StubDatasetAdapter):
    """Documented stub for the NCI Genomic Data Commons (https://gdc.cancer.gov).

    Planned use: tumor mutation data, gene expression, cancer subtype
    information, and clinical/genomic cohort selection to cross-validate
    cell-line findings against human tumors. ``download``/``import_data``
    raise ``NotImplementedError``.
    """

    name = "gdc"
    planned_milestone = "Milestone 6 (cross-dataset validation)"

    def metadata(self) -> AdapterMetadata:
        """Return the GDC source description (no fabricated releases or citations)."""
        return AdapterMetadata(
            source_name="NCI Genomic Data Commons (GDC/TCGA)",
            homepage_url="https://gdc.cancer.gov",
            description=(
                "Planned source for tumor mutation, expression, subtype, and cohort "
                "data used to check whether cell-line dependencies correspond to "
                "features observed in human tumors. Documented stub: no release "
                "pinned, nothing downloaded yet."
            ),
        )
