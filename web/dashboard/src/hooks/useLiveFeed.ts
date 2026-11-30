import { useCallback, useLayoutEffect, useRef, useState } from 'react';
import type { FeedEvent, LiveFeedService, LiveFeedContext } from '../models/types';
export function useLiveFeed(service: LiveFeedService, context?: LiveFeedContext) {
  const [event, setEvent] = useState<FeedEvent>({ state: 'disconnected' });
  const connection = useRef<{ controller: AbortController; close?: () => void; cancelFrame?: () => void } | undefined>(undefined);
  const stop = useCallback(() => {
    connection.current?.cancelFrame?.(); connection.current?.controller.abort(); connection.current?.close?.(); connection.current = undefined;
    setEvent({ state: 'disconnected' });
  }, []);
  const start = () => {
    if (connection.current) return;
    if (service.kind === 'verified-camera' && (!context || !context.sessionId.trim())) {
      setEvent({ state: 'error', message: 'An authorized streaming session is required.' });
      return;
    }
    let lastSequence = -1;
    let pendingFrame: FeedEvent | undefined;
    let paint: number | undefined;
    const cancelFrame = () => {
      if (paint !== undefined) cancelAnimationFrame(paint);
      paint = undefined; pendingFrame = undefined;
    };
    const current = { controller: new AbortController(), close: undefined as (() => void) | undefined, cancelFrame };
    connection.current = current;
    try {
      current.close = service.connect(current.controller.signal, next => {
        if (connection.current !== current || current.controller.signal.aborted) return;
        if (next.state === 'error' || next.state === 'disconnected') {
          cancelFrame(); current.controller.abort(); current.close?.(); connection.current = undefined;
          setEvent({ state: next.state, message: next.message });
          return;
        }
        if (next.cameraFrame) {
          // One newest frame in state, no delivery queue. Sequence is scoped to
          // this explicit connection; late/duplicate frames cannot replace it.
          const frame = next.cameraFrame;
          if (service.kind !== 'verified-camera' || !Number.isSafeInteger(frame.sequence) || frame.sequence < 0 ||
              frame.sequence <= lastSequence || !frame.id || !Number.isFinite(Date.parse(frame.receivedAt)) ||
              frame.jpeg.type !== 'image/jpeg' || frame.jpeg.size === 0 || frame.jpeg.size > 10 * 1024 * 1024) return;
          lastSequence = frame.sequence;
          pendingFrame = next;
          if (paint === undefined) paint = requestAnimationFrame(() => {
            paint = undefined;
            const latest = pendingFrame; pendingFrame = undefined;
            if (latest && connection.current === current && !current.controller.signal.aborted) setEvent(latest);
          });
          return;
        }
        setEvent(next);
      }, context);
      // An adapter may fail synchronously during connect, before returning its
      // disposer. Ensure that disposer is still run after the callback aborts.
      if (current.controller.signal.aborted) current.close?.();
    } catch { stop(); setEvent({ state: 'error', message: service.kind === 'demo' ? 'Demo connection unavailable. Please retry.' : 'Camera connection unavailable. Please retry.' }); }
  };
  // Cancel a changed session before paint so a previous owner's frame cannot
  // remain visible for one render under the replacement authorization context.
  useLayoutEffect(() => {
    const hidden = () => { if (document.hidden) stop(); };
    document.addEventListener('visibilitychange', hidden); window.addEventListener('pagehide', stop);
    return () => { document.removeEventListener('visibilitychange', hidden); window.removeEventListener('pagehide', stop); stop(); };
  }, [service, context, stop]);
  return { ...event, start, stop, fail: () => service.simulateFailure() };
}
