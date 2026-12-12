#!/usr/bin/env python3
"""Merge raw synthetic question files into versioned, labeled cohorts."""
from __future__ import annotations
import json
import re
from collections import Counter
from pathlib import Path

BASE = Path(__file__).resolve().parent
RAW = [BASE / f"raw_{x}.jsonl" for x in "abcd"] + [BASE / "raw_conversational.jsonl"]
STYLES = {"direct", "scenario", "yes_no", "quantity", "multi_part", "ambiguous",
          "colloquial", "adversarial", "comparison", "follow_up", "refusal_expected",
          "citation_trap"}
BEHAVIOURS = {"answer", "refuse", "clarify", "conversational"}


def norm(q: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", "", q.lower()).strip()


def main() -> None:
    rows, seen = [], set()
    for path in RAW:
        for line in path.read_text().splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            key = norm(r["question"])
            if key in seen:
                continue
            seen.add(key)
            r["id"] = f"au_syn_{len(rows) + 1:04d}"
            r["jurisdiction"] = "AU"
            r["provenance"] = "synthetic_llm_research_v1"
            r["needs_review"] = True
            r["split"] = "test" if len(rows) % 5 == 0 else "dev"
            r["expected_citations"] = [c for c in r.get("expected_citations", []) if isinstance(c, str)]
            r["citations_verified"] = False
            r["citation_status"] = "unverified_hint" if r["expected_citations"] else "none"
            rows.append(r)

    # stratify the split by topic rather than a single running counter
    by_topic = Counter()
    for r in rows:
        by_topic[r["topic"]] += 1
        r["split"] = "test" if by_topic[r["topic"]] % 5 == 0 else "dev"

    out = BASE / "au_questions_v1.jsonl"
    out.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n")

    mt = []
    for line in (BASE / "raw_multiturn.jsonl").read_text().splitlines():
        if line.strip():
            r = json.loads(line)
            r["jurisdiction"] = "AU"
            r["provenance"] = "synthetic_llm_research_v1"
            r["needs_review"] = True
            r["split"] = "test" if len(mt) % 5 == 0 else "dev"
            mt.append(r)
    (BASE / "au_multiturn_v1.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in mt) + "\n"
    )

    stats = {
        "single_turn": len(rows),
        "multi_turn": len(mt),
        "topics": dict(Counter(r["topic"] for r in rows)),
        "styles": dict(Counter(r["style"] for r in rows)),
        "behaviours": dict(Counter(r["expected_behavior"] for r in rows)),
        "answerable": dict(Counter(str(r["answerable"]).lower() for r in rows)),
    }
    (BASE / "cohort_stats.json").write_text(json.dumps(stats, indent=2) + "\n")
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
