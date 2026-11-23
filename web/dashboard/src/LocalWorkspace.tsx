import { useCallback, useEffect, useRef, useState } from 'react';
import { BackendSessionClient, type StoredFrame } from './services/backendServices';
import { consumeLaunchCode, localRequest } from './services/localSession';
import { LiveAssistant, primeAudio, stopCue } from './components/LiveAssistant';
import { LANGUAGE_NAMES, strings, type UiLanguage } from './i18n';
import './assistant.css';
import { CameraFrameImage } from './components/CameraFrameImage';
import type { CameraFeedFrame, Question } from './models/types';

export function LocalWorkspace({advanced,demo}:{advanced:()=>void;demo:()=>void}) {
  consumeLaunchCode();
  const [client,setClient]=useState<BackendSessionClient>(),[busy,setBusy]=useState(false),[error,setError]=useState('');
  const [cleanupPending,setCleanupPending]=useState(false);
  const [consent,setConsent]=useState(false),[language,setLanguage]=useState<UiLanguage>('en'),[status,setStatus]=useState('Ready to start');
  // One language drives the interface, warnings, text recognition and the speech hint
  // (Arabic → Whisper Small). Automatic spoken-language detection is opt-in.
  const [autoDetect,setAutoDetect]=useState(false);
  const [frames,setFrames]=useState<StoredFrame[]>([]),[questions,setQuestions]=useState<Question[]>([]);
  const [selected,setSelected]=useState<StoredFrame>(),[preview,setPreview]=useState<CameraFeedFrame>();
  const [historical,setHistorical]=useState<number>(),[search,setSearch]=useState('');
  const [languagePending,setLanguagePending]=useState(false);
  const csrf=useRef<string|undefined>(undefined),operation=useRef<AbortController|undefined>(undefined);
  const intent=useRef(false),alive=useRef(true),renewing=useRef(false);
  const action=useRef(0);
  const clear=useCallback(()=>{setClient(undefined);setFrames([]);setQuestions([]);setPreview(undefined);setSelected(undefined);setHistorical(undefined);},[]);
  async function start() {
    if(busy || !consent || cleanupPending || document.hidden)return;
    intent.current=true;setBusy(true);setError('');setStatus('Connecting to your local application…');
    const ticket=++action.current;
    const abort=new AbortController();operation.current=abort;
    try {
      const grant=await localRequest('/bootstrap',abort.signal);csrf.current=grant.csrf;
      const session=await localRequest('/session',abort.signal,csrf.current,{consent:true,language});
      if(!alive.current || !intent.current || abort.signal.aborted || ticket!==action.current)return;
      setClient(new BackendSessionClient(session.id,session.token));setStatus('Session ready; requesting camera permission');
    }catch(e){if(alive.current&&!abort.signal.aborted){intent.current=false;setError(e instanceof Error?e.message:'Local launch failed.');setStatus('Unable to start');}}
    finally {if(alive.current&&ticket===action.current)setBusy(false);}
  }
  const stop=useCallback(async()=>{
    const ticket=++action.current;
    intent.current=false;renewing.current=false;operation.current?.abort();clear();setBusy(true);setCleanupPending(true);setStatus('Devices stopped; deleting this local session…');setError('');
    try {
      if(!csrf.current)csrf.current=(await localRequest('/bootstrap',new AbortController().signal)).csrf;
      await localRequest('/session',new AbortController().signal,csrf.current);
      if(alive.current&&ticket===action.current){setCleanupPending(false);setStatus('Stopped. This local session and its evidence were deleted.');}
    }catch(e){if(alive.current){setError(`${e instanceof Error?e.message:'Deletion failed.'} Devices are stopped. Press Stop Live again to retry deletion; server expiry still applies.`);setStatus('Stopped; deletion needs retry');}}
    finally {if(alive.current&&ticket===action.current)setBusy(false);}
  },[clear]);
  const unavailable=useCallback((message:string)=>{
    clear();setError(message);setStatus('Replacing the expired or full session; prior evidence will be deleted');
    if(intent.current && !document.hidden)renewing.current=true;
  },[clear]);
  useEffect(()=>{
    if(!client && renewing.current && !busy){renewing.current=false;const ticket=action.current;setBusy(true);void (async()=>{
      try{await localRequest('/session',new AbortController().signal,csrf.current);if(ticket===action.current&&intent.current)await start();}
      catch(e){if(ticket===action.current){intent.current=false;setError(e instanceof Error?e.message:'Session replacement failed.');}}
      finally{if(alive.current&&ticket===action.current)setBusy(false);}
    })();}
  },[client,busy]);
  useEffect(()=>{
    alive.current=true;
    const hide=()=>{if(document.hidden && intent.current)void stop();};
    document.addEventListener('visibilitychange',hide);
    return()=>{alive.current=false;intent.current=false;operation.current?.abort();document.removeEventListener('visibilitychange',hide);};
  },[stop]);
  const refresh=useCallback(async(signal:AbortSignal)=>{
    if(!client)return;
    try {
      const f=await client.frames(signal),q=await client.questions(signal);
      if(!signal.aborted){setFrames(f);setQuestions(q);setStatus('Live session connected. Showing actual stored evidence.');}
    }catch(e){if(!signal.aborted)setStatus(`History update delayed: ${e instanceof Error?e.message:'backend unavailable'}`);}
  },[client]);
  useEffect(()=>{
    setPreview(undefined);if(!client||!selected)return;const abort=new AbortController();
    client.request(`/frames/${selected.id}/image`,abort.signal).then(r=>r.blob()).then(jpeg=>{
      if(!abort.signal.aborted)setPreview({id:String(selected.id),sequence:selected.id,receivedAt:selected.sampled_at,jpeg});
    }).catch(e=>{if(!abort.signal.aborted)setError(e instanceof Error?e.message:'Image unavailable');});
    return()=>abort.abort();
  },[client,selected]);
  const visible=frames.filter(f=>`${f.ocr_text} ${f.objects.map(o=>o.label).join(' ')}`.toLowerCase().includes(search.toLowerCase()));
  async function selectLanguage(value:UiLanguage){
    if(languagePending||value===language)return;
    setLanguage(value);if(!client)return;
    const ticket=action.current,abort=new AbortController();operation.current=abort;setLanguagePending(true);
    try{
      await (await client.request('/language',abort.signal,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({language:value})},120000)).json();
      if(alive.current&&ticket===action.current)setStatus(`Language: ${LANGUAGE_NAMES[value]}. Camera stays live.`);
    }catch(e){if(!abort.signal.aborted&&alive.current&&ticket===action.current)setError(`Language changed, but warnings and text recognition could not switch. ${e instanceof Error?e.message:'Choose the language again.'}`);}
    finally{if(alive.current)setLanguagePending(false);}
  }
  const t=strings(language);
  const live=!!client;
  // The Stop button is replaced by Start: keep keyboard/screen-reader focus on the main control.
  const startButton=useRef<HTMLButtonElement>(null),wasLive=useRef(false);
  const refocus=useRef(false);
  useEffect(()=>{if(wasLive.current&&!live)refocus.current=true;wasLive.current=live;
    // Focus once the button is enabled again (it is disabled while the session is being deleted).
    if(refocus.current&&!live&&!busy&&!cleanupPending&&startButton.current&&!startButton.current.disabled){refocus.current=false;startButton.current.focus();}},[live,busy,cleanupPending]);
  const speechLanguage=autoDetect?undefined:language;
  return <main className={`wl-app ${live?'is-live':''}`} lang={language} dir={language==='ar'?'rtl':'ltr'}>
    <header className="wl-header">
      <div className="wl-brand"><span className="wl-logo" aria-hidden="true"/><div><strong>WorldOutLoud</strong><span>{t.appTagline}</span></div></div>
      <fieldset className="wl-lang" disabled={languagePending}>
        <legend>{t.languageLabel}</legend>
        {(Object.keys(LANGUAGE_NAMES) as UiLanguage[]).map(code=><label key={code} className={language===code?'selected':''}>
          <input type="radio" name="wl-language" value={code} checked={language===code} onChange={()=>void selectLanguage(code)}/>
          <span lang={code}>{LANGUAGE_NAMES[code]}</span></label>)}
      </fieldset>
    </header>
    {live&&<h1 className="wl-visually-hidden">WorldOutLoud live assistant</h1>}
    <section className="wl-control" aria-label="Live control">
      {!live&&<>
        <h1 className="wl-hero-title">{t.heroTitle}</h1>
        <p className="wl-hero-text">{t.heroText}</p>
        <label className="wl-consent"><input type="checkbox" checked={consent} disabled={busy} onChange={e=>setConsent(e.target.checked)}/><span>{t.consent}</span></label>
      </>}
      {live
        ? <button className="wl-big wl-big-stop" onClick={()=>{stopCue();void stop();}}><span className="wl-big-icon" aria-hidden="true"/>{t.stop}</button>
        : <button ref={startButton} className="wl-big wl-big-start" disabled={!consent||busy||cleanupPending} onClick={()=>{primeAudio();void start();}}><span className="wl-big-icon" aria-hidden="true"/>{busy?t.starting:t.start}</button>}
      {!live&&<p className="wl-muted">{t.permissionHint}</p>}
      <p role="status" className="wl-session-status">{t.status[status]??status}</p>
      {!live&&(busy||cleanupPending)&&<button className="wl-button" onClick={()=>void stop()}>Stop Live</button>}
      {error&&<p className="wl-error" role="alert">{error}</p>}
      {!live&&<p className="wl-safety">{t.safety}</p>}
    </section>
    {client&&<>
      <LiveAssistant client={client} onSessionUnavailable={unavailable} refreshHistory={refresh} historicalFrame={historical}
        onUseCurrentView={()=>setHistorical(undefined)} latestFrame={frames[0]} speechLanguage={speechLanguage}
        ocrLanguage={LANGUAGE_NAMES[language]} languagePending={languagePending} language={language} autoDetect={autoDetect} onAutoDetect={setAutoDetect}/>
      <details className="wl-panel"><summary>Visual memory · {frames.length} saved frames</summary>
        <label className="wl-field">Search stored objects and text<input type="search" value={search} onChange={e=>setSearch(e.target.value)}/></label>
        <p className="wl-muted">{frames.length} actual selected frames. Updates about every five seconds between uploads and questions.</p>
        {historical&&<p role="status">Next question uses historical frame {historical}; it does not show your current surroundings. <button className="wl-button" onClick={()=>setHistorical(undefined)}>Ask about the current view</button></p>}
        <ul className="wl-frames">{visible.map(f=><li key={f.id}><button className="wl-link" onClick={()=>setSelected(f)}>View frame {f.id} · {new Date(f.sampled_at).toLocaleTimeString()}</button> <span>{f.objects.map(o=>`${o.label} ${(100*o.confidence).toFixed(0)}%`).join(', ')||'No detected objects'} · {f.ocr_text||'No recognized text'}</span></li>)}</ul>
        {selected&&<article><h3>Historical frame {selected.id}</h3>{preview&&<div style={{position:'relative',aspectRatio:`${selected.width}/${selected.height}`,maxWidth:720}}><CameraFrameImage frame={preview} description={`Stored historical evidence ${selected.id}`}/>
          <svg viewBox={`0 0 ${selected.width} ${selected.height}`} aria-label="Detected object boxes and OCR polygons on stored evidence" style={{position:'absolute',inset:0,width:'100%',height:'100%',pointerEvents:'none'}}>
            {selected.objects.map((o,index)=><g key={index}><rect x={o.x1} y={o.y1} width={o.x2-o.x1} height={o.y2-o.y1} fill="none" stroke="#00ff88" strokeWidth="2" vectorEffect="non-scaling-stroke"/><text x={o.x1} y={Math.max(18,o.y1-5)} fill="#fff" stroke="#111" strokeWidth="3" paintOrder="stroke" fontSize="18">{o.label} {(o.confidence*100).toFixed(0)}%</text></g>)}
            {selected.ocr_evidence?.lines.map((value,index)=>{
              const line=value as {coordinates?:number[][]};
              return Array.isArray(line?.coordinates)&&line.coordinates.length===4&&line.coordinates.every(point=>point.length===2&&point.every(Number.isFinite))?
                <polygon key={index} points={line.coordinates.map(point=>point.join(',')).join(' ')} fill="none" stroke="#ffd166" strokeWidth="2" vectorEffect="non-scaling-stroke"/>:null;
            })}
          </svg>
        </div>}
          <button className="wl-button" disabled={!preview} onClick={()=>setHistorical(selected.id)}>Ask about this historical frame</button>
          <p>Sampled {selected.sampled_at}. Detector: {selected.detector}. Coordinates refer to prepared pixels {selected.width} × {selected.height}.</p>
          <details><summary>Full stored evidence and coordinates</summary><pre style={{whiteSpace:'pre-wrap',overflowWrap:'anywhere'}}>{JSON.stringify({objects:selected.objects,ocr:selected.ocr_evidence},null,2)}</pre></details>
        </article>}
      </details>
      <details className="wl-panel"><summary>Question history · {questions.length}</summary>{questions.map(q=><article key={q.id} lang={q.language??undefined} dir="auto" className="wl-history"><h3>{q.question}</h3><p>{q.answer}</p><p className="wl-muted">Evidence: {q.evidenceMode}{q.frameId?`; frame ${q.frameId}`:'; live view (not saved)'} · {q.timestamp}</p></article>)}</details>
    </>}
    {!client&&<details className="wl-panel"><summary>Other workspaces</summary><p className="wl-muted">For developers and the iPhone app. The synthetic demo uses no camera or AI.</p><div className="wl-actions"><button className="wl-button" onClick={advanced}>Authenticated iPhone pairing / operator workspace</button><button className="wl-button" onClick={demo}>Open synthetic demo workspace</button></div></details>}
  </main>;
}
