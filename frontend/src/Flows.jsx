import {useState} from 'react';
import {Activity, ArrowRight, ArrowUpRight, Boxes, CircleCheck, FileDiff, GitPullRequest, Layers3, Link2, RefreshCw, Terminal} from 'lucide-react';
import {localEvidence, observedDeployment, validDraft} from './Analyze.jsx';
import {Badge, Card, Command, Empty, Field, ResourceRows, Row, Status, amount, date, fmt, grafanaLink, validLink} from './ui.jsx';

const runner='.\\scripts\\rex.cmd';
const quote=value=>"'"+String(value).replaceAll("'","''")+"'";
const defaults={application:'',argoNamespace:'argocd',repo:'',manifest:'',mode:'manifest',base:'main',baseline:'',candidate:''};

function ErrorText({children}) {
  return children ? <p className="alert" role="alert">{children}</p> : null;
}

async function readFile(file,max) {
  if(!file?.size || file.size>max)throw new Error('Select a file under '+fmt(max/1000)+' KB.');
  return file.text();
}

export function Connect({ws,navigate}) {
  const [token,setToken]=useState('');
  const [query,setQuery]=useState('');
  const {selection,contexts,workloads,workload,topology,pending,errors}=ws;
  const context=contexts.findIndex(item=>item.context===selection.context && item.profile===selection.profile);
  const filtered=workloads?.filter(item=>item.name.toLowerCase().includes(query.toLowerCase()))||[];
  const clustered=selection.profile==='witness';
  const connectFlags=' --context '+quote(selection.context)+' --namespace '+quote(selection.namespace)+' --profile '+quote(selection.profile);
  const analyzeFlags=connectFlags+' --workload '+quote(selection.workload)+' --container '+quote(selection.container)+
    ' --hours '+quote(selection.hours)+' --prometheus-port '+quote(selection.port);
  return <div className="page-grid">
    <Card title={ws.authenticated?'Kubernetes connection':'Authenticate with REX'} icon={Terminal}>
      {!ws.authenticated ? <form className="form-flow" onSubmit={async event=>{event.preventDefault();if(await ws.unlock(token.trim()))setToken('');}}>
        <p>Run this command from the Reserve project to copy the local reviewer token.</p>
        <Command value={runner+' token'}/>
        <Field label="REX access token" value={token} onChange={e=>setToken(e.target.value)} type="password" autoComplete="off" required/>
        <ErrorText>{errors.unlock}</ErrorText>
        <div><button className="button primary" disabled={pending.unlock}>{pending.unlock?'Authenticating…':'Load Kubernetes contexts'} <ArrowRight size={15}/></button></div>
      </form> : <form className="form-flow" onSubmit={event=>{event.preventDefault();setQuery('');ws.connect();}}>
        <Status tone="good">REX authenticated</Status>
        {contexts.length===0 ? <p>No Kubernetes contexts were found. Configure your local kubeconfig and sign in again.</p> :
          <>
            <Field label="Kubernetes context"><select aria-label="Kubernetes context" value={context}
              onChange={event=>ws.chooseContext(contexts[Number(event.target.value)])}>{contexts.map((item,index)=>
              <option key={item.profile+'-'+item.context} value={index}>{item.context} · {item.profile}</option>)}</select></Field>
            <Field label="Namespace" value={selection.namespace} onChange={event=>ws.chooseNamespace(event.target.value.trim())}
              list="rex-namespaces" required/>
            <datalist id="rex-namespaces">{topology?.namespaces?.map(item=><option key={item.id} value={item.name}/>)}</datalist>
            <div><button className="button primary" disabled={!selection.context||!selection.namespace||pending.connect}>
              {pending.connect?'Reading deployments…':'Connect'} <ArrowRight size={15}/></button></div>
          </>}
        <ErrorText>{errors.connect}</ErrorText>
        {workloads?.length===0 && <p className="subtext">Connected. No Deployments were found in {selection.namespace}.</p>}
        {selection.context && <details><summary>REX connection command</summary><Command value={runner+' connect'+connectFlags}/></details>}
      </form>}
    </Card>
    <Card title="Workload and observation" icon={Boxes}>
      {workloads?.length ? <form className="form-flow" onSubmit={event=>{event.preventDefault();navigate('analyze');ws.analyze();}}>
        <Field label="Filter deployments" type="search" value={query} onChange={event=>setQuery(event.target.value)} placeholder="Search this namespace"/>
        <div className="form-columns">
          <Field label="Deployment"><select aria-label="Deployment" value={selection.workload} onChange={event=>ws.chooseWorkload(event.target.value)}>
            {filtered.map(item=><option key={item.id||item.name}>{item.name}</option>)}
            {!filtered.some(item=>item.name===selection.workload) && <option value={selection.workload}>{selection.workload} (selected)</option>}
          </select></Field>
          <Field label="Container"><select aria-label="Container" value={selection.container} onChange={event=>ws.chooseContainer(event.target.value)}>
            {workload?.containers.map(item=><option key={item.name}>{item.name}</option>)}</select></Field>
          <Field label="Observation hours" type="number" min=".1" max="168" step="any" required value={selection.hours}
            onChange={event=>ws.setObservation('hours',event.target.value)}/>
          <Field label="Prometheus localhost port" type="number" min="1" max="65535" required value={selection.port}
            onChange={event=>ws.setObservation('port',event.target.value)}/>
        </div>
        <p className="subtext">{clustered?'The witness launcher forwards Prometheus to port 9090. Allow fresh samples to collect after a rollout.':'Keep the context’s Prometheus port-forward open while analyzing.'}</p>
        {selection.container && <details><summary>REX analysis command</summary><Command value={runner+' analyze'+analyzeFlags}/></details>}
        <div><button className="button primary" disabled={!selection.container||pending.analyze}>Analyze resources <Activity size={14}/></button></div>
      </form> : <Empty>Connect a namespace to select a Deployment and container.</Empty>}
    </Card>
  </div>;
}

