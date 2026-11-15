import type { DashboardServices, Frame, LiveFeedContext } from '../models/types';
import { mapAssistantReply } from './adapters';

export interface StoredFrame {
  id: number; sampled_at: string; width: number; height: number; detector: string; ocr_text: string;
  objects: { label: string; confidence: number; x1: number; y1: number; x2: number; y2: number }[];
  ocr_evidence: { language: 'en'|'fr'|'ar'; text: string; lines: unknown[]; coordinate_system: unknown } | null;
}
export class SessionRequestError extends Error {
  constructor(readonly status: number, readonly detail = '') {
    super(`Session request failed (HTTP ${status}). ${detail || 'Check expiry or retry.'}`);
  }
}
async function backoff(signal: AbortSignal, milliseconds: number) {
  signal.throwIfAborted();
  await new Promise<void>((resolve,reject)=>{
    const abort=()=>{clearTimeout(timer);signal.removeEventListener('abort',abort);reject(new DOMException('Request cancelled.','AbortError'));};
    const timer=setTimeout(()=>{signal.removeEventListener('abort',abort);resolve();},milliseconds);
    signal.addEventListener('abort',abort,{once:true});
  });
}
export class BackendSessionClient {
  readonly context: LiveFeedContext;
  constructor(readonly sessionId: string, private token: string, private fetcher: typeof fetch = (input, init) => fetch(input, init)) {
    if (!/^[0-9a-f-]{36}$/.test(sessionId) || token.length < 32) throw new Error('Enter valid session credentials.');
    this.context = { sessionId, authorize: async signal => { await this.json('', signal); } };
  }
  async request(path: string, signal: AbortSignal, init: RequestInit = {}, timeoutMilliseconds = 15000) {
    if (!path.startsWith('/') && path !== '') throw new Error('Invalid session path.');
    const deadline=AbortSignal.any([signal,AbortSignal.timeout(timeoutMilliseconds)]);
    for(let attempt=0;;attempt++) {
      const reply = await this.fetcher(`/sessions/${this.sessionId}${path}`, {
        ...init, signal: deadline,
        headers: { ...init.headers, Authorization: `Bearer ${this.token}` },
        cache: 'no-store', redirect: 'error', credentials: 'omit',
      });
      // Reads can collide with the single native worker. Never retry mutations.
      if(reply.status===429&&(init.method??'GET')==='GET'&&attempt<2) {
        await reply.body?.cancel();await backoff(deadline,125*(attempt+1));continue;
      }
      if (!reply.ok) {
        const body = await reply.json().catch(()=>null);
        throw new SessionRequestError(reply.status, typeof body?.detail === 'string' ? body.detail.slice(0,500) : '');
      }
      return reply;
    }
  }
  async json(path: string, signal: AbortSignal) { return (await this.request(path, signal)).json(); }
  async frames(signal: AbortSignal, text = ''): Promise<StoredFrame[]> {
    const data = await this.json(`/frames?text=${encodeURIComponent(text)}`, signal);
    if (!Array.isArray(data) || data.some(f => !Number.isSafeInteger(f.id) || !Number.isFinite(Date.parse(f.sampled_at)) || !Array.isArray(f.objects))) throw new Error('Invalid frame response.');
    return data;
  }
  async questions(signal: AbortSignal) {
    const rows = await this.json('/questions', signal);
    if (!Array.isArray(rows)) throw new Error('Invalid history response.');
    return rows.map(r => ({ ...mapAssistantReply(r.response, {id: String(r.id), receivedAt: r.received_at, frameId: r.frame_id ? String(r.frame_id) : undefined}), evidenceMode: String(r.evidence_mode) }));
  }
}
function frame(r: StoredFrame): Frame {
  return {id:String(r.id), timestamp:r.sampled_at, status:'processed', objects:r.objects,
    ocr:r.ocr_evidence ? {text:r.ocr_text, language:r.ocr_evidence.language} : undefined, origin:'backend'};
}
export function createBackendServices(client: BackendSessionClient): DashboardServices {
  return {
    frames:{list:async signal=>(await client.frames(signal)).map(frame)},
    frameDetails:{get:async(id,signal)=>{
      const row=(await client.frames(signal)).find(r=>String(r.id)===id);
      if(!row) throw new Error('Frame unavailable in this session.'); return frame(row);
    }},
    questions:{list:signal=>client.questions(signal)},
    status:{get:async signal=>{
      const s=await client.json('',signal);
      return [{id:'backend',name:'Authorized backend session',demoState:'HTTP session reachable',realState:'unknown',description:`Detector: ${s.detector}; OCR enabled: ${s.ocr_enabled}. AI readiness remains unknown. Expires ${s.expires_at}.`}];
    }},
    liveFeed:{kind:'verified-camera',simulateFailure(){},connect(signal,receive,context){
      if(context?.sessionId!==client.sessionId) throw new Error('Session context mismatch.');
      const controller=new AbortController(); const abort=()=>controller.abort();
      signal.addEventListener('abort',abort,{once:true}); if(signal.aborted) controller.abort();
      let timer:ReturnType<typeof setTimeout>|undefined; let sequence=-1;
      const close=()=>{controller.abort();clearTimeout(timer);signal.removeEventListener('abort',abort);};
      receive({state:'connecting'});
      const poll=async()=>{
        try{
          const r=await client.request('/live',controller.signal);
          const value=Number(r.headers.get('X-WOL-Sequence'));
          const sampledAt=r.headers.get('X-WOL-Sampled-At')??'', receivedAt=r.headers.get('X-WOL-Received-At')??'';
          const length=Number(r.headers.get('Content-Length'));
          if(!Number.isSafeInteger(value)||value<0||!Number.isFinite(Date.parse(sampledAt))||!Number.isFinite(Date.parse(receivedAt))||length<=0||length>10*1024*1024||r.headers.get('Content-Type')!=='image/jpeg') throw new Error('Invalid camera image.');
          const jpeg=await r.blob();
          if(!controller.signal.aborted&&value>sequence){sequence=value;receive({state:'connected',cameraFrame:{id:`${client.sessionId}:${value}`,sequence:value,receivedAt,capturedAt:sampledAt,jpeg}});}
        }catch(error){
          if(controller.signal.aborted)return;
          if(error instanceof Error&&/HTTP (404|429)/.test(error.message))receive({state:'connected'});
          else{close();receive({state:'error',message:'Camera connection failed. Check session and start explicitly.'});return;}
        }
        if(!controller.signal.aborted)timer=setTimeout(poll,1000);
      };
      void context.authorize(controller.signal).then(poll).catch(()=>{if(!controller.signal.aborted){close();receive({state:'error',message:'Session authorization failed.'});}});
      return close;
    }},
  };
}
