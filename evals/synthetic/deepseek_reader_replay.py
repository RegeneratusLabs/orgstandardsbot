#!/usr/bin/env python3
import json,re,sys,time,urllib.request,yaml
from concurrent.futures import ThreadPoolExecutor,as_completed
from pathlib import Path
BASE=Path('/home/josh/projects/orgstandardsbot/evals/synthetic')
sys.path.insert(0,'/home/josh/projects/orgstandardsbot/backend')
from app.prompts import RAG_PROMPT
KEY=yaml.safe_load(Path.home().joinpath('.dsh/.credentials.yaml').read_text())['refs']['DEEPSEEK_API_KEY']
rows=[json.loads(l) for l in open(BASE/'deepseek_gold_2b.jsonl')]
def build(r):
 parts=[]
 for i,s in enumerate(r.get('sources') or [],1):
  m=s.get('metadata') or {}
  parts.append(f"[Doc {i} | {m.get('source')} | page {m.get('page_number')} | clauses {m.get('clause_numbers')}]\n{s.get('content','')}")
 context='\n\n'.join(parts)
 return RAG_PROMPT.format(country_label='Australia',standards_block='National Standard 3.8; ACO 2023; NASAA 2016',language_instruction='',low_confidence_note='',context=context,question=r['gold']['question'])
def ask(r):
 prompt=build(r)
 body=json.dumps({'model':'deepseek-flash','messages':[{'role':'user','content':prompt}],'temperature':0,'max_tokens':1200}).encode()
 req=urllib.request.Request('https://api.deepseek.com/chat/completions',data=body,headers={'Authorization':f'Bearer {KEY}','Content-Type':'application/json'})
 for a in range(3):
  try:
   d=json.loads(urllib.request.urlopen(req,timeout=120).read()); return {'id':r['id'],'answer':d['choices'][0]['message'].get('content') or '','gold':r['gold'],'sources':r.get('sources') or [],'model':'deepseek-flash'}
  except Exception: time.sleep(2*(a+1))
 return {'id':r['id'],'answer':'','gold':r['gold'],'sources':r.get('sources') or [],'error':'failed'}
out=[]
with ThreadPoolExecutor(max_workers=3) as ex:
 futs={ex.submit(ask,r):r for r in rows}
 for i,f in enumerate(as_completed(futs),1): out.append(f.result()); print(i,f.result()['id'],len(f.result().get('answer','')),flush=True)
order={r['id']:i for i,r in enumerate(rows)}; out.sort(key=lambda x:order[x['id']])
(BASE/'deepseek_reader_replay.jsonl').write_text('\n'.join(json.dumps(x) for x in out)+'\n')
print('saved',len(out))
