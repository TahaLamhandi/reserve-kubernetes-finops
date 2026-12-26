import {Component, lazy, Suspense, useEffect, useRef, useState} from 'react';
import {Box, Crosshair, Layers3, Maximize2, Minimize2, Server, ZoomIn, ZoomOut} from 'lucide-react';
import {useReducedMotion} from 'framer-motion';
import {Badge, Segments, Status, amount} from './ui.jsx';

const Network = lazy(()=>import('./Network.jsx'));
const MAX_OBJECTS = 18;

/**
 * @typedef {object} InfrastructureObject
 * @property {string} id Kubernetes UID or a stable aggregation identifier.
 * @property {string} name Kubernetes resource name or a group label.
 * @property {string} kind Resource kind.
 * @property {InfrastructureObject[]} [members] Resources represented by an aggregate.
 */

export class SceneBoundary extends Component {
  state={failed:false};
  static getDerivedStateFromError(){return {failed:true};}
  render(){return this.state.failed ? this.props.fallback : this.props.children;}
}

function nodeStatus(node) {
  return node.ready==='True' ? 'Ready' : node.ready==='False' ? 'Not ready' : 'Unknown';
}

export function viewObjects(scope, data, workloads, selection, requests) {
  if (scope==='Cluster') return [
    ...(data?.nodes || []).map(node=>({...node,kind:'Node',status:nodeStatus(node),requests:node.allocatable,metricLabel:'Allocatable'})),
    ...(data?.namespaces || []).map(item=>({...item,kind:'Namespace',status:item.phase,selected:item.name===selection.namespace})),
  ];
  if (scope==='Namespace') return workloads.map(item=>({
    ...item,id:item.id||item.name,kind:'Deployment',status:item.ready+' / '+item.replicas+' replicas ready',
    requests:item.containers.find(c=>c.name===selection.container)?.requests || (item.containers.length===1?item.containers[0].requests:undefined),
    selected:item.name===selection.workload,
  }));
  return (data?.pods || []).map(item=>{
    const container=item.containers.find(c=>c.name===selection.container);
    return {...item,kind:'Pod',status:item.terminating?'Terminating':item.phase,
      requests:container?.requests, selected:Boolean(container), selectedContainer:container?.name,
      allocation: container ? requests : null};
  });
}

/** @param {InfrastructureObject[]} objects */
function summarize(objects) {
  if (objects.length<=MAX_OBJECTS) return objects;
  const highlighted=objects.filter(item=>item.selected).slice(0,3);
  const rest=objects.filter(item=>!highlighted.includes(item));
  const perGroup=Math.ceil(rest.length/(MAX_OBJECTS-highlighted.length));
  const groups=[];
  for(let i=0;i<rest.length;i+=perGroup){
    const group=rest.slice(i,i+perGroup);
    groups.push(group.length===1?group[0]:{
      id:'group-'+group[0].id,name:group.length+' '+(group.every(item=>item.kind===group[0].kind)?group[0].kind.toLowerCase()+'s':'resources'),kind:'Group',members:group,
      status:group.length+' resources',selected:false,
    });
  }
  return [...highlighted,...groups];
}

function ObjectInfo({item,mode,onContainer}) {
  if(!item) return null;
  return <div>
    <strong>{item.name}</strong><p>{item.kind}{item.selectedContainer?' · '+item.selectedContainer:''}{item.status?' · '+item.status:''}</p>
    {item.node && <p>Node {item.node}</p>}
    {item.requests && <p>{item.metricLabel || 'Requests'} <b>{item.requests.cpu || '—'} CPU · {item.requests.memory || '—'} memory</b></p>}
    {item.allocation?.current && item.allocation?.proposed && ['Compare','Recommended'].includes(mode) &&
      <p>Proposed <b className="mint">{amount(item.allocation.proposed.cpu,'cpu')} · {amount(item.allocation.proposed.memory,'memory')}</b></p>}
    {item.allocation?.current && mode==='Observed After' &&
      <p>Observed requests <b className="mint">{amount(item.allocation.current.cpu,'cpu')} · {amount(item.allocation.current.memory,'memory')}</b></p>}
    {item.allocation?.usage && <p>Measured average {amount(item.allocation.usage.cpu,'cpu')} · {amount(item.allocation.usage.memory,'memory')}</p>}
    {onContainer && item.containers?.length>0 && <div className="object-containers">{item.containers.map(container=>
      <button type="button" key={container.name} className="button small" onClick={()=>onContainer(container.name)}>{container.name}</button>)}</div>}
  </div>;
}

