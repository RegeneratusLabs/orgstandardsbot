# Which MiniCPM can steer OrgStandardsBot?

**Assessment date:** 6 December 2026
**Scope:** the local *reader* model — the LLM the RAG pipeline calls to turn retrieved
standards excerpts into a cited answer. Retrieval, embeddings and the verifier are held
constant. The current deployment `.env` points at a hosted DeepSeek model; this is about
the fully-local OpenBMB path.

## Verdict

| Question | Answer |
|---|---|
| Is there a MiniCPM5 smaller than the current 1B? | **No.** The MiniCPM5 family is 1B, 2B and 15B-A2.5B. There is no 0.5B MiniCPM5. |
| Smallest MiniCPM that *runs* this bot? | **MiniCPM4-0.5B** (the only smaller model), but it is not safe for this product. |
| Smallest MiniCPM worth running for compliance answers? | **MiniCPM5-2B** (Q4_K_M, 1.56 GB), and only after two fixes to the citation gate described below. |
| Can it run on consumer hardware? | **Yes** — 2.0 GB resident at 8k context, fits an 8 GB laptop. |
| At moderate token speed? | **Yes on Apple Silicon or a consumer GPU; marginal on an old CPU-only box.** |

The uncomfortable findings: the **1B model documented as the reader is not safe** for
compliance answers, and the **citation verifier both accepts uncited answers and misses
some of the citation formats the models produce**. Those two facts interact: a wrong
answer with no citation is marked verified, while a right answer whose clause is written
as a leading number (`4.7.19 Buffer zone…`) is not checked at all.

## What the bot actually asks of a model

From `backend/app/prompts.py` and `backend/app/rag/pipeline.py`:

