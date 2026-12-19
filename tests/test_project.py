from backend.paths import MODELS, METRICS, DATA
import os
os.environ['IPO_OFFLINE']='1'
os.environ['DATABASE_URL']=''  # Never use a developer's live Neon database in unit tests.
from backend.features import *
from fastapi.testclient import TestClient
from backend.main import app
def test_data():
    a,b,c=dataset()
    assert [len(a),len(b),len(c)]==[727,50,50]
    assert len({r['id'] for r in a+b+c})==827
    assert np.isfinite(vector(a[0],a)[:3]).all()
    assert all(cutoff(r) for r in a+b+c)
    assert 'listing_gain_pct' not in fields
def test_gold():
    gold=list(map(json.loads,(DATA/'gold.jsonl').read_text().splitlines()))
    assert len(gold)==len(set(x['question'] for x in gold))==200
    assert len(set(e['doc'] for x in gold for e in x['evidence']))==100
def test_api():
    client=TestClient(app)
    assert client.get('/').status_code==200
    assert len(client.get('/api/catalog').json())==827
    assert client.post('/api/analyze',data={'details':'{"company":"test"}'},files={'pdf':('a.pdf',b'bad')}).status_code==422
    assert client.get('/api/jobs/missing').status_code==404
def test_models():
    from backend.model import torch,Predictor,predict
    for name in [True,False]:
        out=Predictor(name)(torch.randn(3,len(names)*2))
        assert out.shape==(3,4)
        assert (out[:,2]<=out[:,0]).all() and (out[:,3]>=out[:,0]).all()
    if (MODELS/'ensemble.pt').exists():
        pred=predict(dataset()[0][0])
        assert 0<pred[pred['default']]['probability']<1
def test_graph():
    from backend.graphrag import ask
    result=ask([records()[377]],'What are the risk factors and litigation?',False)
    assert 1<=len(result['evidence'])<=10
    assert {int(i) for i in re.findall(r'\[(\d+)\]',result['answer'])}==set(range(1,len(result['evidence'])+1))
    assert all(d['page']>=1 for d in result['evidence'])
def test_quota(monkeypatch,tmp_path):
    from backend import providers as p
    monkeypatch.delenv('IPO_OFFLINE')
    monkeypatch.setattr(p,'CACHE',tmp_path)
    monkeypatch.setattr(p,'keys',lambda _:['secret-a','secret-b','secret-c','secret-d','secret-a'])
    monkeypatch.setitem(p.state,'TEST',dict(index=0,until=0,requests=0))
    calls=[]
    class Limit(Exception):status_code=429
    def fail(k):
        calls.append(k)
        raise Limit()
    assert p.route('TEST','q',fail) is None
    assert p.route('TEST','q',fail) is None
    assert calls==p.keys('TEST')[:4]
    assert 'secret-' not in json.dumps(p.state['TEST'])
    p.state['TEST']['slots'][1]['until']=0
    assert p.route('TEST','q',lambda k:k)=='secret-b'
    assert p.state['TEST']['requests']==5

def test_key_loop(monkeypatch,tmp_path):
    from backend import providers as p
    monkeypatch.delenv('IPO_OFFLINE')
    monkeypatch.setattr(p,'CACHE',tmp_path)
    monkeypatch.setattr(p,'keys',lambda _:list('abcd'))
    monkeypatch.setitem(p.state,'TEST',dict(index=0,until=0,requests=0))
    assert [p.route('TEST',q,lambda k:k) for q in '123451']==list('abcdaa')
    assert p.state['TEST']['requests']==5
    calls=[]
    def mixed(k):
        calls.append(k)
        if k=='b':raise TimeoutError()
        if k=='c':return '  '
        if k=='d':
            import httpx
            resp=httpx.Response(429,headers={'Retry-After':'600'},request=httpx.Request('POST','https://example.org'))
            resp.raise_for_status()
        return 'ok'
    assert p.route('TEST','new',mixed)=='ok'
    assert calls==list('bcda')
    assert p.state['TEST']['slots'][3]['until']>=p.time.time()+590
    assert p.route('TEST','another',lambda k:k)=='a'

