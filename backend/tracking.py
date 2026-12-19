"""Optional, bounded, metadata-only MLflow logging over the private Docker network."""
import logging, os, queue, threading, time

URL=os.getenv('IPO_MLFLOW_URL','').rstrip('/')
events=queue.Queue(maxsize=256)
_guard=threading.Lock()
_worker=None

def observe(operation,provider,status,elapsed,slot=0,attempt=1):
    if not URL:return
    global _worker
    try:
        with _guard:
            if not _worker or not _worker.is_alive():
                _worker=threading.Thread(target=_send,daemon=True,name='mlflow')
                _worker.start()
        events.put_nowait((operation,provider,status,elapsed,slot,attempt,int(time.time()*1000)))
    except (queue.Full,RuntimeError):
        logging.warning('MLflow queue unavailable')

def _send():
    import httpx
    name='IPO Intelligence'
    experiment=None
    with httpx.Client(base_url=URL+'/api/2.0/mlflow/',timeout=4,trust_env=False) as client:
        def post(path,**body):
            return client.post(path,json=body).raise_for_status().json()
        while True:
            op,provider,status,elapsed,slot,attempt,end=events.get()
            try:
                if experiment is None:
                    r=client.get('experiments/get-by-name',params={'experiment_name':name})
                    if r.status_code==404:
                        experiment=post('experiments/create',name=name)['experiment_id']
                    else:experiment=r.raise_for_status().json()['experiment']['experiment_id']
                start=end-round(elapsed*1000)
                tags=dict(operation=op,provider=provider,outcome=status,slot=str(slot or 'none'),
                          environment=os.getenv('IPO_MLFLOW_ENV','production'))
                run=post('runs/create',experiment_id=experiment,start_time=start,
                         run_name=f'{op} / {provider} / {status}',
                         tags=[dict(key=k,value=v) for k,v in tags.items()])['run']['info']['run_id']
                ok=status in ('ok','cache','local','fallback')
                metrics=dict(latency_ms=round(elapsed*1000,2),attempt=attempt,
                             error=int(not ok),cache_hit=int(status=='cache'),fallback=int(status=='fallback'))
                post('runs/log-batch',run_id=run,metrics=[dict(key=k,value=v,timestamp=end,step=0) for k,v in metrics.items()])
                post('runs/update',run_id=run,status='FINISHED' if ok else 'FAILED',end_time=end)
            except Exception as exc:
                logging.warning('MLflow event skipped (%s)',type(exc).__name__)
                experiment=None
            finally:events.task_done()
