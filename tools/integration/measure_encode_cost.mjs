// Browser cost of one live sample (draw the camera frame into a canvas + JPEG 0.8 encode) per upload size,
// in installed headless Chrome with CPU throttling (phone emulation). No backend, no downloads. 2026-11-23.
// The content is a photo-like test pattern (gradients, edges and noise); real camera frames compress similarly.
// Usage: node tools/integration/measure_encode_cost.mjs [throttle=4]
import { spawn } from 'node:child_process';
import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const throttle = Number(process.argv[2] || 4);
const profile = await mkdtemp(join(tmpdir(), 'wol-encode-'));
const chrome = spawn('C:/Program Files/Google/Chrome/Application/chrome.exe', ['--headless=new', '--disable-gpu', '--no-first-run',
  '--remote-debugging-port=0', `--user-data-dir=${profile}`, 'about:blank'], { windowsHide: true });
try {
  const endpoint = await new Promise(ok => chrome.stderr.on('data', c => { const m = String(c).match(/DevTools listening on (ws:\/\/\S+)/); if (m) ok(m[1]); }));
  const socket = new WebSocket(endpoint); await new Promise(ok => { socket.onopen = ok; });
  let id = 0; const pending = new Map();
  socket.onmessage = e => { const m = JSON.parse(e.data); if (m.id) { pending.get(m.id)(m); pending.delete(m.id); } };
  const send = (method, params = {}, sessionId) => new Promise(ok => { const r = ++id; pending.set(r, ok); socket.send(JSON.stringify({ id: r, method, params, sessionId })); });
  const { result: { targetId } } = await send('Target.createTarget', { url: 'about:blank' });
  const { result: { sessionId } } = await send('Target.attachToTarget', { targetId, flatten: true });
  await send('Emulation.setCPUThrottlingRate', { rate: throttle }, sessionId);
  const expression = `(async () => {
    // A 720x1280 portrait "camera frame": gradients, edges, text-like strokes and sensor noise.
    const source = document.createElement('canvas'); source.width = 720; source.height = 1280;
    const s = source.getContext('2d'); const g = s.createLinearGradient(0, 0, 720, 1280);
    g.addColorStop(0, '#c8b496'); g.addColorStop(1, '#3c5064'); s.fillStyle = g; s.fillRect(0, 0, 720, 1280);
    for (let i = 0; i < 400; i++) { s.fillStyle = 'hsl(' + (i * 37 % 360) + ',40%,' + (20 + i % 60) + '%)'; s.fillRect((i * 97) % 720, (i * 211) % 1280, 10 + i % 90, 6 + i % 70); }
    const img = s.getImageData(0, 0, 720, 1280); for (let i = 0; i < img.data.length; i += 4) { const n = (Math.random() - 0.5) * 12; img.data[i] += n; img.data[i + 1] += n; img.data[i + 2] += n; }
    s.putImageData(img, 0, 0);
    const out = {};
    for (const [w, h] of [[405, 720], [540, 960], [720, 1280]]) {
      const times = [], sizes = [];
      for (let k = 0; k < 15; k++) {
        const t = performance.now();
        const c = document.createElement('canvas'); c.width = w; c.height = h;
        c.getContext('2d').drawImage(source, 0, 0, w, h);
        const blob = await new Promise(r => c.toBlob(r, 'image/jpeg', 0.8));
        times.push(performance.now() - t); sizes.push(blob.size);
      }
      times.sort((a, b) => a - b);
      out[w + 'x' + h] = { median_ms: Math.round(times[7]), kb: Math.round(sizes[7] / 1024), per_second_at_2_5_fps_ms: Math.round(times[7] * 2.5) };
    }
    return out;
  })()`;
  const r = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true }, sessionId);
  console.log(JSON.stringify({ cpu_throttle: throttle, ...r.result.result.value }, null, 1));
  socket.close();
} finally {
  chrome.kill(); await new Promise(r => chrome.once('exit', r));
  await rm(profile, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 }).catch(() => {});
}
