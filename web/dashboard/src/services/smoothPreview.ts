/**
 * Smooth, privacy-safe supervisor preview drawn locally from the camera at display rate.
 *
 * Every displayed frame is drawn and masked in ONE synchronous step (the browser cannot paint in
 * between), so unmasked camera pixels are never shown:
 *   1. faces found in THIS frame by MediaPipe BlazeFace (on-device, WebAssembly; Apache-2.0),
 *   2. the server's latest full redaction regions (YuNet + pose heads; covers small, profile and
 *      partly hidden faces BlazeFace misses), widened according to their age,
 * all covered by the same irreversible privacy blur as stored images (blurBox; solid grey if it cannot be made). Fail closed: if the detector is not loaded, throws, or the server
 * regions are older than MAX_SERVER_AGE_MS, nothing new is drawn and the caller falls back to the
 * server-redacted preview. This is a display aid only: stored/served/VLM images keep the server's
 * redaction (docs/evaluation/PRIVACY.md). Automatic face detection cannot guarantee every face is covered.
 */
export interface ServerRegions { boxes: number[][]; at: number; masks?: { source: string; score: number | null; reason: string | null }[];
  /** Grey THUMB_W x THUMB_H thumbnail of the frame the server analysed (to follow camera motion). */
  thumb?: Uint8Array }

export const THUMB_W = 80, THUMB_H = 45;
/** Small canvas for greyThumb (twice the thumbnail size; averaged 2x2 against aliasing). Kept
 * GPU-backed on purpose: the 1280x720 frame is scaled on the GPU and only 160x90 pixels are read
 * back (a CPU canvas made Chrome read back the whole frame: 7 ms per frame measured). */
export function makeThumbContext() {
  return Object.assign(document.createElement('canvas'), { width: 2 * THUMB_W, height: 2 * THUMB_H }).getContext('2d');
}
/** Luminance thumbnail of the current image of ``source`` (nothing beyond 80x45 grey is kept). */
export function greyThumb(source: CanvasImageSource, context: CanvasRenderingContext2D): Uint8Array | undefined {
  try {
    const w = 2 * THUMB_W;
    context.drawImage(source, 0, 0, w, 2 * THUMB_H);
    const data = context.getImageData(0, 0, w, 2 * THUMB_H).data, grey = new Uint8Array(THUMB_W * THUMB_H);
    const luma = (i: number) => data[i] * 77 + data[i + 1] * 150 + data[i + 2] * 29;
    for (let y = 0; y < THUMB_H; y++) for (let x = 0; x < THUMB_W; x++) {
      const i = (2 * y * w + 2 * x) * 4, j = i + w * 4;
      grey[y * THUMB_W + x] = (luma(i) + luma(i + 4) + luma(j) + luma(j + 4)) >> 10;
    }
    return grey;
  } catch { return undefined; }
}

/** Mean absolute difference of ``b`` against ``a`` shifted by (dx, dy); Infinity below 60% overlap. */
function difference(a: Uint8Array, b: Uint8Array, dx: number, dy: number) {
  let sum = 0, count = 0;
  const x0 = Math.max(0, dx), x1 = Math.min(THUMB_W, THUMB_W + dx), y0 = Math.max(0, dy), y1 = Math.min(THUMB_H, THUMB_H + dy);
  for (let y = y0; y < y1; y += 1) {
    const row = y * THUMB_W, rowA = (y - dy) * THUMB_W - dx;
    for (let x = x0; x < x1; x += 1) { const d = b[row + x] - a[rowA + x]; sum += d < 0 ? -d : d; count++; }
  }
  return count >= 0.6 * THUMB_W * THUMB_H ? sum / count : Infinity;
}

