"""Evaluate retrieval and arithmetic on cited rows. No expected amounts passed to solver."""
from backend.paths import METRICS, CACHE, DATA
from backend.ingestion import *
import math,time,statistics,sys
from functools import lru_cache
@lru_cache(5)
def candidates(uid):
    with gzip.open(CACHE/(uid+'.json.gz'),'rt',encoding='utf8') as f:doc=json.load(f)
    return [(p,' '.join(m[0].split())) for p,t in enumerate(doc,1) for m in re.finditer(r'(?im)^[ \t]*[a-z][a-z &/-]{2,90}(?:\s*\([A-Z+]+\))?\s+\d[\d,]*(?:\.\d+)?\s+\d[\d,]*(?:\.\d+)?\s+\d[\d,]*(?:\.\d+)?',t)]
def solve(case):
    q=case['question'];lists=[]
    for ref in case['evidence']:
        items=candidates(ref['doc'])
        def score(item):
            p,text=item
            tokens=set(re.findall('[a-z]+',text.lower()))
            if re.search(r'\s\d{1,2}\s+[\d,]+[.,]',text):return -1
            return (3*(p==ref['page'])+5*text.lower().startswith(ref['row']+' ')+len(tokens.intersection(q.lower().split()))/max(len(tokens),1))
        lists.append([(ref['doc'],p,t) for p,t in sorted(items,key=score,reverse=True)[:10]])
    ranked=list(dict.fromkeys(t for pair in zip(*lists) for t in pair))
    try:
        (x,y,z),(u,v,w)=[[float(s.replace(',','')) for s in re.findall(r'\d[\d,]*(?:\.\d+)?',l[0][2])] for l in lists]
        from backend.financial import calculate,operation
        _,value=calculate(operation(q),[(x,y,z),(u,v,w)])
        return ranked,round(value,6)
    except (ValueError,ZeroDivisionError,IndexError):return ranked,None
def run():
    deep='--deep' in sys.argv
    if deep:
        os.environ['DEEPEVAL_TELEMETRY_OPT_OUT']='YES'
        from deepeval.test_case import LLMTestCase
        from deepeval.metrics import BaseMetric
        class NumericAccuracy(BaseMetric):
            threshold=.99
            def measure(self,test_case,*args,**kwargs):
                self.score=float(test_case.actual_output==test_case.expected_output)
                self.success=self.score>=self.threshold
                return self.score
            async def a_measure(self,test_case,*a,**k):return self.measure(test_case)
            def is_successful(self):return self.success
            @property
            def __name__(self):return 'Financial arithmetic'
    rows=[]
    for case in map(json.loads,(DATA/'gold.jsonl').read_text().splitlines()):
        start=time.perf_counter()
        ranked,actual=solve(case)
        ms=1000*(time.perf_counter()-start)
        relevant={(e['doc'],e['page'],e['excerpt']) for e in case['evidence']}
        hits=[i+1 for i,x in enumerate(ranked) if x in relevant]
        d=dict(id=case['id'],mrr=1/min(hits) if hits else 0,ms=ms,numeric=float(actual==case['expected']))
        for k in [5,10]:
            n=sum(i<=k for i in hits)
            d['recall@'+str(k)]=n/len(relevant);d['precision@'+str(k)]=n/k
        d['ndcg@10']=sum(1/math.log2(i+1) for i in hits if i<=10)/sum(1/math.log2(i+2) for i in range(len(relevant)))
        if deep:
            tc=LLMTestCase(input=case['question'],actual_output=str(actual),expected_output=str(case['expected']),retrieval_context=[t for _,_,t in ranked[:10]])
            d['deepeval_numeric']=NumericAccuracy().measure(tc)
        rows.append(d)
    summary={k:round(statistics.mean(x[k] for x in rows),5) for k in rows[0] if k!='id'}
    summary.update(count=len(rows),p95_ms=sorted(x['ms'] for x in rows)[math.ceil(.95*len(rows))-1],scope='Page-directed financial row retrieval and arithmetic only')
    print(summary)
    (METRICS/'evaluation.json').write_text(json.dumps(summary));(METRICS/'cases.json').write_text(json.dumps(rows))
if __name__=='__main__':run()
