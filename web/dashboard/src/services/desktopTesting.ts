import { BackendSessionClient, SessionRequestError } from './backendServices';
import { defaultVad } from './voiceActivity';
import { greyThumb, makeThumbContext } from './smoothPreview';
import { MotionSensor } from './deviceMotion';
import { blockedByBrowser, playOnContext, speechAudio } from './audioOutput';

/** Trailing silence the listener waits for before it treats speech as finished (part of the perceived wait). */
const END_SILENCE_MS = defaultVad.endSilenceMs;

const MAX_BYTES = 10 * 1024 * 1024;
/** Upload deadline once the backend has answered a frame (first frame: 120 s while models warm up). 2026-11-23: was
 *  20 s, so one stuck Wi-Fi upload blocked fresh frames for up to 20 s; a frame this late is useless for warnings. */
const UPLOAD_TIMEOUT_MS = 6000;
/** An analysis that comes back later than this after capture describes an old view (counted as stale). */
const STALE_ACK_S = 3;
const NETWORK_RETRY_MS = 2000;
const NETWORK_ATTEMPTS = 8;
export interface Perception { objects: {label:string;confidence:number}[]; ocr_text: string; detector?: string | null }
export interface DesktopAnswer {
  question_id?: number;
  question: string; answer: string; language: string | null;
  /** Null when a fresh live frame was answered from but not kept in visual memory. */
  frame_id: number | null; sampled_at: string; evidence_mode: 'current' | 'historical';
  evidence_source?: 'live' | 'stored' | 'snapshot' | null; evidence_age_seconds?: number | null;
  perception?: Perception | null;
  transcription_seconds?: number; retrieval_seconds?: number; answering_seconds?: number; total_seconds?: number;
  /** Whisper model that actually transcribed this question, and why the Arabic model was skipped (if it was). */
  speech_model?: string; speech_model_note?: string | null;
  /** 'memory': quoted from a stored sign event; 'memory_not_recorded': no matching sign; 'detector'; 'vlm'. */
  answer_source?: string;
  memory?: MemoryCitation | null;
  /** Thumbnail (base64 JPEG, redacted) of the exact frame given to the model; frame_sequence identifies it. */
  evidence_preview?: string | null; frame_sequence?: number | null;
  /** Where the models ran: Whisper "gpu"/"cpu", its stage split, and Qwen's share in video memory (1 = all). */
  speech_device?: string | null; speech_breakdown?: Record<string, number | string | boolean | null> | null;
  vision_gpu_fraction?: number | null;
}
/** Browser-measured stages of the latest spoken reply (ms). */
export interface VoiceTiming {
  endSilenceMs: number; waitUploadMs: number; requestMs: number; serverMs?: number;
  speechStartMs?: number; perceivedMs?: number; voice?: string;
  /** Part of answer-to-audio spent waiting for an obstacle warning to finish (warnings go first). */
  warningWaitMs?: number;
  /** Streaming: request start -> first released sentence (ms). */
  firstPhraseMs?: number;
}
/** GET /runtime: where Qwen and Whisper run now, and recent automatic placement actions. */
export interface RuntimeInfo {
  qwen_loaded: boolean | null; qwen_gpu_fraction: number | null;
  whisper: { model?: string | null; device?: string | null; gpu_allowed?: boolean };
  notes: { at: number; text: string }[];
  /** Windows power source: on battery the RTX 3060 is throttled and answers are about 10x slower (measured). */
  power?: { on_battery: boolean | null; battery_percent: number | null };
}
/** Sign event cited by a memory answer (backend/integration/events.py). */
export interface MemoryCitation {
  event_id: number; text: string; kind: string; door: string; confidence: number; seen_at: string; ambiguous: boolean;
  alternatives: {event_id: number; text: string; seen_at: string}[]; reasons: string[]; semantic: boolean; events_considered: number;
}
/** Face-privacy report for the latest frame (backend/integration/privacy.py): positions/counts only. */
export interface PrivacyState {
  status: 'redacted' | 'failed'; regions?: number; faces?: number; pose_heads?: number; small_person_bands?: number;
  /** Normalized boxes masked on the server for this frame (feeds the smooth preview's masks). */
  boxes?: number[][];
  /** Diagnostics: every proposed mask, its source/score and whether it was used. */
  candidates?: { source: string; score: number | null; kept: boolean; box: number[] }[];
  /** Per masked region (same order as boxes): detector, score and why it was accepted. */
  masks?: { source: string; score: number | null; reason: string | null }[];
  /** Browser-side only: grey thumbnail of the analysed frame (never sent or stored). */
  thumb?: Uint8Array;
  milliseconds?: number; redacted_frames?: number; refused_frames?: number;
}
/** Backend frame-quality report for the latest sample (see backend/integration/selection.py). */
export interface FrameQuality {
  usable: boolean; issue: 'blur' | 'motion_blur' | 'dark' | 'plain' | 'bright' | null;
  sharpness: number; baseline: number | null; brightness: number; sharpness_floor: number;
}
/** Server-generated obstacle alert for exactly one live frame (backend/integration/awareness.py). */
export interface AwarenessAlert { id: number; label: string; direction: 'left'|'center'|'right'; facing: 'forward'|'unknown'; closer: boolean; text: string; language: string;
  kind?: 'named'|'near_field'|'looming'; priority?: 'high'|'medium'|'low'; reason?: string|null; }
export interface AwarenessCandidate { label: string; confidence: number; position: string; decision: string; box?: number[];
  /** Pose check for detected people; why box growth was not read as "getting closer". */
  verification?: string; growth?: string; kind?: string;
  /** Risk layer: priority, why, and whether it rests on furniture (only 'high' is spoken). */
  risk?: 'high'|'medium'|'low'; risk_reason?: string; on_surface?: boolean; }
