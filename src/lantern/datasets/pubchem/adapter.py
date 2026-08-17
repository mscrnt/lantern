"""PubChem adapter — documented stub (planned: Milestone 4)."""

from __future__ import annotations

from lantern.datasets.base import AdapterMetadata, StubDatasetAdapter
from lantern.datasets.registry import register_adapter


@register_adapter
class PubChemAdapter(StubDatasetAdapter):
    """Documented stub for PubChem (https://pubchem.ncbi.nlm.nih.gov).

    Planned use: compound structures, known targets, bioassays, and chemical
    identifiers for mapping candidate genes to known drugs and compounds.
    ``download``/``import_data`` raise ``NotImplementedError``.
    """

    name = "pubchem"
    planned_milestone = "Milestone 4 (compound mapping)"

    def metadata(self) -> AdapterMetadata:
        """Return the PubChem source description (no fabricated releases or citations)."""
        return AdapterMetadata(
            source_name="PubChem",
            homepage_url="https://pubchem.ncbi.nlm.nih.gov",
            description=(
                "Planned source for compound structures, known targets, bioassays, "
                "and chemical identifiers. Retrievals will be snapshot-dated, not "
                "presented as official versioned releases. Documented stub: nothing "
                "downloaded yet."
            ),
        )
