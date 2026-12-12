# Synthetic AU question cohort v1

This directory contains a generated test cohort for OrgStandardsBot (AU), plus the
research notes and validation tooling.

Files:

- `RESEARCH.md` — sources and observed question patterns.
- `au_questions_v1.jsonl` — 340 single-turn questions: 16 topics x 20 plus 20 conversational.
- `au_multiturn_v1.jsonl` — 30 multi-turn dialogs (user turns only).
- `cohort_stats.json` — counts by topic/style/behaviour.
- `citation_review.csv` — every expected-citation hint and examples; all hints are marked `citations_verified: false` in the cohort until independently checked.
- `validate_synthetic.py` — schema, duplicate and coverage checks.
- `build_cohort.py` — merges `raw_*.jsonl` into the versioned files.
- `raw_*.jsonl` — generator output; kept for provenance, not used by the app.

Every record is `needs_review: true`. Labels are synthetic and must not be treated
as a release gate until human-adjudicated. `expected_citations` are hints; the
installed standards corpus is the source of truth.

Regenerate/validate:

```bash
python3 evals/synthetic/build_cohort.py
python3 evals/synthetic/validate_synthetic.py
```
