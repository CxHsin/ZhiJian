"""Evaluate fixed samples; no network request and no fabricated model output."""
from pathlib import Path
import sys, json, re, hashlib
from datetime import datetime, UTC
from uuid import UUID
ROOT=Path(__file__).parent
sys.path.insert(0,str(ROOT.parents[1]/'backend'))
from app.notes import FormalNote
from app.search import search_notes

def load(name):return json.loads((ROOT/'evaluation'/name).read_text(encoding='utf8'))
def distance(a,b):
    prev=list(range(len(b)+1))
    for i,x in enumerate(a,1):
        row=[i]
        for j,y in enumerate(b,1):row.append(min(row[-1]+1,prev[j]+1,prev[j-1]+(x!=y)))
        prev=row
    return prev[-1]
def metrics(rows,queries):
    results=[]
    for q in queries:
        ids=rows.get(q['id'],[]); rel=set(q['relevant'])
        rank=next((i for i,n in enumerate(ids,1) if n in rel),None)
        results.append({'query':q['id'],'type':q['type'],'ranking':ids,'recall3':len(set(ids[:3])&rel)/len(rel) if rel else None,'rr':1/rank if rank else 0})
    scored=[r for r in results if r['recall3'] is not None]
    return {'n':len(scored),'recall3':sum(r['recall3'] for r in scored)/len(scored),'mrr':sum(r['rr'] for r in scored)/len(scored),'queries':results}
notes=load('notes.json');queries=load('queries.json');now=datetime.now(UTC)
records=[FormalNote(id=UUID(int=i),owner_id=UUID(int=999),title=n['title'],body=n['body'],created_at=now,updated_at=now) for i,n in enumerate(notes,1)]
lookup={n.id:raw['id'] for n,raw in zip(records,notes)}
ranking={q['id']:[lookup[r.note.id] for r in search_notes(records,query=q['text'])] for q in queries}
report={'keyword':metrics(ranking,queries),'semantic':None,'hybrid':None,'ocr':None,'qa':None,'code_sha256':hashlib.sha256((ROOT.parents[1]/'backend/app/search.py').read_bytes()).hexdigest(),'dataset_sha256':{n:hashlib.sha256((ROOT/'evaluation'/n).read_bytes()).hexdigest() for n in ['notes.json','queries.json','ocr.json','qa.json']}}
for mode in ['semantic','hybrid']:
    p=ROOT/'evaluation'/f'{mode}-ranking.json'
    if p.exists():report[mode]=metrics(json.loads(p.read_text(encoding='utf8')),queries)
ocr=load('ocr.json'); ready=[x for x in ocr if isinstance(x.get('prediction'),str)]
if ready:
    rows=[]
    for x in ready:
        ref=re.sub(r'\s','',x['reference']); pred=re.sub(r'\s','',x['prediction']); err=distance(ref,pred)
        rows.append({'id':x['id'],'errors':err,'characters':len(ref),'cer':err/len(ref)})
    report['ocr']={'completed':len(rows),'total':len(ocr),'cer':sum(x['errors'] for x in rows)/sum(x['characters'] for x in rows),'rows':rows}
(ROOT/'evaluation/results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
print(json.dumps({k:({x:y for x,y in v.items() if x!='queries'} if isinstance(v,dict) and 'queries' in v else v) for k,v in report.items() if k not in ['dataset_sha256','code_sha256']},ensure_ascii=False))
