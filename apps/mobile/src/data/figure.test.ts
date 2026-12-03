import { describe, expect, it } from "vitest";
import { figureAspect } from "./figure";

describe("a question figure's proportions", () => {
  it("come from its viewBox, so it keeps its shape at any card width", () => {
    expect(figureAspect('<svg width="331.2pt" height="216pt" viewBox="0 0 331.2 216" xmlns="http://www.w3.org/2000/svg">')).toBeCloseTo(1.5333, 3);
  });
  it("fall back to 3:2 when the SVG has no usable viewBox", () => {
    expect(figureAspect("<svg>")).toBe(1.5);
    expect(figureAspect('<svg viewBox="0 0 0 10">')).toBe(1.5);
  });
});
