import {useEffect,useMemo,useState} from 'react';
import {Plus,X} from 'lucide-react';
import {api} from './api';
import {NumberInput} from './number-input';

const channels=['Left','Right','Stereo'] as const;
const types={PK:'Peak',LS:'Low shelf',HS:'High shelf',LP:'Low-pass',HP:'High-pass',NO:'Notch',BP:'Band-pass',AP:'All-pass'};
type Channel=typeof channels[number];
type Filter={channel:Channel;type:keyof typeof types;frequency:number;gain:number;q:number;enabled:boolean};
type Profile={filters:Filter[];rate:number;left_gain:number;right_gain:number;left_delay:number;right_delay:number;left_invert:boolean;right_invert:boolean;headroom:number|null};
type Analysis={frequency:number[];left:number[];right:number[];recommendedHeadroom:number;peakBoost:number};
type Measurement={channel:'Left'|'Right';points:[number,number][];name:string};
const defaults:Profile={filters:[],rate:48000,left_gain:0,right_gain:0,left_delay:0,right_delay:0,left_invert:false,right_invert:false,headroom:null};
const x=(hz:number)=>52+(Math.log10(hz/20)/3)*718;
const ticks=[20,50,100,200,500,1000,2000,5000,10000,20000];

function interpolated(a:Analysis,side:'left'|'right',hz:number){
  const index=(Math.log10(hz/20)/3)*(a.frequency.length-1);
  const low=Math.max(0,Math.floor(index)), high=Math.min(a.frequency.length-1,low+1);
  return a[side][low]+(a[side][high]-a[side][low])*(index-low);
}

