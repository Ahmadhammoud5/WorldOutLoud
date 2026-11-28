import { act, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { BackendSessionClient } from '../services/backendServices';
import { LiveAssistant } from '../components/LiveAssistant';
import { DEFAULT_LIVE_PREFS } from '../services/preferences';
import { FakeAudioContext, join, noise, tone } from './audioFixtures';

// Fixture camera, microphone, HTTP, Web Audio and speech: no real devices or AI models.
const id = '12345678-1234-1234-1234-123456789abc', token = 't'.repeat(43);
const json = (value: unknown, status = 200) => new Response(JSON.stringify(value), { status, headers: { 'Content-Type': 'application/json' } });
function deferred<T>() { let resolve!: (value: T) => void; const promise = new Promise<T>(done => { resolve = done; }); return { promise, resolve }; }
const track = () => ({ stop: vi.fn(), onended: null as (() => void) | null, muted: false });
let utterances: { onend: (() => void) | null; text?: string }[] = [];
const awarenessQueue: unknown[] = [];
const frameExtras: Record<string, unknown>[] = [];
const speak = vi.fn((utterance: { onend: (() => void) | null }) => { utterances.push(utterance); });

beforeEach(() => {
  vi.useFakeTimers(); vi.setSystemTime(new Date('2026-11-14T10:00:00Z'));
  utterances = []; readyDone = false; speak.mockClear(); FakeAudioContext.instances = []; awarenessQueue.length = 0; frameExtras.length = 0;
  vi.stubGlobal('isSecureContext', true); vi.stubGlobal('location', new URL('https://localhost:8443/dashboard/'));
  vi.stubGlobal('AudioContext', FakeAudioContext);
  vi.stubGlobal('SpeechSynthesisUtterance', class { constructor(public text: string) {} voice = null; lang = ''; onend = null; onerror = null; });
  vi.stubGlobal('speechSynthesis', { speak, cancel: vi.fn(), getVoices: () => [{ name: 'Local', lang: 'en-US', localService: true }] });
  vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue(undefined);
  vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(() => {});
  vi.spyOn(HTMLMediaElement.prototype, 'readyState', 'get').mockReturnValue(2);
  vi.spyOn(HTMLMediaElement.prototype, 'currentTime', 'get').mockImplementation(() => Date.now() / 1000);
  vi.spyOn(HTMLVideoElement.prototype, 'videoWidth', 'get').mockReturnValue(1280);
  vi.spyOn(HTMLVideoElement.prototype, 'videoHeight', 'get').mockReturnValue(720);
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue({ drawImage: vi.fn() } as unknown as CanvasRenderingContext2D);
  vi.spyOn(HTMLCanvasElement.prototype, 'toBlob').mockImplementation(callback => callback(new Blob(['synthetic pixels'], { type: 'image/jpeg' })));
});
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });

function fixture() {
  const camera = track(), mic = track();
  const media = vi.fn(async (constraints: MediaStreamConstraints) => {
    const t = constraints.audio ? mic : camera;
    return { getTracks: () => [t], getVideoTracks: () => constraints.audio ? [] : [t], getAudioTracks: () => constraints.audio ? [t] : [] } as unknown as MediaStream;
  });
  vi.stubGlobal('navigator', { mediaDevices: { getUserMedia: media } });
  const pendingAnswers: ReturnType<typeof deferred<Response>>[] = [];
  const fetcher = vi.fn(async (path: RequestInfo | URL, options?: RequestInit) => {
    if (String(path).endsWith('/frames')) {
      const body = options!.body as FormData;
      // Live frame usable for current questions but skipped by memory selection.
      return json({ sequence: Number(body.get('sequence')), acknowledgment: 'processed', stored: false, reason: 'duplicate',
        sampled_at: new Date(Number(body.get('sampled_at')) * 1000).toISOString(), current_ready: true,
        quality: { usable: true, issue: null, sharpness: 47.4, baseline: 46, brightness: 140, sharpness_floor: 10 },
        awareness: awarenessQueue.shift() ?? { status: 'active', reason: null, obstacles: [], alerts: [] }, ...(frameExtras.shift() ?? {}) });
    }
    if (String(path).endsWith('/assistant/ask')) { const answer = deferred<Response>(); pendingAnswers.push(answer); return answer.promise; }
    return json({ protocol: '1.0', last_sequence: 0, expires_at: new Date(Date.now() + 900000).toISOString(), detector: 'yolo26n', ocr_enabled: true });
  });
  const asks = () => fetcher.mock.calls.filter(([path]) => String(path).endsWith('/assistant/ask'));
  return { camera, mic, media, fetcher, asks, pendingAnswers, client: new BackendSessionClient(id, token, fetcher) };
}
const phase = () => document.querySelector('.wl-phase strong')?.textContent;
const READY = "I'm listening. Ask me anything.";
let readyDone = false;
/** The app first says it is listening; let that notice finish so the microphone reopens. */
const listenReady = () => act(async () => {
  const notice = utterances.find(u => u.text === READY);
  if (notice && !readyDone) { readyDone = true; notice.onend?.(); }
  await vi.advanceTimersByTimeAsync(600);
});
const settle = () => act(async () => { await vi.advanceTimersByTimeAsync(0); });
const feed = (samples: Float32Array) => act(async () => { FakeAudioContext.instances[0].feed(samples); await vi.advanceTimersByTimeAsync(0); });
const reply = (question: string, answer: string) => json({ question, answer, language: 'en', evidence_mode: 'current', frame_id: null,
  evidence_source: 'live', evidence_age_seconds: 0.8, sampled_at: new Date().toISOString(), perception: null, total_seconds: 2.1 });

