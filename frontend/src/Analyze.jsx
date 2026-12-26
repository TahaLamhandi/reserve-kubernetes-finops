import {useEffect, useMemo, useState} from 'react';
import {animate, motion, useMotionValue, useReducedMotion, useTransform} from 'framer-motion';
import {Activity, ArrowUpRight, CircleAlert, GitPullRequest, Layers3, Leaf, Target} from 'lucide-react';
import Topology, {viewObjects} from './Topology.jsx';
import {Badge, Card, Field, ResourceRows, Row, Status, amount, date, fmt, labels} from './ui.jsx';

export function validDraft(report,draft) {
  if(!report?.resources) return {proposed:{},errors:{}};
  const proposed={},errors={};
  for(const [key,r] of Object.entries(report.resources)){
    const input=draft[key]?.trim();
    const value=input?Number(input):r.proposed;
    const low=Math.min(r.proposed,r.current), high=Math.max(r.proposed,r.current);
    if(input && (!Number.isInteger(value) || value<low || value>high)){
      errors[key]='Use a whole number between '+fmt(low)+' and '+fmt(high)+'.';
    }
    proposed[key]=errors[key]?r.proposed:value;
  }
  return {proposed,errors};
}

export function opportunity(report,proposed) {
  if(!report || !Object.values(report.resources).every(resource=>resource.observed))return null;
  if(!report.pricing)return {monthly:report.monthly_estimate};
  const {pricing,replicas,resources}=report;
  const cost=requests=>requests.cpu*pricing.cpu_core_hour/1000+requests.memory*pricing.memory_gib_hour/1024;
  const current=cost({cpu:resources.cpu.current,memory:resources.memory.current});
  const delta=current-cost(proposed);
  return {monthly:delta*replicas*pricing.hours_per_month,percent:100*delta/current};
}

export function localEvidence(ws) {
  if(!ws.isLab || ws.lab?.report?.workload !== 'demo/reserve-lab')return null;
  return ws.lab.report;
}

export function currentComparison(ws,draft) {
  if(ws.comparison)return ws.comparison;
  const evidence=localEvidence(ws);
  if(!evidence?.resources || !ws.report)return null;
  const {proposed}=validDraft(ws.report,draft);
  const expected=[ws.report.resources.cpu.current,ws.report.resources.memory.current,proposed.cpu,proposed.memory];
  return evidence.resources.every((value,index)=>value===expected[index]) ? evidence : null;
}

export function observedDeployment(ws) {
  const result=localEvidence(ws);
  return Boolean(result?.passed && ws.lab?.verification && ws.lab.phase==='complete' &&
    ws.argo?.revision===ws.lab.revision && ws.argo?.manages_workload && ws.report &&
    result.resources[2]===ws.report.resources.cpu.current && result.resources[3]===ws.report.resources.memory.current);
}

function Spark({metric,report,resource}) {
  const points=report?.history?.[metric] || [];
  const [focus,setFocus]=useState(null);
  const lo=report?.start ?? points[0]?.[0];
  const hi=report?.end ?? points.at(-1)?.[0];
  const max=Math.max(1,...points.map(point=>point[1]),resource?.current||0);
  const y=value=>53-value/max*45;
  const x=time=>31+(time-lo)/Math.max(1,hi-lo)*310;
  let line='',last=null;
  for(const [time,value] of points){
    const gap=last!==null && time-last>1.5*(report?.step||15);
    line+=(last===null||gap?'M':' L')+x(time).toFixed(1)+','+y(value).toFixed(1);
    last=time;
  }
  const point=focus===null?null:points[Math.round(focus*(points.length-1))];
  const dateFormat=report?.hours>=24?{month:'short',day:'numeric'}:{hour:'2-digit',minute:'2-digit'};
  return <section className="metric">
    <div className="metric-title"><b>{labels[metric]} ({metric==='cpu'?'millicores':'MiB'})</b>
      <span>Avg <strong>{fmt(resource?.average)}</strong> &nbsp; P95 <strong>{fmt(resource?.p95)}</strong></span></div>
    {points.length ? <>
      <div className="chart" onPointerMove={event=>{const bounds=event.currentTarget.getBoundingClientRect();
        setFocus(Math.min(1,Math.max(0,(event.clientX-bounds.left)/bounds.width)));}} onPointerLeave={()=>setFocus(null)}>
        <svg role="img" aria-label={labels[metric]+' mean observed usage per reporting replica over time'} viewBox="0 0 346 60" preserveAspectRatio="none">
          {[[8,max],[30,max/2],[53,0]].map(([level,value])=><g key={level}><path d={'M30 '+level+'H342'} className="chart-grid"/>
            <text x="0" y={level+3}>{fmt(value)}</text></g>)}
          {Number.isFinite(resource?.current) && <path className="chart-request" d={'M30 '+y(resource.current)+'H342'}/>}
          <path className="chart-line" d={line} key={report.end+'-'+metric}/>
          {point && <><path className="chart-cross" d={'M'+x(point[0])+' 8V53'}/><circle cx={x(point[0])} cy={y(point[1])} r="3" fill="var(--mint)"/></>}
        </svg>
      </div>
      <div className="chart-caption">{point ? <span>{date(point[0]*1000,{hour:'2-digit',minute:'2-digit',second:'2-digit'})} · {amount(point[1],metric)}</span> :
        <><span>{date(lo*1000,dateFormat)}</span><span>{date(hi*1000,dateFormat)}</span></>}</div>
    </> : <p className="small-empty">No complete replica samples in this window.</p>}
    </section>;
}

