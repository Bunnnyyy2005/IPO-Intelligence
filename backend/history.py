"""Frozen historical replays and forward-only matching of scheduled NSE forecasts."""
import asyncio, csv, json, logging, math
from datetime import date
from functools import lru_cache
import httpx
from backend.paths import DATA, JOBS, METRICS
from backend.live import datetime, IST, url

REPLAY=DATA/'processed/listing_history.json'
SETTLED=JOBS/'listed.json'

@lru_cache(1)
def replay():
    return json.loads(REPLAY.read_text('utf8')) if REPLAY.exists() else []

def listed():
    return json.loads(SETTLED.read_text('utf8')) if SETTLED.exists() else {}

def history():
    return sorted(replay()+list(listed().values()))

def pending(today,completed):
    # Scheduled snapshots only. Never inspect uploads or personal analysis jobs.
    offers={}
    for path in sorted(JOBS.glob('*.daily')):
        try:
            day=date.fromisoformat(path.name[:10]).isoformat()
            saved=json.loads(path.read_text('utf8'))['snapshot']
            issue,p=saved['issue'],saved['prediction']
            start=issue['application_date']
            key=issue['symbol']+'|'+start
            if key in completed or not start<=day<=issue['subscription_close_date']<today:continue
            gain=float(p[p['default']]['gain'])
            if math.isfinite(gain):offers[key]=(day,issue['company'],gain)
        except (KeyError,TypeError,ValueError,OSError):
            logging.warning('Unreadable scheduled forecast')
    return offers

def iso(value):
    return datetime.strptime(value.strip(),'%d-%b-%Y').date().isoformat()

def price(value):
    n=float(str(value).strip().replace(',',''))
    if not math.isfinite(n) or n<=0:raise ValueError('Invalid price')
    return n

def match(offers,issues,fetch,today):
    # One exchange file per listing date, even for multiple IPOs on the same day.
    files={};found={}
    for item in issues:
        if item.get('securityType')!='Equity':continue
        try:
            key=item['symbol']+'|'+iso(item['ipoStartDate'])
            if key not in offers or key in found:continue
            day,company,gain=offers[key]
            listing=iso(item['listingDate'])
            if not day<=iso(item['ipoEndDate'])<listing<=today:continue
            issue=price(item['issuePrice'])
            if listing not in files:
                try:
                    files[listing]=list(csv.DictReader(fetch(listing).splitlines(),skipinitialspace=True))
                except httpx.HTTPError:
                    files[listing]=[]
                    logging.warning('NSE opening prices unavailable for %s',listing)
            matches=[r for r in files[listing] if r.get('SYMBOL')==item['symbol'] and r.get('SERIES')=='EQ']
            if len(matches)!=1 or iso(matches[0]['DATE1'])!=listing:continue
            opening=price(matches[0]['OPEN_PRICE'])
            found[key]=[listing,company,round(100*(opening/issue-1),2),round(gain,2),'Forecast saved '+day]
        except (ValueError,TypeError,KeyError,AttributeError):
            continue
    return found

def exchange(offers,today):
    with httpx.Client(timeout=20,follow_redirects=True,headers={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36','Referer':url}) as client:
        client.get(url)
        issues=client.get('https://www.nseindia.com/api/public-past-issues').raise_for_status().json()
        def fetch(listing):
            stamp=date.fromisoformat(listing).strftime('%d%m%Y')
            return client.get('https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_'+stamp+'.csv').raise_for_status().content.decode('utf-8-sig')
        return match(offers,issues,fetch,today)

def refresh(today):
    completed=listed()
    offers=pending(today,completed)
    if not offers:return
    updates=exchange(offers,today)
    if updates:
        completed.update(updates)
        tmp=SETTLED.with_suffix('.tmp')
        tmp.write_text(json.dumps(completed,allow_nan=False),'utf8')
        tmp.replace(SETTLED)

async def watch():
    while True:
        try:
            await asyncio.to_thread(refresh,datetime.now(IST).date().isoformat())
        except Exception as exc:
            logging.warning('Listing refresh failed (%s)',type(exc).__name__)
        await asyncio.sleep(3600)

def build():
    from backend.model import dataset,torch,MODELS,vector,np,prepare,Predictor,output,blends
    tr,v,t=dataset()
    rows=tr+v+t
    pack=torch.load(MODELS/'ensemble.pt',map_location='cpu',weights_only=True)['closed']
    raw=np.stack([vector(r,tr) for r in rows])
    x,_=prepare(raw,'closed',pack)
    models=[]
    for st in pack['Fusion'][0]:
        model=Predictor(True);model.load_state_dict(st);models.append(model.eval())
    with torch.no_grad():neural=output(models,x)[:,0].numpy()
    weights,trees=blends()[0]
    pred=np.stack([neural]+[m.predict(np.nan_to_num(raw,nan=-20.)) for m in trees],1)@weights
    saved=json.loads((METRICS/'blend.json').read_text())['Closing']['forecast']
    assert np.allclose(pred[-100:],saved,atol=.001)
    assert len(set(r['id'] for r in rows))==827
    data=[[r['listing_date'],r['company'],round(float(r['listing_gain_pct']),2),round(float(p),2),r['split']] for r,p in zip(rows,pred)]

    REPLAY.write_text(json.dumps(sorted(data),allow_nan=False),'utf8')

if __name__=='__main__':build()
