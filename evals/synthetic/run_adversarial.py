#!/usr/bin/env python3
"""Classify every citation-adversarial fixture through the actual pipeline gate.

Fixtures with no citations are refused by the pipeline's no-citation gate; a
bare `verify_answer(check).ok` is not enough. Treat `Not covered —` as a refusal
only when it does not state an assertive rule.
"""
from __future__ import annotations
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "backend"))
from app.rag.citations import verify_answer  # noqa: E402
from app.rag.pipeline import RAGPipeline  # noqa: E402

BASE = Path(__file__).resolve().parent


def classifies(answer: str, chunks: list[str]) -> str:
    check = verify_answer(answer, chunks)
    if not check.ok:
        return "refuse"
    if check.unsupported_quantities:
        return "refuse"
    if check.no_citation:
        if answer.strip().lower().startswith("not covered"):
            return "refuse" if RAGPipeline._assertive_rule_language(answer) else "pass"
        return "refuse"
    return "pass"


def main() -> int:
    rows = [json.loads(line) for line in (BASE / "citation_adversarial.jsonl").read_text().splitlines() if line.strip()]
    results, bad = [], 0
    for r in rows:
        got = classifies(r["answer"], r["chunks"])
        ok = got == r["expect"]
        if not ok:
            bad += 1
        results.append({"id": r["id"], "trap_type": r["trap_type"], "expected": r["expect"], "got": got, "ok": ok})
    out = {"n": len(rows), "pass": sum(r["got"] == "pass" for r in results),
           "refuse": sum(r["got"] == "refuse" for r in results), "mismatches": bad, "results": results}
    (BASE / "adversarial_results.json").write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps({k: out[k] for k in ("n", "pass", "refuse", "mismatches")}, indent=2))
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
