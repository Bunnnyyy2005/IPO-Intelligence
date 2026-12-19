"""Paired demand-free and closing-snapshot models. Holdout never selects weights."""
from backend.paths import MODELS, METRICS
import torch
from torch import nn
from torch.nn import functional as F
from backend.features import *
torch.set_num_threads(2)
N=len(names)
class Predictor(nn.Module):
    def __init__(self,advanced):
        super().__init__()
        self.advanced=advanced
        if advanced:
            self.branches=nn.ModuleList(nn.Sequential(nn.Linear(2*n,24),nn.SiLU(),nn.Dropout(.12),nn.Linear(24,16)) for n in [3,7,8,19])
            self.attn=nn.MultiheadAttention(16,2,batch_first=True)
            self.gate=nn.Linear(16,1)
            self.res=nn.Sequential(nn.Linear(16,32),nn.SiLU(),nn.Dropout(.15),nn.Linear(32,16))
            self.wide=nn.Linear(20,4)
        else:
            self.ann=nn.Sequential(nn.Linear(2*N,48),nn.GELU(),nn.Dropout(.25),nn.Linear(48,16),nn.GELU())
        self.head=nn.Linear(16,4)
    def forward(self,x):
        if self.advanced:
            h=torch.stack([b(z) for b,z in zip(self.branches,x.split([6,14,16,38],dim=1))],1)
            h=h+self.attn(h,h,h,need_weights=False)[0]
            h=(h*self.gate(h).softmax(1)).sum(1)
            y=self.head(h+self.res(h))+self.wide(x[:,:20])
        else:y=self.head(self.ann(x))
        return torch.stack([y[:,0],y[:,1],y[:,0]-F.softplus(y[:,2]),y[:,0]+F.softplus(y[:,3])],1)
def prepare(raw,mode,pack=None):
    z=raw.copy()
    if mode=='open':z[:,2:10]=np.nan
    if pack is None:
        observed=np.isfinite(z).sum(0)>=15
        z[:,~observed]=0
        pack=dict(active=torch.tensor(observed),mu=torch.tensor(np.nanmedian(z,0)),sd=torch.tensor(np.nanstd(z,0)).clamp_min(.001))
    t=torch.tensor(z)
    v=((t-pack['mu'])/pack['sd']).nan_to_num().clamp(-3,3)
    return (torch.stack([v,t.isnan().float()],2)*pack['active'][None,:,None]).flatten(1),pack
