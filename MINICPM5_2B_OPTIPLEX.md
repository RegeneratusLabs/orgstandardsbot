# MiniCPM5-2B on the OptiPlex 7060 — performance report

**Date:** 6 December 2026
**Scope:** MiniCPM5-2B (Q4_K_M) as the local reader for OrgStandardsBot on this
Dell OptiPlex 7060. Model, prompt and retrieval shape are held constant; this is a
device-performance report, not a new accuracy benchmark.
**Companion:** [MODEL_SIZING.md](MODEL_SIZING.md) covers why 2B is the smallest model
worth running and why 0.5B/1B were rejected.

## At a glance

| Metric | Result on this machine |
|---|---|
| Model | MiniCPM5-2B, Q4_K_M, 1.56 GB weights |
| Cold load | **2.3 s** (then 1.9 GB fresh RSS; up to ~4.1 GB long-run) |
| Prefill, 2.1k-token prompt | **~75 tok/s** (processed tokens) → **27 s** time-to-first-token |
| Decode, 2.1k context | **~13 tok/s** |
| 300-token answer at 2.1k prompt | **~50 s** end to end |
| App-shaped query, 0.6–1.4k prompt, warm | **3.6–14.2 s TTFT, 7.9–18.5 s total** |
| Actual backend query, five retrieved chunks, thinking on | **22.8–115.2 s** |
| Sustained load | 13 tok/s, 68–71 °C package, 3.3 GHz, no thermal throttle |
| Concurrency | one request at a time; 4 clients queue to ~59 s |
| RAM | **1.9 GB fresh RSS** (Ollama reports 2.0 GB), up to ~4.1 GB after many distinct prompts; 8 GB tight, 16 GB comfortable |

**Verdict:** the 2B runs on this 2018 35 W-CPU desktop, but it is
**single-user, asynchronous Q&A hardware**, not a chat-speed or multi-user server. With
thinking off, prefill dominates; with thinking left on — which is what the app does today
— hidden reasoning added roughly 80% to the controlled 1.4k-prompt test and can leave
content empty at small `max_tokens`. The first fix is not a faster machine; it is
`reasoning_effort: "none"`.

## Device and software

| | |
|---|---|
| Machine | Dell OptiPlex 7060, BIOS 1.32.0 |
| CPU | Intel Core i5-8500T, 6 cores / 6 threads, 2.1 GHz base, 3.5 GHz max, 35 W |
| RAM | 16 GB installed (15 GiB usable), no GPU |
| Storage | 457 GB root, 192 GB free |
| OS / kernel | Linux 6.8.0-151 |
| Ollama | 0.40.16, CPU backend |
| Model | MiniCPM5-2B, Q4_K_M, 2.52B total (GGUF label 2.6B), 131k context |
| Serving config | `num_ctx 8192`, temperature 0.1, top_p 0.95, min_p 0, repeat penalty 1.05 |
| CPU governor | `powersave`, but it holds ~3.3 GHz under load |

The model was served as `orgstandardsbot-2b`, an Ollama model built from the official
GGUF with the bot's system prompt. All measurements used `/api/chat` with
`think:false`, except where the report explicitly compares thinking modes.

## Method

Each test sends one user message through Ollama and reads the server's own timing
fields (`prompt_eval_count/duration`, `eval_count/duration`, `load_duration`). Prefill is
processed prompt tokens per second of prompt-eval time; decode is generated tokens per
second of eval time. Time-to-first-token is measured from a streaming request to the first
non-empty content chunk.

Ollama caches prompt prefixes. Every scaling measurement starts with a fresh random
token, which invalidates the bulk of the prefix, but the 109-token model system prompt
still comes from cache. The prefill rates below are therefore computed from the
server's **processed-token** counts (`prompt eval time / N tokens` in the Ollama log),
not from the API's `prompt_eval_count`, which includes cached tokens. TTFT and total
latencies use the API's real duration and are unaffected. App-shaped queries run
sequentially and share the common prompt header, which is noted where it matters.

