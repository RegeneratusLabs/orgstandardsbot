import json,re,time,urllib.request,yaml
from pathlib import Path
BASE=Path('/home/josh/projects/orgstandardsbot/evals/synthetic')
KEY=yaml.safe_load(Path.home().joinpath('.dsh/.credentials.yaml').read_text())['refs']['DEEPSEEK_API_KEY']
rows={r['id']:r for r in map(json.loads,open(BASE/'deepseek_gold_2b.jsonl'))}
sel={r['id']:r for r in map(json.loads,open(BASE/'deepseek_selected_indices.jsonl'))}
def choose(r):
 srcs=r.get('sources') or []
 if not srcs: return 0
 txt='\n'.join(f"[{i+1}] {s.get('content','')[:1200]}" for i,s in enumerate(srcs))
 prompt=f"Question: {r['gold']['question']}\nWhich excerpt number directly states the rule that answers it? Reply with JSON only: {{\"index\": NUMBER}}\n\n{txt}"
 body=json.dumps({'model':'deepseek-flash','messages':[{'role':'user','content':prompt}],'temperature':0,'max_tokens':500}).encode()
 req=urllib.request.Request('https://api.deepseek.com/chat/completions',data=body,headers={'Authorization':f'Bearer {KEY}','Content-Type':'application/json'})
 for a in range(3):
  try:
   d=json.loads(urllib.request.urlopen(req,timeout=120).read()); m=re.search(r'\{.*\}',d['choices'][0]['message'].get('content') or '',re.S)
   if m:
    n=int(json.loads(m.group(0)).get('index',0))
    if 1<=n<=len(srcs): return n
  except Exception: pass
  time.sleep(2*(a+1))
 return 1
for rid,r in sel.items():
 if r['index']==0:
  n=choose(rows[rid]); print(rid,n,flush=True)
  r['index']=n; r['reason']='retry/fallback top1'
open(BASE/'deepseek_selected_indices.jsonl','w').write('\n'.join(json.dumps(sel[k]) for k in sorted(sel,key=lambda x:int(x.split('_')[1])))+'\n')
print('done')