it('runs repeated hands-free questions: listen → think → speak → listen, with no feedback or duplicates', async () => {
  const f = fixture();
  const view = render(<LiveAssistant client={f.client}/>);
  await settle(); await settle();
  // Camera first, then microphone with echo cancellation: one permission at a time.
  expect(f.media.mock.calls.map(([c]) => c.audio ? 'mic' : 'camera')).toEqual(['camera', 'mic']);
  expect(screen.getByText('LIVE')).toBeInTheDocument();
  await feed(noise(0.8)); await listenReady();
  expect(phase()).toBe('Listening');
  expect(screen.getByText(/Ready · /)).toBeInTheDocument();

  await feed(tone(0.6));
  expect(phase()).toBe('Hearing you…');
  await feed(noise(1.3));
  expect(f.asks()).toHaveLength(1);
  const form = f.asks()[0][1]!.body as FormData;
  expect((form.get('audio') as File).name).toBe('question.wav');
  expect(form.get('mode')).toBe('auto');
  expect(phase()).toBe('Thinking…');
  await feed(join(tone(1), noise(1.3)));           // talking while it thinks: no second question
  expect(f.asks()).toHaveLength(1);

  await act(async () => { f.pendingAnswers[0].resolve(reply('What is in front of me?', 'A desk with a laptop.')); await vi.advanceTimersByTimeAsync(0); });
  expect(screen.getByText('A desk with a laptop.')).toBeInTheDocument();
  expect(screen.getByText(/Live camera view, 0.8 s old/)).toBeInTheDocument();
  expect(speak.mock.calls.map(([u]) => (u as unknown as { text: string }).text)).toEqual([READY, 'A desk with a laptop.']);
  expect(phase()).toBe('Speaking');
  await feed(join(tone(1.5), noise(1.3)));         // the spoken answer leaking into the mic
  expect(f.asks()).toHaveLength(1);

  await act(async () => { utterances[1].onend?.(); await vi.advanceTimersByTimeAsync(700); });
  expect(phase()).toBe('Listening');
  await feed(join(tone(1), noise(1.3)));
  expect(f.asks()).toHaveLength(2);
  await act(async () => { f.pendingAnswers[1].resolve(reply('And now?', 'A door on the left.')); await vi.advanceTimersByTimeAsync(0); });
  expect(screen.getByText('A door on the left.')).toBeInTheDocument();

  // Stop Live (unmount) releases camera and microphone and cancels playback.
  view.unmount();
  expect(f.camera.stop).toHaveBeenCalled();
  expect(f.mic.stop).toHaveBeenCalled();
  expect(FakeAudioContext.instances[0].closed).toBe(true);
});

it('keeps listening after failed questions: every failure is said, hands-free never switches itself off', async () => {
  // 2026-11-28 phone report: after three failed questions (busy server, blurred view, network) hands-free used to
  // switch itself off and only Record/Send was left.
  const f = fixture();
  render(<LiveAssistant client={f.client}/>);
  await settle(); await settle();
  await feed(noise(0.8)); await listenReady();
  for (let attempt = 1; attempt <= 4; attempt++) {
    await feed(join(tone(1), noise(1.3)));
    expect(f.asks()).toHaveLength(attempt);
    await act(async () => { f.pendingAnswers[attempt - 1].resolve(json({ detail: 'Processing is busy.' }, 429)); await vi.advanceTimersByTimeAsync(0); });
    expect(spoken().at(-1)).toBe("I'm still working on your last question.");
    await act(async () => { utterances.at(-1)?.onend?.(); await vi.advanceTimersByTimeAsync(1300); });
    expect(phase()).toBe('Listening');
  }
  expect(screen.queryByText(/paused after three failed questions/)).toBeNull();
  expect((screen.getByLabelText('Hands-free listening') as HTMLInputElement).checked).toBe(true);
  // The next spoken question goes out by itself, and the manual fallback still exists.
  await feed(join(tone(1), noise(1.3)));
  expect(f.asks()).toHaveLength(5);
  expect(screen.getByRole('button', { name: 'Ask' })).toBeInTheDocument();
});

it('ten consecutive spoken questions in a row, with no manual microphone restart and no duplicates', async () => {
  const f = fixture();
  render(<LiveAssistant client={f.client}/>);
  await settle(); await settle();
  await feed(noise(0.8)); await listenReady();
  for (let turn = 1; turn <= 10; turn++) {
    await feed(join(tone(1), noise(1.3)));
    expect(f.asks()).toHaveLength(turn);
    await act(async () => { f.pendingAnswers[turn - 1].resolve(reply(`Question ${turn}?`, `Answer ${turn}.`)); await vi.advanceTimersByTimeAsync(0); });
    await feed(join(tone(1.5), noise(1.3)));      // its own answer leaking into the microphone: never a question
    expect(f.asks()).toHaveLength(turn);
    await act(async () => { utterances.at(-1)?.onend?.(); await vi.advanceTimersByTimeAsync(700); });
    expect(phase()).toBe('Listening');
  }
  expect(FakeAudioContext.instances.filter(c => !c.closed)).toHaveLength(1);
  expect(f.media.mock.calls.filter(([c]) => c.audio)).toHaveLength(1);    // one microphone stream for the whole session
});

