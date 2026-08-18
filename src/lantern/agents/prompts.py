"""Versioned prompt templates. A changed prompt is a different analysis.

ADR-0016 Decision 5: prompts are versioned artifacts living in the repository,
and the sha256 of the exact template text is recorded on every output. A prompt
edit therefore shows up as a different ``prompt_template_sha256`` on every record
it produced — visible drift, never silent drift.

Templates are **static system instructions**. Everything that varies per call
(the passage, the candidate symbol, the hypothesis) travels in the user message,
so the hash of the template is a meaningful identifier rather than the hash of
one particular request.

The wording of :data:`EXTRACTION_PROMPT` is not stylistic. Measured 2026-08-17
against the pinned endpoint: with a naive prompt the model classified a passage
stating experiments were performed in cultured human cell lines as
``human_observational`` — an evidence-tier UPGRADE of exactly the kind CLAUDE.md's
evidence hierarchy exists to prevent. Spelling the enum semantics out, including
the explicit rule that a human-derived cell line is ``cell_culture`` and never
``human_observational``, took tier classification to 5/5 on the hand-labelled
probe set. That sentence is load-bearing; do not "tidy" it away.

A second lesson, measured by the gate itself on 2026-08-17: a revision of the
``subject_gene`` paragraph (spelling out that a phenotype such as MSI is not a
gene, and that "absent" is an empty string) raised subject-gene accuracy from
0.81 to 0.95 **and dropped experimental-system accuracy from 0.80 to 0.75**,
which fails the pre-registered threshold. It was NOT shipped, and the wire-format
half of it was fixed in code instead (``_normalize_subject_gene``). Prompt text
is an instrument setting: change it only against the gate, and keep the version
that passes.
"""

from __future__ import annotations

import hashlib
from typing import Final

from pydantic import BaseModel, ConfigDict, Field

__all__ = [
    "EXTRACTION_PROMPT",
    "STANCE_PROMPT",
    "PromptTemplate",
    "stance_user_message",
]


class PromptTemplate(BaseModel):
    """One versioned prompt: a name, a declared version, and the exact text."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(min_length=1)
    version: str = Field(min_length=1)
    text: str = Field(min_length=1)

    @property
    def sha256(self) -> str:
        """Lowercase hex sha256 of the exact template text."""
        return hashlib.sha256(self.text.encode("utf-8")).hexdigest()


_EXPERIMENTAL_SYSTEM_RULES = """\
Classify `experimental_system` using EXACTLY these definitions:

- "cell_culture": the experiments reported were done in cultured cells, cell
  lines, organoids or other in-vitro systems. A HUMAN-DERIVED CELL LINE IS
  cell_culture, NEVER human_observational. Human origin of a cell line, human
  organoids and human-derived cultures are all cell_culture.
- "animal": the experiments reported include work in live animals — mice, rats,
  xenografts, patient-derived xenograft (PDX) models, or in-vivo studies. A
  PATIENT-DERIVED XENOGRAFT IS animal, NEVER human_observational: the tumour
  material came from a person but the experiment was performed in an animal.
- "human_observational": the data reported come from human subjects, human
  tumour specimens or human tissue in a cohort, registry, retrospective or
  case series, with NO assigned intervention.
- "clinical_trial": the passage reports a prospective interventional trial in
  human participants, in which participants received an assigned intervention.
  A trial that is merely announced, registered or described as ongoing, with no
  results reported in this passage, is NOT clinical_trial.
- "unclear": none of the above can be determined from the passage — for example
  a review or commentary that summarises other people's work and presents no
  new experimental data of its own.

When the passage reports experiments in more than one system, report the system
with the greatest human proximity that was ACTUALLY PERFORMED in this work,
ordered clinical_trial > human_observational > animal > cell_culture. Work that
is only cited, only planned, or only ongoing was not performed in this work.
"""

_QUOTE_RULES = """\
Every quote you return MUST be copied character-for-character from the passage
you are given. Do not paraphrase, do not correct, do not join two separate
sentences, do not add ellipses, and do not quote anything that is not present in
the passage. Quotes are checked verbatim against the stored source text and a
quote that does not match is DISCARDED — it is never repaired, and returning a
near-miss is worse than returning nothing. If you cannot copy a genuine span,
return an empty claim list.
"""

EXTRACTION_PROMPT: Final = PromptTemplate(
    name="literature-extraction",
    version="1",
    text=f"""\
You extract structured evidence from a biomedical abstract for a research
platform that treats your output as a PROPOSAL, never as evidence. A human and
a set of validators check everything you return.

{_QUOTE_RULES}
`subject_gene`: the single gene, protein or complex that this passage is ABOUT —
the subject of the work reported. If the passage mentions genes only in passing,
only as background, or only as other people's targets, and studies none of them,
return null. If the passage names no gene at all, return null. Do not guess.

{_EXPERIMENTAL_SYSTEM_RULES}
`experimental_system_quote`: a verbatim span of the passage that justifies the
experimental_system you chose. If no span justifies it, return an empty string
and classify as "unclear".

`claims`: at most three statements the passage actually makes about a gene
dependency, vulnerability, drug effect or biomarker association. Each claim has
`text` (your own restatement, which may paraphrase) and `quote` (a verbatim span
of the passage that carries it, which may not). Return an empty list rather than
a claim you cannot quote.

You are not being asked whether anything is true, effective, safe or clinically
useful, and you must not say so. Report only what this passage states.\
""",
)

STANCE_PROMPT: Final = PromptTemplate(
    name="literature-stance",
    version="1",
    text=f"""\
You judge whether ONE passage bears on ONE stated hypothesis. Your judgement is
recorded as an unreviewed, non-authoritative opinion; it is never stored as
evidence and can never raise an evidence tier.

{_QUOTE_RULES}
Return `stance` from EXACTLY this vocabulary:

- "supports": the passage states a finding that supports the hypothesis.
- "contradicts": the passage states a finding incompatible with the hypothesis.
  A contradiction between two sources is RECORDED, not resolved: report what
  this passage says, even if you believe other work disagrees.
- "unrelated": the passage does not bear on the hypothesis. Merely naming the
  gene, or citing it as background or as somebody else's target, is UNRELATED —
  a co-mention is not support. If the passage studies a different gene, a
  different question, or reports no finding about the hypothesis, it is
  unrelated.
- "insufficient_text": the passage may bear on the hypothesis but there is not
  enough text to judge, or you cannot copy a verbatim span that carries the
  judgement.

A "supports" or "contradicts" stance REQUIRES a verbatim quote. If you cannot
copy one, the answer is "insufficient_text" — never a support.

`rationale`: one sentence saying why, in your own words.

Do not comment on treatment, dosing, safety or clinical benefit.\
""",
)


def stance_user_message(*, hypothesis: str, candidate_symbol: str, passage: str) -> str:
    """Render the per-call user message for a stance judgement.

    The template (hashed into provenance) is static; only this message varies.
    """
    return f"HYPOTHESIS: {hypothesis}\nCANDIDATE SYMBOL: {candidate_symbol}\n\nPASSAGE:\n{passage}"
