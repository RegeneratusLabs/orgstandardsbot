import json,re,time,urllib.request,yaml
from pathlib import Path
BASE=Path('/home/josh/projects/orgstandardsbot/evals/synthetic')
KEY=yaml.safe_load(Path.home().joinpath('.dsh/.credentials.yaml').read_text())['refs']['DEEPSEEK_API_KEY']
res={r['id']:r for r in map(json.loads,open(BASE/'deepseek_judge_results.jsonl'))}
rows=[json.loads(l) for l in open(BASE/'deepseek_gold_2b.jsonl')]
def judge(rec):
 g=rec['gold']; c=rec.get('answer','')
 prompt=f'''Strict judge for Australian organic compliance. Gold is authoritative. Decide whether the candidate reaches the same substantive answer and governing clause.\nQuestion: {g['question']}\nGold: {g['answer']}\nGold citation: {g['clause']}\nCandidate: {c}\nReturn JSON only: {{"verdict":"equivalent|partial|wrong|refused","reason":"one sentence"}}. If the candidate states the correct rule but prefixes/trails "Not covered", classify by the substantive rule, not the wrapper.'''
 body=json.dumps({'model':'deepseek-v4-pro','messages':[{'role':'user','content':prompt}],'temperature':0,'max_tokens':250}).encode()
 req=urllib.request.Request('https://api.deepseek.com/chat/completions',data=body,headers={'Authorization':f'Bearer {KEY}','Content-Type':'application/json'})
 for a in range(4):
  try:
   d=json.loads(urllib.request.urlopen(req,timeout=90).read()); m=re.search(r'\{.*\}',d['choices'][0]['message'].get('content') or '',re.S)
   if m:
    o=json.loads(m.group(0)); v=o.get('verdict','').lower()
    if v in ('equivalent','partial','wrong','refused'): return {'id':rec['id'],'verdict':v,'reason':o.get('reason',''),'model':'deepseek-v4-pro'}
  except Exception: pass
  time.sleep(2*(a+1))
 return {'id':rec['id'],'verdict':'unclear','reason':'judge failed','model':'deepseek-v4-pro'}
out=[]
for rec in rows:
 if res.get(rec['id'],{}).get('verdict')!='unclear': continue
 r=judge(rec); out.append(r); print(r['id'],r['verdict'],flush=True); time.sleep(1)
open(BASE/'deepseek_judge_unclear_pro.jsonl','w').write('\n'.join(json.dumps(x) for x in out)+'\n')
from collections import Counter; print(Counter(x['verdict'] for x in out))
