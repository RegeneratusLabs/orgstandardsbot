#!/usr/bin/env python3
"""Run the complete 340 single + 30 multi cohort against a remote API."""
import argparse,json,sys,time,urllib.request
from pathlib import Path
BASE=Path(__file__).resolve().parent; sys.path.insert(0,str(BASE.parent.parent/'backend'))
from run_stratified import ok,substantive

def call(base,p):
    req=urllib.request.Request(base+'/api/query',data=json.dumps(p).encode(),headers={'Content-Type':'application/json'})
    t=time.time(); d=json.loads(urllib.request.urlopen(req,timeout=300).read()); d['_wall_s']=round(time.time()-t,2); return d

def score(exp,turns):
    subs=[i for i,t in enumerate(turns) if substantive(t.get('question',''))] or [len(turns)-1]
    idx=subs[0] if len(turns)>1 and turns[0]['question'].lower().startswith(('hi','hello','hey',"g'day",'good morning')) else subs[-1]
    t=turns[idx]
    return {'expected':exp,'ok':ok(exp,t),'verified':t.get('verified'),'refused':(t.get('answer') or '').strip().lower().startswith('not covered'),'answer':(t.get('answer') or '')[:500],'scored_turn':idx}

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--base-url',default='http://127.0.0.1:8080'); ap.add_argument('--out',default=str(BASE/'full_2b.jsonl')); ap.add_argument('--limit',type=int,default=0); ap.add_argument('--sleep',type=float,default=0.05)
    a=ap.parse_args()
    singles=[json.loads(l) for l in open(BASE/'au_questions_v1.jsonl')]
    multis=[json.loads(l) for l in open(BASE/'au_multiturn_v1.jsonl')]
    items=[('single',r) for r in singles]+[('multi',r) for r in multis]
    if a.limit: items=items[:a.limit]
    out=Path(a.out); out.parent.mkdir(parents=True,exist_ok=True)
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
                    for q in r['turns']:
                        d=call(a.base_url,{'question':q,'country':'au','history':hist} if hist else {'question':q,'country':'au'})
                        rec['turns'].append({'question':q,'answer':d.get('answer',''),'verified':d.get('verified'),'refused':d.get('refused'),'sources':d.get('sources') or [],'wall_s':d['_wall_s']})
                        hist += [{'role':'user','content':q},{'role':'assistant','content':d.get('answer','')}]
                    rec['wall_s']=round(sum(t['wall_s'] for t in rec['turns']),2)
                else:
                    d=call(a.base_url,{'question':r['question'],'country':'au'})
                    t={'question':r['question'],'answer':d.get('answer',''),'verified':d.get('verified'),'refused':d.get('refused'),'sources':d.get('sources') or [],'wall_s':d['_wall_s']}
                    rec['turns']=[t]; rec['wall_s']=t['wall_s']
                rec['score']=score(r['expected_behavior'],rec['turns'])
            except Exception as e:
                rec['error']=f'{type(e).__name__}: {e}'; rec['score']={'ok':False,'expected':r['expected_behavior']}
            fh.write(json.dumps(rec,ensure_ascii=False)+'\n'); fh.flush()
            print(f"[{i}/{len(items)}] {rid} {rec['score'].get('ok')} {rec.get('wall_s','?')}s",flush=True)
            if a.sleep: time.sleep(a.sleep)
    rows=[json.loads(l) for l in out.read_text().splitlines() if l.strip()]
    summary={'n':len(rows),'ok':sum(r['score'].get('ok') for r in rows),'fail':len(rows)-sum(r['score'].get('ok') for r in rows),
             'by_expected':{e:sum(1 for r in rows if r['expected_behavior']==e) for e in sorted({r['expected_behavior'] for r in rows})},
             'latency':{'p50':sorted(r.get('wall_s',0) for r in rows)[len(rows)//2],'p95':sorted(r.get('wall_s',0) for r in rows)[max(0,int(len(rows)*.95)-1)]},'errors':sum(1 for r in rows if 'error' in r)}
    Path(str(out).replace('.jsonl','_summary.json')).write_text(json.dumps(summary,indent=2)+'\n')
    print(json.dumps(summary,indent=2))
if __name__=='__main__': main()
