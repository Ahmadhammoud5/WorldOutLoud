import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import type { BackendSessionClient, StoredFrame } from '../services/backendServices';
import { DesktopTestingController, initialDesktopState, type AskOutcome, type AwarenessAlert, type AwarenessState, type DesktopAnswer, type DesktopState, type PriorityOutcome, type RuntimeInfo } from '../services/desktopTesting';
import { HandsFreeListener, type ListenerState } from '../services/voiceActivity';
import { SmoothPreview, type PreviewStats } from '../services/smoothPreview';
import { NOTICES, strings, type NoticeKey, type UiLanguage } from '../i18n';

type Phase = 'starting' | 'calibrating' | 'listening' | 'hearing' | 'thinking' | 'preparing' | 'speaking' | 'warning' | 'resuming' | 'manual' | 'recording' | 'paused' | 'stopped';
const PHASES: Record<UiLanguage, Record<Phase, [string, string]>> = {
  en: {
    starting: ['Starting…', 'Opening the camera and microphone.'], calibrating: ['Getting ready', 'Measuring background noise. Stay quiet for a moment.'],
    listening: ['Listening', 'Ask your question out loud.'], hearing: ['Hearing you…', 'Keep talking. A short pause sends your question.'],
    thinking: ['Thinking…', 'Looking at the current view.'], speaking: ['Speaking', 'The microphone is paused while the answer plays.'],
    warning: ['Obstacle warning', 'The microphone is paused while the warning plays.'], preparing: ['Preparing speech', 'Generating the spoken answer.'],
    resuming: ['Listening again…', 'Getting ready for your next question.'], manual: ['Recording', 'Speak, then press Send question.'],
    recording: ['Recording', 'Speak, then press Send question.'], paused: ['Paused', 'Hands-free listening is off. Use Tap to ask.'],
    stopped: ['Camera stopped', 'Restart the camera or press Stop Live.'] },
  fr: {
    starting: ['Démarrage…', 'Ouverture de la caméra et du micro.'], calibrating: ['Préparation', 'Mesure du bruit ambiant. Restez silencieux un instant.'],
    listening: ['À l’écoute', 'Posez votre question à voix haute.'], hearing: ['Je vous écoute…', 'Continuez. Une courte pause envoie la question.'],
    thinking: ['Réflexion…', 'Analyse de la vue actuelle.'], speaking: ['Réponse', 'Le micro est en pause pendant la réponse.'],
    warning: ['Alerte obstacle', 'Le micro est en pause pendant l’alerte.'], preparing: ['Préparation de la voix', 'Génération de la réponse parlée.'],
    resuming: ['De nouveau à l’écoute…', 'Prêt pour la question suivante.'], manual: ['Enregistrement', 'Parlez, puis appuyez sur Envoyer.'],
    recording: ['Enregistrement', 'Parlez, puis appuyez sur Envoyer.'], paused: ['En pause', 'Écoute mains libres désactivée.'],
    stopped: ['Caméra arrêtée', 'Redémarrez la caméra ou appuyez sur Arrêter.'] },
  ar: {
    starting: ['جارٍ البدء…', 'فتح الكاميرا والميكروفون.'], calibrating: ['تجهيز', 'قياس الضجيج المحيط. ابقَ صامتًا للحظة.'],
    listening: ['أستمع', 'اطرح سؤالك بصوت عالٍ.'], hearing: ['أسمعك…', 'تابع الكلام. توقف قصير يرسل سؤالك.'],
    thinking: ['أفكر…', 'أنظر إلى المشهد الحالي.'], speaking: ['أتحدث', 'الميكروفون متوقف أثناء الإجابة.'],
    warning: ['تنبيه عائق', 'الميكروفون متوقف أثناء التنبيه.'], preparing: ['تجهيز الصوت', 'إنشاء الإجابة المنطوقة.'],
    resuming: ['أستمع من جديد…', 'جاهز لسؤالك التالي.'], manual: ['تسجيل', 'تحدث ثم اضغط إرسال.'],
    recording: ['تسجيل', 'تحدث ثم اضغط إرسال.'], paused: ['متوقف مؤقتًا', 'الاستماع التلقائي متوقف.'],
    stopped: ['الكاميرا متوقفة', 'أعد تشغيل الكاميرا أو اضغط إيقاف.'] },
};
const ISSUE: Record<string, string> = { blur: 'Too blurry — hold steady', motion_blur: 'Moving — hold steady', dark: 'Too dark — add light' };
const wait = (ms: number) => new Promise(resolve => setTimeout(resolve, ms));
const QUEUE_MAX_AGE_MS = 6000;    // a queued warning older than this is no longer spoken
const HOLD_WHILE_SPEAKING_MS = 2000; // a warning waits at most this long for the user to finish
const LIMITED_AFTER_MS = 3000;    // degraded perception for this long is announced
const LIMITED_REPEAT_MS = 30000;
const STALL_MS = 3000;
const NOTICE_FOR: Record<string, NoticeKey | undefined> = { dark: 'limited_dark', blur: 'limited_blur', motion_blur: 'limited_blur', stalled: 'limited_stalled' };
const speechModelLabel = (name: string) => ({ 'faster-whisper-base': 'Whisper Base', 'faster-whisper-small': 'Whisper Small' } as Record<string, string>)[name] ?? name;
const SPEECH_MODEL_NOTES: Record<string, string> = {
  arabic_model_skipped_low_memory: 'Not enough free memory to load the Arabic speech model',
  arabic_model_load_failed: 'The Arabic speech model could not be loaded',
  arabic_model_missing: 'The Arabic speech model is not provisioned on this computer',
};
const DECISIONS: Record<string, string> = {
  not_obstacle_class: 'not an obstacle type', low_confidence: 'confidence too low', outside_forward_area: 'outside the forward area',
  already_announced: 'already announced', alert: 'WARNING issued', alert_closer: 'WARNING (getting closer)', candidate: 'candidate',
  person_not_verified: 'not announced: no body shape found', queued_next_frame: 'queued for the next frame',
  merged_with_identical_warning: 'same sentence as another warning',
};
const CHECKS: Record<string, string> = {
  verified: 'person verified (pose)', no_pose: 'no pose found', no_body_structure: 'no body shape (hand/arm/object?)',
  not_interpreted_camera_moving_or_unknown: 'growth ignored: camera moving', not_interpreted_box_cut_off: 'growth ignored: cut off by edge',
  not_interpreted_inconsistent: 'growth ignored: inconsistent',
};

