import {useState} from 'react';
import {motion} from 'framer-motion';
import {ArrowRight, Clipboard, GitPullRequest, Terminal} from 'lucide-react';

const runner = '.\\scripts\\rex.cmd';
const quote = value => "'" + String(value).replaceAll("'", "''") + "'";
const amount = (num, key) => Number(num).toLocaleString('en-US', {maximumFractionDigits:2}) + (key==='cpu' ? ' m' : ' MiB');

function Command({value}) {
  const [label,setLabel] = useState('Copy');
  return <div className="command"><code><b>$</b> {value}</code><button type="button" title={label}
    onClick={async()=>{try {await navigator.clipboard.writeText(value);setLabel('Copied');} catch {setLabel('Select the command to copy');}}}>
    <Clipboard size={15}/><span>{label}</span>
  </button></div>;
}

function Input({label,...props}) {
  return <label className="field">{label}<input {...props}/></label>;
}

export default function Console() {
  const [token,setToken] = useState('');
  const [contexts,setContexts] = useState([]);
  const [chosen,setChosen] = useState('');
  const [namespace,setNamespace] = useState('default');
  const [workloads,setWorkloads] = useState([]);
  const [workload,setWorkload] = useState('');
  const [container,setContainer] = useState('');
  const [hours,setHours] = useState('24');
  const [port,setPort] = useState('9090');
  const [report,setReport] = useState(null);
  const [pending,setPending] = useState('');
  const [output,setOutput] = useState('Unlock REX to load the contexts on this computer.');
  const [error,setError] = useState('');
  const [argo,setArgo] = useState('');
  const [argons,setArgons] = useState('argocd');
  const [status,setStatus] = useState(null);
  const [repo,setRepo] = useState('');
  const [manifest,setManifest] = useState('');
  const [mode,setMode] = useState('manifest');
  const [base,setBase] = useState('main');
  const [cpu,setCPU] = useState('');
  const [memory,setMemory] = useState('');
  const [checks,setChecks] = useState(null);
  const [baselinePath,setBaselinePath] = useState('');
  const [candidatePath,setCandidatePath] = useState('');
  const context = contexts[Number(chosen)];
  const cluster = {...context,namespace:namespace.trim()};
  const clusterFlags = context ? ' --context '+quote(context.context)+' --namespace '+quote(cluster.namespace)+' --profile '+context.profile : '';
  const measureFlags = clusterFlags+' --workload '+quote(workload)+' --container '+quote(container)+' --hours '+Number(hours)+' --prometheus-port '+Number(port);
  const pr = runner+' propose'+measureFlags+' --argo-app '+quote(argo)+' --argo-namespace '+quote(argons)+
    ' --base '+quote(base)+' --mode '+mode+' --repo '+quote(repo)+' --manifest '+quote(manifest)+
    (cpu ? ' --cpu '+quote(cpu) : '')+(memory ? ' --memory '+quote(memory) : '')+
    (baselinePath && candidatePath ? ' --baseline '+quote(baselinePath)+' --candidate '+quote(candidatePath) : '');

  function reset() {
    setWorkloads([]);setWorkload('');setContainer('');setReport(null);setStatus(null);
  }
  function chooseContext(data,index) {
    setChosen(index);
    const witness = data[Number(index)]?.profile==='witness';
    setNamespace(witness ? 'demo' : 'default');
    setHours(witness ? '0.1' : '24');
  }
  async function request(path, body, handle) {
    if(pending) return;
    setPending(path);setError('');
    try {
      const res = await fetch('/api/rex/'+path, {method:body?'POST':'GET', headers:{Authorization:'Bearer '+token.trim(),
        ...(body ? {'Content-Type':'application/json'} : {})}, body:body ? JSON.stringify(body) : undefined});
      const payload = await res.json();
      if(!res.ok) throw new Error(typeof payload.detail==='string' ? payload.detail : 'Check the form values.');
      handle(payload);
    } catch (err) {setError(err.message);}
    finally {setPending('');}
  }
  function connect() {
    reset();
    request('connect', cluster, rows => {
      setWorkloads(rows);setWorkload(rows[0]?.name || '');setContainer(rows[0]?.containers[0]?.name || '');
      setOutput(rows.length ? 'Connected. Found '+rows.length+' deployment'+(rows.length===1?'':'s')+' in '+cluster.namespace+'.'
        : 'Connected. No Deployments found in '+cluster.namespace+'.'+
          (cluster.profile==='witness' && cluster.namespace!=='demo' ? ' Use the demo namespace for the bundled workloads.' : ' Choose the namespace that contains your application.'));
    });
  }
  const containers = workloads.find(row=>row.name===workload)?.containers || [];
  const displayedReport = report && report.workload===workload && report.container===container;
  const eligible = displayedReport && Object.values(report.resources).every(r=>r.observed) &&
    Object.values(report.resources).some(r=>r.current!==r.proposed);
  async function compare(event) {
    event.preventDefault();
    const files = new FormData(event.currentTarget);
    try {
      const rows = await Promise.all(['baseline','candidate'].map(async key=>{
        const file = files.get(key);
        if (!file?.size || file.size>2_000_000) throw new Error('Choose two k6 summary JSON files under 2 MB.');
        const m = JSON.parse(await file.text()).metrics;
        const row = [m.http_reqs.count,m.http_req_duration['p(95)'],m.http_req_failed.value,m.dropped_iterations?.count || 0];
        if (row.some(x=>!Number.isFinite(x) || x<0)) throw new Error('The report has invalid metrics.');
        return row;
      }));
      const [b,a]=rows;
      const passed=rows.every(row=>row[0]>=100 && row[1]<500 && row[2]<.01 && row[3]===0) && a[0]>=b[0]*.99 && a[1]<=b[1]*1.1;
      setChecks({rows,passed});
    } catch(err) {setChecks({error:err.message});}
  }

  return <motion.div initial={{opacity:0,y:16}} animate={{opacity:1,y:0}} className="consoleBox">
    <div className="consoleHeader"><span><Terminal size={17}/> REX / Kubernetes terminal</span><span className="consoleLamp"><i/> Local operator</span></div>
    <div className="consoleBody">
      <Command value={runner+' token'}/>
      <p>Run the command from the project folder and paste the copied token. REX uses this computer’s Kubernetes credentials.</p>
      <form className="inputRow" onSubmit={e=>{e.preventDefault();reset();setContexts([]);setChosen('');
        request('contexts',null,data=>{setContexts(data);const demo=data.findIndex(item=>item.profile==='witness' && item.context===data[0].context);
          chooseContext(data,data.length?String(demo < 0 ? 0 : demo):'');setOutput(data.length ? 'Choose a context and namespace.' : 'No contexts found. Configure kubectl first.');});}}>
        <Input label="REX access token" type="password" autoComplete="off" value={token} onChange={e=>setToken(e.target.value)} required/>
        <button className="button small" disabled={Boolean(pending)}>Load contexts <ArrowRight size={15}/></button>
      </form>
      {contexts.length>0 && <>
        <div className="inputRow">
          <label className="field">Kubernetes context<select aria-label="Kubernetes context" value={chosen} onChange={e=>{chooseContext(contexts,e.target.value);reset();}}>
            {contexts.map((item,i)=><option key={item.profile+item.context} value={i}>{item.context} · {item.profile}</option>)}
          </select></label>
          <Input label="Namespace" value={namespace} onChange={e=>{setNamespace(e.target.value);reset();}}/>
          <button className="button small" type="button" disabled={!namespace.trim() || Boolean(pending)} onClick={connect}>Connect <ArrowRight size={15}/></button>
        </div>
        <Command value={runner+' connect'+clusterFlags}/>
      </>}
      {workloads.length>0 && <>
        <div className="inputRow">
          <label className="field">Deployment<select aria-label="Deployment" value={workload} onChange={e=>{const next=e.target.value;setReport(null);setWorkload(next);setContainer(workloads.find(row=>row.name===next).containers[0]?.name||'');}}>
            {workloads.map(item=><option key={item.name}>{item.name}</option>)}</select></label>
          <label className="field">Container<select aria-label="Container" value={container} onChange={e=>{setReport(null);setContainer(e.target.value);}}>
            {containers.map(item=><option key={item.name}>{item.name}</option>)}</select></label>
          <Input label="Observation hours" type="number" min=".1" max="168" step="any" value={hours} onChange={e=>{setReport(null);setHours(e.target.value);}}/>
          <Input label="Prometheus localhost port" type="number" min="1" max="65535" value={port} onChange={e=>{setReport(null);setPort(e.target.value);}}/>
          <button className="button small" type="button" disabled={!container || Boolean(pending)} onClick={()=>request('analyze',{
            ...cluster,workload,container,hours:Number(hours),prometheus_port:Number(port)}, data=>{setReport(data);setOutput('Prometheus analysis finished.');})}>Analyze</button>
        </div>
        <p>{context?.profile==='witness'
          ? 'The lab launcher forwards Prometheus to 9090. The six-minute demo window may need time to fill after a rollout.'
          : 'Keep your selected cluster’s Prometheus port-forward open in a separate terminal.'}</p>
        <Command value={runner+' analyze'+measureFlags}/>
      </>}
      <div className="terminalOutput" role="status">{pending ? 'Running '+pending+'…' : output}</div>
      {error && <p className="error" role="alert">{error}</p>}
      {displayedReport && <section className="resultPanel">
        <h3>Resource recommendation</h3>
        <div className="resourceCards">{Object.entries(report.resources).map(([key,r])=>
          <article key={key}><small>{key==='cpu'?'CPU':'MEMORY'} REQUEST</small><strong>{amount(r.current,key)} <span>→</span> {amount(r.proposed,key)}</strong>
          <div className="requestBar" aria-hidden="true"><i style={{width:(100*r.proposed/Math.max(r.current,r.proposed))+'%'}}/></div>
          <p>{r.observed ? 'P95 '+amount(r.p95,key)+' · Peak '+amount(r.peak,key)+' · '+r.samples+' samples per least-observed replica' :
            'Insufficient measurement history'+(r.coverage===undefined?'':' · '+r.coverage+'% of the chosen window sampled. Needs 70% coverage, 20 samples per replica and recent data.')}</p>
          {r.forecast && <p>Next hour demand forecast {amount(r.forecast,key)}</p>}</article>)}</div>
        <p>{report.replicas} replicas · {report.hours} hours · {new Intl.NumberFormat('en-US',{style:'currency',currency:'USD'}).format(Math.abs(report.monthly_estimate))}
          {report.monthly_estimate < 0 ? ' estimated added monthly reservation cost' : ' estimated monthly reservation savings'}</p>
        {report.findings.length>0 && <ul>{report.findings.map(line=><li key={line}>{line}</li>)}</ul>}
        <details><summary>Compare your staging load tests</summary>
          <p>Use the same k6 scenario and traffic window on both configurations. Import the JSON summaries from <code>k6 run --summary-export</code>.</p>
          <form className="inputRow" onSubmit={compare}><Input label="Baseline k6 summary" type="file" name="baseline" accept=".json" required/>
          <Input label="Candidate k6 summary" type="file" name="candidate" accept=".json" required/><button className="button small">Compare tests</button></form>
          {checks && (checks.error ? <p className="error" role="alert">{checks.error}</p> :
            <p role="status"><b>{checks.passed?'Performance gates passed.':'Performance gates failed.'}</b> Client p95 {checks.rows[0][1].toFixed(2)} → {checks.rows[1][1].toFixed(2)} ms · Requests {checks.rows[0][0]} → {checks.rows[1][0]} · HTTP failures {(checks.rows[0][2]*100).toFixed(2)}% → {(checks.rows[1][2]*100).toFixed(2)}%</p>)}
        </details>
        <details><summary><GitPullRequest size={16}/> Prepare a GitHub pull request</summary>
          <p>REX validates the Argo source and previews the YAML diff. Run the submit command when you’re ready to send it to your team.</p>
          <div className="inputRow"><Input label="Argo application" value={argo} onChange={e=>{setStatus(null);setArgo(e.target.value);}}/>
            <Input label="Argo namespace" value={argons} onChange={e=>{setStatus(null);setArgons(e.target.value);}}/>
            <button className="button secondary small" disabled={!argo||!argons||Boolean(pending)} onClick={()=>request('status',{...cluster,namespace:argons,application:argo},setStatus)}>Check Argo status</button>
          </div>
          {status && <p role="status">Auto-sync {status.automated?'enabled':'disabled'} · {status.sync || 'Unknown sync'} · {status.health || 'Unknown health'}{status.revision && ' · '+status.revision.slice(0,12)}</p>}
          <div className="inputRow"><Input label="Local Git checkout" value={repo} onChange={e=>setRepo(e.target.value)} placeholder="C:\\projects\\orders"/>
            <Input label="Argo-tracked YAML path" value={manifest} onChange={e=>setManifest(e.target.value)} placeholder="k8s/deployment.yaml"/>
            <Input label="Target branch" value={base} onChange={e=>setBase(e.target.value)}/>
            <label className="field">Source<select value={mode} onChange={e=>setMode(e.target.value)}><option value="manifest">Deployment manifest</option><option value="helm">Helm values</option></select></label>
          </div>
          <div className="inputRow"><Input label="Baseline JSON path (optional)" value={baselinePath} onChange={e=>setBaselinePath(e.target.value)}/>
            <Input label="Candidate JSON path (optional)" value={candidatePath} onChange={e=>setCandidatePath(e.target.value)}/></div>
          <div className="inputRow"><Input label="Reviewed CPU request (optional)" value={cpu} onChange={e=>setCPU(e.target.value)} placeholder="300m"/>
            <Input label="Reviewed memory request (optional)" value={memory} onChange={e=>setMemory(e.target.value)} placeholder="384Mi"/></div>
          <p>Leave request overrides blank to use the measured recommendation. Overrides must fall between the current request and the recommendation.</p>
          {eligible && repo && manifest && argo && argons && base && Boolean(baselinePath)===Boolean(candidatePath) &&
            <><small>PREVIEW THE DIFF</small><Command value={pr}/><small>OPEN THE PULL REQUEST</small><Command value={pr+' --submit'}/></>}
          {!eligible && <p>Complete an observation with eligible resource changes to generate a proposal.</p>}
        </details>
      </section>}
    </div>
  </motion.div>;
}
