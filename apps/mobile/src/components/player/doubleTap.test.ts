import { describe, expect, it } from "vitest";
import { DOUBLE_TAP_MS, STREAK_MS, sideOf, tap, type TapState } from "./doubleTap";

function taps(times: [number, "back" | "forward"][]) {
  let state: TapState = null;
  return times.map(([at, side]) => {
    const r = tap(state, at, side);
    state = r.state;
    return r.action;
  });
}

describe("double-tap to skip", () => {
  it("the left half skips back and the right half forward", () => {
    expect(sideOf(10, 400)).toBe("back");
    expect(sideOf(390, 400)).toBe("forward");
  });

  it("one tap waits to see whether a second follows", () => {
    expect(taps([[0, "forward"]])).toEqual(["wait"]);
  });

  it("a second tap soon after skips; a slow one is another ordinary tap", () => {
    expect(taps([[0, "forward"], [200, "forward"]])).toEqual(["wait", "skip"]);
    expect(taps([[0, "forward"], [DOUBLE_TAP_MS + 50, "forward"]])).toEqual(["wait", "wait"]);
  });

  it("taps after a skip on the same side keep skipping, until a pause or the other side", () => {
    expect(taps([[0, "back"], [200, "back"], [600, "back"], [1000, "back"]])).toEqual(["wait", "skip", "skip", "skip"]);
    expect(taps([[0, "back"], [200, "back"], [200 + STREAK_MS + 10, "back"]])).toEqual(["wait", "skip", "wait"]);
    expect(taps([[0, "back"], [200, "back"], [500, "forward"]])).toEqual(["wait", "skip", "wait"]);
  });
});