def test_provider_exhaustion(monkeypatch,tmp_path):
    from backend import providers as p
    import langchain_groq,langchain_openai
    monkeypatch.delenv('IPO_OFFLINE')
    monkeypatch.delenv('IPO_CHAT_FIRST',raising=False)
    monkeypatch.setattr(p,'CACHE',tmp_path)
    monkeypatch.setattr(p,'keys',lambda name:[name+'1',name+'2'])
    for name in ('GROQ','OPENROUTER'):
        monkeypatch.setitem(p.state,name,dict(index=0,until=0,requests=0))
    calls=[]
    class Fake:
        def __init__(self,api_key,**kw):calls.append(api_key)
        def invoke(self,prompt):
            if calls[-1]!='OPENROUTER2':raise TimeoutError()
            self.text='ok'
            return self
    monkeypatch.setattr(langchain_groq,'ChatGroq',Fake)
    monkeypatch.setattr(langchain_openai,'ChatOpenAI',Fake)
    assert p.chat('hello',order=['GROQ','OPENROUTER'])==('ok','OPENROUTER')
    assert calls==['GROQ1','GROQ2','OPENROUTER1','OPENROUTER2']


def test_demand_independence():
    from backend.model import predict
    r=dataset()[2][-1]
    start=predict(r,'open')
    end=predict(dict(r,total_subscription_x='90',qib_x='200'),'open')
    assert start['Fusion']==end['Fusion']
    assert 'page_count' in start['inputs']

def test_live_request(monkeypatch):
    from backend import main
    offer=dict(company='Test Ltd',band='Rs.512 to Rs.539',indicative_size=1100,total_subscription_x=2.911,application_date='2026-12-18',subscription_close_date='2026-12-22')
    monkeypatch.setattr(main,'live',lambda:dict(rows=[offer]))
    jobs=[]
    monkeypatch.setattr(main.pool,'submit',lambda *args:jobs.append(args))
    monkeypatch.setattr(main,'save',lambda *args:None)
    response=TestClient(app).post('/api/analyze',data={'details':json.dumps(dict(live=True,company='Test Ltd'))})
    assert response.status_code==200
    assert jobs[0][2]['issue_price_inr']=='539' and jobs[0][2]['live']

def test_daily_replay():
    from backend import subscriptions as daywise
    from backend.model import torch,DemandGRU,path_features,daily_predict
    tr,v,t=dataset()
    data=daywise.lookup()
    assert all(len(data[r['id']])>=3 for r in v+t)
    r=t[-1];days=data[r['id']][:3]
    m=DemandGRU().eval()
    x=torch.zeros(1,2*len(names))
    d=path_features(days)[None]
    assert torch.allclose(m(x,d)[:,:1],m(x,d[:,:1]),atol=1e-6)
    if (MODELS/'daily.pt').exists():
        a=daily_predict(dict(r,days=days[:1]))
        b=daily_predict(dict(r,days=days[:1],total_subscription_x='999',qib_x='111'))
        assert a==b
        replay=json.loads((METRICS/'daily.json').read_text())['rows']
        assert [z['id'] for z in replay]==[z['id'] for z in v+t]
        assert abs(a['DemandGRU']['gain']-replay[-1]['forecast'][0])<.001

def test_completed_only(tmp_path,monkeypatch):
    from backend import subscriptions as daywise
    monkeypatch.setattr(daywise,'RAW',tmp_path)
    raw=dict(title='Acme IPO',url='https://www.ipoji.com/ipo/acme-ipo',
             tables=[[['Date',*daywise.FIELDS],['Day 1 01-02-26 05:00 PM','0x','1x','2x','1x']]])
    (tmp_path/'ACME.ji').write_text(json.dumps(raw))
    r=dict(id='1',symbol='ACME',company='Acme Limited',application_date='2026-02-01',subscription_close_date='2026-02-03')
    now=daywise.dt.datetime(2026,2,1,16)
    assert not daywise.completed(r,now)
    assert daywise.completed(r,now.replace(hour=19))[0]['total']==1
    assert not daywise.completed(dict(r,company='Different'),now.replace(hour=19))

def test_note_periods_and_pdf():
    import pymupdf
    from backend.report import financials,pdf
    line='Revenue from operations 50.00 400.00 200.00'
    doc=['(INR million) Particulars June 30, 2026 Year ended March 31, 2026 March 31, 2025 March 31, 2024 '+line+' 100.00']
    rows={'revenue from operations':dict(page=1,excerpt=line)}
    parts=list(financials(doc,rows))
    assert 'FY2026 40.00' in parts[0][1] and '100.0%' in parts[1][1]
    assert len(list(financials(['No dates '+line],rows)))==1
    data=pdf([dict(title=t,body=b,pages=p) for t,b,p in parts])
    with pymupdf.open(stream=data,filetype='pdf') as paper:
        assert 'FY2026 40.00' in paper[0].get_text()

