import { Pressable, StyleSheet, View } from "react-native";
import type { VideoTerm } from "@syllabyte/core/types";
import { Icon } from "../Icon";
import { T } from "../T";
import { colors, fonts, radius, shadow } from "@/theme/tokens";

/** The height the row of chips takes, so the page can stand it just above the video's captions. */
export const TERM_ROW_H = 34;

/**
 * The terms just said (core's termsAt), each a chip the student can tap to read what it means. They sit over the
 * picture, just above the burned-in captions, so they are where the eyes already are without covering the words.
 */
export function TermChips({ terms, onOpen, style }: { terms: VideoTerm[]; onOpen: (t: VideoTerm) => void; style: object }) {
  if (!terms.length) return null;
  return (
    <View style={[styles.row, style]} pointerEvents="box-none">
      {terms.map((t) => (
        <Pressable
          key={t.term}
          accessibilityRole="button"
          accessibilityLabel={`What does ${t.term} mean?`}
          hitSlop={6}
          onPress={() => onOpen(t)}
          style={({ pressed }) => [styles.chip, pressed && { backgroundColor: colors.primaryPressed }]}
        >
          <T variant="caption" color="#fff" numberOfLines={1} style={{ fontFamily: fonts.semibold, fontSize: 13, flexShrink: 1 }}>
            {t.term}
          </T>
          <Icon name="info-outline" size={15} color={colors.primaryFixedDim} />
        </Pressable>
      ))}
    </View>
  );
}

/** A term's definition, over the paused video. Tapping outside closes it too; the video goes on as it was. */
export function TermCard({ term, bottom, playing, onClose }: { term: VideoTerm; bottom: number; playing: boolean; onClose: () => void }) {
  return (
    <View style={StyleSheet.absoluteFill} accessibilityViewIsModal>
      <Pressable accessibilityRole="button" accessibilityLabel="Close the definition" onPress={onClose} style={[StyleSheet.absoluteFill, styles.backdrop]} />
      <View style={[styles.card, { bottom }]}>
        <T variant="codeSm" color={colors.secondaryContainer} style={styles.eyebrow}>
          What it means
        </T>
        <T variant="cardTitle" color="#fff" accessibilityRole="header" style={{ fontFamily: fonts.bold, fontSize: 20, lineHeight: 26 }}>
          {term.term}
        </T>
        <T variant="body" color="#e4e4e7" style={{ fontSize: 16, lineHeight: 23 }}>
          {term.definition}
        </T>
        {term.slide != null ? (
          <T variant="caption" color="#a1a1aa">
            From slide {term.slide} of the lecture
          </T>
        ) : null}
        <Pressable accessibilityRole="button" onPress={onClose} style={({ pressed }) => [styles.button, pressed && { backgroundColor: colors.primaryPressed }]}>
          <T variant="bodySemibold" color="#fff">
            {playing ? "Keep watching" : "Close"}
          </T>
        </Pressable>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  row: { position: "absolute", left: 12, right: 72, height: TERM_ROW_H, flexDirection: "row", alignItems: "center", gap: 8, zIndex: 4 },
  chip: {
    height: TERM_ROW_H - 4,
    maxWidth: 200,
    flexDirection: "row",
    alignItems: "center",
    gap: 5,
    paddingLeft: 12,
    paddingRight: 9,
    borderRadius: radius.full,
    backgroundColor: "rgba(67,30,190,0.88)",
    borderWidth: 1,
    borderColor: "rgba(201,191,255,0.45)",
    ...shadow.float,
  },
  backdrop: { backgroundColor: "rgba(0,0,0,0.55)" },
  card: {
    position: "absolute",
    left: 16,
    right: 16,
    padding: 20,
    gap: 10,
    borderRadius: radius.card,
    backgroundColor: "rgba(23,23,23,0.97)",
    borderWidth: 1,
    borderColor: "rgba(255,255,255,0.15)",
    ...shadow.float,
  },
  eyebrow: { fontSize: 11, fontFamily: fonts.monoSemibold, textTransform: "uppercase", letterSpacing: 1 },
  button: { marginTop: 6, height: 48, borderRadius: radius.full, backgroundColor: colors.primary, alignItems: "center", justifyContent: "center" },
});
