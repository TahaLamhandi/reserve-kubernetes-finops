const el = id => document.getElementById(id);
const stages = [
  ['connecting', 'Connect Fansy'], ['observing', 'Measure storefront traffic'], ['testing', 'Test the candidate'],
  ['review', 'Review results'], ['deploying', 'Apply through Argo CD'], ['complete', 'Verify the live store'],
];
const phaseNames = {ready:'Waiting for traffic', connecting:'Connecting', observing:'Recording traffic', testing:'Testing candidate',
  review:'Ready for review', deploying:'Applying changes', complete:'Applied and verified', restored:'Baseline restored',
  blocked:'Validation blocked', failed:'Experiment failed', restoring:'Restoring baseline', interrupted:'Run interrupted'};
const formatter = (value, digits=1) => Number(value).toLocaleString('en-US',{maximumFractionDigits:digits});
let run = {};
let resource = 'cpu';
let series = {};
let traceKey = '';
let reportKey = '';
let sending = false;
let liveCluster = null;

async function api(url, options) {
  const response = await fetch(url,{cache:'no-store',...options});
  const data = await response.json();
  if(!response.ok)throw Error(typeof data.detail==='string'?data.detail:'Request failed.');
  return data;
}

function grafana(window) {
  const url = new URL('http://localhost:3000/d/'+window.release+'-finops');
  url.search = new URLSearchParams({orgId:1,from:Date.parse(window.start),to:Date.parse(window.end)});
  return url.href;
}

function clusterCard(element, data, fallback) {
  if(!data){element.textContent=fallback;return;}
  const list=document.createElement('dl');
  for(const [key,value] of [['CPU request',data.requests.cpu],['Memory request',data.requests.memory],
      ['Ready replicas',data.ready+' / '+data.replicas],['Pods',data.pods.map(item=>item.name).join(', ')||'—']]){
    const name=document.createElement('dt'), detail=document.createElement('dd');
    name.textContent=key;detail.textContent=value;list.append(name,detail);
  }
  element.replaceChildren(list);
}

function drawGauge() {
  const report=run.report;
  const cpu=resource==='cpu';
  const label=cpu?'CPU REQUEST REDUCTION':'MEMORY REQUEST REDUCTION';
  let saved='—', percent='', progress=0, latency='';
  let source=['connecting','observing','testing'].includes(run.phase)?phaseNames[run.phase]:'Waiting for Fansy measurements';
  if(report){
    const index=cpu?0:1;
    const before=report.resources[index],after=report.resources[index+2];
    const change=100*(before-after)/before;
    const historical=!el('stale-report').hidden;
    const applied=run.phase==='complete';
    source=historical?'Historical comparison':applied?'Applied and verified':report.passed?'Tested candidate':'Blocked comparison';
    saved=formatter(before-after)+(cpu?'m':' MiB');
    percent=formatter(Math.abs(change))+'% '+(change<0?'above':'below')+' baseline';
    progress=.75*Math.max(0,Math.min(100,change));
    const p95=applied?run.verification?.latency:report.candidate?.latency;
    if(Number.isFinite(p95))latency=formatter(p95,2)+' ms p95';
  }
  for(const [id,text] of [['gauge-label',label],['gauge',saved],['gauge-percent',percent],['hero-source',source],['hero-latency',latency]]){
    const value=el(id);
    if(value.textContent!==text)value.textContent=text;
  }
  el('hero-latency').hidden=!latency;
  document.querySelector('.dial').style.setProperty('--amount',progress+'%');
  document.querySelectorAll('[data-resource]').forEach(button=>{
    const selected=button.dataset.resource===resource;
    button.classList.toggle('selected',selected);button.setAttribute('aria-pressed',String(selected));
  });
}

