import {useEffect, useMemo, useRef, useState} from 'react';
import {Canvas, useFrame, useThree} from '@react-three/fiber';
import {OrbitControls} from 'three/addons/controls/OrbitControls.js';
import {RoundedBoxGeometry} from 'three/addons/geometries/RoundedBoxGeometry.js';
import * as THREE from 'three';

const MINT = '#82e8bd';
const DEFAULT_PALETTE = {
  signal:MINT, idle:'#62a88f', edge:'#638f7f', orbit:'#50675e',
  selected:'#384943', stack:'#31443c', emitter:'#27664d', light:'#76dcb0',
};
const ORIGIN = new THREE.Vector3(0,0,0);
const CAMERA = new THREE.Vector3(7.6,8.2,12.8);

function layout(items) {
  const innerCount = items.length > 7 ? Math.floor(items.length*.4) : items.length;
  return items.map((item,index)=>{
    const outer=index>=innerCount, count=outer?items.length-innerCount:innerCount;
    const i=outer?index-innerCount:index;
    const radius=outer?5.35:items.length>7?3.15:3.85;
    const theta=2*Math.PI*i/count + (outer?.51:.27);
    return {...item,position:new THREE.Vector3(Math.cos(theta)*radius,.31,Math.sin(theta)*radius)};
  });
}

function CameraRig({items,focus,zoom,reset,active,reduced}) {
  const {camera,gl,invalidate,size}=useThree();
  const naturalDistance=15.2+7.2*Math.max(0,1.32-size.width/Math.max(1,size.height));
  const control=useRef(null);
  const oldFocus=useRef(null);
  const move=useRef(new THREE.Vector3());
  const initialized=useRef(false);
  useEffect(()=>{
    const orbit=new OrbitControls(camera,gl.domElement);
    orbit.enableDamping=!reduced;
    orbit.enablePan=false;
    orbit.enableZoom=false;
    orbit.minPolarAngle=.34;
    orbit.maxPolarAngle=1.32;
    orbit.addEventListener('change',invalidate);
    control.current=orbit;
    return ()=>{orbit.removeEventListener('change',invalidate);orbit.dispose();control.current=null;};
  },[camera,gl,invalidate,reduced]);
  useEffect(()=>{
    if(!control.current) return;
    camera.position.copy(CAMERA);
    control.current.target.set(0,.35,0);
    control.current.update();
    oldFocus.current=null;
    initialized.current=false;
  },[camera,reset]);
  useEffect(()=>{
    const orbit=control.current;
    if(!orbit) return;
    move.current.copy(camera.position).sub(orbit.target).setLength(naturalDistance-zoom*1.9);
    camera.position.copy(orbit.target).add(move.current);
    orbit.update();
  },[camera,zoom,reset,naturalDistance]);
  useFrame((_,delta)=>{
    const orbit=control.current;
    if(!orbit || !active)return;
    const target=items.find(item=>item.id===focus)?.position;
    if(focus!==oldFocus.current){
      oldFocus.current=focus;
      initialized.current=true;
    }
    if(initialized.current){
      const intended=target||ORIGIN;
      const step=reduced?1:1-Math.exp(-delta*5);
      move.current.copy(intended).sub(orbit.target);
      move.current.y*=.4;
      if(move.current.lengthSq()<.005)initialized.current=false;
      orbit.target.addScaledVector(move.current,step);
      camera.position.addScaledVector(move.current,step);
    }
    orbit.update();
  });
  return null;
}

function Core({palette}) {
  return <group>
    <mesh position={[0,.05,0]} castShadow receiveShadow>
      <cylinderGeometry args={[1.42,1.53,.28,48]}/>
      <meshStandardMaterial color="#282e31" roughness={.45} metalness={.32}/>
    </mesh>
    <mesh position={[0,.27,0]}>
      <cylinderGeometry args={[1.17,1.24,.18,8]}/>
      <meshStandardMaterial color={palette.stack} emissive={palette.emitter} emissiveIntensity={.36} roughness={.54}/>
    </mesh>
    {palette.trim && <mesh position={[0,.191,0]}>
      <cylinderGeometry args={[1.26,1.285,.036,48]}/>
      <meshStandardMaterial color={palette.trim} roughness={.39} metalness={.65}/>
    </mesh>}
    <mesh position={[0,.48,0]} rotation={[0,Math.PI/8,0]} castShadow>
      <cylinderGeometry args={[.97,1.14,.33,7]}/>
      <meshStandardMaterial color="#353d41" roughness={.42} metalness={.42}/>
    </mesh>
    <group position={[0,.65,0]}>
      <mesh rotation={[-Math.PI/2,0,0]}><ringGeometry args={[.53,.58,40]}/><meshBasicMaterial color="#e1e8e6" side={THREE.DoubleSide}/></mesh>
      <mesh rotation={[-Math.PI/2,0,0]} position={[0,.006,0]}><circleGeometry args={[.12,7]}/><meshBasicMaterial color="#e1e8e6" side={THREE.DoubleSide}/></mesh>
      {Array.from({length:7},(_,i)=><group key={i} rotation={[0,i*Math.PI*2/7,0]}>
        <mesh position={[0,.003,.32]}><boxGeometry args={[.045,.025,.72]}/><meshBasicMaterial color="#e1e8e6"/></mesh>
      </group>)}
    </group>
  </group>;
}

