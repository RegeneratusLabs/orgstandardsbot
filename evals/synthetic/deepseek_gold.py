#!/usr/bin/env python3
"""Generate a DeepSeek gold Q/A set from real AU standards chunks, validated locally."""
import json,re,sys,time,urllib.request,urllib.error
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

BASE=Path(__file__).resolve().parent
sys.path.insert(0,str(BASE.parent.parent/'backend'))
from app.rag.citations import verify_answer
import chromadb, yaml

ROOT=Path('/home/josh/projects/orgstandardsbot')
KEY=yaml.safe_load(Path.home().joinpath('.dsh/.credentials.yaml').read_text())['refs']['DEEPSEEK_API_KEY']
URL='https://api.deepseek.com/chat/completions'
MODEL='deepseek-flash'

def call(prompt, max_tokens=700):
    body=json.dumps({'model':MODEL,'messages':[{'role':'user','content':prompt}],'temperature':0.2,'max_tokens':max_tokens}).encode()
    req=urllib.request.Request(URL,data=body,headers={'Authorization':f'Bearer {KEY}','Content-Type':'application/json'})
    d=json.loads(urllib.request.urlopen(req,timeout=90).read())
    return d['choices'][0]['message'].get('content') or ''

def parse_json(text):
    m=re.search(r'\{.*\}',text,re.S)
    if not m: return None
    try: return json.loads(m.group(0))
    except Exception: return None

def gen(chunk):
    content=chunk['content']; meta=chunk['metadata']; clause=(meta.get('clause_numbers') or '').split(',')[0].strip()
    prompt=f'''Create a gold evaluation item for Australian organic standards using ONLY this excerpt.

Excerpt metadata: source={meta.get('source')} page={meta.get('page_number')} clauses={meta.get('clause_numbers')}
Excerpt:
{content}

Return JSON only:
{{"question":"a natural farmer question answerable by this excerpt, no clause number in the question",
 "answer":"Clause {clause} — a concise answer that includes a verbatim span of at least 6 consecutive words from the excerpt",
 "citation":"{clause}"}}
Do not invent anything outside the excerpt. If the excerpt cannot support a clear question/answer, return {{"skip":true}}.'''
    for attempt in range(2):
        try:
            obj=parse_json(call(prompt))
            if not obj or obj.get('skip'): return None
            q=(obj.get('question') or '').strip(); a=(obj.get('answer') or '').strip(); cit=(obj.get('citation') or '').strip()
            if len(q)<25 or len(a)<30 or not cit: return None
            if clause and cit not in content: return None
            c=verify_answer(a,[content])
            if not c.ok or c.no_citation: return None
            return {'question':q,'answer':a,'citation':cit,'source':meta.get('source'),'page':meta.get('page_number'),'clause':meta.get('clause_numbers'),'chunk':content[:1500]}
        except Exception as e:
            if attempt==1: return None
            time.sleep(1)
    return None

def main():
    client=chromadb.PersistentClient(path=str(ROOT/'data/vectorstore'))
    col=client.get_collection('organic_standards_au')
    data=col.get(include=['documents','metadatas'],limit=2000)
    chunks=[]
    seen=set()
    for doc,meta in zip(data['documents'],data['metadatas']):
        clause=(meta.get('clause_numbers') or '').strip()
        if not clause or not re.search(r'\d+\.\d+',clause): continue
        if 'annex' in (meta.get('source') or '').lower() or 'table' in (meta.get('source') or '').lower(): continue
        key=(meta.get('source'),meta.get('page_number'),clause)
        if key in seen: continue
        seen.add(key)
        if 250 <= len(doc) <= 1600: chunks.append({'content':doc,'metadata':meta})
    print('candidate chunks',len(chunks),flush=True)
    # diversify by source
    by={}
    for c in chunks: by.setdefault(c['metadata'].get('source'),[]).append(c)
    ordered=[]
    while any(by.values()):
        for s in list(by):
            if by[s]: ordered.append(by[s].pop(0))
    out=[]
    with ThreadPoolExecutor(max_workers=3) as ex:
        futs={ex.submit(gen,c):c for c in ordered[:220]}
        for f in as_completed(futs):
            r=f.result()
            if r:
                out.append(r); print('gold',len(out),r['source'],r['clause'],flush=True)
            if len(out)>=100:
                for x in futs: x.cancel()
                break
    (BASE/'deepseek_gold.jsonl').write_text('\n'.join(json.dumps(x) for x in out)+'\n')
    print('saved',len(out))
if __name__=='__main__': main()
