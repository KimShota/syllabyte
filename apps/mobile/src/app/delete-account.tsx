import { useState } from "react";
import { ScrollView, StyleSheet, View } from "react-native";
import { router } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { ApiError } from "@syllabyte/core/api/remote";
import { Button } from "@/components/Button";
import { BackButton, Header } from "@/components/Header";
import { Icon } from "@/components/Icon";
import { T } from "@/components/T";
import { resetPrefs } from "@/state/app";
import { removeProfilePhoto } from "@/state/photo";
import { deleteBackendAccount, useSession } from "@/state/session";
import { colors, fonts, radius, shadow, space } from "@/theme/tokens";

/** What deleting takes away and what it leaves, as apps/server/src/accounts.ts does it. */
const WHAT_HAPPENS = [
  "Your sign-in, progress, quiz answers and questionnaire answers are deleted, including any research data collected from you. If you are taking part in the study, this also ends your part in it.",
  "Files you uploaded are deleted, unless they became your course's shared syllabus or slides. Questions and videos made for your course stay for your classmates and don't name you.",
  "This can't be undone. You can make a new account later, but it starts from the beginning.",
];

/**
 * Delete account (Profile > Help): Apple requires it of an app that creates accounts. Two steps, so a stray tap never
 * deletes: the first button asks, the second deletes.
 */
export default function DeleteAccount() {
  const insets = useSafeAreaInsets();
  const { email } = useSession();
  const [sure, setSure] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function remove() {
    setBusy(true);
    setError(null);
    try {
      await deleteBackendAccount();
      removeProfilePhoto();
      resetPrefs();
      if (router.canDismiss()) router.dismissAll();
      router.replace("/landing");
    } catch (cause) {
      setError(cause instanceof ApiError && cause.status === 0
        ? "Can't reach the server, so nothing was deleted. Check your connection and try again."
        : "Your account wasn't deleted. Try again, or report the problem.");
      setBusy(false);
    }
  }

  return (
    <View style={styles.screen}>
      <Header
        left={
          <>
            <BackButton />
            <T variant="bodySemibold" accessibilityRole="header">
              Delete account
            </T>
          </>
        }
      />
      <ScrollView contentContainerStyle={[styles.content, { paddingBottom: insets.bottom + 40 }]}>
        <View style={styles.card}>
          <View style={styles.badge}>
            <Icon name="delete-outline" size={28} color={colors.error} />
          </View>
          <T variant="cardTitle" style={{ textAlign: "center" }}>
            Delete {email ?? "your account"}?
          </T>
          <View style={styles.list}>
            {WHAT_HAPPENS.map((line) => (
              <View key={line} style={styles.item}>
                <T variant="body" color={colors.onSurfaceVariant}>•</T>
                <T variant="body" color={colors.onSurfaceVariant} style={{ flex: 1 }}>{line}</T>
              </View>
            ))}
          </View>
          {sure ? (
            <>
              <T variant="bodySemibold" style={{ textAlign: "center" }} accessibilityLiveRegion="polite">
                Delete your account and its data now?
              </T>
              <Button kind="danger" label={busy ? "Deleting…" : "Yes, delete my account"} disabled={busy} onPress={() => void remove()} />
              <Button kind="ghost" label="Keep my account" disabled={busy} onPress={() => { setSure(false); setError(null); }} />
            </>
          ) : (
            <>
              <Button kind="danger" label="Delete account" onPress={() => setSure(true)} />
              <Button kind="ghost" label="Cancel" onPress={() => router.back()} />
            </>
          )}
          {error ? <T variant="caption" color={colors.error} accessibilityRole="alert" style={{ fontFamily: fonts.medium }}>{error}</T> : null}
        </View>
      </ScrollView>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.surface },
  content: { paddingHorizontal: space.gutter, paddingTop: 8 },
  card: { backgroundColor: colors.surfaceContainerLowest, borderRadius: radius.card, padding: 20, gap: 12, ...shadow.card },
  badge: { alignSelf: "center", width: 56, height: 56, borderRadius: 28, backgroundColor: colors.errorContainer, alignItems: "center", justifyContent: "center" },
  list: { gap: 10, marginBottom: 8 },
  item: { flexDirection: "row", gap: 8 },
});