it('restarts the microphone by itself when it is lost, at most three times a minute, then says so', async () => {
  const f = fixture();
  render(<LiveAssistant client={f.client}/>);
  await settle(); await settle();
  await feed(noise(0.8)); await listenReady();
  const micRequests = () => f.media.mock.calls.filter(([c]) => c.audio).length;
  for (let loss = 1; loss <= 3; loss++) {
    await act(async () => { f.mic.onended?.(); await vi.advanceTimersByTimeAsync(5100); });   // track ended (iOS interruption)
    await act(async () => { FakeAudioContext.instances.at(-1)!.feed(noise(0.8)); await vi.advanceTimersByTimeAsync(0); });
    expect(micRequests()).toBe(1 + loss);
    expect(FakeAudioContext.instances.filter(c => !c.closed)).toHaveLength(1);   // never two streams at once
    expect(phase()).toBe('Listening');
    expect(screen.queryByRole('button', { name: 'Retry microphone' })).toBeNull();
    // and it still hears the next question
    await act(async () => { FakeAudioContext.instances.at(-1)!.feed(join(tone(1), noise(1.3))); await vi.advanceTimersByTimeAsync(0); });
    expect(f.asks()).toHaveLength(loss);
    await act(async () => { f.pendingAnswers[loss - 1].resolve(reply('Q?', 'A.')); await vi.advanceTimersByTimeAsync(0); });
    await act(async () => { utterances.at(-1)?.onend?.(); await vi.advanceTimersByTimeAsync(700); });
  }
  // A fourth loss within the same minute: no endless reconnection; spoken and on screen, with a retry button.
  await act(async () => { f.mic.onended?.(); await vi.advanceTimersByTimeAsync(6000); });
  expect(micRequests()).toBe(4);
  expect(screen.getByText(/could not be restarted automatically/)).toBeInTheDocument();
  expect(spoken()).toContain(spoken().find(text => /microphone/i.test(text)));
  fireEvent.click(screen.getByRole('button', { name: 'Retry microphone' }));
  await settle(); await settle();
  expect(micRequests()).toBe(5);
});

it('reopens a microphone left muted after speaking (safety net), keeping half-duplex while anything plays', async () => {
  const f = fixture();
  render(<LiveAssistant client={f.client}/>);
  await settle(); await settle();
  await feed(noise(0.8)); await listenReady();
  await feed(join(tone(1), noise(1.3)));
  expect(phase()).toBe('Thinking…');
  await act(async () => { f.pendingAnswers[0].resolve(reply('Q?', 'A long answer.')); await vi.advanceTimersByTimeAsync(0); });
  await act(async () => { await vi.advanceTimersByTimeAsync(8000); });
  expect(phase()).toBe('Speaking');                 // still speaking: the microphone stays closed
  await act(async () => { utterances.at(-1)?.onend?.(); await vi.advanceTimersByTimeAsync(5000); });
  expect(phase()).toBe('Listening');
});

it('pauses microphone input during explicit answer replay, then resumes listening',async()=>{
  const f=fixture();const view=render(<LiveAssistant client={f.client}/>);
  await settle();await settle();await feed(noise(0.8)); await listenReady();await feed(join(tone(1),noise(1.3)));
  await act(async()=>{f.pendingAnswers[0].resolve(reply('Question','Answer'));await vi.advanceTimersByTimeAsync(0);});
  await act(async()=>{utterances[1].onend?.();await vi.advanceTimersByTimeAsync(700);});
  expect(phase()).toBe('Listening');
  fireEvent.click(screen.getByRole('button',{name:'Speak again'}));
  expect(phase()).toBe('Speaking');
  expect((f.mic as unknown as {enabled:boolean}).enabled).toBe(false);
  await feed(join(tone(1),noise(1.3)));expect(f.asks()).toHaveLength(1);
  await act(async()=>{utterances[2].onend?.();await vi.advanceTimersByTimeAsync(700);});
  expect(phase()).toBe('Listening');expect((f.mic as unknown as {enabled:boolean}).enabled).toBe(true);
  view.unmount();
});

it('has no axe violations in the live answering state with details open', async () => {
  const axe = (await import('axe-core')).default;
  const f = fixture();
  const view = render(<LiveAssistant client={f.client}/>);
  await settle(); await settle();
  await feed(noise(0.8)); await listenReady(); await feed(tone(0.6)); await feed(noise(1.3));
  await act(async () => { f.pendingAnswers[0].resolve(reply('What is in front of me?', 'A desk with a laptop.')); await vi.advanceTimersByTimeAsync(0); });
  view.container.querySelectorAll('details').forEach(d => { d.open = true; });
  vi.useRealTimers();
  const result = await axe.run(view.container, { rules: { 'color-contrast': { enabled: false } } });
  expect(result.violations.map(v => `${v.id}: ${v.nodes.length}`)).toEqual([]);
});

