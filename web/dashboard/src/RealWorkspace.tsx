import { useCallback, useEffect, useMemo, useState } from 'react';
import { BackendSessionClient, createBackendServices, type StoredFrame } from './services/backendServices';
import { LiveFeed } from './components/LiveFeed';
import { CameraFrameImage } from './components/CameraFrameImage';
import { DesktopTesting } from './components/DesktopTesting';
import type { CameraFeedFrame, Question } from './models/types';

export function RealWorkspace({leave}:{leave:()=>void}){
  const [id,setId]=useState(''),[token,setToken]=useState(''),[key,setKey]=useState('');
  const [client,setClient]=useState<BackendSessionClient>();
  const [consent,setConsent]=useState(false),[language,setLanguage]=useState('en');
  const [error,setError]=useState(''),[text,setText]=useState(''),[revision,setRevision]=useState(0);
  const [frames,setFrames]=useState<StoredFrame[]>([]),[questions,setQuestions]=useState<Question[]>([]);
  const [preview,setPreview]=useState<CameraFeedFrame>(),[selected,setSelected]=useState<StoredFrame>();
  const [reveal,setReveal]=useState(false),[status,setStatus]=useState('');
  const [desktop,setDesktop]=useState(false);
  const sessionUnavailable=useCallback((message:string)=>{
    setClient(undefined);setToken('');setFrames([]);setQuestions([]);setPreview(undefined);setSelected(undefined);
    setDesktop(false);setError(message);
  },[]);
  const services=useMemo(()=>client?createBackendServices(client):undefined,[client]);
  useEffect(()=>{
    if(!client)return;
    const timer=setInterval(()=>setRevision(n=>n+1),5000);
    const hide=()=>{if(document.hidden){setClient(undefined);setFrames([]);setQuestions([]);setPreview(undefined);setSelected(undefined);setToken('');}};
    document.addEventListener('visibilitychange',hide);
    return()=>{clearInterval(timer);document.removeEventListener('visibilitychange',hide);};
  },[client]);
  useEffect(()=>{
    if(!client||desktop)return;const c=new AbortController();
    // Sequential reads avoid a self-created burst into the single backend worker.
    (async()=>[await client.frames(c.signal,text),await client.questions(c.signal),await client.json('',c.signal)] as const)()
      .then(([f,q,s])=>{if(!c.signal.aborted){setFrames(f);setQuestions(q);setStatus(`Detector: ${s.detector}. OCR enabled: ${s.ocr_enabled}. AI readiness: unknown. Expires: ${s.expires_at}.`);}})
      .catch(()=>{if(!c.signal.aborted){setFrames([]);setQuestions([]);setPreview(undefined);setSelected(undefined);setError('Session unavailable. Check expiry, then refresh or leave.');}});
    return()=>c.abort();
  },[client,text,revision,desktop]);
  useEffect(()=>{
    if(!client||!selected)return;const c=new AbortController();setPreview(undefined);
    client.request(`/frames/${selected.id}/image`,c.signal).then(r=>r.blob()).then(jpeg=>{if(!c.signal.aborted)setPreview({id:String(selected.id),sequence:selected.id,receivedAt:new Date().toISOString(),jpeg});})
      .catch(()=>{if(!c.signal.aborted)setError('Selected frame unavailable.');});
    return()=>c.abort();
  },[client,selected]);
  async function create(){
    setError('');try{
      const r=await fetch('/sessions',{method:'POST',redirect:'error',cache:'no-store',credentials:'omit',signal:AbortSignal.timeout(120000),headers:{Authorization:`Bearer ${key}`,'Content-Type':'application/json'},body:JSON.stringify({consent,language})});
      if(!r.ok)throw new Error();const s=await r.json();setId(s.id);setToken(s.token);setKey('');setClient(new BackendSessionClient(s.id,s.token));
    }catch{setError('Creation failed. Check credentials, local OCR models and backend configuration.');}
  }
  return <main style={{maxWidth:1100,margin:'auto',padding:24}}>
    <h1>WorldOutLoud authorized session</h1><p>Actual backend data. No sample fixtures. Anyone holding a session token can view, send and delete its evidence. Keep it private.</p>
    <button onClick={leave}>Return to demo</button>{error&&<p role="alert">{error}</p>}
    {!client?<section className="card"><h2>Connect over HTTPS</h2><p>Serve this dashboard from the backend HTTPS origin. Credentials stay in memory.</p>
      <label>Session ID<input value={id} onChange={e=>setId(e.target.value)}/></label><label>Session token<input type="password" value={token} onChange={e=>setToken(e.target.value)}/></label>
      <button onClick={()=>{try{if(location.protocol!=='https:')throw new Error();setClient(new BackendSessionClient(id,token));setError('');}catch{setError('Use HTTPS and valid session credentials.');}}}>Join session</button>
      <h2>Create a 15 minute demo session</h2><label>Operator key<input type="password" value={key} onChange={e=>setKey(e.target.value)}/></label>
      <label>OCR language<select value={language} onChange={e=>setLanguage(e.target.value)}><option value="en">English</option><option value="fr">French</option><option value="ar">Arabic</option></select></label>
      <label><input type="checkbox" checked={consent} onChange={e=>setConsent(e.target.checked)}/>I have the tester's consent to store selected images, OCR and questions.</label><button disabled={!consent||location.protocol!=='https:'} onClick={create}>Create session</button>
    </section>:<>
      <section className="card"><h2>Session access</h2><p>Session ID: {id}</p><label><input type="checkbox" checked={reveal} onChange={e=>setReveal(e.target.checked)}/>Reveal token to provision the consenting iPhone</label>{reveal&&<label>Session token<input readOnly value={token}/></label>}
        <p>{status}</p><p>Sampling timestamps are client sampling receipt times. Stored images are historical evidence.</p>
        <button disabled={desktop} onClick={()=>{setRevision(n=>n+1);setError('');}}>Refresh history and status</button>
        <button onClick={()=>setDesktop(value=>!value)}>{desktop?'Close desktop testing':'Open Live Desktop Testing Mode'}</button>
        <button onClick={()=>{setClient(undefined);setToken('');setFrames([]);setQuestions([]);setPreview(undefined);setSelected(undefined);}}>Leave session</button>
        <button onClick={async()=>{try{await client.request('',new AbortController().signal,{method:'DELETE'});leave();}catch{setError('Deletion failed. Retry before leaving; expiry still applies.');}}}>Delete session and all evidence</button>
      </section>{desktop?<><DesktopTesting client={client} onSessionUnavailable={sessionUnavailable}/><p>History/status polling is paused to reduce competition with uploads. Close desktop testing to refresh stored evidence and questions.</p></>:services&&<LiveFeed service={services.liveFeed} context={client.context}/>}
      <section className="card"><h2>Stored frames</h2><label>Search stored OCR or caption<input type="search" value={text} onChange={e=>setText(e.target.value)}/></label><p>{frames.length} stored frames. Selection can reject blurry or duplicate samples.</p>
        <ul>{frames.map(f=><li key={f.id}><button onClick={()=>setSelected(f)}>Frame {f.id}: {f.sampled_at}</button> · {f.objects.map(o=>o.label).join(', ')||'No labels supplied'} · {f.ocr_text}</li>)}</ul>
        {selected&&<><h3>Frame {selected.id} historical evidence</h3>{preview&&<CameraFrameImage frame={preview} description={`Stored historical frame ${selected.id}, sampled ${selected.sampled_at}`}/>}<p>Prepared pixels: {selected.width} × {selected.height}. Detector: {selected.detector}. Boxes and OCR polygons refer to these pixels.</p><pre style={{whiteSpace:'pre-wrap',overflowWrap:'anywhere'}}>{JSON.stringify({objects:selected.objects,ocr:selected.ocr_evidence},null,2)}</pre></>}
      </section><section className="card"><h2>Questions and answers</h2>{questions.map(q=><article key={q.id} lang={q.language??undefined} dir="auto"><h3>{q.question}</h3><p>{q.answer}</p><p>{q.timestamp} · Evidence: {q.evidenceMode??'unknown'} · Frame: {q.frameId??'supplied snapshot'} · {q.speechModel} / {q.visionModel}</p></article>)}</section>
    </>}
  </main>;
}