/** Global camera shift from ``before`` to ``after`` in thumbnail pixels: content at p moved to p + (dx, dy). */
export function estimateShift(before: Uint8Array, after: Uint8Array) {
  const still = difference(before, after, 0, 0);
  let best = { dx: 0, dy: 0, error: still };
  for (let dy = -8; dy <= 8; dy += 2) for (let dx = -16; dx <= 16; dx += 2) {
    const error = difference(before, after, dx, dy); if (error < best.error) best = { dx, dy, error };
  }
  const coarse = best;
  for (let dy = coarse.dy - 1; dy <= coarse.dy + 1; dy++) for (let dx = coarse.dx - 1; dx <= coarse.dx + 1; dx++) {
    const error = difference(before, after, dx, dy); if (error < best.error) best = { dx, dy, error };
  }
  return { ...best, still };
}
/** One displayed mask (diagnostics only: positions, never pixels). Box is normalized xyxy. */
export interface MaskInfo { source: string; score: number | null; box: number[]; ageMs: number; reason: string; raw?: number[] }
export interface PreviewStats { fps: number; detectMs: number; faces: number; serverAgeMs: number; state: string;
  /** Share of the view covered by on-device masks and by reused server regions (diagnostics). */
  devicePct?: number; serverPct?: number; serverShown?: number; masks?: MaskInfo[];
  /** Frames in the last second NOT shown because the view changed before the server checked it. */
  held?: number; motion?: string; loopMs?: number;
  /** Frames in the last second shown as a coarse privacy mosaic (camera moved faster than the server check). */
  mosaic?: number }

const MAX_SERVER_AGE_MS = 1500;   // older server regions are not reused as masks: a coarse mosaic is shown instead
const MOSAIC_MAX_AGE_MS = 6000;   // server regions older than this: the preview stops (server-redacted frames shown)
/** Mosaic blocks across the SHORT side: a face filling a quarter of it becomes ~4x4 blocks (not identifiable). */
export const MOSAIC_BLOCKS = 16;

/** Intersection over the smaller box (normalized xyxy). */
function overlap(a: number[], b: number[]) {
  const ix = Math.max(0, Math.min(a[2], b[2]) - Math.max(a[0], b[0])), iy = Math.max(0, Math.min(a[3], b[3]) - Math.max(a[1], b[1]));
  const smaller = Math.min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]));
  return smaller > 0 ? ix * iy / smaller : 0;
}
const MASK = '#6e6e6e';
/** Privacy blur (same rule as backend privacy.blur_regions): a box keeps at most BLUR_CELLS colour averages across
 * its longer side, smoothly enlarged, with a soft fade OUTSIDE the box only. */
export const BLUR_CELLS = 4;
// Narrow soft edge outside the fully blurred box (0.15 spilled onto neighbouring objects; same as privacy.py).
const BLUR_FEATHER = 0.05;

type Scratch = { tiny: HTMLCanvasElement; mid: HTMLCanvasElement; patch: HTMLCanvasElement };

/**
 * Replaces the box (x, y, w, h) of ``context``'s canvas by an irreversible privacy blur of itself, in place and
 * synchronously (nothing is painted in between). Returns false if it could not, after filling the box with the
 * solid mask instead (safe fallback): the box is never left unprotected.
 */
