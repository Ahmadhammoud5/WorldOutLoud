/**
 * One audio element for every server-made voice clip (answers, warnings, notices: Kokoro and Piper WAV).
 *
 * iPhone Safari lets a media element start without a tap only after THAT element was started inside a tap.
 * Each clip used to get a new `new Audio()` started after a network fetch, so on a paired iPhone every clip was
 * refused (NotAllowedError) and nothing was heard (2026-11-27 phone test). `primeSpeechAudio()` is called from the
 * Start and Test sound taps: it plays a few milliseconds of silence on this element, which allows it afterwards.
 * Other browsers allow it too; this does not bypass anything the user did not start.
 */
let element: HTMLAudioElement | undefined;
let silence: string | undefined;
/** True once a play() on the shared element succeeded (diagnostics). */
export let speechAudioUnlocked = false;

/** 50 ms of silent 16-bit mono PCM WAV (8 kHz), as a data URI. */
function silentWav(): string {
  if (silence) return silence;
  const samples = 400, bytes = new Uint8Array(44 + samples * 2), view = new DataView(bytes.buffer);
  const text = (offset: number, value: string) => [...value].forEach((c, i) => view.setUint8(offset + i, c.charCodeAt(0)));
  text(0, 'RIFF'); view.setUint32(4, 36 + samples * 2, true); text(8, 'WAVE'); text(12, 'fmt ');
  view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 1, true); view.setUint32(24, 8000, true);
  view.setUint32(28, 16000, true); view.setUint16(32, 2, true); view.setUint16(34, 16, true); text(36, 'data');
  view.setUint32(40, samples * 2, true);
  let binary = ''; bytes.forEach(b => { binary += String.fromCharCode(b); });
  silence = `data:audio/wav;base64,${btoa(binary)}`;
  return silence;
}

/** The shared element (created on first use). */
export function speechAudio(): HTMLAudioElement {
  if (!element || !(element instanceof Audio)) {   // a replaced Audio constructor (tests) gets its own element
    element = new Audio();
    element.preload = 'auto';
    element.setAttribute?.('playsinline', '');
  }
  return element;
}

let context: AudioContext | undefined;
/** The one output AudioContext (warning tone and voice clips); resumed by the Start/Test sound taps. */
export function outputContext(): AudioContext | undefined {
  try {
    if (typeof AudioContext === 'undefined') return undefined;
    if (!context || !(context instanceof AudioContext)) context = new AudioContext();   // replaced constructor: tests
  } catch { /* no Web Audio: the audio element is used */ }
  return context;
}

/**
 * Plays a WAV clip through the output context. Resolves undefined (caller falls back) when the context is not running
 * (never resumed by a tap, or suspended/interrupted by iOS) or the clip cannot be decoded; never throws.
 * 2026-11-27 iPhone report: Kokoro (English/French) clips through an audio element were silent while the device voice
 * (Arabic) was heard; Web Audio needs no per-element unlock and no blob-URL media loading.
 */
export async function playOnContext(data: ArrayBuffer): Promise<{ stop(): void; ended: Promise<void>; seconds: number } | undefined> {
  const ctx = outputContext();
  if (!ctx) return undefined;
  try {
    if (ctx.state !== 'running') await Promise.race([ctx.resume(), new Promise(resolve => setTimeout(resolve, 300))]);
    if (ctx.state !== 'running') return undefined;
    const buffer = await ctx.decodeAudioData(data.slice(0));
    const source = ctx.createBufferSource();
    source.buffer = buffer; source.connect(ctx.destination);
    let finished!: () => void;
    const ended = new Promise<void>(resolve => { finished = resolve; });
    source.onended = () => finished();
    source.start();
    return { stop: () => { try { source.onended = null; source.stop(); } catch { /* already stopped */ } finished(); }, ended, seconds: buffer.duration };
  } catch { return undefined; }
}

/** Call inside a tap (Start, Test sound, "Turn sound on"): unlocks the shared element for later clips. */
export function primeSpeechAudio(): void {
  try { void outputContext()?.resume(); } catch { /* the element below still works */ }
  try {
    const audio = speechAudio();
    if (!audio.paused) return;   // already playing a clip: it is unlocked
    audio.src = silentWav();
    const started = audio.play();
    void started?.then(() => { speechAudioUnlocked = true; if (audio.src === silence) audio.pause(); }, () => undefined);
  } catch { /* no audio support: speech falls back to the text on screen */ }
}

/** True when a failed play() was the browser's autoplay rule (a tap is needed), not a broken clip. */
export function blockedByBrowser(error: unknown): boolean {
  return !!error && typeof error === 'object' && (error as { name?: string }).name === 'NotAllowedError';
}
