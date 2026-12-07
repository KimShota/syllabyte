import { useEffect, useState } from "react";
import { StyleSheet, View } from "react-native";
import { router } from "expo-router";
import type { PrecheckView } from "@syllabyte/core/types";
import { Button } from "./Button";
import { Glow } from "./Glow";
import { Icon } from "./Icon";
import { FadeIn, PulseAura, Spin, useCycle } from "./Motion";
import { ProgressBar } from "./ProgressBar";
import { T } from "./T";
import { precheckHref } from "./precheckHref";
import type { Ku } from "@/data/types";
import { colors, fonts, radius, shadow } from "@/theme/tokens";

/** How long each topic title shows, alone, before the next one fades in, so it can be read (pilot feedback, 2026-12). */
const TOPIC_EVERY_MS = 3000;

/**
 * What a lecture's page shows until its check is done, in place of the roadmap (pilot 2026-11: students saw every
 * topic "Drafting from slides" and couldn't tell anything was happening, or that the check came first). The videos
 * are made from the check's answers, so nothing is being made yet. While the check's questions are being written the
 * page says so with a 0–100% bar, says the check comes before the videos and shows the lecture's topics one at a
 * time, to read while waiting. Once the check is ready only the card to start (or continue) it is left. Each topic shows
 * its title and its teaser, a line on what it is about written to give nothing away (deck_kus.write_teasers), never
 * its summary: that states the results the check is about to ask for.
 */
export function PrecheckGate({ check, kus }: { check: PrecheckView; kus: Ku[] }) {
  const writing = check.questions_ready ?? null;
  const topicAt = useCycle(writing ? kus.length : 0, TOPIC_EVERY_MS);
  const started = check.answered > 0;
  const title = writing ? "You first need to take quizzes"
    : started ? "Finish your quick check to unlock your videos" : "Take the quick check to unlock your videos";
  const body = writing
    ? "We're generating quizzes right now. We will use your answers to personalize videos."
    : `${check.total} questions, no grade. Your answers decide what each video explains, so your videos are made once you finish.`;
  const writtenPct = writing ? Math.round((writing.ready / Math.max(1, writing.total)) * 100) : 0;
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
        <T variant="cardTitle" style={[{ textAlign: "center" }, writing && { fontFamily: fonts.bold }]} accessibilityRole="header">{title}</T>
        <T variant="body" color={colors.onSurfaceVariant} style={{ textAlign: "center" }}>{body}</T>
        {writing || started ? (
          <View style={{ alignSelf: "stretch", gap: 6 }}>
            <ProgressBar value={writing ? writing.ready / Math.max(1, writing.total) : check.answered / Math.max(1, check.total)}
              height={8} color={writing ? colors.primary : colors.secondary} track={colors.outlineVariant} />
            <T variant="caption" color={colors.onSurfaceVariant} style={{ textAlign: "center" }}>
              {writing ? `Writing your questions: ${writtenPct}%` : `${check.answered} of ${check.total} answered`}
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

      {writing ? (
        <View style={styles.card}>
          <T variant="bodySemibold">What this lecture covers</T>
          {kus.length ? (
            <FadeIn key={topicAt} visible style={styles.topic}>
              <T variant="codeSm" color={colors.primary} style={{ fontFamily: fonts.monoSemibold }}>
                TOPIC {topicAt + 1} OF {kus.length}
              </T>
              <T variant="bodySemibold" numberOfLines={3}>{kus[topicAt].title}</T>
              {kus[topicAt].teaser ? (
                <T variant="body" color={colors.onSurfaceVariant} numberOfLines={3}>{kus[topicAt].teaser}</T>
              ) : null}
            </FadeIn>
          ) : null}
        </View>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  hero: { alignItems: "center", gap: 10, padding: 20, borderRadius: radius.lg, backgroundColor: colors.surfaceContainerLowest, ...shadow.card },
  badgeWrap: { width: 84, height: 84, alignItems: "center", justifyContent: "center", marginBottom: 4 },
  badge: { width: 64, height: 64, borderRadius: 32, alignItems: "center", justifyContent: "center", backgroundColor: colors.primaryTint },
  card: { padding: 16, borderRadius: radius.lg, backgroundColor: colors.surfaceContainerLowest, borderWidth: 1, borderColor: colors.outlineVariant, gap: 4 },
  // room for a three-line title, so the card keeps its height as the topics change
  topic: { gap: 4, marginTop: 10, padding: 14, minHeight: 150, borderRadius: radius.md, backgroundColor: colors.primaryTint },
});

/** How long the demo spends "writing" each topic's questions. */
const DEMO_TOPIC_MS = 5000;

/**
 * Development only: long-press a lecture's title (or open it with `?demo=precheck`) to see its check gate go through
 * both states without a real upload: the questions being written (0 to 100%, one topic every few seconds), then ready
 * to start. Each `run` starts it over from 0%. Starting the check opens the real one when one is due, so the demo is for
 * looking at the page, not for answering.
 */
export function useDemoPrecheck(run: number, lectureN: number, title: string, topics: number, real: PrecheckView | null) {
  const [ready, setReady] = useState(0);
  useEffect(() => setReady(0), [run]);
  useEffect(() => {
    if (!run || ready >= topics) return;
    const t = setTimeout(() => setReady((r) => r + 1), DEMO_TOPIC_MS);
    return () => clearTimeout(t);
  }, [run, ready, topics]);
  if (!run) return null;
  const base: PrecheckView = real ?? { sitting_id: `lecture-${lectureN}`, lecture_n: lectureN, title, total: topics, answered: 0 };
  return { ...base, lecture_n: lectureN, answered: 0, questions_ready: ready < topics ? { ready, total: topics } : null };
}
