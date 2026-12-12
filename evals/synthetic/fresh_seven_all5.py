import json,sys,time,urllib.request,yaml
from pathlib import Path
BASE=Path('/home/josh/projects/orgstandardsbot/evals/synthetic'); sys.path.insert(0,'/home/josh/projects/orgstandardsbot/backend')
from app.rag.retriever import VectorStore
from app.prompts import RAG_PROMPT
KEY=yaml.safe_load(Path.home().joinpath('.dsh/.credentials.yaml').read_text())['refs']['DEEPSEEK_API_KEY']
ids={'fresh_001','fresh_012','fresh_060','fresh_070','fresh_076','fresh_092','fresh_094'}
rows=[json.loads(l) for l in open(BASE/'fresh_reader_v2.jsonl') if json.loads(l)['id'] in ids]
vs=VectorStore('au')
for r in rows:
 rs=vs.search_hybrid(query=r['gold']['question'],top_k=5)
 ctx='\n\n'.join(f"[Doc {i} | {(d.get('metadata') or {}).get('source')} | clauses {(d.get('metadata') or {}).get('clause_numbers')}]\n{d.get('content','')}" for i,d in enumerate(rs,1))
 prompt=RAG_PROMPT.format(country_label='Australia',standards_block='National Standard 3.8; ACO 2023; NASAA 2016',language_instruction='',low_confidence_note='',context=ctx,question=r['gold']['question'])
 body=json.dumps({'model':'deepseek-flash','messages':[{'role':'user','content':prompt}],'temperature':0,'max_tokens':1600}).encode()
 req=urllib.request.Request('https://api.deepseek.com/chat/completions',data=body,headers={'Authorization':f'Bearer {KEY}','Content-Type':'application/json'})
 d=json.loads(urllib.request.urlopen(req,timeout=120).read()); r['answer5']=d['choices'][0]['message'].get('content') or ''
 print(r['id'],r['answer5'][:220].replace('\n',' '),flush=True)
open(BASE/'fresh_seven_all5.jsonl','w').write('\n'.join(json.dumps(r) for r in rows)+'\n')
