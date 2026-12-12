# DeepSeek-generated gold set — 2B agreement

## Method

- Pulled **100 real AU standards chunks** from the vector store, stratified across
  sources: NASAA 42, ACO 30, National 28.
- **DeepSeek v4.1 Flash** generated, for each chunk:
  - a natural question answerable from that chunk,
  - a gold answer citing the exact clause,
  - a verbatim span of at least six consecutive words.
- Every gold answer was validated locally with `verify_answer` against the raw
  chunk: the clause must appear and the answer must pass the citation gate.
- The same 100 questions were sent to **MiniCPM5-2B Q4_K_M** through the remote API.
- **DeepSeek v4.1 Flash** then judged each 2B answer as equivalent / partial /
  wrong / refused.

This is an independent machine-generated set, not a human-adjudicated set. It is
stronger than the synthetic labels because the question is tied to a real clause
and the gold answer was validated against that clause.

## Results

| Verdict | Count |
|---|---:|
| **Equivalent** | **72/100** |
| Wrong | 6 |
| Refused | 5 |
| Partial | 2 |
| Unjudged (judge API failures) | 15 |

On the 85 items the judge could score, **72/85 = 84.7% equivalent**. Do not quote
that as the overall rate: the 15 unjudged items are unknown, and could contain
further refusals or wrong answers.

## What the disagreements look like

- **Routing/refusal failures:** “What does NASAA stand for?” and “What do I need
  for an appeal?” got a greeting instead of an answer.
- **False refusals on covered clauses:** input records (2.5), certification
  transfer (2.7), responsibility for standard updates (1.7).
- **Wrong-but-present clauses:** the 2B cited a different real clause with a
  related but different requirement (e.g. 3.1.7 instead of 2.3 for the OMP;
  6.15.2 instead of 1.18.6 for slaughter; 5.1.1 instead of 3.5.11 for composite
  product calculation).
- **Different-standard answers:** in some cases the 2B used ACO where the gold
  used NASAA, or vice versa. The judge was strict about the governing clause; a
  human might accept some of these as substantively equivalent.
- **Partial answers:** correct clause and conclusion but missing a key condition
  (e.g. certification after inspection without the operator-verification condition).

## What this means for the product

- On fresh, clause-grounded questions, the 2B reaches the same answer roughly
  **72% of the time on this 100-item set**, with **6 known wrong answers and 5
  refusals**. That is better than the raw synthetic score suggested but still not
  release-grade for compliance.
- The remaining failures are the same classes seen before: routing, false
  refusal, wrong-clause synthesis, and multi-standard ambiguity.
- The result does **not** validate the product for public use. It is a
  machine-judged diagnostic, not a human gold standard, and the sample is
  clause-derived rather than a real user distribution.

## Infrastructure

- Remote RTX A4000 16 GB; instance destroyed after the run.
- Remaining Vast credit: **~$0.25**; this run cost roughly **$0.06**.
- Local code unchanged; **219 tests pass**.

Artifacts: `deepseek_gold.jsonl`, `deepseek_gold_2b.jsonl`,
`deepseek_judge_results.jsonl`, `deepseek_gold.py`, `run_gold_questions.py`,
`judge_clean.py`.