def test_hybrid_replays():
    from backend import subscriptions as daywise
    from backend.model import combined
    if not (MODELS/'blend.joblib').exists():return
    r=dataset()[2][-1]
    scores=json.loads((METRICS/'blend.json').read_text())
    for i in range(4):
        row=dict(r,live=bool(i),days=daywise.lookup()[r['id']][:i])
        p=combined(row,'open' if i else 'closed')
        if (METRICS/'direction.json').exists():
            assert p['positive']==json.loads((METRICS/'direction.json').read_text())['Day '+str(i) if i else 'Closing']['calls'][-1]
        target=scores['Day '+str(i) if i else 'Closing']['forecast'][-1]
        assert abs(p[p['default']]['gain']-target)<.001

def test_alert_threshold_and_consent():
    from backend.alerts import eligible
    u=dict(alerts=True,threshold=20,only_watched=True,watch=['A'])
    assert eligible(u,'A',20.01)
    assert not any(eligible(u,'A',v) for v in (20,-15,float('nan')))
    assert not eligible(u,'B',40)
    assert not eligible(dict(u,alerts=False),'A',40)
    assert not eligible(dict(u,threshold=40),'A',40)

def test_role_list():
    from backend.graphrag import people
    doc=['Aman Tandon, the Managing Director and Biresh Kumar Thakur, the Executive Director and Chief Executive Officer of our Company, Naveen Raj R, the Chief Financial Officer of our Company.']
    assert [e['person'] for e in people(doc,dict(company='Issuer',id='abc')) if e['role']=='CEO']==['Biresh Kumar Thakur']

def test_scheduled_job(tmp_path,monkeypatch):
    from backend import accounts,main,paths,alerts
    from datetime import datetime
    monkeypatch.setattr(accounts,'url','')
    monkeypatch.setattr(paths,'JOBS',tmp_path)
    sample=dict(symbol='A',company='Example',application_date='2026-11-17',subscription_close_date='2026-11-20',band='100-120',indicative_size=300)
    calls=[]
    monkeypatch.setattr(main,'live',lambda refresh:dict(rows=[sample],timestamp=alerts.time.time()))
    monkeypatch.setattr(main,'analyze',lambda *args:calls.append(args))
    monkeypatch.setattr(main,'load',lambda *args:dict(prediction={'default':'Hybrid','Hybrid':{'gain':25}}))
    for _ in range(2):alerts.daily(datetime(2026,11,18,15))
    assert len(calls)==1 and calls[0][1]['live']
    monkeypatch.setattr(main,'live',lambda refresh:dict(rows=[sample],timestamp=0,stale=True))
    import pytest
    with pytest.raises(RuntimeError):alerts.daily(datetime(2026,11,19,15))

def test_private_job(tmp_path,monkeypatch):
    from backend import main
    from fastapi import HTTPException
    import pytest
    monkeypatch.setattr(main,'JOBS',tmp_path)
    main.save('b'*32,dict(owner='123',status='complete'))
    with pytest.raises(HTTPException):main.load('b'*32,'456')
    assert main.load('b'*32,'123')['status']=='complete'

def test_anonymous_visitors(tmp_path,monkeypatch):
    from backend import main,accounts
    monkeypatch.setattr(main,'JOBS',tmp_path)
    monkeypatch.setattr(main.pool,'submit',lambda *args:None)
    first,second=TestClient(app),TestClient(app)
    for browser in (first,second):
        assert 'Notify me' in browser.get('/').text
        assert browser.get('/api/catalog').status_code==200
        assert browser.post('/api/account/login').status_code in (404,405)
    uid=first.post('/api/analyze',data={'details':'{"company":"Example"}'}).json()['id']
    assert first.get('/api/jobs/'+uid).json()=={'status':'Queued'}
    assert second.get('/api/jobs/'+uid).status_code==404
    assert first.post('/api/alerts/subscribe',json={'email':'bad address'}).status_code==422
    assert first.post('/api/alerts/confirm',json={'code':'invalid'}).status_code==422

