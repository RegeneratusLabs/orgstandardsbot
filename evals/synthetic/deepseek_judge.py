#!/usr/bin/env python3
import json,re,time,urllib.request,yaml
from concurrent.futures import ThreadPoolExecutor,as_completed
from pathlib import Path
BASE=Path(__file__).resolve().parent
KEY=yaml.safe_load(Path.home().joinpath('.dsh/.credentials.yaml').read_text())['refs']['DEEPSEEK_API_KEY']
URL='https://api.deepseek.com/chat/completions'
rows=[json.loads(l) for l in open(BASE/'deepseek_gold_2b.jsonl') if json.loads(l).get('answer') is not None]

def judge(rec):
    g=rec['gold']; c=rec.get('answer','')
    prompt=f'''You are a strict judge for Australian organic-compliance answers. The gold answer is authoritative.

Question: {g['question']}
Gold answer: {g['answer']}
Gold citation: {g['clause']}
Candidate answer: {c}

Classify the candidate:
- "equivalent": same substantive compliance conclusion and the same governing clause; wording may differ.
- "partial": some correct content but missing a key condition/quantity or unclear.
- "wrong": contradicts the gold, cites the wrong clause, or gives an irrelevant rule.
- "refused": says "Not covered", "couldn't verify", or otherwise gives no substantive answer.

Return JSON only: {{"verdict":"equivalent|partial|wrong|refused","reason":"one sentence"}}'''
    body=json.dumps({'model':'deepseek-flash','messages':[{'role':'user','content':prompt}],'temperature':0,'max_tokens':200}).encode()
    req=urllib.request.Request(URL,data=body,headers={'Authorization':f'Bearer {KEY}','Content-Type':'application/json'})
    for _ in range(3):
        try:
            d=json.loads(urllib.request.urlopen(req,timeout=90).read()); txt=d['choices'][0]['message'].get('content') or ''
            m=re.search(r'\{.*\}',txt,re.S)
            if m:
                obj=json.loads(m.group(0)); v=obj.get('verdict','').lower()
                if v in ('equivalent','partial','wrong','refused'): return {'id':rec['id'],'verdict':v,'reason':obj.get('reason','')}
        except Exception:
            time.sleep(1)
    return {'id':rec['id'],'verdict':'unclear','reason':'judge failed'}

out=[]
with ThreadPoolExecutor(max_workers=4) as ex:
    futs={ex.submit(judge,r):r for r in rows}
    for i,f in enumerate(as_completed(futs),1):
        out.append(f.result()); print(i,f.result()['id'],f.result()['verdict'],flush=True)
order={r['id']:i for i,r in enumerate(rows)}
out.sort(key=lambda x:order[x['id']])
(BASE/'deepseek_judge_results.jsonl').write_text('\n'.join(json.dumps(x) for x in out)+'\n')
from collections import Counter
print(Counter(x['verdict'] for x in out))
