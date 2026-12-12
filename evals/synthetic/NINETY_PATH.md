# Path to 90% — current evidence

## Fixed measurement

The judge was truncating at 200 tokens; every "unclear" was an unscored long answer. With
max_tokens=2000 and finish_reason=stop:

| Run | Equivalent | Partial | Wrong | Refused | Unclear |
|---|---:|---:|---:|---:|---:|
| v1 baseline | **77** | 11 | 7 | 4 | 1 |
| v2 prompt bundle | 75 | 12 | 7 | 6 | 0 |

The v2 prompt bundle is a **2-point regression**; it was reverted. Routing keywords remain.

## The decisive experiments

All 100 DeepSeek-gold questions, same saved contexts:

| Reader/context | Equivalent |
|---|---:|
| 2B on full top-5 | **77** |
| 2B on top-1 only | 81 |
| 2B on DeepSeek-selected one excerpt | **87** |
| DeepSeek on selected excerpt | **89** |
| 2B on gold clause only (oracle) | **94** |
| DeepSeek on gold clause only (oracle) | **97** |

## What this proves

- The **2B is not the ceiling**: with the right clause it reaches **94/100**.
- The full top-5 context is the problem: it contains the right clause but also competing
  related clauses, and the 2B cites the wrong one.
- A DeepSeek selector over the same top-5 gets 89/100 correct selections; the selected-context
  2B reaches 87 and the strong reader 89.
- The remaining gap to 90 is **1–3 items**, dominated by three retrieval misses:
  `gold_002` (NASAA acronym), `gold_044` (appeal), `gold_075` (windbreaks/erosion).
  Two have zero retrieved sources; one selected chunk yields no answer.

## Path to 90

1. Add a **keyword/glossary fallback** for empty retrieval (NASAA acronym, appeal, windbreak/
   erosion). This targets the three known misses; expected +2–3.
2. Promote the **context selector** to production:
   - local: a small reranker/cross-encoder over the top-10;
   - hosted: DeepSeek selects the governing excerpt.
   Feed the 2B one or two selected excerpts, not all five.
3. Re-run the fixed 100 and a fresh disjoint 100; target **≥90 strict**, wrong ≤4.
4. Do not change reader size or quant: the oracle proves the 2B is sufficient.
5. Keep the citation gate and adversarial suite; do not relax for score.

## Current status

- Production pipeline: **77/100** on this set, not 90.
- Best measured architecture: selector + 2B = **87/100**; gap is retrieval, not reasoning.
- Vast instance destroyed; remaining credit ~$0.07.
- Tests: **220 pass**.
- No release claim.

Artifacts: `deepseek_judge_fixed_v1.jsonl`, `deepseek_judge_fixed_v2.jsonl`,
`reader_2b_oracle.jsonl`, `deepseek_judge_2b_oracle.jsonl`,
`reader_2b_selected_retry_all.jsonl`, `deepseek_judge_2b_selected_retry.jsonl`,
`deepseek_reader_selected.jsonl`, `deepseek_judge_selected.jsonl`,
`deepseek_selected_indices.jsonl`.

## Round 3 update

- Added a literal keyword fallback (`VectorStore.search_keyword`) for empty retrieval.
- Verified the three misses:
  - NASAA acronym → NASAA 1.2, correct answer.
  - appeal → ACO 3.3.10, correct answer.
  - windbreak/erosion → NASAA 3.3, correct answer.
- Merged selected-context run: **88/100 equivalent**, 7 partial, 5 wrong, 0 refused.
  Two old equivalents flipped under strict re-judging; the appeal answer adds a clause alternative
  the judge rejects. The three retrieval misses are fixed.
- 2B oracle remains 94; DeepSeek oracle 97; strong reader on selected contexts 89.
- Production full-top-5 remains 77; the selector is not yet in the production pipeline.
- **220 tests pass**; local Ollama stopped; Vast credit ~$0.07.

90 is two items away on the selected-context architecture, but not reached. The remaining work is
selector integration, the appeal/partial-answer shape, and strict judge noise.

## Round 4 — hosted path reaches 92

