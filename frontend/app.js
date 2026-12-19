const $=id=>document.getElementById(id), esc=x=>String(x??'').replace(/[&<>"']/g,c=>'&#'+c.charCodeAt(0)+';'),fmt=x=>Number(x).toFixed(2)
const tabs=[...document.querySelectorAll('nav button')]
function show(i){tabs.forEach((b,j)=>{b.classList.toggle('on',j===i);document.querySelectorAll('section')[j].hidden=j!==i});if(i===2)results();scrollTo(0,0)}
tabs.forEach((b,i)=>b.onclick=()=>show(i))
const tile=(k,v)=>'<div class="tile"><small>'+esc(k)+'</small><b>'+esc(v)+'</b></div>'
const table=(heads,rows)=>'<table><thead><tr>'+heads.map(t=>'<th>'+esc(t)+'</th>').join('')+'</tr></thead><tbody>'+rows.map(r=>'<tr>'+r.map(x=>'<td>'+x+'</td>').join('')+'</tr>').join('')+'</tbody></table>'
async function api(path,opts){const r=await fetch('/api/'+path,opts);if(!r.ok)throw Error('Request failed · '+r.status+' '+(await r.text()).slice(0,160));return r.json()}
const names={company:'Company',sector:'Sector',application_date:'Opening date',subscription_close_date:'Closing date',issue_price_inr:'Issue price ₹',issue_size_crore_inr:'Size ₹ crore',lot_size:'Lot size',qib_x:'QIB ×',nii_x:'NII ×',retail_x:'Retail ×',total_subscription_x:'Total ×',subscription_as_of_ist:'As of IST'}
$('fields').innerHTML=Object.entries(names).map(([k,v])=>'<label>'+v+'<input name="'+k+'" '+(k==='company'?'required':k.endsWith('date')?'type="date"':k.endsWith('ist')?'placeholder="YYYY-MM-DD HH:MM"':k==='sector'?'':'type="number" min="0" step="any"')+'></label>').join('')
let generation=0,selected={},catalog=[],run='',offers=[]
function details(r,f={}){
 const box=$('terms')
 box.hidden=!r.company
 if(box.hidden)return
 const pdf=r.has_pdf?'/api/analysis/'+run+'/evidence':r.id?'/api/filing/'+r.id:''
 const money=x=>x==null||x===''?'—':'₹'+fmt(x)+' Cr'
 const multiple=x=>x==null||x===''?'—':fmt(x)+'×'
 const shares=x=>x?Number(x).toLocaleString('en-IN')+' shares':'—'
 const grid=[['Opens',r.application_date],['Closes',r.subscription_close_date],['Listing',r.listing_date],['Price',r.band||(r.issue_price_inr?'₹'+r.issue_price_inr:'')],['Issue size',money(r.issue_size_crore_inr||r.indicative_size)],['Lot size',r.lot_size],['Fresh issue',r.fresh_crore!=null?money(r.fresh_crore):shares(f.fresh_shares)],['Offer for sale',r.ofs_crore!=null?money(r.ofs_crore):shares(f.ofs_shares)],['Face value',f.face_value?'₹'+f.face_value:''],['Sector',r.sector],['Total demand',multiple(r.total_subscription_x)],['As of IST',r.subscription_as_of_ist]]
 box.innerHTML='<div class="line"><h2>'+esc(r.company)+'</h2>'+(pdf?'<a href="'+pdf+'" download="'+esc(r.company)+'.pdf">Download RHP ↓</a>':'')+'</div><div class="grid">'+grid.map(([k,v])=>tile(k,v||'—')).join('')+'</div><small>Offer details and RHP cover · '+(r.live?'Upper-band estimates':'Proposed components may differ from final size')+' · — unavailable</small>'+
 (r.days?.length?'<h2>Subscription by day</h2>'+table(['Day','Date','QIB','NII','Retail','Total'],r.days.map(d=>[esc(d.day),esc(d.date),...[d.qib,d.nii,d.retail,d.total].map(multiple)]))+'<p><a target="_blank" rel="noopener" href="'+esc(r.days[0].url)+'">Source table ↗</a> · Cumulative demand may differ from exchange snapshots.</p>':'')
}
function fill(r){
  stream?.close();generation++; run=''; selected=r; $('entry').reset(); $('catalog').value=r.id||''
  for(const k in names)$('entry').elements[k].value=r[k]??''
  $('hint').textContent=r.review_note||r.band||''
  $('forecast').textContent='Preparing offer details…'
  $('report').innerHTML=''; $('conversation').hidden=true; show(1)
  details(r);if(r.company)$('entry').requestSubmit()
  else $('forecast').textContent='Enter an offer or select a listed issuer.'
}
const loadCatalog=()=>api('catalog').then(rows=>{catalog=rows;const opts=rows.reverse().map(r=>'<option value="'+r.id+'">'+esc(r.company)+'</option>').join('');$('catalog').innerHTML='<option value="">Manual entry / archive</option>'+opts;$('compare').innerHTML='<option value="">Compare with another issuer</option>'+opts})
$('catalog').onchange=e=>fill(catalog.find(r=>r.id===e.target.value)||{})
function draw(){
const list=offers.filter(r=>r.company.toLowerCase().includes($('search').value.toLowerCase()))
$('offers').innerHTML=list.length?table(['Issuer','Price band','Size (est.)','Closes','Demand',''],list.map(r=>['<button class="issuer" data-i="'+offers.indexOf(r)+'">'+esc(r.company)+'</button>',esc(r.band),'₹'+fmt(r.indicative_size)+' Cr',esc(r.subscription_close_date),esc(r.total_subscription_x??'—')+'×','<button data-i="'+offers.indexOf(r)+'">Analyze ↗</button>'])):'No matching offers. Check source status or use manual entry.'
}
$('offers').onclick=e=>{if(e.target.dataset.i)fill(offers[e.target.dataset.i])}
$('search').oninput=draw
async function live(force=false){try{let data=await api('ipos?refresh='+force);offers=data.rows;$('timestamp').textContent=(data.stale?'Source unavailable · cached · ':'NSE · ')+(data.timestamp?new Date(data.timestamp*1000).toLocaleString('en-IN',{timeZone:'Asia/Kolkata'})+' IST':'No saved data');$('stats').innerHTML=tile('OPEN ISSUES',offers.length)+tile('INDICATIVE SIZE','₹'+fmt(offers.reduce((s,r)=>s+r.indicative_size,0))+' Cr')+tile('CLOSING TODAY',offers.filter(r=>r.subscription_close_date===new Date().toLocaleDateString('sv-SE',{timeZone:'Asia/Kolkata'})).length);draw()}catch(e){$('offers').textContent=e.message}}
$('refresh').onclick=()=>live(true)
function citations(ev){return ev.map((d,i)=>'<details><summary>['+(i+1)+'] '+esc(d.company)+' · '+esc(d.section)+' · p.'+d.page+'</summary><p>'+esc(d.text)+'</p><a target="_blank" href="'+(d.source||'/api/analysis/'+run+'/evidence')+'#page='+d.page+'">Open PDF ↗</a></details>').join('')}
function features(j){
  if(!j.facts?.page_count)return ''
  const whitelist=j.prediction?.inputs||[], rows=j.facts.rows||{}
  const list=whitelist.length?whitelist:Object.keys(j.facts).filter(k=>!k.endsWith('_page')&&typeof j.facts[k]==='number')
  const links={income_spread:'total income',asset_spread:'total assets',revenue_spread:'revenue from operations'}
  return '<article><label>MODEL INPUTS · RHP</label><h2>Extracted features</h2><a target="_blank" href="/api/analysis/'+run+'/evidence">View full RHP ↗</a><p>Topic counts per 100,000 characters. Spread = range ÷ mean of three reported amounts. Missing values are masked.</p>'+
    table(['Feature','Value','Evidence'],list.map(k=>{
      const page=j.facts[k+'_page']||rows[links[k]]?.page
      return [esc(k.replaceAll('_',' ')),j.facts[k]==null?'Missing':fmt(j.facts[k]),page?'<a target="_blank" href="/api/analysis/'+run+'/evidence#page='+page+'">p. '+page+'</a>':'Full filing']
    }))+'</article>'
}
function render(j){
 const p=j.prediction,a=p[p.default]
 for(const k in names)if(j.record[k]!=null)$('entry').elements[k].value=j.record[k]
 $('hint').textContent=[j.record.band,j.record.notice,j.record.review_note,j.record.split==='train'?'Training record · in-sample replay':''].filter(Boolean).join(' · ')
 $('forecast').innerHTML='<div class="line"><strong>Research report</strong><a class="download" href="/api/analysis/'+run+'/report.pdf" download>Download PDF ↓</a></div><div class="paper">'+j.note.map(s=>'<div><h2>'+esc(s.title)+'</h2><p>'+esc(s.body)+s.pages.map(n=>' <a target="_blank" href="/api/analysis/'+run+'/evidence#page='+n+'">[PDF p. '+n+']</a>').join('')+'</p></div>').join('')+'</div>'
 if(a&&p.mode==='closed'&&j.record.qib_x){
   $('forecast').insertAdjacentHTML('beforeend','<button id="scenario">Double QIB demand</button><p id="what"></p>')
   const output=$('what')
   $('scenario').onclick=async()=>{const s=await api('scenario?id='+run+'&qib='+Number(j.record.qib_x)*2,{method:'POST'});output.textContent='Scenario gain '+fmt(s[s.default].gain)+'%'}
 }
 $('report').innerHTML=features(j)+'<article><h2>'+esc(j.record.company)+'</h2><p>'+(j.facts.page_count?j.facts.page_count+' pages · '+j.facts.weak_pages+' low-text pages':'No filing attached')+'</p><a href="/api/analysis/'+run+'" download>JSON ↓</a></article>'+j.report.map(s=>'<article><h2>'+esc(s.title)+'</h2><pre>'+esc(s.answer)+'</pre>'+citations(s.evidence)+'</article>').join('')
 $('conversation').hidden=!j.report.length;$('messages').innerHTML=''
 $('forecast').scrollIntoView({block:'start'})
const active=run
if(j.report.length)api('analysis/'+run+'/graph').then(edges=>{
 if(active!==run)return;const card=document.createElement('article')
 card.innerHTML='<h2>Evidence connections</h2><p>Explore the strongest section and topic links by passage count.</p>'+edges.map(([name,rel,n])=>'<button style="margin:4px" data-topic="'+esc(name)+'">'+esc(name)+' · '+n+'</button>').join('')
 card.onclick=e=>{if(e.target.dataset.topic){const f=$('chat').querySelector('input');f.value='What evidence connects '+e.target.dataset.topic+' to the business risks?';f.focus()}}
 $('report').append(card)
})
}
let stream
function loading(status){
 $('forecast').innerHTML='<div class="progress" role="status"><span aria-hidden="true"></span><div><strong>Analyzing IPO</strong><p>'+esc(status)+'…</p></div></div>'
}
$('entry').onsubmit=async e=>{
 e.preventDefault()
 const f=new FormData(e.target),d=Object.fromEntries(f),seq=++generation
 stream?.close();run='';delete d.pdf
 if(f.get('pdf')?.size)d.cloud=confirm('Allow selected filing excerpts and your questions to be sent to external AI providers? Cancel keeps this analysis local.')
 d.id=selected.id;d.live=!!selected.band;f.set('details',JSON.stringify(d))
 $('report').innerHTML='';$('conversation').hidden=true
 loading('Submitting')
 try{
  const data=await api('analyze',{method:'POST',body:f})
  if(seq!==generation)return
  run=data.id
  const source=stream=new EventSource('/api/jobs/'+run+'/events')
  source.onerror=()=>{source.close();if(seq===generation)$('forecast').textContent='Connection interrupted. Select Analyze IPO to retry.'}
  source.onmessage=m=>{
   if(seq!==generation)return source.close()
   const j=JSON.parse(m.data)
   if(j.record)details(j.record,j.facts)
   if(!['complete','error'].includes(j.status))return loading(j.status)
   source.close()
   if(j.status==='complete')render(j)
   else $('forecast').textContent='Analysis failed · '+j.reason
  }
 }catch(err){if(seq===generation)$('forecast').textContent=err.message}
}
$('chat').onsubmit=async e=>{e.preventDefault();const field=e.target.querySelector('input'),q=field.value;field.value='';const msg=document.createElement('div');$('messages').append(msg);msg.textContent='Researching…';try{const a=await api('chat',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:run,question:q,compare:$('compare').value})});msg.innerHTML='<b>'+esc(q)+'</b><pre>'+esc(a.answer)+'</pre><small>'+esc(a.provider)+'</small>'+citations(a.evidence)}catch(err){msg.textContent=err.message}}
async function results(){const {results:r,evaluation:v,retrieval:g,daily:d,blend:b,multi:m,direction:y}=await api('results');$('metrics').innerHTML=(b?'<article><h2>Hybrid forecast · 50 validation and 50 test IPOs</h2><p>Mean absolute error in percentage points. Validation selected the blend weights. Test MAE measures performance on the other 50 offers. A separate direction classifier can disagree with the price estimate.</p>'+table(['Stage','Previous MAE','Hybrid MAE','Validation MAE','Test MAE','Direction (100)','Balanced','Test direction (50)'],Object.entries(b).map(([k,z])=>{const x=z.metrics;return [k,fmt(k==='Closing'?r.models.Fusion.mae:d.metrics[k].mae),fmt(x.mae),fmt(x.validation_mae),fmt(x.test_mae),fmt(100*(y?.[k].overall??x.direction))+'%',fmt(100*(y?.[k].balanced??x.balanced_direction))+'%',y?fmt(100*y[k].test)+'%':'—']}))+'<details><summary>Hybrid forecasts by issuer</summary>'+table(['Issuer','Actual %',...Object.keys(b)],d.rows.map((t,i)=>[esc(t.company),fmt(t.actual),...Object.values(b).map(z=>fmt(z.forecast[i]))]))+'</details></article>':'')+(d?'<article><h2>Demand GRU · same 100 held-out IPOs</h2><p>Training snapshots by day · '+d.training.join(' / ')+' of 727. Errors in percentage points.</p>'+table(['Snapshot',...Object.keys(d.metrics['Day 1'])],Object.entries(d.metrics).map(([k,v])=>[k,...Object.values(v)]))+'<details><summary>Forecasts by issuer</summary>'+table(['Issuer','Split','Actual %','Day 1','Day 2','Day 3'],d.rows.map(t=>[esc(t.company),esc(t.split),fmt(t.actual),...t.forecast.map(fmt)]))+'</details></article>':'')+(r?'<article><h2>Closing snapshot · 100 held-out IPOs</h2><p>Train / validation / test · '+r.counts.join(' / ')+' · Training PDFs available '+r.documents+'</p>'+table(['Model',...Object.keys(r.models.ANN)],Object.entries(r.models).map(([n,m])=>[n,...Object.values(m)]))+'<h2>Open offer · demand excluded</h2>'+table(['Model',...Object.keys(r.open.models.ANN)],Object.entries(r.open.models).map(([n,m])=>[n,...Object.values(m)]))+'<p>Errors in percentage points. Direction and balanced direction are fractions. Performance includes 50 validation and 50 test IPOs.</p><h2>Held-out MAE with each input masked</h2>'+table(['Masked group','MAE'],Object.entries(r.ablation_validation_mae||{}).map(([k,v])=>[k,fmt(v)]))+'<h2>Actual (cyan) vs forecast (blue)</h2><svg viewBox="0 0 900 240">'+['actual','forecast'].map((k,i)=>'<polyline fill="none" stroke="'+['#00d9ff','#547dff'][i]+'" stroke-width="2" points="'+r[r.default].map((t,j)=>[10+j*875/(r[r.default].length-1),155-t[k]*.75].join(',')).join(' ')+'"/>').join('')+'</svg>'+table(['Company','Actual %','Forecast %'],r[r.default].map(t=>[esc(t.company),fmt(t.actual),fmt(t.forecast)]))+'</article>':'No trained artifacts')+(m?'<article><h2>Four-row retrieval · 200 comparisons</h2><p>Two issuers and four reference rows per question, with paraphrased metrics. Precision@5 has a maximum of 0.80.</p>'+table(['Metric','Score'],Object.entries(m))+'</article>':'')+'<article><h2>Evidence benchmark</h2><p>'+esc(v?.scope)+'</p>'+table(['Metric','Score'],Object.entries(v||{}).filter(([k])=>k!=='scope'))+'<h2>Original two-row retrieval without page hints</h2>'+table(['Metric','Score'],Object.entries(g||{}))+'<a href="/api/gold" download>Machine-checked questions ↓</a></article>' }
const notice=text=>{$('feedback').hidden=false;$('feedback').textContent=text}
const alertRequest=(action,data)=>api('alerts/'+action,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)})
$('alerts').onsubmit=async e=>{
 e.preventDefault()
 $('subscribe').disabled=true
 notice('Requesting your confirmation link…')
 try{
  await alertRequest('subscribe',{email:$('email').value.trim()})
  $('email').value=''
  notice('Check your inbox to confirm your subscription within 30 minutes. Already subscribed? No further action is needed.')
 }catch(err){notice(err.message.includes('429')?'Please wait before requesting another email.':err.message.includes('422')?'Please enter a valid email address.':'Email alerts are temporarily unavailable. Please try again later.')}
 finally{$('subscribe').disabled=false}
}
async function handleLink(){
 const link=new URLSearchParams(location.hash.slice(1))
 const action=link.has('confirm')?'confirm':link.has('unsubscribe')?'stop':null
 if(!action)return
 const code=link.get(action==='confirm'?'confirm':'unsubscribe')
 notice('Updating your email preferences…')
 try{
  await alertRequest(action,{code})
  history.replaceState(null,'','/')
  notice(action==='confirm'?'Email confirmed. You’ll receive the top report on days when the estimate exceeds 20%.':'You’re unsubscribed from IPO alerts.')
 }catch(err){notice(err.message.includes('400')||err.message.includes('422')?'This link has expired or was already used. You can request another confirmation above.':'We couldn’t update your subscription. Please reopen the email link.')}
}
show(0);loadCatalog();live();setInterval(()=>live(),900000)
handleLink()
window.addEventListener('hashchange',handleLink)
