import { useLayoutEffect, useRef, useState } from 'react';
import type { BackendSessionClient } from '../services/backendServices';
import { DesktopTestingController, initialDesktopState } from '../services/desktopTesting';

export function DesktopTesting({client,onSessionUnavailable,localMode=false,onStop,refreshHistory,historicalFrame}:{client:BackendSessionClient;onSessionUnavailable?:(message:string)=>void;localMode?:boolean;onStop?:()=>void;refreshHistory?:(signal:AbortSignal)=>Promise<void>;historicalFrame?:number}) {
  const video=useRef<HTMLVideoElement>(null),controller=useRef<DesktopTestingController|undefined>(undefined);
  const [state,setState]=useState(initialDesktopState),[consent,setConsent]=useState(false);
  const [now,setNow]=useState(Date.now()),[autoSpeak,setAutoSpeak]=useState(true);
  useLayoutEffect(()=>{
    setState({...initialDesktopState});setConsent(false);
    const session=new DesktopTestingController(client,video.current!,setState,onSessionUnavailable);session.autoSpeak=autoSpeak;controller.current=session;
    session.refreshHistory=refreshHistory;session.historicalFrame=historicalFrame;
    if(localMode)void session.start();
    const hide=()=>{if(document.hidden)session.stop();};const stop=()=>session.stop();
    document.addEventListener('visibilitychange',hide);window.addEventListener('pagehide',stop);
    const clock=setInterval(()=>setNow(Date.now()),1000);
    return()=>{clearInterval(clock);document.removeEventListener('visibilitychange',hide);window.removeEventListener('pagehide',stop);session.dispose();controller.current=undefined;};
  },[client,onSessionUnavailable]);
  useLayoutEffect(()=>{if(controller.current){controller.current.refreshHistory=refreshHistory;controller.current.historicalFrame=historicalFrame;}},[refreshHistory,historicalFrame]);
  const age=state.storedAt ? Math.max(0,(now-Date.parse(state.storedAt))/1000) : undefined;
  return <section className="card padded" aria-label="Live Desktop Testing Mode">
    <h2>{localMode?'Live camera and voice':'Live Desktop Testing Mode'}</h2>
    <p>Actual laptop webcam and microphone. Selected frames and questions are stored in your consented session. Use one sender per session.</p>
    {!localMode&&<label><input type="checkbox" checked={consent} disabled={state.camera!=='stopped'} onChange={e=>setConsent(e.target.checked)}/>I consent to sending webcam samples and voice questions to this session.</label>}
    <video ref={video} autoPlay muted playsInline aria-label="Continuous local webcam preview" style={{width:'100%',maxHeight:420,background:'#111'}}/>
    <div className="actions">
      <button disabled={(!localMode&&!consent)||state.camera!=='stopped'} onClick={()=>void controller.current?.start()}>{localMode?'Restart camera':'Start desktop camera'}</button>
      {!localMode&&<button disabled={state.camera==='stopped'} onClick={()=>controller.current?.stop()}>Stop desktop camera</button>}
      {localMode&&state.camera==='stopped'&&<button onClick={onStop}>End session and return to Start Live</button>}
    </div>
    <dl aria-live="polite">
      <dt>Camera</dt><dd>{state.camera}</dd><dt>Backend (last result)</dt><dd>{state.backend}</dd>
      <dt>Frame processing</dt><dd>{state.processing}</dd><dt>Microphone / question</dt><dd>{state.voice==='asking'?'Whisper / retrieval / Qwen request pending; stage progress unavailable':state.voice}</dd>
      <dt>Speech</dt><dd>{state.speech}</dd>
    </dl>
    <p>Processed: {state.processed}. Stored: {state.stored}. Busy drops: {state.dropped}.</p>
    <p>{age===undefined ? 'No newly stored desktop evidence yet.' : `Last selected frame sampled ${age.toFixed(1)} seconds ago${age>5?' — stale for a new current question':''}.`}</p>
    <p>Sampled JPEGs upload about once a second, with one upload in flight. The local video stays continuous. Sharp duplicate scenes get a newly sampled heartbeat after two seconds. Blur, slow processing or a stalled preview can still leave no fresh evidence.</p>
    {state.expiresAt&&<p>Session expires: {state.expiresAt}</p>}
    {state.error&&<p role="alert">{state.error}</p>}
    <div className="actions">
      <button disabled={state.camera!=='running'||!['idle','ready'].includes(state.voice)} onClick={()=>void controller.current?.record()}>Record question</button>
      <button disabled={state.voice!=='recording'} onClick={()=>controller.current?.stopRecording()}>Stop recording</button>
      <button disabled={state.voice!=='ready'||state.camera!=='running'} onClick={()=>void controller.current?.ask()}>Send question</button>
      <button disabled={state.voice==='idle'} onClick={()=>{controller.current?.cancelQuestion();}}>Cancel question</button>
    </div>
    <p>Recording stops after 55 seconds. Stop recording, then Send question. The camera and uploads continue during recording and answering. Cancellation is local; the server may still be finishing.</p>
    <p>Next question: {historicalFrame===undefined?'current view (fresh evidence required)':`historical frame ${historicalFrame}; cannot establish current surroundings`}.</p>
    <label><input type="checkbox" checked={autoSpeak} onChange={e=>{setAutoSpeak(e.target.checked);if(controller.current){controller.current.autoSpeak=e.target.checked;if(!e.target.checked)controller.current.stopSpeech();}}}/>Automatically speak answers with a local browser voice</label>
    {state.answer&&<article lang={state.answer.language??undefined} dir="auto">
      <h3>Recognized question</h3><p>{state.answer.question}</p><h3>AI answer</h3><p>{state.answer.answer}</p>
      <p>Evidence: {state.answer.evidence_mode}, stored frame {state.answer.frame_id}, sampled {state.answer.sampled_at}. This describes one selected image; it cannot establish ongoing surroundings or navigation safety.</p>
      <p>Latency: {(['transcription_seconds','retrieval_seconds','answering_seconds','total_seconds'] as const).filter(key=>typeof state.answer![key]==='number').map(key=>`${key.replace('_seconds','')}: ${state.answer![key]!.toFixed(2)}s`).join(' · ')||'Not supplied by backend'}</p>
      <button onClick={()=>controller.current?.speak()}>Speak answer</button><button onClick={()=>controller.current?.stopSpeech()}>Stop speaking</button>
    </article>}
    <p>Stop, leaving this view, hiding the tab, camera loss or session expiry releases devices and cancels requests/speech. Starting again is explicit. Stop does not delete retained session evidence.</p>
  </section>;
}
