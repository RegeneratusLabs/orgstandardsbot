#!/usr/bin/env python3
import argparse,json,re,time,urllib.request,yaml
from concurrent.futures import ThreadPoolExecutor,as_completed
from pathlib import Path
BASE=Path('/home/josh/projects/orgstandardsbot/evals/synthetic')
KEY=yaml.safe_load(Path.home().joinpath('.dsh/.credentials.yaml').read_text())['refs']['DEEPSEEK_API_KEY']
URL='https://api.deepseek.com/chat/completions'
def judge(rec):
 g=rec['gold']; c=rec.get('answer','')
 prompt=f'''Substantive-equivalence judge for Australian organic compliance. Gold is authoritative.\nQuestion: {g['question']}\nGold: {g['answer']}\nGold citation: {g['clause']}\nCandidate: {c}\nClassify: equivalent = same substantive compliance conclusion and governing rule, even if it cites a different valid clause or standard; partial = some correct but missing a key condition; wrong = contradicts the rule, is irrelevant, or cites a clause with a materially different rule; refused = no substantive answer.\nReturn JSON only: {{"verdict":"equivalent|partial|wrong|refused","reason":"one sentence"}}.'''
 body=json.dumps({'model':'deepseek-flash','messages':[{'role':'user','content':prompt}],'temperature':0,'max_tokens':2000}).encode()
 req=urllib.request.Request(URL,data=body,headers={'Authorization':f'Bearer {KEY}','Content-Type':'application/json'})
 for a in range(4):
  try:
   d=json.loads(urllib.request.urlopen(req,timeout=120).read()); ch=d['choices'][0]; txt=ch['message'].get('content') or ''
   m=re.search(r'\{.*\}',txt,re.S)
   if m:
    o=json.loads(m.group(0)); v=o.get('verdict','').lower()
    if v in ('equivalent','partial','wrong','refused'): return {'id':rec['id'],'verdict':v,'reason':o.get('reason',''),'finish':ch.get('finish_reason')}
  except Exception: pass
  time.sleep(2*(a+1))
 return {'id':rec['id'],'verdict':'unclear','reason':'judge failed','finish':None}
def main():
 ap=argparse.ArgumentParser(); ap.add_argument('--input',required=True); ap.add_argument('--output',required=True); a=ap.parse_args()
 rows=[json.loads(l) for l in open(BASE/a.input) if json.loads(l).get('answer') is not None]
 out=[]
 with ThreadPoolExecutor(max_workers=2) as ex:
  futs={ex.submit(judge,r):r for r in rows}
  for i,f in enumerate(as_completed(futs),1):
   out.append(f.result()); print(i,f.result()['id'],f.result()['verdict'],f.result().get('finish'),flush=True)
 order={r['id']:i for i,r in enumerate(rows)}; out.sort(key=lambda x:order[x['id']])
 (BASE/a.output).write_text('\n'.join(json.dumps(x) for x in out)+'\n')
 from collections import Counter; print(Counter(x['verdict'] for x in out))
if __name__=='__main__': main()
