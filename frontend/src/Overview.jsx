import {useMemo, useState} from 'react';
import {ArrowDown, ArrowRight, ArrowUpRight} from 'lucide-react';
import {motion, useReducedMotion} from 'framer-motion';
import Topology from './Topology.jsx';
import {Badge, ResourceRows, stages} from './ui.jsx';

const exampleRequests = {cpu:{current:500,proposed:280},memory:{current:512,proposed:384}};
const demoAllocation={current:{cpu:500,memory:512},proposed:{cpu:280,memory:384},usage:{cpu:205,memory:305}};
const servers = Array.from({length:9},(_,i)=>({
  id:'demo-'+i,name:i===4?'Example workload':'Illustrative server '+(i+1),kind:'Demo server',selected:i===4,
}));

export default function Overview() {
  const [mode,setMode]=useState('Before');
  const [stage,setStage]=useState(0);
  const reduced=useReducedMotion();
  const objects=useMemo(()=>servers.map(item=>item.selected?{
    ...item,allocation:demoAllocation,requests:mode==='Before'?{cpu:'500m',memory:'512Mi'}:{cpu:'280m',memory:'384Mi'},
  }:item),[mode]);
  const animated=reduced?{}:{initial:{opacity:0,y:8},animate:{opacity:1,y:0},transition:{duration:.35}};
  return <div className="overview">
    <motion.section className="overview-hero" {...animated}>
      <div className="overview-copy">
        <p className="eyebrow"><i/> RESERVE / Kubernetes Resource Intelligence</p>
        <h1>Make Every<br/>Resource Count.</h1>
        <p className="lede">Understand your infrastructure. Eliminate overprovisioning. Optimize Kubernetes with confidence.</p>
        <div className="card-buttons">
          <a href="#rex" className="button primary">Get Started <ArrowRight size={16}/></a>
          <a href="#journey" className="button">Explore How It Works <ArrowDown size={15}/></a>
        </div>
        <div className="overview-preview">
          <p><Badge>Illustrative demo</Badge> <span>{mode==='Before'?'Before optimization':'After optimization'}</span></p>
          <ResourceRows resources={exampleRequests}/>
          <small>Requests can shrink while the same topology stays in place.</small>
        </div>
      </div>
      <Topology example objects={objects} modes={['Before','After']} mode={mode} onMode={setMode}/>
    </motion.section>
    <section id="journey" className="journey">
      <header><h2>The optimization journey</h2><a className="inline-link" href="/lab">Open Reserve Lab <ArrowUpRight size={15}/></a></header>
      <div className="journey-path">{stages.map((item,index)=>
        <button type="button" key={item.id} aria-pressed={stage===index} onFocus={()=>setStage(index)}
          onMouseEnter={()=>setStage(index)} onClick={()=>setStage(index)}>
          <span className="module"><item.icon size={21}/></span><strong>{item.label}</strong><small>{item.detail}</small>
        </button>)}</div>
      <p className="journey-explanation">{stages[stage].explanation}</p>
    </section>
  </div>;
}