export function Studio(){
  const [profile,setProfile]=useState<Profile>(defaults),[analysis,setAnalysis]=useState<Analysis|null>(null);
  const [channel,setChannel]=useState<Channel>('Left'),[error,setError]=useState(''),[graphError,setGraphError]=useState(''),[input,setInput]=useState('');
  const [preview,setPreview]=useState<{filters:Filter[];errors:string[]}|null>(null);
  const [saved,setSaved]=useState<(Profile&{name:string})[]>([]),[name,setName]=useState('');
  const [measurements,setMeasurements]=useState<Measurement[]>([]),[measurementSide,setMeasurementSide]=useState<'Left'|'Right'>('Left');
  const [target,setTarget]=useState('off'),[scale,setScale]=useState('24'),[center,setCenter]=useState(0);
  const [visible,setVisible]=useState({left:true,right:true,measured:true,predicted:true});
  const [marker,setMarker]=useState(1000);
  const [fir,setFir]=useState<{name:string;channels:number;frames:number;rate:number;bits:number;duration_ms:number}|null>(null);
  const reload=()=>api<(Profile&{name:string})[]>('/profiles').then(setSaved).catch(e=>setError(e.message));
  useEffect(()=>{void reload()},[]);
  useEffect(()=>{
    let active=true;
    setGraphError('');
    const timer=setTimeout(()=>{api<Analysis>('/calibration/response','POST',profile).then(value=>{if(active)setAnalysis(value)}).catch(e=>{if(active){setAnalysis(null);setGraphError(e.message)}});},170);
    return()=>{active=false;clearTimeout(timer)};
  },[profile]);
  const change=(index:number,patch:Partial<Filter>)=>setProfile(current=>({...current,filters:current.filters.map((row,i)=>i===index?{...row,...patch}:row)}));
  const alter=async(task:()=>Promise<void>)=>{setError('');try{await task()}catch(e){setError((e as Error).message)}};
  const curves=useMemo(()=>{
    const result:{key:string;color:string;dash?:string;points:[number,number][]}[]=[];
    if(analysis){
      if(visible.left)result.push({key:'Left EQ',color:'#57d6bb',points:analysis.frequency.map((hz,i)=>[hz,analysis.left[i]])});
      if(visible.right)result.push({key:'Right EQ',color:'#a7baff',dash:'7 4',points:analysis.frequency.map((hz,i)=>[hz,analysis.right[i]])});
    }
    if(target!=='off')result.push({key:'Target',color:'#eeeeef',dash:'2 5',points:ticks.map(hz=>[hz,target==='flat'?0:-1.25*Math.log2(hz/1000)])});
    for(const measurement of measurements){
      const side=measurement.channel==='Left'?'left':'right';
      if(!visible[side])continue;
      if(visible.measured)result.push({key:measurement.channel+' measured',color:side==='left'?'#ffbc8d':'#f5a6cb',dash:side==='right'?'7 4':undefined,points:measurement.points});
      if(analysis&&visible.predicted)result.push({key:measurement.channel+' predicted',color:side==='left'?'#ffbc8d':'#f5a6cb',dash:'2 5',points:measurement.points.map(([hz,db])=>[hz,db+interpolated(analysis,side,hz)])});
    }
    return result;
  },[analysis,measurements,target,visible]);
  const y=(db:number)=>132-(db-center)*109/Number(scale);
  function download(content:string, type:string, filename:string){
    const url=URL.createObjectURL(new Blob([content],{type}));
    const anchor=document.createElement('a');
    anchor.href=url;
    anchor.download=filename;
    anchor.click();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  async function exportWindowsDsp(){
    const response=await fetch('/api/calibration/windows-dsp',{
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify(profile),
    });
    if(!response.ok)throw new Error('Could not export the Windows DSP profile.');
    download(await response.text(),'text/plain','openroom-calibration.txt');
  }
  return <div className="studio">
    <p className="notice">Calibration preview · Live processing is inactive.</p>
    {error&&<p role="alert" className="notice">{error}</p>}
    <section className="panel">
      <h2>Frequency response</h2>
      <div className="actions">
        <label>Sample rate <select value={profile.rate} onChange={e=>setProfile({...profile,rate:Number(e.target.value)})}>{[44100,48000,88200,96000,176400,192000,352800,384000,705600,768000].map(rate=><option key={rate} value={rate}>{rate/1000} kHz</option>)}</select></label>
        <label>Scale <select value={scale} onChange={e=>setScale(e.target.value)}>{[6,12,24,48].map(db=><option key={db} value={db}>±{db} dB</option>)}</select></label>
        <label>Center dB <NumberInput className="number" min={-120} max={160} value={center} onValueChange={setCenter}/></label>
        <label>Target <select value={target} onChange={e=>setTarget(e.target.value)}><option value="off">Hidden</option><option value="flat">Flat</option><option value="slope">Downward slope</option></select></label>
      </div>
      {graphError&&<p role="alert">{graphError}</p>}
      <svg className="graph" viewBox="0 0 800 270" role="img" aria-label="Logarithmic frequency response in decibels from 20 hertz to 20 kilohertz">
        <defs><clipPath id="plotBounds"><rect x={52} y={23} width={718} height={218}/></clipPath></defs>
        {ticks.map(hz=><g key={hz}><line x1={x(hz)} x2={x(hz)} y1={23} y2={241}/><text x={x(hz)} y={257} textAnchor="middle">{hz<1000?hz:hz/1000+'k'}</text></g>)}
        {[-1,-0.5,0,0.5,1].map(n=>{const db=center+n*Number(scale);return <g key={n}><line x1={52} x2={770} y1={y(db)} y2={y(db)}/><text x={45} y={y(db)+4} textAnchor="end">{db}</text></g>})}
        <g clipPath="url(#plotBounds)">{curves.map(curve=><polyline key={curve.key} points={curve.points.map(([hz,db])=>x(hz).toFixed(2)+','+y(db).toFixed(2)).join(' ')} fill="none" stroke={curve.color} strokeDasharray={curve.dash} strokeWidth={2}/>)}<line className="marker" x1={x(marker)} x2={x(marker)} y1={23} y2={241}/></g>
      </svg>
      <div className="actions">{Object.entries(visible).map(([key,on])=><label key={key}><input type="checkbox" checked={on} onChange={e=>setVisible({...visible,[key]:e.target.checked})}/> {key}</label>)}
        <label>Marker Hz <NumberInput className="number" min={20} max={20000} value={marker} onValueChange={setMarker}/></label>
      </div>
      <div className="legend">{curves.map(curve=><span key={curve.key}><i style={{borderColor:curve.color,borderTopStyle:curve.dash?'dashed':'solid'}}/>{curve.key}</span>)}</div>
      {analysis&&<p>Estimated EQ headroom <strong>{analysis.recommendedHeadroom} dB</strong> · Combined boost <strong>{analysis.peakBoost} dB</strong> · At {marker} Hz, L {interpolated(analysis,'left',marker).toFixed(2)} dB / R {interpolated(analysis,'right',marker).toFixed(2)} dB</p>}
    </section>
    <section className="panel"><h2>Parametric EQ</h2>
      <div className="actions"><label>Channel <select value={channel} onChange={e=>setChannel(e.target.value as Channel)}>{channels.map(side=><option key={side}>{side}</option>)}</select></label>
        <button onClick={()=>setProfile({...profile,filters:[...profile.filters,{channel,type:'PK',frequency:1000,gain:0,q:1,enabled:true}]})} disabled={profile.filters.length>=192}><Plus size={16}/>Add filter</button>
        <label>Left gain <NumberInput className="number" aria-label="Left gain in decibels" min={-24} max={24} step={0.1} value={profile.left_gain} onValueChange={value=>setProfile(current=>({...current,left_gain:value}))}/></label>
        <label>Right gain <NumberInput className="number" aria-label="Right gain in decibels" min={-24} max={24} step={0.1} value={profile.right_gain} onValueChange={value=>setProfile(current=>({...current,right_gain:value}))}/></label>
      </div>
      <div className="actions">
        {(['left','right'] as const).map(side=><span key={side}><label>{side==='left'?'Left':'Right'} delay (ms) <NumberInput className="number" min={0} max={100} step={0.1} value={profile[`${side}_delay`]} onValueChange={value=>setProfile(current=>({...current,[`${side}_delay`]:value}))}/></label> <label><input type="checkbox" checked={profile[`${side}_invert`]} onChange={e=>setProfile({...profile,[`${side}_invert`]:e.target.checked})}/>Invert polarity</label></span>)}
        <label><input type="checkbox" checked={profile.headroom===null} onChange={e=>setProfile({...profile,headroom:e.target.checked?null:(analysis?.recommendedHeadroom??0)})}/> Automatic headroom</label>
        {profile.headroom!==null&&<label>Headroom dB <NumberInput className="number" min={-60} max={0} step={0.1} value={profile.headroom} onValueChange={value=>setProfile(current=>({...current,headroom:value}))}/></label>}
      </div>
      {analysis&&profile.headroom!==null&&profile.headroom>analysis.recommendedHeadroom&&<p role="status" className="notice">Manual headroom is below the estimated attenuation required by this EQ.</p>}
      <div className="tablewrap"><table><thead><tr><th>#</th><th>On</th><th>Channel</th><th>Type</th><th>Frequency (Hz)</th><th>Gain (dB)</th><th>Q</th><th>Remove</th></tr></thead><tbody>
        {profile.filters.map((row,i)=>row.channel===channel&&<tr key={i}><td>{i+1}</td><td><input aria-label={'Enable filter '+(i+1)} type="checkbox" checked={row.enabled} onChange={e=>change(i,{enabled:e.target.checked})}/></td><td>{row.channel}</td><td><select aria-label="Filter type" value={row.type} onChange={e=>change(i,{type:e.target.value as Filter['type']})}>{Object.entries(types).map(([type,label])=><option value={type} key={type}>{label}</option>)}</select></td>
          {(['frequency','gain','q'] as const).map(key=><td key={key}><NumberInput className="number" aria-label={key} step="any" value={row[key]} onValueChange={value=>change(i,{[key]:value})}/></td>)}
          <td><button className="icon" aria-label={'Remove filter '+(i+1)} onClick={()=>setProfile({...profile,filters:profile.filters.filter((_,n)=>n!==i)})}><X size={17}/></button></td></tr>)}
      </tbody></table></div>
      {!profile.filters.some(row=>row.channel===channel)&&<p>No {channel.toLowerCase()} filters.</p>}
    </section>
    <section className="panel"><h2>Import</h2>
      <label>EQ table or REW filter export<textarea placeholder="Left,PK,45,-3.5,2.0" value={input} onChange={e=>{setInput(e.target.value);setPreview(null)}}/></label>
      <div className="actions"><input type="file" aria-label="EQ filter file" accept=".txt,.csv,.json,.tsv" onChange={e=>{const file=e.target.files?.[0];if(file)void alter(async()=>{setInput(await file.text());setPreview(null)})}}/>
        <button onClick={()=>void alter(async()=>setPreview(await api('/calibration/preview','POST',{text:input,channel}))) }>Preview filters</button></div>
      {preview&&<><p>{preview.filters.length} valid filters</p><ul>{preview.errors.map((message,i)=><li key={i}>{message}</li>)}</ul><div className="previewlist">{preview.filters.map((row,i)=><div key={i}>{row.channel} · {types[row.type]} · {row.frequency} Hz · {row.gain} dB · Q {row.q}{row.enabled?'':' · Off'}</div>)}</div><button disabled={!preview.filters.length||profile.filters.length+preview.filters.length>192} onClick={()=>{setProfile({...profile,filters:[...profile.filters,...preview.filters]});setPreview(null)}}>Add valid filters</button></>}
      <div className="actions"><label>Measurement channel <select value={measurementSide} onChange={e=>setMeasurementSide(e.target.value as 'Left'|'Right')}><option>Left</option><option>Right</option></select></label>
        <label>REW measurement <input type="file" accept=".txt,.csv,.tsv" onChange={e=>{const file=e.target.files?.[0];if(!file)return;const side=measurementSide;void alter(async()=>{
          const points=new Map<number,number>();
          for(const line of (await file.text()).split(/\r?\n/)){
            const [hz,db]=line.trim().split(/[\s,;]+/).map(Number);
            if(hz>=20&&hz<=20000&&Number.isFinite(db))points.set(hz,db);
          }
          if(points.size<2)throw new Error('Expected at least two frequency and dB rows from 20 Hz to 20 kHz.');
          const sorted=[...points].sort((a,b)=>a[0]-b[0]);
          const stride=Math.max(1,Math.ceil(sorted.length/5000));
          setMeasurements(current=>[...current.filter(row=>row.channel!==side),{channel:side,name:file.name,points:sorted.filter((_,i)=>i%stride===0||i===sorted.length-1)}]);
          const peak=Math.max(...sorted.map(p=>p[1]));setCenter(Math.round(peak-8));
        })}}/></label></div>
      {measurements.map(row=><p key={row.channel}>{row.channel} measurement · {row.name} <button onClick={()=>setMeasurements(measurements.filter(item=>item.channel!==row.channel))}>Remove</button></p>)}
      <label>Inspect FIR WAV <input type="file" accept=".wav" onChange={e=>{const file=e.target.files?.[0];if(!file)return;setFir(null);void alter(async()=>{
        const res=await fetch('/api/calibration/fir',{method:'POST',body:file});
        const result=await res.json();if(!res.ok)throw new Error(result.detail);
        setFir({...result,name:file.name});
      })}}/></label>
      {fir&&<p>{fir.name} · {fir.channels} ch · {fir.bits}-bit · {fir.rate/1000} kHz · {fir.frames} taps · {fir.duration_ms} ms impulse duration</p>}
    </section>
    <section className="panel"><h2>Profiles</h2>
      <div className="actions"><input aria-label="Profile name" placeholder="Profile name" value={name} onChange={e=>setName(e.target.value)}/><button disabled={!name.trim()||!analysis} onClick={()=>void alter(async()=>{await api('/profiles/'+encodeURIComponent(name.trim()),'PUT',profile);await reload()})}>Save EQ profile</button><button onClick={()=>download(JSON.stringify(profile,null,2),'application/json','openroom-calibration.json')}>Export JSON</button><button disabled={!analysis} onClick={()=>void alter(exportWindowsDsp)}>Export Windows DSP</button><label>Import profile <input type="file" accept=".json" onChange={e=>{const file=e.target.files?.[0];if(!file)return;void alter(async()=>{const value=JSON.parse(await file.text()) as Profile;const result=await api<Analysis>('/calibration/response','POST',value);setAnalysis(result);setProfile({...defaults,...value})})}}/></label></div>
      {saved.map(item=><div className="profile" key={item.name}><strong>{item.name}</strong><button onClick={()=>{setName(item.name);setProfile({...defaults,...item})}}>Load</button><button onClick={()=>void alter(async()=>{await api('/profiles/'+encodeURIComponent(item.name),'DELETE');await reload()})}>Delete</button></div>)}
    </section>
  </div>;
}
