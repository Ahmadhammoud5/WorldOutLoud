// Responsive / keyboard layout check of the built web app (web/dashboard/dist) in installed headless Chrome.
// No downloads, no real backend, no AI: every backend request is answered by the FIXTURES below (clearly
// synthetic) through the DevTools Fetch domain, and Chrome's fake camera/microphone are used. Layout and
// interaction evidence only; it says nothing about recognition accuracy or real phones.
// Usage: node tools/integration/check_responsive.mjs [outputFolder]
import { spawn } from 'node:child_process';
import { mkdtemp, rm, readFile, writeFile, mkdir } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join, resolve, extname } from 'node:path';

const ROOT = resolve(import.meta.dirname, '../..');
const DIST = join(ROOT, 'web/dashboard/dist');
const OUT = resolve(process.argv[2] || join(tmpdir(), 'wol-responsive'));
const SESSION = '12345678-1234-1234-1234-123456789abc';
const VIEWPORTS = [
  { name: 'phone-360', width: 360, height: 740, mobile: true, origin: 'https://192.168.50.10:8443' },
  { name: 'phone-390', width: 390, height: 844, mobile: true, origin: 'https://192.168.50.10:8443' },
  { name: 'phone-430', width: 430, height: 932, mobile: true, origin: 'https://192.168.50.10:8443' },
  { name: 'phone-landscape-844', width: 844, height: 390, mobile: true, origin: 'https://192.168.50.10:8443' },
  { name: 'tablet-768', width: 768, height: 1024, mobile: true, origin: 'https://192.168.50.10:8443' },
  { name: 'tablet-1024', width: 1024, height: 768, mobile: true, origin: 'https://192.168.50.10:8443' },
  { name: 'laptop-1440', width: 1440, height: 900, mobile: false, origin: 'https://localhost:9443' },
];
const VIEWS = ['home', 'voice', 'memory', 'help', 'settings'];
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.wasm': 'application/wasm', '.tflite': 'application/octet-stream', '.svg': 'image/svg+xml' };
// Synthetic fixtures (never shown as real data outside this check).
let sequence = 0, frameCount = 0;
const FIXTURE_SIGNS = [{ id: 1, frame_id: null, text: 'FIXTURE ROOM 204', kind: 'room', confidence: 0.9, language: 'en', door: 'text_on_door', room_numbers: ['204'],
  first_seen: new Date().toISOString(), last_seen: new Date().toISOString() }];
function api(path, method, body) {
  if (path === '/local/bootstrap') return [200, { csrf: 'fixture-csrf', network: 'lan' }];
  if (path === '/local/session') return method === 'DELETE' ? [204, null] : [201, { id: SESSION, token: 't'.repeat(43), protocol: '1.0' }];
  if (path === '/local/pairing') return [404, { detail: 'fixture: phone access off' }];
  const base = `/sessions/${SESSION}`;
  if (path === base) return [200, { protocol: '1.0', last_sequence: sequence, expires_at: new Date(Date.now() + 900000).toISOString(), detector: 'yolo26n', ocr_enabled: true, speech_voices: {} }];
  if (path === `${base}/frames` && method === 'POST') {
    const seq = Number(/name="sequence"\r\n\r\n(\d+)/.exec(body)?.[1] ?? sequence); sequence = seq; frameCount++;
    const sampled = Number(/name="sampled_at"\r\n\r\n([\d.]+)/.exec(body)?.[1] ?? Date.now() / 1000);
    const alert = frameCount === 6 ? [{ id: 1, label: 'chair', direction: 'center', facing: 'forward', closer: false, text: 'Fixture: chair ahead.', language: 'en', priority: 'medium' }] : [];
    return [200, { sequence: seq, acknowledgment: 'processed', stored: false, reason: 'duplicate', current_ready: true, sampled_at: new Date(sampled * 1000).toISOString(),
      quality: { usable: true, issue: null, sharpness: 40, baseline: 40, brightness: 120, sharpness_floor: 10 },
      privacy: { status: 'redacted', regions: 0, boxes: [] }, awareness: { status: 'active', reason: null, obstacles: [], alerts: alert } }];
  }
  if (path.startsWith(`${base}/frames`)) return [200, []];
  if (path === `${base}/questions`) return [200, []];
  if (path === `${base}/events`) return [200, FIXTURE_SIGNS];
  if (path === `${base}/runtime`) return [200, { qwen_loaded: null, qwen_gpu_fraction: null, whisper: {}, notes: [] }];
  if (path === `${base}/language`) return [200, { language: JSON.parse(body || '{}').language, ocr_enabled: true }];
  if (path === `${base}/prepare` || path === `${base}/prefetch`) return [204, null];
  return [404, { detail: 'fixture: not handled' }];
}

const profile = await mkdtemp(join(tmpdir(), 'wol-responsive-'));
await mkdir(OUT, { recursive: true });
const chrome = spawn(process.env.WOL_BROWSER || 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  ['--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check', '--use-fake-device-for-media-stream',
   '--use-fake-ui-for-media-stream', '--autoplay-policy=no-user-gesture-required', '--remote-debugging-port=0', `--user-data-dir=${profile}`, 'about:blank'], { windowsHide: true });
