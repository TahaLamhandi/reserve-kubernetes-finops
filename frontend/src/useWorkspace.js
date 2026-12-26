import {useEffect, useRef, useState} from 'react';

const STORAGE='reserve.workspace.v2';
const DEFAULT={namespace:'default',workload:'',container:'',hours:'24',port:'9090'};
const DEFAULT_SETTINGS={refresh:'30',grafana:'',argo:''};

function restore() {
  try {return JSON.parse(sessionStorage.getItem(STORAGE)) || {};}
  catch {return {};}
}

async function api(token, path, body) {
  const response=await fetch('/api/rex/'+path,{
    method:body?'POST':'GET',
    headers:{Authorization:'Bearer '+token,...(body ? {'Content-Type':'application/json'}:{})},
    body:body ? JSON.stringify(body) : undefined,
  });
  const data=await response.json();
  if(!response.ok)throw Object.assign(new Error(typeof data.detail==='string'?data.detail:'Check the supplied values.'),{status:response.status});
  return data;
}

export default function useWorkspace() {
  const [remembered]=useState(restore);
  const [token,setToken]=useState('');
  const [contexts,setContexts]=useState(null);
  const [selection,setSelection]=useState({...DEFAULT,...remembered.selection});
  const [settings,setSettings]=useState({...DEFAULT_SETTINGS,...remembered.settings});
  const [workloads,setWorkloads]=useState(null);
  const [topology,setTopology]=useState(null);
  const [report,setReport]=useState(null);
  const [comparison,setComparison]=useState(null);
  const [argo,setArgo]=useState(null);
  const [lab,setLab]=useState(null);
  const [pending,setPending]=useState({});
  const [errors,setErrors]=useState({});
  const generation=useRef(0);
  const requestIds=useRef({});
  const initialized=useRef(false);
  const matched=workloads?.find(row=>row.name===selection.workload);
  const workload=topology?.deployment?.name===matched?.name && topology?.deployment ? topology.deployment : matched;
  const container=workload?.containers.find(item=>item.name===selection.container);
  const isLab=selection.profile==='witness' && selection.context==='kind-witness' && selection.namespace==='demo' &&
    selection.workload==='reserve-lab' && selection.container==='demo-api';

  const clusterBody=(target,withWorkload=false)=>({
    profile:target.profile,context:target.context,namespace:target.namespace,
    ...(withWorkload ? {workload:target.workload||null}:{}),
  });
  function measurement(target=selection) {
    return {...clusterBody(target,true), container:target.container,hours:Number(target.hours),prometheus_port:Number(target.port)};
  }

  async function run(key, action, commit) {
    const started=generation.current;
    const id=(requestIds.current[key]||0)+1;
    requestIds.current[key]=id;
    const current=()=>started===generation.current && requestIds.current[key]===id;
    setPending(before=>({...before,[key]:true}));
    setErrors(before=>({...before,[key]:null}));
    try {
      const result=await action();
      if(current())commit?.(result);
      return current()?result:null;
    } catch(error) {
      if(current())setErrors(before=>({...before,[key]:error.message}));
      return null;
    } finally {
      if(current())setPending(before=>({...before,[key]:false}));
    }
  }

  function clearWorkload(deselect=false) {
    generation.current++;
    setPending({});
    setErrors({});
    setTopology(null);
    setReport(null);
    setComparison(null);
    setArgo(null);
    setLab(null);
    if(deselect)setWorkloads(null);
  }

  function loadTopology(value,target=selection) {
    return run('topology',()=>api(value,'topology',clusterBody(target,true)),setTopology);
  }

  function analyze(target=selection,value=token) {
    return run('analyze',()=>api(value,'analyze',measurement(target)),setReport);
  }

  async function connect(target=selection,value=token,resume=false) {
    clearWorkload(true);
    const rows=await run('connect',()=>api(value,'connect',clusterBody(target)),setWorkloads);
    if(!rows)return false;
    const selected=rows.find(item=>item.name===target.workload)||rows[0];
    const selectedContainer=selected?.containers.find(item=>item.name===target.container)||selected?.containers[0];
    const next={...target,workload:selected?.name||'',container:selectedContainer?.name||''};
    setSelection(next);
    const work=[loadTopology(value,next)];
    if(resume && next.container)work.push(analyze(next,value));
    await Promise.all(work);
    return true;
  }

  async function unlock(value, resume=false) {
    const rows=await run('unlock',()=>api(value,'contexts'));
    if(!rows)return false;
    setToken(value);
    setContexts(rows);
    const previous=remembered.selection;
    const context=rows.find(item=>item.context===previous?.context && item.profile===previous?.profile) ||
      rows.find(item=>item.profile==='witness' && item.context===rows[0]?.context) || rows[0];
    if(context){
      const target=previous?.context===context.context && previous?.profile===context.profile
        ? {...DEFAULT,...previous} : {...DEFAULT,...context,namespace:context.profile==='witness'?'demo':'default',
          hours:context.profile==='witness'?'0.1':'24'};
      setSelection(target);
      if(resume && previous?.workload)await connect(target,value,true);
    }
    return true;
  }

  useEffect(()=>{
    if(!initialized.current){
      initialized.current=true;
      if(remembered.token)unlock(remembered.token,true);
    }
  },[]);

  useEffect(()=>{
    if(contexts!==null)sessionStorage.setItem(STORAGE,JSON.stringify({token,selection,settings}));
    else if(!token && !remembered.token)sessionStorage.setItem(STORAGE,JSON.stringify({settings}));
  },[token,contexts,selection,settings]);

  useEffect(()=>{
    if(!isLab || contexts===null)return;
    let closed=false;
    async function readLab(){
      try {
        const response=await fetch('/api/session');
        if(response.ok && !closed)setLab(await response.json());
      } catch { /* REX remains independent of the lab service. */ }
    }
    readLab();
    const timer=setInterval(readLab,15000);
    return ()=>{closed=true;clearInterval(timer);};
  },[isLab,contexts]);

  function chooseContext(context) {
    clearWorkload(true);
    setSelection({...DEFAULT,...context,namespace:context.profile==='witness'?'demo':'default',hours:context.profile==='witness'?'0.1':'24'});
    if(context.context)loadTopology(token,{...context,namespace:context.profile==='witness'?'demo':'default'});
  }

  function chooseNamespace(namespace) {
    clearWorkload(true);
    setSelection(previous=>({...previous,namespace,workload:'',container:''}));
  }

  function chooseWorkload(name) {
    clearWorkload();
    const next={...selection,workload:name,container:workloads.find(item=>item.name===name)?.containers[0]?.name||''};
    setSelection(next);
    return Promise.all([loadTopology(token,next),next.container && analyze(next)]);
  }

  function chooseContainer(name) {
    clearWorkload();
    const next={...selection,container:name};
    setSelection(next);
    return Promise.all([loadTopology(token,next),next.container && analyze(next)]);
  }

  function setObservation(key,value) {
    requestIds.current.analyze=(requestIds.current.analyze||0)+1;
    requestIds.current.preview=(requestIds.current.preview||0)+1;
    setPending(previous=>({...previous,analyze:false,preview:false}));
    setReport(null);
    setSelection(previous=>({...previous,[key]:value}));
  }

  function signOut(){
    clearWorkload(true);
    sessionStorage.setItem(STORAGE,JSON.stringify({settings}));
    setToken('');
    setContexts(null);
    setSelection(DEFAULT);
  }

  function checkArgo(application,namespace) {
    return run('argo',()=>api(token,'status',{
      ...clusterBody(selection),namespace,application,workload:selection.workload,workload_namespace:selection.namespace,
    }),setArgo);
  }

  function compare(baseline,candidate) {
    setComparison(null);
    return run('compare',()=>api(token,'compare',{baseline,candidate}),setComparison);
  }

  function preview(data,commit) {
    return run('preview',()=>api(token,'preview',{...measurement(),...data}),commit);
  }

  return {
    authenticated:contexts!==null,contexts:contexts||[],selection,settings,setSettings,workloads,workload,container,
    topology,report,comparison,argo,lab,isLab,pending,errors,unlock,signOut,connect,chooseContext,chooseNamespace,
    chooseWorkload,chooseContainer,setObservation,analyze,compare,checkArgo,preview,refreshTopology:()=>loadTopology(token),
  };
}
