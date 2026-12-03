import { describe, expect, it } from "vitest";
import { MAX_TERM_CHIPS, TERM_LINGER_S, TERM_RECENT_S, termsAt } from "../src/logic/terms";
import type { VideoTerm } from "../src/types";

const term = (name: string, ...spans: [number, number][]): VideoTerm => ({ term: name, definition: `${name} means…`, slide: null, spans });
const names = (ts: VideoTerm[]) => ts.map((t) => t.term);

describe("the terms a student can tap", () => {
  const variance = term("variance", [10, 11], [40, 41]);
  const mean = term("mean", [12, 12.5]);

  it("offers a term while it is said and a few seconds after, while the video plays", () => {
    expect(names(termsAt([variance], 9.9, true))).toEqual([]);
    expect(names(termsAt([variance], 10.2, true))).toEqual(["variance"]);
    expect(names(termsAt([variance], 11 + TERM_LINGER_S, true))).toEqual(["variance"]);
    expect(names(termsAt([variance], 11 + TERM_LINGER_S + 0.1, true))).toEqual([]);
  });

  it("offers it again each time it is said", () => {
    expect(names(termsAt([variance], 40.5, true))).toEqual(["variance"]);
  });

  it("puts the most recently said first and keeps the row short while playing", () => {
    const sd = term("standard deviation", [13, 14]);
    expect(names(termsAt([variance, mean, sd], 14, true))).toEqual(["standard deviation", "mean"]);
    expect(termsAt([variance, mean, sd], 14, true)).toHaveLength(MAX_TERM_CHIPS.playing);
  });

  it("once paused, offers what was said a little longer ago, so a term just missed is still there", () => {
    const t = 11 + TERM_LINGER_S + 3;
    expect(names(termsAt([variance, mean], t, true))).toEqual([]);
    expect(names(termsAt([variance, mean], t, false))).toEqual(["mean", "variance"]);
    expect(names(termsAt([variance], 11 + TERM_RECENT_S + 0.1, false))).toEqual([]);
  });

  it("offers nothing for a video made before terms were added", () => {
    expect(termsAt(undefined, 10, true)).toEqual([]);
  });
});
