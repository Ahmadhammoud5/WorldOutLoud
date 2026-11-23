import { describe, expect, it } from 'vitest';
import { limitedStep, type LimitedRecord } from '../services/limitedNotice';

/** Runs the decision every 250 ms (the UI's clock tick) over a timeline of reasons; returns what was said and when. */
function run(timeline: [number, string | undefined][], until: number, canSpeak = true) {
  const record: LimitedRecord = { spokenAt: -Infinity };
  const said: [number, string][] = [];
  for (let now = 0; now <= until; now += 250) {
    const reason = [...timeline].reverse().find(([at]) => at <= now)?.[1];
    const action = limitedStep(record, reason, now, canSpeak);
    if (action) said.push([now, action.say === 'notice' ? action.reason : action.say]);
  }
  return said;
}

describe('limited-view notices', () => {
  it('walking with short clear moments says "blurry" once, not again and again (iPhone test, 2026-11-23)', () => {
    // 4 s poor, 0.5 s clear, 4 s poor, ... for 40 s: before, each clear frame reset the record.
    const timeline: [number, string | undefined][] = [];
    for (let t = 0; t < 40000; t += 4500) { timeline.push([t, 'blur'], [t + 4000, undefined]); }
    const said = run(timeline, 40000);
    expect(said.filter(([, what]) => what === 'blur')).toHaveLength(1);
    expect(said.filter(([, what]) => what === 'restored')).toHaveLength(0);   // never clear for 2.5 s
  });

  it('a short blur is never announced, a lasting one once, and recovery once after a clear moment', () => {
    expect(run([[0, 'blur'], [2000, undefined]], 10000)).toEqual([]);
    expect(run([[0, 'dark'], [6000, undefined]], 12000)).toEqual([[3000, 'dark'], [8500, 'restored']]);
  });

  it('the same notice returns only a minute after it was said; a different problem is said after 3 s', () => {
    const said = run([[0, 'blur'], [5000, undefined], [9000, 'blur'], [70000, undefined], [71000, 'dark']], 80000);
    expect(said).toEqual([[3000, 'blur'], [7500, 'restored'], [63250, 'blur'], [74000, 'dark']]);
  });

  it('connection loss is said after 1.5 s and its recovery at once; nothing is said while speech is busy', () => {
    expect(run([[0, 'offline'], [4000, undefined]], 6000)).toEqual([[1500, 'connection_lost'], [4000, 'connection_restored']]);
    expect(run([[0, 'blur']], 10000, false)).toEqual([]);
  });
});
