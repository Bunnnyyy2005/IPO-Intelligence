// Results only. Scores are saved benchmark measurements, separate from forward forecasts.
async function results(){
 const root=$('metrics')
 if(!root.children.length)root.textContent='Loading results…'
 try{
 const {results:s,blend:b,daily:d,direction:y,multi:m,chat:c,grounded:g,history}=await api('results')
 if(!s||!b||!d||!y||!m||!g||!c){
   root.innerHTML='<h1>Historical results</h1><p>Rebuild the evaluation files to see model scores.</p>'+"<article id=\"history\"><div class=\"top row\"><div><h2><span class=\"num\">05</span>Predicted vs actual listing gain</h2><p id=\"range\"></p></div><div class=\"pick\"><button aria-pressed=\"true\" id=\"all\">All IPOs</button><button aria-pressed=\"false\" id=\"avg\">Yearly averages</button></div></div>\n<div class=\"legend\"><span><i></i>Predicted</span><span><i></i>Actual</span><select id=\"yr\" aria-label=\"Listing year\"><option value=\"\">All years</option></select></div>\n<div id=\"plot\"><svg role=\"img\" aria-label=\"Listing gains by listing date\"></svg></div>\n<div id=\"readout\" aria-live=\"polite\">Point to a listing to see the company, date and both returns.</div>\n<div class=\"note\">Historical closing estimates include 727 training replays, 50 validation IPOs and 50 test IPOs. New listings use the last saved 3 PM forecast during bidding. Actual gains use the final issue price and NSE opening price.</div></article>\n"
   listingChart(history)
   return
 }
 const pct=x=>fmt(x*100)+'%', whole=x=>Math.round(x*100)+'%'
 const grid=(heads,rows)=>'<div class="scroll">'+table(heads,rows)+'</div>'
 const stages=['Day 1','Day 2','Day 3','Closing']
 const test=d.rows.filter(r=>r.split==='test'), positives=test.filter(r=>r.actual>0).length
 const correct=Math.round(y.Closing.test*test.length)
 const negatives=d.rows.reduce((n,r,i)=>n+Number(r.split==='test'&&r.actual<=0&&!y.Closing.calls[i]),0)
 const note='The closing classifier got '+correct+' of '+test.length+' calls right. Always predicting a gain got '+positives+' right. The classifier identified '+negatives+' of '+(test.length-positives)+' flat or negative listings.'
 const stats=[['Closing test MAE',fmt(b.Closing.metrics.test_mae)+' <i>pp</i>','Average error on 50 IPOs'],
 ['Test direction',whole(y.Closing.test),correct+' of 50 correct at close'],
 ['Faithfulness',pct(g.native.FaithfulnessMetric.mean),g.total+' financial answers'],
 ['Mean response time',fmt(g.seconds)+' <i>s</i>','Local financial calculations']]
 .map(([k,x,t])=>'<div><small>'+k+'</small><b>'+x+'</b><p>'+t+'</p></div>').join('')
 const forecast=grid(['Stage','Test MAE','Test direction','Validation MAE','Validation direction'],stages.map(k=>[k,fmt(b[k].metrics.test_mae),whole(y[k].test),fmt(b[k].metrics.validation_mae),whole(y[k].validation)]))
 const models=[['Closing · ANN',s.models.ANN],['Closing · Fusion',s.models.Fusion],['Closing · Hybrid',b.Closing.metrics],
 ['Open · ANN',s.open.models.ANN],['Open · Fusion',s.open.models.Fusion],...stages.slice(0,3).map(k=>[k+' · DemandGRU',d.metrics[k]])]
 const neural=grid(['Model','Test MAE','Validation MAE','Combined RMSE','Combined R²'],models.map(([name,r])=>[name,...[r.test_mae,r.validation_mae,r.rmse,r.r2].map(fmt)]))
 const issuers=grid(['Company','Split','Actual',...stages],d.rows.map((r,i)=>[esc(r.company),esc(r.split),fmt(r.actual)+'%',...stages.map(k=>fmt(b[k].forecast[i])+'%')]))
 const deep=grid(['Metric','Questions','Score'],[['Contextual relevance','ContextualRelevancyMetric'],['Faithfulness','FaithfulnessMetric'],['Answer relevance','AnswerRelevancyMetric']].map(([name,k])=>{
   const {n,mean}=g.native[k],score=pct(mean)
   return [name,n,'<span class="track"><i style="width:'+score+'"></i></span><b class="latest">'+score+'</b>']
 }))
 const search=grid(['Metric','Score'],[['Precision@5',pct(m['precision@5'])],['Recall@5',pct(m['recall@5'])],['Recall@10',pct(m['recall@10'])],['MRR@10',pct(m.mrr)]])
 const checks=grid(['Check','Result'],[['Financial calculations',Math.round(g.numeric*g.total)+' / '+g.total],['Chat regression tests',c.passed+' / '+c.cases],['Source page matches',c.reference_page_hits+' / '+c.reference_page_cases],['95th percentile latency',fmt(g.p95_seconds)+' s']])
 root.innerHTML=`
<div class="row"><div><div class="eyebrow">Model evaluation &nbsp; / &nbsp; Historical results</div><h1>Forecasts &amp; filing research</h1></div><div class="chip">827 benchmark IPOs &nbsp; · &nbsp; 727 training &nbsp; / &nbsp; 50 validation &nbsp; / &nbsp; 50 test</div></div>
<div class="stats">${stats}</div>
<article><div class="top row"><div><h2><span class="num">01</span>Listing forecasts by bidding stage</h2><p>Mean absolute error (MAE) in percentage points. Lower is better.</p></div><span class="chip">Hybrid model</span></div>
${forecast}
<div class="note">${note}</div>
<details><summary>Compare neural models and hybrid forecasts</summary>${neural}</details>
<details><summary>Explore all 100 validation and test IPOs</summary><input placeholder="Search by company" aria-label="Filter issuers" oninput="document.querySelectorAll('#companies tbody tr').forEach(r=>r.hidden=!r.textContent.toLowerCase().includes(this.value.toLowerCase()))"><div id="companies">${issuers}</div></details>
</article>
<article><div class="top row"><div><h2><span class="num">02</span>GraphRAG answer quality</h2><p>DeepEval assessed ${g.total} financial questions across 100 IPOs.</p></div><span class="chip">${3*g.total} scores</span></div>
${deep}
<div class="note">The judge sees filing excerpts and calculator steps. These scores cover four calculation types.</div>
</article>
<div class="pair"><article><div class="top"><h2><span class="num">03</span>Answer checks &amp; speed</h2><p>Arithmetic checks and separate chatbot tests.</p></div>${checks}<div class="note">Timing covers financial calculations only. Cloud chat and PDF generation take longer.</div></article>
<article><div class="top"><h2><span class="num">04</span>Evidence retrieval</h2><p>${m.count} multi-hop comparisons across 100 IPOs.</p></div>${search}
<div class="note">Recall measures how much relevant evidence was found. MRR measures how early the first relevant result appeared.</div></article></div>
<article id="history"><div class="top row"><div><h2><span class="num">05</span>Predicted vs actual listing gain</h2><p id="range"></p></div><div class="pick"><button aria-pressed="true" id="all">All IPOs</button><button aria-pressed="false" id="avg">Yearly averages</button></div></div>
<div class="legend"><span><i></i>Predicted</span><span><i></i>Actual</span><select id="yr" aria-label="Listing year"><option value="">All years</option></select></div>
<div id="plot"><svg role="img" aria-label="Listing gains by listing date"></svg></div>
<div id="readout" aria-live="polite">Point to a listing to see the company, date and both returns.</div>
<div class="note">Historical closing estimates include 727 training replays, 50 validation IPOs and 50 test IPOs. New listings use the last saved 3 PM forecast during bidding. Actual gains use the final issue price and NSE opening price.</div></article>
`
 listingChart(history)
 }catch(err){root.textContent='Results unavailable. Reopen Results to retry.';console.error(err)}
}

