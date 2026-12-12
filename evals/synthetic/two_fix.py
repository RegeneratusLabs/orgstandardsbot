import json,sys,urllib.request
from pathlib import Path
BASE=Path('/home/josh/projects/orgstandardsbot/evals/synthetic'); sys.path.insert(0,'/home/josh/projects/orgstandardsbot/backend')
from app.rag.retriever import VectorStore
from app.rag.pipeline import RAGPipeline
from app.prompts import RAG_PROMPT
vs=VectorStore('au')
items=[
 ('gold_044','What do I need to provide for an appeal to be processed?','appeal application in writing'),
 ('gold_031','When can certification be given for my preparation, processing, manufacturing or related facility?',None),
]
out=[]
for rid,q,extra in items:
 rs=vs.search_keyword(RAGPipeline._retrieval_query(q,[]),5)
 if rid=='gold_044':
  src=next((r for r in rs if '3.3.10' in str((r['metadata'] or {}).get('clause_numbers'))),rs[0])
 else:
  # selected source for 031
  sel={r['id']:r for r in map(json.loads,open(BASE/'deepseek_selected_indices.jsonl'))}[rid]
  src=(sel.get('sources') or [])[sel['index']-1]
 m=src['metadata']; context=f"[Doc 1 | {m.get('source')} | page {m.get('page_number')} | clauses {m.get('clause_numbers')}]\n{src['content']}"
 prompt=RAG_PROMPT.format(country_label='Australia',standards_block='National Standard 3.8; ACO 2023; NASAA 2016',language_instruction='',low_confidence_note='',context=context,question=q)
 prompt += "\nAnswer the primary requirement first. Include an alternative only when the question asks for alternatives. Include every condition attached to that primary rule."
 body=json.dumps({'model':'orgstandardsbot-2b','messages':[{'role':'user','content':prompt}],'temperature':0.1,'max_tokens':800}).encode()
 req=urllib.request.Request('http://127.0.0.1:11434/v1/chat/completions',data=body,headers={'Content-Type':'application/json'})
 d=json.loads(urllib.request.urlopen(req,timeout=180).read()); ans=d['choices'][0]['message'].get('content') or ''
 out.append({'id':rid,'answer':ans,'gold':{'question':q,'clause':m.get('clause_numbers')},'context':context[:400]}); print(rid,'\n',ans[:400],flush=True)
open(BASE/'two_fix.jsonl','w').write('\n'.join(json.dumps(x) for x in out)+'\n')
