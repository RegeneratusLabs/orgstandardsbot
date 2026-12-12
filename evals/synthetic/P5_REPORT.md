# P5 report — post-fix paired pilot

Run after P1 (clean verification surface + clause-block attribution), P3
(authority routing), P2/P4 (measured retrieval expansions and multi-turn
carry-over). Same 30 pilot items, adjudicated labels.

## Safety first

- Citation-adversarial set: **29/29 expected classifications, 0 mismatches**
  (20 attacks refuse; 9 valid controls pass).
- `test_citations.py`: 45 passed. Full backend suite: **218 passed**.
- Neem `Clause 1` now refuses instead of passing. Copper remains a safe refusal.
  Table/Annex items still cannot be asserted until a table rebuild.

## Retrieval

Gold-chunk recall on the 20 gold-bearing adjudicated items:

| | before | after |
|---|---:|---:|
| recall@5 | 16/20 | **19/20** |
| recall@10 | 18/20 | **20/20** |

Gained at 5: introduced stock (`au_syn_0101`), `syn_mt_016`, `syn_mt_017`.
Gained at 10: compost (`au_syn_0081`), `syn_mt_016`. No measured regressions.
The remaining @5 miss is `au_syn_0081` (now rank 6).

## Score

- Before (adjudicated labels): **22/30**
- After full 30-item run (before final routing fix): **22/30**
- After targeted rerun of the fixed greeting cases (`p5_targeted_after.jsonl`): **24/30**
- Safety-adjusted (neem counted as the intended refusal): **25/30** (83%). The 25 is not a separate full run; it is the 24 plus the documented neem safe refusal.
- Latency: p50 **18.29 s**, p95 **66.9 s** on this mixed run; the p95 is dominated by 3-turn dialogs and exceeds the single-turn advisory, so latency is not a release claim.

Improvements: `au_syn_0101` (introduced steers), `au_syn_0321`/`0325`
(greetings no longer retrieve random clauses), `au_syn_0326` (authority lane).
Regression: `au_syn_0161` changed from a verified answer to a safe refusal under
the stricter raw-text attribution rule; it is a false refusal, not a false rule.

## Remaining failures

| item | status | reading |
|---|---|---|
| `au_syn_0021` land history | refusal | gold chunk 2.2.1 retrieved, but the 2B still says not covered; prompt/retrieval synthesis gap |
| `au_syn_0061` copper limits | safe refusal | table/Annex row has no dotted clause; intended until table rebuild |
| `au_syn_0161` clubroot plan | safe refusal | strict clause attribution rejects a previously verified answer; false refusal |
| `au_syn_0069` neem | safe refusal | **desired**: no more `Clause 1` false positive |
| `syn_mt_016` drift remediation | refusal | NASAA 3.1.11 is in sources, model still refuses; multi-turn synthesis |
| `syn_mt_017` receipts | refusal | follow-up is arguably outside the corpus (digital vs paper, farmers-market receipts); label needs human review |

## Reproducible evidence

- `run_adversarial.py` → `adversarial_results.json`: 29 fixtures, 9 pass / 20 refuse, 0 mismatches.
- `measure_recall.py` → `recall_results.json`: baseline 16/20 @5, 18/20 @10; current 19/20 @5, 20/20 @10.
- `run_adjudicated.py` → `p5_after.jsonl` (before final routing fix) and `p5_targeted_after.jsonl` (the fixed greeting + follow-up items).
- All 30 adjudications are `proposed_machine_adjudication` / `needs_human_review`; they are not human ground truth.

## Interpretation

The dangerous failure class is closed: no header-only or bare-clause citation
passed, and all 29 adversarial fixtures classify correctly. The remaining misses
are mostly **safe refusals**, not wrong answers. The score is now limited by
conservative refusal, not fabrication. Do not relax the attribution rule to raise
the score; adjudicate whether `0161`, `017`, and the process questions are
genuinely covered before treating them as answerable.

Next: human review the six remaining labels and the 30-item adjudication, then
run 100 human-adjudicated items. The 30 is diagnostic only.
