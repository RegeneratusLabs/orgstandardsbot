#!/usr/bin/env python3
"""Paired before/after run of the 30 pilot items against adjudicated labels."""
from __future__ import annotations
import json, re, time, urllib.request
from collections import Counter
from pathlib import Path

BASE=Path(__file__).resolve().parent
ADJ={r['id']:r for r in map(json.loads,open(BASE/'adjudicated_30.jsonl'))}
PILOT={r['id']:r for r in map(json.loads,open(BASE/'pilot_results.jsonl'))}
NON=re.compile(r"^(hi|hello|hey|g'?day|good morning|good afternoon|thanks|cheers|beauty|righto|that'?s all|bye|see ya|what can you (do|help)|are you able|can you help me|hello,|hi there)",re.I)

def substantive(q):
    q=(q or '').strip()
    return not NON.match(q) and (len(q)>35 or '?' in q)

def scored_index(pilot):
    turns=pilot.get('turns') or []
    subs=[i for i,t in enumerate(turns) if substantive(t.get('question',''))]
    if not subs: return len(turns)-1
    if pilot.get('style')=='customer_support': return subs[0]
    return subs[-1]

def refusal(a): return (a or '').strip().lower().startswith('not covered')

def ok_for(expected,turn):
    a=turn.get('answer') or ''
    if expected=='answer': return (not refusal(a)) and bool(turn.get('verified'))
    if expected=='refuse': return refusal(a) or bool(turn.get('refused')) or not bool(turn.get('verified'))
    if expected=='conversational': return (not refusal(a)) and not (turn.get('sources') or [])
    return False

def score(pilot,turn):
    a=turn.get('answer') or ''
    exp=ADJ[pilot['id']]['expected_behavior']
    gold=ADJ[pilot['id']].get('gold_clauses') or []
    toks=[]
    for g in gold:
        toks += re.findall(r'\b\d+\.\d+(?:\.\d+)*\b',g)
    meta=' '.join(str((s.get('metadata') or {}).get('clause_numbers') or '') for s in (turn.get('sources') or []))
    hits=[t for t in toks if t in a or t in meta]
    return {'expected':exp,'ok':ok_for(exp,turn),'verified':turn.get('verified'),'refused':refusal(a),
            'citation_hits':hits,'expected_citation_tokens':toks,
            'answer':a[:500]}

def call(base,payload,timeout=300):
    req=urllib.request.Request(base+'/api/query',data=json.dumps(payload).encode(),headers={'Content-Type':'application/json'})
    t=time.time(); d=json.loads(urllib.request.urlopen(req,timeout=timeout).read()); d['_wall_s']=round(time.time()-t,2); return d

def main():
    out=[]; base='http://127.0.0.1:8080'
    for i,(rid,adj) in enumerate(ADJ.items(),1):
        p=PILOT[rid]; turns=p.get('turns') or []
        before_turn=turns[scored_index(p)] if turns else {}
        before=score(p,before_turn)
        after={}
        try:
            if p['kind']=='multi':
                history=[]; got=[]
                for turn in p['turns']:
                    payload={'question':turn['question'],'country':'au'}
                    if history: payload['history']=history
                    d=call(base,payload)
                    got.append({'question':turn['question'],'answer':d.get('answer',''),'verified':d.get('verified'),'refused':d.get('refused'),'sources':d.get('sources') or [],'confidence':d.get('confidence'),'wall_s':d['_wall_s']})
                    history += [{'role':'user','content':turn['question']},{'role':'assistant','content':d.get('answer','')}]
                after=score(p,got[scored_index(p)])
                after['turns']=got; after['wall_s']=round(sum(t['wall_s'] for t in got),2)
            else:
                d=call(base,{'question':p['question'],'country':'au'})
                t={'question':p['question'],'answer':d.get('answer',''),'verified':d.get('verified'),'refused':d.get('refused'),'sources':d.get('sources') or [],'confidence':d.get('confidence'),'wall_s':d['_wall_s']}
                after=score(p,t); after['turns']=[t]; after['wall_s']=t['wall_s']
        except Exception as e:
            after={'error':f'{type(e).__name__}: {e}','ok':False,'wall_s':0,'expected':adj['expected_behavior']}
        out.append({'id':rid,'kind':p['kind'],'topic':p['topic'],'before':before,'after':after})
        print(f"[{i}/30] {rid} {before['ok']}->{after['ok']} {after['wall_s']}s",flush=True)
    (BASE/'p5_after.jsonl').write_text('\n'.join(json.dumps(r,ensure_ascii=False) for r in out)+'\n')
    before_ok=sum(r['before']['ok'] for r in out); after_ok=sum(r['after']['ok'] for r in out)
    summary={'before_ok':before_ok,'after_ok':after_ok,'improved':[r['id'] for r in out if not r['before']['ok'] and r['after']['ok']],
             'regressed':[r['id'] for r in out if r['before']['ok'] and not r['after']['ok']],
             'still_failing':[r['id'] for r in out if not r['after']['ok']],
             'by_expected':dict(Counter(r['after']['expected'] for r in out)),
             'latency':{'p50':sorted([r['after'].get('wall_s',0) for r in out])[len(out)//2],
                        'p95':sorted([r['after'].get('wall_s',0) for r in out])[int(len(out)*.95)-1]}}
    (BASE/'p5_summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    print(json.dumps(summary,indent=2))

if __name__=='__main__': main()
