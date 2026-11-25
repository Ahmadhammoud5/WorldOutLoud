import { requestMotionAccess } from './services/deviceMotion';
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { BackendSessionClient, type StoredFrame } from './services/backendServices';
import { LocalRequestError, consumeLaunchCode, localRequest, onPhoneAddress, pairDevice, takePairCode } from './services/localSession';
import { LiveAssistant, primeAudio, stopCue, type LiveSummary } from './components/LiveAssistant';
import { LANGUAGE_NAMES, strings, type UiLanguage } from './i18n';
import { appStrings } from './appStrings';
import { livePrefs, loadPreferences, savePreferences, type Preferences } from './services/preferences';
import { Icon, type IconName } from './components/Icons';
import { HelpView } from './components/HelpView';
import { MemoryView, validEvents, type SignEvent } from './components/MemoryView';
import { SettingsView } from './components/SettingsView';
import type { Question } from './models/types';
import './assistant.css';

type View = 'home' | 'voice' | 'memory' | 'help' | 'settings';
const VIEWS: [View, IconName][] = [['home', 'home'], ['voice', 'mic'], ['memory', 'memory'], ['help', 'help'], ['settings', 'settings']];
const viewFromHash = (): View => { const value = location.hash.slice(1); return (VIEWS.some(([v]) => v === value) ? value : 'home') as View; };
/** Phone browsers: whether this page can pair/start (unknown until the first check). */
type Access = 'unknown' | 'ready' | 'pair' | 'disabled' | 'wrong';

