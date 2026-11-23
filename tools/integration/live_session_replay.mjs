// Live-session replay through the REAL web app, the REAL backend and the REAL models (2026-11-23).
//
// Why: the iPhone test reported many dropped frames, repeated "my view is blurry" while walking and missing
// wall/door warnings, while unit tests passed. This drives the built dashboard exactly like the phone does
// (consent, Start Camera, continuous sampling, warnings, speech) with Chrome's fake camera playing a
// prerecorded walking video (tools/integration/make_walk_video.py) and records every stage:
//   camera frames/s and resolution, uploads (status, latency, backend reason, quality, awareness, alerts),
//   the video frame each upload came from (barcode), speech requests and audio/speech playback start,
//   browser main-thread load, and laptop CPU/RAM/GPU while it runs. Stop Live is checked for cleanup.
// It is a PRERECORDED-VIDEO test: not a physical iPhone, and the video is rendered from photos.
//
// Needs a running backend with a throwaway local key (WOL_TEST_KEY) and its loopback origin. No downloads;
// installed Chrome; disposable profile. Output: ignored data/audit/live-replay-<label>.json
// Usage: node tools/integration/live_session_replay.mjs <label> [seconds] [--low-power] [--cpu=2] [--video=walk-session-harsh] [--portrait]
//        [--question=path.wav]   one spoken question followed by silence; Chrome loops it as the microphone.
import { spawn } from 'node:child_process';
import { createHmac } from 'node:crypto';
import { mkdtemp, rm, readFile, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';

const args = process.argv.slice(2);
const label = args[0] || 'run';
const seconds = Number(args.find(a => /^\d+$/.test(a)) || 95);
const lowPower = args.includes('--low-power');
const portrait = args.includes('--portrait');
// Wi-Fi-like conditions (Chrome network emulation): --latency=120 adds round-trip latency (ms) with ~20 Mbit/s upload;
// --outage=30:6 cuts the network 30 s after Start for 6 s (recovery after a brief Wi-Fi drop).
const latency = Number((args.find(a => a.startsWith('--latency=')) || '--latency=0').slice(10));
const outage = (args.find(a => a.startsWith('--outage=')) || '').slice(9).split(':').map(Number).filter(Number.isFinite);
const cpu = Number((args.find(a => a.startsWith('--cpu=')) || '--cpu=2').slice(6));
const origin = process.env.WOL_BROWSER_ORIGIN || 'https://localhost:8453';
const key = process.env.WOL_TEST_KEY;
if (!key) throw new Error('WOL_TEST_KEY is required (throwaway operator key of the test backend).');
const root = resolve(new URL('../..', import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, '$1'));
const videoName = (args.find(a => a.startsWith('--video=')) || '--video=walk-session').slice(8);
const question = (args.find(a => a.startsWith('--question=')) || '').slice(11) || null;
const video = join(root, `data/audit/video/${videoName}.mjpeg`);
const meta = JSON.parse(await readFile(join(root, `data/audit/video/${videoName}.json`), 'utf8'));

// Silent microphone (16 kHz mono, 2 s): Chrome's default fake microphone beeps, which would trigger listening.
const silence = join(tmpdir(), 'wol-silence.wav');
{
  const samples = 32000, data = Buffer.alloc(44 + samples * 2);
  data.write('RIFF', 0); data.writeUInt32LE(36 + samples * 2, 4); data.write('WAVEfmt ', 8); data.writeUInt32LE(16, 16);
  data.writeUInt16LE(1, 20); data.writeUInt16LE(1, 22); data.writeUInt32LE(16000, 24); data.writeUInt32LE(32000, 28);
  data.writeUInt16LE(2, 32); data.writeUInt16LE(16, 34); data.write('data', 36); data.writeUInt32LE(samples * 2, 40);
  await writeFile(silence, data);
}

// Laptop resources: backend + Ollama process CPU/RAM every second (PowerShell), GPU every second (nvidia-smi).
const sampler = spawn('powershell', ['-NoProfile', '-Command', `
  $backend = (Get-NetTCPConnection -LocalPort ${new URL(origin).port} -State Listen | Select-Object -First 1).OwningProcess
  $cores = [Environment]::ProcessorCount
  $last = @{}
  while ($true) {
    $now = Get-Date
    foreach ($p in @(Get-Process -Id $backend -ErrorAction SilentlyContinue) + @(Get-Process llama-server,ollama -ErrorAction SilentlyContinue)) {
      $prev = $last[$p.Id]
      if ($prev) { $cpu = 100 * ($p.CPU - $prev.CPU) / (($now - $prev.At).TotalSeconds * $cores) } else { $cpu = $null }
      $last[$p.Id] = @{CPU = $p.CPU; At = $now}
      if ($cpu -ne $null) { Write-Output ("P {0} {1} {2:N1} {3:N0}" -f $now.ToString('HH:mm:ss.fff'), $p.ProcessName, $cpu, ($p.WorkingSet64 / 1MB)) }
    }
    $os = Get-CimInstance Win32_OperatingSystem
    Write-Output ("M {0} {1:N0}" -f $now.ToString('HH:mm:ss.fff'), ($os.FreePhysicalMemory / 1KB))
    Start-Sleep -Milliseconds 1000
  }`], { windowsHide: true });
const gpu = spawn('nvidia-smi', ['--query-gpu=utilization.gpu,memory.used', '--format=csv,noheader,nounits', '-l', '1'], { windowsHide: true });
const resources = { process: [], free_ram_mb: [], gpu: [] };
sampler.stdout.on('data', chunk => String(chunk).split(/\r?\n/).forEach(line => {
  const p = line.match(/^P (\S+) (\S+) ([\d.,]+) ([\d,]+)/); if (p) resources.process.push({ name: p[2], cpu: Number(p[3].replace(',', '.')), rss_mb: Number(p[4].replace(/,/g, '')) });
  const m = line.match(/^M (\S+) ([\d,]+)/); if (m) resources.free_ram_mb.push(Number(m[2].replace(/,/g, '')));
}));
gpu.stdout.on('data', chunk => String(chunk).split(/\r?\n/).forEach(line => {
  const g = line.match(/^(\d+), (\d+)/); if (g) resources.gpu.push({ util: Number(g[1]), mem_mb: Number(g[2]) });
}));

const INSTRUMENT = `(() => {
  const log = window.__wol = { uploads: [], speech: [], plays: [], synth: [], videoFrames: 0, track: null, tracks: [] };
  const now = () => performance.now();
  // Phone emulation: coarse pointer (touch) and a back camera reporting facingMode "environment", as iPhone Safari does.
  const mm = window.matchMedia.bind(window);
  window.matchMedia = q => /pointer:\\s*coarse/.test(q) ? { matches: true, media: q, onchange: null, addListener() {}, removeListener() {},
    addEventListener() {}, removeEventListener() {}, dispatchEvent() { return false; } } : mm(q);
  const settings = MediaStreamTrack.prototype.getSettings;
  MediaStreamTrack.prototype.getSettings = function () { const s = settings.call(this); return this.kind === 'video' ? { ...s, facingMode: 'environment' } : s; };
  const gum = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
  navigator.mediaDevices.getUserMedia = async constraints => {
    // --portrait: iOS Safari held upright answers the app's 1280x720 request with 720x1280 frames; Chrome's fake
    // camera would crop a portrait video to the requested landscape shape instead, so the request is swapped here.
    if (window.__wolPortrait && constraints && typeof constraints.video === 'object') {
      const v = constraints.video; constraints = { ...constraints, video: { ...v, width: v.height, height: v.width } };
    }
    const stream = await gum(constraints);
    stream.getTracks().forEach(t => log.tracks.push(t));
    const v = stream.getVideoTracks()[0]; if (v) log.track = settings.call(v);
    return stream;
  };
  // Which video frame was sampled: the barcode in the bottom-left corner of the walk video.
  let pending = null;
  const toBlob = HTMLCanvasElement.prototype.toBlob;
  HTMLCanvasElement.prototype.toBlob = function (...a) {
    try {
      if (this.width >= 320) {
        const ctx = this.getContext('2d'), s = this.height / 720, cell = 10 * s;
        let index = 0;
        for (let bit = 0; bit < ${meta.barcode.bits}; bit++) {
          const p = ctx.getImageData(Math.round((5 + bit * 10 + 5) * s), Math.round(this.height - cell), 1, 1).data;
          if (p[0] + p[1] + p[2] > 384) index |= 1 << bit;
        }
        pending = { frame: index, at: now(), w: this.width, h: this.height };
      }
    } catch { pending = null; }
    return toBlob.apply(this, a);
  };
  const original = window.fetch.bind(window);
  window.fetch = async (input, init = {}) => {
    const url = String(input && input.url || input);
    if (/\\/frames$/.test(url) && init.method === 'POST') {
      const record = { t: now(), seq: Number(init.body.get('sequence')), sampled: Number(init.body.get('sampled_at')),
                       bytes: init.body.get('image')?.size, source: pending };
      pending = null; log.uploads.push(record);
      try {
        const reply = await original(input, init);
        record.status = reply.status; record.done = now();
        reply.clone().json().then(j => {
          record.reason = j.reason ?? j.detail; record.stored = j.stored;
          if (j.quality) record.quality = { usable: j.quality.usable, issue: j.quality.issue, sharpness: j.quality.sharpness, baseline: j.quality.baseline };
          const a = j.awareness;
          if (a) { record.aw = a.status; record.aw_reason = a.reason ?? null;
                   record.alerts = (a.alerts || []).map(x => ({ id: x.id, text: x.text, kind: x.kind ?? null }));
                   record.why = a.hazard ? a.hazard.why_silent ?? null : undefined;
                   record.obstacles = (a.obstacles || []).map(o => o.label); }
          if (j.timings_ms) { record.server_ms = j.timings_ms.total; record.timings = j.timings_ms; }
          if (j.quality) record.issue = j.quality.issue;
          if (j.awareness && j.awareness.limited) record.limited = j.awareness.limited;
        }).catch(() => {});
        return reply;
      } catch (error) { record.error = error && error.name; record.done = now(); throw error; }
    }
    if (/\\/assistant\\/ask$/.test(url)) {
      const record = { t: now() }; (log.asks = log.asks || []).push(record);
      try { const reply = await original(input, init); record.status = reply.status; record.headers_at = now(); return reply; }
      catch (error) { record.error = error && error.name; record.done = now(); throw error; }
    }
    if (/\\/speech$/.test(url)) {
      const record = { t: now(), body: init.body }; log.speech.push(record);
      try { const reply = await original(input, init); record.status = reply.status; record.done = now(); return reply; }
      catch (error) { record.error = error && error.name; record.done = now(); throw error; }
    }
    return original(input, init);
  };
  const play = HTMLMediaElement.prototype.play;
  HTMLMediaElement.prototype.play = function (...a) {
    if (this instanceof HTMLAudioElement) log.plays.push({ t: now() });
    return play.apply(this, a);
  };
  if (window.speechSynthesis) {
    const speak = window.speechSynthesis.speak.bind(window.speechSynthesis);
    window.speechSynthesis.speak = u => { log.synth.push({ t: now(), text: String(u.text).slice(0, 120) }); return speak(u); };
  }
  // Supervisor preview once a second: shown frames/s, frames HELD (not shown) and its state.
  log.preview = [];
  setInterval(() => { const c = document.querySelector('canvas.wl-preview');
    log.preview.push({ t: now(), fps: c ? Number(c.dataset.fps || 0) : null, held: c ? Number(c.dataset.held || 0) : null, mosaic: c ? Number(c.dataset.mosaic || 0) : null,
                       hidden: c ? c.hidden : null, frames: log.videoFrames }); }, 1000);
  // Camera frames actually delivered to the page's video element.
  setInterval(() => document.querySelectorAll('video').forEach(v => {
    if (v.__counted || !v.requestVideoFrameCallback) return; v.__counted = true;
    const tick = () => { log.videoFrames++; v.requestVideoFrameCallback(tick); }; v.requestVideoFrameCallback(tick);
  }), 250);
})();`;

const profile = await mkdtemp(join(tmpdir(), 'wol-replay-'));
const chrome = spawn(process.env.WOL_BROWSER || 'C:/Program Files/Google/Chrome/Application/chrome.exe', [
  '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check', '--autoplay-policy=no-user-gesture-required',
  '--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream', `--use-file-for-fake-video-capture=${video}`,
  `--use-file-for-fake-audio-capture=${question || silence}`, '--remote-debugging-port=0', `--user-data-dir=${profile}`, 'about:blank'], { windowsHide: true });
let socket;
const result = { label, seconds, low_power: lowPower, portrait, latency_ms: latency, outage: outage.length === 2 ? { at_s: outage[0], for_s: outage[1] } : null, cpu_throttle: cpu, question: question ? 'looped spoken question' : null,
  video: { name: videoName, fps: meta.fps, seconds: meta.seconds, frames: meta.frames } };
try {
  const endpoint = await new Promise((ok, fail) => {
    const timer = setTimeout(() => fail(new Error('Browser startup timed out.')), 15000);
    chrome.stderr.on('data', chunk => { const m = String(chunk).match(/DevTools listening on (ws:\/\/\S+)/); if (m) { clearTimeout(timer); ok(m[1]); } });
  });
  socket = new WebSocket(endpoint);
  await new Promise((ok, fail) => { socket.onopen = ok; socket.onerror = fail; });
  let id = 0; const pending = new Map(); const events = [];
  socket.onmessage = e => { const m = JSON.parse(e.data); if (m.id) { const c = pending.get(m.id); pending.delete(m.id); m.error ? c.fail(new Error(m.error.message)) : c.ok(m.result); } else events.push(m); };
  const send = (method, params = {}, sessionId) => new Promise((ok, fail) => { const r = ++id; pending.set(r, { ok, fail }); socket.send(JSON.stringify({ id: r, method, params, sessionId })); });
  const { targetId } = await send('Target.createTarget', { url: 'about:blank' });
  const { sessionId } = await send('Target.attachToTarget', { targetId, flatten: true });
  const call = (method, params) => send(method, params, sessionId);
  const evaluate = async expression => (await call('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true })).result.value;
  await call('Runtime.enable'); await call('Page.enable'); await call('Performance.enable');
  await call('Emulation.setDeviceMetricsOverride', { width: 390, height: 844, deviceScaleFactor: 3, mobile: true });
  await call('Emulation.setTouchEmulationEnabled', { enabled: true, maxTouchPoints: 5 });
  if (cpu > 1) await call('Emulation.setCPUThrottlingRate', { rate: cpu });
  if (portrait) await call('Page.addScriptToEvaluateOnNewDocument', { source: 'window.__wolPortrait = true;' });
  await call('Page.addScriptToEvaluateOnNewDocument', { source: INSTRUMENT });
  if (lowPower) await call('Page.addScriptToEvaluateOnNewDocument', { source: `try { const k='worldoutloud.preferences'; localStorage.setItem(k, JSON.stringify({ ...JSON.parse(localStorage.getItem(k) || '{}'), lowPower: true })); } catch {}` });
  const stamp = Math.floor(Date.now() / 1000);
  const code = `${stamp}.${createHmac('sha256', key).update(`local-launch:${origin}:${stamp}`).digest('hex')}`;
  await call('Page.navigate', { url: `${origin}/dashboard/#local=${code}` });
  await new Promise(r => setTimeout(r, 4000));
  await evaluate(`document.querySelector('.wl-consent input')?.click()`);
  const before = await call('Performance.getMetrics');
  await evaluate(`[...document.querySelectorAll('button')].find(b => /Start Camera/.test(b.textContent)).click()`);
  const started = Date.now();
  const startedPerf = await evaluate('performance.now()');
  const conditions = offline => ({ offline, latency, downloadThroughput: latency ? 2.5e6 : -1, uploadThroughput: latency ? 2.5e6 : -1 });
  if (latency) { await call('Network.enable'); await call('Network.emulateNetworkConditions', conditions(false)); }
  if (outage.length === 2) {
    await call('Network.enable');
    setTimeout(() => { result.outage_started_perf_ms = startedPerf + outage[0] * 1000; void call('Network.emulateNetworkConditions', conditions(true)); }, outage[0] * 1000);
    setTimeout(() => { void call('Network.emulateNetworkConditions', conditions(false)); }, (outage[0] + outage[1]) * 1000);
  }
  await new Promise(r => setTimeout(r, seconds * 1000));
  const after = await call('Performance.getMetrics');
  const log = await evaluate(`JSON.stringify({ ...window.__wol, tracks: undefined, liveTracks: window.__wol.tracks.filter(t => t.readyState === 'live').length })`);
  await evaluate(`[...document.querySelectorAll('button')].find(b => /Stop Live/.test(b.textContent))?.click()`);
  await new Promise(r => setTimeout(r, 2500));
  const cleanup = await evaluate(`({ liveTracks: window.__wol.tracks.filter(t => t.readyState === 'live').length, videos: document.querySelectorAll('video').length,
    videoWithStream: [...document.querySelectorAll('video')].filter(v => v.srcObject).length })`);
  const metric = (set, name) => set.metrics.find(m => m.name === name)?.value ?? 0;
  const wall = (Date.now() - started) / 1000 - 2.5;
  Object.assign(result, JSON.parse(log), {
    started_perf_ms: startedPerf,
    browser: { main_thread_busy_pct: Math.round(1000 * (metric(after, 'TaskDuration') - metric(before, 'TaskDuration')) / wall) / 10,
               script_pct: Math.round(1000 * (metric(after, 'ScriptDuration') - metric(before, 'ScriptDuration')) / wall) / 10,
               js_heap_mb: Math.round(metric(after, 'JSHeapUsedSize') / 2 ** 20) },
    cleanup, runtime_errors: events.filter(e => e.method === 'Runtime.exceptionThrown').map(e => e.params.exceptionDetails.text).slice(0, 5),
    // The app's speech log ("[WorldOutLoud speech] text | outcome"), with page time.
    speech_log: events.filter(e => e.method === 'Runtime.consoleAPICalled' && e.params.args?.[0]?.value === '[WorldOutLoud speech]')
      .map(e => ({ t: e.params.timestamp, text: String(e.params.args[1]?.value).slice(0, 80), outcome: String(e.params.args[3]?.value) })),
    resources,
  });
} finally {
  socket?.close(); chrome.kill(); sampler.kill(); gpu.kill();
  await new Promise(r => chrome.once('exit', r));
  await rm(profile, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 }).catch(() => {});
}
const out = join(root, `data/audit/live-replay-${label}.json`);
await writeFile(out, JSON.stringify(result));
console.log('written', out, 'uploads', result.uploads?.length, 'speech', result.speech?.length);
