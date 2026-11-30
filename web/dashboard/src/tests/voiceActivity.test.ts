import { afterEach, expect, it, vi } from 'vitest';
import { HandsFreeListener, VoiceActivityDetector, defaultVad, encodeWav, resample } from '../services/voiceActivity';
import { FakeAudioContext, RATE, join, noise, tone } from './audioFixtures';

// Synthetic signals only: these tests use no real microphone or speech model.

it('segments one utterance from speech onset to trailing silence, keeping pre-roll', () => {
  const vad = new VoiceActivityDetector(RATE);
  expect(vad.process(noise(0.8))).toEqual([]);
  expect(vad.calibrated).toBe(true);
  const events = vad.process(join(noise(0.5), tone(1.2), noise(1.3)));
  // 'pause': the first silence inside the question (the server starts preparing the view then).
  expect(events.map(e => e.type)).toEqual(['start', 'pause', 'end']);
  const end = events[2] as Extract<typeof events[number], { type: 'end' }>;
  expect(end.speechMs).toBeGreaterThanOrEqual(1100);
  expect(end.forced).toBe(false);
  // Speech plus pre-roll and ~300 ms of kept trailing silence, without the full pause.
  expect(end.samples.length / RATE).toBeGreaterThan(1.4);
  expect(end.samples.length / RATE).toBeLessThan(2.2);
});

it('ignores steady background noise and discards clicks shorter than a word', () => {
  const vad = new VoiceActivityDetector(RATE);
  vad.process(noise(0.8, 0.02));
  expect(vad.process(noise(5, 0.02))).toEqual([]);
  const events = vad.process(join(tone(0.25), noise(1.2, 0.02)));
  expect(events.map(e => e.type)).toEqual(['start', 'discard']);
});

it('forces submission at the maximum utterance length', () => {
  const vad = new VoiceActivityDetector(RATE, { ...new VoiceActivityDetector(RATE).options, maxUtteranceMs: 3000 });
  vad.process(noise(0.8));
  const events = vad.process(tone(4));
  // Speech continuing after the cut would start a new segment; the listener pauses instead.
  expect(events.slice(0, 2).map(e => e.type)).toEqual(['start', 'end']);
  expect((events[1] as { forced: boolean }).forced).toBe(true);
});

it('encodes 16-bit mono WAV and resamples to 16 kHz', async () => {
  const wav = encodeWav(Float32Array.from([0, 1, -1]), RATE);
  const view = new DataView(await wav.arrayBuffer());
  expect(wav.type).toBe('audio/wav');
  expect(String.fromCharCode(...new Uint8Array(await wav.slice(0, 4).arrayBuffer()))).toBe('RIFF');
  expect(view.getUint32(24, true)).toBe(RATE);
  expect(view.getUint32(40, true)).toBe(6);
  expect(view.getInt16(46, true)).toBe(32767);
  expect(resample(new Float32Array(48000), 48000, RATE)).toHaveLength(RATE);
});



afterEach(() => { vi.unstubAllGlobals(); FakeAudioContext.instances = []; });

it('bounds manual capture even when the user never presses Send',async()=>{
  const track={stop:vi.fn(),onended:null,enabled:true};
  vi.stubGlobal('navigator',{mediaDevices:{getUserMedia:vi.fn(async()=>({getTracks:()=>[track],getAudioTracks:()=>[track]}))}});
  vi.stubGlobal('AudioContext',FakeAudioContext);
  const clips:Blob[]=[];
  const listener=new HandsFreeListener({onState:()=>{},onUtterance:audio=>clips.push(audio),onError:vi.fn()},{...defaultVad,maxUtteranceMs:1000});
  await listener.start();listener.beginManual();FakeAudioContext.instances[0].feed(tone(3));
  expect(clips).toHaveLength(1);expect(clips[0].size).toBe(44+RATE*2);
  expect(listener.state).toBe('paused');expect(track.enabled).toBe(false);listener.stop();
});

it('is half-duplex: pauses after an utterance, ignores playback audio, resumes only on request', async () => {
  const track = { stop: vi.fn(), onended: null };
  const media = vi.fn(async (_constraints: MediaStreamConstraints) => ({ getTracks: () => [track], getAudioTracks: () => [track] }) as unknown as MediaStream);
  vi.stubGlobal('navigator', { mediaDevices: { getUserMedia: media } });
  vi.stubGlobal('AudioContext', FakeAudioContext);
  const utterances: Blob[] = [], states: string[] = [];
  const listener = new HandsFreeListener({ onState: s => states.push(s), onUtterance: audio => utterances.push(audio), onError: vi.fn() });
  await listener.start();
  expect(media.mock.calls[0][0]).toMatchObject({ audio: { echoCancellation: true, noiseSuppression: true }, video: false });
  const context = FakeAudioContext.instances[0];
  context.feed(noise(0.8));
  expect(listener.state).toBe('listening');
  context.feed(join(tone(1), noise(1.3)));
  expect(utterances).toHaveLength(1);
  expect(utterances[0].type).toBe('audio/wav');
  expect(listener.state).toBe('paused');
  context.feed(join(tone(2), noise(1.3)));          // e.g. the spoken answer leaking into the mic
  expect(utterances).toHaveLength(1);
  listener.resume();
  context.feed(join(tone(1), noise(1.3)));
  expect(utterances).toHaveLength(2);
  expect(states).toContain('hearing');
  listener.stop();
  expect(track.stop).toHaveBeenCalled();
  expect(context.closed).toBe(true);
  expect(listener.state).toBe('off');
});

