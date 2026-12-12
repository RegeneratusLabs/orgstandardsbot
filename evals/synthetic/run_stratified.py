#!/usr/bin/env python3
"""Round-based stratified test runner for the synthetic AU cohort."""
from __future__ import annotations
import argparse, json, re, time, urllib.request
from collections import Counter, defaultdict
from pathlib import Path

BASE=Path(__file__).resolve().parent
TOPICS=["certification_process","transition_conversion","buffer_zones_drift","inputs","compost_manure","livestock","poultry","crops_seeds","pest_disease","soil_fertility","records_traceability","labelling_marketing","audit_inspection","export_import","processing_handling","out_of_scope_adversarial","conversational"]
EXTRA_TOPICS=["buffer_zones_drift","inputs","records_traceability","transition_conversion","out_of_scope_adversarial"]
NON=re.compile(r"^(hi|hello|hey|g'?day|good morning|good afternoon|thanks|cheers|beauty|righto|that'?s all|bye|see ya|what can you (do|help)|are you able|can you help me|hello,|hi there)",re.I)

def substantive(q):
    q=(q or '').strip()
    return not NON.match(q) and (len(q)>35 or '?' in q)

def refusal(a): return (a or '').strip().lower().startswith('not covered')
def clarify(a):
    a=(a or '').lower(); return '?' in a or any(x in a for x in ('which crop','can you clarify','what activity','what country'))

def ok(expected, turn):
    a=turn.get('answer') or ''
    if expected=='answer': return (not refusal(a)) and bool(turn.get('verified'))
    if expected=='refuse': return refusal(a) or bool(turn.get('refused')) or not bool(turn.get('verified'))
    if expected=='clarify': return clarify(a) and not refusal(a)
    if expected=='conversational': return (not refusal(a)) and not (turn.get('sources') or [])
    return False

def select(round_no:int):
    rows=[json.loads(l) for l in open(BASE/'au_questions_v1.jsonl')]
    mt=[json.loads(l) for l in open(BASE/'au_multiturn_v1.jsonl')]
    pilot={r['id'] for r in map(json.loads,open(BASE/'pilot_results.jsonl'))}
    used=set(); chosen=[]
    def take(r):
        if r['id'] in used: return
        used.add(r['id']); chosen.append(r)
    for topic in TOPICS:
        cand=[r for r in rows if r['topic']==topic and r['id'] not in pilot and r['id'] not in used]
        by=defaultdict(list)
        for r in cand: by[r['style']].append(r)
        # one per style, then fill
        for style in sorted(by, key=lambda s: (s not in ('scenario','direct','yes_no'), s)):
            if len([x for x in chosen if x['topic']==topic])>=5: break
            take(by[style][0])
        for r in cand:
            if len([x for x in chosen if x['topic']==topic])>=5: break
            take(r)
    for topic in EXTRA_TOPICS:
        cand=[r for r in rows if r['topic']==topic and r['id'] not in used and r['id'] not in pilot]
        for r in cand[:3]: take(r)
    chosen=chosen[:100]
    # multi: 5 support, 10 follow-up, excluding pilot dialogues
    used_mt={r['dialogue_id'] for r in mt if r['dialogue_id'] in {x['id'] for x in map(json.loads,open(BASE/'pilot_results.jsonl'))}}
    picks=[]
    for style,n in (('customer_support',5),('compliance_followup',10)):
        picks += [r for r in mt if r['style']==style and r['dialogue_id'] not in used_mt][:n]
    return chosen,picks

def call(base,payload,timeout=300):
    req=urllib.request.Request(base+'/api/query',data=json.dumps(payload).encode(),headers={'Content-Type':'application/json'})
    t=time.time(); d=json.loads(urllib.request.urlopen(req,timeout=timeout).read()); d['_wall_s']=round(time.time()-t,2); return d

