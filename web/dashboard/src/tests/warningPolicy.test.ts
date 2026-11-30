import { describe, expect, it } from 'vitest';
import { HELD_MAX_AGE_MS, INTERRUPTS_QUESTION, URGENT, pickHeld } from '../services/warningPolicy';

describe('warnings while the user is speaking (2026-11-27 phone report)', () => {
  const named = { kind: 'named', closer: false }, closer = { kind: 'named', closer: true };
  const near = { kind: 'near_field' }, looming = { kind: 'looming', closer: true };
  it('a newly seen chair is not urgent and never cuts into the question', () => {
    expect(URGENT(named)).toBe(false);
    expect(INTERRUPTS_QUESTION(named)).toBe(false);
    expect(INTERRUPTS_QUESTION(near)).toBe(false);          // a hand near the lens while talking
  });
  it('measured approach or looming toward contact still may', () => {
    expect([URGENT(closer), INTERRUPTS_QUESTION(closer), URGENT(looming), INTERRUPTS_QUESTION(looming)]).toEqual([true, true, true, true]);
  });
  it('after the question the answer comes first: only a recent URGENT held warning is still said, never a backlog', () => {
    const now = 100000;
    const items = [{ alert: named, at: now - 1000, id: 1 }, { alert: near, at: now - 2000, id: 2 }, { alert: named, at: now - 500, id: 3 }];
    expect(pickHeld(items, now)?.id).toBe(2);                // the urgent one
    // Ordinary held warnings are dropped: the laptop holds them during the user's turn without consuming them and
    // announces the obstacle again afterwards only if it is still in the way (2026-11-28).
    expect(pickHeld([items[0], items[2]], now)).toBeUndefined();
    expect(pickHeld([{ alert: closer, at: now - HELD_MAX_AGE_MS - 1, id: 4 }], now)).toBeUndefined();   // too old: dropped
  });
});
