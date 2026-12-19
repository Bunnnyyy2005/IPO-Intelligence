from backend.paths import DATA
import pandas as pd,zipfile,re,json
p=DATA/'raw'
out=DATA/'processed'
out.mkdir(exist_ok=True)
d=pd.read_csv(DATA/'train/ipo_listing_details.csv')
z=zipfile.ZipFile(p/'10.zip')
a=pd.read_csv(z.open(z.namelist()[0])).iloc[:,1:9]
cols=['qib_x','nii_x','retail_x','total_subscription_x']
a.columns=['date','name','size',*cols,'price']
a.date=pd.to_datetime(a.date,format='%d %b %Y').dt.strftime('%Y-%m-%d')
def norm(s):return re.sub('[^a-z0-9]','',s.lower().replace('limited','ltd'))
u=pd.read_csv(p/'1.zip').iloc[:,:8]
u.columns=['date','name','size','price',*cols]
d['scheduled_close_rhp']=None
d['subscription_source_status']='original_timestamped'
audit=[]
for i,r in d[d.total_subscription_x.isna()].iterrows():
 f=p/'covers'/f'{i}.txt'
 text=' '.join(f.read_text('utf8').upper().split()) if f.exists() else ''
 dates=[]
 for hit in re.finditer(r'\bCLOS(?:ES|ING DATE)\b[^0-9]{0,65}?(?:\b[A-Z]{3,9}\s+\d{1,2}(?:ST|TH|ND|RD)?|\d{1,2}\s*(?:ST|TH|ND|RD)?\s+[A-Z]{3,9})[ ,]+20\d\d',text):
  x=re.search(r'([A-Z]{3,9}\s+\d{1,2}(?:ST|TH|ND|RD)?|\d{1,2}\s*(?:ST|TH|ND|RD)?\s+[A-Z]{3,9})[ ,]+20\d\d$',hit[0])[0]
  dt=pd.to_datetime(re.sub(r'(?<=\d)\s*(ST|TH|ND|RD)\b','',x),errors='coerce')
  if 'QIB' in hit[0] and 'NON' not in hit[0]:continue
  if pd.notna(dt) and 1<=(pd.Timestamp(r.listing_date)-dt).days<60 and (pd.isna(r.application_date) or dt>pd.Timestamp(r.application_date)):
   dates.append((dt.strftime('%Y-%m-%d'),hit[0]))
 # Manually reviewed cover layouts including paired dates and separate QIB windows.
 reviewed={44:'2006-09-07',117:'2007-10-04',137:'2008-02-21',164:'2009-09-18',200:'2011-01-12',204:'2011-03-11',210:'2011-04-29',222:'2011-08-18',224:'2011-08-26',225:'2011-05-03',238:'2012-04-26',239:'2012-07-04',243:'2012-12-14',286:'2016-08-23'}
 if i in reviewed:
  day=pd.Timestamp(reviewed[i])
  assert pd.Timestamp(r.application_date)<day<pd.Timestamp(r.listing_date)
  token=day.strftime('%B %d, %Y').upper()
  loc=text.replace('. ', ', ').find(token)
  if loc<0:loc=text.find(day.strftime('%B %d').upper())
  assert loc>=0,(i,token)
  dates=[(reviewed[i],text[max(loc-110,0):loc+45])]
 if dates:d.loc[i,'scheduled_close_rhp']=max(dates)[0]
 candidates=[]
 for src,frame in [(10,a),(1,u)]:
  m=frame[(frame.date==r.listing_date)&(frame.price==r.issue_price_inr)&(frame.total_subscription_x>0)]
  if len(m)!=1:continue
  b=m.iloc[0]
  agree=sum(abs(b[k]-r[k])<.011 for k in cols)
  match=norm(r.company)[:6]==norm(b['name'])[:6]
  conflict=any(abs(b[k]-r[k])>.011 for k in cols)
  candidates.append((src,b,conflict,match or agree>=2))
 ok=[(src,b) for src,b,conf,identity in candidates if identity and not conf]
 changes=[]
 if ok:
  src,b=ok[0]
  for k in cols:
   if pd.isna(r[k]) and b[k]>0 and all(abs(bb[k]-b[k])<.011 for _,bb in ok):
    d.loc[i,k]=b[k];changes.append(k)
 d.loc[i,'subscription_source_status']=('two_archives' if len(ok)==2 else 'one_archive') if changes else 'unresolved'
 audit.append(dict(company=r.company,listing_date=r.listing_date,filled=','.join(changes),source_ids=','.join(str(s) for s,b in ok),scheduled_close_rhp=d.loc[i,'scheduled_close_rhp'],cover_excerpt=max(dates)[1] if dates else '',rhp=r.rhp_file,candidates=json.dumps([dict(source=s,name=b['name'],conflict=bool(c),identity=bool(v),**{k:float(b[k]) if pd.notna(b[k]) else None for k in cols}) for s,b,c,v in candidates])))
d['review_note']=''
d.loc[[355,361],'review_note']='2007 RHP versus 2019 listing date. Exclude pending verification.'
d.loc[225,'review_note']='Long gap between bidding and listing. Verify timing.'
d.loc[320,'review_note']='Draft prospectus on cover. Verify final filing.'
d.to_csv(out/'train_enriched.csv',index=False)
pd.DataFrame(audit).to_csv(out/'subscription_audit.csv',index=False)
(out/'subscription_sources.json').write_text(json.dumps({i:'https://www.kaggle.com/datasets/'+json.loads((p/'kg').read_bytes())[i]['ref'] for i in (10,1)},indent=2))
print(d[cols+['scheduled_close_rhp']].count(),d[cols].notna().all(axis=1).sum())
