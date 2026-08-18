"""The semantic (dense) recall channel — an ADDITIONAL arm, never a replacement.

M-L6. The lexical checker (M-L4) finds a record only when the frozen fielded
query's exact phrases appear in the stored title or abstract. This module adds a
second, independently recorded recall channel: the candidate symbol is rendered
into a frozen natural-language question, embedded by a pinned local model, and
matched by brute-force cosine similarity against the same corpus snapshot.

**Three rules make it honest.**

1. **It only adds.** Its hits union with the lexical hits; it never removes,
   replaces or reorders a lexical result, and the frozen dossier baseline stays
   dispositive and evaluated first.
2. **It obeys the same evidence rules.** A dense hit becomes a quote-bound card
   only if a verbatim span naming the symbol can be extracted from the stored
   text — exactly the test a lexical hit passes. Similarity is a *retrieval*
   signal and never an *evidence* signal, so a semantic hit can never upgrade an
   outcome on a cosine score.
3. **It writes its scope down.** Channel name, model id + pinned revision,
   dimension, top-k, similarity threshold, admission rule, corpus release and
   whether the reranker ran all land on the ``NoveltySearchRecord``, whose
   validator refuses an enabled channel with any of them missing. A
   ``NOVELTY-CHECKED-NEGATIVE`` produced with this channel on therefore states
   exactly what the dense arm searched.

**The admission rule is deliberately conservative.** A retrieved record is
admitted only when its similarity clears the threshold AND the candidate symbol
(or a declared alias) actually appears, word-bounded, in the stored title or
abstract. This is a bound on the channel, stated rather than hidden: the dense
arm widens the *context* requirement (a paper need not use the frozen MSI or
dependency phrases) but not the *symbol* requirement. Admitting records that
never name the gene could not produce a quote-bound claim under the M-L4
evidence rules anyway — it could only manufacture inconclusive outcomes — so the
rule buys precision at a recall cost that is measured, not assumed
(:mod:`lantern.literature.recall_gate`).

Search is brute-force cosine in DuckDB core functions over Parquet, per ADR-0015
Decision 4: no ``vss`` extension, no vector index, revisit only above ~1M chunks
or 1 s p95.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Final, cast

from lantern.literature.embeddings import (
    QWEN3_EMBEDDING_8B,
    RETRIEVAL_TASK_INSTRUCTION,
    SEMANTIC_QUERY_TEMPLATE,
    EmbeddingBackendUnavailableError,
)
from lantern.literature.models import ExecutedQuery, derive_card_id, normalize_ws
from lantern.literature.novelty import phrase_pattern

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from datetime import datetime

    from lantern.literature.embeddings import EmbeddingModelSpec, TextEmbedder
    from lantern.literature.models import SourceRecord
    from lantern.literature.novelty import SemanticChannelSpec
    from lantern.literature.store import LiteratureStore
    from lantern.storage import DuckDBStore

__all__ = [
    "DEFAULT_SIMILARITY_THRESHOLD",
    "DEFAULT_TOP_K",
    "QWEN3_RERANKER_0_6B",
    "QWEN3_RERANKER_4B",
    "QWEN3_RERANKER_8B",
    "RERANKER_MODELS",
    "SEMANTIC_ADMISSION_RULE",
    "SEMANTIC_CHANNEL_ENDPOINT",
    "SEMANTIC_CHANNEL_NAME",
    "SEMANTIC_CHANNEL_PREFIX",
    "Qwen3Reranker",
    "RerankerSpec",
    "SemanticChannel",
    "SemanticChannelConfig",
    "SemanticHit",
    "channel_name_for",
]

#: Prefix of the channel name. The rung is NAMED by its model, never called
#: bare "semantic": every rung of the degradation ladder is a different model and
#: therefore a different index (0006 §4.3, §4.4), and a card retrieved on a
#: degraded rung has to say which rung (§4.4).
SEMANTIC_CHANNEL_PREFIX: Final = "semantic-dense"
SEMANTIC_CHANNEL_NAME: Final = "semantic-dense-qwen-qwen3-embedding-8b"


def channel_name_for(model_id: str) -> str:
    """The recorded channel name for one embedding model id."""
    slug = model_id.strip().lower().replace("/", "-").replace("_", "-")
    return f"{SEMANTIC_CHANNEL_PREFIX}-{slug}"


#: Pseudo-endpoint recorded on every semantic ``ExecutedQuery``, so a scope
#: reader can tell which instrument produced a count without decoding the query.
SEMANTIC_CHANNEL_ENDPOINT: Final = "local-embeddings://literature/embeddings.parquet"

#: FROZEN before any measurement was taken (see :mod:`lantern.literature.recall_gate`).
DEFAULT_TOP_K: Final = 50
DEFAULT_SIMILARITY_THRESHOLD: Final = 0.50

#: Recorded verbatim on every search record.
SEMANTIC_ADMISSION_RULE: Final = (
    "A record retrieved by the dense channel is ADMITTED only when (a) it is "
    "within the frozen top-k of the brute-force cosine scan over the corpus "
    "release's Qwen3-Embedding-8B index, (b) its cosine similarity to the frozen "
    "query is >= the frozen similarity threshold, and (c) the candidate symbol or "
    "one of its declared aliases appears word-bounded in the stored title or "
    "abstract. Rule (c) is a deliberate, measured bound: the dense arm widens the "
    "CONTEXT requirement, not the SYMBOL requirement, because a record that never "
    "names the gene cannot yield a verbatim quote naming it and so could only "
    "produce an inconclusive outcome, never evidence. Similarity is a retrieval "
    "signal and is never an evidence signal: an admitted record still has to pass "
    "the same verbatim-quote test as a lexical hit before it becomes a card."
)


@dataclass(frozen=True)
class RerankerSpec:
    """A pinned cross-encoder reranker. Metadata verified before pinning."""

    model_id: str
    revision: str
    params: int
    license: str
    architecture: str
    dtype: str = "bfloat16"


#: Verified live against the Hugging Face model API on 2026-08-17. The dossier
#: (0006 §2.6) had verified only the 0.6B and left the 4B/8B siblings explicitly
#: unpinnable until their own metadata check; that check is recorded here.
QWEN3_RERANKER_0_6B: Final = RerankerSpec(
    model_id="Qwen/Qwen3-Reranker-0.6B",
    revision="e61197ed45024b0ed8a2d74b80b4d909f1255473",
    params=595_776_512,
    license="apache-2.0",
    architecture="Qwen3ForCausalLM",
)
QWEN3_RERANKER_4B: Final = RerankerSpec(
    model_id="Qwen/Qwen3-Reranker-4B",
    revision="22e683669bc0f0bd69640a1354a6d0aebcfeede5",
    params=4_021_784_576,
    license="apache-2.0",
    architecture="Qwen3ForCausalLM",
)
QWEN3_RERANKER_8B: Final = RerankerSpec(
    model_id="Qwen/Qwen3-Reranker-8B",
    revision="77d193c791ed757ca307ee72715aa132723da912",
    params=8_188_548_096,
    license="apache-2.0",
    architecture="Qwen3ForCausalLM",
)
RERANKER_MODELS: Final[dict[str, RerankerSpec]] = {
    spec.model_id: spec for spec in (QWEN3_RERANKER_0_6B, QWEN3_RERANKER_4B, QWEN3_RERANKER_8B)
}


@dataclass(frozen=True)
class SemanticHit:
    """One admitted dense hit: the record, its similarity, and its ranks."""

    source: SourceRecord
    similarity: float
    dense_rank: int
    rerank_score: float | None = None
    rerank_rank: int | None = None


@dataclass(frozen=True)
class SemanticChannelConfig:
    """The frozen retrieval parameters of one semantic-channel release.

    These are research parameters, so they belong in a version-controlled
    contract, not in a call site: the checker's study YAML carries them and this
    object is what the search record's scope is written from.
    """

    model_id: str = QWEN3_EMBEDDING_8B.model_id
    model_revision: str = QWEN3_EMBEDDING_8B.revision
    dim: int = QWEN3_EMBEDDING_8B.dim
    top_k: int = DEFAULT_TOP_K
    similarity_threshold: float = DEFAULT_SIMILARITY_THRESHOLD
    query_template: str = SEMANTIC_QUERY_TEMPLATE
    task_instruction: str = RETRIEVAL_TASK_INSTRUCTION
    require_alias_mention: bool = True
    reranker_model_id: str | None = None
    reranker_revision: str | None = None
    #: Kept from the reranked candidate list. ``None`` = keep everything admitted.
    rerank_keep: int | None = None

    @classmethod
    def from_spec(cls, spec: SemanticChannelSpec) -> SemanticChannelConfig:
        """Build a channel config from the frozen study contract's semantic block."""
        return cls(
            model_id=spec.model_id,
            model_revision=spec.model_revision,
            dim=spec.dim,
            top_k=spec.top_k,
            similarity_threshold=spec.similarity_threshold,
            query_template=spec.query_template,
            task_instruction=spec.task_instruction,
            require_alias_mention=spec.require_alias_mention,
            reranker_model_id=spec.reranker_model_id,
            reranker_revision=spec.reranker_revision,
            rerank_keep=spec.rerank_keep,
        )

    def as_dict(self) -> dict[str, Any]:
        """JSON-compatible scope record of this channel's parameters."""
        return {
            "channel": channel_name_for(self.model_id),
            "model_id": self.model_id,
            "model_revision": self.model_revision,
            "dim": self.dim,
            "top_k": self.top_k,
            "similarity_threshold": self.similarity_threshold,
            "query_template": self.query_template,
            "task_instruction": self.task_instruction,
            "require_alias_mention": self.require_alias_mention,
            "admission_rule": SEMANTIC_ADMISSION_RULE,
            "reranker_model_id": self.reranker_model_id,
            "reranker_revision": self.reranker_revision,
            "rerank_keep": self.rerank_keep,
            "endpoint": SEMANTIC_CHANNEL_ENDPOINT,
        }


