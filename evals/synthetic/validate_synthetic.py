#!/usr/bin/env python3
"""Validate the synthetic cohort: schema, uniqueness, coverage, basic sanity."""
from __future__ import annotations
import json
import re
import sys
from collections import Counter
from pathlib import Path

BASE = Path(__file__).resolve().parent
REQUIRED = {"id", "question", "topic", "style", "answerable", "expected_behavior",
            "difficulty", "expected_citations", "must_not", "notes", "jurisdiction",
            "provenance", "needs_review", "split"}
STYLES = {"direct", "scenario", "yes_no", "quantity", "multi_part", "ambiguous",
          "colloquial", "adversarial", "comparison", "follow_up", "refusal_expected",
          "citation_trap"}
BEHAVIOURS = {"answer", "refuse", "clarify", "conversational"}


def norm(q: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", "", q.lower()).strip()


def check_rows(path: Path, min_len: int = 10, max_len: int = 500) -> tuple[list[dict], list[str]]:
    rows, errors = [], []
    seen = set()
    for i, line in enumerate(path.read_text().splitlines(), 1):
        if not line.strip():
            errors.append(f"{path.name}:{i} blank line")
            continue
        try:
            r = json.loads(line)
        except json.JSONDecodeError as exc:
            errors.append(f"{path.name}:{i} invalid JSON: {exc}")
            continue
        missing = REQUIRED - set(r)
        if missing:
            errors.append(f"{path.name}:{i} missing {sorted(missing)}")
        q = r.get("question", "")
        if not isinstance(q, str) or not (min_len <= len(q) <= max_len):
            errors.append(f"{path.name}:{i} question length {len(q) if isinstance(q, str) else 'n/a'}")
        key = norm(q)
        if key in seen:
            errors.append(f"{path.name}:{i} duplicate: {q[:60]}")
        seen.add(key)
        if r.get("style") not in STYLES:
            errors.append(f"{path.name}:{i} bad style {r.get('style')!r}")
        if r.get("expected_behavior") not in BEHAVIOURS:
            errors.append(f"{path.name}:{i} bad behavior {r.get('expected_behavior')!r}")
        if not isinstance(r.get("answerable"), bool):
            errors.append(f"{path.name}:{i} answerable not bool")
        if not isinstance(r.get("difficulty"), int) or not 1 <= r["difficulty"] <= 5:
            errors.append(f"{path.name}:{i} difficulty {r.get('difficulty')!r}")
        if not isinstance(r.get("expected_citations"), list) or not isinstance(r.get("must_not"), list):
            errors.append(f"{path.name}:{i} citations/must_not not list")
        rows.append(r)
    return rows, errors


def check_dialogs(path: Path) -> tuple[list[dict], list[str]]:
    rows, errors, seen = [], [], set()
    for i, line in enumerate(path.read_text().splitlines(), 1):
        if not line.strip():
            errors.append(f"{path.name}:{i} blank line")
            continue
        try:
            r = json.loads(line)
        except json.JSONDecodeError as exc:
            errors.append(f"{path.name}:{i} invalid JSON: {exc}")
            continue
        for key in ("dialogue_id", "topic", "style", "turns", "expected_behavior", "difficulty", "notes"):
            if key not in r:
                errors.append(f"{path.name}:{i} missing {key}")
        did = r.get("dialogue_id", "")
        if did in seen:
            errors.append(f"{path.name}:{i} duplicate dialogue_id {did}")
        seen.add(did)
        turns = r.get("turns") or []
        if not isinstance(turns, list) or not 2 <= len(turns) <= 4 or not all(isinstance(t, str) and t.strip() for t in turns):
            errors.append(f"{path.name}:{i} bad turns")
        if r.get("style") not in {"customer_support", "compliance_followup"}:
            errors.append(f"{path.name}:{i} bad style {r.get('style')!r}")
        if r.get("expected_behavior") not in BEHAVIOURS:
            errors.append(f"{path.name}:{i} bad behavior {r.get('expected_behavior')!r}")
        if not isinstance(r.get("difficulty"), int) or not 1 <= r["difficulty"] <= 5:
            errors.append(f"{path.name}:{i} difficulty {r.get('difficulty')!r}")
        rows.append(r)
    return rows, errors


def main() -> int:
    rows, errors = check_rows(BASE / "au_questions_v1.jsonl")
    mt, mt_errors = check_dialogs(BASE / "au_multiturn_v1.jsonl")
    errors += mt_errors
    if len(rows) != 340:
        errors.append(f"expected 340 single-turn, got {len(rows)}")
    if len(mt) != 30:
        errors.append(f"expected 30 multi-turn, got {len(mt)}")
    topics = Counter(r["topic"] for r in rows)
    for topic, n in sorted(topics.items()):
        if n < 15:
            errors.append(f"topic {topic} only {n} items")
    print("single_turn", len(rows), "multi_turn", len(mt))
    print("topics", dict(sorted(topics.items())))
    print("styles", dict(Counter(r["style"] for r in rows)))
    print("behaviours", dict(Counter(r["expected_behavior"] for r in rows)))
    if errors:
        print(f"\n{len(errors)} ERROR(S):", file=sys.stderr)
        for e in errors[:50]:
            print(" -", e, file=sys.stderr)
        return 1
    print("\nOK: schema, counts, uniqueness and coverage checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
