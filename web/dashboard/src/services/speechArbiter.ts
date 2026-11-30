/**
 * One voice at a time, most important first (blind-first audio priority).
 *
 * Kinds, highest first:
 *  - urgent:  an obstacle that appears to be getting closer, or "something very close". Interrupts
 *             anything that is not itself urgent; an interrupted answer sentence is spoken again afterwards.
 *  - answer:  the reply the user is waiting for (one item per streamed sentence, in order).
 *  - warning: a newly seen obstacle. Spoken whenever nothing more important is waiting (for example
 *             while an answer is being prepared); never cut off; never jumps ahead of an answer.
 *             Dropped (obsolete) if it could not start within WARNING_MAX_AGE_MS.
 *  - notice:  state messages ("I'm listening", "My view is blurry"). Lowest; dropped when stale.
 * Measured (10-minute session, video with many people): with warnings ahead of answers, the first
 * answer sound came a median 0.9 s (max 4.5 s) after the answer was ready.
 * The same warning or notice sentence is never repeated within REPEAT_MS.
 */
export type SpeechKind = 'urgent' | 'warning' | 'answer' | 'notice';
export type SpeechOutcome = 'spoken' | 'no-voice' | 'failed' | 'skipped' | 'interrupted' | 'dropped' | 'repeat';
export interface SpeechItem {
  kind: SpeechKind;
  text: string;
  /** Plays the item; resolves when playback ends or cannot start. */
  play: () => Promise<SpeechOutcome | string>;
  /** Called once with the final outcome (never for an interrupted answer that will be resumed). */
  onDone?: (outcome: SpeechOutcome | string) => void;
  /** Identifies one answer (its sentences are cancelled together). */
  group?: string;
  at?: number;
  /** Say it even if the same sentence was said within REPEAT_MS (e.g. confirming a language change). */
  repeatable?: boolean;
}
interface Entry extends SpeechItem { at: number; interrupted?: boolean; resumed?: boolean }

const RANK: Record<SpeechKind, number> = { urgent: 3, answer: 2, warning: 1, notice: 0 };
export const WARNING_MAX_AGE_MS = 6000;
const MAX_AGE_MS: Record<SpeechKind, number> = { urgent: 5000, warning: WARNING_MAX_AGE_MS, answer: 120000, notice: 8000 };
export const REPEAT_MS = 8000;
const CANCELLED = 'cancelled:answer'; // group marker: a cancelled answer is not resumed

export class SpeechArbiter {
  private queue: Entry[] = [];
  private current?: Entry;
  private recent = new Map<string, number>();
  private generation = 0;
  /** Something started playing (pause the microphone). */
  onBusy?: () => void;
  /** Nothing is playing or queued any more (the microphone may resume). */
  onIdle?: () => void;
  /** An item was dropped without being spoken (obsolete, repeated or cancelled), for Diagnostics. */
  onDrop?: (item: SpeechItem, reason: 'obsolete' | 'repeat' | 'cancelled') => void;

  constructor(private interruptPlayback: () => void, private now: () => number = () => Date.now()) {}

  get playing(): SpeechKind | undefined { return this.current?.kind; }
  get busy() { return !!this.current || this.queue.length > 0; }
  /** True while an urgent or ordinary warning is playing or waiting. */
  get warningPending() { return [this.current, ...this.queue].some(item => item && (item.kind === 'urgent' || item.kind === 'warning')); }

  say(item: SpeechItem) {
    const entry: Entry = { ...item, at: item.at ?? this.now() };
    if (entry.kind !== 'answer') {
      const last = this.recent.get(entry.text);
      const queued = [this.current, ...this.queue].some(other => other && other.kind !== 'answer' && other.text === entry.text);
      if (queued || (!entry.repeatable && last !== undefined && this.now() - last < REPEAT_MS)) { this.drop(entry, 'repeat'); return; }
    }
    this.queue.push(entry);
    const current = this.current;
    if (!current) { this.next(); return; }
    const interrupts = RANK[entry.kind] > RANK[current.kind] && (entry.kind === 'urgent' || current.kind === 'notice');
    if (interrupts && !current.interrupted) { current.interrupted = true; this.interruptPlayback(); }
  }

  /** Removes queued items (and stops the playing one) that match; e.g. a superseded answer. */
  cancel(match: (item: SpeechItem) => boolean) {
    this.queue = this.queue.filter(item => { if (match(item)) { this.drop(item, 'cancelled'); return false; } return true; });
    if (this.current && match(this.current)) {
      this.current.interrupted = true;
      if (this.current.kind === 'answer') this.current.group = CANCELLED; // not resumed
      this.interruptPlayback();
    }
  }
  /** Stop Live / unmount: silence everything at once. */
  clear() {
    this.generation++;
    const dropped = this.queue; this.queue = [];
    dropped.forEach(item => this.drop(item, 'cancelled'));
    if (this.current) { this.current = undefined; this.interruptPlayback(); }
  }

  private drop(item: SpeechItem, reason: 'obsolete' | 'repeat' | 'cancelled') {
    this.onDrop?.(item, reason);
    item.onDone?.(reason === 'repeat' ? 'repeat' : 'dropped');
  }
  private next() {
    const now = this.now();
    this.queue = this.queue.filter(item => {
      if (now - item.at <= MAX_AGE_MS[item.kind] || item.resumed) return true;
      this.drop(item, 'obsolete'); return false;
    });
    if (!this.queue.length) { this.onIdle?.(); return; }
    // Highest rank first; first come, first served within a rank (answer sentences keep their order).
    let best = 0;
    this.queue.forEach((item, index) => { if (RANK[item.kind] > RANK[this.queue[best].kind]) best = index; });
    const [entry] = this.queue.splice(best, 1);
    this.start(entry);
  }
  private start(entry: Entry) {
    this.current = entry;
    const generation = this.generation;
    this.onBusy?.();
    let settled = false;
    const finish = (outcome: SpeechOutcome | string) => {
      if (settled) return; settled = true;
      if (generation !== this.generation || this.current !== entry) return;
      this.current = undefined;
      if (entry.interrupted && entry.kind === 'answer' && entry.group !== CANCELLED) {
        // Resume the interrupted sentence after the urgent warning (before later sentences).
        this.queue.unshift({ ...entry, interrupted: false, resumed: true });
      } else {
        if (entry.kind !== 'answer' && outcome === 'spoken') this.recent.set(entry.text, this.now());
        entry.onDone?.(entry.interrupted && outcome !== 'spoken' ? 'interrupted' : outcome);
      }
      for (const [text, at] of this.recent) if (this.now() - at > REPEAT_MS) this.recent.delete(text);
      this.next();
    };
    entry.play().then(finish, () => finish('failed'));
  }
}
