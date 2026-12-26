import {lazy, Suspense, useEffect, useMemo, useRef, useState} from 'react';
import {Activity, ArrowDown, ArrowRight, ArrowUpRight, Box, Check, ExternalLink, RotateCcw, Server, Terminal} from 'lucide-react';
import {SceneBoundary} from './Topology.jsx';
import {Command, Field, Status} from './ui.jsx';
import './showcase.css';

const simulation = '.\\.venv\\Scripts\\python.exe scripts/run-fansy-traffic.py';
const tokenCommand = '.\\scripts\\rex.cmd token';
const Network = lazy(() => import('./Network.jsx'));
const palette = {
  signal:'#2864da', idle:'#668ec4', edge:'#7796c5', orbit:'#718eb8',
  selected:'#2c4976', stack:'#2e4772', emitter:'#3569bf', light:'#6ca1ff',
  trim:'#7587a6', shadowOpacity:.22,
};
const example = ['API gateway','Storefront','Checkout','Catalogue','Inventory','Search','Orders','Payments','Delivery','Telemetry'].map((name,index)=>({
  id:'example-'+index, name, kind:'Illustrative instance', selected:index===1,
}));

function Infrastructure({live}) {
  const host = useRef(null);
  const [visible, setVisible] = useState(true);
  const [reduced, setReduced] = useState(() => matchMedia('(prefers-reduced-motion: reduce)').matches);
  const [scope, setScope] = useState('overview');
  const [focus, setFocus] = useState(null);
  const [hover, setHover] = useState(null);
  const [reset, setReset] = useState(0);
  const showLive = scope === 'live' && live;
  const objects = useMemo(() => showLive ? live.pods.map(pod => ({
    id:pod.name, name:pod.name, kind:'Pod', status:pod.ready ? 'Ready' : pod.phase,
  })) : example, [showLive, live]);
  const selected = objects.find(item => item.id === (hover || focus));

  useEffect(() => {
    const motion = matchMedia('(prefers-reduced-motion: reduce)');
    const change = event => setReduced(event.matches);
    motion.addEventListener('change', change);
    const observer = new IntersectionObserver(([entry]) => setVisible(entry.isIntersecting));
    observer.observe(host.current);
    return () => { motion.removeEventListener('change', change); observer.disconnect(); };
  }, []);

  function resetView() {
    setFocus(null);
    setHover(null);
    setReset(value => value + 1);
  }

  const fallback = <div className="showcase-scene-status"><Box size={30}/><p>{objects.length} {showLive ? 'Fansy pods' : 'illustrative instances'}</p><span>Select an instance below for details.</span></div>;
  return <figure ref={host} className="showcase-scene">
    <div className="showcase-canvas">
      <SceneBoundary fallback={fallback}><Suspense fallback={<div className="showcase-scene-status">Loading Kubernetes visualization…</div>}>
        <Network objects={objects} focus={focus} mode="Current" onPick={item=>setFocus(item.id)} onHover={item=>setHover(item?.id)}
          onFallback={fallback} zoom={0.3} reset={reset} reduced={reduced} visible={visible} palette={palette}/>
      </Suspense></SceneBoundary>
      {selected && <div className="showcase-scene-detail"><strong>{selected.name}</strong><span>{selected.status || selected.kind}</span>
        {showLive && <small>{live.requests.cpu} CPU · {live.requests.memory} RAM</small>}
      </div>}
    </div>
    <figcaption className="showcase-scene-tools">
      {live ? <select aria-label="Visualization source" value={scope} onChange={event=>{setScope(event.target.value);resetView();}}>
        <option value="overview">Architecture illustration</option><option value="live">Live Fansy pods</option>
      </select> : <span>Architecture illustration</span>}
      <div><select aria-label="Select infrastructure instance" value={objects.some(item=>item.id===focus) ? focus : ''} onChange={event=>setFocus(event.target.value || null)}>
        <option value="">Select instance</option>{objects.map(item=><option key={item.id} value={item.id}>{item.name}</option>)}
      </select><button type="button" title="Reset view" aria-label="Reset infrastructure view" onClick={resetView}><RotateCcw size={14}/></button></div>
    </figcaption>
  </figure>;
}

function savedCredential() {
  try {return JSON.parse(sessionStorage.getItem('reserve.workspace.v2'))?.token || '';}
  catch {return '';}
}

async function request(path, options) {
  const response=await fetch(path,{cache:'no-store',...options});
  const data=await response.json();
  if(!response.ok)throw new Error(typeof data.detail==='string'?data.detail:'The local Reserve service is unavailable.');
  return data;
}

const runLabels = {connecting:'Connecting',observing:'Sampling live traffic',testing:'Testing candidate',review:'Ready to review',
  deploying:'Applying changes',complete:'Applied and verified',restored:'Baseline restored',blocked:'Review blocked',failed:'Run failed'};

