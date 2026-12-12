#!/usr/bin/env python3
import json,re,time,urllib.request,yaml
from concurrent.futures import ThreadPoolExecutor,as_completed
from pathlib import Path
BASE=Path('/home/josh/projects/orgstandardsbot/evals/synthetic')
KEY=yaml.safe_load(Path.home().joinpath('.dsh/.credentials.yaml').read_text())['refs']['DEEPSEEK_API_KEY']
rows=[json.loads(l) for l in open(BASE/'deepseek_gold_2b.jsonl')]
def pick(r):
 chunks=[]
 for i,s in enumerate(r.get('sources') or [],1):
  m=s.get('metadata') or {}
  chunks.append(f"[{i}] source={m.get('source')} page={m.get('page_number')} clauses={m.get('clause_numbers')}\n{s.get('content','')[:1400]}")
 prompt=f'''You are selecting the single standards excerpt that most directly governs the user's question. Do not answer the question.

Question: {r['gold']['question']}

Excerpts:
{chr(10).join(chunks)}

Return JSON only: {{"index": <1-based excerpt number>, "reason":"one sentence"}}. Choose the excerpt that states the rule for the exact activity asked about. Prefer the governing clause over a related or cross-referenced one.'''
 body=json.dumps({'model':'deepseek-flash','messages':[{'role':'user','content':prompt}],'temperature':0,'max_tokens':200}).encode()
 req=urllib.request.Request('https://api.deepseek.com/chat/completions',data=body,headers={'Authorization':f'Bearer {KEY}','Content-Type':'application/json'})
 for a in range(3):
  try:
   d=json.loads(urllib.request.urlopen(req,timeout=120).read()); m=re.search(r'\{.*\}',d['choices'][0]['message'].get('content') or '',re.S)
   if m:
    o=json.loads(m.group(0)); idx=int(o.get('index',0))
    if 1<=idx<=len(chunks): return {'id':r['id'],'index':idx,'reason':o.get('reason',''),'gold':r['gold'],'sources':r.get('sources') or []}
  except Exception: time.sleep(2*(a+1))
 return {'id':r['id'],'index':0,'reason':'failed','gold':r['gold'],'sources':r.get('sources') or []}
out=[]
with ThreadPoolExecutor(max_workers=3) as ex:
 for i,f in enumerate(as_completed([ex.submit(pick,r) for r in rows]),1): out.append(f.result()); print(i,f.result()['id'],f.result()['index'],flush=True)
order={r['id']:i for i,r in enumerate(rows)}; out.sort(key=lambda x:order[x['id']])
(BASE/'deepseek_selected_indices.jsonl').write_text('\n'.join(json.dumps(x) for x in out)+'\n')
print('saved',len(out))
