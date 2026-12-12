"""Deterministic citation verification.

The reader model is asked to cite clause numbers from the retrieved context.
A 1B-class model cannot be trusted to do that reliably on its own: in testing
it cited "Section 3.2.9" for a buffer-zone rule that actually lives in clause
3.3.2, and invented a "farms under 4 hectares" waiver that appears in no
document. Both answers were fluent and confident.

This module makes citation correctness a property of the *system* rather than
of the model. It verifies, without any model involvement, that:

  1. every clause/section number the answer cites labels an actual rule in the
     *raw* retrieved rule text, and that the answer reproduces a verbatim span
     of that rule; and
  2. every quantity-with-unit the answer asserts (e.g. "4 hectares",
     "15 metres") sits inside the clause block of a citation that passed (1).

Anything that fails can then be turned into an honest refusal instead of a
fabrication. This check is deliberately conservative: it can only *reject*
claims, never invent them, so a false refusal costs one refusal while a false
pass costs a wrong rule.

`chunks` passed to :func:`verify_answer` must be the chunk contents themselves
— no pipeline header, no metadata label, no page number. A verifier that reads
its own prompt scaffolding can be fooled by it: the `Doc 1 -> Clause 1` false
pass came from `[Doc 1 | aco | 2023 | p86]` matching a citation that appeared
in no rule text at all.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable, List, Optional, Sequence

# ---------------------------------------------------------------------------
# Citation extraction
# ---------------------------------------------------------------------------

# A citation is a number the answer explicitly attributes to the document.
# Requiring an attributing word ("section", "clause", ...) keeps ordinary
# numbers ("5 metres", "12 months") out of the citation set.
_CITE_PREFIXES = (
    r"section|sections|clause|clauses|annex|annexes|article|articles|"
    r"part|parts|schedule|schedules|standard|para|paragraph|§|sec\.?"
)
_CITATION_RE = re.compile(
    rf"(?:{_CITE_PREFIXES})\s*[:.]?\s*\[?\s*(\d+(?:\.\d+)*)\s*\]?",
    re.IGNORECASE,
)

# A clause in square brackets with no attributing word: "[7.2.2]". Requiring a
# dot keeps "[2023]" and "[Document 1]" out.
_BRACKETED_CITATION_RE = re.compile(r"\[\s*(\d+\.\d+(?:\.\d+)*)\s*\]")

# A line that starts with a clause number, e.g. "4.7.19 — Buffer zones...".
# Require digits on both sides of the first dot so a list marker ("1. Do not")
# cannot match, and reject a leading quantity ("2.5 kg ...").
_LEADING_CITATION_RE = re.compile(
    r"(?m)^\s*(\d+\.\d+(?:\.\d+)*)\s+"
    r"(?!(?:metre|meter|hectare|ha|acre|acres|year|month|day|week|weeks|hour|hours|kg|kilogram|gram|litre|liter|ml|millilitre|milliliter|percent|%|degree|celsius|ppm|tonne|tonnes))",
    re.IGNORECASE,
)

# Numbers written with a unit, used for "traceable quantity" checks. We only
# treat these as *checkable claims* when they are requirements (metres, hectares,
# years, months, kg, %, days) rather than incidental counts.
_UNIT_WORDS = (
    "metre|metres|meter|meters|m|hectare|hectares|ha|year|years|month|months|"
    "day|days|kg|kilogram|kilograms|gram|grams|g|litre|litres|liter|liters|l|"
    "percent|%|degree|degrees|celsius"
)
_QUANTITY_RE = re.compile(
    rf"(\d+(?:[.,]\d+)?)\s*({_UNIT_WORDS})\b",
    re.IGNORECASE,
)

# Units that are too generic to be worth verifying on their own (e.g. "3 years"
# is a meaningful claim, but a bare "1" near "m" is usually noise).
_STOP_UNITS = {"m", "l", "g", "s"}


def normalise_number(value: str) -> str:
    """Canonicalise a numeric literal for comparison ('4.0' -> '4')."""
    value = value.replace(",", "").strip()
    try:
        as_float = float(value)
    except ValueError:
        return value
    if as_float.is_integer():
        return str(int(as_float))
    return str(as_float)


def _number_variants(number: str) -> set:
    """Forms of a number that should count as 'present' in text.

    Handles the two ways standards documents write quantities: digits and
    spelled-out small numbers. Only digits are matched here; spelled-out
    handling is intentionally omitted because false negatives produce a safe
    refusal, whereas guessing wrong would produce a fabricated pass.
    """
    normalised = normalise_number(number)
    variants = {normalised}
    if "." in normalised:
        # "4.0" / "4.5" style — also accept the raw literal.
        variants.add(normalised.rstrip("0").rstrip("."))
    return {v for v in variants if v}


def extract_citations(text: str) -> List[str]:
    """Return clause/section numbers attributed by the answer, in order.

    >>> extract_citations("Buffer zones are covered in Section 3.3.2.")
    ['3.3.2']
    >>> extract_citations("At least 5 metres, per clause 3.3.2 and 3.3.3.")
    ['3.3.2', '3.3.3']
    """
    found: List[tuple] = []
    for pattern in (_CITATION_RE, _BRACKETED_CITATION_RE, _LEADING_CITATION_RE):
        for match in pattern.finditer(text or ""):
            found.append((match.start(), match.group(1)))
    out: List[str] = []
    for _, number in sorted(found):
        if number not in out:
            out.append(number)
    return out


def extract_quantities(text: str) -> List[tuple]:
    """Return (number, unit) requirement-like quantities asserted by the answer.

    Bare single-letter units are dropped as too noisy to verify.
    """
    out: List[tuple] = []
    for match in _QUANTITY_RE.finditer(text or ""):
        number, unit = match.group(1), match.group(2).lower()
        if unit in _STOP_UNITS:
            continue
        pair = (normalise_number(number), unit)
        if pair not in out:
            out.append(pair)
    return out


# ---------------------------------------------------------------------------
# Verification
# ---------------------------------------------------------------------------


def _citation_pattern(number: str) -> "re.Pattern[str]":
    """Token-boundary matcher for a clause number.

    A plain substring test is not enough: citing "3.3" would match inside
    "3.3.2" and inside unrelated text like "13.35". We require token
    boundaries and reject the case where the number is merely the prefix of a
    longer dotted number.
    """
    return re.compile(rf"(?<![\d.]){re.escape(number)}(?![\d.])")


# ---------------------------------------------------------------------------
# Clause blocks and verbatim span matching
# ---------------------------------------------------------------------------

# The answer must reproduce at least this many content words, contiguously and
# verbatim, from the clause block that contains the citation. Five is low
# enough that a genuine quote from a one-line rule passes, and high enough that
# a paraphrase, a heading, or a lone clause number cannot.
MIN_SPAN_CONTENT_TOKENS = 5

# A citation consisting of one bare number ("Clause 1", "Article 12") is too
# weak to ground a rule: a "1" is indistinguishable from a table row, a page
# number or a document index. There is deliberately no `Article N` carve-out.
_BARE_CITATION_RE = re.compile(r"^\d+$")

# Function words ignored when *counting* the span's content tokens. They are
# never removed from the matched text: the span the answer must contain is the
# block's own token sequence, contiguous and in order, so a dropped negation
# cannot hide behind a bag-of-words overlap. Negations ("not", "no", "nor")
# and modals ("shall", "must") are deliberately absent from this list — they
# are exactly the words that reverse a rule.
_STOPWORDS = frozenset(
    """
    a about above after again against all am an and any are as at be because
    been before being below between both but by could did do does doing down
    during each few for from further had has have having he her here hers
    herself him himself his how i if in into is it its itself just me more
    most my myself of off on once or other ought our ours ourselves out over
    own same she should so some such than that the their theirs them
    themselves then there these they this those through to too under until up
    very was we were what when where which while who whom why will with would
    you your yours yourself yourselves
    """.split()
)

# PDF extraction wraps prose at the column width and emits list items (and
# table cells) as their own physical lines. Attribution is therefore
# block-based: a block starts at the line that carries the clause marker and
# runs through the following lines until the next line that opens a new dotted
# clause marker, or the end of the chunk.
_LINE_SPLIT_RE = re.compile(r"[\r\n]+")
_TOKEN_SPLIT_RE = re.compile(r"[^0-9a-z]+")

# A line that opens a new dotted clause: "4.7.20 ...", "[3.3.1 ...]", or a
# heading that is only the marker ("[4.1]", "4.7.20."). Reusing
# `_LEADING_CITATION_RE` for the unbracketed form keeps a wrapped quantity row
# ("2.5 kg of copper ...") from being mistaken for a clause boundary.
_BRACKETED_CLAUSE_LINE_RE = re.compile(r"^\s*\[\s*(\d+\.\d+(?:\.\d+)*)\s+")
_BARE_CLAUSE_LINE_RE = re.compile(
    r"^\s*\[?\s*(\d+\.\d+(?:\.\d+)*)\s*[.:]?\s*\]?\s*$"
)

# The pipeline's own excerpt header ("[Doc 1 | aco | 2023 | p34 | clause
# 4.7.18]"). `verify_answer()` is documented to receive raw chunk text, but a
# caller that passes the header must not let it open, extend or satisfy a
# clause block: that header was the source of the `Doc 1 -> Clause 1` false
# pass, and of a metadata-inherited clause label.
_HEADER_LINE_RE = re.compile(r"^\s*\[\s*Doc\b[^\]]*\]\s*$", re.IGNORECASE)


def _leading_clause_number(line: str) -> Optional[str]:
    """Return the clause number `line` itself opens, or None.

    None means the line does not start a new clause: wrapped prose, a list
    item, a table row, or a mid-line cross-reference to another clause.
    """
    match = (
        _LEADING_CITATION_RE.match(line)
        or _BRACKETED_CLAUSE_LINE_RE.match(line)
        or _BARE_CLAUSE_LINE_RE.match(line)
    )
    return match.group(1) if match else None


def _clause_windows(number: str, text: str) -> List[str]:
    """Clause blocks of `text` in which `number` occurs as a standalone marker.

    A block is the whole clause, not the sentence that happens to carry the
    number. It starts at the matching line and continues through wrapped prose
    and list items until the next line that opens a new dotted clause marker,
    or the end of the chunk. It never crosses that marker (clause 4.7.20's text
    cannot support 4.7.19) and never crosses a chunk (chunks are processed one
    at a time). That is what makes a quantity in the clause's own second
    sentence, or a quote of one of its list items, attributable to the clause
    while a neighbouring clause's quantity is not.
    """
    pattern = _citation_pattern(number)
    lines = [
        line.strip()
        for line in _LINE_SPLIT_RE.split(text or "")
        if line.strip() and not _HEADER_LINE_RE.match(line)
    ]
    blocks: List[str] = []
    for start, line in enumerate(lines):
        if not pattern.search(line):
            continue
        leading = _leading_clause_number(line)
        if leading is not None and leading != number:
            # The number is only a cross-reference inside a different clause;
            # that clause's rule text must not become this citation's support.
            continue
        end = start + 1
        while end < len(lines) and _leading_clause_number(lines[end]) is None:
            end += 1
        blocks.append("\n".join(lines[start:end]))
    return blocks


def _tokens(text: str) -> List[str]:
    """Normalise to comparable tokens: case-fold, strip punctuation, collapse.

    Deliberately no stemming and no synonyms: the answer must quote the rule,
    not paraphrase it. Curly quotes and hyphens collapse with all other
    punctuation, so they never turn a genuine quote into a mismatch.
    """
    return _TOKEN_SPLIT_RE.sub(" ", (text or "").casefold()).split()


def _is_content_token(token: str) -> bool:
    """A word that carries meaning for the span check (not a stopword/number)."""
    return len(token) > 1 and token.isalpha() and token not in _STOPWORDS


def _sequence_in(needle: Sequence[str], haystack: Sequence[str]) -> bool:
    size = len(needle)
    if not size or size > len(haystack):
        return False
    first = needle[0]
    for start in range(len(haystack) - size + 1):
        if haystack[start] == first and list(haystack[start:start + size]) == list(needle):
            return True
    return False


def _contains_content_span(block: str, answer_tokens: Sequence[str]) -> bool:
    """True when the answer contains a verbatim run of content tokens.

    The run must be contiguous in both the clause block and the answer and must
    cover at least :data:`MIN_SPAN_CONTENT_TOKENS` content tokens, but it is
    matched as the block's own token sequence (stopwords included), so
    "shall not apply" can never be satisfied by "shall apply".
    """
    block_tokens = _tokens(block)
    if not block_tokens or not answer_tokens:
        return False
    content_positions = [
        index for index, token in enumerate(block_tokens) if _is_content_token(token)
    ]
    if len(content_positions) < MIN_SPAN_CONTENT_TOKENS:
        return False
    for start in range(len(content_positions) - MIN_SPAN_CONTENT_TOKENS + 1):
        first = content_positions[start]
        last = content_positions[start + MIN_SPAN_CONTENT_TOKENS - 1]
        if _sequence_in(block_tokens[first:last + 1], answer_tokens):
            return True
    return False


def _quantity_in_window(number: str, unit: str, block: str) -> bool:
    """True when `number`+`unit` occurs inside the clause `block`.

    The number and the unit may be separated by up to three words ("no less
    than 5 metres" is adjacent; OCR occasionally inserts a parenthetical
    gloss), but they must be in the same block: a quantity elsewhere in the
    chunk — in a neighbouring clause — does not support the citation.
    """
    lowered = block.lower()
    unit_pattern = r"%" if unit == "%" else rf"\b{re.escape(unit)}\b"
    for variant in _number_variants(number):
        pattern = re.compile(
            rf"(?<![\d.]){re.escape(variant)}(?![\d.])\s*(?:\S+\s+){{0,3}}{unit_pattern}",
            re.IGNORECASE,
        )
        if pattern.search(lowered):
            return True
    return False


_NOT_COVERED_RE = re.compile(r"^\s*Not covered\s*[—-]", re.IGNORECASE)


def is_not_covered(answer: str) -> bool:
    """True only for the literal first-line refusal contract.

    This is deliberately a prefix test, not a content classifier: an assertive
    answer that happens to mention a certifier or "not covered" must not evade
    the citation gate.
    """
    return bool(_NOT_COVERED_RE.match(answer or ""))


@dataclass
class CitationCheck:
    """Outcome of verifying one answer against its retrieved context."""

    citations: List[str] = field(default_factory=list)
    unsupported_citations: List[str] = field(default_factory=list)
    quantities: List[tuple] = field(default_factory=list)
    unsupported_quantities: List[tuple] = field(default_factory=list)
    has_context: bool = False

    @property
    def ok(self) -> bool:
        """True when every checkable claim is traceable to the context.

        An answer with no citations at all is not a verification failure here —
        `no_citation` reports that separately so it can be tracked as a metric
        rather than silently treated as grounded.
        """
        if not self.has_context:
            return False
        return not self.unsupported_citations and not self.unsupported_quantities

    @property
    def no_citation(self) -> bool:
        return self.has_context and not self.citations

    def reason(self) -> str:
        """Short human-readable explanation of the first failure, if any."""
        if not self.has_context:
            return "no retrieved context to ground the answer"
        if self.unsupported_citations:
            return (
                "cited "
                + ", ".join(self.unsupported_citations)
                + " which is not attributable in the retrieved rule text"
            )
        if self.unsupported_quantities:
            pairs = ", ".join(f"{n} {u}" for n, u in self.unsupported_quantities)
            return f"asserted {pairs} which is not attributable to a cited rule"
        return "ok"


def verify_answer(answer: str, chunks: Sequence[str]) -> CitationCheck:
    """Verify an answer against the *raw* rule text of the retrieved chunks.

    `chunks` are the chunk contents themselves — not the pipeline's
    `_context_text()` (header included) and not a metadata label. Only text a
    reader could have read as a rule may accept a citation; a citation is never
    accepted from `Doc 1`, a page number or a table label.

    Each extracted citation is checked in order:

      1. a bare single-component number ("Clause 1", "Clause 3") is refused
         outright for an assertive answer — there is no `Article N` carve-out;
      2. the number must occur in a raw chunk on token boundaries (so "3.3"
         does not match inside "3.3.2" or "13.35");
      3. the clause block around the number is taken: the marker's line plus
         the following lines of the same clause (wrapped prose, list items),
         stopping at the next line that opens a new dotted clause marker;
      4. the answer must contain a contiguous, verbatim run of at least
         :data:`MIN_SPAN_CONTENT_TOKENS` content tokens from that block
         (case-folded, punctuation stripped, no stemming/synonyms).

    A quantity is accepted only when its number+unit occurs inside a block of
    a citation that survived all four checks. "Present somewhere in the chunk"
    is no longer grounding: wrong-clause attribution, a quantity from a
    neighbouring clause and a header-only match all become refusals.

    False refusals are the accepted cost of this check; a false pass emits a
    fabricated rule. `Not covered —` and the pipeline's low-confidence path are
    unchanged (they are handled by the caller, not here).
    """
    if isinstance(chunks, str):
        # Guard: a bare string would otherwise be iterated character by
        # character, silently making every check meaningless.
        raise TypeError(
            "verify_answer() expects a sequence of chunk strings, not a single string"
        )
    usable = [c for c in (chunks or []) if c and c.strip()]
    check = CitationCheck(has_context=bool(usable))
    check.citations = extract_citations(answer)
    check.quantities = extract_quantities(answer)

    if not check.has_context:
        # Nothing to verify against; anything asserted is unsupported.
        check.unsupported_citations = list(check.citations)
        check.unsupported_quantities = list(check.quantities)
        return check

    answer_tokens = _tokens(answer)
    supported_blocks: List[str] = []

    for number in check.citations:
        if _BARE_CITATION_RE.match(number):
            # "Clause 1" / "Article 12": too weak to ground a rule, and the
            # exact shape that matched the prompt's own `Doc 1` header.
            check.unsupported_citations.append(number)
            continue
        blocks = [b for chunk in usable for b in _clause_windows(number, chunk)]
        if not blocks:
            check.unsupported_citations.append(number)
            continue
        quoting = [b for b in blocks if _contains_content_span(b, answer_tokens)]
        if not quoting:
            # The clause number exists but the answer does not quote its rule:
            # wrong-clause attribution (e.g. citing the GMO clause for a
            # buffer-zone answer).
            check.unsupported_citations.append(number)
            continue
        supported_blocks.extend(quoting)

    for number, unit in check.quantities:
        if not any(_quantity_in_window(number, unit, b) for b in supported_blocks):
            check.unsupported_quantities.append((number, unit))

    return check


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------


def citation_precision(checks: Iterable[CitationCheck]) -> float:
    """Fraction of all cited clauses that were attributable in context.

    This is the headline citation metric: 1.0 means the model never cited a
    clause whose rule it did not quote from the excerpts. It is computed over
    citations, not answers, so answers that cite nothing do not inflate it.
    """
    total = 0
    good = 0
    for check in checks:
        total += len(check.citations)
        good += len(check.citations) - len(check.unsupported_citations)
    return good / total if total else 1.0


def fabrication_rate(checks: Iterable[CitationCheck]) -> float:
    """Fraction of answers containing at least one untraceable claim.

    This is the metric the release gate is set on: it must be 0.
    """
    checks = list(checks)
    if not checks:
        return 0.0
    bad = sum(1 for c in checks if c.unsupported_citations or c.unsupported_quantities)
    return bad / len(checks)
