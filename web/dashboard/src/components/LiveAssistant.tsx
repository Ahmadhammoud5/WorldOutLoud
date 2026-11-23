import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import type { BackendSessionClient, StoredFrame } from '../services/backendServices';
import { DesktopTestingController, initialDesktopState, type AskOutcome, type AwarenessAlert, type AwarenessState, type DesktopAnswer, type DesktopState, type RuntimeInfo } from '../services/desktopTesting';
import { HandsFreeListener, type ListenerState } from '../services/voiceActivity';
import { SmoothPreview, type PreviewStats } from '../services/smoothPreview';
import { SpeechArbiter } from '../services/speechArbiter';
import { NOTICES, strings, type NoticeKey, type UiLanguage } from '../i18n';

type Phase = 'starting' | 'calibrating' | 'listening' | 'hearing' | 'thinking' | 'preparing' | 'speaking' | 'warning' | 'notice' | 'resuming' | 'manual' | 'recording' | 'paused' | 'stopped';
const PHASES: Record<UiLanguage, Record<Phase, [string, string]>> = {
  en: {
    starting: ['Starting…', 'Opening the camera and microphone.'], calibrating: ['Getting ready', 'Measuring background noise. Stay quiet for a moment.'],
    listening: ['Listening', 'Ask your question out loud.'], hearing: ['Hearing you…', 'Keep talking. A short pause sends your question.'],
    thinking: ['Thinking…', 'Looking at the current view.'], speaking: ['Speaking', 'The microphone is paused while the answer plays.'],
    warning: ['Obstacle warning', 'The microphone is paused while the warning plays.'], notice: ['Speaking', 'The microphone is paused while I speak.'], preparing: ['Preparing speech', 'Generating the spoken answer.'],
    resuming: ['Listening again…', 'Getting ready for your next question.'], manual: ['Recording', 'Speak, then press Send question.'],
    recording: ['Recording', 'Speak, then press Send question.'], paused: ['Paused', 'Hands-free listening is off. Use Tap to ask.'],
    stopped: ['Camera stopped', 'Restart the camera or press Stop Live.'] },
  fr: {
    starting: ['Démarrage…', 'Ouverture de la caméra et du micro.'], calibrating: ['Préparation', 'Mesure du bruit ambiant. Restez silencieux un instant.'],
    listening: ['À l’écoute', 'Posez votre question à voix haute.'], hearing: ['Je vous écoute…', 'Continuez. Une courte pause envoie la question.'],
    thinking: ['Réflexion…', 'Analyse de la vue actuelle.'], speaking: ['Réponse', 'Le micro est en pause pendant la réponse.'],
    warning: ['Alerte obstacle', 'Le micro est en pause pendant l’alerte.'], notice: ['Je parle', 'Le micro est en pause pendant que je parle.'], preparing: ['Préparation de la voix', 'Génération de la réponse parlée.'],
    resuming: ['De nouveau à l’écoute…', 'Prêt pour la question suivante.'], manual: ['Enregistrement', 'Parlez, puis appuyez sur Envoyer.'],
    recording: ['Enregistrement', 'Parlez, puis appuyez sur Envoyer.'], paused: ['En pause', 'Écoute mains libres désactivée.'],
    stopped: ['Caméra arrêtée', 'Redémarrez la caméra ou appuyez sur Arrêter.'] },
  ar: {
    starting: ['جارٍ البدء…', 'فتح الكاميرا والميكروفون.'], calibrating: ['تجهيز', 'قياس الضجيج المحيط. ابقَ صامتًا للحظة.'],
    listening: ['أستمع', 'اطرح سؤالك بصوت عالٍ.'], hearing: ['أسمعك…', 'تابع الكلام. توقف قصير يرسل سؤالك.'],
    thinking: ['أفكر…', 'أنظر إلى المشهد الحالي.'], speaking: ['أتحدث', 'الميكروفون متوقف أثناء الإجابة.'],
    warning: ['تنبيه عائق', 'الميكروفون متوقف أثناء التنبيه.'], notice: ['أتحدث', 'الميكروفون متوقف أثناء حديثي.'], preparing: ['تجهيز الصوت', 'إنشاء الإجابة المنطوقة.'],
    resuming: ['أستمع من جديد…', 'جاهز لسؤالك التالي.'], manual: ['تسجيل', 'تحدث ثم اضغط إرسال.'],
    recording: ['تسجيل', 'تحدث ثم اضغط إرسال.'], paused: ['متوقف مؤقتًا', 'الاستماع التلقائي متوقف.'],
    stopped: ['الكاميرا متوقفة', 'أعد تشغيل الكاميرا أو اضغط إيقاف.'] },
};
const ISSUE: Record<string, string> = { blur: 'Too blurry — hold steady', motion_blur: 'Moving — hold steady', dark: 'Too dark — add light' };
const URGENT_HOLD_MS = 1000;      // an urgent warning waits at most this long for the user to finish speaking
const RESUME_AFTER_SPEECH_MS = 500; // room echo of the last sentence dies away before the microphone reopens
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
  person_not_verified: 'not announced: no body shape found', queued_next_frame: 'queued for the next frame', queued_after_recent_warning: 'waiting: a warning was just spoken',
  merged_with_identical_warning: 'same sentence as another warning', watching: 'watched (may become relevant): quiet',
  silent: 'seen, not a hazard: quiet',
};
const CHECKS: Record<string, string> = {
  verified: 'person verified (pose)', no_pose: 'no pose found', no_body_structure: 'no body shape (hand/arm/object?)',
  not_interpreted_camera_moving_or_unknown: 'growth ignored: camera moving', not_interpreted_box_cut_off: 'growth ignored: cut off by edge',
  not_interpreted_inconsistent: 'growth ignored: inconsistent',
  direction_unknown: 'camera direction not declared', on_furniture: 'on furniture, not the floor', far_or_raised: 'far or raised',
  far: 'far', may_become_relevant: 'may become relevant', near: 'near (floor contact low in view)', approaching: 'approaching', very_close: 'very close',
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
/**
 * Very short, quiet single tones (distinct from the two-tone warning): 'ready' = the microphone is open
 * again, 'sent' = your question was heard and is being answered. Optional (Settings).
 */
function cue(kind: 'ready' | 'sent') {
  try {
    earconContext ??= new AudioContext();
    const context = earconContext, start = context.currentTime, gain = context.createGain(), tone = context.createOscillator();
    if (context.state === 'suspended') void context.resume?.();
    gain.gain.setValueAtTime(0.05, start); gain.gain.exponentialRampToValueAtTime(0.001, start + 0.09); gain.connect(context.destination);
    tone.frequency.value = kind === 'ready' ? 1046 : 523; tone.connect(gain); tone.start(start); tone.stop(start + 0.08);
  } catch { /* cues are optional */ }
}
/** Descending two-note tone: Live has stopped (camera and microphone are off). */
export function stopCue() {
  try {
    earconContext ??= new AudioContext();
    const context = earconContext, start = context.currentTime, gain = context.createGain();
    gain.gain.setValueAtTime(0.08, start); gain.gain.exponentialRampToValueAtTime(0.001, start + 0.3); gain.connect(context.destination);
    [660, 440].forEach((frequency, index) => {
      const tone = context.createOscillator(); tone.frequency.value = frequency; tone.connect(gain);
      tone.start(start + index * 0.13); tone.stop(start + index * 0.13 + 0.12);
    });
  } catch { /* optional */ }
}
// Only high-priority hazards are spoken at all (backend risk layer), so every spoken hazard may interrupt.
const URGENT = (alert: AwarenessAlert) => alert.closer || alert.kind === 'near_field' || alert.kind === 'looming' || alert.priority === 'high';
/** Spoken explanation of a failed question (the on-screen error text gives the details). */
function noticeFor(outcome: AskOutcome, error: string): NoticeKey | undefined {
  if (outcome === 'no-speech') return 'not_heard';
  if (outcome === 'busy') return 'busy';
  if (outcome === 'failed') return 'failed';
  if (outcome === 'no-evidence' || outcome === 'not-ready') {
    if (/too dark/i.test(error)) return 'view_dark';
    if (/historical evidence|visual memory|no matching/i.test(error)) return 'no_memory';
    if (/blur|motion|steady/i.test(error)) return 'view_unclear';
    return 'view_none';
  }
  return undefined;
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
  const alertsRef = useRef(true), speakAlertsRef = useRef(true);
  /** One voice at a time, most important first (services/speechArbiter.ts). */
  const arbiter = useRef<SpeechArbiter | undefined>(undefined);
  /** Warnings that arrived while the user was speaking: spoken once the question has been sent. */
  const held = useRef<{ alert: AwarenessAlert; at: number }[]>([]);
  const holdTimer = useRef<ReturnType<typeof setTimeout>>(undefined), resumeTimer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const [cues, setCues] = useState(true), cuesRef = useRef(true);
  const askButton = useRef<HTMLButtonElement>(null), focused = useRef(false);
  /** Screen-reader-only status line, used when the app's own voice is off. */
  const [srMessage, setSrMessage] = useState('');
  const said = useRef<{ ready?: boolean; battery?: boolean; mic?: string; cameraWasRunning?: boolean }>({});
  const answerGroup = useRef(0);
  const limited = useRef<{ reason?: string; since?: number; spoken?: string; spokenAt: number }>({ spokenAt: -Infinity });
  const languageRef = useRef(language); languageRef.current = language;
  const supported = HandsFreeListener.supported();
  handsFreeRef.current = handsFree; speakRef.current = speakAnswers; alertsRef.current = alertsOn; speakAlertsRef.current = speakAlerts; cuesRef.current = cues;

  const log = useCallback((text: string, outcome: string) => {
    if (alive.current) setWarningLog(items => [{ at: Date.now(), text, outcome }, ...items].slice(0, 8));
  }, []);
  /** Reopens the microphone once nothing is playing or pending (half-duplex: it never hears the app). */
  const resumeListening = useCallback((c: DesktopTestingController | undefined) => {
    clearTimeout(resumeTimer.current);
    resumeTimer.current = setTimeout(() => {
      const l = listener.current;
      if (!alive.current || !c || controller.current !== c || busy.current || arbiter.current?.busy || !handsFreeRef.current || c.state.camera !== 'running') return;
      if (l?.state === 'paused') { l.resume(); if (cuesRef.current) cue('ready'); }
    }, RESUME_AFTER_SPEECH_MS);
  }, []);
  /** A fixed spoken notice by key (Piper for French/Arabic). With the app voice off, it goes to the screen reader. */
  const sayNotice = useCallback((key: NoticeKey, options: { onDone?: (outcome: string) => void; alert?: boolean; allowStopped?: boolean } = {}) => {
    const c = controller.current, speech = arbiter.current;
    const text = NOTICES[key][languageRef.current];
    if (!c || !speech || (c.state.camera !== 'running' && !options.allowStopped)) return;
    const voiceOn = options.alert ? speakAlertsRef.current : speakRef.current;
    // The same text twice in a row would not be re-announced by a live region: vary it invisibly.
    if (!voiceOn) { setSrMessage(previous => previous === text ? `${text}\u00a0` : text); options.onDone?.('screen reader'); return; }
    speech.say({ kind: 'notice', text, play: () => c.speakNotice(key, text, languageRef.current, 'Speaking notice'),
      onDone: outcome => { log(text, String(outcome)); options.onDone?.(String(outcome)); } });
  }, [log]);
  /** ``at``: when the warning arrived (a warning held during the user's question keeps its age). */
  const sayWarning = useCallback((alert: AwarenessAlert, at?: number) => {
    const c = controller.current, speech = arbiter.current;
    if (!c || !speech || c.state.camera !== 'running') return;
    speech.say({ kind: URGENT(alert) ? 'urgent' : 'warning', text: alert.text, at, play: () => c.speakAlert(alert),
      onDone: outcome => log(alert.text, outcome === 'dropped' ? 'not spoken: obsolete or cancelled' : outcome === 'repeat' ? 'not repeated' : String(outcome)) });
  }, [log]);
  /** Releases warnings held during the user's question. ``interrupted``: an urgent one cut the question short. */
  const releaseHeld = useCallback((interrupted: boolean) => {
    clearTimeout(holdTimer.current);
    const items = held.current; held.current = [];
    if (!items.length) return;
    if (interrupted) setNotice('A warning interrupted your question. Please ask again.');
    items.forEach(item => sayWarning(item.alert, item.at));
  }, [sayWarning]);
  const onAwareness = useCallback((awareness: AwarenessState) => {
    // Every alert of the frame is delivered (the server sends at most two, most important first).
    const alerts = awareness.alerts;
    if (!alive.current || !alertsRef.current || !alerts.length) return;
    setBanner({ text: alerts.map(a => a.text).join(' '), language: alerts[0].language, at: Date.now() });
    earcon(); navigator.vibrate?.(150);
    if (!speakAlertsRef.current) { alerts.forEach(a => log(a.text, 'tone only (speech off)')); return; }
    const state = listener.current?.state;
    if (state === 'hearing' || state === 'manual') {
      // Never talk over the user's question: ordinary warnings wait until it has been sent (then they are
      // spoken while the answer is prepared); an urgent one interrupts after URGENT_HOLD_MS.
      held.current = [...held.current, ...alerts.map(alert => ({ alert, at: Date.now() }))].slice(-3);
      if (alerts.some(URGENT)) { clearTimeout(holdTimer.current); holdTimer.current = setTimeout(() => releaseHeld(true), URGENT_HOLD_MS); }
      return;
    }
    alerts.forEach(alert => sayWarning(alert));
  }, [sayWarning, releaseHeld, log]);

  /** One utterance → one question. Never retried; listening resumes once everything has been said. */
  const answer = useCallback(async (outcomeOf: () => Promise<AskOutcome>) => {
    const c = controller.current, speech = arbiter.current;
    if (!c || !speech || busy.current) return;
    busy.current = true; setNotice('');
    if (cuesRef.current) cue('sent');
    releaseHeld(false);
    const id = ++answerGroup.current, group = `answer-${id}`;
    speech.cancel(item => item.kind === 'answer');   // a new question supersedes an earlier answer still playing
    c.onPhrase = phrase => {
      if (alive.current && controller.current === c && speakRef.current && answerGroup.current === id)
        speech.say({ kind: 'answer', group, text: phrase.text, play: () => c.speakText(phrase.text, phrase.language, phrase.audio) });
    };
    try {
      const outcome = await outcomeOf();
      if (!alive.current || controller.current !== c || outcome === 'cancelled' || outcome === 'session') return;
      if (outcome === 'answered') {
        failures.current = 0;
        const final = c.state.answer;
        // Not (fully) delivered sentence by sentence, e.g. a quoted sign or a safety replacement: speak it now.
        if (final && speakRef.current && !c.streamed?.complete)
          speech.say({ kind: 'answer', group, text: final.answer, play: () => c.speak().then(() => 'spoken') });
      } else {
        if (outcome !== 'no-speech') failures.current++;
        const key = noticeFor(outcome, c.state.error);
        if (key && failures.current < 3) sayNotice(key);
      }
      if (failures.current >= 3) {
        setHandsFree(false); setNotice('Hands-free listening paused after three failed questions. Check the message above, then turn listening back on.');
        sayNotice('listening_paused'); failures.current = 0;
      }
    } finally {
      if (controller.current === c) { busy.current = false; resumeListening(c); }
    }
  }, [releaseHeld, resumeListening, sayNotice]);

  useLayoutEffect(() => {
    alive.current = true;
    setState({ ...initialDesktopState });
    const session = new DesktopTestingController(client, video.current!, setState, onSessionUnavailable);
    session.autoSpeak = false; // speech is sequenced by the arbiter
    session.streamAnswers = true; // speak the first sentence while the rest is generated
    session.automaticMemory=true;
    session.refreshHistory = refreshHistory; session.historicalFrame = historicalFrame;
    session.onAwareness = value => onAwarenessRef.current(value);
    session.cameraDeviceId = savedCamera();
    controller.current = session;
    const speech = new SpeechArbiter(() => session.stopSpeech());
    speech.onBusy = () => { clearTimeout(resumeTimer.current); listener.current?.pause(); };
    speech.onIdle = () => resumeListening(session);
    arbiter.current = speech;
    busy.current=false;failures.current=0;manualSend.current=false;setStartedAt(undefined);setTurns([]);setWarningLog([]);
    limited.current = { spokenAt: -Infinity }; said.current = {}; held.current = []; focused.current = false;
    void session.start();
    const hide = () => { if (document.hidden) session.stop(); }, leave = () => session.stop();
    document.addEventListener('visibilitychange', hide); window.addEventListener('pagehide', leave);
    const tick = setInterval(() => setNow(Date.now()), 500);
    return () => {
      alive.current = false; clearInterval(tick); clearTimeout(holdTimer.current); clearTimeout(resumeTimer.current);
      document.removeEventListener('visibilitychange', hide); window.removeEventListener('pagehide', leave);
      speech.clear(); arbiter.current = undefined;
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
  useEffect(() => {
    if (state.camera === 'running') {
      said.current.cameraWasRunning = true;
      // Keyboard and screen-reader users land on the main action once Live has started (the Start button is gone).
      if (!focused.current) { focused.current = true; askButton.current?.focus(); }
      return;
    }
    setBanner(undefined); held.current = []; clearTimeout(holdTimer.current);
    arbiter.current?.cancel(item => item.kind !== 'notice');
    // The camera stopped by itself (unplugged, permission revoked): say so; a blind user cannot see the screen.
    if (state.camera === 'stopped' && said.current.cameraWasRunning && alive.current) {
      said.current.cameraWasRunning = false; sayNotice('camera_stopped', { allowStopped: true });
    }
  }, [state.camera, sayNotice]);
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
          onState: value => {
            if (!alive.current) return;
            setListen(value);
            if (value === 'hearing') controller.current?.prepareQuestion();
            // First time the microphone is ready: tell the user out loud that they can talk.
            if (value === 'listening' && !said.current.ready) { said.current.ready = true; sayNotice('ready'); }
          },
          onPause: () => controller.current?.prefetchView(),
          onUtterance: audio => { void answer(() => controller.current!.submitAudio(audio)); },
          onDiscard: () => { if (alive.current) { setNotice('A very short sound was ignored. Ask a full question, or press Ask.'); releaseHeld(false); } },
          onError: message => { if (alive.current) setMicError(message); },
        });
        listener.current = created; setMicError('');
        void created.start().then(() => { if (!handsFreeRef.current) created.pause(); });
      }
    } else if (state.camera === 'stopped' && listener.current) {
      listener.current.stop(); listener.current = undefined; setListen('off');
    }
  }, [state.camera, supported, answer, micAttempt, releaseHeld, sayNotice]);
  // A microphone problem is spoken once (it is otherwise only on screen).
  useEffect(() => {
    if (micError && said.current.mic !== micError) { said.current.mic = micError; sayNotice('mic_unavailable'); }
  }, [micError, sayNotice]);
  // Battery power slows the GPU about tenfold (measured): tell the user once per session.
  useEffect(() => {
    if (runtime?.power?.on_battery && !said.current.battery) { said.current.battery = true; sayNotice('on_battery'); }
  }, [runtime, sayNotice]);

  useEffect(() => {
    const l = listener.current;
    if (!l || busy.current || arbiter.current?.busy) return; // something is being said: stay muted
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
      if (record.spoken && listener.current?.state !== 'hearing') sayNotice('restored', { alert: true });
      limited.current = { spokenAt: record.spokenAt }; return;
    }
    if (record.reason !== limitedReason) { record.reason = limitedReason; record.since = now; }
    const key = NOTICE_FOR[limitedReason];
    const due = now - (record.since ?? now) >= LIMITED_AFTER_MS && (record.spoken !== limitedReason || now - record.spokenAt > LIMITED_REPEAT_MS);
    if (key && due && !arbiter.current?.busy && !busy.current && listener.current?.state !== 'hearing') {
      record.spoken = limitedReason; record.spokenAt = now;
      if (speakAlertsRef.current) earcon();
      sayNotice(key, { alert: true });
    }
  }, [limitedReason, now, sayNotice]);

  /** Stops the answer or notice being spoken (warnings are short and are not cut off). */
  const stopSpeaking = () => {
    arbiter.current?.cancel(item => item.kind === 'answer' || item.kind === 'notice');
  };
  const tapToAsk = () => {
    const c = controller.current, l = listener.current;
    if (!c || c.state.camera !== 'running') return;
    stopSpeaking();
    if (l && l.state !== 'off' && l.state !== 'starting') {
      if (l.state === 'manual') { if (!l.endManual()) { setNotice('Recording was too short. Try again.'); if (handsFreeRef.current) l.resume(); } }
      else if (!busy.current) l.beginManual();
      return;
    }
    if (c.state.voice === 'recording') { manualSend.current = true; c.stopRecording(); }
    else if (['idle', 'ready'].includes(c.state.voice) && !busy.current) void c.record();
  };
  const testSound = () => {
    primeAudio();
    const c = controller.current, speech = arbiter.current; if (!c || !speech) return;
    const contextState = earcon();
    setTestResult('Playing the test tone and phrase…');
    const text = NOTICES.test[language];
    speech.say({ kind: 'notice', text, play: () => c.speakNotice('test', text, language, 'Speaking warning'), onDone: outcome => {
      setTestResult(outcome === 'spoken' ? `Test played (tone: ${contextState}). Did you hear the tone and “${text}”? If not, check the volume and output device.`
        : outcome === 'no-voice' ? 'No voice is available for this language. Warnings will be shown on screen only.'
        : outcome === 'repeat' ? 'The test was just played. Wait a few seconds before testing again.'
        : 'The browser did not play the test speech. Check the volume, output device and site sound permission.');
      log(text, `test: ${outcome}`);
    } });
  };

  const c = controller.current;
  /** Repeats the last answer in full (it can be interrupted by an urgent warning and then resumes). */
  const replay = () => {
    const session = controller.current, speech = arbiter.current, last = session?.state.answer;
    if (!session || !speech || busy.current || !last) return;
    speech.cancel(item => item.kind === 'answer');
    speech.say({ kind: 'answer', group: 'replay', text: last.answer, play: () => session.speak().then(() => 'spoken') });
  };
  // Keyboard shortcuts (announced in Settings and on the buttons): work without finding the button.
  const keyActions = useRef({ ask: tapToAsk, stop: stopSpeaking, repeat: replay });
  keyActions.current = { ask: tapToAsk, stop: stopSpeaking, repeat: replay };
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (!event.altKey || event.ctrlKey || event.metaKey) return;
      const action = ({ KeyA: 'ask', KeyS: 'stop', KeyR: 'repeat' } as const)[event.code as 'KeyA' | 'KeyS' | 'KeyR'];
      if (!action) return;
      event.preventDefault(); keyActions.current[action]();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);
  const evidenceAge = c?.currentEvidenceAge();
  const ready = evidenceAge !== undefined && evidenceAge <= 3 && state.quality?.usable !== false;
  const perception = state.camera !== 'running' ? 'Camera off' : ready ? `Ready · ${evidenceAge!.toFixed(1)} s` :
    state.quality?.issue ? ISSUE[state.quality.issue] ?? 'Not usable' : 'Waiting for a clear view';
  const phase: Phase = state.camera === 'starting' ? 'starting' : state.camera === 'stopped' ? 'stopped' :
    state.speech === 'Speaking warning' ? 'warning' : state.speech === 'Speaking notice' ? 'notice' :
    // A streamed answer's first sentence plays while the request is still open: speaking wins over thinking.
    state.speech === 'Speaking answer' ? 'speaking' : state.voice === 'asking' ? 'thinking' : state.speech==='Preparing local speech'?'preparing':
    state.voice === 'recording' || state.voice === 'permission' ? 'recording' :
    listen === 'manual' ? 'manual' : listen === 'hearing' ? 'hearing' : listen === 'calibrating' || listen === 'starting' ? 'calibrating' :
    listen === 'listening' ? 'listening' : listen === 'paused' && handsFree ? 'resuming' : 'paused';
  const [title, hint] = PHASES[language][phase];
  const answerData = state.answer;
  const u = t.ui;
  const micText = listen === 'off' ? (micError ? u.unavailable : supported ? u.off : u.tapOnly) :
    listen === 'paused' ? (phase === 'speaking' || phase === 'warning' || phase === 'notice' || phase==='preparing' || phase === 'thinking' || phase === 'resuming' ? u.muted : u.paused) : listen === 'hearing' ? u.hearing : listen === 'manual' ? u.recording : u.listening;
  const recordingManually = listen === 'manual' || state.voice === 'recording';
  const awarenessText = !alertsOn ? u.alertsOff : state.camera !== 'running' || !awareness ? u.notWatching :
    limitedReason ? `${u.limited}: ${t.limited[limitedReason as keyof typeof t.limited] ?? limitedReason}` :
    !facingForward ? u.directionNeeded : awareness.obstacles.length ? `${awareness.obstacles.length} ${u.inView}` : u.watching;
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
      {banner ? <p className="wl-warning" role={speakAlerts ? undefined : 'alert'} lang={banner.language} dir="auto">{banner.text}</p>
        : <p className="wl-quiet">{t.noAlert}</p>}
    </section>

    <section className="wl-conversation" aria-labelledby="wl-conv-title">
      {/* Announced to screen readers only when the app voice is off: otherwise sounds and speech already say it. */}
      <div className={`wl-phase wl-phase-${phase}`} role="status" aria-live={speakAnswers ? 'off' : 'polite'}>
        <span className="wl-phase-icon" aria-hidden="true"/>
        <div><strong>{title}</strong><p>{hint}</p></div>
      </div>
      <h2 id="wl-conv-title" className="wl-visually-hidden">{t.conversation}</h2>
      {historicalFrame !== undefined && <div className="wl-note" role="status">
        Next question uses stored frame {historicalFrame}, not your current surroundings.
        <button onClick={onUseCurrentView}>Use current view</button>
      </div>}
      {(state.error || micError) && <p className="wl-error" role={speakAnswers ? undefined : 'alert'}>{state.error || micError}</p>}
      <p className="wl-visually-hidden" aria-live="polite">{speakAnswers ? '' : srMessage}</p>
      {runtime?.power?.on_battery && <p className="wl-note">{u.battery}</p>}
      {notice && <p className="wl-note">{notice}</p>}
      <ol className="wl-transcript" aria-label={t.conversation} aria-live={speakAnswers ? 'off' : 'polite'} aria-relevant="additions">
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
          ref={askButton} aria-keyshortcuts="Alt+A" onClick={tapToAsk}>{recordingManually ? u.send : u.tapToAsk}</button>
        {state.speech === 'Speaking answer'
          ? <button className="wl-button" aria-keyshortcuts="Alt+S" onClick={stopSpeaking}>{u.stopSpeaking}</button>
          : <button className="wl-button" aria-keyshortcuts="Alt+R" disabled={!answerData||busy.current} onClick={replay}>{u.speakAgain}</button>}
        <button className="wl-button" disabled={state.camera !== 'running'} onClick={testSound}>{t.testSound}</button>
        {state.camera === 'stopped' && <button className="wl-button" onClick={() => void controller.current?.start()}>{u.restartCamera}</button>}
        {micError&&state.camera==='running'&&<button className="wl-button" onClick={()=>{controller.current?.cancelQuestion();listener.current?.stop();listener.current=undefined;setMicError('');setMicAttempt(n=>n+1);}}>{u.retryMic}</button>}
      </div>
      {testResult && <p className="wl-note" role="status">{testResult}</p>}
      <p className="wl-muted">{u.shortcuts}</p>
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
        <label><input type="checkbox" checked={speakAnswers} aria-describedby="wl-voice-hint" onChange={e => { setSpeakAnswers(e.target.checked); if (!e.target.checked) stopSpeaking(); }}/>{u.speakAnswersToggle}</label>
        <p id="wl-voice-hint" className="wl-muted">{u.speakAnswersHint}</p>
        <label><input type="checkbox" checked={cues} onChange={e => setCues(e.target.checked)}/>{u.cuesToggle}</label>
        {onAutoDetect && <label><input type="checkbox" checked={!!autoDetect} onChange={e => onAutoDetect(e.target.checked)}/>{t.autoDetect}</label>}
        {(state.cameras?.length ?? 0) > 0 && <label>{t.cameraChoice}<select value={state.cameras!.find(cam => cam.label === state.cameraLabel)?.id ?? ''}
          onChange={e => { saveCamera(e.target.value); void controller.current?.switchCamera(e.target.value); }}>
          {state.cameras!.map(cam => <option key={cam.id} value={cam.id}>{cam.label}</option>)}</select></label>}
        {onSpeechLanguage && !onAutoDetect && <label>Speech language<select value={speechLanguage??'auto'} disabled={busy.current||languagePending} onChange={e=>onSpeechLanguage(e.target.value==='auto'?undefined:e.target.value as 'en'|'fr'|'ar')}><option value="auto">Automatic</option><option value="en">English</option><option value="fr">Français</option><option value="ar">العربية</option></select></label>}
      </div>
      <p className="wl-muted">Quiet by default: seeing an object is not a reason to speak. With “Camera faces where I walk” ticked, it warns about a chair, table, bag, person or similar object only when it is in the middle of your way, standing on the floor (not on a table), and either low in the view (near you) or measured to be getting closer while the camera is steady. A wall or door is announced only when the whole view grows quickly while you move straight ahead (time to contact about 2 s); it never says whether a door is open or closed. Without that setting it only says “something is very close”. It cannot see steps, curbs or drop-offs, cannot measure distance, and no warning does not mean the way is clear.</p>
    </details>

    <details className="wl-panel">
      <summary>{t.diagnostics}</summary>
      <h3>Obstacle evidence on the latest frame</h3>
      {awareness ? <table className="wl-evidence"><thead><tr><th scope="col">Object</th><th scope="col">Confidence</th><th scope="col">Position</th><th scope="col">Decision</th><th scope="col">Checks</th></tr></thead>
        <tbody>{(awareness.candidates ?? []).length ? awareness.candidates!.map((d, i) => <tr key={i}><td>{d.label}</td><td>{Math.round(d.confidence * 100)}%</td><td>{d.position}</td><td>{DECISIONS[d.decision] ?? d.decision}</td>
          <td>{[d.risk && `${d.risk} priority`, d.risk_reason && (CHECKS[d.risk_reason] ?? d.risk_reason), d.on_surface && 'on furniture', d.verification && (CHECKS[d.verification] ?? d.verification), d.kind === 'near_field' && 'very close: no class named', d.growth && (CHECKS[d.growth] ?? d.growth)].filter(Boolean).join(' · ') || '—'}</td></tr>)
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
        <dt>Power</dt><dd>{runtime?.power ? (runtime.power.on_battery === true ? `on battery (${runtime.power.battery_percent ?? '?'}%): GPU throttled, answers much slower` : runtime.power.on_battery === false ? 'mains power' : 'unknown') : '—'}</dd>
        <dt>Last spoken reply (ms)</dt><dd>{state.voiceTiming ? `end-of-speech wait ${state.voiceTiming.endSilenceMs} · camera upload wait ${state.voiceTiming.waitUploadMs} · request ${state.voiceTiming.requestMs} (server ${state.voiceTiming.serverMs ?? '—'})${state.voiceTiming.firstPhraseMs !== undefined ? ` · first sentence after ${state.voiceTiming.firstPhraseMs}` : ''} · answer to audio ${state.voiceTiming.speechStartMs ?? '—'}${state.voiceTiming.voice ? ` (${state.voiceTiming.voice})` : ''}${state.voiceTiming.warningWaitMs ? `, of which ${state.voiceTiming.warningWaitMs} waiting for a warning` : ''} · perceived wait ${state.voiceTiming.perceivedMs ?? '—'}` : '—'}{answerData ? ` · Whisper ${answerData.speech_device ?? '—'}${answerData.speech_breakdown ? ` (queue ${answerData.speech_breakdown.wait ?? '—'} s, decode ${answerData.speech_breakdown.decode ?? '—'} s${answerData.speech_breakdown.model_loaded_now ? ', model loaded now' : ''})` : ''} · Qwen GPU ${typeof answerData.vision_gpu_fraction === 'number' ? `${Math.round(answerData.vision_gpu_fraction * 100)}%` : '—'}` : ''}</dd>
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