class Qwen3Reranker:
    """Qwen3-Reranker as a second, separately measured stage.

    The family scores a (query, document) pair by the probability the model
    assigns to the token ``yes`` over ``no`` at the final position, under the
    chat template published on the model card — it is a causal LM, not a
    sequence-classification head, which is exactly why the dossier rejected TEI
    as a serving path for it (0006 §2.2c).

    ``torch`` and ``transformers`` are imported inside the constructor: this
    class exists in a torch-free install and only fails when it is used.
    """

    def __init__(
        self,
        spec: RerankerSpec = QWEN3_RERANKER_0_6B,
        *,
        device: str = "cuda",
        max_length: int = 2048,
        batch_size: int = 8,
    ) -> None:
        """Load ``spec``'s pinned snapshot and prepare the yes/no scoring head."""
        try:
            import torch
            from transformers import AutoModelForCausalLM, AutoTokenizer
        except ImportError as exc:  # pragma: no cover - exercised only without extras
            raise EmbeddingBackendUnavailableError(
                "the reranker needs the optional GPU extra: `uv sync --extra gpu`"
            ) from exc
        from lantern.literature.embeddings import resolve_snapshot

        snapshot = resolve_snapshot(spec.model_id, spec.revision)
        self.spec = spec
        self.device = device
        self.max_length = max_length
        self.batch_size = batch_size
        self._torch = torch
        # Typed as Any deliberately: transformers ships no stubs the strict
        # checker can use, and unloading sets the model to None.
        self._tokenizer: Any = AutoTokenizer.from_pretrained(str(snapshot), padding_side="left")
        load_model: Any = AutoModelForCausalLM.from_pretrained
        self._model: Any = load_model(str(snapshot), dtype=getattr(torch, spec.dtype)).to(device)
        self._model.eval()
        self._token_true = self._tokenizer.convert_tokens_to_ids("yes")
        self._token_false = self._tokenizer.convert_tokens_to_ids("no")
        self._prefix = (
            "<|im_start|>system\nJudge whether the Document meets the requirements "
            "based on the Query and the Instruct provided. Note that the answer can "
            'only be "yes" or "no".<|im_end|>\n<|im_start|>user\n'
        )
        self._suffix = "<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"

    def _pair(self, instruction: str, query: str, document: str) -> str:
        return (
            f"{self._prefix}<Instruct>: {instruction}\n<Query>: {query}\n"
            f"<Document>: {document}{self._suffix}"
        )

    def score(
        self, query: str, documents: Sequence[str], *, instruction: str = RETRIEVAL_TASK_INSTRUCTION
    ) -> list[float]:
        """Return P(yes) for each ``(query, document)`` pair, in input order."""
        if not documents:
            return []
        texts = [self._pair(instruction, query, document) for document in documents]
        scores: list[float] = []
        with self._torch.inference_mode():
            for start in range(0, len(texts), self.batch_size):
                window = texts[start : start + self.batch_size]
                batch = self._tokenizer(
                    window,
                    padding=True,
                    truncation=True,
                    max_length=self.max_length,
                    return_tensors="pt",
                ).to(self.device)
                logits = self._model(**batch).logits[:, -1, :]
                pair = self._torch.stack(
                    [logits[:, self._token_false], logits[:, self._token_true]], dim=1
                )
                probabilities = self._torch.nn.functional.log_softmax(pair.float(), dim=1).exp()
                scores.extend(float(value) for value in probabilities[:, 1])
        return scores

    def peak_vram_bytes(self) -> tuple[int, int]:
        """``(max_memory_allocated, max_memory_reserved)`` since the last reset."""
        if not self.device.startswith("cuda"):  # pragma: no cover - CPU rung
            return (0, 0)
        return (
            int(self._torch.cuda.max_memory_allocated()),
            int(self._torch.cuda.max_memory_reserved()),
        )

    def unload(self) -> None:
        """Release the model and empty the CUDA cache."""
        self._model = None
        if self.device.startswith("cuda"):
            self._torch.cuda.empty_cache()


