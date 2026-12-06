import {useEffect,useState} from 'react';
import {api} from './api';

type Entry={id:string;type:'tracks'|'albums'|'artists';title:string;artists:string[]};

export function Tidal(){
  const [ready,setReady]=useState<boolean|null>(null),[query,setQuery]=useState(''),[pending,setPending]=useState(false);
  const [results,setResults]=useState<Entry[]|null>(null),[error,setError]=useState('');
  useEffect(()=>{api<{configured:boolean}>('/tidal/status').then(state=>setReady(state.configured)).catch(e=>setError(e.message));},[]);
  async function search(){
    setPending(true);
    setError('');
    setResults(null);
    try{
      const data=await api<{results:Entry[]}>('/tidal/search?q='+encodeURIComponent(query.trim()));
      setResults(data.results);
    }catch(e){setError((e as Error).message);}
    finally{setPending(false);}
  }
  return <section className="panel">
    <h2>Search the TIDAL catalog</h2>
    <p>Search TIDAL metadata. Playback and account features are unavailable.</p>
    {ready===false&&<p>Configure your TIDAL developer app credentials and country code on the OpenRoom Core to enable search.</p>}
    {ready&&<form className="actions" onSubmit={e=>{e.preventDefault();if(query.trim().length>=2&&!pending)void search();}}>
      <label>Track, album or artist <input value={query} maxLength={150} onChange={e=>setQuery(e.target.value)} /></label>
      <button type="submit" className="primary" disabled={query.trim().length<2||pending}>Search TIDAL</button>
    </form>}
    {pending&&<p role="status">Searching TIDAL…</p>}
    {error&&<p className="notice" role="alert">{error}</p>}
    {results?.length===0&&<p>No TIDAL results found.</p>}
    {(['tracks','albums','artists'] as const).map(type=>{
      const rows=results?.filter(row=>row.type===type)??[];
      return rows.length>0&&<div className="tidal-results" key={type}><h3>{type[0].toUpperCase()+type.slice(1)}</h3>{rows.map(row=><div className="track" key={row.id}><div className="tracktitle"><strong>{row.title}</strong>{row.artists.length>0&&<small>{row.artists.join(', ')}</small>}</div><small>TIDAL</small></div>)}</div>;
    })}
  </section>;
}
