# Round 3 — false-premise guard and load-safe smoke

## What changed

- Added a deterministic **false-premise guard** for the small-farm myth:
  questions claiming “under 4 ha” (or similar) means no certification/waiver are
  answered with a clear correction, no sources, no clause. The dangerous
  `au_syn_0307` now returns:
  “That premise isn't supported… no small-farm exemption from organic
  certification…” with `sources=[]`. Verified live.
- Test count: **219 passed**. Citation adversarial: **29/29, 0 mismatches**.
- Refusal-only broader retrieval retry remains in place:
  - `au_syn_0125` (beak trimming) now answers **Clause 5.2.23**;
  - `au_syn_0008` still refuses;
  - `au_syn_0307` never reaches the retry because the wrong answer is not a
    refusal — the false-premise guard now catches it first.
- The local 2B was tested as an attribution judge: it said **YES** to the wrong
  0307 clause and **NO** to a valid beak-trimming clause, so it was not shipped.

## Load incident

A 15-item smoke was attempted under `nice` with one Ollama model. It reached
~23 API calls, then aborted with an Ollama API error. The smoke script wrote
results only at the end, so **no smoke results were saved**. During the run:
load ~6, package temperature ~72 °C. After the test, pre-existing Hermes/llama
services (a 15B and a 2B server on ports 8100/8099, not started by this test)
drove load higher; our API/Ollama processes were stopped. Current package
temperature ~59 °C and our services are down.

This is a harness/resource failure, not a quality result. Do not treat the
aborted smoke as evidence for or against the retry changes.

## Next round — load-safe protocol

1. Fix the smoke harness to **append each result immediately**, so a 500 cannot
   lose the run.
2. Run **5 single-turn items at a time**, sleep 10–15 s, check `loadavg` and
   package temperature; stop if >80 °C or load >8.
3. Keep one model loaded (`OLLAMA_NUM_PARALLEL=1`, keep-alive <=5 min); stop
   Ollama when the batch ends.
4. Do not run the 100-item sample in one process. Run 5-item batches and merge.
5. Then revisit the remaining real defects: `0021`/land history, `0161`/clubroot,
   `syn_mt_016` drift remediation, `syn_mt_017` receipts, plus semantic
   attribution for wrong-but-present citations.

The goal remains active. No release claim; the 30/115 labels remain
machine-assisted and the 4 ha guard is narrow by design.

## Load-safe batch 1 — result

Ran 5 single-turn items with sleep 10 between calls. Result: **3/5**.

- `0004` took **123.6 s** (application-to-certificate timing) and refused.
- `0067` hit the unverified-refusal path.
- `0027`, `0047`, `0083` answered and verified.
- Peak observed: 68 °C, load 5.68. The stack was then stopped.
- Current host state: load 0.11, 44 °C, no uvicorn/Ollama/test processes.

Even a 5-item batch is too heavy when a long generation lands; do not resume
until the host is clear. Next runs should be **2–3 items per batch**, with a
temperature/load check between every item and a hard stop at 70 °C.
