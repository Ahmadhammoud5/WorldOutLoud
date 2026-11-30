import { afterEach, expect, it } from 'vitest';
import { MotionSensor, cameraElevation, requestMotionAccess } from '../services/deviceMotion';

afterEach(() => { delete (window as unknown as { DeviceOrientationEvent?: unknown }).DeviceOrientationEvent; });

it('turns phone orientation into the back camera elevation (level, floor, ceiling, landscape)', () => {
  expect(cameraElevation(90, 0)).toBeCloseTo(0, 5);         // upright portrait: looking where the user walks
  expect(Math.round(cameraElevation(0, 0))).toBe(-90);     // flat, screen up: the floor
  expect(Math.round(cameraElevation(180, 0))).toBe(90);    // flat, screen down: the ceiling
  expect(Math.round(cameraElevation(60, 0))).toBe(-30);    // tilted toward the floor ahead
  expect(cameraElevation(0, 90)).toBeCloseTo(0, 5);         // landscape, upright
});

it('reports tilt and movement only from fresh readings', () => {
  let now = 0;
  const sensor = new MotionSensor(() => now);
  sensor.start();
  window.dispatchEvent(Object.assign(new Event('deviceorientation'), { beta: 95, gamma: 0 }));
  for (let i = 0; i < 20; i++) {   // walking: acceleration magnitude swings by ~2 m/s²
    now += 50;
    window.dispatchEvent(Object.assign(new Event('devicemotion'), { accelerationIncludingGravity: { x: 0, y: 9.8 + (i % 2 ? 2 : -2), z: 0 } }));
  }
  expect(sensor.reading().pitch).toBeCloseTo(5, 0);
  expect(sensor.reading().moving).toBe(true);
  now += 1500;                      // no new orientation event for 1.5 s: tilt unknown, not stale
  expect(sensor.reading().pitch).toBeUndefined();
  sensor.stop();
});

it('asks iOS for motion permission and never throws when it is refused or absent', async () => {
  expect(await requestMotionAccess()).toBe(false);   // no sensor API
  (window as unknown as { DeviceOrientationEvent: unknown }).DeviceOrientationEvent = { requestPermission: () => Promise.resolve('denied') };
  expect(await requestMotionAccess()).toBe(false);
  (window as unknown as { DeviceOrientationEvent: unknown }).DeviceOrientationEvent = { requestPermission: () => Promise.resolve('granted') };
  expect(await requestMotionAccess()).toBe(true);
});
