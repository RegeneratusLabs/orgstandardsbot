# Round 2 — refusal-retry implementation

## What changed

- Added a **refusal-only broader retrieval retry** in both `query()` and `query_stream()`.
  When the first top-5 answer is `Not covered` / unverified, the pipeline retrieves
  top-10 and generates once more (no second LLM retry on that pass). The retry is
  not a global top_k increase.
- Added `_answer_from_results()` and `_is_refusal_answer()` helpers; `allow_retry`
  separates the normal verification retry from the retrieval retry.
- 218 tests pass; citation adversarial remains **29/29, 0 mismatches**.

## Targeted validation

| Item | Before | After retry |
|---|---|---|
| `au_syn_0125` beak trimming | `Not covered` | **Clause 5.2.23** (verified) |
| `au_syn_0008` leased block/scope | unverified refusal | still unverified refusal |
| `au_syn_0307` 4 ha certification premise | **wrong `Clause 4.6.2` at top-5** | still wrong at top-5; no retry fires because it never refuses |

Latency on these: ~23–35 s versus ~18 s for a normal single pass; the retry doubles
the cost only on refusal paths.

## Critical finding

`au_syn_0307` is not a retrieval problem. It asserts a real but irrelevant clause
(4.6.2, a 4 ha biodiversity-area waiver) against a false “no certification under
4 ha” premise, and the presence-only gate marks it verified. A refusal retry cannot
fix this. This is the semantic-attribution gap the auditor flagged; it needs an
independent judge or a question-to-clause entailment check before release.

## Next

1. Add a semantic attribution judge for answers that pass the deterministic gate
   but may be answering a different premise (start with `0307`).
2. Run a **new** stratified 100 after the retry and judge changes; do not re-score
   the same 115.
3. Keep Annex/table rows as safe refusals until the table rebuild.
4. Human-adjudicate the labels before any release claim.