it('shows which Whisper model transcribed the question and an explicit Arabic-model fallback notice', async () => {
  const f = fixture();
  render(<LiveAssistant client={f.client}/>);
  await settle(); await settle();
  await feed(noise(0.8)); await listenReady(); await feed(tone(0.6)); await feed(noise(1.3));
  const arabic = (model: string, note: string | null) => json({ question: 'ماذا يوجد أمامي؟', answer: 'أرى طاولة.', language: 'ar', evidence_mode: 'current',
    frame_id: null, evidence_source: 'live', evidence_age_seconds: 0.5, sampled_at: new Date().toISOString(), perception: null,
    speech_model: model, speech_model_note: note, total_seconds: 2 });
  await act(async () => { f.pendingAnswers[0].resolve(arabic('faster-whisper-small', null)); await vi.advanceTimersByTimeAsync(0); });
  expect(screen.getByText(/Heard by Whisper Small/)).toBeInTheDocument();
  expect(screen.queryByText(/recognition may be less accurate/)).not.toBeInTheDocument();
  // Finish speaking, listen again, ask a second time; this time memory was too low.
  act(() => { utterances.at(-1)?.onend?.(); });
  await act(async () => { await vi.advanceTimersByTimeAsync(1500); });
  await feed(noise(0.8)); await listenReady(); await feed(tone(0.6)); await feed(noise(1.3));
  expect(f.asks()).toHaveLength(2);
  await act(async () => { f.pendingAnswers[1].resolve(arabic('faster-whisper-base', 'arabic_model_skipped_low_memory')); await vi.advanceTimersByTimeAsync(0); });
  expect(screen.getByText(/Heard by Whisper Base/)).toBeInTheDocument();
  expect(screen.getByText(/Not enough free memory to load the Arabic speech model; Whisper Base transcribed this question/)).toBeInTheDocument();
});

const alertAck = (id: number, text: string, extra: Record<string, unknown> = {}) => ({ status: 'active', reason: null, facing: 'unknown',
  obstacles: [{ label: 'chair', direction: 'center' }], detector_ms: 30,
  alerts: [{ id, label: 'chair', direction: 'center', facing: 'unknown', closer: false, text, language: 'en', ...extra }] });
const warning = () => document.querySelector('.wl-warning')?.textContent;
const spoken = () => speak.mock.calls.map(([u]) => (u as unknown as { text: string }).text).filter(text => text !== READY);
const next = () => act(async () => { await vi.advanceTimersByTimeAsync(500); });

it('speaks a confirmed obstacle warning while listening, pausing then resuming the microphone', async () => {
  const f = fixture();
  render(<LiveAssistant client={f.client}/>);
  await settle(); await settle(); await feed(noise(0.8)); await listenReady();
  expect(phase()).toBe('Listening');
  awarenessQueue.push(alertAck(1, 'Chair in the middle of the camera view.'));
  await next();
  expect(warning()).toBe('Chair in the middle of the camera view.');
  expect(screen.queryByRole('alert')).toBeNull();   // the app voice says it; a screen reader would say it twice
  expect(spoken()).toEqual(['Chair in the middle of the camera view.']);
  expect(phase()).toBe('Obstacle warning');
  expect(screen.getByText('Muted while busy')).toBeInTheDocument();   // microphone paused during the warning
  act(() => { utterances.at(-1)?.onend?.(); });
  await act(async () => { await vi.advanceTimersByTimeAsync(500); });
  expect(phase()).toBe('Listening');
  // Camera direction not declared: the status says named warnings need it (later frames never reuse alerts).
  expect(screen.getByText('Only "very close": set camera direction')).toBeInTheDocument();
});

it('an ordinary warning waits for the answer sentence; it is not cut off and the answer stays on screen', async () => {
  const f = fixture();
  render(<LiveAssistant client={f.client}/>);
  await settle(); await settle();
  await feed(noise(0.8)); await listenReady(); await feed(tone(0.6)); await feed(noise(1.3));
  await act(async () => { f.pendingAnswers[0].resolve(reply('What is in front of me?', 'A desk with a laptop and a window behind it.')); await vi.advanceTimersByTimeAsync(0); });
  expect(phase()).toBe('Speaking');
  awarenessQueue.push(alertAck(2, 'I see a person in the middle.'));
  await next();
  expect(warning()).toBe('I see a person in the middle.');        // shown (and toned) at once ...
  expect(spoken().at(-1)).toBe('A desk with a laptop and a window behind it.');   // ... spoken after the sentence
  await act(async () => { utterances.at(-1)?.onend?.(); await vi.advanceTimersByTimeAsync(0); });
  expect(spoken().at(-1)).toBe('I see a person in the middle.');
  expect(phase()).toBe('Obstacle warning');
  expect(screen.getByText('A desk with a laptop and a window behind it.')).toBeInTheDocument();
});

it('an urgent warning interrupts the answer at once, then the interrupted sentence is spoken again', async () => {
  const f = fixture();
  render(<LiveAssistant client={f.client}/>);
  await settle(); await settle();
  await feed(noise(0.8)); await listenReady(); await feed(tone(0.6)); await feed(noise(1.3));
  await act(async () => { f.pendingAnswers[0].resolve(reply('What is in front of me?', 'A desk with a laptop and a window behind it.')); await vi.advanceTimersByTimeAsync(0); });
  awarenessQueue.push(alertAck(3, 'Person getting closer.', { label: 'person', closer: true }));
  await next();
  expect(window.speechSynthesis.cancel).toHaveBeenCalled();
  expect(spoken().slice(-2)).toEqual(['A desk with a laptop and a window behind it.', 'Person getting closer.']);
  expect(phase()).toBe('Obstacle warning');
  await act(async () => { utterances.at(-1)?.onend?.(); await vi.advanceTimersByTimeAsync(0); });
  expect(spoken().at(-1)).toBe('A desk with a laptop and a window behind it.');   // resumed
  await act(async () => { utterances.at(-1)?.onend?.(); await vi.advanceTimersByTimeAsync(600); });
  expect(phase()).toBe('Listening');
});

