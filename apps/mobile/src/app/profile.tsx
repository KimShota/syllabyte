import { useState, type ReactNode } from "react";
import type { Tone } from "@syllabyte/core/types";
import { Alert, Pressable, ScrollView, StyleSheet, View } from "react-native";
import { router } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { Avatar } from "@/components/Avatar";
import { BackButton, Header } from "@/components/Header";
import { Icon, type IconName } from "@/components/Icon";
import { T } from "@/components/T";
import { api } from "@syllabyte/core/api/client";
import { endFirstModule, simulateNextDay, simulateNextWeek } from "@syllabyte/core/api/demo";
import Constants from "expo-constants";
import { BACKEND_LABEL, REMOTE } from "@/data/backend";
import { COURSE, useCourseVersion } from "@/data/course";
import { SPEEDS, setPrefs, signOut, speedLabel, usePrefs, useQuery } from "@/state/app";
import { useSession } from "@/state/session";
import { useMyCourse } from "@/state/course";
import { pickProfilePhoto, removeProfilePhoto, type PhotoSource } from "@/state/photo";
import { colors, fonts, radius, shadow, space } from "@/theme/tokens";

/** The study's first questionnaire (plan/study-instruments-plan.md). */
const ABOUT_YOU = "baseline";

/** The student the demo shows when there is no backend to sign in to. */
const DEMO_STUDENT = { name: "Alex Rivera" };

export default function Profile() {
  useCourseVersion();
  const insets = useSafeAreaInsets();
  const { speed, photoUri } = usePrefs();
  // the study's "About you" questionnaire, for research participants: always here, whatever was put off on Home
  const aboutYou = useQuery(() => api.getBattery(ABOUT_YOU));
  const me = useQuery(() => api.getMe());
  const aboutYouStatus = !aboutYou ? null : aboutYou.submitted ? "Done" : Object.keys(aboutYou.answers).length ? "In progress" : "Not started";
  const { email } = useSession();
  const myCourse = useMyCourse();
  // with a backend the student is who signed in; without one, the demo student
  const name = REMOTE ? (email ?? "Signed in") : DEMO_STUDENT.name;
  const initials = REMOTE
    ? (email?.[0] ?? "?").toUpperCase()
    : DEMO_STUDENT.name
        .split(" ")
        .map((w) => w[0])
        .join("");

  return (
    <View style={styles.screen}>
      <Header
        left={
          <>
            <BackButton />
            <T variant="bodySemibold" accessibilityRole="header">
              Student Profile
            </T>
          </>
        }
      />
      <ScrollView contentContainerStyle={[styles.content, { paddingBottom: insets.bottom + 40 }]}>
        <View style={styles.card}>
          <View style={styles.identity}>
            <Pressable
              accessibilityRole="button"
              accessibilityLabel={photoUri ? "Change profile photo" : "Add profile photo"}
              onPress={() => editPhoto(!!photoUri)}
              hitSlop={6}
            >
              <Avatar
                size={64}
                backgroundColor={colors.primaryFixed}
                fallback={
                  <T variant="cardTitle" color={colors.primaryDeep} style={{ fontFamily: fonts.bold }}>
                    {initials}
                  </T>
                }
              />
              <View style={styles.photoBadge}>
                <Icon name="photo-camera" size={13} color={colors.onPrimary} />
              </View>
            </Pressable>
            <View style={{ flex: 1, gap: 2 }}>
              <Pressable onLongPress={REMOTE ? undefined : openDemoMenu} delayLongPress={1000} accessibilityRole="text">
                <T variant="cardTitle" numberOfLines={1}>
                  {name}
                </T>
              </Pressable>
              <Pressable accessibilityRole="button" onPress={() => editPhoto(!!photoUri)} hitSlop={8} style={styles.photoLink}>
                <T variant="caption" color={colors.primary} style={{ fontFamily: fonts.semibold }}>
                  {photoUri ? "Change photo" : "Add a photo"}
                </T>
              </Pressable>
            </View>
          </View>

          <View style={styles.list}>
            <Group label="Academic Preferences" />
            <Row icon="speed" label="Playback speed default">
              <Pressable
                accessibilityRole="button"
                accessibilityLabel={`Playback speed default, ${speed}x. Tap to change`}
                onPress={() => setPrefs({ speed: SPEEDS[(SPEEDS.indexOf(speed) + 1) % SPEEDS.length] })}
                style={styles.speedChip}
              >
                <T variant="codeSm" color={colors.primaryDeep} style={{ fontFamily: fonts.monoSemibold }}>
                  {speedLabel(speed)}
                </T>
              </Pressable>
            </Row>
            {/* switched off on the server (SYLLABYTE_DIALOGUE_TONE=off): not offered */}
            {me && me.course.config.dialogue_tone !== false ? <ToneSetting tone={me.settings.dialogue_tone ?? "casual"} /> : null}
            {!REMOTE || myCourse?.status === "ready" ? <Row
              icon="folder-open"
              label="Syllabus & Course Slides"
              chevron
              onPress={() => router.push({ pathname: "/course/[courseId]/files", params: { courseId: COURSE.id } })}
            /> : null}
            {aboutYou && aboutYouStatus ? (
              <Row icon="assignment" label={aboutYou.title} chevron onPress={() => router.push({ pathname: "/study/[id]", params: { id: ABOUT_YOU } })}>
                <View style={[styles.statusChip, aboutYou.submitted && { backgroundColor: colors.secondaryContainer }]}>
                  <T variant="codeSm" color={aboutYou.submitted ? colors.onSecondaryContainer : colors.primaryDeep} style={{ fontFamily: fonts.monoSemibold }}>
                    {aboutYouStatus}
                  </T>
                </View>
              </Row>
            ) : null}
            <Group label="Help" />
            <Row icon="flag" label="Report a problem" chevron onPress={() => router.push("/report")} />
            {REMOTE ? <Row icon="delete-outline" label="Delete account" chevron onPress={() => router.push("/delete-account")} /> : null}
            <Pressable
              accessibilityRole="button"
              onPress={() => {
                removeProfilePhoto();
                signOut();
                if (router.canDismiss()) router.dismissAll();
                router.replace(REMOTE ? "/landing" : "/welcome");
              }}
              style={({ pressed }) => [styles.signOut, pressed && { backgroundColor: colors.surfaceContainerHighest }]}
            >
              <Icon name="logout" size={18} color={colors.onSurfaceVariant} />
              <T variant="bodySemibold" color={colors.onSurfaceVariant}>
                Sign out
              </T>
            </Pressable>
          </View>
        </View>
        {/* which setup this copy of the app is in (deploy/README.md): the laptop, or the study's servers */}
        <T variant="caption" color={colors.onSurfaceVariant} style={styles.version}>
          SyllaByte {Constants.expoConfig?.version ?? ""} · {BACKEND_LABEL}
        </T>
      </ScrollView>
    </View>
  );
}

