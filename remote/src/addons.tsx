import {useEffect,useState} from 'react';
import {api} from './api';

type Station={id:number;name:string};
export function Addons({zone}:{zone:string}){
  const [enabled,setEnabled]=useState<boolean|null>(null),[stations,setStations]=useState<Station[]>([]),[error,setError]=useState('');
  useEffect(()=>{api<{enabled:boolean}[]>('/addons').then(rows=>setEnabled(rows[0]?.enabled??false)).catch(e=>setError(e.message));},[]);
  useEffect(()=>{
    if(!enabled)return;
    api<Station[]>('/addons/radio/stations').then(setStations).catch(e=>setError(e.message));
  },[enabled]);
  async function toggle(){
    setError('');
    try{
      const state=await api<{enabled:boolean}>('/addons/radio','PUT',{enabled:!enabled});
      setEnabled(state.enabled);
    }catch(e){setError((e as Error).message);}
  }
  return <div className="studio">
    {error&&<p className="notice" role="alert">{error}</p>}
    <section className="panel">
      <h2>Internet Radio</h2>
      <p>Play the streams configured by your OpenRoom administrator through the selected audio zone.</p>
      <button disabled={enabled===null} aria-pressed={enabled===true} onClick={()=>void toggle()}>{enabled?'Disable Internet Radio':'Enable Internet Radio'}</button>
      {enabled&&stations.length===0&&<p>No stations configured. Set OPENROOM_RADIO_STATIONS on the Core.</p>}
      {enabled&&stations.map(station=><div className="track" key={station.id}><strong className="tracktitle">{station.name}</strong><button disabled={!zone} onClick={()=>{setError('');void api('/'+encodeURIComponent(zone)+'/radio/play','POST',{station:station.id}).catch(e=>setError(e.message));}}>Play</button></div>)}
    </section>
  </div>;
}

export function StreamBuffer(){
  const [state,setState]=useState<{managed:boolean;mib:number|null}|null>(null),[size,setSize]=useState(4),[message,setMessage]=useState('');
  useEffect(()=>{api<{managed:boolean;mib:number|null}>('/settings/stream-buffer').then(value=>{setState(value);setSize(value.mib??4);}).catch(e=>setMessage(e.message));},[]);
  return <section>
    <h2 className="integration-heading">Playback buffer</h2>
    <p>MPD holds decoded audio in memory for local and streamed playback. A larger buffer can absorb short stalls.</p>
    {state?.managed&&<form className="actions" onSubmit={e=>{e.preventDefault();api('/settings/stream-buffer','PUT',{mib:size}).then(()=>setMessage('Saved. Restart OpenRoom to apply the buffer.')).catch(e=>setMessage(e.message));}}>
      <label>Buffer size <select value={size} onChange={e=>setSize(Number(e.target.value))}>{[2,4,8,16,32].map(mib=><option key={mib} value={mib}>{mib} MiB</option>)}</select></label>
      <button type="submit">Save buffer</button>
    </form>}
    {state?.managed===false&&<p>For a separately managed MPD instance, set <code>audio_buffer_size</code> on the playback host.</p>}
    {message&&<p role="status">{message}</p>}
  </section>;
}
