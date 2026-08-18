"""The lexical novelty checker (M-L4): what was searched, and what came back.

Discovery Mode v1 flags every unmatched candidate ``UNCHECKED-NOVEL`` — "we did
not look". This module is what lets LANTERN stop saying that, without ever
saying "novel" on evidence it does not have. It is **CPU-only and zero-LLM**:
frozen fielded queries, a local corpus arm, a live Europe PMC arm, and a
:class:`~lantern.literature.models.NoveltySearchRecord` that writes the scope
down (dossier 0006 §4.2).

**The decision ladder**, in order, is the whole design:

1. **The frozen dossier baseline is dispositive and evaluated first**
   (0006 §4.1): a baseline match is ``KNOWN-BASELINE``. Literature can only
   add citations to it, never override it.
2. **Any query that errored** ⇒ ``NOVELTY-CHECK-FAILED``. A failure is never
   downgraded to a negative — that is exactly how a false novelty claim is
   manufactured.
3. **The symbol-ambiguity guard** (mandatory): if the ambiguity probe returns
   more than the frozen ceiling, the candidate exits ``NOVELTY-AMBIGUOUS-SYMBOL``
   for human query refinement. It is *never* silently truncated to top-N,
   because a truncated search reporting "nothing found" is a manufactured
   novelty claim (measured: ``TITLE_ABS:"SET" AND TITLE_ABS:"microsatellite
   instability"`` returns 778 hits, none about a gene called SET).
4. **A supporting claim bound to a verbatim quote** ⇒ ``KNOWN-LITERATURE``.
5. **Zero hits across every recorded query** ⇒ ``NOVELTY-CHECKED-NEGATIVE``,
   carrying the verbatim absence-of-evidence sentence.
6. **Records retrieved but no quote bindable** ⇒ ``NOVELTY-CHECK-FAILED`` with
   the reason. This is the honest resting place for "the lexical instrument
   retrieved literature it cannot read" (an abstract-less record, a symbol
   appearing only in the title): the check did not conclude, so it must not
   report a negative, and judging those records needs the review stage (M-L5).

Two arms, always both recorded. The local arm searches the corpus snapshot; the
live arm re-runs the same frozen query string against Europe PMC, because a
snapshot cannot contain a paper published after it was taken — the dossier's
"dense-only novelty trap" applies to any snapshot-only check. Each executed
query records its channel, database set, hit count (or error), and timestamp.

Nothing here calls an LLM, loads a model, or judges whether a retrieved paper
*supports* a candidate: a lexical co-mention is a bibliographic fact, and stance
is M-L5's job (:class:`~lantern.literature.models.StanceRecord`).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from lantern.literature.models import (
    NOVELTY_ABSENCE_SENTENCE,
    NOVELTY_SCOPE_VERSIONS,
    Claim,
    EvidenceCard,
    ExecutedQuery,
    NoveltyOutcome,
    NoveltySearchRecord,
    SourceRecord,
    derive_card_id,
    derive_search_id,
    normalize_ws,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Sequence

    from lantern.datasets.literature.client import EuropePmcClient
    from lantern.discover.config import NoveltyBaseline, NoveltyBaselineEntry
    from lantern.literature.seed import SeedCardSet
    from lantern.literature.semantic import SemanticChannel

__all__ = [
    "CHECKER_ASSERTED_BY",
    "LIVE_ARM_DISABLED_NOTE",
    "LIVE_ARM_ENDPOINT",
    "LOCAL_ARM_ENDPOINT",
    "LOCAL_ARM_NOTE",
    "SEMANTIC_ARM_ENABLED_NOTE",
    "SEMANTIC_ASSERTED_BY",
    "LocalCorpus",
    "NoveltyCheckConfig",
    "NoveltyCheckConfigError",
    "NoveltyCheckResult",
    "NoveltyChecker",
    "NoveltyQueryError",
    "NoveltyQueryTemplate",
    "SemanticChannelSpec",
    "load_novelty_config",
    "parse_query",
    "phrase_pattern",
]

#: Fields the local query evaluator understands. An unknown field is an ERROR
#: here, deliberately: Europe PMC returns 0 hits for a typo'd field name with no
#: error at all (dossier §3.6 trap 1), and a silent empty result set is
#: indistinguishable from a real negative. Locally we refuse instead.
_KNOWN_FIELDS: Final = frozenset({"TITLE_ABS", "TITLE", "ABSTRACT", "SRC", "PUB_TYPE"})

#: Placeholder every query template must contain.
ALIAS_PLACEHOLDER: Final = "{alias}"

#: Pseudo-endpoint recorded for the local arm, so a scope reader can tell which
#: instrument produced a hit count without decoding the query string.
LOCAL_ARM_ENDPOINT: Final = "local-corpus://literature/sources.parquet"
LIVE_ARM_ENDPOINT: Final = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"

#: How the local arm differs from the live one, recorded rather than assumed
#: equivalent.
LOCAL_ARM_NOTE: Final = (
    "The local arm evaluates the SAME frozen query string against the stored "
    "corpus snapshot with a restricted boolean evaluator: phrase matching is "
    "case-insensitive with word boundaries over the stored title and abstract "
    "(TITLE_ABS), the source database (SRC) and publication types (PUB_TYPE). "
    "It is an approximation of Europe PMC's own indexing, not a reimplementation "
    "of it: stemming, synonym expansion and full-text indexing are absent. Local "
    "and live hit counts are recorded separately and never summed into a single "
    "'the literature says' number."
)

#: What is lost when the live arm is switched off, stated rather than assumed.
LIVE_ARM_DISABLED_NOTE: Final = (
    "LIVE ARM DISABLED: only the local corpus snapshot was searched, so nothing "
    "published or indexed after that snapshot could be retrieved, and the "
    "symbol-ambiguity ceiling — calibrated against live Europe PMC hit counts — "
    "is being compared against snapshot-sized counts. The resulting error is "
    "toward KNOWN and toward INCONCLUSIVE, never toward a false negative, but a "
    "NOVELTY-CHECKED-NEGATIVE recorded in this mode has the narrower scope this "
    "note describes."
)

#: ``asserted_by`` on every claim this module builds. The claim is a mechanical
#: co-mention statement; the quote is a verbatim span of the stored abstract.
CHECKER_ASSERTED_BY: Final = (
    "lantern.literature.novelty (M-L4 lexical checker: fielded query retrieval "
    "plus verbatim quote extraction — zero LLM, no stance judged)"
)

#: ``asserted_by`` on claims bound to records the DENSE channel returned. The
#: quote test that produced them is the lexical one, unchanged.
SEMANTIC_ASSERTED_BY: Final = (
    "lantern.literature.novelty (M-L6 semantic recall channel: dense-embedding "
    "retrieval plus the SAME verbatim quote extraction as the lexical arm — zero "
    "LLM, no stance judged, similarity never treated as evidence)"
)

_LOCAL_CHANNEL: Final = "local"
_LIVE_CHANNEL: Final = "live"
_SEMANTIC_CHANNEL: Final = "semantic"

#: What an ENABLED semantic channel adds, and what it deliberately does not.
#: Written onto every result whose check ran with the dense arm on.
SEMANTIC_ARM_ENABLED_NOTE: Final = (
    "SEMANTIC ARM ENABLED: in addition to every frozen lexical query, a dense "
    "recall channel searched the same corpus snapshot by embedding similarity. "
    "It only ADDS retrieved records — it never removes, replaces or reorders a "
    "lexical result, the frozen baseline stays dispositive, and an admitted dense "
    "hit still has to pass the SAME verbatim-quote test as a lexical hit before it "
    "becomes a card. Similarity is a retrieval signal and is never an evidence "
    "signal. The channel's model, revision, dimension, depth, threshold and "
    "admission rule are recorded on the search record."
)

_TOKEN_RE: Final = re.compile(r'\s*(\(|\)|"[^"]*"|[A-Za-z_]+:|AND\b|OR\b|[^\s()]+)')
#: A symbol may only contain characters that are safe inside a quoted query
#: term: no quotes, parentheses or boolean operators, which would rewrite the
#: query rather than fill in its subject.
_SAFE_ALIAS_RE: Final = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ./_+-]*")
_SENTENCE_SPLIT_RE: Final = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9(])")
_MAX_QUOTE_CHARS: Final = 600
#: Embedded markup (preprint abstracts carry raw XML/JATS tags). A quoted
#: sentence containing tags is avoided where a clean one exists — the quote
#: must read as prose — but never rewritten: stripping tags would break the
#: verbatim-substring guarantee.
_MARKUP_RE: Final = re.compile(r"</?[A-Za-z][^<>]*>")
#: Placeholder used when parsing a template to harvest its context phrases.
_TEMPLATE_PROBE_ALIAS: Final = "LANTERNTEMPLATEPROBE"
#: Term-block reference syntax inside a template in the check config YAML.
_BLOCK_RE: Final = re.compile(r"\{block:([A-Za-z0-9_-]+)\}")


class NoveltyQueryError(ValueError):
    """A frozen query template is unparseable or uses an unknown field."""


class NoveltyCheckConfigError(ValueError):
    """A novelty-check config file is missing, malformed, or self-inconsistent."""


# --- the restricted fielded query language ---------------------------------


@dataclass(frozen=True)
class _FieldTerm:
    field: str
    value: str

    def matches(self, source: SourceRecord) -> bool:
        """Whether ``source`` satisfies this field term."""
        if self.field == "SRC":
            return source.source_db.strip().upper() == self.value.strip().upper()
        if self.field == "PUB_TYPE":
            return any(
                pub_type.strip().lower() == self.value.strip().lower()
                for pub_type in source.pub_type_list
            )
        haystacks: list[str] = []
        if self.field in {"TITLE_ABS", "TITLE"}:
            haystacks.append(source.title)
        if self.field in {"TITLE_ABS", "ABSTRACT"}:
            haystacks.append(source.abstract_text or "")
        pattern = phrase_pattern(self.value)
        return any(pattern.search(normalize_ws(text)) for text in haystacks)


@dataclass(frozen=True)
class _BoolTerm:
    operator: Literal["AND", "OR"]
    children: tuple[_FieldTerm | _BoolTerm, ...]

    def matches(self, source: SourceRecord) -> bool:
        """Whether ``source`` satisfies this boolean node."""
        if self.operator == "AND":
            return all(child.matches(source) for child in self.children)
        return any(child.matches(source) for child in self.children)


_Node = _FieldTerm | _BoolTerm


def phrase_pattern(phrase: str) -> re.Pattern[str]:
    """Case-insensitive, word-bounded phrase matcher (so ``SET`` never hits ``SETD2``).

    Public because the semantic channel must admit records with the SAME matcher
    the lexical arm uses: two channels applying two different notions of "the
    symbol appears" would not be comparable on the recall measurement that
    decides whether the dense channel ships.
    """
    return re.compile(
        rf"(?<![0-9A-Za-z]){re.escape(normalize_ws(phrase))}(?![0-9A-Za-z])",
        re.IGNORECASE,
    )


def _tokenize(query: str) -> list[str]:
    tokens: list[str] = []
    position = 0
    while position < len(query):
        match = _TOKEN_RE.match(query, position)
        if match is None:
            raise NoveltyQueryError(f"cannot tokenize query at offset {position}: {query!r}")
        tokens.append(match.group(1))
        position = match.end()
    return tokens


def parse_query(query: str) -> _Node:
    """Parse a restricted fielded Europe PMC query into an evaluable tree.

    Supported: ``FIELD:"phrase"``, ``FIELD:token``, ``AND``, ``OR`` and
    parentheses, with ``FIELD`` drawn from :data:`_KNOWN_FIELDS`. Mixing ``AND``
    and ``OR`` at one level without parentheses is REFUSED rather than resolved
    by a precedence rule the query's author may not have intended.
    """
    tokens = _tokenize(query)
    if not tokens:
        raise NoveltyQueryError(f"empty query: {query!r}")
    node, index = _parse_expression(tokens, 0, query)
    if index != len(tokens):
        raise NoveltyQueryError(f"unexpected token {tokens[index]!r} in query {query!r}")
    return node


def _parse_expression(tokens: list[str], index: int, query: str) -> tuple[_Node, int]:
    children: list[_Node] = []
    operators: set[str] = set()
    node, index = _parse_atom(tokens, index, query)
    children.append(node)
    while index < len(tokens) and tokens[index] in {"AND", "OR"}:
        operators.add(tokens[index])
        if len(operators) > 1:
            raise NoveltyQueryError(
                f"query {query!r} mixes AND and OR at one level; parenthesize the "
                "intended grouping rather than relying on operator precedence"
            )
        node, index = _parse_atom(tokens, index + 1, query)
        children.append(node)
    if len(children) == 1:
        return children[0], index
    operator = "AND" if "AND" in operators else "OR"
    return _BoolTerm(operator=operator, children=tuple(children)), index  # type: ignore[arg-type]


def _parse_atom(tokens: list[str], index: int, query: str) -> tuple[_Node, int]:
    if index >= len(tokens):
        raise NoveltyQueryError(f"query ends after an operator: {query!r}")
    token = tokens[index]
    if token == "(":
        node, index = _parse_expression(tokens, index + 1, query)
        if index >= len(tokens) or tokens[index] != ")":
            raise NoveltyQueryError(f"unbalanced parentheses in query {query!r}")
        return node, index + 1
    if token.endswith(":"):
        field = token[:-1].upper()
        if field not in _KNOWN_FIELDS:
            raise NoveltyQueryError(
                f"unknown query field {field!r} in {query!r}: Europe PMC returns 0 "
                "hits for an unknown field with no error, so an empty result set "
                f"would be indistinguishable from a real negative. Known fields: "
                f"{sorted(_KNOWN_FIELDS)}"
            )
        if index + 1 >= len(tokens):
            raise NoveltyQueryError(f"field {field} has no value in query {query!r}")
        value = tokens[index + 1]
        if value.startswith('"') and value.endswith('"'):
            value = value[1:-1]
        if value in {"AND", "OR", "(", ")"} or not value:
            raise NoveltyQueryError(f"field {field} has no value in query {query!r}")
        return _FieldTerm(field=field, value=value), index + 2
    raise NoveltyQueryError(
        f"unfielded term {token!r} in query {query!r}: fielded queries are "
        "mandatory (unfielded retrieval was measured to be worthless on this corpus)"
    )


# --- frozen check configuration --------------------------------------------


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class NoveltyQueryTemplate(_Strict):
    """One frozen query template, with the alias placeholder and its purpose.

    ``purpose="ambiguity"`` marks the symbol-ambiguity probe: the broad query
    whose hit count is compared against the frozen ceiling. ``purpose="evidence"``
    templates are the ones whose hits are read for supporting claims.
    """

    id: str = Field(min_length=1)
    purpose: Literal["evidence", "ambiguity"]
    template: str = Field(min_length=1)
    databases: tuple[str, ...] = ("MED", "PMC", "PPR")
    note: str = Field(min_length=1)

    def render(self, alias: str) -> str:
        """Return the query string for ``alias`` (the only substitution made)."""
        return self.template.replace(ALIAS_PLACEHOLDER, alias)

    @model_validator(mode="after")
    def _check_template(self) -> NoveltyQueryTemplate:
        if ALIAS_PLACEHOLDER not in self.template:
            raise NoveltyCheckConfigError(
                f"query template {self.id!r} does not contain {ALIAS_PLACEHOLDER}: a "
                "template that ignores the candidate symbol searches for something else"
            )
        # Parse with a placeholder symbol: unknown fields and unparenthesized
        # AND/OR mixes are rejected at LOAD time, not at scan time.
        parse_query(self.render("PLACEHOLDER"))
        return self


class SemanticChannelSpec(_Strict):
    """Frozen parameters of the OPTIONAL dense recall channel, from the study YAML.

    Retrieval depth, similarity threshold, the query template and the pinned
    model revisions are research parameters, so they live in the version-
    controlled contract and are copied verbatim onto every search record. A
    checker release that changes any of them changes its recorded scope and
    therefore needs a new ``scope_version``.
    """

    model_id: str = Field(min_length=1)
    model_revision: str = Field(min_length=1)
    dim: int = Field(ge=1)
    top_k: int = Field(ge=1)
    similarity_threshold: float = Field(ge=-1.0, le=1.0)
    query_template: str = Field(min_length=1)
    task_instruction: str = Field(min_length=1)
    require_alias_mention: bool = True
    reranker_model_id: str | None = None
    reranker_revision: str | None = None
    rerank_keep: int | None = Field(default=None, ge=1)
    note: str = Field(min_length=1)

    @model_validator(mode="after")
    def _check_spec(self) -> SemanticChannelSpec:
        if ALIAS_PLACEHOLDER not in self.query_template:
            raise NoveltyCheckConfigError(
                f"semantic query template does not contain {ALIAS_PLACEHOLDER}: a "
                "template that ignores the candidate symbol searches for something else"
            )
        if (self.reranker_model_id is None) != (self.reranker_revision is None):
            raise NoveltyCheckConfigError(
                "a reranker is pinned by id AND revision together, or not at all"
            )
        return self


class NoveltyCheckConfig(_Strict):
    """The frozen contract of one novelty-checker release.

    Research parameters live here, in a version-controlled YAML — never in code
    and never composed at run time, because a query composed at run time makes
    the search scope unreproducible (0006 §4.2). The LLM's allowed role is to
    PROPOSE term blocks that a human freezes into this file; nothing in this
    module lets a model write a query.
    """

    schema_version: Literal[1]
    check_id: str = Field(min_length=1)
    scope_version: str = Field(min_length=1)
    corpus_release: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}-\d+$")
    #: Named term blocks the YAML defines once and templates reference as
    #: ``{block:NAME}``. Expanded by :func:`load_novelty_config` BEFORE
    #: validation, so the templates stored here are always the fully expanded
    #: strings that were executed; the blocks are kept for the record. Defining
    #: the MSI block once makes the ambiguity probe a superset of the evidence
    #: probes it gates BY CONSTRUCTION rather than by copy discipline.
    term_blocks: dict[str, str] = Field(default_factory=dict)
    synonym: bool
    result_type: str = "lite"
    page_size: int = Field(default=25, ge=1, le=1000)
    ambiguity_ceiling: int = Field(ge=0)
    ambiguity_rationale: str = Field(min_length=1)
    date_window: str = Field(min_length=1)
    max_cards_per_candidate: int = Field(ge=1)
    templates: tuple[NoveltyQueryTemplate, ...] = Field(min_length=1)
    aliases: dict[str, tuple[str, ...]] = Field(default_factory=dict)
    alias_source: str = Field(min_length=1)
    alias_coverage_gap: str = Field(min_length=1)
    #: The M-L6 dense channel. ``None`` = lexical only, which is the default and
    #: a complete check in its own right (0006 §4.4: only the semantic recall
    #: channel degrades, and it degrades loudly).
    semantic: SemanticChannelSpec | None = None
    notes: tuple[str, ...] = ()

    @property
    def ambiguity_template(self) -> NoveltyQueryTemplate:
        """The single symbol-ambiguity probe."""
        return next(t for t in self.templates if t.purpose == "ambiguity")

    @property
    def evidence_templates(self) -> tuple[NoveltyQueryTemplate, ...]:
        """The templates whose hits are read for supporting claims."""
        return tuple(t for t in self.templates if t.purpose == "evidence")

    def aliases_for(self, symbol: str) -> tuple[str, ...]:
        """Symbol plus its declared aliases, de-duplicated, symbol first."""
        declared = self.aliases.get(symbol, ())
        seen: list[str] = [symbol]
        for alias in declared:
            if alias not in seen:
                seen.append(alias)
        return tuple(seen)

    @model_validator(mode="after")
    def _check_config(self) -> NoveltyCheckConfig:
        if self.scope_version not in NOVELTY_SCOPE_VERSIONS:
            raise NoveltyCheckConfigError(
                f"scope_version {self.scope_version!r} is not registered in "
                f"NOVELTY_SCOPE_VERSIONS {sorted(NOVELTY_SCOPE_VERSIONS)}: a checker "
                "release registers its scope string before it can record a search"
            )
        ambiguity = [t for t in self.templates if t.purpose == "ambiguity"]
        if len(ambiguity) != 1:
            raise NoveltyCheckConfigError(
                f"exactly one 'ambiguity' template is required (got {len(ambiguity)}): "
                "the symbol-ambiguity guard is mandatory, and two ceilings would be "
                "two different scopes"
            )
        if not [t for t in self.templates if t.purpose == "evidence"]:
            raise NoveltyCheckConfigError("at least one 'evidence' template is required")
        ids = [template.id for template in self.templates]
        if len(set(ids)) != len(ids):
            raise NoveltyCheckConfigError(f"duplicate template ids: {sorted(ids)}")
        # The scope string and the parameters must agree: a contract naming a
        # semantic scope with no semantic block (or the reverse) would record a
        # scope it did not search.
        declares_semantic = "semantic" in self.scope_version
        if declares_semantic and self.semantic is None:
            raise NoveltyCheckConfigError(
                f"scope_version {self.scope_version!r} names a semantic scope but the "
                "config carries no `semantic:` block: the recorded scope would claim a "
                "channel that was never parameterised"
            )
        if not declares_semantic and self.semantic is not None:
            raise NoveltyCheckConfigError(
                f"scope_version {self.scope_version!r} is a lexical scope but the config "
                "carries a `semantic:` block: register a semantic scope_version instead "
                "of widening a scope silently"
            )
        bad_aliases = sorted(
            {
                alias
                for symbol, aliases in self.aliases.items()
                for alias in (symbol, *aliases)
                if not _SAFE_ALIAS_RE.fullmatch(alias)
            }
        )
        if bad_aliases:
            raise NoveltyCheckConfigError(
                f"alias table contains symbols that cannot be substituted into a "
                f"quoted query term: {bad_aliases}. Quotes, parentheses and boolean "
                "operators would change the query's meaning rather than its subject."
            )
        return self


def _expand_term_blocks(template: str, blocks: dict[str, str], *, path: Path) -> str:
    """Replace every ``{block:NAME}`` reference with its named term block."""

    def _substitute(match: re.Match[str]) -> str:
        name = match.group(1)
        if name not in blocks:
            raise NoveltyCheckConfigError(
                f"template in {path} references undefined term block {name!r}; "
                f"defined blocks: {sorted(blocks)}"
            )
        return blocks[name]

    return _BLOCK_RE.sub(_substitute, template)


def load_novelty_config(path: Path) -> NoveltyCheckConfig:
    """Load and validate a novelty-check config YAML.

    Term blocks (``term_blocks``) are expanded into the templates HERE, before
    validation, so the validated config always carries the exact query strings
    that will execute while the shared blocks remain single-sourced in the
    frozen file.
    """
    if not path.is_file():
        raise NoveltyCheckConfigError(f"novelty check config not found: {path}")
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise NoveltyCheckConfigError(f"invalid YAML in {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise NoveltyCheckConfigError(f"novelty check config must be a mapping: {path}")
    blocks = raw.get("term_blocks") or {}
    if not isinstance(blocks, dict) or not all(
        isinstance(key, str) and isinstance(value, str) for key, value in blocks.items()
    ):
        raise NoveltyCheckConfigError(f"term_blocks must map block names to strings: {path}")
    templates = raw.get("templates")
    if isinstance(templates, list):
        for template in templates:
            if isinstance(template, dict) and isinstance(template.get("template"), str):
                template["template"] = _expand_term_blocks(template["template"], blocks, path=path)
    try:
        return NoveltyCheckConfig.model_validate(raw)
    except ValueError as exc:
        raise NoveltyCheckConfigError(f"invalid novelty check config {path}: {exc}") from exc


# --- the local corpus arm ---------------------------------------------------


class LocalCorpus:
    """The stored corpus snapshot, searchable with the frozen query strings.

    Deliberately dumb and deterministic: no ranking, no scoring, no model. A
    query either matches a stored record or it does not, and the matched records
    come back in a fixed order (newest first, then source id) so two runs over
    the same snapshot produce identical output.
    """

    def __init__(self, sources: Iterable[SourceRecord], *, corpus_release: str) -> None:
        """Index ``sources`` (already validated store records) for one release."""
        self.corpus_release = corpus_release
        self.sources: tuple[SourceRecord, ...] = tuple(
            sorted(
                sources,
                key=lambda source: (
                    _sort_date(source.first_publication_date),
                    source.source_id,
                ),
                reverse=True,
            )
        )

    def __len__(self) -> int:
        return len(self.sources)

    def search(self, query: str) -> tuple[SourceRecord, ...]:
        """Return every stored record matching ``query`` (newest first)."""
        node = parse_query(query)
        return tuple(source for source in self.sources if node.matches(source))


def _sort_date(value: str | None) -> str:
    """Sortable publication date; missing dates sort last under reverse order."""
    return value or ""


# --- results ----------------------------------------------------------------


@dataclass(frozen=True)
class NoveltyCheckResult:
    """One candidate's outcome, with the record that makes it auditable."""

    symbol: str
    outcome: NoveltyOutcome
    search: NoveltySearchRecord
    note: str
    cards: tuple[EvidenceCard, ...] = ()
    seed_card_keys: tuple[str, ...] = ()
    baseline_entry_gene: str | None = None
    baseline_entry_class: str | None = None
    #: True iff at least one attached quote-bound claim comes from a record
    #: RETRIEVED by this run's queries. Curated seed-set attachments are
    #: reported separately (``seed_cards_attached``) so a curated citation can
    #: never be read as a retrieval result.
    retrieval_corroborated: bool = False
    seed_cards_attached: bool = False
    ambiguity_max_hits: int = 0
    local_hits: int = 0
    live_hits: int = 0
    hits_not_attached: int = 0
    previous_flag: str | None = None
    live_arm: bool = False
    #: Whether the OPTIONAL M-L6 dense channel ran for this candidate.
    semantic_arm: bool = False
    #: Records ADMITTED by the dense channel (post-threshold, post-admission
    #: rule), summed over aliases. Never merged with the lexical counts.
    semantic_hits: int = 0
    #: Cards built from records ONLY the dense channel returned.
    semantic_only_cards: tuple[str, ...] = ()
    semantic_claim_ids: tuple[str, ...] = ()
    #: True when EVERY supporting claim came from the dense arm — the weakest
    #: form of KNOWN-LITERATURE, surfaced rather than buried.
    semantic_only_basis: bool = False
    #: card_id -> recall channel that produced it ("local" or "semantic"), so a
    #: reader can tell which arm earned each citation (0006 §2.3: record which
    #: arm surfaced each card, or a false novelty claim cannot be traced back to
    #: a missed-recall arm).
    card_channels: dict[str, str] = field(default_factory=dict)
    #: source_id -> cosine similarity for dense hits. A RETRIEVAL signal only.
    semantic_similarity: dict[str, float] = field(default_factory=dict)

    @property
    def citations(self) -> tuple[str, ...]:
        """Source ids of every card attached to this outcome, in order."""
        return tuple(card.source.source_id for card in self.cards)

    def as_dict(self) -> dict[str, Any]:
        """JSON-compatible result (the search record is emitted in full)."""
        return {
            "candidate_gene": self.symbol,
            "previous_novelty_flag": self.previous_flag,
            "novelty_flag": self.outcome,
            "novelty_note": self.note,
            "baseline_entry_gene": self.baseline_entry_gene,
            "baseline_entry_class": self.baseline_entry_class,
            "retrieval_corroborated": self.retrieval_corroborated,
            "seed_cards_attached": self.seed_cards_attached,
            "ambiguity_max_hits": self.ambiguity_max_hits,
            "local_arm_hits": self.local_hits,
            "live_arm": "enabled" if self.live_arm else "disabled",
            "live_arm_note": None if self.live_arm else LIVE_ARM_DISABLED_NOTE,
            "live_arm_hits": self.live_hits,
            "semantic_arm": "enabled" if self.semantic_arm else "disabled",
            "semantic_arm_note": SEMANTIC_ARM_ENABLED_NOTE if self.semantic_arm else None,
            "semantic_arm_admitted_hits": self.semantic_hits,
            "semantic_only_card_ids": list(self.semantic_only_cards),
            "semantic_only_claim_ids": list(self.semantic_claim_ids),
            "semantic_only_basis": self.semantic_only_basis,
            "hits_not_attached_as_cards": self.hits_not_attached,
            "seed_card_keys": list(self.seed_card_keys),
            "literature_support": [
                {
                    "source_id": card.source.source_id,
                    "title": card.source.title,
                    "journal": card.source.journal_title,
                    "first_publication_date": card.source.first_publication_date,
                    "doi": card.source.doi,
                    "pmid": card.source.pmid,
                    "pmcid": card.source.pmcid,
                    "source_url": card.source.source_url,
                    "recall_channel": self.card_channels.get(card.card_id, "seed-set"),
                    "semantic_similarity": self.semantic_similarity.get(card.source.source_id),
                    "evidence_tier": card.tier_display,
                    "tier_mechanical": card.tier_mechanical,
                    "may_satisfy_evidence_layer": card.may_satisfy_evidence_layer,
                    "license_class": card.source.license_class,
                    "claims": [
                        {
                            "claim_id": claim.claim_id,
                            "text": claim.text,
                            "quote": claim.quote,
                            "quote_section": claim.quote_locator.section,
                            "assertion_method": claim.assertion_method,
                            "asserted_by": claim.asserted_by,
                        }
                        for claim in card.claims
                    ],
                }
                for card in self.cards
            ],
            "novelty_search_record": self.search.model_dump(mode="json"),
        }