export function blurBox(context: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, scratch: Scratch): boolean {
  const canvas = context.canvas as HTMLCanvasElement | undefined;
  const W = canvas?.width ?? Infinity, H = canvas?.height ?? Infinity;
  const x1 = Math.max(0, Math.floor(x)), y1 = Math.max(0, Math.floor(y));
  const x2 = Math.min(W, Math.ceil(x + w)), y2 = Math.min(H, Math.ceil(y + h));
  if (x2 <= x1 || y2 <= y1) return true;
  try {
    if (!canvas) throw new Error('no canvas');
    const side = Math.max(x2 - x1, y2 - y1), pad = Math.max(2, Math.round(side * BLUR_FEATHER));
    // Region read: the box and a fade band of 2 x pad around it (already blurred boxes are read blurred).
    const ex1 = Math.max(0, x1 - 2 * pad), ey1 = Math.max(0, y1 - 2 * pad);
    const ex2 = Math.min(W, x2 + 2 * pad), ey2 = Math.min(H, y2 + 2 * pad);
    const ew = ex2 - ex1, eh = ey2 - ey1, cell = side / BLUR_CELLS;
    const cw = Math.max(1, Math.round(ew / cell)), ch = Math.max(1, Math.round(eh / cell));
    const tiny = scratch.tiny.getContext('2d'), mid = scratch.mid.getContext('2d'), patch = scratch.patch.getContext('2d');
    if (!tiny || !mid || !patch) throw new Error('no 2d context');
    scratch.tiny.width = cw; scratch.tiny.height = ch;
    tiny.imageSmoothingEnabled = true; tiny.imageSmoothingQuality = 'high';
    tiny.drawImage(canvas, ex1, ey1, ew, eh, 0, 0, cw, ch);                    // the only information kept
    const k = 8, mw = cw * k, mh = ch * k, sx = mw / ew, sy = mh / eh;            // 8 px per cell
    scratch.mid.width = mw; scratch.mid.height = mh;
    mid.imageSmoothingEnabled = true; mid.imageSmoothingQuality = 'high';
    mid.drawImage(scratch.tiny, 0, 0, mw, mh);
    // Soft edge: a canvas shadow of the box widened by ``pad`` (shadow blur = pad): ~1 at the box edge, fading out.
    scratch.patch.width = mw; scratch.patch.height = mh;
    patch.clearRect(0, 0, mw, mh);
    const bx = (x1 - ex1) * sx, by = (y1 - ey1) * sy, bw = (x2 - x1) * sx, bh = (y2 - y1) * sy, p = pad * sx;
    patch.save();
    patch.shadowColor = '#000'; patch.shadowBlur = p; patch.shadowOffsetX = 4 * mw;   // only the shadow lands here
    patch.fillStyle = '#000'; patch.fillRect(bx - p - 4 * mw, by - p, bw + 2 * p, bh + 2 * p);
    patch.restore();
    patch.globalCompositeOperation = 'source-in';
    patch.drawImage(scratch.mid, 0, 0);
    patch.globalCompositeOperation = 'source-over';
    const smoothing = context.imageSmoothingEnabled;
    context.imageSmoothingEnabled = true;
    context.drawImage(scratch.patch, ex1, ey1, ew, eh);
    // The box itself: opaque blurred pixels only (no raw pixel can show through a partly transparent edge).
    context.drawImage(scratch.mid, bx, by, bw, bh, x1, y1, x2 - x1, y2 - y1);
    context.imageSmoothingEnabled = smoothing;
    return true;
  } catch {
    context.fillStyle = MASK; context.fillRect(x1, y1, x2 - x1, y2 - y1);
    return false;
  }
}

type Detector = { detectForVideo(video: HTMLVideoElement, time: number): { detections: { boundingBox?: { originX: number; originY: number; width: number; height: number }; categories?: { score: number }[] }[] }; close(): void };

export class SmoothPreview {
  private detector?: Detector;
  private running = false;
  private frames: number[] = [];
  private handle = 0;
  private nextAllowed = 0;
  private reportedAt = 0;
  stats: PreviewStats = { fps: 0, detectMs: 0, faces: 0, serverAgeMs: 0, state: 'loading' };
  server: ServerRegions = { boxes: [], at: 0 };
  onStats?: (stats: PreviewStats) => void;
  loadTimeoutMs = 15000;
  // Tunables, measured on the real preview (docs/evaluation/PRIVACY.md §8, tools/integration/evaluate_preview_masks.py).
  facePad = 0.35;
  /** BlazeFace short-range: every detection on 65 hard negatives scored <= 0.64; at 0.4 it masked 6% of those views. */
  minConfidence = 0.75;
  skipCovered = false;
  /** Server regions widen with age: little when camera motion is followed, more when it could not be measured. */
  serverGrow = (ageMs: number, followed = false) => followed ? 0.1 + 0.2 * Math.min(1, ageMs / 1000) : 0.15 + 0.5 * Math.min(1, ageMs / 1000);
  delegate: 'GPU' | 'CPU' | '' = '';
  /** Draw outlines and labels of each mask's source over the (already masked) preview. */
  showSources = false;
  /** Follow camera motion: move server regions by the measured global shift (when it is reliable). */
  followMotion = true;
  /** A shift is trusted when its residual is at most this (grey levels) or half the unshifted residual. */
  motionMaxError = 20;
  /** Residual above this (and not explained by a shift) = a different view the server has not checked yet. */
  sceneCutError = 30;
  private thumbContext?: CanvasRenderingContext2D | null;
  private held: number[] = [];
  private mosaicShown: number[] = [];
  private tiny?: HTMLCanvasElement;
  /** Small work canvases of the privacy blur (a few cells of each masked box; never the whole frame). */
  private scratch?: Scratch;
  private blur(context: CanvasRenderingContext2D, x: number, y: number, w: number, h: number) {
    this.scratch ??= { tiny: document.createElement('canvas'), mid: document.createElement('canvas'), patch: document.createElement('canvas') };
    blurBox(context, x, y, w, h, this.scratch);
  }
  /** Copy of the last fully masked frame, shown again when a new frame cannot be masked safely. */
  private backup?: HTMLCanvasElement;
  /** BlazeFace runs on every n-th shown frame; in between its last faces are reused, enlarged. */
  detectEvery = 2;
  /** Shown frames per second at most (2026-11-23): the supervisor preview does not need the camera's 30 fps.
   *  Measured (phone emulation, 4x CPU throttle): uncapped, the preview kept the main thread ~53% busy. */
  maxFps = 20;
  /** Not on screen (scrolled away, another screen): no drawing or detection at all. */
  paused = false;
  private lastShownAt = 0;
  private shown = 0;
  private lastFound: { x: number; y: number; w: number; h: number; score: number | null }[] = [];
  motion = { dx: 0, dy: 0, error: 0, still: 0, used: false, ms: 0 };