export function Savings({result}) {
  const percent=Number.isFinite(result?.percent);
  const target=percent?result.percent:result?.monthly??0;
  const progress=useMotionValue(target);
  const reduced=useReducedMotion();
  const label=useTransform(progress,value=>percent?fmt(value)+'%':'$'+fmt(value)+'/mo');
  useEffect(()=>{
    if(reduced){progress.set(target);return;}
    const animation=animate(progress,target,{duration:.36});
    return ()=>animation.stop();
  },[target,reduced,progress]);
  if(!result)return <span className="muted">Awaiting evidence</span>;
  return <b className={result.monthly<0?'warning-text':'mint'}
    title={'Estimated '+(result.monthly<0?'additional cost':'savings')+' of $'+fmt(Math.abs(result.monthly))+' per month'}>
    <motion.span>{label}</motion.span>
  </b>;
}

function Findings({report}) {
  const blocked=report && Object.values(report.resources).some(value=>value.blocked || !value.observed);
  return <>
    {report ? <Status tone={blocked?'warn':'good'}>{blocked?'Review required':'Measurement checks passed'}</Status> : <Status>Analysis pending</Status>}
    {report?.findings?.length>0 && <ul className="findings">{report.findings.map(item=><li key={item}>{item}</li>)}</ul>}
    {report && !report.findings.length && <p className="subtext">No blockers reported for this observation.</p>}
  </>;
}

function PanelAction({page,label}) {
  return <a className="icon-button card-shortcut" href={'#'+page} aria-label={label} title={label}><ArrowUpRight size={14}/></a>;
}

export function PolicyView({report}) {
  return <div className="page-grid">
    <Card title="Workload checks" icon={CircleAlert}><Findings report={report}/>
      {report && <dl>{Object.entries(report.resources).map(([key,item])=><Row label={labels[key]+' coverage'} key={key}>
        {item.coverage??'—'}% · {item.samples} samples · {item.fresh?'recent data':'freshness check required'}
      </Row>)}</dl>}
    </Card>
    <Card title="Recommendation policy" icon={Target}><ul className="findings">
      <li>REX needs at least 20 samples per replica, 70% coverage, and recent data.</li>
      <li>Proposals include headroom for historical peaks and supported forecasts.</li>
      <li>REX checks readiness, HPA and VPA configuration, configured limits, and OOM events.</li>
      <li>Resource edits must stay between the configured and recommended requests.</li>
    </ul></Card>
  </div>;
}

