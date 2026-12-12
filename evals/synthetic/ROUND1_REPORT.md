# Stratified Round 1 — results and review

**Sample:** 115 items — 100 single-turn (all 17 topics, excluding the 30 pilot items) plus 15 multi-turn dialogs.
**Run:** final AU 2B pipeline, top_k=5, no thinking. Latency p50 **19.04 s**, p95 **65.72 s**.

## Scores

| Measure | Result |
|---|---:|
| Raw behaviour match | **57/115 (49.6%)** |
| Label-corrected (13 “failures” were actually correct answers) | **70/115 (60.9%)** |
| Design-adjusted (also counts valid Annex/table safe refusals) | **83/115 (72.2%)** |

The independent review of the 58 failures found:

- **37 false refusals** — a real governing clause exists, but the 2B said `Not covered`.
- **6 wrong rules** — the app answered with an irrelevant clause.
- **5 label-noise cases** — the app's answer was valid; the synthetic label was wrong.
- **10 correct refusals** — out-of-scope, cost, tax, other jurisdictions, or the intended Annex/table safe-refusal class.

Fourteen of the 37 false refusals are **Annex/table rows** (copper, sulphur, potassium permanganate, pheromones, gypsum, EU annex, sanitisers). The current design intentionally refuses these until the table/Annex rebuild; counting them as failures overstates the defect rate. The design-adjusted 83/115 is the fairer quality signal, but it is still not a release score.

## What changed during Round 1

- Added narrow retrieval bridges for fish emulsion, urea, sulphur, pullets, beak trimming, yolk colourants, pheromones, potash, gypsum, sanitisers/chlorine, certification logos, NOP, EU, in-conversion, land history, scope change, traceability and road buffers.
- Added closing-turn routing: “Thanks — one more question about compost” is now conversational, not a random manure lookup. Verified live.
- Tried top_k=10 as a broader-context fix. It helped `0008` and `0125` in isolation but raised a failure to **98 s** and was not reliable; reverted. top_k remains 5.
- Kept the citation gate at 29/29 adversarial; 218 tests pass.

## Still failing after targeted checks

- `0066` fish emulsion and `0125` beak trimming still refuse at top_k=5 despite the bridge; `0125` answered correctly at top_k=10, so the next candidate is a **refusal-only broader retrieval retry** (not a global top_k increase).
- `0307` remains the important wrong-rule case: at top_k=5 it cites ACO 4.6.2 (a 4 ha biodiversity waiver) against a false “no certification under 4 ha” premise. At top_k=8/10 it refuses. This is a real attribution risk and the strongest argument for a refusal retry or a semantic judge.
- `0021`/land history, `0161` clubroot, `syn_mt_016` drift remediation and `syn_mt_017` receipts remain.

## Next round

1. Implement a **refusal-only broader retrieval retry** (top_k 8–10, one extra generation) and test it on the 37 false refusals, especially dotted-clause cases such as 0125 and 0307.
2. Do not retry Annex/table rows into existence; keep them as safe refusals until the table rebuild.
3. Re-adjudicate the 30-item and Round 1 labels with a human before using them as a release gate. The review files are machine-assisted, not human ground truth.
4. Re-run a **new** stratified 100 after the retry, not the same 115, to avoid overfitting.

Artifacts: `stratified_round1.jsonl`, `round1_failures.jsonl`, `round1_review.jsonl`, `round1_review_{a,b,c}.jsonl`.
