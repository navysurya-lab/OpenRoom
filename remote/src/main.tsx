import {useEffect,useMemo,useState} from 'react';
import {createRoot} from 'react-dom/client';
import {AudioLines, Disc3, Search, Menu, Play, Pause, SkipBack, SkipForward, Square, Heart, Plus, Volume2, ListMusic, Radio, X} from 'lucide-react';
import {api,time,type Track,type Zone,type Player} from './api';
import {Studio} from './studio';
import {Seating} from './seating';
import {Tidal} from './tidal';
import {Addons,StreamBuffer} from './addons';
import {Updates} from './updates';
import './style.css';

const navigation = {
  Discover:['Home','Discover','TIDAL'],
  Library:['Albums','Artists','Tracks','Favorites','Playlists'],
  Playback:['Now Playing','Queue'],
  'Audio Lab':['DSP Studio','Calibration','Room Seating','Signal Path','HQPlayer','Audio Zones'],
  System:['Add-ons','Settings'],
};
const albumKey = (track:Track) => JSON.stringify([track.albumArtist, track.album, track.uri.split('/').slice(0,-1).join('/').replace(/\/(?:disc|disk|cd)[ _-]*\d+$/i,'')]);

function Art({zone,track}:{zone:string; track?:Track|null}) {
  const [failed,setFailed] = useState(false);
  useEffect(()=>setFailed(false),[zone,track?.uri]);
  return <div className="art">{track && !failed ? <img loading="lazy" alt="" src={'/api/'+zone+'/art?uri='+encodeURIComponent(track.uri)} onError={()=>setFailed(true)}/> : <Disc3 aria-hidden="true"/>}</div>;
}
function App(){
  const [page,setPage]=useState('Home'), [menu,setMenu]=useState(false), [query,setQuery]=useState('');
  const [zones,setZones]=useState<Zone[]>([]), [zone,setZone]=useState(''), [state,setState]=useState<Player|null>(null);
  const [library,setLibrary]=useState<Track[]>([]), [lists,setLists]=useState<{playlist:string}[]>([]);
  const [error,setError]=useState(''), [connection,setConnection]=useState(''), [playlist,setPlaylist]=useState('');
  const [groq,setGroq]=useState<boolean|null>(null);
  useEffect(()=>{if(page==='Settings')api<{configured:boolean}>('/integrations/groq').then(result=>setGroq(result.configured)).catch(()=>setGroq(null));},[page]);
  const [selection,setSelection]=useState(''), [loading,setLoading]=useState(true);
  const path='/'+encodeURIComponent(zone);
  useEffect(()=>{Promise.all([api<Zone[]>('/zones'),api<{zone:string|null}>('/settings/zone').catch(()=>({zone:null}))]).then(([values,preference])=>{
    setZones(values);
    const previous=localStorage.getItem('openroom-zone');
    const selected=values.find(value=>value.id===(preference.zone??previous))?.id;
    setZone(selected??values[0]?.id??'');
    if(!preference.zone&&previous&&selected){
      void api('/settings/zone','PUT',{zone:selected}).then(()=>localStorage.removeItem('openroom-zone')).catch(()=>{});
    }
    if (!values.length) setLoading(false);
  }).catch(e=>{setError(e.message);setLoading(false)});},[]);
  useEffect(()=>{
    if(!zone)return;
    let active=true, pending=false;
    const poll=async()=>{
      if(pending)return;
      pending=true;
      try{
        const result=await api<Player>(path+'/state');
        if(active){setState(result);setConnection('');}
      }catch(e){if(active){setState(null);setConnection((e as Error).message);}}
      finally{pending=false;}
    };
    void poll();
    const timer=window.setInterval(poll,1500);
    return()=>{active=false;window.clearInterval(timer);};
  },[zone,path]);
  useEffect(()=>{
    if(!zone)return;
    let active=true;
    const refresh=()=>api<Track[]>(path+'/library').then(result=>{if(active)setLibrary(result)}).catch(()=>{}).finally(()=>{if(active)setLoading(false)});
    void refresh();
    const timer=window.setInterval(refresh,15000);
    api<{playlist:string}[]>(path+'/playlists').then(result=>{if(active)setLists(result)}).catch(()=>{});
    return()=>{active=false;window.clearInterval(timer)};
  },[zone,path]);
  function go(next:string){setPage(next);setSelection('');setQuery('');setMenu(false);}
  function choose(id:string){setState(null);setLibrary([]);setLists([]);setSelection('');setLoading(true);setError('');setZone(id);void api('/settings/zone','PUT',{zone:id}).catch(e=>setError(e.message));}
  async function command(action:string,options:Record<string,unknown>={}){
    if(!zone)return;
    setError('');
    try{
      await api(path+'/action','POST',{action,...options});
      if(action==='favorite')setLibrary(await api<Track[]>(path+'/library'));
      if(action.endsWith('playlist'))setLists(await api<{playlist:string}[]>(path+'/playlists'));
      if(action==='scan')setConnection('Library scan requested. Results refresh automatically.');
    }catch(e){setError((e as Error).message);}
  }
  const found=useMemo(()=>library.filter(t=>query.toLocaleLowerCase().trim().split(/\s+/).every(word=>[t.title,t.album,t.artist,t.albumArtist,t.genre,t.date,t.format].join(' ').toLocaleLowerCase().includes(word))),[library,query]);
  const albumGroups=useMemo(()=>{
    const groups=new Map<string,Track[]>();
    for(const track of found){const key=albumKey(track);const group=groups.get(key);if(group)group.push(track);else groups.set(key,[track]);}
    const number=(value:string|null)=>parseInt(value ?? '',10)||0;
    for(const rows of groups.values())rows.sort((a,b)=>number(a.disc)-number(b.disc)||number(a.track)-number(b.track)||a.title.localeCompare(b.title));
    return groups;
  },[found]);
  const current=state?.current, status=state?.status, playing=status?.state==='play';
  const elapsed=Number(status?.elapsed ?? 0), duration=Number(status?.duration ?? current?.duration ?? 0);
  const volume=Number(status?.volume ?? -1), selectedZone=zones.find(z=>z.id===zone)?.name;
  const canPlay=!!state;
  const quality=(current?.uri.split('.').pop()?.toUpperCase() ?? '')+(status?.audio?' · '+status.audio.split(':')[0]+' Hz':'');
  const table=(tracks:Track[],queued=false)=><div className="tracklist">{tracks.length===0&&<p className="empty">No tracks to show.</p>}{tracks.map(track=><div className="track" key={track.id??track.uri}>
    <button className="icon" disabled={!canPlay} aria-label={'Play '+track.title} onClick={()=>void command('play',queued?{id:Number(track.id)}:{uri:track.uri})}><Play size={16}/></button>
    <div className="tracktitle"><strong>{track.title}</strong><small>{track.artist} · {track.album}</small></div>
    <span className="duration">{time(track.duration)}</span>
    <button className="icon" disabled={!canPlay} aria-label={queued?'Remove from queue':'Add to queue'} onClick={()=>void command(queued?'remove':'add',queued?{id:Number(track.id)}:{uri:track.uri})}>{queued?<X size={16}/>:<Plus size={16}/>}</button>
    {!queued&&<button className={'icon '+(track.favorite?'accent':'')} aria-pressed={!!track.favorite} aria-label="Favorite" onClick={()=>void command('favorite',{uri:track.uri})}><Heart size={16} fill={track.favorite?'currentColor':'none'}/></button>}
  </div>)}</div>;
  const selected=albumGroups.get(selection);
  const libraryPage=['Home','Discover','Albums','Artists','Tracks','Favorites'].includes(page);
  return <div className="shell">
    <aside className={menu?'sidebar open':'sidebar'}><div className="brand"><AudioLines size={24}/> OpenRoom</div>
      <nav aria-label="Main navigation">{Object.entries(navigation).map(([label,pages])=><section key={label}><h2>{label}</h2>{pages.map(item=><button key={item} aria-current={page===item?'page':undefined} onClick={()=>go(item)}>{item}</button>)}</section>)}</nav>
    </aside>
    <main>
      <header className="top"><button className="icon navtoggle" aria-label="Toggle navigation" aria-expanded={menu} onClick={()=>setMenu(!menu)}><Menu/></button>
        <label className="search"><Search size={17}/><input aria-label="Search music" placeholder="Search your library" value={query} onChange={e=>{setQuery(e.target.value);setSelection('');if(!libraryPage)setPage('Tracks');}}/></label>
        <label className="zone"><Radio size={16}/><select aria-label="Audio zone" value={zone} onChange={e=>choose(e.target.value)}>{zones.map(item=><option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
      </header>
      <div className="content">
        <Updates/>
        <h1>{selected?.[0].album??(page==='Home'?'Your library':page)}</h1>
        {error&&<p className="notice" role="alert">{error}</p>}
        {connection&&<p className="notice" role="status">{connection}</p>}
        {libraryPage&&loading&&<p>Loading library…</p>}
        {libraryPage&&!loading&&library.length===0&&<div className="panel empty"><Disc3/><h2>Your shelves are empty</h2><p>Point MPD at your music folder or mounted NAS, then scan from Settings.</p><button className="primary" onClick={()=>go('Settings')}>Open settings</button></div>}
        {libraryPage&&library.length>0&&selected&&<><div className="albumhero"><Art track={selected[0]} zone={zone}/><div><p>{selected[0].albumArtist} {selected[0].date&&' · '+selected[0].date}</p><button className="primary" disabled={!canPlay} onClick={()=>void command('play',{uris:selected.map(t=>t.uri)})}><Play size={16}/>Play album</button> <button disabled={!canPlay} onClick={()=>void command('add',{uris:selected.map(t=>t.uri)})}>Queue album</button></div></div>{table(selected)}</>}
        {libraryPage&&library.length>0&&!selected&&(['Tracks','Favorites'].includes(page)||page==='Artists'&&selection ? table(page==='Favorites'?found.filter(t=>t.favorite):page==='Artists'?found.filter(t=>t.artist===selection):found) : page==='Artists'?<div className="artists">{Array.from(new Set(found.map(t=>t.artist))).sort().map(artist=><button key={artist} onClick={()=>setSelection(artist)}>{artist}</button>)}</div>:<><h2>{page==='Discover'?'Explore your collection':'Albums'}</h2><div className="albums">{[...albumGroups].map(([key,tracks])=><button className="album" key={key} onClick={()=>setSelection(key)}><Art track={tracks[0]} zone={zone}/><strong>{tracks[0].album}</strong><small>{tracks[0].albumArtist}</small></button>)}</div>{found.length===0&&<p>No albums match your search.</p>}</>)}
        {page==='Queue'&&<><div className="actions"><button disabled={!canPlay} onClick={()=>void command('clear')}>Clear queue</button><button disabled={!canPlay} aria-pressed={status?.random==='1'} onClick={()=>void command('random',{value:status?.random==='1'?0:1})}>Shuffle</button><button disabled={!canPlay} aria-pressed={status?.repeat==='1'} onClick={()=>void command('repeat',{value:status?.repeat==='1'?0:1})}>Repeat</button></div>{table(state?.queue??[],true)}</>}
        {page==='Playlists'&&<><form className="actions" onSubmit={e=>{e.preventDefault();void command('save_playlist',{name:playlist})}}><input aria-label="Playlist name" placeholder="Playlist name" value={playlist} onChange={e=>setPlaylist(e.target.value)} required maxLength={100}/><button disabled={!canPlay}>Save current queue</button></form>{lists.map(list=><div className="track" key={list.playlist}><ListMusic size={18}/><strong className="tracktitle">{list.playlist}</strong><button onClick={()=>void command('load_playlist',{name:list.playlist})}>Add to queue</button><button onClick={()=>void command('delete_playlist',{name:list.playlist})}>Delete</button></div>)}</>}
        {page==='Now Playing'&&(current?<div className="albumhero"><Art track={current} zone={zone}/><div><h2>{current.title}</h2><p>{current.artist} · {current.album}</p><p>{quality}</p><button onClick={()=>go('Signal Path')}>Open signal path</button></div></div>:<p>No current track.</p>)}
        {(page==='DSP Studio'||page==='Calibration')&&<Studio/>}
        {page==='Room Seating'&&<Seating/>}
        {page==='Signal Path'&&<div className="signal">{[['Source',current?current.title+' · '+current.uri.split('.').pop()?.toUpperCase():'No track'],['Source resolution',current?.format??'Unavailable'],['Playback engine','MPD'],['Daemon-reported stream',status?.audio??'Unavailable'],['OpenRoom DSP','Preview only'],['Enabled outputs',state?.outputs.filter(o=>o.outputenabled==='1').map(o=>o.outputname).join(', ')||'Unavailable'],['ALSA output parameters',state?.alsa?Object.entries(state.alsa).map(([key,value])=>key+' '+value).join(' · '):'Unavailable'],['End-to-end bit-perfect status','Unverified']].map(([label,value])=><div className="panel" key={label}><small>{label}</small><strong>{value}</strong></div>)}</div>}
        {page==='Audio Zones'&&<div className="signal">{zones.map(item=><button className="panel" key={item.id} onClick={()=>choose(item.id)} aria-pressed={item.id===zone}>{item.name}</button>)}</div>}
        {page==='Settings'&&<div className="panel"><h2>Music sources</h2><p>MPD indexes folders on the Core. Mount SMB, NFS or USB storage on the operating system before configuring MPD.</p><button className="primary" disabled={!canPlay} onClick={()=>void command('scan')}>Scan library</button><h2 className="integration-heading">Groq</h2><p>{groq===null?'Configuration status unavailable.':groq?'Key configured on the Core.':'Optional key is unset.'} Groq is inactive.</p><StreamBuffer/></div>}
        {page==='TIDAL'&&<Tidal/>}
        {page==='Add-ons'&&<Addons zone={zone}/>}
        {page==='HQPlayer'&&<div className="panel"><h2>Integration pending</h2><p>HQPlayer Desktop and Embedded require a separately installed and licensed instance.</p></div>}
      </div>
    </main>
    <footer className="transport"><div className="now"><Art track={current} zone={zone}/><div><strong>{current?.title??'Nothing playing'}</strong><small>{current?.artist??selectedZone??'Select a zone'}</small></div></div>
      <div className="playcenter"><div className="controls"><button className="icon" disabled={!canPlay} aria-label="Previous" onClick={()=>void command('previous')}><SkipBack size={18}/></button><button className="play" disabled={!current&&!state?.queue.length} aria-label={playing?'Pause':'Play'} onClick={()=>void command(playing?'pause':status?.state==='pause'?'resume':'play',status?.state!=='pause'&&!playing?{id:Number(current?.id??state?.queue[0]?.id)}:{})}>{playing?<Pause size={18}/>:<Play size={18}/>}</button><button className="icon" disabled={!canPlay} aria-label="Next" onClick={()=>void command('next')}><SkipForward size={18}/></button><button className="icon" disabled={!current} aria-label="Stop" onClick={()=>void command('stop')}><Square size={13}/></button></div>
      <div className="timeline"><small>{time(elapsed)}</small><input type="range" aria-label="Seek" min={0} max={duration||1} step={0.1} value={Math.min(elapsed,duration)} disabled={!current||duration===0} onChange={e=>{const value=Number(e.target.value);setState(prev=>prev?{...prev,status:{...prev.status,elapsed:String(value)}}:prev)}} onPointerUp={e=>void command('seek',{value:Number(e.currentTarget.value)})} onKeyUp={e=>{if(['ArrowLeft','ArrowRight','Home','End','PageUp','PageDown'].includes(e.key))void command('seek',{value:Number(e.currentTarget.value)})}}/><small>−{time(duration-elapsed)}</small></div></div>
      <div className="playmeta"><label><Volume2 size={17}/><input min={0} max={100} type="range" aria-label="Volume" value={Math.max(0,volume)} disabled={volume<0} onChange={e=>{const value=Number(e.target.value);setState(prev=>prev?{...prev,status:{...prev.status,volume:String(value)}}:prev)}} onPointerUp={e=>void command('volume',{value:Number(e.currentTarget.value)})} onKeyUp={e=>{if(['ArrowLeft','ArrowRight','Home','End','PageUp','PageDown'].includes(e.key))void command('volume',{value:Number(e.currentTarget.value)})}}/></label><button className="statusbutton" onClick={()=>go('Signal Path')} title={selectedZone}>{quality?quality+' · ':''}MPD · DSP preview</button></div>
    </footer>
  </div>;
}
createRoot(document.getElementById('root')!).render(<App/>);
