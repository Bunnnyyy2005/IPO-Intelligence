from backend.paths import ROOT, FRONTEND, MODELS, METRICS, JOBS, FILINGS, CACHE, DATA
import os,json,uuid,asyncio,re,time
from concurrent.futures import ThreadPoolExecutor
from fastapi import FastAPI,UploadFile,File,Form,HTTPException
from fastapi.responses import FileResponse,StreamingResponse,Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel,Field
from backend.ingestion import *
from backend.live import live,IST,datetime
from backend.features import fields,document_features
from backend import providers
from backend import subscriptions as daywise
from threading import Lock

from contextlib import asynccontextmanager
from backend import accounts
from backend.alerts import schedule
from backend.history import history,watch
@asynccontextmanager
async def lifespan(app):
    accounts.init()
    tasks=[asyncio.create_task(f()) for f in (schedule,watch)] if os.getenv('IPO_SCHEDULER')=='1' else []
    try:yield
    finally:
        for task in tasks:task.cancel()
    await asyncio.gather(*tasks,return_exceptions=True)

app=FastAPI(title='IPO Intelligence',lifespan=lifespan)
app.middleware('http')(accounts.guard)
app.include_router(accounts.router)
pool=ThreadPoolExecutor(2)
catalog={r['id']:r for r in records()}
timelines=daywise.lookup()
job_lock=Lock()
def offer_dates(r):
    days=timelines.get(r['id'],[])
    return dict(application_date=r.get('application_date') or (days[0]['date'] if days else ''),
                subscription_close_date=r.get('subscription_close_date') or r.get('scheduled_close_rhp') or '')
def save(id,obj):
    tmp=JOBS/(id+'.tmp')
    if obj.get('record',{}).get('path'):
        record=obj['record']
        obj=dict(obj,record=dict(record,path=Path(record['path']).relative_to(ROOT).as_posix()))
    tmp.write_text(json.dumps(obj),encoding='utf8')
    dest=JOBS/(id+'.job')
    with job_lock:
        for _ in range(8):
            try:
                tmp.replace(dest)
                return
            except PermissionError:time.sleep(.05)
        # Windows may deny replacement while a file scanner holds the destination.
        dest.write_text(json.dumps(obj),encoding='utf8')
        tmp.unlink(missing_ok=True)
def load(id,owner=None):
    if not re.fullmatch('[a-f0-9]{32}',id) or not (JOBS/(id+'.job')).exists():raise HTTPException(404)
    with job_lock:j=json.loads((JOBS/(id+'.job')).read_text('utf8'))
    if j.get('owner','local')!=(owner or accounts.actor.get()):raise HTTPException(404)
    r=j.get('record',{})
    if r.get('path'):
        path=Path(r['path'])
        if path.is_absolute():  # Jobs saved before the folder migration
            path=Path(catalog[r['id']]['path']) if r.get('id') in catalog else FILINGS/path.name
        r['path']=str(ROOT/path)
    return j
@app.get('/api/ipos')
def issues(refresh:bool=False):return live(refresh)
@app.get('/api/catalog')
def known():return [{**{k:v for k,v in r.items() if k in fields+['id','company','sector','subscription_as_of_ist','listing_date','review_note']},**offer_dates(r)} for r in catalog.values()]
@app.get('/api/listing-history')
def listing_history():return history()
@app.get('/api/results')
def results():
    files=dict(results='scores',evaluation='evaluation',retrieval='retrieval',daily='daily',blend='blend',multi='multi',direction='direction',grounded='grounded',chat='chat')
    data={k:json.loads(f.read_text('utf8')) if f.exists() else None for k,name in files.items() for f in [METRICS/(name+'.json')]}
    data['chat']=(data['chat'] or {}).get('scores')
    data['history']=history()
    return data
@app.get('/api/health')
def health():return dict(providers=providers.health(),indexed=sum((CACHE/(k+'.json.gz')).exists() for k in catalog),total=len(catalog))
@app.get('/api/gold')
def gold():return [json.loads(s) for s in (DATA/'gold.jsonl').read_text().splitlines()]
def prediction(r,confirmed):
    from backend.model import combined,cutoff
    if not r.get('issue_price_inr') or not r.get('issue_size_crore_inr') or not cutoff(r) or not (MODELS/'ensemble.pt').exists():return {}
    mode='closed' if confirmed and not r.get('live') and r.get('subscription_close_date','')<datetime.now(IST).date().isoformat() else 'open'
    try:
        # Replay closing forecasts with the same market cutoff used in training.
        if mode=='closed' and r['id'] in catalog:
            r=dict(r,application_date=catalog[r['id']].get('application_date'))
        return combined(r,mode)
    except ValueError:return {}
