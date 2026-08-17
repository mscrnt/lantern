"""Synthetic dataset adapter — fully implemented, offline, deterministic.

SYNTHETIC TEST DATA - NOT BIOLOGICAL EVIDENCE. This adapter proves LANTERN's
infrastructure (runs, provenance, analysis, reports) only; its designed effect
exists by construction and supports no biological conclusion.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from lantern.datasets.base import (
    AdapterMetadata,
    DatasetAdapter,
    DatasetInfo,
    ImportResult,
)
from lantern.datasets.registry import register_adapter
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
from lantern.provenance import ProvenanceRecord, collect_software_versions, sha256_file

_RELEASE = "v1"
_DATASET_ID = "demo-dependency"
_GENERATOR = "lantern.datasets.synthetic"


@register_adapter
class SyntheticAdapter(DatasetAdapter):
    """Deterministic in-process generator of labeled synthetic demo data.

    ``version()`` returns ``"v1"`` — the version of the generator spec, which
    is legitimate because we authored it; the seed goes in provenance
    parameters. Every output carries :data:`SYNTHETIC_LABEL`.
    """

    name = "synthetic"

    def __init__(self, data_root: Path, seed: int = DEFAULT_SEED) -> None:
        """Create the adapter; ``seed`` fully determines the generated data."""
        super().__init__(data_root)
        self.seed = seed
        self._source_record: ProvenanceRecord | None = None

    def metadata(self) -> AdapterMetadata:
        """Return the source description for the in-process generator."""
        return AdapterMetadata(
            source_name=_GENERATOR,
            homepage_url="docs/adr/0003-dataset-adapter-architecture.md",
            description=(
                f"{SYNTHETIC_LABEL}. Deterministic seeded generator of a small "
                "gene x cell-line dependency matrix with a planted, by-construction "
                "effect. Exists to exercise LANTERN infrastructure end-to-end; "
                "supports no biological conclusion."
            ),
        )

    def available_datasets(self) -> list[DatasetInfo]:
        """Return the single synthetic demo dataset."""
        return [
            DatasetInfo(
                dataset_id=_DATASET_ID,
                title="Synthetic demo dependency matrix",
                description=(
                    f"{SYNTHETIC_LABEL}. {N_CELL_LINES} synthetic cell lines x "
                    f"{N_GENES} synthetic genes with a planted "
                    f"{DESIGNED_POSITIVE_GENE} effect (by construction)."
                ),
                release=_RELEASE,
                formats=["parquet"],
            )
        ]

    def version(self) -> str | None:
        """Return ``"v1"``: the version of the authored generator spec."""
        return _RELEASE

    def download(self, dataset_id: str, dest: Path | None = None) -> Path:
        """Always raise: synthetic data is generated in-process, never downloaded."""
        raise NotImplementedError(
            "The synthetic adapter generates data in-process; there is nothing to download."
        )

    def provenance(self) -> ProvenanceRecord:
        """Return the ``source_dataset`` record for this generator instance.

        Cached per adapter instance so ``import_data`` provenance can reference
        a stable record id.
        """
        if self._source_record is None:
            self._source_record = ProvenanceRecord(
                kind="source_dataset",
                name="synthetic-demo-dependency",
                description=(
                    f"{SYNTHETIC_LABEL}. Deterministic synthetic demo dependency "
                    "matrix generated in-process from a seed; the designed effect "
                    "exists by construction."
                ),
                source_name=_GENERATOR,
                dataset_release=_RELEASE,
                parameters={
                    "seed": self.seed,
                    "n_cell_lines": N_CELL_LINES,
                    "n_genes": N_GENES,
                    "n_mutant": N_MUTANT,
                    "designed_positive_gene": DESIGNED_POSITIVE_GENE,
                    "designed_shift": DESIGNED_SHIFT,
                    "noise_genes": dict(NOISE_SHIFTS),
                    "label": SYNTHETIC_LABEL,
                },
                software=collect_software_versions("numpy", "pandas", "pyarrow"),
            )
        return self._source_record

    def import_data(
        self,
        dataset_id: str,
        source_path: Path | None = None,
        *,
        dest_dir: Path | None = None,
    ) -> ImportResult:
        """Generate the demo tables and write them as Parquet with sidecar labels.

        ``source_path`` is ignored (data is generated in-process). Writes
        ``cell_lines.parquet`` and ``dependency_scores.parquet`` plus
        ``<stem>.meta.json`` sidecars to ``dest_dir`` (default
        ``data/processed/synthetic/v1/``).
        """
        if dataset_id != _DATASET_ID:
            available = ", ".join(sorted(info.dataset_id for info in self.available_datasets()))
            raise ValueError(f"unknown synthetic dataset id {dataset_id!r}; available: {available}")
        out_dir = dest_dir if dest_dir is not None else self.processed_dir
        out_dir.mkdir(parents=True, exist_ok=True)

        cell_lines, dependency = generate_demo_dependency(self.seed)
        cell_lines_path = out_dir / "cell_lines.parquet"
        dependency_path = out_dir / "dependency_scores.parquet"
        cell_lines.to_parquet(cell_lines_path, index=False)
        dependency.to_parquet(dependency_path, index=False)

        generated_at = datetime.now(UTC).isoformat()
        sidecar_paths: list[Path] = []
        for parquet_path in (cell_lines_path, dependency_path):
            meta_path = parquet_path.with_suffix(".meta.json")
            meta = {
                "label": SYNTHETIC_LABEL,
                "generator": _GENERATOR,
                "seed": self.seed,
                "generated_at": generated_at,
            }
            meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
            sidecar_paths.append(meta_path)

        source = self.provenance()
        imported = ProvenanceRecord(
            kind="imported_artifact",
            name="synthetic-demo-dependency-import",
            description=(
                f"{SYNTHETIC_LABEL}. Parquet import of the generated synthetic demo "
                "dependency tables."
            ),
            source_name=_GENERATOR,
            dataset_release=_RELEASE,
            checksum_sha256=sha256_file(dependency_path),
            input_ids=[source.id],
            parameters={
                "dataset_id": dataset_id,
                "seed": self.seed,
                "label": SYNTHETIC_LABEL,
                "output_files": [cell_lines_path.name, dependency_path.name],
            },
            software=collect_software_versions("numpy", "pandas", "pyarrow"),
        )
        return ImportResult(
            output_paths=[cell_lines_path, dependency_path],
            provenance=imported,
            details={
                "n_cell_lines": N_CELL_LINES,
                "n_genes": N_GENES,
                "n_mutant": N_MUTANT,
                "n_dependency_rows": N_CELL_LINES * N_GENES,
                "sidecar_paths": [str(path) for path in sidecar_paths],
                "source_provenance_id": source.id,
            },
        )
