/**
 * Which obstacle warnings may interrupt, and what is left to say after the user's question (Live Assistant).
 *
 * 2026-11-27 phone report: "Attention… be careful…" while the user was still asking. Every named warning arrived with
 * priority 'high', so ALL warnings counted as urgent: they cut into the question after 1 s, interrupted answers, and
 * up to three held warnings were spoken in a row afterwards.
 */
export interface WarningLike { closer?: boolean; kind?: string }

/** Danger evidence: measured approach ("getting closer"), the view looming toward contact, or something filling the
 *  view. Urgent warnings go before answers in the speech arbiter. */
export const URGENT = (alert: WarningLike) => !!alert.closer || alert.kind === 'near_field' || alert.kind === 'looming';

/** Only measured approach may cut into the user's question (a hand or the phone near the lens while talking is
 *  "very close" too). Everything else waits until the question has been sent. */
export const INTERRUPTS_QUESTION = (alert: WarningLike) => !!alert.closer || alert.kind === 'looming';

/** A warning held during the question is still said afterwards only if this recent. */
export const HELD_MAX_AGE_MS = 4000;

/** After the question the ANSWER comes first: at most ONE held warning is still said, and only an urgent and recent
 *  one. Ordinary held warnings are dropped, never replayed as a backlog: the laptop holds ordinary warnings during the
 *  user's turn without consuming them (awareness.user_turn), so an obstacle that is still in the way is announced again
 *  afterwards, and one that is gone is never said (2026-11-28 phone report). */
export function pickHeld<T extends { alert: WarningLike; at: number }>(items: T[], now: number): T | undefined {
  return items.filter(item => now - item.at <= HELD_MAX_AGE_MS && URGENT(item.alert)).pop();
}
