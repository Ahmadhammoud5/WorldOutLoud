// Launcher capability is read once and immediately removed from browser history.
// It is not the operator key. All session and CSRF tokens remain in memory.
let launchCode: string | undefined;
let pairCode: string | undefined;
export function consumeLaunchCode() {
  if(location.hash.startsWith('#local=')) {
    launchCode=location.hash.slice(7);
    history.replaceState(null,'',location.pathname+location.search);
  } else if(/^#pair=\d{6}$/.test(location.hash)) {
    // Phone link printed by the laptop (start-worldoutloud.ps1 -Lan); single use, removed from history.
    pairCode=location.hash.slice(6);
    history.replaceState(null,'',location.pathname+location.search);
  }
  return launchCode;
}
/** A pairing code from the page address, once. */
export function takePairCode() { consumeLaunchCode(); const code=pairCode; pairCode=undefined; return code; }
/** Opened from another device on the Wi-Fi (not this computer's own browser). */
export function onPhoneAddress() { return !['localhost','127.0.0.1','[::1]'].includes(location.hostname); }

async function failure(response: Response, fallback: string) {
  const data=await response.json().catch(()=>null);
  return new LocalRequestError(response.status,`HTTP ${response.status}: ${typeof data?.detail==='string'?data.detail:fallback}`);
}
export class LocalRequestError extends Error { constructor(readonly status:number,message:string){super(message);} }

export async function localRequest(path:string,signal:AbortSignal,csrf?:string,body?:unknown) {
  const code=consumeLaunchCode();
  const method=path==='/bootstrap' ? code?'POST':'GET' : body?'POST':'DELETE';
  const headers:Record<string,string>={'X-WOL-Local':'1'};
  if(code&&path==='/bootstrap')headers.Authorization=`Bearer ${code}`;
  if(csrf)headers['X-WOL-CSRF']=csrf;
  if(body)headers['Content-Type']='application/json';
  const response=await fetch(`/local${path}`,{method,signal:AbortSignal.any([signal,AbortSignal.timeout(130000)]),
    credentials:'same-origin',redirect:'error',cache:'no-store',headers,...(body?{body:JSON.stringify(body)}:{})});
  if(!response.ok)throw await failure(response,'Local application request failed.');
  if(path==='/bootstrap')launchCode=undefined;
  return response.status===204?undefined:response.json();
}

/** Phone: exchanges the six-digit code shown on the laptop for this browser's grant. */
export async function pairDevice(code:string,signal:AbortSignal):Promise<{csrf:string}> {
  const response=await fetch('/local/bootstrap',{method:'POST',signal:AbortSignal.any([signal,AbortSignal.timeout(20000)]),
    credentials:'same-origin',redirect:'error',cache:'no-store',headers:{'X-WOL-Local':'1','X-WOL-Pair':code}});
  if(!response.ok)throw await failure(response,'Pairing failed.');
  return response.json();
}

/** Laptop only: phone address and current pairing code (404 when phone access is off). */
export async function pairingInfo(signal:AbortSignal):Promise<{url:string;code:string;expires_in:number;certificate_url:string|null}> {
  const response=await fetch('/local/pairing',{signal:AbortSignal.any([signal,AbortSignal.timeout(15000)]),
    credentials:'same-origin',redirect:'error',cache:'no-store',headers:{'X-WOL-Local':'1'}});
  if(!response.ok)throw await failure(response,'Phone access information unavailable.');
  return response.json();
}
