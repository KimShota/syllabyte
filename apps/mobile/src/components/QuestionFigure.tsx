import { useState } from "react";
import { View } from "react-native";
import { SvgXml } from "react-native-svg";
import { figureAspect } from "@/data/figure";

/**
 * A question's figure (assessment_agent/question_figure.py draws it from the question's own data): as wide as the
 * card, in its own proportions. A screen reader hears the figure in words instead.
 */
export function QuestionFigure({ svg, alt }: { svg: string; alt?: string | null }) {
  const [width, setWidth] = useState(0);
  const aspect = figureAspect(svg);
  return (
    <View
      onLayout={(e) => setWidth(e.nativeEvent.layout.width)}
      accessible
      accessibilityRole="image"
      accessibilityLabel={alt ? `Figure: ${alt}` : "Figure"}
      style={{ width: "100%", aspectRatio: aspect }}
    >
      {width > 0 ? <SvgXml xml={svg} width={width} height={width / aspect} /> : null}
    </View>
  );
}