One host, one to four runs per cell; repeated cells are means. The machine also runs the
DSH session and two Hermes processes, so load is not perfectly quiet; repeat runs moved
10–40%. Thermal
readings are package temperature from `sensors`.

## Cold start and memory

Cold load is **2.30 s**; a warm reload is effectively free. After a short prompt the
`llama-server` RSS is **1.85 GB**; after a 3.2k-token prompt it is **1.96 GB**. Ollama
reports the model's serving footprint as **2.0 GB** at 8k context.

That is the fresh-load number. Over the full benchmark, with many distinct prompts and
prompt-cache entries, RSS climbed steadily from ~2.0 GB to **4.1 GB** (the app-like phase
ran at 3.9–4.1 GB, with system `MemAvailable` falling from 7.3 to 4.9 GB). A clean reload
dropped it back to 1.96 GB. The growth is consistent with Ollama's prompt cache and
allocator retaining state rather than a fixed model footprint; either way, provision for
**up to ~4 GB for a long-running instance**, not 2 GB.

On 8 GB that is tight once the OS, the embedding model and a browser are included; 16 GB
is comfortable. A 4 GB machine is not a realistic target.

## Throughput

### Thread scaling

![Thread scaling](reports/2b-optiplex/thread-scaling.png)

1,110-token prompt, 128-token answer, `num_thread` varied:

| Threads | Prefill tok/s | Decode tok/s | Wall time |
|---:|---:|---:|---:|
| 1 | 18.4 | 5.6 | 79.9 s |
| 2 | 36.3 | 10.2 | 40.8 s |
| 3 | 50.5 | 13.1 | 31.7 s |
| 4 | 68.2 | 14.6 | 25.3 s |
| 6 | 81.2 | 14.2 | 22.6 s |
| 8 | — | 0.32† | — |

Prefill scales strongly to 6 threads; decode saturates at 3–4 threads (14.6 tok/s
at 4, 14.2 at 6 — within noise). Six threads is right for this workload because prefill
dominates: 6 threads is 19% faster than 4 on prefill and gives the lowest wall time.

† **Do not use 8 threads on a 6-core CPU.** On a 121-token prompt a 16-token answer took
62.6 s (0.32 tok/s). A 1,110-token/128-token request returned HTTP 500 after about
3 min 40 s and was killed. The oversubscription is pathological on this box, not merely
slower; the 8-thread row is not comparable to the 1,110-token rows above.

### Prompt length

![Prefill throughput and time-to-first-token vs prompt length](reports/2b-optiplex/prompt-scaling.png)

Six threads, 128 requested output tokens. Most answers ended at 63–71 tokens, so decode
is measured on those; the last column extrapolates to a 300-token answer. TTFT was
measured directly only at 2.1k (27.4 s); elsewhere it equals prefill time, since the
first generated token adds little.

| Prompt tokens | Prefill tok/s (processed) | Decode tok/s | Prefill time | TTFT (≈ prefill) | Total, 300-token answer |
|---:|---:|---:|---:|---:|---:|
| ~525 | 86 | 15.6 | 4.9 s | 4.9 s | ~24 s |
| ~758 | 85 | 15.0 | 7.7 s | 7.7 s | ~28 s |
| ~1,221 | 75 | 14.5 | 14.8 s | 14.8 s | ~36 s |
| ~2,132 | 75 | 13.0* | 26.9 s | 26.9 s | ~50 s* |
| ~3,972 | 64 | 10.3 | 60.1 s | 60.1 s | ~89 s |
| ~5,803 | 56 | 8.5 | 101.3 s | 101.3 s | ~137 s |

\* The prompt-scaling run at 2.1k measured 10.1 tok/s decode and took 33.5 s for its
66-token answer (57 s if extrapolated to 300). Thirteen other ~2.1k-context runs measured
12.5–13.4 tok/s, so the table uses the steady-state 13.0 tok/s and ~50 s.