function Allocation({allocation,mode,reduced}) {
  const bars=useRef([]);
  const has=Boolean(allocation?.current && allocation?.proposed);
  useFrame((_,delta)=>{
    if(!has)return;
    const factor=reduced?1:1-Math.exp(-delta*9);
    for(const [i,key] of ['cpu','memory'].entries()){
      const bar=bars.current[i];
      if(!bar)continue;
      const before=allocation.current[key], after=allocation.proposed[key];
      if(!Number.isFinite(before)||!Number.isFinite(after))continue;
      const value=['Current','Before','Observed After'].includes(mode)?before:after;
      bar.scale.x=THREE.MathUtils.lerp(bar.scale.x,.9*value/Math.max(before,after,1),factor);
      bar.position.x=-.48+bar.scale.x/2;
    }
  });
  if(!has)return null;
  const outline=['Compare','Before'].includes(mode);
  return <group position={[0,.53,0]}>
    {['cpu','memory'].map((key,i)=><group key={key} position={[0,i*.135,0]}>
      {outline && <mesh position={[-.02,0,0]}><boxGeometry args={[.92,.095,.82]}/>
        <meshStandardMaterial color={MINT} transparent opacity={.17} depthWrite={false}/>
      </mesh>}
      <mesh ref={el=>{bars.current[i]=el;}}><boxGeometry args={[1,.064,.72]}/>
        <meshStandardMaterial color={MINT} emissive="#386b58" emissiveIntensity={.32} transparent opacity={.74}/>
      </mesh>
    </group>)}
  </group>;
}

function Rack({item,mode,geometry,outline,onHover,onPick,reduced,focused,palette}) {
  const [hover,setHover]=useState(false);
  const rack=useRef();
  const accent=hover||focused||item.selected;
  useFrame(({pointer},delta)=>{
    const factor=reduced?1:1-Math.exp(-delta*7);
    rack.current.position.y=THREE.MathUtils.lerp(rack.current.position.y,hover?.14:0,factor);
    rack.current.rotation.z=THREE.MathUtils.lerp(rack.current.rotation.z,hover&&!reduced ? -.05*pointer.x : 0,factor);
  });
  const visibleAllocation=item.allocation && (hover||focused||item.selected);
  return <group position={item.position}>
    <group ref={rack} onPointerOver={event=>{event.stopPropagation();setHover(true);onHover(item);}}
      onPointerOut={()=>{setHover(false);onHover(null);}} onClick={event=>{if(event.delta<5){event.stopPropagation();onPick(item);}}}>
      <mesh geometry={geometry} castShadow receiveShadow>
        <meshStandardMaterial color={accent?palette.selected:'#343b40'} roughness={.46} metalness={.32}/>
      </mesh>
      <lineSegments geometry={outline}>
        <lineBasicMaterial color={accent?palette.signal:'#677276'} transparent opacity={accent?.94:.35}/>
      </lineSegments>
      {palette.trim && <mesh position={[.468,0,0]}>
        <boxGeometry args={[.028,.43,.66]}/>
        <meshStandardMaterial color={accent?palette.selected:'#313b4b'} roughness={.53} metalness={.42}/>
      </mesh>}
      {[.14,-.07].map(y=><group key={y} position={[0,y,.476]}>
        <mesh><boxGeometry args={[.77,.126,.045]}/><meshStandardMaterial color="#131719" roughness={.55}/></mesh>
        <mesh position={[.21,0,.03]}><boxGeometry args={[.18,.024,.015]}/>
          <meshBasicMaterial color={accent?palette.signal:palette.idle} />
        </mesh>
        <mesh position={[-.19,0,.027]}><boxGeometry args={[.2,.016,.015]}/><meshBasicMaterial color="#475351" /></mesh>
      </group>)}
      {visibleAllocation && <Allocation allocation={item.allocation} mode={mode} reduced={reduced}/>}
    </group>
  </group>;
}

