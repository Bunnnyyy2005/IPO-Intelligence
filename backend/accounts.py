"""Email subscriptions and anonymous browser isolation."""
import hashlib, os, secrets, time, ssl
import certifi
from contextvars import ContextVar
from collections import defaultdict, deque
from threading import Lock
import psycopg
from psycopg.rows import dict_row
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, EmailStr, Field
from dotenv import load_dotenv
from backend.paths import ROOT

load_dotenv(ROOT/'.env',interpolate=False)
url=os.getenv('DATABASE_URL','')
origin=os.getenv('PUBLIC_URL','').rstrip('/')
actor=ContextVar('owner',default='local')
router=APIRouter(prefix='/api/alerts')
lock=Lock()
buckets=defaultdict(deque)
schema="""
CREATE TABLE IF NOT EXISTS members (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, email text UNIQUE NOT NULL,
 token text UNIQUE, expires timestamptz, stop_token text UNIQUE,
 alerts boolean NOT NULL DEFAULT false, threshold real NOT NULL DEFAULT 20 CHECK(threshold>=20),
 attach boolean NOT NULL DEFAULT true, only_watched boolean NOT NULL DEFAULT false,
 watch text[] NOT NULL DEFAULT '{}');
CREATE TABLE IF NOT EXISTS forecasts (
 day date, symbol text, job text UNIQUE NOT NULL, gain double precision, snapshot jsonb NOT NULL,
 PRIMARY KEY(day,symbol));
CREATE TABLE IF NOT EXISTS deliveries (
 job text REFERENCES forecasts(job), member bigint REFERENCES members ON DELETE CASCADE,
 status text NOT NULL, updated timestamptz DEFAULT now(), PRIMARY KEY(job,member));
"""
def db():
    if not url:raise HTTPException(503,'Alerts are not configured')
    return psycopg.connect(url,connect_timeout=10,row_factory=dict_row,prepare_threshold=None,sslmode='verify-full',sslrootcert=ssl.get_default_verify_paths().cafile or certifi.where())

def init():
    if not url:return
    if not all(os.getenv(k) for k in ('SMTP_USER','SMTP_PASSWORD')):raise RuntimeError('Email settings required for alerts')
    if not origin.startswith('https://'):raise RuntimeError('PUBLIC_URL must use HTTPS')
    with db() as c:c.execute(schema)

def digest(value):return hashlib.sha256(value.encode()).hexdigest()
def token():return secrets.token_urlsafe(32)

def limited(key,n):
    now=time.monotonic()
    with lock:
        queue=buckets[key]
        while queue and queue[0]<now-900:queue.popleft()
        if len(queue)>=n:return True
        queue.append(now)
        if len(buckets)>2000:
            for old in list(buckets):
                if buckets[old][-1]<now-900:del buckets[old]
    return False

async def guard(req,call_next):
    # A random browser cookie isolates jobs, uploaded filings and chat without an account.
    secure=req.url.scheme=='https' or (bool(origin) and req.headers.get('host')==origin.split('//')[-1])
    name='__Host-ipo-visitor' if secure else 'ipo-visitor'
    key=req.cookies.get(name)
    fresh=not key or len(key)!=43
    if fresh:key=token()
    actor.set('visitor-'+digest(key))
    if req.method=='POST':
        if origin and req.headers.get('origin') not in (None,origin,str(req.base_url).rstrip('/')):
            return JSONResponse({'detail':'Invalid origin'},403)
        ip=req.headers.get('x-forwarded-for','').split(',')[-1].strip() or req.client.host
        path=req.url.path
        cap={'/api/alerts/subscribe':6,'/api/analyze':20,'/api/chat':60,'/api/scenario':40}.get(path)
        if cap and limited((ip,path),cap):return JSONResponse({'detail':'Try again later'},429)
    response=await call_next(req)
    if fresh and (req.url.path in ('/','/index.html','/api/analyze')):
        response.set_cookie(name,key,max_age=604800,secure=secure,httponly=True,samesite='lax')
    if req.cookies.get('__Host-ipo'):response.delete_cookie('__Host-ipo',secure=True,httponly=True)
    return response

class Address(BaseModel):
    email:EmailStr
class Link(BaseModel):
    code:str=Field(pattern=r'^[A-Za-z0-9_-]{43}$')

@router.post('/subscribe',status_code=202)
def subscribe(data:Address):
    import asyncio
    from backend.alerts import mail
    address=str(data.email).lower()
    if limited(('email',digest(address)),3):raise HTTPException(429,'Try again later')
    code=token()
    with db() as c:
        result=c.execute("""INSERT INTO members(email,token,expires)
            VALUES(%s,%s,now()+interval '30 minutes')
            ON CONFLICT(email) DO UPDATE SET token=excluded.token,expires=excluded.expires
            WHERE NOT members.alerts AND (members.expires IS NULL OR members.expires<now()+interval '29 minutes')""",
            (address,'subscribe-'+digest(code)))
    if result.rowcount:
        body=('Hello,\n\nPlease confirm that you want to receive IPO Intelligence alerts. '
              'We check open Mainboard IPOs at 3 PM IST and send the highest estimated listing gain above 20% with a PDF report.\n\n'
              'Confirm my subscription\n'+origin+'/#confirm='+code+
              '\n\nThis link expires in 30 minutes. If you did not request it, simply ignore this email. '
              'You can unsubscribe from any alert.\n\nIPO Intelligence')
        try:asyncio.run(mail(address,'Confirm your IPO alerts',body))
        except Exception:
            with db() as c:c.execute('UPDATE members SET token=NULL,expires=NULL WHERE token=%s',('subscribe-'+digest(code),))
            raise HTTPException(503,'Unable to send confirmation. Please try again later.')
    return {'ok':True}

@router.post('/confirm')
def confirm(link:Link):
    with db() as c:
        changed=c.execute("""UPDATE members SET alerts=true,threshold=20,attach=true,only_watched=false,
            token=NULL,expires=NULL,stop_token=NULL WHERE token=%s AND expires>now()""",('subscribe-'+digest(link.code),)).rowcount
    if not changed:raise HTTPException(400,'Invalid or expired confirmation')
    return {'ok':True}

@router.post('/stop')
def stop(link:Link):
    with db() as c:
        c.execute('UPDATE members SET alerts=false,stop_token=NULL,token=NULL,expires=NULL WHERE stop_token=%s',(link.code,))
    return {'ok':True}
