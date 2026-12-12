# MiniCPM optimisation — implementation results

**Date:** 7 December 2026
**Plan:** [MINICPM_OPTIMISATION_PLAN.md](MINICPM_OPTIMISATION_PLAN.md)
**Baseline:** [MINICPM5_2B_OPTIPLEX.md](MINICPM5_2B_OPTIPLEX.md)
**Status:** P0 and the core of P1 shipped and tested. P1.2's live rebuild was attempted
and **rejected on quality**: the new store produced a confidently cited but wrong
copper answer. The original store is restored. No release-gate human A/B was run.

## 1. What shipped

| Item | Change | State |
|---|---|---|
| P0.1 | `LLM_PROVIDER`/`LLM_LOCAL`, `reasoning_effort: "none"` for local providers, reasoning-length logging, 5-clean-response budget latch (per country/pipeline process; restart resets) | shipped |
| P0.2 | History removed from the RAG prompt; bounded 6×600 history sent only as chat messages | shipped |
| P0.3 | Per-request log (non-stream and stream): provider, model, prompt chars, max_tokens, content/reasoning chars, latency, latch state | shipped |
| P1.1 | Bracketed/leading clause parsing; strict `Not covered —` refusal exemption; scoped uncited-answer gate; retry suffix | shipped |
| P1.2 | Metadata-rich context headers (`[Doc 1 \| source \| edition \| pN \| clause]`), cross-page heading inheritance, table/figure labels no longer treated as clauses | code and tests shipped; live rebuild attempted, **rejected on quality** |
| P1.3 | First-line contract (`Clause <n> — ...` / `Not covered — ...`) | shipped |
| P1.3 | Single persona via system message, Modelfile rebuild | deferred (hosted A/B + atomic rebuild) |
| P2 | top_k 4, stage events | deferred (needs gold-chunk recall metric) |

### Files

- `backend/app/config.py` — provider override, reasoning mode, latch thresholds,
  small/conversational budgets.
- `backend/app/llm/llm_client.py` — reasoning parameter, latch, logging, streaming
  payload parity.
- `backend/app/rag/pipeline.py` — history dedupe, gate, context headers, output budget.
- `backend/app/rag/citations.py` — bracketed/leading regex, strict refusal helper.
- `backend/app/prompts.py` — no `{history_block}`, first-line contract, retry line.
- `backend/app/data/chunker.py` — table/figure labels are not clause markers.
- `backend/app/data/loader.py` — cross-page section/clause carry.
- `backend/.env.example` — documented new local settings.
- Tests: `test_citations.py`, `test_pipeline.py`, `test_chunker.py`,
  `test_llm_client.py`.

## 2. Verification

```text
.venv/bin/python -m pytest backend/tests -q
177 passed, 81 warnings
```

New tests cover:

- `[7.2.2]`, `clause [7.2.2]`, leading `4.7.19 —`, and negative cases
  `5 metres`, `1. Do not`, `4 hectares`, `2.5 kg`;
- strict `Not covered —` exemption and the evasion case (refusal-sounding words
  mid-answer still fail);
- uncited assertive answer → retry → refuse;
- low-confidence guidance exempt from the citation requirement;
- history appears once, only as messages; long turns bounded and truncated;
- metadata header source/edition/page and missing-clause header;
- cross-page clause inheritance and new-section clause clearing;
- local `reasoning_effort: "none"` in the payload; hosted providers do not get it;
- budget latch: 2048 until five clean responses, 512 after, immediate revert on
  reasoning;
- `Not covered —` with a rule quantity refuses;
- low-confidence + unsupported citation refuses;
- stream payload carries `reasoning_effort`;
- empty-metadata header stays `[Doc 1]`;
- header-supplied clause verifies successfully.

## 3. Measured effect on the OptiPlex 7060

Local 2B, `LLM_PROVIDER=local`, `LLM_REASONING_EFFORT=none`, restored AU store,
`DEFAULT_MAX_TOKENS=2048`. Wall time is the HTTP request, not model eval time.

