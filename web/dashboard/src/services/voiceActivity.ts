/**
 * Hands-free microphone capture with local energy-based voice activity detection.
 *
 * Everything runs in the browser: no cloud speech service. Utterances become 16 kHz
 * mono WAV blobs for the existing Whisper endpoint. The listener is half-duplex:
 * it pauses itself after each utterance and only resumes when the owner calls
 * resume() (after the answer has been spoken), so TTS cannot trigger a recording.
 */

export interface VadOptions {
  frameMs: number;        // analysis frame length
  calibrationMs: number;  // initial noise-floor measurement, no triggering
  startMs: number;        // voiced time (within a short window) needed to start
  endSilenceMs: number;   // trailing silence that ends an utterance
  pauseMs: number;        // first silence inside a real utterance: the question is probably ending (lets the server start early)
  minSpeechMs: number;    // shorter voiced totals are discarded (clicks, coughs)
  maxUtteranceMs: number; // hard cap; the utterance is submitted when reached
  preRollMs: number;      // audio kept from before speech onset
  minRms: number;         // absolute RMS floor for speech (~-40 dBFS)
  startRatio: number;     // start threshold relative to the noise floor
  continueRatio: number;  // lower hysteresis threshold while speaking
}
export const defaultVad: VadOptions = {
  frameMs: 20, calibrationMs: 600, startMs: 200, endSilenceMs: 800, pauseMs: 240, minSpeechMs: 400,
  maxUtteranceMs: 25000, preRollMs: 400, minRms: 0.01, startRatio: 3, continueRatio: 1.8,
};
export type VadEvent =
  | { type: 'start' }
  | { type: 'pause' }
  | { type: 'end'; samples: Float32Array; speechMs: number; forced: boolean }
  | { type: 'discard'; speechMs: number };

function rms(frame: Float32Array) {
  let sum = 0;
  for (let i = 0; i < frame.length; i++) sum += frame[i] * frame[i];
  return Math.sqrt(sum / Math.max(1, frame.length));
}

/** Pure state machine over audio chunks; independent of Web Audio for testing. */
export class VoiceActivityDetector {
  readonly frameSize: number;
  noiseFloor = 0;
  level = 0;
  private pending: number[] = [];
  private calibration: number[] = [];
  private recent: boolean[] = [];
  private preRoll: Float32Array[] = [];
  private utterance: Float32Array[] = [];
  private speaking = false;
  private voicedMs = 0;
  private silenceMs = 0;
  private pauseSent = false;
  private totalMs = 0;

  constructor(readonly sampleRate: number, readonly options: VadOptions = defaultVad) {
    this.frameSize = Math.max(1, Math.round(sampleRate * options.frameMs / 1000));
  }
  get calibrated() { return this.calibration.length * this.options.frameMs >= this.options.calibrationMs; }
  get inSpeech() { return this.speaking; }
  startThreshold() { return Math.max(this.options.minRms, this.noiseFloor * this.options.startRatio); }
  continueThreshold() { return Math.max(this.options.minRms * 0.7, this.noiseFloor * this.options.continueRatio); }

  /** Drop any partial utterance; keep the learned noise floor. */
  reset() {
    this.pending = []; this.recent = []; this.preRoll = []; this.utterance = [];
    this.speaking = false; this.voicedMs = this.silenceMs = this.totalMs = 0; this.pauseSent = false;
  }

  process(chunk: Float32Array): VadEvent[] {
    const events: VadEvent[] = [];
    for (let i = 0; i < chunk.length; i++) {
      this.pending.push(chunk[i]);
      if (this.pending.length === this.frameSize) {
        const frame = Float32Array.from(this.pending); this.pending = [];
        const event = this.frame(frame);
        if (event) events.push(event);
      }
    }
    return events;
  }