const measures=[
  {key:'latency',name:'p95 latency',format:v=>fmt(v)+' ms'},
  {key:'requests',name:'Requests served',format:fmt},
  {key:'errors',name:'HTTP error rate',format:v=>fmt(v*100)+'%'},
  {key:'dropped',name:'Dropped iterations',format:fmt},
];

export function Compare({ws}) {
  const [fileError,setFileError]=useState('');
  const labReport=localEvidence(ws);
  const result=ws.comparison||labReport;
  const rows=result && Number.isFinite(result.baseline.throughput) && Number.isFinite(result.candidate.throughput)
    ? [...measures,{key:'throughput',name:'Throughput',format:value=>fmt(value)+' req/s'}]:measures;
  const grafana=validLink(ws.settings.grafana)||(ws.isLab?'http://localhost:3000/d/reserve-lab-finops':null);
  const paired=ws.comparison?null:labReport;
  return <div className="page-grid compare-grid">
    <Card title="Import k6 summaries" icon={Activity}>
      <form className="form-flow" onSubmit={async event=>{
        event.preventDefault();setFileError('');
        const files=new FormData(event.currentTarget);
        try {
          const [baseline,candidate]=await Promise.all(['baseline','candidate'].map(async key=>JSON.parse(await readFile(files.get(key),2_000_000))));
          await ws.compare(baseline,candidate);
        } catch(error){setFileError(error.message);}
      }}>
        <p>Export one JSON summary from each run with <code>k6 run --summary-export</code>. Use the same workload, rate, and test duration.</p>
        <Field label="Baseline k6 summary" name="baseline" type="file" accept=".json,application/json" required/>
        <Field label="Candidate k6 summary" name="candidate" type="file" accept=".json,application/json" required/>
        <ErrorText>{fileError||ws.errors.compare}</ErrorText>
        <div><button className="button primary" disabled={ws.pending.compare}>{ws.pending.compare?'Comparing…':'Compare tests'} <ArrowRight size={15}/></button></div>
      </form>
    </Card>
    <Card title="Performance comparison" icon={Activity}
      action={result&&<Badge tone={result.passed?'good':'bad'}>{result.passed?'Passed':'Failed'}</Badge>}>
      {result ? <>
        <p className="subtext">{ws.comparison?'Imported k6 summaries':'Saved Reserve Lab comparison'}</p>
        {paired?.resources && <p className="subtext">Tested requests {amount(paired.resources[0],'cpu')} / {amount(paired.resources[1],'memory')}
          {' → '}{amount(paired.resources[2],'cpu')} / {amount(paired.resources[3],'memory')}</p>}
        <table className="data-table"><thead><tr><th>Metric</th><th>Baseline</th><th>Candidate</th></tr></thead>
          <tbody>{rows.map(item=><tr key={item.key}><th scope="row">{item.name}</th>
            <td>{item.format(result.baseline[item.key])}</td><td>{item.format(result.candidate[item.key])}</td></tr>)}</tbody></table>
        <div className="compare-bars">{['latency','requests'].map(key=>{
          const chart=measures.find(item=>item.key===key);
          const max=Math.max(1,result.baseline[key],result.candidate[key]);
          return <div key={key}><b>{chart.name}</b>{['baseline','candidate'].map(phase=><div key={phase} className={phase}>
            <i style={{width:(result[phase][key]/max*100)+'%'}}/></div>)}</div>;
        })}</div>
        <ErrorText>{result.reason || result.error}</ErrorText>
      </> : <Empty>Import paired test evidence to check latency, traffic, and HTTP errors.</Empty>}
      {grafana ? <div className="card-buttons">
        {paired ? <>
          <a className="button" href={grafanaLink(grafana,paired,'baseline')} target="_blank" rel="noreferrer">Grafana before <ArrowUpRight size={14}/></a>
          <a className="button" href={grafanaLink(grafana,paired,'candidate')} target="_blank" rel="noreferrer">Grafana after <ArrowUpRight size={14}/></a>
        </> : <a className="button" href={grafana} target="_blank" rel="noreferrer">Open Grafana <ArrowUpRight size={14}/></a>}
      </div> : <a href="#integrations" className="inline-link">Configure Grafana link <ArrowRight size={14}/></a>}
      {paired && <p className="subtext">Historical panels depend on Prometheus retention. Saved k6 summaries are shown above.</p>}
    </Card>
  </div>;
}