Two things drive latency. First, processed prefill throughput falls as the prompt grows —
85 tok/s at 500 tokens to 56 tok/s at 5.8k — because attention cost grows with context.
Second, **decode itself slows with context**: 15.6 tok/s at 500 tokens, 13.0 at 2.1k,
8.5 at 5.8k. A long retrieved context hurts twice.

This is why the practical prompt budget is the thing to watch, not the model size. A
1.2k-token prompt reaches first token in 14.8 s; a 2.1k prompt takes 26.9 s — about 1.8×
longer. At 500 tokens it is ~5× faster than 2.1k.

### Decode length

At a 2.1k prompt, decode is flat at **~13 tok/s** for 32, 128 and (forced) 512 output
tokens: 13.3, 12.9 and 12.9 tok/s. A forced 512-token generation completed in 39.6 s of
decode time. Short answers are not faster per token; they are just shorter. The 10.1 tok/s
in the 2.1k prompt-scaling row is the one outlier against thirteen runs at 12.5–13.4.

Most test prompts stopped before 256/512 tokens because the model finished its answer.
That is a quality signal, not a speed one: the 2B does not ramble to fill the budget when
thinking is off.

### Time to first token

At a cold 2,140-token prompt, streaming TTFT was **27.1, 28.0 and 27.1 s** (mean 27.4 s).
That is almost exactly the 26.9 s prefill estimate, so TTFT is prefill-bound; the first
generated token costs little on top.

For the shorter, app-shaped prompts (594–1,412 tokens), TTFT was **3.6–14.2 s** warm
(median 9.2 s). Those runs share the common system/instruction header, which Ollama
caches between queries; the first query after a model load is colder and closer to the
prompt-length table.

## Sustained load and thermals

Four back-to-back 2.1k-prompt / 256-token runs:

| Run | Prefill tok/s | Decode tok/s | Package °C |
|---:|---:|---:|---:|
| 1 | 76.8 | 13.06 | 70 |
| 2 | 79.2 | 12.47 | 69 |
| 3 | 75.0 | 13.23 | 69 |
| 4 | 78.9 | 13.33 | 70 |

No decline across the run, no thermal throttle: package temperature stayed at 68–71 °C
against a 94 °C high / 100 °C critical, and the cores held ~3.3 GHz. The 35 W CPU TDP and the 7060's cooling are adequate for a 2B in
continuous single-stream use.

Fan noise and wall power were not measured. The CPU package sat at 70 °C, not at the
throttle limit, so this is a thermal-comfort question rather than a performance cliff.

## Concurrency

Ollama serves this configuration with one slot; requests queue.

| Parallel clients | Wall time | Per-request completion | Aggregate decode |
|---:|---:|---|---:|
| 2 | 29.2 s | 14.7 s, 29.2 s | ~15 tok/s |
| 4 | 58.5 s | 14.7, 29.3, 43.9, 58.5 s | ~15 tok/s |

The single-request baseline is ~14.7 s (the first completion in the 2-client run). There
is no batching gain: four clients take four times as long, and the fourth waits about a
minute. This is a single-user service. If two people use it, the second one
experiences the first one's queue.

## End-to-end app behaviour

The backend was run against the 2B with the real AU vector store and embedding model
(`/api/query`, five retrieved chunks). Two questions, each run twice:

| Query | Run | Wall time | Verified | Answer |
|---|---|---:|---|---|
| Buffer zones for broadacre cropping | 1 | **115.2 s** | true | correct, cites 4.7.19; 5,588 chars reasoning |
| Buffer zones for broadacre cropping | 2 | **86.8 s** | true | correct, cites 4.7.19; 4,769 chars reasoning |
| Cost of organic certification | 1 | **30.0 s** | true | warm refusal, no invented fee; 1,020 chars reasoning |
| Cost of organic certification | 2 | **22.8 s** | true | warm refusal; 1,290 chars reasoning |

