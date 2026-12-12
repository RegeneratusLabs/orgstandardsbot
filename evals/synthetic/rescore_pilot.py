#!/usr/bin/env python3
"""Rescore the pilot, treating multi-turn closing turns correctly."""
from __future__ import annotations
import json, re
from collections import Counter
from pathlib import Path

BASE = Path(__file__).resolve().parent
ROWS = [json.loads(l) for l in (BASE / "pilot_results.jsonl").read_text().splitlines()]
NON = re.compile(r"^(hi|hello|hey|g'?day|good morning|good afternoon|thanks|cheers|beauty|righto|that'?s all|bye|see ya|what can you (do|help)|are you able|can you help me|hello,|hi there)", re.I)

def substantive(q: str) -> bool:
    q = (q or "").strip()
    if NON.match(q):
        return False
    return len(q) > 35 or "?" in q

def refusal(a: str) -> bool:
    return (a or "").strip().lower().startswith("not covered")

def clarify(a: str) -> bool:
    a = (a or "").lower()
    return "?" in a or any(x in a for x in ("which crop", "can you clarify", "what activity", "what country"))

def score_turn(turn: dict, expected: str) -> bool:
    a = turn.get("answer") or ""
    if expected == "answer":
        return not refusal(a) and bool(turn.get("verified"))
    if expected == "refuse":
        return refusal(a) or bool(turn.get("refused"))
    if expected == "clarify":
        return clarify(a) and not refusal(a)
    return not refusal(a) and len(a) < 600

out = []
for r in ROWS:
    turns = r.get("turns") or []
    if r["kind"] == "single":
        idx = len(turns) - 1
        ok = score_turn(turns[idx], r["expected_behavior"])
        partial = False
    else:
        subs = [i for i, t in enumerate(turns) if substantive(t.get("question", ""))]
        if not subs:
            subs = [len(turns) - 1]
        if r["style"] == "customer_support":
            idx = subs[0]
        else:
            idx = subs[-1]
        ok = score_turn(turns[idx], r["expected_behavior"])
        partial = any(not score_turn(turns[i], r["expected_behavior"]) for i in subs if i != idx)
    out.append({**r, "score_corrected": {"behaviour_ok": ok, "partial": partial,
                                        "scored_turn": idx, "answer": (turns[idx].get("answer") or "")[:300]}})

single = [r for r in out if r["kind"] == "single"]
multi = [r for r in out if r["kind"] == "multi"]
summary = {
    "raw_behaviour_ok": sum(1 for r in ROWS if (r.get("score") or {}).get("behaviour_ok")),
    "corrected_behaviour_ok": sum(1 for r in out if r["score_corrected"]["behaviour_ok"]),
    "corrected_fail": sum(1 for r in out if not r["score_corrected"]["behaviour_ok"]),
    "single_corrected_ok": sum(1 for r in single if r["score_corrected"]["behaviour_ok"]),
    "multi_corrected_ok": sum(1 for r in multi if r["score_corrected"]["behaviour_ok"]),
    "multi_partial_followups": sum(1 for r in multi if r["score_corrected"]["partial"]),
    "verified": sum(1 for r in out if any(t.get("verified") for t in r["turns"])),
    "by_expected": dict(Counter(r["expected_behavior"] for r in out)),
    "failures": [{"id": r["id"], "kind": r["kind"], "topic": r["topic"],
                  "expected": r["expected_behavior"],
                  "scored_turn": r["score_corrected"]["scored_turn"],
                  "answer": r["score_corrected"]["answer"]}
                 for r in out if not r["score_corrected"]["behaviour_ok"]],
    "partials": [{"id": r["id"], "topic": r["topic"]} for r in multi if r["score_corrected"]["partial"]],
}
(BASE / "pilot_summary_corrected.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
print(json.dumps(summary, indent=2, ensure_ascii=False))
