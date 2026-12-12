# OrgStandardsBot × MiniCPM5-2B — optimisation plan

**Status:** plan agreed with the GLM 5.3 auditor on 7 December 2026.
**Implementation:** P0, P1.1 and the P1.3 first-line contract shipped. P1.2 code/tests
shipped; its live rebuild was attempted, storage was fixed, but the quality gate caught
a false `Clause 1` citation and the rebuild was rejected. See
[MINICPM_OPTIMISATION_RESULTS.md](MINICPM_OPTIMISATION_RESULTS.md).
**Target:** MiniCPM5-2B Q4_K_M on the Dell OptiPlex 7060 (i5-8500T, 6C/6T, 16 GB,
no GPU).
**Evidence:** [MINICPM5_2B_OPTIPLEX.md](MINICPM5_2B_OPTIPLEX.md),
[MODEL_SIZING.md](MODEL_SIZING.md), `/api/query` runs, citation probes.

## 1. What is actually wrong

The 2B is not the problem to solve first. The application is paying for four things it
does not need, and leaving two citation defects open:

| Problem | Evidence | Cost |
|---|---|---|
| Thinking is on by default through Ollama `/v1` | App sent no thinking control; buffer query 86.8–115.2 s, 4,769–5,588 chars reasoning; cost 22.8–30.0 s | ~1.8× wall time; empty content at small `max_tokens` |
| History is sent twice | `_rag_prompt` interpolates `history_block`; `llm.generate(history=...)` also prepends the same turns | up to 6×600 chars ≈ 900 tokens ≈ 12 s at 75 tok/s |
| Citation gate is blind to uncited answers | `CitationCheck.ok` is true with zero citations; parser misses leading and bracketed clauses | uncited wrong answers pass; copper `5.7.19` caught by luck, records misattribution was not |
| Table-row chunks can lack a clause label | Copper table row had no clause number; model invented `5.7.19` | fabricated citation; verifier can only reject, not repair |

The measured ceiling is also real: ~75 processed prefill tok/s and ~13 decode tok/s at
2.1k context means a 2.1k prompt is ~27 s to first token and a 300-token answer is ~50 s.
No prompt tweak removes that. The plan removes the avoidable overhead; a GPU is the
10× lever.

## 2. Design rules

1. **Transport first, correctness second, latency third.** P0 changes alter retry rates,
   so they must land before any latency A/B.
2. **Never stream an unverified answer.** Stage events are fine; answer text waits for
   verification.
3. **One model.** No 1B conversational route while routing is keyword/score-based; a
   misroute becomes a compliance fabrication path.
4. **No context compression, no `num_ctx` cut, no top_k change without a gold-chunk
   recall metric.** The verifier checks presence, not completeness or attribution.
5. **Explicit provider configuration, not hostname guessing.** `localhost` detection
   misses a LAN-hosted Ollama and silently turns thinking back on.
6. **Measure paired, same-session, five runs, p50/p95.** The box has 10–40% run-to-run
   noise; a 20% gate needs a paired design.

## 3. P0 — transport and waste (ship first)

### P0.1 No-think, explicit provider flag, reasoning latch

- Add `LLM_PROVIDER` (or `LLM_LOCAL=true`) plus a base-URL allowlist to config. Gate
  `reasoning_effort: "none"` on that explicit flag, not on `_infer_provider()`.
- `LLMClient` sends `reasoning_effort: "none"` for the local route; keeps the existing
  `thinking` field for DeepSeek/OpenCode. Never send both.
- Pin **Ollama 0.40.16** in deployment docs. Server-level: `OLLAMA_KEEP_ALIVE=-1`,
  `OLLAMA_MAX_LOADED_MODELS=1`, `OLLAMA_NUM_PARALLEL=1`; model `num_thread 6`.
- Do not claim an untested native `/api/chat` fallback. The one tested fallback is a
  no-think Modelfile template; if it is used, it is the deployment model, not a hidden
  runtime branch.
- **Budget latch (service-level, not per-request):** start every deployment at
  `max_tokens 2048`. Only after 5 consecutive requests on the deployed Ollama report
  `reasoning_chars == 0`, enable 512 (compliance) / 256 (conversational). The first
  non-empty reasoning observation reverts to 2048 and logs a warning. This prevents the
  case where a silently ignored `reasoning_effort` truncates a 512-capped answer
  mid-sentence and the presence-only verifier passes it.

Expected: 38.0 s → 21.0 s on the controlled 1.4k prompt; 256 → 68 generated tokens;
empty-at-128 gone. On the actual app, the 23–115 s range should fall substantially, but
this is an A/B measurement, not a promise.

### P0.2 Remove duplicated history

- Remove `{history_block}` from `RAG_PROMPT` and stop passing it through
  `_rag_prompt`.
- Keep the bounded `HISTORY_MAX_TURNS = 6` / `HISTORY_TURN_CHARS = 600` history as
  chat messages only.