def analyze(id,r,cloud,confirmed,owner='local'):
    def stage(status,**extra):save(id,dict(owner=owner,status=status,record=r,cloud=cloud,**extra))
    try:
        if not r.get('path') and r.get('live'):
            stage('Finding the SEBI prospectus')
            from backend.live import filing
            try:
                path=filing(r['company'])
                if path:r.update(path=str(path),id=path.stem)
            except Exception:pass
        if r.get('live') and not r.get('path'):
            r['notice']='SEBI filing unavailable. Forecast uses offer details with missing filing inputs.'
        if r.get('live'):
            stage('Checking completed bidding days')
            r['days']=daywise.completed(r,datetime.now(IST))
        else:r['days']=timelines.get(r['id'],[])
        stage('Reading filing')
        pred=None
        report=[];p=[]
        facts={}
        if r.get('path'):
            p=pages(r)
            if not any(p):raise ValueError('No readable text')
            facts=document_features(r)
            from backend.live import cover_terms
            info=cover_terms(r['company'],r.get('issue_price_inr'),r)
            if r.get('live'):
                if info:
                    r.update(info,issue_size_crore_inr=str(info['indicative_size']))
                    facts.update(fresh_pct=info['fresh_pct'],fresh_pct_page=1)
                    r['notice']='Indicative size and price use the upper band. Intraday NSE demand is display only.'
                else:r['notice']='Full offer size unverified. Bid quantity estimate may exclude anchors.'
            elif info:
                r.update(fresh_crore=info['fresh_crore'],ofs_crore=info['ofs_crore'])
            pred=prediction(r,confirmed)
            stage('Building evidence graph',facts=facts,prediction=pred)
            from backend.graphrag import index,ask
            idx=index(r)
            report.append(dict(title='Financial statement rows',answer='First three decimal amounts in printed order. Verify periods and units on the linked page.',evidence=[dict(company=r['company'],section=k,page=v['page'],text=v['excerpt']) for k,v in facts['rows'].items()]))
            for title,query in [('Business','our business overview our products operations customers'),('Offer structure','fresh issue and offer for sale and objects of the offer'),('Financial performance','revenue from operations and profit after tax and cash flow'),('Valuation','basis for offer price and peer comparison'),('Business risks','risk factors and customer concentration and litigation'),('Governance','our promoters and related party transactions')]:
                ev=idx.search(query,k=3)
                report.append(dict(title=title,evidence=ev))
            if cloud:
                stage('Checking cited research',facts=facts,prediction=pred)
                result=ask([r],'Investigate business, governance, revenue trend, valuation, risk factors and objects of the offer. Separate facts and uncertainties.',True)
                report.insert(0,dict(title='Research synthesis',**result))
        if pred is None:pred=prediction(r,confirmed)
        from backend.report import note
        stage('complete',facts=facts,report=report,prediction=pred,confirmed=confirmed,note=note(r,pred,facts,report,p))
    except Exception as e:stage('error',reason=type(e).__name__)
def live_record(issue):
    r={}
    prices=re.findall(r'\d+(?:\.\d+)?',issue['band'].replace(',',''))
    r.update(issue,live=True,issue_price_inr=prices[-1] if prices else '',issue_size_crore_inr=str(issue['indicative_size'] or ''))
    r['notice']='Open offer · upper-band price and estimated size. Demand is displayed only.'
    return r

@app.post('/api/analyze')
async def submit(details:str=Form(...),pdf:UploadFile|None=File(None)):
    try:d=json.loads(details)
    except ValueError:raise HTTPException(422,'Invalid form')
    if not isinstance(d,dict):raise HTTPException(422,'Invalid form')
    id=uuid.uuid4().hex
    base=catalog.get(d.get('id'),{})
    r={**base,**{k:str(v).strip() for k,v in d.items() if k in fields+['company','sector','subscription_as_of_ist','subscription_close_date','application_date']}}
    if d.get('live') and not base:
        issue=next((x for x in live()['rows'] if x['company']==r.get('company')),None)
        if issue is None:raise HTTPException(409,'Offer changed. Refresh live IPOs.')
        r.update(live_record(issue))
    if not r.get('company'):raise HTTPException(422,'Company required')
    try:
        for k,fmt in [('application_date','%Y-%m-%d'),('subscription_close_date','%Y-%m-%d'),('subscription_as_of_ist','%Y-%m-%d %H:%M')]:
            if r.get(k):datetime.strptime(r[k],fmt)
    except ValueError:raise HTTPException(422,'Check dates and IST timestamp')
    if base and r['company']!=base['company']:raise HTTPException(422,'Select manual entry to change the issuer')
    for k in fields:
        if r.get(k) and (not re.fullmatch(r'\d+(\.\d+)?',str(r[k])) or float(r[k])>1e9 or (k in fields[:3] and float(r[k])<=0)):raise HTTPException(422,k)
    if pdf and pdf.filename:
        b=await pdf.read(80000001)
        if len(b)>80000000 or not b.startswith(b'%PDF'):raise HTTPException(422,'Use a PDF under 80 MB')
        path=FILINGS/(id+'.pdf');path.write_bytes(b);r.update(path=str(path),id=id)
    if not r.get('path'):r['id']=id
    public=bool((base or r.get('live')) and not (pdf and pdf.filename))
    cloud=(public or d.get('cloud') is True) and os.getenv('IPO_OFFLINE')!='1'
    owner=accounts.actor.get()
    save(id,dict(status='Queued',owner=owner))
    pool.submit(analyze,id,r,cloud,bool(base) or d.get('confirmed') is True,owner)
    return dict(id=id)
