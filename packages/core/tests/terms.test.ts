import { describe, expect, it } from "vitest";
import { firstSaid, termList } from "../src/logic/terms";
import type { VideoTerm } from "../src/types";

const term = (name: string, ...spans: [number, number][]): VideoTerm => ({ term: name, definition: `${name} means…`, slide: null, spans });
const names = (ts: VideoTerm[]) => ts.map((t) => t.term);

describe("the Terms list in the player", () => {
  it("lists terms in the order the video first says them", () => {
    const variance = term("variance", [40, 41], [10, 11]);
    const mean = term("mean", [5, 6]);
    const sd = term("standard deviation", [20, 21]);
    expect(names(termList([variance, sd, mean]))).toEqual(["mean", "variance", "standard deviation"]);
  });

  it("knows when a term is first said, even if its spans are out of order", () => {
    expect(firstSaid(term("variance", [40, 41], [10, 11]))).toBe(10);
    expect(firstSaid(term("never"))).toBeNull();
  });

  it("puts terms the video never says last, keeping their order", () => {
    const a = term("a");
    const b = term("b", [3, 4]);
    const c = term("c");
    expect(names(termList([a, b, c]))).toEqual(["b", "a", "c"]);
  });

  it("lists nothing for a video made before terms were added", () => {
    expect(termList(undefined)).toEqual([]);
  });
});
