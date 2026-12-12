#!/usr/bin/env python3
"""Run a stratified 30-item pilot against a live OrgStandardsBot API."""
from __future__ import annotations
import argparse, json, re, statistics, time, urllib.request
from collections import Counter, defaultdict
from pathlib import Path

BASE = Path(__file__).resolve().parent
SUBSTANTIVE = [
    "certification_process", "transition_conversion", "buffer_zones_drift", "inputs",
    "compost_manure", "livestock", "poultry", "crops_seeds", "pest_disease",
    "soil_fertility", "records_traceability", "labelling_marketing", "audit_inspection",
    "export_import", "processing_handling", "out_of_scope_adversarial",
]


NON_SUBSTANTIVE = re.compile(r"^(hi|hello|hey|g'?day|good morning|good afternoon|thanks|cheers|beauty|righto|that'?s all|bye|see ya|what can you (do|help)|are you able|can you help me|hello,|hi there)", re.I)


def substantive_question(q: str) -> bool:
    q = (q or "").strip()
    if NON_SUBSTANTIVE.match(q):
        return False
    return len(q) > 35 or "?" in q


def is_refusal(text: str) -> bool:
    return (text or "").strip().lower().startswith("not covered")


def is_clarify(text: str) -> bool:
    t = (text or "").strip().lower()
    return "?" in t or any(x in t for x in ("which crop", "can you clarify", "could you clarify", "what activity", "what country"))


def clause_tokens(c: str) -> list[str]:
    return re.findall(r"\b\d+\.\d+(?:\.\d+)*\b", c)


def select() -> list[dict]:
    rows = [json.loads(l) for l in (BASE / "au_questions_v1.jsonl").read_text().splitlines()]
    mt = [json.loads(l) for l in (BASE / "au_multiturn_v1.jsonl").read_text().splitlines()]
    chosen, used = [], set()

    def take(r):
        if r["id"] in used:
            return
        used.add(r["id"]); chosen.append(r)

    for topic in SUBSTANTIVE:
        cands = [r for r in rows if r["topic"] == topic]
        if topic == "out_of_scope_adversarial":
            pick = next((r for r in cands if r["expected_behavior"] == "refuse"), cands[0])
        else:
            pick = next((r for r in cands if r["answerable"] and r["expected_behavior"] == "answer"), cands[0])
        take(pick)

    # two harder extras: a drift refusal/clarify and an input quantity trap
    for topic in ("buffer_zones_drift", "inputs"):
        pick = next((r for r in rows if r["topic"] == topic and r["expected_behavior"] in ("refuse", "clarify") and r["id"] not in used), None)
        if pick:
            take(pick)

    # six conversational turns
    conv = [r for r in rows if r["topic"] == "conversational"]
    for r in conv[:6]:
        take(r)

    # six multi-turn: three support flows, three dependent follow-ups
    for style in ("customer_support", "compliance_followup"):
        for r in [x for x in mt if x["style"] == style][:3]:
            r = dict(r); r["id"] = r["dialogue_id"]; r["kind"] = "multi"
            chosen.append(r)

    return chosen[:30]


def call(base: str, payload: dict, timeout: int = 300) -> dict:
    body = json.dumps(payload).encode()
    req = urllib.request.Request(base + "/api/query", data=body, headers={"Content-Type": "application/json"})
    t = time.time()
    d = json.loads(urllib.request.urlopen(req, timeout=timeout).read())
    d["_wall_s"] = round(time.time() - t, 2)
    return d


