import { describe, expect, it, vi } from 'vitest';
import { BackendSessionClient, createBackendServices } from '../services/backendServices';

const id='12345678-1234-1234-1234-123456789abc';
const token='t'.repeat(43);
describe('authorized backend adapters',()=>{
  it('calls the native default fetch without binding the client as its receiver',async()=>{
    const original=globalThis.fetch;
    globalThis.fetch=function(this:unknown){
      expect(this).not.toBeInstanceOf(BackendSessionClient);
      return Promise.resolve(new Response('{}'));
    } as typeof fetch;
    try {await new BackendSessionClient(id,token).json('',new AbortController().signal);}
    finally {globalThis.fetch=original;}
  });
  it('uses session scope, bearer headers, no cache and no redirects',async()=>{
    const fetcher=vi.fn().mockResolvedValue(new Response('[]',{headers:{'Content-Type':'application/json'}}));
    const client=new BackendSessionClient(id,token,fetcher);
    expect(await client.frames(new AbortController().signal,'100%')).toEqual([]);
    expect(fetcher).toHaveBeenCalledWith(`/sessions/${id}/frames?text=100%25`,expect.objectContaining({headers:{Authorization:`Bearer ${token}`},cache:'no-store',redirect:'error',credentials:'omit'}));
  });
  it('rejects failures and malformed data without falling back to fixtures',async()=>{
    const fetcher=vi.fn().mockResolvedValueOnce(new Response('{}',{status:401})).mockResolvedValueOnce(new Response('{}'));
    const client=new BackendSessionClient(id,token,fetcher);
    await expect(client.frames(new AbortController().signal)).rejects.toThrow('HTTP 401');
    await expect(client.frames(new AbortController().signal)).rejects.toThrow('Invalid frame');
  });
  it('preserves backend question provenance and evidence associations',async()=>{
    const row={id:1,received_at:'2026-11-13T10:00:00Z',frame_id:3,evidence_mode:'historical',response:{question:'Earlier?',answer:'A sign.',language:'en',speech_model:'Whisper',vision_model:'Qwen'}};
    const client=new BackendSessionClient(id,token,vi.fn().mockResolvedValue(new Response(JSON.stringify([row]))));
    expect(await client.questions(new AbortController().signal)).toEqual([expect.objectContaining({origin:'backend',frameId:'3',evidenceMode:'historical'})]);
  });
  it('retries busy reads within a bound but never retries deletion',async()=>{
    const fetcher=vi.fn().mockResolvedValueOnce(new Response('{}',{status:429}))
      .mockResolvedValueOnce(new Response('[]')).mockResolvedValueOnce(new Response('{}',{status:429}));
    const client=new BackendSessionClient(id,token,fetcher), signal=new AbortController().signal;
    expect(await client.frames(signal)).toEqual([]);
    await expect(client.request('',signal,{method:'DELETE'})).rejects.toThrow('HTTP 429');
    expect(fetcher).toHaveBeenCalledTimes(3);
  });
  it('requires matching authorization context and cancellation is idempotent',()=>{
    const client=new BackendSessionClient(id,token,vi.fn());
    const services=createBackendServices(client);
    expect(()=>services.liveFeed.connect(new AbortController().signal,vi.fn())).toThrow('mismatch');
    const controller=new AbortController();controller.abort();
    const close=services.liveFeed.connect(controller.signal,vi.fn(),client.context);
    close();close();
  });
});
