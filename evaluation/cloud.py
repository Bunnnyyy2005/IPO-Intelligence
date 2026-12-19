"""Capture held-out GraphRAG answers without supplying gold values or PDF page hints."""
import time, json, re, os, sys, concurrent.futures, statistics
from pathlib import Path
from backend.paths import METRICS,DATA
run_name=os.environ.get('IPO_BENCHMARK','grounded')
output=METRICS/f'{run_name}-answers.jsonl'
def generate():
    from backend.ingestion import records
    from backend.graphrag import ask,providers
    byid={r['id']:r for r in records() if r['split']!='train'}
    cases=list(map(json.loads,(DATA/'gold.jsonl').read_text().splitlines()))
    done={json.loads(line)['id'] for line in output.read_text().splitlines()} if output.exists() else set()
    def run(c):
        rows=[byid[uid] for uid in dict.fromkeys(e['doc'] for e in c['evidence'])]
        q=re.sub(r'PDF p\. \d+, ','',c['question'])
        start=time.monotonic()
        try:
            result=ask(rows,q,True)
            ev=[dict(id=d['id'],page=d['page'],excerpt=d.get('excerpt'),text=d['text'][:850],company=d['company']) for d in result['evidence']]
            return dict(id=c['id'],q=q,answer=result['answer'],provider=result['provider'],ev=ev,seconds=time.monotonic()-start)
        except Exception as exc:
            return dict(id=c['id'],q=q,answer='',provider='error',ev=[],seconds=time.monotonic()-start,error=type(exc).__name__)
    with concurrent.futures.ThreadPoolExecutor(3) as pool,output.open('a',encoding='utf8') as f:
        for n,row in enumerate(pool.map(run,[c for c in cases if c['id'] not in done]),1):
            f.write(json.dumps(row)+'\n');f.flush()
            if n%10==0 or n==1:print(n,row['id'],row['provider'],round(row['seconds'],1),{k:(s['requests'],s['status']) for k,s in providers.state.items()},flush=True)
    print('Complete',flush=True)

def score():
    from deepeval.metrics import BaseMetric
    from deepeval.test_case import LLMTestCase
    from collections import Counter
    class Numeric(BaseMetric):
        """Check for a matching number in generated text, including intermediate values."""
        threshold=1
        def measure(self,case,*args,**kwargs):
            text=re.sub(r'\[\d+\]','',case.actual_output).replace(',','').replace('−','-').replace('‑','-')
            nums=re.findall(r'(?<![\d.])[-+]?\d*\.\d+|(?<![\d.])[-+]?\d+(?![\d.])',text)
            self.score=float(self.provider not in ('local','error') and any(
                abs(float(v)-float(case.expected_output))<=0.005 for v in nums))
            return self.score
        async def a_measure(self,*args,**kwargs):return self.measure(*args,**kwargs)
        def is_successful(self):return self.score==1
        @property
        def __name__(self):return 'Expected value present within 0.005'
    metric=Numeric()
    gold={c['id']:c for c in map(json.loads,(DATA/'gold.jsonl').read_text().splitlines())}
    results={r['id']:r for r in map(json.loads,output.read_text().splitlines())}
    if set(results)!=set(gold):raise ValueError('Incomplete benchmark')
    rows=[]
    for key,r in results.items():
        c=gold[key]
        if r['q']!=re.sub(r'PDF p\. \d+, ','',c['question']):raise ValueError(key)
        case=LLMTestCase(input=r['q'],actual_output=r['answer'],expected_output=str(c['expected']),retrieval_context=[e['text'] for e in r['ev']])
        metric.provider=r['provider']
        hits={}
        for pos,e in enumerate(r['ev'],1):
            for j,ref in enumerate(c['evidence']):
                if e['id'].startswith(ref['doc']+'-') and ref['page']==e['page'] and ref['excerpt'] in (e.get('excerpt') or e['text']):
                    hits.setdefault(j,pos)
        positions=list(hits.values())
        rows.append(dict(numeric=metric.measure(case),recall5=sum(i<=5 for i in positions)/2,
            precision5=len({i for i in positions if i<=5})/5,recall10=len(hits)/2,
            mrr=1/min(positions) if hits else 0,both10=float(len(hits)==2),seconds=r['seconds'],
            generated=float(r['provider'] not in ('local','error'))))
    def aggregate(batch):
        values={k:round(statistics.mean(r[k] for r in batch),5) for k in batch[0]}
        values.update(total=len(batch),p95_seconds=round(sorted(r['seconds'] for r in batch)[int(.95*len(batch)-.001)],2))
        return values
    summary=aggregate(rows)
    summary['generators']=dict(Counter(r['provider'] for r in results.values()))
    summary['partitions']={p:aggregate([v for k,v in zip(results,rows) if gold[k]['partition']==p])
                           for p in ('validation','test') if any(gold[k]['partition']==p for k in results)}
    summary['by_provider']={p:aggregate([v for k,v in zip(results,rows) if results[k]['provider']==p])
                            for p in summary['generators']}
    scores=METRICS/f'{run_name}-judge.json'
    judged=json.loads(scores.read_text()) if scores.exists() else {}
    native={}
    for name in ('AnswerRelevancyMetric','FaithfulnessMetric','ContextualRelevancyMetric'):
        values=[v[name]['score'] for k,v in judged.items() if k in results and name in v]
        if values:native[name]=dict(mean=round(statistics.mean(values),5),n=len(values))
    summary['native']=native
    summary['scope']='Issuer IDs supplied, PDF page hints removed. Numeric checks signed value presence within 0.005. Local fallbacks count as misses. Precision@5 ceiling 0.40.'
    print(summary)
    (METRICS/f'{run_name}.json').write_text(json.dumps(summary,indent=2))

