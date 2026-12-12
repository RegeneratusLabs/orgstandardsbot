import json,re,time,urllib.request,yaml
from pathlib import Path
BASE=Path('/home/josh/projects/orgstandardsbot/evals/synthetic')
KEY=yaml.safe_load(Path.home().joinpath('.dsh/.credentials.yaml').read_text())['refs']['DEEPSEEK_API_KEY']
rows=[json.loads(l) for l in open(BASE/'deepseek_gold_2b.jsonl') if json.loads(l).get('answer') is not None]
res={r['id']:r for r in map(json.loads,open(BASE/'deepseek_judge_results.jsonl'))}
def judge(rec):
 g=rec['gold']; c=rec.get('answer','')
 prompt=f'''Strict judge for Australian organic compliance. Gold is authoritative.\nQuestion: {g['question']}\nGold: {g['answer']}\nGold citation: {g['clause']}\nCandidate: {c}\nReturn JSON only: {{"verdict":"equivalent|partial|wrong|refused","reason":"one sentence"}}. Equivalent = same conclusion and same governing clause. Refused = no substantive answer.'''
 body=json.dumps({'model':'deepseek-flash','messages':[{'role':'user','content':prompt}],'temperature':0,'max_tokens':200}).encode()
 req=urllib.request.Request('https://api.deepseek.com/chat/completions',data=body,headers={'Authorization':f'Bearer {KEY}','Content-Type':'application/json'})
 for a in range(4):
  try:
   d=json.loads(urllib.request.urlopen(req,timeout=90).read()); m=re.search(r'\{.*\}',d['choices'][0]['message'].get('content') or '',re.S)
   if m:
    o=json.loads(m.group(0)); v=o.get('verdict','').lower()
    if v in ('equivalent','partial','wrong','refused'): return {'id':rec['id'],'verdict':v,'reason':o.get('reason','')}
  except Exception: pass
  time.sleep(2*(a+1))
 return {'id':rec['id'],'verdict':'unclear','reason':'judge failed'}
for rec in rows:
 if res.get(rec['id'],{}).get('verdict')!='unclear': continue
 r=judge(rec); res[r['id']]=r; print(r['id'],r['verdict'],flush=True); time.sleep(1)
out=[res[r['id']] for r in rows]
open(BASE/'deepseek_judge_results.jsonl','w').write('\n'.join(json.dumps(x) for x in out)+'\n')
from collections import Counter; print(Counter(x['verdict'] for x in out))
