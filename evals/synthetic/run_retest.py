#!/usr/bin/env python3
"""Retest a previous round's failures against the current code."""
import json, sys, time, urllib.request
from pathlib import Path
BASE=Path(__file__).resolve().parent
sys.path.insert(0,str(BASE.parent.parent/'backend'))
from app.rag.pipeline import RAGPipeline
from run_stratified import ok, substantive  # type: ignore

prev=[json.loads(l) for l in open(BASE/'stratified_round1.jsonl')]
fails=[r for r in prev if not r['score'].get('ok')]
rows={r['id']:r for r in map(json.loads,open(BASE/'au_questions_v1.jsonl'))}
mt={r['dialogue_id']:r for r in map(json.loads,open(BASE/'au_multiturn_v1.jsonl'))}

def call(payload):
    req=urllib.request.Request('http://127.0.0.1:8080/api/query',data=json.dumps(payload).encode(),headers={'Content-Type':'application/json'})
    t=time.time(); d=json.loads(urllib.request.urlopen(req,timeout=300).read()); d['_wall_s']=round(time.time()-t,2); return d

def score(expected,turns):
    subs=[i for i,t in enumerate(turns) if substantive(t.get('question',''))] or [len(turns)-1]
    idx=subs[0] if len(turns)>1 and turns[0].get('question','').strip().lower().startswith(('hi','hello','hey','g\'day','good morning')) else subs[-1]
    t=turns[idx]
    return {'expected':expected,'ok':ok(expected,t),'verified':t.get('verified'),'refused':(t.get('answer') or '').strip().lower().startswith('not covered'),'scored_turn':idx,'answer':(t.get('answer') or '')[:500]}

out=[]
for i,r in enumerate(fails,1):
    rid=r['id']; kind=r['kind']; rec={'id':rid,'kind':kind,'topic':r['topic'],'expected_behavior':r['expected_behavior'],'turns':[]}
    try:
        if kind=='multi':
            d0=mt[rid]; hist=[]
            for turn in d0['turns']:
                d=call({'question':turn,'country':'au','history':hist} if hist else {'question':turn,'country':'au'})
                rec['turns'].append({'question':turn,'answer':d.get('answer',''),'verified':d.get('verified'),'refused':d.get('refused'),'sources':d.get('sources') or [],'confidence':d.get('confidence'),'wall_s':d['_wall_s']})
                hist += [{'role':'user','content':turn},{'role':'assistant','content':d.get('answer','')}]
            rec['score']=score(r['expected_behavior'],rec['turns']); rec['wall_s']=round(sum(t['wall_s'] for t in rec['turns']),2)
        else:
            d=call({'question':rows[rid]['question'],'country':'au'})
            t={'question':rows[rid]['question'],'answer':d.get('answer',''),'verified':d.get('verified'),'refused':d.get('refused'),'sources':d.get('sources') or [],'confidence':d.get('confidence'),'wall_s':d['_wall_s']}
            rec['turns']=[t]; rec['score']=score(r['expected_behavior'],[t]); rec['wall_s']=t['wall_s']
    except Exception as e:
        rec['error']=f'{type(e).__name__}: {e}'; rec['score']={'ok':False,'expected':r['expected_behavior']}
    out.append(rec); print(f"[{i}/{len(fails)}] {rid} {rec['score'].get('ok')} {rec['wall_s']}s",flush=True)
(BASE/'stratified_round1_retest.jsonl').write_text('\n'.join(json.dumps(r) for r in out)+'\n')
okc=sum(r['score'].get('ok') for r in out)
print(json.dumps({'n':len(out),'ok':okc,'still_fail':len(out)-okc,'failed_ids':[r['id'] for r in out if not r['score'].get('ok')]},indent=2))