  constructor(private video: HTMLVideoElement, private canvas: HTMLCanvasElement, private base = './models/mediapipe') {}

  /** Loads the on-device detector; resolves false when unavailable (the caller keeps the server preview). */
  async start(): Promise<boolean> {
    try {
      const load = async () => {
        const vision = await import('@mediapipe/tasks-vision');
        const files = await vision.FilesetResolver.forVisionTasks(this.base);
        const create = (delegate: 'GPU' | 'CPU') => vision.FaceDetector.createFromOptions(files, {
          baseOptions: { modelAssetPath: `${this.base}/blaze_face_short_range.tflite`, delegate },
          runningMode: 'VIDEO', minDetectionConfidence: this.minConfidence,
        }) as unknown as Promise<Detector>;
        try { this.delegate = 'GPU'; return await create('GPU'); }
        catch { this.delegate = 'CPU'; return await create('CPU'); }   // no WebGL: same model on CPU
      };
      // A missing or broken asset must not hang the panel: give up and keep the server preview.
      this.detector = await Promise.race([load(), new Promise<never>((_, reject) => setTimeout(() => reject(new Error('timeout')), this.loadTimeoutMs))]);
    } catch {
      this.update('unavailable'); return false;
    }
    this.running = true; this.schedule(); return true;
  }

  /** Next run: once per NEW camera frame (requestVideoFrameCallback), never per screen refresh. */
  private schedule() {
    const video = this.video as HTMLVideoElement & { requestVideoFrameCallback?: (cb: () => void) => number };
    this.handle = video.requestVideoFrameCallback ? video.requestVideoFrameCallback(this.loop) : requestAnimationFrame(this.loop);
  }

  stop() {
    this.running = false; cancelAnimationFrame(this.handle);
    try { this.detector?.close(); } catch { /* already closed */ }
    this.detector = undefined;
    try { this.canvas.getContext('2d')?.clearRect?.(0, 0, this.canvas.width, this.canvas.height); } catch { /* nothing shown */ }
  }

  /** Diagnostics overlay: outlines and short labels over masks that are already drawn (no pixels revealed). */
  private outline(context: CanvasRenderingContext2D, masks: MaskInfo[], width: number, height: number) {
    context.lineWidth = Math.max(2, width / 400);
    context.font = `${Math.max(12, Math.round(width / 70))}px sans-serif`;
    for (const m of masks) {
      const colour = m.source === 'blazeface' ? '#00c853' : m.source.includes('pose') ? '#ff9100' : m.source.includes('small') ? '#d500f9' : '#2979ff';
      context.strokeStyle = colour; context.fillStyle = colour;
      const [x1, y1, x2, y2] = [m.box[0] * width, m.box[1] * height, m.box[2] * width, m.box[3] * height];
      context.strokeRect?.(x1, y1, x2 - x1, y2 - y1);
      context.fillText?.(`${m.source.replace('server:', 'S:')}${m.score !== null ? ' ' + m.score.toFixed(2) : ''}${m.ageMs ? ` ${m.ageMs}ms` : ''}`, x1 + 3, Math.max(14, y1 - 4));
    }
    context.fillStyle = MASK;
  }

