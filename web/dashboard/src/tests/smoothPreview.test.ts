import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { SmoothPreview, blurBox, BLUR_CELLS, estimateShift, THUMB_W, THUMB_H } from '../services/smoothPreview';

vi.mock('@mediapipe/tasks-vision', () => ({ FilesetResolver: { forVisionTasks: () => Promise.reject(new Error('missing wasm')) }, FaceDetector: {} }));

// Fixture canvas context recording draw calls: no real camera, detector or model.
function setup(detect: () => unknown) {
  const calls: string[] = [];
  const context = { drawImage: () => calls.push('frame'), fillRect: (...a: number[]) => calls.push(`mask ${a.map(Math.round).join(',')}`), fillStyle: '', clearRect: () => {} };
  const canvas = { width: 0, height: 0, getContext: () => context } as unknown as HTMLCanvasElement;
  const video = { readyState: 4, videoWidth: 1280, videoHeight: 720 } as unknown as HTMLVideoElement;
  const preview = new SmoothPreview(video, canvas);
  Object.assign(preview, { detector: { detectForVideo: detect, close() {} }, running: true });
  return { preview, calls, tick: () => (preview as unknown as { loop: () => void }).loop() };
}

beforeEach(() => { vi.stubGlobal('requestAnimationFrame', () => 1); vi.stubGlobal('cancelAnimationFrame', () => {}); });
afterEach(() => vi.unstubAllGlobals());

it('draws each frame only together with masks for on-device faces and recent server regions', () => {
  const { preview, calls, tick } = setup(() => ({ detections: [{ boundingBox: { originX: 100, originY: 100, width: 80, height: 80 } }] }));
  preview.server = { boxes: [[0.5, 0.1, 0.6, 0.3]], at: Date.now() };
  tick();
  expect(calls[0]).toBe('frame');
  expect(calls.filter(c => c.startsWith('mask'))).toHaveLength(2);   // device face + server region
  expect(preview.stats.state).toBe('live');
});

it('fails closed: no unmasked frame when the detector throws or server regions are stale', () => {
  const failing = setup(() => { throw new Error('gpu lost'); });
  failing.preview.server = { boxes: [], at: Date.now() };
  failing.tick();
  // The unmasked frame is replaced before the browser can paint it (no earlier frame: plain grey).
  expect(failing.calls).toEqual(['frame', 'mask 0,0,1280,720']);
  expect(failing.preview.stats.state).toBe('detector error');
  // Server regions not refreshed for 7 s (stalled stream): the smooth preview stops; server-redacted frames are shown.
  const stale = setup(() => ({ detections: [] }));
  stale.preview.server = { boxes: [], at: Date.now() - 7000 };
  stale.tick();
  expect(stale.calls).toEqual([]);
  expect(stale.preview.stats.state).toBe('waiting for server regions');
});

// Tiny canvas used for the mosaic: records the downscale and the blocky upscale (jsdom has no 2D canvas).
function mosaicCanvas(calls: string[]) {
  const create = document.createElement.bind(document);
  vi.spyOn(document, 'createElement').mockImplementation(((tag: string) => tag === 'canvas'
    ? { width: 0, height: 0, getContext: () => ({ drawImage: () => calls.push('downscale') }) } : create(tag)) as typeof document.createElement);
}

it('keeps showing motion as a coarse mosaic with faces masked when server regions are 1.5-6 s old (slow Wi-Fi)', () => {
  const late = setup(() => ({ detections: [{ boundingBox: { originX: 100, originY: 100, width: 80, height: 80 } }] }));
  mosaicCanvas(late.calls);
  late.preview.server = { boxes: [[0.5, 0.1, 0.6, 0.3]], at: Date.now() - 3000 };
  late.tick();
  // raw frame -> downscaled -> enlarged smoothly (never shown at full detail) -> this frame's face protected on top
  // (the fixture canvas cannot blur, so the safe solid fallback is recorded).
  expect(late.calls.slice(0, 3)).toEqual(['frame', 'downscale', 'frame']);
  expect(late.calls.filter(c => c.startsWith('mask'))).toEqual(['mask 60,52,160,176']);
  expect(late.preview.stats.state).toBe('live');
  expect(late.preview.stats.mosaic).toBe(1);
});