def test_financial_chat(monkeypatch):
    from backend import graphrag as graph
    from backend.financial import financial_answer,calculate
    a,b=dict(company='Alpha Ltd'),dict(company='Beta Ltd')
    def lookup(r):
        name=r['company']
        values='120 110 100' if name==a['company'] else '80 90 100'
        return {'total assets':dict(id=name+'-assets',company=name,page=8,text='Total assets '+values)}
    monkeypatch.setattr(graph,'lookup',lookup)
    q='Compare Alpha Ltd (total assets) with Beta Ltd (total assets). Growth from column 3 to column 1, first minus second.'
    r=graph.ask([b,a],q,True)
    assert r['provider']=='RHP calculator' and '+40.000000 percentage points' in r['answer']
    assert [e['company'] for e in r['evidence']]==['Alpha Ltd','Beta Ltd']
    assert r['evidence'][0]['excerpt']=='Total assets 120 110 100'
    assert 'column 1 = 120' in r['evidence'][0]['text'] and '120 − 100' in r['answer']
    r['evidence'][0]['source']='private'
    assert 'source' not in graph.ask([a,b],q,False)['evidence'][0]
    for bad in (q.replace('Alpha Ltd','Missing'),q.replace('3 to','1 to'),q+' Explain why.',q.replace('total assets','other income')):
        assert financial_answer([a,b],bad,lookup) is None
    assert calculate('ratio',[[10,5,2],[20,5,4]])[1]==0.5
    assert calculate('range',[[3,2,1]])[1]==1
    assert calculate('curvature',[[6,4,2]])[1]==0
    assert financial_answer([a],'Growth in total assets from column three to one?',lookup)
    assert financial_answer([a],'What is the ratio of column 1 to 2 for total assets?',lambda r:{'total assets':dict(id='bad',text='Total assets 50 0 10')}) is None

def test_citations_and_amounts(monkeypatch):
    from backend import graphrag as g
    ev=[dict(company='A',page=i,text=f'The filing shows {i*100} shares in the offer.',section='Offer') for i in range(1,4)]
    s=dict(q='How many shares were offered?',evidence=ev,cloud=True)
    monkeypatch.setattr(g.providers,'chat',lambda *_:('The offer included 300 shares 【3】.','TEST'))
    r=g.answer(s)
    assert r['provider']=='TEST' and '[1]' in r['answer'] and r['evidence']==[ev[2]]
    monkeypatch.setattr(g.providers,'chat',lambda *_:('The offer included 200 shares [3].','TEST'))
    assert g.answer(s)['provider']=='local'
    assert g.focused('shares',ev+[ev[0]])==ev
    assert g.supported_figures('Revenue of 1,540.20 [1].','Revenue 1540.20','')
    assert not g.supported_figures('Revenue grew 60% [1].','Revenue grew 60 million','')
    assert not g.supported_figures('Net loss -40 [1].','Net gain 40','')



def test_listing_history(tmp_path,monkeypatch):
    from backend import history as h
    monkeypatch.setattr(h,'JOBS',tmp_path)
    monkeypatch.setattr(h,'SETTLED',tmp_path/'listed.json')
    def save(day,gain):
        issue=dict(symbol='EXAMPLE',company='Example Ltd',application_date='2026-12-28',subscription_close_date='2026-12-30')
        pred={'default':'Hybrid','Hybrid':{'gain':gain}}
        (tmp_path/(day+'-issuer.daily')).write_text(json.dumps(dict(snapshot=dict(issue=issue,prediction=pred))))
    save('2026-12-28',1)
    save('2026-12-30',12.45)
    save('2027-01-04',91)
    key='EXAMPLE|2026-12-28'
    assert not h.pending('2026-12-30',{})
    assert h.pending('2027-01-05',{})=={key:('2026-12-30','Example Ltd',12.45)}
    issue=dict(symbol='EXAMPLE',ipoStartDate='28-DEC-2026',ipoEndDate='30-DEC-2026',
               listingDate='04-JAN-2027',securityType='Equity',issuePrice=' 200')
    prices='SYMBOL, SERIES, DATE1, OPEN_PRICE, CLOSE_PRICE\nEXAMPLE, EQ, 04-Jan-2027, 180, 300\n'
    def exchange(offers,today):return h.match(offers,[issue],lambda day:prices,today)
    monkeypatch.setattr(h,'exchange',exchange)
    h.refresh('2027-01-03')
    assert not h.listed()
    h.refresh('2027-01-04')
    assert h.listed()[key]==['2027-01-04','Example Ltd',-10,12.45,'Forecast saved 2026-12-30']
    save('2026-12-30',98)
    h.refresh('2027-01-05')
    assert len(h.listed())==1 and h.history()[-1][3]==12.45
    with TestClient(app) as client:
        assert client.get('/api/listing-history').json()[-1]==h.listed()[key]
        assert client.get('/api/results').json()['history'][-1]==h.listed()[key]

