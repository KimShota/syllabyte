import { StyleSheet, View } from "react-native";
import { router } from "expo-router";
import type { PrecheckView } from "@syllabyte/core/types";
import { Button } from "./Button";
import { Glow } from "./Glow";
import { Icon, type IconName } from "./Icon";
import { PulseAura, Spin } from "./Motion";
import { ProgressBar } from "./ProgressBar";
import { T } from "./T";
import { precheckHref } from "./TaskCards";
import type { Ku } from "@/data/types";
import { colors, fonts, radius, shadow } from "@/theme/tokens";

const STEPS: { icon: IconName; label: string }[] = [
  { icon: "fact-check", label: "Quick check" },
  { icon: "movie-creation", label: "Your videos are made" },
  { icon: "play-circle-outline", label: "Watch and practice" },
];

/**
 * What a lecture's page shows until its check is done, in place of the roadmap (pilot 2026-11: students saw every
 * topic "Drafting from slides" and couldn't tell anything was happening, or that the check came first). The videos
 * are made from the check's answers, so nothing is being made yet: the page says what to do, shows the questions
 * being written while they are, and lists the lecture's topics by title. Titles only: a topic's summary could give
 * a check question's answer away.
 */
export function PrecheckGate({ check, kus }: { check: PrecheckView; kus: Ku[] }) {
  const writing = check.questions_ready ?? null;
  const started = check.answered > 0;
  const title = writing ? "Getting your quick check ready"
    : started ? "Finish your quick check to unlock your videos" : "Take the quick check to unlock your videos";
  const body = writing
    ? "We're writing the questions from your slides. It takes a minute or two: see what this lecture covers below in the meantime."
    : `${check.total} questions, no grade. Your answers decide what each video explains, so your videos are made once you finish.`;
  return (
    <View style={{ gap: 16 }}>
      <View style={styles.hero}>
        <View style={styles.badgeWrap}>
          {writing ? <Glow size={120} color={colors.primaryFixedDim} opacity={0.6} /> : <PulseAura size={84} color={colors.primaryFixed} />}
          <View style={styles.badge}>
            {writing ? (
              <Spin duration={2400}>
                <Icon name="autorenew" size={34} color={colors.primary} />
              </Spin>
            ) : (
              <Icon name="fact-check" size={34} color={colors.primary} />
            )}
          </View>
        </View>
        <T variant="cardTitle" style={{ textAlign: "center" }} accessibilityRole="header">{title}</T>
        <T variant="body" color={colors.onSurfaceVariant} style={{ textAlign: "center" }}>{body}</T>
        {writing || started ? (
          <View style={{ alignSelf: "stretch", gap: 6 }}>
            <ProgressBar value={writing ? writing.ready / Math.max(1, writing.total) : check.answered / Math.max(1, check.total)}
              height={8} color={writing ? colors.primary : colors.secondary} track={colors.outlineVariant} />
            <T variant="caption" color={colors.onSurfaceVariant} style={{ textAlign: "center" }}>
              {writing ? `${writing.ready} of ${writing.total} topics ready` : `${check.answered} of ${check.total} answered`}
            </T>
          </View>
        ) : null}
        <Button
          label={writing ? "Start when it's ready" : started ? "Continue the check" : "Start the check"}
          icon={writing ? "hourglass-empty" : undefined}
          disabled={Boolean(writing)}
          onPress={() => router.push(precheckHref(check))}
          style={{ alignSelf: "stretch" }}
        />
      </View>

      <View style={styles.steps} accessible accessibilityLabel={`Step 1 of 3: ${STEPS[0].label}. Then ${STEPS[1].label.toLowerCase()}, then ${STEPS[2].label.toLowerCase()}.`}>
        {STEPS.map((s, i) => (
          <View key={s.label} style={styles.step}>
            <View style={[styles.stepDot, i === 0 && styles.stepDotNow]}>
              <Icon name={s.icon} size={18} color={i === 0 ? colors.onPrimary : colors.outline} />
            </View>
            <T variant="caption" color={i === 0 ? colors.primary : colors.onSurfaceVariant}
              style={[{ textAlign: "center", fontSize: 12, lineHeight: 15 }, i === 0 && { fontFamily: fonts.semibold }]}>
              {s.label}
            </T>
          </View>
        ))}
      </View>

      <View style={styles.card}>
        <T variant="bodySemibold">What this lecture covers</T>
        <T variant="caption" color={colors.onSurfaceVariant}>
          {kus.length} {kus.length === 1 ? "topic" : "topics"}, one short video each, made for you after the check.
        </T>
        <View style={{ marginTop: 8, gap: 10 }}>
          {kus.map((ku, i) => (
            <View key={ku.id} style={styles.topic}>
              <View style={styles.topicN}>
                <T variant="codeSm" color={colors.primary} style={{ fontFamily: fonts.monoSemibold }}>{i + 1}</T>
              </View>
              <T variant="body" style={{ flex: 1 }}>{ku.title}</T>
              <Icon name="lock-outline" size={18} color={colors.outline} />
            </View>
          ))}
        </View>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  hero: { alignItems: "center", gap: 10, padding: 20, borderRadius: radius.lg, backgroundColor: colors.surfaceContainerLowest, ...shadow.card },
  badgeWrap: { width: 84, height: 84, alignItems: "center", justifyContent: "center", marginBottom: 4 },
  badge: { width: 64, height: 64, borderRadius: 32, alignItems: "center", justifyContent: "center", backgroundColor: colors.primaryTint },
  steps: { flexDirection: "row", gap: 8, paddingHorizontal: 4 },
  step: { flex: 1, alignItems: "center", gap: 6 },
  stepDot: { width: 36, height: 36, borderRadius: 18, alignItems: "center", justifyContent: "center", backgroundColor: colors.surfaceContainerHigh },
  stepDotNow: { backgroundColor: colors.primary },
  card: { padding: 16, borderRadius: radius.lg, backgroundColor: colors.surfaceContainerLowest, borderWidth: 1, borderColor: colors.outlineVariant, gap: 4 },
  topic: { flexDirection: "row", alignItems: "center", gap: 12 },
  topicN: { width: 28, height: 28, borderRadius: 14, alignItems: "center", justifyContent: "center", backgroundColor: colors.primaryTint },
});