export function Prepare({ws,draft,onDraft,git,onGit}) {
  const {selection,report,pending,errors,comparison,argo}=ws;
  const [diff,setDiff]=useState(null);
  const [fileError,setFileError]=useState('');
  const {proposed,errors:requestErrors}=validDraft(report,draft);
  const signature=JSON.stringify([selection,proposed,git.mode]);
  const eligible=report && Object.values(report.resources).every(resource=>resource.observed) &&
    Object.entries(report.resources).some(([key,r])=>!r.blocked && r.current!==proposed[key]);
  const valid=eligible && !Object.keys(requestErrors).length;
  const filled=['application','argoNamespace','repo','manifest','base'].every(key=>git[key].trim()) && Boolean(git.baseline)===Boolean(git.candidate);
  const checked=argo?.name===git.application && argo?.namespace===git.argoNamespace;
  const ready=checked && argo?.automated && argo?.manages_workload && argo?.github_source &&
    ['HEAD',git.base,'refs/heads/'+git.base].includes(argo.target||'HEAD') && comparison?.passed!==false;
  const flags={
    context:selection.context,namespace:selection.namespace,profile:selection.profile,workload:selection.workload,
    container:selection.container,hours:selection.hours,'prometheus-port':selection.port,'argo-app':git.application,
    'argo-namespace':git.argoNamespace,base:git.base,mode:git.mode,repo:git.repo,manifest:git.manifest,
    ...(draft.cpu?.trim()?{cpu:proposed.cpu+'m'}:{}),...(draft.memory?.trim()?{memory:proposed.memory+'Mi'}:{}),
    ...(git.baseline&&git.candidate?{baseline:git.baseline,candidate:git.candidate}:{}),
  };
  const command=runner+' propose'+Object.entries(flags).map(([key,value])=>' --'+key+' '+quote(value)).join('');
  return <div className="page-grid prepare-grid">
    <Card title="Proposed resource requests" icon={GitPullRequest}>
      {!report ? <Empty action="analyze" label="Analyze workload">Generate a recommendation before preparing a change.</Empty> :
        <div className="form-flow">
          <ResourceRows resources={report.resources} proposed={proposed}/>
          <div className="form-columns">{['cpu','memory'].map(key=><div key={key}>
            <Field label={key==='cpu'?'Proposed CPU (millicores)':'Proposed memory (MiB)'} type="number" step="1" min="1"
              value={draft[key]??''} placeholder={String(report.resources[key].proposed)} onChange={e=>onDraft({...draft,[key]:e.target.value})}/>
            <ErrorText>{requestErrors[key]}</ErrorText>
          </div>)}</div>
          {!eligible && <p className="subtext">The current analysis has no eligible resource change.</p>}
          {comparison?.passed===false && <ErrorText>Imported tests failed the performance gates. Review the comparison before submission.</ErrorText>}
          <a className="inline-link" href="#analyze">Inspect the proposal in 3D <ArrowUpRight size={14}/></a>
        </div>}
    </Card>
    <Card title="Preview YAML diff" icon={FileDiff}>
      <form className="form-flow" onSubmit={async event=>{
        event.preventDefault();setFileError('');setDiff(null);
        const data=new FormData(event.currentTarget);
        try {
          const manifest=await readFile(data.get('yaml'),250_000);
          await ws.preview({manifest,mode:git.mode,cpu:draft.cpu?.trim()?proposed.cpu+'m':null,
            memory:draft.memory?.trim()?proposed.memory+'Mi':null},value=>{setDiff({...value,signature});onGit('previewed',true);});
        } catch(error){setFileError(error.message);}
      }}>
        <p>Choose the current Deployment manifest or Helm values file. REX checks it against fresh measurements.</p>
        <div className="form-columns">
          <Field label="Current YAML" name="yaml" type="file" accept=".yaml,.yml" required/>
          <Field label="Source type"><select value={git.mode} onChange={event=>onGit('mode',event.target.value)}>
            <option value="manifest">Deployment manifest</option><option value="helm">Helm values</option>
          </select></Field>
        </div>
        <ErrorText>{fileError||errors.preview}</ErrorText>
        <div><button className="button" disabled={!valid||pending.preview}>{pending.preview?'Validating YAML…':'Preview diff'}</button></div>
      </form>
      {diff && diff.signature===signature && <pre className="diff" aria-label="Validated YAML diff">{diff.diff.split('\n').map((line,i)=>
        <span className={line.startsWith('+')?'plus':line.startsWith('-')?'minus':''} key={i}>{line}{'\n'}</span>)}</pre>}
    </Card>
    <Card title="GitHub pull request" icon={GitPullRequest} className="wide-card">
      <div className="form-flow">
        <div className="form-columns three">
          <Field label="Local Git checkout" value={git.repo} onChange={event=>onGit('repo',event.target.value)}/>
          <Field label="Argo-tracked YAML path" value={git.manifest} onChange={event=>onGit('manifest',event.target.value)}/>
          <Field label="Base branch" value={git.base} onChange={event=>onGit('base',event.target.value)}/>
          <Field label="Argo application" value={git.application} onChange={event=>onGit('application',event.target.value)}/>
          <Field label="Argo namespace" value={git.argoNamespace} onChange={event=>onGit('argoNamespace',event.target.value)}/>
          <div className="field"><span>Deployment readiness</span>
            <button className="button" disabled={!valid||!git.application||!git.argoNamespace||pending.argo}
              onClick={()=>ws.checkArgo(git.application,git.argoNamespace)}>Check Argo status</button></div>
          <Field label="Baseline k6 summary path (optional)" value={git.baseline} onChange={event=>onGit('baseline',event.target.value)}/>
          <Field label="Candidate k6 summary path (optional)" value={git.candidate} onChange={event=>onGit('candidate',event.target.value)}/>
        </div>
        <ErrorText>{errors.argo}</ErrorText>
        {checked && <Status tone={ready?'good':'warn'}>
          {ready?'Argo manages this workload and auto-sync is enabled':'Check the GitHub source, tracked branch, auto-sync, and test results'}
        </Status>}
        {valid && filled ? <>
          <b>Preview tracked change</b><Command value={command}/>
          {ready && <><b>Submit pull request from REX</b><Command value={command+' --submit'}/></>}
        </> : <p className="subtext">Enter the repository, tracked path, and Argo application to generate the CLI command.</p>}
      </div>
    </Card>
  </div>;
}

