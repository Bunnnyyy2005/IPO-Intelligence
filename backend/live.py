from backend.paths import FILINGS, CACHE
import re,json,time,httpx
from datetime import datetime,timedelta,timezone
IST=timezone(timedelta(hours=5,minutes=30))
url='https://www.nseindia.com/market-data/all-upcoming-issues-ipo'
def cached(company):
    import hashlib
    return FILINGS/(hashlib.sha256(company.encode()).hexdigest()[:16]+'.pdf')
def cover_terms(company,price,record=None):
    from backend.ingestion import pages
    if record is None:
        path=cached(company)
        if not path.exists():return {}
        record=dict(id=path.stem,path=path)
    if not price:return {}
    text=' '.join(' '.join(pages(record)[:2]).lower().split())
    text=re.sub(r'aggrega\s*ti\s*ng','aggregating',text).replace('tota l offe r','total offer').replace('fresh offer','fresh issue')
    match=re.search(r'(?:fresh issue.{0,75}?offer for sale.{0,15}?(?:(?:total )?(?:issue|offer) size|size eligibility)|offer for sale total offer size)',text)
    if not match:match=re.search(r'(?=fresh issue (?:up to )?(?:\[|\d))',text)
    if not match:return {}
    block=text[match.end():match.end()+640]
    block=re.sub(r'(?<=\d)(?:\(\d\)|[*^]+)(?= equity shares)','',block).replace('aggregating to','aggregating up to')
    # The cover reports fresh, OFS and total in that order. A component may
    # be a capped amount or a share count priced at the upper band.
    components=[]
    for m in re.finditer(r'(\d[\d,]*|\[[^\]]{0,5}\])\s+equity shares.{0,165}?aggregating (?:up to\s*)?[^\d\[]{0,6}(\d[\d,]*(?:\.\d+)?|\[[^\]]{0,5}\])\s*(million|lakhs?|crores?)',block):
        shares,amount,unit=m.groups()
        if not amount.startswith('['):
            val=float(amount.replace(',',''))*(.1 if unit=='million' else .01 if unit.startswith('lakh') else 1)
        elif not shares.startswith('['):val=int(shares.replace(',',''))*float(price)/1e7
        else:val=None
        components.append(val)
    if 'offer for sale not applicable' in block and len(components)>=2 and components[0]:fresh,ofs=0,components[0]
    elif components and components[0] and re.search(r'fresh issue .{0,220}?(millions?|lakhs?|crores?)\W{1,6}(?:not applicable|nil)',block):fresh,ofs=components[0],0
    elif len(components)>=3 and all(components[:2]):fresh,ofs=components[:2]
    else:return {}
    if components[2:3] and components[2] and abs(fresh+ofs-components[2])>.1:return {}
    return dict(indicative_size=round(fresh+ofs,4),fresh_pct=100*fresh/(fresh+ofs),fresh_crore=round(fresh,3),ofs_crore=round(ofs,3))
def filing(company):
    from bs4 import BeautifulSoup
    from urllib.parse import unquote
    import hashlib
    path=cached(company)
    if path.exists():return path
    def norm(t):return re.sub('[^a-z0-9]','',t.lower().replace('limited','ltd'))
    with httpx.Client(timeout=25) as client:
        html=client.get('https://www.sebi.gov.in/sebiweb/home/HomeAction.do?doListingAll=yes&sid=3&smid=11&ssid=15').raise_for_status()
        for a in BeautifulSoup(html.content,'html.parser').select('table a[href]'):
            link=a['href']
            if not link.startswith('https://www.sebi.gov.in/filings/public-issues/'):continue
            if norm(next(a.stripped_strings,''))!=norm(company)+'rhp':continue
            frame=BeautifulSoup(client.get(link).content,'html.parser').select_one('iframe[src*="file="]')
            if not frame:continue
            src=unquote(frame['src'].split('file=')[-1])
            if not src.startswith('https://www.sebi.gov.in/sebi_data/attachdocs/'):continue
            data=client.get(src,timeout=90).raise_for_status().content
            if data.startswith(b'%PDF') and len(data)<=80000000:
                path.write_bytes(data)
                return path
def live(force=False):
    f=CACHE/'live.json'
    saved=json.loads(f.read_text()) if f.exists() else dict(rows=[],timestamp=0,source=url)
    if time.time()-saved['timestamp']<(60 if force else 900) and all('symbol' in e for e in saved['rows']):return saved
    try:
        with httpx.Client(timeout=15,follow_redirects=True,headers={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36','Referer':url}) as s:
            s.get(url)
            entries=s.get('https://www.nseindia.com/api/ipo-current-issue').raise_for_status().json()
        today=datetime.now(IST).date().isoformat()
        rows={}
        for e in entries:
            if e.get('series')!='EQ' or e.get('status')!='Active':continue
            start,end=[datetime.strptime(e[k],'%d-%b-%Y').date().isoformat() for k in ('issueStartDate','issueEndDate')]
            if not start<=today<=end:continue
            band=e.get('issuePrice','')
            prices=re.findall(r'\d+(?:\.\d+)?',band.replace(',',''))
            value=float(prices[-1])*float(e.get('issueSize') or 0)/1e7 if prices else None
            row=rows.setdefault(e['symbol'],dict(symbol=e['symbol'],company=e['companyName'],band=band,application_date=start,subscription_close_date=end,indicative_size=value,subscription_as_of_ist=datetime.now(IST).strftime('%Y-%m-%d %H:%M')))
            if prices:row.update(cover_terms(row['company'],prices[-1]))
            if e.get('categorycons')=='Total' and e.get('noOfTotalMeantcons'):row['total_subscription_x']=round(float(e['noOfTotalMeantcons']),3)
        current=dict(rows=list(rows.values()),timestamp=time.time(),source=url)
        f.write_text(json.dumps(current))
        return current
    except Exception:return dict(saved,stale=True)
if __name__=='__main__':print(live())