function listingChart(historyData){
const get=id=>document.getElementById(id),svg=document.querySelector('#plot svg'),sel=get('yr'),years=[...new Set(historyData.map(d=>+d[0].slice(0,4)))].sort((a,b)=>a-b)
years.slice().reverse().forEach(y=>sel.add(new Option(y,y)))
if(!years.length){get('history').hidden=true;return}
let annual=false
 get("history").dataset.total=historyData.length
function draw(){
 const rows=historyData.filter(r=>r[0].startsWith(sel.value)),yr=+sel.value,from=yr||years[0],to=yr||years.at(-1)
 get('range').textContent=rows.length+' IPOs  ·  '+from+(to==from?'':' – '+to)+'  ·  Gain relative to issue price'
 const data=annual?years.filter(y=>rows.some(r=>r[0].startsWith(String(y)))).map(y=>{
 const rs=rows.filter(d=>d[0].startsWith(String(y)))
 return [y+'-07-01',y+' average',...[2,3].map(i=>rs.reduce((sum,d)=>sum+d[i],0)/rs.length),rs.length+' IPOs']
 }):rows
 const W=Math.max(900,get('plot').clientWidth-12),H=348,L=59,R=W-22,T=17,B=303,values=data.flatMap(r=>r.slice(2,4))
 const step=Math.max(annual?20:50,Math.ceil((Math.max(...values)-Math.min(...values))/60)*10)
 const min=Math.min(-step,Math.floor(Math.min(...values)/step)*step),max=Math.max(step,Math.ceil(Math.max(...values)/step)*step)
 const left=Date.UTC(from,0,1),right=Date.UTC(to+1,0,1)
 const x=date=>L+(Date.parse(date)-left)*(R-L)/(right-left),y=v=>T+(max-v)*(B-T)/(max-min)
 svg.setAttribute('viewBox','0 0 '+W+' '+H);svg.style.width=W+'px'
 let s=''
 for(let val=min;val<=max;val+=step)s+='<path d="M'+L+' '+y(val)+'H'+R+'" stroke="'+(val?'#203b50':'#607d93')+'"/><text x="'+(L-10)+'" y="'+(y(val)+4)+'" text-anchor="end">'+val+'%</text>'
 const count=yr?12:to-from+1
 for(let i=0;i<count;i+=Math.ceil(count/23)){let pos=L+(i+.5)*(R-L)/count
 s+='<text x="'+pos+'" y="327" text-anchor="middle">'+(yr?'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split(' ')[i]:from+i)+'</text>'}
 const colors=['#ffb16a','#20e2f9']
 data.forEach((r,i)=>{if(!annual)s+='<path stroke="#67829a" opacity=".28" d="M'+x(r[0])+' '+y(r[2])+'V'+y(r[3])+'"/>'})
 for(const j of [2,3]){
 if(annual)s+='<polyline fill="none" stroke="'+colors[j-2]+'" stroke-width="2.6" points="'+data.map(r=>x(r[0])+','+y(r[j])).join(' ')+'"/>'
 data.forEach((r,i)=>s+='<circle data-i="'+i+'" cx="'+x(r[0])+'" cy="'+y(r[j])+'" r="'+(annual?4:yr?4:2.45)+'" fill="'+colors[j-2]+'" opacity=".88"/>')
 }
 svg.innerHTML=s+'<g id="marker" pointer-events="none"></g>'
 get('readout').textContent=annual?'Point to a year to compare the mean returns.':'Point to a listing to see the company, date and both returns.'
 svg.onpointermove=svg.onclick=e=>{
 const rect=svg.getBoundingClientRect(),u=(e.clientX-rect.left)*W/rect.width,v=(e.clientY-rect.top)*H/rect.height
 let closest=Infinity,r
 for(const d of data){const dist=(x(d[0])-u)**2+Math.min((y(d[2])-v)**2,(y(d[3])-v)**2)
 if(dist<closest){closest=dist;r=d}}
 if(!r)return
 get('marker').innerHTML='<path stroke="#c8e7f9" stroke-dasharray="4 4" d="M'+x(r[0])+' '+T+'V'+B+'"/>'+[2,3].map(j=>'<circle cx="'+x(r[0])+'" cy="'+y(r[j])+'" r="5" stroke="white" fill="'+colors[j-2]+'"/>').join('')
 get('readout').textContent=r[1]+'  ·  '+(annual?'':r[0]+'  ·  ')+r[4]+'  |  Predicted '+r[3].toFixed(2)+'%  ·  Actual '+r[2].toFixed(2)+'%'
 }
}
function mode(v){annual=v;get('all').setAttribute('aria-pressed',!v);get('avg').setAttribute('aria-pressed',v);if(v)sel.value='';draw()}
get('all').onclick=()=>mode(false);get('avg').onclick=()=>mode(true);sel.onchange=()=>mode(false);window.onresize=()=>{if(svg.isConnected&&!$('metrics').hidden)draw()};draw()
}

// Refresh only the chart while Results is open. Leave filters and expanded tables alone.
setInterval(async()=>{
 const card=$('history')
 if(!card||$('metrics').hidden||document.hidden)return
 try{
  const rows=await api('listing-history')
  if(rows.length<=Number(card.dataset.total))return
  const year=$('yr').value, yearly=$('avg').getAttribute('aria-pressed')==='true'
  $('yr').length=1
  listingChart(rows)
  if(yearly)$('avg').click()
  else if(year){$('yr').value=year;$('yr').onchange()}
 }catch{ /* The next refresh retries without clearing the previous chart. */ }
},900000)
