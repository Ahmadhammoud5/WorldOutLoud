/**
 * When to say "My view is blurry / too dark", "I can see again" and "connection lost" (2026-11-23).
 *
 * The iPhone test heard "my view is blurry" again and again during ordinary walking: after any single clear frame the
 * record was reset, "I can see again" was said, and the next 3 s of blur announced it once more. Now:
 * - only a reason that persists for LIMITED_AFTER_MS is announced (the backend already reports blur only when the
 *   view STAYED poor; walking blur is analysed, not announced);
 * - the same notice is not repeated within LIMITED_REPEAT_MS, even if the view recovered in between;
 * - "I can see again" is said once, only after a spoken notice and RESTORE_AFTER_MS of clear view.
 * Pure function: LiveAssistant performs the speech.
 */
export const LIMITED_AFTER_MS = 3000;
export const LIMITED_REPEAT_MS = 60000;
export const RESTORE_AFTER_MS = 2500;
export const OFFLINE_AFTER_MS = 1500;

export interface LimitedRecord {
  reason?: string; since?: number; spoken?: string; spokenAt: number; clearSince?: number; lastSaid?: Record<string, number>;
}
export type LimitedAction = { say: 'notice'; reason: string } | { say: 'restored' } | { say: 'connection_lost' } | { say: 'connection_restored' } | null;

/** ``canSpeak``: nothing else is speaking and the user is not talking (a notice then waits for the next tick). */
export function limitedStep(record: LimitedRecord, reason: string | undefined, now: number, canSpeak: boolean): LimitedAction {
  if (!reason || (record.spoken === 'offline' && reason !== 'offline')) {
    if (record.reason) { record.reason = undefined; record.since = undefined; record.clearSince = now; }
    if (record.spoken === 'offline') { record.spoken = undefined; return { say: 'connection_restored' }; }
    if (record.spoken && record.clearSince !== undefined && now - record.clearSince >= RESTORE_AFTER_MS) {
      record.spoken = undefined;
      return canSpeak ? { say: 'restored' } : null;
    }
    if (!reason) return null;
  }
  record.clearSince = undefined;
  if (record.reason !== reason) { record.reason = reason; record.since = now; }
  if (reason === 'offline') {
    if (record.spoken !== 'offline' && now - (record.since ?? now) >= OFFLINE_AFTER_MS) {
      record.spoken = 'offline'; record.spokenAt = now; return { say: 'connection_lost' };
    }
    return null;
  }
  const lastSaid = record.lastSaid?.[reason];
  const due = now - (record.since ?? now) >= LIMITED_AFTER_MS && record.spoken !== reason &&
    (lastSaid === undefined || now - lastSaid > LIMITED_REPEAT_MS);
  if (!due || !canSpeak) return null;
  record.spoken = reason; record.spokenAt = now; record.lastSaid = { ...record.lastSaid, [reason]: now };
  return { say: 'notice', reason };
}
