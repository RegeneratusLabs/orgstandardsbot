import json,time,sys
from pathlib import Path
sys.path.insert(0,'evals/synthetic')
from deepseek_judge import judge, rows
res={r['id']:r for r in map(json.loads,open('evals/synthetic/deepseek_judge_results.jsonl'))}
for rec in rows:
    if res.get(rec['id'],{}).get('verdict')!='unclear': continue
    r=judge(rec); res[r['id']]=r; print(r['id'],r['verdict'],flush=True); time.sleep(1)
out=[res[r['id']] for r in rows]
open('evals/synthetic/deepseek_judge_results.jsonl','w').write('\n'.join(json.dumps(x) for x in out)+'\n')
from collections import Counter
print(Counter(x['verdict'] for x in out))