export function Deploy({ws,git,onGit}) {
  const {argo,pending,errors}=ws;
  const current=argo?.name===git.application && argo?.namespace===git.argoNamespace?argo:null;
  const link=validLink(ws.settings.argo);
  const observed=observedDeployment(ws);
  return <div className="page-grid">
    <Card title="Argo CD application" icon={Layers3}>
      <form className="form-flow" onSubmit={event=>{event.preventDefault();ws.checkArgo(git.application,git.argoNamespace);}}>
        <div className="form-columns">
          <Field label="Argo application" required value={git.application} onChange={event=>onGit('application',event.target.value)}/>
          <Field label="Argo namespace" required value={git.argoNamespace} onChange={event=>onGit('argoNamespace',event.target.value)}/>
        </div>
        <div className="card-buttons"><button className="button primary" disabled={pending.argo}>{pending.argo?'Reading Argo CD…':'Check deployment'} <RefreshCw size={14}/></button>
          {link?<a className="button" href={link} target="_blank" rel="noreferrer">Open Argo CD <ArrowUpRight size={15}/></a>:
            <a className="button" href="#integrations">Configure Argo CD link <Link2 size={14}/></a>}</div>
        <ErrorText>{errors.argo}</ErrorText>
      </form>
    </Card>
    <Card title="Deployment status" icon={CircleCheck}>
      {current ? <dl>
        <Row label="Management">{current.manages_workload?'Selected workload is tracked':'Selected workload was not found in this application'}</Row>
        <Row label="Health"><Status tone={current.health==='Healthy'?'good':''}>{current.health||'Unknown'}</Status></Row>
        <Row label="Sync"><Status tone={current.sync==='Synced'?'good':''}>{current.sync||'Unknown'}</Status></Row>
        <Row label="Operation">{current.operation || '—'}</Row>
        <Row label="Auto-sync">{current.automated?'Enabled':'Disabled'}</Row>
        <Row label="Observed revision"><code>{current.revision || '—'}</code></Row>
        <Row label="Last deployment">{date(current.last_sync)}</Row>
      </dl> : <Empty>Check an Argo CD application to see its health and revision.</Empty>}
      {observed && <p className="subtext">Reserve Lab confirmed the deployed revision with {fmt(ws.lab.verification.requests)} requests at {fmt(ws.lab.verification.latency)} ms p95.</p>}
    </Card>
  </div>;
}

