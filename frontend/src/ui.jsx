import {useState} from 'react';
import {Activity, ArrowRight, Clipboard, GitPullRequest, Layers3, Terminal, Workflow} from 'lucide-react';

export const stages = [
  {id:'rex', label:'Connect via REX', detail:'Cluster & data', icon:Terminal, explanation:'Connect to a Kubernetes context and select a namespace, deployment, and container.'},
  {id:'analyze', label:'Analyze', detail:'Usage, right-size, blockers', icon:Activity, explanation:'Read Prometheus measurements and size requests against observed demand and safety checks.'},
  {id:'compare', label:'Compare (k6 / Grafana)', detail:'Validate performance', icon:Workflow, explanation:'Compare matched load tests for request volume, tail latency, and HTTP failures.'},
  {id:'prepare', label:'Prepare PR (GitHub / REX)', detail:'Generate & review changes', icon:GitPullRequest, explanation:'Preview the YAML change and open a pull request with the REX CLI.'},
  {id:'deploy', label:'Deploy (Argo CD)', detail:'Sync & monitor', icon:Layers3, explanation:'Check the revision, health, and sync state reported by Argo CD.'},
];

export const labels = {cpu:'CPU', memory:'Memory'};
const shortNumber = new Intl.NumberFormat('en-US', {maximumFractionDigits:1});
export const fmt = value => Number.isFinite(value) ? shortNumber.format(value) : '—';
export const amount = (value,key) => Number.isFinite(value) ? fmt(value)+(key==='cpu'?'m':' MiB') : '—';
export const date = (value, options) => value ? new Date(value).toLocaleString('en-US', options) : '—';
export const internal = page => '#'+page;
export const route = () => location.hash.slice(1).split('?')[0] || 'overview';

export function validLink(value) {
  try {
    const url = new URL(value);
    return ['http:','https:'].includes(url.protocol) && !url.username && !url.password ? url.href : null;
  } catch { return null; }
}

export function grafanaLink(settings, report, phase) {
  if (!settings || !report?.windows?.[phase]) return null;
  const url = new URL(settings);
  const {start,end}=report.windows[phase];
  url.searchParams.set('from',Date.parse(start));
  url.searchParams.set('to',Date.parse(end));
  return url.href;
}

export function Card({title,icon:Icon,action,children,className=''}) {
  return <section className={'card '+className}>
    {title && <header className="card-title">{Icon && <Icon size={16}/>}<h2>{title}</h2>{action && <div className="card-action">{action}</div>}</header>}
    <div className="card-body">{children}</div>
  </section>;
}

export function Row({label,children}) {
  return <div className="data-row"><dt>{label}</dt><dd>{children}</dd></div>;
}

export function Badge({tone='',children}) {
  return <span className={'badge '+tone}>{children}</span>;
}

export function Status({tone='',children}) {
  return <span className={'status '+tone}><i aria-hidden="true"/>{children}</span>;
}

export function Field({label,children,...props}) {
  return <label className="field">{label}{children || <input {...props}/>}</label>;
}

export function Segments({label,values,value,onChange}) {
  return <div className="segments" role="group" aria-label={label}>{values.map(item=>
    <button key={item} type="button" aria-pressed={item===value} onClick={()=>onChange(item)}>{item}</button>)}</div>;
}

export function Command({value}) {
  const [feedback,setFeedback]=useState(null);
  return <div className="command"><code>{value}</code><button className="button small" type="button" onClick={async()=>{
    try { await navigator.clipboard.writeText(value); setFeedback({value,text:'Copied'}); }
    catch {setFeedback({value,text:'Select text to copy'});}
  }}><Clipboard size={14}/>{feedback?.value===value ? feedback.text : 'Copy'}</button></div>;
}

export function Empty({children,action,label}) {
  return <div className="empty"><p>{children}</p>{action && <a className="button" href={internal(action)}>{label}<ArrowRight size={15}/></a>}</div>;
}

export function ResourceRows({resources,proposed}) {
  return <dl className="resource-rows">{Object.entries(labels).map(([key,label])=>{
    const resource=resources?.[key];
    const next=proposed?.[key] ?? resource?.proposed;
    const change=resource?.current>0 && Number.isFinite(next) ? Math.round(100*(next-resource.current)/resource.current) : null;
    return <Row key={key} label={label+' request'}><span>{amount(resource?.current,key)}</span><ArrowRight size={12}/>
      <b className={change===null ? '' : change>0 ? 'warning-text' : 'mint'}>{amount(next,key)}</b>
      {change!==null && change!==0 && <Badge tone={change<0?'good':'warn'}>{change>0?'+':''}{change}%</Badge>}</Row>;
  })}</dl>;
}
