import {useEffect, useRef, useState} from 'react';
import {createRoot} from 'react-dom/client';
import {MotionConfig, motion, useReducedMotion} from 'framer-motion';
import {Activity, ArrowRight, ArrowUpRight, Box, ChevronDown, ChevronRight, CircleCheck, GitPullRequest,
  Home, Layers3, Link2, LogOut, RefreshCw, Server, Settings as SettingsIcon, ShieldCheck, Terminal} from 'lucide-react';
import Analyze, {currentComparison, observedDeployment, opportunity, PolicyView, Savings, validDraft} from './Analyze.jsx';
import {Compare, Connect, defaultGit, Deploy, Prepare, Settings} from './Flows.jsx';
import Showcase from './Showcase.jsx';
import useWorkspace from './useWorkspace.js';
import {Badge, Card, Empty, ResourceRows, Row, Status, route, stages} from './ui.jsx';
import './style.css';

const allowed=new Set(['overview','rex','analyze','compare','prepare','deploy','recommendations','integrations','policies','settings']);
const subnav=[['analyze','Analyze'],['compare','Compare'],['prepare','Prepare PR'],['deploy','Deploy']];
const observationOptions=[['0.1','Last 6 minutes'],['1','Last hour'],['6','Last 6 hours'],['24','Last 24 hours'],['72','Last 3 days'],['168','Last 7 days']];

function ReserveMark() {
  return <div className="cube-logo" aria-hidden="true"><i/><i/><i/></div>;
}

function NavItem({href,label,icon:Icon,active}) {
  return <a className={active?'selected':''} href={href} aria-current={active?'page':undefined}>{Icon&&<Icon size={16}/>}<span>{label}</span></a>;
}

function Sidebar({page,ws}) {
  return <aside className="sidebar">
    <a className="brand" href="#overview" aria-label="Reserve overview"><ReserveMark/><span>RESERVE</span></a>
    <nav aria-label="Reserve navigation">
      <NavItem href="#overview" label="Overview" icon={Home} active={page==='overview'}/>
      <details className="nav-group" open>
        <summary><Activity size={16}/><span>Optimizations</span><ChevronDown size={13}/></summary>
        <div>
          <NavItem href="#analyze" label="Workloads" active={page==='analyze'}/>
          <NavItem href="#recommendations" label="Recommendations" active={page==='recommendations'}/>
          <NavItem href="/lab#evidence" label="Runs"/>
          <NavItem href="#prepare" label="Pull Requests" active={page==='prepare'}/>
        </div>
      </details>
      <hr/>
      <NavItem href="#rex" label="Clusters" icon={Server} active={page==='rex'}/>
      <NavItem href="#integrations" label="Integrations" icon={Link2} active={page==='integrations'}/>
      <NavItem href="#policies" label="Policies" icon={ShieldCheck} active={page==='policies'}/>
      <NavItem href="#settings" label="Settings" icon={SettingsIcon} active={page==='settings'}/>
    </nav>
    <div className="sidebar-foot">
      <Status tone={ws.workloads?'good':''}>REX · {ws.workloads?'Connected':ws.authenticated?'Authenticated':'Offline'}</Status>
      {ws.workloads && <small title={ws.selection.context}>{ws.selection.context}</small>}
    </div>
  </aside>;
}

function Workflow({ws,page,previewed,draft}) {
  const progress={
    rex:ws.workloads!==null,
    analyze:Boolean(ws.report),
    compare:Boolean(currentComparison(ws,draft)?.passed),
    prepare:previewed,
    deploy:observedDeployment(ws),
  };
  return <header className="topbar"><nav aria-label="Optimization workflow">
    {stages.map((stage,i)=><div className="step-slot" key={stage.id}>
      <a href={'#'+stage.id} className={'step'+(page===stage.id?' active':'')} aria-current={page===stage.id?'step':undefined}>
        <span className="step-icon">{progress[stage.id]&&page!==stage.id?<CircleCheck size={17}/>:<stage.icon size={17}/>}</span>
        <span><b>{i+1}. {stage.label}</b><small>{stage.detail}</small></span>
      </a>{i<stages.length-1 && <ArrowRight className="step-arrow" size={13}/>}
    </div>)}
  </nav>
    {ws.authenticated ? <button className="icon-button sign-out" title="Lock REX session" aria-label="Lock REX session" onClick={ws.signOut}><LogOut size={17}/></button>
      : <a href="#rex" className="icon-button sign-out" aria-label="Unlock REX" title="Unlock REX"><Terminal size={17}/></a>}
  </header>;
}

