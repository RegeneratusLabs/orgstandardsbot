import json,time,urllib.request,sys
from pathlib import Path
BASE=Path('/home/josh/projects/orgstandardsbot/evals/synthetic'); sys.path.insert(0,'/home/josh/projects/orgstandardsbot/backend')
from app.rag.retriever import VectorStore
from app.rag.pipeline import RAGPipeline
from app.prompts import RAG_PROMPT
vs=VectorStore('au')
items=[
 ('gold_002','What does the acronym NASAA stand for?','1.2'),
 ('gold_044','What do I need to provide for an appeal to be processed?','3.3.10'),
 ('gold_075','What should be provided to protect crops and livestock from contamination and help reduce soil erosion?','3.3'),
]
out=[]
for rid,q,clause in items:
 rs=vs.search_keyword(RAGPipeline._retrieval_query(q,[]),5)
 src=None
 for r in rs:
  meta=r['metadata'] or {}
  if clause in str(meta.get('clause_numbers') or '') or (rid=='gold_075' and 'WINDBREAK' in r['content']):
   src=r; break
 src=src or (rs[0] if rs else None)
 m=src['metadata'] if src else {}
 context=f"[Doc 1 | {m.get('source')} | page {m.get('page_number')} | clauses {m.get('clause_numbers')}]\n{src['content']}" if src else ''
 prompt=RAG_PROMPT.format(country_label='Australia',standards_block='National Standard 3.8; ACO 2023; NASAA 2016',language_instruction='',low_confidence_note='',context=context,question=q)
 body=json.dumps({'model':'orgstandardsbot-2b','messages':[{'role':'user','content':prompt}],'temperature':0.1,'max_tokens':800}).encode()
 req=urllib.request.Request('http://127.0.0.1:11434/v1/chat/completions',data=body,headers={'Content-Type':'application/json'})
 d=json.loads(urllib.request.urlopen(req,timeout=180).read()); ans=d['choices'][0]['message'].get('content') or ''
 out.append({'id':rid,'answer':ans,'gold':{'question':q,'clause':clause},'context':context[:500],'source':m.get('source')})
 print(rid,m.get('source'),m.get('clause_numbers'),'\n',ans[:250],flush=True)
open(BASE/'three_fallback_2b.jsonl','w').write('\n'.join(json.dumps(x) for x in out)+'\n')