function OrbitScene({objects,focus,mode,onPick,onHover,zoom,reset,reduced,active,palette}) {
  const objectsOnRings=useMemo(()=>layout(objects),[objects]);
  const [hovered,setHovered]=useState(null);
  const group=useRef();
  const particles=useRef();
  const cursor=useThree(s=>s.pointer);
  const particle=useMemo(()=>new THREE.Object3D(),[]);
  const geometry=useMemo(()=>new RoundedBoxGeometry(.94,.74,.94,3,.06),[]);
  const outline=useMemo(()=>new THREE.EdgesGeometry(new THREE.BoxGeometry(.936,.734,.936)),[]);
  const wires=useMemo(()=>{
    const coords=objectsOnRings.flatMap(({position})=>[[0,.09,0],[position.x,.09,position.z]]).flat();
    const geom=new THREE.BufferGeometry();
    geom.setAttribute('position',new THREE.Float32BufferAttribute(coords,3));
    return geom;
  },[objectsOnRings]);
  const focused=objectsOnRings.find(item=>item.id===(hovered||focus));
  const emphasis=useMemo(()=> focused ? new Float32Array([0,.105,0,focused.position.x,.105,focused.position.z]) : null,[focused]);
  useEffect(()=>()=>wires.dispose(),[wires]);
  useEffect(()=>()=>{geometry.dispose();outline.dispose();},[geometry,outline]);
  useFrame(({clock},delta)=>{
    if(!active || reduced)return;
    const gain=1-Math.exp(-delta*3);
    group.current.rotation.y=THREE.MathUtils.lerp(group.current.rotation.y,cursor.x*.075,gain);
    group.current.rotation.x=THREE.MathUtils.lerp(group.current.rotation.x,cursor.y*.036,gain);
    objectsOnRings.forEach(({position},i)=>{
      const mix=(clock.elapsedTime*.16+i*.27)%1;
      particle.position.set(position.x*mix,.11,position.z*mix);
      particle.updateMatrix();
      particles.current.setMatrixAt(i,particle.matrix);
    });
    if(particles.current)particles.current.instanceMatrix.needsUpdate=true;
  });
  return <>
    <CameraRig items={objectsOnRings} focus={focus} zoom={zoom} reset={reset} active={active} reduced={reduced}/>
    <group ref={group}>
      <mesh rotation={[-Math.PI/2,0,0]} position={[0,-.15,0]} receiveShadow>
        <planeGeometry args={[32,32]}/><shadowMaterial opacity={palette.shadowOpacity??.32}/>
      </mesh>
      {[2.58,3.87,5.35,6.04].map((radius,i)=><mesh key={radius} rotation={[-Math.PI/2,0,0]} position={[0,.025-i*.002,0]}>
        <ringGeometry args={[radius-.014,radius,144]}/>
        <meshBasicMaterial color={i===3?'#677276':palette.orbit} side={THREE.DoubleSide} transparent opacity={i===3?.48:.72}/>
      </mesh>)}
      <lineSegments geometry={wires}><lineBasicMaterial color={palette.edge} transparent opacity={.66}/></lineSegments>
      {emphasis && <lineSegments><bufferGeometry>
        <bufferAttribute attach="attributes-position" args={[emphasis,3]}/>
      </bufferGeometry><lineBasicMaterial color={palette.signal}/></lineSegments>}
      {objectsOnRings.length>0 && !reduced && <instancedMesh ref={particles} args={[null,null,objectsOnRings.length]} frustumCulled={false}>
        <sphereGeometry args={[.045,9,9]}/><meshBasicMaterial color={palette.signal}/>
      </instancedMesh>}
      <Core palette={palette}/>
      {objectsOnRings.map(item=><Rack key={item.id} item={item} geometry={geometry} outline={outline}
        focused={item.id===focus} mode={mode} reduced={reduced} palette={palette}
        onHover={value=>{setHovered(value?.id||null);onHover(value);}} onPick={onPick}/>)}
    </group>
  </>;
}

export default function Network({objects,focus,mode,onPick,onHover,onFallback,zoom,reset,reduced,visible,palette=DEFAULT_PALETTE}) {
  const pointer=useRef(null);
  return <Canvas className="orbital-canvas" dpr={[1,1.5]} shadows
    frameloop={visible&&!reduced?'always':'demand'} camera={{position:CAMERA.toArray(),fov:40}}
    gl={{antialias:true,alpha:true,powerPreference:'high-performance'}} fallback={onFallback}
    onCreated={({pointer:position,gl})=>{pointer.current=position;gl.setClearColor(0x151819,0);}}
    onPointerLeave={()=>{pointer.current?.set(0,0);onHover(null);}}>
    <ambientLight intensity={1.15} color="#c6d5cf"/>
    <hemisphereLight args={['#e1eeed','#7c8889',.65]}/>
    <directionalLight color="#e3eeec" intensity={2.35} position={palette.trim?[-4,13,6]:[-5,10,7]} castShadow
      shadow-mapSize={[512,512]} shadow-camera-left={-8} shadow-camera-right={8}
      shadow-camera-top={8} shadow-camera-bottom={-8} shadow-normalBias={.025}/>
    <pointLight color={palette.light} intensity={13} distance={11} position={[3,2,-3]}/>
    <OrbitScene objects={objects} focus={focus} mode={mode} onPick={onPick} onHover={onHover}
      zoom={zoom} reset={reset} reduced={reduced} active={visible} palette={palette}/>
  </Canvas>;
}
