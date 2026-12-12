#!/usr/bin/env python3
import json,time,urllib.request
from pathlib import Path
BASE=Path(__file__).resolve().parent
items=[json.loads(l) for l in open(BASE/'deepseek_gold.jsonl')]
out=Path(BASE/'deepseek_gold_2b_v2.jsonl')
done=set()
if out.exists():
    for line in out.read_text().splitlines():
        if line.strip(): done.add(json.loads(line)['id'])
with out.open('a') as fh:
    for i,r in enumerate(items,1):
        rid=f"gold_{i:03d}"
        if rid in done: continue
        body=json.dumps({'question':r['question'],'country':'au'}).encode()
        req=urllib.request.Request('http://127.0.0.1:18082/api/query',data=body,headers={'Content-Type':'application/json'})
        try:
            t=time.time(); d=json.loads(urllib.request.urlopen(req,timeout=120).read()); wall=round(time.time()-t,2)
            rec={'id':rid,'gold':r,'answer':d.get('answer',''),'verified':d.get('verified'),'refused':d.get('refused'),'sources':d.get('sources') or [],'wall_s':wall}
        except Exception as e:
            rec={'id':rid,'gold':r,'error':f'{type(e).__name__}: {e}'}
        fh.write(json.dumps(rec,ensure_ascii=False)+'\n'); fh.flush(); print(f"[{i}/{len(items)}] {rid} {rec.get('verified')} {rec.get('wall_s')}s",flush=True)
        time.sleep(1.0)
print('saved',sum(1 for _ in open(out)))
