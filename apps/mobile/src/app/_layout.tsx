import { useEffect, useRef, useState } from "react";
import { Pressable, StyleSheet, View } from "react-native";
import { Stack, router, usePathname } from "expo-router";
import * as Linking from "expo-linking";
import * as SplashScreen from "expo-splash-screen";
import { StatusBar } from "expo-status-bar";
import { SafeAreaProvider, useSafeAreaInsets } from "react-native-safe-area-context";
import { useFonts } from "expo-font";
import { Manrope_400Regular, Manrope_500Medium, Manrope_600SemiBold, Manrope_700Bold, Manrope_800ExtraBold } from "@expo-google-fonts/manrope";
import { JetBrainsMono_400Regular, JetBrainsMono_500Medium, JetBrainsMono_600SemiBold, JetBrainsMono_700Bold } from "@expo-google-fonts/jetbrains-mono";
import { api } from "@syllabyte/core/api/client";
import { REMOTE } from "@/data/backend";
import { setScreen, startApp, useAppReady, usePrefs, useQuery } from "@/state/app";
import { CourseSync } from "@/state/course";
import { retryConnection, useReachable, useSession } from "@/state/session";
import { canExploreBeforeBaseline, isAuthPage, sessionRedirect, signInTicket } from "@/state/sessionRoutes";
import { T } from "@/components/T";
import { ReflectionSheet } from "@/components/ReflectionSheet";
import { colors, fonts } from "@/theme/tokens";

SplashScreen.preventAutoHideAsync();
// read the saved state while the fonts load
void startApp();

/** Uploaded-course browsing stays open; the quick check still comes before learning. */
const OPEN_BEFORE_BASELINE = (pathname: string) =>
  (REMOTE && canExploreBeforeBaseline(pathname)) || isAuthPage(pathname) || pathname === "/welcome" || pathname === "/analyzing" || pathname.startsWith("/quiz") ||
  // a student can always report a problem, a broken question in the check most of all
  pathname === "/report" ||
  // adding slides is how an uploaded course gets its first questions
  /^\/course\/[^/]+\/review$/.test(pathname);

/**
 * Until the baseline is finished, learning screens send the student to the check (which resumes where they left off).
 * Home, profile, course overview and files remain open for uploaded courses, including when slides finish processing.
 */
function BaselineGate({ pathname }: { pathname: string }) {
  const me = useQuery(() => api.getMe());
  const { setupDone } = usePrefs();
  const locked = !!me && setupDone && !me.onboarding_done && me.baseline_available && !OPEN_BEFORE_BASELINE(pathname);
  useEffect(() => {
    if (locked) router.replace("/quiz");
  }, [locked]);
  return null;
}

/** Signed-out users enter through the landing page; email links can open sign-in directly. */
function SessionGate({ pathname }: { pathname: string }) {
  const { status } = useSession();
  // A link that starts the app can lose its path (Expo Go drops it, and a saved session that turns out to be over
  // sends the student to the landing page): the link's ticket is kept until it is used or they are signed in.
  const [ticket, setTicket] = useState<string | null>(null);
  const asked = useRef(false);
  useEffect(() => {
    if (!REMOTE || asked.current) return;
    asked.current = true;
    void Linking.getInitialURL().then((url) => setTicket(signInTicket(url)), () => undefined);
  }, []);
  useEffect(() => {
    if (!REMOTE) return;
    if (ticket && (status === "signedIn" || (status === "signedOut" && pathname === "/signin"))) {
      setTicket(null); // used, or the sign-in page already has it
    } else if (ticket && status === "signedOut") {
      setTicket(null);
      router.replace({ pathname: "/signin", params: { ticket } });
      return;
    }
    const destination = sessionRedirect(status, pathname);
    if (destination) router.replace(destination);
  }, [status, pathname, ticket]);
  return null;
}

/** Shown while the server can't be reached; "Try again" asks every screen to refetch. */
function ConnectionBanner({ pathname }: { pathname: string }) {
  const reachable = useReachable();
  const insets = useSafeAreaInsets();
  // the sign-in screen explains the problem itself
  if (!REMOTE || reachable || isAuthPage(pathname)) return null;
  return (
    <View style={[styles.banner, { paddingTop: insets.top + 8 }]} accessibilityRole="alert">
      <T variant="caption" color={colors.onPrimary} style={{ flex: 1 }}>
        {"Can't reach the server. What you just did may not be saved."}
      </T>
      <Pressable accessibilityRole="button" onPress={retryConnection} hitSlop={8}>
        <T variant="caption" color={colors.onPrimary} style={{ fontFamily: fonts.bold, textDecorationLine: "underline" }}>
          Try again
        </T>
      </Pressable>
    </View>
  );
}

export default function RootLayout() {
  const [loaded, error] = useFonts({
    Manrope_400Regular,
    Manrope_500Medium,
    Manrope_600SemiBold,
    Manrope_700Bold,
    Manrope_800ExtraBold,
    JetBrainsMono_400Regular,
    JetBrainsMono_500Medium,
    JetBrainsMono_600SemiBold,
    JetBrainsMono_700Bold,
  });

  const ready = useAppReady() && (loaded || !!error);
  const pathname = usePathname();

  useEffect(() => {
    if (ready) SplashScreen.hideAsync();
  }, [ready]);
  useEffect(() => setScreen(pathname), [pathname]);

  if (!ready) return null;

  return (
    <SafeAreaProvider>
      <StatusBar style="dark" />
      <SessionGate pathname={pathname} />
      <CourseSync />
      <BaselineGate pathname={pathname} />
      <ReflectionSheet pathname={pathname} />
      <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: colors.surface } }}>
        <Stack.Screen name="index" />
        <Stack.Screen name="landing" options={{ animation: "fade", gestureEnabled: false }} />
        <Stack.Screen name="signin" options={{ animation: "slide_from_right" }} />
        <Stack.Screen name="delete-account" options={{ animation: "slide_from_right" }} />
        <Stack.Screen name="welcome" options={{ animation: "fade" }} />
        <Stack.Screen name="analyzing" options={{ animation: "fade", gestureEnabled: false }} />
        <Stack.Screen name="course/[courseId]/review" options={{ animation: "slide_from_bottom" }} />
        <Stack.Screen name="quiz/index" options={{ animation: "slide_from_bottom" }} />
        <Stack.Screen name="quiz/question" options={{ gestureEnabled: false }} />
        <Stack.Screen name="quiz/emphasis" />
        <Stack.Screen name="quiz/done" options={{ animation: "fade", gestureEnabled: false }} />
        <Stack.Screen name="quiz/checked" options={{ animation: "fade", gestureEnabled: false }} />
        <Stack.Screen name="study/[id]" options={{ animation: "slide_from_bottom" }} />
        <Stack.Screen name="report" options={{ animation: "slide_from_bottom" }} />
        <Stack.Screen name="player/[kuId]" options={{ animation: "slide_from_bottom", contentStyle: { backgroundColor: "#000" } }} />
        <Stack.Screen name="course/[courseId]/feed" options={{ animation: "slide_from_bottom", contentStyle: { backgroundColor: "#000" } }} />
        <Stack.Screen name="course/[courseId]/lecture/[n]/mistakes-player" options={{ animation: "slide_from_bottom", contentStyle: { backgroundColor: "#000" } }} />
      </Stack>
      <ConnectionBanner pathname={pathname} />
    </SafeAreaProvider>
  );
}

const styles = StyleSheet.create({
  banner: {
    position: "absolute",
    top: 0,
    left: 0,
    right: 0,
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
    paddingHorizontal: 16,
    paddingBottom: 10,
    backgroundColor: colors.error,
  },
});