export default function Analyze({ws,draft,onDraft}) {
  const {container,report,topology,selection,workloads,workload,pending,errors,argo}=ws;
  const [scope,setScope]=useState('Cluster');
  const [mode,setMode]=useState('Current');
  const [detail,setDetail]=useState(false);
  const {proposed,errors:editErrors}=validDraft(report,draft);
  const result=opportunity(report,proposed);
  const eligible=report && Object.entries(report.resources).some(([key,r])=>r.observed && !r.blocked && r.current!==proposed[key]);
  const evidence=currentComparison(ws,draft);
  const saved=localEvidence(ws);
  const observed=observedDeployment(ws);
  const modes=['Current',...(report && Object.values(report.resources).every(r=>r.observed)?['Recommended','Compare']:[]),...(observed?['Observed After']:[])];
  const shown=modes.includes(mode)?mode:'Current';
  const allocation=useMemo(()=> report && {
    current:{cpu:report.resources.cpu.current,memory:report.resources.memory.current},
    proposed,
    usage:{cpu:report.resources.cpu.average,memory:report.resources.memory.average},
  },[report,draft]);
  const objects=useMemo(()=>viewObjects(scope,topology,workloads||[],selection,allocation),[scope,topology,workloads,selection,allocation]);
  const notes=useMemo(()=>[...(topology?.notes||[]),...(errors.topology?[errors.topology]:[])],[topology,errors.topology]);
  const select=item=>{
    if(item.kind==='Namespace'){
      if(item.name!==selection.namespace){onDraft({});ws.connect({...selection,namespace:item.name,workload:'',container:''});}
      setScope('Namespace');
    }
    if(item.kind==='Deployment'){
      if(item.name!==selection.workload){onDraft({});ws.chooseWorkload(item.name);}
      setScope('Workload');
    }
  };
  return <div className="analyze-grid">
    <div className="analysis-side left-column">
      <Card title="Workload overview">
        <dl>
          <Row label="Namespace">{selection.namespace}</Row>
          <Row label="Replicas">{workload?.replicas ?? '—'}</Row>
          <Row label="Strategy">{workload?.strategy || '—'}</Row>
          <Row label="Image"><span className="truncate" title={container?.image}>{container?.image || '—'}</span></Row>
          <Row label="Labels"><span className="labels" title={Object.entries(workload?.labels||{}).map(([key,value])=>key+'='+value).join('\n')}>
            {Object.entries(workload?.labels||{}).slice(0,2).map(([key,value])=><Badge key={key} tone="neutral">{key.replace(/^app\.kubernetes\.io\//,'')}={value}</Badge>)}
            {Object.keys(workload?.labels||{}).length>2 && <Badge>+{Object.keys(workload.labels).length-2}</Badge>}
            {Object.keys(workload?.labels||{}).length===0 && '—'}</span></Row>
        </dl>
      </Card>
      <Card title="Resource usage (per pod)" className="usage-card">
        <Spark metric="cpu" report={report} resource={report?.resources?.cpu}/>
        <Spark metric="memory" report={report} resource={report?.resources?.memory}/>
        {errors.analyze && <p className="alert" role="alert">{errors.analyze}</p>}
        {!report && !pending.analyze && <button className="button small" onClick={()=>ws.analyze()}>Read metrics</button>}
      </Card>
      <Card title="Recommendation" icon={Target}>
        <ResourceRows resources={report?.resources} proposed={proposed}/>
        <dl><Row label="Estimated savings"><Savings result={result}/></Row></dl>
        <div className="card-buttons">
          {eligible?<a className="button primary" href="#prepare"><GitPullRequest size={15}/> Apply to PR</a>:<button className="button primary" disabled><GitPullRequest size={15}/> Apply to PR</button>}
          <button className="button" aria-expanded={detail} onClick={()=>setDetail(value=>!value)}>View details</button>
        </div>
        {detail && <div className="detail-box">
          {report && <div className="form-columns">{Object.entries(labels).map(([key,label])=><div key={key}>
            <Field label={'Draft '+label+' ('+(key==='cpu'?'m':'MiB')+')'} value={draft[key]??''}
              type="number" step="1" min="1" placeholder={String(report.resources[key].proposed)}
              onChange={event=>{onDraft({...draft,[key]:event.target.value});setScope('Workload');setMode('Compare');}}/>
            {editErrors[key] && <p className="alert" role="alert">{editErrors[key]}</p>}
          </div>)}</div>}
          <Findings report={report}/><a href="#policies" className="inline-link">Open policies <ArrowUpRight size={13}/></a>
        </div>}
      </Card>
    </div>
    <Topology selection={selection} objects={objects} scopes={['Cluster','Namespace','Workload']} scope={scope} onScope={setScope}
      modes={modes} mode={shown} onMode={setMode} onObject={select} onContainer={name=>{if(name!==selection.container){onDraft({});ws.chooseContainer(name);}}}
      notes={notes} loading={pending.topology}/>
    <div className="analysis-side right-column">
      <Card title="Optimization summary" icon={Leaf}>
        <ResourceRows resources={report?.resources} proposed={proposed}/>
        <dl><Row label="Potential savings"><Savings result={result}/></Row></dl>
      </Card>
      <Card title="Blocker / status" icon={CircleAlert}>
        <Findings report={report}/>
        <a className="panel-link" href="#policies">View policy <ArrowUpRight size={14}/></a>
      </Card>
      <Card title="GitOps readiness" icon={GitPullRequest} action={<PanelAction page="prepare" label="Prepare pull request"/>}>
        <dl><Row label="Proposal"><Status tone={eligible?'good':''}>{eligible?'Ready to review':'Awaiting eligible change'}</Status></Row>
          <Row label="Resource changes">{report ? Object.keys(proposed).filter(key=>proposed[key]!==report.resources[key].current).length : '—'}</Row>
          <Row label="Target revision"><span className="truncate">{argo?.target || 'Check Argo CD'}</span></Row></dl>
      </Card>
      <Card title="Testing & comparison" icon={Activity}>
        <dl><Row label="k6 tests"><Status tone={evidence?.passed?'good':evidence?'bad':''}>{evidence?(evidence.passed?'Passed':'Failed'):'Awaiting results'}</Status></Row>
          <Row label="Source">{ws.comparison?'Imported summaries':evidence?'Reserve Lab':saved?'Saved lab run available':'—'}</Row></dl>
        <a className="panel-link" href="#compare">View comparison <ArrowUpRight size={14}/></a>
      </Card>
      <Card title="Deployment (Argo CD)" icon={Layers3} action={<PanelAction page="deploy" label="Track deployment"/>}>
        <dl><Row label="Health"><Status tone={argo?.health==='Healthy'?'good':''}>{argo?.health || 'Unchecked'}</Status></Row>
          <Row label="Sync status"><Status tone={argo?.sync==='Synced'?'good':''}>{argo?.sync || 'Unchecked'}</Status></Row>
          <Row label="Last sync">{date(argo?.last_sync)}</Row></dl>
      </Card>
    </div>
  </div>;
}
