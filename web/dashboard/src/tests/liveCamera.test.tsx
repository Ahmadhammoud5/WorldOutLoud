import { act, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { LiveFeed } from '../components/LiveFeed';
import type { CameraFeedFrame, FeedEvent, LiveFeedContext, LiveFeedService } from '../models/types';

let created = 0;
let paintId = 0;
const paints = new Map<number, FrameRequestCallback>();
function flushPaint() { act(() => { const callbacks = [...paints.values()]; paints.clear(); callbacks.forEach(callback => callback(0)); }); }
const revoke = vi.fn();
const context: LiveFeedContext = { sessionId: 'test-only-session', authorize: async () => {} };
function frame(sequence: number): CameraFeedFrame {
  return { id: `test-${sequence}`, sequence, receivedAt: '2026-11-13T12:00:00Z', jpeg: new Blob(['synthetic test bytes'], { type: 'image/jpeg' }),
    evidence: { objects: [{label:'Fixture sign'}], ocr: {text:'المكتبة',language:'ar'} } };
}
function adapter() {
  let emit: (event: FeedEvent) => void = () => {};
  const close = vi.fn();
  const connect = vi.fn((signal: AbortSignal, receive: (event: FeedEvent) => void, scope?: LiveFeedContext) => {
    emit = receive; void scope?.authorize(signal);
    signal.addEventListener('abort', close, { once: true }); receive({state:'connecting'}); return close;
  });
  const service: LiveFeedService = { kind:'verified-camera', connect, simulateFailure() {} };
  return { service, connect, close, send: (event: FeedEvent, flush = true) => { act(() => emit(event)); if (flush) flushPaint(); } };
}
beforeEach(() => {
  created = 0; paintId = 0; paints.clear(); revoke.mockClear();
  vi.stubGlobal('requestAnimationFrame', (callback: FrameRequestCallback) => { paints.set(++paintId, callback); return paintId; });
  vi.stubGlobal('cancelAnimationFrame', (id: number) => paints.delete(id));
  const OriginalURL = URL;
  vi.stubGlobal('URL', class extends OriginalURL {
    static createObjectURL() { return `blob:synthetic-${++created}`; }
    static revokeObjectURL = revoke;
  });
});
afterEach(() => vi.unstubAllGlobals());

it('requires explicit start and an authorized session before calling an adapter', () => {
  const a = adapter(); render(<LiveFeed service={a.service}/>);
  expect(a.connect).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button',{name:'Start camera stream'}));
  expect(a.connect).not.toHaveBeenCalled(); expect(screen.getByRole('alert')).toHaveTextContent('authorized streaming session');
});
it('keeps only newest ordered JPEG, revokes replaced media and clears evidence on Stop', () => {
  const a = adapter(); render(<LiveFeed service={a.service} context={context}/>);
  fireEvent.click(screen.getByRole('button',{name:'Start camera stream'}));
  a.send({state:'connected', cameraFrame:frame(1)});
  expect(screen.getByRole('img')).toHaveAttribute('src','blob:synthetic-1');
  expect(screen.getByText('المكتبة')).toHaveAttribute('lang','ar');
  for (let n = 2; n <= 100; n++) a.send({state:'connected',cameraFrame:frame(n)}, false);
  expect(paints.size).toBe(1); expect(created).toBe(1);
  flushPaint(); expect(created).toBe(2);
  expect(screen.getByRole('img')).toHaveAttribute('src',`blob:synthetic-${created}`);
  expect(screen.getByText(/test-100/)).toBeVisible();
  const count = created;
  a.send({state:'connected',cameraFrame:frame(2)}); a.send({state:'connected',cameraFrame:frame(100)});
  expect(created).toBe(count);
  expect(revoke).toHaveBeenCalledWith('blob:synthetic-1');
  fireEvent.click(screen.getByRole('button',{name:'Stop camera stream'}));
  expect(screen.queryByRole('img')).not.toBeInTheDocument(); expect(screen.queryByText('المكتبة')).not.toBeInTheDocument();
  expect(revoke).toHaveBeenCalledWith(`blob:synthetic-${count}`);
  a.send({state:'connected',cameraFrame:frame(101)}); expect(screen.queryByRole('img')).not.toBeInTheDocument();
});
it('cancels on authorization/session replacement without automatically reconnecting', () => {
  const a = adapter(); const authorize = vi.fn(async () => {});
  const {rerender,unmount} = render(<LiveFeed service={a.service} context={{...context,authorize}}/>);
  fireEvent.click(screen.getByRole('button',{name:'Start camera stream'})); expect(authorize).toHaveBeenCalledOnce();
  a.send({state:'connected',cameraFrame:frame(1)});
  rerender(<LiveFeed service={a.service} context={{...context,sessionId:'new-session'}}/>);
  expect(a.close).toHaveBeenCalled(); expect(a.connect).toHaveBeenCalledOnce(); expect(screen.queryByRole('img')).not.toBeInTheDocument();
  expect(revoke).toHaveBeenCalledWith('blob:synthetic-1'); unmount();
});
it('rejects invalid payloads and clears a displayed frame on failure, permitting explicit retry', () => {
  const a = adapter(); render(<LiveFeed service={a.service} context={context}/>);
  fireEvent.click(screen.getByRole('button',{name:'Start camera stream'}));
  for (const invalid of [ {...frame(1),sequence:-1}, {...frame(1),receivedAt:'bad'}, {...frame(1),jpeg:new Blob(['x'],{type:'text/html'}) }]) {
    a.send({state:'connected',cameraFrame:invalid});
  }
  expect(created).toBe(0);
  a.send({state:'connected',cameraFrame:frame(1)});
  a.send({state:'error',message:'Connection unavailable.'});
  expect(screen.queryByRole('img')).not.toBeInTheDocument(); expect(revoke).toHaveBeenCalledWith('blob:synthetic-1');
  expect(screen.getByRole('button',{name:'Retry camera stream'})).toHaveFocus();
  fireEvent.click(screen.getByRole('button',{name:'Retry camera stream'})); expect(a.connect).toHaveBeenCalledTimes(2);
});

it('cleans up on terminal disconnect and unmount, ignoring late frames', () => {
  const a = adapter(); const {unmount} = render(<LiveFeed service={a.service} context={context}/>);
  fireEvent.click(screen.getByRole('button',{name:'Start camera stream'}));
  a.send({state:'connected',cameraFrame:frame(1)});
  a.send({state:'disconnected',cameraFrame:frame(1)});
  expect(screen.queryByRole('img')).not.toBeInTheDocument();
  expect(revoke).toHaveBeenCalledWith('blob:synthetic-1');
  a.send({state:'connected',cameraFrame:frame(2)});
  expect(screen.queryByRole('img')).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button',{name:'Start camera stream'}));
  a.send({state:'connected',cameraFrame:frame(1)});
  a.send({state:'connected',cameraFrame:frame(2)}, false);
  unmount(); expect(paints.size).toBe(0); expect(revoke).toHaveBeenCalledWith('blob:synthetic-2');
});
