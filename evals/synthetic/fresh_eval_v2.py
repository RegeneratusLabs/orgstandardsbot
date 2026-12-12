#!/usr/bin/env python3
import asyncio,json,sys,time,urllib.request,yaml
from concurrent.futures import ThreadPoolExecutor,as_completed
from pathlib import Path
BASE=Path('/home/josh/projects/orgstandardsbot/evals/synthetic'); sys.path.insert(0,'/home/josh/projects/orgstandardsbot/backend')
from app.rag.retriever import VectorStore
from app.rag.selector import ContextSelector
from app.prompts import RAG_PROMPT
KEY=yaml.safe_load(Path.home().joinpath('.dsh/.credentials.yaml').read_text())['refs']['DEEPSEEK_API_KEY']
rows=[json.loads(l) for l in open(BASE/'deepseek_gold_fresh.jsonl')]
vs=VectorStore('au'); sel=ContextSelector(KEY)
def ask(r):
 rs=vs.search_hybrid(query=r['question'],top_k=5)
 idx=None
 try: idx=asyncio.run(sel.choose(r['question'],rs))
 except Exception: pass
 if idx: rs=[rs[idx-1]]
 ctx='\n\n'.join(f"[Doc {i} | {(d.get('metadata') or {}).get('source')} | clauses {(d.get('metadata') or {}).get('clause_numbers')}]\n{d.get('content','')}" for i,d in enumerate(rs,1))
 prompt=RAG_PROMPT.format(country_label='Australia',standards_block='National Standard 3.8; ACO 2023; NASAA 2016',language_instruction='',low_confidence_note='',context=ctx,question=r['question'])
 body=json.dumps({'model':'deepseek-flash','messages':[{'role':'user','content':prompt}],'temperature':0,'max_tokens':1200}).encode()
 req=urllib.request.Request('https://api.deepseek.com/chat/completions',data=body,headers={'Authorization':f'Bearer {KEY}','Content-Type':'application/json'})
 for a in range(3):
  try:
   d=json.loads(urllib.request.urlopen(req,timeout=120).read()); return {'id':f'fresh_{rows.index(r)+1:03d}','answer':d['choices'][0]['message'].get('content') or '','gold':r,'selected':idx,'n_sources':len(rs)}
  except Exception: time.sleep(2*(a+1))
 return {'id':f'fresh_{rows.index(r)+1:03d}','answer':'','gold':r,'error':'failed'}
out=[]
with ThreadPoolExecutor(max_workers=3) as ex:
 for i,f in enumerate(as_completed([ex.submit(ask,r) for r in rows]),1): out.append(f.result()); print(i,len(f.result().get('answer','')),flush=True)
order={r['question']:i for i,r in enumerate(rows)}; out.sort(key=lambda x:order[x['gold']['question']])
open(BASE/'fresh_reader_v2.jsonl','w').write('\n'.join(json.dumps(x) for x in out)+'\n'); print('saved',len(out))
