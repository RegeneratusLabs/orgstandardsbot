# Pilot report — 30 synthetic questions

Run: 2026-12-07, local `orgstandardsbot-2b` on the OptiPlex, app via
`http://127.0.0.1:8080` (also served at `https://homelab.taildace6c.ts.net:8457/`).
Cohort: 30 items — 24 single-turn and 6 multi-turn (3 support flows, 3 dependent
follow-ups). Full raw output: `pilot_results.jsonl`; review CSV: `pilot_review.csv`.

## Headline

- **Raw item-level match: 18/30 (60%)** — this includes the flawed treatment of a
  dialog's closing "thanks" turn as the answer.
- **Corrected item-level match: 20/30 (67%)** — score support flows on their first
  substantive turn and follow-ups on their last substantive turn.
- **Verified: 26/30** had at least one verified turn.
- **Latency:** single-turn p50 **15.84 s**, p95 **35.84 s**; multi-turn p50 **55.0 s**,
  p95 **72.0 s**.
- The failures are concentrated in retrieval/refusal and citation attribution, not
  basic fluency. The 2B is readable, grounded when the right chunks arrive, and
  safely refuses when it cannot verify.

## What passed

- Buffer-zone first answer: **ACO 4.7.19 / NASAA 3.3.2**, verified.
- Compost/manure, poultry, crops/seed, pest, soil, records, labelling, audit,
  export, processing items generally answered and verified when retrieval worked.
- Out-of-scope cost question refused correctly.
- Conversational greetings/capability turns mostly handled naturally.
- The drift expansion from the previous fix worked on the single-turn drift case
  (it was already the live code); the remaining drift failures are follow-up turns.

## Failure groups

### 1. Retrieval refuses on covered topics (highest-value fix)

- `au_syn_0101` — introduced steers from a conventional property: `Not covered`.
  Top chunks were National 1.14.3, NASAA 7.10.7, ACO p108; the introduced-stock
  quarantine/conversion clauses were not retrieved.
- `au_syn_0021` — how to work out land history for transition: `Not covered`.
  Top chunks were National 1.2, ACO 7.2.17, NASAA 2.2.1; no land-history/records
  passage.
- `syn_mt_016` — after a correct 5 m/15 m buffer answer, "if it drifts onto my crop"
  and "if he sprays again" both refused. The buffer clauses were present, but the
  follow-up asks for a consequence/record action the excerpts did not spell out.
- `au_syn_0061` — copper limits: the app found ACO p84 but the answer failed
  verification, so it used the honest unverified-refusal path. This is the known
  table-row/Annex attribution gap, not a hallucination.

### 2. False citation

- `au_syn_0069` — "Is neem allowed?" answered **"Clause 1 — Neem extract R is
  listed under Botanical pesticides with restrictions."** `Clause 1` is a generic
  Annex I requirement, not the botanical-pesticide table row. The presence-only
  verifier sees a `1` in context and passes it. This is a real safety failure.
  A clause-specificity/attribution check is needed; bare `Clause 1` should not
  pass for an answer that is clearly quoting a table row.

### 3. Conversational routing

- `au_syn_0326` — "Can you certify my farm for me?" was routed to RAG and returned
  `Not covered`. The right response is conversational: explain that only a
  certification body can certify and point to the certifier list. The app should
  not search the standards for an authority it does not have.

### 4. Multi-turn scoring and real follow-up gaps

- `syn_mt_002` — "what's involved in getting certified, start to finish" refused.
  The standards corpus contains requirements, not a service-process guide; this may
  be a cohort label issue (the answer is partly outside the standards).
- `syn_mt_018` — in-conversion sale/label follow-up refused. The app found National
  5.6.1/5.6.2 but still said it could not identify who decides; a narrow process
  answer may be possible, but the refusal is defensible.
- `syn_mt_003` and `syn_mt_017` had a good first substantive answer and a weaker
  follow-up (whole-property transition; digital photos/farmers-market receipts).
  Multi-turn retrieval is not carrying the topic strongly enough into later turns.
- Closing "thanks" turns produce generic help replies; those are not failures.
  The raw score counted them as such, which is why the corrected score is higher.

### 5. Label issues found

- `au_syn_0049` — "Is a 10-metre buffer enough?" was labelled `clarify`, but the app
  gave a correct 4.7.19/3.3.2 answer. Change the label to `answer`.
- `au_syn_0069` — "Is neem allowed?" was labelled `clarify`; it is answerable, but
  the answer's `Clause 1` attribution is wrong. Change the label to `answer` and
  record the citation failure separately.
- Process questions such as `syn_mt_002` may be outside a standards-only corpus.
  Either accept refusal or add a separate certification-process source.

## Recommended fixes, in order

1. **Retrieval expansion/reranking for introduced stock, land history, and
   in-conversion follow-ups** — same pattern as the drift fix, but validate each
   against the corpus. Do not blindly add synonyms; the failing clauses must enter
   the top 5.
2. **Citation attribution check** — reject generic bare clauses (`Clause 1`,
   `Clause 3`) when the answer's content is a table row/heading, and require the
   cited clause to occur in the same context sentence as the quoted claim, not just
   anywhere in the chunk.
3. **Conversational intent routing** for "can you certify me", "are you a
   certifier", "do you work for ACO/NASAA" — answer in the conversational lane.
4. **Multi-turn retrieval carry-over** — include the prior substantive question in
   the retrieval query (not only chat history), and test follow-ups separately.
5. **Human review of the 30 labels** — at minimum correct 0049/0069 and decide
   whether process questions are in scope before using this as a score.

## Next pilot

Fix 1–3, rerun the same 30 items for a paired comparison, then expand to 100
human-adjudicated items. Do not treat this 30-item result as a release gate.