it('reports unavailable (server preview kept) when the on-device model cannot load', async () => {
  const canvas = { getContext: () => null } as unknown as HTMLCanvasElement;
  const preview = new SmoothPreview({} as HTMLVideoElement, canvas, '/missing');
  expect(await preview.start()).toBe(false);
  expect(preview.stats.state).toBe('unavailable');
});

it('measures a camera pan between the analysed frame and the current one, and tells a different view apart', () => {
  let seed = 7; const random = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648;
  const texture = (w: number, h: number) => Array.from({ length: w * h }, () => Math.floor(random() * 255));
  const wide = texture(THUMB_W + 20, THUMB_H + 10);
  const crop = (ox: number, oy: number) => Uint8Array.from({ length: THUMB_W * THUMB_H }, (_, i) => wide[(Math.floor(i / THUMB_W) + oy) * (THUMB_W + 20) + (i % THUMB_W) + ox]);
  // The camera turned: content moved 6 px left and 2 px down in the thumbnail.
  const shift = estimateShift(crop(10, 5), crop(16, 3));
  expect([shift.dx, shift.dy, shift.error]).toEqual([-6, 2, 0]);
  expect(shift.still).toBeGreaterThan(30);
  const other = estimateShift(crop(10, 5), Uint8Array.from(texture(THUMB_W, THUMB_H)));
  expect(other.error).toBeGreaterThan(30);
});

it('moves server regions with the camera, and shows a mosaic (not a frozen frame) when the view changed', () => {
  const moving = setup(() => ({ detections: [] }));
  moving.preview.server = { boxes: [[0.5, 0.1, 0.6, 0.3]], at: Date.now(), thumb: new Uint8Array(THUMB_W * THUMB_H) };
  Object.assign(moving.preview, { measureMotion: () => ({ dx: 8, dy: 0, error: 3, still: 45 }) });
  moving.tick();
  const [x] = moving.calls[1].replace('mask ', '').split(',').map(Number);
  expect(x).toBeGreaterThan(0.6 * 1280 - 20);           // followed: drawn about 10% further right, barely widened
  expect(moving.preview.stats.motion).toContain('followed');
  const turned = setup(() => ({ detections: [] }));
  turned.preview.server = { boxes: [[0.5, 0.1, 0.6, 0.3]], at: Date.now(), thumb: new Uint8Array(THUMB_W * THUMB_H) };
  Object.assign(turned.preview, { measureMotion: () => ({ dx: 0, dy: 0, error: 62, still: 64 }) });
  mosaicCanvas(turned.calls);
  turned.tick();
  expect(turned.calls).toEqual(['frame', 'downscale', 'frame']);   // blocky mosaic of THIS frame, no stale server masks
  expect(turned.preview.stats.mosaic).toBe(1);
  expect(turned.preview.stats.held ?? 0).toBe(0);
  // jsdom without a 2D canvas: the mosaic cannot be made, so the frame is covered in grey (fail closed).
  vi.restoreAllMocks();
  const blind = setup(() => ({ detections: [] }));
  blind.preview.server = { boxes: [], at: Date.now(), thumb: new Uint8Array(THUMB_W * THUMB_H) };
  Object.assign(blind.preview, { measureMotion: () => ({ dx: 0, dy: 0, error: 62, still: 64 }) });
  blind.tick();
  expect(blind.calls).toEqual(['frame', 'mask 0,0,1280,720']);
});

it('ignores weak on-device detections (hard negatives scored at most 0.64)', () => {
  expect(new SmoothPreview({} as HTMLVideoElement, {} as HTMLCanvasElement).minConfidence).toBeGreaterThanOrEqual(0.7);
});

it('runs the on-device detector on alternate frames and keeps masking its last faces in between', () => {
  let calls = 0;
  const { preview, calls: drawn, tick } = setup(() => { calls++; return { detections: [{ boundingBox: { originX: 100, originY: 100, width: 80, height: 80 } }] }; });
  preview.server = { boxes: [], at: Date.now() };
  tick(); Object.assign(preview as unknown as { nextAllowed: number; lastShownAt: number }, { nextAllowed: 0, lastShownAt: 0 }); tick();
  expect(calls).toBe(1);
  expect(drawn.filter(c => c.startsWith('mask'))).toHaveLength(2);   // the face is masked on both frames
});