| Query | Before (thinking on) | After (thinking off) | Verified | Reasoning chars |
|---|---:|---:|---|---:|
| Buffer zone, broadacre (first, cold) | 86.8–115.2 s | **23.12 s** (final); 26.22 s (earlier) | true | 0 |
| Buffer zone, broadacre (warm repeat) | — | **5.31 s** | true | 0 |
| Certification cost (first) | 22.8–30.0 s | **19.73 s** (final); 16.60 s (earlier) | true | 0 |
| Certification cost (warm repeat) | — | **3.31–4.58 s** | true | 0 |
| Copper sulphate fungicide | 18.5 s app-shaped, unverified | **20.55 s, refused** (final); 23.81 s (earlier) | false (safe) | 0 |
| Buffer follow-up with 6 history turns | — | **26.64 s** | true | 0 |

These are single-run smoke measurements, not the plan's 5-run paired p50/p95 gate.
The cold buffer result is 3.7–5.0× faster than the saved thinking-on runs; the warm
repeat is 16–22× faster. The cost query is 1.2–1.5× faster cold and 5–9× faster warm.
The controlled 1.4k-prompt test from the plan (38.0 s → 21.0 s) remains the cleanest
isolated measure of the thinking switch. Treat all multipliers as directional.
Raw runs: `.local/after_queries.json`, `.local/final_smoke.json`,
`.local/after_history.json`, `.local/backend_after*.log`.

### What the app now returns

- Buffer: starts `Clause 4.7.19 — ...`, verified.
- Cost: starts `Not covered — ...`, verified, no invented fee.
- Copper: the gate caught an unsupported `44.54` citation and returned the fixed
  refusal instead of a confident wrong rule.
- History: a six-turn follow-up stayed verified with zero hidden reasoning; the
  runtime log shows one prompt block, not a duplicated conversation section.

### Budget latch, observed

Five consecutive cost queries returned `reasoning_chars=0`; the sixth request
(buffer) logged `max_tokens=512`, `budget_latched=True`, and still returned a verified
295-character answer. Before the fifth clean response the same path logged
`max_tokens=2048`. This confirms the latch is a per-process state machine (one per country/pipeline), not a
per-request guess.

## 3b. Drift/neighbour retrieval fix

The live question “If my neighbour non organic spray drifts into my paddock what
do i do?” originally returned a safe but useless `Not covered — ...` refusal. The
top 5 were NASAA 3.4 spray equipment, 9.2.8/4.17.9 transport, NASAA 6.4 livestock
contamination, and a pest-control table; the buffer-zone clauses were absent. The
model was honest about the context it was given; retrieval was the failure.

Added a retrieval-only expansion for `neighbour|neighbor|drift|overspray|adjacent`:
the original question is preserved in the prompt, but the retriever also sees
`buffer zones contamination from adjacent properties`. Regression tests assert
that the expansion is sent only to retrieval and that a normal buffer-zone question
is not expanded.

Same question after the fix: **verified** in 18.35–31.44 s across two runs, with ACO **4.7.18** (barriers
and buffer zones against adjacent contamination), NASAA **3.3.2** (no less than
5 metres), and NASAA **6.10.1** (quarantine). The answer is broader than the ideal
farmer-facing advice and includes a livestock quarantine clause, but it is on-topic,
grounded, and cited. The run is in `.local/drift_answer_after.json`.

## 3a. Audit follow-up

The GLM 5.3 implementation audit accepted the core and flagged medium issues; these
were fixed before the final smoke run:

- the RAG prompt's example refusal still used "I couldn't find…" instead of the
  required `Not covered —` first line, causing a wasted retry;
- `Not covered —` plus a rule quantity could evade the citation gate; a refusal
  carrying any checkable quantity now fails, and the prompt tells the model not to
  restate one;
- leading-citation negatives missed `tonnes`, `ha`, `%`, `celsius`, `weeks`, `hours`,
  `ppm`, `mL`;
- streaming requests had no trace line; both transports now log the same fields;
- a header-supplied clause could be cited but not verified because verification used
  the raw chunk; verification now sees the same headed context;
