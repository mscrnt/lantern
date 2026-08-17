"""Dataset adapters for LANTERN's public data sources.

Every source implements :class:`~lantern.datasets.base.DatasetAdapter` and is
registered in an explicit module-level registry (see
``docs/adr/0003-dataset-adapter-architecture.md``). Importing this package
imports each adapter subpackage so their ``register_adapter`` calls run —
registration is explicit, with no entry-point or scanning magic.
"""

from lantern.datasets import (  # noqa: F401  (imported for registration side effects)
    demeter2,
    depmap,
    gdc,
    literature,
    msilabels,
    prism,
    pubchem,
    synthetic,
)
from lantern.datasets.base import (
    AdapterMetadata,
    DatasetAdapter,
    DatasetInfo,
    ImportResult,
    StubDatasetAdapter,
)
from lantern.datasets.registry import get_adapter, list_adapters, register_adapter

__all__ = [
    "AdapterMetadata",
    "DatasetAdapter",
    "DatasetInfo",
    "ImportResult",
    "StubDatasetAdapter",
    "get_adapter",
    "list_adapters",
    "register_adapter",
]
