"""Reproducible, machine-checked evidence tasks. No LLM is used to write the references."""
from backend.paths import DATA
from backend.ingestion import *
from itertools import combinations
def facts(r):
    pp=pages(r)
    keys=['revenue from operations','total income','total expenses','profit before tax','total assets','total liabilities','total equity','finance costs','other income','depreciation and amortisation expense','employee benefits expense','cash and cash equivalents']
    out={}
    pattern=re.compile(r'(?im)^\s*('+'|'.join(keys)+r')(?:\s*\([A-Z+]+\))?\s+([0-9][\d,]*(?:\.\d+)?)(?![\d,.%])\s+([0-9][\d,]*(?:\.\d+)?)(?![\d,.%])\s+([0-9][\d,]*(?:\.\d+)?)(?![\d,.%])')
    for page,text in enumerate(pp,1):
        for m in pattern.finditer(text):
            name=m[1].lower()
            nums=[float(t.replace(',','')) for t in m.groups()[1:]]
            if re.fullmatch(r'\d{1,2}',m[2]) and ('.' in m[3] or ',' in m[3]):continue
            if name not in out and max(nums)>5 and min(nums)>0 and len(set(nums))==3:
                out[name]=dict(company=r['company'],doc=r['id'],page=page,row=name,numbers=nums,excerpt=' '.join(m[0].split()))
    return list(out.values())
def make():
    cases=[];companies=[]
    for r in records()[-100:]:
        items=facts(r)
        if len(items)<2:raise ValueError(r['company'])
        companies.append(items)
    def describe(f):return f"{f['company']} (PDF p. {f['page']}, {f['row']})"
    for i,items in enumerate(companies):
        for j in [i%2,2+i%2]:
            a=items[j%len(items)];b=items[(j+1)%len(items)] if j<2 else companies[(i+1)%100][0]
            x,y,z=a['numbers'];u,v,w=b['numbers']
            task,expected=[
             ('Which row has the larger relative change from column three to one? Give the signed spread in percentage points, first row minus second.',100*(x/z-u/w)),
             ('Calculate the first row’s ratio of column one to two divided by the second row’s corresponding ratio.',x/y/(u/v)),
             ('For each issuer divide the range of its three observations by their mean. Compute the first issuer’s coefficient minus the second.',3*(max(x,y,z)-min(x,y,z))/(x+y+z)-3*(max(u,v,w)-min(u,v,w))/(u+v+w)),
             ('For each row compute the change from column two to one less the change from three to two, normalized by column three. Return the first result minus the second.',(x-2*y+z)/z-(u-2*v+w)/w)][j]
            q=f"Compare {describe(a)} with {describe(b)}. Use the first three amounts in printed order, without inferring fiscal periods. {task} Cite both rows."
            cases.append(dict(id=f'IPO-{len(cases)+1:03}',question=q,expected=round(expected,6),evidence=[a,b],partition='validation' if i<50 else 'test',kind=j,review='automated'))
    assert len(set(t['question'] for t in cases))==200
    (DATA/'gold.jsonl').write_text(''.join(json.dumps(t)+'\n' for t in cases))
    print('200 cases generated')
if __name__=='__main__':make()
