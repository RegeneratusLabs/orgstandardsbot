import json,re,sys,random
from concurrent.futures import ThreadPoolExecutor,as_completed
from pathlib import Path
BASE=Path('/home/josh/projects/orgstandardsbot/evals/synthetic'); sys.path.insert(0,str(BASE))
from deepseek_gold import gen
import chromadb
N=int(sys.argv[1]); NEED=int(sys.argv[2]); OUT=BASE/f'block_{N}_gold.jsonl'
existing=[]
if OUT.exists():
 for l in open(OUT):
  try: existing.append(json.loads(l))
  except Exception: pass
used_q={r['question'].strip().lower() for r in existing}
for f in [BASE/'deepseek_gold.jsonl',BASE/'deepseek_gold_fresh.jsonl']+sorted(BASE.glob('block_*_gold.jsonl')):
 if not f.exists(): continue
 for line in open(f):
  try: used_q.add(json.loads(line)['question'].strip().lower())
  except Exception: pass
col=chromadb.PersistentClient(path='/home/josh/projects/orgstandardsbot/data/vectorstore').get_collection('organic_standards_au')
data=col.get(include=['documents','metadatas'],limit=3000)
chunks=[]
for doc,meta in zip(data['documents'],data['metadatas']):
 clause=(meta.get('clause_numbers') or '').strip()
 if not clause or not re.search(r'\d+\.\d+',clause): continue
 if 250<=len(doc)<=1600: chunks.append({'content':doc,'metadata':meta})
random.Random(N).shuffle(chunks)
print('fresh pool',len(chunks),'need',NEED,flush=True)
out=[]
with ThreadPoolExecutor(max_workers=3) as ex:
 futs={ex.submit(gen,c):c for c in chunks}
 for f in as_completed(futs):
  r=f.result()
  if not r: continue
  q=r['question'].strip().lower()
  if q in used_q: continue
  out.append(r); used_q.add(q); print('fill',len(out),r['source'],r['clause'],flush=True)
  if len(out)>=NEED:
   for x in futs: x.cancel()
   break
with open(OUT,'a') as fh:
 for r in out: fh.write(json.dumps(r)+'\n')
print('added',len(out),'total',len(existing)+len(out))