function WorkloadHeader({ws,page,onDraft}) {
  const {selection,workloads,workload,pending}=ws;
  return <header className="workload-header">
    <div className="breadcrumb"><span>Optimizations</span><ChevronRight size={13}/><a href="#analyze">Workloads</a><ChevronRight size={13}/><strong>{selection.workload}</strong></div>
    <div className="workload-title">
      <h1><Box size={25}/> {selection.workload}</h1>
      <Badge tone="neutral">Deployment</Badge>
      <Badge tone="neutral">{selection.container}</Badge>
      <span className="context-stamp"><Server size={14}/>{selection.context}</span>
      <div className="workload-controls">
        {workloads?.length>1 && <select aria-label="Switch deployment" value={selection.workload}
          onChange={event=>{onDraft({});ws.chooseWorkload(event.target.value);}}>
          {workloads.map(item=><option key={item.id||item.name}>{item.name}</option>)}</select>}
        {workload?.containers.length>1 && <select aria-label="Switch container" value={selection.container}
          onChange={event=>{onDraft({});ws.chooseContainer(event.target.value);}}>
          {workload.containers.map(item=><option key={item.name}>{item.name}</option>)}</select>}
        <select aria-label="Observation time range" value={selection.hours} onChange={event=>{
          const hours=event.target.value;
          ws.setObservation('hours',hours);
          ws.analyze({...selection,hours});
        }}>{!observationOptions.some(option=>option[0]===selection.hours)&&<option value={selection.hours}>Last {selection.hours} hours</option>}
        {observationOptions.map(([value,label])=><option key={value} value={value}>{label}</option>)}</select>
        <select aria-label="Analyze auto-refresh" value={ws.settings.refresh} onChange={event=>ws.setSettings(p=>({...p,refresh:event.target.value}))}>
          <option value="0">Paused</option><option value="30">30s</option><option value="60">60s</option>
        </select>
        <button className="icon-button" title="Refresh workload data" aria-label="Refresh workload data" disabled={pending.analyze||pending.topology}
          onClick={()=>{ws.analyze();ws.refreshTopology();}}><RefreshCw size={15} className={pending.analyze?'spinning':''}/></button>
      </div>
    </div>
    <nav className="workload-tabs" aria-label="Workload operations">{subnav.map(([id,label])=>
      <a key={id} href={'#'+id} aria-current={page===id?'page':undefined}>{label}</a>)}</nav>
  </header>;
}

function Recommendations({report,draft}) {
  const {proposed}=validDraft(report,draft);
  return <Card title="Workload recommendation" icon={Activity}>{report ? <>
    <ResourceRows resources={report.resources} proposed={proposed}/>
    <dl><Row label="Estimated reservation savings"><Savings result={opportunity(report,proposed)}/></Row></dl>
    <div className="card-buttons"><a href="#analyze" className="button">Analyze <ArrowRight size={14}/></a>
      <a href="#prepare" className="button primary"><GitPullRequest size={15}/> Prepare PR</a></div>
  </> : <Empty action="rex" label="Select a workload">Run an analysis to review resource recommendations.</Empty>}</Card>;
}