async function takeOrChoose(source: PhotoSource) {
  const result = await pickProfilePhoto(source);
  if (result === "denied") {
    Alert.alert("Camera is off", "Allow camera access for SyllaByte in Settings to take a photo, or choose one from your library.");
  } else if (result === "unavailable") {
    Alert.alert(source === "camera" ? "No camera available" : "Couldn't open your photos", "Try the other option.");
  }
}

/** Profile photo: take one, choose one, or (when there is one) remove it. */
function editPhoto(hasPhoto: boolean) {
  Alert.alert("Profile photo", undefined, [
    { text: "Take photo", onPress: () => void takeOrChoose("camera") },
    { text: "Choose from library", onPress: () => void takeOrChoose("library") },
    ...(hasPhoto ? [{ text: "Remove photo", style: "destructive" as const, onPress: removeProfilePhoto }] : []),
    { text: "Cancel", style: "cancel" as const },
  ]);
}

/**
 * Facilitator controls (like apps/web's demo menu), for walking a study session through time: hidden behind a
 * one-second press on the student's name.
 */
function openDemoMenu() {
  Alert.alert("Demo controls", "For facilitators. These move the app's clock.", [
    { text: "Simulate next day", onPress: simulateNextDay },
    { text: "Simulate next week (the next lecture's check)", onPress: simulateNextWeek },
    { text: "End module 1 (its questionnaire)", onPress: endFirstModule },
    { text: "Cancel", style: "cancel" },
  ]);
}

/** How the videos' two characters talk (plan/dialogue-tone-plan.md). */
const TONE_OPTIONS: { id: Tone; label: string; description: string }[] = [
  { id: "casual", label: "Casual & conversational", description: "Friendly explanations, natural reactions, and occasional appropriate humor." },
  { id: "academic", label: "Academic & straightforward", description: "Clear, professional dialogue with minimal slang or jokes." },
];

/**
 * The dialogue tone: saved at once on a tap, for the videos made from then on. A video already made keeps the tone it
 * was made in, so the note says so.
 */
