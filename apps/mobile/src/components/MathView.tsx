import { View } from "react-native";
import { SvgXml } from "react-native-svg";
import { texPlain } from "@syllabyte/core/questionContent";
import type { TexSvg } from "@/data/tex";

/** TeX's glyphs look a little small next to the app's sans-serif at the same size. */
export const MATH_SCALE = 1.1;

/** A formula's width in points at this text size. */
export function mathWidth(svg: TexSvg, fontSize: number): number {
  return svg.width * fontSize * MATH_SCALE;
}

/** One formula drawn from its SVG (data/tex.ts). Inline, it sits on the surrounding text's baseline: an inline view's
 * bottom edge rests on the baseline, so the part below the baseline is moved down. */
export function MathView({ svg, tex, fontSize, color, inline }: { svg: TexSvg; tex: string; fontSize: number; color: string; inline?: boolean }) {
  const em = fontSize * MATH_SCALE;
  const width = svg.width * em, height = svg.height * em;
  return (
    <View accessible accessibilityRole="text" accessibilityLabel={texPlain(tex)}
      style={[{ width, height }, inline && { transform: [{ translateY: svg.descent * em }] }]}>
      <SvgXml xml={svg.xml} width={width} height={height} color={color} />
    </View>
  );
}
