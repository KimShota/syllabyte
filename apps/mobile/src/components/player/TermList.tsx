import { useState } from "react";
import { Pressable, ScrollView, StyleSheet, View } from "react-native";
import { firstSaid } from "@syllabyte/core/logic/terms";
import type { VideoTerm } from "@syllabyte/core/types";
import { formatTime } from "@/data/selectors";
import { Icon } from "../Icon";
import { T } from "../T";
import { colors, fonts, radius, shadow } from "@/theme/tokens";

/**
 * Every term the video uses (core's termList order: as the video first says them), opened from the Terms button under
 * Speed. Nothing about terms shows on the video itself. A tap on a term shows what it means; "Hear it" goes back to
 * where the video first says it. The video holds while the list is open and goes on as it was when it closes.
 */
export function TermList({
  terms,
  top,
  bottom,
  playing,
  onOpenTerm,
  onJump,
  onClose,
}: {
  terms: VideoTerm[];
  top: number;
  bottom: number;
  playing: boolean;
  /** a term's definition was opened (for the study's records) */
  onOpenTerm: (t: VideoTerm) => void;
  onJump: (t: number) => void;
  onClose: () => void;
}) {
  const [open, setOpen] = useState<string | null>(null);
  return (
    <View style={StyleSheet.absoluteFill} accessibilityViewIsModal>
      <Pressable accessibilityRole="button" accessibilityLabel="Close the terms" onPress={onClose} style={[StyleSheet.absoluteFill, styles.backdrop]} />
      <View style={[styles.frame, { top, bottom }]} pointerEvents="box-none">
        <View style={styles.card}>
          <View style={styles.header}>
            <T variant="codeSm" color={colors.secondaryContainer} style={styles.eyebrow}>
              Terms in this video
            </T>
            <T variant="codeSm" color="#a1a1aa" style={{ fontSize: 11 }}>
              {terms.length}
            </T>
          </View>
          <ScrollView style={{ flexShrink: 1 }} contentContainerStyle={{ gap: 8 }} showsVerticalScrollIndicator>
            {terms.map((t) => {
              const expanded = open === t.term;
              const at = firstSaid(t);
              return (
                <View key={t.term} style={[styles.row, expanded && styles.rowOpen]}>
                  <Pressable
                    accessibilityRole="button"
                    accessibilityState={{ expanded }}
                    accessibilityLabel={expanded ? t.term : `What does ${t.term} mean?`}
                    onPress={() => {
                      if (!expanded) onOpenTerm(t);
                      setOpen(expanded ? null : t.term);
                    }}
                    style={styles.rowHead}
                  >
                    <T variant="bodySemibold" color="#fff" style={{ flex: 1, fontFamily: fonts.semibold, fontSize: 16 }}>
                      {t.term}
                    </T>
                    <Icon name={expanded ? "expand-less" : "expand-more"} size={22} color="#a1a1aa" />
                  </Pressable>
                  {expanded ? (
                    <View style={styles.body}>
                      <T variant="body" color="#e4e4e7" style={{ fontSize: 15, lineHeight: 22 }}>
                        {t.definition}
                      </T>
                      <View style={styles.foot}>
                        {t.slide != null ? (
                          <T variant="caption" color="#a1a1aa" style={{ flex: 1 }}>
                            From slide {t.slide} of the lecture
                          </T>
                        ) : (
                          <View style={{ flex: 1 }} />
                        )}
                        {at != null ? (
                          <Pressable
                            accessibilityRole="button"
                            accessibilityLabel={`Hear it at ${formatTime(at)}`}
                            onPress={() => onJump(at)}
                            style={({ pressed }) => [styles.jump, pressed && { backgroundColor: "rgba(255,255,255,0.12)" }]}
                          >
                            <Icon name="replay" size={14} color={colors.secondaryContainer} />
                            <T variant="codeSm" color={colors.secondaryContainer} style={{ fontSize: 12, fontFamily: fonts.monoSemibold }}>
                              Hear it {formatTime(at)}
                            </T>
                          </Pressable>
                        ) : null}
                      </View>
                    </View>
                  ) : null}
                </View>
              );
            })}
          </ScrollView>
          <Pressable accessibilityRole="button" onPress={onClose} style={({ pressed }) => [styles.button, pressed && { backgroundColor: colors.primaryPressed }]}>
            <T variant="bodySemibold" color="#fff">
              {playing ? "Keep watching" : "Close"}
            </T>
          </Pressable>
        </View>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  backdrop: { backgroundColor: "rgba(0,0,0,0.55)" },
  frame: { position: "absolute", left: 16, right: 16, justifyContent: "flex-end" },
  card: {
    maxHeight: "100%",
    padding: 16,
    gap: 10,
    borderRadius: radius.card,
    backgroundColor: "rgba(23,23,23,0.97)",
    borderWidth: 1,
    borderColor: "rgba(255,255,255,0.15)",
    ...shadow.float,
  },
  header: { flexDirection: "row", justifyContent: "space-between", alignItems: "center", paddingHorizontal: 4, paddingTop: 4 },
  eyebrow: { fontSize: 11, fontFamily: fonts.monoSemibold, textTransform: "uppercase", letterSpacing: 1 },
  row: { borderRadius: radius.lg, backgroundColor: "rgba(255,255,255,0.06)" },
  rowOpen: { backgroundColor: "rgba(67,30,190,0.35)", borderWidth: 1, borderColor: "rgba(201,191,255,0.35)" },
  rowHead: { minHeight: 48, paddingHorizontal: 14, flexDirection: "row", alignItems: "center", gap: 8 },
  body: { paddingHorizontal: 14, paddingBottom: 12, gap: 10 },
  foot: { flexDirection: "row", alignItems: "center", gap: 8 },
  jump: { flexDirection: "row", alignItems: "center", gap: 4, paddingHorizontal: 10, paddingVertical: 6, borderRadius: radius.full, borderWidth: 1, borderColor: "rgba(255,255,255,0.2)" },
  button: { marginTop: 4, height: 48, borderRadius: radius.full, backgroundColor: colors.primary, alignItems: "center", justifyContent: "center" },
});