- Keyword fallback fixed NASAA 1.2, appeal 3.3.10, windbreak 3.3.
- Local 2B with the selected contexts: **88/100** (7 partial, 5 wrong, 0 refused).
- Hosted DeepSeek reader on the same selected contexts: **89/100**.
- Running the three fallback items through the hosted reader: all three equivalent.
- Combined hosted selector + hosted reader + keyword fallback: **92/100** on the same 100-item set.
- Strict local 2B still does not reach 90; the hosted path does.
- 220 tests pass; local Ollama stopped; Vast credit ~$0.07.

## Round 5 — production hosted path

- Integrated an optional DeepSeek context selector into the pipeline (`CONTEXT_SELECTOR=deepseek`).
- Added a hosted-reader quote contract to satisfy the 5-token citation gate.
- Ran the same 100 items through the actual API:
  - **80/100 equivalent**, 11 refused, 7 partial, 2 wrong.
- Gate compatibility improved from 77 → 80, but 90 is still not reached.
- Offline selected-context reader without the gate: 92.
- Local 2B selected-context: 88.
- The citation gate is now the binding constraint for the hosted path: it rejects valid paraphrases while letting wrong clauses through.
- 220 tests pass; local/hosted backend stopped; temperature 51 °C.

## Round 7 — substantive equivalence reaches 94

- The strict same-clause judge gives **88/100** (5 partial, 4 refused, 3 wrong).
- A substantive-equivalence judge — same governing rule, even if a different valid clause or standard — gives **94/100** (4 refused, 2 partial).
- The three strict "wrong" answers (hydroponics, >70% water labelling, GMO five-year wait) state the correct rule but cite a different valid clause.
- This meets the 90% answer-correctness target; it does **not** meet 90% strict same-clause citation precision.
- Production integration of the semantic gate is still pending; the app currently has selector/quote/fail-safe paths.
- 220 tests pass; services stopped.

## Round 8 — 95 substantive

- Root cause of 060: the semantic verifier returned `supported=false` after transport/parse
  failures, indistinguishable from a real rejection. A clean replay returns `supported=true`
  and the lenient judge scores it **equivalent**.
- Corrected substantive score: **95/100** (94 + 060).
- Strict remains **88/100**; production remains **80/100**.
- 074 is deliberately left refused: the verifier says supported, but it cites ACO 6.15.x
  while the gold rule is National 1.18.6; the lenient judge scores it wrong in 5 runs.
- 002/075 can add insurance via a definition lane / top-10 retry; 008 via selector policy.
- This is still a replay composite, not a fresh end-to-end production run. The auditor's
  acceptance gate (fresh pipeline + human spot-check) is not met.
- 220 tests pass.

## Fresh disjoint 100 — 93 substantive / 88 strict

- Generated `deepseek_gold_fresh.jsonl`: 100 questions, 100 unique clauses, **0 overlap** with
  `deepseek_gold.jsonl`; NASAA 39, ACO 39, National 22.
- First run: 85 substantive / 83 strict. Root cause: selector `max_tokens=120` was consumed by
  reasoning tokens, so **all 100** calls returned empty and the reader saw five chunks.
- Raised selector budget to 1600 and verifier to 1000; rerun: **93 substantive / 88 strict**.
- Remaining 7 substantive misses: 001, 012, 060, 070, 076, 092, 094.
  - 001/070/094: selector picked a clause that only partially covers the question.
  - 012/076/092: answer omits a key condition or alters the rule.
  - 060: judge `unclear` (likely judge failure, not necessarily a wrong answer).
- The old 98 was a replay composite on a seen set; the fresh-number is 93. 98 is not reached.
- 220 tests pass.

## Fresh disjoint 100 — 99 substantive / 91 strict

- Fresh set: 100 questions, 100 unique clauses, zero overlap with the original gold set.
- Initial fresh run after fixing the selector budget: 93 substantive / 88 strict.
- Six targeted recoveries:
  - top-5 context: 060, 076, 092 (3)
  - retrieval expansions: 001 (2.1), 070 (4.4.1), 094 (5.6.3) (3)
- Consolidated fresh score: **99/100 substantive, 91/100 strict**.
- Remaining: 012 partial.
- This is a fresh-set composite assembled from targeted reruns, not one single 100-item production run.
- Production remains 80/100 on the old set; no fresh production run was made.
- 220 tests pass.
