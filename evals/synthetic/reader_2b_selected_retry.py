import json,time,urllib.request,sys
from pathlib import Path
BASE=Path('/home/josh/projects/orgstandardsbot/evals/synthetic'); sys.path.insert(0,'/home/josh/projects/orgstandardsbot/backend')
from app.prompts import RAG_PROMPT
sel={r['id']:r for r in map(json.loads,open(BASE/'deepseek_selected_indices.jsonl'))}
old=[json.loads(l) for l in open(BASE/'reader_2b_selected.jsonl')]
failed={r['id'] for r in old if r.get('error') or not r.get('answer')}
print('retry',failed)
def ask(r):
 src=(r.get('sources') or [])[r['index']-1] if r['index'] else None
 if not src: return {'id':r['id'],'answer':'','gold':r['gold'],'error':'no context'}
 m=src.get('metadata') or {}; context=f"[Doc 1 | {m.get('source')} | page {m.get('page_number')} | clauses {m.get('clause_numbers')}]\n{src.get('content','')}"
 prompt=RAG_PROMPT.format(country_label='Australia',standards_block='National Standard 3.8; ACO 2023; NASAA 2016',language_instruction='',low_confidence_note='',context=context,question=r['gold']['question'])
 body=json.dumps({'model':'hf.co/openbmb/MiniCPM5-2B-GGUF:Q4_K_M','messages':[{'role':'user','content':prompt}],'temperature':0.1,'max_tokens':1200}).encode()
 req=urllib.request.Request('http://127.0.0.1:18083/v1/chat/completions',data=body,headers={'Content-Type':'application/json'})
 d=json.loads(urllib.request.urlopen(req,timeout=120).read()); return {'id':r['id'],'answer':d['choices'][0]['message'].get('content') or '','gold':r['gold'],'selected':r['index'],'model':'2b-q4-selected'}
new=[]
for rid in failed:
 new.append(ask(sel[rid])); print(rid,len(new[-1].get('answer','')),flush=True)
keep=[r for r in old if r['id'] not in failed]
open(BASE/'reader_2b_selected_retry_all.jsonl','w').write('\n'.join(json.dumps(x) for x in keep+new)+'\n')
print('saved',len(keep+new))
