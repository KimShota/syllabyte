/**
 * Double-tap to skip (pilot fix, P5): a second tap on the video within DOUBLE_TAP_MS skips 10 s, back on the left half
 * and forward on the right, as in other video apps. Each further tap on the same side within STREAK_MS skips 10 s more.
 * A tap with no second one is an ordinary tap (play, pause, show the controls) once DOUBLE_TAP_MS has passed.
 */

export const SKIP_S = 10;
/** the most time between the two taps of a double tap */
export const DOUBLE_TAP_MS = 280;
/** after a skip, how long a single tap on the same side keeps skipping */
export const STREAK_MS = 700;

export type Side = "back" | "forward";

/** The last tap: when, where, and whether it skipped. */
export type TapState = { at: number; side: Side; skipped: boolean } | null;

export function sideOf(x: number, width: number): Side {
  return x < width / 2 ? "back" : "forward";
}

/**
 * What a tap at `now` on `side` does: "skip" now, or "wait" (an ordinary tap, unless a second one comes within
 * DOUBLE_TAP_MS).
 */
export function tap(last: TapState, now: number, side: Side): { state: TapState; action: "skip" | "wait" } {
  const streak = !!last && last.skipped && last.side === side && now - last.at < STREAK_MS;
  const double = !!last && !last.skipped && now - last.at < DOUBLE_TAP_MS;
  if (streak || double) return { state: { at: now, side, skipped: true }, action: "skip" };
  return { state: { at: now, side, skipped: false }, action: "wait" };
}
