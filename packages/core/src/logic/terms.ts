import type { VideoTerm } from "../types";

/** When the video first says the term (seconds), or null if it never does. */
export function firstSaid(term: VideoTerm): number | null {
  let first: number | null = null;
  for (const [start] of term.spans) if (first === null || start < first) first = start;
  return first;
}

/**
 * A video's terms (assessment_agent/glossary.py writes them) for the Terms list in the player: in the order the video
 * first says them, so the list follows the video; any it never says go last, in the order they came.
 */
export function termList(terms: VideoTerm[] | undefined): VideoTerm[] {
  return (terms ?? [])
    .map((term, i) => ({ term, i, at: firstSaid(term) }))
    .sort((a, b) => (a.at ?? Infinity) - (b.at ?? Infinity) || a.i - b.i)
    .map((o) => o.term);
}