it('shows at most maxFps frames per second and nothing while off screen (phone workload)', () => {
  let calls = 0;
  const { preview, calls: drawn, tick } = setup(() => { calls++; return { detections: [] }; });
  preview.server = { boxes: [], at: Date.now() };
  preview.maxFps = 12;
  tick(); (preview as unknown as { nextAllowed: number }).nextAllowed = 0; tick();   // same instant: second frame skipped
  expect(drawn.filter(c => c === 'frame').length).toBe(1);
  Object.assign(preview as unknown as { nextAllowed: number; lastShownAt: number }, { nextAllowed: 0, lastShownAt: 0 });
  preview.paused = true; tick();
  expect(drawn.filter(c => c === 'frame').length).toBe(1);   // paused: no drawing, no detection
  expect(calls).toBe(1);
});

/** Recording 2D context for the blur's work canvases and the preview canvas. */
function recorder(canvas: { width: number; height: number }, log: unknown[][], name: string) {
  return { canvas, imageSmoothingEnabled: false, imageSmoothingQuality: 'low', fillStyle: '', shadowColor: '', shadowBlur: 0, shadowOffsetX: 0,
    globalCompositeOperation: 'source-over', save() {}, restore() {}, clearRect() {},
    drawImage: (...a: unknown[]) => log.push([name, 'draw', ...a]), fillRect: (...a: unknown[]) => log.push([name, 'fill', ...a]) };
}
function scratchCanvases(log: unknown[][]) {
  const make = (name: string) => { const c = { width: 0, height: 0 } as { width: number; height: number; getContext?: () => unknown };
    c.getContext = () => recorder(c, log, name); return c as unknown as HTMLCanvasElement; };
  return { tiny: make('tiny'), mid: make('mid'), patch: make('patch') };
}

it('blurs a face box irreversibly: only a few averages are read, and the box itself is redrawn opaque', () => {
  const log: unknown[][] = [];
  const main = { width: 1280, height: 720 } as { width: number; height: number };
  const context = recorder(main, log, 'preview') as unknown as CanvasRenderingContext2D;
  const scratch = scratchCanvases(log);
  expect(blurBox(context, 400, 200, 120, 160, scratch)).toBe(true);
  // The whole region (box plus fade band) is reduced to about BLUR_CELLS cells across the box: nothing finer is kept.
  const read = log.find(entry => entry[0] === 'tiny' && entry[1] === 'draw')!;
  expect(read[2]).toBe(main);
  expect(scratch.tiny.width * 160 / (Number(read[5]) )).toBeLessThanOrEqual(BLUR_CELLS + 0.5);
  expect(scratch.tiny.width).toBeLessThanOrEqual(BLUR_CELLS * 2);
  expect(scratch.tiny.height).toBeLessThanOrEqual(BLUR_CELLS * 2);
  // Last draw on the preview: the opaque blurred pixels exactly over the box (soft fade drawn before it, outside).
  const drawn = log.filter(entry => entry[0] === 'preview' && entry[1] === 'draw');
  expect(drawn[0][2]).toBe(scratch.patch);
  const last = drawn.at(-1)!;
  expect(last[2]).toBe(scratch.mid);
  expect(last.slice(7).map(Number)).toEqual([400, 200, 120, 160]);
});

it('falls back to a solid mask when the blur cannot be made, and clips boxes at the frame edge', () => {
  const log: unknown[][] = [];
  const main = { width: 1280, height: 720 };
  const context = recorder(main, log, 'preview') as unknown as CanvasRenderingContext2D;
  const broken = { tiny: { getContext: () => null }, mid: { getContext: () => null }, patch: { getContext: () => null } } as unknown as Parameters<typeof blurBox>[5];
  expect(blurBox(context, -30, 650, 100, 100, broken)).toBe(false);
  expect(log).toEqual([['preview', 'fill', 0, 650, 70, 70]]);
  log.length = 0;
  expect(blurBox(context, 1250, -20, 60, 90, scratchCanvases(log))).toBe(true);   // partly outside: the visible part
  const last = log.filter(entry => entry[0] === 'preview' && entry[1] === 'draw').at(-1)!;
  expect(last.slice(7).map(Number)).toEqual([1250, 0, 30, 70]);
});
