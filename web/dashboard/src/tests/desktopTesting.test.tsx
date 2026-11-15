import { act, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { BackendSessionClient } from '../services/backendServices';
import { DesktopTestingController } from '../services/desktopTesting';
import { DesktopTesting } from '../components/DesktopTesting';

// Explicit browser/media/HTTP fixtures: these tests use no real devices or AI.
const id='12345678-1234-1234-1234-123456789abc',token='t'.repeat(43);
function deferred<T>() {let resolve!:(value:T)=>void;const promise=new Promise<T>(done=>{resolve=done;});return {promise,resolve};}
function stream(kind:'video'|'audio') {
  const track={stop:vi.fn(),onended:null as (()=>void)|null};
  return {track,media:{getTracks:()=>[track],getVideoTracks:()=>kind==='video'?[track]:[],getAudioTracks:()=>kind==='audio'?[track]:[]} as unknown as MediaStream};
}
class RecorderFixture {
  static isTypeSupported(type:string){return type==='audio/webm;codecs=opus';}
  state='inactive';mimeType='audio/webm;codecs=opus';
  ondataavailable:((event:{data:Blob})=>void)|null=null;
  onstop:(()=>void)|null=null;onerror:(()=>void)|null=null;
  start(){this.state='recording';}
  stop(){this.state='inactive';this.ondataavailable?.({data:new Blob(['synthetic speech'],{type:this.mimeType})});this.onstop?.();}
}
const speak=vi.fn(),cancelSpeech=vi.fn();
beforeEach(()=>{
  vi.useFakeTimers();vi.setSystemTime(new Date('2026-11-13T20:00:00Z'));
  vi.stubGlobal('isSecureContext',true);vi.stubGlobal('location',new URL('https://localhost:8443/dashboard/'));
  vi.stubGlobal('MediaRecorder',RecorderFixture);
  vi.stubGlobal('SpeechSynthesisUtterance',class {constructor(public text:string){} voice=null;lang='';onend=null;onerror=null;});
  speak.mockReset();cancelSpeech.mockReset();
  vi.stubGlobal('speechSynthesis',{speak,cancel:cancelSpeech,getVoices:()=>[
    {name:'Remote fixture',lang:'en-US',localService:false},{name:'Local fixture',lang:'en-US',localService:true},
  ]});
  vi.spyOn(HTMLMediaElement.prototype,'play').mockResolvedValue(undefined);
  vi.spyOn(HTMLMediaElement.prototype,'pause').mockImplementation(()=>{});
  vi.spyOn(HTMLCanvasElement.prototype,'getContext').mockReturnValue({drawImage:vi.fn()} as unknown as CanvasRenderingContext2D);
  vi.spyOn(HTMLCanvasElement.prototype,'toBlob').mockImplementation(callback=>callback(new Blob(['synthetic pixels'],{type:'image/jpeg'})));
});
afterEach(()=>{vi.useRealTimers();vi.unstubAllGlobals();vi.restoreAllMocks();});
const json=(value:unknown,status=200)=>new Response(JSON.stringify(value),{status,headers:{'Content-Type':'application/json'}});
function fixture() {
  const camera=stream('video'),microphones:ReturnType<typeof stream>[]=[];
  const media=vi.fn(async(constraints:MediaStreamConstraints)=>{
    if(constraints.audio){const mic=stream('audio');microphones.push(mic);return mic.media;}
    return camera.media;
  });
  vi.stubGlobal('navigator',{mediaDevices:{getUserMedia:media}});
  let lastSequence=6;
  const fetcher=vi.fn(async(path:RequestInfo|URL,options?:RequestInit)=>{
    if(String(path).endsWith('/frames')) {
      const body=options!.body as FormData;lastSequence=Number(body.get('sequence'));
      return json({sequence:lastSequence,acknowledgment:'processed',stored:true,id:107,sampled_at:new Date(Number(body.get('sampled_at'))*1000).toISOString()});
    }
    if(String(path).endsWith('/assistant/ask'))return json({question:'Fixture question?',answer:'Fixture answer.',language:'en',
      evidence_mode:'current',frame_id:107,sampled_at:new Date().toISOString()});
    return json({protocol:'1.0',last_sequence:lastSequence,expires_at:new Date(Date.now()+900000).toISOString(),detector:'none',ocr_enabled:false});
  });
  const client=new BackendSessionClient(id,token,fetcher),video=document.createElement('video');
  Object.defineProperties(video,{videoWidth:{value:1280},videoHeight:{value:720},readyState:{value:2},currentTime:{get:()=>Date.now()/1000,configurable:true}});
  const update=vi.fn(),unavailable=vi.fn(),controller=new DesktopTestingController(client,video,update,unavailable);
  const frames=()=>fetcher.mock.calls.filter(([path])=>String(path).endsWith('/frames'));
  const asks=()=>fetcher.mock.calls.filter(([path])=>String(path).endsWith('/assistant/ask'));
  return {camera,microphones,media,fetcher,client,video,controller,frames,asks,unavailable};
}

it('sends explicitly chosen historical evidence without pretending it is current',async()=>{
  const f=fixture();await f.controller.start();
  f.controller.historicalFrame=42;
  await f.controller.record();f.controller.stopRecording();
  f.fetcher.mockImplementationOnce(async()=>json({question:'Earlier?',answer:'Earlier test evidence.',language:'en',
    evidence_mode:'historical',frame_id:42,sampled_at:'2026-11-12T20:00:00Z',total_seconds:1.2}));
  await f.controller.ask();
  expect((f.asks()[0][1]!.body as FormData).get('mode')).toBe('historical');
  expect((f.asks()[0][1]!.body as FormData).get('frame_id')).toBe('42');
  expect(f.controller.state.answer?.evidence_mode).toBe('historical');
  expect(f.controller.state.answer?.total_seconds).toBe(1.2);f.controller.dispose();
});

it('plays only authenticated stored-answer speech and cancels pending or active offline playback',async()=>{
  const f=fixture();await f.controller.start();await vi.advanceTimersByTimeAsync(0);
  const instances:{src:string;play:ReturnType<typeof vi.fn>;pause:ReturnType<typeof vi.fn>;onended:(()=>void)|null;onerror:(()=>void)|null}[]=[];
  vi.stubGlobal('Audio',class {
    play=vi.fn().mockResolvedValue(undefined);pause=vi.fn();onended=null;onerror=null;
    constructor(public src:string){instances.push(this);}
  });
  f.controller.state={...f.controller.state,speechVoices:{fr:'French fixture'},answer:{question_id:21,question:'Question?',answer:'Réponse.',language:'fr',evidence_mode:'current',frame_id:107,sampled_at:new Date().toISOString()}};
  const reply=()=>new Response(new Uint8Array(64),{headers:{'Content-Type':'audio/wav','X-WOL-Speech-Voice':'French fixture'}});
  f.fetcher.mockImplementationOnce(async()=>reply());
  const playing=f.controller.speak();await vi.advanceTimersByTimeAsync(0);
  const request=f.fetcher.mock.calls.find(([path])=>String(path).endsWith('/speech'))!;
  expect(JSON.parse(String(request[1]!.body))).toEqual({question_id:21});
  expect(f.controller.state.speech).toBe('Speaking answer');
  f.controller.stopSpeech();await playing;expect(instances[0].pause).toHaveBeenCalled();expect(instances[0].src).toBe('');
  const late=deferred<Response>();f.fetcher.mockImplementationOnce(()=>late.promise);
  const pending=f.controller.speak();f.controller.stopSpeech();late.resolve(reply());await pending;
  expect(instances).toHaveLength(1);expect(f.controller.state.speech).toBe('Idle');f.controller.dispose();
});

it('negotiates auth and uploads bounded sampled JPEGs without restarting continuous preview',async()=>{
  const f=fixture();expect(f.media).not.toHaveBeenCalled();
  await f.controller.start();await vi.advanceTimersByTimeAsync(0);
  expect(f.video.srcObject).toBe(f.camera.media);expect(f.controller.state.camera).toBe('running');
  const [path,options]=f.frames()[0],body=options!.body as FormData;
  expect(path).toBe(`/sessions/${id}/frames`);
  expect(options).toMatchObject({method:'POST',headers:{Authorization:`Bearer ${token}`},cache:'no-store',redirect:'error'});
  expect(body.get('sequence')).toBe('7');expect(Number(body.get('sampled_at'))).toBe(Date.now()/1000);
  expect((body.get('image') as File).type).toBe('image/jpeg');
  await vi.advanceTimersByTimeAsync(1000);
  expect((f.frames()[1][1]!.body as FormData).get('sequence')).toBe('8');
  expect(f.media).toHaveBeenCalledTimes(1);
  f.controller.stop();expect(f.camera.track.stop).toHaveBeenCalled();expect(f.video.srcObject).toBeNull();
  const count=f.frames().length;await vi.advanceTimersByTimeAsync(5000);expect(f.frames()).toHaveLength(count);
  f.controller.dispose();
});

it('has one frame in flight, drops 429 samples and never retries old JPEGs',async()=>{
  const f=fixture(),pending=deferred<Response>();
  // Negotiation, then an unfinished first upload.
  f.fetcher.mockImplementationOnce(async()=>json({protocol:'1.0',last_sequence:6,expires_at:new Date(Date.now()+900000).toISOString()}));
  f.fetcher.mockImplementationOnce(()=>pending.promise);
  await f.controller.start();await vi.advanceTimersByTimeAsync(0);await vi.advanceTimersByTimeAsync(6000);
  expect(f.frames()).toHaveLength(1);expect(f.controller.state.camera).toBe('running');
  pending.resolve(json({sequence:7,acknowledgment:'processed',stored:false,reason:'duplicate'}));await vi.advanceTimersByTimeAsync(0);
  f.fetcher.mockImplementationOnce(async()=>json({detail:'Processing is busy.'},429));
  await vi.advanceTimersByTimeAsync(1000);
  expect(f.controller.state.dropped).toBe(1);expect(f.frames()).toHaveLength(2);
  await vi.advanceTimersByTimeAsync(1000);
  const last=f.frames()[2][1]!.body as FormData;
  // A fresh sample (new sequence, sampled within the last interval), never a retried old JPEG.
  expect(last.get('sequence')).toBe('9');expect(Number(last.get('sampled_at'))).toBeGreaterThan(Date.now()/1000-1);
  expect(f.controller.state.stored).toBe(1);f.controller.dispose();
});

it('records and asks repeatedly while video/uploads continue; speaks only with a local voice',async()=>{
  const f=fixture();await f.controller.start();await vi.advanceTimersByTimeAsync(0);
  for(let n=0;n<2;n++) {
    await f.controller.record();expect(f.controller.state.voice).toBe('recording');
    await vi.advanceTimersByTimeAsync(1000);expect(f.controller.state.camera).toBe('running');
    expect(f.video.srcObject).toBe(f.camera.media);f.controller.stopRecording();
    expect(f.microphones[n].track.stop).toHaveBeenCalled();expect(f.controller.state.voice).toBe('ready');
    await f.controller.ask();expect(f.controller.state.answer?.answer).toBe('Fixture answer.');
    const body=f.asks()[n][1]!.body as FormData;
    expect(body.get('mode')).toBe('current');expect(body.has('image')).toBe(false);expect((body.get('audio') as File).name).toBe('question.webm');
    expect(f.controller.state.voice).toBe('idle');
  }
  expect(f.media.mock.calls.filter(([c])=>!!c.video)).toHaveLength(1);
  expect(speak).toHaveBeenCalledTimes(2);expect(speak.mock.calls[0][0].voice.localService).toBe(true);
  f.controller.dispose();expect(cancelSpeech).toHaveBeenCalled();
});

it('stops expired/unauthorized sessions and ignores late answers',async()=>{
  const f=fixture();await f.controller.start();await vi.advanceTimersByTimeAsync(0);
  await f.controller.record();f.controller.stopRecording();const pending=deferred<Response>();
  f.fetcher.mockImplementationOnce(()=>pending.promise);
  const asking=f.controller.ask();await vi.advanceTimersByTimeAsync(0);
  await vi.advanceTimersByTimeAsync(1000);
  expect(f.frames()).toHaveLength(2);expect(f.controller.state.voice).toBe('asking');
  expect(f.camera.track.stop).not.toHaveBeenCalled();
  f.controller.stop();
  pending.resolve(json({question:'Late',answer:'Must not speak',evidence_mode:'current',frame_id:107,sampled_at:new Date().toISOString()}));await asking;
  expect(f.controller.state.answer).toBeUndefined();expect(speak).not.toHaveBeenCalled();
  f.fetcher.mockImplementationOnce(async()=>json({detail:'Session unavailable'},401));
  await f.controller.start();expect(f.controller.state.camera).toBe('stopped');expect(f.controller.state.error).toMatch(/expired or access denied/);
  expect(f.unavailable).toHaveBeenCalledWith(expect.stringMatching(/expired or access denied/));
  f.controller.dispose();
});

it('releases devices on the known expiry deadline, including microphone capture',async()=>{
  const f=fixture();f.fetcher.mockImplementationOnce(async()=>json({protocol:'1.0',last_sequence:6,expires_at:new Date(Date.now()+1500).toISOString()}));
  await f.controller.start();await vi.advanceTimersByTimeAsync(0);await f.controller.record();
  await vi.advanceTimersByTimeAsync(1500);
  expect(f.controller.state.camera).toBe('stopped');expect(f.controller.state.error).toMatch(/Session expired/);
  expect(f.camera.track.stop).toHaveBeenCalled();expect(f.microphones[0].track.stop).toHaveBeenCalled();
  expect(f.unavailable).toHaveBeenCalledWith(expect.stringMatching(/Session expired/));
  f.controller.dispose();
});

it('does not send known stale evidence and reports server freshness/busy errors without audio retries',async()=>{
  const f=fixture();await f.controller.start();await vi.advanceTimersByTimeAsync(0);
  f.fetcher.mockImplementation(async()=>json({sequence:0,acknowledgment:'bad'}));
  // Keep time beyond freshness without scheduling another frame upload.
  vi.setSystemTime(Date.now()+6000);
  await f.controller.record();f.controller.stopRecording();await f.controller.ask();
  expect(f.asks()).toHaveLength(0);expect(f.controller.state.error).toMatch(/No recently checked camera view/);
  f.controller.state={...f.controller.state,storedAt:new Date().toISOString()};
  f.fetcher.mockImplementationOnce(async()=>json({detail:'No fresh evidence'},404));
  await f.controller.ask();expect(f.asks()).toHaveLength(1);expect(f.controller.state.error).toMatch(/after transcription/);
  f.fetcher.mockImplementationOnce(async()=>json({detail:'Processing is busy.'},429));
  await f.controller.ask();expect(f.asks()).toHaveLength(2);expect(f.controller.state.voice).toBe('ready');
  expect(f.controller.state.error).toMatch(/Backend busy/);f.controller.dispose();
});

it('releases late permission grants after stop/cancel and reports camera denial',async()=>{
  const f=fixture(),cameraPermission=deferred<MediaStream>();f.media.mockImplementationOnce(()=>cameraPermission.promise);
  const starting=f.controller.start();await vi.advanceTimersByTimeAsync(0);f.controller.stop();
  cameraPermission.resolve(f.camera.media);await starting;expect(f.camera.track.stop).toHaveBeenCalled();expect(f.video.srcObject).toBeNull();
  f.media.mockRejectedValueOnce(new DOMException('Fixture denial','NotAllowedError'));
  await f.controller.start();expect(f.controller.state.error).toMatch(/Camera permission denied/);
  await f.controller.start();await vi.advanceTimersByTimeAsync(0);
  const micPermission=deferred<MediaStream>(),mic=stream('audio');f.media.mockImplementationOnce(()=>micPermission.promise);
  const recording=f.controller.record();f.controller.cancelQuestion();micPermission.resolve(mic.media);await recording;
  expect(mic.track.stop).toHaveBeenCalled();expect(f.controller.state.camera).toBe('running');f.controller.dispose();
});

it('requires consent and explicit start, stops on tab hiding, and never auto-resumes',async()=>{
  const f=fixture(),view=render(<DesktopTesting client={f.client}/>);
  const start=screen.getByRole('button',{name:'Start desktop camera'});
  expect(start).toBeDisabled();expect(f.media).not.toHaveBeenCalled();
  fireEvent.click(screen.getByLabelText(/I consent to sending webcam/));
  await act(async()=>{fireEvent.click(start);await vi.advanceTimersByTimeAsync(0);});
  expect(f.media).toHaveBeenCalledTimes(1);
  vi.spyOn(document,'hidden','get').mockReturnValue(true);
  act(()=>document.dispatchEvent(new Event('visibilitychange')));
  expect(f.camera.track.stop).toHaveBeenCalled();expect(start).toBeEnabled();
  await act(async()=>{await vi.advanceTimersByTimeAsync(5000);});expect(f.media).toHaveBeenCalledTimes(1);
  view.unmount();f.controller.dispose();
});

it('limits recording duration while the webcam keeps running and stops at the storage cap',async()=>{
  const f=fixture();await f.controller.start();await vi.advanceTimersByTimeAsync(0);
  await f.controller.record();await vi.advanceTimersByTimeAsync(55000);
  expect(f.controller.state.voice).toBe('ready');expect(f.microphones[0].track.stop).toHaveBeenCalled();
  expect(f.controller.state.camera).toBe('running');
  f.fetcher.mockImplementationOnce(async()=>json({detail:'Demo storage limit reached.'},429));
  await vi.advanceTimersByTimeAsync(1000);
  expect(f.controller.state.camera).toBe('stopped');expect(f.controller.state.error).toMatch(/storage limit/);
  f.controller.dispose();
});

it('does not renew evidence with pixels from a stalled preview',async()=>{
  const f=fixture();await f.controller.start();await vi.advanceTimersByTimeAsync(0);
  Object.defineProperty(f.video,'currentTime',{value:Date.now()/1000,configurable:true});
  await vi.advanceTimersByTimeAsync(16000);
  expect(f.frames()).toHaveLength(1);expect(f.controller.state.processing).toMatch(/no stale sample uploaded/);
  f.controller.dispose();
});

it('releases an active camera and resets consent when authorization is replaced',async()=>{
  const f=fixture(),view=render(<DesktopTesting client={f.client}/>);
  fireEvent.click(screen.getByLabelText(/I consent to sending webcam/));
  await act(async()=>{fireEvent.click(screen.getByRole('button',{name:'Start desktop camera'}));await vi.advanceTimersByTimeAsync(0);});
  const replacement=new BackendSessionClient('abcdefab-1234-1234-1234-123456789abc',token,f.fetcher);
  view.rerender(<DesktopTesting client={replacement}/>);
  expect(f.camera.track.stop).toHaveBeenCalled();expect(screen.getByRole('button',{name:'Start desktop camera'})).toBeDisabled();
  expect(screen.getByLabelText('Continuous local webcam preview')).toHaveProperty('srcObject',null);
  view.unmount();f.controller.dispose();
});

it('still invalidates known session access when expiry follows a manual camera stop',async()=>{
  const f=fixture();f.fetcher.mockImplementationOnce(async()=>json({protocol:'1.0',last_sequence:6,expires_at:new Date(Date.now()+1500).toISOString()}));
  await f.controller.start();f.controller.stop();await vi.advanceTimersByTimeAsync(1500);
  expect(f.unavailable).toHaveBeenCalledTimes(1);expect(f.controller.state.error).toMatch(/Session expired/);
  f.controller.dispose();
});

it('survives isolated 503 frame analyses but stops after three in a row',async()=>{
  const f=fixture();
  const failure=async()=>json({detail:'Integration service failed. Check local dependencies and configuration.'},503);
  await f.controller.start();await vi.advanceTimersByTimeAsync(0);
  await vi.advanceTimersByTimeAsync(1000);expect(f.controller.state.stored).toBeGreaterThan(0);
  // Two failures, then success: the live session keeps running and the counter resets.
  f.fetcher.mockImplementationOnce(failure).mockImplementationOnce(failure);
  await vi.advanceTimersByTimeAsync(1000);await vi.advanceTimersByTimeAsync(1000);
  expect(f.controller.state.camera).toBe('running');expect(f.controller.state.processing).toMatch(/could not analyse one sample \(2\/3\)/);
  await vi.advanceTimersByTimeAsync(1000);expect(f.controller.state.camera).toBe('running');
  // Three consecutive failures is a real backend failure: stop with the existing explicit message.
  f.fetcher.mockImplementationOnce(failure).mockImplementationOnce(failure).mockImplementationOnce(failure);
  for(let i=0;i<3;i++)await vi.advanceTimersByTimeAsync(1000);
  expect(f.controller.state.camera).toBe('stopped');expect(f.controller.state.error).toMatch(/Frame upload failed/);
  f.controller.dispose();
});
