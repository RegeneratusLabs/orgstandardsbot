# Vast.ai evaluation — full cohort, 15B reference, quant sweep

**Instance:** RTX A4000 16 GB, 50 GB disk, ~$0.096/hr, destroyed after the run.
**Account:** ~$0.69 start, ~$0.31 remaining; approximately **$0.38** spent.
**Data:** 340 single-turn + 30 multi-turn items (370 total), AU corpus, final code.
All runs used the remote API via SSH tunnel; the local machine only sent HTTP requests.

## Full cohort

| Reader | OK | Verified | Errors | p50 | p95 |
|---|---:|---:|---:|---:|---:|
| MiniCPM5-2B Q4_K_M | **191/370 (51.6%)** | 287 | 5 (429) | 1.91 s | 5.38 s |
| MiniCPM5-15B-A2.5B Q4_K_M | **157/370 (42.4%)** | 207 | 0 | 4.60 s | 11.61 s |

The 15B is **worse**, not better. It refuses less but its paraphrases are rejected by the
citation gate calibrated on the 2B: 207 verified versus 287. On the fixed 95-item
sample the gap is larger: **2B Q4 50/95 vs 15B 32/95**. The larger model is not a
drop-in quality ceiling for this prompt/gate.

The 2B full run includes 5 HTTP 429 records; retrying them gave 191. The 2B number is
against synthetic labels, not human ground truth, and the label noise found in Round 1
still applies.

## Quant sweep (fixed 95-item sample)

| 2B quant | OK | Verified |
|---|---:|---:|
| Q4_K_M | 50 | 80 |
| Q8_0 | 51 | 81 |
| F16 | **54** | 79 |

Q2_K and Q3_K_M are **not published** in `openbmb/MiniCPM5-2B-GGUF` (only F16, Q4_K_M,
Q8_0). I did not fabricate the missing points. The F16 gain is 4 items over Q4 — small,
and not worth the memory/latency for the consumer deployment.

## Prompt experiment

A verbatim-span instruction (quote at least five consecutive words from the cited
sentence) was tested live:

- Full cohort: **195/370** vs 191 baseline; paired **22 gained, 18 lost**.
- Q4 sample: 54/95 vs 50.
- The gain is within noise and there are new wrong/irrelevant answers, so the prompt
  was **reverted**. `full_2b_verbatim.jsonl` is retained as the experiment artifact.

## Conclusion

The bottleneck is **not model size or quantization**. It is:

1. **Synthetic label noise** — 13 of 58 Round 1 failures were actually correct answers.
2. **Citation-gate calibration** — the 5-token span is tuned to 2B exact quoting;
   15B paraphrases get rejected.
3. **Annex/table retrieval** — 14 of the Round 1 false refusals were table rows that
   the design intentionally refuses until the table rebuild.

Do not promote 15B or change quant based on this run. The next quality step is human
adjudication of the 30/370 labels and a gate that can distinguish “paraphrase of the
right clause” from “wrong clause”, not a larger model.

## Artifacts

- `full_2b.jsonl` — full 2B Q4 baseline
- `full_15b.jsonl` — full 15B Q4 reference
- `full_2b_verbatim.jsonl` — prompt experiment (reverted)
- `quant_q4.jsonl`, `quant_q8.jsonl`, `quant_f16.jsonl`, `quant_q4_verbatim.jsonl`
- `quant_sample_ids.json` — fixed 95-item comparison set
- `run_full_cohort.py`, `run_quant.py` — runners