class SemanticChannel:
    """Dense retrieval over one corpus release's embedding index.

    ``sources`` is the same snapshot the lexical arm searches, so both channels
    are measured against an identical candidate pool. The embedding index is
    queried only by the model that built it: the store raises rather than joining
    vectors from a different model or dimension.
    """

    def __init__(
        self,
        *,
        store: LiteratureStore,
        duck: DuckDBStore,
        embedder: TextEmbedder,
        sources: Sequence[SourceRecord],
        config: SemanticChannelConfig | None = None,
        reranker: Qwen3Reranker | None = None,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        """Bind the channel to a store, a DuckDB catalog and a loaded embedder."""
        spec: EmbeddingModelSpec = embedder.spec
        self.config = config or SemanticChannelConfig(
            model_id=spec.model_id,
            model_revision=spec.revision,
            dim=spec.dim,
            reranker_model_id=reranker.spec.model_id if reranker is not None else None,
            reranker_revision=reranker.spec.revision if reranker is not None else None,
        )
        if (self.config.model_id, self.config.model_revision) != (spec.model_id, spec.revision):
            raise EmbeddingBackendUnavailableError(
                f"channel config pins {self.config.model_id}@{self.config.model_revision} "
                f"but the loaded embedder is {spec.model_id}@{spec.revision}: an index may "
                "only be queried by the model that built it"
            )
        self.store = store
        self.duck = duck
        self.embedder = embedder
        self.reranker = reranker
        self.corpus_release = store.corpus_release
        self._by_card_id = {
            derive_card_id(source.source_id, store.corpus_release): source for source in sources
        }
        self.corpus_size = len(self._by_card_id)
        self._now = now
        self.last_latency_seconds: float = 0.0

    @property
    def channel_name(self) -> str:
        """The named rung this channel is (never bare "semantic")."""
        return channel_name_for(self.config.model_id)

    def query_text_for(self, alias: str) -> str:
        """The frozen natural-language question for one alias."""
        return self.config.query_template.format(alias=alias)

    def _admits(self, source: SourceRecord, aliases: Sequence[str]) -> bool:
        if not self.config.require_alias_mention:
            return True
        haystack = normalize_ws(f"{source.title} {source.abstract_text or ''}")
        return any(phrase_pattern(alias).search(haystack) for alias in aliases)

    def retrieve(
        self, aliases: Sequence[str], *, executed_at: datetime
    ) -> tuple[ExecutedQuery, tuple[SemanticHit, ...]]:
        """Run the dense arm for one candidate's alias set.

        Returns the :class:`ExecutedQuery` recording what was searched (whose
        ``hit_count`` is the number of ADMITTED records, never the raw top-k) and
        the admitted hits in rank order. A backend failure is returned as a
        failed query, never raised: a checker that aborts mid-scan leaves
        candidates with no record at all, and an unrecorded failure is the one
        that gets mistaken for "nothing found".
        """
        primary = aliases[0]
        question = self.query_text_for(primary)
        started = time.perf_counter()
        try:
            vector = self.embedder.encode_queries([question])[0]
            frame = self.store.search_embeddings(
                self.duck,
                vector,
                model_id=self.config.model_id,
                model_revision=self.config.model_revision,
                top_k=self.config.top_k,
            )
        except Exception as exc:  # deliberately broad, as in the lexical live arm
            self.last_latency_seconds = time.perf_counter() - started
            return (
                ExecutedQuery(
                    query_string=question,
                    databases=(f"SEMANTIC-INDEX:{self.corpus_release}",),
                    synonym=False,
                    api_endpoint=SEMANTIC_CHANNEL_ENDPOINT,
                    result_type="semantic-dense",
                    page_size=self.config.top_k,
                    error=f"{type(exc).__name__}: {exc}",
                    executed_at=executed_at,
                ),
                (),
            )

        hits: list[SemanticHit] = []
        for rank, row in enumerate(frame.itertuples(index=False), start=1):
            similarity = 1.0 - float(cast("float", row.distance))
            if similarity < self.config.similarity_threshold:
                continue
            source = self._by_card_id.get(str(row.card_id))
            if source is None:
                # A vector whose source is not in the searched snapshot: recorded
                # by omission rather than resolved against another release.
                continue
            if not self._admits(source, aliases):
                continue
            hits.append(SemanticHit(source=source, similarity=similarity, dense_rank=rank))

        if self.reranker is not None and hits:
            documents = [
                f"{hit.source.title}\n\n{hit.source.abstract_text or ''}".strip() for hit in hits
            ]
            scores = self.reranker.score(
                question, documents, instruction=self.config.task_instruction
            )
            ordered = sorted(
                zip(hits, scores, strict=True), key=lambda pair: (-pair[1], pair[0].dense_rank)
            )
            keep = self.config.rerank_keep or len(ordered)
            hits = [
                SemanticHit(
                    source=hit.source,
                    similarity=hit.similarity,
                    dense_rank=hit.dense_rank,
                    rerank_score=score,
                    rerank_rank=position,
                )
                for position, (hit, score) in enumerate(ordered[:keep], start=1)
            ]
        self.last_latency_seconds = time.perf_counter() - started

        return (
            ExecutedQuery(
                query_string=question,
                databases=(f"SEMANTIC-INDEX:{self.corpus_release}",),
                synonym=False,
                api_endpoint=SEMANTIC_CHANNEL_ENDPOINT,
                result_type="semantic-dense",
                page_size=self.config.top_k,
                hit_count=len(hits),
                executed_at=executed_at,
            ),
            tuple(hits),
        )

    def scope_fields(self) -> dict[str, Any]:
        """The fields an enabled channel must write onto every search record."""
        return {
            "semantic_channel": "enabled",
            "semantic_channel_name": self.channel_name,
            "embedding_model_id": self.config.model_id,
            "embedding_model_revision": self.config.model_revision,
            "embedding_dim": self.config.dim,
            "embedding_corpus_size": self.corpus_size,
            "semantic_top_k": self.config.top_k,
            "semantic_similarity_threshold": self.config.similarity_threshold,
            "semantic_admission_rule": SEMANTIC_ADMISSION_RULE,
            "semantic_reranker_model_id": self.config.reranker_model_id,
            "semantic_reranker_revision": self.config.reranker_revision,
        }
