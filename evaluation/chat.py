"""Held-out chatbot regressions using independent RHP references and DeepEval test cases."""
import json,time,statistics
from backend.paths import METRICS
from backend.ingestion import records
from backend.graphrag import ask
from deepeval.test_case import LLMTestCase

# Names transcribed from the issuer's RHP, independent of the index.
references={
 'Veritas Finance':('D. Arulmany',6),
 'InCred Holdings':('Bhupinder Singh',6),
 'Milestone Gears':('Biresh Kumar Thakur',318),
 'Travelstack Tech':('Vaibhav Aggarwal',8),
}
def run():
    cases=[]
    for issuer,(name,page) in references.items():
        row=next(r for r in records()[-100:] if issuer in r['company'])
        for q,expected in [('Who is the CEO of the company?',name),
                           ('Who is the chief executive officer according to the prospectus?',name),
                           ('Why can’t it be listed at negative %?', 'negative listing is possible'),
                           ('Does strong demand guarantee a listing gain?', 'cannot guarantee a gain')]:
            start=time.monotonic()
            result=ask([row],q,False)
            evidence=result['evidence'][:5]
            case=LLMTestCase(input=q,actual_output=result['answer'],expected_output=expected,
                             retrieval_context=[e['text'] for e in evidence])
            passed=case.expected_output.lower() in case.actual_output.lower()
            cited=any(e['page']==page and name in e['text'] for e in evidence) if expected==name else None
            cases.append(dict(issuer=issuer,question=q,answer=case.actual_output,expected=expected,
                              passed=passed,reference_page_at_5=cited,seconds=time.monotonic()-start))
    scores=dict(cases=len(cases),passed=sum(d['passed'] for d in cases),
                reference_page_hits=sum(d['reference_page_at_5'] is True for d in cases),
                reference_page_cases=sum(d['reference_page_at_5'] is not None for d in cases),
                median_seconds=statistics.median(d['seconds'] for d in cases))
    (METRICS/'chat.json').write_text(json.dumps(dict(scores=scores,details=cases),indent=2))
    print(scores)
if __name__=='__main__':run()