function App() {
  const [page,setPage]=useState(route);
  const [drafts,setDrafts]=useState({});
  const [gitForms,setGitForms]=useState({});
  const ws=useWorkspace();
  const latest=useRef(ws);
  const reduced=useReducedMotion();
  latest.current=ws;
  const active=allowed.has(page)?page:'overview';
  const open=['overview','rex'].includes(active) || ws.authenticated ? active : 'rex';
  const workloadKey=[ws.selection.context,ws.selection.profile,ws.selection.namespace,ws.selection.workload,ws.selection.container].join('/');
  const draft=drafts[workloadKey] || {};
  const git=gitForms[workloadKey] || {...defaultGit,application:ws.selection.workload||''};
  const onDraft=next=>{
    setDrafts(previous=>({...previous,[workloadKey]:next}));
    if(git.previewed)setGitForms(previous=>({...previous,[workloadKey]:{...git,previewed:false}}));
  };
  const onGit=(key,value)=>setGitForms(previous=>({...previous,[workloadKey]:{...git,previewed:false,[key]:value}}));
  const navigate=next=>{location.hash=next;setPage(next);};

  useEffect(()=>{
    const onHash=()=>{if(!['journey','main-workspace'].includes(route()))setPage(route());};
    addEventListener('hashchange',onHash);
    return ()=>removeEventListener('hashchange',onHash);
  },[]);
  useEffect(()=>{
    if(active!=='analyze' || !ws.authenticated || !ws.workload || !Number(ws.settings.refresh))return;
    const timer=setInterval(()=>{
      const state=latest.current;
      if(!document.hidden && !state.pending.analyze && !state.pending.topology && state.selection.container){
        state.analyze();
        state.refreshTopology();
      }
    },Number(ws.settings.refresh)*1000);
    return ()=>clearInterval(timer);
  },[active,ws.authenticated,workloadKey,ws.workload?.name,ws.settings.refresh]);

  const hasWorkload=Boolean(ws.workload && ws.selection.container);
  const subpage=subnav.some(([id])=>id===open);
  const heading={rex:'Connect via REX',analyze:'Analyze',compare:'Compare performance',prepare:'Prepare pull request',
    deploy:'Deployment tracking',recommendations:'Recommendations',integrations:'Integrations',policies:'Policies',settings:'Settings'}[open];
  let content;
  if(open==='rex')content=<Connect ws={ws} navigate={navigate}/>;
  else if(subpage&&!hasWorkload)content=<Card title="Select a workload"><Empty action="rex" label="Connect via REX">Choose a Kubernetes namespace, Deployment, and container first.</Empty></Card>;
  else if(open==='analyze')content=<Analyze ws={ws} draft={draft} onDraft={onDraft}/>;
  else if(open==='compare')content=<Compare ws={ws}/>;
  else if(open==='prepare')content=<Prepare ws={ws} draft={draft} onDraft={onDraft} git={git} onGit={onGit}/>;
  else if(open==='deploy')content=<Deploy ws={ws} git={git} onGit={onGit}/>;
  else if(open==='recommendations')content=<Recommendations report={ws.report} draft={draft}/>;
  else if(open==='policies')content=<PolicyView report={ws.report}/>;
  else content=<Settings ws={ws} integrations={open==='integrations'}/>;

  if(open==='overview')return <MotionConfig reducedMotion="user"><Showcase/></MotionConfig>;

  return <MotionConfig reducedMotion="user"><div className="workspace">
    <a className="skip" href="#main-workspace">Skip to workspace</a>
    <Sidebar page={open} ws={ws}/>
    <div className="work-area">
      <Workflow ws={ws} page={open} previewed={git.previewed} draft={draft}/>
      <main id="main-workspace" tabIndex={-1} className={'main-workspace '+(open==='overview'?'public-view':'')}>
        {subpage && hasWorkload ? <WorkloadHeader ws={ws} page={open} onDraft={onDraft}/> : heading && <h1 className="page-title">{heading}</h1>}
        <motion.div key={open} className="page-content" initial={reduced?false:{opacity:.65,y:4}} animate={{opacity:1,y:0}} transition={{duration:.17}}>{content}</motion.div>
      </main>
    </div>
  </div></MotionConfig>;
}

createRoot(document.getElementById('root')).render(<App/>);
