#!/usr/bin/env python3
import json,time,urllib.request,yaml,sys
from concurrent.futures import ThreadPoolExecutor,as_completed
from pathlib import Path
BASE=Path('/home/josh/projects/orgstandardsbot/evals/synthetic')
sys.path.insert(0,'/home/josh/projects/orgstandardsbot/backend')
from app.prompts import RAG_PROMPT
KEY=yaml.safe_load(Path.home().joinpath('.dsh/.credentials.yaml').read_text())['refs']['DEEPSEEK_API_KEY']
rows=[json.loads(l) for l in open(BASE/'deepseek_gold.jsonl')]
def ask(r):
 context=f"[Doc 1 | {r['source']} | clause {r['clause']}]\n{r['chunk']}"
 prompt=RAG_PROMPT.format(country_label='Australia',standards_block='National Standard 3.8; ACO 2023; NASAA 2016',language_instruction='',low_confidence_note='',context=context,question=r['question'])
 body=json.dumps({'model':'deepseek-flash','messages':[{'role':'user','content':prompt}],'temperature':0,'max_tokens':1200}).encode()
 req=urllib.request.Request('https://api.deepseek.com/chat/completions',data=body,headers={'Authorization':f'Bearer {KEY}','Content-Type':'application/json'})
 for a in range(3):
  try:
   d=json.loads(urllib.request.urlopen(req,timeout=120).read()); return {'id':r.get('id',f"g_{len(r)}"),'answer':d['choices'][0]['message'].get('content') or '','gold':r,'model':'deepseek-flash'}
  except Exception: time.sleep(2*(a+1))
 return {'id':'x','answer':'','gold':r,'error':'failed'}
out=[]
with ThreadPoolExecutor(max_workers=3) as ex:
 futs={ex.submit(ask,r):r for r in rows}
 for i,f in enumerate(as_completed(futs),1): out.append(f.result()); print(i,len(f.result().get('answer','')),flush=True)
# assign ids by gold question
qmap={r['question']:f'gold_{i:03d}' for i,r in enumerate(rows,1)}
for x in out: x['id']=qmap.get(x['gold']['question'],x['id'])
out.sort(key=lambda x:x['id'])
(BASE/'deepseek_reader_oracle.jsonl').write_text('\n'.join(json.dumps(x) for x in out)+'\n')
print('saved',len(out))
