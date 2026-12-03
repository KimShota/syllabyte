import { ScrollView, StyleSheet, View } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { api } from "@syllabyte/core/api/client";
import type { SittingReview } from "@syllabyte/core/types";
import { Button } from "@/components/Button";
import { Glow } from "@/components/Glow";
import { Icon, type IconName } from "@/components/Icon";
import { ProgressBar } from "@/components/ProgressBar";
import { QuestionFigure } from "@/components/QuestionFigure";
import { QuestionText } from "@/components/QuestionText";
import { T } from "@/components/T";
import { firstUpNext } from "@/data/selectors";
import { useQuery } from "@/state/app";
import { fetchProgress } from "@/state/progress";
import { colors, radius, shadow } from "@/theme/tokens";
import { lectureNumber } from "@/data/course";

const LETTERS = ["A", "B", "C", "D", "E"];

/**
 * After the check before a lecture: the levels are published and the playlist rebuilt (plan D11). The student sees
 * how they did on each topic and every question with the right answer and why (pilot fix list: pre-check feedback).
 */
export default function LectureChecked() {
  const insets = useSafeAreaInsets();
  const { sitting: id = "", from } = useLocalSearchParams<{ sitting?: string; from?: string }>();
  // opened again from the lecture page, to look back at the answers: just a way back
  const revisit = from === "lecture";
  const sitting = useQuery(() => api.getSitting(id), [id]);
  const review = useQuery(() => api.getSittingReview(id), [id]);
  const n = sitting?.lecture_n;
  const answers = review?.answers ?? [];
  const right = answers.filter((a) => a.correct === true).length;

  function home() {
    if (router.canDismiss()) router.dismissAll();
    router.replace("/");
  }

  async function watch() {
    const ku = firstUpNext(await fetchProgress());
    home();
    if (ku) router.push({ pathname: "/player/[kuId]", params: { kuId: ku.id } });
  }

  return (
    <View style={[styles.screen, { paddingTop: insets.top, paddingBottom: insets.bottom + 16 }]}>
      <ScrollView contentContainerStyle={styles.content}>
        <Glow size={360} color={colors.secondary} opacity={0.12} style={{ top: -80, alignSelf: "center" }} />
        <View style={styles.hero}>
          <View style={styles.badge}>
            <Icon name="check" size={32} color={colors.onPrimary} />
          </View>
          <T variant="eyebrow" color={colors.secondary}>
            {n ? `Before Lecture ${lectureNumber(n)}` : "Lecture check"}
          </T>
          <T variant="title" style={{ textAlign: "center" }} accessibilityRole="header">
            {answers.length ? `${right} of ${answers.length} right` : "Check done"}
          </T>
          <T variant="body" color={colors.onSurfaceVariant} style={{ textAlign: "center", maxWidth: 300 }}>
            {n ? `Your Lecture ${lectureNumber(n)} videos are now tuned to what you know.` : "Your videos are now tuned to what you know."} Nothing here is graded.
          </T>
        </View>

        {review && review.topics.length ? <Topics topics={review.topics} /> : null}

        {answers.length ? (
          <View style={{ gap: 12 }}>
            <T variant="cardTitle" accessibilityRole="header">Your answers</T>
            {answers.map((a, i) => <Answer key={a.item_id} answer={a} number={i + 1} />)}
          </View>
        ) : null}
      </ScrollView>
      <View style={styles.footer}>
        {revisit ? <Button label="Back" icon="arrow-back" height={56} onPress={() => router.back()} /> : <>
          <Button label="Watch Next Video" trailingIcon="arrow-forward" height={56} onPress={() => void watch()} />
          <Button label="Back to Home" kind="secondary" onPress={home} />
        </>}
      </View>
    </View>
  );
}

function Topics({ topics }: { topics: SittingReview["topics"] }) {
  return (
    <View style={styles.card}>
      <T variant="cardTitle" accessibilityRole="header">By topic</T>
      {topics.map((t) => (
        <View key={`${t.ku_id}-${t.title}`} style={{ gap: 6 }}>
          <View style={styles.topicRow}>
            <T variant="bodySemibold" style={{ flex: 1 }}>{t.title}</T>
            <T variant="codeSm" color={t.correct === t.total ? colors.secondary : colors.onSurfaceVariant}>
              {t.correct}/{t.total}
            </T>
          </View>
          <ProgressBar value={t.total ? t.correct / t.total : 0} height={6} color={colors.secondary} label={`${t.title}: ${t.correct} of ${t.total} right`} />
        </View>
      ))}
    </View>
  );
}

function Answer({ answer: a, number }: { answer: SittingReview["answers"][number]; number: number }) {
  const status: { icon: IconName; color: string; label: string } =
    a.correct === true ? { icon: "check-circle", color: colors.secondary, label: "Right" }
      : a.correct === false ? { icon: "cancel", color: colors.error, label: "Not quite" }
        : { icon: "help-outline", color: colors.outline, label: "Not sure yet" };
  const option = (i: number) => `${LETTERS[i] ?? i + 1}. ${a.options[i] ?? ""}`;
  return (
    <View style={styles.card}>
      <View style={styles.topicRow}>
        <Icon name={status.icon} size={20} color={status.color} />
        <T variant="bodySemibold" color={status.color}>{status.label}</T>
        <T variant="codeSm" color={colors.outline} numberOfLines={1} style={{ flex: 1, textAlign: "right" }}>
          Q{number} · {a.topic_title}
        </T>
      </View>
      <QuestionText variant="bodySemibold">{a.stem}</QuestionText>
      {a.figure_svg ? <QuestionFigure svg={a.figure_svg} alt={a.figure_alt} /> : null}
      <View style={{ gap: 4 }}>
        <T variant="caption" color={colors.onSurfaceVariant}>Your answer</T>
        {a.chosen === "not_sure" ? <T>Not sure yet</T> : <QuestionText>{option(a.chosen)}</QuestionText>}
      </View>
      {a.correct === true ? null : (
        <View style={{ gap: 4 }}>
          <T variant="caption" color={colors.onSurfaceVariant}>Right answer</T>
          <QuestionText>{option(a.correct_index)}</QuestionText>
        </View>
      )}
      {a.explanation ? (
        <View style={styles.why}>
          <T variant="caption" color={colors.primary}>Why</T>
          <QuestionText>{a.explanation}</QuestionText>
        </View>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.surface },
  content: { paddingHorizontal: 20, paddingTop: 48, paddingBottom: 24, gap: 24 },
  hero: { alignItems: "center", gap: 8 },
  badge: {
    width: 64,
    height: 64,
    borderRadius: radius.full,
    backgroundColor: colors.secondary,
    alignItems: "center",
    justifyContent: "center",
    marginBottom: 16,
    ...shadow.raised,
  },
  card: { gap: 12, padding: 18, borderRadius: radius.xl, backgroundColor: colors.surfaceContainerLowest, ...shadow.card },
  topicRow: { flexDirection: "row", alignItems: "center", gap: 8 },
  why: { gap: 4, padding: 12, borderRadius: radius.lg, backgroundColor: colors.primaryTint },
  footer: { gap: 10, paddingHorizontal: 20, paddingTop: 12 },
});
