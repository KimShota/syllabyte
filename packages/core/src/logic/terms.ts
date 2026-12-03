import type { VideoTerm } from "../types";

/** While the video plays, a term's chip stays this long after the term is said (seconds). */
export const TERM_LINGER_S = 4;
/** While it is paused, the terms said this long before the pause are offered, so a term just missed is still there. */
export const TERM_RECENT_S = 10;
/** Chips at once: a short row that leaves the picture alone while it plays, a few more once paused. */
export const MAX_TERM_CHIPS = { playing: 2, paused: 3 } as const;

/**
 * The terms to offer at time `t` (assessment_agent/glossary.py writes them): each one said within the last few
 * seconds (TERM_LINGER_S playing, TERM_RECENT_S paused) or being said now, most recently said first.
 */
export function termsAt(terms: VideoTerm[] | undefined, t: number, playing: boolean): VideoTerm[] {
  const window = playing ? TERM_LINGER_S : TERM_RECENT_S;
  const offered: { term: VideoTerm; said: number }[] = [];
  for (const term of terms ?? []) {
    // the last time it was said that has started by now
    let said: [number, number] | null = null;
    for (const span of term.spans) if (span[0] <= t && (!said || span[0] > said[0])) said = span;
    if (said && t - said[1] <= window) offered.push({ term, said: said[0] });
  }
  offered.sort((a, b) => b.said - a.said);
  return offered.slice(0, playing ? MAX_TERM_CHIPS.playing : MAX_TERM_CHIPS.paused).map((o) => o.term);
}