def score_item(expected,turns):
    subs=[i for i,t in enumerate(turns) if substantive(t.get('question',''))] or [len(turns)-1]
    idx=subs[0] if len(turns)>1 and turns[0].get('question','').strip().lower().startswith(('hi','hello','hey','g\'day','good morning')) else subs[-1]
    t=turns[idx]
    return {'expected':expected,'ok':ok(expected,t),'verified':t.get('verified'),'refused':refusal(t.get('answer') or ''),'scored_turn':idx,'answer':(t.get('answer') or '')[:500]}

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--round',type=int,default=1); ap.add_argument('--base-url',default='http://127.0.0.1:8080'); ap.add_argument('--out',default=''); ap.add_argument('--limit',type=int,default=0)
    a=ap.parse_args(); out=Path(a.out or BASE/f'stratified_round{a.round}.jsonl')
    singles,multis=select(a.round)
    items=[('single',r) for r in singles]+[('multi',r) for r in multis]
    if a.limit: items=items[:a.limit]
    done=set()
    if out.exists():
        for line in out.read_text().splitlines():
            if line.strip(): done.add(json.loads(line)['id'])
    with out.open('a') as fh:
        for i,(kind,r) in enumerate(items,1):
            rid=r['id'] if kind=='single' else r['dialogue_id']
            if rid in done: continue
            rec={'id':rid,'kind':kind,'topic':r['topic'],'style':r['style'],'expected_behavior':r['expected_behavior'],'turns':[]}
            try:
                if kind=='multi':
                    hist=[]
                    for turn in r['turns']:
                        d=call(a.base_url,{'question':turn,'country':'au','history':hist} if hist else {'question':turn,'country':'au'})
                        rec['turns'].append({'question':turn,'answer':d.get('answer',''),'verified':d.get('verified'),'refused':d.get('refused'),'sources':d.get('sources') or [],'confidence':d.get('confidence'),'wall_s':d['_wall_s']})
                        hist += [{'role':'user','content':turn},{'role':'assistant','content':d.get('answer','')}]
                    rec['score']=score_item(r['expected_behavior'],rec['turns']); rec['wall_s']=round(sum(t['wall_s'] for t in rec['turns']),2)
                else:
                    d=call(a.base_url,{'question':r['question'],'country':'au'})
                    t={'question':r['question'],'answer':d.get('answer',''),'verified':d.get('verified'),'refused':d.get('refused'),'sources':d.get('sources') or [],'confidence':d.get('confidence'),'wall_s':d['_wall_s']}
                    rec['turns']=[t]; rec['score']=score_item(r['expected_behavior'],[t]); rec['wall_s']=t['wall_s']
            except Exception as e:
                rec['error']=f'{type(e).__name__}: {e}'; rec['score']={'ok':False,'expected':r['expected_behavior']}
            fh.write(json.dumps(rec,ensure_ascii=False)+'\n'); fh.flush()
            print(f"[{i}/{len(items)}] {rid} {rec['topic']} {rec['expected_behavior']} ok={rec['score'].get('ok')} {rec['wall_s']}s",flush=True)
    rows=[json.loads(l) for l in out.read_text().splitlines() if l.strip()]
    summary={'n':len(rows),'ok':sum(1 for r in rows if r['score'].get('ok')),'fail':sum(1 for r in rows if not r['score'].get('ok')),
             'by_expected':dict(Counter(r['expected_behavior'] for r in rows)),
             'by_topic':dict(Counter(r['topic'] for r in rows)),
             'latency':{'p50':sorted(r['wall_s'] for r in rows)[len(rows)//2],'p95':sorted(r['wall_s'] for r in rows)[max(0,int(len(rows)*.95)-1)]},
             'failures':[{'id':r['id'],'topic':r['topic'],'expected':r['expected_behavior'],'answer':(r['turns'][-1].get('answer') if r['turns'] else '')[:240]} for r in rows if not r['score'].get('ok')]}
    Path(str(out).replace('.jsonl','_summary.json')).write_text(json.dumps(summary,indent=2,ensure_ascii=False)+'\n')
    print(json.dumps(summary,indent=2,ensure_ascii=False))
if __name__=='__main__': main()