it('never talks over the user: an ordinary warning during the question is not replayed, the answer comes first', async () => {
  const f = fixture();
  render(<LiveAssistant client={f.client}/>);
  await settle(); await settle(); await feed(noise(0.8)); await listenReady();
  await feed(tone(0.6));
  expect(phase()).toBe('Hearing you…');
  awarenessQueue.push(alertAck(3, 'Chair in the middle of the camera view.'));
  await next();
  expect(warning()).toBe('Chair in the middle of the camera view.');   // shown immediately
  expect(spoken()).toEqual([]);                                          // not spoken into the recording
  await feed(noise(1.3));
  expect(f.asks()).toHaveLength(1);
  expect(spoken()).toEqual([]);                                          // no backlog replayed after the question
  await act(async () => { f.pendingAnswers[0].resolve(reply('Is my path clear?', 'There is a chair in the centre of the camera view. The path appears obstructed.')); await vi.advanceTimersByTimeAsync(0); });
  expect(spoken()).toEqual(['There is a chair in the centre of the camera view. The path appears obstructed.']);
});

it('an urgent warning held during the question is still said once it has been sent', async () => {
  const f = fixture();
  render(<LiveAssistant client={f.client}/>);
  await settle(); await settle(); await feed(noise(0.8)); await listenReady();
  await feed(tone(0.6));
  awarenessQueue.push(alertAck(4, "Careful, you're getting closer to the chair.", { closer: true }));
  await next();
  expect(spoken()).toEqual([]);
  await feed(noise(1.3));
  expect(f.asks()).toHaveLength(1);
  expect(spoken()).toEqual(["Careful, you're getting closer to the chair."]);
});

it('queues warnings instead of dropping them, honours tone-only and alerts-off, and sends the declared camera facing', async () => {
  const f = fixture();
  render(<LiveAssistant client={f.client}/>);
  await settle(); await settle(); await feed(noise(0.8)); await listenReady();
  awarenessQueue.push(alertAck(4, 'Chair in the middle of the camera view.'), alertAck(5, 'Person on the left of the camera view.'));
  await next(); await next();
  expect(spoken()).toEqual(['Chair in the middle of the camera view.']);       // second waits its turn ...
  expect(warning()).toBe('Person on the left of the camera view.');            // ... but is shown at once
  await act(async () => { utterances.at(-1)?.onend?.(); await vi.advanceTimersByTimeAsync(0); });
  expect(spoken()).toEqual(['Chair in the middle of the camera view.', 'Person on the left of the camera view.']);
  await act(async () => { utterances.at(-1)?.onend?.(); await vi.advanceTimersByTimeAsync(600); });
  fireEvent.click(screen.getByLabelText('Speak alerts (off: tone only)'));
  awarenessQueue.push(alertAck(6, 'Dog in the middle of the camera view.'));
  await next();
  expect(warning()).toBe('Dog in the middle of the camera view.');
  expect(spoken()).toHaveLength(2);                                            // tone only: not spoken
  fireEvent.click(screen.getByLabelText('Obstacle alerts'));
  awarenessQueue.push(alertAck(7, 'Bed in the middle of the camera view.'));
  await next();
  expect(warning()).toBeUndefined();
  expect(screen.getByText('Alerts off')).toBeInTheDocument();
  fireEvent.click(screen.getByLabelText('Camera faces where I walk'));
  await act(async () => { await vi.advanceTimersByTimeAsync(1100); });
  const last = f.fetcher.mock.calls.filter(([path]) => String(path).endsWith('/frames')).at(-1)![1]!.body as FormData;
  expect(last.get('camera_facing')).toBe('forward');
});

it('stops warnings with the camera: no banner, no speech, no stale awareness after Stop', async () => {
  const f = fixture();
  const view = render(<LiveAssistant client={f.client}/>);
  await settle(); await settle(); await feed(noise(0.8)); await listenReady();
  awarenessQueue.push(alertAck(8, 'Chair in the middle of the camera view.'));
  await next();
  expect(warning()).toBeTruthy();
  act(() => { utterances.at(-1)?.onend?.(); });
  view.unmount();
  awarenessQueue.push(alertAck(9, 'Person in the middle of the camera view.'));
  await act(async () => { await vi.advanceTimersByTimeAsync(3000); });
  expect(spoken()).toEqual(['Chair in the middle of the camera view.']);
  expect(document.querySelector('.wl-warning')).toBeNull();
});