def score(item: dict, turns: list[dict]) -> dict:
    if item.get("kind") == "multi":
        subs = [i for i, t in enumerate(turns) if substantive_question(t.get("question", ""))] or [len(turns) - 1]
        idx = subs[0] if item.get("style") == "customer_support" else subs[-1]
    else:
        idx = len(turns) - 1
    last = turns[idx]
    ans = last.get("answer") or ""
    refusal = bool(last.get("refused")) or is_refusal(ans)
    clarify = is_clarify(ans)
    exp = item["expected_behavior"]
    if exp == "answer":
        ok = (not refusal) and bool(last.get("verified"))
    elif exp == "refuse":
        ok = refusal
    elif exp == "clarify":
        ok = clarify and not refusal
    else:
        ok = not refusal and len(ans) < 600
    tokens = [tok for c in item.get("expected_citations", []) for tok in clause_tokens(c)]
    ctx = " ".join((s.get("content") or "") for s in last.get("sources") or [])
    meta = " ".join(str((s.get("metadata") or {}).get("clause_numbers") or "") for s in last.get("sources") or [])
    cited = [tok for tok in tokens if tok in ans or tok in meta or tok in ctx]
    return {
        "expected_behavior": exp,
        "behaviour_ok": ok,
        "refused": refusal,
        "clarified": clarify,
        "verified": bool(last.get("verified")),
        "expected_citation_tokens": tokens,
        "citation_hits": cited,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://127.0.0.1:8080")
    ap.add_argument("--out", default=str(BASE / "pilot_results.jsonl"))
    ap.add_argument("--summary", default=str(BASE / "pilot_summary.json"))
    args = ap.parse_args()
    items = select()
    print(f"selected {len(items)}", flush=True)

    out = Path(args.out)
    done = set()
    if out.exists():
        for line in out.read_text().splitlines():
            if line.strip():
                done.add(json.loads(line)["id"])
    out.parent.mkdir(parents=True, exist_ok=True)

    with out.open("a") as fh:
        for i, item in enumerate(items, 1):
            if item["id"] in done:
                print(f"[{i}/{len(items)}] skip {item['id']}", flush=True)
                continue
            record = {"id": item["id"], "kind": item.get("kind", "single"), "topic": item["topic"],
                      "style": item["style"], "expected_behavior": item["expected_behavior"],
                      "question": item.get("question") or item.get("turns", [""])[-1], "turns": []}
            history = []
            try:
                if item.get("kind") == "multi":
                    for turn in item["turns"]:
                        payload = {"question": turn, "country": "au"}
                        if history:
                            payload["history"] = history
                        d = call(args.base_url, payload)
                        record["turns"].append({"question": turn, "answer": d.get("answer", ""),
                                                "verified": d.get("verified"), "refused": d.get("refused"),
                                                "confidence": d.get("confidence"),
                                                "wall_s": d["_wall_s"],
                                                "reasoning_chars": len(d.get("reasoning") or ""),
                                                "sources": d.get("sources") or []})
                        history += [{"role": "user", "content": turn},
                                    {"role": "assistant", "content": d.get("answer", "")}]
                    record["score"] = score(item, record["turns"])
                    record["wall_s"] = round(sum(t["wall_s"] for t in record["turns"]), 2)
                else:
                    d = call(args.base_url, {"question": item["question"], "country": "au"})
                    turn = {"question": item["question"], "answer": d.get("answer", ""),
                            "verified": d.get("verified"), "refused": d.get("refused"),
                            "confidence": d.get("confidence"), "wall_s": d["_wall_s"],
                            "reasoning_chars": len(d.get("reasoning") or ""),
                            "sources": d.get("sources") or []}
                    record["turns"] = [turn]
                    record["score"] = score(item, [turn])
                    record["wall_s"] = turn["wall_s"]
            except Exception as exc:
                record["error"] = f"{type(exc).__name__}: {exc}"
                record["score"] = {"behaviour_ok": False}
            fh.write(json.dumps(record, ensure_ascii=False) + "\n"); fh.flush()
            s = record["score"]
            print(f"[{i}/{len(items)}] {item['id']} {item['topic']} exp={item['expected_behavior']} "
                  f"ok={s.get('behaviour_ok')} verified={s.get('verified')} {record['wall_s']}s", flush=True)

    rows = [json.loads(l) for l in out.read_text().splitlines() if l.strip()]
    singles = [r for r in rows if r["kind"] == "single"]
    multis = [r for r in rows if r["kind"] == "multi"]
    def pct(vals, p):
        vals = sorted(vals)
        return round(vals[min(len(vals)-1, int(len(vals)*p))], 2) if vals else None
    summary = {
        "n": len(rows),
        "single": len(singles),
        "multi": len(multis),
        "behaviour_ok": sum(1 for r in rows if (r.get("score") or {}).get("behaviour_ok")),
        "behaviour_fail": sum(1 for r in rows if not (r.get("score") or {}).get("behaviour_ok")),
        "verified": sum(1 for r in rows if (r.get("score") or {}).get("verified")),
        "by_expected": dict(Counter(r["expected_behavior"] for r in rows)),
        "by_topic": dict(Counter(r["topic"] for r in rows)),
        "latency_single": {"p50": pct([r["wall_s"] for r in singles], .5), "p95": pct([r["wall_s"] for r in singles], .95)},
        "latency_multi": {"p50": pct([r["wall_s"] for r in multis], .5), "p95": pct([r["wall_s"] for r in multis], .95)},
        "citation_hint_records": sum(1 for r in rows if r.get("score", {}).get("expected_citation_tokens")),
        "citation_hint_hits": sum(1 for r in rows if r.get("score", {}).get("citation_hits")),
        "failures": [{"id": r["id"], "topic": r["topic"], "expected": r["expected_behavior"],
                      "answer": (r["turns"][-1].get("answer") if r["turns"] else "")[:240]}
                     for r in rows if not (r.get("score") or {}).get("behaviour_ok")],
    }
    Path(args.summary).write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps(summary, indent=2, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
