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

/** The app font's (Manrope) descender in ems. iOS rests an inline view's bottom edge this far above its line's bottom. */
const TEXT_DESCENT = 0.3;

/** How far, in points, an inline formula drawn at `em` points reaches above and below a line of text. The line doesn't
 * grow to fit it, so the caller has to leave this much room. */
export function lineOverflow(svg: TexSvg, em: number, fontSize: number, lineHeight: number): { above: number; below: number } {
  const baseline = lineHeight - TEXT_DESCENT * fontSize; // from the top of the line
  const above = (svg.height - svg.descent) * em - baseline;
  const below = svg.descent * em - TEXT_DESCENT * fontSize;
  return { above: Math.max(0, Math.ceil(above)), below: Math.max(0, Math.ceil(below)) };
}

let clips = 0;

/** MathJax draws what stretches (an overline, an arrow's shaft, the sides of a tall bracket) as an <svg> inside the
 * formula's <svg>, which react-native-svg leaves blank. Each becomes a group clipped to the same window. */
function flattenNestedSvg(xml: string): string {
  return xml.replace(/<svg (?![^>]*xmlns)([^>]*)>(.*?)<\/svg>/g, (_, attrs: string, inner: string) => {
    const attr = (name: string) => new RegExp(`(?:^|\\s)${name}="([^"]*)"`).exec(attrs)?.[1];
    const [minX, minY, w, h] = String(attr("viewBox")).split(/\s+/).map(Number);
    const x = Number(attr("x") ?? 0), y = Number(attr("y") ?? 0);
    const id = `stretch-${clips++}`;
    // MathJax gives these the same size as their viewBox, so moving them is enough: nothing is scaled
    return `<g transform="translate(${x - minX},${y - minY})"><clipPath id="${id}"><rect x="${minX}" y="${minY}" width="${w}" height="${h}"></rect></clipPath><g clip-path="url(#${id})">${inner}</g></g>`;
  });
}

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
      const xml = flattenNestedSvg(adaptor.outerHTML(svg).replace(/\sdata-[\w-]+="[^"]*"/g, ""));
      out = { xml, width: w / 1000, height: h / 1000, descent: Math.max(0, (h + minY) / 1000) };
    }
  } catch {
    out = null;
  }
  if (cache.size > 500) cache.clear();
  cache.set(key, out);
  return out;
}
