"""Daily forecasts and private stdio MCP mail transport."""
import asyncio, base64, os, sys, ssl, smtplib, math, logging, time
from email.message import EmailMessage
from email.utils import make_msgid

def deliver(recipient:str,subject:str,body:str,attachment:str='')->str:
    """Send a single transactional message with an optional research report."""
    from email_validator import validate_email
    address=validate_email(recipient,check_deliverability=False).normalized
    msg=EmailMessage()
    msg['From']=os.environ['SMTP_USER']
    msg['To']=address
    msg['Subject']=subject
    msg['Message-ID']=make_msgid()
    msg.set_content(body)
    if attachment:
        content=base64.b64decode(attachment,validate=True)
        if not content.startswith(b'%PDF-') or len(content)>10000000:raise ValueError('Invalid PDF')
        msg.add_attachment(content,maintype='application',subtype='pdf',filename='IPO-report.pdf')
    with smtplib.SMTP_SSL('smtp.gmail.com',465,context=ssl.create_default_context(),timeout=25) as smtp:
        smtp.login(msg['From'],os.environ['SMTP_PASSWORD'].replace(' ',''))
        smtp.send_message(msg)
    return 'sent'

async def mail(recipient,subject,body,pdf=b''):
    from mcp.client.stdio import stdio_client,StdioServerParameters
    from mcp.client.session import ClientSession
    env={k:os.environ[k] for k in ('SMTP_USER','SMTP_PASSWORD')}
    server=StdioServerParameters(command=sys.executable,args=['-m','backend.alerts'],env=env)
    async with asyncio.timeout(60),stdio_client(server) as pipes,ClientSession(*pipes) as client:
        await client.initialize()
        reply=await client.call_tool('deliver',dict(recipient=recipient,subject=subject,body=body,attachment=base64.b64encode(pdf).decode()))
        if getattr(reply,'is_error',False) or getattr(reply,'isError',False) or not any(getattr(x,'text','')=='sent' for x in reply.content):
            raise RuntimeError('MCP delivery failed')

def eligible(user,symbol,gain):
    return (user['alerts'] and math.isfinite(gain) and gain>max(20,user['threshold'])
            and (not user['only_watched'] or symbol in user['watch']))

def notify(job,issue,pred,note):
    from backend import accounts as a
    from backend.report import pdf
    value=pred[pred['default']]
    gain=value['gain']
    if gain<=20:return
    with a.db() as c:
        users=c.execute('SELECT id FROM members WHERE alerts AND threshold<%s',(gain,)).fetchall()
    report=pdf(note)
    for row in users:
        uid=row['id']
        with a.db() as c:
            u=c.execute('SELECT * FROM members WHERE id=%s FOR UPDATE',(uid,)).fetchone()
            if not u or not eligible(u,issue['symbol'],gain):continue
            if not c.execute("INSERT INTO deliveries(job,member,status) VALUES(%s,%s,'pending') ON CONFLICT DO NOTHING",(job,uid)).rowcount:continue
            code=u['stop_token'] or a.token()
            c.execute('UPDATE members SET stop_token=%s WHERE id=%s',(code,uid))
        company=issue['company']
        subject=f"IPO Intelligence | {company} | Estimated listing gain {gain:.2f}%"
        body=(f"Hello,\n\nOur model estimates that {company} could list at INR {value['price']:,.2f} per share, "
              f"a gain of {gain:.2f}% over the upper price band of INR {float(issue['issue_price_inr']):,.2f}. "
              "This was the highest estimated gain among the open Mainboard IPOs we reviewed at 3 PM IST.\n\n"
              f"The attached report includes the evidence behind this provisional estimate. The NSE snapshot was taken at {issue['subscription_as_of_ist']} IST. "
              "The model uses completed bidding days when available and excludes intraday demand.\n\n"
              "This report is for educational purposes only. The actual listing price may be lower than the issue price. "
              "Please review market sentiment, the prospectus and the risks before investing.\n\n"
              f"Kind regards,\nIPO Intelligence\n{a.origin}/\n\nUnsubscribe from IPO alerts\n{a.origin}/#unsubscribe={code}")
        try:
            asyncio.run(mail(u['email'],subject,body,report if u['attach'] else b''))
            status='sent'
        except Exception:
            status='unconfirmed'
            logging.error('MCP delivery unconfirmed for job %s',job)
        with a.db() as c:c.execute('UPDATE deliveries SET status=%s,updated=now() WHERE job=%s AND member=%s',(status,job,uid))

def daily(now):
    import json,uuid
    from backend import accounts as a, main
    from backend.paths import JOBS
    from psycopg.types.json import Jsonb
    data=main.live(True)
    if data.get('stale') or abs(time.time()-data.get('timestamp',0))>120:raise RuntimeError('Stale exchange snapshot')
    day=now.date()
    failed=False
    for issue in data['rows']:
        if not issue['application_date']<=day.isoformat()<=issue['subscription_close_date']:continue
        symbol=issue['symbol']
        marker=JOBS/(str(day)+'-'+a.digest(symbol)+'.daily')
        if marker.exists():continue
        try:
            r=main.live_record(issue)
            job=uuid.uuid4().hex
            main.analyze(job,r,False,False,'scheduler')
            result=main.load(job,'scheduler')
            pred=result['prediction']
            gain=pred[pred['default']]['gain']
            if not math.isfinite(gain):raise ValueError('No finite prediction')
            snapshot=dict(issue=issue,prediction=pred)
            if a.url:
                with a.db() as c:
                    c.execute('INSERT INTO forecasts VALUES(%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING',
                                       (day,symbol,job,gain,Jsonb(snapshot))).rowcount
            marker.write_text(json.dumps(dict(snapshot,job=job)),encoding='utf8')
        except Exception as exc:
            logging.error('Forecast failed for %s (%s)',symbol,type(exc).__name__)
            failed=True
    if failed:raise RuntimeError('Incomplete forecasts')

    if a.url:
        # Rank the entire daily batch, including jobs saved before a retry.
        with a.db() as c:
            best=c.execute("""SELECT job FROM forecasts WHERE day=%s AND gain>20
                ORDER BY gain DESC,symbol LIMIT 1""",(day,)).fetchone()
        if best:
            result=main.load(best['job'],'scheduler')
            notify(best['job'],result['record'],result['prediction'],result['note'])

async def schedule():
    from backend.live import datetime,IST
    import asyncio
    done=None
    while True:
        now=datetime.now(IST)
        if now.hour==15 and now.minute<15 and done!=now.date():
            try:
                await asyncio.to_thread(daily,now)
                done=now.date()
            except Exception as exc:
                logging.error('Daily run incomplete (%s)',type(exc).__name__)
                await asyncio.sleep(90)
        await asyncio.sleep(min(15,60-now.second))

if __name__=='__main__':
    from mcp.server.mcpserver import MCPServer
    server=MCPServer('IPO transactional mail')
    server.tool()(deliver)
    server.run()