  /** Notifies only on a state change (this can be called for every camera frame). */
  private update(state: string) { const changed = this.stats.state !== state; this.stats = { ...this.stats, state }; if (changed) this.onStats?.(this.stats); }

  /** Shift between the server's analysed frame and ``frame`` (the canvas about to be shown). */
  private measureMotion(frame: CanvasImageSource) {
    if (!this.server.thumb) return undefined;
    this.thumbContext ??= makeThumbContext();
    const current = this.thumbContext ? greyThumb(frame, this.thumbContext) : undefined;
    return current ? estimateShift(this.server.thumb, current) : undefined;
  }

  /** Replace the not-yet-painted frame by the last masked one (or plain grey): never shown unmasked. */
  private restore(context: CanvasRenderingContext2D, width: number, height: number) {
    if (this.backup && this.backup.width === width && this.backup.height === height) context.drawImage(this.backup, 0, 0);
    else { context.fillStyle = MASK; context.fillRect(0, 0, width, height); }
  }

  /**
   * The camera moved faster than the server's face check could follow (2026-11-23 iPhone report: the preview froze
   * as "dropped frames" whenever the phone moved). Instead of holding the last frame, show THIS frame reduced to
   * MOSAIC_BLOCKS across the short side and smoothly enlarged (a heavy whole-view blur; same information as the
   * former blocky mosaic), with this frame's on-device faces blurred again on top: motion stays visible, faces stay
   * unidentifiable. Fail closed: a detector error paints the last masked frame / grey.
   */
  private mosaic(context: CanvasRenderingContext2D, width: number, height: number, now: number, loopStarted: number) {
    let faces: { x: number; y: number; w: number; h: number }[] = [];
    try {
      faces = this.detector!.detectForVideo(this.canvas as unknown as HTMLVideoElement, now).detections
        .filter(d => !!d.boundingBox).map(d => ({ x: d.boundingBox!.originX, y: d.boundingBox!.originY, w: d.boundingBox!.width, h: d.boundingBox!.height }));
    } catch {
      this.restore(context, width, height);
      this.held = [...this.held.filter(t => now - t < 1000), now]; this.stats = { ...this.stats, held: this.held.length };
      return;
    }
    const block = Math.max(8, Math.round(Math.min(width, height) / MOSAIC_BLOCKS));
    this.tiny ??= document.createElement('canvas');
    this.tiny.width = Math.max(1, Math.round(width / block)); this.tiny.height = Math.max(1, Math.round(height / block));
    const tiny = this.tiny.getContext('2d');
    if (!tiny) { context.fillStyle = MASK; context.fillRect(0, 0, width, height); return; }
    tiny.drawImage(this.canvas, 0, 0, this.tiny.width, this.tiny.height);
    const smoothing = context.imageSmoothingEnabled;
    context.imageSmoothingEnabled = true;
    context.drawImage(this.tiny, 0, 0, width, height);
    context.imageSmoothingEnabled = smoothing;
    for (const f of faces) this.blur(context, f.x - f.w * 0.5, f.y - f.h * 0.6, f.w * 2, f.h * 2.2);
    this.nextAllowed = performance.now() + (performance.now() - loopStarted);
    this.mosaicShown = [...this.mosaicShown.filter(t => now - t < 1000), now];
    this.frames = [...this.frames.filter(t => now - t < 1000), now];
    this.stats = { ...this.stats, fps: this.frames.length, state: 'live', mosaic: this.mosaicShown.length, faces: faces.length };
    if (this.canvas.dataset && now - this.reportedAt >= 500) {
      this.canvas.dataset.fps = String(this.frames.length); this.canvas.dataset.held = String(this.held.filter(t => now - t < 1000).length);
      this.canvas.dataset.mosaic = String(this.mosaicShown.length);
    }
    if (now - this.reportedAt >= 500) { this.reportedAt = now; this.onStats?.(this.stats); }
  }

