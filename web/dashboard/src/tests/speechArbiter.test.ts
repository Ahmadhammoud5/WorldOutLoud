import { expect, it, vi } from 'vitest';
import { REPEAT_MS, SpeechArbiter, WARNING_MAX_AGE_MS, type SpeechKind } from '../services/speechArbiter';

/** Fake playback: each item plays until ended (or interrupted); records what was heard. */
function harness() {
  let now = 0;
  const heard: string[] = [], outcomes: Record<string, string[]> = {};
  let finish: ((outcome: string) => void) | undefined;
  const arbiter = new SpeechArbiter(() => { const done = finish; finish = undefined; done?.('skipped'); }, () => now);
  const idle = vi.fn(), busy = vi.fn();
  arbiter.onIdle = idle; arbiter.onBusy = busy;
  const say = (kind: SpeechKind, text: string, group?: string) => arbiter.say({ kind, text, group,
    play: () => new Promise<string>(resolve => { heard.push(text); finish = resolve; }),
    onDone: outcome => { (outcomes[text] ??= []).push(String(outcome)); } });
  const end = async () => { const done = finish; finish = undefined; done?.('spoken'); await Promise.resolve(); await Promise.resolve(); };
  return { arbiter, heard, outcomes, say, end, idle, busy, advance: (ms: number) => { now += ms; } };
}

it('urgent warnings interrupt an answer, which is spoken again afterwards before its next sentence', async () => {
  const h = harness();
  h.say('answer', 'There is a desk.', 'a'); h.say('answer', 'A window is behind it.', 'a');
  expect(h.heard).toEqual(['There is a desk.']);
  h.say('urgent', 'Person getting closer.');
  await Promise.resolve(); await Promise.resolve();
  expect(h.heard).toEqual(['There is a desk.', 'Person getting closer.']);
  await h.end();
  expect(h.heard.at(-1)).toBe('There is a desk.');        // resumed
  await h.end();
  expect(h.heard.at(-1)).toBe('A window is behind it.');
  await h.end();
  expect(h.idle).toHaveBeenCalled();
});

it('an ordinary warning never jumps ahead of an answer, is not cut off, and is dropped when obsolete', async () => {
  const h = harness();
  h.say('warning', 'Chair ahead.');                      // speaker free (answer being prepared): spoken now
  h.say('answer', 'First sentence.', 'a'); h.say('answer', 'Second sentence.', 'a');
  expect(h.heard).toEqual(['Chair ahead.']);             // the answer does not cut the warning
  await h.end();
  expect(h.heard.at(-1)).toBe('First sentence.');
  h.say('warning', 'Table ahead.');                      // arrives during the answer ...
  await h.end();
  expect(h.heard.at(-1)).toBe('Second sentence.');       // ... and waits for the whole answer
  await h.end();
  expect(h.heard.at(-1)).toBe('Table ahead.');
  await h.end();
  h.say('answer', 'A long sentence.', 'b'); h.say('warning', 'Dog ahead.');
  h.advance(WARNING_MAX_AGE_MS + 1);
  await h.end();
  expect(h.heard).not.toContain('Dog ahead.');           // no longer relevant
  expect(h.outcomes['Dog ahead.']).toEqual(['dropped']);
});

it('never repeats the same warning or notice within the repeat window, and warnings interrupt notices', async () => {
  const h = harness();
  h.say('warning', 'Chair ahead.'); await h.end();
  h.say('warning', 'Chair ahead.');
  expect(h.outcomes['Chair ahead.']).toEqual(['spoken', 'repeat']);
  h.advance(REPEAT_MS + 1);
  h.say('notice', 'My view is blurry.');
  h.say('warning', 'Chair ahead.');                      // repeat window over; interrupts the notice
  await Promise.resolve(); await Promise.resolve();
  expect(h.heard.slice(-2)).toEqual(['My view is blurry.', 'Chair ahead.']);
  expect(h.outcomes['My view is blurry.']).toEqual(['interrupted']);
});

it('cancels a superseded answer without resuming it, and clear() silences everything', async () => {
  const h = harness();
  h.say('answer', 'Old answer.', 'a'); h.say('answer', 'Old second.', 'a');
  h.arbiter.cancel(item => item.kind === 'answer');
  await Promise.resolve(); await Promise.resolve();
  expect(h.heard).toEqual(['Old answer.']);
  expect(h.arbiter.busy).toBe(false);
  h.say('warning', 'Dog ahead.'); h.say('notice', 'I can see again.');
  h.arbiter.clear();
  await Promise.resolve();
  expect(h.arbiter.busy).toBe(false);
  expect(h.outcomes['I can see again.']).toEqual(['dropped']);
});

it('two different hazards with the same words a few seconds apart are both spoken (wall, then a closed door)', async () => {
  // 2026-11-23 replay: the door's "Careful, something is close ahead." was silenced as a repeat of the wall's.
  const h = harness();
  const warn = (text: string) => h.arbiter.say({ kind: 'urgent', text, repeatable: true,
    play: () => new Promise<string>(resolve => { h.heard.push(text); setTimeout(() => resolve('spoken')); }) });
  warn('Careful, something is close ahead.');
  await new Promise(resolve => setTimeout(resolve, 5));
  h.advance(4000);
  warn('Careful, something is close ahead.');
  await new Promise(resolve => setTimeout(resolve, 5));
  expect(h.heard).toEqual(['Careful, something is close ahead.', 'Careful, something is close ahead.']);
});
