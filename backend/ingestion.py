"""Page-preserving local document store. Only derived text is cached."""
from pathlib import Path
import csv, gzip, json, hashlib, os, re, shutil
from concurrent.futures import ProcessPoolExecutor

from backend.paths import DATA, CACHE

def records():
    rows=[]
    for split in ['train','validation','test']:
        file=DATA/'processed/train_enriched.csv' if split=='train' else DATA/split/'ipo_listing_details.csv'
        for r in csv.DictReader(file.open(encoding='utf-8-sig')):
            r.update(split=split,path=str(DATA/split/r['rhp_file']))
            r['id']=hashlib.sha256((r['company']+r['listing_date']).encode()).hexdigest()[:16]
            rows.append(r)
    return rows

def read(path):
    import pymupdf
    with pymupdf.open(path) as doc:
        if not doc.is_pdf or doc.needs_pass or not 0<len(doc)<=2000: raise ValueError('Unsupported PDF')
        pages=[]
        for page in doc:
            try:
                text=page.get_text()
                if len(text.strip())<60 and shutil.which('tesseract'):
                    text=page.get_text(textpage=page.get_textpage_ocr(full=True))
                pages.append(text.replace('\x00','').strip())
            except Exception: pages.append('')
        return pages

def pages(r):
    file=CACHE/(r['id']+'.json.gz')
    if file.exists() and file.stat().st_mtime>=Path(r['path']).stat().st_mtime:
        with gzip.open(file,'rt',encoding='utf8') as f:return json.load(f)
    data=read(r['path'])
    tmp=file.with_suffix(f'.{os.getpid()}.tmp')
    with gzip.open(tmp,'wt',compresslevel=1,encoding='utf8') as f:json.dump(data,f,ensure_ascii=False)
    tmp.replace(file)
    return data

def process(r):
    try:
        p=pages(r)
        return r['id'],len(p),sum(len(t)<60 for t in p)
    except Exception as e:return r['id'],0,type(e).__name__

if __name__=='__main__':
    import sys
    rows=records()
    rows=rows[377:]+rows[:377]
    with ProcessPoolExecutor(3) as pool:
        for i,x in enumerate(pool.map(process,rows[:int(sys.argv[1]) if len(sys.argv)>1 else None])):
            if i%10==0 or not x[1]:print(i,x,flush=True)