  private frame(frame: Float32Array): VadEvent | undefined {
    const o = this.options, value = rms(frame);
    this.level = value;
    if (!this.calibrated) {
      this.calibration.push(value);
      const sorted = [...this.calibration].sort((a, b) => a - b);
      this.noiseFloor = sorted[Math.floor(sorted.length / 2)];
      return undefined;
    }
    if (!this.speaking) {
      this.preRoll.push(frame);
      while (this.preRoll.length * o.frameMs > o.preRollMs + o.startMs) this.preRoll.shift();
      this.recent.push(value >= this.startThreshold());
      const window = Math.ceil((o.startMs * 1.5) / o.frameMs);
      while (this.recent.length > window) this.recent.shift();
      if (this.recent.filter(Boolean).length * o.frameMs >= o.startMs) {
        this.speaking = true;
        this.utterance = [...this.preRoll];
        this.voicedMs = this.recent.filter(Boolean).length * o.frameMs;
        this.totalMs = this.utterance.length * o.frameMs;
        this.silenceMs = 0; this.preRoll = []; this.recent = [];
        return { type: 'start' };
      }
      // Track the noise floor only outside speech: fast down, slow up.
      this.noiseFloor = value < this.noiseFloor ? this.noiseFloor * 0.9 + value * 0.1 : this.noiseFloor * 0.995 + value * 0.005;
      return undefined;
    }
    this.utterance.push(frame); this.totalMs += o.frameMs;
    if (value >= this.continueThreshold()) { this.voicedMs += o.frameMs; this.silenceMs = 0; this.pauseSent = false; }
    else this.silenceMs += o.frameMs;
    // Once per pause inside a real utterance (re-armed when speech resumes); never ends the utterance.
    if (!this.pauseSent && this.silenceMs >= o.pauseMs && this.silenceMs < o.endSilenceMs && this.voicedMs >= o.minSpeechMs) {
      this.pauseSent = true; return { type: 'pause' };
    }
    const forced = this.totalMs >= o.maxUtteranceMs;
    if (this.silenceMs < o.endSilenceMs && !forced) return undefined;
    // Keep ~300 ms of the trailing silence; Whisper does not need the rest.
    const trailing = Math.max(0, Math.floor((this.silenceMs - 300) / o.frameMs));
    const frames = this.utterance.slice(0, this.utterance.length - trailing);
    const speechMs = this.voicedMs;
    this.reset();
    if (speechMs < o.minSpeechMs) return { type: 'discard', speechMs };
    const samples = new Float32Array(frames.reduce((n, f) => n + f.length, 0));
    let offset = 0;
    for (const f of frames) { samples.set(f, offset); offset += f.length; }
    return { type: 'end', samples, speechMs, forced };
  }
}

/** Linear resampling to the target rate (Whisper resamples again; 16 kHz keeps uploads small). */
export function resample(samples: Float32Array, from: number, to: number) {
  if (from === to) return samples;
  const length = Math.max(1, Math.round(samples.length * to / from)), out = new Float32Array(length), step = from / to;
  for (let i = 0; i < length; i++) {
    const position = i * step, index = Math.floor(position), fraction = position - index;
    const a = samples[Math.min(index, samples.length - 1)], b = samples[Math.min(index + 1, samples.length - 1)];
    out[i] = a + (b - a) * fraction;
  }
  return out;
}

/** 16-bit PCM mono WAV. */
export function encodeWav(samples: Float32Array, sampleRate: number) {
  const buffer = new ArrayBuffer(44 + samples.length * 2), view = new DataView(buffer);
  const text = (offset: number, value: string) => { for (let i = 0; i < value.length; i++) view.setUint8(offset + i, value.charCodeAt(i)); };
  text(0, 'RIFF'); view.setUint32(4, 36 + samples.length * 2, true); text(8, 'WAVE'); text(12, 'fmt ');
  view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 1, true);
  view.setUint32(24, sampleRate, true); view.setUint32(28, sampleRate * 2, true);
  view.setUint16(32, 2, true); view.setUint16(34, 16, true); text(36, 'data'); view.setUint32(40, samples.length * 2, true);
  for (let i = 0; i < samples.length; i++) {
    const s = Math.max(-1, Math.min(1, samples[i]));
    view.setInt16(44 + i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true);
  }
  return new Blob([buffer], { type: 'audio/wav' });
}

export type ListenerState = 'off' | 'starting' | 'calibrating' | 'listening' | 'hearing' | 'paused' | 'manual';
export interface ListenerCallbacks {
  onState(state: ListenerState): void;
  onUtterance(audio: Blob, speechMs: number): void;
  onDiscard?(speechMs: number): void;
  /** The user paused inside a question (probably its end): the server may prepare the current view. */
  onPause?(): void;
  onError(message: string): void;
  /** The capture died while it was in use (track ended, audio stalled or stayed muted): the listener has stopped
   *  itself and the owner may start a new one (bounded). Without this callback, onError is used. */
  onLost?(reason: 'ended' | 'stalled' | 'muted'): void;
}
/** Watchdog (2026-11-28 phone report: "the microphone stops and I must record and send by hand"). A suspended or
 *  interrupted AudioContext (iOS audio interruptions, backgrounding) or a muted/ended track left the listener in
 *  "listening" while no audio arrived. */