- `finish_reason=length` now logs a truncation warning;
- `get_document_count()` counts IDs instead of trusting Chroma's lagging `.count()`.

## 4. P1.2 re-ingest incident

`scripts/ingest.py --country au --no-html` embedded all 1,228 chunks, but the local
Chroma collection then reported:

- `collection.count() = 1228`;
- `collection.get()` returned 1,208 records with `documents=None` / `metadatas=None`
  and only 20 valid records;
- dense and hybrid queries returned `None` content, causing a `SourceDocument`
  validation 500 in the API.

The log also printed `AU ingest complete — 24 chunks` while the batch counter reached
1,228/1,228. The exact broken-state dump was observed in the session's shell output
but was not archived before the restore; the add/telemetry errors and the 24-chunk
summary are in `.local/reingest_headers.log`. A standalone Chroma test with explicit 1024-d embeddings reproduced the loss:
1,228 adds produced 1,179 valid records at batch 128 and 1,226 at batch 32, with a
null record. This looks like a local Chroma write/compaction failure, not a chunker
assertion failure. I restored `data/vectorstore.bak-before-headers` (1,228 valid records) and
verified a clean query.

**Consequence:** P1.2's cross-page and table-label fixes are code- and test-complete but
**not present in the live vector store**. The live context headers still use the old
chunk metadata, which is why copper still has to be refused rather than answered with
the correct clause. A clean Chroma rebuild (fresh persist directory, smaller add
batches, or reindex) is required before claiming the data fix.

### Rebuild attempt: storage fixed, quality gate failed

A one-record-at-a-time write rebuilt the new chunking successfully: **1,228/1,228
records, zero null documents or metadata**. That solves the Chroma write loss.

It does **not** solve the citation quality. Against the rebuilt store:

| Query | Result |
|---|---|
| Buffer zone | 21.87 s, verified, `Clause 4.7.19 — ...` |
| Certification cost | 15.89 s, verified, `Not covered — ...` |
| Copper sulphate | 23.37 s, **verified true**, `Clause 1 — Copper sulphate is listed as "A"...` |

The copper result is a false positive. `Clause 1` is a general Annex I requirement,
not the table row that says copper sulphate is allowed. The retrieved chunks are ACO
pages 86–92, labelled section `3` from the running table header “3 Foliar application
as a fungicide…”; the presence-only verifier sees `1` in the context and passes it.
That is worse than the old store’s safe refusal.

I restored `data/vectorstore.bak-before-headers` (1,228 valid records). P1.2 is
therefore **not deployed**: it needs correct table/section labels and an attribution
check, not just a successful write.

## 5. What was deliberately not shipped

- **Single persona / system message + Modelfile rebuild.** It changes every provider,
  including the hosted DeepSeek route; it needs an atomic local rebuild and a hosted
  A/B, neither done here.
- **top_k 4.** No gold-chunk recall@4/5 metric exists; the presence-only verifier cannot
  detect a missing gold chunk.
- **Stage events.** UX only; not needed for the measured latency.
- **Excerpt compression, `num_ctx` cut, 1B routing, answer cache.** Cut in the plan for
  safety/quality reasons.

## 6. Honest limits

- Three app queries plus one history query are a smoke test, not the 50–100-item release
  gate. Cold/warm mixing is explicit; the before numbers come from the saved thinking-on
  runs, not a same-minute A/B.
- The restored store predates P1.2, so the copper answer is still a safe refusal rather
  than a corrected citation.
- The 170-test suite is unit/API-level with fakes; it does not prove MiniCPM's first-line
  compliance rate across the corpus.
- The local Chroma failure is unresolved; do not deploy a re-ingest until a clean rebuild
  is verified with `collection.get()` showing non-null documents.

## 7. Next actions

1. Rebuild the AU vector store cleanly and verify `collection.get()` has 1,228 non-null
   documents; then re-run the copper question and the 7-probe screen.
2. Finish P1.3: one persona, system message, Modelfile rebuild, hosted A/B.
3. Build the gold-chunk recall metric before any top_k change.
4. Run the 50–100-item human-adjudicated gate; fabrication must stay 0.