export function LocalWorkspace({advanced,demo}:{advanced:()=>void;demo:()=>void}) {
  consumeLaunchCode();
  const phone = onPhoneAddress();
  const [prefs,setPrefs]=useState<Preferences>(loadPreferences);
  const update=useCallback((patch:Partial<Preferences>)=>setPrefs(value=>{const next={...value,...patch};savePreferences(next);return next;}),[]);
  const language=prefs.language;
  const [view,setView]=useState<View>(viewFromHash);
  const [client,setClient]=useState<BackendSessionClient>(),[busy,setBusy]=useState(false),[error,setError]=useState('');
  const [cleanupPending,setCleanupPending]=useState(false);
  const [consent,setConsent]=useState(false),[status,setStatus]=useState('Ready to start');
  const [frames,setFrames]=useState<StoredFrame[]>([]),[questions,setQuestions]=useState<Question[]>([]),[events,setEvents]=useState<SignEvent[]>([]);
  const [historical,setHistorical]=useState<number>();
  /** Language being confirmed by the backend; the committed language changes only after it agrees. */
  const [switching,setSwitching]=useState<UiLanguage>();
  const [summary,setSummary]=useState<LiveSummary>();
  const [access,setAccess]=useState<Access>(phone?'unknown':'ready');
  const [pairCode,setPairCode]=useState(''),[pairing,setPairing]=useState(false);
  const granting=useRef<Promise<void>|undefined>(undefined);
  const csrf=useRef<string|undefined>(undefined),operation=useRef<AbortController|undefined>(undefined);
  const intent=useRef(false),alive=useRef(true),renewing=useRef(false);
  const action=useRef(0);
  const memoryOpen=useRef(view==='memory');memoryOpen.current=view==='memory';
  const clear=useCallback(()=>{setClient(undefined);setFrames([]);setQuestions([]);setEvents([]);setHistorical(undefined);setSummary(undefined);},[]);
  const a=appStrings(language),t=strings(language);

  // Navigation: hash routes (#voice …) so Back works; focus moves to the new screen's heading.
  const heading=useRef<HTMLHeadingElement>(null),moved=useRef(false);
  useEffect(()=>{const change=()=>{if(!/^#(local|pair)=/.test(location.hash))setView(viewFromHash());};window.addEventListener('hashchange',change);return()=>window.removeEventListener('hashchange',change);},[]);
  const go=(next:View)=>{moved.current=true;if(location.hash!==`#${next}`)history.pushState(null,'',`#${next}`);setView(next);};
  useEffect(()=>{document.title=`WorldOutLoud · ${a.nav[view]}`;if(moved.current){moved.current=false;heading.current?.focus({preventScroll:true});window.scrollTo(0,0);}},[view,a]);
  // Display preferences apply to the whole document (background, scrollbars, colour scheme).
  useLayoutEffect(()=>{const root=document.documentElement;root.lang=language;root.dir=language==='ar'?'rtl':'ltr';
    if(prefs.theme==='system')delete root.dataset.theme;else root.dataset.theme=prefs.theme;
    root.dataset.text=prefs.textSize;if(prefs.motion==='reduce')root.dataset.motion='reduce';else delete root.dataset.motion;},[language,prefs.theme,prefs.textSize,prefs.motion]);

  // Launcher capability (laptop) or pairing (phone) is exchanged for this browser's grant before Start.
  useEffect(()=>{
    const abort=new AbortController();
    if(!phone){
      // Exchange the 60-second launcher capability at once (Start may come minutes later); Start awaits this same request.
      if(consumeLaunchCode()){const request=localRequest('/bootstrap',abort.signal).then(grant=>{csrf.current=grant.csrf;});
        granting.current=request;request.catch(()=>undefined).finally(()=>{if(granting.current===request)granting.current=undefined;});}
      return()=>abort.abort();
    }
    const code=takePairCode();
    (async()=>{
      try{const grant=await localRequest('/bootstrap',abort.signal);csrf.current=grant.csrf;setAccess('ready');}
      catch(e){
        if(abort.signal.aborted)return;
        const status=e instanceof LocalRequestError?e.status:0;
        if(status===401&&code){try{const grant=await pairDevice(code,abort.signal);csrf.current=grant.csrf;setAccess('ready');setStatus(appStrings(language).paired);return;}catch(pairError){if(!abort.signal.aborted)setError(pairError instanceof Error?pairError.message:'Pairing failed.');}}
        setAccess(status===401?'pair':status===404?'disabled':status===403?'wrong':'pair');
      }
    })();
    return()=>abort.abort();
    // Once per page load.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  },[]);
  async function pair(){
    if(pairing||!/^\d{6}$/.test(pairCode))return;
    setPairing(true);setError('');setStatus(a.pairing);
    try{const grant=await pairDevice(pairCode,new AbortController().signal);csrf.current=grant.csrf;setAccess('ready');setPairCode('');setStatus(a.paired);}
    catch(e){setError(e instanceof Error?e.message:'Pairing failed.');setStatus('Ready to start');}
    finally{setPairing(false);}
  }

  async function start() {
    if(busy || !consent || cleanupPending || document.hidden || access!=='ready')return;
    // iOS grants the motion sensor (camera tilt: wall vs ceiling) only from this tap; refusal changes nothing else.
    void requestMotionAccess();
    intent.current=true;setBusy(true);setError('');setStatus('Connecting to your local application…');
    const ticket=++action.current;
    const abort=new AbortController();operation.current=abort;
    try {
      if(granting.current)await granting.current.catch(()=>undefined);
      if(!csrf.current)csrf.current=(await localRequest('/bootstrap',abort.signal)).csrf;
      const session=await localRequest('/session',abort.signal,csrf.current,{consent:true,language});
      if(!alive.current || !intent.current || abort.signal.aborted || ticket!==action.current)return;
      setClient(new BackendSessionClient(session.id,session.token));setStatus('Session ready; requesting camera permission');
    }catch(e){if(alive.current&&!abort.signal.aborted){intent.current=false;
      if(e instanceof LocalRequestError&&e.status===401&&phone){csrf.current=undefined;setAccess('pair');}
      setError(e instanceof Error?e.message:'Local launch failed.');setStatus('Unable to start');}}
    finally {if(alive.current&&ticket===action.current)setBusy(false);}
  }
  const stop=useCallback(async(reason?:string)=>{
    const ticket=++action.current;
    intent.current=false;renewing.current=false;operation.current?.abort();clear();setBusy(true);setCleanupPending(true);setStatus('Devices stopped; deleting this local session…');setError('');setSwitching(undefined);
    try {
      if(!csrf.current)csrf.current=(await localRequest('/bootstrap',new AbortController().signal)).csrf;
      await localRequest('/session',new AbortController().signal,csrf.current);
      if(alive.current&&ticket===action.current){setCleanupPending(false);setStatus(reason??'Stopped. This local session and its evidence were deleted.');}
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
  // A locked screen or background tab cannot keep the camera: stop and delete rather than pretend to be live.
  const hiddenMessage=useRef(a.stoppedHidden);hiddenMessage.current=a.stoppedHidden;
  useEffect(()=>{
    alive.current=true;
    const hide=()=>{if(document.hidden && intent.current)void stop(hiddenMessage.current);};
    document.addEventListener('visibilitychange',hide);
    return()=>{alive.current=false;intent.current=false;operation.current?.abort();document.removeEventListener('visibilitychange',hide);};
  },[stop]);
  const refresh=useCallback(async(signal:AbortSignal)=>{
    if(!client)return;
    try {
      const f=await client.frames(signal),q=await client.questions(signal);
      // Remembered signs are read only while the Memory screen is open (one more request on the single worker).
      const e=memoryOpen.current?validEvents(await client.json('/events',signal)):undefined;
      if(!signal.aborted){setFrames(f);setQuestions(q);if(e)setEvents(e);setStatus('Live session connected. Showing actual stored evidence.');}
    }catch(e){if(!signal.aborted)setStatus(`History update delayed: ${e instanceof Error?e.message:'backend unavailable'}`);}
  },[client]);
  useEffect(()=>{if(view!=='memory'||!client)return;const abort=new AbortController();void refresh(abort.signal);return()=>abort.abort();},[view,client,refresh]);

  /** The committed language changes only after the backend confirms; old-language speech is cancelled meanwhile. */
  async function selectLanguage(value:UiLanguage){
    if(switching||value===language||busy)return;
    if(!client){update({language:value});return;}
    const ticket=action.current,abort=new AbortController();
    setSwitching(value);setError('');setStatus(appStrings(value).languageSwitching);
    try{
      const reply=await (await client.request('/language',abort.signal,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({language:value})},120000)).json();
      if(reply?.language!==value)throw new Error('The server did not confirm the language.');
      if(alive.current&&ticket===action.current){update({language:value});setStatus(`${appStrings(value).languageChanged}: ${LANGUAGE_NAMES[value]}`);}
    }catch(e){if(alive.current&&ticket===action.current)setError(`${a.languageFailed} ${e instanceof Error?e.message:''}`.trim());}
    finally{if(alive.current)setSwitching(undefined);}
  }

  const live=!!client;
  // The Stop button is replaced by Start: keep keyboard/screen-reader focus on the main control.
  const startButton=useRef<HTMLButtonElement>(null),wasLive=useRef(false);
  const refocus=useRef(false);
  useEffect(()=>{if(wasLive.current&&!live)refocus.current=true;wasLive.current=live;
    // Focus once the button is enabled again (it is disabled while the session is being deleted).
    if(refocus.current&&!live&&!busy&&!cleanupPending){const target=startButton.current&&!startButton.current.disabled?startButton.current:heading.current;
      if(target){refocus.current=false;target.focus();}}},[live,busy,cleanupPending]);
  const speechLanguage=prefs.autoDetect?undefined:language;

  // Slots the live assistant portals into (only those of the current screen exist).
  const [alertSlot,setAlertSlot]=useState<HTMLElement|null>(null),[heroSlot,setHeroSlot]=useState<HTMLElement|null>(null);
  const [statusSlot,setStatusSlot]=useState<HTMLElement|null>(null),[conversationSlot,setConversationSlot]=useState<HTMLElement|null>(null);
  const [cameraSlot,setCameraSlot]=useState<HTMLElement|null>(null),[settingsSlot,setSettingsSlot]=useState<HTMLElement|null>(null),[diagnosticsSlot,setDiagnosticsSlot]=useState<HTMLElement|null>(null);

  const pill=switching?a.languageSwitching:cleanupPending?a.pill.stopping:busy&&!live?a.pill.starting:access==='pair'?a.pill.pairing:
    !live?a.pill.ready:summary?.connection==='lost'?a.pill.offline:summary?.warning?a.pill.warning:summary?.title??a.pill.live;
  const tone=!live?(access==='pair'?'warn':'idle'):summary?.connection==='lost'||summary?.warning?'warn':summary?.camera==='running'?'live':'idle';
  const insecure=typeof window!=='undefined'&&!window.isSecureContext&&phone;
  const startDisabled=!consent||busy||cleanupPending||access!=='ready'||!!insecure;
  const startControl=<button ref={startButton} className="wl-start" disabled={startDisabled} aria-describedby="wl-start-hint"
    onClick={()=>{primeAudio();void start();}}><Icon name="camera"/>{busy&&!cleanupPending?a.starting:a.startCamera}</button>;
  const languagePicker=<fieldset className="wl-lang" disabled={!!switching||busy}>
    <legend>{t.languageLabel}</legend>
    {(Object.keys(LANGUAGE_NAMES) as UiLanguage[]).map(code=><label key={code} className={(switching??language)===code?'selected':''}>
      <input type="radio" name="wl-language" value={code} checked={language===code} onChange={()=>void selectLanguage(code)}/>
      <span lang={code}>{LANGUAGE_NAMES[code]}</span></label>)}
  </fieldset>;

  const startCard=<section className="wl-hero" aria-labelledby="wl-hero-title">
    <div className="wl-hero-row">
      <span className="wl-orb" aria-hidden="true"><Icon name="eye"/></span>
      <span className="wl-badge"><Icon name="sparkle"/>{a.badge}</span>
    </div>
    <h2 id="wl-hero-title" className="wl-hero-title">{a.heroTitle}</h2>
    <p className="wl-hero-text">{a.heroText}</p>
    {insecure&&<p className="wl-hero-alert" role="alert">{a.insecure}</p>}
    {access==='disabled'&&<p className="wl-hero-alert" role="alert">{a.noLocal}</p>}
    {access==='wrong'&&<p className="wl-hero-alert" role="alert">{a.wrongAddress}</p>}
    {access==='pair'&&<form className="wl-pair" onSubmit={event=>{event.preventDefault();void pair();}}>
      <h3>{a.pairTitle}</h3><p>{a.pairText}</p>
      <label htmlFor="wl-pair-code">{a.pairCode}</label>
      <div className="wl-pair-row"><input id="wl-pair-code" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6}
        value={pairCode} onChange={e=>setPairCode(e.target.value.replace(/\D/g,'').slice(0,6))}/>
        <button className="wl-start wl-start-compact" disabled={pairing||pairCode.length!==6}>{pairing?a.pairing:a.pairButton}</button></div>
      <p className="wl-hero-hint">{a.pairCert} <a href="/local/ca.crt" download>{a.certDownload}</a></p>
    </form>}
    {access!=='pair'&&<>
      <label className="wl-consent"><input type="checkbox" checked={consent} disabled={busy} onChange={e=>setConsent(e.target.checked)}/><span>{t.consent}</span></label>
      {startControl}
      <p id="wl-start-hint" className="wl-hero-hint">{a.startHint}</p>
    </>}
  </section>;

  const quickActions=<section className="wl-quick" aria-labelledby="wl-quick-title">
    <h2 id="wl-quick-title">{a.quick}</h2>
    <ul>{([['voice','mic',a.qaVoice,a.qaVoiceText],['memory','memory',a.qaMemory,a.qaMemoryText],['help','help',a.qaHelp,a.qaHelpText],['settings','settings',a.qaSettings,a.qaSettingsText]] as [View,IconName,string,string][])
      .map(([target,icon,title,text])=><li key={target}><button className="wl-quick-card" onClick={()=>go(target)}>
        <span className="wl-quick-icon" aria-hidden="true"><Icon name={icon}/></span><span><strong>{title}</strong><span>{text}</span></span><Icon name="chevron" className="wl-chevron"/></button></li>)}</ul>
  </section>;

  const sessionStatus=<p role="status" className={`wl-session-status ${view==='home'?'':'wl-visually-hidden'}`}>{t.status[status]??status}</p>;
  const errorLine=error&&<p className="wl-error" role="alert">{error}</p>;

  return <div className={`wl-app ${live?'is-live':''}`} lang={language} dir={language==='ar'?'rtl':'ltr'}>
    <a className="wl-skip" href="#wl-main" onClick={event=>{event.preventDefault();heading.current?.focus();}}>{a.skip}</a>
    <header className="wl-header">
      <div className="wl-brand"><span className="wl-logo" aria-hidden="true"><Icon name="access"/></span>
        <div><strong>WorldOutLoud</strong><span>{a.tagline}</span></div></div>
      <div className="wl-header-end">
        <span className={`wl-pill wl-pill-${tone}`}><span className="wl-dot" aria-hidden="true"/>{pill}</span>
        {(live||busy||cleanupPending)&&<button className="wl-stop" onClick={()=>{stopCue();void stop();}}><Icon name="stop"/>{a.stopLive}</button>}
      </div>
    </header>
    <nav className="wl-nav" aria-label={a.navLabel}>
      <span className="wl-nav-logo" aria-hidden="true"><Icon name="access"/></span>
      <ul>{VIEWS.map(([id,icon])=><li key={id}><a href={`#${id}`} aria-current={view===id?'page':undefined}
        onClick={event=>{event.preventDefault();go(id);}}><Icon name={icon}/><span>{a.nav[id]}</span></a></li>)}</ul>
    </nav>
    <main id="wl-main" className={`wl-main wl-view-${view}`}>
      {sessionStatus}
      {errorLine}
      {view==='home'&&<>
        <div className="wl-greeting"><h1 tabIndex={-1} ref={heading}>{a.greeting}</h1><p>{live?a.greetingLive:a.greetingSub}</p></div>
        {live?<div className="wl-layout">
          <div className="wl-col-main"><div className="wl-hero wl-hero-is-live" ref={setHeroSlot}/><div ref={setAlertSlot}/></div>
          <div className="wl-col-side"><div ref={setCameraSlot}/><div ref={setStatusSlot}/></div>
        </div>:<div className="wl-layout wl-layout-start"><div className="wl-col-main">{startCard}</div>
          <div className="wl-col-side">{languagePicker}{quickActions}<p className="wl-safety"><Icon name="shield"/>{t.safety}</p></div></div>}
        {live&&quickActions}
      </>}
      {view==='voice'&&<article className="wl-page" aria-labelledby="wl-voice-title">
        <h1 id="wl-voice-title" tabIndex={-1} ref={heading}>{a.voiceTitle}</h1>
        <p className="wl-lead">{a.speakingIn}: <strong lang={language}>{LANGUAGE_NAMES[language]}</strong>{prefs.autoDetect?` (${a.autoDetected})`:''}</p>
        {live?<div className="wl-layout">
          <div className="wl-col-main"><div ref={setAlertSlot}/><div ref={setConversationSlot}/></div>
          <div className="wl-col-side"><div ref={setCameraSlot}/><div ref={setStatusSlot}/></div>
        </div>:<section className="wl-card wl-idle"><span className="wl-orb wl-orb-idle" aria-hidden="true"><Icon name="mic"/></span><p>{a.voiceIdle}</p>
          <button className="wl-start" onClick={()=>{if(consent&&access==='ready'){primeAudio();void start();}else go('home');}} disabled={busy||cleanupPending}><Icon name="camera"/>{a.startCamera}</button></section>}
      </article>}
      {view==='memory'&&<><div ref={setAlertSlot}/><MemoryView a={a} client={client} events={events} frames={frames} questions={questions}
        historical={historical} onHistorical={frame=>{setHistorical(frame);if(frame!==undefined)go('voice');}} headingRef={heading}/></>}
      {view==='help'&&<><div ref={setAlertSlot}/><HelpView language={language} headingRef={heading}/></>}
      {view==='settings'&&<><div ref={setAlertSlot}/><SettingsView a={a} prefs={prefs} update={update} selectLanguage={value=>void selectLanguage(value)}
        switching={!!switching} live={live} busy={busy} liveSlot={setSettingsSlot} diagnosticsSlot={setDiagnosticsSlot} stop={()=>{stopCue();void stop();}}
        phoneAccessPossible={!phone} advanced={advanced} demo={demo} headingRef={heading}/></>}
    </main>
    {client&&<LiveAssistant client={client} onSessionUnavailable={unavailable} refreshHistory={refresh} historicalFrame={historical}
      onUseCurrentView={()=>setHistorical(undefined)} latestFrame={frames[0]} speechLanguage={speechLanguage}
      ocrLanguage={LANGUAGE_NAMES[language]} languagePending={!!switching} language={language} autoDetect={prefs.autoDetect}
      prefs={livePrefs(prefs)} onPrefs={update} switchingLanguage={!!switching} view={view} onSummary={setSummary}
      slots={{alert:alertSlot,hero:heroSlot,status:statusSlot,conversation:conversationSlot,camera:cameraSlot,settings:settingsSlot,diagnostics:diagnosticsSlot}}/>}
  </div>;
}
