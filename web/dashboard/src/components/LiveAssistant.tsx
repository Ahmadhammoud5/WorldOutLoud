import { useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import type { BackendSessionClient, StoredFrame } from '../services/backendServices';
import { DesktopTestingController, initialDesktopState, type AskOutcome, type AwarenessAlert, type AwarenessState, type DesktopAnswer, type DesktopState, type RuntimeInfo } from '../services/desktopTesting';
import { HandsFreeListener, type ListenerState } from '../services/voiceActivity';
import { SmoothPreview, type PreviewStats } from '../services/smoothPreview';
import { SpeechArbiter } from '../services/speechArbiter';
import { outputContext, primeSpeechAudio } from '../services/audioOutput';
import { INTERRUPTS_QUESTION, URGENT, pickHeld } from '../services/warningPolicy';
import { NOTICES, strings, type NoticeKey, type UiLanguage } from '../i18n';
import { CLIENT_NOTICES, appStrings, type ClientNoticeKey } from '../appStrings';
import { DEFAULT_LIVE_PREFS, type LivePrefs } from '../services/preferences';
import { limitedStep, type LimitedRecord } from '../services/limitedNotice';
import { Icon } from './Icons';

export type Phase = 'starting' | 'calibrating' | 'listening' | 'hearing' | 'thinking' | 'preparing' | 'speaking' | 'warning' | 'notice' | 'resuming' | 'manual' | 'recording' | 'paused' | 'stopped'
  | 'offline' | 'micUnavailable' | 'cameraUnavailable' | 'switching' | 'micOff';
const PHASE_EXTRA: Record<UiLanguage, Record<'offline' | 'micUnavailable' | 'cameraUnavailable' | 'switching' | 'micOff', [string, string]>> = {
  en: { offline: ['Connection lost', 'Reconnecting to the laptop… Obstacle warnings are paused.'],
    micUnavailable: ['Microphone unavailable', 'Allow microphone access, then press Retry microphone.'],
    micOff: ['Microphone off', 'The camera keeps watching. Turn the microphone on to ask by voice.'],
    cameraUnavailable: ['Camera unavailable', 'Allow camera access, then press Start Camera again.'],
    switching: ['Changing language…', 'The microphone is paused for a moment.'] },
  fr: { offline: ['Connexion perdue', 'Reconnexion à l’ordinateur… Alertes d’obstacles en pause.'],
    micUnavailable: ['Micro indisponible', 'Autorisez le micro, puis appuyez sur Réessayer le micro.'],
    micOff: ['Micro coupé', 'La caméra continue. Activez le micro pour poser une question à voix haute.'],
    cameraUnavailable: ['Caméra indisponible', 'Autorisez la caméra, puis appuyez de nouveau sur Démarrer la caméra.'],
    switching: ['Changement de langue…', 'Le micro est en pause un instant.'] },
  ar: { offline: ['انقطع الاتصال', 'جارٍ إعادة الاتصال بالحاسوب… تنبيهات العوائق متوقفة.'],
    micUnavailable: ['الميكروفون غير متاح', 'اسمح بالوصول إلى الميكروفون ثم اضغط أعد محاولة الميكروفون.'],
    micOff: ['الميكروفون مغلق', 'تستمر الكاميرا في العمل. شغّل الميكروفون لطرح سؤال بالصوت.'],
    cameraUnavailable: ['الكاميرا غير متاحة', 'اسمح بالوصول إلى الكاميرا ثم اضغط تشغيل الكاميرا من جديد.'],
    switching: ['جارٍ تغيير اللغة…', 'الميكروفون متوقف للحظة.'] },
};
// The phone could not be kept awake (Safari before 16.4, Low Power Mode on iOS): auto-lock would end Live and erase memory.
const AWAKE_NOTE: Record<UiLanguage, string> = {
  en: 'Keep the screen on: if the phone locks, Live stops and what I remembered is deleted. Set Auto-Lock to Never while testing.',
  fr: 'Gardez l’écran allumé : si le téléphone se verrouille, le direct s’arrête et ce que j’ai mémorisé est effacé. Réglez le verrouillage automatique sur Jamais pendant le test.',
  ar: 'أبقِ الشاشة مضاءة: إذا قُفل الهاتف يتوقف البث المباشر وتُحذف الأشياء التي تذكرتها. اضبط القفل التلقائي على «أبدًا» أثناء التجربة.' };
// The browser refused to play a voice clip (iPhone Safari needs a tap first): shown, never silent.
const SOUND_BLOCKED: Record<UiLanguage, [string, string]> = {
  en: ['The browser blocked the voice. Answers and warnings are only shown on screen.', 'Turn sound on'],
  fr: ['Le navigateur a bloqué la voix. Les réponses et alertes sont seulement affichées.', 'Activer le son'],
  ar: ['منع المتصفح الصوت. تظهر الإجابات والتنبيهات على الشاشة فقط.', 'تشغيل الصوت'] };
const OFFLINE_LIMITED: Record<UiLanguage, string> = { en: 'No connection to the laptop.', fr: 'Pas de connexion à l’ordinateur.', ar: 'لا يوجد اتصال بالحاسوب.' };
const PHASES: Record<UiLanguage, Record<Exclude<Phase, keyof typeof PHASE_EXTRA['en']>, [string, string]>> = {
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
// Camera overlay: why the current view cannot answer questions. Obstacles are still checked on blurred frames.
const ISSUE: Record<string, string> = { blur: 'Blurry · obstacles still checked', motion_blur: 'Moving · obstacles still checked', dark: 'Too dark — add light',
  plain: 'Plain surface fills the view', bright: 'Too bright' };
const MIC_SWITCH: Record<UiLanguage, { on: string; off: string }> = {
  en: { on: 'Microphone on', off: 'Microphone off' }, fr: { on: 'Micro activé', off: 'Micro coupé' }, ar: { on: 'الميكروفون يعمل', off: 'الميكروفون مغلق' },
};
const URGENT_HOLD_MS = 1000;      // an urgent warning waits at most this long for the user to finish speaking
const RESUME_AFTER_SPEECH_MS = 500; // room echo of the last sentence dies away before the microphone reopens
const STALL_MS = 3000;
const NOTICE_FOR: Record<string, NoticeKey | undefined> = { dark: 'limited_dark', blur: 'limited_blur', motion_blur: 'limited_blur', plain: 'limited_plain', bright: 'limited_bright', stalled: 'limited_stalled' };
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
const isAppleTouch = () => { try { return /iPad|iPhone|iPod/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1); } catch { return false; } };
/** Creates/resumes the cue's audio context. Call from a click so the browser allows sound. */
export function primeAudio() {
  // Voice clips (Kokoro/Piper WAV) play on one element that must first be started inside a tap (audioOutput.ts).
  primeSpeechAudio();
  try { earconContext ??= outputContext() ?? new AudioContext(); void earconContext.resume?.(); } catch { /* speech still works */ }
  // iOS Safari only lets speech synthesis start after it was first used inside a tap: a silent utterance unlocks it.
  try { if (isAppleTouch() && window.speechSynthesis && window.SpeechSynthesisUtterance) { const unlock = new SpeechSynthesisUtterance(' '); unlock.volume = 0; window.speechSynthesis.speak(unlock); } } catch { /* optional */ }
}
/** Short two-tone cue (~0.25 s, quiet) so a warning is noticed without masking surroundings. */
function earcon(): string {
  try {
    earconContext ??= outputContext() ?? new AudioContext();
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
    earconContext ??= outputContext() ?? new AudioContext();
    const context = earconContext, start = context.currentTime, gain = context.createGain(), tone = context.createOscillator();
    if (context.state === 'suspended') void context.resume?.();
    gain.gain.setValueAtTime(0.05, start); gain.gain.exponentialRampToValueAtTime(0.001, start + 0.09); gain.connect(context.destination);
    tone.frequency.value = kind === 'ready' ? 1046 : 523; tone.connect(gain); tone.start(start); tone.stop(start + 0.08);
  } catch { /* cues are optional */ }
}
/** Descending two-note tone: Live has stopped (camera and microphone are off). */
export function stopCue() {
  try {
    earconContext ??= outputContext() ?? new AudioContext();
    const context = earconContext, start = context.currentTime, gain = context.createGain();
    gain.gain.setValueAtTime(0.08, start); gain.gain.exponentialRampToValueAtTime(0.001, start + 0.3); gain.connect(context.destination);
    [660, 440].forEach((frequency, index) => {
      const tone = context.createOscillator(); tone.frequency.value = frequency; tone.connect(gain);
      tone.start(start + index * 0.13); tone.stop(start + index * 0.13 + 0.12);
    });
  } catch { /* optional */ }
}
/** Spoken explanation of a failed question (the on-screen error text gives the details). */
/** Automatic microphone restarts after a loss: delays of the 1st, 2nd and 3rd attempt within one minute. */
export const MIC_RECOVERY_DELAYS_MS = [500, 2000, 5000];
/** A half-duplex pause with nothing playing or pending is reopened after this long. */
const PAUSED_RESUME_MS = 4000;
const MIC_LOST: Record<UiLanguage, string> = {
  en: 'The microphone keeps stopping and could not be restarted automatically. Press "Retry microphone".',
  fr: 'Le micro s’arrête sans cesse et n’a pas pu être relancé automatiquement. Appuyez sur « Réessayer le micro ».',
  ar: 'يتوقف الميكروفون باستمرار ولم يمكن إعادة تشغيله تلقائيًا. اضغط «أعد محاولة الميكروفون».',
};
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
const isTouch = () => { try { return !!window.matchMedia?.('(pointer: coarse)').matches; } catch { return false; } };
function savedCamera() { try { return localStorage.getItem(CAMERA_KEY) ?? undefined; } catch { return undefined; } }
function saveCamera(id: string) { try { if (id) localStorage.setItem(CAMERA_KEY, id); else localStorage.removeItem(CAMERA_KEY); } catch { /* per-browser convenience only */ } }
function clock(seconds: number) {
  const s = Math.max(0, Math.floor(seconds)), h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60;
  return `${h ? `${h}:` : ''}${String(m).padStart(h ? 2 : 1, '0')}:${String(s % 60).padStart(2, '0')}`;
}
interface Turn { key: string; answer: DesktopAnswer; }

/** Where the app shell places each part of the live experience (portals). Without slots, the classic single layout is used. */
export interface LiveSlots {
  alert?: HTMLElement | null; hero?: HTMLElement | null; status?: HTMLElement | null; conversation?: HTMLElement | null;
  camera?: HTMLElement | null; settings?: HTMLElement | null; diagnostics?: HTMLElement | null;
}
/** What the shell shows outside the live area (header status pill, button state). */
export interface LiveSummary {
  phase: Phase; title: string; camera: DesktopState['camera']; connection: 'ok' | 'lost'; warning: boolean; error: string;
}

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
  /** Controlled preferences (app shell Settings). Without them the component keeps its own and shows its own Settings panel. */
  prefs?: LivePrefs; onPrefs?: (patch: Partial<LivePrefs>) => void;
  /** The shell is changing the session language: pause the microphone and cancel old-language speech until it is confirmed. */
  switchingLanguage?: boolean;
  slots?: LiveSlots;
  /** The shell's current screen; decides which parts are shown in the slots that exist. */
  view?: 'home' | 'voice' | 'memory' | 'help' | 'settings';
  onSummary?: (summary: LiveSummary) => void;
}

