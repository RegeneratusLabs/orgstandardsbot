#!/usr/bin/env python3
"""Small, resumable, incremental stratified smoke (5 items at a time)."""
import argparse, json, sys, time, urllib.request
from pathlib import Path
BASE=Path(__file__).resolve().parent
sys.path.insert(0,str(BASE.parent.parent/'backend'))
from run_stratified import ok, substantive

def call(p):
    req=urllib.request.Request('http://127.0.0.1:8080/api/query',data=json.dumps(p).encode(),headers={'Content-Type':'application/json'})
    t=time.time(); d=json.loads(urllib.request.urlopen(req,timeout=300).read()); d['_wall_s']=round(time.time()-t,2); return d

def score(exp,turns):
    subs=[i for i,t in enumerate(turns) if substantive(t.get('question',''))] or [len(turns)-1]
    idx=subs[0] if len(turns)>1 and turns[0]['question'].lower().startswith(('hi','hello','hey',"g'day",'good morning')) else subs[-1]
    t=turns[idx]
    return {'expected':exp,'ok':ok(exp,t),'answer':(t.get('answer') or '')[:500]}

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--limit',type=int,default=5); ap.add_argument('--sleep',type=float,default=10); ap.add_argument('--out',default=str(BASE/'round3_smoke.jsonl'))
    a=ap.parse_args()
    rows=[json.loads(l) for l in open(BASE/'au_questions_v1.jsonl')]
    mt=[json.loads(l) for l in open(BASE/'au_multiturn_v1.jsonl')]
    used={r['id'] for r in map(json.loads,open(BASE/'pilot_results.jsonl'))}|{r['id'] for r in map(json.loads,open(BASE/'stratified_round1.jsonl'))}
    used_mt={r.get('dialogue_id') for r in map(json.loads,open(BASE/'pilot_results.jsonl')) if r.get('dialogue_id')}|{r.get('dialogue_id') for r in map(json.loads,open(BASE/'stratified_round1.jsonl')) if r.get('dialogue_id')}
    topics=['certification_process','transition_conversion','buffer_zones_drift','inputs','compost_manure','livestock','poultry','crops_seeds','pest_disease','soil_fertility','records_traceability','labelling_marketing','audit_inspection','export_import','processing_handling','out_of_scope_adversarial','conversational']
    singles=[]
    for t in topics:
        c=[r for r in rows if r['topic']==t and r['id'] not in used]
        if c: singles.append(c[0])
    singles=singles[:10]
    multis=[r for r in mt if r['style']=='customer_support' and r['dialogue_id'] not in used_mt][:3]+[r for r in mt if r['style']=='compliance_followup' and r['dialogue_id'] not in used_mt][:2]
    items=[('single',r) for r in singles]+[('multi',r) for r in multis]
    out=Path(a.out); out.parent.mkdir(parents=True,exist_ok=True)
    done=set()
    if out.exists():
        for line in out.read_text().splitlines():
            if line.strip(): done.add(json.loads(line)['id'])
    with out.open('a') as fh:
        n=0
        for kind,r in items:
            rid=r['id'] if kind=='single' else r['dialogue_id']
            if rid in done: continue
            if n>=a.limit: break
            rec={'id':rid,'kind':kind,'topic':r['topic'],'expected':r['expected_behavior'],'turns':[]}
            if kind=='single':
                d=call({'question':r['question'],'country':'au'}); t={'question':r['question'],'answer':d.get('answer',''),'verified':d.get('verified'),'refused':d.get('refused'),'sources':d.get('sources') or [],'wall_s':d['_wall_s']}
                rec['turns']=[t]; rec['score']=score(r['expected_behavior'],[t]); rec['wall_s']=t['wall_s']
            else:
                hist=[]
                for q in r['turns']:
                    d=call({'question':q,'country':'au','history':hist} if hist else {'question':q,'country':'au'})
                    t={'question':q,'answer':d.get('answer',''),'verified':d.get('verified'),'refused':d.get('refused'),'sources':d.get('sources') or [],'wall_s':d['_wall_s']}
                    rec['turns'].append(t); hist += [{'role':'user','content':q},{'role':'assistant','content':d.get('answer','')}]
                rec['score']=score(r['expected_behavior'],rec['turns']); rec['wall_s']=round(sum(t['wall_s'] for t in rec['turns']),2)
            fh.write(json.dumps(rec,ensure_ascii=False)+'\n'); fh.flush(); n+=1
            print(f"[{n}/{a.limit}] {rid} ok={rec['score']['ok']} {rec['wall_s']}s",flush=True)
            if n<a.limit: time.sleep(a.sleep)
    allrows=[json.loads(l) for l in out.read_text().splitlines() if l.strip()]
    print(json.dumps({'total_saved':len(allrows),'ok':sum(r['score']['ok'] for r in allrows),'fail':[r['id'] for r in allrows if not r['score']['ok']]},indent=2))

if __name__=='__main__': main()