- Test: rendered prompt contains no `Conversation so far` block; the history appears
  exactly once in the request payload.

Expected: up to ~900 tokens and ~12 s worst case; typical 2–4 turns save less.

### P0.3 Observability

Log one structured line per request: route (`compliance` / `conversational`),
prompt/completion tokens, `reasoning_chars`, wall time, TTFT where streaming,
`retried`, `verified`, citation count, and retrieval top score. These fields make the
latch and the P4 gates possible; without them the next regression is invisible.

## 4. P1 — citation contract and data

### P1.1 Regex and scoped `require_citation`

- Accept: `[7.2.2]`, `clause [7.2.2]`, `§ 7.2.2` (already supported), and a leading
  clause only when the line starts with `\d+\.\d+` (digits on both sides) and is not
  followed by a unit or a list marker.
- Add negative tests: `5 metres …`, `1. Do not …`, `4 hectares …`, `2.5 kg …` must not
  be treated as citations.
- `requires_citation` is scoped, never global:
  - exempt when the pipeline set `low_confidence` (a server-side flag), or
  - exempt when the answer starts with `Not covered` followed by an em dash or hyphen
    after whitespace stripping (regex `^Not covered\s*[—-]`).
  - No keyword/fuzzy refusal classifier. An assertive uncited answer that contains
    "certifier" or "not covered" mid-sentence must still fail.
- Add an evasion test: assertive uncited answer containing refusal-sounding words still
  fails; literal `Not covered —` passes.
- Add `begin your reply with \`Not covered —\`` to `RAG_RETRY_SUFFIX`, so a genuine
  refusal on retry does not pay a second failed generation.

### P1.2 Headers and cross-page ingest

- Context header: `[Doc 1 | ACO 2023 | p34 | clause 4.7.19]` sourced from chunk
  metadata. The stored chunk text already prepends `[section | clause]` via
  `Chunk.embed_text`; add source/edition/page, do not duplicate the clause label.
- Fix `chunk_pages_structurally`: carry the nearest section/clause heading across page
  boundaries (or chunk the whole document with page attribution). The current per-page
  call loses a heading that fell on the previous page — exactly the copper table-row
  case.
- Re-ingest AU; add a test for the copper row and a page-break case.
- This changes chunking for all future ingests; land it before any EU/US ingest.

### P1.3 Single persona and first-line contract

- Define one static `SYSTEM_PROMPT` in `LLMClient` (or prompts), sent as a system
  message. Remove the persona from `RAG_PROMPT`; remove the duplicate `SYSTEM` from the
  local Modelfile.
- **Atomicity:** the client system-message change and the Modelfile rebuild ship
  together. Client first → local model has no persona; rebuild first → persona is
  duplicated, the defect this fixes.
- Scope: local first, or A/B the hosted route. The hosted `.env` currently points at
  OpenCode Go / `deepseek-v4.1-flash`; a global prompt change is not local-only.
- Contract: first line `Clause <number> — <answer>` or `Not covered — ...`; one compact
  example. The verifier parses the first line and uses `Not covered` for the exemption.
- A/B against the current prompt on the 7-probe screen and the 50-item set. If enforced
  clause-first formatting raises fabrication, drop the forced clause prefix and keep
  citation-in-text plus the scoped no-citation gate.

## 5. P2 — optional, gated

- **top_k 4** only after a gold-chunk recall@4 vs recall@5 metric exists and shows no loss. Five
  chunks ≈ 4.5k chars; the only real lever is count. Do not add a 6,000-char cap; chunks
  already have a ~900-char soft ceiling.
- **Stage events**: `/api/query/stream` emits `retrieving` and `verifying` before the
  verified answer. UX only; no answer text before verification.

## 6. Explicitly cut

| Cut | Why |
|---|---|
| Excerpt compression | The presence-only verifier cannot detect a dropped conditional; silent cited-but-incomplete answers |
| `num_ctx 6144` | Saves KV memory, not prefill; premature before p99 prompt logging; risks front truncation |
| 1B conversational routing | Keyword/score routing can misroute a compliance question to a model that fabricates |
| Answer cache | Edition staleness in a compliance product |
| Fine-tuning | The repo deliberately dropped it; RAG is the product |
| 0.5B / Q8 | Unsafe / slower and more RAM |
| Native `/api/chat` fallback | A second transport, untested; pin Ollama and use the latch instead |

## 7. Acceptance gates

- Paired same-session A/B, **5 runs per variant**, report p50/p95 and a stated CI.
- Fabrication rate must stay **0** on the human-adjudicated set.
- Citation accuracy and refusal correctness must not regress.
- Any top_k change needs **gold-chunk recall@4 vs recall@5** (no loss).
- A 20% latency gate is valid only with the paired design above.
- The first-line contract needs its own compliance rate; misformatted refusals are safe
  but cost a retry.
- Hosted route A/B for the persona/system change.

## 8. File-level change map

