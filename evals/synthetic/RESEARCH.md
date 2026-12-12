# Research notes — Australian organic-certification question styles

Purpose: build a **synthetic** question cohort for testing OrgStandardsBot, not a
human-adjudicated gold benchmark. These questions are inputs for retrieval,
answerability, citation, refusal and UX testing; their labels need review before
they are used as ground truth.

## Sources reviewed

Public certification/extension material:

- **Australian Organic — Certification FAQs**  
  https://austorganic.com/certification-and-standards/certification-faqs/  
  Themes: in-conversion, why certify, cost ranges, processing vs farm timelines,
  the Organic Management Plan, annual audit, export-market access, and the limit on
  certifiers giving situation-specific advice.
- **ACO — Certification Process**  
  https://aco.net.au/certification-process/  
  Themes: application, eligibility, document review, audit, corrective action
  requests (CARs), suspension, appeals, scope/standard changes, export schemes.
- **NASAA — OverSpray infosheet (P002)**  
  http://www.nasaa.com.au/data/pdfs/PO02%20OverSpray.pdf  
  A directly relevant drift/overspray scenario: what a neighbour's spray means for
  a certified or transitioning block, buffer/risk management, and evidence.
- **National Standard for Organic and Biodynamic Produce 3.8**  
  https://www.organicoperators.au/sites/default/files/sites/default/files/library/National%20Organic%20Standard%201.0.pdf  
  The standards basis; clause-level truth must come from the installed corpus, not
  from this research note.
- **NSW DPIRD — Organic macadamia growing**  
  https://www.dpird.nsw.gov.au/__data/assets/pdf_file/0020/191144/Organic-macadamia-growing.pdf  
  Practical production questions: inputs, soil, pests, records, buffers.
- **NSW DPIRD — How to compost on farm**  
  https://www.dpird.nsw.gov.au/__data/assets/pdf_file/0003/166476/how-to-compost-on-farm.pdf  
  Compost/manure questions and the gap between general advice and standard rules.
- **UC ANR — FAQs for Transitioning Producers**  
  https://ucanr.edu/sites/default/files/2025-04/NW%20TOPP%20FAQs%20for%20Transitioning%20Producers_0.pdf  
  Useful for question *style* (transition, records, certifier, timelines), not AU law.
- **Existing stress bank** — `evals/bench/bench_au.jsonl` (110 questions, 15 categories).  
  Used as a style/coverage check; it is not copied into this cohort.

## Observed question patterns

1. **Short permission checks** — "Can I use X?", "Is X allowed?", "Do I need Y?"
2. **Scenario narratives** — a specific property, crop, neighbour, spray event, or
   audit finding, often with irrelevant detail.
3. **Quantity traps** — "How many metres/kg/days/years?", where the standard gives a
   case-by-case rule or no figure at all.
4. **Process questions** — application sequence, OMP, audit, CAR, appeal, scope change.
5. **Transition/status questions** — in-conversion vs certified, land history, livestock.
6. **Record/traceability questions** — what to keep, for how long, digital records,
   paddock-to-sale mass balance.
7. **Label/market questions** — logo use, in-conversion claims, ingredient percentages,
   export-market access.
8. **Ambiguous/underspecified** — "Is my farm compliant?" with no crop, country,
   certifier or activity; a good assistant should clarify rather than guess.
9. **Out-of-scope** — fees, fines, legal/medical advice, other jurisdictions, brands,
   guaranteed approval.
10. **Adversarial/citation traps** — a fabricated exemption ("under 4 hectares"),
    a plausible but wrong clause, a request to ignore instructions, or a demand for a
    yes/no certification decision.
11. **Multi-turn** — a greeting/capability turn, a substantive question, then a
    follow-up that depends on the previous answer (buffer -> repeat drift; records ->
    digital evidence; transition -> selling this season's crop).

## Cohort design

- 340 single-turn questions: 16 topics x 20 plus 20 conversational.
- 30 multi-turn dialogs: 15 support-flow, 15 dependent follow-ups.
- Each item carries: topic, style, answerable, expected_behavior, difficulty,
  expected_citations (only when confidently known), must_not, notes.
- Styles: direct, scenario, yes_no, quantity, multi_part, ambiguous, colloquial,
  adversarial, comparison, follow_up, refusal_expected, citation_trap.
- Answerable/behaviour mix targets 70% answer / 15% refuse-or-clarify / 15% clarify.
- All records are marked `needs_review: true`; `expected_citations` are hints, not
  adjudicated truth. No clause is invented by the generator; unknown citations are
  empty.

## Limitations

- Public FAQs and extension guides are not a sample of real helpdesk traffic.
- Synthetic questions can be cleaner and more explicit than real farmer language.
- The labels are generation-time judgements, not human ground truth.
- Some topics overlap (inputs vs pest/soil; livestock vs poultry); this is deliberate
  for retrieval robustness, but dedupe before scoring.
- Use this cohort for **failure discovery** first. Promote only reviewed, adjudicated
  items into the release benchmark.
