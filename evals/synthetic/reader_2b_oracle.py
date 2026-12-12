#!/usr/bin/env python3
import json,time,urllib.request,sys
from concurrent.futures import ThreadPoolExecutor,as_completed
from pathlib import Path
BASE=Path('/home/josh/projects/orgstandardsbot/evals/synthetic')
sys.path.insert(0,'/home/josh/projects/orgstandardsbot/backend')
from app.prompts import RAG_PROMPT
rows=[json.loads(l) for l in open(BASE/'deepseek_gold.jsonl')]
def ask(r):
 context=f"[Doc 1 | {r['source']} | clause {r['clause']}]\n{r['chunk']}"
 prompt=RAG_PROMPT.format(country_label='Australia',standards_block='National Standard 3.8; ACO 2023; NASAA 2016',language_instruction='',low_confidence_note='',context=context,question=r['question'])
 body=json.dumps({'model':'hf.co/openbmb/MiniCPM5-2B-GGUF:Q4_K_M','messages':[{'role':'user','content':prompt}],'temperature':0.1,'max_tokens':1200}).encode()
 req=urllib.request.Request('http://127.0.0.1:18083/v1/chat/completions',data=body,headers={'Content-Type':'application/json'})
 for a in range(3):
  try:
   d=json.loads(urllib.request.urlopen(req,timeout=120).read()); return {'id':f'gold_{rows.index(r)+1:03d}','answer':d['choices'][0]['message'].get('content') or '','gold':r,'model':'2b-q4'}
  except Exception: time.sleep(2*(a+1))
 return {'id':f'gold_{rows.index(r)+1:03d}','answer':'','gold':r,'error':'failed'}
out=[]
with ThreadPoolExecutor(max_workers=2) as ex:
 for i,f in enumerate(as_completed([ex.submit(ask,r) for r in rows]),1): out.append(f.result()); print(i,len(f.result().get('answer','')),flush=True)
out.sort(key=lambda x:x['id']); (BASE/'reader_2b_oracle.jsonl').write_text('\n'.join(json.dumps(x) for x in out)+'\n'); print('saved',len(out))
