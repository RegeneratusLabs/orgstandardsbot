import json,time,urllib.request,yaml,sys
from concurrent.futures import ThreadPoolExecutor,as_completed
from pathlib import Path
BASE=Path('/home/josh/projects/orgstandardsbot/evals/synthetic'); sys.path.insert(0,'/home/josh/projects/orgstandardsbot/backend')
from app.prompts import RAG_PROMPT
KEY=yaml.safe_load(Path.home().joinpath('.dsh/.credentials.yaml').read_text())['refs']['DEEPSEEK_API_KEY']
rows=[json.loads(l) for l in open(BASE/'deepseek_selected_indices.jsonl')]
def ask(r):
 src=(r.get('sources') or [])[r['index']-1] if r['index'] else None
 if not src: return {'id':r['id'],'answer':'','gold':r['gold'],'error':'no context'}
 m=src.get('metadata') or {}; context=f"[Doc 1 | {m.get('source')} | page {m.get('page_number')} | clauses {m.get('clause_numbers')}]\n{src.get('content','')}"
 prompt=RAG_PROMPT.format(country_label='Australia',standards_block='National Standard 3.8; ACO 2023; NASAA 2016',language_instruction='',low_confidence_note='',context=context,question=r['gold']['question'])
 body=json.dumps({'model':'deepseek-flash','messages':[{'role':'user','content':prompt}],'temperature':0,'max_tokens':1200}).encode()
 req=urllib.request.Request('https://api.deepseek.com/chat/completions',data=body,headers={'Authorization':f'Bearer {KEY}','Content-Type':'application/json'})
 for a in range(3):
  try:
   d=json.loads(urllib.request.urlopen(req,timeout=120).read()); return {'id':r['id'],'answer':d['choices'][0]['message'].get('content') or '','gold':r['gold'],'model':'deepseek-selected'}
  except Exception: time.sleep(2*(a+1))
 return {'id':r['id'],'answer':'','gold':r['gold'],'error':'failed'}
out=[]
with ThreadPoolExecutor(max_workers=3) as ex:
 for i,f in enumerate(as_completed([ex.submit(ask,r) for r in rows]),1): out.append(f.result()); print(i,len(f.result().get('answer','')),flush=True)
order={r['id']:i for i,r in enumerate(rows)}; out.sort(key=lambda x:order[x['id']])
(BASE/'deepseek_reader_selected.jsonl').write_text('\n'.join(json.dumps(x) for x in out)+'\n'); print('saved',len(out))
