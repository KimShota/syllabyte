import { useState, type ReactNode } from "react";
import { ScrollView, StyleSheet, View, type AccessibilityRole, type StyleProp, type TextStyle, type ViewStyle } from "react-native";
import { questionLabel, questionParts } from "@syllabyte/core/questionContent";
import { lineOverflow, texToSvg } from "@/data/tex";
import { MATH_SCALE, MathView, mathWidth } from "./MathView";
import { T } from "./T";
import { colors, fonts, type } from "@/theme/tokens";

/** Unicode symbols remain text; LaTeX between $…$ (inline) or $$…$$ (own line) is drawn as maths. Code/data blocks
 * keep indentation and scroll without shrinking. A formula too wide for the line, or $$…$$, gets its own row and
 * scrolls sideways, and so does one much taller than the line; a formula MathJax can't read is shown as its source. */
export function QuestionText({ children, variant = "body", color = colors.onSurface, style, textStyle, accessibilityRole }:
  { children: string; variant?: keyof typeof type; color?: string; style?: StyleProp<ViewStyle>; textStyle?: StyleProp<TextStyle>; accessibilityRole?: AccessibilityRole }) {
  const [width, setWidth] = useState(Infinity);
  const sizes = StyleSheet.flatten([type[variant], textStyle]) as TextStyle | undefined;
  const fontSize = sizes?.fontSize ?? type[variant].fontSize;
  const lineHeight = sizes?.lineHeight ?? type[variant].lineHeight;
  const parts = questionParts(children);
  const rows: ReactNode[] = [];
  let inline: ReactNode[] = [];
  let lineStart = true;
  // the room the current paragraph's formulas need beyond its first and last lines
  let above = 0, below = 0;
  const flush = () => {
    if (inline.length) {
      // Text clips by default, which cut off exponents and denominators
      rows.push(<T key={rows.length} variant={variant} color={color}
        style={[textStyle, { overflow: "visible", paddingTop: above, paddingBottom: below }]}>{inline}</T>);
    }
    inline = [];
    lineStart = true;
    above = below = 0;
  };
  const block = (key: string, child: ReactNode, centred: boolean) => {
    flush();
    rows.push(
      <ScrollView key={key} horizontal style={{ maxWidth: "100%" }}
        contentContainerStyle={[{ paddingVertical: 8 }, centred && { flexGrow: 1, justifyContent: "center" }]}>
        {child}
      </ScrollView>,
    );
  };
  for (const [index, part] of parts.entries()) {
    if (part.kind === "code") {
      block(`code-${index}`, <T color={color} style={{ fontFamily: fonts.mono, fontSize: 14, lineHeight: 22 }}>{part.text}</T>, false);
      continue;
    }
    if (part.kind === "math" || part.kind === "displayMath") {
      const display = part.kind === "displayMath";
      const svg = texToSvg(part.text, display);
      if (!svg) {
        inline.push(<T key={index} variant={variant} color={color} style={[textStyle, { fontFamily: fonts.mono }]}>{part.text}</T>);
        lineStart = false;
        continue;
      }
      const over = lineOverflow(svg, fontSize * MATH_SCALE, fontSize, lineHeight);
      // a matrix or cases would run into the lines above and below
      if (display || mathWidth(svg, fontSize) > width || over.above + over.below > lineHeight / 2) {
        block(`math-${index}`, <MathView svg={svg} tex={part.text} fontSize={fontSize} color={color} />, true);
      } else {
        // iOS takes a paragraph's line height from its first character, and a formula carries none: lead with a
        // zero-width space, or a line that starts with one shrinks to its height and the formula sits too high
        if (lineStart) inline.push("\u200B");
        inline.push(<MathView key={index} svg={svg} tex={part.text} fontSize={fontSize} color={color} inline />);
        lineStart = false;
        above = Math.max(above, over.above);
        below = Math.max(below, over.below);
      }
      continue;
    }
    // a $$…$$ line's own newlines would add blank lines around its row
    let text = part.text;
    if (parts[index - 1]?.kind === "displayMath") text = text.replace(/^\r?\n/, "");
    if (parts[index + 1]?.kind === "displayMath") text = text.replace(/\r?\n$/, "");
    if (text) {
      inline.push(<T key={index} variant={variant} color={color} style={[textStyle, part.kind === "inlineCode" && { fontFamily: fonts.mono }]}>{text}</T>);
      lineStart = text.endsWith("\n");
    }
  }
  flush();
  return <View accessible={accessibilityRole ? true : undefined} accessibilityRole={accessibilityRole}
    accessibilityLabel={accessibilityRole ? questionLabel(children) : undefined}
    onLayout={(e) => setWidth(e.nativeEvent.layout.width)}
    style={[{ minWidth: 0, flexShrink: 1 }, style]}>{rows}</View>;
}
