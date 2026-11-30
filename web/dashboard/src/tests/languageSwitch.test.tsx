import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { BackendSessionClient } from '../services/backendServices';
import { LiveAssistant } from '../components/LiveAssistant';
import { LocalWorkspace } from '../LocalWorkspace';
import { FakeAudioContext, join, noise, tone } from './audioFixtures';

// English → French → Arabic → English inside one live session: fixtures only (no devices, no models).
const id = '12345678-1234-1234-1234-123456789abc', token = 't'.repeat(43);
const json = (value: unknown, status = 200) => new Response(JSON.stringify(value), { status, headers: { 'Content-Type': 'application/json' } });
function deferred<T>() { let resolve!: (value: T) => void; const promise = new Promise<T>(done => { resolve = done; }); return { promise, resolve }; }
const track = () => ({ stop: vi.fn(), onended: null as (() => void) | null, muted: false });
let utterances: { onend: (() => void) | null; text: string; lang?: string; voice?: { lang: string } | null }[] = [];
const speak = vi.fn((utterance: { onend: (() => void) | null; text: string }) => { utterances.push(utterance); });
const VOICES = [{ name: 'EN', lang: 'en-US', localService: true }, { name: 'FR', lang: 'fr-FR', localService: true }, { name: 'AR', lang: 'ar-SA', localService: true }];

