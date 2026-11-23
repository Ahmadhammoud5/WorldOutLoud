import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import App from '../App';
import { LocalWorkspace } from '../LocalWorkspace';
import { BackendSessionClient } from '../services/backendServices';
import { DesktopTestingController } from '../services/desktopTesting';
import { loadPreferences, savePreferences, DEFAULT_PREFERENCES } from '../services/preferences';

afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); vi.restoreAllMocks(); history.replaceState(null, '', '/'); localStorage.clear(); });
const json = (value: unknown, status = 200) => new Response(JSON.stringify(value), { status, headers: { 'Content-Type': 'application/json' } });

it('navigates between the five screens, moves focus to each heading and marks the current one', async () => {
  vi.stubGlobal('fetch', vi.fn());
  render(<App/>);
  const nav = screen.getByRole('navigation', { name: 'Main navigation' });
  expect(screen.getByRole('link', { name: 'Home' })).toHaveAttribute('aria-current', 'page');
  for (const [link, heading] of [['Voice', 'Voice'], ['Memory', 'Visual memory'], ['Help', 'Help'], ['Settings', 'Settings'], ['Home', 'Hello!']]) {
    fireEvent.click(screen.getByRole('link', { name: link }));
    const title = await screen.findByRole('heading', { level: 1, name: heading });
    await waitFor(() => expect(title).toHaveFocus());
    expect(screen.getByRole('link', { name: link })).toHaveAttribute('aria-current', 'page');
  }
  expect(nav.querySelectorAll('a')).toHaveLength(5);
  // Memory never shows sample data without a live session.
  fireEvent.click(screen.getByRole('link', { name: 'Memory' }));
  expect(screen.getByText(/exists only during a live session/)).toBeInTheDocument();
});

it('has no axe violations on any screen (start state)', async () => {
  const axe = (await import('axe-core')).default;
  vi.stubGlobal('fetch', vi.fn());
  const { container } = render(<App/>);
  for (const link of ['Home', 'Voice', 'Memory', 'Help', 'Settings']) {
    fireEvent.click(screen.getByRole('link', { name: link }));
    const result = await axe.run(container, { rules: { 'color-contrast': { enabled: false } } });
    expect(result.violations.map(v => `${link} ${v.id}: ${v.nodes.length}`)).toEqual([]);
  }
});

it('settings are real: screen-reader mode, theme and text size persist per browser and apply to the page', async () => {
  vi.stubGlobal('fetch', vi.fn());
  render(<App/>);
  fireEvent.click(screen.getByRole('link', { name: 'Settings' }));
  fireEvent.click(screen.getByRole('switch', { name: 'Screen-reader mode' }));
  expect(screen.getByRole('switch', { name: 'Speak answers aloud' })).toBeDisabled();
  fireEvent.click(screen.getByRole('radio', { name: 'Dark' }));
  fireEvent.click(screen.getByRole('radio', { name: 'Extra large' }));
  expect(document.documentElement.dataset.theme).toBe('dark');
  expect(document.documentElement.dataset.text).toBe('xlarge');
  expect(loadPreferences()).toMatchObject({ screenReader: true, theme: 'dark', textSize: 'xlarge' });
  // Without a session, the language changes locally (nothing to confirm with the backend).
  fireEvent.click(screen.getByRole('radio', { name: 'Français' }));
  expect(await screen.findByRole('heading', { level: 1, name: 'Réglages' })).toBeInTheDocument();
  expect(document.documentElement.lang).toBe('fr');
});

it('ignores corrupted stored preferences', () => {
  localStorage.setItem('worldoutloud.preferences', JSON.stringify({ language: 'de', theme: 7, screenReader: 'yes', handsFree: false }));
  expect(loadPreferences()).toEqual({ ...DEFAULT_PREFERENCES, handsFree: false });
  savePreferences({ ...DEFAULT_PREFERENCES, language: 'ar' });
  expect(loadPreferences().language).toBe('ar');
});

it('a phone on the Wi-Fi pairs with the six-digit laptop code, then can start', async () => {
  vi.stubGlobal('location', new URL('https://192.168.1.20:8443/dashboard/'));
  vi.stubGlobal('isSecureContext', true);
  const fetcher = vi.fn(async (path: RequestInfo | URL, init?: RequestInit) => {
    const headers = (init?.headers ?? {}) as Record<string, string>;
    if (String(path) === '/local/bootstrap' && (init?.method ?? 'GET') === 'GET') return json({ detail: 'Not paired' }, 401);
    if (String(path) === '/local/bootstrap' && headers['X-WOL-Pair'] === '482913') return json({ csrf: 'phone-csrf' });
    if (String(path) === '/local/bootstrap') return json({ detail: 'Pairing code is wrong or expired.' }, 401);
    return json({});
  });
  vi.stubGlobal('fetch', fetcher);
  render(<LocalWorkspace advanced={vi.fn()} demo={vi.fn()}/>);
  const input = await screen.findByLabelText('Pairing code');
  expect(screen.queryByRole('button', { name: 'Start Camera' })).toBeNull();
  fireEvent.change(input, { target: { value: '111111' } });
  fireEvent.click(screen.getByRole('button', { name: 'Pair' }));
  expect(await screen.findByRole('alert')).toHaveTextContent(/wrong or expired/);
  fireEvent.change(input, { target: { value: '48-29 13' } });
  expect(input).toHaveValue('482913');
  fireEvent.click(screen.getByRole('button', { name: 'Pair' }));
  expect(await screen.findByText('Phone paired. You can start the camera.')).toBeInTheDocument();
  const pairCall = fetcher.mock.calls.find(([, init]) => ((init?.headers ?? {}) as Record<string, string>)['X-WOL-Pair'] === '482913')!;
  expect(pairCall[1]).toMatchObject({ method: 'POST', credentials: 'same-origin', headers: { 'X-WOL-Local': '1' } });
  expect(screen.getByRole('button', { name: 'Start Camera' })).toBeDisabled();   // consent still required
  fireEvent.click(screen.getByRole('checkbox'));
  expect(screen.getByRole('button', { name: 'Start Camera' })).toBeEnabled();
  // The laptop-only phone panel is not offered on the phone itself.
  fireEvent.click(screen.getByRole('link', { name: 'Settings' }));
  expect(screen.queryByRole('heading', { name: 'Use your phone' })).toBeNull();
});