/** Voice-first live experience: camera, proactive warnings, hands-free questions, spoken answers. */
export function LiveAssistant({ client, onSessionUnavailable, refreshHistory, historicalFrame, onUseCurrentView, latestFrame, speechLanguage, onSpeechLanguage, ocrLanguage, languagePending, language = 'en', autoDetect, onAutoDetect,
  prefs, onPrefs, switchingLanguage = false, slots, view, onSummary }: LiveAssistantProps) {
  const t = strings(language);
  const [ownPrefs, setOwnPrefs] = useState<LivePrefs>(DEFAULT_LIVE_PREFS);
  const p = prefs ?? ownPrefs;
  const setPref = (patch: Partial<LivePrefs>) => { if (onPrefs) onPrefs(patch); else setOwnPrefs(value => ({ ...value, ...patch })); };
  /** Hands-free listening paused by the app after repeated failures (not a saved preference). */
  const [autoPaused, setAutoPaused] = useState(false);
  const handsFree = p.handsFree && !autoPaused;
  /** Microphone switch: off releases the device and blocks voice questions; camera streaming is unaffected. */
  const micOn = p.micOn !== false;
  const micOnRef = useRef(micOn); micOnRef.current = micOn;
  const speakAnswers = p.speakAnswers && !p.screenReader, speakAlerts = p.speakAlerts && !p.screenReader;
  const alertsOn = p.alertsOn, cues = p.cues;
  const switchingRef = useRef(false); switchingRef.current = switchingLanguage;
  const video = useRef<HTMLVideoElement>(null), controller = useRef<DesktopTestingController | undefined>(undefined);
  const listener = useRef<HandsFreeListener | undefined>(undefined);
  const [state, setState] = useState<DesktopState>(initialDesktopState);
  // Camera direction (2026-11-23): automatic by default. A phone's back camera ('environment', reported by the
  // browser) is taken to point where the user walks, which enables named warnings and "wall/door ahead"; any other
  // camera (laptop webcam) stays "unknown" (only "something is close" is said). An explicit choice overrides it.
  const facingForward = p.facingAuto !== false ? state.cameraFacingMode === 'environment' : p.facingForward;
  const [listen, setListen] = useState<ListenerState>('off'), [micError, setMicError] = useState('');
  const [micAttempt,setMicAttempt]=useState(0);
  const [notice, setNotice] = useState(''), [now, setNow] = useState(Date.now()), [startedAt, setStartedAt] = useState<number>();
  const handsFreeRef = useRef(true), speakRef = useRef(true), failures = useRef(0), busy = useRef(false), alive = useRef(true);
  const manualSend = useRef(false);
  /** Automatic microphone recovery (bounded): times of recent restarts, and the pending restart. */
  const recoveries = useRef<number[]>([]), recoverTimer = useRef<ReturnType<typeof setTimeout>>(undefined);
  /** Since when the half-duplex pause has lasted with nothing playing or pending (safety net for resuming). */
  const pausedSince = useRef<number>(undefined);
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
  const held = useRef<{ alert: AwarenessAlert; at: number; capturedAt?: number }[]>([]);
  const holdTimer = useRef<ReturnType<typeof setTimeout>>(undefined), resumeTimer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const cuesRef = useRef(true);
  const [videoRatio, setVideoRatio] = useState<string>();
  const askButton = useRef<HTMLButtonElement>(null), focused = useRef(false);
  /** Screen-reader-only status line, used when the app's own voice is off. */
  const [srMessage, setSrMessage] = useState('');
  const said = useRef<{ ready?: boolean; battery?: boolean; mic?: string; cameraWasRunning?: boolean; cameraError?: string }>({});
  const answerGroup = useRef(0);
  const limited = useRef<LimitedRecord>({ spokenAt: -Infinity });   // limitedNotice.ts
  const languageRef = useRef(language); languageRef.current = language;
  const supported = HandsFreeListener.supported();
  handsFreeRef.current = handsFree; speakRef.current = speakAnswers; alertsRef.current = alertsOn; speakAlertsRef.current = speakAlerts; cuesRef.current = cues;

  const log = useCallback((text: string, outcome: string) => {
    if (alive.current) setWarningLog(items => [{ at: Date.now(), text, outcome }, ...items].slice(0, 12));
    // Same line for a connected debugger (Safari Web Inspector, the replay harness): spoken text and outcome only.
    console.debug('[WorldOutLoud speech]', text, '|', outcome);
  }, []);
  /** Reopens the microphone once nothing is playing or pending (half-duplex: it never hears the app). */
  const resumeListening = useCallback((c: DesktopTestingController | undefined) => {
    clearTimeout(resumeTimer.current);
    resumeTimer.current = setTimeout(() => {
      const l = listener.current;
      if (!alive.current || !c || controller.current !== c || busy.current || arbiter.current?.busy || !handsFreeRef.current || !micOnRef.current || c.state.camera !== 'running' || switchingRef.current) return;
      if (l?.state === 'paused') { l.resume(); if (cuesRef.current) cue('ready'); }
    }, RESUME_AFTER_SPEECH_MS);
  }, []);
  /** A fixed spoken notice by key (Piper for French/Arabic). With the app voice off, it goes to the screen reader. */
  const sayNotice = useCallback((key: NoticeKey, options: { onDone?: (outcome: string) => void; alert?: boolean; allowStopped?: boolean; repeatable?: boolean } = {}) => {
    const c = controller.current, speech = arbiter.current;
    const text = NOTICES[key][languageRef.current];
    // While the language changes, nothing is said in either language (the new one confirms itself afterwards).
    if (!c || !speech || (c.state.camera !== 'running' && !options.allowStopped) || switchingRef.current) return;
    const voiceOn = options.alert ? speakAlertsRef.current : speakRef.current;
    // The same text twice in a row would not be re-announced by a live region: vary it invisibly.
    if (!voiceOn) { setSrMessage(previous => previous === text ? `${text}\u00a0` : text); options.onDone?.('screen reader'); return; }
    speech.say({ kind: 'notice', text, repeatable: options.repeatable, play: () => c.speakNotice(key, text, languageRef.current, 'Speaking notice'),
      onDone: outcome => { log(text, String(outcome)); options.onDone?.(String(outcome)); } });
  }, [log]);
  /** A notice only the browser can say (no network needed): the natural voice fetched beforehand when chosen,
   *  else the local voice, else the screen reader. */
  const sayClient = useCallback((key: ClientNoticeKey) => {
    const c = controller.current, speech = arbiter.current, language = languageRef.current, text = CLIENT_NOTICES[key][language];
    if (!c || !speech || switchingRef.current) return;
    if (speakAlertsRef.current && c.hasNaturalNotice(key, language)) {
      speech.say({ kind: 'notice', text, play: () => c.playNaturalNotice(key, language, 'Speaking notice', text), onDone: outcome => log(text, String(outcome)) });
      return;
    }
    if (!speakAlertsRef.current || !c.localVoice(language)) { setSrMessage(previous => previous === text ? `${text} ` : text); return; }
    speech.say({ kind: 'notice', text, play: () => c.speakText(text, language, undefined, 'Speaking notice'), onDone: outcome => log(text, String(outcome)) });
  }, [log]);
  /** ``at``: when the warning arrived (a warning held during the user's question keeps its age). */
  const sayWarning = useCallback((alert: AwarenessAlert, at?: number, capturedAt?: number) => {
    const c = controller.current, speech = arbiter.current;
    if (!c || !speech || c.state.camera !== 'running') return;
    // Stage 6 (Diagnostics): when speech of this warning actually started, measured from the camera capture.
    let started: number | undefined;
    // repeatable: each alert id is a NEW hazard (the laptop already de-duplicates one hazard). Text-based repeat
    // suppression silenced a closed door right after a wall, both "Careful, something is close ahead." (2026-11-23).
    speech.say({ kind: URGENT(alert) ? 'urgent' : 'warning', text: alert.text, at, repeatable: true,
      play: () => { started = Date.now(); return c.speakAlert(alert); },
      onDone: outcome => {
        const latency = capturedAt !== undefined && started !== undefined && outcome === 'spoken' ? ` · speech began ${started - capturedAt} ms after capture` : '';
        log(alert.text, `#${alert.id} ` + (outcome === 'dropped' ? 'not spoken: obsolete or cancelled' : outcome === 'repeat' ? 'not repeated' : `${outcome}${latency}`));
      } });
  }, [log]);
  /** Releases warnings held during the user's question. ``interrupted``: an urgent one cut the question short. */
  const releaseHeld = useCallback((interrupted: boolean) => {
    clearTimeout(holdTimer.current);
    const items = held.current; held.current = [];
    if (!items.length) return;
    if (interrupted) setNotice('A warning interrupted your question. Please ask again.');
    // No backlog after the question: only the most important recent warning is still said (urgent first, then the
    // newest); older ones are dropped (the obstacle tracker keeps watching and warns again if it gets closer).
    const pick = pickHeld(items, Date.now());
    items.filter(item => item !== pick).forEach(item => log(item.alert.text, `#${item.alert.id} not spoken: held during the question, superseded or old`));
    if (pick) sayWarning(pick.alert, pick.at, pick.capturedAt);
  }, [sayWarning, log]);
  const onAwareness = useCallback((awareness: AwarenessState) => {
    // Every alert of the frame is delivered (the server sends at most two, most important first).
    const alerts = awareness.alerts;
    if (!alive.current || !alerts.length) return;
    const capturedAt = Date.parse(awareness.at);
    // Stage 5 (Diagnostics): the browser received the server's warning (stages 1-4 are in awareness.hazard).
    alerts.forEach(a => log(a.text, `#${a.id} received ${Number.isFinite(capturedAt) ? `${Date.now() - capturedAt} ms after capture` : ''}${alertsRef.current ? '' : ' · alerts off: not announced'}`));
    if (!alertsRef.current) return;
    setBanner({ text: alerts.map(a => a.text).join(' '), language: alerts[0].language, at: Date.now() });
    const state = listener.current?.state, speaking = state === 'hearing' || state === 'manual';
    // While the user is speaking: no tone either (it disturbed the question and its transcription), unless it is
    // measured danger that may cut in.
    if (!speaking || alerts.some(INTERRUPTS_QUESTION)) { earcon(); navigator.vibrate?.(150); }
    if (!speakAlertsRef.current) { alerts.forEach(a => log(a.text, 'tone only (speech off)')); return; }
    if (speaking) {
      // Never talk over the user's question: warnings wait until it has been sent (then at most one recent one is
      // spoken while the answer is prepared); only measured approach/looming interrupts, after URGENT_HOLD_MS.
      held.current = [...held.current, ...alerts.map(alert => ({ alert, at: Date.now(), capturedAt }))].slice(-3);
      if (alerts.some(INTERRUPTS_QUESTION)) { clearTimeout(holdTimer.current); holdTimer.current = setTimeout(() => releaseHeld(true), URGENT_HOLD_MS); }
      return;
    }
    alerts.forEach(alert => sayWarning(alert, undefined, capturedAt));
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
        // Every failure is said, and listening ALWAYS continues afterwards. Hands-free used to switch itself off after
        // three failed questions (a blurred view, a busy server or a network error each counted), which left the user
        // with Record/Send only (2026-11-28 phone report). An unusable microphone is handled by recoverMic instead.
        const key = noticeFor(outcome, c.state.error);
        if (key) sayNotice(key);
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
    session.touch = isTouch(); session.lowPower = !!lowPowerRef.current;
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
  useLayoutEffect(() => { if (controller.current) controller.current.uiLanguage = language; }, [language, client]);
  // Language change (shell): cancel the pending question and old-language answers/notices; hazard warnings
  // already queued keep their own language and voice. Listening resumes once the backend confirmed the change.
  const wasSwitching = useRef(false);
  useEffect(() => {
    const c = controller.current;
    if (switchingLanguage) {
      wasSwitching.current = true;
      clearTimeout(resumeTimer.current); clearTimeout(holdTimer.current); held.current = [];
      listener.current?.pause();
      answerGroup.current++;  // sentences still streaming for the old question are ignored
      arbiter.current?.cancel(item => item.kind === 'answer' || item.kind === 'notice');
      if (busy.current || c?.state.voice === 'asking' || c?.state.voice === 'recording') c?.cancelQuestion(false);
      return;
    }
    if (!wasSwitching.current) return;
    wasSwitching.current = false;
    if (c?.state.camera === 'running') { sayNotice('ready', { repeatable: true }); resumeListening(c); }
  }, [switchingLanguage, sayNotice, resumeListening]);
  // Settings that stop output immediately when switched off.
  useEffect(() => { if (!alertsOn) setBanner(undefined); }, [alertsOn]);
  useEffect(() => { if (!speakAnswers) arbiter.current?.cancel(item => item.kind === 'answer' || item.kind === 'notice'); }, [speakAnswers]);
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
    // The camera stopped by itself (unplugged, permission revoked, connection lost): say so; a blind user cannot see the screen.
    if (state.camera === 'stopped' && said.current.cameraWasRunning && alive.current) {
      said.current.cameraWasRunning = false;
      if (state.connection === 'lost') sayClient('connection_lost'); else sayNotice('camera_stopped', { allowStopped: true });
    } else if (state.camera === 'stopped' && alive.current && /camera/i.test(state.error) && said.current.cameraError !== state.error) {
      // Start failed (permission refused, no camera): spoken by the device's own voice, which needs no server.
      said.current.cameraError = state.error; sayClient('camera_unavailable');
    }
  }, [state.camera, state.connection, state.error, sayNotice, sayClient]);
  // Smooth on-device preview while the camera runs and the panel is open (falls back to server frames).
  useEffect(() => {
    // Low Power Mode: no on-device preview at all; the server's redacted frames are shown instead (fail-closed either way).
    if (state.camera !== 'running' || !showCamera || p.lowPower || !video.current || !smoothCanvas.current) return;
    const preview = new SmoothPreview(video.current, smoothCanvas.current);
    // A supervisor preview: 8 frames/s on phones. With the camera at 30 frames/s (short exposure) a 12 cap showed ~10/s
    // (BlazeFace + full-frame draw each), measured +6 points of main-thread load; 8 keeps the earlier ~7.5/s.
    preview.maxFps = isTouch() ? 8 : 20;
    // Scrolled out of view or covered by another screen: no drawing or detection.
    const observer = typeof IntersectionObserver === 'function' ? new IntersectionObserver(entries => {
      preview.paused = !entries.some(entry => entry.isIntersecting);
    }) : undefined;
    observer?.observe(smoothCanvas.current.parentElement ?? smoothCanvas.current);
    preview.onStats = stats => { if (alive.current) setPreviewStats(stats); };
    smooth.current = preview; void preview.start();
    const track = (video.current.srcObject as MediaStream | null)?.getVideoTracks?.()[0];
    setCameraFps(track?.getSettings?.().frameRate ? Math.round(track.getSettings().frameRate!) : undefined);
    return () => { observer?.disconnect(); preview.stop(); smooth.current = undefined; setPreviewStats(s => ({ ...s, state: 'off', fps: 0 })); };
    // The shell's camera slot comes and goes with the screen: the preview (and its CPU cost) follows it.
  }, [state.camera, showCamera, slots?.camera, p.lowPower]);
  // Low Power Mode changed during Live: restart the camera with the new capture size and frame rate.
  const lowPowerRef = useRef(p.lowPower); lowPowerRef.current = p.lowPower;
  const appliedLowPower = useRef(p.lowPower);
  useEffect(() => {
    const c = controller.current;
    if (!c || appliedLowPower.current === p.lowPower) return;
    appliedLowPower.current = p.lowPower; c.lowPower = p.lowPower;
    if (c.state.camera === 'running') void c.switchCamera(c.cameraDeviceId ?? '');
  }, [p.lowPower]);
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
  // Natural voice: the phone-only notices ("connection lost") are fetched while the laptop is reachable.
  useEffect(() => { if (p.naturalVoice !== false && !languagePending) controller.current?.prefetchClientNotices(language); }, [language, languagePending, p.naturalVoice]);
  useLayoutEffect(() => { if (controller.current) { controller.current.refreshHistory = refreshHistory; controller.current.historicalFrame = historicalFrame;controller.current.speechLanguage=speechLanguage;
    controller.current.naturalVoice = p.naturalVoice !== false; } }, [refreshHistory, historicalFrame,speechLanguage,p.naturalVoice]);
  // Conversation transcript: every new answer becomes a turn.
  useEffect(() => {
    const a = state.answer; if (!a) return;
    const key = `${a.question_id ?? ''}|${a.sampled_at}|${a.question}`;
    setTurns(items => items.some(i => i.key === key) ? items : [...items, { key, answer: a }].slice(-6));
  }, [state.answer]);

  /** The capture died while in use (track ended, audio stalled, muted by the system): restart it automatically, at most
   *  MIC_RECOVERY_DELAYS_MS.length times per minute, never two streams at once. Beyond that the user is told (spoken
   *  and on screen) and can press "Retry microphone"; Ask/manual recording stays available but is never forced. */
  const recoverMic = useCallback((reason: string) => {
    clearTimeout(recoverTimer.current);
    if (listener.current) { listener.current.stop(); listener.current = undefined; }
    setListen('off');
    const c = controller.current;
    if (!alive.current || !micOnRef.current || !c || c.state.camera !== 'running') return;
    const now = Date.now();
    recoveries.current = recoveries.current.filter(at => now - at < 60000);
    if (recoveries.current.length >= MIC_RECOVERY_DELAYS_MS.length) {
      log(`Microphone ${reason}`, 'not restarted: too many interruptions in one minute');
      setMicError(MIC_LOST[languageRef.current]);
      return;
    }
    const delay = MIC_RECOVERY_DELAYS_MS[recoveries.current.length];
    recoveries.current.push(now);
    log(`Microphone ${reason}`, `restarting automatically in ${delay} ms (attempt ${recoveries.current.length})`);
    recoverTimer.current = setTimeout(() => { if (alive.current && micOnRef.current) setMicAttempt(n => n + 1); }, delay);
  }, [log]);

  // Microphone starts only after the camera works (one permission at a time) and stops with it, or when switched off.
  useEffect(() => {
    if (state.camera === 'running') {
      setStartedAt(value => value ?? Date.now());
      if (!micOn) {
        // Release the device: no capture, no partial utterance, no fallback recording. A question already sent may finish.
        if (listener.current) { listener.current.stop(); listener.current = undefined; setListen('off'); }
        const voice = controller.current?.state.voice;
        if (voice === 'recording' || voice === 'permission') controller.current?.cancelQuestion(false);
        setMicError('');
      } else if (supported && !listener.current) {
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
          onError: message => {
            if (!alive.current) return;
            // A restart that failed for a passing reason (device briefly busy) tries again within the same bound;
            // a refused permission is never retried automatically.
            if (recoveries.current.length && !/permission/i.test(message)) recoverMic('unavailable');
            else setMicError(message);
          },
          onLost: reason => { if (alive.current) recoverMic(reason); },
        });
        listener.current = created; setMicError('');
        // Half-duplex also when switched on mid-answer: never open onto the app's own speech or a pending question.
        void created.start().then(() => {
          if (!handsFreeRef.current) created.pause();
          else if (busy.current || arbiter.current?.busy) { created.pause(); resumeListening(controller.current); }
        });
      }
    } else if (state.camera === 'stopped' && listener.current) {
      listener.current.stop(); listener.current = undefined; setListen('off');
    }
  }, [state.camera, supported, answer, micAttempt, releaseHeld, sayNotice, micOn, resumeListening, recoverMic]);
  // Safety net: the microphone never stays muted after the app has finished speaking (a resume that raced with a
  // warning, a cancelled question...). Half-duplex is kept: only when nothing is playing, queued or being asked.
  useEffect(() => {
    const l = listener.current, c = controller.current;
    if (!l || l.state !== 'paused' || !c || busy.current || arbiter.current?.busy || !handsFree || !micOn
        || c.state.camera !== 'running' || switchingLanguage) { pausedSince.current = undefined; return; }
    pausedSince.current ??= now;
    if (now - pausedSince.current >= PAUSED_RESUME_MS) { pausedSince.current = undefined; resumeListening(c); }
  }, [now, handsFree, micOn, switchingLanguage, resumeListening]);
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
    if (!l || busy.current || arbiter.current?.busy || switchingLanguage) return; // something is being said: stay muted
    if (!handsFree && ['listening', 'calibrating', 'hearing'].includes(l.state)) l.pause();
    if (handsFree && l.state === 'paused') l.resume();
  }, [handsFree, listen, switchingLanguage]);

  // MediaRecorder fallback for browsers without Web Audio capture.
  useEffect(() => {
    if (manualSend.current && state.voice === 'ready') { manualSend.current = false; void answer(() => controller.current!.ask()); }
  }, [state.voice, answer]);

  // Degraded perception is announced, never silently treated as "no obstacle". Blurred frames from ordinary
  // walking are still analysed for obstacles (backend), so only a view that STAYS poor (backend ``limited``:
  // several seconds of darkness or severe blur), a stalled stream or a lost connection is announced.
  const awareness = state.awareness;
  const evidenceStale = !!awareness && now - Date.parse(awareness.at) > STALL_MS;
  const unavailable = awareness?.status === 'unavailable' && !['dark', 'blur', 'motion_blur', 'close_surface'].includes(awareness.reason ?? '')
    ? awareness.reason ?? 'unknown' : undefined;
  const limitedReason = state.camera !== 'running' ? undefined : state.connection === 'lost' ? 'offline' : !alertsOn ? undefined :
    awareness?.limited ?? unavailable ?? (evidenceStale ? 'stalled' : !awareness && startedAt && now - startedAt > 8000 ? 'stalled' : undefined);
  useEffect(() => {
    const free = !arbiter.current?.busy && !busy.current && listener.current?.state !== 'hearing';
    const speakable = !limitedReason || limitedReason === 'offline' || !!NOTICE_FOR[limitedReason];
    const action = limitedStep(limited.current, limitedReason, now, free && speakable);
    if (!action) return;
    if (action.say === 'connection_lost') {
      // The laptop is unreachable: its voice cannot be used, and warnings cannot arrive. Said once with the device's voice.
      earcon(); navigator.vibrate?.([120, 80, 120]); sayClient('connection_lost');
    } else if (action.say === 'connection_restored') sayClient('connection_restored');
    else if (action.say === 'restored') sayNotice('restored', { alert: true });
    else {
      if (speakAlertsRef.current) earcon();
      sayNotice(NOTICE_FOR[action.reason]!, { alert: true });
    }
  }, [limitedReason, now, sayNotice, sayClient]);

  /** Stops the answer or notice being spoken (warnings are short and are not cut off). */
  const stopSpeaking = () => {
    arbiter.current?.cancel(item => item.kind === 'answer' || item.kind === 'notice');
  };
  /** Microphone ON/OFF. Never touches the camera, controller session or speaker output. */
  const toggleMic = () => setPref({ micOn: !micOnRef.current });
  const tapToAsk = () => {
    const c = controller.current, l = listener.current;
    if (!c || c.state.camera !== 'running' || !micOnRef.current) return;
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
  const keyActions = useRef({ ask: tapToAsk, stop: stopSpeaking, repeat: replay, mic: toggleMic });
  keyActions.current = { ask: tapToAsk, stop: stopSpeaking, repeat: replay, mic: toggleMic };
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (!event.altKey || event.ctrlKey || event.metaKey) return;
      const action = ({ KeyA: 'ask', KeyS: 'stop', KeyR: 'repeat', KeyM: 'mic' } as const)[event.code as 'KeyA' | 'KeyS' | 'KeyR' | 'KeyM'];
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
  const phase: Phase = state.camera === 'starting' ? 'starting' :
    state.camera === 'stopped' ? (state.connection === 'lost' ? 'offline' : /camera/i.test(state.error) ? 'cameraUnavailable' : 'stopped') :
    switchingLanguage ? 'switching' : state.connection === 'lost' ? 'offline' :
    state.speech === 'Speaking warning' ? 'warning' : state.speech === 'Speaking notice' ? 'notice' :
    // A streamed answer's first sentence plays while the request is still open: speaking wins over thinking.
    state.speech === 'Speaking answer' ? 'speaking' : state.voice === 'asking' ? 'thinking' : state.speech==='Preparing local speech'?'preparing':
    state.voice === 'recording' || state.voice === 'permission' ? 'recording' :
    !micOn ? 'micOff' : micError && listen === 'off' ? 'micUnavailable' :
    listen === 'manual' ? 'manual' : listen === 'hearing' ? 'hearing' : listen === 'calibrating' || listen === 'starting' ? 'calibrating' :
    listen === 'listening' ? 'listening' : listen === 'paused' && handsFree ? 'resuming' : 'paused';
  const [title, hint] = (PHASE_EXTRA[language] as Record<string, [string, string]>)[phase] ?? (PHASES[language] as Record<string, [string, string]>)[phase];
  const answerData = state.answer;
  const u = t.ui, a = appStrings(language);
  const micText = !micOn ? MIC_SWITCH[language].off : listen === 'off' ? (micError ? u.unavailable : supported ? u.off : u.tapOnly) :
    listen === 'paused' ? (phase === 'speaking' || phase === 'warning' || phase === 'notice' || phase==='preparing' || phase === 'thinking' || phase === 'resuming' || phase === 'switching' ? u.muted : u.paused) : listen === 'hearing' ? u.hearing : listen === 'manual' ? u.recording : u.listening;
  const recordingManually = listen === 'manual' || state.voice === 'recording';
  const limitedText = limitedReason === 'offline' ? OFFLINE_LIMITED[language] : t.limited[limitedReason as keyof typeof t.limited] ?? limitedReason;
  const awarenessText = state.connection === 'lost' && state.camera === 'running' ? `${u.limited}: ${limitedText}` : !alertsOn ? u.alertsOff : state.camera !== 'running' || !awareness ? u.notWatching :
    limitedReason ? `${u.limited}: ${limitedText}` :
    !facingForward ? u.directionNeeded : awareness.obstacles.length ? `${awareness.obstacles.length} ${u.inView}` : u.watching;
  const lastTimings = answerData && [['Speech', answerData.transcription_seconds], ['View', answerData.retrieval_seconds], ['Answer', answerData.answering_seconds], ['Total', answerData.total_seconds]]
    .filter((row): row is [string, number] => typeof row[1] === 'number');

  // The shell mirrors the live state (header pill, Start/Stop) without a second live region.
  const onSummaryRef = useRef(onSummary); onSummaryRef.current = onSummary;
  const summaryError = state.error || micError;
  useEffect(() => {
    onSummaryRef.current?.({ phase, title, camera: state.camera, connection: state.connection === 'lost' ? 'lost' : 'ok', warning: !!banner, error: summaryError });
  }, [phase, title, state.camera, state.connection, banner, summaryError]);

  const statusList = <ul className="wl-status" aria-label="Status">
    <li className={state.camera === 'running' ? 'on' : ''}><span className="wl-dot" aria-hidden="true"/><span>{t.statusCamera}</span><strong>{state.camera === 'running' ? u.live : state.camera === 'starting' ? u.starting : u.off}</strong></li>
    <li className={listen === 'listening' || listen === 'hearing' ? 'on' : micError ? 'warn' : ''}><span className="wl-dot" aria-hidden="true"/><span>{t.statusMicrophone}</span><strong>{micText}</strong></li>
    <li className={limitedReason ? 'warn' : alertsOn && awareness ? 'on' : ''}><span className="wl-dot" aria-hidden="true"/><span>{t.statusAwareness}</span><strong>{awarenessText}</strong></li>
    <li className={state.privacy?.status === 'failed' ? 'warn' : state.privacy ? 'on' : ''}><span className="wl-dot" aria-hidden="true"/><span>{t.statusPrivacy}</span>
      <strong>{state.camera !== 'running' || !state.privacy ? t.privacyWaiting : state.privacy.status === 'failed' ? t.privacyFailed : t.privacyOn}</strong></li>
  </ul>;
  const notes = <>
    {limitedReason && <p className="wl-limited" role="status"><strong>{t.limitedTitle}.</strong> {limitedText}
      {limitedReason === 'dark' && (state.quality?.brightness ?? 99) < 3 && <> {t.blackImage}</>}</p>}
    {state.cameraNote && <p className="wl-note" role="status">{state.cameraNote}</p>}
    {isTouch() && state.camera === 'running' && state.wakeLock && state.wakeLock !== 'on' && <p className="wl-note" role="status">{AWAKE_NOTE[language]}</p>}
  </>;
  const alertCard = <section className={`wl-alert-card ${banner ? 'active' : ''}`} aria-labelledby="wl-alert-title">
    <h2 id="wl-alert-title">{banner && <Icon name="warning"/>}{t.alertTitle}</h2>
    {banner ? <p className="wl-warning" role={speakAlerts ? undefined : 'alert'} lang={banner.language} dir="auto">{banner.text}</p>
      : <p className="wl-quiet">{t.noAlert}</p>}
  </section>;
  // Announced to screen readers only when the app voice is off: otherwise sounds and speech already say it.
  const phaseBlock = <div className={`wl-phase wl-phase-${phase}`} role="status" aria-live={speakAnswers ? 'off' : 'polite'}>
    <span className="wl-phase-icon" aria-hidden="true"/>
    <div><strong>{title}</strong><p>{hint}</p></div>
  </div>;
  const soundBlock = state.audioBlocked && state.camera === 'running' ? <p className="wl-error" role="alert">{SOUND_BLOCKED[language][0]}{' '}
    <button className="wl-button wl-primary" onClick={() => { primeAudio(); controller.current?.soundTurnedOn(); }}>{SOUND_BLOCKED[language][1]}</button></p> : null;
  const errorBlock = (state.error || micError) ? <p className="wl-error" role={speakAnswers ? undefined : 'alert'}>{state.error || micError}</p> : soundBlock;
  const micControl = <button className={`wl-button wl-mic-switch ${micOn ? 'on' : 'off'}`} role="switch" aria-checked={micOn} aria-keyshortcuts="Alt+M"
    onClick={toggleMic}><Icon name={micOn ? 'mic' : 'micOff'}/>{micOn ? MIC_SWITCH[language].on : MIC_SWITCH[language].off}</button>;
  const askControl = <button className={`wl-button wl-primary ${recordingManually ? 'recording' : ''}`} disabled={state.camera !== 'running' || busy.current || switchingLanguage || !micOn}
    ref={askButton} aria-keyshortcuts="Alt+A" onClick={tapToAsk}><Icon name="mic"/>{recordingManually ? u.send : u.tapToAsk}</button>;
  const speechControl = state.speech === 'Speaking answer'
    ? <button className="wl-button" aria-keyshortcuts="Alt+S" onClick={stopSpeaking}><Icon name="stop"/>{u.stopSpeaking}</button>
    : <button className="wl-button" aria-keyshortcuts="Alt+R" disabled={!answerData||busy.current} onClick={replay}><Icon name="repeat"/>{u.speakAgain}</button>;
  const testButton = <button className="wl-button" disabled={state.camera !== 'running'} onClick={testSound}><Icon name="speaker"/>{t.testSound}</button>;
  const recoveryControls = <>
    {state.camera === 'stopped' && <button className="wl-button" onClick={() => void controller.current?.start()}>{u.restartCamera}</button>}
    {micError&&micOn&&state.camera==='running'&&<button className="wl-button" onClick={()=>{controller.current?.cancelQuestion();listener.current?.stop();listener.current=undefined;recoveries.current=[];setMicError('');setMicAttempt(n=>n+1);}}>{u.retryMic}</button>}
  </>;
  const srRegion = <p className="wl-visually-hidden" aria-live="polite">{srMessage}</p>;
  const conversationInner = (legacy: boolean) => <>
    {historicalFrame !== undefined && <div className="wl-note" role="status">
      Next question uses stored frame {historicalFrame}, not your current surroundings.
      <button className="wl-button" onClick={onUseCurrentView}>Use current view</button>
    </div>}
    {errorBlock}
    {legacy && srRegion}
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
      {answerData.memory.alternatives.length > 0 && ` · ${t.memoryOthers}: ${answerData.memory.alternatives.map(m => `“${m.text}” ${new Date(m.seen_at).toLocaleTimeString()}`).join(', ')}`}
    </p>}
    {answerData?.speech_model_note && <p className="wl-note" role="status">
      {SPEECH_MODEL_NOTES[answerData.speech_model_note] ?? 'The Arabic speech model was not used'}; {speechModelLabel(answerData.speech_model ?? '')} transcribed this question, so recognition may be less accurate.
    </p>}
    <div className="wl-actions">{micControl}{askControl}{speechControl}{legacy && testButton}{recoveryControls}</div>
    {legacy && testResult && <p className="wl-note" role="status">{testResult}</p>}
    <p className="wl-muted">{u.shortcuts}</p>
    <p className="wl-safety">{t.safetyShort}</p>
  </>;
  const conversation = (legacy: boolean) => <section className="wl-conversation" aria-labelledby="wl-conv-title">
    {phaseBlock}
    <h2 id="wl-conv-title" className="wl-visually-hidden">{t.conversation}</h2>
    {conversationInner(legacy)}
  </section>;
  const videoElement = <video ref={video} className="wl-raw-video" autoPlay muted playsInline aria-hidden="true"
    onLoadedMetadata={event => { const v = event.currentTarget; if (v.videoWidth && v.videoHeight) setVideoRatio(`${v.videoWidth} / ${v.videoHeight}`); }}
    onResize={event => { const v = event.currentTarget; if (v.videoWidth && v.videoHeight) setVideoRatio(`${v.videoWidth} / ${v.videoHeight}`); }}/>;
  const cameraCard = (legacy: boolean) => <section className={`wl-camera ${showCamera ? '' : 'wl-camera-hidden'}`} aria-label={t.cameraView}>
    <div className="wl-camera-head"><h2>{t.cameraView}</h2>
      <button className="wl-link" aria-expanded={showCamera} onClick={() => setShowCamera(v => !v)}>{showCamera ? u.hide : u.show}</button></div>
    {/* The raw camera element is sampled for uploads but never displayed: the visible preview is the
        server's face-redacted copy of the latest frame (privacy.py). */}
    <div className="wl-video" style={!legacy && videoRatio ? { aspectRatio: videoRatio } : undefined}>
      {legacy && videoElement}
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
  </section>;
  const cameraChoice = (state.cameras?.length ?? 0) > 0 && <label>{t.cameraChoice}<select value={state.cameras!.find(cam => cam.label === state.cameraLabel)?.id ?? ''}
    onChange={e => { saveCamera(e.target.value); void controller.current?.switchCamera(e.target.value); }}>
    {state.cameras!.map(cam => <option key={cam.id} value={cam.id}>{cam.label}</option>)}</select></label>;
  const legacySettings = <details className="wl-panel">
    <summary>{t.settings}</summary>
    <div className="wl-toggles">
      <label><input type="checkbox" checked={alertsOn} onChange={e => setPref({ alertsOn: e.target.checked })}/>{u.alertsToggle}</label>
      <label><input type="checkbox" checked={speakAlerts} disabled={!alertsOn} onChange={e => setPref({ speakAlerts: e.target.checked })}/>{u.speakAlertsToggle}</label>
      <label><input type="checkbox" checked={facingForward} onChange={e => setPref({ facingForward: e.target.checked, facingAuto: false })}/>{u.facingToggle}</label>
      <label><input type="checkbox" checked={handsFree} disabled={!supported || listen === 'off' && !!micError} onChange={e => { failures.current = 0; setAutoPaused(false); setPref({ handsFree: e.target.checked }); }}/>{u.handsFreeToggle}</label>
      <label><input type="checkbox" checked={speakAnswers} aria-describedby="wl-voice-hint" onChange={e => setPref({ speakAnswers: e.target.checked, screenReader: false })}/>{u.speakAnswersToggle}</label>
      <p id="wl-voice-hint" className="wl-muted">{u.speakAnswersHint}</p>
      <label><input type="checkbox" checked={cues} onChange={e => setPref({ cues: e.target.checked })}/>{u.cuesToggle}</label>
      {onAutoDetect && <label><input type="checkbox" checked={!!autoDetect} onChange={e => onAutoDetect(e.target.checked)}/>{t.autoDetect}</label>}
      {cameraChoice}
      {onSpeechLanguage && !onAutoDetect && <label>Speech language<select value={speechLanguage??'auto'} disabled={busy.current||languagePending} onChange={e=>onSpeechLanguage(e.target.value==='auto'?undefined:e.target.value as 'en'|'fr'|'ar')}><option value="auto">Automatic</option><option value="en">English</option><option value="fr">Français</option><option value="ar">العربية</option></select></label>}
    </div>
    <p className="wl-muted">{WARNING_POLICY}</p>
  </details>;
  const diagnostics = <details className="wl-panel">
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
      <dt>Why no warning / last decision</dt><dd>{awareness?.hazard ? `${awareness.hazard.why_silent ?? (awareness.hazard.alerts?.length ? `warning #${awareness.hazard.alerts.join(', #')} generated` : '—')}`
        + ` · detected ${awareness.hazard.detected ?? 0} · proximity evidence: ${(awareness.hazard.with_proximity_evidence ?? []).join(', ') || 'none'} · confirmed: ${(awareness.hazard.confirmed_hazards ?? []).join(', ') || 'none'}`
        + (awareness.hazard.expansion ? ` · view expansion ${awareness.hazard.expansion.scale ?? '—'} (peak ${awareness.hazard.expansion.response ?? '—'}${awareness.hazard.expansion.reliable ? '' : ', unreliable'}), spread ${awareness.hazard.expansion.std}${awareness.hazard.expansion.flat ? ' FLAT' : ''}` : '')
        + (awareness.looming?.ttc ? ` · time to contact ${awareness.looming.ttc} s (${awareness.looming.frames} frames)` : '') : '—'} · camera direction {facingForward ? 'forward' : 'unknown'}{p.facingAuto !== false ? ` (automatic: ${state.cameraFacingMode ?? 'not reported'})` : ' (set by you)'}</dd>
      <dt>Obstacle awareness</dt><dd>{awareness ? `${awareness.status}${awareness.reason ? ` (${awareness.reason})` : ''} · ${awareness.obstacles.map(o => `${o.label} ${o.direction}`).join(', ') || 'none confirmed'} · detector ${awareness.detector_ms ?? '—'} ms · facing ${awareness.facing ?? 'unknown'} · frames usable/unusable ${awareness.stats ? `${awareness.stats.usable}/${awareness.stats.unusable}` : '—'}` : '—'}</dd>
      <dt>Phone workload</dt><dd>{(() => { const u = controller.current?.uploaded; const secs = u?.since ? (performance.now() - u.since) / 1000 : 0;
        return `${state.cameraLabel ? `camera ${cameraFps ?? '—'} fps requested ${p.lowPower ? '24 (Low Power)' : isTouch() ? '30' : '24'}` : '—'} · uploads ${u && secs > 1 ? (u.frames / secs).toFixed(1) : '—'}/s · `
          + `${u && secs > 1 ? Math.round(u.bytes / 1024 / secs) : '—'} KB/s (${u?.frames ? Math.round(u.bytes / 1024 / u.frames) : '—'} KB per frame) · preview ${p.lowPower ? 'off (Low Power: server-redacted frames)' : `${previewStats.fps} fps, ${previewStats.loopMs ?? '—'} ms per frame`}`
          + `${(performance as unknown as { memory?: { usedJSHeapSize: number } }).memory ? ` · JS heap ${Math.round((performance as unknown as { memory: { usedJSHeapSize: number } }).memory.usedJSHeapSize / 1048576)} MB` : ''}`; })()}</dd>
      <dt>Camera preview</dt><dd>{previewStats.state === 'live' ? `${previewStats.fps} fps on-device masking (BlazeFace ${previewStats.detectMs} ms, ${previewStats.faces} face(s); ${previewStats.loopMs ?? '—'} ms per frame) + server regions ${previewStats.serverAgeMs} ms old · camera motion ${previewStats.motion ?? 'not measured'}${previewStats.mosaic ? ` · ${previewStats.mosaic} frame(s)/s shown as a privacy mosaic (camera moving faster than the server face check)` : ''}${previewStats.held ? ` · ${previewStats.held} frame(s)/s held` : ''}` : `server-redacted frames only (${previewStats.state})`} · camera {cameraFps ? `${cameraFps} fps` : '—'} · AI analysis {analysisFps.toFixed(1)}/s · dropped {state.dropped}</dd>
      <dt>Preview masks (this frame)</dt><dd>{previewStats.state === 'live' ? `${previewStats.devicePct ?? 0}% of view on-device, ${previewStats.serverPct ?? 0}% from ${previewStats.serverShown ?? 0} server region(s)` +
        ((previewStats.masks ?? []).length ? ' · ' + previewStats.masks!.map(m => `${m.source}${m.score !== null ? ` ${m.score.toFixed(2)}` : ''} at ${m.box.map(v => v.toFixed(2)).join(',')}${m.ageMs ? ` ${m.ageMs} ms old` : ''} (${m.reason})`).join(' · ') : ' · none') : '—'}
        <label className="wl-inline"><input type="checkbox" checked={showMaskSources} onChange={e => setShowMaskSources(e.target.checked)}/> Outline each mask's source on the preview</label></dd>
      <dt>Models (GPU / CPU)</dt><dd>{runtime ? `Qwen ${runtime.qwen_loaded === false ? 'not loaded' : typeof runtime.qwen_gpu_fraction !== 'number' ? 'unknown' : runtime.qwen_gpu_fraction >= 0.99 ? 'fully on GPU' : `${Math.round((1 - runtime.qwen_gpu_fraction) * 100)}% on CPU (slow answers)`} · Whisper ${runtime.whisper?.model ?? 'not loaded'} on ${runtime.whisper?.device ?? '—'}${runtime.whisper?.gpu_allowed === false ? ' (GPU given to Qwen)' : ''}${(runtime.notes ?? []).length ? ' · ' + runtime.notes!.slice(-3).map(n => n.text).join(' · ') : ''}` : '—'}</dd>
      <dt>Power</dt><dd>{runtime?.power ? (runtime.power.on_battery === true ? `on battery (${runtime.power.battery_percent ?? '?'}%): GPU throttled, answers much slower` : runtime.power.on_battery === false ? 'mains power' : 'unknown') : '—'}</dd>
      <dt>Last spoken reply (ms)</dt><dd>{state.voiceTiming ? `end-of-speech wait ${state.voiceTiming.endSilenceMs} · camera upload wait ${state.voiceTiming.waitUploadMs} · request ${state.voiceTiming.requestMs} (server ${state.voiceTiming.serverMs ?? '—'})${state.voiceTiming.firstPhraseMs !== undefined ? ` · first sentence after ${state.voiceTiming.firstPhraseMs}` : ''} · answer to audio ${state.voiceTiming.speechStartMs ?? '—'}${state.voiceTiming.voice ? ` (${state.voiceTiming.voice})` : ''}${state.voiceTiming.warningWaitMs ? `, of which ${state.voiceTiming.warningWaitMs} waiting for a warning` : ''} · perceived wait ${state.voiceTiming.perceivedMs ?? '—'}` : '—'}{answerData ? ` · Whisper ${answerData.speech_device ?? '—'}${answerData.speech_breakdown ? ` (queue ${answerData.speech_breakdown.wait ?? '—'} s, decode ${answerData.speech_breakdown.decode ?? '—'} s${answerData.speech_breakdown.model_loaded_now ? ', model loaded now' : ''})` : ''} · Qwen GPU ${typeof answerData.vision_gpu_fraction === 'number' ? `${Math.round(answerData.vision_gpu_fraction * 100)}%` : '—'}` : ''}</dd>
      <dt>Proposed face masks (latest frame)</dt><dd>{state.privacy?.candidates?.length ? state.privacy.candidates.map(c => `${c.source}${c.score !== null ? ` ${c.score}` : ''} ${c.kept ? 'masked' : 'rejected'}`).join(' · ') : 'none'}</dd>
      <dt>Frame timing (server / round trip)</dt><dd>{state.timings ? `${state.timings.total} ms total · models ${state.timings.models} · privacy ${state.timings.redact_encode} · memory ${state.timings.memory_store} · awareness ${state.timings.awareness}` : '—'}{state.roundTripMs !== undefined ? ` · round trip ${state.roundTripMs} ms` : ''}</dd>
      <dt>Screen awake / tilt sensor</dt><dd>{state.wakeLock ?? '—'} · {(() => { const r = controller.current?.motion.reading(); return r?.pitch !== undefined ? `camera ${r.pitch > 0 ? '+' : ''}${r.pitch}° from level${r.moving !== undefined ? `, phone ${r.moving ? 'moving' : 'still'}` : ''}` : 'no tilt reading (no sensor or permission)'; })()}</dd>
      <dt>Connection</dt><dd>{state.connection === 'lost' ? 'lost: retrying uploads every 2 s (stops after ~20 s)' : state.camera === 'running' ? 'ok' : '—'} · page {location.host}</dd>
      <dt>Camera motion</dt><dd>{awareness?.camera ? `${awareness.camera.steady ? 'steady' : awareness.camera.reliable ? 'moving' : `unknown (${awareness.camera.reason ?? '—'})`}${typeof awareness.camera.shift === 'number' ? ` · shift ${(awareness.camera.shift * 100).toFixed(1)}% · scale ${awareness.camera.scale} · rotation ${awareness.camera.rotation_deg}°` : ''}` : '—'} · person check {awareness?.person_check ?? '—'}</dd>
      <dt>Face privacy</dt><dd>{state.privacy ? `${state.privacy.status}${state.privacy.status === 'redacted' ? ` · ${state.privacy.regions ?? 0} region(s) on this frame (${state.privacy.faces ?? 0} face, ${state.privacy.pose_heads ?? 0} head, ${state.privacy.small_person_bands ?? 0} small person) · ${state.privacy.milliseconds ?? '—'} ms` : ''} · session ${state.privacy.redacted_frames ?? 0} redacted / ${state.privacy.refused_frames ?? 0} refused` : '—'}</dd>
      <dt>Latest analysed frame</dt><dd>{awareness ? `${Math.max(0, (now - Date.parse(awareness.at)) / 1000).toFixed(1)} s ago` : '—'}</dd>
      <dt>Frames</dt><dd>{(() => { const k = state.counts; const n = (v?: number) => v ?? 0;
        return `${state.processed} analysed: ${state.processed - n(k?.motion_blur) - n(k?.blur) - n(k?.plain) - n(k?.bright) - n(k?.dark)} clear, `
          + `${n(k?.motion_blur)} motion-blurred, ${n(k?.blur)} blurred, ${n(k?.plain)} plain surface, ${n(k?.bright)} overexposed (all still checked for obstacles), ${n(k?.dark)} dark (not checked)`
          + ` · ${n(k?.skipped)} not saved to memory by design · ${state.stored} saved · ${n(k?.detail)} sent at full detail`
          + ` · lost ${state.dropped}: ${n(k?.busy)} laptop busy, ${n(k?.network)} network (${n(k?.timeout)} timed out), ${n(k?.failed)} analysis failed`
          + ` · ${n(k?.stale)} late (encoding or answer > 3 s) · preview ${previewStats.held ?? 0} frame(s)/s held`; })()}</dd>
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
  </details>;

  if (!slots) return <section className="wl-live" aria-label="Live assistant">
    <div className="wl-main-col">
      {statusList}
      {notes}
      {alertCard}
      {conversation(true)}
    </div>
    <div className="wl-side-col">
      {cameraCard(true)}
      {legacySettings}
      {diagnostics}
    </div>
  </section>;

  // App shell: each part goes where the current screen placed a slot; the camera keeps sampling meanwhile.
  const portal = (target: HTMLElement | null | undefined, node: ReactNode) => target ? createPortal(node, target) : null;
  const orb = phase === 'warning' ? 'warning' : phase === 'speaking' || phase === 'notice' || phase === 'preparing' ? 'speaker'
    : phase === 'thinking' ? 'sparkle' : phase === 'listening' || phase === 'hearing' || phase === 'manual' || phase === 'recording' ? 'mic' : 'eye';
  const hero = <div className={`wl-hero-live wl-tone-${phase}`}>
    <div className="wl-hero-row">
      <span className={`wl-orb wl-orb-${phase}`} aria-hidden="true"><Icon name={orb}/></span>
      <span className="wl-badge"><Icon name="sparkle"/>{a.badge}{state.camera === 'running' && <span className="wl-badge-live">LIVE</span>}</span>
    </div>
    {phaseBlock}
    {errorBlock}
    {notice && <p className="wl-note">{notice}</p>}
    <div className="wl-hero-actions">{micControl}{askControl}{speechControl}{recoveryControls}</div>
  </div>;
  const showAlert = view === 'home' || view === 'voice' || !!banner;
  const liveSettings = <div className="wl-live-settings">
    <div className="wl-toggles">{cameraChoice}</div>
    <div className="wl-actions">{testButton}</div>
    {testResult && <p className="wl-note" role="status">{testResult}</p>}
  </div>;
  return <div className="wl-live-root">
    {/* Sampled for uploads, never displayed; kept rendered (not display:none) so browsers keep decoding frames. */}
    <div className="wl-sampler" aria-hidden="true">{videoElement}</div>
    {srRegion}
    {!slots.hero && !slots.conversation && <div className="wl-visually-hidden">{phaseBlock}</div>}
    {portal(slots.alert, showAlert ? alertCard : null)}
    {portal(slots.hero, hero)}
    {portal(slots.status, <>{statusList}{notes}</>)}
    {portal(slots.conversation, conversation(false))}
    {portal(slots.camera, cameraCard(false))}
    {portal(slots.settings, liveSettings)}
    {portal(slots.diagnostics, diagnostics)}
  </div>;
}

const WARNING_POLICY = 'Quiet by default: seeing an object is not a reason to speak. With “Camera faces where I walk” ticked, it warns about a chair, table, bag, person or similar object only when it is in the middle of your way, standing on the floor (not on a table), and either low in the view (near you) or measured to be getting closer while the camera is steady. A wall or door is announced only when the whole view grows quickly while you move straight ahead (time to contact about 2 s); it never says whether a door is open or closed. Without that setting it only says “something is very close”. It cannot see steps, curbs or drop-offs, cannot measure distance, and no warning does not mean the way is clear.';
