#!/usr/bin/env python3
import argparse,json,sys,time,urllib.request
from pathlib import Path
BASE=Path(__file__).resolve().parent; sys.path.insert(0,str(BASE.parent.parent/'backend'))
from run_stratified import ok,substantive
ids=json.load(open(BASE/'quant_sample_ids.json'))
rows={r['id']:r for r in map(json.loads,open(BASE/'au_questions_v1.jsonl'))}
mt={r['dialogue_id']:r for r in map(json.loads,open(BASE/'au_multiturn_v1.jsonl'))}
def call(base,p):
 req=urllib.request.Request(base+'/api/query',data=json.dumps(p).encode(),headers={'Content-Type':'application/json'}); t=time.time(); d=json.loads(urllib.request.urlopen(req,timeout=300).read()); d['_wall_s']=round(time.time()-t,2); return d
def score(exp,turns):
 subs=[i for i,t in enumerate(turns) if substantive(t.get('question',''))] or [len(turns)-1]; idx=subs[0] if len(turns)>1 and turns[0]['question'].lower().startswith(('hi','hello','hey',"g'day",'good morning')) else subs[-1]; t=turns[idx]
 return {'expected':exp,'ok':ok(exp,t),'verified':t.get('verified'),'answer':(t.get('answer') or '')[:500]}
def main():
 ap=argparse.ArgumentParser(); ap.add_argument('--model',required=True); ap.add_argument('--out',required=True); ap.add_argument('--base-url',default='http://127.0.0.1:8080'); ap.add_argument('--sleep',type=float,default=0.5); a=ap.parse_args()
 out=Path(a.out); done=set()
 if out.exists():
  for line in out.read_text().splitlines():
   if line.strip(): done.add(json.loads(line)['id'])
 with out.open('a') as fh:
  for i,rid in enumerate(ids,1):
   if rid in done: continue
   if rid in rows:
    r=rows[rid]; kind='single'; d=call(a.base_url,{'question':r['question'],'country':'au'}); turns=[{'question':r['question'],'answer':d.get('answer',''),'verified':d.get('verified'),'sources':d.get('sources') or [],'wall_s':d['_wall_s']}]
   else:
    r=mt[rid]; kind='multi'; turns=[]; hist=[]
    for q in r['turns']:
     d=call(a.base_url,{'question':q,'country':'au','history':hist} if hist else {'question':q,'country':'au'}); turns.append({'question':q,'answer':d.get('answer',''),'verified':d.get('verified'),'sources':d.get('sources') or [],'wall_s':d['_wall_s']}); hist += [{'role':'user','content':q},{'role':'assistant','content':d.get('answer','')}]
   rec={'id':rid,'kind':kind,'topic':r['topic'],'expected':r['expected_behavior'],'model':a.model,'turns':turns,'score':score(r['expected_behavior'],turns),'wall_s':round(sum(t['wall_s'] for t in turns),2)}
   fh.write(json.dumps(rec,ensure_ascii=False)+'\n'); fh.flush(); print(f"[{i}/{len(ids)}] {rid} {rec['score']['ok']} {rec['wall_s']}s",flush=True); time.sleep(a.sleep)
 rows_out=[json.loads(l) for l in out.read_text().splitlines() if l.strip()]
 print(json.dumps({'n':len(rows_out),'ok':sum(r['score']['ok'] for r in rows_out)},indent=2))
if __name__=='__main__': main()