let earconContext: AudioContext | undefined;
/** Creates/resumes the cue's audio context. Call from a click so the browser allows sound. */
export function primeAudio() {
  try { earconContext ??= new AudioContext(); void earconContext.resume?.(); } catch { /* speech still works */ }
}
/** Short two-tone cue (~0.25 s, quiet) so a warning is noticed without masking surroundings. */
function earcon(): string {
  try {
    earconContext ??= new AudioContext();
    const context = earconContext;
    if (context.state === 'suspended') void context.resume?.();
    const start = context.currentTime, gain = context.createGain();
    gain.gain.setValueAtTime(0.14, start); gain.gain.exponentialRampToValueAtTime(0.001, start + 0.26); gain.connect(context.destination);
    [880, 660].forEach((frequency, index) => {
      const tone = context.createOscillator(); tone.frequency.value = frequency; tone.connect(gain);
      tone.start(start + index * 0.12); tone.stop(start + index * 0.12 + 0.11);
    });
    return context.state;
  } catch { return 'unavailable'; }
}
const CAMERA_KEY = 'worldoutloud.camera';
function savedCamera() { try { return localStorage.getItem(CAMERA_KEY) ?? undefined; } catch { return undefined; } }
function saveCamera(id: string) { try { if (id) localStorage.setItem(CAMERA_KEY, id); else localStorage.removeItem(CAMERA_KEY); } catch { /* per-browser convenience only */ } }
function clock(seconds: number) {
  const s = Math.max(0, Math.floor(seconds)), h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60;
  return `${h ? `${h}:` : ''}${String(m).padStart(h ? 2 : 1, '0')}:${String(s % 60).padStart(2, '0')}`;
}
interface Turn { key: string; answer: DesktopAnswer; }

export interface LiveAssistantProps {
  client: BackendSessionClient;
  onSessionUnavailable?: (message: string) => void;
  refreshHistory?: (signal: AbortSignal) => Promise<void>;
  historicalFrame?: number;
  onUseCurrentView?: () => void;
  latestFrame?: StoredFrame;
  speechLanguage?: 'en'|'fr'|'ar';
  onSpeechLanguage?:(language:'en'|'fr'|'ar'|undefined)=>void;
  ocrLanguage?:string;languagePending?:boolean;
  /** Interface, warning and notice language. */
  language?: UiLanguage;
  autoDetect?: boolean; onAutoDetect?: (value: boolean) => void;
}

