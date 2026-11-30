/**
 * Phone motion sensor for obstacle awareness (2026-11-23).
 *
 * A plain white wall filling the camera view cannot be told apart from a white ceiling, the floor or a sheet of
 * paper by the image alone. The camera's TILT can: pointing roughly level, a view filled by one plain surface means
 * a surface within a few metres in the way (backend/integration/surface.py). Safari and Chrome report the phone's
 * orientation (DeviceOrientationEvent beta/gamma); iOS asks the user's permission once, from a tap.
 * Only two numbers per sample leave the phone: camera elevation (degrees) and whether the phone is moving.
 */

/** Elevation of the BACK camera's viewing direction above the horizon, in degrees (+90 straight up, -90 straight
 *  down), from DeviceOrientation beta/gamma (degrees). The back camera looks along the device's -z axis, whose
 *  vertical component is -cos(beta)·cos(gamma): upright portrait (beta 90) → 0, flat screen up (beta 0) → -90. */
export function cameraElevation(beta: number, gamma: number): number {
  const rad = Math.PI / 180;
  const up = -Math.cos(beta * rad) * Math.cos(gamma * rad);
  return Math.asin(Math.max(-1, Math.min(1, up))) / rad;
}

/** Spread (m/s²) of the acceleration magnitude above which the phone counts as moving: walking measures ~1-3,
 *  a phone held still in the hand ~0.1-0.3. */
export const MOVING_SPREAD = 0.6;

type PermissionApi = { requestPermission?: () => Promise<'granted' | 'denied'> };

/** Call synchronously from the Start tap (iOS only grants motion access from a user gesture). Never throws. */
export function requestMotionAccess(): Promise<boolean> {
  try {
    const orientation = (window as unknown as { DeviceOrientationEvent?: PermissionApi }).DeviceOrientationEvent;
    const motion = (window as unknown as { DeviceMotionEvent?: PermissionApi }).DeviceMotionEvent;
    if (!orientation) return Promise.resolve(false);
    const asks = [orientation.requestPermission?.(), motion?.requestPermission?.()].filter(Boolean) as Promise<string>[];
    if (!asks.length) return Promise.resolve(true);   // Android/desktop: no prompt needed
    return Promise.all(asks).then(results => results.every(r => r === 'granted'), () => false);
  } catch { return Promise.resolve(false); }
}

export class MotionSensor {
  private beta?: number; private gamma?: number; private orientedAt = 0;
  private samples: { t: number; g: number }[] = [];
  private started = false;
  constructor(private now: () => number = () => performance.now()) {}
  private onOrientation = (e: DeviceOrientationEvent) => {
    if (typeof e.beta === 'number' && typeof e.gamma === 'number') { this.beta = e.beta; this.gamma = e.gamma; this.orientedAt = this.now(); }
  };
  private onMotion = (e: DeviceMotionEvent) => {
    const a = e.accelerationIncludingGravity;
    if (!a || typeof a.x !== 'number' || typeof a.y !== 'number' || typeof a.z !== 'number') return;
    const t = this.now();
    this.samples.push({ t, g: Math.hypot(a.x, a.y, a.z) });
    while (this.samples.length && t - this.samples[0].t > 2000) this.samples.shift();
  };
  start() {
    if (this.started || typeof window === 'undefined') return;
    this.started = true;
    window.addEventListener('deviceorientation', this.onOrientation);
    window.addEventListener('devicemotion', this.onMotion);
  }
  stop() {
    this.started = false; this.samples = []; this.beta = this.gamma = undefined;
    window.removeEventListener('deviceorientation', this.onOrientation);
    window.removeEventListener('devicemotion', this.onMotion);
  }
  /** Latest readings, or undefined fields when the sensor is absent, denied or stale (> 1 s old). */
  reading(): { pitch?: number; moving?: boolean } {
    const t = this.now();
    const pitch = this.beta !== undefined && this.gamma !== undefined && t - this.orientedAt <= 1000
      ? Math.round(cameraElevation(this.beta, this.gamma) * 10) / 10 : undefined;
    const recent = this.samples.filter(s => t - s.t <= 2000);
    let moving: boolean | undefined;
    if (recent.length >= 10) {
      const mean = recent.reduce((s, x) => s + x.g, 0) / recent.length;
      moving = Math.sqrt(recent.reduce((s, x) => s + (x.g - mean) ** 2, 0) / recent.length) > MOVING_SPREAD;
    }
    return { pitch, moving };
  }
}