- One user message containing the RAG prompt (up to ~2.5k tokens with five excerpts; the
  probe's shorter excerpts measured 0.6–1.6k), and up to 2,048 output tokens.
- The reader is served with `num_ctx 8192` (a Modelfile/Ollama setting; the app code does
  not set it, and two pipeline comments still say 4096).
- Answer **only** from the excerpts; cite the exact clause number; copy quantities
  verbatim; refuse warmly when the excerpts do not cover the question.
- No tool calls, no JSON schema, no multi-step agent loop. Tool-use benchmarks are
  therefore irrelevant here; instruction-following and context faithfulness are not.

The pipeline then runs `verify_answer()` (`backend/app/rag/citations.py`) over the output:
every *attributed* clause number and every quantity-with-unit must occur in the excerpts.
If not, the answer is regenerated once with a stricter prompt and then replaced by a
refusal.

## The candidates

| Model | Params (total / non-embed) | Context | Q4 footprint | License | Fit |
|---|---|---|---|---|
| [MiniCPM5-1B](https://huggingface.co/openbmb/MiniCPM5-1B) | 1.08B / 0.68B | 131,072 | 688 MB | Apache-2.0 | current default |
| [MiniCPM5-2B](https://huggingface.co/openbmb/MiniCPM5-2B) | 2.52B / 1.98B | 131,072 | 1.56 GB | Apache-2.0 | smallest viable |
| [MiniCPM4-0.5B](https://huggingface.co/openbmb/MiniCPM4-0.5B) (QAT Int4: [265 MB](https://huggingface.co/openbmb/MiniCPM4-0.5B-QAT-Int4-GGUF)) | 0.5B | 32,768 native (128k with YaRN) | 265 MB | Apache-2.0 | too weak |
| [MiniCPM5-15B-A2.5B](https://huggingface.co/openbmb/MiniCPM5-15B-A2.5B) | 15B / 2.5B active (MoE) | 524,288 | ~9 GB | Apache-2.0 | overkill for this task |

There is no official MiniCPM5-0.5B; only the 1B, 2B and 15B-A2.5B are in the MiniCPM5
collection. MiniCPM4-0.5B is the only smaller MiniCPM, and it is a generation older with
custom modelling code.

## Speed: measured and published

Measured on **this assessment host** — Intel i5-8500T, 6 cores/6 threads, 15 GB RAM,
**no GPU**, Ollama 0.40.16, `num_ctx 8192`, thinking disabled, ~1.9k-token prompt:

| Model | Prefill (tok/s) | Decode (tok/s) | 2k prompt + 300-token answer | Resident |
|---|---:|---:|---:|---:|
| MiniCPM4-0.5B QAT Int4 | 333 | 61.3 | **~11 s** | 0.45 GB |
| MiniCPM5-1B Q4_K_M | 205 | 19.8 | **~25 s** | 0.99 GB |
| MiniCPM5-2B Q4_K_M | 71.9 | 12.8 | **~51 s** | 2.0 GB |

Published measurements on consumer hardware:

| Hardware | Model | Decode | Prefill | Source |
|---|---|---:|---:|---|
| M4 MacBook Air 16 GB (Metal) | 1B Q4_K_M | 125–126 tok/s | not reported | [test](https://apisitlee.com/minicpm5-2b-local-agent-llamacpp-m4-gguf-test/) |
| M4 MacBook Air 16 GB (Metal) | 2B Q4_K_M | 53.3–53.6 tok/s | not reported | same |
| Tesla T4 15 GB (llama.cpp) | 2B Q4_K_M | 102.6 tok/s | 3,182 tok/s | [bench](https://huggingface.co/saidutta69/MiniCPM5-2B-GGUF) |
| Intel i3-6006U, 2C/4T, CPU-only | 2B Q4_K_M | 9.1 tok/s | 19.8 tok/s | [discussion](https://huggingface.co/openbmb/MiniCPM5-2B-GGUF/discussions/3) |

The host speed figures in the first speed table are single clean runs; repeat runs on
this host varied by 10–40% with load, so read them as ±25%, not precise ratings. Prefill
dominates latency. On a 2k-token RAG prompt the T4 does **~0.6 s prefill + 2.9 s decode ≈ 3.5 s**; the i3-6006U's quoted rates imply
**~101 s + 33 s ≈ 134 s**, which is why an old CPU-only laptop is batch/offline hardware.
On this host (i5-8500T) the same prompt is **~28 s + 23 s ≈ 51 s**. On the M4, decode
alone is **~6 s for a 300-token answer**; the cited test does not report a trustworthy
prefill figure, so no total is claimed for it.

**"Moderate" (defined here as ≥20 tok/s and ≤10 s to first token):**
- 2B on a T4-class GPU: **meets it comfortably** (~3.5 s end to end).
- 2B on Apple Silicon: **meets the decode bar** (53 tok/s); prefill was not measured in
  the source, so the time-to-first-token claim is unproven but plausible.
- 2B on old CPU-only: **misses it** (~13 tok/s, ~28 s prefill). A current 8-core laptop CPU
  should be roughly 2× this host, but that is an estimate to verify on the target device.
- 1B on old CPU: meets the speed bar (~20 tok/s, ~10 s prefill) — but see reliability.

## Reliability: the deciding evidence

A fair screen was run with **one common system prompt**, the app's `[Document N]` context
format, real AU standards chunks, temperature 0.1, thinking disabled, and the app's own
`verify_answer()`. Five questions were answerable from the excerpts; two were not (a
4-hectare buffer exemption that does not exist, and certification fees). Seven probes, one
run per model.

| Model | Answers with any clause reference | Expected clause, verifier-recognised | Citation recognised by the verifier | Correct refusal of the 2 unanswerable | Unsupported claim caught | Correct on the 5 answerable (manual read) |
|---|---:|---:|---:|---:|---:|---:|
| MiniCPM4-0.5B | 2/7 | 0/4 | 1/7 | 0/2 | 2 | 2/5 |
| MiniCPM5-1B | 3/7 | 1/4 | 2/7 | 1/2 | 2 | 2/5 |
| MiniCPM5-2B | 5/7 | 2/4 | 5/7 | 2/2 | 1 | 5/5 |

Two of the counted "unsupported" claims are verifier false positives: 0.5B wrote
"15 meters" where the excerpt says "metres", and 1B's correct denial of the 4-hectare
exemption repeats "4 hectares" from the question. The verifier is conservative here —
it refuses rather than risk a pass — but the counts should not be read as two fabrications
each. The 5/5 for 2B grades the direction of its answers: its copper answer imports a
"no sustainable alternatives" restriction that belongs to treated timber and an
antibiotics/electrolytes condition from a different table row, and its records citation is
misattributed. The substantive yes/no answers and the five-year period are
right; not every supporting detail is.

The two counts differ because the parser is format-sensitive: 1B's leading
`4.7.19 Buffer zone…` is not recognised, and in a source/page-labelled variant of the
same screen 2B's bracketed citations were missed too. More on that below.

Concrete failure modes:

- **MiniCPM4-0.5B** answered *"Yes, there is a buffer zone exemption for a farm under
  4 hectares"* — the exact fabrication `ACCURACY.md` was written to prevent. It also
  answered *"Yes, urea can be used as a feed supplement"* while quoting the clause that
  prohibits it, said copper sulphate *"cannot be used"* although the excerpt says copper
  sulphates are permitted, and invented Australian certification fees ("a few hundred to
  several thousand dollars"). It wrote two clause references — a leading `4.7.20` on an
  answer that then said the width was not stated, and `4.7.19` attached to the fabricated
  4-hectare exemption.
- **MiniCPM5-1B** answered *"No, manure does not have to be composted"* although the
  excerpt says all manures shall be composted, refused the urea question even though
  clause 7.2.2 was present, and answered the copper question with a bare
  *"Clause 4.7.19"* — a buffer-zone clause unrelated to copper. Its records answer was
  right and cited 3.4.3; the buffer answer was right but wrote the clause as a leading
  *"4.7.19 Buffer zone…"*, which the verifier does not recognise. It wrote a clause
  reference on 3 of 7 answers; 2 were verifier-recognised.
- **MiniCPM5-2B** answered all five answerable questions in the right direction,
  including the copper distinction, and refused both unanswerable ones. It cited `4.7.19`, `5.1.29/7.2.2`,
  `2.5.2` and `4.6`. It was not error-free: the copper answer cited `5.7.19`, a clause
  that is not in the excerpts, and the records answer labelled NASAA's `2.5.2` as an ACO
  2023 clause. The first is caught by the verifier; the second is the attribution gap the
  verifier cannot detect.

### The verifier is the real bottleneck

Two properties of `CitationCheck` matter more than the model choice:

1. **`ok` is true when there are no citations and no quantities.** `_generate_verified()`
   streams the answer as `verified: true`. A model that confidently answers with no
   citation bypasses the guard entirely. 0.5B had no verifier-recognised citation on six
   of seven probes; 1B on five of seven by the parser's count (it wrote a clause
   reference on three, but one was in an unrecognised form).
2. **The citation regex is narrower than the models' output.** A leading
   `4.7.19 Buffer zone…` is missed, as are bracketed forms such as `clause [7.2.2]` and
   `[4.6.2]` that 2B produced in a source/page-labelled variant of the same screen. A
  leading `4.7.20` on 0.5B's buffer answer is missed for the same reason. In
   this app-format run most of 2B's citations were recognised, but 1B's leading `4.7.19`
   was not, so its buffer answer was never checked.

Fixing (2) without fixing (1) would still let uncited answers through. Fixing (1) alone
would make the pipeline refuse good answers whose citations it cannot parse. Both are
needed. With both, 2B would have its buffer, urea, records and manure answers checked and
accepted, and its copper answer refused because `5.7.19` is not in the excerpts. 1B would
have its buffer and records answers checked and accepted, and would refuse the rest —
a refusal-heavy but safe reader. 0.5B would refuse all seven.

This is why the model floor is 2B rather than 1B: **1B's wrong answers are mostly
uncited, and an uncited wrong answer is the failure the current system is blindest to.**

## Can it run on consumer hardware?

| Device class | MiniCPM5-1B | MiniCPM5-2B | Verdict |
|---|---|---|---|
| 8 GB RAM laptop, no GPU | 0.99 GB resident, ~20 tok/s on this 6-core | 2.0 GB resident, ~13 tok/s | Both fit; 2B is slow but usable offline |
| 16 GB Apple Silicon | ~125 tok/s | ~53 tok/s | 2B is the sweet spot |
| RTX 3060 12 GB / T4 16 GB | not measured | ~100+ tok/s (T4 measured; 3060 estimated) | 2B at interactive speed |
| 8 GB phone (1B's design target) | runs | not the target | 1B for offline demo only |

The 2B's 2.0 GB resident footprint at 8k context is the number that matters: it fits every
consumer machine that can run a 7B Q4 model and leaves room for the OS. The 15B-A2.5B MoE
(~9 GB at Q4) is a 16 GB-class desktop model and is not needed for single-turn RAG.

## Recommendation

1. **Use MiniCPM5-2B Q4_K_M as the local reader** if the local path is meant to be
   trustworthy. It is the smallest model that answered the screening questions in the right direction
   and refused the unanswerable ones, and it runs at 50+ tok/s on Apple Silicon and 100+
   tok/s on a consumer GPU.
2. **Fix the citation gate before changing the model.** Require at least one recognised
   citation on the compliance path (`check.no_citation` → retry/refuse), and widen the
   parser to accept bracketed and leading clause numbers. Without this, "verified: true"
   is not evidence of grounding for any model in this class.
3. **Do not ship MiniCPM4-0.5B** for compliance answers. It is fast (~62 tok/s on this CPU)
   and tempting for a demo, but it reproduces the exact fabrication the product is designed
   to refuse. Its 4-hectare answer was caught only because it repeated a quantity; its
   wrong urea, copper and manure answers passed as verified with no citation at all.
4. **Keep 1B only for offline/demo use.** With the gate fixes it becomes safe but
   refusal-heavy; without them it is unsafe. It is not a compliance reader as shipped.
5. **Disable thinking for the local path.** The 1B's hybrid-thinking mode consumed the full
   700-token budget (23.8 s) and returned **empty content** in a saved test; the same model
   with thinking disabled returned content in 1.4 s in the app-format screen
   (`.local/fair_probe_results.json`).
   If local responses take 57–99 s (`ACCURACY.md`), check this first.
6. **Validate on the target device and with the real benchmark.** Seven probes are a
   screen, not a release gate. The repo's own standard is `fabrication_rate = 0` over
   human-verified items with a judge that is a different model (`ACCURACY.md`). Run that
   for 1B, 2B and 0.5B before changing the default.

## What would change this answer

- A **citation-format fine-tune** of 1B — the fine-tuning track removed in commit
  `fef3dbb` — could move the floor back down to 1B. Without it, prompt engineering alone
  did not make 1B attribute its claims.
- A **no-citation gate plus a wider citation parser** makes 1B safe (refuse-heavy) on
  CPU-only hardware, but probably not pleasant: it would decline many questions it can
  answer.
- A newer **MiniCPM5-0.5B**, if OpenBMB ships one, needs the same screen before it is
  trusted; size alone is not the predictor — 0.5B is a different generation, and the 1B
  already shows that 1B-class is the edge of this contract.

## Caveats

This is a seven-question screen on one host, one run per model, with hand-picked excerpts
chosen to contain the answer. It is not the human-adjudicated benchmark, it is not
end-to-end retrieval, and "correct on the 5 answerable" is a manual reading, not a
human-verified label. Temperature was 0.1, so sampling variance is small but not zero.
External throughput figures come from community tests with different prompt lengths and
quantisation; they are directionally useful, not interchangeable with the local numbers.

## Reproduce

The fair screen and the supporting probes are working artifacts in `.local/` (git-ignored),
not part of the shipped eval harness:

```bash
# common system prompt, app-format context, all three models
STYLE=app .venv/bin/python .local/fair_probe.py

# throughput on this host
python3 .local/bench_ollama.py orgstandardsbot:latest 6
python3 .local/bench_ollama.py hf.co/openbmb/MiniCPM5-2B-GGUF:Q4_K_M 6
python3 .local/bench_ollama.py hf.co/openbmb/MiniCPM4-0.5B-QAT-Int4-GGUF:q4_0 6
```

Raw results: `.local/fair_probe_results.json` (app-format screen),
`.local/fair_probe_labels.json` (source/page-labelled variant), `.local/ollama_ps.log`
(resident memory), `.local/thinking_evidence.log` (thinking failure). The numbers above are from one host and one run per model
unless stated; treat them as directional.