export interface CameraMotionState { steady: boolean; reliable: boolean; reason?: string | null; shift?: number; scale?: number; rotation_deg?: number; }
export type PriorityOutcome = 'spoken' | 'no-voice' | 'failed' | 'skipped';
export interface AwarenessState {
  status: 'active'|'unavailable'; reason: string|null; facing?: string;
  obstacles: {label: string; direction: string}[]; alerts: AwarenessAlert[]; detector_ms?: number;
  candidates?: AwarenessCandidate[]; stats?: {usable: number; unusable: number; degraded?: number; alerts: number; person_not_verified?: number};
  /** This frame was blurred but still analysed ('blur' | 'motion_blur'). */
  degraded?: string | null;
  /** The view has STAYED poor (sustained darkness or severe blur over several seconds): the only case announced. */
  limited?: string | null;
  camera?: CameraMotionState | null; person_check?: 'pose' | 'detector_only';
  /** Capture time of the frame this describes; awareness is never older than that frame. */
  at: string;
  /** Per-frame hazard stages (backend awareness._summary): detected -> proximity evidence -> confirmed -> alert. */
  hazard?: { detected?: number; with_proximity_evidence?: string[]; confirmed_hazards?: string[]; alerts?: number[]; why_silent?: string | null;
    stage?: string; why_no_objects?: string;
    expansion?: { scale?: number | null; response?: number | null; std?: number; flat?: boolean; reliable?: boolean } | null };
  looming?: { ttc: number | null; frames: number; inspecting?: boolean };
}
export type AskOutcome = 'answered' | 'not-ready' | 'no-speech' | 'no-evidence' | 'busy' | 'failed' | 'cancelled' | 'session';
/** One sentence of a streamed answer, released by the server after its safety guard (routes.PhraseStream). */
export interface AnswerPhrase { index: number; text: string; language: string; audio?: string }
/** How the final streamed answer must still be spoken: 'none' when its sentences were already delivered. */
export interface StreamedAnswerInfo { complete: boolean; phrases: number; audio?: string; firstPhraseSeconds?: number | null }
export interface DesktopState {
  camera: 'stopped' | 'starting' | 'running';
  voice: 'idle' | 'permission' | 'recording' | 'ready' | 'asking';
  backend: string; processing: string; speech: string; error: string;
  storedAt?: string; answer?: DesktopAnswer; expiresAt?: string;
  /** Capture time of the newest quality-checked live frame (current-view evidence). */
  currentAt?: string; quality?: FrameQuality; lastReason?: string;
  detector?: string; ocrEnabled?: boolean;
  speechVoices?: Record<string,string>; speechVoice?: string;
  /** Natural laptop voice by language (Kokoro: English, French), from the session status. */
  naturalVoices?: Record<string,string>;
  /** The browser refused to play a voice clip until the user taps (iPhone Safari autoplay rule). */
  audioBlocked?: boolean;
  /** How the last voice clip was played (Web Audio, audio element, device voice fallback): real-device diagnostics. */
  speechOutput?: string;
  awareness?: AwarenessState;
  /** Privacy report and server-redacted preview (data URL) of the latest frame; raw video is never shown. */
  privacy?: PrivacyState; preview?: string;
  /** Server time per stage for the latest frame (ms) and the browser-measured round trip. */
  timings?: Record<string, number>; roundTripMs?: number;
  /** Camera actually in use, and the cameras the browser exposes (labels after permission). */
  cameraLabel?: string; cameras?: {id: string; label: string}[]; cameraNote?: string;
  /** What the browser reports for the camera in use: 'environment' = a phone's back camera (looks where the user walks). */
  cameraFacingMode?: string;
  processed: number; stored: number; dropped: number;
  /** Why samples were lost (busy laptop, network, failed analysis, slow encoding) vs skipped for memory BY DESIGN
   *  (duplicate/interval: still analysed for warnings), and frames analysed while blurred. Diagnostics, 2026-11-23. */
  counts?: { busy: number; network: number; failed: number; stale: number; skipped: number; degraded: number; detail: number;
    /** Analysed frames by the laptop's quality verdict (all still checked for obstacles except dark). */
    motion_blur: number; blur: number; plain: number; bright: number; dark: number; timeout: number };
  voiceTiming?: VoiceTiming;
  /** Screen kept awake while Live runs ('on'), or why not. Without it the phone's auto-lock hides the page, which stops
   *  Live and deletes the session and its visual memory (2026-11-23: likely cause of a forgotten bottle label). */
  wakeLock?: 'on' | 'unavailable' | 'refused';
  /** 'lost': frame uploads are failing at the network level (Wi-Fi, laptop asleep); retried for ~20 s. */
  connection?: 'ok' | 'lost';
}
export const initialDesktopState: DesktopState = {
  camera:'stopped', voice:'idle', backend:'Not checked', processing:'Idle', speech:'Idle', error:'',
  processed:0, stored:0, dropped:0, counts:{busy:0,network:0,failed:0,stale:0,skipped:0,degraded:0,detail:0,motion_blur:0,blur:0,plain:0,bright:0,dark:0,timeout:0},
};
function stopTracks(stream?: MediaStream) { stream?.getTracks().forEach(track=>{track.onended=null;track.stop();}); }
function mediaMessage(error: unknown, device: string) {
  if(error instanceof DOMException && error.name==='NotAllowedError') return `${device} permission denied. Allow it in this site's browser settings, then start explicitly.`;
  if(error instanceof DOMException && error.name==='NotFoundError') return `No ${device.toLowerCase()} was found.`;
  return `${device} unavailable. Check permissions and whether another application is using it.`;
}

/** One preview stream, one sampled upload, one question. No media persistence. */
export class DesktopTestingController {
  state: DesktopState = {...initialDesktopState};
  private camera?: MediaStream;
  private microphone?: MediaStream;
  private recorder?: MediaRecorder;
  private audio?: Blob;
  private active?: AbortController;
  private question?: AbortController;
  private sampleTimer?: ReturnType<typeof setTimeout>;
  private expiryTimer?: ReturnType<typeof setTimeout>;
  private recordTimer?: ReturnType<typeof setTimeout>;
  private upload?: Promise<void>;
  private generation = 0;
  private voiceGeneration = 0;
  private speechGeneration = 0;
  private sequence = 0;
  private lastVideoTime = -Infinity;
  private disposed = false;
  private speechRequest?: AbortController;
  private speechAudio?: HTMLAudioElement;
  autoSpeak = true;
  historicalFrame?: number;
  speechLanguage?: 'en'|'fr'|'ar';
  automaticMemory = false;
  refreshHistory?: (signal:AbortSignal)=>Promise<void>;
  private refreshedAt = -Infinity;
  /** Declared camera orientation: 'forward' only when the user says it faces the walking direction. */
  cameraFacing: 'forward'|'unknown' = 'unknown';
  /** Preferred camera (deviceId); falls back to the default and then to any other camera. */
  cameraDeviceId?: string;
  /** Live sampling period; shorter while obstacle alerts are on (lower warning latency). */
  sampleIntervalMs = 1000;
  /** Low Power Mode (phones): 960x540 capture at 24 frames/s and no on-phone preview. Sampling rate unchanged. */
  lowPower = false;
  /** Touch device (phone/tablet): the camera is asked for 30 frames/s, so indoor exposure stays short (less motion
   *  blur while walking; 15 frames/s let iOS expose up to 1/15 s). The preview still shows at most 12. */
  touch = false;
  /** Full-resolution samples still to send because the laptop saw text it could not read yet (detail_wanted). */
  private detailLeft = 0;
  /** Phone tilt/motion (camera elevation, moving): sent with each sample when the browser provides them. */
  readonly motion = new MotionSensor();
  /** Bytes and count of frames sent to the laptop (Diagnostics: phone workload). */
  uploaded = { frames: 0, bytes: 0, since: 0 };
  onAwareness?: (awareness: AwarenessState) => void;
  /**
   * Stream answers sentence by sentence (POST stream=true): ``onPhrase`` receives each sentence as soon
   * as it is generated, so speech starts before a long answer is complete. Off by default (legacy JSON).
   */
  streamAnswers = false;
  onPhrase?: (phrase: AnswerPhrase) => void;
  /** Interface language: the expected answer language when automatic speech-language detection is on. */
  uiLanguage: 'en'|'fr'|'ar' = 'en';
  /** Streaming details of the latest answer (whether its sentences were already delivered). */
  streamed?: StreamedAnswerInfo;
  /** Consecutive 503 frame analyses (e.g. OCR worker died under memory pressure). */
  private analysisFailures = 0;
  /** Consecutive network-level upload failures (phone on Wi-Fi: brief drops must not end Live at once). */
  private networkFailures = 0;
  /** After the first analysed frame, uploads time out sooner so a dropped connection is noticed quickly. */
  private analysedOnce = false;

