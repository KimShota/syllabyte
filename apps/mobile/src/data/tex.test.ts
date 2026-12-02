import { describe, expect, it } from "vitest";
import { texToSvg } from "./tex";

describe("texToSvg", () => {
  it("draws a formula as SVG sized in ems, with its depth below the baseline", () => {
    const out = texToSvg("\\int_1^\\infty \\frac{1}{x^2}\\,dx")!;
    expect(out.xml.startsWith("<svg")).toBe(true);
    expect(out.xml).toContain("currentColor");
    expect(out.width).toBeGreaterThan(2);
    expect(out.height).toBeGreaterThan(1);
    expect(out.descent).toBeGreaterThan(0.2);
    expect(out.descent).toBeLessThan(out.height);
  });

  it("handles the notation pilot questions used", () => {
    for (const tex of [
      "\\ln t", "e^{-2x}", "P(|X - \\mu| \\ge k\\sigma) \\le \\frac{\\sigma^2}{k^2\\sigma^2}", "O(n \\log n)",
      "\\lim_{t \\to \\infty} \\int_a^t f(x)\\,dx", "\\mathbb{R}", "\\operatorname{dist}(s, v)", "\\{1, 2\\}",
      "f(x) = \\begin{cases} 2e^{-2x} & x \\ge 0 \\\\ 0 & x < 0 \\end{cases}", "\\boldsymbol{w}^\\top \\mathbf{x}",
      "\\text{for all } n", "\\$5",
    ]) {
      expect(texToSvg(tex), tex).not.toBeNull();
    }
  });

  it("gives null for a formula MathJax can't read, so the source is shown instead", () => {
    expect(texToSvg("\\frac{1")).toBeNull();
    expect(texToSvg("\\notacommand x")).toBeNull();
  });
});
