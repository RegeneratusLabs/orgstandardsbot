#!/usr/bin/env python3
"""Measure gold-page recall@5/@10 for baseline vs current retrieval query."""
from __future__ import annotations
import json, sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE.parent.parent / "backend"))
from app.rag.retriever import VectorStore  # noqa: E402
from app.rag.pipeline import RAGPipeline  # noqa: E402

adj = [json.loads(l) for l in (BASE / "adjudicated_30.jsonl").read_text().splitlines() if l.strip()]
mt = {r["dialogue_id"]: r for r in map(json.loads, (BASE / "au_multiturn_v1.jsonl").read_text().splitlines())}

def history_for(rid: str, question: str) -> list[dict]:
    if not rid.startswith("syn_mt_"):
        return []
    d = mt.get(rid)
    if not d:
        return []
    prior = []
    for turn in d["turns"]:
        if turn == question:
            break
        prior.append({"role": "user", "content": turn})
    return prior

def hit(rows, gold):
    for m in rows:
        meta = m.get("metadata") or {}
        if str(meta.get("source")) == str(gold.get("source")) and str(meta.get("page_number")) == str(gold.get("page_number")):
            return True
    return False

store = VectorStore(country="au")
out = []
for r in adj:
    gold = r.get("gold_chunks") or []
    if not gold:
        continue
    hist = history_for(r["id"], r["question"])
    baseline = store.search_hybrid(r["question"], top_k=10)
    current_q = RAGPipeline._retrieval_query(r["question"], hist)
    current = store.search_hybrid(current_q, top_k=10)
    out.append({"id": r["id"], "topic": r["topic"],
                "baseline@5": any(hit(baseline[:5], g) for g in gold),
                "baseline@10": any(hit(baseline, g) for g in gold),
                "current@5": any(hit(current[:5], g) for g in gold),
                "current@10": any(hit(current, g) for g in gold),
                "current_query": current_q})

summary = {"n": len(out),
           "baseline@5": sum(x["baseline@5"] for x in out), "baseline@10": sum(x["baseline@10"] for x in out),
           "current@5": sum(x["current@5"] for x in out), "current@10": sum(x["current@10"] for x in out),
           "items": out}
(BASE / "recall_results.json").write_text(json.dumps(summary, indent=2) + "\n")
print(json.dumps({k: summary[k] for k in ("n", "baseline@5", "baseline@10", "current@5", "current@10")}, indent=2))
