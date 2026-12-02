/**
 * Question strings stay backward compatible. Code delimiters and LaTeX maths delimiters are interpreted; HTML is
 * always text.
 *
 * Maths: `$…$` inline, `$$…$$` on its own line. An inline `$` opens only if a non-space follows it and closes only if
 * a non-space precedes it and no digit follows, on the same line (Pandoc's rule), so "$5 and $10" stays text.
 * `\$` is a literal dollar sign outside maths. Code is never read as maths.
 */
export type QuestionPart = { kind: "text" | "inlineCode" | "code" | "math" | "displayMath"; text: string; language?: string };

export function questionParts(source: string): QuestionPart[] {
  const parts: QuestionPart[] = [];
  // Fences must occupy their own lines. Inline code cannot cross a newline.
  const tokens = /^```([\w+-]*)[ \t]*\r?\n([\s\S]*?)^```[ \t]*(?=\r?$)|`([^`\r\n]+)`/gm;
  let cursor = 0;
  for (const match of source.matchAll(tokens)) {
    if (match.index! > cursor) parts.push(...mathParts(source.slice(cursor, match.index)));
    if (match[2] !== undefined) {
      parts.push({ kind: "code", text: match[2].replace(/\r?\n$/, ""), language: match[1] || undefined });
    } else {
      parts.push({ kind: "inlineCode", text: match[3] });
    }
    cursor = match.index! + match[0].length;
  }
  if (cursor < source.length) parts.push(...mathParts(source.slice(cursor)));
  return parts;
}

/** Text with its maths spans split out. */
function mathParts(text: string): QuestionPart[] {
  const out: QuestionPart[] = [];
  let buf = "";
  const flush = () => {
    if (buf) out.push({ kind: "text", text: buf });
    buf = "";
  };
  let i = 0;
  while (i < text.length) {
    const c = text[i];
    if (c === "\\" && text[i + 1] === "$") {
      buf += "$";
      i += 2;
      continue;
    }
    if (c === "$" && text[i + 1] === "$") {
      const end = closing(text, i + 2, true);
      const tex = end < 0 ? "" : text.slice(i + 2, end).trim();
      if (tex) {
        flush();
        out.push({ kind: "displayMath", text: tex });
        i = end + 2;
        continue;
      }
    } else if (c === "$") {
      const end = closing(text, i + 1, false);
      if (end > i + 1) {
        flush();
        out.push({ kind: "math", text: text.slice(i + 1, end) });
        i = end + 1;
        continue;
      }
    }
    buf += c;
    i++;
  }
  flush();
  return out;
}

/** Where the maths opened just before `from` closes, or -1 when it doesn't. */
function closing(text: string, from: number, display: boolean): number {
  if (!display && (from >= text.length || /\s/.test(text[from]))) return -1;
  for (let j = from; j < text.length; j++) {
    const c = text[j];
    if (c === "\\") {
      j++; // an escaped character, \$ or \\, never closes
      continue;
    }
    if (display) {
      if (c === "$" && text[j + 1] === "$") return j;
      continue;
    }
    if (c === "\n" || c === "\r") return -1;
    if (c === "$") return /\s/.test(text[j - 1]) || /\d/.test(text[j + 1] ?? "") ? -1 : j;
  }
  return -1;
}

/** Keep symbols and code intact in screen reader labels, without speaking formatting delimiters; maths is read as
 * its plain form (texPlain). */
export function questionLabel(source: string): string {
  return questionParts(source).map((part) => (part.kind === "math" || part.kind === "displayMath" ? texPlain(part.text) : part.text)).join("");
}

const SYMBOLS: Record<string, string> = {
  alpha: "α", beta: "β", gamma: "γ", delta: "δ", epsilon: "ε", varepsilon: "ε", zeta: "ζ", eta: "η", theta: "θ",
  vartheta: "ϑ", iota: "ι", kappa: "κ", lambda: "λ", mu: "μ", nu: "ν", xi: "ξ", pi: "π", rho: "ρ", sigma: "σ",
  tau: "τ", upsilon: "υ", phi: "φ", varphi: "φ", chi: "χ", psi: "ψ", omega: "ω", Gamma: "Γ", Delta: "Δ", Theta: "Θ",
  Lambda: "Λ", Xi: "Ξ", Pi: "Π", Sigma: "Σ", Phi: "Φ", Psi: "Ψ", Omega: "Ω",
  infty: "∞", int: "∫", iint: "∬", oint: "∮", sum: "∑", prod: "∏", partial: "∂", nabla: "∇", sqrt: "√",
  le: "≤", leq: "≤", ge: "≥", geq: "≥", ne: "≠", neq: "≠", approx: "≈", equiv: "≡", sim: "∼", propto: "∝",
  to: "→", rightarrow: "→", leftarrow: "←", Rightarrow: "⇒", implies: "⇒", Leftarrow: "⇐", iff: "⇔",
  Leftrightarrow: "⇔", mapsto: "↦", in: "∈", notin: "∉", ni: "∋", subset: "⊂", subseteq: "⊆", supset: "⊃",
  supseteq: "⊇", cup: "∪", cap: "∩", setminus: "∖", emptyset: "∅", varnothing: "∅", forall: "∀", exists: "∃",
  neg: "¬", lnot: "¬", land: "∧", wedge: "∧", lor: "∨", vee: "∨", oplus: "⊕", otimes: "⊗", cdot: "·",
  times: "×", div: "÷", pm: "±", mp: "∓", circ: "∘", ldots: "…", dots: "…", cdots: "⋯", lfloor: "⌊",
  rfloor: "⌋", lceil: "⌈", rceil: "⌉", langle: "⟨", rangle: "⟩", mid: "∣", parallel: "∥", perp: "⊥",
  angle: "∠", degree: "°", ell: "ℓ", hbar: "ℏ", Re: "ℜ", Im: "ℑ", aleph: "ℵ", top: "⊤", bot: "⊥",
  vdash: "⊢", models: "⊨", lt: "<", gt: ">", "{": "{", "}": "}", "%": "%", "&": "&", "#": "#", _: "_",
};
const BLACKBOARD: Record<string, string> = { R: "ℝ", N: "ℕ", Z: "ℤ", Q: "ℚ", C: "ℂ", P: "ℙ", E: "𝔼" };
const SUPER: Record<string, string> = {
  "0": "⁰", "1": "¹", "2": "²", "3": "³", "4": "⁴", "5": "⁵", "6": "⁶", "7": "⁷", "8": "⁸", "9": "⁹",
  "+": "⁺", "-": "⁻", "−": "⁻", n: "ⁿ", i: "ⁱ", T: "ᵀ",
};
const SUB: Record<string, string> = {
  "0": "₀", "1": "₁", "2": "₂", "3": "₃", "4": "₄", "5": "₅", "6": "₆", "7": "₇", "8": "₈", "9": "₉",
  "+": "₊", "-": "₋", i: "ᵢ", j: "ⱼ", k: "ₖ", n: "ₙ", m: "ₘ", t: "ₜ", x: "ₓ",
};

/** A LaTeX formula as plain Unicode text, for screen readers and one-line previews: \frac{1}{x^2} → 1/x²,
 * \int_1^\infty → ∫₁^∞. Not a renderer: a formula it can't simplify keeps its letters, without backslashes. */
export function texPlain(tex: string): string {
  let i = 0;
  const group = (): string => {
    // one argument: {…} or a single command or character
    while (tex[i] === " ") i++;
    if (tex[i] === "{") {
      i++;
      const s = seq("}");
      i++;
      return s;
    }
    return atom();
  };
  const atom = (): string => {
    const c = tex[i];
    if (c === undefined) return "";
    if (c === "\\") {
      const name = /^\\([A-Za-z]+|.)/s.exec(tex.slice(i))?.[1] ?? "";
      i += name.length + 1;
      if (name === "frac" || name === "dfrac" || name === "tfrac") {
        const a = group(), b = group();
        const wrap = (s: string) => (/^[\w.²³⁻¹⁰⁴-⁹ⁿ∞πθ]+$/u.test(s) ? s : `(${s})`);
        return `${wrap(a)}/${wrap(b)}`;
      }
      if (name === "sqrt") {
        const a = group();
        return a.length === 1 ? `√${a}` : `√(${a})`;
      }
      if (name === "mathbb") {
        const a = group();
        return BLACKBOARD[a] ?? a;
      }
      if (["text", "mathrm", "mathbf", "mathit", "mathcal", "mathsf", "mathtt", "operatorname", "boldsymbol", "textbf", "textit", "emph"].includes(name)) return group();
      if (["left", "right", "big", "Big", "bigg", "Bigg", "displaystyle", "limits", "nolimits"].includes(name)) return "";
      if ([",", ";", ":", "!", " ", "quad", "qquad"].includes(name)) return name === "!" ? "" : " ";
      if (name === "\\") return " ";
      return SYMBOLS[name] ?? name;
    }
    i++;
    if (c === "~") return " ";
    if (c === "{") {
      const s = seq("}");
      i++;
      return s;
    }
    if (c === "^" || c === "_") {
      const a = group();
      const table = c === "^" ? SUPER : SUB;
      if ([...a].every((ch) => table[ch])) return [...a].map((ch) => table[ch]).join("");
      return `${c}${[...a].length === 1 ? a : `(${a})`}`;
    }
    return c;
  };
  const seq = (end?: string): string => {
    let s = "";
    while (i < tex.length && tex[i] !== end) s += atom();
    return s;
  };
  return seq().replace(/\s+/g, " ").trim();
}