export default function Showcase() {
  const [connection,setConnection]=useState(null);
  const [cluster,setCluster]=useState(null);
  const [run,setRun]=useState(null);
  const [token,setToken]=useState(savedCredential);
  const [working,setWorking]=useState(false);
  const [error,setError]=useState('');
  const linked=Boolean(connection?.connected);
  const storeRun=run?.target==='fansy' ? run : null;
  const live=cluster || connection?.cluster;

  useEffect(()=>{
    let active=true;
    request('/api/fansy/connection').then(data=>{if(active)setConnection(data);}).catch(()=>{});
    const refresh=()=>request('/api/session').then(data=>{if(active)setRun(data);}).catch(()=>{});
    refresh();
    const timer=setInterval(refresh,5000);
    return ()=>{active=false;clearInterval(timer);};
  },[]);

  useEffect(()=>{
    if(!linked)return;
    let active=true;
    const refresh=()=>request('/api/fansy/cluster').then(data=>{if(active)setCluster(data);}).catch(()=>{});
    refresh();
    const timer=setInterval(refresh,15000);
    return ()=>{active=false;clearInterval(timer);};
  },[linked]);

  async function connect(event) {
    event.preventDefault();
    const secret=token.trim();
    setWorking(true);setError('');
    try {
      const data=await request('/api/fansy/connect',{method:'POST',headers:{Authorization:'Bearer '+secret}});
      setConnection(data);
      setCluster(data.cluster);
      try {
        const current=JSON.parse(sessionStorage.getItem('reserve.workspace.v2')) || {};
        sessionStorage.setItem('reserve.workspace.v2',JSON.stringify({...current,token:secret}));
      } catch { /* Connection remains available with tab storage disabled. */ }
    } catch(failure){setError(failure.message);}
    finally{setWorking(false);}
  }

  return <div className="showcase">
    <header className="showcase-nav"><div className="showcase-wrap">
      <a className="showcase-brand" href="/experience/"><Box size={20}/> RESERVE</a>
      <nav aria-label="Primary navigation"><a href="#connect">Connect</a><a href="/lab">Lab</a></nav>
      <a className="showcase-store" href="http://localhost:8000" target="_blank" rel="noreferrer">Open Fansy <ArrowUpRight size={15}/></a>
    </div></header>
    <main className="showcase-wrap">
      <section className="showcase-hero">
        <div className="showcase-intro">
          <p className="showcase-kicker">Kubernetes FinOps</p>
          <h1>RESERVE</h1>
          <p>Give Kubernetes workloads the CPU and memory they need. Verify performance under the same traffic before applying a change.</p>
          <div className="showcase-actions"><a className="button primary" href="#connect">{linked?'Open workspace':'Connect Fansy'} <ArrowDown size={15}/></a>
            <a href="/lab#evidence" className="showcase-link">View results <ArrowRight size={14}/></a></div>
        </div>
        <Infrastructure live={live}/>
      </section>
      <section id="connect" className="showcase-workspace" aria-labelledby="workspace-heading">
        <div className="showcase-heading"><div><p className="showcase-kicker">Workspace / Fansy</p><h2 id="workspace-heading">Connect a workload</h2></div>
          <Status tone={linked?'good':''}>{linked?'Cluster connected':'Awaiting connection'}</Status></div>
        <div className="showcase-task">
          <div className="task-icon"><Server size={18}/></div>
          <div className="task-content">
            <h3>1. Connect the store</h3>
            <p>Reserve reads the Fansy deployment and its current requests from your local Kubernetes cluster.</p>
            {linked ? <>
              <dl className="showcase-facts">
                <div><dt>Context</dt><dd>{connection.context}</dd></div>
                <div><dt>Namespace</dt><dd>{connection.namespace}</dd></div>
                <div><dt>Deployment</dt><dd>{connection.deployment}</dd></div>
                <div><dt>Requests</dt><dd>{live.requests.cpu} CPU · {live.requests.memory} memory</dd></div>
              </dl>
              <a href="/lab#headlamp" className="showcase-link">View the cluster in Headlamp <ArrowUpRight size={14}/></a>
              <details><summary>Reconnect Fansy</summary><form onSubmit={connect} className="showcase-auth">
                {!savedCredential() && <Command value={tokenCommand}/>}
                <Field label="Local reviewer token" type="password" autoComplete="off" value={token} onChange={event=>setToken(event.target.value)} required/>
                <button type="submit" className="button" disabled={working}>{working?'Checking…':'Reconnect Fansy'}</button>
              </form></details>
            </> : <form onSubmit={connect} className="showcase-auth">
              <dl className="showcase-facts"><div><dt>Context</dt><dd>kind-witness</dd></div><div><dt>Namespace</dt><dd>demo</dd></div><div><dt>Deployment</dt><dd>fansy</dd></div></dl>
              <Command value={tokenCommand}/>
              <Field label="Local reviewer token" type="password" autoComplete="off" value={token} onChange={event=>setToken(event.target.value)} required/>
              <button type="submit" disabled={working} className="button primary">{working?'Connecting…':'Connect Fansy'} <ArrowRight size={15}/></button>
            </form>}
            {error&&<p className="alert" role="alert">{error}</p>}
          </div>
        </div>
        <div className="showcase-task">
          <div className="task-icon"><Terminal size={18}/></div>
          <div className="task-content">
            <h3>2. Run the traffic script</h3>
            <p>From the project folder, run the command below. k6 browses the catalogue, opens products, and prices carts at 10 requests per second. Reserve records the baseline and repeats the same load on an isolated candidate.</p>
            <Command value={simulation}/>
            <p className="task-note">{storeRun ? (runLabels[storeRun.phase]||storeRun.phase)+' · '+storeRun.note : 'Allow roughly 12 minutes for observation and comparison.'}</p>
          </div>
        </div>
        <div className="showcase-task">
          <div className="task-icon"><Activity size={18}/></div>
          <div className="task-content">
            <h3>3. Review and apply</h3>
            <p>Open the Lab to compare Grafana windows, measured performance, and Kubernetes requests. <strong>Apply changes</strong> updates the live store only after you review a passing test.</p>
            <a className={storeRun?.phase==='review'?'button primary':'button'} href="/lab#evidence">Open Lab results {storeRun?.phase==='review'?<Check size={15}/>:<ArrowRight size={15}/>}</a>
          </div>
        </div>
      </section>
    </main>
    <footer className="showcase-wrap showcase-footer"><span>Reserve · Fansy demo</span><a href="#rex">Advanced REX workspace <ExternalLink size={13}/></a></footer>
  </div>;
}