it('falls back to another camera when the default cannot start (laptop camera disabled or busy)', async () => {
  const f = fixture();
  const camera = track(), mic = track();
  const getUserMedia = vi.fn(async (constraints: MediaStreamConstraints) => {
    if (constraints.audio) return { getTracks: () => [mic], getVideoTracks: () => [], getAudioTracks: () => [mic] } as unknown as MediaStream;
    const video = constraints.video as MediaTrackConstraints;
    if ((video.deviceId as ConstrainDOMStringParameters | undefined)?.exact !== 'usb') throw new DOMException('Could not start video source', 'NotReadableError');
    return { getTracks: () => [camera], getVideoTracks: () => [{ ...camera, label: 'USB webcam' }], getAudioTracks: () => [] } as unknown as MediaStream;
  });
  const enumerateDevices = vi.fn(async () => [{ kind: 'videoinput', deviceId: 'laptop', label: 'Integrated Camera' }, { kind: 'videoinput', deviceId: 'usb', label: 'USB webcam' }]);
  vi.stubGlobal('navigator', { mediaDevices: { getUserMedia, enumerateDevices } });
  render(<LiveAssistant client={f.client}/>);
  await settle(); await settle(); await settle();
  expect(screen.getByText(/The first camera could not start; using USB webcam instead/)).toBeInTheDocument();
  expect(screen.getByText('Live')).toBeInTheDocument();
});

it('speaks both warnings of one frame in order (the second simultaneous alert is never lost)', async () => {
  const f = fixture();
  render(<LiveAssistant client={f.client}/>);
  await settle(); await settle(); await feed(noise(0.8)); await listenReady();
  const both = alertAck(8, 'Careful, a chair is in the center of the camera view.');
  both.alerts.push({ id: 9, label: 'person', direction: 'center', facing: 'unknown', closer: false,
    text: 'Careful, a person is on the left of the camera view.', language: 'en' });
  awarenessQueue.push(both);
  await next();
  expect(spoken()).toEqual(['Careful, a chair is in the center of the camera view.']);
  expect(warning()).toContain('a person is on the left');
  await act(async () => { utterances.at(-1)?.onend?.(); await vi.advanceTimersByTimeAsync(0); });
  expect(spoken()).toEqual(['Careful, a chair is in the center of the camera view.', 'Careful, a person is on the left of the camera view.']);
  void f;
});

it('shows only the server-redacted preview and reports the face-privacy state', async () => {
  const f = fixture();
  const redacted = { privacy: { status: 'redacted', regions: 1, faces: 1, pose_heads: 0, small_person_bands: 0, milliseconds: 21, redacted_frames: 1, refused_frames: 0 },
                     preview: 'AAAAredactedJPEG' };
  frameExtras.push(...Array(20).fill(redacted));
  render(<LiveAssistant client={f.client}/>);
  await settle(); await settle(); await next();
  const video = document.querySelector('video')!;
  expect(video.getAttribute('aria-hidden')).toBe('true');
  expect(video.className).toContain('wl-raw-video');
  const preview = document.querySelector('img.wl-preview') as HTMLImageElement;
  expect(preview.src).toBe('data:image/jpeg;base64,AAAAredactedJPEG');
  expect(screen.getByText('Faces covered')).toBeInTheDocument();
  frameExtras.length = 0;
  frameExtras.push(...Array(20).fill({ privacy: { status: 'failed', stored: false, redacted_frames: 1, refused_frames: 1 }, preview: null }));
  await next(); await next();
  expect(screen.getByText('Check failed: image not kept')).toBeInTheDocument();
  expect(document.querySelector('img.wl-preview')).toBeNull();           // no stale image after a failure
});

const answerBody = (question: string, answer: string) => ({ question, answer, language: 'en', evidence_mode: 'current', frame_id: null,
  evidence_source: 'live', evidence_age_seconds: 0.5, sampled_at: new Date().toISOString(), perception: null, total_seconds: 1.2, question_id: 7 });
async function askOnce(f: ReturnType<typeof fixture>) {
  await settle(); await settle();
  await feed(noise(0.8)); await listenReady(); await feed(tone(0.6)); await feed(noise(1.3));
  expect(f.asks()).toHaveLength(1);
}

it('speaks each streamed sentence as soon as it arrives, and does not repeat the answer at the end', async () => {
  const f = fixture();
  render(<LiveAssistant client={f.client}/>);
  await askOnce(f);
  const form = f.asks()[0][1]!.body as FormData;
  expect([form.get('stream'), form.get('speech')]).toEqual(['true', 'local']);   // local English voice: no server audio
  let push!: (event: unknown) => void, close!: () => void;
  const body = new ReadableStream<Uint8Array>({ start(controller) {
    const encode = new TextEncoder();
    push = event => controller.enqueue(encode.encode(JSON.stringify(event) + '\n')); close = () => controller.close();
  } });
  await act(async () => { f.pendingAnswers[0].resolve(new Response(body, { headers: { 'Content-Type': 'application/x-ndjson' } })); await vi.advanceTimersByTimeAsync(0); });
  await act(async () => { push({ type: 'phrase', index: 0, text: 'I can see a sofa on the right.', language: 'en' }); await vi.advanceTimersByTimeAsync(0); });
  expect(spoken()).toEqual(['I can see a sofa on the right.']);       // before the answer is complete
  expect(phase()).toBe('Speaking');
  await act(async () => { push({ type: 'phrase', index: 1, text: 'A TV is in the middle.', language: 'en' }); await vi.advanceTimersByTimeAsync(0); });
  expect(spoken()).toHaveLength(1);                                   // waits for the first sentence
  await act(async () => { utterances.at(-1)?.onend?.(); await vi.advanceTimersByTimeAsync(0); });
  expect(spoken().at(-1)).toBe('A TV is in the middle.');
  await act(async () => {
    push({ type: 'answer', complete: true, phrases: 2, response: answerBody('Describe what is around me.', 'I can see a sofa on the right. A TV is in the middle.') });
    close(); await vi.advanceTimersByTimeAsync(0);
  });
  expect(screen.getByText('I can see a sofa on the right. A TV is in the middle.')).toBeInTheDocument();
  await act(async () => { utterances.at(-1)?.onend?.(); await vi.advanceTimersByTimeAsync(700); });
  expect(spoken()).toHaveLength(2);                                   // never spoken twice
  expect(phase()).toBe('Listening');
});

