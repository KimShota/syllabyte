import { describe, expect, it } from "vitest";
import { lineOverflow, texToSvg } from "./tex";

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

  it("leaves no nested <svg>, which the phone would not draw", () => {
    for (const tex of ["\\overline{X}_n", "\\overrightarrow{AB}", "\\underbrace{a+b+c+d}", "A \\xrightarrow{\\text{in distribution}} B"]) {
      const { xml } = texToSvg(tex)!;
      expect(xml.match(/<svg/g), tex).toHaveLength(1);
      expect(xml, tex).toContain("<clipPath");
    }
  });

  it("gives null for a formula MathJax can't read, so the source is shown instead", () => {
    expect(texToSvg("\\frac{1")).toBeNull();
    expect(texToSvg("\\notacommand x")).toBeNull();
  });
});

describe("lineOverflow", () => {
  const over = (tex: string) => lineOverflow(texToSvg(tex)!, 16.5, 15, 22);

  it("is nothing for a formula that fits its line", () => {
    expect(over("7/2").above).toBe(0);
    expect(over("e^t")).toEqual({ above: 0, below: 0 });
  });

  it("is the room a denominator needs below the line", () => {
    expect(over("\\frac{35}{12n}").below).toBeGreaterThan(0);
  });

  it("is large for a formula that needs its own row", () => {
    const { above, below } = over("\\begin{cases} 1 & x \\ge 0 \\\\ 0 & x < 0 \\end{cases}");
    expect(above + below).toBeGreaterThan(11);
    for (const tex of ["\\frac{35}{12n}", "\\frac{t^2}{2}", "\\sum_{i=1}^{n} X_i", "\\int_1^\\infty f"]) {
      const o = over(tex);
      expect(o.above + o.below, tex).toBeLessThanOrEqual(11);
    }
  });
});
