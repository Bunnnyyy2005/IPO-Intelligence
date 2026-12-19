"""Dated, cumulative demand snapshots. Never interpolate a missing bidding day."""
from backend.paths import DATA
import json,re,csv,time,datetime as dt
from pathlib import Path
from backend.ingestion import records
RAW=DATA/'raw/daywise'
FILE=DATA/'processed/subscriptions_daily.csv'
FIELDS=['qib','nii','retail','total']
def norm(s):
    return re.sub('[^a-z0-9]','',s.lower().replace('limited','').replace('ltd','').replace('corporation','corp').replace('company','co').replace('and',''))
def extract(d,r):
    closing=r.get('subscription_close_date') or r.get('scheduled_close_rhp')
    listing=r.get('listing_date')
    base=dt.date.fromisoformat(closing or listing)
    for table in d['tables']:
        if not table or 'Day 1' not in str(table):continue
        headers=[x.lower().strip().split(' ')[0] for x in table[0]]
        if not all(x in headers for x in FIELDS):continue
        out=[]
        for row in table[1:]:
            if not row:continue
            m=re.match(r'Day\s*(\d+)\s+(\d{1,2}[- ](?:\d+|[A-Za-z]+)(?:-\d{2,4})?)',row[0])
            if not m:continue
            day=int(m[1])
            try:
                date=m[2]
                if '-' in date:
                    date=dt.datetime.strptime(date,'%d-%m-%y' if len(date.split('-')[-1])==2 else '%d-%m-%Y').date()
                else:
                    date=dt.datetime.strptime(date[:2].strip()+' '+date.split()[1][:3]+' '+str(base.year),'%d %b %Y').date()
                    if date>base:date=date.replace(year=base.year-1)
                if not 0<=(base-date).days<=(12 if closing else 50):continue
                if listing and date.isoformat()>=listing:continue
                if r.get('application_date') and date.isoformat()<r['application_date']:continue
                item=dict(id=r['id'],company=r['company'],day=day,date=str(date),as_reported=row[0],url=d['url'])
                for k in FIELDS:
                    v=re.search(r'(\d+(?:\.\d+)?)\s*x',row[headers.index(k)],re.I)
                    item[k]=float(v[1]) if v else None
                if item['total'] is not None:out.append(item)
            except (ValueError,IndexError):continue
        out.sort(key=lambda x:x['day'])
        if out and [x['day'] for x in out]==list(range(1,len(out)+1)) and all(a['date']<b['date'] for a,b in zip(out,out[1:])):return out
    return []
def build():
    import collections
    allrows=[];fail=[]
    for r in records():
        selected=[]
        if r['company']=='Waterways Leisure Tourism Ltd.':
            # Dated QIB ex-anchor, NII, retail and total table from the broker.
            selected=extract(dict(url='https://anandrathi.com/blog/waterways-leisure-tourism-ipo-subscription-status',
                tables=[[['Date',*FIELDS],['Day 1 23-06-26','0x','0.04x','1.06x','0.20x'],
                         ['Day 2 24-06-26','0x','0.33x','2.49x','0.54x'],
                         ['Day 3 25-06-26','0.72x','1.23x','4.40x','1.53x']]]),r)
        for ext in ['.ji','.check']:
            f=RAW/(r['id']+ext)
            if not f.exists():continue
            d=json.loads(f.read_text())
            rows=extract(d,r)
            title=norm(d['title'].split('IPO')[0]);name=norm(r['company'])
            if not title or not (name[:5]==title[:5] or name.startswith(title) or title.startswith(name) or name in ['nationalstockexchangeofindia','sbifundsmanagement']):continue
            if len(rows)>len(selected):selected=rows
        if not selected:fail.append(r['company']);continue
        for item in selected:
            item.update(split=r['split'],closing_gap=None)
            if item['date']==r.get('subscription_close_date') and r.get('total_subscription_x'):
                item['closing_gap']=round(item['total']-float(r['total_subscription_x']),4)
            allrows.append(item)
    print(collections.Counter((x['split'],x['day']) for x in allrows),flush=True)
    if not allrows:return
    with FILE.open('w',newline='',encoding='utf8') as f:
        w=csv.DictWriter(f,fieldnames=list(allrows[0]));w.writeheader();w.writerows(allrows)
    print('missing holdout',[r['company'] for r in records()[-100:] if r['company'] in fail])
def lookup():
    triples={}
    if FILE.exists():
        with FILE.open(encoding='utf8') as f:
            for row in csv.DictReader(f):triples.setdefault(row['id'],[]).append(row)
    return triples

def fetch(url):
    import httpx
    from bs4 import BeautifulSoup,SoupStrainer
    if not re.fullmatch(r'https://(?:www\.ipoji\.com|ipochecker\.com)/ipo/[\w/-]+',url):raise ValueError('Unknown archive')
    res=httpx.get(url,timeout=10).raise_for_status()
    soup=BeautifulSoup(res.content,'html.parser',parse_only=SoupStrainer(['title','table']))
    tables=[[[c.get_text(' ',strip=True) for c in row.select('td,th')] for row in t.select('tr')] for t in soup.select('table')]
    return dict(url=url,title=soup.title.get_text(),tables=[t for t in tables if 'Day 1' in str(t)])

def completed(r,now):
    """Use published end-of-session tables only. Fail closed on identity or date mismatch."""
    if not re.fullmatch('[A-Z0-9&-]+',r.get('symbol','')):return []
    f=RAW/(r['symbol']+'.ji')
    saved=json.loads(f.read_text()) if f.exists() else {}
    slug=re.sub('[^a-z0-9]+','-',re.sub(r'\s+(limited|ltd\.?)$','',r['company'].lower())).strip('-')
    if not saved or time.time()-f.stat().st_mtime>900:
        try:
            d=fetch(saved.get('url','https://www.ipoji.com/ipo/'+slug+'-ipo'))
            if extract(d,r) and norm(d['title'].split('IPO')[0])==norm(r['company']):
                RAW.mkdir(parents=True,exist_ok=True)
                f.write_text(json.dumps(d));saved=d
        except Exception:pass
    if not saved or norm(saved['title'].split('IPO')[0])!=norm(r['company']):return []
    rows=extract(saved,r)
    if not rows or rows[0]['date']!=r['application_date']:return []
    valid=[]
    for row in rows[:3]:
        if row['date']>str(now.date()) or (row['date']==str(now.date()) and now.hour<18):break
        if not re.search(r'\b0?[5-9]:\d\d PM',row['as_reported'],re.I):break
        valid.append(row)
    return valid

if __name__=='__main__':
    import sys
    if '--fetch' in sys.argv:
        RAW.mkdir(exist_ok=True,parents=True)
        for uid,rows in lookup().items():
            url=rows[0]['url']
            if 'anandrathi.com' in url:continue
            f=RAW/(uid+('.ji' if 'ipoji.com' in url else '.check'))
            if not f.exists():
                time.sleep(.6)
                f.write_text(json.dumps(fetch(url)))
    if not list(RAW.glob('????????????????.ji')):raise SystemExit('Use --fetch to rebuild the raw cache first')
    build()
