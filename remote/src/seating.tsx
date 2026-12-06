import {useEffect,useState} from 'react';
import {api} from './api';

type Position={x:number;y:number};
type Measurement={id:string;label:string;kind:'seat'|'corner';position:Position;points:[number,number][];file?:string};
type Score={id:string;score:number;rms:number;lowest:number;lowestHz:number};
type Ranking={seats:Score[];corners:Score[];issues:{id:string;message:string}[]};
type Room={width:number;depth:number;height:number;left:Position;right:Position;rows:Measurement[]};
const presets:[string,number,number][]=[['Front left',.04,.04],['Front right',.96,.04],['Rear left',.04,.96],['Rear right',.96,.96]];
const initial:Room={width:4,depth:5,height:2.6,left:{x:.27,y:.16},right:{x:.73,y:.16},
  rows:presets.map(([label,x,y],i)=>({id:'corner-'+i,label,kind:'corner',position:{x,y},points:[]}))};
const store='openroom-room-seating-v1';
function readRoom(){
  try{return JSON.parse(localStorage.getItem(store)??'null') as Room|null ?? initial;}
  catch{return initial;}
}
function positionLabel(position:Position,room:Room){
  return (position.x*room.width).toFixed(2)+' m from left · '+(position.y*room.depth).toFixed(2)+' m from front';
}
export function Seating(){
  const [room,setRoom]=useState<Room>(readRoom),[place,setPlace]=useState('left'),[ranking,setRanking]=useState<Ranking|null>(null);
  const [error,setError]=useState(''),[storageError,setStorageError]=useState(''),[rankError,setRankError]=useState('');
  const best=ranking?.seats[0];
  useEffect(()=>{
    try{localStorage.setItem(store,JSON.stringify(room));setStorageError('')}
    catch{setStorageError('Browser storage is full. This session will be lost when you close the page.')}
  },[room]);
  useEffect(()=>{
    const measured=room.rows.filter(row=>row.points.length>0).map(({id,kind,points})=>({id,kind,points}));
    setRanking(null);
    setRankError('');
    if(!measured.length)return;
    const controller={active:true};
    api<Ranking>('/seating/rank','POST',{measurements:measured}).then(result=>{if(controller.active)setRanking(result);})
      .catch(e=>{if(controller.active)setRankError(e.message);});
    return()=>{controller.active=false;};
  },[room.rows]);
  function move(position:Position){
    if(place==='left'||place==='right')setRoom(current=>({...current,[place]:position}));
    else setRoom(current=>({...current,rows:current.rows.map(row=>row.id===place?{...row,position,points:[],file:undefined}:row)}));
  }
  async function importSweep(id:string,file:File){
    setError('');
    try{
      if(file.size>4_000_000)throw new Error('Choose a REW text export under 4 MB.');
      const table=new Map<number,number>();
      for(const line of (await file.text()).split(/\r?\n/)){
        const [hz,db]=line.trim().split(/[\s,;]+/).map(Number);
        if(hz>=1&&hz<=100000&&db>=-200&&db<=200)table.set(hz,db);
      }
      const sorted=[...table].sort((a,b)=>a[0]-b[0]);
      if(sorted.length<2)throw new Error('Import an REW measurement text export with frequency and SPL columns.');
      const points=sorted.filter(([hz])=>hz>=20&&hz<=500);
      const below=sorted.findIndex(([hz])=>hz>=20)-1;
      const above=sorted.findIndex(([hz])=>hz>500);
      if(below>=0)points.unshift(sorted[below]);
      if(above>=0)points.push(sorted[above]);
      if(points.length<2)throw new Error('The sweep must cover the seating analysis range from 25 to 250 Hz.');
      const stride=Math.max(1,Math.ceil(points.length/3000));
      const retained=points.filter((_,i)=>i%stride===0||i===points.length-1);
      setRoom(current=>({...current,rows:current.rows.map(row=>row.id===id?{...row,points:retained,file:file.name}:row)}));
    }catch(e){setError((e as Error).message);}
  }
  function addSeat(){
    const seats=room.rows.filter(row=>row.kind==='seat');
    const labelNumber=Math.max(0,...seats.map(row=>Number(row.label.split(' ')[1])||0))+1;
    const id='seat-'+Date.now();
    const fraction=[.38,.50,.62][seats.length%3];
    setRoom({...room,rows:[...room.rows,{id,label:'Seat '+labelNumber,kind:'seat',position:{x:.5,y:fraction},points:[]}]});
    setPlace(id);
  }
  const selected=place==='left'||place==='right'?room[place]:room.rows.find(row=>row.id===place)?.position;
  return <div className="studio">
    <section className="panel">
      <h2>Room layout</h2>
      <p>Mark the speakers and listening positions. The front wall is the one behind your speakers. Take new sweeps if you physically move a speaker.</p>
      <div className="actions">{(['width','depth','height'] as const).map(key=><label key={key}>{key} (m) <input className="number" type="number" min={0.5} max={100} step={0.1} value={room[key]} onChange={e=>{const value=e.target.valueAsNumber;if(Number.isFinite(value)&&value>=.5&&value<=100)setRoom({...room,[key]:value})}}/></label>)}</div>
      <div className="actions"><label>Place on map <select value={place} onChange={e=>setPlace(e.target.value)}><option value="left">Left speaker</option><option value="right">Right speaker</option>{room.rows.map(row=><option key={row.id} value={row.id}>{row.label}</option>)}</select></label>
        <button onClick={addSeat} disabled={room.rows.length>=24}>Add listening position</button></div>
      <div className="roomlabel">Front wall</div>
      <div className="roommap" style={{aspectRatio:Math.max(.7,Math.min(2,room.width/room.depth))}} onClick={e=>{
        const box=e.currentTarget.getBoundingClientRect();
        const clamp=(value:number)=>Math.min(.98,Math.max(.02,value));
        move({x:clamp((e.clientX-box.left)/box.width),y:clamp((e.clientY-box.top)/box.height)});
      }} aria-hidden="true">
        {[{id:'left',label:'L',position:room.left,kind:'speaker'},{id:'right',label:'R',position:room.right,kind:'speaker'},...room.rows].map(row=><span key={row.id} title={row.label} className={'roompoint '+row.kind+(best?.id===row.id?' best':'')+(place===row.id?' selected':'')} style={{left:(row.position.x*100)+'%',top:(row.position.y*100)+'%'}}>{row.kind==='corner'?'':row.label}</span>)}
      </div>
      {selected&&<><p>{positionLabel(selected,room)}</p><div className="actions">
        <label>From left (%) <input className="number" type="number" min={0} max={100} value={Math.round(selected.x*100)} onChange={e=>{const x=e.target.valueAsNumber/100;if(x>=0&&x<=1&&x!==selected.x)move({...selected,x});}}/></label>
        <label>From front (%) <input className="number" type="number" min={0} max={100} value={Math.round(selected.y*100)} onChange={e=>{const y=e.target.valueAsNumber/100;if(y>=0&&y<=1&&y!==selected.y)move({...selected,y});}}/></label>
      </div></>}
    </section>
    <section className="panel">
      <h2>Measure corners and seats</h2>
      <ol>
        <li>Keep the same speaker or subwoofer output, sweep range, level, and DSP settings throughout. Run a sweep in REW with the mic in each corner.</li>
        <li>Move the mic to seated ear height. Measure at least two candidate seats. Keep the speakers fixed and repeat the same sweep.</li>
        <li>Export each REW measurement as text and upload it beside its position. The ranking updates automatically once a seat has data.</li>
      </ol>
      {(error||storageError||rankError)&&<p className="notice" role="alert">{error||storageError||rankError}</p>}
      <div className="seatmeasurements">{room.rows.map(row=><div key={row.id} className="seatrow">
        <div><strong>{row.label}</strong><small>{row.file??positionLabel(row.position,room)}</small></div>
        <input type="file" accept=".txt,.csv,.tsv" aria-label={'Upload '+row.label+' sweep'} onChange={e=>{const file=e.target.files?.[0];if(file)void importSweep(row.id,file);e.target.value='';}}/>
        {row.kind==='seat'&&<button onClick={()=>{setRoom({...room,rows:room.rows.filter(item=>item.id!==row.id)});if(place===row.id)setPlace('left');}}>Remove</button>}
      </div>)}</div>
      {ranking?.issues.map(issue=><p className="notice" key={issue.id}>{room.rows.find(row=>row.id===issue.id)?.label}: {issue.message}.</p>)}
    </section>
    <section className="panel">
      <h2>Seat ranking</h2>
      <p>Scores compare 25–250 Hz bass response after matching the median level. Lower is better. Deep nulls add a penalty. Corner sweeps give reference measurements, and only measured seats are ranked.</p>
      {!best&&<p>Upload a seat measurement to see results.</p>}
      {best&&<p className="seatbest"><strong>{room.rows.find(row=>row.id===best.id)?.label}</strong> {ranking?.seats.length===1?'is the only scored seat. Measure another to compare.':'has the smoothest measured bass response by this score.'}</p>}
      {ranking&&ranking.seats.length>0&&<div className="tablewrap"><table><thead><tr><th>Seat</th><th>Score</th><th>RMS deviation</th><th>Deepest dip</th></tr></thead><tbody>{ranking.seats.map(row=><tr key={row.id}><th>{room.rows.find(item=>item.id===row.id)?.label}</th><td>{row.score.toFixed(2)}</td><td>{row.rms.toFixed(2)} dB</td><td>{row.lowest.toFixed(1)} dB at {row.lowestHz} Hz</td></tr>)}</tbody></table></div>}
      {(ranking?.corners.length??0)>0&&<p>{ranking?.corners.length} of 4 corner sweeps cover the scoring range.</p>}
    </section>
  </div>;
}