it('says out loud why a question could not be answered, not only on screen', async () => {
  const f = fixture();
  render(<LiveAssistant client={f.client}/>);
  await askOnce(f);
  await act(async () => { f.pendingAnswers[0].resolve(json({ detail: 'The current camera view is too dark. Hold the camera steady on the scene with enough light, then ask again.' }, 404)); await vi.advanceTimersByTimeAsync(0); });
  expect(spoken().at(-1)).toBe("It's too dark for me to see right now.");
  expect(screen.getByText(/too dark/)).toBeInTheDocument();
});

it('with the app voice off, the screen reader announces status and answers instead (never both at once)', async () => {
  const f = fixture();
  render(<LiveAssistant client={f.client}/>);
  await settle(); await settle();
  fireEvent.click(screen.getByLabelText('Speak answers aloud'));
  await feed(noise(0.8)); await listenReady();
  expect(speak).not.toHaveBeenCalled();
  expect(document.querySelector('.wl-visually-hidden[aria-live="polite"]')).toHaveTextContent(READY);
  expect(phase()).toBe('Listening');
  expect(document.querySelector('.wl-phase')).toHaveAttribute('aria-live', 'polite');
  await feed(tone(0.6)); await feed(noise(1.3));
  await act(async () => { f.pendingAnswers[0].resolve(reply('What is in front of me?', 'A desk with a laptop.')); await vi.advanceTimersByTimeAsync(700); });
  expect(speak).not.toHaveBeenCalled();
  expect(screen.getByRole('list', { name: 'Conversation' })).toHaveAttribute('aria-live', 'polite');
  expect(screen.getByText('A desk with a laptop.')).toBeInTheDocument();
});

it('moves keyboard focus to Ask when Live starts, and Alt+S / Alt+A work without finding the buttons', async () => {
  const f = fixture();
  render(<LiveAssistant client={f.client}/>);
  await settle(); await settle();
  const ask = screen.getByRole('button', { name: 'Ask' });
  expect(document.activeElement).toBe(ask);
  expect(ask).toHaveAttribute('aria-keyshortcuts', 'Alt+A');
  await feed(noise(0.8));
  expect(spoken()).toEqual([]); expect(speak).toHaveBeenCalledTimes(1);   // the ready notice is playing
  await act(async () => { fireEvent.keyDown(window, { code: 'KeyS', altKey: true }); await vi.advanceTimersByTimeAsync(600); });
  expect(phase()).toBe('Listening');                                        // stopped; microphone open again
  act(() => { fireEvent.keyDown(window, { code: 'KeyA', altKey: true }); });
  expect(phase()).toBe('Recording');
  await feed(tone(1));
  await act(async () => { fireEvent.keyDown(window, { code: 'KeyA', altKey: true }); await vi.advanceTimersByTimeAsync(0); });
  expect(f.asks()).toHaveLength(1);
});

it('drops an ordinary warning that became obsolete while the user was still asking a long question', async () => {
  const f = fixture();
  render(<LiveAssistant client={f.client}/>);
  await settle(); await settle(); await feed(noise(0.8)); await listenReady();
  await feed(tone(0.6));
  awarenessQueue.push(alertAck(11, 'I see a chair in the middle.'));
  await next();
  expect(warning()).toBe('I see a chair in the middle.');   // shown at once
  await act(async () => { await vi.advanceTimersByTimeAsync(6500); });   // the question goes on for a while
  await feed(tone(0.5));
  await feed(noise(1.3));
  expect(f.asks()).toHaveLength(1);
  expect(spoken()).toEqual([]);                              // too old to be useful: not spoken
});

// ---- Microphone ON/OFF switch: the camera keeps streaming; the microphone is released, not merely paused. ----
const micSwitch = () => screen.getByRole('switch', { name: /Microphone/ });
const feedLatest = (samples: Float32Array) => act(async () => { FakeAudioContext.instances.at(-1)!.feed(samples); await vi.advanceTimersByTimeAsync(0); });
const frames = (f: ReturnType<typeof fixture>) => f.fetcher.mock.calls.filter(([path]) => String(path).endsWith('/frames')).length;
const micRequests = (f: ReturnType<typeof fixture>) => f.media.mock.calls.filter(([c]) => c.audio).length;