# --- the checker ------------------------------------------------------------


class NoveltyChecker:
    """Evaluates one candidate symbol against the frozen baseline and the corpus.

    ``client`` is optional: without it the live arm is skipped and the omission
    is recorded on every search record (a degraded scope is written down, never
    silent). ``now`` is injectable so a check is reproducible under test.
    """

    def __init__(
        self,
        config: NoveltyCheckConfig,
        *,
        corpus: LocalCorpus,
        baseline: NoveltyBaseline | None = None,
        seed_cards: SeedCardSet | None = None,
        client: EuropePmcClient | None = None,
        semantic: SemanticChannel | None = None,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        """Wire the checker to its frozen config, corpus, baseline and arms.

        ``semantic`` is the OPTIONAL M-L6 dense recall channel and defaults to
        ``None`` — the lexical checker is complete without it, and every search
        record says which state it ran in.
        """
        if corpus.corpus_release != config.corpus_release:
            raise NoveltyCheckConfigError(
                f"config pins corpus release {config.corpus_release!r} but the local "
                f"corpus is {corpus.corpus_release!r}: a checked scope names the "
                "snapshot it searched"
            )
        self.config = config
        self.corpus = corpus
        self.baseline = baseline
        self.seed_cards = seed_cards
        self.client = client
        self.semantic = semantic
        if semantic is not None and semantic.corpus_release != corpus.corpus_release:
            raise NoveltyCheckConfigError(
                f"semantic channel indexes release {semantic.corpus_release!r} but the "
                f"local corpus is {corpus.corpus_release!r}: two channels must search "
                "the same snapshot or their hit counts are not comparable"
            )
        self._now = now if now is not None else (lambda: datetime.now(UTC))
        self._context_patterns = _template_context_patterns(config)

    # -- arms -----------------------------------------------------------

    def _local_query(
        self, template: NoveltyQueryTemplate, alias: str
    ) -> tuple[ExecutedQuery, tuple[SourceRecord, ...]]:
        query = template.render(alias)
        try:
            hits = self.corpus.search(query)
        except NoveltyQueryError as exc:
            return (
                ExecutedQuery(
                    query_string=query,
                    databases=(f"LOCAL-CORPUS:{self.corpus.corpus_release}",),
                    synonym=self.config.synonym,
                    api_endpoint=LOCAL_ARM_ENDPOINT,
                    result_type="local-lexical",
                    error=str(exc),
                    executed_at=self._now(),
                ),
                (),
            )
        return (
            ExecutedQuery(
                query_string=query,
                databases=(f"LOCAL-CORPUS:{self.corpus.corpus_release}",),
                synonym=self.config.synonym,
                api_endpoint=LOCAL_ARM_ENDPOINT,
                result_type="local-lexical",
                page_size=len(self.corpus),
                hit_count=len(hits),
                executed_at=self._now(),
            ),
            hits,
        )

    def _live_query(
        self, template: NoveltyQueryTemplate, alias: str, client: EuropePmcClient
    ) -> ExecutedQuery:
        query = template.render(alias)
        try:
            page = client.search(
                query,
                result_type=self.config.result_type,
                page_size=self.config.page_size,
                synonym=self.config.synonym,
            )
        except Exception as exc:  # deliberately broad: ANY transport or decode
            # failure is recorded as a failed query (which forces
            # NOVELTY-CHECK-FAILED) rather than raised, because a checker that
            # aborts mid-scan leaves candidates with no record at all — and a
            # failure that never reaches the record is the one that could be
            # mistaken for "nothing found".
            return ExecutedQuery(
                query_string=query,
                databases=template.databases,
                synonym=self.config.synonym,
                api_endpoint=LIVE_ARM_ENDPOINT,
                result_type=self.config.result_type,
                page_size=self.config.page_size,
                error=f"{type(exc).__name__}: {exc}",
                executed_at=self._now(),
            )
        return ExecutedQuery(
            query_string=query,
            databases=template.databases,
            synonym=self.config.synonym,
            api_endpoint=LIVE_ARM_ENDPOINT,
            api_version=page.api_version,
            result_type=self.config.result_type,
            page_size=self.config.page_size,
            hit_count=page.hit_count,
            # Observed on the response, never asserted: the client threads the
            # transport's final status through the decoded page.
            http_status=page.http_status,
            executed_at=self._now(),
        )

    # -- claim binding --------------------------------------------------

    def _card_from_hit(
        self,
        source: SourceRecord,
        aliases: Sequence[str],
        *,
        channel: str = _LOCAL_CHANNEL,
    ) -> EvidenceCard | None:
        """Build a co-mention card for one retrieved record, or ``None``.

        ``None`` means no verbatim span containing the symbol could be quoted
        from the stored text — which is recorded as an unbound retrieval, never
        discarded and never counted as "nothing found".

        ``channel`` names the recall arm that returned the record. The QUOTE TEST
        IS IDENTICAL for every channel: a dense hit earns a card on the same
        verbatim-span rule as a lexical one, so a similarity score can never
        upgrade an outcome by itself.
        """
        quote = _first_sentence_with_alias(source, aliases, self._context_patterns)
        if quote is None:
            return None
        card_id = derive_card_id(source.source_id, self.corpus.corpus_release)
        mechanical = source.mechanical_tier
        if channel == _SEMANTIC_CHANNEL:
            text = (
                f"Co-mention retrieved by the SEMANTIC (dense-embedding) recall "
                f"channel: Europe PMC record {source.source_id} mentions "
                f"{aliases[0]} in its title or abstract, and its stored text was "
                "ranked similar to the frozen MSI-dependency retrieval query by the "
                "pinned local embedding model. The record did NOT match the frozen "
                "lexical query. This is a bibliographic fact about what has been "
                "published, NOT a judgement that the record supports the candidate "
                "— no stance has been assigned (review stage M-L5), and the "
                "similarity score is a retrieval signal only."
            )
            asserted_by = SEMANTIC_ASSERTED_BY
        else:
            text = (
                f"Lexical co-mention only: Europe PMC record {source.source_id} "
                f"mentions {aliases[0]} in its title or abstract together with the "
                "frozen query's MSI and dependency terms. This is a bibliographic "
                "fact about what has been published, NOT a judgement that the "
                "record supports the candidate — no stance has been assigned "
                "(review stage M-L5)."
            )
            asserted_by = CHECKER_ASSERTED_BY
        claim = Claim.from_source(
            source=source,
            card_id=card_id,
            text=text,
            quote=quote,
            assertion_method="source_verbatim",
            asserted_by=asserted_by,
            cancer_types=(),
        )
        return EvidenceCard(
            card_id=card_id,
            corpus_release=self.corpus.corpus_release,
            source=source,
            claims=(claim,),
            tier_assigned=mechanical,
            tier_method="source_metadata" if mechanical is not None else None,
            tier_asserted_by=(
                "mechanical (Europe PMC source metadata)" if mechanical is not None else None
            ),
            # An unjudged lexical co-mention can never satisfy an evidence
            # layer, whatever its mechanical tier says about the source.
            is_comention_only=True,
            created_at=self._now(),
        )

    # -- the check ------------------------------------------------------

    def check(
        self, symbol: str, *, run_id: str, previous_flag: str | None = None
    ) -> NoveltyCheckResult:
        """Run every frozen query for ``symbol`` and return its recorded outcome."""
        config = self.config
        aliases = config.aliases_for(symbol)
        baseline_entry = self.baseline.match(symbol) if self.baseline is not None else None

        queries: list[ExecutedQuery] = []
        local_hits: dict[str, SourceRecord] = {}
        ambiguity_hits: list[int] = []
        local_hit_total = 0
        live_hit_total = 0
        evidence_hit_total = 0

        for template in config.templates:
            is_ambiguity = template.purpose == "ambiguity"
            for alias in aliases:
                executed, hits = self._local_query(template, alias)
                queries.append(executed)
                local_hit_total += executed.hit_count or 0
                if is_ambiguity:
                    ambiguity_hits.append(executed.hit_count or 0)
                else:
                    evidence_hit_total += executed.hit_count or 0
                    for hit in hits:
                        local_hits.setdefault(hit.source_id, hit)
                if self.client is not None:
                    live = self._live_query(template, alias, self.client)
                    queries.append(live)
                    live_hit_total += live.hit_count or 0
                    if is_ambiguity:
                        ambiguity_hits.append(live.hit_count or 0)
                    else:
                        evidence_hit_total += live.hit_count or 0

        # The OPTIONAL dense arm, run after every lexical query and recorded as
        # additional ExecutedQuery rows. It contributes retrieved records; it
        # removes nothing, and its hits go through the same quote test below.
        semantic_sources: dict[str, SourceRecord] = {}
        semantic_similarity: dict[str, float] = {}
        semantic_hit_total = 0
        if self.semantic is not None:
            for alias in aliases:
                executed, dense_hits = self.semantic.retrieve(
                    (alias, *(a for a in aliases if a != alias)), executed_at=self._now()
                )
                queries.append(executed)
                semantic_hit_total += executed.hit_count or 0
                evidence_hit_total += executed.hit_count or 0
                for dense in dense_hits:
                    semantic_sources.setdefault(dense.source.source_id, dense.source)
                    semantic_similarity.setdefault(dense.source.source_id, dense.similarity)

        # Curated seed cards first (their claims are human-selected verbatim
        # spans), then retrieved records the seed set does not already cover.
        # The two populations are kept apart end to end: the card budget caps
        # RETRIEVED cards only, and the outcome note states each count
        # separately, so a curated citation is never read as a retrieval.
        seed_matches = self.seed_cards.cards_for_symbol(symbol) if self.seed_cards else ()
        seed_keys = tuple(spec.key for spec, _card in seed_matches)
        seed_cards_matched: list[EvidenceCard] = [card for _spec, card in seed_matches]
        attached: list[EvidenceCard] = list(seed_cards_matched)
        attached_ids = {card.source.source_id for card in attached}
        retrieved_cards: list[EvidenceCard] = []
        semantic_cards: list[EvidenceCard] = []
        card_channels: dict[str, str] = {}
        unbound = 0
        for source_id, source in local_hits.items():
            if source_id in attached_ids:
                continue
            if len(retrieved_cards) >= config.max_cards_per_candidate:
                break
            card = self._card_from_hit(source, aliases)
            if card is None:
                unbound += 1
                continue
            retrieved_cards.append(card)
            attached.append(card)
            attached_ids.add(source_id)
            card_channels[card.card_id] = _LOCAL_CHANNEL
        # Dense-only hits get their OWN budget rather than competing for the
        # lexical one: otherwise a lexically rich candidate would silently hide
        # every record the new channel contributed, which is the one thing this
        # milestone has to be able to see.
        for source_id, source in semantic_sources.items():
            if source_id in attached_ids or source_id in local_hits:
                continue
            if len(semantic_cards) >= config.max_cards_per_candidate:
                break
            card = self._card_from_hit(source, aliases, channel=_SEMANTIC_CHANNEL)
            if card is None:
                unbound += 1
                continue
            semantic_cards.append(card)
            attached.append(card)
            attached_ids.add(source_id)
            card_channels[card.card_id] = _SEMANTIC_CHANNEL
        not_attached = len(
            [hit for hit in {**local_hits, **semantic_sources} if hit not in attached_ids]
        )

        seed_claim_ids = tuple(
            claim.claim_id for card in seed_cards_matched for claim in card.claims
        )
        retrieved_claim_ids = tuple(
            claim.claim_id for card in (*retrieved_cards, *semantic_cards) for claim in card.claims
        )
        semantic_claim_ids = tuple(
            claim.claim_id for card in semantic_cards for claim in card.claims
        )
        supporting_claim_ids = tuple(claim.claim_id for card in attached for claim in card.claims)
        ambiguity_max = max(ambiguity_hits) if ambiguity_hits else 0
        failed = [query for query in queries if query.failed]

        outcome, note, keep_claims = self._decide(
            symbol=symbol,
            baseline_entry=baseline_entry,
            failed=failed,
            ambiguity_max=ambiguity_max,
            retrieved_claim_ids=retrieved_claim_ids,
            seed_claim_ids=seed_claim_ids,
            semantic_claim_ids=semantic_claim_ids,
            total_hits=sum(query.hit_count or 0 for query in queries),
            evidence_hits=evidence_hit_total,
            unbound=unbound,
        )
        if not keep_claims:
            attached = []
            supporting_claim_ids = ()
            retrieved_claim_ids = ()
            semantic_claim_ids = ()
            seed_claim_ids = ()
            seed_keys = ()
            card_channels = {}
        else:
            if semantic_claim_ids and self.semantic is not None:
                note = (
                    f"{note} Recall channels behind the attached claims: "
                    f"{len(semantic_claim_ids)} from the dense arm, "
                    f"{len(retrieved_claim_ids) - len(semantic_claim_ids)} from the "
                    f"frozen lexical queries, {len(seed_claim_ids)} curated seed-set."
                )
            if seed_keys:
                note = (
                    f"{note} Seed-set cards attached (M-L3 curated records LANTERN already "
                    f"holds for this symbol, not necessarily returned by this run's "
                    f"queries): {', '.join(seed_keys)}."
                )

        # A failed query is visible on EVERY outcome, not only on
        # NOVELTY-CHECK-FAILED: a dispositive baseline match with a partly
        # failed scope must still say so.
        failure_detail: str | None = None
        if outcome == "NOVELTY-CHECK-FAILED":
            failure_detail = note
        elif failed:
            failure_detail = (
                f"{len(failed)} of the frozen queries did not complete; the outcome "
                f"{outcome} is unaffected (the frozen baseline is dispositive) but "
                f"the recorded scope is partial. First failure: {failed[0].error}"
            )

        search = NoveltySearchRecord(
            search_id=derive_search_id(run_id, symbol, config.scope_version),
            run_id=run_id,
            candidate_symbol=symbol,
            aliases_searched=aliases,
            alias_coverage_gaps=(config.alias_coverage_gap,),
            queries=tuple(queries),
            date_window=config.date_window,
            corpus_release=config.corpus_release,
            scope_version=config.scope_version,
            scope_sentence=NOVELTY_ABSENCE_SENTENCE,
            outcome=outcome,
            ambiguity_ceiling=config.ambiguity_ceiling,
            **(
                self.semantic.scope_fields()
                if self.semantic is not None
                else {"semantic_channel": "disabled"}
            ),
            supporting_claim_ids=supporting_claim_ids,
            baseline_entry_gene=baseline_entry.gene if baseline_entry is not None else None,
            failure_detail=failure_detail,
            searched_at=self._now(),
        )
        return NoveltyCheckResult(
            symbol=symbol,
            outcome=outcome,
            search=search,
            note=note,
            cards=tuple(attached),
            seed_card_keys=seed_keys,
            baseline_entry_gene=baseline_entry.gene if baseline_entry is not None else None,
            baseline_entry_class=(
                baseline_entry.entry_class if baseline_entry is not None else None
            ),
            retrieval_corroborated=bool(retrieved_claim_ids),
            seed_cards_attached=bool(seed_claim_ids),
            ambiguity_max_hits=ambiguity_max,
            local_hits=local_hit_total,
            live_hits=live_hit_total,
            hits_not_attached=not_attached,
            previous_flag=previous_flag,
            live_arm=self.client is not None,
            semantic_arm=self.semantic is not None,
            semantic_hits=semantic_hit_total,
            semantic_only_cards=tuple(card.card_id for card in semantic_cards),
            semantic_claim_ids=semantic_claim_ids,
            semantic_only_basis=bool(semantic_claim_ids)
            and not seed_claim_ids
            and len(semantic_claim_ids) == len(retrieved_claim_ids),
            card_channels=dict(card_channels),
            semantic_similarity={
                source_id: round(value, 6) for source_id, value in semantic_similarity.items()
            },
        )

    def _decide(
        self,
        *,
        symbol: str,
        baseline_entry: NoveltyBaselineEntry | None,
        failed: Sequence[ExecutedQuery],
        ambiguity_max: int,
        retrieved_claim_ids: Sequence[str],
        seed_claim_ids: Sequence[str],
        semantic_claim_ids: Sequence[str],
        total_hits: int,
        evidence_hits: int,
        unbound: int,
    ) -> tuple[NoveltyOutcome, str, bool]:
        """Apply the decision ladder; returns (outcome, note, keep attached claims).

        ``retrieved_claim_ids`` are claims bound to records this run's queries
        actually returned; ``seed_claim_ids`` are curated M-L3 seed-set claims
        attached by symbol. Every note states the two populations separately —
        conflating them would report a curated citation as a retrieval result.
        """
        ceiling = self.config.ambiguity_ceiling
        supporting_claim_ids = (*seed_claim_ids, *retrieved_claim_ids)
        if baseline_entry is not None:
            corroboration_parts: list[str] = []
            if retrieved_claim_ids:
                corroboration_parts.append(
                    f"the search retrieved {len(retrieved_claim_ids)} quote-bound "
                    "claim(s) from records returned by this run's queries"
                )
            if seed_claim_ids:
                corroboration_parts.append(
                    f"{len(seed_claim_ids)} curated seed-set claim(s) (M-L3 records "
                    "LANTERN already holds for this symbol) were also attached"
                )
            corroboration = (
                " Additionally, " + "; ".join(corroboration_parts) + ". Citations can "
                "only ADD to a baseline match, never override it."
                if corroboration_parts
                else ""
            )
            failure_note = (
                f" NOTE: {len(failed)} of the frozen queries did not complete, so the "
                f"recorded search scope is PARTIAL (first failure: {failed[0].error}). "
                "The outcome is unaffected because the frozen baseline is dispositive."
                if failed
                else ""
            )
            return (
                "KNOWN-BASELINE",
                (
                    f"KNOWN-BASELINE: {symbol} matches the frozen dossier baseline entry "
                    f"{baseline_entry.gene!r} ({baseline_entry.entry_class.replace('_', ' ')}) "
                    "and must not be reported as a discovery. The baseline is evaluated "
                    f"first and is dispositive (0006 §4.1).{corroboration}{failure_note}"
                ),
                True,
            )
        if failed:
            return (
                "NOVELTY-CHECK-FAILED",
                (
                    f"NOVELTY-CHECK-FAILED: {len(failed)} of the frozen queries did not "
                    "complete, so the scope is incomplete and no negative may be "
                    f"reported. First failure: {failed[0].error}"
                ),
                False,
            )
        if ambiguity_max > ceiling:
            return (
                "NOVELTY-AMBIGUOUS-SYMBOL",
                (
                    f"NOVELTY-AMBIGUOUS-SYMBOL: the ambiguity probe returned "
                    f"{ambiguity_max} hits, above the frozen ceiling of {ceiling}. The "
                    "symbol is too ambiguous for a lexical check to be precise, and the "
                    "search is NOT truncated to a readable top-N — a truncated search "
                    "reporting 'nothing found' is how a false novelty claim is made. "
                    "Queued for human query refinement."
                ),
                False,
            )
        if supporting_claim_ids:
            population_parts: list[str] = []
            lexical_claim_ids = [
                claim_id
                for claim_id in retrieved_claim_ids
                if claim_id not in set(semantic_claim_ids)
            ]
            if lexical_claim_ids:
                population_parts.append(
                    f"the frozen LEXICAL queries retrieved {len(lexical_claim_ids)} "
                    "quote-bound claim(s) mentioning this symbol in the frozen "
                    "MSI/dependency context"
                )
            if semantic_claim_ids:
                # Stated separately and never merged with the lexical population:
                # a dense hit satisfied a DIFFERENT retrieval condition (topical
                # similarity inside the MSI x dependency corpus snapshot), not the
                # frozen phrase condition, and a note that implied otherwise would
                # be exactly the silent upgrade this channel must not perform.
                population_parts.append(
                    f"the SEMANTIC channel retrieved {len(semantic_claim_ids)} "
                    "quote-bound claim(s) naming this symbol inside the MSI x "
                    "dependency corpus snapshot. Those records did NOT satisfy the "
                    "frozen lexical phrase condition: their MSI/dependency context "
                    "was NOT lexically verified in the quoted span, and a topical "
                    "similarity score is not a statement about the paper's subject"
                )
            if seed_claim_ids:
                population_parts.append(
                    f"{len(seed_claim_ids)} curated seed-set claim(s) (M-L3 records "
                    "LANTERN already holds for this symbol) were attached — curated "
                    "citations, not retrieval results of this run"
                )
            semantic_only = (
                bool(semantic_claim_ids) and not lexical_claim_ids and not seed_claim_ids
            )
            basis_warning = (
                " BASIS IS SEMANTIC-ONLY: every supporting claim came from the dense "
                "channel, so this outcome rests on a topical match plus a symbol "
                "mention, with NO lexical confirmation that the record concerns this "
                "symbol in an MSI/dependency context. Treat it as the weakest form of "
                "KNOWN-LITERATURE and as a priority case for the M-L5 review stage, "
                "which is what can actually judge whether the record says anything "
                "about this candidate."
                if semantic_only
                else ""
            )
            return (
                "KNOWN-LITERATURE",
                (
                    "KNOWN-LITERATURE: " + "; ".join(population_parts) + ". This is a "
                    "bibliographic fact — records quoted, not judged to support the "
                    f"candidate (no stance stage runs in M-L4).{basis_warning}"
                ),
                True,
            )
        if total_hits == 0:
            return (
                "NOVELTY-CHECKED-NEGATIVE",
                (
                    "NOVELTY-CHECKED-NEGATIVE: every frozen query completed and returned "
                    "zero hits in both arms. " + NOVELTY_ABSENCE_SENTENCE
                ),
                True,
            )
        return (
            "NOVELTY-CHECK-FAILED",
            (
                f"NOVELTY-CHECK-FAILED (inconclusive, NOT an error): the frozen queries "
                f"retrieved {total_hits} hit(s) — {evidence_hits} from the evidence probes "
                f"and the remainder from the ambiguity probe — but the lexical instrument "
                f"bound no verbatim quote ({unbound} retrieved record(s) carried no "
                "quotable span containing the symbol, and the live arm can return records "
                "the local snapshot does not hold, whose text this release never fetches). "
                "Records exist and LANTERN has not read them, so the check did not "
                "conclude; an inconclusive check is never downgraded to a negative. These "
                "records need the review stage (M-L5)."
            ),
            False,
        )


def _collect_text_phrases(node: _Node, phrases: set[str]) -> None:
    """Walk a parsed query tree collecting the text-field phrases it searches."""
    if isinstance(node, _FieldTerm):
        if node.field in {"TITLE_ABS", "TITLE", "ABSTRACT"}:
            phrases.add(node.value)
        return
    for child in node.children:
        _collect_text_phrases(child, phrases)


def _template_context_patterns(config: NoveltyCheckConfig) -> tuple[re.Pattern[str], ...]:
    """Phrase patterns for every non-alias text term the frozen templates search.

    Used to prefer a quoted sentence that carries the CONTEXT that made the
    record match (an MSI or dependency term), not just the bare symbol — a
    sentence mentioning only the symbol can contradict the very match it is
    cited for.
    """
    phrases: set[str] = set()
    for template in config.templates:
        _collect_text_phrases(parse_query(template.render(_TEMPLATE_PROBE_ALIAS)), phrases)
    phrases.discard(_TEMPLATE_PROBE_ALIAS)
    return tuple(phrase_pattern(phrase) for phrase in sorted(phrases))


def _first_sentence_with_alias(
    source: SourceRecord,
    aliases: Sequence[str],
    context_patterns: Sequence[re.Pattern[str]] = (),
) -> str | None:
    """Return the best abstract sentence containing any alias, verbatim.

    The returned span is a substring of the stored abstract, so it validates as
    a verbatim quote by construction. Overlong sentences are refused rather than
    truncated mid-phrase: a clipped quote is not the source's sentence.

    Preference order (each tier falls back to the next only when empty):

    1. alias + a frozen-query context term (MSI/dependency block) + no markup;
    2. alias + no markup;
    3. alias + a context term (markup present — some preprint abstracts carry
       raw tags in every sentence);
    4. the first alias sentence at all (the pre-fix behaviour).

    Sentences carrying markup are AVOIDED, never rewritten: stripping tags
    would break the verbatim-substring guarantee.
    """
    abstract = source.abstract_text
    if not abstract:
        return None
    alias_patterns = [phrase_pattern(alias) for alias in aliases]
    candidates = [
        sentence.strip()
        for sentence in _SENTENCE_SPLIT_RE.split(abstract)
        if sentence.strip() and len(sentence.strip()) <= _MAX_QUOTE_CHARS
    ]
    alias_sentences = [
        sentence
        for sentence in candidates
        if any(pattern.search(sentence) for pattern in alias_patterns)
    ]
    if not alias_sentences:
        return None

    def has_context(sentence: str) -> bool:
        return any(pattern.search(sentence) for pattern in context_patterns)

    def is_prose(sentence: str) -> bool:
        return _MARKUP_RE.search(sentence) is None

    for keep in (
        lambda sentence: is_prose(sentence) and has_context(sentence),
        is_prose,
        has_context,
    ):
        for sentence in alias_sentences:
            if keep(sentence):
                return sentence
    return alias_sentences[0]
