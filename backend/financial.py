"""Column-based arithmetic on cited filing rows. No fiscal period assumptions."""
import re
from statistics import mean

def calculate(operation, amounts):
    def measure(row):
        x,y,z=row
        if operation=='growth':return 100*(x-z)/z
        if operation=='ratio':return x/y
        if operation=='range':return (max(row)-min(row))/mean(row)
        if operation=='curvature':return (x-2*y+z)/z
        raise ValueError(operation)
    parts=list(map(measure,amounts))
    result=parts[0]
    if len(parts)==2:
        result=result/parts[1] if operation=='ratio' else result-parts[1]
    return parts,result

def operation(q):
    q=q.lower().replace('1st','first').replace('2nd','second').replace('3rd','third')
    q=re.sub(r'\b(?:columns?|col\.?)\s*','',q)
    q=re.sub(r'\b(?:one|first)\b','1',q)
    q=re.sub(r'\b(?:two|second)\b','2',q)
    q=re.sub(r'\b(?:three|third)\b','3',q)
    if re.search(r'\b(?:fy\d*|20\d\d|annualized|why|forecast|previous topic|listing|instead|reverse)\b|2(?: row)? minus (?:the )?1',q):return
    if re.search(r'\b(?:cagr|annual|fiscal year|quarter|outlook|predict|median|excluding|adjusted|who|explain)\b',q):return
    if 'range' in q and re.search(r'\b(?:mean|average)\b',q) and '3' in q:return 'range'
    if 'normalized by 3' in q and '2 to 1' in q and '3 to 2' in q and 'less' in q:return 'curvature'
    if re.search(r'\bratio\b',q) and re.search(r'\b1\s*(?:to|over|/|:)\s*2\b',q):return 'ratio'
    if re.search(r'relative change|percent(?:age)? change|growth|% change',q) and '3 to 1' in q:return 'growth'

def financial_answer(rows,q,lookup):
    op=operation(q)
    if not op or not 1<=len(rows)<=2:return
    tables=[lookup(r) for r in rows]
    if any(not t for t in tables):return
    names={r['company'].lower():i for i,r in enumerate(rows)}
    if len(names)!=len(rows):return
    keys={k for t in tables for k in t}
    aliases={'sales':'revenue from operations','turnover':'revenue from operations','pbt':'profit before tax','pat':'profit after tax'}
    terms=sorted(keys|names.keys()|aliases.keys(),key=len,reverse=True)
    pattern=r'(?<!\w)(?:'+'|'.join(map(re.escape,terms))+r')(?!\w)'
    owner=0 if len(rows)==1 else None
    evidence=[];amounts=[]
    for m in re.finditer(pattern,q.lower()):
        key=m[0]
        if key in names:
            owner=names[key]
            continue
        if key not in keys:key=aliases.get(key,key)
        if owner is None or key not in tables[owner]:return
        d=tables[owner][key]
        values=re.findall(r'\d[\d,]*(?:\.\d+)?',d['text'])
        if len(values)!=3:return
        evidence.append(d.copy())
        amounts.append([float(v.replace(',','')) for v in values])
    if len(evidence) not in (1,2) or len({d['id'] for d in evidence})!=len(evidence):return
    if len(evidence)==1 and re.search(r'\b(compare|both|minus|spread|versus|vs|difference|each|and|other row|divide|second row)\b',q,re.I):return
    if len(evidence)==2:
        if op=='ratio' and not re.search('divided by|divide .* by|ratio of ratios',q,re.I):return
        if op!='ratio' and not re.search('minus|spread|difference',q,re.I):return
    if len(rows)>1 and len({d['company'] for d in evidence})!=2:return
    if re.search(r'\b(?:page|p\.)\s*\d+',q,re.I):return
    try:parts,result=calculate(op,amounts)
    except ZeroDivisionError:return
    unit=' percentage points' if op=='growth' and len(parts)==2 else '%' if op=='growth' else ''
    measure,formula={
        'growth':('relative change from column three to one','100 × ({0} − {2}) / {2}'),
        'ratio':('ratio of column one to column two','{0} / {1}'),
        'range':('range divided by the mean','(max({0}, {1}, {2}) − min({0}, {1}, {2})) / mean({0}, {1}, {2})'),
        'curvature':('difference between consecutive changes normalized by column three','(({0} − {1}) − ({1} − {2})) / {2}')
    }[op]
    label='Result' if len(parts)==1 else 'First ratio divided by second' if op=='ratio' else 'First minus second'
    lines=[f'{label} = {result:+.6f}{unit} '+(' [1] [2]' if len(parts)==2 else '[1]')]
    if op=='growth' and len(parts)==2:
        lines.append(('Both changes are equal.' if result==0 else f'Row {1 if result>0 else 2} has the larger relative change.')+' [1] [2]')
    for i,(d,v) in enumerate(zip(evidence,parts),1):
        raw=d['text']
        metric=re.split(r'\s+\d',raw,1)[0]
        numbers=re.findall(r'\d[\d,]*(?:\.\d+)?',raw)
        expression=formula.format(*(n.replace(',','') for n in numbers))
        value=f"{v:.6f}"+('%' if op=='growth' else '')
        d['excerpt']=raw
        d['text']=(f"{d['company']} reports {metric} in printed order as "+', '.join(f"column {n} = {x}" for n,x in enumerate(numbers,1))
                   +f". Calculator working for the {measure} is {expression} = {value}.")
        lines.append(f"{d['company']} · {metric} (p. {d['page']}) [{i}]\nThe {measure} is {expression} = {value}.")
    return dict(answer='\n'.join(lines),provider='RHP calculator',evidence=evidence)