function drawReport(report) {
  const key=report?.created_at||'empty';
  if(key===reportKey)return;
  reportKey=key;
  el('report-area').hidden=!report;
  el('evidence-empty').hidden=Boolean(report);
  if(!report)return;
  const [bc,bm,ac,am]=report.resources;
  const b=report.baseline, a=report.candidate, cost=report.estimated_cost;
  el('test-rate').textContent=report.rate+' requests / second';
  el('savings').textContent=formatter(cost.savings_percent)+'%';
  el('dollars').textContent='$'+formatter(cost.before_hourly*730,2)+' → $'+formatter(cost.after_hourly*730,2)+' per month in modeled reservation cost.';
  const delta=a.latency-b.latency;
  el('verdict').textContent=report.passed?
    'Passed · '+formatter(100*a.requests/b.requests)+'% of baseline traffic served. p95 '+(delta<=0?'fell':'rose')+' by '+formatter(Math.abs(delta),2)+' ms.':
    'Blocked · '+report.error;
  el('verdict').classList.toggle('failed',!report.passed);
  const values=[['CPU request',formatter(bc)+'m',formatter(ac)+'m'],['Memory request',formatter(bm)+' MiB',formatter(am)+' MiB'],
    ['Client p95',formatter(b.latency,2)+' ms',formatter(a.latency,2)+' ms'],
    ['Requests served',formatter(b.requests),formatter(a.requests)],['HTTP failures',formatter(100*b.errors,2)+'%',formatter(100*a.errors,2)+'%'],
    ['Dropped iterations',b.dropped,a.dropped]];
  if(Number.isFinite(b.throughput)&&Number.isFinite(a.throughput))
    values.splice(4,0,['Actual rate',formatter(b.throughput)+' req/s',formatter(a.throughput)+' req/s']);
  el('metrics').replaceChildren(...values.map(([label,...row])=>{
    const tr=document.createElement('tr'), th=document.createElement('th');
    th.scope='row';th.textContent=label;tr.append(th);
    row.forEach(value=>{tr.insertCell().textContent=value;});return tr;
  }));
  el('before').href=grafana(report.windows.baseline);
  el('after').href=grafana(report.windows.candidate);
  if(document.querySelector('.replay').open)loadTrace();
}

function drawRun(data) {
  run=data.target==='fansy'?data:{phase:'ready'};
  const phase=run.phase;
  const measuring=['connecting','observing','testing'].includes(phase);
  const emptyMessage=measuring?
    'Reserve is collecting evidence. The comparison appears here when the test finishes.':
    'Connect Fansy in Reserve and run the traffic script from the terminal.';
  if(el('evidence-empty').textContent!==emptyMessage)el('evidence-empty').textContent=emptyMessage;
  el('phase').textContent=phaseNames[phase]||phase;
  el('note').textContent=run.note||'Waiting for a Fansy experiment.';
  el('run-id').textContent=run.id ? run.id.slice(0,8) : '';
  const current=stages.findIndex(([id])=>id===phase);
  el('steps').replaceChildren(...stages.map(([id,label],index)=>{
    const row=document.createElement('li');row.textContent=label;
    if(index<current || phase==='complete')row.className='done';
    else if(id===phase)row.className='active';
    return row;
  }));
  const verified=phase==='complete' && run.verification;
  el('sync-note').textContent=verified?
    'Argo CD revision '+run.revision.slice(0,12)+' · '+formatter(verified.requests)+' requests at '+formatter(verified.latency,2)+' ms p95.':'';
  const retry=phase==='failed' && run.report?.passed;
  const waitingForApproval=['review','restored'].includes(phase)||retry;
  const before=run.cluster_before;
  const stale=Boolean(waitingForApproval && before && liveCluster && (before.uid!==liveCluster.uid ||
    before.image!==liveCluster.image || before.requests.cpu!==liveCluster.requests.cpu ||
    before.requests.memory!==liveCluster.requests.memory));
  el('stale-report').hidden=!stale;
  el('approve').hidden=stale || !run.report?.passed || !waitingForApproval;
  el('approve').disabled=sending;
  el('approve').textContent=phase==='restored'?'Reapply changes ↗':'Apply changes ↗';
  el('rollback').hidden=phase!=='complete';
  el('rollback').disabled=sending;
  el('after-live').hidden=!verified || !run.verification_window;
  if(!el('after-live').hidden)el('after-live').href=grafana(run.verification_window);
  clusterCard(el('cluster-before'),run.cluster_before,'Waiting for a run.');
  clusterCard(el('cluster-after'),verified?run.cluster_after:null,'Waiting for approval and verification.');
  drawGauge();
  drawReport(run.report);
}

async function loadTrace() {
  if(!run.report)return;
  const key=run.report.created_at+'-'+el('trace-metric').value;
  if(key===traceKey){drawTrace();return;}
  traceKey=key;series={};drawTrace();
  try {
    const data=await api('/api/trace/lab/'+el('trace-metric').value);
    if(key===traceKey){series=data;drawTrace();}
  } catch {el('trace-readout').textContent='No live samples are available for this window.';}
}

