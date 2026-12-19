from backend.paths import DATA
import pandas as pd, requests,json,concurrent.futures,time
raw=DATA/'raw'
out=DATA/'processed'
out.mkdir(exist_ok=True,parents=True)
raw.mkdir(exist_ok=True)
headers={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36'}
old=pd.read_csv(DATA/'market.csv',index_col='date')
def download(k):
 sym='^NSEI' if k=='nifty' else '^NSEBANK' if k=='NSEBANK' else '^'+k
 f=raw/(k+'_index.json')
 url='https://query1.finance.yahoo.com/v8/finance/chart/'+sym.replace('^','%5E')+'?period1=1072915200&period2=1797638400&interval=1d'
 if not f.exists():
  r=requests.get(url,headers=headers,timeout=50);r.raise_for_status();f.write_bytes(r.content)
 b=json.loads(f.read_bytes())['chart']['result'][0]
 d=pd.to_datetime(b['timestamp'],unit='s',utc=True).tz_convert('Asia/Kolkata').strftime('%Y-%m-%d')
 a=pd.Series(b['indicators']['quote'][0]['close'],index=d,name=k).dropna().round(4)
 a=a[~a.index.duplicated(keep='last')]
 diff=(old[k]-a).abs().dropna()
 print(k,a.index.min(),len(a),len(diff),(diff>.05).sum(),diff.median(),b['meta'].get('shortName'),flush=True)
 if len(diff)>100 and diff.median()<.05:return a,url
with concurrent.futures.ThreadPoolExecutor(3) as pool:
 tasks=[pool.submit(download,k) for k in old]
 data={};sources={}
 for t in tasks:
  try:
   a,url=t.result();data[a.name]=a;sources[a.name]=url
  except Exception as e:print(e)
new=pd.DataFrame(data).reindex(columns=old.columns).sort_index()
new.index.name='date'
new=new.loc[:old.index.max()]
new=new.where(new>0)
new=new.loc[(new.index<old.index.min())|new.index.isin(old.index)].dropna(how='all')
merged=old.combine_first(new).sort_index()[old.columns]
merged.to_csv(out/'market_extended.csv')
(out/'market_sources.json').write_text(json.dumps(sources,indent=2))

