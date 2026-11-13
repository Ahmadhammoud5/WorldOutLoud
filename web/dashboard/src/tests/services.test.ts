import { afterEach, describe, expect, it, vi } from 'vitest';
import { createMockServices } from '../services/mockServices';
import { mapAssistantReply, parseHealth } from '../services/adapters';
const signal = () => new AbortController().signal;
afterEach(() => vi.useRealTimers());
describe('mock data services', () => {
  it('returns independent typed copies without changing fixtures', async () => {
    const services = createMockServices('standard', 0);
    const a = await services.frames.list(signal()); a[0].objects[0].label = 'Changed';
    expect((await services.frames.list(signal()))[0].objects[0].label).toBe('Sign');
    expect((await services.frameDetails.get('DEMO-005', signal())).ocr?.language).toBe('fr');
    expect((await services.questions.list(signal()))[0].language).toBe('ar');
    expect((await services.status.get(signal())).every(m => m.realState === 'unknown')).toBe(true);
  });
  it('supports empty history and a missing frame', async () => {
    const s = createMockServices('empty', 0);
    expect(await s.frames.list(signal())).toEqual([]); expect(await s.questions.list(signal())).toEqual([]); expect(await s.status.get(signal())).toEqual([]);
    await expect(s.frameDetails.get('missing', signal())).rejects.toThrow('not available');
  });
  it('fails once per resource and permits retry', async () => {
    const s = createMockServices('failure', 0);
    for (const call of [s.frames.list, s.questions.list, s.status.get]) {
      await expect(call(signal())).rejects.toThrow('demo request failed'); expect((await call(signal())).length).toBeGreaterThan(0);
    }
  });
  it('cancels pending and pre-aborted requests', async () => {
    vi.useFakeTimers(); const s = createMockServices(); const c = new AbortController();
    const pending = s.frames.list(c.signal); c.abort(); await expect(pending).rejects.toMatchObject({ name: 'AbortError' });
    await expect(s.questions.list(c.signal)).rejects.toMatchObject({ name: 'AbortError' }); expect(vi.getTimerCount()).toBe(0);
  });
});
describe('mock feed transport', () => {
  it('connects, emits ordered fixtures, prevents duplicates and cleans up', () => {
    vi.useFakeTimers(); const s = createMockServices('standard', 10); const receive = vi.fn(); const close = s.liveFeed.connect(signal(), receive);
    expect(receive).toHaveBeenLastCalledWith({ state: 'connecting' }); expect(() => s.liveFeed.connect(signal(), vi.fn())).toThrow('already running');
    vi.advanceTimersByTime(20); expect(receive.mock.lastCall?.[0].frame.id).toBe('DEMO-006');
    vi.advanceTimersByTime(2000); expect(receive.mock.lastCall?.[0].frame.id).toBe('DEMO-005');
    close(); close(); const count = receive.mock.calls.length; vi.advanceTimersByTime(5000); expect(receive).toHaveBeenCalledTimes(count); expect(vi.getTimerCount()).toBe(0);
  });
  it('supports controlled failure and successful reconnect', () => {
    vi.useFakeTimers(); const s = createMockServices('failure', 10); const r = vi.fn(); s.liveFeed.connect(signal(), r); vi.advanceTimersByTime(20);
    expect(r.mock.lastCall?.[0].state).toBe('error'); expect(vi.getTimerCount()).toBe(0);
    const stop = s.liveFeed.connect(signal(), r); vi.advanceTimersByTime(20); expect(r.mock.lastCall?.[0].state).toBe('connected');
    s.liveFeed.simulateFailure(); expect(r.mock.lastCall?.[0].state).toBe('error'); stop(); expect(vi.getTimerCount()).toBe(0);
  });
  it('aborts during connecting with no late callbacks', () => {
    vi.useFakeTimers(); const c = new AbortController(); const r = vi.fn(); const s = createMockServices(); s.liveFeed.connect(c.signal, r); c.abort(); vi.runAllTimers();
    expect(r).toHaveBeenCalledTimes(1); s.liveFeed.connect(c.signal, r); expect(r).toHaveBeenCalledTimes(1); expect(vi.getTimerCount()).toBe(0);
  });
  it('supports a connected empty simulation without inventing a frame', () => {
    vi.useFakeTimers(); const r = vi.fn(); const close = createMockServices('empty', 1).liveFeed.connect(signal(), r); vi.advanceTimersByTime(2); expect(r.mock.lastCall?.[0]).toEqual({ state: 'connected' }); close();
  });
});
describe('verified boundary adapters', () => {
  it('keeps model readiness unknown after HTTP liveness', () => { expect(parseHealth({ status: 'ok', models: 'ready' })).toEqual({ httpLiveness: 'ok', modelReadiness: 'unknown' }); });
  it.each([null, [], {}, {status:'down'}])('rejects malformed health %j', value => { expect(() => parseHealth(value)).toThrow(); });
  const reply = { question: 'What?', answer: 'A sign.', language: 'en', speech_model: 'Whisper', vision_model: 'Qwen' };
  it('requires client identity and receipt context, preserves text and model fields', () => {
    expect(mapAssistantReply(reply, { id: 'local-1', receivedAt: '2026-11-13T08:00:00Z', frameId: 'f' })).toMatchObject({ id: 'local-1', frameId: 'f', answer: 'A sign.', origin: 'backend' });
    expect(mapAssistantReply({...reply, language:'unknown'}, {id:'x', receivedAt:'2026-11-13'}).language).toBeNull();
  });
  it('rejects incomplete assistant responses and invalid receipt context', () => {
    expect(() => mapAssistantReply({}, { id:'a',receivedAt:'bad' })).toThrow();
    expect(() => mapAssistantReply(reply, { id:'', receivedAt:'bad' })).toThrow();
  });
});
