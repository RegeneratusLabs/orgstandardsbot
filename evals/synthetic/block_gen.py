import json,re,sys
from concurrent.futures import ThreadPoolExecutor,as_completed
from pathlib import Path
BASE=Path('/home/josh/projects/orgstandardsbot/evals/synthetic'); sys.path.insert(0,str(BASE))
from deepseek_gold import gen
import chromadb
N=int(sys.argv[1]); OUT=BASE/f'block_{N}_gold.jsonl'
exclude=[BASE/'deepseek_gold.jsonl',BASE/'deepseek_gold_fresh.jsonl']+sorted(BASE.glob('block_*_gold.jsonl'))
used_q=set(); used_c=set()
for f in exclude:
 if not f.exists(): continue
 for line in open(f):
  try: r=json.loads(line)
  except Exception: continue
  used_q.add(r['question'].strip().lower())
  used_c.add((r['source'],(r['clause'] or '').split(',')[0].strip()))
col=chromadb.PersistentClient(path='/home/josh/projects/orgstandardsbot/data/vectorstore').get_collection('organic_standards_au')
data=col.get(include=['documents','metadatas'],limit=3000)
chunks=[]; seen=set()
for doc,meta in zip(data['documents'],data['metadatas']):
 clause=(meta.get('clause_numbers') or '').strip()
 if not clause or not re.search(r'\d+\.\d+',clause): continue
 if 'annex' in (meta.get('source') or '').lower() or 'table' in (meta.get('source') or '').lower(): continue
 key=(meta.get('source'),meta.get('page_number'),clause)
 if key in seen: continue
 seen.add(key)
 if (meta.get('source'),clause) in used_c: continue
 if 250<=len(doc)<=1600: chunks.append({'content':doc,'metadata':meta})
print('candidates',len(chunks),flush=True)
# diversify by source
by={}
for c in chunks: by.setdefault(c['metadata'].get('source'),[]).append(c)
ordered=[]
while any(by.values()):
 for s in list(by):
  if by[s]: ordered.append(by[s].pop(0))
out=[]
with ThreadPoolExecutor(max_workers=3) as ex:
 futs={ex.submit(gen,c):c for c in ordered[:320]}
 for f in as_completed(futs):
  r=f.result()
  if not r: continue
  if r['question'].strip().lower() in used_q: continue
  if (r['source'],r['clause'].split(',')[0].strip()) in used_c: continue
  out.append(r); used_q.add(r['question'].strip().lower()); used_c.add((r['source'],r['clause'].split(',')[0].strip()))
  print('block',N,len(out),r['source'],r['clause'],flush=True)
  if len(out)>=100:
   for x in futs: x.cancel()
   break
OUT.write_text('\n'.join(json.dumps(x) for x in out)+'\n'); print('saved',len(out))
