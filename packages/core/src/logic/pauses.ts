/**
 * Pauses of one video page, for the research log: when a student pauses, why, and how long the pause lasts.
 *
 * A pause is the video stopped by the student (or by a prompt that offered to pause), not playback held by something
 * the app shows over it (the quick check, the terms list) and not the end of the video: those are logged on their own.
 * A pause ends when the video plays again, when it reaches its end (a seek there), or when the page stops being the
 * one on screen (a swipe, the app sent to the background, a prompt over the feed). If the student comes back to the
 * page still paused, a new pause starts with cause "still_paused", so the two halves can be joined in the analysis.
 */
export type PauseCause = "tap" | "prompt" | "still_paused" | "other";
export type PauseEnd = "resumed" | "reached_end" | "left";

export interface OpenPause { startedAt: number; t: number; cause: PauseCause }
export interface EndedPause { pause: OpenPause; at: number; t: number; how: PauseEnd; paused_s: number }

export interface PauseView {
  /** the page is the one on screen and in use */
  visible: boolean;
  /** the student's play/pause state: false when they paused it (holds by the quick check or terms list don't count) */
  playing: boolean;
  ended: boolean;
  /** now, in ms */
  at: number;
  /** the position in the video, in seconds */
  t: number;
}

export interface PauseStep { open: OpenPause | null; started: OpenPause | null; ended: EndedPause | null }

/**
 * One step: what the page looks like now, given the pause still open (if any) and whether the page was on screen
 * before. `cause` is what the screen knows made the latest change (a tap, a prompt), if anything.
 */
export function pauseStep(open: OpenPause | null, wasVisible: boolean, now: PauseView, cause: PauseCause | null): PauseStep {
  const paused = now.visible && !now.playing && !now.ended;
  let ended: EndedPause | null = null;
  if (open && !paused) {
    const how: PauseEnd = !now.visible ? "left" : now.ended ? "reached_end" : "resumed";
    ended = { pause: open, at: now.at, t: now.t, how, paused_s: Math.max(0, (now.at - open.startedAt) / 1000) };
    open = null;
  }
  let started: OpenPause | null = null;
  if (!open && paused) {
    started = { startedAt: now.at, t: now.t, cause: cause ?? (!wasVisible ? "still_paused" : "other") };
    open = started;
  }
  return { open, started, ended };
}