beforeEach(() => {
  vi.useFakeTimers(); vi.setSystemTime(new Date('2026-11-14T10:00:00Z'));
  utterances = []; speak.mockClear(); FakeAudioContext.instances = [];
  vi.stubGlobal('isSecureContext', true); vi.stubGlobal('location', new URL('https://localhost:8443/dashboard/'));
  vi.stubGlobal('AudioContext', FakeAudioContext);
  vi.stubGlobal('SpeechSynthesisUtterance', class { constructor(public text: string) {} voice = null; lang = ''; onend = null; onerror = null; onstart = null; });
  vi.stubGlobal('speechSynthesis', { speak, cancel: vi.fn(), getVoices: () => VOICES });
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
  vi.stubGlobal('navigator', { mediaDevices: { getUserMedia: vi.fn(async (c: MediaStreamConstraints) => {
    const t = c.audio ? mic : camera;
    return { getTracks: () => [t], getVideoTracks: () => c.audio ? [] : [t], getAudioTracks: () => c.audio ? [t] : [] } as unknown as MediaStream;
  }) } });
  const answers: ReturnType<typeof deferred<Response>>[] = [];
  const fetcher = vi.fn(async (path: RequestInfo | URL, options?: RequestInit) => {
    if (String(path).endsWith('/frames')) {
      const body = options!.body as FormData;
      return json({ sequence: Number(body.get('sequence')), acknowledgment: 'processed', stored: false, reason: 'duplicate',
        sampled_at: new Date(Number(body.get('sampled_at')) * 1000).toISOString(), current_ready: true,
        quality: { usable: true, issue: null, sharpness: 40, baseline: 40, brightness: 140, sharpness_floor: 10 }, awareness: { status: 'active', reason: null, obstacles: [], alerts: [] } });
    }
    if (String(path).endsWith('/assistant/ask')) { const answer = deferred<Response>(); answers.push(answer); return answer.promise; }
    return json({ protocol: '1.0', last_sequence: 0, expires_at: new Date(Date.now() + 900000).toISOString(), detector: 'yolo26n', ocr_enabled: true });
  });
  const asks = () => fetcher.mock.calls.filter(([path]) => String(path).endsWith('/assistant/ask'));
  return { fetcher, asks, answers, client: new BackendSessionClient(id, token, fetcher) };
}
const settle = () => act(async () => { await vi.advanceTimersByTimeAsync(0); });
const feed = (samples: Float32Array) => act(async () => { FakeAudioContext.instances[0].feed(samples); await vi.advanceTimersByTimeAsync(0); });
const finishSpeech = () => act(async () => { utterances.forEach(u => u.onend?.()); await vi.advanceTimersByTimeAsync(700); });
const phase = () => document.querySelector('.wl-phase strong')?.textContent;
const READY = { en: "I'm listening. Ask me anything.", fr: 'Je vous écoute. Posez votre question.', ar: 'أنا أستمع إليك. اسألني ما تشاء.' };
const reply = (question: string, answer: string, language: string) => json({ question, answer, language, evidence_mode: 'current', frame_id: null,
  evidence_source: 'live', evidence_age_seconds: 0.5, sampled_at: new Date().toISOString(), perception: null, total_seconds: 1 });

it('switching language cancels the pending question and old speech, then listens and answers in the new language', async () => {
  const f = fixture();
  const view = render(<LiveAssistant client={f.client} language="en" speechLanguage="en"/>);
  await settle(); await settle();
  await feed(noise(0.8)); await settle();
  expect(utterances.map(u => u.text)).toEqual([READY.en]);
  await finishSpeech();
  expect(phase()).toBe('Listening');

  // An English question is on its way when the user picks French.
  await feed(join(tone(1), noise(1.3)));
  expect(f.asks()).toHaveLength(1);
  expect((f.asks()[0][1]!.body as FormData).get('language_hint')).toBe('en');
  view.rerender(<LiveAssistant client={f.client} language="en" speechLanguage="en" switchingLanguage/>);
  await settle();
  expect(phase()).toBe('Changing language…');
  expect((f.asks()[0][1]!.signal as AbortSignal).aborted).toBe(true);
  // The old answer arrives late: it is neither shown nor spoken.
  await act(async () => { f.answers[0].resolve(reply('What is this?', 'An English answer that must not play.', 'en')); await vi.advanceTimersByTimeAsync(0); });
  expect(screen.queryByText('An English answer that must not play.')).toBeNull();
  // Talking during the switch does not send a question (microphone paused).
  await feed(join(tone(1), noise(1.3)));
  expect(f.asks()).toHaveLength(1);

  // Backend confirmed French: the app says it is listening in French, and the next question carries the French hint.
  view.rerender(<LiveAssistant client={f.client} language="fr" speechLanguage="fr"/>);
  await settle();
  expect(utterances.map(u => u.text)).toEqual([READY.en, READY.fr]);
  expect(utterances[1].voice?.lang).toBe('fr-FR');
  await finishSpeech();
  expect(phase()).toBe('À l’écoute');
  await feed(join(tone(1), noise(1.3)));
  expect(f.asks()).toHaveLength(2);
  expect((f.asks()[1][1]!.body as FormData).get('language_hint')).toBe('fr');
  await act(async () => { f.answers[1].resolve(reply('Qu’est-ce que c’est ?', 'Une porte en bois.', 'fr')); await vi.advanceTimersByTimeAsync(0); });
  expect(utterances.at(-1)?.text).toBe('Une porte en bois.');
  expect(utterances.at(-1)?.voice?.lang).toBe('fr-FR');
  await finishSpeech();

  // French → Arabic → English: each confirmation is spoken once, in its own language and voice.
  for (const [code, lang] of [['ar', 'ar-SA'], ['en', 'en-US']] as const) {
    view.rerender(<LiveAssistant client={f.client} language={code === 'ar' ? 'fr' : 'ar'} speechLanguage={code === 'ar' ? 'fr' : 'ar'} switchingLanguage/>);
    await settle();
    view.rerender(<LiveAssistant client={f.client} language={code} speechLanguage={code}/>);
    await settle();
    expect(utterances.at(-1)?.text).toBe(READY[code]);
    expect(utterances.at(-1)?.voice?.lang).toBe(lang);
    await finishSpeech();
  }
  await feed(join(tone(1), noise(1.3)));
  expect((f.asks().at(-1)![1]!.body as FormData).get('language_hint')).toBe('en');
  view.unmount();
});

function workspaceFixture(languageReply: () => Promise<Response>) {
  vi.stubGlobal('navigator', { mediaDevices: { getUserMedia: vi.fn().mockRejectedValue(new DOMException('denied', 'NotAllowedError')) } });
  const fetcher = vi.fn(async (path: RequestInfo | URL, init?: RequestInit) => {
    const url = String(path);
    if (url === '/local/bootstrap') return json({ csrf: 'csrf-fixture' });
    if (url === '/local/session' && init?.method === 'DELETE') return new Response(null, { status: 204 });
    if (url === '/local/session') return json({ id, token });
    if (url.endsWith('/language')) return languageReply();
    return json({ protocol: '1.0', last_sequence: 0, expires_at: new Date(Date.now() + 900000).toISOString() });
  });
  vi.stubGlobal('fetch', fetcher);
  return fetcher;
}
async function startLive() {
  render(<LocalWorkspace advanced={vi.fn()} demo={vi.fn()}/>);
  fireEvent.click(screen.getByRole('checkbox'));
  fireEvent.click(screen.getByRole('button', { name: 'Start Camera' }));
  await waitFor(() => expect(screen.getByRole('button', { name: 'Stop Live' })).toBeInTheDocument());
  await act(async () => { await new Promise(r => setTimeout(r, 20)); });
  fireEvent.click(screen.getByRole('link', { name: 'Settings' }));
}

it('the interface language changes only after the backend confirms the session language', async () => {
  vi.useRealTimers();
  const pending = deferred<Response>();
  const fetcher = workspaceFixture(() => pending.promise);
  await startLive();
  fireEvent.click(screen.getByRole('radio', { name: 'Français' }));
  await waitFor(() => expect(fetcher.mock.calls.some(([path]) => String(path).endsWith('/language'))).toBe(true));
  const call = fetcher.mock.calls.find(([path]) => String(path).endsWith('/language'))!;
  expect(JSON.parse(String(call[1]!.body))).toEqual({ language: 'fr' });
  // Still English (and the choice locked) until the server agrees.
  expect(document.documentElement.lang).toBe('en');
  expect(screen.getByRole('radio', { name: 'Français' })).toBeDisabled();
  await act(async () => { pending.resolve(json({ language: 'fr', ocr_enabled: true })); });
  await waitFor(() => expect(document.documentElement.lang).toBe('fr'));
  expect(screen.getByRole('heading', { level: 1, name: 'Réglages' })).toBeInTheDocument();
  localStorage.clear();
});

it('keeps the previous language when the backend refuses the change', async () => {
  vi.useRealTimers();
  workspaceFixture(async () => json({ detail: 'Busy' }, 503));
  await startLive();
  fireEvent.click(screen.getByRole('radio', { name: 'العربية' }));
  await screen.findByText(/The language could not be changed/);
  expect(document.documentElement.lang).toBe('en');
  expect(screen.getByRole('radio', { name: 'English' })).toBeChecked();
  localStorage.clear();
});

