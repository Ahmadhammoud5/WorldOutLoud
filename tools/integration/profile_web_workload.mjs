// Browser-side workload of a live session (what warms a phone), measured in installed headless Chrome.
// Phone emulation (390x844, touch, 4x CPU throttling as a rough phone proxy) with Chrome's fake camera and
// microphone. Every backend request is answered by fixtures (no AI, no real backend): this measures ONLY the
// browser's own work (camera capture, preview, privacy masking, JPEG encoding, uploads, voice detection, React).
// Not a phone temperature or battery measurement: Safari exposes neither. No downloads.
// Usage: node tools/integration/profile_web_workload.mjs <label> [seconds] [lowPower]
import { spawn } from 'node:child_process';
import { mkdtemp, rm, readFile, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join, resolve, extname } from 'node:path';

const ROOT = resolve(import.meta.dirname, '../..');
const DIST = join(ROOT, 'web/dashboard/dist');
const [label = 'run', secondsArg = '40', lowPower = ''] = process.argv.slice(2);
const SECONDS = Number(secondsArg);
const ORIGIN = 'https://192.168.50.10:8443';
const SESSION = '12345678-1234-1234-1234-123456789abc';
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.wasm': 'application/wasm', '.tflite': 'application/octet-stream' };
let frames = 0, frameBytes = 0, sequence = 0;
function api(path, method, body) {
  if (path === '/local/bootstrap') return [200, { csrf: 'fixture', network: 'lan' }];
  if (path === '/local/session') return method === 'DELETE' ? [204, null] : [201, { id: SESSION, token: 't'.repeat(43) }];
  const base = `/sessions/${SESSION}`;
  if (path === base) return [200, { protocol: '1.0', last_sequence: sequence, expires_at: new Date(Date.now() + 900000).toISOString(), detector: 'yolo26n', ocr_enabled: true, speech_voices: {} }];
  if (path === `${base}/frames` && method === 'POST') {
    frames++; frameBytes += body.length;
    const seq = Number(/name="sequence"\r\n\r\n(\d+)/.exec(body)?.[1] ?? sequence); sequence = seq;
    const sampled = Number(/name="sampled_at"\r\n\r\n([\d.]+)/.exec(body)?.[1] ?? Date.now() / 1000);
    return [200, { sequence: seq, acknowledgment: 'processed', stored: false, reason: 'duplicate', current_ready: true, sampled_at: new Date(sampled * 1000).toISOString(),
      quality: { usable: true, issue: null, sharpness: 40, baseline: 40, brightness: 120, sharpness_floor: 10 },
      privacy: { status: 'redacted', regions: 1, boxes: [[0.45, 0.2, 0.55, 0.35]] }, awareness: { status: 'active', reason: null, obstacles: [], alerts: [] } }];
  }
  if (path.startsWith(`${base}/frames`) || path === `${base}/questions` || path === `${base}/events`) return [200, []];
  if (path === `${base}/runtime`) return [200, { qwen_loaded: null, qwen_gpu_fraction: null, whisper: {}, notes: [] }];
  return [204, null];
}
const profile = await mkdtemp(join(tmpdir(), 'wol-workload-'));
const chrome = spawn(process.env.WOL_BROWSER || 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  ['--headless=new', '--no-first-run', '--no-default-browser-check', '--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream',
   '--autoplay-policy=no-user-gesture-required', '--remote-debugging-port=0', `--user-data-dir=${profile}`, 'about:blank'], { windowsHide: true });