  constructor(private client: BackendSessionClient, private video: HTMLVideoElement,
              private notify: (state: DesktopState)=>void, private unavailable?: (message:string)=>void) {}
  private update(value: Partial<DesktopState>) {
    this.state = {...this.state,...value};
    if(!this.disposed) this.notify(this.state);
  }
  private count(add: Partial<NonNullable<DesktopState['counts']>>) {
    const counts={...(this.state.counts??initialDesktopState.counts!)};
    for(const [key,value] of Object.entries(add) as [keyof typeof counts,number][])counts[key]+=value??0;
    this.state={...this.state,counts};
  }
  private isActive(generation: number) { return !this.disposed && generation===this.generation && !this.active?.signal.aborted; }
  private fatal(message: string) { this.stop();this.update({backend:message,error:message}); }
  private expire(message: string) {clearTimeout(this.expiryTimer);this.fatal(message);this.unavailable?.(message);}
  private sessionFailure(error: unknown) {
    if(error instanceof SessionRequestError && [401,403].includes(error.status)) {
      this.expire('Session expired or access denied. Leave this session and create or join an authorized session.');return true;
    }
    return false;
  }
  async start() {
    if(this.disposed || this.state.camera!=='stopped') return;
    const generation = ++this.generation;
    const active = new AbortController();this.active=active;
    this.update({...initialDesktopState,camera:'starting',backend:'Checking authorized session'});
    try {
      if(!window.isSecureContext || location.protocol!=='https:' || !navigator.mediaDevices?.getUserMedia) {
        throw new Error('Open the dashboard on its trusted HTTPS backend origin to use camera and microphone.');
      }
      // Chrome may populate native voices asynchronously on the first lookup.
      // Prime the list during startup, well before an answer is ready to speak.
      // Best effort only: missing/limited speech support must never block camera startup.
      try { window.speechSynthesis?.getVoices?.(); } catch { /* speak() reports unavailability */ }
      const status = await this.client.json('',active.signal);
      if(!this.isActive(generation)) return;
      const expires = Date.parse(status.expires_at);
      if(status.protocol!=='1.0' || !Number.isSafeInteger(status.last_sequence) || !Number.isFinite(expires)) throw new Error('Invalid session status.');
      if(expires<=Date.now()) { this.expire('Session expired. Leave and create a new session.');return; }
      this.sequence=status.last_sequence+1;
      this.update({speechVoices:status.speech_voices??{},naturalVoices:status.speech_natural_voices??{}});
      this.prefetchClientNotices(typeof status.language==='string'?status.language:this.uiLanguage);
      this.lastVideoTime=-Infinity;this.detailLeft=0;
      clearTimeout(this.expiryTimer);
      this.expiryTimer=setTimeout(()=>this.expire('Session expired. Leave and create a new session.'),expires-Date.now());
      this.update({backend:`Session authorized; detector ${status.detector}, OCR ${status.ocr_enabled ? 'enabled' : 'disabled'}. AI readiness unknown.`,expiresAt:status.expires_at,
        detector:typeof status.detector==='string'?status.detector:undefined,ocrEnabled:status.ocr_enabled===true});
      const stream=await this.openCamera();
      if(!this.isActive(generation)) {stopTracks(stream);return;}
      this.camera=stream;this.video.srcObject=stream;
      stream.getVideoTracks().forEach(track=>{track.onended=()=>this.fatal('Camera disconnected or permission revoked. Start explicitly after fixing it.');});
      await this.video.play();
      if(!this.isActive(generation)) return;
      this.motion.start();
      void this.keepAwake(generation);
      this.update({camera:'running',processing:'Waiting for video pixels'});
      this.schedule(generation,0);
    } catch(error) {
      if(!this.isActive(generation) || this.sessionFailure(error)) return;
      this.fatal(error instanceof Error ? `Start failed: ${error.message}` : 'Start failed. Check the browser console and backend status.');
    }
  }
  private schedule(generation: number, delay=this.sampleIntervalMs) {
    if(!this.isActive(generation)) return;
    this.sampleTimer=setTimeout(()=>{
      const startedAt=Date.now(),dropped=this.state.dropped;
      const upload=this.sample(generation);this.upload=upload;
      // Pace from the START of this sample (one upload in flight, never a backlog): previously the
      // interval was added after the upload finished, so 500 ms + processing gave ~1.4 frames/s.
      // After a dropped/busy sample the full interval applies, so a busy server is not hammered.
      void upload.finally(()=>{if(this.upload===upload)this.upload=undefined;
        const busy=this.state.dropped>dropped;
        this.schedule(generation,this.state.connection==='lost'?NETWORK_RETRY_MS:busy?this.sampleIntervalMs:Math.max(50,this.sampleIntervalMs-(Date.now()-startedAt)));});
    },delay);
  }
  private async sample(generation: number) {
    try {
      const {videoWidth:width,videoHeight:height}=this.video;
      if(this.video.readyState<2 || !width || !height) {this.update({processing:'Waiting for video pixels'});return;}
      const mediaTime=this.video.currentTime;
      if(this.camera?.getVideoTracks().some(track=>track.muted) || !Number.isFinite(mediaTime) || mediaTime<=this.lastVideoTime) {
        this.update({processing:'Waiting for new webcam pixels; no stale sample uploaded'});return;
      }
      // Live samples: 960 px on the long side (540 short), portrait or landscape. Full 1280x720 only while the
      // laptop asks for detail (text seen but not yet read). 2026-11-23: every portrait frame was sent at 720x1280
      // (3.2x the pixels of the earlier 405x720): more JPEG work on the phone, larger Wi-Fi uploads, longer analysis.
      const detail=this.detailLeft>0;
      const long=detail?1280:960,short=detail?720:540;
      const canvas=document.createElement('canvas'),scale=Math.min(1,long/Math.max(width,height),short/Math.min(width,height));
      canvas.width=Math.max(1,Math.round(width*scale));canvas.height=Math.max(1,Math.round(height*scale));
      const context=canvas.getContext('2d');if(!context)throw new Error('Camera sampling is unavailable.');
      context.drawImage(this.video,0,0,canvas.width,canvas.height);
      // 80x45 grey thumbnail of this exact frame: the preview uses it to follow camera motion.
      this.thumbContext??=makeThumbContext();
      const thumb=this.thumbContext?greyThumb(canvas,this.thumbContext):undefined;
      this.lastVideoTime=mediaTime;
      const sampledAt=Date.now()/1000;
      const jpeg=await new Promise<Blob|null>(resolve=>canvas.toBlob(resolve,'image/jpeg',.8));
      canvas.width=canvas.height=0;
      if(!this.isActive(generation))return;
      if(Date.now()/1000-sampledAt>2) {this.count({stale:1});this.update({processing:'Encoding was slow: dropped stale sample'});return;}
      if(!jpeg || jpeg.type!=='image/jpeg' || !jpeg.size || jpeg.size>MAX_BYTES) throw new Error('Could not create a bounded JPEG. Stop and restart the camera.');
      if(!Number.isSafeInteger(this.sequence))throw new Error('Sequence limit reached. Create a new session.');
      const sequence=this.sequence++,body=new FormData();
      body.append('image',jpeg,'desktop.jpg');body.append('sequence',String(sequence));body.append('sampled_at',String(sampledAt));
      body.append('camera_facing',this.cameraFacing);
      // Tilt of the camera (+ up, - down) and phone movement: a plain view pointing level is a surface in the way.
      const device=this.motion.reading();
      if(device.pitch!==undefined)body.append('camera_pitch',String(Math.max(-90,Math.min(90,device.pitch))));
      if(device.moving!==undefined)body.append('device_moving',device.moving?'1':'0');
      this.update({processing:`Uploading sample ${sequence}`});
      const uploadStarted=performance.now();
      if(!this.uploaded.since)this.uploaded.since=performance.now();
      this.uploaded.frames++;this.uploaded.bytes+=jpeg.size;
      const reply=await this.client.request('/frames',this.active!.signal,{method:'POST',body},this.analysedOnce?UPLOAD_TIMEOUT_MS:120000);
      const ack=await reply.json();
      if(!this.isActive(generation))return;
      if(ack.sequence!==sequence || ack.acknowledgment!=='processed' || typeof ack.stored!=='boolean' ||
         (ack.stored && (!Number.isSafeInteger(ack.id)||!Number.isFinite(Date.parse(ack.sampled_at))))) throw new Error('Invalid processing acknowledgment.');
      // Older backends have no quality report: only stored frames prove usability there.
      this.analysisFailures=0;this.analysedOnce=true;
      if(this.networkFailures||this.state.connection==='lost'){this.networkFailures=0;this.update({connection:'ok'});}
      const ready=typeof ack.current_ready==='boolean' ? ack.current_ready : ack.stored===true;
      const quality=ack.quality && typeof ack.quality==='object' && typeof ack.quality.sharpness==='number' ? ack.quality as FrameQuality : undefined;
      const reason=ack.stored ? 'stored' : String(ack.reason);
      if(detail)this.detailLeft--;
      if(ack.detail_wanted===true && !detail)this.detailLeft=3;
      this.count({skipped:!ack.stored && ['duplicate','interval','unchanged_scene'].includes(reason)?1:0,
        degraded:quality && !quality.usable && quality.issue!=='dark'?1:0,detail:detail?1:0,
        ...(quality?.issue && quality.issue in initialDesktopState.counts! ? {[quality.issue]:1} : {}),
        stale:Date.now()/1000-sampledAt>STALE_ACK_S?1:0});
      this.update({backend:'Backend responded',processed:this.state.processed+1,stored:this.state.stored+(ack.stored?1:0),
        ...(ack.stored ? {storedAt:ack.sampled_at} : {}),
        ...(ready && Number.isFinite(Date.parse(ack.sampled_at)) ? {currentAt:ack.sampled_at} : {}),
        quality,lastReason:reason,
        processing:ack.stored ? `Stored frame ${ack.id}` : ready ? `Current view ready; memory skipped ${reason} sample` : `Sample rejected: ${reason}`});
      const privacy=ack.privacy && typeof ack.privacy==='object' && ['redacted','failed'].includes(ack.privacy.status) ? {...ack.privacy,thumb} as PrivacyState : undefined;
      // Only a server-redacted preview is ever shown; a failed privacy check clears it (no stale image).
      const preview=typeof ack.preview==='string' && ack.preview.length<600000 && /^[A-Za-z0-9+/=]+$/.test(ack.preview.slice(0,64)) ? `data:image/jpeg;base64,${ack.preview}` : undefined;
      const timings=ack.timings_ms && typeof ack.timings_ms==='object' ? ack.timings_ms as Record<string,number> : undefined;
      this.update({privacy,preview,timings,roundTripMs:Math.round(performance.now()-uploadStarted)});
      const awareness=ack.awareness;
      if(awareness && typeof awareness==='object' && ['active','unavailable'].includes(awareness.status) && Array.isArray(awareness.alerts)) {
        const current:AwarenessState={...awareness,at:ack.sampled_at,obstacles:Array.isArray(awareness.obstacles)?awareness.obstacles:[],
          candidates:Array.isArray(awareness.candidates)?awareness.candidates.slice(0,8):[],
          alerts:awareness.alerts.filter((a:AwarenessAlert)=>Number.isSafeInteger(a?.id)&&typeof a.text==='string'&&a.text.length<=200)};
        this.update({awareness:current});this.onAwareness?.(current);
      }
      if(this.refreshHistory && this.state.voice!=='asking' && Date.now()-this.refreshedAt>=5000) {
        this.refreshedAt=Date.now();await this.refreshHistory(this.active!.signal);
      }
    } catch(error) {
      if(!this.isActive(generation) || this.sessionFailure(error))return;
      // One failed analysis (the OCR bridge restarts its worker on the next call) must not end
      // the live session; three in a row is treated as a real backend failure below.
      if(error instanceof SessionRequestError && error.status===503 && ++this.analysisFailures<3) {
        this.count({failed:1});this.update({dropped:this.state.dropped+1,processing:`Backend could not analyse one sample (${this.analysisFailures}/3); continuing with new pixels`});return;
      }
      // Wi-Fi drop, laptop unreachable or upload timeout: keep the camera, retry with new pixels for ~20 s.
      const network=error instanceof TypeError || (error instanceof DOMException && ['TimeoutError','AbortError','NetworkError'].includes(error.name));
      if(network) {
        if(++this.networkFailures<NETWORK_ATTEMPTS){this.count({network:1,timeout:error instanceof DOMException&&error.name!=='NetworkError'?1:0});this.update({connection:'lost',dropped:this.state.dropped+1,processing:'Connection to the laptop lost; retrying with new pixels'});return;}
        this.fatal('Connection to the laptop was lost. Check that the phone and laptop are on the same Wi-Fi and the laptop is awake, then press Start again.');
        this.update({connection:'lost'});return;
      }
      if(error instanceof SessionRequestError && error.status===429 && !/storage limit/i.test(error.detail)) {
        this.count({busy:1});this.update({dropped:this.state.dropped+1,processing:'Backend busy: dropped sample; next sample uses new pixels'});return;
      }
      const message=error instanceof SessionRequestError && error.status===409 ? 'Sequence conflict. Use this session with one sender only; create a new session if capture reset.' :
        error instanceof SessionRequestError && error.status===422 ? 'Sampling time rejected. Synchronize the Windows clock, then start explicitly.' :
        error instanceof SessionRequestError && error.status===429 ? 'Session storage limit reached. Delete this session and create another.' :
        'Frame upload failed or timed out. The server may have processed it. Check the backend, then start explicitly.';
      if(error instanceof SessionRequestError && error.status===429) {this.expire(message);return;}
      this.fatal(message);
    }
  }
  async record() {
    if(this.state.camera!=='running' || !['idle','ready'].includes(this.state.voice))return;
    this.cancelQuestion();const generation=this.generation, voice=++this.voiceGeneration;
    this.update({voice:'permission',error:'',answer:undefined});
    try {
      if(!window.MediaRecorder)throw new Error('Use a browser supporting MediaRecorder, such as current Edge or Chrome.');
      const mime=['audio/webm;codecs=opus','audio/ogg;codecs=opus','audio/mp4'].find(type=>MediaRecorder.isTypeSupported(type));
      if(!mime)throw new Error('This browser has no supported audio recording format.');
      let stream: MediaStream;
      try {stream=await navigator.mediaDevices.getUserMedia({audio:true,video:false});}
      catch(error) {throw new Error(mediaMessage(error,'Microphone'));}
      if(!this.isActive(generation)||voice!==this.voiceGeneration){stopTracks(stream);return;}
      this.microphone=stream;
      const recorder=new MediaRecorder(stream,{mimeType:mime});this.recorder=recorder;
      const chunks:Blob[]=[];let size=0;
      const current=()=>this.isActive(generation)&&voice===this.voiceGeneration;
      recorder.ondataavailable=event=>{
        if(!current())return;
        size+=event.data.size;
        if(size>MAX_BYTES){this.cancelQuestion();this.update({error:'Recording exceeded 10 MiB. Record a shorter question.'});return;}
        if(event.data.size)chunks.push(event.data);
      };
      recorder.onerror=()=>{if(current()){this.cancelQuestion();this.update({error:'Microphone recording failed. Record again.'});}};
      recorder.onstop=()=>{
        if(!current())return;
        clearTimeout(this.recordTimer);stopTracks(stream);this.microphone=undefined;this.recorder=undefined;
        if(!size){this.update({voice:'idle',error:'No audio recorded. Try again.'});return;}
        this.audio=new Blob(chunks,{type:recorder.mimeType||mime});this.update({voice:'ready'});
      };
      stream.getAudioTracks().forEach(track=>{track.onended=()=>{if(current()){this.cancelQuestion();this.update({error:'Microphone disconnected. Recording discarded.'});}};});
      recorder.start(250);this.update({voice:'recording'});
      this.recordTimer=setTimeout(()=>this.stopRecording(),55000);
    } catch(error) {
      if(!this.isActive(generation)||voice!==this.voiceGeneration)return;
      this.cancelQuestion();this.update({error:error instanceof Error ? error.message : 'Microphone unavailable.'});
    }
  }
  stopRecording() {
    if(this.recorder?.state==='recording') {
      clearTimeout(this.recordTimer);this.recorder.stop();
      // Release the device immediately; final data/stop events finish the draft.
      stopTracks(this.microphone);this.microphone=undefined;
    }
  }
  /** Newest capture time usable as current evidence (live quality-checked or stored). */
  currentEvidenceAge() {
    const times=[this.state.currentAt,this.state.storedAt].map(v=>v?Date.parse(v):NaN).filter(Number.isFinite);
    return times.length ? Math.max(0,(Date.now()-Math.max(...times))/1000) : undefined;
  }
  /** Hands-free entry: ask with an utterance captured elsewhere (never retried). */
  async submitAudio(audio: Blob): Promise<AskOutcome> {
    if(this.state.camera!=='running' || !['idle','ready'].includes(this.state.voice) || !audio.size || audio.size>MAX_BYTES) return 'failed';
    this.cancelQuestion(this.autoSpeak);this.audio=audio;this.utteranceAt=performance.now();this.update({voice:'ready'});
    return this.ask();
  }
  async ask(): Promise<AskOutcome> {
    if(this.state.camera!=='running' || this.state.voice!=='ready' || !this.audio)return 'failed';
    const historicalFrame=this.historicalFrame;
    const age=this.currentEvidenceAge();
    if(!this.automaticMemory && historicalFrame===undefined && (age===undefined || age>3)) {
      this.update({error:'No recently checked camera view. Point the camera at the scene and hold it steady until the view shows Ready, then ask again.'});return 'not-ready';
    }
    const generation=this.generation, voice=this.voiceGeneration, question=new AbortController();this.question=question;
    // With autoSpeak off, playback is sequenced by the caller (LiveAssistant's arbiter): a warning that
    // is playing while the question is sent must finish, not be cut off.
    this.update({voice:'asking',error:'',answer:undefined});if(this.autoSpeak)this.stopSpeech();
    this.soundFrom=this.utteranceAt??performance.now();this.soundAt=undefined;this.phraseAt=undefined;
    try {
      // Sent at once: the server serializes it with any frame being analysed, so waiting here for the
      // in-flight frame upload (as before) only delayed the question. Never queue audio retries.
      const sentAt=performance.now();
      question.signal.throwIfAborted();
      if(!this.isActive(generation)||voice!==this.voiceGeneration)return 'cancelled';
      const body=new FormData(),type=this.audio.type.split(';')[0];
      body.append('audio',this.audio,type==='audio/mp4'?'question.m4a':type==='audio/ogg'?'question.ogg':type==='audio/wav'?'question.wav':'question.webm');
      const mode=historicalFrame===undefined?(this.automaticMemory?'auto':'current'):'historical';
      body.append('mode',mode);
      if(this.speechLanguage)body.append('language_hint',this.speechLanguage);
      if(historicalFrame!==undefined)body.append('frame_id',String(historicalFrame));
      this.streamed=undefined;
      if(this.streamAnswers){
        body.append('stream','true');
        // The natural laptop voice when chosen (Settings) and available; else server Piper audio only when this browser
        // has no local voice for the expected language.
        body.append('speech',this.serverVoice(this.speechLanguage??this.uiLanguage)??(this.localVoice(this.speechLanguage??this.uiLanguage)?'local':'piper'));
      }
      const reply=await this.client.request('/assistant/ask',question.signal,{method:'POST',body},300000);
      const answer=(reply.headers.get('Content-Type')??'').startsWith('application/x-ndjson')
        ? await this.readAnswerStream(reply,()=>this.isActive(generation)&&voice===this.voiceGeneration,sentAt)
        : await reply.json();
      const answeredAt=performance.now(),utteranceAt=this.utteranceAt??sentAt;this.utteranceAt=undefined;
      if(!this.isActive(generation)||voice!==this.voiceGeneration)return 'cancelled';
      // A live current frame may be answered from without being kept in memory (frame_id null).
      const frameOk=Number.isSafeInteger(answer.frame_id) || (answer.frame_id===null && answer.evidence_mode==='current' && answer.evidence_source==='live');
      if(typeof answer.question!=='string'||!answer.question.trim()||typeof answer.answer!=='string'||!answer.answer.trim()||
         (mode==='auto'?!['current','historical'].includes(answer.evidence_mode):answer.evidence_mode!==mode)||!frameOk||!Number.isFinite(Date.parse(answer.sampled_at))||
         (historicalFrame!==undefined && answer.frame_id!==historicalFrame))throw new Error('Invalid answer provenance.');
      this.audio=undefined;
      this.update({voice:'idle',answer:answer as unknown as DesktopAnswer,backend:'Assistant responded',voiceTiming:{endSilenceMs:END_SILENCE_MS,waitUploadMs:Math.round(sentAt-utteranceAt),
        requestMs:Math.round(answeredAt-sentAt),serverMs:typeof answer.total_seconds==='number'?Math.round(answer.total_seconds*1000):undefined,
        ...(this.phraseAt!==undefined?{firstPhraseMs:Math.round(this.phraseAt)}:{})}});
      this.timingFrom=answeredAt;this.applySoundTiming();
      if(this.autoSpeak)void this.speak();
      return 'answered';
    } catch(error) {
      if(!this.isActive(generation)||voice!==this.voiceGeneration)return 'cancelled';
      if(this.sessionFailure(error))return 'session';
      const status=error instanceof SessionRequestError ? error.status : 0;
      const detail=error instanceof SessionRequestError && status===404 && /camera view|camera frame|historical evidence/i.test(error.detail) ? error.detail : '';
      const message=status===404 ? (detail || 'No fresh camera view after transcription. Hold the camera steady on the scene, then ask again.') :
        status===429 ? 'Backend busy. Wait for processing to finish, then explicitly send again.' :
        status===422 ? 'No usable speech was recognized. Record a new question.' :
        'Question failed or timed out. The server may still be working; check its status before explicitly sending again.';
      this.update({voice:'ready',error:message});
      return status===404 ? 'no-evidence' : status===429 ? 'busy' : status===422 ? 'no-speech' : 'failed';
    } finally {if(this.question===question)this.question=undefined;}
  }
  /** Answers in the natural laptop voice (Settings → Natural voice). */
  naturalVoice = true;
  /** Natural audio of the connection notices, fetched while connected (key:language -> WAV); memory only. */
  private naturalNotices = new Map<string, Blob>();
  /** Fetches the natural audio of the phone-only notices for ``language`` (they are said when the laptop is gone). */
  prefetchClientNotices(language: string) {
    if(!this.serverVoice(language)||!this.active)return;
    for(const key of ['connection_lost','connection_restored']) {
      if(this.naturalNotices.has(`${key}:${language}`))continue;
      void this.client.request('/speech',this.active.signal,{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({phrase:key,voice:'natural'})},30000)
        .then(async response=>{if(response.headers.get('Content-Type')==='audio/wav'){const blob=await response.blob();if(blob.size)this.naturalNotices.set(`${key}:${language}`,blob);}})
        .catch(()=>undefined);
    }
  }
  /** Natural audio of a phone-only notice is ready (natural voice chosen). */
  hasNaturalNotice(key: string, language: string) { return this.naturalVoice&&this.naturalNotices.has(`${key}:${language}`); }
  /** Plays a prefetched phone-only notice in the natural voice (works without the laptop). */
  playNaturalNotice(key: string, language: string, label='Speaking notice', text?: string): Promise<PriorityOutcome> {
    const blob=this.naturalNotices.get(`${key}:${language}`);
    if(!blob)return Promise.resolve('no-voice');
    this.stopSpeech();
    const generation=this.speechGeneration;
    const clip=blob.arrayBuffer().then(buffer=>this.playBytes(buffer,generation,label,'Natural voice (laptop: Kokoro)'));
    return text?this.withDeviceVoice(clip,text,language,label,generation):clip;
  }
  /** 'natural' when answers in ``language`` should use the natural laptop voice, else undefined. */
  serverVoice(language?: string): 'natural'|undefined {
    return this.naturalVoice&&language&&this.state.naturalVoices?.[language]?'natural':undefined;
  }
  /** A local (on-device) browser voice for this language, if any. */
  localVoice(language?: string) {
    if(!language)return undefined;
    try {return window.speechSynthesis?.getVoices?.().find(v=>v.localService&&v.lang.split('-')[0]===language);}catch {return undefined;}
  }
  /** NDJSON answer: hands each released sentence to onPhrase at once; returns the final response body. */
  private async readAnswerStream(reply: Response, current: ()=>boolean, sentAt: number): Promise<Record<string,unknown>> {
    const reader=reply.body?.getReader();
    if(!reader)throw new Error('Invalid streamed answer.');
    const decoder=new TextDecoder();let buffer='',received=0;
    for(;;) {
      const {value,done}=await reader.read();
      if(value){received+=value.byteLength;if(received>16*1024*1024)throw new Error('Streamed answer too large.');buffer+=decoder.decode(value,{stream:true});}
      let newline:number;
      while((newline=buffer.indexOf('\n'))>=0) {
        const line=buffer.slice(0,newline).trim();buffer=buffer.slice(newline+1);
        if(!line)continue;
        const event=JSON.parse(line) as {type?:string;text?:string;language?:string;audio?:string;index?:number;response?:Record<string,unknown>;
          complete?:boolean;phrases?:number;first_phrase_seconds?:number|null;status?:number;detail?:string};
        if(!current())return {};
        if(event.type==='phrase'&&typeof event.text==='string'&&event.text.length<=2000) {
          if(this.phraseAt===undefined)this.phraseAt=performance.now()-sentAt;
          const audio=typeof event.audio==='string'&&event.audio.length<12_000_000?event.audio:undefined;
          this.onPhrase?.({index:Number(event.index)||0,text:event.text,language:event.language??this.speechLanguage??this.uiLanguage,audio});
        } else if(event.type==='answer'&&event.response&&typeof event.response==='object') {
          this.streamed={complete:event.complete===true,phrases:Number(event.phrases)||0,
            audio:typeof event.audio==='string'&&event.audio.length<12_000_000?event.audio:undefined,firstPhraseSeconds:event.first_phrase_seconds??null};
          void reader.cancel().catch(()=>undefined);
          return event.response;
        } else if(event.type==='error') {
          throw new SessionRequestError(Number(event.status)||503,typeof event.detail==='string'?event.detail.slice(0,500):'');
        }
      }
      if(done)throw new Error('The streamed answer ended early.');
    }
  }
  /** Request-relative time of the first streamed sentence (ms), for Diagnostics. */
  private phraseAt?: number;
  /** Plays one sentence: server WAV (base64) when given, else a local voice. Resolves when it ends. */
  speakText(text: string, language: string, audio?: string, label='Speaking answer'): Promise<PriorityOutcome> {
    this.stopSpeech();
    const generation=this.speechGeneration;
    if(audio)return this.withDeviceVoice(this.playWav(audio,generation,label),text,language,label,generation);
    return this.speakLocal(text,language,label);
  }
  /** A server clip that never started (blocked, not decodable, stuck): the same words with this device's voice in the
   *  same language, so the user is not left in silence (2026-11-27 iPhone report: English/French Kokoro silent while
   *  Arabic, spoken by the device voice, worked). Never after a clip started: nothing is said twice. */
  private async withDeviceVoice(clip: Promise<PriorityOutcome>, text: string, language: string, label: string, generation: number): Promise<PriorityOutcome> {
    const outcome=await clip;
    if(outcome!=='failed'||generation!==this.speechGeneration||!this.localVoice(language))return outcome;
    this.update({speechOutput:'device voice (fallback)'});
    return this.speakLocal(text,language,label);
  }
  /** This device's own voice (speech synthesis); the caller has already stopped earlier speech. */
  private speakLocal(text: string, language: string, label: string): Promise<PriorityOutcome> {
    const generation=this.speechGeneration;
    const voice=this.localVoice(language),synthesis=window.speechSynthesis;
    if(!voice||!window.SpeechSynthesisUtterance){this.update({speech:'No local voice for this language; the answer is shown on screen.'});return Promise.resolve('no-voice');}
    const utterance=new SpeechSynthesisUtterance(text);utterance.voice=voice;utterance.lang=voice.lang;
    return new Promise<PriorityOutcome>(resolve=>{
      let started=false;
      const guard=setTimeout(()=>{if(generation===this.speechGeneration)synthesis.cancel();done(started?'spoken':'failed');},Math.min(60000,8000+text.length*90));
      const done=(outcome:PriorityOutcome,message?:string)=>{clearTimeout(guard);if(this.finishSpeech===finish)this.finishSpeech=undefined;
        if(message&&generation===this.speechGeneration)this.update({speech:message});resolve(outcome);};
      const finish=()=>done(started?'spoken':'skipped');this.finishSpeech=finish;
      utterance.onstart=()=>{started=true;if(label==='Speaking answer')this.markSpeechStart('local');};
      utterance.onend=()=>done('spoken','Finished speaking');utterance.onerror=()=>done(started?'spoken':'failed','Speech interrupted.');
      try {synthesis.speak(utterance);this.update({speech:label,...(label==='Speaking answer'?{speechVoice:`${voice.name} (${voice.lang}, local)`}:{})});}
      catch {done('failed','Browser blocked speech.');}
    });
  }
  /** Plays server-made speech (base64 WAV, e.g. Piper for French/Arabic) and resolves when it ends. */
  private playWav(base64: string, generation: number, label: string): Promise<PriorityOutcome> {
    let bytes: Uint8Array<ArrayBuffer>;
    try {bytes=Uint8Array.from(atob(base64),c=>c.charCodeAt(0));}catch {return Promise.resolve('failed');}
    if(!bytes.length||bytes.length>8*1024*1024)return Promise.resolve('failed');
    const made=this.serverVoice(this.state.answer?.language?.split('-')[0]??this.speechLanguage??this.uiLanguage)?'Natural voice (laptop: Kokoro)':'Piper (offline CPU)';
    return this.playBytes(bytes.buffer,generation,label,made);
  }
  /** Current Web Audio clip (stopSpeech stops it). */
  private speechClip?: {stop():void};
  /**
   * Plays one server WAV clip. 1) Web Audio, on the context the Start tap resumed: no per-element unlock, no media
   * loading of a blob URL. 2) The shared audio element (audioOutput.ts), accepted only if its time really advances.
   * 'failed' means nothing was heard from this clip (the caller may then use the device voice); 'spoken' once it started.
   */
  private async playBytes(data: ArrayBuffer, generation: number, label: string, voice: string): Promise<PriorityOutcome> {
    const answer=label==='Speaking answer';
    const clip=await playOnContext(data);
    if(generation!==this.speechGeneration){clip?.stop();return 'skipped';}
    if(clip){
      this.speechClip=clip;
      if(answer)this.markSpeechStart('piper');
      this.update({speech:label,speechOutput:'Web Audio',...(this.state.audioBlocked?{audioBlocked:false}:{}),...(answer?{speechVoice:voice}:{})});
      await new Promise<void>(resolve=>{
        const timer=setTimeout(()=>{clip.stop();},Math.max(5000,clip.seconds*1000+5000));
        const done=()=>{clearTimeout(timer);if(this.finishSpeech===finish)this.finishSpeech=undefined;resolve();};
        const finish=()=>{clip.stop();done();};this.finishSpeech=finish;
        void clip.ended.then(done);
      });
      if(this.speechClip===clip)this.speechClip=undefined;
      if(generation===this.speechGeneration)this.update({speech:'Finished speaking'});
      return 'spoken';
    }
    const url=URL.createObjectURL(new Blob([data],{type:'audio/wav'})),audio=speechAudio();audio.src=url;this.speechAudio=audio;
    return new Promise<PriorityOutcome>(resolve=>{
      let played=false;
      const ended=()=>{progress();done('Finished speaking');},failed=()=>done('Local audio playback failed.');
      // Its time must advance soon after play() resolved, or the clip is treated as not heard (stuck, muted route).
      const progress=()=>{if(audio.currentTime>0.05&&!played){played=true;clearTimeout(stuck);
        if(answer)this.markSpeechStart('piper');
        this.update({speech:label,speechOutput:'audio element',...(this.state.audioBlocked?{audioBlocked:false}:{}),...(answer?{speechVoice:voice}:{})});}};
      let stuck:ReturnType<typeof setTimeout>|undefined;
      const done=(message?:string)=>{clearTimeout(timer);clearTimeout(stuck);if(audio.onended===ended){audio.onended=null;audio.onerror=null;audio.ontimeupdate=null;}URL.revokeObjectURL(url);
        if(this.speechAudio===audio)this.speechAudio=undefined;if(this.finishSpeech===finish)this.finishSpeech=undefined;
        if(message&&generation===this.speechGeneration)this.update({speech:message});resolve(played?'spoken':'failed');};
      const finish=()=>done();this.finishSpeech=finish;
      const timer=setTimeout(()=>{if(audio.onended===ended)audio.pause();done('Speech playback timed out.');},60000);
      audio.onended=ended;audio.onerror=failed;audio.ontimeupdate=progress;
      void audio.play().then(()=>{
        if(generation!==this.speechGeneration){audio.pause();done();return;}
        stuck=setTimeout(()=>{if(!played){audio.pause();done('Audio did not start playing.');}},2500);})
        .catch(error=>{if(blockedByBrowser(error))this.update({audioBlocked:true});
          done(blockedByBrowser(error)?'The browser blocked sound. Tap "Turn sound on".':'Local audio playback failed.');});
    });
  }
  /** The user started speaking: let the server wake the speech model/GPU now (no audio is sent). */
  prepareQuestion() {
    if(this.state.camera!=='running' || Date.now()-this.preparedAt<5000) return;
    this.preparedAt=Date.now();
    if(!this.active)return;
    void this.client.request('/prepare',this.active.signal,{method:'POST'},10000).catch(()=>undefined);
  }
  private preparedAt=0;
  /**
   * The user paused inside a question: the server pins the newest checked view and lets Qwen encode it
   * now, while the end-of-speech wait, upload and transcription run. The answer then uses that same
   * frame (if still within the 3 s freshness limit). Measured: a new frame costs ~1.6-2.0 s to encode.
   */
  prefetchView() {
    if(this.state.camera!=='running'||!this.active||Date.now()-this.prefetchedAt<1000)return;
    this.prefetchedAt=Date.now();
    void this.client.request('/prefetch',this.active.signal,{method:'POST'},10000).catch(()=>undefined);
  }
  private prefetchedAt=0;
  private thumbContext?: CanvasRenderingContext2D|null;
  private utteranceAt?: number;
  private timingFrom?: number;
  /** End of the user's utterance (perf time) for the pending question, and the first answer sound. */
  private soundFrom?: number;
  private soundAt?: number;
  private soundVoice?: string;
  /**
   * Audio of the answer started: completes the perceived-wait measurement (end of speech -> sound).
   * With streaming the first sentence can sound before the whole answer has arrived; then
   * speechStartMs (answer received -> sound) is negative.
   */
  private markSpeechStart(voice:string) {
    if(this.soundFrom===undefined||this.soundAt!==undefined)return;
    this.soundAt=performance.now();this.soundVoice=voice;
    this.applySoundTiming();
  }
  private applySoundTiming() {
    const timing=this.state.voiceTiming,from=this.soundFrom,at=this.soundAt,answered=this.timingFrom;
    if(!timing||from===undefined||at===undefined||answered===undefined)return;
    this.soundFrom=undefined;this.timingFrom=undefined;
    this.update({voiceTiming:{...timing,speechStartMs:Math.round(at-answered),voice:this.soundVoice,
      perceivedMs:Math.round(timing.endSilenceMs+(at-from))}});
  }
  /** The answer waited this long for a warning that was being spoken (shown in Diagnostics). */
  noteWarningWait(ms:number) {
    if(this.state.voiceTiming&&ms>=20)this.update({voiceTiming:{...this.state.voiceTiming,warningWaitMs:Math.round(ms)}});
  }
  /** Where Qwen and Whisper run now (no reload is triggered by this check). */
  async runtime(): Promise<RuntimeInfo|undefined> {
    if(!this.active)return undefined;
    try {return await (await this.client.request('/runtime',this.active.signal,{},5000)).json() as RuntimeInfo;}catch {return undefined;}
  }
  stopSpeech() {
    this.speechGeneration++;this.speechRequest?.abort();this.speechRequest=undefined;
    // Shared element (audioOutput.ts): pause only. Clearing src would fire a late 'error' into the next clip.
    if(this.speechAudio){this.speechAudio.pause();this.speechAudio=undefined;}
    this.speechClip?.stop();this.speechClip=undefined;
    this.finishSpeech?.();window.speechSynthesis?.cancel();this.update({speech:'Idle'});
  }
  private finishSpeech?: ()=>void;
  /** The user tapped "Turn sound on" (the tap itself unlocked audio, audioOutput.primeSpeechAudio). */
  soundTurnedOn() { this.update({audioBlocked:false}); }
  /** Speaks the current answer with a local voice; resolves when playback ends or cannot start. */
  speak(): Promise<void> {
    const answer=this.state.answer,synthesis=window.speechSynthesis;
    if(!answer)return Promise.resolve();
    this.stopSpeech();
    const language=answer.language?.split('-')[0];
    if(!language){this.update({speech:'Answer language is unknown. Choose a speech language and ask again.'});return Promise.resolve();}
    // Natural laptop voice: audio already attached to this answer, else made for the stored answer.
    if(this.serverVoice(language)){
      const generation=this.speechGeneration;
      if(this.streamed?.audio)return this.withDeviceVoice(this.playWav(this.streamed.audio,generation,'Speaking answer'),answer.answer,language,'Speaking answer',generation).then(()=>undefined);
      if(Number.isSafeInteger(answer.question_id))return this.withDeviceVoice(this.speakOffline({question_id:answer.question_id,voice:'natural'},generation).then(played=>played?'spoken':'failed'),answer.answer,language,'Speaking answer',generation).then(()=>undefined);
    }
    const voice=synthesis?.getVoices?.().find(v=>v.localService && v.lang.split('-')[0]===language);
    // Piper audio the server already attached to this (streamed-mode) answer: no extra /speech request.
    if(!voice&&this.streamed?.audio)return this.playWav(this.streamed.audio,this.speechGeneration,'Speaking answer').then(()=>undefined);
    if(!voice || !window.SpeechSynthesisUtterance) {
      if(this.state.speechVoices?.[language]&&Number.isSafeInteger(answer.question_id))return this.speakOffline({question_id:answer.question_id},this.speechGeneration).then(()=>undefined);
      this.update({speech:`No local ${language} voice available. Install a matching Windows voice or provision local speech; the answer remains readable.`});return Promise.resolve();
    }
    const utterance=new SpeechSynthesisUtterance(answer.answer),generation=this.speechGeneration;
    utterance.voice=voice;utterance.lang=voice.lang;
    return new Promise<void>(resolve=>{
      // Chrome occasionally drops onend; bound the wait by an estimate of the speech length.
      const guard=setTimeout(()=>{if(generation===this.speechGeneration)synthesis.cancel();done('Speech playback timed out. Press Speak again.');},Math.min(120000,8000+answer.answer.length*90));
      const done=(message?:string)=>{clearTimeout(guard);if(this.finishSpeech===finish)this.finishSpeech=undefined;
        if(message&&generation===this.speechGeneration)this.update({speech:message});resolve();};
      const finish=()=>done();this.finishSpeech=finish;
      utterance.onstart=()=>this.markSpeechStart('local');
      utterance.onend=()=>done('Finished speaking');
      utterance.onerror=()=>done('Speech interrupted. Press Speak answer to retry.');
      try {synthesis.speak(utterance);this.update({speech:'Speaking answer',speechVoice:`${voice.name} (${voice.lang}, local)`});}
      catch {done('Browser blocked speech. Press Speak answer to retry.');}
    });
  }
  /**
   * Opens the chosen camera, else the default, else any other camera. A laptop camera that is
   * switched off by a privacy key/shutter or held by another app fails with NotReadableError
   * (measured on the target laptop) while a USB webcam works: never give up on the first device.
   */
  private async openCamera(): Promise<MediaStream> {
    // 1280x720 (960x540 in Low Power Mode). Phones: 30 frames/s (24 in Low Power Mode) so the exposure of each
    // frame stays short indoors; lowering it to 15 (2026-11-23 build) let iOS lengthen exposure and blur frames
    // while walking. Obstacle sampling stays ~2.5 frames/s and the preview shows at most 12.
    const size={width:{ideal:this.lowPower?960:1280},height:{ideal:this.lowPower?540:720},
      frameRate:{ideal:this.lowPower?24:this.touch?30:24,max:30}};
    // Phones: the rear ("environment") camera looks where the user walks. Laptops ignore this preference.
    const attempt=(deviceId?:string)=>navigator.mediaDevices.getUserMedia({video:deviceId?{...size,deviceId:{exact:deviceId}}:{...size,facingMode:{ideal:'environment'}},audio:false});
    const tried=new Set<string>();let first:unknown;let stream:MediaStream|undefined;let note='';
    for(const id of this.cameraDeviceId?[this.cameraDeviceId,undefined]:[undefined]) {
      try {stream=await attempt(id);break;}
      catch(error) {first??=error;if(id)tried.add(id);if(error instanceof DOMException&&error.name==='NotAllowedError')throw new Error(mediaMessage(error,'Camera'));}
    }
    if(!stream) {
      const devices=(await navigator.mediaDevices.enumerateDevices?.().catch(()=>[])??[]).filter(d=>d.kind==='videoinput'&&!tried.has(d.deviceId));
      for(const device of devices) {
        try {stream=await attempt(device.deviceId);note=`The first camera could not start; using ${device.label||'another camera'} instead.`;break;}catch {/* try the next camera */}
      }
    }
    if(!stream)throw new Error(mediaMessage(first,'Camera'));
    const track=stream.getVideoTracks()[0];
    const cameras=(await navigator.mediaDevices.enumerateDevices?.().catch(()=>[])??[]).filter(d=>d.kind==='videoinput').map(d=>({id:d.deviceId,label:d.label||'Camera'}));
    let facingMode:string|undefined;
    try {facingMode=track?.getSettings?.().facingMode||undefined;}catch {facingMode=undefined;}
    this.update({cameraLabel:track?.label||'Camera',cameras,cameraNote:note||undefined,cameraFacingMode:facingMode});
    return stream;
  }
  private wakeLock?: { release(): Promise<void>; addEventListener?(type: string, listener: () => void): void };
  /** Keeps the screen on while Live runs (Screen Wake Lock API: Safari 16.4+, Chrome). Never blocks Live. */
  private async keepAwake(generation: number) {
    const api = (navigator as unknown as { wakeLock?: { request(type: 'screen'): Promise<NonNullable<DesktopTestingController['wakeLock']>> } }).wakeLock;
    if (!api) { this.update({ wakeLock: 'unavailable' }); return; }
    try {
      const lock = await api.request('screen');
      if (!this.isActive(generation)) { void lock.release().catch(() => undefined); return; }
      this.wakeLock = lock; this.update({ wakeLock: 'on' });
      lock.addEventListener?.('release', () => { if (this.wakeLock === lock) { this.wakeLock = undefined; if (this.isActive(generation)) this.update({ wakeLock: 'refused' }); } });
    } catch { if (this.isActive(generation)) this.update({ wakeLock: 'refused' }); }
  }
  /** Switch to another camera; the session and memory continue. */
  async switchCamera(deviceId: string) {
    this.cameraDeviceId=deviceId||undefined;
    if(this.state.camera==='stopped')return;
    this.stop();await this.start();
  }
  /** Speaks an obstacle alert now, interrupting any answer. Short, local voice or offline Piper. */
  speakAlert(alert: AwarenessAlert): Promise<PriorityOutcome> {
    return this.speakPriority(alert.text, alert.language, {alert_id:alert.id}, 'Speaking warning');
  }
  /** Fixed server-owned phrase (warning-sound test, limited-awareness notice). */
  speakNotice(key: string, text: string, language: string, label='Speaking warning'): Promise<PriorityOutcome> {
    return this.speakPriority(text, language, {phrase:key}, label);
  }
  /** Interrupts any answer. Natural voice chosen (and offered for the language): the laptop's natural audio for this
   *  server text (already being made since the alert was created; the warning tone has played), never the old voice
   *  instead. Otherwise local voice when available, else Piper by server key. Reports what really happened. */
  speakPriority(text: string, language: string, offline: {alert_id?: number; phrase?: string}, label: string): Promise<PriorityOutcome> {
    if(this.state.camera!=='running' && !offline.phrase)return Promise.resolve('skipped');
    this.stopSpeech();
    const synthesis=window.speechSynthesis,generation=this.speechGeneration;
    // Natural voice first; if no sound started (not ready in 6 s, blocked, not decodable), the device voice in the same
    // language says it (the warning tone has already played).
    if(this.serverVoice(language))return this.withDeviceVoice(this.speakOffline({...offline,voice:'natural'},generation,label,6000).then(played=>played?'spoken':'failed'),text,language,label,generation);
    const voice=synthesis?.getVoices?.().find(v=>v.localService && v.lang.split('-')[0]===language);
    if(!voice || !window.SpeechSynthesisUtterance) {
      if(this.state.speechVoices?.[language])return this.speakOffline(offline,generation,label).then(played=>played?'spoken':'failed');
      this.update({speech:'No local voice for this language; the warning is shown on screen.'});return Promise.resolve('no-voice');
    }
    const utterance=new SpeechSynthesisUtterance(text);utterance.voice=voice;utterance.lang=voice.lang;utterance.rate=1.05;
    return new Promise<PriorityOutcome>(resolve=>{
      let started=false;
      const guard=setTimeout(()=>{if(generation===this.speechGeneration)synthesis.cancel();done(started?'spoken':'failed');},10000);
      const done=(outcome:PriorityOutcome,message?:string)=>{clearTimeout(guard);if(this.finishSpeech===finish)this.finishSpeech=undefined;
        if(message&&generation===this.speechGeneration)this.update({speech:message});resolve(outcome);};
      const finish=()=>done(started?'spoken':'skipped');this.finishSpeech=finish;
      utterance.onstart=()=>{started=true;};
      utterance.onend=()=>done('spoken','Finished speaking');utterance.onerror=()=>done(started?'spoken':'failed','Warning speech interrupted.');
      try {synthesis.speak(utterance);this.update({speech:label});}catch {done('failed','Browser blocked speech.');}
    });
  }
  private async speakOffline(body:{question_id?:number;alert_id?:number;phrase?:string;voice?:'natural'|'piper'},generation:number,label='Speaking answer',timeout=120000):Promise<boolean> {
    let played=false;
    const request=new AbortController();this.speechRequest=request;
    const current=()=>generation===this.speechGeneration&&!this.disposed&&!request.signal.aborted;
    this.update({speech:'Preparing local speech'});
    try {
      const response=await this.client.request('/speech',request.signal,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)},timeout);
      if(response.headers.get('Content-Type')!=='audio/wav')throw new Error('Invalid local speech format.');
      const blob=await response.blob();if(!current())return false;
      if(!blob.size||blob.size>8*1024*1024)throw new Error('Invalid local speech size.');
      const voice=`${response.headers.get('X-WOL-Speech-Voice')??'Piper'} (laptop)`;
      if(this.speechRequest===request)this.speechRequest=undefined;   // downloaded: stopSpeech now stops the playback
      played=await this.playBytes(await blob.arrayBuffer(),generation,body.question_id!==undefined?'Speaking answer':label,voice)==='spoken';
    }catch(error){if(current())this.update({speech:error instanceof SessionRequestError?`Local speech failed (HTTP ${error.status}). Check voice provisioning or session expiry.`:'Local speech failed. Check the backend and try Speak again.'});}
    finally{if(this.speechRequest===request)this.speechRequest=undefined;}
    return played;
  }
  /** Abandons the pending question/recording; ``stopSpeech`` false keeps caller-sequenced playback going. */
  cancelQuestion(stopSpeech=true) {
    this.voiceGeneration++;this.question?.abort();this.question=undefined;
    clearTimeout(this.recordTimer);
    const recorder=this.recorder;this.recorder=undefined;
    if(recorder){recorder.ondataavailable=null;recorder.onstop=null;recorder.onerror=null;if(recorder.state!=='inactive')recorder.stop();}
    stopTracks(this.microphone);this.microphone=undefined;this.audio=undefined;
    if(stopSpeech)this.stopSpeech();this.update({voice:'idle'});
  }
  stop() {
    this.generation++;this.active?.abort();this.active=undefined;
    clearTimeout(this.sampleTimer);this.cancelQuestion();
    stopTracks(this.camera);this.camera=undefined;this.video.pause();this.video.srcObject=null;this.motion.stop();
    const lock=this.wakeLock;this.wakeLock=undefined;void lock?.release().catch(()=>undefined);
    this.analysisFailures=0;this.networkFailures=0;this.analysedOnce=false;this.uploaded={frames:0,bytes:0,since:0};
    this.update({awareness:undefined,connection:undefined,wakeLock:undefined});
    this.update({camera:'stopped',processing:'Stopped; no uploads',storedAt:undefined,currentAt:undefined,quality:undefined,answer:undefined,error:'',privacy:undefined,preview:undefined});
  }
  dispose() {this.disposed=true;this.stop();clearTimeout(this.expiryTimer);}
}
