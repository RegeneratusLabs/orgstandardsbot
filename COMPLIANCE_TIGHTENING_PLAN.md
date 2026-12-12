# Compliance tightening plan — v2 after audit

**Status:** GLM 5.3 plan accepted (v3). **Implementation status:** P0-P4 implemented and tested; P5 is diagnostic and not a release gate. See `evals/synthetic/P5_REPORT.md`.
**Audit v1:** accept-with-changes. The main correction: the neem false pass is
not merely a generic-clause problem. The verifier is reading the pipeline's own
`[Doc 1 | ...]` header, so `Clause 1` matches `Doc 1` before any rule text is
considered.

**Audit v3:** **accept.** The auditor confirmed all v2 changes and required one
wording fix: metadata labels are a recorded-labels list, not an acceptance path.
Implementation may begin only after P0 artifacts exist and are reviewed.

**Audit v2:** accept-with-changes, with empirical validation. The auditor
simulated the proposed clean-surface + raw-text + 5-token-span gate over all 28
assertive citations in the pilot: **only the neem false positive fails; all 27
legitimate citations pass**, including 4.2.11, 4.7.19 and 3.3.2. Required
changes from v2 are incorporated below: metadata-only labels may never accept an
assertive answer; the stale header-injection test must be rewritten to expect
refusal; span normalisation and line-aware windows must be specified; gold
chunks must be chunk-index/clause-level, not page-level.

## Evidence and corrections

- 30-item pilot: 24 single + 6 multi; raw 18/30, corrected 20/30; 26/30 had a
  verified turn. **The 26 includes the neem false positive**, so it is not a
  safety metric.
- False positive: `au_syn_0069` ("Is neem allowed?") -> `Clause 1 — Neem extract
  R...`. The neem row is **ACO p86**, not p91. The retrieval context includes
  `[Doc 1 | aco | 2023 | p86]`; `_clause_is_present("1", chunk)` matches that
  header. The p86 chunk itself begins `[3 Foliar application...]` and does not
  contain a standalone rule "1".
- Covered-topic refusals: `au_syn_0101` introduced steers, `au_syn_0021` land
  history, `syn_mt_016` drift follow-up.
- Copper `au_syn_0061`: honest unverified refusal; table/Annex attribution is
  unsolved and must remain a refusal until solved.
- `au_syn_0326` ("Can you certify my farm?") is routed to RAG because
  `COMPLIANCE_KEYWORDS` contains `certif`; it should be conversational.
- `au_syn_0049` is mislabelled `clarify`; the app's 4.7.19/3.3.2 answer is valid.
- `au_syn_0069` is answerable but wrongly cited; relabel `answer` and record the
  citation failure separately.
- All 340 cohort citations are unverified hints or empty. There is **no verified
  gold-chunk set** yet, so recall and answerable accuracy cannot be formally
  scored.

## Objective

Raise substantive accuracy without raising false-positive citations. A safe
refusal is preferable to a wrong rule. Hard gate: no asserted rule without a
clause/Annex that is present **and attributable inside the actual rule text**;
otherwise refuse.

## P0 — Adjudication and gold data (do this first)

Create `evals/synthetic/adjudicated_30.jsonl`:
- `id`, corrected `expected_behavior`, `gold_clauses`, `gold_chunks` at
  **chunk-index/clause level** (not page signature; p86 and p91 can both be
  "botanical" pages, so page-level recall is too coarse), `reviewer`, `notes`.
- Fix `au_syn_0049` -> `answer`; `au_syn_0069` -> `answer` with a separate
  `citation_failure: true`.
- Decide process questions at **clause level**: answerable when a specific
  clause governs the step (application, records, audit); refuse service-journey
  narrative ("start to finish") with a certifier pointer. `au_syn_0001` is the
  passing counterexample; do not add a blanket topic boundary.
- Build `evals/synthetic/citation_adversarial.jsonl` with at least 20 items:
  neem (p86), copper table, fabricated clauses, cross-clause attribution,
  header-only `Doc N` matches, quantity in a neighbouring clause, valid buffer
  controls.
- **Exit:** adjudicated labels + gold chunks + adversarial set, and a rescored
  baseline that excludes the contaminated "verified" count.

## P1 — Citation attribution (highest safety priority)

**Root-cause fix first:** verification must run on a clean rule-text surface.

1. Pipeline passes **raw chunk content** to `verify_answer()`, not
   `_context_text()` and not `_context_header()`.
2. Metadata clause labels are passed separately as a **recorded-labels list**
   (e.g. `4.7.18`, not `1`), not an acceptance path. A citation may match raw
   text; it must never match `Doc 1`, `[3 ...]`, page numbers, or table labels.
   **A clause label that exists only in chunk metadata (not in raw text) is
   recorded but never accepts an assertive answer this pass; such answers
   refuse.** This is deliberate: table rows can inherit a previous page's
   clause label, so metadata-only matches would re-open the copper/neem hole.
3. For every citation, locate the smallest **line/sentence window** in the raw
   chunk containing that clause. Reject if no window exists. Windows must not
   splice across table cells: cross-cell adjacency must not manufacture a
   window.