const report = [];
let socket;
try {
  const endpoint = await new Promise((ok, fail) => {
    const timer = setTimeout(() => fail(new Error('Browser startup timed out.')), 15000);
    chrome.stderr.on('data', chunk => { const m = String(chunk).match(/DevTools listening on (ws:\/\/\S+)/); if (m) { clearTimeout(timer); ok(m[1]); } });
    chrome.on('error', fail);
  });
  socket = new WebSocket(endpoint);
  await new Promise((ok, fail) => { socket.onopen = ok; socket.onerror = fail; });
  let id = 0; const pending = new Map(); const listeners = [];
  socket.onmessage = event => {
    const message = JSON.parse(event.data);
    if (message.id) { const c = pending.get(message.id); pending.delete(message.id); message.error ? c.reject(new Error(message.error.message)) : c.resolve(message.result); }
    else listeners.forEach(listener => listener(message));
  };
  const send = (method, params = {}, sessionId) => new Promise((ok, fail) => { const r = ++id; pending.set(r, { resolve: ok, reject: fail }); socket.send(JSON.stringify({ id: r, method, params, sessionId })); });
  const sleep = ms => new Promise(r => setTimeout(r, ms));

  for (const viewport of VIEWPORTS) {
    sequence = 0; frameCount = 0;
    const { targetId } = await send('Target.createTarget', { url: 'about:blank' });
    const { sessionId } = await send('Target.attachToTarget', { targetId, flatten: true });
    const call = (method, params) => send(method, params, sessionId);
    const evaluate = async expression => (await call('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true })).result.value;
    listeners.length = 0;
    listeners.push(async message => {
      if (message.sessionId !== sessionId || message.method !== 'Fetch.requestPaused') return;
      const { requestId, request } = message.params; const url = new URL(request.url);
      try {
        if (url.pathname.startsWith('/dashboard')) {
          const file = url.pathname === '/dashboard/' ? 'index.html' : url.pathname.slice('/dashboard/'.length);
          const data = await readFile(join(DIST, file));
          await call('Fetch.fulfillRequest', { requestId, responseCode: 200, responseHeaders: [{ name: 'Content-Type', value: TYPES[extname(file)] || 'application/octet-stream' }], body: data.toString('base64') });
          return;
        }
        const body = request.postData ?? (request.postDataEntries ? request.postDataEntries.map(e => Buffer.from(e.bytes ?? '', 'base64').toString('latin1')).join('') : '');
        const [status, value] = api(url.pathname, request.method, body);
        await call('Fetch.fulfillRequest', { requestId, responseCode: status, responseHeaders: [{ name: 'Content-Type', value: 'application/json' }],
          ...(value === null ? {} : { body: Buffer.from(JSON.stringify(value)).toString('base64') }) });
      } catch { await call('Fetch.fulfillRequest', { requestId, responseCode: 404, body: '' }).catch(() => undefined); }
    });
    await call('Fetch.enable', { patterns: [{ urlPattern: `${viewport.origin}/*`, requestStage: 'Request' }] });
    await call('Emulation.setDeviceMetricsOverride', { width: viewport.width, height: viewport.height, deviceScaleFactor: viewport.mobile ? 2 : 1, mobile: viewport.mobile });
    if (viewport.mobile) await call('Emulation.setTouchEmulationEnabled', { enabled: true, maxTouchPoints: 5 });
    await call('Runtime.enable');
    const errors = []; listeners.push(m => { if (m.sessionId === sessionId && m.method === 'Runtime.exceptionThrown') errors.push(m.params.exceptionDetails.exception?.description?.split('\n')[0]); });
    await call('Page.enable');
    await call('Page.navigate', { url: `${viewport.origin}/dashboard/#home` });
    await sleep(1500);
    const measure = async label => {
      const result = await evaluate(`(() => {
        const vw = innerWidth, overflow = document.documentElement.scrollWidth - vw;
        const wide = [...document.querySelectorAll('.wl-app *')].filter(e => { const r = e.getBoundingClientRect(); return r.width && (r.right > vw + 1 || r.left < -1) && getComputedStyle(e).position !== 'fixed' && !e.closest('.wl-sampler,.wl-visually-hidden,.wl-skip'); })
          .slice(0, 5).map(e => e.tagName.toLowerCase() + '.' + [...e.classList].join('.'));
        const targets = [...document.querySelectorAll('.wl-app button, .wl-app a[href], .wl-app input, .wl-app select, .wl-app summary')].filter(e => {
          if (e.closest('.wl-sampler,.wl-skip,.wl-help-section,.wl-lead,p') && e.tagName === 'A') return false;
          const r = e.getBoundingClientRect(); if (!r.width || !r.height || !e.checkVisibility()) return false;
          const box = e.closest('label') ? e.closest('label').getBoundingClientRect() : r;
          return (box.height < 44 || box.width < 44) && getComputedStyle(e).visibility !== 'hidden';
        }).map(e => (e.getAttribute('aria-label') || e.textContent || e.name || e.type || '').trim().slice(0, 30) + ' ' + Math.round(e.getBoundingClientRect().width) + 'x' + Math.round(e.getBoundingClientRect().height));
        const nav = document.querySelector('.wl-nav').getBoundingClientRect();
        scrollTo(0, document.documentElement.scrollHeight);
        const focusables = [...document.querySelectorAll('.wl-main button, .wl-main a[href], .wl-main input, .wl-main summary')].filter(e => e.getBoundingClientRect().height && e.checkVisibility());
        const last = focusables.at(-1)?.getBoundingClientRect();
        const bottomNav = getComputedStyle(document.querySelector('.wl-nav')).position === 'fixed';
        const covered = bottomNav && last ? Math.round(last.bottom - document.querySelector('.wl-nav').getBoundingClientRect().top) : 0;
        scrollTo(0, 0);
        return { overflow, wide, smallTargets: targets, lastControlCoveredByNavPx: Math.max(0, covered), lastControl: (focusables.at(-1)?.textContent || '').trim().slice(0, 40), navLayout: bottomNav ? 'bottom bar' : 'sidebar',
          pill: document.querySelector('.wl-pill')?.textContent, h1: document.querySelector('h1')?.textContent };
      })()`);
      const shot = await call('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false });
      const file = join(OUT, `${viewport.name}-${label}.png`);
      await writeFile(file, Buffer.from(shot.data, 'base64'));
      report.push({ viewport: viewport.name, label, ...result, screenshot: file });
    };
    await measure('start');
    // Go live with the fake camera/microphone.
    await evaluate(`document.querySelector('.wl-consent input').click()`);
    await evaluate(`[...document.querySelectorAll('button')].find(b => /Start Camera/.test(b.textContent)).click()`);
    await sleep(4000);
    for (const view of VIEWS) {
      await evaluate(`location.hash = '#${view}'`);
      await sleep(view === 'memory' ? 1200 : 700);
      await measure(`live-${view}`);
    }
    if (viewport.name === 'phone-390') {
      // Arabic (RTL) through the live language switch, then the dark theme.
      await evaluate(`location.hash = '#settings'`); await sleep(500);
      await evaluate(`[...document.querySelectorAll('input[name=wl-settings-language]')].find(i => i.value === 'ar').click()`); await sleep(1500);
      await evaluate(`location.hash = '#home'`); await sleep(700);
      await measure('live-home-arabic');
      await evaluate(`[...document.querySelectorAll('input[name=wl-settings-language]')].find(i => i.value === 'en')?.click(); location.hash = '#settings'`); await sleep(500);
      await evaluate(`[...document.querySelectorAll('input[name=wl-settings-language]')].find(i => i.value === 'en').click()`); await sleep(1500);
      await evaluate(`document.documentElement.dataset.theme = 'dark'; location.hash = '#voice'`); await sleep(700);
      await measure('live-voice-dark');
      await evaluate(`delete document.documentElement.dataset.theme`);
    }
    if (!viewport.mobile) {
      await evaluate(`location.hash = '#home'`); await sleep(500);
      const order = [];
      await evaluate(`document.activeElement?.blur(); window.scrollTo(0,0)`);
      for (let i = 0; i < 12; i++) {
        await call('Input.dispatchKeyEvent', { type: 'keyDown', key: 'Tab', code: 'Tab', windowsVirtualKeyCode: 9 });
        await call('Input.dispatchKeyEvent', { type: 'keyUp', key: 'Tab', code: 'Tab', windowsVirtualKeyCode: 9 });
        order.push(await evaluate(`(() => { const e = document.activeElement; const s = getComputedStyle(e); return (e.getAttribute('aria-label') || e.textContent || e.tagName).trim().replace(/\\s+/g,' ').slice(0, 40) + (s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) >= 2 ? ' [focus ring]' : ' [NO RING]'); })()`));
      }
      report.push({ viewport: viewport.name, label: 'keyboard-tab-order', order });
    }
    report.push({ viewport: viewport.name, label: 'page-errors', errors: [...new Set(errors)].slice(0, 5) });
    await call('Page.navigate', { url: 'about:blank' }).catch(() => undefined);
    await send('Target.closeTarget', { targetId });
  }
} finally {
  socket?.close(); chrome.kill(); await sleep(500).catch(() => undefined); await rm(profile, { recursive: true, force: true }).catch(() => undefined);
}
function sleep(ms) { return new Promise(r => setTimeout(r, ms)); }
await writeFile(join(OUT, 'report.json'), JSON.stringify(report, null, 2));
console.log(JSON.stringify(report.map(r => r.order ? r : r.errors ? r : ({ viewport: r.viewport, label: r.label, overflow: r.overflow, wide: r.wide, small: r.smallTargets?.length, smallTargets: r.smallTargets?.slice(0, 4), covered: r.lastControlCoveredByNavPx, last: r.lastControl, nav: r.navLayout, pill: r.pill })), null, 1));