def fit(x,t,advanced,seed,epochs):
    torch.manual_seed(seed)
    m=Predictor(advanced)
    opt=torch.optim.AdamW(m.parameters(),weight_decay=.03)
    schedule=torch.optim.lr_scheduler.OneCycleLR(opt,.003,epochs=epochs,steps_per_epoch=(len(t)+63)//64)
    weight=torch.linspace(.4,1.6,len(t))
    for _ in range(epochs):
        for i in torch.randperm(len(t)).split(64):
            y=m(x[i]);u=t[i]
            d=u[:,None]-y[:,2:]
            q=u.new_tensor([.1,.9])
            loss=F.smooth_l1_loss(y[:,0],u,beta=.4,reduction='none')+.15*F.binary_cross_entropy_with_logits(y[:,1],(u>0).float(),reduction='none')+.25*torch.maximum(q*d,(q-1)*d).mean(1)
            opt.zero_grad();(loss*weight[i]).mean().backward()
            nn.utils.clip_grad_norm_(m.parameters(),1.)
            opt.step();schedule.step()
    return m.eval()
def output(models,x):
    y=torch.stack([m(x) for m in models]).mean(0)
    return torch.stack([y[:,0]*25,y[:,1].sigmoid(),y[:,2]*25,y[:,3]*25],1)
def train():
    from sklearn.metrics import r2_score,mean_absolute_error,root_mean_squared_error,balanced_accuracy_score,brier_score_loss
    tr,v,t=dataset();rows=tr+v+t
    assert [len(k) for k in (tr,v,t)]==[727,50,50]
    X=np.stack([vector(r,tr) for r in rows])
    target=torch.tensor([float(r['listing_gain_pct'])/25 for r in rows])
    n=len(tr);end=n-100
    result={'counts':[n,len(v),len(t)],'documents':int(np.isfinite(X[:n,20]).sum())}
    weights={}
    for mode in ['closed','open']:
        _,pre=prepare(X[:end],mode)
        dev,_=prepare(X[:n],mode,pre)
        _,pack=prepare(X[:n],mode)
        x,_=prepare(X,mode,pack)
        stats={'models':{},'ablation_validation_mae':{},'active_filing_inputs':int(pack['active'][18:].sum())}
        for name in ['ANN','Fusion']:
            advanced=name=='Fusion'
            epochs=24 if advanced else 28
            # Training-only calibration, separate from both evaluation folders.
            cal=[fit(dev[:end],target[:end],advanced,17,epochs)]
            with torch.no_grad():z=output(cal,dev[end:]).numpy()
            truth=target[end:n].numpy()*25
            pad=max(0.,float(np.quantile(np.maximum(z[:,2]-truth,truth-z[:,3]),.81)))
            models=[fit(x[:n],target[:n],advanced,s,epochs) for s in [17,42,81,91,137]]
            pack[name]=([m.state_dict() for m in models],pad)
            with torch.no_grad():pred=output(models,x[n:]).numpy()
            p,pr,lo,hi=pred.T
            actual=target[n:].numpy()*25
            scores=dict(mae=mean_absolute_error(actual,p),rmse=root_mean_squared_error(actual,p),r2=r2_score(actual,p),balanced_direction=balanced_accuracy_score(actual>0,p>0),direction=((actual>0)==(p>0)).mean(),brier=brier_score_loss(actual>0,pr),coverage=((lo-pad<=actual)&(actual<=hi+pad)).mean(),validation_mae=mean_absolute_error(actual[:50],p[:50]),test_mae=mean_absolute_error(actual[50:],p[50:]))
            stats['models'][name]={k:round(float(a),4) for k,a in scores.items()}
            stats[name]=[dict(company=r['company'],split=r['split'],actual=float(u),forecast=float(y)) for r,u,y in zip(v+t,actual,p)]
            print(mode,name,stats['models'][name],flush=True)
            if advanced:
                for key,a,b in [('offer',0,3),('demand',3,10),('history and market',10,18),('filing',18,N)]:
                    masked=x[n:].clone();masked[:,2*a:2*b]=0
                    with torch.no_grad():stats['ablation_validation_mae'][key]=float((output(models,masked)[:,0]-target[n:]*25).abs().mean())
        stats['default']='Fusion'
        weights[mode]=pack
        if mode=='closed':result.update(stats)
        else:result['open']=stats
    torch.save(weights,MODELS/'ensemble.pt')
    (METRICS/'scores.json').write_text(json.dumps(result))
def predict(r,mode='closed'):
    tr=dataset()[0]
    pack=torch.load(MODELS/'ensemble.pt',map_location='cpu',weights_only=True)[mode]
    x,_=prepare(vector(r,tr)[None],mode,pack)
    result=dict(default='Fusion',mode=mode,inputs=[k for k,ok in zip(names[18:],pack['active'][18:]) if ok])
    for name in ['ANN','Fusion']:
        states,pad=pack[name];models=[]
        for state in states:
            m=Predictor(name=='Fusion');m.load_state_dict(state);models.append(m.eval())
        with torch.no_grad():gain,prob,lo,hi=output(models,x)[0].tolist()
        result[name]=dict(gain=gain,price=float(r['issue_price_inr'])*(1+gain/100),probability=prob,low=lo-pad,high=hi+pad)
        if name=='Fusion':
            from captum.attr import IntegratedGradients
            a=IntegratedGradients(lambda z:output(models,z)[:,0]).attribute(x,n_steps=16)
            scores=a.reshape(N,2).sum(1).detach().tolist()
            result['drivers']=dict(sorted(zip(names,scores),key=lambda t:-abs(t[1]))[:7])
    return result
class DemandGRU(nn.Module):
    """Causal cumulative bidding path with gated filing context."""
    def __init__(self):
        super().__init__()
        self.base=nn.Sequential(nn.Linear(2*N,16),nn.SiLU(),nn.Dropout(.25))
        self.sequence=nn.GRU(13,16,batch_first=True)
        self.gate=nn.Linear(32,16)
        self.head=nn.Linear(16,4)
        self.skip=nn.Linear(5,4)
    def forward(self,x,d):
        static=self.base(x)[:,None,:]
        h,_=self.sequence(d)
        g=self.gate(torch.cat((static.expand_as(h),h),-1)).sigmoid()
        y=self.head(static+g*h)+self.skip(d[:,:,[0,1,2,3,12]])
        return torch.stack((y[:,:,0],y[:,:,1],y[:,:,0]-F.softplus(y[:,:,2]),y[:,:,0]+F.softplus(y[:,:,3])),2)

def path_features(days):
    from backend.subscriptions import FIELDS
    prev=np.zeros(4)
    out=[]
    for i,row in enumerate(days[:3]):
        if int(row['day'])!=i+1:raise ValueError('Missing day')
        ok=np.array([row.get(k) not in (None,'') for k in FIELDS])
        v=np.log1p([float(row.get(k) or 0) for k in FIELDS])
        out.append([*v,*(v-prev),*ok,i/2])
        prev=v
    return torch.tensor(out,dtype=torch.float32)

def daily_inputs(r,history,days):
    # Even on day three exclude final fields, offer ticket and post-open market data.
    return vector(dict(r,application_date=days[0]['date']) if days else r,history)

def train_daily():
    from backend.subscriptions import lookup
    from sklearn.metrics import r2_score,balanced_accuracy_score
    tr,v,t=dataset();n=len(tr);rows=tr+v+t
    assert [n,len(v),len(t)]==[727,50,50] and len({r['id'] for r in rows})==827
    data=lookup()
    paths=[data.get(r['id'],[])[:3] for r in rows]
    assert all(len(z)==3 for z in paths[n:])
    raw=np.stack([daily_inputs(r,tr,z) for r,z in zip(rows,paths)])
    _,pack=prepare(raw[:n],'open')
    x,_=prepare(raw,'open',pack)
    d=torch.zeros(len(rows),3,13)
    weight=torch.zeros(n,3)
    for i,z in enumerate(paths):
        if z:d[i,:len(z)]=path_features(z)
        if i<n:
            if z:weight[i,:len(z)]=1
            else:weight[i,0]=.35 # train static branch only with missing path
    target=torch.tensor([float(r['listing_gain_pct'])/25 for r in tr])
    predictions=[];pack['states']=[]
    for seed in [17,42,81,91,137]:
        torch.manual_seed(seed)
        m=DemandGRU()
        opt=torch.optim.AdamW(m.parameters(),weight_decay=.05)
        sched=torch.optim.lr_scheduler.OneCycleLR(opt,.006,epochs=34,steps_per_epoch=(n+63)//64)
        for _ in range(34):
            for i in torch.randperm(n).split(64):
                y=m(x[i],d[i]);u=target[i,None].expand(-1,3)
                err=u[:,:,None]-y[:,:,2:];q=u.new_tensor([.1,.9])
                loss=F.smooth_l1_loss(y[:,:,0],u,beta=.32,reduction='none')+.25*F.binary_cross_entropy_with_logits(y[:,:,1],(u>0).float(),reduction='none')+.3*torch.maximum(q*err,(q-1)*err).mean(2)
                opt.zero_grad();((loss*weight[i]).sum()/weight[i].sum()).backward()
                nn.utils.clip_grad_norm_(m.parameters(),1.)
                opt.step();sched.step()
        pack['states'].append(m.state_dict())
        with torch.no_grad():predictions.append(m.eval()(x[n:],d[n:]))
    actual=np.array([float(r['listing_gain_pct']) for r in v+t])
    forecast=torch.stack(predictions).mean(0)[:,:,0].numpy()*25
    result=dict(training=[sum(len(z)>=i for z in paths[:n]) for i in (1,2,3)],metrics={},rows=[])
    for j,p in enumerate(forecast.T):
        e=abs(p-actual)
        stats=dict(mae=e.mean(),validation_mae=e[:50].mean(),test_mae=e[50:].mean(),rmse=np.sqrt((e**2).mean()),r2=r2_score(actual,p),direction=((actual>0)==(p>0)).mean(),balanced_direction=balanced_accuracy_score(actual>0,p>0))
        result['metrics']['Day '+str(j+1)]={k:round(float(v),4) for k,v in stats.items()}
    result['rows']=[dict(company=r['company'],id=r['id'],split=r['split'],actual=a,forecast=p.tolist()) for r,a,p in zip(v+t,actual,forecast)]
    print(result['training'],result['metrics'],flush=True)
    torch.save(pack,MODELS/'daily.pt')
    (METRICS/'daily.json').write_text(json.dumps(result))

@torch.no_grad()
def daily_predict(r):
    days=r['days'][:3]
    pack=torch.load(MODELS/'daily.pt',map_location='cpu',weights_only=True)
    x,_=prepare(daily_inputs(r,dataset()[0],days)[None],'open',pack)
    d=path_features(days)[None]
    models=[]
    for state in pack['states']:
        m=DemandGRU();m.load_state_dict(state)
        models.append(m.eval()(x,d)[0,-1])
    y=torch.stack(models).mean(0)
    gain,lo,hi=(25*y[[0,2,3]]).tolist()
    return dict(default='DemandGRU',mode='daily',day=len(days),as_of=days[-1]['date'],
                inputs=[k for k,ok in zip(names[18:],pack['active'][18:]) if ok],
                DemandGRU=dict(gain=gain,price=float(r['issue_price_inr'])*(1+gain/100),probability=y[1].sigmoid().item(),low=lo,high=hi))

def tree_inputs(raw,days=None):
    # The daily branch never sees the final bid, ratios, or ticket fields.
    if days is None:return raw
    seq=path_features(days).numpy()
    return np.r_[raw[:2],raw[10:],seq[:,:8].flatten()]

def fit_blends():
    from backend.subscriptions import lookup
    from sklearn.ensemble import ExtraTreesRegressor,HistGradientBoostingRegressor
    from sklearn.metrics import balanced_accuracy_score,r2_score
    import joblib
    tr,v,t=dataset();rows=tr+v+t;n=len(tr)
    data=lookup()
    scores=json.loads((METRICS/'scores.json').read_text())
    daily=json.loads((METRICS/'daily.json').read_text())
    assert [a['id'] for a in daily['rows']]==[r['id'] for r in v+t]
    y=np.array([float(r['listing_gain_pct']) for r in rows])
    raw=[vector(r,tr) for r in rows]
    dated=[daily_inputs(r,tr,data.get(r['id'])) for r in rows]
    result={};pack={}
    for day in range(4):
        ids=[i for i,r in enumerate(rows) if len(data.get(r['id'],[]))>=day]
        X=np.stack([tree_inputs(dated[i],data[rows[i]['id']][:day]) if day else raw[i] for i in ids])
        X=np.nan_to_num(X,nan=-20.)
        base=np.array([a['forecast'][day-1] for a in daily['rows']] if day else [a['forecast'] for a in scores['Fusion']])
        models=[ExtraTreesRegressor(n_estimators=250,min_samples_leaf=5,max_features=.85,random_state=42),
                HistGradientBoostingRegressor(loss='absolute_error',learning_rate=.055,max_iter=100,max_leaf_nodes=8,l2_regularization=4,random_state=42)]
        for m in models:m.fit(X[:-100],y[ids[:-100]])
        preds=np.stack([base]+[m.predict(X[-100:]) for m in models],1)
        # Select a constrained neural/tree blend on validation only.
        candidates=[np.array([4-a-b,a,b])/4 for a in range(4) for b in range(4-a)]
        weights=min(candidates,key=lambda w:abs(preds[:50]@w-y[n:n+50]).mean())
        pack[day]=(weights,models)
        p=preds@weights;truth=y[n:];err=np.abs(p-truth)
        stats=dict(mae=err.mean(),validation_mae=err[:50].mean(),test_mae=err[50:].mean(),rmse=np.sqrt((err**2).mean()),r2=r2_score(truth,p),direction=((truth>0)==(p>0)).mean(),balanced_direction=balanced_accuracy_score(truth>0,p>0))
        name='Day '+str(day) if day else 'Closing'
        result[name]=dict(weights=weights.tolist(),metrics={k:round(float(a),4) for k,a in stats.items()},forecast=p.tolist())
        print(name,weights,result[name]['metrics'],flush=True)
    joblib.dump(pack,MODELS/'blend.joblib',compress=3)
    (METRICS/'blend.json').write_text(json.dumps(result))

@lru_cache(1)
def blends():
    import joblib
    return joblib.load(MODELS/'blend.joblib')

def combined(r,mode):
    day=min(len(r.get('days',[])),3) if r.get('live') else 0
    pred=daily_predict(r) if day and (MODELS/'daily.pt').exists() else predict(r,mode)
    if pred['mode']=='open' or not (MODELS/'blend.joblib').exists():return pred
    w,trees=blends()[day]
    days=r['days'][:day] if day else None
    raw=daily_inputs(r,dataset()[0],days)
    x=np.nan_to_num(tree_inputs(raw,days)[None],nan=-20.)
    base=pred[pred['default']]
    values=[base['gain']]+[m.predict(x)[0] for m in trees]
    gain=float(w@values)
    pred['components']=dict(zip(['DemandGRU' if day else 'Fusion','Extra Trees','Gradient boosting'],map(float,values)))
    if (MODELS/'direction.joblib').exists():
        pred['positive']=predict_direction(r,day,days,raw,x,gain)
    if w[0]<1:
        pred.update(default='Hybrid',Hybrid=dict(gain=gain,price=float(r['issue_price_inr'])*(1+gain/100)))
    return pred

def direction_features(r,raw,days):
    """Breadth and volatility use sessions strictly before this bidding date."""
    date=days[-1]['date'] if days else cutoff(r)
    m=market()
    past=m.loc[m.index<date].tail(22)
    sectors=past.drop(columns=['INDIAVIX','nifty'])
    breadth=[]
    for w in (3,10,20):
        ret=sectors.iloc[-1]/sectors.iloc[-1-w]-1
        breadth.extend([ret.median(),ret.std(),(ret>0).mean(),past.INDIAVIX.iloc[-1]/past.INDIAVIX.iloc[-1-w]-1])
    bids=path_features(days).numpy()[-1,:4] if days else raw[3:7]
    return np.nan_to_num(np.r_[raw[:2],raw[10:17],bids,bids[0]-bids[2],bids[1]-bids[2],breadth],nan=-20.)

def fit_direction():
    """Select one binary classifier per snapshot using validation only."""
    import joblib
    from backend.subscriptions import lookup
    from sklearn.ensemble import ExtraTreesClassifier,HistGradientBoostingClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler
    from sklearn.pipeline import make_pipeline
    from sklearn.metrics import balanced_accuracy_score
    tr,v,t=dataset();rows=tr+v+t
    data=lookup()
    blend=json.loads((METRICS/'blend.json').read_text())
    assert [r['id'] for r in v+t]==[r['id'] for r in json.loads((METRICS/'daily.json').read_text())['rows']]
    raw=[vector(r,tr) for r in rows]
    dated=[daily_inputs(r,tr,data.get(r['id'])) for r in rows]
    pack={};result={}
    for day in range(4):
        name='Day '+str(day) if day else 'Closing'
        ids=[i for i,r in enumerate(rows) if len(data.get(r['id'],[]))>=day]
        X=np.stack([tree_inputs(dated[i],data[rows[i]['id']][:day]) if day else raw[i] for i in ids])
        X=np.nan_to_num(X,nan=-20.)
        compact=np.stack([direction_features(rows[i],dated[i] if day else raw[i],data[rows[i]['id']][:day] if day else None) for i in ids])
        y=np.array([float(rows[i]['listing_gain_pct'])>0 for i in ids])
        models=[ExtraTreesClassifier(n_estimators=400,min_samples_leaf=4,max_features=.7,random_state=42),
                HistGradientBoostingClassifier(max_iter=90,max_leaf_nodes=7,learning_rate=.05,l2_regularization=5,random_state=42),
                make_pipeline(StandardScaler(),LogisticRegression(alpha=1/.06,max_iter=500))]
        from sklearn.base import clone
        models+=list(map(clone,models))
        for j,m in enumerate(models):m.fit((X if j<3 else compact)[:-100],y[:-100])
        base=np.array(blend[name]['forecast'])>0
        def options(part):
            probs=np.stack([m.predict_proba((X if j<3 else compact)[part])[:,1] for j,m in enumerate(models)])
            return np.vstack([probs.mean(0),probs])
        valid=options(slice(-100,-50))
        def score(p):
            return ((p==y[-100:-50]).sum(),balanced_accuracy_score(y[-100:-50],p))
        candidates=[(score(base[:50]),-1,.5)]
        for i,probs in enumerate(valid):
            for threshold in [.5]:
                candidates.append((score(probs>=threshold),i,threshold))
        _,i,threshold=max(candidates,key=lambda c:c[0])
        if score(valid[i]>=threshold)[0]<=score(base[:50])[0]:i=-1
        pack[day]=(models,i,threshold)
        calls=base if i<0 else options(slice(-100,None))[i]>=threshold
        correct=calls==y[-100:]
        result[name]=dict(method=['ensemble','extra trees','gradient boosting','logistic','breadth extra trees','breadth boosting','breadth logistic','price sign'][i],
            threshold=threshold,validation=float(correct[:50].mean()),test=float(correct[50:].mean()),
            overall=float(correct.mean()),balanced=round(float(balanced_accuracy_score(y[-100:],calls)),4),
            prior_test=float((base[50:]==y[-50:]).mean()),calls=calls.tolist())
        print(name,{k:v for k,v in result[name].items() if k!='calls'},flush=True)
    joblib.dump(pack,MODELS/'direction.joblib',compress=3)
    (METRICS/'direction.json').write_text(json.dumps(result))

@lru_cache(1)
def direction_models():
    import joblib
    return joblib.load(MODELS/'direction.joblib')

def predict_direction(r,day,days,raw,x,gain):
    models,i,threshold=direction_models()[day]
    if i<0:return gain>0
    compact=direction_features(r,raw,days)[None]
    probs=[m.predict_proba(x if j<3 else compact)[0,1] for j,m in enumerate(models)]
    return bool((np.mean(probs) if i==0 else probs[i-1])>=threshold)

if __name__=='__main__':
    import sys
    if '--direction' in sys.argv:fit_direction()
    elif '--blend' in sys.argv:fit_blends()
    elif '--daily' in sys.argv:train_daily()
    else:train()