it('starts camera-only with the microphone off: no microphone permission, frames stream, voice asking is disabled', async () => {
  const f = fixture();
  render(<LiveAssistant client={f.client} prefs={{ ...DEFAULT_LIVE_PREFS, micOn: false }} onPrefs={() => undefined}/>);
  await settle(); await settle();
  expect(f.media.mock.calls.map(([c]) => c.audio ? 'mic' : 'camera')).toEqual(['camera']);
  expect(phase()).toBe('Microphone off');
  expect(micSwitch()).toHaveAttribute('aria-checked', 'false');
  expect(micSwitch()).toHaveTextContent('Microphone off');
  expect(document.querySelector('[aria-keyshortcuts="Alt+A"]')).toBeDisabled();
  const before = frames(f);
  await act(async () => { await vi.advanceTimersByTimeAsync(3000); });
  expect(frames(f)).toBeGreaterThan(before);
  expect(f.asks()).toHaveLength(0);
});

it('switching the microphone off mid-question discards it and releases the device; on again resumes without a new camera', async () => {
  const f = fixture();
  render(<LiveAssistant client={f.client}/>);
  await settle(); await settle();
  await feed(noise(0.8)); await listenReady();
  await feed(tone(0.6));
  expect(phase()).toBe('Hearing you…');
  await act(async () => { fireEvent.click(micSwitch()); await vi.advanceTimersByTimeAsync(0); });
  expect(f.mic.stop).toHaveBeenCalled();
  expect(FakeAudioContext.instances[0].closed).toBe(true);
  expect(phase()).toBe('Microphone off');
  await feed(noise(1.3));                          // the rest of the old utterance: nothing is sent
  expect(f.asks()).toHaveLength(0);
  const before = frames(f);
  await act(async () => { await vi.advanceTimersByTimeAsync(3000); });
  expect(frames(f)).toBeGreaterThan(before);       // camera streaming continues
  expect(f.camera.stop).not.toHaveBeenCalled();

  await act(async () => { fireEvent.click(micSwitch()); await vi.advanceTimersByTimeAsync(0); });
  expect(micSwitch()).toHaveAttribute('aria-checked', 'true');
  expect(f.media.mock.calls.filter(([c]) => !c.audio)).toHaveLength(1);   // same camera stream
  await feedLatest(noise(0.8)); await act(async () => { await vi.advanceTimersByTimeAsync(600); });
  expect(phase()).toBe('Listening');
  await feedLatest(join(tone(1), noise(1.3)));
  expect(f.asks()).toHaveLength(1);
});

it('switching off while thinking lets the sent question finish and speak, but listening never restarts', async () => {
  const f = fixture();
  render(<LiveAssistant client={f.client}/>);
  await settle(); await settle();
  await feed(noise(0.8)); await listenReady();
  await feed(join(tone(1), noise(1.3)));
  expect(f.asks()).toHaveLength(1);
  await act(async () => { fireEvent.click(micSwitch()); await vi.advanceTimersByTimeAsync(0); });
  await act(async () => { f.pendingAnswers[0].resolve(reply('What is here?', 'A chair.')); await vi.advanceTimersByTimeAsync(0); });
  expect(screen.getByText('A chair.')).toBeInTheDocument();
  expect(speak.mock.calls.map(([u]) => (u as unknown as { text: string }).text)).toContain('A chair.');
  await act(async () => { utterances.at(-1)!.onend?.(); await vi.advanceTimersByTimeAsync(1000); });
  expect(phase()).toBe('Microphone off');
  expect(micRequests(f)).toBe(1);
  expect(FakeAudioContext.instances.every(c => c.closed)).toBe(true);
});

it('switching on during a spoken answer does not record the answer; listening resumes after it ends', async () => {
  const f = fixture();
  render(<LiveAssistant client={f.client}/>);
  await settle(); await settle();
  await feed(noise(0.8)); await listenReady();
  await feed(join(tone(1), noise(1.3)));
  await act(async () => { f.pendingAnswers[0].resolve(reply('Q?', 'A table.')); await vi.advanceTimersByTimeAsync(0); });
  expect(phase()).toBe('Speaking');
  await act(async () => { fireEvent.click(micSwitch()); await vi.advanceTimersByTimeAsync(0); });  // off
  await act(async () => { fireEvent.click(micSwitch()); await vi.advanceTimersByTimeAsync(0); });  // on again mid-answer
  await feedLatest(noise(0.8)); await feedLatest(join(tone(1.5), noise(1.3)));  // the answer leaking into the mic
  expect(f.asks()).toHaveLength(1);
  await act(async () => { utterances.at(-1)!.onend?.(); await vi.advanceTimersByTimeAsync(700); });
  await feedLatest(noise(0.8));                     // the new microphone measures background noise first
  expect(phase()).toBe('Listening');
});

it('rapid repeated toggling leaves exactly one open microphone and no duplicate questions', async () => {
  const f = fixture();
  render(<LiveAssistant client={f.client}/>);
  await settle(); await settle();
  for (let i = 0; i < 5; i++) fireEvent.click(micSwitch());   // ends off
  await settle();
  expect(phase()).toBe('Microphone off');
  expect(FakeAudioContext.instances.every(c => c.closed)).toBe(true);
  fireEvent.click(micSwitch()); await settle(); await settle();
  expect(FakeAudioContext.instances.filter(c => !c.closed)).toHaveLength(1);
  await feedLatest(noise(0.8)); await listenReady();
  await feedLatest(join(tone(1), noise(1.3)));
  expect(f.asks()).toHaveLength(1);
});