export default function Topology({selection={},objects=[],scopes,scope,onScope,modes,mode,onMode,onObject,onContainer,example=false,notes=[],loading}) {
  const reduced=useReducedMotion();
  const host=useRef(null);
  const [visible,setVisible]=useState(true);
  const [expanded,setExpanded]=useState(false);
  const [focus,setFocus]=useState(null);
  const [hover,setHover]=useState(null);
  const [zoom,setZoom]=useState(0);
  const [reset,setReset]=useState(0);
  const [group,setGroup]=useState(null);
  const currentGroup=group && objects.filter(item=>group.members.some(member=>member.id===item.id));
  const displayed=summarize(currentGroup?.length?currentGroup:objects);
  const chosen=displayed.find(item=>item.id===focus) || displayed.find(item=>item.selected);
  const center=example ? 'Kubernetes platform' : ({Cluster:selection.context,Namespace:selection.namespace,Workload:selection.workload}[scope] || selection.context);
  useEffect(()=>{
    if(!host.current || !('IntersectionObserver' in window)) return;
    const observer=new IntersectionObserver(([entry])=>setVisible(entry.isIntersecting));
    observer.observe(host.current);
    return ()=>observer.disconnect();
  },[]);
  useEffect(()=>{
    if(!expanded) return;
    const exit=event=>{if(event.key==='Escape')setExpanded(false);};
    addEventListener('keydown',exit);
    return ()=>removeEventListener('keydown',exit);
  },[expanded]);
  function pick(item) {
    if(!item) return;
    if(item.members){setGroup(item);setFocus(null);setHover(null);return;}
    setFocus(item.id);
    onObject?.(item);
  }
  const fallback=<div className="scene-fallback"><Layers3 size={36}/><span>{center||'Kubernetes'}</span>
    <div>{displayed.map(item=><button className="button small" key={item.id} onClick={()=>pick(item)}><Box size={12}/>{item.name}</button>)}</div></div>;
  return <section ref={host} className={'topology card'+(example?' example-scene':'')+(expanded?' expanded':'')} aria-label="Infrastructure visualization">
    <header className="card-title"><Box size={17}/><h2>{example?'Orbital engine':'Infrastructure'+(selection.context?' ('+selection.context+')':'')}</h2>
      <div className="topology-tools">{scopes && <Segments label="Infrastructure scope" values={scopes} value={scope}
        onChange={value=>{setGroup(null);setFocus(null);setHover(null);onScope(value);}}/>}
        <button type="button" className="icon-button" title={expanded?'Close expanded view':'Expand infrastructure'} aria-label={expanded?'Close expanded view':'Expand infrastructure'} onClick={()=>setExpanded(v=>!v)}>
          {expanded?<Minimize2 size={15}/>:<Maximize2 size={15}/>}
        </button>
      </div>
    </header>
    <div className="scene-panel">
      <div className="scene-modes">{modes && <Segments label="Resource view" values={modes} value={mode} onChange={onMode}/>}
        {example && <Badge>Illustrative demo</Badge>}
      </div>
      <div className="webgl-stage">
        <SceneBoundary fallback={fallback}>
          <Suspense fallback={<div className="scene-fallback">Loading 3D infrastructure…</div>}>
            <Network objects={displayed} focus={focus} mode={mode} visible={visible} reduced={Boolean(reduced)}
              reset={reset} zoom={zoom} onPick={pick} onHover={setHover} onFallback={fallback} />
          </Suspense>
        </SceneBoundary>
        {(!displayed.length || loading) && <div className="scene-message">{loading?'Reading Kubernetes…':notes[0] || 'No resources are available in this view.'}</div>}
      </div>
      <div className="scene-focus">
        <div className="scene-tools">
          <button type="button" className="icon-button" aria-label="Zoom in" onClick={()=>setZoom(v=>Math.min(3,v+1))}><ZoomIn size={15}/></button>
          <button type="button" className="icon-button" aria-label="Zoom out" onClick={()=>setZoom(v=>Math.max(-3,v-1))}><ZoomOut size={15}/></button>
          <button type="button" className="icon-button" aria-label="Reset infrastructure view" onClick={()=>{setReset(v=>v+1);setZoom(0);setFocus(null);setGroup(null);setHover(null);}}><Crosshair size={15}/></button>
        </div>
        {(hover || chosen) && <div className="scene-tooltip"><ObjectInfo item={hover||chosen} mode={mode}
          onContainer={(hover||chosen)?.kind==='Pod'?onContainer:undefined}/></div>}
      </div>
    </div>
    <footer className="topology-legend">
      <span><Layers3 size={14}/>{center || 'Kubernetes'}</span>
      {selection.namespace && <span><Box size={14}/>{selection.namespace}</span>}
      {selection.workload && <span><Server size={14}/>{selection.workload}</span>}
      {group && <button className="button small" type="button" onClick={()=>{setGroup(null);setFocus(null);}}>All resources</button>}
      {displayed.length>0 && <label className="scene-select"><Status tone="good">Select</Status><select aria-label="Select infrastructure object" value={chosen?.id||''}
        onChange={event=>pick(displayed.find(item=>item.id===event.target.value))}>
        <option value="" disabled>{objects.length} resources</option>
        {displayed.map(item=><option key={item.id} value={item.id}>{item.name}</option>)}
      </select></label>}
    </footer>
    {notes.length>0 && <p className="scene-note">{notes.join(' ')}</p>}
  </section>;
}