function drawTrace() {
  const canvas=el('trace'),context=canvas.getContext('2d');
  const width=canvas.clientWidth,height=canvas.clientHeight;
  if(!width||!height)return;
  const scale=window.devicePixelRatio||1;
  canvas.width=width*scale;canvas.height=height*scale;context.scale(scale,scale);
  const lines=[series.baseline||[],series.candidate||[]];
  const points=lines.flat();
  const maxT=Math.max(1,...points.map(([time])=>time)),maxV=Math.max(.001,...points.map(([,value])=>value))*1.05;
  const left=62,right=width-8,bottom=height-13;
  const x=t=>left+t/maxT*(right-left),y=v=>bottom-v/maxV*(bottom-15);
  const unit={cpu:'m',memory:'MiB',latency:'ms'}[el('trace-metric').value];
  for(let tick=0;tick<=3;tick++){
    const value=maxV*tick/3;context.strokeStyle='#364047';context.beginPath();context.moveTo(left,y(value));context.lineTo(right,y(value));context.stroke();
    if(points.length){context.fillStyle='#a4abb3';context.fillText(formatter(value)+' '+unit,2,y(value)+4);}
  }
  el('scrubber').disabled=!points.length;
  if(!points.length){el('trace-time').textContent='';el('trace-readout').textContent='No samples for the selected windows.';return;}
  const second=Math.round(maxT*Number(el('scrubber').value)/100);
  el('trace-time').textContent=second+' s';
  const readings=lines.map((line,i)=>{
    context.lineWidth=2;context.strokeStyle=i?'#9cbcf8':'#aebbd1';context.setLineDash(i?[]:[5,3]);context.beginPath();
    line.forEach(([t,v],j)=>j?context.lineTo(x(t),y(v)):context.moveTo(x(t),y(v)));context.stroke();context.setLineDash([]);
    const closest=line.reduce((best,point)=>!best||Math.abs(point[0]-second)<Math.abs(best[0]-second)?point:best,null);
    return (i?'Candidate ':'Baseline ')+(closest&&Math.abs(closest[0]-second)<=5?formatter(closest[1],2)+' '+unit:'—');
  });
  context.strokeStyle='#73839d';context.lineWidth=1;context.beginPath();context.moveTo(x(second),15);context.lineTo(x(second),bottom);context.stroke();
  el('trace-readout').textContent=readings.join(' / ');
}

async function control(action) {
  if(sending)return;
  const token=el('credential').value.trim();
  if(!token){el('error').textContent='Enter your reviewer token.';el('credential').focus();return;}
  sending=true;drawRun(run);el('error').textContent='';
  try {drawRun(await api('/api/'+action+'/'+run.id,{method:'POST',headers:{Authorization:'Bearer '+token}}));}
  catch(error){el('error').textContent=error.message;}
  finally {sending=false;drawRun(run);refreshCluster();}
}

async function refresh() {
  try{drawRun(await api('/api/session'));}catch{el('phase').textContent='Disconnected';}
}
async function refreshCluster(){
  try{liveCluster=await api('/api/fansy/cluster');clusterCard(el('cluster-live'),liveCluster);if(run.phase)drawRun(run);}
  catch(error){el('cluster-live').textContent=error.message;}
}
try{el('credential').value=JSON.parse(sessionStorage.getItem('reserve.workspace.v2'))?.token||'';}catch{}
el('approve').onclick=()=>control('approve');
el('rollback').onclick=()=>control('rollback');
el('refresh-cluster').onclick=refreshCluster;
el('copy-kubectl').onclick=async()=>{
  try{await navigator.clipboard.writeText(el('cluster-command').textContent);el('copy-kubectl').textContent='Copied';}
  catch{el('copy-kubectl').textContent='Select command to copy';}
};
el('export').onclick=()=>{
  if(!run.report)return;
  const href=URL.createObjectURL(new Blob([JSON.stringify(run.report,null,2)],{type:'application/json'}));
  const link=document.createElement('a');link.href=href;link.download='fansy-validation.json';link.click();
  setTimeout(()=>URL.revokeObjectURL(href),1000);
};
document.querySelectorAll('[data-resource]').forEach(button=>button.onclick=()=>{resource=button.dataset.resource;drawGauge();});
if('IntersectionObserver' in window){
  const hero=document.querySelector('.hero');
  const visibility=new IntersectionObserver(([entry])=>{hero.classList.toggle('motion-paused',!entry.isIntersecting);});
  visibility.observe(hero);
}
document.querySelector('.replay').addEventListener('toggle',event=>{if(event.currentTarget.open)loadTrace();});
el('scrubber').addEventListener('input',drawTrace);
el('trace-metric').addEventListener('change',loadTrace);
new ResizeObserver(drawTrace).observe(el('trace'));
refresh().then(()=>{document.body.dataset.ready='true';});
refreshCluster();
setInterval(refresh,4000);
setInterval(refreshCluster,15000);
