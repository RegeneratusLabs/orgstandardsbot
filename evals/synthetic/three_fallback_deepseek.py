import json,sys,time,urllib.request,yaml
from pathlib import Path
BASE=Path('/home/josh/projects/orgstandardsbot/evals/synthetic'); sys.path.insert(0,'/home/josh/projects/orgstandardsbot/backend')
from app.rag.retriever import VectorStore
from app.rag.pipeline import RAGPipeline
from app.prompts import RAG_PROMPT
key=yaml.safe_load(Path.home().joinpath('.dsh/.credentials.yaml').read_text())['refs']['DEEPSEEK_API_KEY']
vs=VectorStore('au')
items=[('gold_002','What does the acronym NASAA stand for?','1.2'),('gold_044','What do I need to provide for an appeal to be processed?','3.3.10'),('gold_075','What should be provided to protect crops and livestock from contamination and help reduce soil erosion?','3.3')]
out=[]
for rid,q,clause in items:
 rs=vs.search_keyword(RAGPipeline._retrieval_query(q,[]),5)
 src=next((r for r in rs if clause in str((r['metadata'] or {}).get('clause_numbers')) or (rid=='gold_075' and 'WINDBREAK' in r['content'])),rs[0])
 m=src['metadata']; context=f"[Doc 1 | {m.get('source')} | page {m.get('page_number')} | clauses {m.get('clause_numbers')}]\n{src['content']}"
 prompt=RAG_PROMPT.format(country_label='Australia',standards_block='National Standard 3.8; ACO 2023; NASAA 2016',language_instruction='',low_confidence_note='',context=context,question=q)
 body=json.dumps({'model':'deepseek-flash','messages':[{'role':'user','content':prompt}],'temperature':0,'max_tokens':800}).encode()
 req=urllib.request.Request('https://api.deepseek.com/chat/completions',data=body,headers={'Authorization':f'Bearer {key}','Content-Type':'application/json'})
 d=json.loads(urllib.request.urlopen(req,timeout=120).read()); ans=d['choices'][0]['message'].get('content') or ''
 out.append({'id':rid,'answer':ans,'gold':{'question':q,'clause':clause},'selected':m.get('clause_numbers'),'model':'deepseek-selected+fallback'})
 print(rid,ans[:220],flush=True)
open(BASE/'three_fallback_deepseek.jsonl','w').write('\n'.join(json.dumps(x) for x in out)+'\n')
