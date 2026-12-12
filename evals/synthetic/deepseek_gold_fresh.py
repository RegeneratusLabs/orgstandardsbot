#!/usr/bin/env python3
"""Generate a clause-disjoint fresh 100-item DeepSeek gold set."""
import json, re, sys, time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
sys.path.insert(0, str(BASE.parent.parent / 'backend'))
from deepseek_gold import gen  # same validated generator
import chromadb

ROOT = Path('/home/josh/projects/orgstandardsbot')
old = [json.loads(l) for l in open(BASE / 'deepseek_gold.jsonl')]
used = {(r['source'], (r['clause'] or '').strip()) for r in old}
used_q = {r['question'].strip().lower() for r in old}

client = chromadb.PersistentClient(path=str(ROOT / 'data/vectorstore'))
col = client.get_collection('organic_standards_au')
data = col.get(include=['documents', 'metadatas'], limit=3000)
chunks, seen = [], set()
for doc, meta in zip(data['documents'], data['metadatas']):
    clause = (meta.get('clause_numbers') or '').strip()
    if not clause or not re.search(r'\d+\.\d+', clause):
        continue
    if 'annex' in (meta.get('source') or '').lower() or 'table' in (meta.get('source') or '').lower():
        continue
    key = (meta.get('source'), meta.get('page_number'), clause)
    if key in seen:
        continue
    seen.add(key)
    if (meta.get('source'), clause) in used:
        continue
    if 250 <= len(doc) <= 1600:
        chunks.append({'content': doc, 'metadata': meta})
print('fresh candidates', len(chunks), flush=True)
# diversify by source
by = {}
for c in chunks:
    by.setdefault(c['metadata'].get('source'), []).append(c)
ordered = []
while any(by.values()):
    for s in list(by):
        if by[s]:
            ordered.append(by[s].pop(0))
out = []
with ThreadPoolExecutor(max_workers=3) as ex:
    futs = {ex.submit(gen, c): c for c in ordered[:260]}
    for f in as_completed(futs):
        r = f.result()
        if not r:
            continue
        if r['question'].strip().lower() in used_q:
            continue
        if (r['source'], r['clause'].split(',')[0].strip()) in used:
            continue
        out.append(r)
        print('fresh', len(out), r['source'], r['clause'], flush=True)
        if len(out) >= 100:
            for x in futs:
                x.cancel()
            break
(BASE / 'deepseek_gold_fresh.jsonl').write_text('\n'.join(json.dumps(x) for x in out) + '\n')
print('saved', len(out))
