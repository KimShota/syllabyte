/**
 * LaTeX to SVG with MathJax, on the phone: no web view and no server round trip. The SVG is drawn with
 * react-native-svg (components/MathView.tsx). A formula MathJax can't read (a typo, a command it doesn't know)
 * gives null, and the caller shows the formula's source instead, so a bad formula never hides a question.
 */
import "./mathjaxVersion"; // first: before any MathJax module loads
import { mathjax } from "mathjax-full/js/mathjax.js";
import { TeX } from "mathjax-full/js/input/tex.js";
import { SVG } from "mathjax-full/js/output/svg.js";
import { liteAdaptor } from "mathjax-full/js/adaptors/liteAdaptor.js";
import { RegisterHTMLHandler } from "mathjax-full/js/handlers/html.js";
import "mathjax-full/js/input/tex/base/BaseConfiguration.js";
import "mathjax-full/js/input/tex/ams/AmsConfiguration.js";
import "mathjax-full/js/input/tex/boldsymbol/BoldsymbolConfiguration.js";

/** A formula's SVG and its size in ems of the text around it: `descent` is how far it reaches below the baseline. */
export type TexSvg = { xml: string; width: number; height: number; descent: number };

const adaptor = liteAdaptor();
RegisterHTMLHandler(adaptor);
// No "noundefined" package: an unknown command is an error (shown as source), not red text in the question.
const doc = mathjax.document("", {
  InputJax: new TeX({
    packages: ["base", "ams", "boldsymbol"],
    formatError: (_jax: unknown, err: Error) => {
      throw err;
    },
  }),
  OutputJax: new SVG({ fontCache: "local" }),
});

const cache = new Map<string, TexSvg | null>();

export function texToSvg(tex: string, display = false): TexSvg | null {
  const key = `${display ? "D" : "I"}${tex}`;
  if (cache.has(key)) return cache.get(key)!;
  let out: TexSvg | null = null;
  try {
    const node = doc.convert(tex, { display });
    const svg = adaptor.firstChild(node) as Parameters<typeof adaptor.outerHTML>[0];
    // viewBox units are thousandths of an em; MathJax puts the baseline at y = 0
    const [, minY, w, h] = String(adaptor.getAttribute(svg, "viewBox")).split(/\s+/).map(Number);
    if ([minY, w, h].every(Number.isFinite) && w > 0 && h > 0) {
      // MathJax's data-* attributes mean nothing to react-native-svg (and React on the web warns about them)
      const xml = adaptor.outerHTML(svg).replace(/\sdata-[\w-]+="[^"]*"/g, "");
      out = { xml, width: w / 1000, height: h / 1000, descent: Math.max(0, (h + minY) / 1000) };
    }
  } catch {
    out = null;
  }
  if (cache.size > 500) cache.clear();
  cache.set(key, out);
  return out;
}
