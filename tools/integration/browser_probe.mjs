// Uses installed Chrome/Edge and Node's WebSocket. No browser/package downloads.
// Disposable browser profile; never attaches to the user's browsing session.
import { spawn } from 'node:child_process';
import { mkdtemp, rm, readFile, writeFile, mkdir } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join, resolve, relative, isAbsolute, basename } from 'node:path';
const origin = process.env.WOL_BROWSER_ORIGIN || 'https://localhost:8443';
const profile = await mkdtemp(join(tmpdir(), 'wol-browser-'));
const chrome = spawn(process.env.WOL_BROWSER || 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  ['--headless=new',
   // Optional: the real GPU (as in the user's Chrome) instead of software rendering.
   ...(process.env.WOL_BROWSER_GPU==='1'?['--use-angle=d3d11','--enable-gpu','--ignore-gpu-blocklist']:['--disable-gpu']),
   '--no-first-run', '--no-default-browser-check',
   ...(process.env.WOL_BROWSER_FAKE_MEDIA==='1'?['--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream']:[]),
   // Real camera/microphone with permission auto-granted (supervised hardware checks only).
   ...(process.env.WOL_BROWSER_REAL_MEDIA==='1'?['--use-fake-ui-for-media-stream']:[]),
   // Optional synthetic camera from a prerecorded MJPEG/Y4M file (repeatable scenarios).
   ...(process.env.WOL_BROWSER_FAKE_VIDEO?['--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream',`--use-file-for-fake-video-capture=${process.env.WOL_BROWSER_FAKE_VIDEO}`]:[]),
   // Optional synthetic microphone: Chrome loops this WAV file as microphone input.
   ...(process.env.WOL_BROWSER_FAKE_AUDIO?[`--use-file-for-fake-audio-capture=${process.env.WOL_BROWSER_FAKE_AUDIO}`]:[]),
   '--remote-debugging-port=0', `--user-data-dir=${profile}`, 'about:blank'], {windowsHide:true});
let socket;
try {
  const endpoint = await new Promise((resolve,reject)=>{
    const timer=setTimeout(()=>reject(new Error('Browser startup timed out.')),15000);
    chrome.stderr.on('data',chunk=>{const match=String(chunk).match(/DevTools listening on (ws:\/\/\S+)/);if(match){clearTimeout(timer);resolve(match[1]);}});
    chrome.on('error',reject);
  });
  socket=new WebSocket(endpoint);
  await new Promise((resolve,reject)=>{socket.onopen=resolve;socket.onerror=reject;});
  let id=0;const pending=new Map();const events=[];
  socket.onmessage=event=>{
    const message=JSON.parse(event.data);
    if(message.id){const callback=pending.get(message.id);pending.delete(message.id);message.error?callback.reject(new Error(message.error.message)):callback.resolve(message.result);}
    else events.push(message);
  };
  const send=(method,params={},sessionId)=>new Promise((resolve,reject)=>{const request=++id;pending.set(request,{resolve,reject});socket.send(JSON.stringify({id:request,method,params,sessionId}));});
  const {targetId}=await send('Target.createTarget',{url:'about:blank'});
  const {sessionId}=await send('Target.attachToTarget',{targetId,flatten:true});
  const call=(method,params)=>send(method,params,sessionId);
  await call('Runtime.enable');await call('Network.enable');await call('Page.enable');
  if(process.env.WOL_BROWSER_WIDTH)await call('Emulation.setDeviceMetricsOverride',{width:Number(process.env.WOL_BROWSER_WIDTH),height:900,deviceScaleFactor:1,mobile:false});
  await call('Page.bringToFront');
  await call('Page.navigate',{url:origin+'/dashboard/'});
  await new Promise(resolve=>setTimeout(resolve,2000));
  if(process.env.WOL_BROWSER_AXE==='1')await call('Runtime.evaluate',{expression:await readFile(new URL('../../web/dashboard/node_modules/axe-core/axe.min.js',import.meta.url),'utf8')});
  const expression=process.env.WOL_BROWSER_EXPRESSION || `(async()=>{
    const direct=await fetch('/health').then(r=>r.status).catch(e=>e.name+': '+e.message);
    const object={fetcher:fetch,async run(){return await this.fetcher('/health').then(r=>r.status).catch(e=>e.name+': '+e.message);}};
    return {url:location.href,title:document.title,direct,objectFetch:await object.run(),text:document.body.innerText.slice(0,900)};
  })()`;
  const result=await call('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true});
  if(process.env.WOL_BROWSER_SCREENSHOT==='1'){
    const screenshot=await call('Page.captureScreenshot',{format:'png',captureBeyondViewport:true});
    const directory=new URL('../../data/audit/',import.meta.url);await mkdir(directory,{recursive:true});
    await writeFile(new URL(process.env.WOL_BROWSER_SCREENSHOT_NAME||'local-app.png',directory),Buffer.from(screenshot.data,'base64'));
  }
  // Expressions must return only sanitized diagnostics, never credentials/media.
  console.log(JSON.stringify(result.result.value ?? result.exceptionDetails,null,2));
  console.log(JSON.stringify({runtimeErrors:events.filter(e=>e.method==='Runtime.exceptionThrown').map(e=>e.params.exceptionDetails.text),
    // Method, path with session UUIDs redacted, and whether the page itself canceled it.
    networkFailures:events.filter(e=>e.method==='Network.loadingFailed').map(e=>{
      const sent=events.find(s=>s.method==='Network.requestWillBeSent'&&s.params.requestId===e.params.requestId)?.params.request;
      const path=sent?new URL(sent.url).pathname.replace(/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/gi,':id'):'unknown';
      return {error:e.params.errorText,canceled:!!e.params.canceled,method:sent?.method??'unknown',path};
    }),
    httpErrors:events.filter(e=>e.method==='Network.responseReceived'&&e.params.response.status>=400).map(e=>({status:e.params.response.status,path:new URL(e.params.response.url).pathname.replace(/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/gi,':id')}))},null,2));
} finally {
  socket?.close();chrome.kill();
  await new Promise(resolve=>chrome.once('exit',resolve));
  const within=relative(resolve(tmpdir()),resolve(profile));
  if(within&&!within.startsWith('..')&&!isAbsolute(within)&&basename(profile).startsWith('wol-browser-'))
    await rm(profile,{recursive:true,force:true,maxRetries:10,retryDelay:200}).catch(()=>{});
}
