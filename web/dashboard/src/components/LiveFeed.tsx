import { useEffect, useRef } from 'react';
import { useLiveFeed } from '../hooks/useLiveFeed';
import { CameraFrameImage } from './CameraFrameImage';
import type { LiveFeedService, LiveFeedContext } from '../models/types';
import { Badge, Empty, ScenePreview, Stamp } from './common';
export function LiveFeed({ service, compact = false, context }: { service: LiveFeedService; compact?: boolean; context?: LiveFeedContext }) {
  const feed = useLiveFeed(service, context);
  const demo = service.kind === 'demo';
  const primaryAction = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    // The diagnostic failure button disappears on error. Keep keyboard users
    // at the next useful action instead of dropping focus onto the document.
    if (feed.state === 'error') primaryAction.current?.focus({ preventScroll: true });
  }, [feed.state]);
  const labels = demo ? { disconnected: 'Demo feed stopped', connecting: 'Connecting to simulator', connected: 'Demo feed running', error: 'Demo connection error' } : { disconnected: 'Camera stream stopped', connecting: 'Connecting authorized session', connected: 'Authorized camera session', error: 'Camera connection error' };
  const active = feed.state === 'connected' || feed.state === 'connecting';
  return <section className="card feed" aria-label={demo ? "Demo feed viewer" : "Authorized camera feed viewer"}>
    <div className="card-heading"><div><h2>{compact ? 'Camera workspace' : demo ? 'Demo feed viewer' : 'Authorized iPhone feed'}</h2><p>{demo ? "Local simulation · no network stream" : "Adapter supplied · authorized session"}</p></div><Badge tone={feed.state === 'error' ? 'red' : active ? 'green' : ''}>{labels[feed.state]}</Badge></div>
    <div className="feed-viewport">
      {feed.cameraFrame && !demo ? <><CameraFrameImage frame={feed.cameraFrame}/><div className="feed-overlay"><span>AUTHORIZED IPHONE FRAME</span><span>{feed.cameraFrame.id} · received <Stamp value={feed.cameraFrame.receivedAt}/></span></div></> : feed.frame ? <><ScenePreview scene={feed.frame.preview}/><div className="feed-overlay"><span>ILLUSTRATION · NOT CAMERA FOOTAGE</span><span>{feed.frame.id} · <Stamp value={feed.frame.timestamp}/></span></div></> : <Empty title={demo ? (feed.state === 'connecting' ? 'Preparing the demo feed…' : feed.state === 'connected' ? 'No frames in this demo session' : 'Your demo feed is paused') : (feed.state === 'connecting' ? 'Connecting authorized session…' : feed.state === 'connected' ? 'No camera frames received' : 'Camera stream is stopped')}>{demo ? "Start the simulator to explore the feed viewer. No camera or microphone is accessed." : "Start requires an authorized session from an approved backend adapter. The browser camera is never accessed."}</Empty>}
    </div>
    <div className="feed-footer"><div role="status" aria-live="polite"><span className={`dot ${active ? 'active' : ''}`}/>{labels[feed.state]}</div><div className="actions"><button ref={primaryAction} className={active ? '' : 'primary'} onClick={active ? feed.stop : feed.start}>{active ? (demo ? 'Stop demo feed' : 'Stop camera stream') : feed.state === 'error' ? (demo ? 'Retry demo feed' : 'Retry camera stream') : (demo ? 'Start demo feed' : 'Start camera stream')}</button>{demo && feed.state === 'connected' && !compact && <button onClick={feed.fail}>Simulate failure</button>}</div></div>
    {feed.cameraFrame?.evidence && !demo && <section className="padded" aria-label="Latest frame evidence"><h3>Associated evidence</h3><p>{feed.cameraFrame.evidence.objects.map(o => o.label).join(' · ') || 'No object labels supplied'}</p>{feed.cameraFrame.evidence.ocr && <p lang={feed.cameraFrame.evidence.ocr.language} dir="auto">{feed.cameraFrame.evidence.ocr.text}</p>}</section>}
    {feed.message && <p className="inline-error" role="alert">{feed.message}</p>}
  </section>;
}
