"""One evidence-backed research note for the dashboard and the downloadable PDF."""
import re
from datetime import datetime
from backend.live import IST

def financials(doc,rows):
    annual={}
    for key,label in [('revenue from operations','Sales'),('total equity','Equity'),('finance costs','Finance costs')]:
        row=rows.get(key)
        if not row:continue
        page=row['page']
        text=' '.join(doc[page-1].split())
        start=text.find(row['excerpt'])
        if start<0:continue
        prefix=text[:start]
        header=prefix[prefix.lower().rfind('particulars'):] if 'particulars' in prefix.lower() else prefix
        dates=re.findall(r'(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2}),?\s+(20\d\d)',header,re.I)
        unit=re.search(r'(?:INR|Rs\.?|₹|in)\s*(million|crore|lakh|thousand)s?\b',prefix,re.I)
        seq=re.match(r'(?:\s+[\d,]+\.\d+)+',text[start+len(key):])
        values=[float(v.replace(',','')) for v in seq[0].split()] if seq else []
        if len(values)==len(dates) and unit and len(values)>=3 and not text[start+len(key)+len(seq[0]):].lstrip().startswith('%'):
            scale={'crore':1,'million':.1,'lakh':.01,'thousand':.0001}[unit[1].lower()]
            pairs=[(int(year),v*scale) for (month,day,year),v in zip(dates,values) if month.lower()=='march' and day=='31']
            if len(pairs)==3 and pairs[0][0]==pairs[1][0]+1==pairs[2][0]+2 and (label=='Equity' or re.search(r'year|fiscal',header,re.I)):
                annual[label]=(pairs,page)
                yield label+' in INR crore',' / '.join(f'FY{year} {v:,.2f}' for year,v in pairs),[page]
                continue
        yield label+' · as printed',row['excerpt']+' (first three amounts, periods and units unverified).',[page]
    if 'Sales' in annual:
        sales,page=annual['Sales']
        if sales[-1][1]>0:
            yield 'Sales CAGR',f'{100*((sales[0][1]/sales[-1][1])**.5-1):.1f}% over the two annual intervals.',[page]
        costs=annual.get('Finance costs')
        if costs and costs[0][0][0]==sales[0][0] and costs[1]==page and sales[0][1]:
            yield 'Finance cost share',f'{100*costs[0][0][1]/sales[0][1]:.1f}% of FY{sales[0][0]} sales.',[page]

def note(r,p,facts,report,doc):
    parts=[]
    def add(title,body,pages=()):
        parts.append(dict(title=title,body=body,pages=list(dict.fromkeys(pages))))
    add('IPO Intelligence AI',r['company']+' / '+datetime.now(IST).strftime('%Y-%m-%d %H:%M IST'))
    a=p.get(p.get('default'))
    if a:
        stage={'daily':f"Day {p.get('day')} through {p.get('as_of')}",'open':'demand excluded','closed':'closing snapshot'}[p['mode']]
        add('Listing estimate',f"{p['default']} forecast {a['gain']:+.2f}% | INR {a['price']:,.2f} per share on a reference price of INR {float(r['issue_price_inr']):,.2f}. {stage.capitalize()}.")
        if 'positive' in p:
            direction='gain' if p['positive'] else 'flat or loss'
            parts[-1]['body']+=' Direction estimate - '+direction+'.'
            if p['positive']!=(a['gain']>0):parts[-1]['body']+=' The directional classifier and the price estimate disagree.'
    else:add('Listing estimate','Forecast unavailable for the supplied inputs.')
    day=p.get('day')
    demand=r['days'][day-1] if day else r
    def fmt(x):return f'{float(x):,.2f}x' if x not in ('',None) else 'unavailable'
    body=', '.join(k+' '+fmt(demand.get(k.lower() if day else ('total_subscription_x' if k=='total' else k.lower()+'_x'))) for k in ['QIB','NII','retail','total'])
    source=demand['url'].split('/')[2] if day else r.get('subscription_as_of_ist') or 'offer record'
    add('Investor demand',f"{body}. Issue size INR {r.get('issue_size_crore_inr') or 'unavailable'} crore. Lot size {r.get('lot_size') or 'unavailable'}. Source - {source}.")
    values={k:v['gain'] for k,v in p.items() if isinstance(v,dict) and 'gain' in v}
    values.update(p.get('components',{}))
    if values:add('Model comparison',' / '.join(f'{k} {v:+.2f}%' for k,v in values.items()))
    for item in financials(doc,facts.get('rows',{})):add(*item)
    topics=[]
    for title,section in [('Business','Business'),('Use of funds','Offer structure'),('Valuation','Valuation'),('Material risks','Business risks'),('Governance','Governance')]:
        ev=next((s['evidence'] for s in report if s['title']==section),[])
        if not ev:continue
        d=next((x for x in ev if not x.get('structured') and len(x['text'])>120),ev[0])
        excerpt=' '.join(d['text'].split())
        if len(excerpt)>370:excerpt=excerpt[:370].rsplit(' ',1)[0]+'...'
        add(title,'Excerpt - '+excerpt,[d['page']])
        if title=='Material risks':
            for term in ['litigation','competition','liquidity','indebtedness','dependence','regulatory','concentration']:
                hit=next((x for x in ev if term in x['text'].lower()),None)
                if hit:topics.append(f"{term} (PDF p. {hit['page']})")
    if topics:add('Risk topics for review',', '.join(topics))
    if p.get('drivers'):
        add('Prediction drivers','Fusion integrated gradients against the standardized reference. '+', '.join(f"{k.replace('_',' ')} {v:+.2f} pp" for k,v in p['drivers'].items())+'. These are model sensitivities.')
    elif day:add('Prediction inputs','The recurrent model uses cumulative bids and changes through the last completed day, offer terms, market history and available filing features.')
    add('Research limitations','Check extracted financial periods and units against the original filing. Estimates depend on the reference price and bidding snapshot. Historical performance does not guarantee future returns. For research only. '+(r.get('notice') or r.get('review_note') or ''))
    return parts

def pdf(parts):
    import pymupdf as fitz
    with fitz.open() as doc:
        y=900
        for item in parts:
            title=item['title']
            body=item['body']+''.join(f' [PDF p. {n}]' for n in item['pages'])
            body=body.translate(str.maketrans({'\u201c':'"','\u201d':'"','\u2018':"'",'\u2014':'-','\u2026':'...'}))
            body=body.replace('₹','INR ').replace('’',"'").replace('–','-').replace('●','...').encode('latin1','replace').decode('latin1')
            lines=[]
            for word in body.split():
                while fitz.get_text_length(word,fontsize=10)>439:
                    lines.append(word[:42]);word=word[42:]
                if lines and fitz.get_text_length(lines[-1]+' '+word,fontsize=10)<=439:lines[-1]+=' '+word
                else:lines.append(word)
            if y+22+12*len(lines)>796:
                page=doc.new_page(width=595,height=842);y=62
            page.insert_text((78,y),title.replace('·','-'),fontname='hebo',fontsize=14)
            y+=20
            for line in lines:
                page.insert_text((78,y),line,fontsize=10);y+=12
            y+=19
        return doc.tobytes(deflate=True)
