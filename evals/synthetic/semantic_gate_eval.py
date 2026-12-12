import json,re,time,urllib.request,yaml,sys
from concurrent.futures import ThreadPoolExecutor,as_completed
from pathlib import Path
BASE=Path('/home/josh/projects/orgstandardsbot/evals/synthetic'); sys.path.insert(0,'/home/josh/projects/orgstandardsbot/backend')
from app.rag.retriever import VectorStore
from app.rag.pipeline import RAGPipeline
KEY=yaml.safe_load(Path.home().joinpath('.dsh/.credentials.yaml').read_text())['refs']['DEEPSEEK_API_KEY']
vs=VectorStore('au')
rows=[json.loads(l) for l in open(BASE/'deepseek_reader_selected.jsonl')]
three={r['id']:r for r in map(json.loads,open(BASE/'three_fallback_deepseek.jsonl'))}
sel={r['id']:r for r in map(json.loads,open(BASE/'deepseek_selected_indices.jsonl'))}
base={r['id']:r for r in map(json.loads,open(BASE/'deepseek_gold_2b.jsonl'))}
for r in rows:
 if r['id'] in three: r['answer']=three[r['id']]['answer']
def context_for(rid):
 r=base[rid]; s=sel[rid]; idx=s['index']; srcs=r.get('sources') or []
 if idx and idx<=len(srcs): src=srcs[idx-1]
 else:
  rs=vs.search_keyword(RAGPipeline._retrieval_query(r['gold']['question'],[]),5); src=rs[0] if rs else None
 m=(src or {}).get('metadata') or {}
 return f"[Doc 1 | {m.get('source')} | clauses {m.get('clause_numbers')}]\n{src.get('content','')}"
def check(rec):
 ctx=context_for(rec['id'])
 prompt=(
  "You are a citation verifier. Does the excerpt directly answer the user's question, and does the candidate answer stay within it?\n\n"
  "Question: " + rec['gold']['question'] + "\n"
  "Candidate answer: " + rec['answer'] + "\n"
  "Excerpt:\n" + ctx[:3000] + "\n\n"
  'Return JSON only: {"supported": true|false, "reason":"one sentence"}. '
  "Set supported=false if the answer cites a clause not in the excerpt, contradicts the excerpt, omits the governing rule, or the excerpt is off-topic."
 )
 body=json.dumps({'model':'deepseek-flash','messages':[{'role':'user','content':prompt}],'temperature':0,'max_tokens':250}).encode()
 req=urllib.request.Request('https://api.deepseek.com/chat/completions',data=body,headers={'Authorization':f'Bearer {KEY}','Content-Type':'application/json'})
 for a in range(3):
  try:
   d=json.loads(urllib.request.urlopen(req,timeout=90).read()); txt=d['choices'][0]['message'].get('content') or ''
   m=re.search(r'\{.*\}',txt,re.S)
   if m:
    o=json.loads(m.group(0)); return {'id':rec['id'],'supported':bool(o.get('supported')),'reason':o.get('reason','')}
  except Exception: time.sleep(2*(a+1))
 return {'id':rec['id'],'supported':False,'reason':'verifier failed'}
checks=[]
with ThreadPoolExecutor(max_workers=3) as ex:
 for i,f in enumerate(as_completed([ex.submit(check,r) for r in rows]),1): checks.append(f.result()); print(i,checks[-1]['id'],checks[-1]['supported'],flush=True)
cmap={x['id']:x for x in checks}; final=[]
for r in rows:
 c=cmap.get(r['id'],{})
 ans=r['answer'] if c.get('supported') else 'Not covered — I could not verify that the cited rule directly answers this question.'
 final.append({'id':r['id'],'answer':ans,'gold':r['gold'],'supported':c.get('supported'),'reason':c.get('reason',''),'model':'semantic-gate'})
open(BASE/'semantic_gate_final.jsonl','w').write('\n'.join(json.dumps(x) for x in final)+'\n')
print('supported',sum(1 for x in final if x['supported']))
