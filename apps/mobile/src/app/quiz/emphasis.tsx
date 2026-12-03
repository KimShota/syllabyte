import { useEffect, useState } from "react";
import { Pressable, ScrollView, StyleSheet, View } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import type { Emphasis } from "@syllabyte/core/types";
import { api } from "@syllabyte/core/api/client";
import { Button } from "@/components/Button";
import { Icon } from "@/components/Icon";
import { T } from "@/components/T";
import { lectureNumber } from "@/data/course";
import { EMPHASIS_OPTIONS } from "@/data/emphasis";
import { useQuery } from "@/state/app";
import { colors, radius, shadow } from "@/theme/tokens";

/**
 * Before a lecture's check: how its videos should explain things (plan/explanation-emphasis-plan.md D7). Asked every
 * lecture, with the last choice picked already, so keeping it is one tap; the first time nothing is picked. The
 * choice is fixed once the check's first answer is in, because the videos start being made from then on.
 */
export default function EmphasisChoice() {
  const insets = useSafeAreaInsets();
  const id = useLocalSearchParams<{ sitting?: string }>().sitting ?? "week0";
  const sitting = useQuery(() => api.getSitting(id), [id]);
  // the student's own pick, else what this check already has, else their last choice (preselected: one tap to keep)
  const [picked, setPicked] = useState<Emphasis | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const last = sitting?.last_emphasis ?? null;
  const choice = picked ?? sitting?.emphasis ?? last;
  // already started (another device, or back from the questions): the choice is fixed, so go on
  useEffect(() => {
    if (sitting && sitting.emphasis_open === false) router.replace({ pathname: "/quiz/question", params: { sitting: id } });
  }, [sitting, id]);

  const lecture = sitting?.lecture_n ?? null;
  const go = async () => {
    if (!choice) return;
    setBusy(true);
    setError(null);
    try {
      await api.setSittingEmphasis(id, choice);
      router.replace({ pathname: "/quiz/question", params: { sitting: id } });
    } catch {
      setBusy(false);
      setError("That didn't save. Check your connection and try again.");
    }
  };

  return (
    <View style={[styles.screen, { paddingTop: insets.top + 16, paddingBottom: insets.bottom + 16 }]}>
      <ScrollView contentContainerStyle={styles.content}>
        <View style={{ gap: 6 }}>
          <T variant="eyebrow" color={colors.primary}>{lecture ? `Lecture ${lectureNumber(lecture)} videos` : "Your videos"}</T>
          <T variant="titleMobile" accessibilityRole="header">How should the videos explain things?</T>
          <T variant="body" color={colors.onSurfaceVariant}>
            Applies to this lecture&apos;s videos. You can choose again next lecture.
          </T>
        </View>
        <View style={{ gap: 12 }} accessibilityRole="radiogroup">
          {EMPHASIS_OPTIONS.map((o) => {
            const on = choice === o.id;
            return (
              <Pressable key={o.id} accessibilityRole="radio" accessibilityState={{ checked: on }}
                accessibilityLabel={`${o.label}${o.id === "balanced" ? ", recommended" : ""}${o.id === last ? ", same as last time" : ""}. ${o.description}`}
                onPress={() => setPicked(o.id)}
                style={({ pressed }) => [styles.option, on && styles.optionOn, pressed && { opacity: 0.8 }]}>
                <View style={[styles.optionIcon, on && { backgroundColor: colors.primary }]}>
                  <Icon name={o.icon} size={22} color={on ? colors.onPrimary : colors.primary} />
                </View>
                <View style={{ flex: 1, gap: 2 }}>
                  <View style={styles.optionHead}>
                    <T variant="bodySemibold">{o.label}</T>
                    {o.id === "balanced" ? <T variant="caption" color={colors.onSurfaceVariant}>Recommended</T> : null}
                  </View>
                  <T variant="caption" color={colors.onSurfaceVariant}>{o.description}</T>
                  {o.id === last ? (
                    <View style={styles.sameChip}>
                      <T variant="codeSm" color={colors.onSecondaryContainer}>SAME AS LAST TIME</T>
                    </View>
                  ) : null}
                </View>
                <Icon name={on ? "radio-button-checked" : "radio-button-unchecked"} size={22} color={on ? colors.primary : colors.outline} />
              </Pressable>
            );
          })}
        </View>
        <T variant="caption" color={colors.onSurfaceVariant} style={{ textAlign: "center" }}>
          Every video still covers the essential ideas and equations or code.
        </T>
        {error ? <T variant="caption" color={colors.error} style={{ textAlign: "center" }}>{error}</T> : null}
      </ScrollView>
      <Button label="Continue to the check" trailingIcon="arrow-forward" disabled={!sitting || !choice || busy} onPress={go}
        style={{ marginHorizontal: 20 }} />
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.surface },
  content: { paddingHorizontal: 20, gap: 24, paddingBottom: 24 },
  option: {
    flexDirection: "row", alignItems: "center", gap: 12, padding: 16, borderRadius: radius.lg, borderWidth: 1.5,
    borderColor: colors.surfaceContainerHighest, backgroundColor: colors.surfaceContainerLowest, ...shadow.card,
  },
  optionOn: { borderColor: colors.primary, backgroundColor: colors.primaryTint },
  optionIcon: { width: 40, height: 40, borderRadius: 20, alignItems: "center", justifyContent: "center", backgroundColor: colors.primaryTint },
  optionHead: { flexDirection: "row", alignItems: "baseline", gap: 8, flexWrap: "wrap" },
  sameChip: { alignSelf: "flex-start", marginTop: 4, paddingHorizontal: 8, paddingVertical: 2, borderRadius: radius.full, backgroundColor: colors.secondaryContainer },
});
