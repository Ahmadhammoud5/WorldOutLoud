import type { DashboardServices, FeedEvent, Scenario } from '../models/types';
import { frames, questions, modules } from '../mocks/fixtures';
export class ServiceError extends Error {}
export function createMockServices(scenario: Scenario = 'standard', delay = 250): DashboardServices {
  const failed = new Set<string>();
  const request = <T,>(key: string, value: T, signal: AbortSignal): Promise<T> => new Promise((resolve, reject) => {
    if (signal.aborted) { reject(new DOMException('Cancelled', 'AbortError')); return; }
    const abort = () => { clearTimeout(timer); reject(new DOMException('Cancelled', 'AbortError')); };
    const timer = setTimeout(() => {
      signal.removeEventListener('abort', abort);
      if (scenario === 'failure' && !failed.has(key)) { failed.add(key); reject(new ServiceError('This demo request failed. Retry to load the sample data.')); }
      else resolve(structuredClone(value));
    }, delay);
    signal.addEventListener('abort', abort, { once: true });
  });
  let active: (() => void) | undefined;
  let failFeed: (() => void) | undefined;
  return {
    frames: { list: signal => request('frames', scenario === 'empty' ? [] : frames, signal) },
    frameDetails: { get: async (id, signal) => {
      const frame = await request('detail', scenario === 'empty' ? undefined : frames.find(f => f.id === id), signal);
      if (!frame) throw new ServiceError('This frame is not available in the demo session.');
      return frame;
    } },
    questions: { list: signal => request('questions', scenario === 'empty' ? [] : questions, signal) },
    status: { get: signal => request('status', scenario === 'empty' ? [] : modules, signal) },
    liveFeed: {
      kind: 'demo',
      connect(signal, receive) {
        if (signal.aborted) return () => {};
        if (active) throw new ServiceError('A demo feed is already running.');
        let timer: ReturnType<typeof setTimeout> | undefined;
        let interval: ReturnType<typeof setInterval> | undefined;
        let closed = false;
        const close = () => {
          if (closed) return;
          closed = true; clearTimeout(timer); clearInterval(interval);
          signal.removeEventListener('abort', close); active = undefined; failFeed = undefined;
        };
        active = close; signal.addEventListener('abort', close, { once: true });
        failFeed = () => { close(); receive({ state: 'error', message: 'Simulated connection lost. Start again to retry.' }); };
        receive({ state: 'connecting' });
        timer = setTimeout(() => {
          if (scenario === 'failure' && !failed.has('feed')) { failed.add('feed'); failFeed?.(); return; }
          let index = 0;
          const emit = () => { const event: FeedEvent = { state: 'connected' }; if (scenario !== 'empty') event.frame = structuredClone(frames.filter(f => f.preview)[index++ % 4]); receive(event); };
          emit(); interval = setInterval(emit, 2000);
        }, delay * 2);
        return close;
      },
      simulateFailure() { failFeed?.(); },
    },
  };
}