export const STALL_MS = 3000;
/** No audio at all although the context reports "running" (a dead source): lost after this long. */
export const NO_AUDIO_MS = 10000;
const WATCH_MS = 1000;

const TAP = `class WolTap extends AudioWorkletProcessor{process(inputs){const c=inputs[0]&&inputs[0][0];if(c&&c.length)this.port.postMessage(c.slice(0));return true;}}registerProcessor('wol-tap',WolTap);`;
const TARGET_RATE = 16000;

export class HandsFreeListener {
  state: ListenerState = 'off';
  private stream?: MediaStream;
  private context?: AudioContext;
  private nodes: AudioNode[] = [];
  private vad?: VoiceActivityDetector;
  private manualFrames: Float32Array[] = [];
  private manualSamples=0;
  private generation = 0;
  private lastChunkAt = 0;
  private mutedSince?: number;
  private watch?: ReturnType<typeof setInterval>;

  constructor(private callbacks: ListenerCallbacks, private options: VadOptions = defaultVad) {}

  static supported() {
    return typeof window !== 'undefined' && typeof window.AudioContext === 'function' && !!navigator.mediaDevices?.getUserMedia;
  }
  get level() { return this.vad?.level ?? 0; }
  get threshold() { return this.vad?.startThreshold() ?? 0; }
  get noiseFloor() { return this.vad?.noiseFloor ?? 0; }

  private set(state: ListenerState) { this.state = state; this.callbacks.onState(state); }

