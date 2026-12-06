import {useEffect,useState} from 'react';
import {api} from './api';

type UpdateStatus = {
  status: 'disabled'|'checking'|'downloading'|'current'|'ready'|'error';
  version?: string;
};

export function Updates(){
  const [update,setUpdate]=useState<UpdateStatus|null>(null);
  const [approved,setApproved]=useState(false);
  const [message,setMessage]=useState('');
  useEffect(()=>{
    let active=true, timer:number|undefined;
    const read=async()=>{
      try{
        const result=await api<UpdateStatus>('/updates');
        if(!active)return;
        setUpdate(result);
        if(result.status==='checking'||result.status==='downloading')timer=window.setTimeout(read,1500);
      }catch{if(active)setUpdate(null);}
    };
    void read();
    return()=>{active=false;window.clearTimeout(timer);};
  },[]);
  if(update?.status!=='ready')return null;
  async function install(){
    setApproved(true);
    try{
      const result=await api<{instructions:string}>('/updates/install','POST');
      setMessage(result.instructions);
    }catch(e){
      setMessage((e as Error).message);
      setApproved(false);
    }
  }
  return <div className="notice" role="status">
    <p>OpenRoom {update.version} is ready to install.</p>
    {message&&<p>{message}</p>}
    <button disabled={approved} onClick={()=>void install()}>Install update</button>
  </div>;
}