def test_listing_rejects_bad_matches():
    from backend.history import match
    offers={'X|2026-12-01':('2026-12-03','Issuer',14)}
    rec=dict(symbol='X',ipoStartDate='01-DEC-2026',ipoEndDate='03-DEC-2026',
             listingDate='08-DEC-2026',securityType='Equity',issuePrice='100')
    header='SYMBOL, SERIES, DATE1, OPEN_PRICE\n'
    row='X, EQ, 08-Dec-2026, 120\n'
    for r in [dict(rec,securityType='SME'),dict(rec,ipoStartDate='02-DEC-2026'),
              dict(rec,issuePrice='-'),dict(rec,listingDate='-'),dict(rec,issuePrice='0')]:
        assert not match(offers,[r],lambda _:header+row,'2026-12-10')
    for invalid in ['',row+row,row.replace('08-','09-'),row.replace('120','NaN'),row.replace('EQ','SM')]:
        assert not match(offers,[rec],lambda _:header+invalid,'2026-12-10')

def test_results_replay():
    from backend.history import replay
    rows=replay()
    assert len(rows)==827 and rows==sorted(rows)
    assert [sum(r[4]==part for r in rows) for part in ('train','validation','test')]==[727,50,50]
    assert all(np.isfinite(r[2:4]).all() for r in rows)

def test_google_quarantine_and_model_isolation(tmp_path,monkeypatch):
    import httpx
    from backend import providers as p
    monkeypatch.delenv('IPO_OFFLINE')
    monkeypatch.setattr(p,'CACHE',tmp_path)
    monkeypatch.setattr(p,'keys',lambda _:['first','second','third'])
    monkeypatch.setitem(p.state,'GOOGLE',dict(index=0,until=0,requests=0))
    calls=[]
    def invoke(k):
        calls.append(k)
        if k=='third':return 'yes'
        response=httpx.Response(401 if k=='first' else 429,request=httpx.Request('POST','https://example.org'),
                                json={'error':{'details':[{'reason':'ACCOUNT_STATE_INVALID' if k=='first' else 'LIMIT'}]}})
        try:response.raise_for_status()
        except httpx.HTTPStatusError as e:raise ValueError('wrapped') from e
    assert p.route('GOOGLE','embed1',invoke,'embedding')=='yes'
    assert calls==['first','second','third']
    assert p.route('GOOGLE','chat1',lambda k:k)=='second'
    monkeypatch.setitem(p.state,'GOOGLE',dict(index=0,until=0,requests=0))
    assert p.route('GOOGLE','chat2',lambda k:k)=='second'
    assert 'first' not in json.dumps(p.health())

def test_service_circuit_and_telemetry(tmp_path,monkeypatch):
    import httpx
    from backend import providers as p
    monkeypatch.delenv('IPO_OFFLINE')
    monkeypatch.setattr(p,'CACHE',tmp_path)
    monkeypatch.setattr(p,'keys',lambda _:['credential-a','credential-b'])
    monkeypatch.setitem(p.state,'NVIDIA',dict(index=0,until=0,requests=0))
    observed=[]
    monkeypatch.setattr(p,'observe',lambda *a,**kw:observed.append(a))
    def fail(k):
        httpx.Response(400,request=httpx.Request('POST','https://example.org'),
                       json={'detail':'DEGRADED function cannot be invoked'}).raise_for_status()
    assert p.route('NVIDIA','private question',fail,'rerank') is None
    assert p.route('NVIDIA','another',fail,'rerank') is None
    assert p.state['NVIDIA']['requests']==1
    assert p.route('NVIDIA','chat',lambda k:'private answer')=='private answer'
    assert p.route('NVIDIA','chat',fail)=='private answer'
    assert [v[2] for v in observed]==['SERVICE_DEGRADED','cooldown','ok','cache']
    assert 'private' not in str(observed) and 'credential' not in str(observed)