const sleep = ms => new Promise(r => setTimeout(r, ms));
let result;
try {
  const endpoint = await new Promise((ok, fail) => { const t = setTimeout(() => fail(new Error('timeout')), 15000);
    chrome.stderr.on('data', c => { const m = String(c).match(/DevTools listening on (ws:\/\/\S+)/); if (m) { clearTimeout(t); ok(m[1]); } }); });
  const socket = new WebSocket(endpoint); await new Promise((ok, fail) => { socket.onopen = ok; socket.onerror = fail; });
  let id = 0; const pending = new Map(); const listeners = [];
  socket.onmessage = e => { const m = JSON.parse(e.data); if (m.id) { const c = pending.get(m.id); pending.delete(m.id); m.error ? c.reject(new Error(m.error.message)) : c.resolve(m.result); } else listeners.forEach(l => l(m)); };
  const send = (method, params = {}, sessionId) => new Promise((ok, fail) => { const r = ++id; pending.set(r, { resolve: ok, reject: fail }); socket.send(JSON.stringify({ id: r, method, params, sessionId })); });
  const { targetId } = await send('Target.createTarget', { url: 'about:blank' });
  const { sessionId } = await send('Target.attachToTarget', { targetId, flatten: true });
  const call = (m, p) => send(m, p, sessionId);
  const ev = async x => (await call('Runtime.evaluate', { expression: x, returnByValue: true, awaitPromise: true })).result.value;
  listeners.push(async m => {
    if (m.sessionId !== sessionId || m.method !== 'Fetch.requestPaused') return;
    const { requestId, request } = m.params, url = new URL(request.url);
    try {
      if (url.pathname.startsWith('/dashboard')) {
        const file = url.pathname === '/dashboard/' ? 'index.html' : url.pathname.slice(11);
        const data = await readFile(join(DIST, file));
        await call('Fetch.fulfillRequest', { requestId, responseCode: 200, responseHeaders: [{ name: 'Content-Type', value: TYPES[extname(file)] || 'application/octet-stream' }], body: data.toString('base64') });
        return;
      }
      const body = request.postData ?? (request.postDataEntries ? request.postDataEntries.map(e => Buffer.from(e.bytes ?? '', 'base64').toString('latin1')).join('') : '');
      const [status, value] = api(url.pathname, request.method, body);
      await call('Fetch.fulfillRequest', { requestId, responseCode: status, responseHeaders: [{ name: 'Content-Type', value: 'application/json' }],
        ...(value === null ? {} : { body: Buffer.from(JSON.stringify(value)).toString('base64') }) });
    } catch { await call('Fetch.fulfillRequest', { requestId, responseCode: 404, body: '' }).catch(() => {}); }
  });
  await call('Fetch.enable', { patterns: [{ urlPattern: `${ORIGIN}/*`, requestStage: 'Request' }] });
  await call('Emulation.setDeviceMetricsOverride', { width: 390, height: 844, deviceScaleFactor: 3, mobile: true });
  await call('Emulation.setTouchEmulationEnabled', { enabled: true, maxTouchPoints: 5 });
  await call('Emulation.setCPUThrottlingRate', { rate: 4 });
  await call('Performance.enable', { timeDomain: 'timeTicks' });
  await call('Page.enable');
  if (lowPower) await call('Page.addScriptToEvaluateOnNewDocument', { source: `try{localStorage.setItem('worldoutloud.preferences',JSON.stringify({lowPower:true}))}catch{}` });
  await call('Page.navigate', { url: `${ORIGIN}/dashboard/#home` }); await sleep(2500);
  await ev(`document.querySelector('.wl-consent input').click()`);
  await ev(`[...document.querySelectorAll('button')].find(b => /Start Camera/.test(b.textContent)).click()`);
  await sleep(6000);   // warm-up: camera, detector load, first uploads
  const metrics = async () => Object.fromEntries((await call('Performance.getMetrics')).metrics.map(m => [m.name, m.value]));
  const before = await metrics(); const f0 = frames, b0 = frameBytes;
  const fps = [];
  for (let i = 0; i < SECONDS; i += 2) {
    await sleep(2000);
    fps.push(await ev(`Number(document.querySelector('canvas.wl-preview')?.dataset.fps || 0)`));
  }
  const after = await metrics();
  const seconds = after.Timestamp - before.Timestamp;
  const track = await ev(`(() => { const v = document.querySelector('.wl-sampler video, video'); const t = v?.srcObject?.getVideoTracks?.()[0]; const s = t?.getSettings?.() || {}; return { width: s.width, height: s.height, frameRate: s.frameRate }; })()`);
  result = { label, lowPower: !!lowPower, seconds: Math.round(seconds),
    main_thread_busy_pct: Math.round(1000 * (after.TaskDuration - before.TaskDuration) / seconds) / 10,
    script_pct: Math.round(1000 * (after.ScriptDuration - before.ScriptDuration) / seconds) / 10,
    layout_style_pct: Math.round(1000 * ((after.LayoutDuration - before.LayoutDuration) + (after.RecalcStyleDuration - before.RecalcStyleDuration)) / seconds) / 10,
    js_heap_mb: Math.round(after.JSHeapUsedSize / 1e5) / 10,
    preview_fps_median: fps.sort((a, b) => a - b)[Math.floor(fps.length / 2)],
    uploads_per_s: Math.round(10 * (frames - f0) / seconds) / 10,
    upload_kb_per_s: Math.round((frameBytes - b0) / 1024 / seconds),
    upload_kb_per_frame: Math.round((frameBytes - b0) / 1024 / Math.max(1, frames - f0)),
    camera: track };
  await ev(`[...document.querySelectorAll('button')].find(b => b.textContent.includes('Stop Live'))?.click()`); await sleep(1500);
  result.after_stop = await ev(`(() => { const v = document.querySelector('video'); return { video_elements: document.querySelectorAll('video').length, stream_attached: !!v?.srcObject }; })()`);
  socket.close();
} finally { chrome.kill(); await sleep(400); await rm(profile, { recursive: true, force: true }).catch(() => {}); }
console.log(JSON.stringify(result, null, 1));
await writeFile(join(ROOT, `data/audit/web-workload-${label}.json`), JSON.stringify(result, null, 1));
