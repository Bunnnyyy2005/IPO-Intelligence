"""Evaluate the actual retriever separately, with page hints removed."""
from backend.paths import ROOT, METRICS, CACHE, DATA
from backend.ingestion import *
import time,statistics,math
from collections import defaultdict
def comparisons():
    """Two financial series per issuer, no page hints or source text in queries."""
    from evaluation.benchmark import facts
    aliases={'total income':'aggregate income','total expenses':'aggregate expenses',
             'revenue from operations':'sales','total assets':'asset base','total equity':'equity base',
             'profit before tax':'PBT','employee benefits expense':'staff costs',
             'total liabilities':'aggregate liabilities','finance costs':'interest expense',
             'other income':'non-operating income','cash and cash equivalents':'cash equivalents',
             'depreciation and amortisation expense':'D&A expense'}
    groups=[facts(r) for r in records()[-100:]]
    cases=[]
    for i,a in enumerate(groups):
        for j in range(2):
            b=groups[50*(i//50)+(i+1+16*j)%50]
            def pair(rows,start):return [rows[(start+k)%len(rows)] for k in range(2)]
            left,right=pair(a,i+2*j),pair(b,i+1+j)
            def clause(rows):
                return rows[0]['company']+' - '+' and '.join(aliases.get(d['row'],d['row']) for d in rows)
            q='Compare '+clause(left)+' versus '+clause(right)+'; which of the four has the greatest relative change between the first and third amounts? Cite each series.'
            cases.append(dict(id='four-'+str(len(cases)),question=q,evidence=left+right))
    assert len({c['question'] for c in cases})==200
    (METRICS/'comparisons.json').write_text(json.dumps(cases))
    return cases

def run(multi=False):
    from backend.graphrag import index,fit_graph
    import faiss
    faiss.omp_set_num_threads(1)
    records_by_id={r['id']:r for r in records()}
    fit_graph([r for r in records_by_id.values() if r['split']=='train'])
    cases=comparisons() if multi else list(map(json.loads,(DATA/'gold.jsonl').read_text().splitlines()))
    groups=defaultdict(list)
    for c in cases:
        for uid in {d['doc'] for d in c['evidence']}:groups[uid].append(c)
    assert len(groups)==100 and all(records_by_id[k]['split']!='train' for k in groups)
    results=defaultdict(list);times=defaultdict(float)
    for i,(uid,group) in enumerate(groups.items()):
        f=CACHE/(uid+('.rank4' if multi else '.rank2'))
        if not multi and f.exists() and f.stat().st_mtime>max((DATA/'gold.jsonl').stat().st_mtime,(ROOT/'backend/graphrag.py').stat().st_mtime):ranks=json.loads(f.read_text())
        else:
            idx=index(records_by_id[uid])
            ranks={}
            for c in group:
                q=re.sub(r'PDF p\. \d+, ','',c['question'])
                start=time.perf_counter()
                ev=idx.search(q)
                ranks[c['id']]=dict(ms=(time.perf_counter()-start)*1000,ev=[(e['page'],e['text']) for e in ev])
            f.write_text(json.dumps(ranks))
        for cid,result in ranks.items():
            results[cid].append([(uid,page,t) for page,t in result['ev']]);times[cid]+=result['ms']
        if i%10==0:print('Documents:',i,flush=True)
    scores=[]
    for c in cases:
        rank=[e for pair in zip(*results[c['id']]) for e in pair]
        seen=set();hits=[]
        for pos,(doc,page,text) in enumerate(rank[:10],1):
            for e in c['evidence']:
                k=(doc,page,e['row'])
                if k not in seen and doc==e['doc'] and page==e['page'] and e['excerpt'] in text:
                    seen.add(k);hits.append(pos)
        n=len(c['evidence'])
        scores.append({'recall@5':sum(p<=5 for p in hits)/n,'recall@10':len(hits)/n,'precision@5':len(set(p for p in hits if p<=5))/5,'precision@10':len(set(hits))/10,'all@10':float(len(hits)==n),'mrr':1/min(hits) if hits else 0,'search_ms':times[c['id']]})
        scores[-1]['precision@2']=len(set(p for p in hits if p<=2))/2
    summary={k:round(statistics.mean(x[k] for x in scores),4) for k in scores[0]}
    summary.update(count=len(scores),training_ipos=727,heldout_ipos=len(groups))
    (METRICS/('multi.json' if multi else 'retrieval.json')).write_text(json.dumps(summary));print(summary)
if __name__=='__main__':
    import sys
    run('--multi' in sys.argv)