/** Voice-first live experience: camera, proactive warnings, hands-free questions, spoken answers. */
export function LiveAssistant({ client, onSessionUnavailable, refreshHistory, historicalFrame, onUseCurrentView, latestFrame, speechLanguage, onSpeechLanguage, ocrLanguage, languagePending, language = 'en', autoDetect, onAutoDetect }: LiveAssistantProps) {
  const t = strings(language);
  const video = useRef<HTMLVideoElement>(null), controller = useRef<DesktopTestingController | undefined>(undefined);
  const listener = useRef<HandsFreeListener | undefined>(undefined);
  const [state, setState] = useState<DesktopState>(initialDesktopState);
  const [listen, setListen] = useState<ListenerState>('off'), [micError, setMicError] = useState('');
  const [micAttempt,setMicAttempt]=useState(0);
  const [handsFree, setHandsFree] = useState(true), [speakAnswers, setSpeakAnswers] = useState(true);
  const [notice, setNotice] = useState(''), [now, setNow] = useState(Date.now()), [startedAt, setStartedAt] = useState<number>();
  const handsFreeRef = useRef(true), speakRef = useRef(true), failures = useRef(0), busy = useRef(false), alive = useRef(true);
  const manualSend = useRef(false);
  const [alertsOn, setAlertsOn] = useState(true), [speakAlerts, setSpeakAlerts] = useState(true), [facingForward, setFacingForward] = useState(false);
  const [banner, setBanner] = useState<{ text: string; language: string; at: number }>();
  const [showCamera, setShowCamera] = useState(true), [turns, setTurns] = useState<Turn[]>([]);
  const [warningLog, setWarningLog] = useState<{ at: number; text: string; outcome: string }[]>([]);
  const [testResult, setTestResult] = useState('');
  const smoothCanvas = useRef<HTMLCanvasElement>(null), smooth = useRef<SmoothPreview | undefined>(undefined);
  const [previewStats, setPreviewStats] = useState<PreviewStats>({ fps: 0, detectMs: 0, faces: 0, serverAgeMs: 0, state: 'off' });
  const [showMaskSources, setShowMaskSources] = useState(false), [runtime, setRuntime] = useState<RuntimeInfo>();
  const analysed = useRef<number[]>([]), [analysisFps, setAnalysisFps] = useState(0), [cameraFps, setCameraFps] = useState<number>();
  const alertsRef = useRef(true), speakAlertsRef = useRef(true), alertActive = useRef(0), lastSpoken = useRef(0);
  const alertDone = useRef<Promise<void>>(Promise.resolve()), pendingAlert = useRef<{ alert: AwarenessAlert; at: number }[]>(undefined);
  const alertQueue = useRef<{ alert: AwarenessAlert; at: number }[]>([]), playingKind = useRef<'alert' | 'notice' | undefined>(undefined);
  const holdTimer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const limited = useRef<{ reason?: string; since?: number; spoken?: string; spokenAt: number }>({ spokenAt: -Infinity });
  const languageRef = useRef(language); languageRef.current = language;
  const supported = HandsFreeListener.supported();
  handsFreeRef.current = handsFree; speakRef.current = speakAnswers; alertsRef.current = alertsOn; speakAlertsRef.current = speakAlerts;

  const log = useCallback((text: string, outcome: string) => {
    if (alive.current) setWarningLog(items => [{ at: Date.now(), text, outcome }, ...items].slice(0, 8));
  }, []);
  const resumeListening = useCallback((c: DesktopTestingController | undefined) => {
    if (alive.current && c && controller.current === c && !busy.current && alertActive.current === 0 && handsFreeRef.current && c.state.camera === 'running') listener.current?.resume();
  }, []);
  /** Priority speech (warnings, notices): outranks answers, mutes the microphone throughout. */
  const sayPriority = useCallback((label: string, speakIt: (c: DesktopTestingController) => Promise<PriorityOutcome>, kind: 'alert' | 'notice' = 'notice') => {
    const c = controller.current;
    if (!c || c.state.camera !== 'running') return;
    lastSpoken.current = Date.now(); alertActive.current++; playingKind.current = kind; listener.current?.pause();
    alertDone.current = (async () => {
      let outcome: string = 'failed';
      try { outcome = await speakIt(c); }
      finally {
        alertActive.current--; log(label, outcome);
        if (alertActive.current === 0) playingKind.current = undefined;
        // Warnings that arrived meanwhile are spoken next (never dropped while fresh).
        alertQueue.current = alertQueue.current.filter(item => Date.now() - item.at < QUEUE_MAX_AGE_MS);
        const next = alertQueue.current.shift();
        if (next && alive.current && controller.current === c && c.state.camera === 'running') sayAlertRef.current(next.alert);
        else { await wait(400); resumeListening(c); }
      }
    })();
  }, [resumeListening, log]);
  const sayAlert = useCallback((alert: AwarenessAlert) => {
    // A warning interrupts a notice; behind another warning it waits its turn.
    if (alertActive.current > 0 && playingKind.current === 'alert') {
      alertQueue.current = [...alertQueue.current, { alert, at: Date.now() }].slice(-2);
      log(alert.text, 'queued behind another warning'); return;
    }
    sayPriority(alert.text, c => c.speakAlert(alert), 'alert');
  }, [sayPriority, log]);
  const sayAlertRef = useRef(sayAlert); sayAlertRef.current = sayAlert;
  const flushPending = useCallback((interrupted: boolean) => {
    clearTimeout(holdTimer.current);
    const held = pendingAlert.current; pendingAlert.current = undefined;
    if (!held?.length) return;
    if (interrupted) setNotice('A warning interrupted your question. Please ask again.');
    held.forEach(item => sayAlert(item.alert));
  }, [sayAlert]);
  const onAwareness = useCallback((awareness: AwarenessState) => {
    // Every alert of the frame is delivered (the server sends at most two, most important first);
    // previously only the first was spoken and a simultaneous second warning was lost.
    const alerts = awareness.alerts;
    if (!alive.current || !alertsRef.current || !alerts.length) return;
    setBanner({ text: alerts.map(a => a.text).join(' '), language: alerts[0].language, at: Date.now() });
    earcon(); navigator.vibrate?.(150);
    if (!speakAlertsRef.current) { alerts.forEach(a => log(a.text, 'tone only (speech off)')); return; }
    const state = listener.current?.state;
    // Never talk over the user's question, but never lose the warning: wait at most 2 s.
    if (state === 'hearing' || state === 'manual') {
      const first = !pendingAlert.current?.length;
      pendingAlert.current = [...(pendingAlert.current ?? []), ...alerts.map(alert => ({ alert, at: Date.now() }))].slice(-3);
      if (first) {
        clearTimeout(holdTimer.current);
        holdTimer.current = setTimeout(() => { if (pendingAlert.current?.length) flushPending(true); }, HOLD_WHILE_SPEAKING_MS);
      }
      return;
    }
    alerts.forEach(alert => sayAlert(alert));
  }, [sayAlert, flushPending, log]);

  /** One utterance → one question. Never retried; listening resumes only afterwards. */
  const answer = useCallback(async (outcomeOf: () => Promise<AskOutcome>) => {
    const c = controller.current;
    if (!c || busy.current) return;
    busy.current = true; setNotice('');
    if (pendingAlert.current) flushPending(false);
    try {
      const outcome = await outcomeOf();
      if (!alive.current || controller.current!==c || outcome === 'cancelled' || outcome === 'session') return;
      const waitStarted = performance.now();
      await alertDone.current; // a warning playing now finishes before the answer starts
      c.noteWarningWait(performance.now() - waitStarted);
      if (outcome === 'answered') { failures.current = 0; if (speakRef.current) await c.speak(); }
      else if (outcome === 'no-speech') setNotice('I did not catch a question. Please ask again.');
      else failures.current++;
      if (failures.current >= 3) {
        setHandsFree(false); setNotice('Hands-free listening paused after three failed questions. Check the message above, then turn listening back on.');
        failures.current = 0; return;
      }
      await wait(outcome === 'answered' ? 600 : 1200);
    } finally {
      if(controller.current===c){busy.current = false; resumeListening(c);}
    }
  }, [flushPending, resumeListening]);

  useLayoutEffect(() => {
    alive.current = true;
    setState({ ...initialDesktopState });
    const session = new DesktopTestingController(client, video.current!, setState, onSessionUnavailable);
    session.autoSpeak = false; // speech is sequenced by the hands-free loop
    session.automaticMemory=true;
    session.refreshHistory = refreshHistory; session.historicalFrame = historicalFrame;
    session.onAwareness = value => onAwarenessRef.current(value);
    session.cameraDeviceId = savedCamera();
    controller.current = session;
    busy.current=false;failures.current=0;manualSend.current=false;setStartedAt(undefined);setTurns([]);setWarningLog([]);
    limited.current = { spokenAt: -Infinity };
    void session.start();
    const hide = () => { if (document.hidden) session.stop(); }, leave = () => session.stop();
    document.addEventListener('visibilitychange', hide); window.addEventListener('pagehide', leave);
    const tick = setInterval(() => setNow(Date.now()), 500);
    return () => {
      alive.current = false; clearInterval(tick); clearTimeout(holdTimer.current);
      document.removeEventListener('visibilitychange', hide); window.removeEventListener('pagehide', leave);
      listener.current?.stop(); listener.current = undefined;
      session.dispose(); controller.current = undefined;
    };
    // The session lifecycle follows the authorized client only.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [client, onSessionUnavailable]);
  const onAwarenessRef = useRef(onAwareness); onAwarenessRef.current = onAwareness;
  useLayoutEffect(() => {
    const session = controller.current; if (!session) return;
    session.cameraFacing = facingForward ? 'forward' : 'unknown';
    session.sampleIntervalMs = alertsOn ? 400 : 1000; // ~2.5 samples/s while alerts are on (backend ~80 ms median per frame)
  }, [facingForward, alertsOn, client]);
  useEffect(() => { if (state.camera !== 'running') { setBanner(undefined); pendingAlert.current = undefined; clearTimeout(holdTimer.current); } }, [state.camera]);
  // Smooth on-device preview while the camera runs and the panel is open (falls back to server frames).
  useEffect(() => {
    if (state.camera !== 'running' || !showCamera || !video.current || !smoothCanvas.current) return;
    const preview = new SmoothPreview(video.current, smoothCanvas.current);
    preview.onStats = stats => { if (alive.current) setPreviewStats(stats); };
    smooth.current = preview; void preview.start();
    const track = (video.current.srcObject as MediaStream | null)?.getVideoTracks?.()[0];
    setCameraFps(track?.getSettings?.().frameRate ? Math.round(track.getSettings().frameRate!) : undefined);
    return () => { preview.stop(); smooth.current = undefined; setPreviewStats(s => ({ ...s, state: 'off', fps: 0 })); };
  }, [state.camera, showCamera]);
  // Server redaction regions of each analysed frame feed the preview; a failed redaction stops it.
  useEffect(() => {
    const preview = smooth.current; if (!preview) return;
    preview.server = state.privacy?.status === 'redacted' ? { boxes: state.privacy.boxes ?? [], masks: state.privacy.masks, thumb: state.privacy.thumb, at: Date.now() } : { boxes: [], at: 0 };
  }, [state.privacy]);
  useEffect(() => { if (smooth.current) smooth.current.showSources = showMaskSources; }, [showMaskSources, previewStats.state]);
  // Model placement (Qwen GPU share, Whisper GPU/CPU) for Diagnostics: at start, every 15 s and after each answer.
  useEffect(() => {
    if (state.camera !== 'running') return;
    let stopped = false;
    const check = () => { void controller.current?.runtime().then(info => { if (!stopped && alive.current && info) setRuntime(info); }); };
    check(); const timer = setInterval(check, 15000);
    return () => { stopped = true; clearInterval(timer); };
  }, [state.camera, state.answer]);
  useEffect(() => {
    if (!state.processed) return;
    const now = Date.now(); analysed.current = [...analysed.current.filter(t => now - t < 5000), now];
    setAnalysisFps(analysed.current.length / 5);
  }, [state.processed]);
  useEffect(() => { if (!banner) return; const clear = setTimeout(() => setBanner(undefined), 8000); return () => clearTimeout(clear); }, [banner]);
  useLayoutEffect(() => { if (controller.current) { controller.current.refreshHistory = refreshHistory; controller.current.historicalFrame = historicalFrame;controller.current.speechLanguage=speechLanguage; } }, [refreshHistory, historicalFrame,speechLanguage]);
  // Conversation transcript: every new answer becomes a turn.
  useEffect(() => {
    const a = state.answer; if (!a) return;
    const key = `${a.question_id ?? ''}|${a.sampled_at}|${a.question}`;
    setTurns(items => items.some(i => i.key === key) ? items : [...items, { key, answer: a }].slice(-6));
  }, [state.answer]);

  // Microphone starts only after the camera works (one permission at a time) and stops with it.
  useEffect(() => {
    if (state.camera === 'running') {
      setStartedAt(value => value ?? Date.now());
      if (supported && !listener.current) {
        const created = new HandsFreeListener({
          onState: value => { if (alive.current) setListen(value); if (value === 'hearing') controller.current?.prepareQuestion(); },
          onUtterance: audio => { void answer(() => controller.current!.submitAudio(audio)); },
          onDiscard: () => { if (alive.current) { setNotice('A very short sound was ignored. Ask a full question, or use Tap to ask.'); if (pendingAlert.current) flushPending(false); } },
          onError: message => { if (alive.current) setMicError(message); },
        });
        listener.current = created; setMicError('');
        void created.start().then(() => { if (!handsFreeRef.current) created.pause(); });
      }
    } else if (state.camera === 'stopped' && listener.current) {
      listener.current.stop(); listener.current = undefined; setListen('off');
    }
  }, [state.camera, supported, answer, micAttempt, flushPending]);

  useEffect(() => {
    const l = listener.current;
    if (!l || busy.current || alertActive.current > 0) return; // a warning is playing: stay muted
    if (!handsFree && ['listening', 'calibrating', 'hearing'].includes(l.state)) l.pause();
    if (handsFree && l.state === 'paused') l.resume();
  }, [handsFree, listen]);

  // MediaRecorder fallback for browsers without Web Audio capture.
  useEffect(() => {
    if (manualSend.current && state.voice === 'ready') { manualSend.current = false; void answer(() => controller.current!.ask()); }
  }, [state.voice, answer]);

  // Degraded perception is announced, never silently treated as "no obstacle".
  const awareness = state.awareness;
  const evidenceStale = !!awareness && now - Date.parse(awareness.at) > STALL_MS;
  const limitedReason = state.camera !== 'running' || !alertsOn ? undefined :
    awareness?.status === 'unavailable' ? awareness.reason ?? 'unknown' : evidenceStale ? 'stalled' :
    !awareness && startedAt && now - startedAt > 8000 ? 'stalled' : undefined;
  useEffect(() => {
    const record = limited.current;
    if (!limitedReason) {
      if (record.spoken && speakAlertsRef.current && listener.current?.state !== 'hearing') {
        const text = NOTICES.restored[languageRef.current];
        sayPriority(text, c => c.speakNotice('restored', text, languageRef.current, 'Speaking notice'));
      }
      limited.current = { spokenAt: record.spokenAt }; return;
    }
    if (record.reason !== limitedReason) { record.reason = limitedReason; record.since = now; }
    const key = NOTICE_FOR[limitedReason];
    const due = now - (record.since ?? now) >= LIMITED_AFTER_MS && (record.spoken !== limitedReason || now - record.spokenAt > LIMITED_REPEAT_MS);
    if (key && due && speakAlertsRef.current && alertActive.current === 0 && !busy.current && listener.current?.state !== 'hearing') {
      record.spoken = limitedReason; record.spokenAt = now;
      const text = NOTICES[key][languageRef.current];
      earcon();
      sayPriority(text, c => c.speakNotice(key, text, languageRef.current, 'Speaking notice'));
    }
  }, [limitedReason, now, sayPriority]);

  const tapToAsk = () => {
    const c = controller.current, l = listener.current;
    if (!c || c.state.camera !== 'running') return;
    c.stopSpeech();
    if (l && l.state !== 'off' && l.state !== 'starting') {
      if (l.state === 'manual') { if (!l.endManual()) { setNotice('Recording was too short. Try again.'); if (handsFreeRef.current) l.resume(); } }
      else if (!busy.current) l.beginManual();
      return;
    }
    if (c.state.voice === 'recording') { manualSend.current = true; c.stopRecording(); }
    else if (['idle', 'ready'].includes(c.state.voice) && !busy.current) void c.record();
  };
  const testSound = async () => {
    primeAudio();
    const c = controller.current; if (!c) return;
    const contextState = earcon();
    setTestResult('Playing the test tone and phrase…');
    const text = NOTICES.test[language];
    alertActive.current++; listener.current?.pause();
    try {
      const outcome = await c.speakNotice('test', text, language, 'Speaking warning');
      setTestResult(outcome === 'spoken' ? `Test played (tone: ${contextState}). Did you hear the tone and “${text}”? If not, check the volume and output device.`
        : outcome === 'no-voice' ? 'No voice is available for this language. Warnings will be shown on screen only.'
        : 'The browser did not play the test speech. Check the volume, output device and site sound permission.');
      log(text, `test: ${outcome}`);
    } finally { alertActive.current--; resumeListening(c); }
  };

  const c = controller.current;
  const replay = async()=>{
    const session=controller.current;if(!session||busy.current)return;
    busy.current=true;listener.current?.pause();
    try{await session.speak();if(controller.current===session)await wait(600);}
    finally{if(controller.current===session){busy.current=false;resumeListening(session);}}
  };
  const evidenceAge = c?.currentEvidenceAge();
  const ready = evidenceAge !== undefined && evidenceAge <= 3 && state.quality?.usable !== false;
  const perception = state.camera !== 'running' ? 'Camera off' : ready ? `Ready · ${evidenceAge!.toFixed(1)} s` :
    state.quality?.issue ? ISSUE[state.quality.issue] ?? 'Not usable' : 'Waiting for a clear view';
  const phase: Phase = state.camera === 'starting' ? 'starting' : state.camera === 'stopped' ? 'stopped' :
    state.speech === 'Speaking warning' || state.speech === 'Speaking notice' ? 'warning' :
    state.voice === 'asking' ? 'thinking' : state.speech==='Preparing local speech'?'preparing':state.speech === 'Speaking answer' ? 'speaking' :
    state.voice === 'recording' || state.voice === 'permission' ? 'recording' :
    listen === 'manual' ? 'manual' : listen === 'hearing' ? 'hearing' : listen === 'calibrating' || listen === 'starting' ? 'calibrating' :
    listen === 'listening' ? 'listening' : listen === 'paused' && handsFree ? 'resuming' : 'paused';
  const [title, hint] = PHASES[language][phase];
  const answerData = state.answer;
  const u = t.ui;
  const micText = listen === 'off' ? (micError ? u.unavailable : supported ? u.off : u.tapOnly) :
    listen === 'paused' ? (phase === 'speaking' || phase === 'warning' || phase==='preparing' || phase === 'thinking' || phase === 'resuming' ? u.muted : u.paused) : listen === 'hearing' ? u.hearing : listen === 'manual' ? u.recording : u.listening;
  const recordingManually = listen === 'manual' || state.voice === 'recording';
  const awarenessText = !alertsOn ? u.alertsOff : state.camera !== 'running' || !awareness ? u.notWatching :
    limitedReason ? `${u.limited}: ${t.limited[limitedReason as keyof typeof t.limited] ?? limitedReason}` :
    awareness.obstacles.length ? `${awareness.obstacles.length} ${u.inView}` : u.watching;
  const lastTimings = answerData && [['Speech', answerData.transcription_seconds], ['View', answerData.retrieval_seconds], ['Answer', answerData.answering_seconds], ['Total', answerData.total_seconds]]
    .filter((row): row is [string, number] => typeof row[1] === 'number');

  return <section className="wl-live" aria-label="Live assistant">
    <div className="wl-main-col">
    <ul className="wl-status" aria-label="Status">
      <li className={state.camera === 'running' ? 'on' : ''}><span className="wl-dot" aria-hidden="true"/><span>{t.statusCamera}</span><strong>{state.camera === 'running' ? u.live : state.camera === 'starting' ? u.starting : u.off}</strong></li>
      <li className={listen === 'listening' || listen === 'hearing' ? 'on' : ''}><span className="wl-dot" aria-hidden="true"/><span>{t.statusMicrophone}</span><strong>{micText}</strong></li>
      <li className={limitedReason ? 'warn' : alertsOn && awareness ? 'on' : ''}><span className="wl-dot" aria-hidden="true"/><span>{t.statusAwareness}</span><strong>{awarenessText}</strong></li>
      <li className={state.privacy?.status === 'failed' ? 'warn' : state.privacy ? 'on' : ''}><span className="wl-dot" aria-hidden="true"/><span>{t.statusPrivacy}</span>
        <strong>{state.camera !== 'running' || !state.privacy ? t.privacyWaiting : state.privacy.status === 'failed' ? t.privacyFailed : t.privacyOn}</strong></li>
    </ul>

    {limitedReason && <p className="wl-limited" role="status"><strong>{t.limitedTitle}.</strong> {t.limited[limitedReason as keyof typeof t.limited] ?? ''}
      {limitedReason === 'dark' && (state.quality?.brightness ?? 99) < 3 && <> {t.blackImage}</>}</p>}
    {state.cameraNote && <p className="wl-note" role="status">{state.cameraNote}</p>}

    <section className={`wl-alert-card ${banner ? 'active' : ''}`} aria-labelledby="wl-alert-title">
      <h2 id="wl-alert-title">{t.alertTitle}</h2>
      {banner ? <p className="wl-warning" role="alert" lang={banner.language} dir="auto">{banner.text}</p>
        : <p className="wl-quiet">{t.noAlert}</p>}
    </section>

    <section className="wl-conversation" aria-labelledby="wl-conv-title">
      <div className={`wl-phase wl-phase-${phase}`} role="status" aria-live="polite">
        <span className="wl-phase-icon" aria-hidden="true"/>
        <div><strong>{title}</strong><p>{hint}</p></div>
      </div>
      <h2 id="wl-conv-title" className="wl-visually-hidden">{t.conversation}</h2>
      {historicalFrame !== undefined && <div className="wl-note" role="status">
        Next question uses stored frame {historicalFrame}, not your current surroundings.
        <button onClick={onUseCurrentView}>Use current view</button>
      </div>}
      {(state.error || micError) && <p className="wl-error" role="alert">{state.error || micError}</p>}
      {notice && <p className="wl-note">{notice}</p>}
      <ol className="wl-transcript" aria-label={t.conversation} aria-live="polite" aria-relevant="additions">
        {turns.length === 0 && <li className="wl-empty">{t.emptyConversation}</li>}
        {turns.map(turn => <li key={turn.key} className="wl-turn">
          <p className="wl-you" lang={turn.answer.language ?? undefined} dir="auto"><span>{t.you}</span>{turn.answer.question}</p>
          <p className="wl-ai" lang={turn.answer.language ?? undefined} dir="auto"><span>{t.assistant}</span>{turn.answer.answer}</p>
        </li>)}
      </ol>
      {answerData && <p className="wl-meta">
        {answerData.evidence_mode === 'historical' ? `Stored frame ${answerData.frame_id} from ${new Date(answerData.sampled_at).toLocaleTimeString()} (historical)` :
          `Live camera view${typeof answerData.evidence_age_seconds === 'number' ? `, ${answerData.evidence_age_seconds.toFixed(1)} s old` : ''}${answerData.frame_id ? ` · saved as frame ${answerData.frame_id}` : ''}`}
        {lastTimings && lastTimings.length > 0 && ` · ${lastTimings.map(([k, v]) => `${k} ${v.toFixed(1)} s`).join(' · ')}`}
        {answerData.speech_model && ` · Heard by ${speechModelLabel(answerData.speech_model)}`}
      </p>}
      {answerData?.evidence_preview && <figure className="wl-evidence-frame">
        <img src={`data:image/jpeg;base64,${answerData.evidence_preview}`} alt="Exact camera frame this answer was based on (faces covered)"/>
        <figcaption>Answered from {answerData.evidence_source === 'live' ? `live frame #${answerData.frame_sequence ?? '?'}` : answerData.frame_id ? `stored frame ${answerData.frame_id}` : 'a snapshot'}
          {answerData.sampled_at ? `, captured ${new Date(answerData.sampled_at).toLocaleTimeString()}` : ''}
          {typeof answerData.evidence_age_seconds === 'number' ? ` (${answerData.evidence_age_seconds.toFixed(1)} s old when chosen)` : ''}</figcaption>
      </figure>}
      {answerData?.memory && <p className="wl-meta" dir="auto">
        {t.memoryFrom}: “{answerData.memory.text}” · {new Date(answerData.memory.seen_at).toLocaleTimeString()} · OCR {Math.round(answerData.memory.confidence * 100)}%
        {answerData.memory.door === 'text_on_door' ? ' · on a detected door' : ''}
        {answerData.memory.alternatives.length > 0 && ` · ${t.memoryOthers}: ${answerData.memory.alternatives.map(a => `“${a.text}” ${new Date(a.seen_at).toLocaleTimeString()}`).join(', ')}`}
      </p>}
      {answerData?.speech_model_note && <p className="wl-note" role="status">
        {SPEECH_MODEL_NOTES[answerData.speech_model_note] ?? 'The Arabic speech model was not used'}; {speechModelLabel(answerData.speech_model ?? '')} transcribed this question, so recognition may be less accurate.
      </p>}
      <div className="wl-actions">
        <button className={`wl-button wl-primary ${recordingManually ? 'recording' : ''}`} disabled={state.camera !== 'running' || busy.current}
          onClick={tapToAsk}>{recordingManually ? u.send : u.tapToAsk}</button>
        {state.speech === 'Speaking answer'
          ? <button className="wl-button" onClick={() => controller.current?.stopSpeech()}>{u.stopSpeaking}</button>
          : <button className="wl-button" disabled={!answerData||busy.current} onClick={() => { void replay(); }}>{u.speakAgain}</button>}
        <button className="wl-button" disabled={state.camera !== 'running'} onClick={() => { void testSound(); }}>{t.testSound}</button>
        {state.camera === 'stopped' && <button className="wl-button" onClick={() => void controller.current?.start()}>{u.restartCamera}</button>}
        {micError&&state.camera==='running'&&<button className="wl-button" onClick={()=>{controller.current?.cancelQuestion();listener.current?.stop();listener.current=undefined;setMicError('');setMicAttempt(n=>n+1);}}>{u.retryMic}</button>}
      </div>
      {testResult && <p className="wl-note" role="status">{testResult}</p>}
      <p className="wl-safety">{t.safetyShort}</p>
    </section>
    </div>
    <div className="wl-side-col">

    <section className={`wl-camera ${showCamera ? '' : 'wl-camera-hidden'}`} aria-label={t.cameraView}>
      <div className="wl-camera-head"><h2>{t.cameraView}</h2>
        <button className="wl-link" aria-expanded={showCamera} onClick={() => setShowCamera(v => !v)}>{showCamera ? u.hide : u.show}</button></div>
      {/* The raw camera element is sampled for uploads but never displayed: the visible preview is the
          server's face-redacted copy of the latest frame (privacy.py). */}
      <div className="wl-video">
        <video ref={video} className="wl-raw-video" autoPlay muted playsInline aria-hidden="true"/>
        {/* Smooth local preview: drawn and masked in one step per frame (smoothPreview.ts). */}
        <canvas ref={smoothCanvas} className="wl-preview" hidden={previewStats.state !== 'live'} aria-label={t.previewNote}/>
        {previewStats.state !== 'live' && (state.preview ? <img className="wl-preview" src={state.preview} alt={t.previewNote}/>
          : <p className="wl-preview-wait">{state.camera === 'running' ? t.previewWaiting : ''}</p>)}
        <div className="wl-overlay-top">
          {state.camera === 'running' ? <span className="wl-live-badge"><span className="wl-dot" aria-hidden="true"/>LIVE</span> : <span className="wl-chip">Camera {state.camera}</span>}
          {startedAt && state.camera === 'running' && <span className="wl-chip" aria-label="Session time">{clock((now - startedAt) / 1000)}</span>}
        </div>
        <div className={`wl-overlay-bottom ${ready ? 'ok' : 'warn'}`}><span className="wl-chip">{perception}</span>
          <span className="wl-chip">{previewStats.state === 'live' ? `Preview ${previewStats.fps} fps` : 'Preview: server frames'} · AI {analysisFps.toFixed(1)}/s</span></div>
      </div>
      <p className="wl-muted">{t.previewNote}</p>
    </section>

    <details className="wl-panel">
      <summary>{t.settings}</summary>
      <div className="wl-toggles">
        <label><input type="checkbox" checked={alertsOn} onChange={e => { setAlertsOn(e.target.checked); if (!e.target.checked) setBanner(undefined); }}/>{u.alertsToggle}</label>
        <label><input type="checkbox" checked={speakAlerts} disabled={!alertsOn} onChange={e => setSpeakAlerts(e.target.checked)}/>{u.speakAlertsToggle}</label>
        <label><input type="checkbox" checked={facingForward} onChange={e => setFacingForward(e.target.checked)}/>{u.facingToggle}</label>
        <label><input type="checkbox" checked={handsFree} disabled={!supported || listen === 'off' && !!micError} onChange={e => { failures.current = 0; setHandsFree(e.target.checked); }}/>{u.handsFreeToggle}</label>
        <label><input type="checkbox" checked={speakAnswers} onChange={e => { setSpeakAnswers(e.target.checked); if (!e.target.checked) controller.current?.stopSpeech(); }}/>{u.speakAnswersToggle}</label>
        {onAutoDetect && <label><input type="checkbox" checked={!!autoDetect} onChange={e => onAutoDetect(e.target.checked)}/>{t.autoDetect}</label>}
        {(state.cameras?.length ?? 0) > 0 && <label>{t.cameraChoice}<select value={state.cameras!.find(cam => cam.label === state.cameraLabel)?.id ?? ''}
          onChange={e => { saveCamera(e.target.value); void controller.current?.switchCamera(e.target.value); }}>
          {state.cameras!.map(cam => <option key={cam.id} value={cam.id}>{cam.label}</option>)}</select></label>}
        {onSpeechLanguage && !onAutoDetect && <label>Speech language<select value={speechLanguage??'auto'} disabled={busy.current||languagePending} onChange={e=>onSpeechLanguage(e.target.value==='auto'?undefined:e.target.value as 'en'|'fr'|'ar')}><option value="auto">Automatic</option><option value="en">English</option><option value="fr">Français</option><option value="ar">العربية</option></select></label>}
      </div>
      <p className="wl-muted">Alerts name chairs, tables, couches, beds and similar objects seen in the central lower part of the view, confirmed over several frames. A person is named only when a body shape (head, shoulders, hips) is visible; a large unidentified object filling the view is reported as “something very close”. “Getting closer” is said only while the camera is steady. Alerts cannot see doors, boxes, walls, stairs, steps or drop-offs. “Ahead” is used only when the camera faces where you walk.</p>
    </details>

    <details className="wl-panel">
      <summary>{t.diagnostics}</summary>
      <h3>Obstacle evidence on the latest frame</h3>
      {awareness ? <table className="wl-evidence"><thead><tr><th scope="col">Object</th><th scope="col">Confidence</th><th scope="col">Position</th><th scope="col">Decision</th><th scope="col">Checks</th></tr></thead>
        <tbody>{(awareness.candidates ?? []).length ? awareness.candidates!.map((d, i) => <tr key={i}><td>{d.label}</td><td>{Math.round(d.confidence * 100)}%</td><td>{d.position}</td><td>{DECISIONS[d.decision] ?? d.decision}</td>
          <td>{[d.verification && (CHECKS[d.verification] ?? d.verification), d.kind === 'near_field' && 'very close: no class named', d.growth && (CHECKS[d.growth] ?? d.growth)].filter(Boolean).join(' · ') || '—'}</td></tr>)
          : <tr><td colSpan={5}>{awareness.status === 'unavailable' ? `No detection: frame unusable (${awareness.reason})` : 'The detector found no object on this frame'}</td></tr>}</tbody></table>
        : <p className="wl-muted">No frame analysed yet.</p>}
      <h3>Warnings and spoken output</h3>
      <ul className="wl-log">{warningLog.length ? warningLog.map((w, i) => <li key={i}>{new Date(w.at).toLocaleTimeString()} · {w.outcome} · <span dir="auto">{w.text}</span></li>) : <li>No warning yet.</li>}</ul>
      <dl className="wl-diag">
        <dt>Obstacle awareness</dt><dd>{awareness ? `${awareness.status}${awareness.reason ? ` (${awareness.reason})` : ''} · ${awareness.obstacles.map(o => `${o.label} ${o.direction}`).join(', ') || 'none confirmed'} · detector ${awareness.detector_ms ?? '—'} ms · facing ${awareness.facing ?? 'unknown'} · frames usable/unusable ${awareness.stats ? `${awareness.stats.usable}/${awareness.stats.unusable}` : '—'}` : '—'}</dd>
        <dt>Camera preview</dt><dd>{previewStats.state === 'live' ? `${previewStats.fps} fps on-device masking (BlazeFace ${previewStats.detectMs} ms, ${previewStats.faces} face(s); ${previewStats.loopMs ?? '—'} ms per frame) + server regions ${previewStats.serverAgeMs} ms old · camera motion ${previewStats.motion ?? 'not measured'}${previewStats.held ? ` · ${previewStats.held} frame(s)/s held (view changed, waiting for the server check)` : ''}` : `server-redacted frames only (${previewStats.state})`} · camera {cameraFps ? `${cameraFps} fps` : '—'} · AI analysis {analysisFps.toFixed(1)}/s · dropped {state.dropped}</dd>
        <dt>Preview masks (this frame)</dt><dd>{previewStats.state === 'live' ? `${previewStats.devicePct ?? 0}% of view on-device, ${previewStats.serverPct ?? 0}% from ${previewStats.serverShown ?? 0} server region(s)` +
          ((previewStats.masks ?? []).length ? ' · ' + previewStats.masks!.map(m => `${m.source}${m.score !== null ? ` ${m.score.toFixed(2)}` : ''} at ${m.box.map(v => v.toFixed(2)).join(',')}${m.ageMs ? ` ${m.ageMs} ms old` : ''} (${m.reason})`).join(' · ') : ' · none') : '—'}
          <label className="wl-inline"><input type="checkbox" checked={showMaskSources} onChange={e => setShowMaskSources(e.target.checked)}/> Outline each mask's source on the preview</label></dd>
        <dt>Models (GPU / CPU)</dt><dd>{runtime ? `Qwen ${runtime.qwen_loaded === false ? 'not loaded' : typeof runtime.qwen_gpu_fraction !== 'number' ? 'unknown' : runtime.qwen_gpu_fraction >= 0.99 ? 'fully on GPU' : `${Math.round((1 - runtime.qwen_gpu_fraction) * 100)}% on CPU (slow answers)`} · Whisper ${runtime.whisper?.model ?? 'not loaded'} on ${runtime.whisper?.device ?? '—'}${runtime.whisper?.gpu_allowed === false ? ' (GPU given to Qwen)' : ''}${(runtime.notes ?? []).length ? ' · ' + runtime.notes!.slice(-3).map(n => n.text).join(' · ') : ''}` : '—'}</dd>
        <dt>Last spoken reply (ms)</dt><dd>{state.voiceTiming ? `end-of-speech wait ${state.voiceTiming.endSilenceMs} · camera upload wait ${state.voiceTiming.waitUploadMs} · request ${state.voiceTiming.requestMs} (server ${state.voiceTiming.serverMs ?? '—'}) · answer to audio ${state.voiceTiming.speechStartMs ?? '—'}${state.voiceTiming.voice ? ` (${state.voiceTiming.voice})` : ''}${state.voiceTiming.warningWaitMs ? `, of which ${state.voiceTiming.warningWaitMs} waiting for a warning` : ''} · perceived wait ${state.voiceTiming.perceivedMs ?? '—'}` : '—'}{answerData ? ` · Whisper ${answerData.speech_device ?? '—'}${answerData.speech_breakdown ? ` (queue ${answerData.speech_breakdown.wait ?? '—'} s, decode ${answerData.speech_breakdown.decode ?? '—'} s${answerData.speech_breakdown.model_loaded_now ? ', model loaded now' : ''})` : ''} · Qwen GPU ${typeof answerData.vision_gpu_fraction === 'number' ? `${Math.round(answerData.vision_gpu_fraction * 100)}%` : '—'}` : ''}</dd>
        <dt>Proposed face masks (latest frame)</dt><dd>{state.privacy?.candidates?.length ? state.privacy.candidates.map(c => `${c.source}${c.score !== null ? ` ${c.score}` : ''} ${c.kept ? 'masked' : 'rejected'}`).join(' · ') : 'none'}</dd>
        <dt>Frame timing (server / round trip)</dt><dd>{state.timings ? `${state.timings.total} ms total · models ${state.timings.models} · privacy ${state.timings.redact_encode} · memory ${state.timings.memory_store} · awareness ${state.timings.awareness}` : '—'}{state.roundTripMs !== undefined ? ` · round trip ${state.roundTripMs} ms` : ''}</dd>
        <dt>Camera motion</dt><dd>{awareness?.camera ? `${awareness.camera.steady ? 'steady' : awareness.camera.reliable ? 'moving' : `unknown (${awareness.camera.reason ?? '—'})`}${typeof awareness.camera.shift === 'number' ? ` · shift ${(awareness.camera.shift * 100).toFixed(1)}% · scale ${awareness.camera.scale} · rotation ${awareness.camera.rotation_deg}°` : ''}` : '—'} · person check {awareness?.person_check ?? '—'}</dd>
        <dt>Face privacy</dt><dd>{state.privacy ? `${state.privacy.status}${state.privacy.status === 'redacted' ? ` · ${state.privacy.regions ?? 0} region(s) on this frame (${state.privacy.faces ?? 0} face, ${state.privacy.pose_heads ?? 0} head, ${state.privacy.small_person_bands ?? 0} small person) · ${state.privacy.milliseconds ?? '—'} ms` : ''} · session ${state.privacy.redacted_frames ?? 0} redacted / ${state.privacy.refused_frames ?? 0} refused` : '—'}</dd>
        <dt>Latest analysed frame</dt><dd>{awareness ? `${Math.max(0, (now - Date.parse(awareness.at)) / 1000).toFixed(1)} s ago` : '—'}</dd>
        <dt>Frames processed / saved / dropped busy</dt><dd>{state.processed} / {state.stored} / {state.dropped}</dd>
        <dt>Last frame decision</dt><dd>{state.lastReason ?? '—'} · {state.processing}</dd>
        <dt>Sharpness (640 px) / stream baseline / floor</dt><dd>{state.quality ? `${state.quality.sharpness} / ${state.quality.baseline ?? '—'} / ${state.quality.sharpness_floor}` : '—'}</dd>
        <dt>Brightness</dt><dd>{state.quality?.brightness ?? '—'}</dd>
        <dt>Current view age</dt><dd>{evidenceAge === undefined ? '—' : `${evidenceAge.toFixed(1)} s (limit 3 s)`}</dd>
        <dt>Microphone level / start threshold / noise floor</dt><dd>{listener.current ? `${listener.current.level.toFixed(3)} / ${listener.current.threshold.toFixed(3)} / ${listener.current.noiseFloor.toFixed(3)}` : '—'}</dd>
        <dt>Listener</dt><dd>{listen}{supported ? '' : ' (Web Audio unavailable; MediaRecorder fallback)'}</dd>
        <dt>Backend</dt><dd>{state.backend}</dd>
        <dt>Speech output</dt><dd>{state.speech}</dd>
        <dt>Playback voice</dt><dd>{state.speechVoice??'No answer played yet'}</dd>
        <dt>Warning tone audio</dt><dd>{earconContext?.state ?? 'not created yet'}</dd>
        <dt>Camera in use</dt><dd>{state.cameraLabel ?? '—'}{state.cameras ? ` (${state.cameras.length} available)` : ''}</dd>
        <dt>Models</dt><dd>{state.detector === 'yolo26n' ? 'YOLO26n' : 'No detector'}{state.ocrEnabled ? ' · OCR' : ''}{ocrLanguage ? ` · text ${languagePending ? 'updating…' : ocrLanguage}` : ''}</dd>
        <dt>Memory</dt><dd>{state.stored} saved frames</dd>
        <dt>Session expires</dt><dd>{state.expiresAt ? new Date(state.expiresAt).toLocaleTimeString() : '—'}</dd>
      </dl>
      {answerData?.perception && <p className="wl-muted">Last answer frame: objects {answerData.perception.objects.map(o => `${o.label} ${(o.confidence * 100).toFixed(0)}%`).join(', ') || 'none'} · text {answerData.perception.ocr_text || 'none'}</p>}
      {latestFrame && <p className="wl-muted">Latest saved frame {new Date(latestFrame.sampled_at).toLocaleTimeString()}: {latestFrame.objects.map(o => o.label).join(', ') || 'no objects'} · {latestFrame.ocr_text || 'no text'}</p>}
    </details>
    </div>
  </section>;
}
