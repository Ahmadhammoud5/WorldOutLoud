// Launcher capability is read once and immediately removed from browser history.
// It is not the operator key. All session and CSRF tokens remain in memory.
let launchCode: string | undefined;
export function consumeLaunchCode() {
  if(location.hash.startsWith('#local=')) {
    launchCode=location.hash.slice(7);
    history.replaceState(null,'',location.pathname+location.search);
  }
  return launchCode;
}
export async function localRequest(path:string,signal:AbortSignal,csrf?:string,body?:unknown) {
  const code=consumeLaunchCode();
  const method=path==='/bootstrap' ? code?'POST':'GET' : body?'POST':'DELETE';
  const headers:Record<string,string>={'X-WOL-Local':'1'};
  if(code&&path==='/bootstrap')headers.Authorization=`Bearer ${code}`;
  if(csrf)headers['X-WOL-CSRF']=csrf;
  if(body)headers['Content-Type']='application/json';
  const response=await fetch(`/local${path}`,{method,signal:AbortSignal.any([signal,AbortSignal.timeout(130000)]),
    credentials:'same-origin',redirect:'error',cache:'no-store',headers,...(body?{body:JSON.stringify(body)}:{})});
  if(!response.ok){const data=await response.json().catch(()=>null);throw new Error(`HTTP ${response.status}: ${typeof data?.detail==='string'?data.detail:'Local application request failed.'}`);}
  if(path==='/bootstrap')launchCode=undefined;
  return response.status===204?undefined:response.json();
}
