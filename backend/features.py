from backend.paths import CACHE, DATA
import numpy as np, pandas as pd, re, json
from backend.ingestion import *
from functools import lru_cache

fields='issue_price_inr issue_size_crore_inr lot_size qib_x nii_x retail_x total_subscription_x'.split()
topics=['litigation','indebtedness','related party','cash flow','default','competition','supplier','customer','concentration','regulatory','promoter','working capital','dividend','borrowings','offer for sale','fresh issue']
@lru_cache
def market():
    return pd.read_csv(DATA/'processed/market_extended.csv',index_col=0).sort_index()
def financial_rows(p,amounts_only=False):
    rows={}
    pat=re.compile(r'(?im)^[ \t]*(revenue from operations|profit after tax|profit for the year|total income|total assets|total liabilities|total equity|total borrowings|total expenses|finance costs|other income|cash and cash equivalents|net worth|total debt|EBITDA|PAT|basic EPS|net cash from operating activities)\s+([\d,]+\.\d+)\s+([\d,]+\.\d+)\s+([\d,]+\.\d+)')
    for i,page in enumerate(p,1):
        for m in pat.finditer(page):
            if amounts_only and page[m.end():m.end()+5].lstrip().startswith('%'):continue
            key=m[1].lower()
            if key in rows:continue
            values=[float(t.replace(',','')) for t in m.groups()[1:]]
            if min(values)<=0:continue
            rows[key]=dict(page=i,values=values,excerpt=' '.join(m[0].split()))
    return rows
def document_features(r):
    cache=CACHE/(r['id']+'.json.gz')
    if not cache.exists():return {}
    f=CACHE/(r['id']+'.facts2')
    if f.exists() and f.stat().st_mtime>=cache.stat().st_mtime:return json.loads(f.read_text())
    p=pages(r)
    s=' '.join(p).lower()
    z={k:s.count(k)*100000/max(1,len(s)) for k in topics}
    for name,pattern in [('face_value',r'face value (?:of )?(?:rs\.?|₹|inr)\s*(\d+(?:\.\d+)?)'),('fresh_shares',r'fresh issue of (?:up to )?([\d,]+) equity shares'),('ofs_shares',r'offer for sale of (?:up to )?([\d,]+) equity shares')]:
        for i,t in enumerate(p[:12]):
            m=re.search(pattern,' '.join(t.lower().split()))
            if m and m[1].replace(',','').isdigit():
                z[name]=float(m[1].replace(',',''));z[name+'_page']=i+1;break
    if z.get('fresh_shares',0)+z.get('ofs_shares',0)>0 and all(k in z for k in ['fresh_shares','ofs_shares']):
        z['fresh_pct']=100*z['fresh_shares']/(z['fresh_shares']+z['ofs_shares'])
    z.update(page_count=len(p),weak_pages=sum(len(t)<60 for t in p),rows=financial_rows(p))
    for key,metric in [('income_spread','total income'),('asset_spread','total assets'),('revenue_spread','revenue from operations')]:
        if metric in z['rows']:
            nums=z['rows'][metric]['values']
            z[key]=(max(nums)-min(nums))/np.mean(nums)
    f.write_text(json.dumps(z))
    return z

doc_keys=['face_value','fresh_pct','page_count']+topics[:-3]+['income_spread','asset_spread','revenue_spread']
names=fields+['QIB vs retail','NII vs retail','offer ticket','recent 5','recent 20','sector history','NIFTY 5d','NIFTY 20d','VIX','market volatility','year']+doc_keys
def cutoff(r):
    return (r.get('application_date') or r.get('subscription_close_date') or r.get('scheduled_close_rhp') or r.get('subscription_as_of_ist',''))[:10]
def vector(r,history):
    cut=cutoff(r)
    if not cut:raise ValueError('No dated offer')
    m=market()
    x=m.loc[m.index<cut].tail(21)
    if len(x)<21:raise ValueError('Insufficient market history')
    a=np.array([float(r.get(k) or np.nan) for k in fields])
    a=np.log1p(a)
    past=sorted([h for h in history if h['listing_date']<cut and not h.get('review_note')],key=lambda h:h['listing_date'])
    peers=[h for h in past if h['sector']==r.get('sector')]
    hist=[np.median([float(h['listing_gain_pct']) for h in group]) if group else np.nan for group in [past[-5:],past[-20:],peers[-10:]]]
    prices=x.nifty
    mc=[prices.iloc[-1]/prices.iloc[-w-1]-1 for w in (5,20)]+[x.INDIAVIX.iloc[-1],prices.pct_change(fill_method=None).std(),int(cut[:4])]
    doc=document_features(r)
    if r.get('fresh_pct') is not None:doc['fresh_pct']=r['fresh_pct']
    return np.array([*a,a[3]-a[5],a[4]-a[5],a[0]+a[2],*hist,*mc,*[np.log1p(doc.get(k,np.nan)) for k in doc_keys]],dtype='float32')
def dataset():
    rows=records()
    return [[r for r in rows if r['split']==s] for s in ('train','validation','test')]
