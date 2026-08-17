"""Europe PMC literature adapter (M-L2): real corpus ingest with custody.

Fetching and raw-payload custody live here; the interpreted evidence layer
(claims, cards, stance, novelty) lives in :mod:`lantern.literature`.
"""

from lantern.datasets.literature.adapter import (
    FieldGuardError,
    IngestStateError,
    LiteratureAdapter,
)
from lantern.datasets.literature.client import (
    EuropePmcClient,
    EuropePmcError,
    HttpResponse,
    SearchPage,
    Transport,
)
from lantern.datasets.literature.custody import (
    PayloadExistsError,
    PayloadIntegrityError,
    PayloadRecord,
    verify_payload,
    write_payload,
)
from lantern.datasets.literature.queries import (
    BASELINE_GENES,
    CORE_FAMILY,
    DRUG_BASELINE_FAMILY,
    QUERY_FAMILIES,
    QueryFamily,
)
from lantern.datasets.literature.records import (
    FullTextStatus,
    LicenseClass,
    SourceRecord,
    classify_license,
    record_from_core_result,
)

__all__ = [
    "BASELINE_GENES",
    "CORE_FAMILY",
    "DRUG_BASELINE_FAMILY",
    "QUERY_FAMILIES",
    "EuropePmcClient",
    "EuropePmcError",
    "FieldGuardError",
    "FullTextStatus",
    "HttpResponse",
    "IngestStateError",
    "LicenseClass",
    "LiteratureAdapter",
    "PayloadExistsError",
    "PayloadIntegrityError",
    "PayloadRecord",
    "QueryFamily",
    "SearchPage",
    "SourceRecord",
    "Transport",
    "classify_license",
    "record_from_core_result",
    "verify_payload",
    "write_payload",
]
