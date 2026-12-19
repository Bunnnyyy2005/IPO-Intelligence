from backend.paths import DATA
import pandas as pd
from pypdf import PdfReader
d=pd.read_csv(DATA/'train/ipo_listing_details.csv')
for i,r in d[d.subscription_close_date.isna()].iterrows():
 f=DATA/'raw/covers'/f'{i}.txt'
 f.parent.mkdir(exist_ok=True,parents=True)
 if not f.exists():
  with PdfReader(DATA/'train'/r.rhp_file) as pdf:
   f.write_text(pdf.pages[0].extract_text(),encoding='utf8')

