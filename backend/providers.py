"""Free-tier credential groups. No raw SDK errors or prompts in application logs."""
from backend.paths import ROOT, CACHE
import os, time, json, threading, hashlib, sqlite3
from pathlib import Path
from dotenv import dotenv_values
os.environ.update(LANGCHAIN_TRACING_V2='false',LANGSMITH_TRACING='false',DEEPEVAL_TELEMETRY_OPT_OUT='YES')
env={}
for source in (ROOT.parent/'Project-AI/.env',ROOT/'.env',os.getenv('IPO_ENV')):
    if source and Path(source).is_file():env.update(dotenv_values(source,interpolate=False))
def keys(p):
    value=os.getenv(p+'_API_KEYS') or env.get(p+'_API_KEYS','[]')
    try:return [k.strip() for k in json.loads(value) if k.strip()]
    except ValueError:return []
models={'GROQ':'openai/gpt-oss-120b','GOOGLE':'gemini-flash-lite-latest','OPENROUTER':'openrouter/free','NVIDIA':'nvidia/nemotron-3.5-rerank-8b'}
lock=threading.RLock()
state={p:dict(index=0,until=0,requests=0,status='untested') for p in models}
def failure(exc):
    """Classify SDK and HTTP failures without retaining messages or credentials."""
    from email.utils import parsedate_to_datetime
    code=None;delay=0
    for _ in range(5):
        response=getattr(exc,'response',None)
        headers=getattr(response,'headers',{}) or {}
        value=getattr(exc,'status_code',None) or getattr(response,'status_code',None) or getattr(exc,'code',None)
        if str(value).isdigit():code=int(value)
        retry=headers.get('retry-after') or headers.get('Retry-After')
        if retry:
            try:delay=max(delay,float(retry))
            except ValueError:
                try:delay=max(delay,parsedate_to_datetime(retry).timestamp()-time.time())
                except (TypeError,ValueError,OverflowError):pass
        exc=exc.__cause__ or exc.__context__
        if not exc:break
    return code,delay

def route(name,request,fn):
    if name in os.getenv('IPO_SKIP_PROVIDERS','').split(','):return None
    h=hashlib.sha256((name+str(request)).encode()).hexdigest()
    s=state[name]
    with sqlite3.connect(CACHE/'cache.db') as db:
        db.execute('create table if not exists cache(k text primary key,v text)')
        hit=db.execute('select v from cache where k=?',(h,)).fetchone()
        if hit:
            with lock:s['hits']=s.get('hits',0)+1
            return json.loads(hit[0])
        ks=list(dict.fromkeys(keys(name)))
        if not ks or os.getenv('IPO_OFFLINE')=='1':return None
        tried=set()
        while len(tried)<len(ks):
            with lock:
                # Only anonymous slot counters are visible on the health endpoint.
                if len(s.get('slots',[]))!=len(ks):
                    s['slots']=[dict(requests=0,until=0,status='untested',errors=0) for _ in ks]
                now=time.time()
                for offset in range(len(ks)):
                    i=(s['index']+offset)%len(ks)
                    slot=s['slots'][i]
                    if i not in tried and slot['until']<=now:break
                else:break
                tried.add(i)
                s['index']=(i+1)%len(ks)
                s['requests']+=1
                slot['requests']+=1
            try:
                answer=fn(ks[i])
                if not answer or (isinstance(answer,str) and not answer.strip()):raise ValueError()
            except Exception as exc:
                code,delay=failure(exc)
                with lock:
                    slot['errors']=min(8,slot['errors']+1)
                    cooldown=300 if code in (401,403,429) else 2**slot['errors']
                    slot['until']=time.time()+max(delay,cooldown)
                    s['status']=slot['status']=str(code) if code else type(exc).__name__
                    s['until']=min(t['until'] for t in s['slots'])
                continue
            with lock:
                slot.update(status='ok',until=0,errors=0)
                s.update(status='ok',until=0,errors=0)
            db.execute('insert or replace into cache values(?,?)',(h,json.dumps(answer)))
            return answer
    return None

def chat(prompt,exclude='',order=('GROQ','GOOGLE','OPENROUTER','NVIDIA')):
    if os.getenv('IPO_CHAT_FIRST') in order:
        first=os.environ['IPO_CHAT_FIRST']
        order=[first]+[k for k in order if k!=first]
    for p in order:
        if p==exclude:continue
        def invoke(k):
            opts=dict(model=model,api_key=k,temperature=0,max_retries=0,timeout=18)
            if p=='GROQ':
                from langchain_groq import ChatGroq
                llm=ChatGroq(**opts)
            elif p=='GOOGLE':
                from langchain_google_genai import ChatGoogleGenerativeAI
                llm=ChatGoogleGenerativeAI(**opts)
            else:
                from langchain_openai import ChatOpenAI
                if p=='NVIDIA':
                    opts.update(extra_body={'chat_template_kwargs':{'enable_thinking':False}},max_tokens=600)
                llm=ChatOpenAI(base_url='https://integrate.api.nvidia.com/v1' if p=='NVIDIA' else 'https://openrouter.ai/api/v1',**opts)
            return llm.invoke(prompt).text
        model=os.getenv(p+'_CHAT_MODEL','nvidia/nemotron-3.5-lightning-30b-a3b' if p=='NVIDIA' else models[p])
        v=route(p,['v2',model,prompt],invoke)
        if v:return v,p
    return None,'local'

def embed(texts):
    def invoke(k):
        from langchain_google_genai import GoogleGenerativeAIEmbeddings
        return GoogleGenerativeAIEmbeddings(model='gemini-embedding-2',google_api_key=k,request_options={'timeout':20}).embed_documents(texts)
    vectors=route('GOOGLE',['embedding2',texts],invoke)
    if vectors:return vectors
    def nvidia(key):
        import httpx
        model='nvidia/nemotron-3.5-embed-1b'
        vectors=[]
        with httpx.Client(timeout=20,headers={'Authorization':'Bearer '+key}) as client:
            for batch,kind in [(texts[:1],'query'),(texts[1:],'passage')]:
                if not batch:continue
                response=client.post('https://integrate.api.nvidia.com/v1/embeddings',
                    json=dict(model=model,input=batch,input_type=kind,encoding_format='float'))
                rows=response.raise_for_status().json()['data']
                if len(rows)!=len(batch):raise ValueError()
                vectors.extend(row['embedding'] for row in sorted(rows,key=lambda row:row['index']))
        return vectors
    return route('NVIDIA',['nemotron-3.5-embed-1b',texts],nvidia)
def rerank(q,texts):
    def invoke(k):
        import httpx
        m=models['NVIDIA']
        resp=httpx.post('https://ai.api.nvidia.com/v1/retrieval/'+m+'/reranking',
            headers={'Authorization':'Bearer '+k},timeout=25,
            json=dict(model=m,query={'text':q},passages=[{'text':t} for t in texts],truncate='END'))
        return [d['index'] for d in resp.raise_for_status().json()['rankings']]
    return route('NVIDIA',[models['NVIDIA'],q,texts],invoke)
if __name__=='__main__':
    print(chat('Return only the word ready.')[1])
    print(bool(embed(['IPO subscription'])),bool(rerank('IPO',['risk','IPO'])),state)