The cost query was 22.8–30.0 s (1,020 and 1,290 characters of hidden reasoning). The
buffer query was **86.8–115.2 s** (4,769 and 5,588 characters of reasoning). With
thinking on, latency is mostly a function of how long the model chooses to reason, which
is not controlled — the same question varied by 28 s between two runs. This is the app as
it is configured today: `THINKING_PARAM=off` is a DeepSeek-specific switch and sends
nothing to Ollama, so the 2B's hybrid-thinking mode is **on by default** through the
OpenAI-compatible endpoint.

The app verifies before it streams, so the user-visible first token on a compliance
question is effectively the full 23–115 s, not the model's 5–14 s first token. Streaming
does not hide the verification wait.

### The thinking penalty, and the fix

Using the same cold 1.4k-token prompt and the `/v1/chat/completions` endpoint:

| Mode | Max tokens | Wall | Completion tokens | Content chars | Reasoning chars |
|---|---:|---:|---:|---:|---:|
| default (thinking on) | 256 | **38.0 s** | 256 | 102 | 814 |
| `reasoning_effort: "none"` | 256 | **21.0 s** | 68 | 224 | 0 |
| default (thinking on) | 2048 | **37.6 s** | 301 | 300 | 794 |
| `reasoning_effort: "none"` | 2048 | **20.9 s** | 68 | 224 | 0 |

![App queries and thinking modes](reports/2b-optiplex/app-and-thinking.png)

This is the single largest tuning win on this device: roughly **1.8× faster**, about four
times fewer generated tokens (256→68, 301→68), and often *longer* visible answers because
the answer is no longer competing with hidden reasoning for the budget.

Two controls that do **not** work on Ollama 0.40.16's OpenAI endpoint: a top-level
`"think": false` is ignored, and `chat_template_kwargs: {"enable_thinking": false}` did
not stop the reasoning either. `reasoning_effort: "none"` is the switch that works. The
native `/api/chat` endpoint honours `think:false`; the app uses `/v1`, so it needs the
former.

At `max_tokens 128`, the default thinking mode returned **empty content** — all 128
tokens went to reasoning. At the app's default 2048, content appears, but only after
~800 characters of hidden reasoning. That is the mechanism behind the slow local answers
described in `ACCURACY.md`; the empty-at-128 case is an additional finding here.

## Answer quality on this run