it('supports push-to-talk through the same capture and reports denied permission', async () => {
  const track = { stop: vi.fn(), onended: null };
  vi.stubGlobal('navigator', { mediaDevices: { getUserMedia: vi.fn(async () => ({ getTracks: () => [track], getAudioTracks: () => [track] })) } });
  vi.stubGlobal('AudioContext', FakeAudioContext);
  const utterances: Blob[] = [];
  const listener = new HandsFreeListener({ onState: () => {}, onUtterance: audio => utterances.push(audio), onError: vi.fn() });
  await listener.start();
  listener.pause();
  listener.beginManual();
  FakeAudioContext.instances[0].feed(noise(1.0, 0.001));   // quiet speech still captured manually
  expect(listener.endManual()).toBe(true);
  expect(utterances).toHaveLength(1);
  listener.stop();

  const error = vi.fn();
  vi.stubGlobal('navigator', { mediaDevices: { getUserMedia: vi.fn(async () => { throw new DOMException('denied', 'NotAllowedError'); }) } });
  const denied = new HandsFreeListener({ onState: () => {}, onUtterance: vi.fn(), onError: error });
  await denied.start();
  expect(error).toHaveBeenCalledWith(expect.stringMatching(/permission denied/));
  expect(denied.state).toBe('off');
});

it('reports one pause per silence inside a real question, re-armed when speech resumes', () => {
  const vad = new VoiceActivityDetector(RATE);
  vad.process(noise(0.8));
  const events = vad.process(join(tone(0.8), noise(0.4), tone(0.6), noise(1.3)));
  expect(events.map(e => e.type)).toEqual(['start', 'pause', 'pause', 'end']);
  // A click too short to be a question never reports a pause.
  expect(vad.process(join(tone(0.25), noise(1.2))).map(e => e.type)).toEqual(['start', 'discard']);
});

it('watchdog: resumes a suspended context, and reports a lost capture (ended, muted, stalled) instead of hanging', async () => {
  vi.useFakeTimers();
  try {
    const track = { stop: vi.fn(), onended: null as (() => void) | null, onmute: null as (() => void) | null,
                    onunmute: null as (() => void) | null, readyState: 'live' };
    vi.stubGlobal('navigator', { mediaDevices: { getUserMedia: vi.fn(async () => ({ getTracks: () => [track], getAudioTracks: () => [track] })) } });
    vi.stubGlobal('AudioContext', FakeAudioContext);
    const lost: string[] = [];
    const make = () => new HandsFreeListener({ onState: () => {}, onUtterance: () => {}, onError: vi.fn(), onLost: reason => lost.push(reason) });
    // Suspended (iOS interruption): resume is tried; if it stays suspended for 3 s the capture is reported lost.
    let listener = make(); await listener.start();
    let context = FakeAudioContext.instances.at(-1)! as unknown as FakeAudioContext & { state: string };
    context.feed(noise(0.8));
    const resume = vi.spyOn(context, 'resume');
    context.state = 'suspended';
    await vi.advanceTimersByTimeAsync(1100);
    expect(resume).toHaveBeenCalled();
    expect(lost).toEqual([]);
    await vi.advanceTimersByTimeAsync(3000);
    expect(lost).toEqual(['stalled']);
    expect(listener.state).toBe('off');
    expect(track.stop).toHaveBeenCalled();
    // Muted by the system for more than 3 s while listening.
    listener = make(); await listener.start(); context = FakeAudioContext.instances.at(-1)! as typeof context;
    context.feed(noise(0.8));
    track.onmute?.();
    await vi.advanceTimersByTimeAsync(1000); context.feed(noise(0.5));
    await vi.advanceTimersByTimeAsync(3100); context.feed(noise(0.1));
    expect(lost).toEqual(['stalled', 'muted']);
    // A muted track while paused (the app speaking, half-duplex) is not a loss.
    listener = make(); await listener.start(); context = FakeAudioContext.instances.at(-1)! as typeof context;
    context.feed(noise(0.8)); listener.pause(); track.onmute?.();
    await vi.advanceTimersByTimeAsync(12000);
    expect(lost).toEqual(['stalled', 'muted']);
    track.onunmute?.(); listener.resume(); context.feed(noise(0.2));
    // Ended track.
    track.onended?.();
    expect(lost).toEqual(['stalled', 'muted', 'ended']);
    listener.stop();
  } finally { vi.useRealTimers(); }
});
