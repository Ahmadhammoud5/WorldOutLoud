import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import App from '../App';
import { LocalWorkspace } from '../LocalWorkspace';

afterEach(()=>{vi.unstubAllGlobals();vi.restoreAllMocks();history.replaceState(null,'','/');});
it('opens into the real application with explicit consent and no manual credentials or network/device calls',()=>{
  const fetcher=vi.fn();vi.stubGlobal('fetch',fetcher);
  render(<App/>);
  expect(screen.getByRole('button',{name:'Start Camera'})).toBeDisabled();
  expect(screen.queryByLabelText('Operator key')).not.toBeInTheDocument();
  expect(screen.queryByText('DEMO MODE')).not.toBeInTheDocument();expect(fetcher).not.toHaveBeenCalled();
});
it('can stop a pending session creation and ignores its late result',async()=>{
  let finish!:(value:Response)=>void;
  const pending=new Promise<Response>(resolve=>{finish=resolve;});
  const media=vi.fn();vi.stubGlobal('navigator',{mediaDevices:{getUserMedia:media}});
  const fetcher=vi.fn(async(path:RequestInfo|URL,init?:RequestInit)=>{
    if(String(path)==='/local/bootstrap')return new Response(JSON.stringify({csrf:'fixture'}));
    if(init?.method==='DELETE')return new Response(null,{status:204});
    return pending;
  });vi.stubGlobal('fetch',fetcher);
  render(<LocalWorkspace advanced={vi.fn()} demo={vi.fn()}/>);
  fireEvent.click(screen.getByRole('checkbox'));fireEvent.click(screen.getByRole('button',{name:'Start Camera'}));
  await waitFor(()=>expect(fetcher).toHaveBeenCalledTimes(2));
  fireEvent.click(screen.getByRole('button',{name:'Stop Live'}));
  await screen.findByText('Stopped. This local session and its evidence were deleted.');
  finish(new Response(JSON.stringify({id:'12345678-1234-1234-1234-123456789abc',token:'t'.repeat(43)})));
  await waitFor(()=>expect(screen.getByRole('button',{name:'Start Camera'})).toBeEnabled());
  expect(media).not.toHaveBeenCalled();expect(screen.queryByLabelText('Continuous local webcam preview')).not.toBeInTheDocument();
});
it('consumes the launcher capability, creates a local session and starts camera after consent',async()=>{
  history.replaceState(null,'','/#local=short-lived-fixture-capability');
  vi.stubGlobal('isSecureContext',true);vi.stubGlobal('location',new URL('https://localhost:8443/dashboard/#local=short-lived-fixture-capability'));
  const media=vi.fn().mockRejectedValue(new DOMException('Fixture permission denial','NotAllowedError'));
  vi.stubGlobal('navigator',{mediaDevices:{getUserMedia:media}});
  vi.spyOn(HTMLMediaElement.prototype,'pause').mockImplementation(()=>{});
  vi.stubGlobal('speechSynthesis',{cancel:vi.fn()});
  const id='12345678-1234-1234-1234-123456789abc';
  const fetcher=vi.fn(async(path:RequestInfo|URL,init?:RequestInit)=>{
    if(String(path)==='/local/bootstrap')return new Response(JSON.stringify({csrf:'csrf-fixture'}));
    if(String(path)==='/local/session'&&init?.method==='DELETE')return new Response(null,{status:204});
    if(String(path)==='/local/session')return new Response(JSON.stringify({id,token:'t'.repeat(43)}));
    return new Response(JSON.stringify({protocol:'1.0',last_sequence:0,expires_at:new Date(Date.now()+900000).toISOString()}));
  });vi.stubGlobal('fetch',fetcher);
  render(<LocalWorkspace advanced={vi.fn()} demo={vi.fn()}/>);
  fireEvent.click(screen.getByRole('checkbox'));
  fireEvent.click(screen.getByRole('button',{name:'Start Camera'}));
  await waitFor(()=>expect(media).toHaveBeenCalledTimes(1));
  expect(fetcher.mock.calls[0][1]).toMatchObject({method:'POST',credentials:'same-origin',headers:{'X-WOL-Local':'1',Authorization:'Bearer short-lived-fixture-capability'}});
  expect(fetcher.mock.calls[1][1]).toMatchObject({method:'POST',headers:{'X-WOL-CSRF':'csrf-fixture'}});
  fireEvent.click(screen.getByRole('button',{name:'Stop Live'}));
  await screen.findByText('Stopped. This local session and its evidence were deleted.');
  expect(screen.getByRole('button',{name:'Start Camera'})).toBeEnabled();
});

it('has no axe violations on the real start screen',async()=>{
  const axe=(await import('axe-core')).default;
  vi.stubGlobal('fetch',vi.fn());
  const {container}=render(<App/>);
  const result=await axe.run(container,{rules:{'color-contrast':{enabled:false}}});
  expect(result.violations.map(v=>`${v.id}: ${v.nodes.length}`)).toEqual([]);
});