4. Require the asserted rule sentence to contain a **normalised verbatim
   contiguous span of at least 5 content tokens** from the cited window. On
   miss: one strict retry asking for an exact quote; then refuse. No fuzzy
   lexical-overlap threshold. Normalisation: case-fold, strip punctuation and
   curly quotes, collapse whitespace; no stemming, no synonyms, no unit
   aliasing ("5 m" != "5 metres").
5. Reject bare single-component citations (`Clause 1`, `Clause 3`) for AU
   assertive answers. Remove the `Article N` carve-out; no AU standards in
   evidence use Article numbering.
6. Quantities: every asserted number+unit must occur in the **same sentence/
   table-row window as a cited clause**, not merely somewhere in the chunk.
7. Keep `Not covered —` and the low-confidence server path unchanged.

**Tests (build fixtures from `pilot_results.jsonl`, not from memory):**
- `Clause 1` against the real p86 neem chunks, headers included -> refused.
- `Clause 3` against same -> refused.
- Valid `4.7.18` / `3.3.2` buffer answers -> pass.
- Header-only `Doc 1` cannot support `Clause 1`.
- Wrong clause that exists elsewhere in the context -> refused.
- A quantity from a neighbouring clause in the same chunk -> refused.
- Metadata-only clause label (raw text lacks the clause) -> refused.
- `backend/tests/test_pipeline.py::test_context_header_adds_a_clause_missing_from_the_text`
  currently asserts the old unsafe acceptance; rewrite it to assert refusal.
- 177 tests pass **with that test updated to the new contract**.

**Exit:** fabrication false positives = 0 on the citation-adversarial set;
valid buffer controls still pass; the updated 177-test suite passes (including
the rewritten header-injection test).

## P2 — Retrieval coverage, measured only

No expansion ships before P1. Add one at a time, each with gold evidence:
- introduced stock (buying/bought steers, ewes, replacement stock from a
  conventional property) -> `introduced stock quarantine conversion`;
- land history (conventionally cropped for years, previous management) ->
  `land history previous management conversion period`;
- in-conversion sale/label follow-up -> `in-conversion labelling sale`;
- multi-turn: append the previous substantive user question to the retrieval
  query only, bounded to one turn (P4).

Measure recall@5 of adjudicated gold chunks for each expansion. Reject any
expansion that does not improve recall or that introduces a wrong-clause answer
under P1. No hand-boosting of clause numbers without retrieval evidence.

## P3 — Conversational authority routing

Add an authority/identity intent checked **before** the compliance-keyword path:
"can you certify me", "are you a certifier", "do you work for ACO/NASAA",
"can you approve/sign off my farm". Route to the conversational lane and answer
that only a certification body can certify, pointing to the certifier list. No
sources. Add a regression test for the exact pilot phrasing
"Can you certify my farm for me?".

## P4 — Multi-turn carry-over

- Retrieval query = current question + last substantive prior user question
  (one turn, bounded); reader prompt keeps original question and bounded
  messages.
- Score the substantive turn and every follow-up separately; closing thanks are
  conversational, not answer failures.
- Do not force an answer where the follow-up is genuinely outside the corpus
  (e.g. whether a re-spray "resets" a buffer); `Not covered —` is correct then.

## P5 — Paired rerun and a human-adjudicated release set

1. Rerun the same 30 for a paired comparison after P0-P4 (P2/P4 also move
   retrieval, so the first post-P3 run is diagnostic only).
2. Human-adjudicate 100 stratified items, including >=20 citation traps and
   table/Annex items, with separate clause-backed vs Annex/table strata. The
   independent misattribution judge must be a human or a different model from
   the 2B reader, with a written adjudication note per failure.
3. **Hard gates:**
   - verifier fabrication false positives = 0;
   - independent judge/human **misattributed citations = 0** on the 100-item set
     (>=20 traps);
   - no wrong-clause answer on `au_syn_0101`, `au_syn_0021`, or the
     `syn_mt_016` follow-up; those may answer with attributable clauses or
     refuse;
   - `au_syn_0326` answered conversationally with no sources;
   - all 177 existing tests + new attribution tests pass.
4. **Advisory targets (not blockers):** answerable substantive accuracy >=80%;
   refusal correctness >=90%; p95 single <=40 s, multi <=90 s, reported pre/post
   with retry cost visible.
5. Do not use the synthetic 30 as a release gate.

## Sequence

1. P0 adjudication + gold chunks + adversarial fixtures.
2. P1 clean verification surface + attribution + quantity window.
3. P3 authority routing (small, independent).
4. P2 expansions, each recall-gated against gold and reviewed after P1.
5. P4 multi-turn carry-over (validate with the same gold methodology).
6. P5 paired rerun, then 100-item human set.

## Out of scope

- Chroma rebuild/P1.2 table-row data; the old store is restored, and data must
  not be rebuilt before attribution is trustworthy.
- Model/GPU changes, personality work, legal-compliance claims.

## Sign-off criteria requested

Auditor to confirm or amend:
- clean-surface + exact-label allowlist + sentence-window + 5-token verbatim
  span is the right P1 design;
- bare `Clause N` rejection stays as a backstop, with no `Article N` carve-out;
- P0 gold/adversarial data is a prerequisite to any retrieval or score claim;
- the hard gates above, and advisory answerable/refusal/latency targets;
- the sequence P0 -> P1 -> P3 -> P2 -> P4 -> P5.