  private loop = () => {
    if (!this.running) return;
    this.schedule();
    const video = this.video, now = performance.now();
    const loopStarted = now;
    // Budget: on-device detection may use at most half of the main thread, so camera sampling
    // for obstacle analysis is never starved (measured: an unthrottled loop cut analysis to 0.8/s).
    if (now < this.nextAllowed) return;
    if (this.paused || now - this.lastShownAt < 1000 / this.maxFps - 4) return;
    if (video.readyState < 2 || !video.videoWidth) return;
    this.lastShownAt = now;
    const serverAge = Date.now() - this.server.at;
    if (!this.detector || serverAge > MOSAIC_MAX_AGE_MS) { this.update(serverAge > MOSAIC_MAX_AGE_MS ? 'waiting for server regions' : 'unavailable'); return; }
    const width = video.videoWidth, height = video.videoHeight;
    if (this.canvas.width !== width || this.canvas.height !== height) { this.canvas.width = width; this.canvas.height = height; }
    const context = this.canvas.getContext('2d');
    if (!context) return;
    // Draw, check and mask synchronously: nothing is painted until this callback returns. Motion and
    // faces are measured on THIS canvas, i.e. exactly the pixels shown (measured: other readers of
    // the video element could receive an older camera frame than the one drawn here).
    context.drawImage(video, 0, 0, width, height);
    const motionStarted = performance.now();
    let shiftX = 0, shiftY = 0, followed = false;
    const shift = this.followMotion ? this.measureMotion(this.canvas) : undefined;
    if (shift) {
      const changed = !Number.isFinite(shift.error) || (shift.error > this.sceneCutError && shift.error > 0.7 * shift.still);
      followed = !changed && (shift.error <= this.motionMaxError || shift.error <= 0.5 * shift.still);
      if (followed) { shiftX = shift.dx / THUMB_W; shiftY = shift.dy / THUMB_H; }
      this.motion = { dx: shift.dx, dy: shift.dy, error: Math.round(shift.error * 10) / 10, still: Math.round(shift.still * 10) / 10, used: followed,
        ms: Math.round((performance.now() - motionStarted) * 10) / 10 };
      // A different view (fast turn): its pixels have not been checked by the server yet, and the
      // old regions would cover unrelated things. Show the last masked frame until fresh regions arrive.
      if (changed) { this.mosaic(context, width, height, now, loopStarted); return; }
    }
    // Server regions too old to reuse (slow Wi-Fi round trip while moving): mosaic, never a frozen preview.
    if (serverAge > MAX_SERVER_AGE_MS) { this.mosaic(context, width, height, now, loopStarted); return; }
    let found: { x: number; y: number; w: number; h: number; score: number | null }[];
    const started = performance.now();
    const detectNow = this.shown++ % this.detectEvery === 0;
    let detectMs = this.stats.detectMs;
    if (detectNow) {
      try {
        found = this.detector.detectForVideo(this.canvas as unknown as HTMLVideoElement, now).detections
          .filter(d => !!d.boundingBox)
          .map(d => ({ x: d.boundingBox!.originX, y: d.boundingBox!.originY, w: d.boundingBox!.width, h: d.boundingBox!.height,
            score: d.categories?.[0]?.score ?? null }));
      } catch {
        this.restore(context, width, height);
        this.update('detector error'); return;   // fail closed: the unmasked frame is never painted
      }
      this.lastFound = found; detectMs = performance.now() - started;
    } else {
      // Previous frame's faces (about 33-66 ms old), widened by 10% each side for movement.
      found = this.lastFound.map(f => ({ ...f, x: f.x - 0.1 * f.w, y: f.y - 0.1 * f.h, w: 1.2 * f.w, h: 1.2 * f.h }));
    }
    const area = (x: number, y: number, w: number, h: number) => Math.max(0, Math.min(x + w, width) - Math.max(x, 0)) * Math.max(0, Math.min(y + h, height) - Math.max(y, 0));
    let deviceArea = 0, serverArea = 0, serverShown = 0;
    const device: number[][] = [], masks: MaskInfo[] = [];
    for (const f of found) {
      const padX = f.w * this.facePad, padY = f.h * this.facePad;
      const box = [f.x - padX, f.y - padY * 1.3, f.w + 2 * padX, f.h + 2.3 * padY];
      this.blur(context, box[0], box[1], box[2], box[3]); deviceArea += area(box[0], box[1], box[2], box[3]);
      const normalized = [box[0] / width, box[1] / height, (box[0] + box[2]) / width, (box[1] + box[3]) / height];
      device.push(normalized);
      masks.push({ source: 'blazeface', score: f.score, box: normalized, ageMs: 0, reason: detectNow ? 'face in this frame (on device)' : 'face in the previous frame (on device), widened' });
    }
    // Server regions (faces BlazeFace misses: small, profile, partly hidden) widen with their age.
    const grow = this.serverGrow(serverAge, followed);
    this.server.boxes.forEach(([rx1, ry1, rx2, ry2], index) => {
      const [x1, y1, x2, y2] = [rx1 + shiftX, ry1 + shiftY, rx2 + shiftX, ry2 + shiftY];
      // Already followed by an on-device mask at its CURRENT position: the old box is not needed.
      if (this.skipCovered && device.some(d => overlap(d, [x1, y1, x2, y2]) >= 0.5)) return;
      const w = (x2 - x1) * width, h = (y2 - y1) * height;
      const box = [x1 * width - w * grow, y1 * height - h * grow, w * (1 + 2 * grow), h * (1 + 2 * grow)];
      this.blur(context, box[0], box[1], box[2], box[3]); serverArea += area(box[0], box[1], box[2], box[3]); serverShown++;
      const info = this.server.masks?.[index];
      masks.push({ source: `server:${info?.source ?? 'region'}`, score: info?.score ?? null, ageMs: Math.round(serverAge), raw: [rx1, ry1, rx2, ry2],
        box: [box[0] / width, box[1] / height, (box[0] + box[2]) / width, (box[1] + box[3]) / height],
        reason: `${info?.reason ?? 'server region'}; ${followed ? 'moved with the camera, ' : ''}widened ${Math.round(grow * 100)}% for age` });
    });
    if (this.showSources) this.outline(context, masks, width, height);
    // Every third frame, keep a copy of the masked frame (shown again, at most ~0.1 s old, if a
    // later frame cannot be masked safely).
    if (this.frames.length % 6 === 0 || !this.backup) {
      this.backup ??= document.createElement('canvas');
      if (this.backup.width !== width || this.backup.height !== height) { this.backup.width = width; this.backup.height = height; }
      try { this.backup.getContext('2d')?.drawImage(this.canvas, 0, 0); } catch { /* restore() then falls back to plain grey */ }
    }
    this.frames = [...this.frames.filter(t => now - t < 1000), now];
    const total = width * height;
    this.held = this.held.filter(t => now - t < 1000);
    this.stats = { fps: this.frames.length, detectMs: Math.round(detectMs * 10) / 10, faces: found.length,
      serverAgeMs: Math.round(serverAge), state: 'live', devicePct: Math.round(1000 * deviceArea / total) / 10,
      serverPct: Math.round(1000 * serverArea / total) / 10, serverShown, masks, held: this.held.length,
      mosaic: (this.mosaicShown = this.mosaicShown.filter(t => now - t < 1000)).length,
      motion: shift ? `${followed ? 'followed' : 'not followed'} (shift ${this.motion.dx},${this.motion.dy}; residual ${this.motion.error}; ${this.motion.ms} ms)` : 'not measured' };
    // Positions and sources of the masks on the canvas right now (no pixels), for diagnostics tools (twice a second).
    const round = (v: number) => Math.round(v * 1000) / 1000;
    if (this.canvas.dataset && now - this.reportedAt >= 500) {
    this.canvas.dataset.masks = JSON.stringify(masks.map(m => ({ s: m.source, b: m.box.map(round), c: m.score, a: m.ageMs, r: m.raw?.map(round),
      w: m.reason.split(';')[0] })));
    this.canvas.dataset.motion = JSON.stringify(this.motion);
    this.canvas.dataset.fps = String(this.frames.length);
    this.canvas.dataset.held = String(this.held.length);
    this.canvas.dataset.mosaic = String(this.mosaicShown.length);
    }
    // Budget: ALL preview work (draw, motion, detection, masks, copies) may use at most half of the
    // main thread, so camera sampling for obstacle analysis is never starved (measured: counting
    // only detection let the preview cut analysis from 2.6/s to 1.2/s in software rendering).
    const loopMs = performance.now() - loopStarted;
    this.nextAllowed = performance.now() + loopMs;
    this.stats.loopMs = Math.round(loopMs * 10) / 10;
    if (now - this.reportedAt >= 500) { this.reportedAt = now; this.onStats?.(this.stats); }
  };
}