it('explains why the camera cannot work on an untrusted (insecure) phone page', async () => {
  vi.stubGlobal('location', new URL('http://192.168.1.20:8443/dashboard/'));
  vi.stubGlobal('isSecureContext', false);
  vi.stubGlobal('fetch', vi.fn(async () => json({ csrf: 'x' })));
  render(<LocalWorkspace advanced={vi.fn()} demo={vi.fn()}/>);
  expect(await screen.findByText(/not a secure \(trusted HTTPS\) page/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole('checkbox'));
  expect(screen.getByRole('button', { name: 'Start Camera' })).toBeDisabled();
});

it('the laptop shows the phone address and pairing code only from the running backend', async () => {
  vi.stubGlobal('fetch', vi.fn(async (path: RequestInfo | URL) => String(path) === '/local/pairing'
    ? json({ url: 'https://192.168.1.20:8443/dashboard/', code: '482913', expires_in: 840, certificate_url: 'https://192.168.1.20:8443/local/ca.crt' })
    : json({})));
  render(<App/>);
  fireEvent.click(screen.getByRole('link', { name: 'Settings' }));
  fireEvent.click(screen.getByRole('button', { name: 'Show phone address and pairing code' }));
  expect(await screen.findByText('https://192.168.1.20:8443/dashboard/')).toBeInTheDocument();
  expect(screen.getByLabelText('4 8 2 9 1 3')).toHaveTextContent('482 913');
});

it('asks for the rear camera on phones and survives a brief Wi-Fi drop, then reports the lost connection', async () => {
  vi.useFakeTimers();
  vi.stubGlobal('isSecureContext', true); vi.stubGlobal('location', new URL('https://192.168.1.20:8443/dashboard/'));
  vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue(undefined);
  vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(() => {});
  vi.spyOn(HTMLMediaElement.prototype, 'readyState', 'get').mockReturnValue(2);
  vi.spyOn(HTMLMediaElement.prototype, 'currentTime', 'get').mockImplementation(() => Date.now() / 1000);
  vi.spyOn(HTMLVideoElement.prototype, 'videoWidth', 'get').mockReturnValue(720);
  vi.spyOn(HTMLVideoElement.prototype, 'videoHeight', 'get').mockReturnValue(1280);
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue({ drawImage: vi.fn() } as unknown as CanvasRenderingContext2D);
  vi.spyOn(HTMLCanvasElement.prototype, 'toBlob').mockImplementation(callback => callback(new Blob(['pixels'], { type: 'image/jpeg' })));
  const camera = { stop: vi.fn(), onended: null, muted: false };
  const getUserMedia = vi.fn(async () => ({ getTracks: () => [camera], getVideoTracks: () => [camera], getAudioTracks: () => [] }) as unknown as MediaStream);
  vi.stubGlobal('navigator', { mediaDevices: { getUserMedia } });
  let offline = false;
  const fetcher = vi.fn(async (path: RequestInfo | URL, init?: RequestInit) => {
    if (String(path).endsWith('/frames')) {
      if (offline) throw new TypeError('Failed to fetch');
      const body = init!.body as FormData;
      return json({ sequence: Number(body.get('sequence')), acknowledgment: 'processed', stored: false, reason: 'duplicate', current_ready: true,
        sampled_at: new Date(Number(body.get('sampled_at')) * 1000).toISOString() });
    }
    return json({ protocol: '1.0', last_sequence: 0, expires_at: new Date(Date.now() + 900000).toISOString() });
  });
  const states: string[] = [];
  const controller = new DesktopTestingController(new BackendSessionClient('12345678-1234-1234-1234-123456789abc', 't'.repeat(43), fetcher),
    document.createElement('video'), state => states.push(`${state.camera}/${state.connection ?? '-'}`));
  await controller.start(); await vi.advanceTimersByTimeAsync(10);
  expect((getUserMedia.mock.calls[0] as unknown as [MediaStreamConstraints])[0].video).toMatchObject({ facingMode: { ideal: 'environment' } });
  await vi.advanceTimersByTimeAsync(1000);
  expect(controller.state.processed).toBeGreaterThan(0);
  // A short drop: the camera stays on and uploads resume with new pixels.
  offline = true; await vi.advanceTimersByTimeAsync(2500);
  expect(controller.state.camera).toBe('running'); expect(controller.state.connection).toBe('lost');
  offline = false; await vi.advanceTimersByTimeAsync(2500);
  expect(controller.state.connection).toBe('ok');
  // A long drop ends Live honestly (no misleading "camera active" state).
  offline = true; await act(async () => { await vi.advanceTimersByTimeAsync(30000); });
  expect(controller.state.camera).toBe('stopped'); expect(controller.state.connection).toBe('lost');
  expect(controller.state.error).toMatch(/Connection to the laptop was lost/);
  expect(camera.stop).toHaveBeenCalled();
  controller.dispose();
});