export function Settings({ws,integrations=false}) {
  function setting(key,value){ws.setSettings(previous=>({...previous,[key]:value}));}
  return <Card title={integrations?'Dashboard integrations':'Workspace preferences'} icon={integrations?Link2:Activity}>
    {integrations?<div className="form-flow"><Field label="Grafana dashboard URL" type="url" value={ws.settings.grafana}
      onChange={event=>setting('grafana',event.target.value)}/>
      <Field label="Argo CD application URL" type="url" value={ws.settings.argo} onChange={event=>setting('argo',event.target.value)}/>
      <ErrorText>{[ws.settings.grafana,ws.settings.argo].some(value=>value&&!validLink(value))?'Use a full HTTP or HTTPS URL.':null}</ErrorText>
      <p className="subtext">Links are saved for this browser tab. REX uses Kubernetes to read the Argo CD application status.</p>
    </div>:<div className="form-flow">
      <Field label="Analyze auto-refresh"><select value={ws.settings.refresh} onChange={event=>setting('refresh',event.target.value)}>
        <option value="0">Off</option><option value="30">Every 30 seconds</option><option value="60">Every minute</option>
      </select></Field>
      <p className="subtext">Motion follows the device’s reduced-motion setting.</p>
    </div>}
  </Card>;
}

export const defaultGit=defaults;