| File | Change |
|---|---|
| `backend/app/config.py` | `LLM_PROVIDER`/`LLM_LOCAL`, `LLM_REASONING_EFFORT`, latch thresholds, keep-alive docs |
| `backend/app/llm/llm_client.py` | explicit local gating, `reasoning_effort`, static system message, per-request trace fields |
| `backend/app/prompts.py` | remove persona and `{history_block}`; first-line contract; retry suffix line |
| `backend/app/rag/pipeline.py` | history dedupe, scoped `requires_citation`, low-confidence exemption, metadata headers, trace logging |
| `backend/app/rag/citations.py` | bracketed/leading regex, negative tests, `requires_citation` |
| `backend/app/data/chunker.py` + `loader.py` | cross-page heading state; header metadata |
| `Modelfile` | remove `SYSTEM`; keep `num_thread 6`; rebuild with P1.3 atomically |
| `tests/test_citations.py`, `tests/test_pipeline.py`, `tests/test_prompts.py` | gate, evasion, duplicate-history, regex negatives |
| `frontend` | optional `retrieving`/`verifying` stage display |

## 9. Sequencing

1. **P0.1 + P0.3** (no-think, explicit flag, latch, trace logging) — measure.
2. **P0.2** history dedupe — measure.
3. **P1.1** regex + scoped gate — measure retry rate and refusal correctness.
4. **P1.2** headers + cross-page ingest + AU re-ingest — measure recall; test copper.
5. **P1.3** single persona + first-line contract, atomic client + Modelfile rebuild;
   A/B local and hosted.
6. **Optional P2** top_k 4 only after recall metric; stage events last.

P1 must not slip behind P2. `max_tokens 512` and any `num_ctx` change wait for P0.3's
measurements and the latch.

## 10. Auditor dialogue

**Round 1 — plan v1, verdict `needs-evidence`.** GLM 5.3 accepted the no-think
arithmetic and the P1 diagnosis but blocked on: (1) a global `require_citation` would
reject the app's designed refusals; (2) a widened leading-number regex collides with
quantities/list markers; (3) history is sent twice — the largest zero-risk token waste;
(4) a 512 cap with no-think silently truncates if the switch regresses; (5) `num_ctx`
reduction is premature; (6) hostname-based provider gating is fragile; (7) per-page
chunking needs cross-page state; (8) P4 gates cannot detect the regression P2 risks;
(9) system/user split is prompt hygiene, not a caching win; (10) 1B routing is a
fabrication path; (11) the 6,000-char cap is a no-op; (12) the untested fallback is not
a fallback.

**Round 2 — revised plan, verdict `accept` conditional on two spec blockers:**

1. Refusal exemption is a strict `^Not covered\s*[—-]` first-line test, never a content
   classifier; add an evasion test.
2. Budget cut is a service-level latch: 2048 until 5 consecutive `reasoning_chars == 0`,
   immediate revert on the first non-empty observation. A per-request guard is
   temporally impossible.

Non-blocking corrections written in: leading citation requires `\d+\.\d+`; `§` is
already supported and gets a preservation test; cross-page inheritance lands before
EU/US ingest; the system-message change is local-first or hosted A/B, atomic with the
Modelfile rebuild.

**Round 3 — final sign-off, verdict `accept`.** The auditor noted one watch item, not a
blocker: `RAG_RETRY_SUFFIX` should tell the model to begin with `Not covered —`, or a
misformatted retry refusal pays a doubled generation and falls back to the canned
refusal. That line is included in P1.1.

## 11. What this buys, and what it does not

Expected, subject to A/B:

| Change | Expected effect |
|---|---|
| No-think + latch | ~1.8× less wall time; removes empty-content-at-128; app 23–115 s range should fall materially |
| History dedupe | up to ~12 s worst case; zero quality risk |
| top_k 4 (gated) | ~20% less prefill (~5 s at 2.1k) if recall holds |
| Headers + ingest | fewer unsupported citations; makes the copper class answerable |
| Scoped gate | closes the uncited-answer hole; may add retries on malformed refusals |

It does not make the 2B chat-fast on this CPU. At ~13 decode tok/s, a 300-token answer
still costs ~23 s of generation, and a 2.1k prompt still costs ~27 s of prefill. The
plan removes the avoidable 1.8× and the duplicated context; a GPU remains the only
order-of-magnitude fix.

## 12. Open questions

- Does `reasoning_effort: "none"` keep working across Ollama upgrades? The latch is the
  mitigation, not a proof; pin 0.40.16.
- Does 2B obey the first-line contract at temperature 0.1? The 7-probe screen shows
  format variance; P4 measures it.
- Do EU/US heading styles expose new cross-page cases? The fix lands before those
  ingests; only AU has PDFs today.
- Does the hosted route regress when the persona moves to a system message? A/B it
  rather than assume local-only.
- On 8 GB, the long-run 4.1 GB RSS plus the embedding model is tight; 16 GB remains the
  recommendation.
