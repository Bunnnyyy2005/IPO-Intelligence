from backend.paths import DATA
import pandas as pd,json
raw=DATA/'raw'
out=DATA/'processed'
old=pd.read_csv(DATA/'market.csv',index_col='date')
sources=json.loads((out/'market_sources.json').read_text())
import zipfile
base=pd.read_csv(out/'market_extended.csv',index_col='date')
m=base.copy()
checks=[]
for k,name in zip(old.columns,['AUTO','INDIA CONSUMPTION','ENERGY','FMCG','INFRASTRUCTURE','IT','METAL','PHARMA','REALTY',None,'BANK','50']):
 if name is None:continue
 idx=0 if k=='nifty' else 5
 z=zipfile.ZipFile(raw/f'm{idx}.zip')
 file=z.namelist()[0] if idx==0 else next(f for f in z.namelist() if f.endswith('/'+name+'.csv'))
 b=pd.read_csv(z.open(file))
 b.index=pd.to_datetime(b.Date,format='%d %b %Y').dt.strftime('%Y-%m-%d')
 v=pd.to_numeric(b.Close,errors='coerce')
 v=v[(v>0)&(v.index>='2004-01-01')&(v.index<'2020-10-01')].sort_index()
 diff=(base[k]-v).abs().dropna()
 print(k,v.index.min(),len(diff),sum(diff>.05),diff.median())
 rel=(diff/base[k]).dropna()
 if len(diff)<100 or rel.quantile(.95)>.0001:raise ValueError(k)
 for date in rel[rel>.001].index:
  checks.append((date,k,base.at[date,k],v[date],rel[date]))
 m=m.reindex(m.index.union(v.index))
 m[k]=m[k].fillna(v)
 sources[k+'_supplement']='https://www.kaggle.com/datasets/'+json.loads((raw/'listn').read_bytes())[idx]['ref']
m.index.name='date'
m=m.sort_index()
if m.loc['2004-05-27','CNXIT']>10000:
 m.loc[:'2004-05-27','CNXIT']/=10
sources['CNXIT_rebase_before_20040528_divide_by_10']='https://www.niftyindices.com/docs/default-source/press-release-upload/ind_prs26052004.pdf'
assert m.CNXIT.pct_change(fill_method=None).abs().max()<.4
sources['spot_check']='https://nsearchives.nseindia.com/content/indices/ind_close_all_01012015.csv'
official=pd.read_csv(raw/'nse').set_index('Index Name')['Closing Index Value']
for k,n in zip(m.columns,['Auto','Consumption','Energy','FMCG','Infrastructure','IT','Metal','Pharma','Realty',None,'Bank','Nifty']):
 if n:assert abs(official['CNX '+n]-m.loc['2015-01-01',k])<.01
pd.DataFrame(checks,columns=['date','index','retained','alternate','relative_difference']).to_csv(out/'market_disagreements.csv',index=False)
print(m.pct_change(fill_method=None).abs().max())
assert old.equals(m.loc[old.index].where(old.notna()))
print(m.shape,m.loc[:'2020-09-30'].isna().sum())
m.to_csv(out/'market_extended.csv')
(out/'market_sources.json').write_text(json.dumps(sources,indent=2))
