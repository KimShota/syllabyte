import { useState, type ReactNode } from "react";
import { ScrollView, StyleSheet, View, type AccessibilityRole, type StyleProp, type TextStyle, type ViewStyle } from "react-native";
import { questionLabel, questionParts } from "@syllabyte/core/questionContent";
import { texToSvg } from "@/data/tex";
import { MathView, mathWidth } from "./MathView";
import { T } from "./T";
import { colors, fonts, type } from "@/theme/tokens";

/** Unicode symbols remain text; LaTeX between $…$ (inline) or $$…$$ (own line) is drawn as maths. Code/data blocks
 * keep indentation and scroll without shrinking. A formula too wide for the line, or $$…$$, gets its own row and
 * scrolls sideways; a formula MathJax can't read is shown as its source. */
export function QuestionText({ children, variant = "body", color = colors.onSurface, style, textStyle, accessibilityRole }:
  { children: string; variant?: keyof typeof type; color?: string; style?: StyleProp<ViewStyle>; textStyle?: StyleProp<TextStyle>; accessibilityRole?: AccessibilityRole }) {
  const [width, setWidth] = useState(Infinity);
  const fontSize = StyleSheet.flatten([type[variant], textStyle])?.fontSize ?? type[variant].fontSize;
  const parts = questionParts(children);
  const rows: ReactNode[] = [];
  let inline: ReactNode[] = [];
  const flush = () => {
    if (!inline.length) return;
    rows.push(<T key={rows.length} variant={variant} color={color} style={textStyle}>{inline}</T>);
    inline = [];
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
      } else if (display || mathWidth(svg, fontSize) > width) {
        block(`math-${index}`, <MathView svg={svg} tex={part.text} fontSize={fontSize} color={color} />, true);
      } else {
        inline.push(<MathView key={index} svg={svg} tex={part.text} fontSize={fontSize} color={color} inline />);
      }
      continue;
    }
    // a $$…$$ line's own newlines would add blank lines around its row
    let text = part.text;
    if (parts[index - 1]?.kind === "displayMath") text = text.replace(/^\r?\n/, "");
    if (parts[index + 1]?.kind === "displayMath") text = text.replace(/\r?\n$/, "");
    if (text) inline.push(<T key={index} variant={variant} color={color} style={[textStyle, part.kind === "inlineCode" && { fontFamily: fonts.mono }]}>{text}</T>);
  }
  flush();
  return <View accessible={accessibilityRole ? true : undefined} accessibilityRole={accessibilityRole}
    accessibilityLabel={accessibilityRole ? questionLabel(children) : undefined}
    onLayout={(e) => setWidth(e.nativeEvent.layout.width)}
    style={[{ minWidth: 0, flexShrink: 1 }, style]}>{rows}</View>;
}
