import {useEffect,useState} from 'react';
import {api} from './api';

type Kind='tracks'|'albums'|'artists';
type Entry={id:string;type:Kind;title:string;artists:string[]};
type Account={connected:boolean;available:boolean;pending:boolean;error:string|null};
const categories:Kind[]=['tracks','albums','artists'];
const label=(kind:Kind)=>kind[0].toUpperCase()+kind.slice(1);

export function Tidal(){
  const [playing,setPlaying]=useState<Entry|null>(null);
  const [ready,setReady]=useState(false),[query,setQuery]=useState(''),[pending,setPending]=useState(false);
  const [results,setResults]=useState<Entry[]|null>(null),[error,setError]=useState('');
  const [account,setAccount]=useState<Account|null>(null),[accountError,setAccountError]=useState('');
  const [loginUrl,setLoginUrl]=useState<string|null>(null),[authorizing,setAuthorizing]=useState(false);
  useEffect(()=>{
    api<{configured:boolean}>('/tidal/status').then(state=>setReady(state.configured)).catch(e=>setError(e.message));
    api<Account>('/tidal/account').then(setAccount).catch(e=>setAccountError(e.message));
  },[]);
  useEffect(()=>{
    if(!authorizing)return;
    let active=true;
    const timer=window.setInterval(async()=>{
      try{
        const state=await api<Account>('/tidal/account');
        if(!active)return;
        setAccount(state);
        if(!state.pending){
          setAuthorizing(false);
          setLoginUrl(null);
          setAccountError(state.error??(state.connected?'':'The sign-in request expired. Try again.'));
        }
      }catch(e){
        if(active){setAccountError((e as Error).message);setAuthorizing(false);}
      }
    },1000);
    return()=>{active=false;window.clearInterval(timer);};
  },[authorizing]);
  async function connect(){
    setAccountError('');
    try{
      const result=await api<{url:string|null}>('/tidal/account/connect','POST',{});
      setLoginUrl(result.url);
      setAuthorizing(true);
    }catch(e){setAccountError((e as Error).message);}
  }
  async function disconnect(){
    setAccountError('');
    try{
      const reply=await fetch('/api/tidal/account',{method:'DELETE'});
      if(!reply.ok)throw new Error('Could not disconnect TIDAL.');
      setAccount(await api<Account>('/tidal/account'));
      setReady((await api<{configured:boolean}>('/tidal/status')).configured);
      setResults(null);
      setPlaying(null);
    }catch(e){setAccountError((e as Error).message);}
  }
  async function load(path:string){
    setPending(true);
    setError('');
    setResults(null);
    try{
      const data=await api<{results:Entry[]}>(path);
      setResults(data.results);
    }catch(e){
      setError((e as Error).message);
      setAccount(await api<Account>('/tidal/account').catch(()=>null));
      setReady((await api<{configured:boolean}>('/tidal/status').catch(()=>({configured:false}))).configured);
    }finally{setPending(false);}
  }
  return <>
    <section className="panel">
      <h2>TIDAL account</h2>
      {account?.connected&&<div className="actions"><span>Connected to TIDAL</span><button onClick={()=>void disconnect()}>Disconnect</button></div>}
      {!account?.connected&&account?.available&&<button className="primary" disabled={authorizing} onClick={()=>void connect()}>Connect TIDAL</button>}
      {account&&!account.available&&!account.connected&&<p>Open OpenRoom on its default port 8765 to connect TIDAL.</p>}
      {authorizing&&<p role="status">Finish signing in on TIDAL, then return to OpenRoom.</p>}
      {loginUrl&&<p><a href={loginUrl} target="_blank" rel="noreferrer">Open TIDAL sign-in</a></p>}
      {accountError&&<p className="notice" role="alert">{accountError}</p>}
      {account?.connected&&<div className="actions" aria-label="My TIDAL collection">
        {categories.map(kind=><button key={kind} disabled={pending} onClick={()=>void load('/tidal/collection?kind='+kind)}>Saved {kind}</button>)}
      </div>}
    </section>
    <section className="panel">
      <h2>Search the TIDAL catalog</h2>
      {(ready||account?.connected)&&<form className="actions" onSubmit={e=>{e.preventDefault();if(query.trim().length>=2&&!pending)void load('/tidal/search?q='+encodeURIComponent(query.trim()));}}>
        <label>Track, album or artist <input value={query} maxLength={150} onChange={e=>setQuery(e.target.value)} /></label>
        <button type="submit" className="primary" disabled={query.trim().length<2||pending}>Search TIDAL</button>
      </form>}
      {playing&&<section className="tidal-player" aria-label="TIDAL player">
        <div className="actions">
          <strong>{playing.title}</strong>
          <a href={`https://tidal.com/browse/${playing.type==='tracks'?'track':'album'}/${playing.id}`} target="_blank" rel="noreferrer">Open in TIDAL</a>
          <button type="button" onClick={()=>setPlaying(null)}>Close player</button>
        </div>
        <iframe
          key={`${playing.type}/${playing.id}`}
          src={`https://embed.tidal.com/${playing.type}/${playing.id}`}
          title={`TIDAL player for ${playing.title}`}
          allow="encrypted-media"
          height={playing.type==='tracks'?180:450}
        />
      </section>}
      {pending&&<p role="status">Loading from TIDAL…</p>}
      {error&&<p className="notice" role="alert">{error}</p>}
      {results?.length===0&&<p>No TIDAL results found.</p>}
      {categories.map(type=>{
        const rows=results?.filter(row=>row.type===type)??[];
        return rows.length>0&&<div className="tidal-results" key={type}>
          <h3>{label(type)}</h3>
          {rows.map(row=><div className="track" key={row.id}>
            <div className="tracktitle">
              <strong>{row.title}</strong>
              {row.artists.length>0&&<small>{row.artists.join(', ')}</small>}
            </div>
            {type!=='artists'&&/^\d+$/.test(row.id)&&
              <button type="button" aria-label={`Play ${row.title} on TIDAL`} onClick={()=>setPlaying(row)}>Play</button>}
          </div>)}
        </div>;
      })}
    </section>
  </>;
}