@app.get('/api/analysis/{id}')
@app.get('/api/jobs/{id}')
def job(id):
    j=load(id)
    j.pop('owner',None)
    if 'record' in j:
        r=j['record']
        j['record']={k:v for k,v in r.items() if k in fields+['company','sector','notice','review_note','listing_date','live','application_date','subscription_close_date','band','subscription_as_of_ist','split','fresh_crore','ofs_crore','days','symbol']}
        j['record']['has_pdf']=bool(r.get('path'))
    return j
@app.get('/api/jobs/{id}/events')
def events(id):
    async def stream():
        while True:
            j=job(id);yield 'data: '+json.dumps(j)+'\n\n'
            if j['status'] in ('complete','error'):break
            await asyncio.sleep(2)
    return StreamingResponse(stream(),media_type='text/event-stream')
@app.get('/api/analysis/{id}/evidence')
def evidence(id):
    f=load(id)['record'].get('path')
    if not f:raise HTTPException(404)
    return FileResponse(f,media_type='application/pdf')
@app.get('/api/analysis/{id}/report.pdf')
def report_pdf(id):
    from backend.report import pdf
    j=load(id)
    if not j.get('note'):raise HTTPException(409,'Run analysis to generate a research note')
    return Response(pdf(j['note']),media_type='application/pdf',headers={'Content-Disposition':f'attachment; filename="IPO-{id[:8]}.pdf"'})
@app.get('/api/analysis/{id}/graph')
def graph(id):
    import sqlite3
    r=load(id)['record']
    if not r.get('path'):return []
    with sqlite3.connect(CACHE/'graph.db') as db:
        return db.execute("select source,relation,count(*) from edges where doc=? and relation!='contains' group by source,relation order by count(*) desc limit 18",(r['id'],)).fetchall()
class Query(BaseModel):
    id:str
    question:str=Field(min_length=1,max_length=1500)
    compare:str=''
@app.post('/api/chat')
def chat(q:Query):
    j=load(q.id);r=j['record']
    if not r.get('path'):
        from backend.graphrag import listing
        if listing(q.question):
            p=j.get('prediction',{});a=p.get(p.get('default'),{})
            return dict(answer='Listing below the issue price remains possible. No filing is attached. '+(f"Provisional estimate {a['gain']:+.2f}%. Demand cannot guarantee a gain." if a else ''),provider='local',evidence=[])
        raise HTTPException(422,'Attach an RHP first')
    from backend.graphrag import ask
    rows=[r]
    if q.compare in catalog:rows.append(catalog[q.compare])
    memory=JOBS/(q.id+'.history')
    past=json.loads(memory.read_text()) if memory.exists() else []
    query=q.question
    if past and re.search(r'^(and |what about|why\??$|how about|what else|does (he|she))',query,re.I):
        query+='; previous topic '+past[-1][:220]
    pred=j.get('prediction',{})
    estimate=pred.get(pred.get('default'),{})
    context=''
    if estimate:
        context=f"{r['company']} {pred['default']} estimate {estimate['gain']:+.2f}% at INR {estimate['price']:.2f}. "
        if r.get('live'):context+='Provisional. Intraday demand is excluded. '
        if pred.get('positive') is not None and bool(pred['positive'])!=(estimate['gain']>0):
            context+='The directional classifier disagrees with the return estimate. '
        if pred.get('components'):
            context+='Component estimates '+', '.join(f'{k} {v:+.2f}%' for k,v in pred['components'].items())+'. '
        if pred.get('drivers'):context+='Fusion model sensitivities in percentage points '+str({k:round(v,2) for k,v in pred['drivers'].items()})
    if re.search(r'\bdouble\w*\b.*\bqib|\bqib\b.*\bdouble',query,re.I) and pred.get('mode')=='closed' and r.get('qib_x'):
        other=prediction(dict(r,qib_x=str(2*float(r['qib_x']))),True)
        if other:context+=f" Doubling QIB gives {other[other['default']]['gain']:+.2f}%."
    result=ask(rows,query,j['cloud'],context)
    memory.write_text(json.dumps(past[-4:]+[q.question]))
    for e in result['evidence']:
        e['source']='/api/filing/'+q.compare if q.compare and e['id'].startswith(q.compare+'-') else '/api/analysis/'+q.id+'/evidence'
    return result
@app.get('/api/filing/{uid}')
def filing(uid:str):
    if uid not in catalog:raise HTTPException(404)
    return FileResponse(catalog[uid]['path'],media_type='application/pdf')
@app.post('/api/scenario')
def scenario(id:str,qib:float):
    j=load(id)
    if j['record'].get('live'):raise HTTPException(422,'Live demand is not final')
    if not 0<=qib<=10000:raise HTTPException(422)
    return prediction(dict(j['record'],qib_x=str(qib)),j.get('confirmed'))
app.mount('/',StaticFiles(directory=FRONTEND,html=True))
