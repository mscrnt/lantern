"""Local dense embedding of the literature corpus (M-L6) — an OPTIONAL channel.

`CLAUDE.md` § Local Models is binding: "GPU-heavy components must be modular"
and "the system should remain usable even when optional GPU models are
disabled". Nothing in :mod:`lantern.literature` imports this module at package
import time, and this module imports :mod:`torch` and
:mod:`sentence_transformers` **inside** the backend constructor, never at module
scope. Importing ``lantern.literature.embeddings`` on a machine with no GPU
extras installed therefore succeeds; only *building or querying* an index needs
them, and the failure is a typed error naming the missing extra rather than an
``ImportError`` from the middle of a pipeline.

Install the heavy chain with::

    uv sync --extra gpu     # torch + sentence-transformers

**What is embedded.** One chunk per stored source: its title and abstract joined
with a blank line. This is deliberate parity with the lexical arm, which
searches ``TITLE_ABS`` only (0007 §3) — embedding the 1,812 stored OA full texts
would make the two channels incomparable on the very measurement that decides
whether the dense channel ships. Full-text embedding is future work and is
recorded as out of scope, not as done.

**Model conventions are read from the model, not assumed.** Qwen3-Embedding is
instruction-aware and asymmetric: the QUERY carries an ``Instruct: {task}\\nQuery:``
prefix, the DOCUMENT carries none. Both facts are verified from the pinned
snapshot's own ``config_sentence_transformers.json``
(``prompts.query`` / ``prompts.document``), pooling is last-token from
``1_Pooling/config.json`` (``pooling_mode_lasttoken: true``, 4096 dims), and
``modules.json`` ends in a ``Normalize`` module, so stored vectors are unit
length and cosine similarity is an inner product. Getting the asymmetry wrong
degrades retrieval measurably, so :func:`verify_model_conventions` re-reads
those files at index-build time and raises if the pinned snapshot disagrees with
what is recorded here.

**Index separation.** Vectors are persisted through the existing
:meth:`lantern.literature.store.LiteratureStore.write_embeddings`, which pins one
``model_id`` + ``model_revision`` + ``dim`` per embeddings file and refuses to mix
a second model's vectors into it (ADR-0015 Decision 4). Changing the embedding
model is an index-invalidating event: a new corpus release and a full re-embed.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final, Protocol

from lantern.literature.models import sha256_text
from lantern.literature.store import EmbeddingRow

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Sequence

    from lantern.literature.models import SourceRecord
    from lantern.literature.store import LiteratureStore

__all__ = [
    "CHUNK_ID",
    "EMBEDDING_MODELS",
    "QWEN3_EMBEDDING_8B",
    "RETRIEVAL_TASK_INSTRUCTION",
    "SEMANTIC_QUERY_TEMPLATE",
    "EmbeddingBackendUnavailableError",
    "EmbeddingModelSpec",
    "IndexBuildReport",
    "SentenceTransformerEmbedder",
    "TextEmbedder",
    "build_corpus_index",
    "chunk_text_for",
    "corpus_chunks",
    "resolve_snapshot",
    "verify_model_conventions",
]

#: One chunk per source in this release: title + abstract, nothing else.
CHUNK_ID: Final = "titleabs-0"

#: The retrieval task description handed to the instruction-aware embedder. It
#: is a FROZEN configuration parameter recorded in provenance and in every
#: search record's scope — never composed at run time (0006 §2.1, §4.2). Qwen's
#: own card recommends a task-specific instruction and measures 1-5% retrieval
#: loss without one.
RETRIEVAL_TASK_INSTRUCTION: Final = (
    "Given a question about whether a specific human gene is a genetic "
    "dependency or therapeutic vulnerability in microsatellite-unstable cancer, "
    "retrieve scientific abstracts that study that gene in that context"
)

#: The frozen natural-language query template. ``{alias}`` is the ONLY
#: substitution, exactly as in the lexical templates: nothing else about the
#: query varies per candidate, so two candidates are searched identically.
SEMANTIC_QUERY_TEMPLATE: Final = (
    "Is the gene {alias} a selective genetic dependency, synthetic-lethal target "
    "or therapeutic vulnerability in microsatellite-unstable (MSI-high) or "
    "mismatch-repair-deficient cancer?"
)


class EmbeddingBackendUnavailableError(RuntimeError):
    """The optional GPU extra is not installed, or no usable device exists.

    Raised instead of letting an ``ImportError`` escape, so a caller can degrade
    to the lexical channel and RECORD the degradation (0006 §4.4) rather than
    crash mid-scan.
    """


@dataclass(frozen=True)
class EmbeddingModelSpec:
    """A pinned embedding model: repo, revision sha, and its own conventions.

    Pins are repo revision SHAs, never tags (0006 §2.6 applies the Data Release
    Policy's pinned-anchor track to models). ``params`` and ``license`` are the
    values the Hugging Face model API returned for that repo, recorded so the
    pin can be audited without a network call.
    """

    model_id: str
    revision: str
    dim: int
    pooling: str
    normalized: bool
    query_prefix: str
    document_prefix: str
    max_position_embeddings: int
    params: int
    license: str
    dtype: str = "bfloat16"

    def query_text(self, question: str, *, task: str = RETRIEVAL_TASK_INSTRUCTION) -> str:
        """Render one QUERY-side input: instruction prefix plus the question.

        The document side gets :attr:`document_prefix` (empty for Qwen3). The
        asymmetry is the model's documented convention, not a LANTERN choice.
        """
        return f"{self.query_prefix}{task}\nQuery:{question}"


#: The primary local embedder (0006 §2.1). Every field below was verified on
#: 2026-08-17 against the downloaded snapshot's own config files and the Hugging
#: Face model API; the dossier could only verify this repo at metadata level and
#: explicitly left the revision sha to be captured at implementation time.
QWEN3_EMBEDDING_8B: Final = EmbeddingModelSpec(
    model_id="Qwen/Qwen3-Embedding-8B",
    revision="1d8ad4ca9b3dd8059ad90a75d4983776a23d44af",
    dim=4096,
    pooling="lasttoken",
    normalized=True,
    query_prefix="Instruct: ",
    document_prefix="",
    max_position_embeddings=40960,
    params=7_567_295_488,
    license="apache-2.0",
)

#: Every embedding model LANTERN knows how to pin. One entry per degradation
#: rung; each rung is a DISTINCT index and rungs are never blended in one query.
EMBEDDING_MODELS: Final[dict[str, EmbeddingModelSpec]] = {
    QWEN3_EMBEDDING_8B.model_id: QWEN3_EMBEDDING_8B,
}


class TextEmbedder(Protocol):
    """What the semantic channel needs from an embedding backend."""

    @property
    def spec(self) -> EmbeddingModelSpec:
        """The pinned model this backend loaded."""

    def encode_documents(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed corpus passages (no instruction prefix)."""

    def encode_queries(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed retrieval questions (instruction prefix applied)."""


def chunk_text_for(source: SourceRecord) -> str | None:
    """Title + abstract for one source, or ``None`` when there is no text.

    A source with neither title nor abstract is not embeddable; it is reported
    as skipped rather than embedded as an empty string, because an empty vector
    would be silently retrievable.
    """
    title = (source.title or "").strip()
    abstract = (source.abstract_text or "").strip()
    if not title and not abstract:
        return None
    return "\n\n".join(part for part in (title, abstract) if part)


def corpus_chunks(sources: Iterable[SourceRecord]) -> tuple[list[tuple[str, str]], list[str]]:
    """Split sources into ``(source_id, chunk_text)`` pairs and skipped ids.

    Deterministic: pairs come back sorted by source id, so two index builds over
    the same release produce the same file.
    """
    pairs: list[tuple[str, str]] = []
    skipped: list[str] = []
    for source in sources:
        text = chunk_text_for(source)
        if text is None:
            skipped.append(source.source_id)
            continue
        pairs.append((source.source_id, text))
    pairs.sort(key=lambda item: item[0])
    return pairs, sorted(skipped)


def verify_model_conventions(spec: EmbeddingModelSpec, snapshot_dir: Path) -> dict[str, Any]:
    """Re-read a downloaded snapshot's configs and check them against ``spec``.

    The query/document asymmetry, the pooling mode and the dimension are the
    three things that silently degrade retrieval when they are wrong, so they
    are ASSERTED against the model's own files at build time rather than trusted
    from this module's constants.
    """
    observed: dict[str, Any] = {}
    st_config = snapshot_dir / "config_sentence_transformers.json"
    pooling_config = snapshot_dir / "1_Pooling" / "config.json"
    modules_config = snapshot_dir / "modules.json"
    for path in (st_config, pooling_config, modules_config):
        if not path.is_file():
            raise EmbeddingBackendUnavailableError(
                f"pinned snapshot {snapshot_dir} is missing {path.name}: the model's "
                "own conventions cannot be verified, so the index is not built"
            )
    st_data = json.loads(st_config.read_text(encoding="utf-8"))
    pooling_data = json.loads(pooling_config.read_text(encoding="utf-8"))
    modules = json.loads(modules_config.read_text(encoding="utf-8"))
    prompts = st_data.get("prompts") or {}
    observed["query_prompt"] = prompts.get("query")
    observed["document_prompt"] = prompts.get("document")
    observed["similarity_fn"] = st_data.get("similarity_fn_name")
    observed["dim"] = pooling_data.get("word_embedding_dimension")
    observed["pooling_lasttoken"] = bool(pooling_data.get("pooling_mode_lasttoken"))
    observed["module_types"] = [str(module.get("type", "")) for module in modules]
    observed["normalize_module"] = any(
        "Normalize" in str(module.get("type", "")) for module in modules
    )

    problems: list[str] = []
    if observed["dim"] != spec.dim:
        problems.append(f"pooling config says dim {observed['dim']}, spec pins {spec.dim}")
    if spec.pooling == "lasttoken" and not observed["pooling_lasttoken"]:
        problems.append("spec pins last-token pooling; the model's pooling config does not")
    if not str(observed["query_prompt"] or "").startswith(spec.query_prefix):
        problems.append(
            f"model's query prompt {observed['query_prompt']!r} does not start with the "
            f"pinned instruction prefix {spec.query_prefix!r}"
        )
    if str(observed["document_prompt"] or "") != spec.document_prefix:
        problems.append(
            f"model's document prompt {observed['document_prompt']!r} != pinned "
            f"{spec.document_prefix!r} — the query/document asymmetry would be wrong"
        )
    if spec.normalized and not observed["normalize_module"]:
        problems.append("spec says vectors are normalized; the model has no Normalize module")
    if problems:
        raise EmbeddingBackendUnavailableError(
            f"pinned snapshot {snapshot_dir} disagrees with {spec.model_id}@{spec.revision}: "
            + "; ".join(problems)
        )
    return observed


class SentenceTransformerEmbedder:
    """The local GPU rung: sentence-transformers over a pinned HF snapshot.

    ``torch`` and ``sentence_transformers`` are imported HERE, not at module
    scope, so the core install stays torch-free. The snapshot is resolved
    locally: no network call is made, and a missing snapshot is an error naming
    the pinned revision rather than an implicit download.
    """

    def __init__(
        self,
        spec: EmbeddingModelSpec = QWEN3_EMBEDDING_8B,
        *,
        device: str = "cuda",
        batch_size: int = 8,
        verify_conventions: bool = True,
    ) -> None:
        """Load ``spec``'s pinned snapshot onto ``device``."""
        try:
            import torch
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:  # pragma: no cover - exercised only without extras
            raise EmbeddingBackendUnavailableError(
                "the semantic channel needs the optional GPU extra: "
                "`uv sync --extra gpu` (torch + sentence-transformers). The core "
                "pipeline and the lexical novelty checker run without it."
            ) from exc
        if device.startswith("cuda") and not torch.cuda.is_available():
            raise EmbeddingBackendUnavailableError(
                f"torch {torch.__version__} reports no CUDA device; refusing to fall "
                "back to CPU silently for an 8B model. Pass device='cpu' explicitly "
                "to accept the cost, or run the lexical channel only."
            )
        snapshot = resolve_snapshot(spec.model_id, spec.revision)
        if verify_conventions:
            self.observed_conventions = verify_model_conventions(spec, snapshot)
        else:  # pragma: no cover - only for synthetic snapshots in tests
            self.observed_conventions = {}
        self._spec = spec
        self._torch = torch
        self.device = device
        self.batch_size = batch_size
        self.snapshot_dir = snapshot
        # Typed as Any deliberately: sentence-transformers ships no stubs the
        # strict checker can use, and unloading sets this to None.
        self._model: Any = SentenceTransformer(
            str(snapshot),
            device=device,
            model_kwargs={"dtype": getattr(torch, spec.dtype)},
        )
        self._model.eval()

    @property
    def spec(self) -> EmbeddingModelSpec:
        """The pinned model this backend loaded."""
        return self._spec

    def _encode(self, texts: Sequence[str], *, batch_size: int | None = None) -> list[list[float]]:
        with self._torch.inference_mode():
            vectors = self._model.encode(
                list(texts),
                batch_size=batch_size or self.batch_size,
                normalize_embeddings=self._spec.normalized,
                convert_to_numpy=True,
                show_progress_bar=False,
            )
        return [[float(value) for value in row] for row in vectors]

    def encode_documents(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed corpus passages: NO instruction prefix (Qwen3 convention)."""
        return self._encode([f"{self._spec.document_prefix}{text}" for text in texts])

    def encode_queries(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed retrieval questions WITH the pinned instruction prefix."""
        return self._encode([self._spec.query_text(text) for text in texts], batch_size=4)

    def peak_vram_bytes(self) -> tuple[int, int]:
        """``(max_memory_allocated, max_memory_reserved)`` since the last reset."""
        if not self.device.startswith("cuda"):  # pragma: no cover - CPU rung
            return (0, 0)
        return (
            int(self._torch.cuda.max_memory_allocated()),
            int(self._torch.cuda.max_memory_reserved()),
        )

    def reset_peak_vram(self) -> None:
        """Reset the CUDA peak-memory counters before a timed section."""
        if self.device.startswith("cuda"):
            self._torch.cuda.reset_peak_memory_stats()

    def unload(self) -> None:
        """Release the model and empty the CUDA cache (frees VRAM for a reranker)."""
        self._model = None
        if self.device.startswith("cuda"):
            self._torch.cuda.empty_cache()


def resolve_snapshot(model_id: str, revision: str) -> Path:
    """Locate a pinned revision inside the local Hugging Face cache.

    Deliberately offline: weights are fetched by an explicit, recorded step, not
    implicitly by a pipeline run, so a reproduction cannot silently acquire a
    different revision than the one pinned.
    """
    cache = Path(
        os.environ.get("HF_HUB_CACHE")
        or (Path(os.environ.get("HF_HOME", Path.home() / ".cache" / "huggingface")) / "hub")
    )
    folder = "models--" + model_id.replace("/", "--")
    snapshot = cache / folder / "snapshots" / revision
    if not snapshot.is_dir():
        raise EmbeddingBackendUnavailableError(
            f"pinned snapshot for {model_id}@{revision} not found under {snapshot}. "
            "Weights are downloaded deliberately, never implicitly by a pipeline "
            "run: fetch the pinned revision first."
        )
    return snapshot


@dataclass(frozen=True)
class IndexBuildReport:
    """Measured facts about one index build. Nothing here is an estimate."""

    corpus_release: str
    model_id: str
    model_revision: str
    dim: int
    normalized: bool
    device: str
    dtype: str
    batch_size: int
    n_sources: int
    n_chunks: int
    skipped_source_ids: tuple[str, ...]
    wall_clock_seconds: float
    chunks_per_second: float
    peak_vram_allocated_bytes: int
    peak_vram_reserved_bytes: int
    observed_conventions: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        """JSON-compatible report."""
        return {
            "corpus_release": self.corpus_release,
            "model_id": self.model_id,
            "model_revision": self.model_revision,
            "dim": self.dim,
            "normalized": self.normalized,
            "device": self.device,
            "dtype": self.dtype,
            "batch_size": self.batch_size,
            "n_sources": self.n_sources,
            "n_chunks": self.n_chunks,
            "n_skipped": len(self.skipped_source_ids),
            "skipped_source_ids": list(self.skipped_source_ids),
            "wall_clock_seconds": round(self.wall_clock_seconds, 3),
            "chunks_per_second": round(self.chunks_per_second, 3),
            "peak_vram_allocated_bytes": self.peak_vram_allocated_bytes,
            "peak_vram_allocated_gib": round(self.peak_vram_allocated_bytes / 2**30, 3),
            "peak_vram_reserved_bytes": self.peak_vram_reserved_bytes,
            "peak_vram_reserved_gib": round(self.peak_vram_reserved_bytes / 2**30, 3),
            "chunking": (
                "one chunk per source: title + abstract, joined by a blank line. "
                "Stored OA full text is NOT embedded in this release — parity with "
                "the lexical arm, which searches TITLE_ABS only."
            ),
            "observed_conventions": self.observed_conventions,
        }


def build_corpus_index(
    store: LiteratureStore,
    embedder: TextEmbedder,
    *,
    sources: Sequence[SourceRecord] | None = None,
    write_batch: int = 256,
    progress: Callable[[int, int], None] | None = None,
) -> IndexBuildReport:
    """Embed a corpus release's titles+abstracts and persist them through the store.

    Writes go through :meth:`LiteratureStore.write_embeddings`, which enforces
    the one-index-per-model rule and records model id, revision and dim in the
    Parquet file's metadata (ADR-0015 Decision 4). The embedding key is the
    canonical card id derived from ``(source_id, corpus_release)``, so a vector
    joins to that source's evidence card whether or not a card has been built.
    """
    from lantern.literature.models import derive_card_id  # local: keeps imports flat

    records = list(sources) if sources is not None else store.read_sources()
    pairs, skipped = corpus_chunks(records)
    if not pairs:
        raise ValueError(f"corpus release {store.corpus_release} has no embeddable text")
    spec = embedder.spec

    reset = getattr(embedder, "reset_peak_vram", None)
    if callable(reset):
        reset()
    started = time.perf_counter()
    done = 0
    for start in range(0, len(pairs), write_batch):
        window = pairs[start : start + write_batch]
        vectors = embedder.encode_documents([text for _sid, text in window])
        rows = [
            EmbeddingRow(
                card_id=derive_card_id(source_id, store.corpus_release),
                chunk_id=CHUNK_ID,
                chunk_text_sha256=sha256_text(text),
                model_id=spec.model_id,
                model_revision=spec.revision,
                dim=spec.dim,
                normalized=spec.normalized,
                vector=vector,
            )
            for (source_id, text), vector in zip(window, vectors, strict=True)
        ]
        store.write_embeddings(rows)
        done += len(rows)
        if progress is not None:
            progress(done, len(pairs))
    elapsed = time.perf_counter() - started

    peak = getattr(embedder, "peak_vram_bytes", None)
    allocated, reserved = peak() if callable(peak) else (0, 0)
    return IndexBuildReport(
        corpus_release=store.corpus_release,
        model_id=spec.model_id,
        model_revision=spec.revision,
        dim=spec.dim,
        normalized=spec.normalized,
        device=str(getattr(embedder, "device", "unknown")),
        dtype=spec.dtype,
        batch_size=int(getattr(embedder, "batch_size", 0)),
        n_sources=len(records),
        n_chunks=len(pairs),
        skipped_source_ids=tuple(skipped),
        wall_clock_seconds=elapsed,
        chunks_per_second=(len(pairs) / elapsed) if elapsed > 0 else 0.0,
        peak_vram_allocated_bytes=allocated,
        peak_vram_reserved_bytes=reserved,
        observed_conventions=dict(getattr(embedder, "observed_conventions", {}) or {}),
    )