function ToneSetting({ tone }: { tone: Tone }) {
  const [picked, setPicked] = useState<Tone | null>(null);
  const [error, setError] = useState<string | null>(null);
  const current = picked ?? tone;
  const choose = async (id: Tone) => {
    if (id === current) return;
    setPicked(id);
    setError(null);
    try {
      await api.updateSettings({ dialogue_tone: id });
    } catch {
      setPicked(null);
      setError("That didn't save. Check your connection and try again.");
    }
  };
  return (
    <View style={styles.toneBox}>
      <T variant="bodySemibold" accessibilityRole="header">
        How should the characters speak?
      </T>
      <View accessibilityRole="radiogroup" style={{ gap: 4 }}>
        {TONE_OPTIONS.map((o) => {
          const on = current === o.id;
          return (
            <Pressable
              key={o.id}
              accessibilityRole="radio"
              accessibilityState={{ checked: on }}
              accessibilityLabel={`${o.label}. ${o.description}`}
              onPress={() => void choose(o.id)}
              style={({ pressed }) => [styles.toneOption, pressed && { backgroundColor: colors.surfaceContainerLow }]}
            >
              <Icon name={on ? "radio-button-checked" : "radio-button-unchecked"} size={22} color={on ? colors.primary : colors.outline} />
              <View style={{ flex: 1, gap: 2 }}>
                <T variant="body">{o.label}</T>
                <T variant="caption" color={colors.onSurfaceVariant}>
                  {o.description}
                </T>
              </View>
            </Pressable>
          );
        })}
      </View>
      <T variant="caption" color={colors.onSurfaceVariant}>
        Applies to videos made from now on. Videos you already have stay as they are.
      </T>
      {error ? (
        <T variant="caption" color={colors.error}>
          {error}
        </T>
      ) : null}
    </View>
  );
}

function Group({ label }: { label: string }) {
  return (
    <T variant="codeSm" color={colors.onSurfaceVariant} style={styles.group}>
      {label}
    </T>
  );
}

function Row({ icon, label, children, onPress, chevron }: { icon: IconName; label: string; children?: ReactNode; onPress?: () => void; chevron?: boolean }) {
  const body = (
    <>
      <View style={styles.rowLeft}>
        <View style={styles.rowIcon}>
          <Icon name={icon} size={19} color={colors.onSurfaceVariant} />
        </View>
        <T variant="body">{label}</T>
      </View>
      {children}
      {chevron ? <Icon name="chevron-right" size={18} color={colors.outline} /> : null}
    </>
  );
  if (!onPress) return <View style={styles.row}>{body}</View>;
  return (
    <Pressable accessibilityRole="button" onPress={onPress} style={({ pressed }) => [styles.row, pressed && { backgroundColor: colors.surfaceContainerLow }]}>
      {body}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.surface },
  content: { paddingHorizontal: space.gutter, paddingTop: 8 },
  card: { backgroundColor: colors.surfaceContainerLowest, borderRadius: radius.card, overflow: "hidden", ...shadow.card },
  identity: { flexDirection: "row", alignItems: "center", gap: 12, padding: 16, backgroundColor: colors.surfaceContainerLow },
  photoBadge: {
    position: "absolute",
    right: -2,
    bottom: -2,
    width: 24,
    height: 24,
    borderRadius: 12,
    backgroundColor: colors.primary,
    borderWidth: 2,
    borderColor: colors.surfaceContainerLow,
    alignItems: "center",
    justifyContent: "center",
  },
  photoLink: { alignSelf: "flex-start", minHeight: 24, justifyContent: "center" },
  list: { padding: 16, gap: 4 },
  group: { textTransform: "uppercase", letterSpacing: 1.6, paddingHorizontal: 8, paddingTop: 10, paddingBottom: 4 },
  row: { minHeight: 48, paddingHorizontal: 12, borderRadius: radius.lg, flexDirection: "row", alignItems: "center", justifyContent: "space-between" },
  rowLeft: { flexDirection: "row", alignItems: "center", gap: 12, flex: 1 },
  rowIcon: { width: 32, height: 32, borderRadius: radius.md, backgroundColor: colors.surfaceContainer, alignItems: "center", justifyContent: "center" },
  statusChip: { height: 28, paddingHorizontal: 10, marginRight: 4, borderRadius: radius.full, backgroundColor: colors.primaryTint, alignItems: "center", justifyContent: "center" },
  speedChip: { minWidth: 48, height: 32, paddingHorizontal: 12, borderRadius: radius.full, backgroundColor: colors.surfaceContainer, alignItems: "center", justifyContent: "center" },
  version: { textAlign: "center", marginTop: 16, paddingHorizontal: 8 },
  toneBox: { paddingHorizontal: 12, paddingVertical: 8, gap: 6 },
  toneOption: { minHeight: 48, flexDirection: "row", alignItems: "center", gap: 12, paddingVertical: 8, paddingHorizontal: 4, borderRadius: radius.lg },
  signOut: {
    marginTop: 12,
    minHeight: 48,
    borderRadius: radius.lg,
    backgroundColor: colors.surfaceContainer,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 8,
  },
});
