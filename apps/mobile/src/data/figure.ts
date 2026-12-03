/** A question figure's width over its height, from its SVG's viewBox (matplotlib always writes one); 3:2 if it has none. */
export function figureAspect(svg: string): number {
  const box = /viewBox="\s*[-\d.]+\s+[-\d.]+\s+([\d.]+)\s+([\d.]+)\s*"/.exec(svg);
  const w = box ? Number(box[1]) : 0, h = box ? Number(box[2]) : 0;
  return w > 0 && h > 0 ? w / h : 1.5;
}
