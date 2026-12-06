export type Track = {uri:string; title:string; artist:string; albumArtist:string; album:string; date:string|null; track:string|null; disc:string|null; genre:string|null; duration:number; format:string|null; id:string|null; favorite?:boolean};
export type Zone = {id:string;name:string};
export type Player = {status:Record<string,string>; current:Track|null; queue:Track[]; outputs:Record<string,string>[]; alsa:Record<string,string>|null; verified:boolean};
export async function api<T>(path:string, method = 'GET', body?: unknown):Promise<T> {
  const res = await fetch('/api' + path, {method, headers:body === undefined ? {} : {'Content-Type':'application/json'}, body:body === undefined ? undefined : JSON.stringify(body)});
  const data = await res.json();
  if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Check the submitted values.');
  return data;
}
export const time = (seconds:number) => {
  const n = Math.max(0,Math.floor(seconds || 0));
  return Math.floor(n/60) + ':' + String(n%60).padStart(2,'0');
};