  async start() {
    if (this.state !== 'off') return;
    const generation = ++this.generation;
    this.set('starting');
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 }, video: false });
    } catch (error) {
      if (generation === this.generation) { this.set('off'); this.callbacks.onError(error instanceof DOMException && error.name === 'NotAllowedError'
        ? 'Microphone permission denied. Allow it in the browser site settings to use voice.' : 'Microphone unavailable. Check that one is connected and not used by another application.'); }
      return;
    }
    if (generation !== this.generation) { stream.getTracks().forEach(t => t.stop()); return; }
    this.stream = stream;
    stream.getAudioTracks().forEach(track => {
      track.onended = () => { if (generation === this.generation) this.lost('ended'); };
      track.onmute = () => { if (generation === this.generation) this.mutedSince ??= Date.now(); };
      track.onunmute = () => { if (generation === this.generation) this.mutedSince = undefined; };
    });
    try {
      let context: AudioContext, source: MediaStreamAudioSourceNode;
      let requested:AudioContext|undefined;
      try { requested = new AudioContext({ sampleRate: TARGET_RATE }); context=requested;source = context.createMediaStreamSource(stream); }
      catch { void requested?.close().catch(()=>undefined);context = new AudioContext(); source = context.createMediaStreamSource(stream); }
      this.context = context;
      await context.resume().catch(() => undefined);
      const silent = context.createGain(); silent.gain.value = 0; silent.connect(context.destination);
      const receive = (chunk: Float32Array) => { if (generation === this.generation) { this.lastChunkAt = Date.now(); this.receive(chunk); } };
      let tap: AudioNode;
      if (context.audioWorklet) {
        const url = URL.createObjectURL(new Blob([TAP], { type: 'text/javascript' }));
        try { await context.audioWorklet.addModule(url); } finally { URL.revokeObjectURL(url); }
        const node = new AudioWorkletNode(context, 'wol-tap');
        node.port.onmessage = event => receive(event.data as Float32Array);
        tap = node;
      } else {
        const node = context.createScriptProcessor(2048, 1, 1);
        node.onaudioprocess = event => receive(event.inputBuffer.getChannelData(0).slice());
        tap = node;
      }
      source.connect(tap); tap.connect(silent);
      this.nodes = [source, tap, silent];
      if (generation !== this.generation) return;
      this.vad = new VoiceActivityDetector(context.sampleRate, this.options);
      this.lastChunkAt = Date.now();
      this.watch = setInterval(() => { if (generation === this.generation) this.check(); }, WATCH_MS);
      this.set('calibrating');
    } catch {
      if (generation === this.generation) { this.stop(); this.callbacks.onError('Automatic listening is unavailable in this browser. Use Tap to ask.'); }
    }
  }

  /** Keeps a capture that is in use alive: resumes a suspended context, detects stalled or muted audio. */
  check(now = Date.now()) {
    const inUse = this.state === 'calibrating' || this.state === 'listening' || this.state === 'hearing' || this.state === 'manual';
    if (!inUse) { this.lastChunkAt = now; return; }   // paused (half-duplex while the app speaks): nothing to watch
    const context = this.context;
    const halted = !!context && context.state !== undefined && context.state !== 'running';   // suspended / interrupted (iOS)
    if (halted) void context.resume().catch(() => undefined);
    if (this.stream?.getAudioTracks().some(track => track.readyState === 'ended')) { this.lost('ended'); return; }
    if (this.mutedSince !== undefined && now - this.mutedSince > STALL_MS) { this.lost('muted'); return; }
    const silentFor = now - this.lastChunkAt;
    if ((halted && silentFor > STALL_MS) || silentFor > NO_AUDIO_MS) this.lost('stalled');
  }

  private lost(reason: 'ended' | 'stalled' | 'muted') {
    this.stop();
    if (this.callbacks.onLost) this.callbacks.onLost(reason);
    else this.callbacks.onError('Microphone disconnected.');
  }

  private receive(chunk: Float32Array) {
    const vad = this.vad;
    if (!vad) return;
    if (this.state === 'manual') {
      const bounded=chunk.subarray(0,Math.max(0,Math.floor(vad.sampleRate*this.options.maxUtteranceMs/1000)-this.manualSamples));
      this.manualFrames.push(bounded);this.manualSamples+=bounded.length;
      if(this.manualSamples>=vad.sampleRate*this.options.maxUtteranceMs/1000)this.endManual();
      return;
    }
    if (this.state === 'paused' || this.state === 'off' || this.state === 'starting') return;
    for (const event of vad.process(chunk)) {
      if (event.type === 'start') this.set('hearing');
      else if (event.type === 'pause') this.callbacks.onPause?.();
      else if (event.type === 'discard') { this.set('listening'); this.callbacks.onDiscard?.(event.speechMs); }
      else {
        // Half-duplex: stop listening until the owner explicitly resumes.
        this.pause();
        this.callbacks.onUtterance(encodeWav(resample(event.samples, vad.sampleRate, TARGET_RATE), TARGET_RATE), event.speechMs);
        return;
      }
    }
    if (this.state === 'calibrating' && vad.calibrated) this.set('listening');
  }

  pause() { if (this.vad && this.state !== 'off') { this.stream?.getAudioTracks().forEach(track=>{track.enabled=false;});this.vad.reset(); this.manualFrames = [];this.manualSamples=0; this.set('paused'); } }
  resume() { if (this.vad && (this.state === 'paused' || this.state === 'manual')) { this.stream?.getAudioTracks().forEach(track=>{track.enabled=true;});this.vad.reset(); this.manualFrames = [];this.manualSamples=0; this.lastChunkAt = Date.now(); this.set(this.vad.calibrated ? 'listening' : 'calibrating'); } }

  /** Push-to-talk fallback through the same capture graph, regardless of detection. */
  beginManual() { if (this.vad && this.state !== 'off' && this.state !== 'starting') { this.stream?.getAudioTracks().forEach(track=>{track.enabled=true;});this.vad.reset(); this.manualFrames = [];this.manualSamples=0; this.lastChunkAt = Date.now(); this.set('manual'); } }
  endManual(): boolean {
    if (this.state !== 'manual' || !this.vad) return false;
    const frames = this.manualFrames; this.manualFrames = []; this.pause();
    const length = frames.reduce((n, f) => n + f.length, 0);
    if (length < this.vad.sampleRate * 0.3) return false;
    const samples = new Float32Array(length); let offset = 0;
    for (const f of frames) { samples.set(f, offset); offset += f.length; }
    this.callbacks.onUtterance(encodeWav(resample(samples, this.vad.sampleRate, TARGET_RATE), TARGET_RATE), length / this.vad.sampleRate * 1000);
    return true;
  }

  stop() {
    this.generation++;
    clearInterval(this.watch); this.watch = undefined; this.mutedSince = undefined;
    this.nodes.forEach(node => { try { node.disconnect(); } catch { /* already disconnected */ } });
    this.nodes = [];
    this.stream?.getTracks().forEach(track => { track.onended = null; track.onmute = null; track.onunmute = null; track.stop(); });
    this.stream = undefined;
    void this.context?.close().catch(() => undefined);
    this.context = undefined; this.vad = undefined; this.manualFrames = [];
    if (this.state !== 'off') this.set('off');
  }
}