def judge():
    from deepeval.metrics import AnswerRelevancyMetric,FaithfulnessMetric,ContextualRelevancyMetric
    from deepeval.models import DeepEvalBaseLLM
    from deepeval.test_case import LLMTestCase
    from backend.providers import chat
    class Judge(DeepEvalBaseLLM):
        def load_model(self):return self.name
        def get_model_name(self):return self.name
        def generate(self,prompt,schema=None,**kw):
            if schema:
                prompt+='\nRespond with only JSON that conforms to this schema:\n'+json.dumps(schema.model_json_schema())
            for name in ('GOOGLE','NVIDIA','GROQ'):
                if name==self.exclude:continue
                out,p=chat(prompt,order=[name])
                if not out:continue
                try:
                    body=json.loads(out[out.index('{'):out.rindex('}')+1])
                    obj=schema.model_validate(body) if schema else json.dumps(body)
                    if any(not body.get(k) for k in ('verdicts','statements','truths','claims') if k in body):continue
                    self.used.add(p)
                    return obj
                except (TypeError,ValueError):continue
            raise ValueError('No valid judge JSON')
        async def a_generate(self,*args,**kw):return self.generate(*args,**kw)
    target=METRICS/f'{run_name}-judge.json'
    scores=json.loads(target.read_text()) if target.exists() else {}
    import threading,hashlib
    lock=threading.Lock()
    metrics=(AnswerRelevancyMetric,FaithfulnessMetric,ContextualRelevancyMetric)
    def measure(row):
        tc=LLMTestCase(input=row['q'],actual_output=row['answer'],
            retrieval_context=[f"[{n}] {e['company']} p.{e['page']} {e['text']}" for n,e in enumerate(row['ev'],1)])
        fingerprint=hashlib.sha256(json.dumps([tc.input,tc.actual_output,tc.retrieval_context]).encode()).hexdigest()
        with lock:
            if scores.get(row['id'],{}).get('fingerprint')!=fingerprint:
                scores[row['id']]=dict(generator=row['provider'],fingerprint=fingerprint)
            res=scores[row['id']]
        llm=Judge('independent-judge')
        llm.exclude=row['provider']
        for cls in metrics:
            k=cls.__name__
            if k in res:continue
            llm.used=set()
            try:
                metric=cls(model=llm,async_mode=False,include_reason=False)
                metric.measure(tc,_show_indicator=False)
                if not llm.used or not 0<=metric.score<=1:raise ValueError('Missing judgement')
            except Exception as exc:
                print(row['id'],k,type(exc).__name__,flush=True)
                continue
            with lock:
                res[k]=dict(score=round(metric.score,5),judges=sorted(llm.used))
                tmp=target.with_suffix('.tmp')
                tmp.write_text(json.dumps(scores,indent=2))
                for retry in range(12):
                    try:
                        tmp.replace(target)
                        break
                    except PermissionError:
                        if retry==11:raise
                        time.sleep(.15)
        with lock:
            if len(scores)%10==0:print('Started',len(scores),'scored',sum(all(c.__name__ in v for c in metrics) for v in scores.values()),flush=True)
    rows=list(map(json.loads,output.read_text().splitlines()))
    if len(set(r['id'] for r in rows))!=200 or len(rows)!=200:raise ValueError('Incomplete run')
    with concurrent.futures.ThreadPoolExecutor(5) as pool:
        list(pool.map(measure,rows))
    pending=sum(c.__name__ not in scores[r['id']] for r in rows for c in metrics)
    print('Pending metrics',pending,flush=True)
    return pending

if __name__=='__main__':
    os.environ['DEEPEVAL_TELEMETRY_OPT_OUT']='YES'
    {'generate':generate,'score':score,'judge':judge}[sys.argv[1]]()