Seven app-shaped RAG prompts (real AU chunks, exact RAG prompt, streamed, checked with
the app's deterministic verifier):

| Query | Prompt tokens | TTFT | Total | Verified | Citations |
|---|---:|---:|---:|---|---|
| Buffer, broadacre | 594 | 5.8 s | 7.9 s | yes | 4.7.19 |
| Urea feed | 743 | 3.6 s | 9.3 s | yes | 7.2.2, 5.1.29 |
| Record retention | 1,184 | 9.3 s | 15.2 s | yes | 6.9.7, 3.4.3, 6.1.5 |
| Copper fungicide | 1,412 | 14.2 s | 18.5 s | **no** | 5.7.19 (not in excerpts) |
| Manure composting | 1,174 | 9.2 s | 14.0 s | yes | 4.6.2, 4.6 |
| 4-hectare exemption | 1,113 | 8.2 s | 11.0 s | yes | none (refusal) |
| Certification cost | 1,244 | 10.2 s | 17.5 s | yes | none (refusal) |

Six of seven verified; the copper answer was correct in direction but cited a clause
that was not in the excerpts, which the verifier caught (the app would retry, then
refuse). Both unanswerable questions were refused. This matches the earlier finding:
2B is the smallest model that answers in the right direction, but its citations still
need the gate fixes described in `MODEL_SIZING.md`.

## What this means

**Single user, asynchronous use:** yes. Warm, short-context questions land at 8–18 s;
a five-chunk compliance question is 23–115 s with thinking on. That is usable for a farmer who asks
one question and reads the answer, not for a chat interface.

**Multiple users:** no. Requests serialize; four users turn a 15 s answer into a 59 s
wait. The box has no headroom for batching.

**RAM:** 1.9 GB fresh, up to ~4.1 GB long-run. 8 GB is the practical minimum; 16 GB is
comfortable.

**CPU:** 6 threads for prefill-heavy RAG with thinking off. Four is nearly as good for
decode and may run cooler; 8 is broken on this 6-core part.

**GPU:** not present. On a T4-class card the same prompt is ~3.5 s end-to-end
([MODEL_SIZING.md](MODEL_SIZING.md)); the gap is an order of magnitude, not a tuning
detail.

## Recommended configuration for this device

1. **Disable thinking at the endpoint.** Send `reasoning_effort: "none"` on the
   OpenAI-compatible request, or call Ollama's `/api/chat` with `think:false`, or bake a
   no-think template. This is a ~1.8× latency win and prevents empty answers at small
   `max_tokens`.
2. **`num_thread = 6`** (physical cores). Never 8 on this CPU.
3. **Keep `num_ctx 8192`** only if prompts can reach 2.5k tokens. If the app is capped at
   five chunks, measure the real prompt size; 4096 may be sufficient and saves KV memory,
   but it does not reduce prefill time for the tokens actually sent.
4. **Keep the model loaded.** Cold load is only 2.3 s, but the first query pays full
   prefill; a persistent server avoids repeated load churn.
5. **Reduce retrieved chunks if latency is critical.** With thinking off, prefill is the
   bottleneck; going
   from 5 chunks to 4 cuts roughly 20% of prompt tokens, at a retrieval-quality cost.
6. **Do not promise streaming TTFT.** The app verifies before emitting, so the first
   visible token is the full verified answer latency.
7. **Use 16 GB if this is a shared machine.** Budget up to ~4 GB for the model process
   plus the OS, browser and embedding model; that is tight on 8 GB and comfortable on 16.

## Caveats

- One host, one to four runs per cell, shared with the DSH session and two Hermes
  processes; run-to-run variation was 10–40%.
- The prompt-length series uses repeated standards text, not natural prose; absolute
  tok/s will differ slightly on real documents.
- App-shaped TTFTs are warm-cache; the first query after a model load is slower.
- The quality sample is seven questions, not the human-adjudicated benchmark.
- No GPU, no Q8 comparison, no fan/wall-power measurement.
- Ollama version-specific: `reasoning_effort: "none"` behaviour may change in later
  releases.

## Reproduce

```bash
# start Ollama (workspace-local cache)
HOME=$PWD/.local/ollama-home \
OLLAMA_MODELS=$PWD/.local/ollama-home/.ollama/models \
  .local/ollama/bin/ollama serve

# the full matrix + the resumed phases (thread test stops at 6; see the 8-thread note)
.venv/bin/python .local/bench_2b_optiplex.py
.venv/bin/python .local/bench_2b_resume.py

# long generation and fair concurrency
.venv/bin/python .local/extra_2b_tests.py

# cache-busted thinking comparison
.venv/bin/python .local/fair_thinking_test.py

# app end-to-end (backend on :8081, then:)
.venv/bin/python .local/app_backend_test.py
```

The backend command used for the app measurements:

```bash
cd backend
HF_HOME=$PWD/../.hf_cache \
LLM_BASE_URL=http://127.0.0.1:11434/v1 LLM_MODEL=orgstandardsbot-2b \
LLM_API_KEY= THINKING_PARAM=off EMBEDDING_FAMILY=minicpm DEFAULT_COUNTRY=au \
../.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8081
```

Raw data: `.local/bench_2b_optiplex.json`, `.local/app_backend_results.json`,
`.local/fair_thinking_results.json`, `.local/bench_2b_optiplex.log`,
`.local/bench_2b_resume.log`, `.local/extra_2b_tests.log`,
`.local/fair_thinking_test.log`, `.local/app_backend_test.log`, `.local/backend_2b.log`.
Charts:
`reports/2b-optiplex/`.
