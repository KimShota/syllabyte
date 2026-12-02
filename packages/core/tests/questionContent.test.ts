import { describe, expect, it } from "vitest";
import { questionLabel, questionParts } from "../src/questionContent";

describe("question content", () => {
  it("leaves mathematical symbols, currency and HTML literal", () => {
    const text = 'For λ ∈ ℝ, is x² ≤ 4? O(n log n); $5. <script>alert(1)</script>';
    expect(questionParts(text)).toEqual([{ kind: "text", text }]);
  });

  it("preserves code indentation, case, operators and newlines", () => {
    const text = "In Python 3:\n```python\nx = 2\nif x < 3:\n    X = x ** 2\n```\nWhat is `X`?";
    expect(questionParts(text)).toEqual([
      { kind: "text", text: "In Python 3:\n" },
      { kind: "code", language: "python", text: "x = 2\nif x < 3:\n    X = x ** 2" },
      { kind: "text", text: "\nWhat is " },
      { kind: "inlineCode", text: "X" },
      { kind: "text", text: "?" },
    ]);
    expect(questionLabel(text)).toBe("In Python 3:\nx = 2\nif x < 3:\n    X = x ** 2\nWhat is X?");
  });

  it("keeps backticks inside fenced code literal and supports data matrices", () => {
    const text = '```js\nconst x = `hello`;\n```\n```text\n1 0\n0 1\n```';
    expect(questionParts(text).filter((p) => p.kind === "code").map((p) => p.text))
      .toEqual(['const x = `hello`;', '1 0\n0 1']);
  });

  it("splits out inline and display maths", () => {
    expect(questionParts("Does $\\int_1^\\infty \\frac{1}{x^2}\\,dx$ converge?")).toEqual([
      { kind: "text", text: "Does " },
      { kind: "math", text: "\\int_1^\\infty \\frac{1}{x^2}\\,dx" },
      { kind: "text", text: " converge?" },
    ]);
    expect(questionParts("Let\n$$ f(x) = e^{-2x} $$\nfor $x \\ge 0$.")).toEqual([
      { kind: "text", text: "Let\n" },
      { kind: "displayMath", text: "f(x) = e^{-2x}" },
      { kind: "text", text: "\nfor " },
      { kind: "math", text: "x \\ge 0" },
      { kind: "text", text: "." },
    ]);
  });

  it("leaves prices, escaped dollars and unclosed dollars as text", () => {
    for (const text of ["It costs $5 and $10.", "Pay $ 3 now$", "A $x\ny$ split"]) {
      expect(questionParts(text)).toEqual([{ kind: "text", text }]);
    }
    expect(questionParts("It costs \\$5, not $n$ dollars.")).toEqual([
      { kind: "text", text: "It costs $5, not " },
      { kind: "math", text: "n" },
      { kind: "text", text: " dollars." },
    ]);
    expect(questionParts("$\\$x$")).toEqual([{ kind: "math", text: "\\$x" }]);
  });

  it("never reads maths inside code", () => {
    expect(questionParts("Run `echo $HOME$`:\n```sh\necho $a$\n```")).toEqual([
      { kind: "text", text: "Run " },
      { kind: "inlineCode", text: "echo $HOME$" },
      { kind: "text", text: ":\n" },
      { kind: "code", language: "sh", text: "echo $a$" },
    ]);
  });

  it("labels maths in plain Unicode for screen readers", () => {
    expect(questionLabel("Does $\\int_1^\\infty \\frac{1}{x^2}\\,dx$ converge?")).toBe("Does ∫₁^∞ 1/x² dx converge?");
    expect(questionLabel("Is $O(n \\log n) \\subseteq O(n^2)$ for $n \\in \\mathbb{N}$?")).toBe("Is O(n log n) ⊆ O(n²) for n ∈ ℕ?");
    expect(questionLabel("$P(|X - \\mu| \\geq k\\sigma) \\le \\frac{1}{k^2}$")).toBe("P(|X - μ| ≥ kσ) ≤ 1/k²");
    expect(questionLabel("$\\frac{a+b}{2}$, $\\sqrt{x+1}$, $e^{-x^2}$")).toBe("(a+b)/2, √(x+1), e^(-x²)");
    expect(questionLabel("$\\text{if } x$ and a trailing $x\\$")).toBe("if x and a trailing $x$");
  });

  it("accepts Windows newlines and preserves unfinished content", () => {
    expect(questionParts('```c++\r\nint x = 1;\r\n```')).toEqual([{ kind: "code", language: "c++", text: "int x = 1;" }]);
    expect(questionParts('Use `x and\n```python\nx = 1')).toEqual([{ kind: "text", text: 'Use `x and\n```python\nx = 1' }]);
    expect(questionParts("")).toEqual([]);
  });
});
